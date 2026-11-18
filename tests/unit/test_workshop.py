"""The workshop adapter: alfred's one door to apothecary's hub.

Off when its URL is unset; reads surfaces and the event stream, parsed by a
pure parser; says one observation; and sends nothing else -- not a machine
command, not any other route of the hub. The hub is a stand-in
(`workshop_world.StubHub`) that answers from memory, so none of this needs
apothecary, a network or a database.
"""

import pytest

from alfred import config
from alfred.core.utils import workshop
from tests.unit.workshop_world import (
    JOB_ID,
    PICTURES,
    STREAM,
    StubHub,
    change,
    job,
)

URL = 'http://127.0.0.1:6283'


@pytest.fixture
def hub(monkeypatch):
    stub = StubHub()
    monkeypatch.setattr(config, 'WORKSHOP_URL', URL)
    monkeypatch.setattr(workshop, 'transport', lambda: stub)
    return stub


class TestOffWhenUnset:
    def test_nothing_is_configured_by_default(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        assert 'ALFRED_WORKSHOP_URL' in workshop.problem()
        assert workshop.status() == {
            'configured': False,
            'ok': False,
            'detail': workshop.problem(),
        }

    def test_nothing_is_sent_when_it_is_unset(self, monkeypatch):
        sent = []
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        monkeypatch.setattr(workshop, 'transport', lambda: sent.append(1))
        with pytest.raises(workshop.NoWorkshop):
            workshop.read_jobs()
        with pytest.raises(workshop.NoWorkshop):
            workshop.observe(at='2026-11-16T20:30:00+00:00', key=JOB_ID, body={})
        with pytest.raises(workshop.NoWorkshop):
            list(workshop.follow(['jobs'], 5))
        assert sent == []

    @pytest.mark.parametrize('url', ['ftp://127.0.0.1', '127.0.0.1:6283', 'http://'])
    def test_a_setting_that_is_not_an_http_address_is_a_problem(self, monkeypatch, url):
        monkeypatch.setattr(config, 'WORKSHOP_URL', url)
        assert 'must be an http(s) URL' in workshop.problem()

    def test_the_address_is_shown_without_credentials_or_query(self):
        assert (
            workshop.describe('http://me:pw@127.0.0.1:6283/hub/?x=1')
            == 'http://127.0.0.1:6283/hub'
        )
        assert workshop.describe('http://[::1]:6283') == 'http://[::1]:6283'
        assert workshop.describe(None) is None


class TestParse:
    def lines(self, text):
        return text.splitlines()

    def test_the_recorded_stream_in_order(self):
        frames = list(workshop.parse(self.lines(STREAM)))
        assert [(f.event, f.id) for f in frames] == [
            ('surfaces', None),
            ('change', '41'),
            ('change', '42'),
            ('comment', None),
            ('missed', None),
            ('change', '47'),
        ]
        assert frames[3].comment and frames[3].data == 'still here'

    def test_data_lines_join_and_an_unnamed_event_is_a_message(self):
        [frame] = workshop.parse(['data: a', 'data: b', ''])
        assert (frame.event, frame.data) == ('message', 'a\nb')

    def test_a_value_loses_one_leading_space_only(self):
        [frame] = workshop.parse(['event:x', 'data:  two', ''])
        assert (frame.event, frame.data) == ('x', ' two')

    def test_a_stream_that_ends_inside_an_event_drops_it(self):
        frames = list(workshop.parse(['event: change', 'data: {"a": 1}']))
        assert frames == []

    def test_a_field_it_does_not_know_is_ignored_and_ids_do_not_leak(self):
        frames = list(
            workshop.parse(['retry: 3000', 'id: 7', 'data: {}', '', 'data: {}', ''])
        )
        assert [f.id for f in frames] == ['7', None]

    def test_line_endings_are_not_part_of_a_value(self):
        [frame] = workshop.parse(['event: missed\r', 'data: {"missed": 2}\r', '\r'])
        assert (frame.event, frame.data) == ('missed', '{"missed": 2}')


class TestInterpret:
    def read(self, text):
        return [workshop.interpret(f) for f in workshop.parse(text.splitlines())]

    def test_the_recorded_stream_is_read(self):
        read = self.read(STREAM)
        assert read[0] == workshop.Following(('jobs', 'pictures'))
        assert (read[1].seq, read[1].surface, read[1].key) == (41, 'jobs', JOB_ID)
        assert read[1].body['outcome'] == 'running'
        assert read[3] == workshop.Comment('still here')
        assert read[4] == workshop.Missed(3)
        assert read[5].body['outcome'] == 'done'

    @pytest.mark.parametrize(
        'text,why',
        [
            ('event: change\ndata: nope\n\n', 'not JSON'),
            ('event: change\ndata: [1]\n\n', 'not an object'),
            (
                'event: change\ndata: {"seq": 1, "surface": "jobs"}\n\n',
                'not apothecary',
            ),
            ('event: missed\ndata: {"missed": "many"}\n\n', 'no count'),
            ('event: surfaces\ndata: {"following": 4}\n\n', 'no list'),
            ('event: dance\ndata: {}\n\n', 'does not know: dance'),
        ],
    )
    def test_what_is_not_an_event_says_why_and_never_raises(self, text, why):
        [read] = self.read(text)
        assert isinstance(read, workshop.Unreadable) and why in read.why

    def test_a_change_without_a_key_or_time_still_reads(self):
        [read] = self.read(
            change(9, 'pictures', None, {'forgotten': ['a.png']}, '20:00:00')
        )
        assert read.key is None and read.body == {'forgotten': ['a.png']}


class TestReading:
    def test_the_jobs_and_the_pictures(self, hub):
        hub.jobs = [job()]
        hub.pictures = PICTURES
        assert workshop.read_jobs() == [job()]
        assert workshop.read_pictures() == PICTURES
        assert hub.requests == [
            ('GET', '/surfaces/jobs', {}),
            ('GET', '/surfaces/pictures', {}),
        ]

    def test_a_surface_that_lists_no_list_is_a_failure(self, hub):
        hub.jobs = {'oops': 1}
        with pytest.raises(workshop.WorkshopFailed, match='did not list'):
            workshop.read_jobs()

    def test_the_stream_is_followed_by_name_and_for_so_long(self, hub):
        got = list(workshop.follow(['jobs', 'pictures'], 10))
        assert isinstance(got[0], workshop.Following) and len(got) == 6
        assert hub.requests == [
            ('GET', '/surfaces/events', {'names': 'jobs,pictures', 'seconds': '10'})
        ]

    def test_what_alfred_said_before_is_asked_by_surface_and_member(self, hub):
        hub.observed = [{'key': JOB_ID}]
        assert workshop.read_observed() == [{'key': JOB_ID}]
        assert hub.requests == [
            ('GET', '/surfaces/contributed', {'surface': 'jobs', 'by': 'alfred'})
        ]

    def test_an_unreachable_hub_is_one_line_naming_it(self, monkeypatch):
        class Down:
            def request(self, *args, **kwargs):
                raise ConnectionError('connection refused')

        monkeypatch.setattr(config, 'WORKSHOP_URL', URL)
        monkeypatch.setattr(workshop, 'transport', Down)
        with pytest.raises(workshop.WorkshopFailed) as seen:
            workshop.read_jobs()
        assert str(seen.value) == (f'the workshop at {URL}: connection refused')
        assert workshop.status()['ok'] is False

    def test_a_hub_that_answers_is_ok(self, hub):
        assert workshop.status() == {'configured': True, 'ok': True, 'detail': None}


class TestObserving:
    BODY = {'job': JOB_ID, 'stages': []}

    def say(self):
        return workshop.observe(
            at='2026-11-16T20:30:00+00:00', key=JOB_ID, body=self.BODY
        )

    def test_one_observation_about_the_jobs_surface_by_alfred(self, hub):
        kept = self.say()
        assert hub.posted == [
            {
                'by': 'alfred',
                'at': '2026-11-16T20:30:00+00:00',
                'surface': 'jobs',
                'frame': 'none',
                'key': JOB_ID,
                'body': self.BODY,
            }
        ]
        assert kept['format'] == 'apothecary.contributed/1'
        assert hub.requests == [('POST', '/surfaces/contributed', {})]

    @pytest.mark.parametrize(
        'status,says',
        [
            (403, "member table does not name 'alfred'"),
            (404, 'refused the observation (404)'),
            (422, 'refused the observation (422)'),
        ],
    )
    def test_a_refusal_is_kept_with_its_status_and_its_reason(self, hub, status, says):
        hub.observe_status = status
        with pytest.raises(workshop.WorkshopRefused) as seen:
            self.say()
        assert seen.value.status == status
        assert says in str(seen.value) and 'no' in str(seen.value)

    def test_a_hub_that_breaks_is_a_failure_not_a_refusal(self, hub):
        hub.observe_status = 500
        with pytest.raises(workshop.WorkshopFailed):
            self.say()

    def test_a_body_over_the_limit_is_not_sent(self, hub):
        with pytest.raises(ValueError, match='16384'):
            workshop.observe(at='x', key='k', body={'a': 'x' * workshop.BODY_MOST})
        assert hub.requests == []


class TestTheMemberToken:
    SECRET = 'sekret-token-value'
    BODY = {'job': JOB_ID}

    def say(self):
        return workshop.observe(
            at='2026-11-16T20:30:00+00:00', key=JOB_ID, body=self.BODY
        )

    def test_it_is_sent_as_a_bearer_token_when_set(self, hub, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', self.SECRET)
        hub.token = self.SECRET
        self.say()
        assert hub.headers == [{'Authorization': f'Bearer {self.SECRET}'}]

    def test_nothing_is_sent_when_it_is_not_set(self, hub, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', None)
        self.say()
        assert hub.headers == [{}]

    def test_it_goes_with_the_observation_and_with_nothing_else(self, hub, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', self.SECRET)
        hub.jobs, hub.pictures = [job()], PICTURES
        workshop.read_jobs()
        workshop.read_pictures()
        workshop.read_observed()
        list(workshop.follow(['jobs'], 5))
        hub.token = self.SECRET
        self.say()
        carried = [m for m, headers in hub.sent_with if headers]
        assert carried == ['POST']

    def test_a_hub_that_wants_one_says_so_and_how_to_give_it(self, hub, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', None)
        hub.token = self.SECRET
        with pytest.raises(workshop.WorkshopRefused) as seen:
            self.say()
        assert seen.value.status == 401
        assert 'ALFRED_WORKSHOP_TOKEN' in str(seen.value)

    def test_a_hub_that_does_not_accept_the_one_given_says_so(self, hub, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', 'the-wrong-one')
        hub.token = self.SECRET
        with pytest.raises(workshop.WorkshopRefused) as seen:
            self.say()
        assert (seen.value.status, 'did not accept' in str(seen.value)) == (401, True)
        assert 'the-wrong-one' not in str(seen.value)

    def test_it_is_never_shown_even_where_a_hub_or_a_transport_echoes_it(
        self, hub, monkeypatch
    ):
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', self.SECRET)
        hub.observe_status, hub.observe_detail = 500, f'broke with {self.SECRET}'
        with pytest.raises(workshop.WorkshopFailed) as seen:
            self.say()
        assert self.SECRET not in str(seen.value)

        class Echo:
            def request(self, *args, **kwargs):
                raise ConnectionError('refused for Bearer sekret-token-value')

        monkeypatch.setattr(workshop, 'transport', Echo)
        with pytest.raises(workshop.WorkshopFailed) as seen:
            workshop.read_jobs()
        assert self.SECRET not in str(seen.value)
        assert self.SECRET not in repr(workshop.status())
        assert self.SECRET not in str(workshop.describe())


class TestOnlyTheseRequests:
    """The adapter reads surfaces and says one thing. Never a machine."""

    @pytest.mark.parametrize(
        'method,path',
        [
            ('GET', '/surfaces'),
            ('GET', '/surfaces/jobs'),
            ('GET', '/surfaces/events'),
            ('GET', '/surfaces/contributed'),
            ('POST', '/surfaces/contributed'),
        ],
    )
    def test_what_it_makes(self, method, path):
        assert workshop.allowed(method, path)

    @pytest.mark.parametrize(
        'method,path',
        [
            ('POST', '/surfaces/jobs'),
            ('POST', '/surfaces'),
            ('PUT', '/surfaces/contributed'),
            ('DELETE', '/surfaces/contributed'),
            ('GET', '/jobs'),
            ('GET', '/machines'),
            ('POST', '/machines/printer_1/gcode'),
            ('GET', '/surfaces/../machines'),
            ('GET', '/surfaces/jobs/extra'),
            ('GET', '/surfaces/Jobs'),
            ('GET', '/surfaces/jobs?x=1'),
            ('GET', '/surfaces/jobs\n/machines'),
            ('GET', 'http://elsewhere.test/surfaces/jobs'),
            ('GET', '//elsewhere.test/surfaces'),
            ('get', '/surfaces/../x'),
        ],
    )
    def test_what_it_never_makes(self, method, path):
        assert not workshop.allowed(method, path)

    @pytest.mark.parametrize(
        'method,path',
        [
            ('POST', '/machines/printer_1/gcode'),
            ('PUT', '/surfaces/contributed'),
            ('GET', '/jobs'),
            ('DELETE', '/surfaces/jobs'),
        ],
    )
    def test_the_one_place_requests_are_made_refuses_the_rest_unsent(
        self, hub, method, path
    ):
        with pytest.raises(workshop.NotAllowed):
            workshop._call(method, path)
        assert hub.requests == []

    def test_a_word_it_is_asked_with_cannot_smuggle_a_path(self, hub):
        with pytest.raises(workshop.NotAllowed):
            workshop._call('GET', '/surfaces/jobs', {'site/../x': 'y'})
        assert hub.requests == []

    def test_a_whole_watching_session_asks_nothing_else(self, hub):
        hub.jobs, hub.pictures = [job()], PICTURES
        workshop.read_jobs()
        workshop.read_pictures()
        workshop.read_observed()
        list(workshop.follow(['jobs', 'pictures'], 5))
        workshop.observe(at='2026-11-16T20:30:00+00:00', key=JOB_ID, body={})
        assert {(m, p) for m, p, _ in hub.requests} == {
            ('GET', '/surfaces/jobs'),
            ('GET', '/surfaces/pictures'),
            ('GET', '/surfaces/contributed'),
            ('GET', '/surfaces/events'),
            ('POST', '/surfaces/contributed'),
        }

    def test_the_source_names_no_machine_route(self):
        """No route of apothecary's machines is spelt anywhere in the adapter."""
        from pathlib import Path

        source = Path(workshop.__file__).read_text(encoding='utf-8')
        routes = [
            token
            for token in source.replace('`', "'").split("'")
            if token.startswith('/') and len(token) > 1
        ]
        assert all(token.startswith('/surfaces') for token in routes), routes
