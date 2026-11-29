"""Driving the watcher: the settings it follows the hub with, the token, the
routes that keep them and start and stop it, the guard on those routes, the
file of settings a launcher names, and the path that says alfred is up.

What is kept is in each test's own `ALFRED_STATE_DIR` (tests/conftest.py). The
hub is `workshop_world.StubHub`, or one built from it here; no network, database
or browser is involved. The watcher that follows new settings runs on a real
thread against a stand-in whose stream says something every 20 ms.
"""

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alfred import config
from alfred.core import origins
from alfred.core.utils import workshop, workshop_settings, workshop_watch
from alfred.core.utils.workshop_settings import current, keep, keep_token
from alfred.core.utils.workshop_watch import Watcher
from alfred.main import app
from tests.unit.render_harness import ADMIN, OWNER, anonymous, as_user
from tests.unit.workshop_world import MemoryStore, StubHub

ROOT = Path(__file__).resolve().parents[2]
HUB = 'http://127.0.0.1:6283'
OTHER = 'http://127.0.0.1:7000'
# A token no answer may hold. Long, so no other text holds it by chance.
SECRET = 'kept-token-0123456789abcdef0123456789abcdef'
ENV_SECRET = 'env-token-fedcba9876543210fedcba9876543210'


@pytest.fixture(autouse=True)
def nothing_in_the_environment(monkeypatch):
    for name in ('WORKSHOP_URL', 'WORKSHOP_TOKEN', 'WORKSHOP_POLL', 'WORKSHOP_START'):
        monkeypatch.setattr(config, name, None)


@pytest.fixture
def hub(monkeypatch):
    stub = StubHub()
    monkeypatch.setattr(workshop, 'transport', lambda: stub)
    return stub


@pytest.fixture
def beating(monkeypatch):
    """A hub whose stream goes on until it is let go of, for a watcher that runs:
    `StubHub`'s ends at once, and a watcher started on it would read it again and
    again."""
    stub = Beating()
    monkeypatch.setattr(workshop, 'transport', lambda: stub)
    return stub


@pytest.fixture
def module_watcher(monkeypatch):
    """The api's watcher, fresh, with its records in memory, stopped after."""
    fresh = Watcher(store=MemoryStore())
    monkeypatch.setattr(workshop_watch, '_watcher', fresh)
    monkeypatch.setattr(workshop_watch, '_thread', None)
    monkeypatch.setattr(workshop_watch, '_stop', workshop_watch.Stop())
    yield fresh
    workshop_watch.stop()
    thread = workshop_watch._thread
    if thread is not None:
        thread.join(5)
        assert not thread.is_alive(), 'the watcher did not stop'


# How apothecary's server reaches alfred: at its address, saying its body (or none)
# is JSON, and with no Origin (`origins.judge`).
ALFRED = 'http://127.0.0.1:1732'
JSON = {'Content-Type': 'application/json'}


def serve_as(user):
    overridden = as_user(app, user)
    client = TestClient(app, base_url=ALFRED, headers=JSON)
    return client, overridden


@pytest.fixture
def client():
    client, overridden = serve_as(ADMIN)
    yield client
    for dependency in overridden:
        app.dependency_overrides.pop(dependency, None)


