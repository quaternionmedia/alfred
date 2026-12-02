"""The workshop: what alfred has watched of a printer's and a router's jobs.

`GET /workshop` is the watcher's state: whether a hub is set, whether it
answers, which jobs it has told of and what alfred said back. `GET
/workshop/jobs/{id}/timeline` lines a job's stages up against the pictures
taken and the recordings made around it, and `GET /workshop/jobs/{id}/report`
counts them: stages and their durations, pictures at each, the stretches with
no picture, and what the recordings cover (`utils.workshop_record`). `GET
/workshop/jobs/{id}/timelapse` and `.../cut` answer edits made of them.

`GET /workshop/settings` says what alfred follows the hub with and where each
came from; `PUT /workshop/settings`, `PUT` and `DELETE /workshop/token`, and
`POST /workshop/start` and `/workshop/stop` drive it (`utils.workshop_settings`):
an admin's, and refused to a browser page other than alfred's own
(`origins.from_alfreds_own_page`), so the hub that started alfred drives it from
its own server. docs/workshop.md#driving-it.

All of it is computed on read from what the watcher holds
(`utils.workshop_watch`): the reads of each job are kept in the database
(`models.workshop`), and an answer is made from them, not stored. Visible to anyone signed in, as
the media library is: the workshop belongs to the server, not to one account.
alfred only reads the hub and says what it found; it sends no machine command.
"""

import os
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, Query
from otto.getdata import content_types as FETCHED
from otto.models import Edl

from alfred import config

from ..errors import Code, Refusal
from ..origins import from_alfreds_own_page
from ..utils import workshop, workshop_settings, workshop_watch
from ..utils.media import (
    LIBRARY_PREFIX,
    MediaNameError,
    RefusedEdl,
    check_edl,
    library_file,
)
from ..utils.workshop_record import (
    CUT_EACH,
    GAP_SECONDS,
    SECONDS_EACH,
    clip_from_file,
    cut,
    report,
    timelapse,
    timeline,
)
from .media import describe_library
from .users import current_active_superuser

workshopAPI = APIRouter()

NO_SUCH_JOB = 'The workshop has told alfred of no such job'


def watched_job(job_id: str):
    """The watcher and the record of `job_id`; 503 with no hub, 404 for a job
    the hub has not told of."""
    reason = workshop.problem()
    if reason:
        raise Refusal(Code.WORKSHOP_MISSING, reason)
    watcher = workshop_watch.current()
    record = watcher.record(job_id)
    if record is None:
        raise Refusal(Code.NOT_FOUND, NO_SUCH_JOB)
    return watcher, record


def library_clips(record):
    """The library's files modified while the job ran, as things shown, each
    with the time its file carries. Blocking: it probes the library."""
    start = record.started_at
    if start is None:
        return []
    end = record.finished_at or datetime.now(timezone.utc)
    found = []
    for item in describe_library():
        filename = item.name[len(LIBRARY_PREFIX) :]
        path = library_file(filename, config.VIDEO_DIR)
        try:
            stat = os.stat(path) if path else None
        except FileNotFoundError:
            stat = None
        if stat is None:
            continue
        modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc)
        if start <= modified <= end:
            found.append(clip_from_file(item.name, modified, item.duration))
    return found


@workshopAPI.get('/workshop')
def workshopState():
    """# The workshop

    Whether a hub is configured (`ALFRED_WORKSHOP_URL`), whether it answers
    (`reachable`, `last_error`), whether the stream is open (`following`), how
    many changes were missed or unreadable, how many pictures the hub lists,
    the jobs it has told of -- running first, then the newest -- and for each
    finished job what alfred said back: `posted`, `refused` with the hub's
    status and reason, `failed`, or `gave_up`. Answers with `configured:
    false` and the reason when no hub is set. `started` says whether the
    watcher runs: `following` is false for the moment between two streams.
    """
    return workshop_watch.state()


# The workshop's controls: an admin's, and no other site's page's.
DRIVES = [Depends(current_active_superuser), Depends(from_alfreds_own_page)]


def _settings_now() -> dict:
    return workshop_settings.described(
        workshop_settings.current(), workshop_watch.started()
    )


@workshopAPI.get('/workshop/settings')
def workshopSettings():
    """# What alfred follows the workshop with

    The hub (`hub`), the seconds between its reads (`poll`) and whether alfred
    follows it as it starts (`start`), each with where it came from in `from`:
    `kept` (`PUT /workshop/settings`), `environment` (`ALFRED_WORKSHOP_URL`,
    `ALFRED_WORKSHOP_POLL`, `ALFRED_WORKSHOP_START`) or `default`. The token
    only as whether one is sent (`token.set`), where it came from (`kept`,
    `environment` or null) and the hub a kept one is for. `problems`: each
    setting that cannot be read, in a sentence. `listener.started`: whether the
    watcher runs.
    """
    return _settings_now()


