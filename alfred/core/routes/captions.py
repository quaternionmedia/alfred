"""Captions on a project (contract K2): read them, write them, import them
from a subtitle file, and have the timeline's sound transcribed into them;
and the words a transcription heard, which the editor cuts the timeline by.
A write may carry the timeline too, so the three are saved as one. What was
said over stretches of files the timeline does not hold words for comes from
the projects that play them (`utils.said`).

Every route is scoped to the caller the way every project route is
(`utils.ownership`): a project that is not yours answers 404, exactly as one
that does not exist. The routes reach MongoDB only through `CaptionsStore`
and Celery only through `get_captions_queue`, so a test can stand in for
either.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends
from otto.models import Edl
from pydantic import BaseModel, ConfigDict, Field, ValidationError, constr
from starlette.concurrency import run_in_threadpool

from alfred import config

from ..errors import Code, Refusal, written
from ..models.captions import RUNNING, Caption, CaptionsJob, CaptionStyle, Word
from ..models.project import Project, as_sent, changed, unchanged_since
from ..utils import audio_engine, measures, sound, speakers
from ..utils.bucket import INVALID_ID, NOT_FOUND, fresh
from ..utils.captions import (
    CaptionFormatError,
    checked_captions,
    parse,
    project_style,
    style_to_store,
)
from ..utils.db import User
from ..utils.media import RefusedEdl, check_edl
from ..utils.ownership import owner_filter
from ..utils.said import said
from ..utils.tasks import transcribeCaptions
from ..utils.transcription import sounding_clips
from .templates import TEMPLATE_NAMES
from .users import current_active_user

# Where a project keeps its owner key; see routes.project.
OWNER = 'owner'

# The largest subtitle file an import reads, in characters: a feature film's
# SubRip is a few hundred kilobytes.
MAX_IMPORT_CHARS = 2_000_000

# The fields these routes read.
PROJECTION = {
    'edl': 1,
    'captions': 1,
    'caption_style': 1,
    'captions_job': 1,
    'revision': 1,
}
# Words are read only by their own route: they are long, and the captions
# route is polled during a transcription.
WORDS = {'words': 1}
# What a source of what was said is read for.
SAID = {'edl': 1, 'words': 1, 'captions': 1, 'source': 1}

# How far up a draft's sources the said route looks, and how many other
# projects playing the same files it reads after them.
MAX_ANCESTORS = 20
MAX_OTHERS = 20
# The most stretches one request asks about: an edit reveals one or two.
MAX_SAID_WINDOWS = 50


def stale_after() -> timedelta:
    """How long a queued or running transcription may go unheard from before
    another may start in its place: a worker that died mid-job must not leave
    the project unable to be transcribed again. The engine's timeout, which
    bounds the longest wait on it, and a quarter of an hour for mixing the
    timeline. A job left queued behind long renders for longer than that may
    be joined by a second; both finish, and the later one's captions stand."""
    return timedelta(seconds=config.AUDIO_ENGINE_TIMEOUT + 900)


class CaptionsView(BaseModel):
    """`GET /project/{id}/captions`."""

    captions: List[Caption]
    style: CaptionStyle
    job: Optional[CaptionsJob] = None
    # The project's, for a save to name (`unchanged_since`).
    revision: int = 0


class CaptionsUpdate(BaseModel):
    """`PUT /project/{id}/captions`: the captions, and -- if sent -- the style,
    the words and the timeline they belong to."""

    captions: List[Caption]
    style: Optional[CaptionStyle] = None
    words: Optional[List[Word]] = None
    timeline: Optional[Edl] = None

    model_config = ConfigDict(extra='forbid')


class CaptionsImport(BaseModel):
    format: Literal['srt', 'vtt', 'json']
    text: constr(max_length=MAX_IMPORT_CHARS)


class ImportedCaptions(BaseModel):
    """What a subtitle file holds, for the editor to review before it saves."""

    captions: List[Caption]
    # Cues left out for having no text or no length.
    skipped: int


class Transcribing(BaseModel):
    job: CaptionsJob


class WordsView(BaseModel):
    """`GET /project/{id}/captions/words`."""

    words: List[Word]


class SaidAsked(BaseModel):
    """A stretch of a file: `name` as the timeline's clips name it, from
    `start` to `end` in the file's own seconds."""

    model_config = ConfigDict(extra='forbid')

    name: constr(min_length=1, max_length=1000)
    start: float = Field(ge=0)
    end: float = Field(ge=0)


