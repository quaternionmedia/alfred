"""The record of a job: what the hub said of it, lined up against the pictures.

Pure: times and metadata only. Nothing here reads a file, asks the hub or
touches a media library; `utils.workshop_watch` hands it what it was told and
`routes.workshop` hands the answer on.

**What a job's record holds.** The hub's `jobs` surface says that a job began
and that it ended, with its times; between those it says only where the job
stands when somebody reads it (`detail.stage`, `progress`). So a stage is known
by the reads alfred made while the job ran: a `Sample` is one read, and a
stage's span runs from the first read that showed it to the first read that
showed another. How far to trust a span is said with it (`unwatched_seconds`:
the time after the last read that showed the stage, and before the next
reading), not smoothed over. A job alfred was not watching has no samples
between its begin and its end, and says so (`watched` is false).

**What a picture's time is.** The hub gives each picture a `taken_at`, which is
its file's time: when a camera's frame was kept, which is when it was taken,
and for a picture someone uploaded, when it was put there, which may not be.
That distinction is the entry's `time_basis`. A picture with no readable time
is placed nowhere: `position` is `unknown`, and it comes last. A time is never
made up for one.

**What the timeline says** is which picture or clip stands at which stage of
the job at the time it carries: the stage and progress of the latest read at
or before that time. It is a step, not an interpolation, and `progress_as_of`
is the time of the read it came from.
"""

import json
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import pairwise
from typing import Any, Callable, Dict, Iterable, List, Optional

TIMELINE_FORMAT = 'alfred.job-timeline/1'
REPORT_FORMAT = 'alfred.job-report/1'

# Where a job ended: not stages, so no span of their own.
TERMINAL = ('done', 'cancelled', 'failed')

# Reads kept of one job; past it the middle ones are thinned.
SAMPLES_MOST = 4000

# A report's stages and gaps, at most, before the hub's 16 KB are in question.
STAGES_MOST = 200
GAPS_MOST = 50

# A stretch of a job with no picture, longer than this, is a gap.
GAP_SECONDS = 60.0

# What a reader is told, so nobody has to know the fold to read the record.
NOTE = (
    "What the record shows of what the hub and its cameras gave alfred: stages "
    "as alfred's reads of the hub saw them, pictures by their file times. It "
    'says nothing about how the print went.'
)


def parse_time(value) -> Optional[datetime]:
    """An ISO 8601 time with its zone, or None. A time with no zone cannot be
    set beside the others, so it is not one."""
    if not isinstance(value, str):
        return None
    try:
        when = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return when if when.tzinfo is not None else None


def shown(when: Optional[datetime]) -> Optional[str]:
    return when.astimezone(timezone.utc).isoformat() if when else None


def seconds_between(later: Optional[datetime], earlier: Optional[datetime]):
    if later is None or earlier is None:
        return None
    return round((later - earlier).total_seconds(), 3)


@dataclass(frozen=True)
class Sample:
    """One read of a running job (or its end): when, which stage, how far."""

    at: datetime
    stage: Optional[str]
    progress: Optional[float]
    # How alfred came to know it: 'reads' (alfred asked the hub's jobs, at its
    # own clock) or 'events' (the hub said it on its stream, at its own).
    source: str = 'reads'


def _stage_of(job: dict) -> Optional[str]:
    detail = job.get('detail')
    stage = detail.get('stage') if isinstance(detail, dict) else None
    return stage if isinstance(stage, str) else None


def _progress_of(job: dict) -> Optional[float]:
    progress = job.get('progress')
    if isinstance(progress, bool) or not isinstance(progress, (int, float)):
        return None
    return float(progress)


