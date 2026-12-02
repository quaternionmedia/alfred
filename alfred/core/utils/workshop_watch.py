"""The watcher: what alfred has seen of the workshop, kept in this process.

One `Watcher` holds the jobs the hub has told of (each a `JobRecord`) and the
pictures it lists, and answers the routes from them. The jobs' records are kept
in the database (`utils.workshop_store`) as they change and read back at each
cycle, so a restart keeps the stages alfred saw and every api process holds the
same ones. The pictures are the hub's, listed again at each cycle, and kept
nowhere.

Its loop (`run`, on a daemon thread the api starts where a hub is set and the
settings say to follow it as alfred starts, or `POST /workshop/start` starts):
read the jobs and the pictures; follow the hub's stream for the settings' `poll`
seconds, taking each change as it comes; say what the record of each job that
has ended shows, once; again. Settings kept while it runs wake it (`retune`): a
pause before the next try ends at once, and a stream ends at the hub's next word
(its heartbeat comes every 15 s, if nothing else does), so the next cycle reads
the hub as the settings now stand. Each read of a running job is a sample of its
stage (`workshop_record`). A hub that does not answer is waited for with a
growing pause and noted in the state, not raised.

It reads and it reports. It asks the hub for nothing but surfaces and posts
nothing but an observation per finished job (`workshop.allowed`).

An observation is said once, but for segments of the job that arrive after
it (`REVISIONS`). One the hub refuses -- 403, 404 or 422 -- is not said again,
and the state says why; one that fails to arrive is tried a few times
(`ATTEMPTS`) and then given up on, and the state says so. What alfred already
said to the hub, which it answers, is read when the loop starts, so a restart
does not say a job's report twice.
"""

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from . import workshop, workshop_settings
from .workshop_record import (
    JobRecord,
    fit,
    parse_time,
    pictures_from,
    recordings_from,
    report,
)
from .workshop_store import RecordStore, later

log = logging.getLogger(__name__)

# The longest line a fault is said in, in the state.
WHY_MOST = 300

# Times an observation that did not arrive is tried before it is given up on.
ATTEMPTS = 3

# Jobs kept in memory, newest first.
JOBS_MOST = 200

# The longest the loop waits before asking a hub that is not answering again.
PAUSE_MOST = 120

# How long after a job ends its report waits, in seconds, where the hub keeps
# recordings: the page keeps a camera's last segment at its next read of the board
# after the end, and sends it then.
GRACE_SECONDS = 20

# Times a report is said again after it was posted, when segments of its job
# arrive later still: each a newer observation of the job, read newest first.
REVISIONS = 2


def now() -> datetime:
    return datetime.now(timezone.utc)


def _why(what: str, exc: Exception) -> str:
    """`what`, and the exception's kind and first line, in one line."""
    first = str(exc).splitlines()[0] if str(exc) else ''
    return f'{what}: {type(exc).__name__}{": " + first if first else ""}'[:WHY_MOST]


