"""The watcher: what alfred keeps of the workshop, and what it says back.

Driven against the stand-in hub with no clock but the one the tests hand it:
a job's reads, the recorded stream, a picture kept and forgotten, and the
observation said once -- refused, failed, or already said.
"""

import threading
from datetime import timedelta

import pytest

from alfred import config
from alfred.core.utils import workshop, workshop_watch
from alfred.core.utils.workshop_record import JobRecord, parse_time, stages
from alfred.core.utils.workshop_watch import ATTEMPTS, GRACE_SECONDS, REVISIONS, Watcher
from tests.unit.workshop_world import (
    ENDED_AT,
    HUB_STAGES,
    JOB_ID,
    PICTURES,
    RECORDINGS,
    SAMPLES,
    STREAM,
    MemoryStore,
    StubHub,
    at,
    change,
    ended,
    job,
    picture,
    recording,
)

URL = 'http://127.0.0.1:6283'


@pytest.fixture
def hub(monkeypatch):
    stub = StubHub()
    monkeypatch.setattr(config, 'WORKSHOP_URL', URL)
    monkeypatch.setattr(config, 'WORKSHOP_POLL', 0.01)
    monkeypatch.setattr(workshop, 'transport', lambda: stub)
    return stub


def events(text=STREAM):
    return [workshop.interpret(f) for f in workshop.parse(text.splitlines())]


def a_job_watched_to_its_end(watcher):
    """The recorded session: the begin heard on the stream, the stages read as
    the job ran, the picture kept and the end heard on the stream."""
    begin, kept, _comment, missed, end = events()[1:]
    watcher.apply(begin)
    for clock, stage, progress in SAMPLES:
        watcher.take_jobs([job(stage, progress)], parse_time(at(clock)))
    watcher.apply(kept)
    watcher.apply(missed)
    watcher.take_pictures(PICTURES)
    watcher.apply(end)


class TestWhatIsSeen:
    def test_the_recorded_session_makes_the_record_of_the_job(self):
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        record = watcher.record(JOB_ID)
        assert (record.outcome, record.finished_at.isoformat()) == ('done', ENDED_AT)
        assert record.watched and record.site == 'garage'
        assert [s.stage for s in record.samples][-1] == 'done'

    def test_a_missed_is_counted_and_asks_for_the_pictures_again(self):
        watcher = Watcher()
        watcher.apply(workshop.Missed(3))
        assert (watcher.missed, watcher.stale) == (3, True)
        watcher.take_pictures([])
        assert watcher.stale is False

    def test_a_picture_kept_is_added_and_one_forgotten_is_dropped(self):
        watcher = Watcher()
        watcher.take_pictures(PICTURES[:2])
        new = picture('20:07:00')
        watcher.apply(workshop.Change(1, 'pictures', new['path'], None, {'kept': new}))
        assert watcher.pictures[0] == new and len(watcher.pictures) == 3
        watcher.apply(workshop.Change(2, 'pictures', None, None, {'kept': new}))
        assert len(watcher.pictures) == 3  # kept again: not twice
        watcher.apply(
            workshop.Change(
                3, 'pictures', new['path'], None, {'forgotten': [new['path']]}
            )
        )
        assert new not in watcher.pictures and len(watcher.pictures) == 2

    def test_a_pile_gathered_is_read_again_rather_than_guessed_at(self):
        watcher = Watcher()
        watcher.apply(workshop.Change(1, 'pictures', None, None, {'looked': 4}))
        assert watcher.stale

    def test_what_is_not_an_event_is_counted_and_a_comment_is_nothing(self):
        watcher = Watcher()
        watcher.apply(workshop.Unreadable('no'))
        watcher.apply(workshop.Comment('still here'))
        assert (watcher.unreadable, watcher.last_event_at) == (1, None)

    def test_a_change_to_a_surface_it_does_not_follow_is_let_go(self):
        watcher = Watcher()
        watcher.apply(workshop.Change(1, 'lighting', None, None, {'id': 'x'}))
        watcher.apply(workshop.Change(2, 'jobs', None, None, 'not a job'))
        assert watcher.records == {} and watcher.pictures == []

    def test_only_the_newest_jobs_are_kept(self, monkeypatch):
        monkeypatch.setattr(workshop_watch, 'JOBS_MOST', 3)
        watcher = Watcher()
        watcher.take_jobs(
            [job(job_id=f'j{n}') | {'started_at': at(f'1{n}:00:00')} for n in range(6)]
        )
        assert sorted(watcher.records) == ['j3', 'j4', 'j5']

    def test_the_state_lists_the_running_job_first_then_the_newest(self):
        watcher = Watcher()
        watcher.take_jobs(
            [
                ended() | {'id': 'old', 'started_at': at('18:00:00')},
                job(job_id='live') | {'started_at': at('08:00:00')},
            ]
        )
        watcher.take_jobs([ended() | {'id': 'newer', 'started_at': at('19:00:00')}])
        assert [j['id'] for j in watcher.state()['jobs']] == ['live', 'newer', 'old']