class SaidBody(BaseModel):
    """What `POST /project/{id}/captions/said` takes."""

    model_config = ConfigDict(extra='forbid')

    windows: List[SaidAsked] = Field(max_length=MAX_SAID_WINDOWS)


class SaidStretch(BaseModel):
    name: str
    start: float
    end: float
    # In the file's seconds.
    words: List[Word]
    captions: List[Caption]


class SaidView(BaseModel):
    """`POST /project/{id}/captions/said`: one stretch for each asked, in order."""

    said: List[SaidStretch]


class Named(BaseModel):
    """`POST /project/{id}/captions/speakers`."""

    # How many words were given a speaker by this call.
    named: int
    # How many words each speaker now has, by name.
    speakers: Dict[str, int]
    words: List[Word]


class CaptionsStore:
    """The project collection, as these routes use it."""

    def _projects(self):
        return Project.get_motor_collection()

    async def find(self, query: dict) -> Optional[dict]:
        return await self._projects().find_one(query, PROJECTION)

    async def find_words(self, query: dict) -> Optional[dict]:
        """The project's words only."""
        return await self._projects().find_one(query, WORDS)

    async def set(self, project_id, fields: dict) -> None:
        await self._projects().update_one({'_id': project_id}, {'$set': fields})

    async def save(self, project_id, fields: dict, revision: Optional[int]) -> bool:
        """A person's save: `fields` written and the project's `revision`
        moved on, unless it was saved since `revision` was read. Whether it
        was written."""
        result = await self._projects().update_one(
            {'_id': project_id, **unchanged_since(revision)},
            {'$set': fields, '$inc': {'revision': 1}},
        )
        return bool(result.matched_count)

    async def sources(self, project_id, names: List[str], scope: dict) -> List[dict]:
        """Where what was said over files `names` may be read, nearest first:
        the project the draft `project_id` was cut from, and the one that was
        cut from, as far up as they go; then the other projects in `scope`
        whose timelines play one of the files and hold words, the ones no
        draft was cut from first, the newest first among each."""
        projects = self._projects()
        seen = {project_id}
        chain = []
        current = await projects.find_one({'_id': project_id, **scope}, {'source': 1})
        while current is not None and len(chain) < MAX_ANCESTORS:
            parent = (current.get('source') or {}).get('project')
            if not parent or not ObjectId.is_valid(str(parent)):
                break
            parent = ObjectId(str(parent))
            if parent in seen:
                break
            seen.add(parent)
            current = await projects.find_one({'_id': parent, **scope}, SAID)
            if current is not None:
                chain.append(current)
        found = (
            projects.find(
                {
                    '_id': {'$nin': list(seen)},
                    **scope,
                    'edl.clips.name': {'$in': list(names)},
                    'words.0': {'$exists': True},
                },
                SAID,
            )
            .sort('_id', -1)
            .limit(MAX_OTHERS)
        )
        others = await found.to_list(MAX_OTHERS)
        others.sort(key=lambda p: bool(p.get('source')))
        return chain + others

    async def claim(self, project_id, job: dict, stale_before: datetime) -> bool:
        """Record `job` unless a transcription is already under way: one that
        is queued or running and has been heard from since `stale_before`.
        One update, so two requests cannot both start one."""
        result = await self._projects().update_one(
            {
                '_id': project_id,
                '$or': [
                    {'captions_job.state': {'$nin': list(RUNNING)}},
                    {'captions_job.updated_at': {'$lt': stale_before}},
                ],
            },
            {'$set': {'captions_job': job}},
        )
        return result.matched_count == 1


def get_captions_store() -> CaptionsStore:
    return CaptionsStore()


def get_captions_queue():
    """How a transcription reaches the worker: Celery's `delay`."""
    return transcribeCaptions.delay


async def owned(store: CaptionsStore, item_id: str, user, words=False) -> dict:
    """The project `item_id` if `user` may reach it (its words only, if
    `words`): 422 for a malformed id, 404 for one not theirs or not there."""
    if not ObjectId.is_valid(item_id):
        raise fresh(INVALID_ID)
    query = {'_id': ObjectId(item_id), **owner_filter(user, OWNER)}
    project = await (store.find_words(query) if words else store.find(query))
    if project is None:
        raise fresh(NOT_FOUND)
    return project


