"""The workshop: what alfred has watched of a printer's and a router's jobs.

`GET /workshop` is the watcher's state: whether a hub is set, whether it
answers, which jobs it has told of and what alfred said back. `GET
/workshop/jobs/{id}/timeline` lines a job's stages up against the pictures
taken around it, and `GET /workshop/jobs/{id}/report` counts them: stages and
their durations, pictures at each, and the stretches with no picture
(`utils.workshop_record`).

All of it is computed on read from what the watcher holds
(`utils.workshop_watch`): the reads of each job are kept in the database
(`models.workshop`), and an answer is made from them, not stored. Visible to anyone signed in, as
the media library is: the workshop belongs to the server, not to one account.
alfred only reads the hub and says what it found; it sends no machine command.
"""

import os
from datetime import datetime, timezone

from fastapi import APIRouter, Query

from alfred import config

from ..errors import Code, Refusal
from ..utils import workshop, workshop_watch
from ..utils.media import LIBRARY_PREFIX, library_file
from ..utils.workshop_record import GAP_SECONDS, clip_from_file, report, timeline
from .media import describe_library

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
    false` and the reason when no hub is set.
    """
    return workshop_watch.current().state()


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
    """
    watcher, record = watched_job(job_id)
    things = watcher.things() + (library_clips(record) if library else [])
    return report(record, things, gap_seconds)