class TestSayingWhatWasFound:
    def say(self, hub):
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        watcher.say_finished()
        return watcher

    def test_one_observation_per_finished_job_about_the_jobs_surface(self, hub):
        watcher = self.say(hub)
        [posted] = hub.posted
        assert (posted['by'], posted['surface'], posted['frame'], posted['key']) == (
            'alfred',
            'jobs',
            'none',
            JOB_ID,
        )
        assert posted['at'] == ENDED_AT
        assert posted['body']['format'] == 'alfred.job-report/1'
        assert watcher.reports[JOB_ID]['state'] == 'posted'

    def test_the_body_is_the_summary_of_stages_pictures_and_gaps(self, hub):
        self.say(hub)
        body = hub.posted[0]['body']
        assert [(s['stage'], s['seconds'], s['pictures']) for s in body['stages']] == [
            ('starting', 10.0, 0),
            ('heating', 170.0, 1),
            ('printing', 1560.0, 4),
            ('finishing', 60.0, 1),
        ]
        assert body['pictures']['during'] == 6 and body['gaps']
        assert len(str(body).encode()) < workshop.BODY_MOST

    def test_it_is_said_once_however_many_times_the_loop_comes_round(self, hub):
        watcher = self.say(hub)
        watcher.say_finished()
        watcher.say_finished()
        assert len(hub.posted) == 1

    def test_a_job_still_running_is_not_reported(self, hub):
        watcher = Watcher()
        watcher.take_jobs([job('printing', 0.4)], parse_time(at('20:10:00')))
        watcher.say_finished()
        assert hub.posted == []

    def test_a_job_first_met_already_ended_has_nothing_to_say(self, hub):
        watcher = Watcher()
        watcher.take_jobs([ended()])
        watcher.say_finished()
        assert hub.posted == [] and watcher.reports == {}

    def test_one_whose_stages_the_hub_lists_is_still_not_said(self, hub):
        # A hub that lists a job's stages tells of them for every job it lists:
        # alfred reports only the jobs it saw run, not the hub's history.
        watcher = Watcher()
        done = ended()
        done['detail']['stages'] = [{'stage': s, 'from': at(c)} for c, s in HUB_STAGES]
        watcher.take_jobs([done])
        watcher.say_finished()
        assert hub.posted == [] and watcher.reports == {}
        assert watcher.record(JOB_ID).stages_known

    @pytest.mark.parametrize('status', [403, 404, 422])
    def test_a_refusal_is_kept_with_why_and_not_tried_again(self, hub, status):
        hub.observe_status = status
        watcher = self.say(hub)
        watcher.say_finished()
        watcher.say_finished()
        assert len(hub.posted) == 1
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['status']) == ('refused', status)
        assert 'no' in said['why']
        assert watcher.state()['reports'][JOB_ID]['state'] == 'refused'

    def test_the_member_table_is_named_when_alfred_is_not_in_it(self, hub):
        hub.observe_status = 403
        assert (
            "member table does not name 'alfred'"
            in self.say(hub).reports[JOB_ID]['why']
        )

    def test_a_failure_is_tried_a_few_times_and_then_given_up_on(self, hub):
        hub.observe_status = 500
        watcher = self.say(hub)
        for _ in range(5):
            watcher.say_finished()
        assert len(hub.posted) == ATTEMPTS
        assert watcher.reports[JOB_ID]['state'] == 'gave_up'

    def test_one_that_arrives_after_a_failure_is_posted(self, hub):
        hub.observe_status = 500
        watcher = self.say(hub)
        hub.observe_status = 201
        watcher.say_finished()
        assert watcher.reports[JOB_ID]['state'] == 'posted' and len(hub.posted) == 2

    def test_what_alfred_said_before_a_restart_is_not_said_again(self, hub):
        hub.observed = [{'key': JOB_ID}, {'key': None}]
        watcher = Watcher()
        watcher.learn_what_was_said()
        a_job_watched_to_its_end(watcher)
        watcher.say_finished()
        assert hub.posted == [] and watcher.reports[JOB_ID]['earlier'] is True

    def test_a_report_larger_than_the_hub_keeps_is_trimmed_to_fit(
        self, hub, monkeypatch
    ):
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        many = [picture(f'20:{m:02d}:{s:02d}') for m in range(30) for s in (0, 20, 40)]
        watcher.take_pictures(many)
        monkeypatch.setattr(workshop, 'BODY_MOST', 1500)
        watcher.say_finished()
        assert watcher.reports[JOB_ID]['state'] == 'posted'
        assert len(str(hub.posted[0]['body']).encode()) < 2000


