"""Why alfred refused a request, in a word a program can switch on.

A refusal alfred's own routes raise answers

    {"detail": "<a sentence for a person>", "code": "<a word for a program>"}

Each code has one status (`REFUSALS`), so a `Refusal`, built from a code and
a sentence, cannot answer a status its code does not mean. docs/api/errors.md
lists every code, and what answers without one; tests/unit/test_refusal_codes.py
holds that table to `REFUSALS`.
"""

from contextlib import asynccontextmanager
from enum import StrEnum
from typing import Mapping, NamedTuple, Optional

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from pymongo.errors import DocumentTooLarge, WriteError


class Code(StrEnum):
    """What a refusal means. The values are the API's: never rename one."""

    # Any route that takes an id.
    INVALID_ID = 'invalid_id'
    NOT_FOUND = 'not_found'
    # A write to a project's document that the database would not take.
    PROJECT_TOO_LARGE = 'project_too_large'
    # A save made from a copy of the project older than the one stored.
    PROJECT_CHANGED = 'project_changed'
    # Captions, and transcribing them.
    CAPTION_FILE_UNREADABLE = 'caption_file_unreadable'
    AUDIO_ENGINE_MISSING = 'audio_engine_missing'
    TIMELINE_EMPTY = 'timeline_empty'
    TIMELINE_UNPLAYABLE = 'timeline_unplayable'
    TIMELINE_SILENT = 'timeline_silent'
    TRANSCRIPTION_RUNNING = 'transcription_running'
    TRANSCRIPTION_NOT_QUEUED = 'transcription_not_queued'
    # Renders: queueing one, and getting it back.
    ENCODER_OPTIONS_REFUSED = 'encoder_options_refused'
    FRAME_SIZE_OUT_OF_RANGE = 'frame_size_out_of_range'
    FPS_OUT_OF_RANGE = 'fps_out_of_range'
    UNKNOWN_QUALITY = 'unknown_quality'
    EDL_REFUSED = 'edl_refused'
    RENDER_NOT_QUEUED = 'render_not_queued'
    RENDER_NOT_FINISHED = 'render_not_finished'
    DESTINATION_UNKNOWN = 'destination_unknown'
    DELIVERY_FAILED = 'delivery_failed'
    DELIVERED_WITHOUT_LINK = 'delivered_without_link'
    CLOUD_LINK_UNAVAILABLE = 'cloud_link_unavailable'
    # How a library file sounds (`GET /media/{name}/audio`), beside NOT_FOUND
    # and AUDIO_ENGINE_MISSING.
    UNKNOWN_FEATURE = 'unknown_feature'
    # The library written to (`POST` and `DELETE /media`).
    MEDIA_NAME_REFUSED = 'media_name_refused'
    MEDIA_EXISTS = 'media_exists'
    MEDIA_TOO_LARGE = 'media_too_large'
    MEDIA_SILENT = 'media_silent'
    AUDIO_ENGINE_REFUSED = 'audio_engine_refused'
    AUDIO_ENGINE_FAILED = 'audio_engine_failed'
    # Motion in the picture (`GET /media/{name}/motion`, `GET /project/{id}/motion`).
    NO_PICTURE = 'no_picture'
    PICTURE_UNREADABLE = 'picture_unreadable'
    # Recipes (`/recipes`), and the drafts they make.
    UNKNOWN_OPERATION = 'unknown_operation'
    RECIPE_REFUSED = 'recipe_refused'
    UNKNOWN_RECIPE = 'unknown_recipe'
    NO_WORDS = 'no_words'
    DRAFTS_RUNNING = 'drafts_running'
    DRAFTS_NOT_QUEUED = 'drafts_not_queued'
    NOT_A_DRAFT = 'not_a_draft'
    # The language engine (`/project/{id}/conversation`).
    LANGUAGE_ENGINE_MISSING = 'language_engine_missing'
    LANGUAGE_ENGINE_FAILED = 'language_engine_failed'
    # Previews.
    PREVIEWS_BUSY = 'previews_busy'
    # Mail to support: issue reports and invoices.
    MAIL_NOT_CONFIGURED = 'mail_not_configured'
    MAIL_NOT_QUEUED = 'mail_not_queued'


class Meaning(NamedTuple):
    status: int
    means: str