def soon(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return check()


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


# --- where each comes from --------------------------------------------------------


class TestWhereEachComesFrom:
    def test_with_nothing_set_there_is_no_hub_and_the_defaults(self):
        chosen = current()
        assert (chosen.hub, chosen.poll, chosen.start, chosen.token) == (
            None,
            config.WORKSHOP_POLL_DEFAULT,
            True,
            None,
        )
        assert chosen.came_from == {
            'hub': 'default',
            'poll': 'default',
            'start': 'default',
            'token': None,
        }
        assert workshop.problem() and 'ALFRED_WORKSHOP_URL' in workshop.problem()

    def test_the_environment_s_are_taken(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', HUB + '/')
        monkeypatch.setattr(config, 'WORKSHOP_POLL', 3)
        monkeypatch.setattr(config, 'WORKSHOP_START', False)
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', ENV_SECRET)
        chosen = current()
        assert (chosen.hub, chosen.poll, chosen.start) == (HUB, 3, False)
        assert chosen.token == ENV_SECRET
        assert set(chosen.came_from.values()) == {'environment'}

    def test_what_is_kept_wins_and_null_takes_it_back(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', OTHER)
        monkeypatch.setattr(config, 'WORKSHOP_POLL', 3)
        keep({'hub': HUB, 'poll': 2, 'start': False})
        chosen = current()
        assert (chosen.hub, chosen.poll, chosen.start) == (HUB, 2, False)
        assert set(chosen.came_from[n] for n in ('hub', 'poll', 'start')) == {'kept'}
        keep({'hub': None, 'poll': None})
        chosen = current()
        assert (chosen.hub, chosen.poll, chosen.start) == (OTHER, 3, False)
        assert chosen.came_from['hub'] == 'environment'
        assert chosen.came_from['start'] == 'kept'

    def test_the_watcher_reads_the_hub_and_the_poll_as_they_stand(self, hub):
        keep({'hub': HUB, 'poll': 4})
        state = Watcher().state()
        assert (state['hub'], state['poll_seconds'], state['configured']) == (
            HUB,
            4,
            True,
        )


# --- keeping -------------------------------------------------------------------


class TestKeeping:
    def test_each_value_that_cannot_be_kept_is_named_and_nothing_is_kept(self):
        with pytest.raises(ValueError) as seen:
            keep({'hub': 'ftp://h', 'poll': 0, 'start': 'yes', 'colour': 'red'})
        why = str(seen.value)
        for named in ("'ftp://h'", 'poll', 'true or false', "'colour'"):
            assert named in why
        assert not workshop_settings.settings_path().exists()

    @pytest.mark.parametrize(
        'value',
        [
            'http://127.0.0.1:6283/surfaces',
            'http://someone:secret@127.0.0.1:6283',
            '127.0.0.1:6283',
            'http://127.0.0.1:port',
            'http://127.0.0.1:6283?x=1',
            5,
        ],
    )
    def test_a_hub_that_is_no_origin_is_refused(self, value):
        with pytest.raises(ValueError):
            keep({'hub': value})

    @pytest.mark.parametrize('poll', [0, 61, True, 2.5, '5'])
    def test_a_poll_that_is_no_whole_number_from_1_to_60_is_refused(self, poll):
        with pytest.raises(ValueError):
            keep({'poll': poll})

    @pytest.mark.parametrize('poll', [1, 60])
    def test_the_bounds_are_kept(self, poll):
        assert keep({'poll': poll}).poll == poll

    def test_what_is_not_an_object_is_refused(self):
        with pytest.raises(ValueError):
            keep(['hub'])

    def test_the_file_is_this_account_s_alone(self):
        keep({'hub': HUB})
        assert mode_of(workshop_settings.settings_path()) == 0o600
        assert mode_of(workshop_settings.folder()) == 0o700

    def test_a_kept_file_that_does_not_read_is_a_problem_and_is_set_aside(
        self, monkeypatch
    ):
        monkeypatch.setattr(config, 'WORKSHOP_URL', OTHER)
        path = workshop_settings.settings_path()
        path.parent.mkdir(parents=True)
        path.write_text('{not json')
        [problem] = workshop_settings.problems()
        assert str(path) in problem and 'set aside' in problem
        assert current().hub == OTHER
        keep({'poll': 5})
        assert path.with_name(path.name + '.unreadable').read_text() == '{not json'
        assert current().poll == 5 and workshop_settings.problems() == []

    def test_a_value_kept_by_hand_that_cannot_be_used_is_left_out(self):
        path = workshop_settings.settings_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'settings': {'poll': 0, 'hub': HUB}}))
        assert current().poll == config.WORKSHOP_POLL_DEFAULT and current().hub == HUB
        [problem] = workshop_settings.problems()
        assert 'poll' in problem and str(path) in problem


# --- the token -------------------------------------------------------------------