class TestTheLoop:
    def test_a_cycle_reads_then_follows_then_asks_for_nothing_else(self, hub):
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        hub.stream_text = ': still here\n\n'
        watcher = Watcher()
        watcher.cycle()
        assert [(m, p) for m, p, _ in hub.requests] == [
            ('GET', '/surfaces/jobs'),
            ('GET', '/surfaces/pictures'),
            ('GET', '/surfaces/recordings'),
            ('GET', '/surfaces/events'),
        ]
        state = watcher.state()
        assert (state['reachable'], state['last_error'], state['following']) == (
            True,
            None,
            False,
        )
        assert state['pictures_known'] == len(PICTURES)

    def test_a_cycle_that_sees_a_job_end_says_what_it_found(self, hub):
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        watcher = Watcher()
        watcher.cycle()  # the stream says the job ended
        assert watcher.record(JOB_ID).outcome == 'done'
        assert [(m, p) for m, p, _ in hub.requests][-1] == (
            'POST',
            '/surfaces/contributed',
        )

    def test_a_cycle_never_sends_a_machine_command(self, hub):
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        Watcher().cycle()
        assert {p for _, p, _ in hub.requests} <= {
            '/surfaces/jobs',
            '/surfaces/pictures',
            '/surfaces/recordings',
            '/surfaces/events',
            '/surfaces/contributed',
        }

    def test_a_hub_that_does_not_answer_is_noted_and_waited_for_longer_each_time(
        self, hub, monkeypatch
    ):
        class Down:
            def request(self, *args, **kwargs):
                raise ConnectionError('connection refused')

        class Stop:
            def __init__(self):
                self.waits = []

            def is_set(self):
                return len(self.waits) >= 3

            def wait(self, seconds):
                self.waits.append(seconds)

        monkeypatch.setattr(workshop, 'transport', Down)
        monkeypatch.setattr(config, 'WORKSHOP_POLL', 2)
        stop, watcher = Stop(), Watcher()
        watcher.run(stop)
        assert stop.waits == [4, 8, 16]
        state = watcher.state()
        assert (
            state['reachable'] is False and 'connection refused' in state['last_error']
        )

    def test_a_fault_of_alfred_s_own_is_noted_and_the_watching_goes_on(
        self, hub, monkeypatch
    ):
        class Stop:
            def __init__(self):
                self.waits = []

            def is_set(self):
                return len(self.waits) >= 3

            def wait(self, seconds):
                self.waits.append(seconds)

        def broken():
            raise TypeError('unsupported format string passed to NoneType.__format__')

        monkeypatch.setattr(config, 'WORKSHOP_POLL', 2)
        stop, watcher = Stop(), Watcher()
        monkeypatch.setattr(watcher, 'cycle', broken)
        watcher.run(stop)
        # It is waited out as a hub's failure is, and never ends the loop.
        assert stop.waits == [4, 8, 16]
        state = watcher.state()
        assert state['last_error'] == (
            "alfred's watcher failed: TypeError: unsupported format string passed "
            'to NoneType.__format__'
        )
        # It is no word on the hub: what was last read of it stands, and the faults in
        # a row are counted, so a page can say the watching has stopped.
        assert state['reachable'] is None
        assert state['faults'] == 3

    def test_with_no_hub_the_loop_ends_at_once_and_says_why(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        watcher = Watcher()
        watcher.run(threading.Event())
        assert 'ALFRED_WORKSHOP_URL' in watcher.state()['last_error']
        assert watcher.state()['configured'] is False

    def test_it_is_not_started_without_a_hub(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        before = threading.active_count()
        assert workshop_watch.start() is False
        assert threading.active_count() == before

    def test_the_state_of_a_new_watcher_says_it_has_seen_nothing(self, hub):
        state = Watcher().state()
        assert (state['reachable'], state['jobs'], state['reports']) == (None, [], {})
        assert state['hub'] == URL and state['problem'] is None


class TestStageEvents:
    """A hub that says a stage change on its stream needs no timer: the record
    rests on its events, and a hub that does not still has the reads."""

    def watcher_told(self, text):
        watcher = Watcher()
        for event in events(text):
            watcher.apply(event)
        return watcher

    def test_the_stages_rest_on_the_events_with_nothing_read(self):
        from tests.unit.workshop_world import STAGE_STREAM

        record = self.watcher_told(STAGE_STREAM).record(JOB_ID)
        spans = stages(record)
        assert [(s['stage'], s['seconds'], s['basis']) for s in spans] == [
            ('starting', 10.0, 'events'),
            ('heating', 170.0, 'events'),
            ('printing', 1560.0, 'events'),
            ('finishing', 60.0, 'events'),
        ]
        assert record.summary()['reads'] == 0

    def test_progress_the_hub_says_between_stages_is_kept_without_a_new_stage(self):
        from tests.unit.workshop_world import STAGE_STREAM

        record = self.watcher_told(STAGE_STREAM).record(JOB_ID)
        printing = stages(record)[2]
        assert printing['reads'] == 3 and printing['unwatched_seconds'] == 540.0

    def test_with_only_begin_and_end_on_the_stream_the_reads_fill_the_rest(self):
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        assert [(s['stage'], s['basis']) for s in stages(watcher.record(JOB_ID))] == [
            ('starting', 'events'),
            ('heating', 'reads'),
            ('printing', 'reads'),
            ('finishing', 'reads'),
        ]

    def test_a_read_does_not_displace_what_the_hub_said(self):
        from tests.unit.workshop_world import STAGE_STREAM

        watcher = self.watcher_told(STAGE_STREAM.split('id: 4')[0])
        watcher.take_jobs([job('printing', 0.05)], parse_time(at('20:03:04')))
        assert stages(watcher.record(JOB_ID))[-1]['basis'] == 'events'

    def test_the_report_said_to_the_hub_carries_the_basis(self, hub):
        from tests.unit.workshop_world import STAGE_STREAM

        watcher = self.watcher_told(STAGE_STREAM)
        watcher.take_pictures(PICTURES)
        watcher.say_finished()
        assert {s['basis'] for s in hub.posted[0]['body']['stages']} == {'events'}


class TestTheTokenAndTheState:
    SECRET = 'sekret-token-value'

    def test_a_401_is_kept_with_its_status_and_reason_and_not_tried_again(
        self, hub, monkeypatch
    ):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', None)
        hub.token = self.SECRET
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        watcher.say_finished()
        watcher.say_finished()
        assert len(hub.headers) == 1  # said once, refused, not said again
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['status']) == ('refused', 401)
        assert 'ALFRED_WORKSHOP_TOKEN' in said['why']

    def test_the_secret_is_in_no_state_the_routes_answer(self, hub, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', self.SECRET)
        hub.token = 'a-different-secret'
        hub.observe_detail = f'not {self.SECRET}'
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        watcher.say_finished()
        assert self.SECRET not in repr(watcher.state())


class TestRecordings:
    """The hub's recordings: read and followed where the hub keeps them, and
    nothing asked of a hub that keeps none."""

    def test_a_hub_with_recordings_is_read_and_followed_for_them(self, hub):
        hub.jobs, hub.pictures, hub.recordings = [job('printing', 0.5)], [], RECORDINGS
        hub.stream_text = ': still here\n\n'
        watcher = Watcher()
        watcher.cycle()
        followed = [q for m, p, q in hub.requests if p == '/surfaces/events'][0]
        assert followed['names'] == 'jobs,pictures,recordings'
        assert watcher.state()['recordings_known'] == len(RECORDINGS)
        assert sum(t.kind == 'recording' for t in watcher.things()) == len(RECORDINGS)

    def test_a_hub_that_keeps_none_is_followed_without_them_and_is_no_fault(self, hub):
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        hub.stream_text = ': still here\n\n'
        watcher = Watcher()
        watcher.cycle()
        followed = [q for m, p, q in hub.requests if p == '/surfaces/events'][0]
        assert followed['names'] == 'jobs,pictures'
        state = watcher.state()
        assert (state['recordings_known'], state['reachable'], state['last_error']) == (
            None,
            True,
            None,
        )

    @pytest.mark.parametrize(
        'reply',
        [
            (500, {'detail': 'it broke'}),
            (403, {'detail': 'not for you'}),
            (200, {'surface': 'recordings', 'snapshot': {'recordings': 'nonsense'}}),
        ],
        ids=['a-500', 'another-4xx', 'a-malformed-snapshot'],
    )
    def test_recordings_that_do_not_read_leave_the_rest_of_the_cycle_whole(
        self, hub, reply
    ):
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        hub.recordings_reply = reply
        watcher = Watcher()
        watcher.take_recordings(RECORDINGS[:2])  # as they were last read
        watcher.cycle()  # the stream says the job ended
        followed = [q for m, p, q in hub.requests if p == '/surfaces/events'][0]
        assert followed['names'] == 'jobs,pictures'
        # The jobs were taken, the stream followed and the ended job said.
        assert watcher.record(JOB_ID).outcome == 'done'
        assert [p['key'] for p in hub.posted] == [JOB_ID]
        state = watcher.state()
        assert (state['reachable'], state['last_error']) == (True, None)
        assert state['recordings_error'] and state['recordings_known'] == 2
        # The next read that answers takes them, and the note goes.
        hub.recordings_reply, hub.recordings = None, RECORDINGS
        watcher.cycle()
        state = watcher.state()
        assert state['recordings_error'] is None
        assert state['recordings_known'] == len(RECORDINGS)

    def test_a_segment_kept_is_added_and_one_forgotten_is_dropped(self):
        watcher = Watcher()
        watcher.take_recordings(RECORDINGS[:2])
        kept = recording('20:15:00')
        text = (
            'event: surfaces\ndata: {"following": ["recordings"]}\n\n'
            + change(1, 'recordings', kept['path'], {'kept': kept}, '20:16:00')
            + change(
                2,
                'recordings',
                RECORDINGS[0]['path'],
                {'forgotten': [RECORDINGS[0]['path']]},
                '20:16:01',
            )
        )
        for event in events(text):
            watcher.apply(event)
        assert [r['path'] for r in watcher.recordings] == [
            kept['path'],
            RECORDINGS[1]['path'],
        ]

    def test_a_segment_with_no_length_is_said_and_the_loop_goes_on(self, hub):
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        hub.recordings = [recording('20:05:00', seconds=0.0)]
        watcher = Watcher()
        watcher.cycle()  # the stream says the job ended
        said = hub.posted[0]['body']['said']
        assert said == (
            'camera_1 kept 1 segment of it, which cannot be measured against the '
            'job; 6 pictures taken during it.'
        )
        assert watcher.reports[JOB_ID]['state'] == 'posted'

    def test_a_report_that_cannot_be_made_is_kept_failed_and_the_rest_are_said(
        self, hub, monkeypatch
    ):
        other = '20261116T200000.000-dev_ttyUSB1'
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        watcher.take_jobs([job('printing', 0.5, job_id=other)], parse_time(at('20:01')))
        watcher.take_jobs(
            [job('done', 1.0, 'done', ENDED_AT, job_id=other)], parse_time(ENDED_AT)
        )
        made = workshop_watch.report

        def report(record, things, *args, **kwargs):
            if record.id == JOB_ID:
                raise TypeError('no')
            return made(record, things, *args, **kwargs)

        monkeypatch.setattr(workshop_watch, 'report', report)
        for _ in range(ATTEMPTS):
            watcher.say_finished()
        assert [p['key'] for p in hub.posted] == [other]
        assert watcher.reports[JOB_ID] == {
            'state': 'gave_up',
            'why': "alfred could not make the job's report: TypeError: no",
            'attempts': ATTEMPTS,
            'at': watcher.reports[JOB_ID]['at'],
        }

    def test_the_report_said_to_the_hub_carries_what_was_recorded(self, hub):
        watcher = Watcher()
        a_job_watched_to_its_end(watcher)
        watcher.take_recordings(RECORDINGS)
        watcher.say_finished()
        said = hub.posted[0]['body']
        assert said['recordings']['segments'] == len(RECORDINGS) - 1
        assert said['recordings']['seconds'] == 1200.0

    def a_clock(self, seconds_after_the_end):
        """A clock that stands where it is set: `seconds_after_the_end` of the job."""
        now = [parse_time(ENDED_AT)]

        def set_to(seconds):
            now[0] = parse_time(ENDED_AT) + timedelta(seconds=seconds)

        set_to(seconds_after_the_end)
        return (lambda: now[0]), set_to

    def test_the_report_waits_for_the_last_segment_where_the_hub_keeps_them(self, hub):
        clock, set_to = self.a_clock(2)
        watcher = Watcher(clock=clock)
        a_job_watched_to_its_end(watcher)
        last = recording('20:29:00')  # 20:29 to the end: kept after it
        watcher.take_recordings([r for r in RECORDINGS if r['path'] != last['path']])
        watcher.say_finished()
        assert hub.posted == [] and JOB_ID not in watcher.reports
        # The page keeps its last segment at its next read of the board.
        watcher.take_recordings(RECORDINGS)
        set_to(GRACE_SECONDS)
        watcher.say_finished()
        [posted] = hub.posted
        assert posted['body']['recordings']['segments'] == len(RECORDINGS) - 1
        assert posted['body']['recordings']['seconds'] == 1200.0
        assert watcher.reports[JOB_ID]['segments'] == len(RECORDINGS) - 1

    def test_a_hub_that_keeps_no_recordings_is_not_waited_for(self, hub):
        clock, _ = self.a_clock(1)
        watcher = Watcher(clock=clock)
        a_job_watched_to_its_end(watcher)
        watcher.say_finished()
        [posted] = hub.posted
        # What its recordings cover is not known, which is not nothing.
        assert posted['body']['recordings'] is None
        assert posted['body']['said'] == (
            'The hub keeps no recordings; 6 pictures taken during it.'
        )
        assert 'segments' not in watcher.reports[JOB_ID]

    def test_segments_kept_after_the_report_say_it_again_a_few_times_at_most(self, hub):
        clock, _ = self.a_clock(GRACE_SECONDS)
        watcher = Watcher(clock=clock)
        a_job_watched_to_its_end(watcher)
        watcher.take_recordings(RECORDINGS[:3])
        watcher.say_finished()
        watcher.say_finished()  # nothing new: nothing said
        assert len(hub.posted) == 1
        late = [recording(f'20:{m:02d}:00', camera='camera_3') for m in range(20, 30)]
        for one in late:
            watcher.take_recordings(watcher.recordings + [one])
            watcher.say_finished()
        # Each newer observation of the job counts what it now has, and it is
        # said again REVISIONS times, however many arrive.
        assert len(hub.posted) == 1 + REVISIONS
        assert [p['body']['recordings']['segments'] for p in hub.posted] == [3, 4, 5]
        assert {p['key'] for p in hub.posted} == {JOB_ID}
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['segments'], said['revisions']) == (
            'posted',
            5,
            REVISIONS,
        )
        # Another job's segment is no reason to say this one again.
        watcher.take_recordings(watcher.recordings + [RECORDINGS[-1]])
        assert watcher.finished() == []

    def test_what_alfred_said_before_a_restart_is_not_said_again_for_segments(
        self, hub
    ):
        hub.observed = [{'key': JOB_ID, 'by': 'alfred', 'surface': 'jobs'}]
        watcher = Watcher()
        watcher.learn_what_was_said()
        a_job_watched_to_its_end(watcher)
        watcher.take_recordings(RECORDINGS)
        watcher.say_finished()
        assert hub.posted == []


class TestWhatIsSaidAcrossProcesses:
    """What was said of a job, and each try to say it again, is kept in the store
    and read back by every process: a try that fails is counted to its end, and a
    late segment makes one newer observation, whichever process says it."""

    @staticmethod
    def clock():
        return parse_time(ENDED_AT) + timedelta(hours=1)

    def watched(self, store):
        watcher = Watcher(self.clock, store)
        a_job_watched_to_its_end(watcher)
        watcher.take_recordings(RECORDINGS[:3])
        return watcher

    def cycle(self, watcher, recordings):
        watcher.restore()
        watcher.take_recordings(list(recordings))
        watcher.say_finished()
        watcher.persist()

    def test_two_processes_say_a_late_segment_once(self, hub):
        store = MemoryStore()
        one, two = self.watched(store), self.watched(store)
        self.cycle(one, RECORDINGS[:3])
        self.cycle(two, RECORDINGS[:3])
        assert len(hub.posted) == 1
        late = RECORDINGS[:3] + [recording('20:29:30', camera='camera_3')]
        self.cycle(one, late)
        self.cycle(two, late)
        assert len(hub.posted) == 2
        for watcher in (one, two):
            said = watcher.reports[JOB_ID]
            assert (said['state'], said['revisions'], said['segments']) == (
                'posted',
                1,
                4,
            )

    def test_two_processes_each_ending_its_cycle_say_each_late_segment_once(self, hub):
        # Both read the store as their cycles start and say as they end, one after
        # the other: the second reads what the first said just before it says it.
        store = MemoryStore()
        one, two = self.watched(store), self.watched(store)
        self.cycle(one, RECORDINGS[:3])
        two.restore()
        late = RECORDINGS[:3]
        for camera in ('camera_3', 'camera_4'):
            late = late + [recording('20:29:30', camera=camera)]
            one.restore()
            two.restore()
            for watcher in (one, two):
                watcher.take_recordings(list(late))
                watcher.say_finished()
                watcher.persist()
        assert len(hub.posted) == 1 + 2
        for watcher in (one, two):
            said = watcher.reports[JOB_ID]
            assert (said['state'], said['revisions'], said['segments']) == (
                'posted',
                2,
                5,
            )

    def test_a_try_to_say_it_again_that_is_refused_keeps_the_report_the_hub_holds(
        self, hub
    ):
        store = MemoryStore()
        watcher = self.watched(store)
        self.cycle(watcher, RECORDINGS[:3])
        hub.observe_status = 422
        one_late = RECORDINGS[:3] + [recording('20:29:30', camera='camera_3')]
        self.cycle(watcher, one_late)
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['revisions']) == ('refused', 1)
        assert said['held'] == {'revisions': 0, 'segments': 3}
        # Another process reads the same: refused, and what the hub holds.
        other = Watcher(self.clock, store)
        other.restore()
        assert other.reports[JOB_ID]['held'] == {'revisions': 0, 'segments': 3}
        # A segment later still is said again, as the hub holds a report of the job.
        hub.observe_status = 201
        self.cycle(watcher, one_late + [recording('20:29:45', camera='camera_4')])
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['revisions'], said['held']) == (
            'posted',
            2,
            {'revisions': 2, 'segments': 5},
        )
        assert len(hub.posted) == 3

    def test_after_a_restart_a_late_segment_says_it_again(self, hub):
        store = MemoryStore()
        self.cycle(self.watched(store), RECORDINGS[:3])
        hub.observed = [{'key': JOB_ID, 'by': 'alfred', 'surface': 'jobs'}]
        restarted = Watcher(self.clock, store)
        restarted.learn_what_was_said()
        restarted.restore()
        self.cycle(restarted, RECORDINGS[:3])
        assert len(hub.posted) == 1  # said once, not again for the restart
        self.cycle(
            restarted, RECORDINGS[:3] + [recording('20:29:30', camera='camera_3')]
        )
        assert len(hub.posted) == 2
        assert restarted.reports[JOB_ID]['revisions'] == 1

    def test_a_try_to_say_it_again_that_fails_is_given_up_on(self, hub):
        store = MemoryStore()
        watcher = self.watched(store)
        self.cycle(watcher, RECORDINGS[:3])
        late = RECORDINGS[:3] + [recording('20:29:30', camera='camera_3')]
        hub.observe_status = 503
        for _ in range(2 * ATTEMPTS):
            self.cycle(watcher, late)
        # The first report, then ATTEMPTS tries to say it again, and no more.
        assert len(hub.posted) == 1 + ATTEMPTS
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['attempts'], said['revisions']) == (
            'gave_up',
            ATTEMPTS,
            1,
        )
        assert store.documents[JOB_ID]['said']['state'] == 'gave_up'

    def test_a_report_that_cannot_be_made_is_given_up_on_across_restores(
        self, hub, monkeypatch
    ):
        store = MemoryStore()
        watcher = self.watched(store)
        self.cycle(watcher, RECORDINGS[:3])

        def broken(*args, **kwargs):
            raise TypeError('no')

        monkeypatch.setattr(workshop_watch, 'report', broken)
        late = RECORDINGS[:3] + [recording('20:29:30', camera='camera_3')]
        for _ in range(2 * ATTEMPTS):
            self.cycle(watcher, late)
        said = watcher.reports[JOB_ID]
        assert (said['state'], said['attempts']) == ('gave_up', ATTEMPTS)


