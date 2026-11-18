"""The watcher: what alfred has seen of the workshop, kept in this process.

One `Watcher` holds the jobs the hub has told of (each a `JobRecord`) and the
pictures it lists, and answers the routes from them; nothing is stored in the
database. A restart forgets what was seen and reads the hub again, which still
has every job's begin, end and outcome and every picture's time, and has lost
only the stages alfred saw between (docs/workshop.md says what keeping them
would add).

Its loop (`run`, on a daemon thread the api starts when a hub is configured):
read the jobs and the pictures; follow the hub's stream for `WORKSHOP_POLL`
seconds, taking each change as it comes; say what the record of each job that
has ended shows, once; again. Each read of a running job is a sample of its
stage (`workshop_record`). A hub that does not answer is waited for with a
growing pause and noted in the state, not raised.

It reads and it reports. It asks the hub for nothing but surfaces and posts
nothing but an observation per finished job (`workshop.allowed`).

An observation is said once. One the hub refuses -- 403, 404 or 422 -- is not
said again, and the state says why; one that fails to arrive is tried a few
times (`ATTEMPTS`) and then given up on, and the state says so. What alfred
already said to the hub, which it answers, is read when the loop starts, so a
restart does not say a job's report twice.
"""

import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from alfred import config

from . import workshop
from .workshop_record import (
    JobRecord,
    fit,
    parse_time,
    pictures_from,
    report,
)

# Times an observation that did not arrive is tried before it is given up on.
ATTEMPTS = 3

# Jobs kept in memory, newest first.
JOBS_MOST = 200

# The longest the loop waits before asking a hub that is not answering again.
PAUSE_MOST = 120


def now() -> datetime:
    return datetime.now(timezone.utc)