@dataclass
class JobRecord:
    """One job as alfred has seen it: the hub's facts, and the reads made."""

    id: str
    kind: Optional[str] = None
    site: Optional[str] = None
    machine: Optional[str] = None
    part: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    outcome: str = 'running'
    reason: Optional[str] = None
    samples: List[Sample] = field(default_factory=list)

    @property
    def running(self) -> bool:
        return self.outcome == 'running'

    def see(self, job: dict, seen_at: datetime, source: str = 'reads') -> None:
        """Take what the hub says of this job, as it stood at `seen_at`: its
        facts, and a read of it, said `source`. A job that has ended is a final
        read, at the time it ended; its stage is how it ended."""
        machine, part = job.get('machine'), job.get('part')
        self.kind = job.get('kind') if isinstance(job.get('kind'), str) else self.kind
        self.site = job.get('site') if isinstance(job.get('site'), str) else self.site
        if isinstance(machine, dict):
            self.machine = machine.get('path') or machine.get('port') or self.machine
        if isinstance(part, dict):
            self.part = part.get('name') or part.get('path') or self.part
        self.started_at = parse_time(job.get('started_at')) or self.started_at
        outcome = job.get('outcome')
        if isinstance(outcome, str):
            self.outcome = outcome
        reason = job.get('reason')
        self.reason = reason if isinstance(reason, str) else self.reason
        if self.running:
            stage = _stage_of(job)
            if stage is None:
                # A change that says no stage (a hub that does not yet) keeps
                # the stage last known: progress is still progress.
                last = [s for s in self.samples if s.stage not in TERMINAL]
                if not last:
                    return
                stage = last[-1].stage
            self._read(Sample(seen_at, stage, _progress_of(job), source))
            return
        self.finished_at = (
            parse_time(job.get('finished_at')) or self.finished_at or seen_at
        )
        self._read(
            Sample(self.finished_at, self.outcome, _progress_of(job), source),
            final=True,
        )

    def _read(self, sample: Sample, final=False) -> None:
        if final:
            self.samples = [s for s in self.samples if s.stage not in TERMINAL]
        elif self.samples and (self.samples[-1].stage, self.samples[-1].progress) == (
            sample.stage,
            sample.progress,
        ):
            # Nothing new. The hub's own word on when it was so is better than
            # alfred's read of it, and replaces it.
            last = self.samples[-1]
            if sample.source == 'events' and last.source == 'reads':
                self.samples[-1] = Sample(
                    min(last.at, sample.at), sample.stage, sample.progress, 'events'
                )
            return
        self.samples.append(sample)
        self.samples.sort(key=lambda s: s.at)
        if len(self.samples) > SAMPLES_MOST:
            del self.samples[1:-1:2]

    def merge(self, other: 'JobRecord') -> None:
        """Take what another copy of this job's record (another process's,
        read from the store) knows: the facts it has and this lacks, and every
        read of its that this has not got."""
        for name in ('kind', 'site', 'machine', 'part', 'reason'):
            if getattr(self, name) is None:
                setattr(self, name, getattr(other, name))
        self.started_at = self.started_at or other.started_at
        if self.running and not other.running:
            self.outcome, self.finished_at = other.outcome, other.finished_at
        have = {(s.at, s.stage, s.progress) for s in self.samples}
        self.samples += [
            s for s in other.samples if (s.at, s.stage, s.progress) not in have
        ]
        if not self.running:
            terminal = [s for s in self.samples if s.stage in TERMINAL]
            self.samples = [s for s in self.samples if s.stage not in TERMINAL]
            self.samples += terminal[-1:]
        self.samples.sort(key=lambda s: s.at)
        if len(self.samples) > SAMPLES_MOST:
            del self.samples[1:-1:2]

    def to_dict(self) -> Dict[str, Any]:
        """The record as it is stored (models/workshop.py)."""
        return {
            'job_id': self.id,
            'kind': self.kind,
            'site': self.site,
            'machine': self.machine,
            'part': self.part,
            'started_at': self.started_at,
            'finished_at': self.finished_at,
            'outcome': self.outcome,
            'reason': self.reason,
            'samples': [
                {
                    'at': s.at,
                    'stage': s.stage,
                    'progress': s.progress,
                    'source': s.source,
                }
                for s in self.samples
            ],
        }

    @classmethod
    def from_dict(cls, doc: Dict[str, Any]) -> Optional['JobRecord']:
        """A stored record, or None for one that is not. A time stored with no
        zone was stored as UTC, as MongoDB does."""

        def when(value):
            if isinstance(value, datetime):
                return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            return parse_time(value)

        if not isinstance(doc, dict) or not isinstance(doc.get('job_id'), str):
            return None
        record = cls(doc['job_id'])
        for name in ('kind', 'site', 'machine', 'part', 'reason'):
            value = doc.get(name)
            setattr(record, name, value if isinstance(value, str) else None)
        record.started_at, record.finished_at = when(doc.get('started_at')), when(
            doc.get('finished_at')
        )
        outcome = doc.get('outcome')
        record.outcome = outcome if isinstance(outcome, str) else 'running'
        for item in doc.get('samples') or ():
            at = when(item.get('at')) if isinstance(item, dict) else None
            if at is None:
                continue
            stage, progress = item.get('stage'), item.get('progress')
            record.samples.append(
                Sample(
                    at,
                    stage if isinstance(stage, str) else None,
                    float(progress) if isinstance(progress, (int, float)) else None,
                    'events' if item.get('source') == 'events' else 'reads',
                )
            )
        record.samples.sort(key=lambda s: s.at)
        return record

    @property
    def watched(self) -> bool:
        """Whether any read was made while it ran, beyond its begin and end."""
        return len([s for s in self.samples if s.stage not in TERMINAL]) > 1

    def summary(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'kind': self.kind,
            'site': self.site,
            'machine': self.machine,
            'part': self.part,
            'started_at': shown(self.started_at),
            'finished_at': shown(self.finished_at),
            'outcome': self.outcome,
            'reason': self.reason,
            'running': self.running,
            'seconds': seconds_between(self.finished_at, self.started_at),
            'watched': self.watched,
            'reads': len([s for s in self.samples if s.source == 'reads']),
            'events': len([s for s in self.samples if s.source == 'events']),
        }