class TestRecordingsThatNeverRead:
    """A hub whose recordings have failed to read since alfred started is not one
    that keeps none: its job's report waits as for recordings, says they could not
    be read, and is said again once they read."""

    def test_the_report_waits_says_so_and_is_said_again_once_they_read(self, hub):
        now = [parse_time(ENDED_AT) + timedelta(seconds=5)]
        hub.jobs, hub.pictures = [job('printing', 0.5)], PICTURES
        hub.recordings_reply = (500, {'detail': 'it broke'})
        watcher = Watcher(lambda: now[0])
        watcher.cycle()  # the stream says the job ended, five seconds ago
        assert watcher.recordings is None and watcher.recordings_unread()
        assert hub.posted == []  # waited for, as recordings are
        now[0] = parse_time(ENDED_AT) + timedelta(seconds=GRACE_SECONDS + 1)
        watcher.say_finished()
        [first] = hub.posted
        assert first['body']['recordings'] is None
        assert 'it broke' in first['body']['recordings_unread']
        assert first['body']['said'] == (
            "The hub's recordings could not be read; 6 pictures taken during it."
        )
        # They read: what they hold is said, as a newer observation of the job.
        hub.recordings_reply, hub.recordings = None, RECORDINGS
        watcher.cycle()
        assert len(hub.posted) == 2
        again = hub.posted[1]['body']
        assert again['recordings']['segments'] == len(RECORDINGS) - 1
        assert again['recordings_unread'] is None
        assert watcher.reports[JOB_ID]['revisions'] == 1