def _as_utc(moment):
    if isinstance(moment, datetime) and moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


def view_of(project: dict) -> CaptionsView:
    """A stored project's captions, style and job, as the routes answer."""
    captions = []
    for stored in project.get('captions') or []:
        try:
            captions.append(Caption.model_validate(stored))
        except ValidationError as exc:
            # Stored by something that skipped the checks; shown without it
            # rather than failing the whole read.
            print('skipping a stored caption that does not validate:', exc)
    style = project_style(project.get('caption_style'))
    job = project.get('captions_job')
    if job:
        job = CaptionsJob.model_validate(
            {**job, 'updated_at': _as_utc(job.get('updated_at'))}
        )
    return CaptionsView(
        captions=captions,
        style=style,
        job=job or None,
        revision=project.get('revision') or 0,
    )


def words_of(project: dict) -> WordsView:
    """A stored project's words, as `GET /project/{id}/captions/words` answers."""
    words = []
    for stored in project.get('words') or []:
        try:
            words.append(Word.model_validate(stored))
        except ValidationError as exc:
            print('skipping a stored word that does not validate:', exc)
    return WordsView(words=words)


captionsAPI = APIRouter()


@captionsAPI.get('/project/{item_id}/captions', response_model=CaptionsView)
async def getProjectCaptions(
    item_id: str,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
):
    """# A project's captions

    `captions`, each `{start, end, text}` in timeline seconds and in order;
    `style`, how they are drawn -- `enabled` says whether they are drawn into
    the project's renders at all, false until someone says so; every other
    field is optional, defaults applied when they are rendered -- and `job`,
    the last transcription of the timeline's sound, or null.
    """
    return view_of(await owned(store, item_id, user))


@captionsAPI.put('/project/{item_id}/captions', response_model=CaptionsView)
async def saveProjectCaptions(
    item_id: str,
    update: CaptionsUpdate,
    revision: Optional[int] = None,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
):
    """# Save a project's captions

    Replaces the captions with `captions`, the style with `style` when one
    is sent, the words with `words` and the timeline with `timeline` when
    they are sent; nothing else on the project is written, and all of it in
    one write. Each caption starts at or after 0, ends after it starts and
    has text, at most 500 characters of it; they are stored in order of when
    they start. Each word is `{start, end, text, segment}`,
    ending no earlier than it starts, its text one word of at most 100
    characters; they are stored in the order sent. The
    timeline is stored as `PUT /project/{id}/timeline` stores it.

    The style's `enabled` is always stored: as sent, else as it was, else
    false -- a project's captions are not drawn into its renders until
    someone says they should be. Nothing counts the captions or the words:
    what bounds them is the project's document, and a write the database
    would not take for its size is refused `project_too_large`. `revision`,
    in the query, is the project's `revision` as the saver read it: a project
    saved since is left as it is, and the save refused `project_changed`; a
    save that names none overwrites. Answers `{captions, style, job,
    revision}` as stored.
    """
    project = await owned(store, item_id, user)
    captions = checked_captions(update.captions)
    fields = {'captions': [caption.model_dump() for caption in captions]}
    style = style_to_store(update.style, project.get('caption_style'))
    if style is not None:
        fields['caption_style'] = style
    if update.words is not None:
        fields['words'] = [word.model_dump() for word in update.words]
    if update.timeline is not None:
        fields['edl'] = as_sent(update.timeline)
    async with written('captions' if update.words is None else 'captions and words'):
        if not await store.save(project['_id'], fields, revision):
            raise changed()
    return view_of(
        {**project, **fields, 'revision': (project.get('revision') or 0) + 1}
    )


@captionsAPI.get('/project/{item_id}/captions/words', response_model=WordsView)
async def getProjectWords(
    item_id: str,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
):
    """# The words of a project's transcript

    `words`, each `{start, end, text, segment}` in timeline seconds: from the
    last transcription, or as last saved with `PUT /project/{id}/captions`.
    `segment` numbers stretches of speech from 0. Empty until a transcription.
    """
    return words_of(await owned(store, item_id, user, words=True))