# --- stages -----------------------------------------------------------------


def stages(record: JobRecord) -> List[Dict[str, Any]]:
    """The job's stages in order, each from the first read that showed it to
    the first read that showed another (or to the end of the job).

    `stage` is None for time nobody read: the start of a job alfred came to
    late, or a whole job it was not watching. `seconds` is None while the last
    stage is still running. `unwatched_seconds` is how long after the last
    read that showed the stage it stayed in question.
    """
    reads = [s for s in record.samples if s.stage not in TERMINAL]
    runs: List[List[Sample]] = []
    for sample in reads:
        if runs and runs[-1][0].stage == sample.stage:
            runs[-1].append(sample)
        else:
            runs.append([sample])
    spans = []
    first = runs[0][0].at if runs else record.finished_at
    # Time nobody read: before the first read, or all of a job not watched.
    if record.started_at and first and (first - record.started_at).total_seconds() > 1:
        spans.append(
            {
                'stage': None,
                'from': record.started_at,
                'last_seen': None,
                'until': first,
                'reads': 0,
                'basis': None,
            }
        )
    for index, run in enumerate(runs):
        later = runs[index + 1][0].at if index + 1 < len(runs) else record.finished_at
        spans.append(
            {
                'stage': run[0].stage,
                'from': run[0].at,
                'last_seen': run[-1].at,
                'until': later,
                'reads': len(run),
                'basis': 'events' if run[0].source == 'events' else 'reads',
            }
        )
    out = []
    for span in spans:
        out.append(
            {
                'stage': span['stage'],
                'from': shown(span['from']),
                'until': shown(span['until']),
                'seconds': seconds_between(span['until'], span['from']),
                'unwatched_seconds': seconds_between(span['until'], span['last_seen']),
                'reads': span['reads'],
                'basis': span['basis'],
                '_from': span['from'],
            }
        )
    return out


def _progress_at(record: JobRecord, when: datetime):
    """The latest read at or before `when`: (progress, the read's time)."""
    reads = [s for s in record.samples if s.progress is not None]
    times = [s.at for s in reads]
    index = bisect_right(times, when) - 1
    if index < 0:
        return None, None
    return reads[index].progress, reads[index].at


# --- what is shown ----------------------------------------------------------


@dataclass(frozen=True)
class Shown:
    """A picture or a clip, with the time it carries, if any."""

    kind: str  # 'picture' or 'clip'
    name: str
    path: Optional[str]
    at: Optional[datetime]
    time_basis: Optional[str]
    source: str
    camera: Optional[Dict[str, str]] = None
    duration: Optional[float] = None