def _keeping(do):
    """Do `do`; a value it cannot keep is a 422 naming why; a watcher that runs
    reads the hub as the settings now stand; answered with them."""
    try:
        do()
    except ValueError as exc:
        raise Refusal(Code.WORKSHOP_SETTING_REFUSED, str(exc)) from None
    workshop_watch.retune()
    return _settings_now()


@workshopAPI.put('/workshop/settings', dependencies=DRIVES)
def workshopKeep(changes: Any = Body(None)):
    """# Keep what alfred follows the workshop with

    Any of `hub` (`http(s)://host[:port]`), `poll` (whole seconds, 1 to 60) and
    `start` (true or false); `null` takes a choice back to the environment's or
    the default. 422 naming each value that cannot be kept, and nothing is kept
    then. A watcher that runs reads the hub as they now stand at once. Answers
    as `GET /workshop/settings`.
    """
    return _keeping(lambda: workshop_settings.keep(changes))


@workshopAPI.put('/workshop/token', dependencies=DRIVES)
def workshopToken(body: Any = Body(None)):
    """# Keep the token the hub gave alfred

    `{"token": ...}`, kept readable by this account alone, for the hub as the
    settings now stand: sent to it and to no other. Never answered back. 422
    for no hub to keep it for, or a value that is not a token. Answers as
    `GET /workshop/settings`.
    """
    token = body.get('token') if isinstance(body, dict) else None
    return _keeping(lambda: workshop_settings.keep_token(token))


@workshopAPI.delete('/workshop/token', dependencies=DRIVES)
def workshopForgetToken():
    """# Forget the kept token

    The environment's (`ALFRED_WORKSHOP_TOKEN`), if any, is sent again. Answers
    as `GET /workshop/settings`.
    """
    return _keeping(workshop_settings.forget_token)


@workshopAPI.post('/workshop/start', dependencies=DRIVES)
def workshopStart():
    """# Follow the hub

    Start the watcher on the settings as they stand; one already started is
    left as it is. 503 (`workshop_missing`) where no hub is set. Answers as
    `GET /workshop`.
    """
    reason = workshop.problem()
    if reason:
        raise Refusal(Code.WORKSHOP_MISSING, reason)
    workshop_watch.start()
    return workshop_watch.state()


@workshopAPI.post('/workshop/stop', dependencies=DRIVES)
def workshopStop():
    """# Stop following the hub

    The stream is let go of at the hub's next word, and nothing more is said to
    it until the watcher is started again. Answers as `GET /workshop`.
    """
    workshop_watch.stop()
    return workshop_watch.state()


@workshopAPI.get(
    '/workshop/jobs/{job_id}/timeline',
    responses={
        404: {'description': 'the workshop has told alfred of no such job'},
        503: {'description': 'no workshop is configured, and why'},
    },
)
def jobTimeline(job_id: str, library: bool = False):
    """# A job's timeline

    Every picture the hub lists, in time order, each with where it falls
    against the job (`position`: `before`, `during`, `after` or `unknown`),
    its time and what kind of time it is (`time_basis`: `captured`, `filed`),
    and for those during the job the stage and progress last read at or
    before it. A picture with no time is `unknown`, last, and given none.
    Pictures of another site's camera are left out and counted. `library=true`
    adds alfred's own library files modified while the job ran
    (`time_basis: file_modified`).

    Beside it, the job's `stages`, `counts` and `notes` saying what the
    record does not know. Computed on read from the kept reads.
    """
    watcher, record = watched_job(job_id)
    things = watcher.things() + (library_clips(record) if library else [])
    return timeline(record, things)


@workshopAPI.get(
    '/workshop/jobs/{job_id}/report',
    responses={
        404: {'description': 'the workshop has told alfred of no such job'},
        503: {'description': 'no workshop is configured, and why'},
    },
)
def jobReport(
    job_id: str,
    gap_seconds: float = Query(GAP_SECONDS, gt=0, le=86400),
    library: bool = False,
):
    """# A job's report

    The job's stages with their durations and the pictures at each, the
    counts of pictures before, during and after the job and with no time, and
    the `gaps`: stretches of the job longer than `gap_seconds` with no
    picture. This is what alfred says back to the hub when a job finishes.
    It shows what the record holds and nothing of how the print went.
    `recordings` is null from a hub that keeps no recordings, or whose
    recordings have not read since alfred started (`recordings_unread` says
    why).
    """
    watcher, record = watched_job(job_id)
    things = watcher.things() + (library_clips(record) if library else [])
    return report(
        record,
        things,
        gap_seconds,
        recordings=watcher.keeps_recordings(),
        unread=watcher.recordings_unread(),
    )