@captionsAPI.post('/project/{item_id}/captions/said', response_model=SaidView)
async def saidOverFiles(
    item_id: str,
    body: SaidBody,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
):
    """# What was said over stretches of files

    `{windows: [{name, start, end}]}`: stretches of files, in the files' own
    seconds, that the project's timeline now plays and holds no words for --
    what a longer clip, a slip, a roll, a slide or a new clip shows. Answers
    `{said}`, one stretch for each asked, in order, with the `words` and the
    `captions` said over it, in the file's seconds: each second from the first
    project that plays it, of the project the draft was cut from and that
    one's sources up the chain, then the caller's other projects that play the
    file and hold words. A caption that runs past the stretch is cut to it and
    says the words said in what is left. Nothing is written; the editor puts
    what it is answered onto the timeline and saves it with the timeline.
    """
    project = await owned(store, item_id, user)
    scope = owner_filter(user, OWNER)
    names = sorted({window.name for window in body.windows})
    sources = await store.sources(project['_id'], names, scope) if names else []
    stretches = []
    for window in body.windows:
        found = said(sources, window.name, window.start, max(window.start, window.end))
        stretches.append(
            SaidStretch(
                name=window.name,
                start=window.start,
                end=window.end,
                words=words_of({'words': found['words']}).words,
                captions=view_of({'captions': found['captions']}).captions,
            )
        )
    return SaidView(said=stretches)


@captionsAPI.post('/project/{item_id}/captions/import', response_model=ImportedCaptions)
async def importProjectCaptions(
    item_id: str,
    upload: CaptionsImport,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
):
    """# Read captions from a subtitle file

    `format` is `srt`, `vtt` or `json`; `text` is the file's content. Answers
    the captions it holds, in order -- and stores nothing: the editor shows
    them for review, then saves with `PUT /project/{id}/captions`. `skipped`
    counts cues left out for having no text or no length. 422, naming the
    line, for a file that cannot be read.
    """
    await owned(store, item_id, user)
    try:
        # In the thread pool: a file at MAX_IMPORT_CHARS takes most of a second
        # to read, and on the loop that was a second in which the api answered
        # nothing else, for any signed-in caller to ask for as often as they
        # liked.
        parsed = await run_in_threadpool(parse, upload.format, upload.text)
    except CaptionFormatError as exc:
        raise Refusal(Code.CAPTION_FILE_UNREADABLE, str(exc)) from exc
    return ImportedCaptions(captions=parsed.captions, skipped=parsed.skipped)


def timeline_to_transcribe(project: dict) -> Edl:
    """The project's saved timeline, if there is something in it to hear;
    422 saying why not otherwise."""
    stored = project.get('edl') or {}
    if not stored.get('clips'):
        raise Refusal(
            Code.TIMELINE_EMPTY,
            'The project has no saved timeline to transcribe; save one first.',
        )
    try:
        edl = Edl.model_validate(stored)
        check_edl(edl, TEMPLATE_NAMES)
    except (ValidationError, RefusedEdl) as exc:
        raise Refusal(
            Code.TIMELINE_UNPLAYABLE, f'The saved timeline cannot be played: {exc}'
        ) from exc
    if not sounding_clips(edl):
        raise Refusal(
            Code.TIMELINE_SILENT,
            'The timeline has no video or audio clips, so there is nothing '
            'to transcribe.',
        )
    return edl