def pictures_from(listed: Iterable[dict]) -> List[Shown]:
    """The hub's `pictures` surface as things shown. A kept camera frame's time
    is when it was taken; any other picture's is its file's."""
    found = []
    for item in listed:
        if not isinstance(item, dict):
            continue
        name = item.get('name') if isinstance(item.get('name'), str) else None
        path = item.get('path') if isinstance(item.get('path'), str) else None
        if name is None and path is None:
            continue
        camera = item.get('camera')
        camera = (
            {'site': camera.get('site'), 'name': camera.get('name')}
            if isinstance(camera, dict)
            else None
        )
        when = parse_time(item.get('taken_at'))
        found.append(
            Shown(
                kind='picture',
                name=name or path,
                path=path,
                at=when,
                time_basis=(
                    None
                    if when is None
                    else 'captured' if item.get('kept') == 'capture' else 'filed'
                ),
                source='apothecary.pictures',
                camera=camera,
            )
        )
    return found


def clip_from_file(name: str, modified: datetime, duration: Optional[float]) -> Shown:
    """One of alfred's own library files as a thing shown. The library knows a
    file's length and its modification time, never when it was filmed, so that
    time is what it carries, as `file_modified`."""
    return Shown(
        'clip', name, name, modified, 'file_modified', 'alfred.library', None, duration
    )


def _position(record: JobRecord, when: Optional[datetime]) -> str:
    if when is None or record.started_at is None:
        return 'unknown'
    if when < record.started_at:
        return 'before'
    if record.finished_at is not None and when > record.finished_at:
        return 'after'
    return 'during'


def timeline(record: JobRecord, things: Iterable[Shown]) -> Dict[str, Any]:
    """The job's timeline: every picture and clip, in time order, with the
    stage and progress it stands at, and where it falls against the job.

    Pictures from another site's camera are left out and counted; a picture no
    camera took is kept, and says so by having no camera.
    """
    spans = stages(record)
    froms = [span['_from'] for span in spans]
    entries = []
    other_site = 0
    for thing in things:
        camera_site = thing.camera.get('site') if thing.camera else None
        if record.site and camera_site and camera_site != record.site:
            other_site += 1
            continue
        position = _position(record, thing.at)
        entry = {
            'kind': thing.kind,
            'name': thing.name,
            'path': thing.path,
            'source': thing.source,
            'camera': thing.camera,
            'at': shown(thing.at),
            'time_basis': thing.time_basis,
            'position': position,
            'offset_seconds': seconds_between(thing.at, record.started_at),
            'duration': thing.duration,
            'stage': None,
            'stage_index': None,
            'progress': None,
            'progress_as_of': None,
        }
        if position == 'during' and spans:
            index = max(bisect_right(froms, thing.at) - 1, 0)
            entry['stage'] = spans[index]['stage']
            entry['stage_index'] = index
            progress, as_of = _progress_at(record, thing.at)
            entry['progress'], entry['progress_as_of'] = progress, shown(as_of)
        entries.append(
            (
                thing.at is None,
                thing.at or datetime.min.replace(tzinfo=timezone.utc),
                thing.name,
                entry,
            )
        )
    entries.sort(key=lambda e: e[:3])
    ordered = [e[3] for e in entries]
    counts = {
        position: sum(1 for e in ordered if e['position'] == position)
        for position in ('before', 'during', 'after', 'unknown')
    }
    counts['excluded_other_site'] = other_site
    basis = time_basis([e for e in ordered if e['position'] == 'during'])
    return {
        'format': TIMELINE_FORMAT,
        'job': record.summary(),
        'stages': [_without_private(span) for span in spans],
        'entries': ordered,
        'counts': counts,
        'time_basis': basis,
        'notes': _notes(record, counts, basis),
    }


def time_basis(entries: List[dict]) -> Dict[str, int]:
    """How many of `entries` rest on each kind of time: `captured` (a camera's
    frame, kept when it was taken), `filed` (a picture put there by a person:
    when it was filed) and `file_modified` (a library file: when it was last
    written). The line-up is only as good as these."""
    return {
        basis: sum(1 for e in entries if e['time_basis'] == basis)
        for basis in ('captured', 'filed', 'file_modified')
    }


def _without_private(span: dict) -> dict:
    return {k: v for k, v in span.items() if not k.startswith('_')}


