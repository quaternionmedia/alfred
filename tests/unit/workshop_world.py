"""One job in the workshop, as the hub says it, for the watcher's tests.

Written from the shapes in apothecary's docs/surfaces.md and read off its code
(apothecary/jobs.py, apothecary/routes/pictures.py, apothecary/routes/
surfaces.py), not recorded from a running hub: a `GET /surfaces/jobs` answers
`{"snapshot": {"jobs": [...]}}`, a job's change carries the job as its body, a
picture's `taken_at` is its file's time. Nothing here needs apothecary
running, and nothing is on the network: `StubHub` answers from memory where
`utils.workshop.transport()` would reach it.

The job: a print on `garage`'s printer, 20:00 to 20:30, seen at
its stages by the watcher's reads (`SAMPLES`), with pictures before, during
and after it, one without a time, one from another site's camera and one
upload no camera took.
"""

from datetime import datetime, timezone

JOB_ID = '20261116T200000.000-dev_ttyUSB0'
SITE = 'garage'


def at(clock: str, day: int = 16) -> str:
    """`20:05:30` on 2026-11-`day`, as the hub writes a time."""
    hours, minutes, *seconds = (int(part) for part in clock.split(':'))
    return datetime(
        2026, 11, day, hours, minutes, seconds[0] if seconds else 0, tzinfo=timezone.utc
    ).isoformat()


def job(
    stage='starting',
    progress=0.0,
    outcome='running',
    finished=None,
    job_id=JOB_ID,
    stages=None,
):
    """A job as the hub's `jobs` surface carries it (jobs.py's `JobFacts`);
    with `stages`, (clock, stage) pairs, the hub's own list of them
    (`detail.stages`, devices.py's `PrintJob._detail`)."""
    made = {
        'id': job_id,
        'kind': 'print',
        'machine': {
            'kind': 'printer',
            'port': '/dev/ttyUSB0',
            'identity': None,
            'path': 'printer_1',
        },
        'site': SITE,
        'part': {'path': 'bracket', 'name': 'bracket', 'registered': False},
        'input': {'name': 'bracket.gcode', 'size': 1024, 'sha256': None},
        'started_at': at('20:00:00'),
        'finished_at': finished,
        'outcome': outcome,
        'reason': None,
        'progress': progress,
        'detail': {'sent': int(progress * 1000), 'total': 1000, 'stage': stage},
    }
    if stages is not None:
        made['detail']['stages'] = [{'stage': s, 'from': at(c)} for c, s in stages]
    return made


# What the watcher's reads of the hub saw, and when: (clock, stage, progress).
SAMPLES = [
    ('20:00:00', 'starting', 0.0),
    ('20:00:10', 'heating', 0.0),
    ('20:03:00', 'printing', 0.05),
    ('20:10:00', 'printing', 0.35),
    ('20:20:00', 'printing', 0.7),
    ('20:29:00', 'finishing', 0.99),
]
ENDED_AT = at('20:30:00')

# The stages a hub that lists them says of a print, each from when it began (the
# lines in flight: G28, M109, G29, the first layer the slicer marks, the rest).
HUB_STAGES = [
    ('20:00:00', 'starting'),
    ('20:00:05', 'homing'),
    ('20:00:40', 'heating'),
    ('20:02:30', 'probing'),
    ('20:03:10', 'first layer'),
    ('20:06:00', 'printing'),
    ('20:29:10', 'finishing'),
]


def ended(outcome='done'):
    return job(outcome, 1.0, outcome, ENDED_AT)


def picture(clock, name=None, camera='camera_1', site=SITE, kept='capture', taken=True):
    """A picture as `GET /photos/pictures` lists it (pictures.py's `_entry`)."""
    stamp = clock.replace(':', '')
    name = name or f'20261116T{stamp}.000-{site}--{camera}.png'
    return {
        'name': name,
        'path': f'captures/{name}' if kept == 'capture' else f'uploads/{name}',
        'size': 2048,
        'taken_at': at(clock) if taken else None,
        'captured': kept == 'capture',
        'kept': kept,
        'camera': {'site': site, 'name': camera} if camera else None,
    }


PICTURES = [
    picture('19:55:00'),  # before the job
    picture('20:02:00'),  # heating
    picture('20:05:00'),  # printing, 5 %
    picture('20:12:00'),  # printing, 35 %
    picture('20:21:00'),  # printing, 70 %: nine minutes after the last
    picture('20:29:30'),  # finishing
    picture('20:40:00'),  # after the job
    picture('20:00:00', name='no-time.png', taken=False),  # no time known
    picture('20:06:00', camera='camera_9', site='shed'),  # another site's camera
    picture('20:15:00', name='bench-upload.jpg', camera=None, kept='upload'),
]


def recording(clock, seconds=60.0, camera='camera_1', job_id=JOB_ID, site=SITE):
    """A segment as `GET /photos/recordings` lists it (recordings.py's `entry`)."""
    stamp = clock.replace(':', '')
    return {
        'path': f'captures/20261116T{stamp}.000-{site}--{camera}.webm',
        'media': 'video',
        'source': {'site': site, 'kind': 'camera', 'name': camera},
        'job': job_id,
        'started_at': at(clock),
        'seconds': seconds,
        'size': 7_000_000,
        'type': 'video/webm',
        'kept_by': 'apothecary',
    }