class TestOneThingAlfredCannotTake:
    """A job, or a stored record, that alfred cannot take is left out and counted:
    the rest are taken, and the watching goes on."""

    def test_a_job_it_cannot_take_is_left_out_and_the_rest_are_taken(self, monkeypatch):
        other = '20261116T200000.000-dev_ttyUSB1'
        real = JobRecord.see

        def see(record, job_, *args, **kwargs):
            if record.id == JOB_ID:
                raise TypeError('no')
            return real(record, job_, *args, **kwargs)

        monkeypatch.setattr(JobRecord, 'see', see)
        watcher = Watcher()
        watcher.take_jobs([job('printing', 0.5), job('printing', 0.5, job_id=other)])
        assert watcher.record(JOB_ID) is None and watcher.record(other) is not None
        assert watcher.state()['jobs_not_taken'] == 1

    def test_a_job_it_cannot_take_each_cycle_is_one_job_logged_once(
        self, monkeypatch, caplog
    ):
        real = JobRecord.see

        def see(record, job_, *args, **kwargs):
            if record.id == JOB_ID:
                raise TypeError('no')
            return real(record, job_, *args, **kwargs)

        monkeypatch.setattr(JobRecord, 'see', see)
        watcher = Watcher()
        for _ in range(5):
            watcher.take_jobs([job('printing', 0.5)])
        assert watcher.state()['jobs_not_taken'] == 1
        assert (
            len([r for r in caplog.records if 'could not be taken' in r.message]) == 1
        )
        # Taken at last, it is no longer counted.
        monkeypatch.setattr(JobRecord, 'see', real)
        watcher.take_jobs([job('printing', 0.6)])
        assert watcher.state()['jobs_not_taken'] == 0

    def test_a_stored_record_it_cannot_read_is_left_out_and_the_rest_are_read(
        self, monkeypatch
    ):
        store = MemoryStore()
        first = Watcher(store=store)
        a_job_watched_to_its_end(first)
        first.take_jobs([job('printing', 0.5, job_id='another')])
        first.persist()
        real = JobRecord.from_dict

        def from_dict(doc):
            if doc.get('job_id') == JOB_ID:
                raise ValueError('no')
            return real(doc)

        monkeypatch.setattr(JobRecord, 'from_dict', staticmethod(from_dict))
        second = Watcher(store=store)
        second.restore()
        assert second.record('another') is not None and second.record(JOB_ID) is None
        state = second.state()
        assert state['store_error'] == '1 stored record could not be read'
        assert state['jobs_not_taken'] == 1