def _notes(
    record: JobRecord, counts: Dict[str, int], basis: Dict[str, int]
) -> List[str]:
    notes = [NOTE]
    if record.started_at is None:
        notes.append(
            'The hub gave no start time for this job, so nothing is placed against it.'
        )
    if not record.watched:
        notes.append(
            'alfred was not reading this job while it ran, so its stages between '
            'begin and end are not known.'
        )
    if counts['unknown']:
        notes.append(f"{counts['unknown']} had no time and are placed nowhere.")
    if counts['before'] or counts['after']:
        notes.append(
            f"{counts['before']} fall before the job and {counts['after']} after it, "
            'and are not counted in it.'
        )
    filed = basis['filed'] + basis['file_modified']
    if filed:
        notes.append(
            f"{filed} of the {sum(basis.values())} in the job rest on a file's "
            'time, not on when a camera took them.'
        )
    if record.running:
        notes.append('The job is still running: its last stage has no end yet.')
    return notes


# --- the report -------------------------------------------------------------


def report(
    record: JobRecord, things: Iterable[Shown], gap_seconds: float = GAP_SECONDS
) -> Dict[str, Any]:
    """The job's report: its stages with their durations and the pictures at
    each, the counts of pictures, and the stretches of the job nobody took a
    picture of."""
    lined = timeline(record, things)
    during = [e for e in lined['entries'] if e['position'] == 'during']
    per_stage = [dict(span, pictures=0) for span in lined['stages']]
    for entry in during:
        if entry['stage_index'] is not None:
            per_stage[entry['stage_index']]['pictures'] += 1
    gaps = _gaps(record, during, gap_seconds)
    return {
        'format': REPORT_FORMAT,
        'job': lined['job'],
        'stages': per_stage[:STAGES_MOST],
        'stages_total': len(per_stage),
        'pictures': lined['counts'],
        'time_basis': lined['time_basis'],
        'gap_seconds': gap_seconds,
        'gaps': gaps[:GAPS_MOST],
        'gaps_total': len(gaps),
        'notes': lined['notes'],
    }


def _gaps(record: JobRecord, during: List[dict], limit: float) -> List[dict]:
    """The stretches of the job, over `limit` seconds, with no picture: from
    the start to the first, between two, and from the last to the end."""
    if record.started_at is None:
        return []
    marks = [(record.started_at, None)] + [
        (parse_time(e['at']), e['name']) for e in during
    ]
    if record.finished_at is not None:
        marks.append((record.finished_at, None))
    found = []
    for (start, after), (end, before) in pairwise(marks):
        length = (end - start).total_seconds()
        if length > limit:
            found.append(
                {
                    'from': shown(start),
                    'until': shown(end),
                    'seconds': round(length, 3),
                    'after_picture': after,
                    'before_picture': before,
                }
            )
    return found


TIMELAPSE_FORMAT = 'alfred.job-timelapse/1'

# How long each picture of a timelapse is shown, in seconds, unless asked.
SECONDS_EACH = 0.5


def timelapse(
    timeline_entries: List[dict],
    picture_url: Callable[[str], str],
    seconds_each: float = SECONDS_EACH,
) -> Dict[str, Any]:
    """An edit alfred's project model holds, made from a timeline: one image
    clip for each picture taken *during* the job, in time order, each shown
    `seconds_each` seconds after the one before. `picture_url` says where a
    picture (by its `path` at the hub) can be fetched from.

    It names media and times, nothing more: no file is opened and nothing is
    encoded here. The pictures stay where the hub keeps them; a render fetches
    each from the URL (a remote media host the server must allow).
    """
    pictures = [
        e
        for e in timeline_entries
        if e['kind'] == 'picture' and e['position'] == 'during' and e['path']
    ]
    clips = [
        {
            'type': 'image',
            'name': picture_url(e['path']),
            'start': round(index * seconds_each, 3),
            'duration': seconds_each,
        }
        for index, e in enumerate(pictures)
    ]
    return {
        'format': TIMELAPSE_FORMAT,
        'edl': {'clips': clips},
        'pictures': len(clips),
        'seconds': round(len(clips) * seconds_each, 3),
    }


def fit(body: Dict[str, Any], most: int) -> Dict[str, Any]:
    """`body` trimmed, a gap and then a stage at a time from the end, until it
    is at most `most` bytes as JSON; what was dropped is still counted in its
    `_total`. A body with nothing to trim is returned as it is."""
    body = dict(body)
    while len(json.dumps(body).encode('utf-8')) > most and (
        body['gaps'] or len(body['stages']) > 1
    ):
        if body['gaps']:
            body['gaps'] = body['gaps'][: len(body['gaps']) // 2]
        else:
            body['stages'] = body['stages'][: len(body['stages']) // 2 or 1]
    return body