@captionsAPI.post(
    '/project/{item_id}/captions/speakers',
    response_model=Named,
    responses={
        422: {'description': 'no words, or nothing in the saved timeline to hear'},
        502: {'description': 'the audio engine failed, and why'},
        503: {'description': 'no audio engine to ask, and why'},
    },
)
async def nameSpeakers(
    item_id: str,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
):
    """# Name the speakers by the sound

    Asks the audio engine who is speaking when in the saved timeline's sound
    (its `speakers` feature, through vox) and gives each word that carries
    no speaker the letter of the voice heard over it, A, B and on, as the
    engine letters the voices it tells apart; a word a person has named
    keeps the name, and a word heard in no turn stays unnamed. Each file's
    voices are lettered on their own, so a timeline of several files
    prefixes a letter with the file's number. Answers how many words this
    call named, how many words each speaker now has, and the words as
    stored. The engine hears each file once per version and the answer is
    kept, so the first call over a long recording takes the engine's time
    and the next is quick.

    422 for a project with no words (`no_words`), an empty or unplayable
    timeline, or one with nothing that sounds (`timeline_empty`,
    `timeline_unplayable`, `timeline_silent`); 503 without an engine
    (`audio_engine_missing`); 422 when the engine will not take the sound or
    has no `speakers` feature (`audio_engine_refused`); 502 when it fails
    (`audio_engine_failed`); 404 for a file the library does not hold.
    """
    project = await owned(store, item_id, user)
    held = await owned(store, item_id, user, words=True)
    words = [word.model_dump() for word in words_of(held).words]
    if not words:
        raise Refusal(
            Code.NO_WORDS,
            'The project has no words to name: transcribe its timeline first.',
        )
    timeline_to_transcribe(project)
    reason = audio_engine.problem()
    if reason:
        raise Refusal(Code.AUDIO_ENGINE_MISSING, reason)
    at = sound.placed(project['edl']['clips'])
    heard: dict = {}
    for name in dict.fromkeys(
        str(a['clip'].get('name')) for a in at if sound.sounding(a['clip'])
    ):
        try:
            analysis = await run_in_threadpool(
                measures.sound_of, name, (audio_engine.SPEAKERS,)
            )
        except measures.NotInLibrary as exc:
            raise Refusal(Code.NOT_FOUND, str(exc)) from exc
        except measures.NoSound:
            heard[name] = None
            continue
        except audio_engine.NoAudioEngine as exc:
            raise Refusal(Code.AUDIO_ENGINE_MISSING, str(exc)) from exc
        except audio_engine.AudioEngineRefused as exc:
            raise Refusal(Code.AUDIO_ENGINE_REFUSED, str(exc)) from exc
        except audio_engine.AudioEngineError as exc:
            raise Refusal(Code.AUDIO_ENGINE_FAILED, str(exc)) from exc
        heard[name] = analysis.get(audio_engine.SPEAKERS) or []
    turns = speakers.turns_on(at, heard.get)
    renamed, count = speakers.named(words, turns)
    await store.set(project['_id'], {'words': renamed})
    return Named(
        named=count,
        speakers=speakers.counted(renamed),
        words=[Word.model_validate(word) for word in renamed],
    )


@captionsAPI.post(
    '/project/{item_id}/captions/transcribe',
    status_code=202,
    response_model=Transcribing,
    responses={
        409: {'description': 'a transcription of this project is under way'},
        422: {'description': 'nothing in the saved timeline to transcribe'},
        503: {'description': 'no audio engine, or the job was not queued; and why'},
    },
)
async def transcribeProjectCaptions(
    item_id: str,
    user: User = Depends(current_active_user),
    store: CaptionsStore = Depends(get_captions_store),
    queue=Depends(get_captions_queue),
):
    """# Transcribe the timeline into captions

    Queues the project's saved timeline to be heard by the audio engine: the
    worker mixes its sound, the engine transcribes it, and what it said
    replaces the project's captions. Answers 202 with the `job`, which
    `GET /project/{id}/captions` follows: `queued`, `transcribing`, then
    `done` -- with how many `segments` were heard -- or `failed`, with the
    reason in `error`.

    503, saying why, when there is no audio engine to ask
    (`audio_engine_missing`) or the job could not be queued
    (`transcription_not_queued`); 409 while a transcription of this project
    is under way (`transcription_running`); 422 when the saved timeline has
    nothing to hear. Each refusal's `code` says which; docs/api/errors.md
    lists them.
    """
    project = await owned(store, item_id, user)
    reason = audio_engine.problem()
    if reason:
        raise Refusal(Code.AUDIO_ENGINE_MISSING, reason)
    timeline_to_transcribe(project)

    now = datetime.now(timezone.utc)
    job = {
        'state': 'queued',
        'error': None,
        'engine': audio_engine.describe(),
        'segments': None,
        'updated_at': now,
    }
    if not await store.claim(project['_id'], job, stale_before=now - stale_after()):
        raise Refusal(
            Code.TRANSCRIPTION_RUNNING,
            "This project's timeline is already being transcribed; wait for "
            'that to finish.',
        )
    try:
        # Off the event loop, as a render is queued (routes.render).
        await run_in_threadpool(queue, projectId=str(project['_id']))
    except Exception as exc:  # noqa: BLE001 - the broker is down, or worse
        failed = {
            **job,
            'state': 'failed',
            'error': f'could not be queued: {exc}'[:300],
            'updated_at': datetime.now(timezone.utc),
        }
        await store.set(project['_id'], {'captions_job': failed})
        raise Refusal(
            Code.TRANSCRIPTION_NOT_QUEUED,
            f'The transcription could not be queued: {exc}',
        ) from exc
    return Transcribing(job=CaptionsJob.model_validate(job))