class Watcher:
    def __init__(self, clock: Callable[[], datetime] = now):
        self.clock = clock
        self.lock = threading.RLock()
        self.records: Dict[str, JobRecord] = {}
        self.pictures: List[dict] = []
        self.reports: Dict[str, Dict[str, Any]] = {}
        self.reachable: Optional[bool] = None
        self.last_error: Optional[str] = None
        self.last_read_at: Optional[datetime] = None
        self.last_event_at: Optional[datetime] = None
        self.following = False
        self.missed = 0
        self.unreadable = 0
        self.stale = False

    # -- what the hub said ----------------------------------------------------

    def take_jobs(self, jobs: List[dict], seen_at: Optional[datetime] = None) -> None:
        """The hub's jobs as they stand, read at `seen_at`: each is a read of
        its job."""
        seen_at = seen_at or self.clock()
        with self.lock:
            for job in jobs:
                if isinstance(job.get('id'), str):
                    self._see(job, seen_at)
            self._trim()

    def take_pictures(self, pictures: List[dict]) -> None:
        with self.lock:
            self.pictures = list(pictures)
            self.stale = False

    def apply(self, event) -> None:
        """One thing the stream said, read by `workshop.interpret`."""
        with self.lock:
            if isinstance(event, workshop.Following):
                self.following = True
            elif isinstance(event, workshop.Missed):
                self.missed += event.count
                self.stale = True
            elif isinstance(event, workshop.Unreadable):
                self.unreadable += 1
            elif isinstance(event, workshop.Change):
                self.last_event_at = self.clock()
                self._change(event)

    def _change(self, event: 'workshop.Change') -> None:
        body = event.body
        if (
            event.surface == 'jobs'
            and isinstance(body, dict)
            and isinstance(body.get('id'), str)
        ):
            self._see(body, parse_time(event.at) or self.clock(), 'events')
            self._trim()
        elif event.surface == 'pictures' and isinstance(body, dict):
            kept, gone = body.get('kept'), body.get('forgotten')
            if isinstance(kept, dict) and isinstance(kept.get('path'), str):
                self.pictures = [
                    p for p in self.pictures if p.get('path') != kept['path']
                ]
                self.pictures.insert(0, kept)
            elif isinstance(gone, list):
                self.pictures = [p for p in self.pictures if p.get('path') not in gone]
            else:
                # A pile gathered, or a change this does not know: read them again.
                self.stale = True

    def _see(self, job: dict, seen_at: datetime, source: str = 'reads') -> None:
        record = self.records.setdefault(job['id'], JobRecord(job['id']))
        record.see(job, seen_at, source)

    def _trim(self) -> None:
        if len(self.records) <= JOBS_MOST:
            return
        floor = datetime.min.replace(tzinfo=timezone.utc)
        newest = sorted(
            self.records.values(), key=lambda r: r.started_at or floor, reverse=True
        )
        self.records = {r.id: r for r in newest[:JOBS_MOST]}

    # -- saying what was found ---------------------------------------------------

    def finished(self) -> List[JobRecord]:
        """The jobs alfred saw run, and that have ended, with nothing said of
        them yet or an attempt to be made again. A job first met already ended
        has no stages to report and is left alone."""
        with self.lock:
            return [
                r
                for r in self.records.values()
                if not r.running
                and any(
                    s.stage not in ('done', 'cancelled', 'failed') for s in r.samples
                )
                and self.reports.get(r.id, {}).get('state') in (None, 'failed')
            ]

    def say_finished(self) -> None:
        """Say what the record of each finished job shows: one observation
        each, kept by the hub or refused with its reason."""
        for record in self.finished():
            with self.lock:
                body = fit(
                    report(record, pictures_from(self.pictures)), workshop.BODY_MOST
                )
                when = record.finished_at.isoformat() if record.finished_at else None
            tried = self.reports.get(record.id, {}).get('attempts', 0) + 1
            try:
                workshop.observe(at=when, key=record.id, body=body)
            except workshop.WorkshopRefused as exc:
                outcome = {'state': 'refused', 'status': exc.status, 'why': str(exc)}
            except workshop.NoWorkshop:
                return
            except workshop.WorkshopFailed as exc:
                outcome = {
                    'state': 'failed' if tried < ATTEMPTS else 'gave_up',
                    'why': str(exc),
                }
            except ValueError as exc:
                outcome = {'state': 'refused', 'status': None, 'why': str(exc)}
            else:
                outcome = {'state': 'posted'}
            with self.lock:
                self.reports[record.id] = {
                    **outcome,
                    'attempts': tried,
                    'at': self.clock().isoformat(),
                }

    def learn_what_was_said(self) -> None:
        """What alfred already said to the hub is not said again."""
        for item in workshop.read_observed():
            key = item.get('key')
            if isinstance(key, str):
                with self.lock:
                    self.reports.setdefault(
                        key,
                        {'state': 'posted', 'attempts': 0, 'at': None, 'earlier': True},
                    )

    # -- one turn of the loop -------------------------------------------------------

    def cycle(self) -> None:
        """Read the jobs and the pictures, follow the stream for one poll's
        time, then say what has finished. Raises what the hub's failures are;
        `run` notes them."""
        jobs = workshop.read_jobs()
        pictures = workshop.read_pictures()
        with self.lock:
            self.reachable, self.last_error = True, None
            self.last_read_at = self.clock()
        self.take_jobs(jobs)
        self.take_pictures(pictures)
        try:
            for event in workshop.follow(('jobs', 'pictures'), config.WORKSHOP_POLL):
                self.apply(event)
        finally:
            with self.lock:
                self.following = False
        self.say_finished()

    def run(self, stop: threading.Event) -> None:
        failures = 0
        try:
            self.learn_what_was_said()
        except workshop.WorkshopError as exc:
            self.note(exc)
        while not stop.is_set():
            try:
                self.cycle()
                failures = 0
            except workshop.NoWorkshop as exc:
                self.note(exc)
                return
            except workshop.WorkshopError as exc:
                self.note(exc)
                failures += 1
                stop.wait(min(PAUSE_MOST, config.WORKSHOP_POLL * 2**failures))

    def note(self, exc: Exception) -> None:
        with self.lock:
            self.reachable, self.last_error = False, str(exc)
            self.following = False

    # -- what the routes answer ---------------------------------------------------------

    def state(self) -> Dict[str, Any]:
        problem = workshop.problem()
        with self.lock:
            summaries = [r.summary() for r in self.records.values()]
            running = [j for j in summaries if j['running']]
            rest = sorted(
                (j for j in summaries if not j['running']),
                key=lambda s: s['started_at'] or '',
                reverse=True,
            )
            return {
                'configured': bool(workshop.hub_url()),
                'hub': workshop.describe(),
                'problem': problem,
                'reachable': self.reachable,
                'last_error': self.last_error,
                'following': self.following,
                'last_read_at': (
                    self.last_read_at.isoformat() if self.last_read_at else None
                ),
                'last_event_at': (
                    self.last_event_at.isoformat() if self.last_event_at else None
                ),
                'poll_seconds': config.WORKSHOP_POLL,
                'missed_events': self.missed,
                'unreadable_events': self.unreadable,
                'pictures_known': len(self.pictures),
                'jobs': running + rest,
                'reports': {k: dict(v) for k, v in self.reports.items()},
            }

    def record(self, job_id: str) -> Optional[JobRecord]:
        with self.lock:
            return self.records.get(job_id)

    def things(self) -> list:
        """The pictures the hub lists, as things shown."""
        with self.lock:
            return pictures_from(self.pictures)


_watcher = Watcher()
_thread: Optional[threading.Thread] = None
_stop = threading.Event()


def current() -> Watcher:
    return _watcher


def start() -> bool:
    """Start watching, on a daemon thread, when a hub is configured. False
    when there is none or one is already being watched."""
    global _thread
    if workshop.problem() or (_thread and _thread.is_alive()):
        return False
    _stop.clear()
    _thread = threading.Thread(
        target=_watcher.run, args=(_stop,), name='workshop-watcher', daemon=True
    )
    _thread.start()
    return True


def stop() -> None:
    _stop.set()