# Each code's status, and what it means, in the words docs/api/errors.md uses.
REFUSALS: Mapping[Code, Meaning] = {
    Code.INVALID_ID: Meaning(422, 'the id in the path is not an id'),
    Code.NOT_FOUND: Meaning(404, 'no such item, or not yours'),
    Code.PROJECT_TOO_LARGE: Meaning(413, "the project's document would be too large"),
    Code.PROJECT_CHANGED: Meaning(
        409, 'the project was saved since this copy was read'
    ),
    Code.CAPTION_FILE_UNREADABLE: Meaning(422, 'the subtitle file cannot be read'),
    Code.AUDIO_ENGINE_MISSING: Meaning(503, 'no audio engine alfred can ask'),
    Code.TIMELINE_EMPTY: Meaning(422, 'no saved timeline to transcribe'),
    Code.TIMELINE_UNPLAYABLE: Meaning(422, 'the saved timeline cannot be played'),
    Code.TIMELINE_SILENT: Meaning(422, 'nothing in the timeline can make a sound'),
    Code.TRANSCRIPTION_RUNNING: Meaning(409, 'a transcription is under way'),
    Code.TRANSCRIPTION_NOT_QUEUED: Meaning(503, 'the broker would not take the job'),
    Code.ENCODER_OPTIONS_REFUSED: Meaning(422, 'encoder options, not a quality'),
    Code.FRAME_SIZE_OUT_OF_RANGE: Meaning(422, 'a width or height out of range'),
    Code.FPS_OUT_OF_RANGE: Meaning(422, 'a frame rate out of range'),
    Code.UNKNOWN_QUALITY: Meaning(422, 'not one of the qualities'),
    Code.EDL_REFUSED: Meaning(422, 'a clip this server will not render'),
    Code.RENDER_NOT_QUEUED: Meaning(503, 'the broker would not take the render'),
    Code.RENDER_NOT_FINISHED: Meaning(409, 'the render has no finished file yet'),
    Code.DESTINATION_UNKNOWN: Meaning(502, 'no destination of that name'),
    Code.DELIVERY_FAILED: Meaning(502, 'the destination would not take it'),
    Code.DELIVERED_WITHOUT_LINK: Meaning(502, 'uploaded, but no link was signed'),
    Code.CLOUD_LINK_UNAVAILABLE: Meaning(502, 'no cloud link can be signed'),
    Code.UNKNOWN_FEATURE: Meaning(422, 'not a feature the engine is asked for'),
    Code.MEDIA_NAME_REFUSED: Meaning(422, 'not a name the library can hold'),
    Code.MEDIA_EXISTS: Meaning(409, 'a file of that name is in the library'),
    Code.MEDIA_TOO_LARGE: Meaning(413, 'larger than an upload may be'),
    Code.MEDIA_SILENT: Meaning(422, 'an image, which has no sound'),
    Code.AUDIO_ENGINE_REFUSED: Meaning(422, 'the audio engine would not take it'),
    Code.AUDIO_ENGINE_FAILED: Meaning(502, 'the audio engine failed'),
    Code.NO_PICTURE: Meaning(422, 'an image or a sound: no moving picture'),
    Code.PICTURE_UNREADABLE: Meaning(422, 'the picture could not be read'),
    Code.UNKNOWN_OPERATION: Meaning(422, 'a step names no operation'),
    Code.RECIPE_REFUSED: Meaning(422, 'a recipe that cannot run'),
    Code.UNKNOWN_RECIPE: Meaning(404, 'no recipe of that name or id, or not yours'),
    Code.NO_WORDS: Meaning(422, 'the project has no words'),
    Code.DRAFTS_RUNNING: Meaning(409, 'a run of recipes is under way'),
    Code.DRAFTS_NOT_QUEUED: Meaning(503, 'the broker would not take the run'),
    Code.NOT_A_DRAFT: Meaning(422, 'not one of this project\'s drafts'),
    Code.LANGUAGE_ENGINE_MISSING: Meaning(503, 'no language engine alfred can ask'),
    Code.LANGUAGE_ENGINE_FAILED: Meaning(502, 'the language engine failed'),
    Code.PREVIEWS_BUSY: Meaning(503, 'no preview slot came free in time'),
    Code.MAIL_NOT_CONFIGURED: Meaning(503, 'no mail is set up on this server'),
    Code.MAIL_NOT_QUEUED: Meaning(503, 'the broker would not take the mail'),
}


class Refusal(HTTPException):
    """A refusal that says why in a code as well as in words: answered as
    `{"detail", "code"}` (`answer_refusal`), with its code's status.

    Still an HTTPException, with a string `detail`, so code that catches or
    inspects one sees what it always saw.
    """

    def __init__(self, code: Code, detail: str, headers: Optional[dict] = None):
        code = Code(code)
        super().__init__(
            status_code=REFUSALS[code].status, detail=detail, headers=headers
        )
        self.code = code

    def again(self) -> 'Refusal':
        """A new refusal saying the same, to raise in place of a shared one
        (see `utils.bucket.fresh`)."""
        return Refusal(self.code, self.detail, headers=self.headers)

    def body(self) -> dict:
        return {'detail': self.detail, 'code': self.code.value}


async def answer_refusal(request, exc: Refusal) -> JSONResponse:
    return JSONResponse(exc.body(), status_code=exc.status_code, headers=exc.headers)


def install(app) -> None:
    """Answer every `Refusal` `app` raises with its code beside its detail."""
    app.add_exception_handler(Refusal, answer_refusal)


# The server's own code for an update that would grow a document past its size.
BSON_OBJECT_TOO_LARGE = 10334


def document_too_large(exc: BaseException) -> bool:
    """Whether `exc` is the database refusing a document for its size: before
    it is sent (`DocumentTooLarge`), or by the server, for an update that
    would grow the stored document past it (`WriteError` BSON_OBJECT_TOO_LARGE)."""
    return isinstance(exc, DocumentTooLarge) or (
        isinstance(exc, WriteError) and exc.code == BSON_OBJECT_TOO_LARGE
    )


@asynccontextmanager
async def written(what: str):
    """Around a write to a project's document. One the database would not
    take for its size is refused `project_too_large`, the sentence naming
    `what` was being written and the size, in the database's words. Nothing
    counts what a project carries; its document is what bounds it."""
    try:
        yield
    except (DocumentTooLarge, WriteError) as exc:
        if not document_too_large(exc):
            raise
        raise Refusal(
            Code.PROJECT_TOO_LARGE,
            f"The project's document with these {what} would be larger than "
            f'the database holds: {exc}',
        ) from exc