PICTURE_ROUTE = '/photos/pictures/file'


def hub_picture(path: str) -> str:
    """Where the hub serves a picture of its own, by the path it lists it by."""
    return f"{workshop.describe()}{PICTURE_ROUTE}?path={quote(path, safe='/')}"


@workshopAPI.get(
    '/workshop/jobs/{job_id}/timelapse',
    responses={
        404: {'description': 'the workshop has told alfred of no such job'},
        503: {'description': 'no workshop is configured, and why'},
    },
)
def jobTimelapse(
    job_id: str,
    seconds_each: float = Query(SECONDS_EACH, gt=0, le=60),
):
    """# A job's timelapse, as an edit

    A timeline to save as a project, or to render: one `image` clip for each
    picture taken during the job, in time order, each shown `seconds_each`
    seconds after the one before, naming the picture at the hub. Nothing is
    created or rendered here, and no media is opened.

    `renderable` says whether this server would take it as it stands, and
    `problems` why not: the hub's address must be a host in
    `ALFRED_REMOTE_MEDIA_HOSTS`, as any media fetched by URL must be.
    docs/workshop.md says what else a render needs.
    """
    watcher, record = watched_job(job_id)
    lined = timeline(record, watcher.things())
    made = timelapse(lined['entries'], hub_picture, seconds_each)
    problems = []
    if not made['edl']['clips']:
        problems.append('no picture was taken during the job')
    else:
        try:
            check_edl(Edl(**made['edl']), set())
        except (RefusedEdl, MediaNameError) as exc:
            problems.append(str(exc))
    return {
        **made,
        'name': f'Timelapse of {record.part or record.id}',
        'job': lined['job'],
        'renderable': not problems,
        'problems': problems,
    }


RECORDING_ROUTE = '/photos/recordings/file'


def hub_recording(path: str) -> str:
    """Where the hub serves a recording of its own, by the path it lists it by."""
    return f"{workshop.describe()}{RECORDING_ROUTE}?path={quote(path, safe='/')}"


@workshopAPI.get(
    '/workshop/jobs/{job_id}/cut',
    responses={
        404: {'description': 'the workshop has told alfred of no such job'},
        503: {'description': 'no workshop is configured, and why'},
    },
)
def jobCut(
    job_id: str,
    each: float = Query(CUT_EACH, gt=0, le=600),
    camera: Optional[str] = Query(None, max_length=128),
):
    """# A job cut against its stages, as an edit

    A timeline to save as a project, or to render: for each stage of the job,
    in order, up to `each` seconds of what a camera recorded in it, from the
    stage's first recorded moment, as `video` clips naming the hub's recordings
    with the point in each to start from and stop at. `camera` takes one
    camera's recordings alone. Nothing is created or rendered here, and no
    media is opened.

    `stages` says how much of each stage is shown. `renderable` and `problems`
    say what the timelapse's do (docs/workshop.md), and also whether the
    renderer fetches the recordings' media type: otto takes video/mp4 alone
    among videos, and the hub's recorder writes WebM where the browser can.
    """
    watcher, record = watched_job(job_id)
    lined = timeline(record, watcher.things())
    made = cut(record, lined['entries'], hub_recording, each, camera)
    problems = []
    if not made['edl']['clips']:
        problems.append(
            'no recording of the job was kept' + (f' from {camera}' if camera else '')
        )
    else:
        try:
            check_edl(Edl(**made['edl']), set())
        except (RefusedEdl, MediaNameError) as exc:
            problems.append(str(exc))
        refused = sorted(kind for kind in made['types'] if kind not in FETCHED)
        if refused:
            clips = sum(made['types'][kind] for kind in refused)
            videos = ', '.join(kind for kind in FETCHED if kind.startswith('video/'))
            problems.append(
                f"{clips} of the {len(made['edl']['clips'])} clips name recordings "
                f"of {', '.join(refused)}, and the renderer fetches {videos} alone "
                'among videos'
            )
    return {
        **made,
        'name': f'The {record.kind or "job"} of {record.part or record.id}, by stage',
        'job': lined['job'],
        'renderable': not problems,
        'problems': problems,
    }