class Watcher:
    def __init__(self, clock: Callable[[], datetime] = now, store=None):
        self.clock = clock
        # Where records are kept (`workshop_store.RecordStore`), or None: the
        # watcher then keeps them in this process alone.
        self.store = store
        self.store_error: Optional[str] = None
        self.dirty: set = set()
        self.lock = threading.RLock()
        self.records: Dict[str, JobRecord] = {}
        self.pictures: List[dict] = []
        # The hub's recordings, or None from a hub that keeps none.
        self.recordings: Optional[List[dict]] = None
        # Why the hub's recordings did not read at the last cycle, or None.
        self.recordings_error: Optional[str] = None
        self.reports: Dict[str, Dict[str, Any]] = {}
        self.reachable: Optional[bool] = None
        self.last_error: Optional[str] = None
        self.last_read_at: Optional[datetime] = None
        self.last_event_at: Optional[datetime] = None
        self.following = False
        # Set when the settings change, or the watching is stopped: the stream
        # being followed is let go of at its next word, and a pause ends.
        self.wake = threading.Event()
        self.missed = 0
        self.unreadable = 0
        self.stale = False
        # The jobs, by id, whose job or stored record alfred could not take: each
        # left out, the rest taken, and each logged once.
        self.not_taken: set = set()
        # Cycles in a row that ended in a fault of alfred's own; 0 after one that did not.
        self.faults = 0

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

    def take_recordings(self, recordings: Optional[List[dict]]) -> None:
        with self.lock:
            self.recordings = None if recordings is None else list(recordings)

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
        elif event.surface == 'recordings' and isinstance(body, dict):
            kept, gone = body.get('kept'), body.get('forgotten')
            known = self.recordings or []
            if isinstance(kept, dict) and isinstance(kept.get('path'), str):
                self.recordings = [kept] + [
                    r for r in known if r.get('path') != kept['path']
                ]
            elif isinstance(gone, list):
                self.recordings = [r for r in known if r.get('path') not in gone]
            else:
                self.stale = True

    def _see(self, job: dict, seen_at: datetime, source: str = 'reads') -> None:
        record = self.records.get(job['id']) or JobRecord(job['id'])
        try:
            record.see(job, seen_at, source)
        except Exception:  # noqa: BLE001 - one job alfred cannot take, not the watching
            self._not_taken(job['id'], 'job %s could not be taken')
            return
        self.not_taken.discard(job['id'])
        self.records[job['id']] = record
        self.dirty.add(job['id'])

    def _not_taken(self, job_id: str, what: str) -> None:
        """A job left out: logged whole the first time, and counted once."""
        if job_id not in self.not_taken:
            log.exception(what, job_id)
        self.not_taken.add(job_id)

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
        them yet, an attempt to be made again, or segments of theirs kept since
        their report was last tried (`REVISIONS` times at most), where the hub
        holds one of its reports. Where the hub keeps recordings, a job's first
        report waits `GRACE_SECONDS` after its end, by alfred's clock against the
        hub's end, for the segment the page keeps last. A job first met already
        ended has no stages to report and is left alone."""
        now = self.clock()
        with self.lock:
            return [r for r in self.records.values() if self._is_due(r, now)]

    def _is_due(self, record: JobRecord, now: datetime) -> bool:
        if record.running or not record.seen_running:
            return False
        said = self.reports.get(record.id, {})
        if said.get('state') in (None, 'failed'):
            return not self._waiting(record, now)
        return self._recorded_since(record, said)

    def _waiting(self, record: JobRecord, now: datetime) -> bool:
        return (
            (self.recordings is not None or self.recordings_error is not None)
            and record.finished_at is not None
            and (now - record.finished_at).total_seconds() < GRACE_SECONDS
        )

    def _segments_of(self, job_id: str) -> Optional[int]:
        """How many segments of `job_id` the hub lists, or None from a hub that
        keeps none."""
        if self.recordings is None:
            return None
        return sum(1 for r in self.recordings if r.get('job') == job_id)

    @staticmethod
    def _held(said: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The newest of the job's reports the hub holds, `{revisions, segments}`,
        or None: kept apart from the latest try, which may have failed."""
        if isinstance(said.get('held'), dict):
            return said['held']
        if said.get('state') == 'posted':
            return {
                'revisions': said.get('revisions') or 0,
                'segments': said.get('segments'),
            }
        return None

    def _recorded_since(self, record: JobRecord, said: Dict[str, Any]) -> bool:
        """Whether segments of the job arrived after its report was last tried,
        the hub holding one of them, and it may be said again."""
        now = self._segments_of(record.id)
        counted = said.get('segments')
        return (
            self._held(said) is not None
            and said.get('state') in ('posted', 'refused', 'gave_up')
            and isinstance(counted, int)
            and (said.get('revisions') or 0) < REVISIONS
            and now is not None
            and now > counted
        )

    def _still_due(self, record: JobRecord) -> bool:
        """Whether the job is still to be said, by what the store says was said
        of it now: another process may have said it since this one last read.
        A store that does not answer leaves it to this process's own word."""
        if self.store is None:
            return True
        try:
            stored = self.store.said(record.id)
        except Exception:  # noqa: BLE001 - noted at the next persist, as any
            return True
        with self.lock:
            if later(stored, self.reports.get(record.id)):
                self.reports[record.id] = dict(stored)
            return self._is_due(record, self.clock())

    def say_finished(self) -> None:
        """Say what the record of each finished job shows: one observation
        each, kept by the hub or refused with its reason, and a newer one of the
        same job when segments of it arrived after the last was tried. What was
        said of each is read from the store just before, and kept in it at once,
        so two processes say each once."""
        for record in self.finished():
            if not self._still_due(record):
                continue
            prior = self.reports.get(record.id, {})
            again = prior.get('state') not in (None, 'failed')
            tried = 1 if again else prior.get('attempts', 0) + 1
            revisions = (prior.get('revisions') or 0) + (1 if again else 0)
            held = self._held(prior)
            try:
                with self.lock:
                    unread = self.recordings_unread()
                    body = fit(
                        report(
                            record,
                            self.things(),
                            recordings=self.keeps_recordings(),
                            unread=unread,
                        ),
                        workshop.BODY_MOST,
                    )
                    # Recordings that did not read are counted as none, so the first
                    # read that finds any says the report again.
                    segments = 0 if unread else self._segments_of(record.id)
                    when = (
                        record.finished_at.isoformat() if record.finished_at else None
                    )
            except Exception as exc:  # noqa: BLE001 - one job's report, not the loop
                log.exception('the report of job %s could not be made', record.id)
                self._said(
                    record.id,
                    {
                        'state': 'failed' if tried < ATTEMPTS else 'gave_up',
                        'why': _why("alfred could not make the job's report", exc),
                    },
                    tried,
                    prior.get('segments'),
                    revisions,
                    held,
                )
                self.persist()
                continue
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
                held = {'revisions': revisions, 'segments': segments}
            self._said(record.id, outcome, tried, segments, revisions, held)
            self.persist()  # at once: another process reads it before it says the same

    def _said(
        self,
        job_id: str,
        outcome: Dict[str, Any],
        tried: int,
        segments: Optional[int] = None,
        revisions: int = 0,
        held: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Keep what was said of a job: the latest try's outcome, its attempts,
        when, and the segments of the job its report counted, where the hub keeps
        any; how many times it was said again; and the newest report the hub
        holds (`held`), whatever became of a later try."""
        with self.lock:
            said = {**outcome, 'attempts': tried, 'at': self.clock().isoformat()}
            if segments is not None:
                said['segments'] = segments
            if revisions:
                said['revisions'] = revisions
            if held is not None:
                said['held'] = dict(held)
            self.reports[job_id] = said
            self.dirty.add(job_id)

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

    # -- keeping and reading back what was seen ----------------------------------

    def persist(self) -> None:
        """Write each record that changed. A store that fails is noted in the
        state and tried again next time; it never stops the watcher."""
        if self.store is None:
            return
        with self.lock:
            pending = [
                (self.records[i], self.reports.get(i))
                for i in self.dirty
                if i in self.records
            ]
        saved = set()
        try:
            for record, said in pending:
                with self.lock:
                    shot = JobRecord.from_dict(record.to_dict())
                self.store.save(shot, dict(said) if said else None)
                saved.add(record.id)
            error = None
        except Exception as exc:  # noqa: BLE001 - a database that is down
            error = f'{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ""}'.rstrip(
                ': '
            )
        with self.lock:
            self.dirty -= saved
            self.store_error = error

    def restore(self) -> None:
        """Take what the store holds: the jobs seen before a restart and what
        another process saw, and what was said of each."""
        if self.store is None:
            return
        try:
            documents = self.store.load()
        except Exception as exc:  # noqa: BLE001
            with self.lock:
                self.store_error = f'{type(exc).__name__}: could not be read'
            return
        left = 0
        with self.lock:
            for doc in documents:
                try:
                    stored = JobRecord.from_dict(doc)
                    if stored is None:
                        continue
                    mine = self.records.get(stored.id)
                    if mine is None:
                        self.records[stored.id] = stored
                    else:
                        mine.merge(stored)
                except Exception:  # noqa: BLE001 - one record, not the rest
                    self._not_taken(
                        str(doc.get('job_id')),
                        'the stored record of job %s could not be read',
                    )
                    left += 1
                    continue
                # What another process said, or tried to, since this one last
                # looked: taken where it is further on, so this one neither says
                # it again nor counts its own tries from one.
                said = doc.get('said')
                if later(said, self.reports.get(stored.id)):
                    self.reports[stored.id] = dict(said)
            self._trim()
            self.store_error = (
                f"{left} stored record{'' if left == 1 else 's'} could not be read"
                if left
                else None
            )

    # -- one turn of the loop -------------------------------------------------------

    def cycle(self) -> None:
        """Read the jobs, the pictures and the recordings, follow the stream for one poll's
        time, then say what has finished. Raises what the hub's failures are;
        `run` notes them."""
        self.restore()
        jobs = workshop.read_jobs()
        pictures = workshop.read_pictures()
        # The recordings are the hub's to keep or not: a read of them that fails
        # is noted, and the jobs and the pictures are taken and followed without.
        try:
            recordings, recordings_error = workshop.read_recordings(), None
        except workshop.NoWorkshop:
            raise
        except workshop.WorkshopError as exc:
            recordings, recordings_error = None, str(exc)
        with self.lock:
            self.reachable, self.last_error = True, None
            self.last_read_at = self.clock()
            self.recordings_error = recordings_error
        self.take_jobs(jobs)
        self.take_pictures(pictures)
        if recordings_error is None:
            self.take_recordings(recordings)
        # A hub that keeps no recordings would refuse the stream that named them;
        # one whose recordings did not read is followed without them, and they are
        # read again next cycle, as they stood when last read until then.
        names = ('jobs', 'pictures') + (() if recordings is None else ('recordings',))
        try:
            for event in workshop.follow(names, workshop_settings.current().poll):
                # Settings changed, or the watching stopped: what this stream says
                # is read again from the hub as they now stand, so none is lost.
                if self.wake.is_set():
                    break
                self.apply(event)
        finally:
            with self.lock:
                self.following = False
            self.persist()
        self.say_finished()
        self.persist()

    def run(self, stop: threading.Event) -> None:
        """Cycle until `stop`. A hub that fails is noted and waited for; so is a
        fault of alfred's own, which the state names as one, so the watching
        never ends but for `stop` or no hub."""
        failures = 0
        try:
            self.learn_what_was_said()
        except workshop.WorkshopError as exc:
            self.note(exc)
        except Exception as exc:  # noqa: BLE001
            self.broke(exc)
        while not stop.is_set():
            # A wake from before this turn is answered by it: it reads the hub as
            # the settings now stand. Looked at again after, so a stop that came
            # between is not cleared away.
            self.wake.clear()
            if stop.is_set():
                break
            try:
                self.cycle()
                failures = 0
                with self.lock:
                    self.faults = 0
                continue
            except workshop.NoWorkshop as exc:
                self.note(exc)
                return
            except workshop.WorkshopError as exc:
                self.note(exc)
            except Exception as exc:  # noqa: BLE001 - see broke()
                self.broke(exc)
            failures += 1
            stop.wait(min(PAUSE_MOST, workshop_settings.current().poll * 2**failures))

    def note(self, exc: Exception) -> None:
        with self.lock:
            self.reachable, self.last_error = False, str(exc)
            self.following = False

    def broke(self, exc: Exception) -> None:
        """A fault of alfred's own, not the hub's: logged whole, named in the
        state's `last_error`, and the hub's `reachable` left as last read."""
        log.exception('the workshop watcher failed')
        with self.lock:
            self.last_error = _why("alfred's watcher failed", exc)
            self.following = False
            self.faults += 1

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
                'poll_seconds': workshop_settings.current().poll,
                'missed_events': self.missed,
                'unreadable_events': self.unreadable,
                'jobs_not_taken': len(self.not_taken),
                'faults': self.faults,
                'stored': self.store is not None,
                'store_error': self.store_error,
                'pictures_known': len(self.pictures),
                'recordings_known': (
                    None if self.recordings is None else len(self.recordings)
                ),
                'recordings_error': self.recordings_error,
                'jobs': running + rest,
                'reports': {k: dict(v) for k, v in self.reports.items()},
            }

    def record(self, job_id: str) -> Optional[JobRecord]:
        with self.lock:
            return self.records.get(job_id)

    def keeps_recordings(self) -> bool:
        """Whether the hub keeps recordings: it named the surface when last read."""
        with self.lock:
            return self.recordings is not None

    def recordings_unread(self) -> Optional[str]:
        """Why the hub's recordings are not known, where they have never read
        since alfred started (a read that answered and then failed keeps what it
        read); None where they read, or the hub keeps none."""
        with self.lock:
            return self.recordings_error if self.recordings is None else None

    def things(self) -> list:
        """The pictures and the recordings the hub lists, as things shown."""
        with self.lock:
            return pictures_from(self.pictures) + recordings_from(self.recordings or [])


_watcher = Watcher()
_thread: Optional[threading.Thread] = None


class Stop:
    """What the api's watcher runs until: set by `stop()`. A wait on it ends early
    when the watcher is woken (`Watcher.wake`), as `stop()` and `retune()` do, so
    the next try reads the hub as the settings now stand."""

    def __init__(self):
        self.stopped = threading.Event()

    def is_set(self) -> bool:
        return self.stopped.is_set()

    def set(self) -> None:
        self.stopped.set()
        _watcher.wake.set()

    def wait(self, seconds: float) -> bool:
        _watcher.wake.wait(seconds)
        return self.stopped.is_set()


_stop = Stop()
# How long `start` waits for a watcher that is stopping to let go of its stream.
LET_GO_SECONDS = 20


def current() -> Watcher:
    return _watcher


def started() -> bool:
    """Whether the watcher runs and has not been told to stop."""
    return bool(_thread and _thread.is_alive() and not _stop.is_set())


def start() -> bool:
    """Start watching, on a daemon thread, where a hub is set. False where none is,
    or one is already watched. A watcher still letting go of its stream after
    `stop()` is waited for first, for at most `LET_GO_SECONDS`."""
    global _thread
    if workshop.problem() or started():
        return False
    if _thread and _thread.is_alive():
        _thread.join(LET_GO_SECONDS)
        if _thread.is_alive():
            return False
    _stop.stopped.clear()
    _watcher.wake.clear()
    if _watcher.store is None:
        _watcher.store = RecordStore()
    _thread = threading.Thread(
        target=_watcher.run, args=(_stop,), name='workshop-watcher', daemon=True
    )
    _thread.start()
    return True


def start_if_asked() -> bool:
    """Start watching as alfred starts, where the settings say to (`start`)."""
    return workshop_settings.current().start and start()


def stop() -> None:
    """Stop watching: the stream is let go of at the hub's next word, and the
    state says it is not followed from now."""
    _stop.set()
    with _watcher.lock:
        _watcher.following = False


def retune() -> None:
    """The settings changed: a watcher that runs reads the hub as they now stand,
    from the end of its pause or the stream's next word."""
    _watcher.wake.set()


def state() -> Dict[str, Any]:
    """The watcher's state, and whether it is started."""
    return {**_watcher.state(), 'started': started()}