# camera_1 recorded the job a minute at a time from half a minute in, until 20:10:30,
# and again from 20:20 to the end; camera_2 one minute while it printed; and a
# segment of another job, at the same time on another machine.
RECORDINGS = (
    [recording(f'20:{m:02d}:30') for m in range(10)]
    + [recording(f'20:{m:02d}:00') for m in range(20, 30)]
    + [recording('20:05:00', camera='camera_2')]
    + [recording('20:06:00', job_id='20261116T195900.000-dev_ttyUSB1')]
)


def change(seq, surface, key, body, when):
    """One `change` frame, as routes/surfaces.py's `_frame` writes it."""
    import json

    data = {
        'format': 'apothecary.surface-change/1',
        'seq': seq,
        'surface': surface,
        'frame': 'none',
        'key': key,
        'at': at(when),
        'body': body,
    }
    return f'id: {seq}\nevent: change\ndata: {json.dumps(data)}\n\n'


# A stream as the hub sends it: what it follows, a job beginning, a picture
# kept, a comment, a reader that fell behind, the job ending.
STREAM = (
    'event: surfaces\ndata: {"following": ["jobs", "pictures"]}\n\n'
    + change(41, 'jobs', JOB_ID, job(), '20:00:00')
    + change(42, 'pictures', PICTURES[1]['path'], {'kept': PICTURES[1]}, '20:02:00')
    + ': still here\n\n'
    + 'event: missed\ndata: {"missed": 3}\n\n'
    + change(47, 'jobs', JOB_ID, ended(), '20:30:00')
)


# What a hub that says a job's stage changes on its stream sends: each stage as
# it changes, and progress between, the job as the body.
STAGE_STREAM = (
    'event: surfaces\ndata: {"following": ["jobs"]}\n\n'
    + change(1, 'jobs', JOB_ID, job('starting', 0.0), '20:00:00')
    + change(2, 'jobs', JOB_ID, job('heating', 0.0), '20:00:10')
    + change(3, 'jobs', JOB_ID, job('printing', 0.05), '20:03:00')
    + change(4, 'jobs', JOB_ID, job('printing', 0.35), '20:10:00')
    + change(5, 'jobs', JOB_ID, job('printing', 0.7), '20:20:00')
    + change(6, 'jobs', JOB_ID, job('finishing', 0.99), '20:29:00')
    + change(7, 'jobs', JOB_ID, ended(), '20:30:00')
)


class StubHub:
    """The hub, from memory: answers `request` and `stream` as `HttpTransport`
    does, and keeps every request it was asked."""

    def __init__(self):
        self.jobs = []
        self.pictures = []
        self.recordings = None  # None: a hub that keeps no recordings answers 404
        self.recordings_reply = None  # (status, body): the recordings answer this
        self.observed = []
        self.stream_text = STREAM
        self.observe_status = 201
        self.token = None  # when set, an observation must carry it
        self.headers = []
        self.sent_with = []
        self.observe_detail = 'no'
        self.requests = []
        self.posted = []

    def request(self, method, path, params=None, body=None, headers=None):
        self.requests.append((method, path, dict(params or {})))
        self.sent_with.append((method, dict(headers or {})))
        if method == 'POST':
            self.headers.append(dict(headers or {}))
            if (
                self.token
                and (headers or {}).get('Authorization') != f'Bearer {self.token}'
            ):
                return 401, {'detail': 'a member token is needed'}
            self.posted.append(body)
            if self.observe_status == 201:
                return 201, {'format': 'apothecary.contributed/1', **body}
            return self.observe_status, {'detail': self.observe_detail}
        if path == '/surfaces':
            return 200, {
                'format': 'apothecary.surfaces/1',
                'frames': {},
                'surfaces': [],
            }
        key = {
            '/surfaces/jobs': ('jobs', self.jobs),
            '/surfaces/pictures': ('pictures', self.pictures),
            '/surfaces/contributed': ('observations', self.observed),
        }.get(path)
        if path == '/surfaces/recordings' and self.recordings_reply is not None:
            return self.recordings_reply
        if path == '/surfaces/recordings' and self.recordings is not None:
            key = ('recordings', self.recordings)
        if key is None:
            return 404, {'detail': f'no surface is called {path!r}'}
        return 200, {'surface': path.rsplit('/', 1)[1], 'snapshot': {key[0]: key[1]}}

    def stream(self, path, params=None):
        self.requests.append(('GET', path, dict(params or {})))
        yield from self.stream_text.splitlines()


class MemoryStore:
    """The record collection, in a dict: what `RecordStore` does against
    MongoDB, with the merge it makes (`workshop_store.merged`) and nothing
    else. `down` makes every call fail, as a database that is down does."""

    def __init__(self):
        self.documents = {}
        self.down = False
        self.saves = 0

    def load(self):
        if self.down:
            raise ConnectionError('the database is down')
        return [dict(d) for d in self.documents.values()]

    def said(self, job_id):
        if self.down:
            raise ConnectionError('the database is down')
        said = (self.documents.get(job_id) or {}).get('said')
        return dict(said) if isinstance(said, dict) else None

    def save(self, record, said=None):
        from alfred.core.utils.workshop_store import merged

        if self.down:
            raise ConnectionError('the database is down')
        self.saves += 1
        self.documents[record.id] = merged(self.documents.get(record.id), record, said)