class TestTheToken:
    def test_it_is_kept_for_the_hub_as_set_and_sent_to_it_alone(self):
        keep({'hub': HUB})
        keep_token(SECRET)
        chosen = current()
        assert chosen.token == SECRET and chosen.came_from['token'] == 'kept'
        keep({'hub': OTHER})
        chosen = current()
        assert chosen.token is None and chosen.token_kept_for == HUB
        keep({'hub': HUB})
        assert current().token == SECRET

    def test_the_environment_s_goes_to_the_environment_s_hub_alone(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', HUB)
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', ENV_SECRET)
        assert current().token == ENV_SECRET
        keep({'hub': OTHER})
        assert current().token is None

    def test_a_kept_one_wins_and_once_forgotten_the_environment_s_is_sent(
        self, monkeypatch
    ):
        monkeypatch.setattr(config, 'WORKSHOP_URL', HUB)
        monkeypatch.setattr(config, 'WORKSHOP_TOKEN', ENV_SECRET)
        keep_token(SECRET)
        assert current().token == SECRET
        workshop_settings.forget_token()
        chosen = current()
        assert chosen.token == ENV_SECRET and chosen.came_from['token'] == 'environment'
        assert not workshop_settings.token_path().exists()

    def test_with_no_hub_there_is_none_to_keep_it_for(self):
        with pytest.raises(ValueError, match='no hub is set'):
            keep_token(SECRET)
        assert not workshop_settings.token_path().exists()

    @pytest.mark.parametrize(
        'token',
        ['', '   ', 'has a space', 'line\nbreak', 'café-token', 'x' * 1025, 5, None],
    )
    def test_what_is_not_a_token_is_refused_and_never_repeated(self, token):
        keep({'hub': HUB})
        with pytest.raises(ValueError) as seen:
            keep_token(token)
        if isinstance(token, str) and token.strip():
            assert token.strip() not in str(seen.value)
        assert not workshop_settings.token_path().exists()

    def test_the_file_is_this_account_s_alone(self):
        keep({'hub': HUB})
        keep_token(SECRET)
        assert mode_of(workshop_settings.token_path()) == 0o600

    def test_a_token_file_that_does_not_read_is_a_problem_and_no_token(self):
        keep({'hub': HUB})
        workshop_settings.token_path().write_text(f'{SECRET} is not json')
        assert current().token is None
        [problem] = workshop_settings.problems()
        assert SECRET not in problem and 'DELETE /workshop/token' in problem

    def test_what_alfred_says_to_the_hub_carries_the_kept_one(self, hub):
        keep({'hub': HUB})
        keep_token(SECRET)
        workshop.observe(at='2026-11-29T10:00:00Z', key='a-job', body={'x': 1})
        assert hub.headers[-1]['Authorization'] == f'Bearer {SECRET}'

    def test_a_refusal_never_repeats_it(self, hub):
        keep({'hub': HUB})
        keep_token(SECRET)
        hub.observe_status, hub.observe_detail = 422, f'did not take {SECRET}'
        with pytest.raises(workshop.WorkshopRefused) as seen:
            workshop.observe(at='2026-11-29T10:00:00Z', key='a-job', body={'x': 1})
        assert SECRET not in str(seen.value)


# --- the routes --------------------------------------------------------------------


SHAPE = {'hub', 'poll', 'start', 'token', 'from', 'problems', 'listener'}


class TestTheRoutes:
    def test_the_settings_say_each_and_where_it_came_from(self, client):
        body = client.get('/workshop/settings').json()
        assert set(body) == SHAPE
        assert set(body['token']) == {'set', 'from', 'kept_for'}
        assert set(body['from']) == {'hub', 'poll', 'start'}
        assert body['listener'] == {'started': False} and body['problems'] == []

    def test_put_keeps_them_and_answers_with_them(self, client):
        res = client.put('/workshop/settings', json={'hub': HUB, 'poll': 2})
        assert res.status_code == 200, res.text
        body = res.json()
        assert (body['hub'], body['poll'], body['from']['hub']) == (HUB, 2, 'kept')
        assert client.get('/workshop/settings').json() == body

    def test_one_that_cannot_be_kept_is_422_and_nothing_is_kept(self, client):
        res = client.put('/workshop/settings', json={'hub': HUB, 'poll': 99})
        assert res.status_code == 422
        assert res.json()['code'] == 'workshop_setting_refused'
        assert 'poll' in res.json()['detail']
        assert client.get('/workshop/settings').json()['hub'] is None

    @pytest.mark.parametrize('body', [['hub'], 'hub', 5])
    def test_a_body_that_is_no_object_is_422(self, client, body):
        res = client.put('/workshop/settings', json=body)
        assert (
            res.status_code == 422 and res.json()['code'] == 'workshop_setting_refused'
        )

    def test_the_token_is_never_answered(self, client, beating, module_watcher):
        """Mutation: put the token in `described`, or in the watcher's state --
        red."""
        client.put('/workshop/settings', json={'hub': HUB})
        answers = [client.put('/workshop/token', json={'token': SECRET})]
        answers += [
            client.get('/workshop/settings'),
            client.get('/workshop'),
            client.put('/workshop/settings', json={'poll': 3}),
            client.post('/workshop/start'),
            client.post('/workshop/stop'),
        ]
        for res in answers:
            assert res.status_code == 200, res.text
            assert SECRET not in res.text
        body = answers[0].json()
        assert body['token'] == {'set': True, 'from': 'kept', 'kept_for': HUB}
        forgotten = client.delete('/workshop/token')
        assert forgotten.status_code == 200 and SECRET not in forgotten.text
        assert forgotten.json()['token'] == {
            'set': False,
            'from': None,
            'kept_for': None,
        }

    def test_a_token_with_no_hub_is_422_and_not_repeated(self, client):
        res = client.put('/workshop/token', json={'token': SECRET})
        assert res.status_code == 422 and SECRET not in res.text
        assert res.json()['code'] == 'workshop_setting_refused'

    def test_start_with_no_hub_is_503(self, client, module_watcher):
        res = client.post('/workshop/start')
        assert res.status_code == 503 and res.json()['code'] == 'workshop_missing'
        assert workshop_watch.started() is False

    def test_start_and_stop_answer_with_the_state(
        self, client, beating, module_watcher
    ):
        client.put('/workshop/settings', json={'hub': HUB})
        started = client.post('/workshop/start').json()
        assert started['started'] is True and started['hub'] == HUB
        assert client.get('/workshop/settings').json()['listener'] == {'started': True}
        # Started again, one is left as it is.
        thread = workshop_watch._thread
        assert client.post('/workshop/start').json()['started'] is True
        assert workshop_watch._thread is thread
        stopped = client.post('/workshop/stop').json()
        assert stopped['started'] is False and stopped['following'] is False

    def test_the_controls_are_an_admin_s(self, module_watcher):
        client, overridden = serve_as(OWNER)
        try:
            assert client.get('/workshop/settings').status_code == 200
            for method, path, body in CONTROLS:
                res = client.request(method, path, json=body)
                assert res.status_code == 403, (method, path)
        finally:
            for dependency in overridden:
                app.dependency_overrides.pop(dependency, None)
        assert not workshop_settings.settings_path().exists()

    def test_without_a_session_there_is_nothing(self):
        overridden = anonymous(app)
        try:
            client = TestClient(app, base_url=ALFRED, headers=JSON)
            assert client.get('/workshop/settings').status_code == 401
            assert client.put('/workshop/settings', json={'poll': 5}).status_code == 401
        finally:
            for dependency in overridden:
                app.dependency_overrides.pop(dependency, None)


CONTROLS = [
    ('PUT', '/workshop/settings', {'hub': HUB}),
    ('PUT', '/workshop/token', {'token': SECRET}),
    ('DELETE', '/workshop/token', None),
    ('POST', '/workshop/start', None),
    ('POST', '/workshop/stop', None),
]


# --- the guard ---------------------------------------------------------------------


OWN = {'host': '127.0.0.1:1732'}
JSON_SENT = {'content-type': 'application/json'}


class TestTheGuard:
    @pytest.mark.parametrize(
        'headers',
        [
            {**OWN, **JSON_SENT},
            {**OWN, **JSON_SENT, 'origin': 'http://127.0.0.1:1732'},
            {'host': 'localhost:1732', 'origin': 'http://localhost:1732', **JSON_SENT},
            {'host': '[::1]:1732', 'origin': 'http://[::1]:1732', **JSON_SENT},
            {
                **OWN,
                **JSON_SENT,
                'origin': 'http://127.0.0.1:1732',
                'sec-fetch-site': 'same-origin',
            },
            {**OWN, **JSON_SENT, 'sec-fetch-site': 'none'},
            {**OWN, 'content-type': 'Application/JSON; charset=utf-8'},
        ],
        ids=[
            'no-origin',
            'own',
            'localhost',
            'ipv6',
            'same-origin',
            'typed',
            'charset',
        ],
    )
    def test_alfred_s_own_page_and_what_is_no_browser_are_let_in(self, headers):
        assert origins.judge(headers) is None

    @pytest.mark.parametrize(
        'headers',
        [
            {**OWN, **JSON_SENT, 'origin': 'http://127.0.0.1:6283'},
            {**OWN, **JSON_SENT, 'origin': 'https://elsewhere.test'},
            {**OWN, **JSON_SENT, 'origin': 'null'},
            {**OWN, **JSON_SENT, 'origin': 'https://127.0.0.1:1732.elsewhere.test'},
            {
                'host': 'rebound.test:1732',
                'origin': 'http://rebound.test:1732',
                **JSON_SENT,
            },
            {'host': 'rebound.test:1732', **JSON_SENT},
            {'host': 'evil.localhost:1732', **JSON_SENT},
            {**JSON_SENT},
            {**OWN, **JSON_SENT, 'sec-fetch-site': 'cross-site'},
            {
                **OWN,
                **JSON_SENT,
                'origin': 'http://127.0.0.1:1732',
                'sec-fetch-site': 'cross-site',
            },
        ],
        ids=[
            "the-hub's-page",
            'another-site',
            'null',
            'a-lookalike',
            'rebound',
            'rebound-with-no-origin',
            'a-localhost-name',
            'no-host',
            'cross-site',
            'cross-site-own-origin',
        ],
    )
    def test_another_page_is_refused(self, headers):
        refused = origins.judge(headers)
        assert refused is not None and refused[0] == 403

    @pytest.mark.parametrize(
        'kind',
        [
            None,
            'text/plain',
            'application/x-www-form-urlencoded',
            'multipart/form-data',
        ],
    )
    def test_what_is_not_sent_as_json_is_refused(self, kind):
        """A form another site's page posts, in a browser that sends neither
        Origin nor Sec-Fetch-Site, is one of these."""
        headers = {**OWN, **({'content-type': kind} if kind else {})}
        refused = origins.judge(headers)
        assert refused is not None and refused[0] == 415

    @pytest.mark.parametrize('method,path,body', CONTROLS)
    def test_each_control_refuses_another_site_s_page(
        self, client, hub, module_watcher, method, path, body
    ):
        """Mutation: take `from_alfreds_own_page` off a control, or have `judge`
        let an Origin through -- red."""
        client.put('/workshop/settings', json={'hub': HUB})
        before = client.get('/workshop/settings').json()
        res = client.request(
            method, path, json=body, headers={'Origin': 'http://elsewhere.test'}
        )
        assert res.status_code == 403 and res.json()['code'] == 'page_refused'
        assert client.get('/workshop/settings').json() == before
        assert workshop_watch.started() is False

    @pytest.mark.parametrize('method,path,body', CONTROLS)
    def test_each_control_refuses_a_page_re_pointed_at_loopback(
        self, client, hub, module_watcher, method, path, body
    ):
        """Its browser may send no Origin: the name it was sent to is enough.
        Mutation: judge the name only where an Origin is sent -- red."""
        client.put('/workshop/settings', json={'hub': HUB})
        before = client.get('/workshop/settings').json()
        res = client.request(
            method, path, json=body, headers={'Host': 'rebound.test:1732'}
        )
        assert res.status_code == 403 and res.json()['code'] == 'page_refused'
        assert client.get('/workshop/settings').json() == before
        assert workshop_watch.started() is False

    @pytest.mark.parametrize('kind', [None, 'text/plain'])
    def test_a_start_or_a_stop_not_sent_as_json_is_415(
        self, client, hub, module_watcher, kind
    ):
        client.put('/workshop/settings', json={'hub': HUB})
        headers = {'Content-Type': kind} if kind else {}
        client.headers.pop('Content-Type', None)
        res = client.post(
            '/workshop/start', headers=headers, content=b'' if kind else None
        )
        assert res.status_code == 415 and res.json()['code'] == 'json_required'
        assert workshop_watch.started() is False

    def test_a_cross_site_request_is_refused(self, client):
        res = client.put(
            '/workshop/settings',
            json={'hub': HUB},
            headers={'Sec-Fetch-Site': 'cross-site'},
        )
        assert res.status_code == 403 and res.json()['code'] == 'page_refused'

    def test_the_hub_s_server_sends_no_origin_and_is_let_in(self, client):
        res = client.put('/workshop/settings', json={'hub': HUB})
        assert res.status_code == 200 and res.json()['hub'] == HUB

    def test_reading_is_not_guarded(self, client):
        res = client.get(
            '/workshop/settings', headers={'Origin': 'http://elsewhere.test'}
        )
        assert res.status_code == 200


# --- a watcher that runs ------------------------------------------------------------


class Beating(StubHub):
    """A hub whose stream says it follows, then says something every 20 ms until
    let go of: each stream's `seconds` is kept."""

    def __init__(self):
        super().__init__()
        self.streams = []

    def stream(self, path, params=None):
        self.streams.append((params or {}).get('seconds'))
        yield 'event: surfaces'
        yield 'data: {"following": ["jobs", "pictures"]}'
        yield ''
        while True:
            yield ': still here'
            time.sleep(0.02)


class Down:
    """A hub that cannot be reached: each try is counted."""

    def __init__(self):
        self.tries = 0

    def request(self, *args, **kwargs):
        self.tries += 1
        raise ConnectionError('connection refused')

    def stream(self, *args, **kwargs):
        raise ConnectionError('connection refused')


class TestAWatcherThatRuns:
    def test_it_follows_new_settings_at_once(self, client, beating, module_watcher):
        """Mutation: take `retune` out of the routes, or the wake out of the
        stream's loop -- red: the stream is followed until the test lets go."""
        client.put('/workshop/settings', json={'hub': HUB, 'poll': 5})
        assert client.post('/workshop/start').json()['started'] is True
        assert soon(lambda: beating.streams == ['5'] and module_watcher.following)
        client.put('/workshop/settings', json={'poll': 7})
        assert soon(lambda: beating.streams[-1:] == ['7'], seconds=2)
        assert beating.streams == ['5', '7']

    def test_a_pause_before_the_next_try_ends_when_the_settings_change(
        self, client, module_watcher, monkeypatch
    ):
        down = Down()
        monkeypatch.setattr(workshop, 'transport', lambda: down)
        client.put('/workshop/settings', json={'hub': HUB, 'poll': 5})
        client.post('/workshop/start')
        # What it said before, then the jobs: both fail, and it pauses.
        assert soon(lambda: down.tries == 2)
        # It waits 10 s (twice the poll) before trying again...
        time.sleep(0.3)
        assert down.tries == 2
        # ...unless the settings change.
        client.put('/workshop/settings', json={'poll': 6})
        assert soon(lambda: down.tries == 3, seconds=2)

    def test_stop_lets_go_of_the_stream(self, client, beating, module_watcher):
        client.put('/workshop/settings', json={'hub': HUB, 'poll': 5})
        client.post('/workshop/start')
        assert soon(lambda: module_watcher.following)
        thread = workshop_watch._thread
        state = client.post('/workshop/stop').json()
        assert state['started'] is False and state['following'] is False
        thread.join(2)
        assert not thread.is_alive() and len(beating.streams) == 1

    def test_started_again_after_a_stop(self, client, beating, module_watcher):
        client.put('/workshop/settings', json={'hub': HUB, 'poll': 5})
        client.post('/workshop/start')
        assert soon(lambda: module_watcher.following)
        client.post('/workshop/stop')
        assert client.post('/workshop/start').json()['started'] is True
        assert soon(lambda: len(beating.streams) == 2)

    def test_it_starts_with_alfred_where_the_settings_say(
        self, beating, module_watcher
    ):
        keep({'hub': HUB, 'start': False})
        assert workshop_watch.start_if_asked() is False
        assert workshop_watch.started() is False
        keep({'start': True})
        assert workshop_watch.start_if_asked() is True
        assert workshop_watch.started() is True

    def test_the_api_starts_it_only_where_asked(self):
        source = (ROOT / 'alfred' / 'main.py').read_text(encoding='utf-8')
        assert 'workshop_watch.start_if_asked()' in source
        assert 'workshop_watch.start()' not in source


# --- a file of settings ---------------------------------------------------------------


def env_file(tmp_path, text, mode=0o600):
    path = tmp_path / 'alfred.env'
    path.write_text(text)
    os.chmod(path, mode)
    return path


class TestAFileOfSettings:
    def test_each_setting_is_read_as_systemd_reads_one(self, tmp_path):
        path = env_file(
            tmp_path,
            '# the preview\n'
            '\n'
            'DB_URL=mongodb://127.0.0.1:27017\n'
            'export DB_NAME=alfred\n'
            '; a note\n'
            "ALFRED_SECRET_KEY='a key = with an equals'\n"
            'STATIC_DIR="/a/dist"\n'
            'EMPTY=\n',
        )
        assert config.read_env_file(str(path)) == {
            'DB_URL': 'mongodb://127.0.0.1:27017',
            'DB_NAME': 'alfred',
            'ALFRED_SECRET_KEY': 'a key = with an equals',
            'STATIC_DIR': '/a/dist',
            'EMPTY': '',
        }

    def test_the_environment_wins_over_the_file(self, tmp_path):
        path = env_file(tmp_path, 'DB_NAME=theirs\nALFRED_SECRET_KEY=from-the-file\n')
        env = {'ALFRED_ENV_FILE': str(path), 'DB_NAME': 'mine'}
        assert config.load_env_file(env) == str(path)
        assert env['DB_NAME'] == 'mine' and env['ALFRED_SECRET_KEY'] == 'from-the-file'

    def test_none_named_reads_none(self):
        env = {'DB_NAME': 'mine'}
        assert config.load_env_file(env) is None and env == {'DB_NAME': 'mine'}

    def test_one_others_can_read_stops_alfred(self, tmp_path):
        path = env_file(tmp_path, 'ALFRED_SECRET_KEY=secret-value\n', mode=0o640)
        with pytest.raises(RuntimeError) as seen:
            config.read_env_file(str(path))
        assert 'chmod 600' in str(seen.value) and 'secret-value' not in str(seen.value)

    def test_one_that_is_not_there_stops_alfred(self, tmp_path):
        with pytest.raises(RuntimeError, match='cannot be read'):
            config.read_env_file(str(tmp_path / 'missing.env'))

    def test_a_line_that_is_no_setting_is_named_and_not_repeated(self, tmp_path):
        path = env_file(tmp_path, 'DB_NAME=alfred\nsecret-value-on-its-own\n')
        with pytest.raises(RuntimeError) as seen:
            config.read_env_file(str(path))
        assert 'line 2' in str(seen.value) and 'secret-value' not in str(seen.value)

    def test_alfred_reads_it_before_any_other_setting(self, tmp_path):
        path = env_file(
            tmp_path,
            'ALFRED_SECRET_KEY=from-the-file-0123456789abcdef0123\n'
            'DB_NAME=from_the_file\n'
            'ALFRED_WORKSHOP_URL=http://127.0.0.1:6283\n',
        )
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ('ALFRED_SECRET_KEY', 'DB_NAME', 'ALFRED_WORKSHOP_URL')
            and not k.startswith('PYTEST')
        }
        env['ALFRED_ENV_FILE'] = str(path)
        check = (
            'from alfred import config; import sys; sys.exit(0 if ('
            "config.SECRET_KEY == 'from-the-file-0123456789abcdef0123' "
            "and config.DB_NAME == 'from_the_file' "
            "and config.WORKSHOP_URL == 'http://127.0.0.1:6283') else 3)"
        )
        done = subprocess.run(
            [sys.executable, '-c', check],
            env=env,
            cwd=ROOT,
            capture_output=True,
            timeout=60,
        )
        assert done.returncode == 0, done.stderr.decode()[-2000:]


# --- ready ------------------------------------------------------------------------------


class TestReady:
    def test_healthz_answers_200_with_no_session_and_no_redirect(self):
        overridden = anonymous(app)
        try:
            res = TestClient(app).get('/healthz', follow_redirects=False)
        finally:
            for dependency in overridden:
                app.dependency_overrides.pop(dependency, None)
        assert res.status_code == 200 and res.json() == {'ok': True}
