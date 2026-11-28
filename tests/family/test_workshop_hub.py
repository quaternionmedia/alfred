"""alfred watches apothecary's simulated server: the whole path, no stub.

Marked `needs_apothecary`: it runs only where `ALFRED_FAMILY_APOTHECARY` names
an apothecary checkout with a `.venv` of its own, and is skipped, with that
reason, everywhere else. It starts that checkout's `serve --simulated` as a
child process on its own port (6292 unless `ALFRED_FAMILY_APOTHECARY_PORT`
says another, and never 6283, 6289 or anything but loopback), in a state
folder, a home folder and a picture folder made for the run and deleted after,
and stops it when the run ends. The simulated server seeds its own family table
with alfred and the published test token `simulated-alfred-token`
(apothecary's docs/surfaces.md), so the table is not written here. The checkout is only read: no bytecode is written
into it and nothing is installed.

What it holds, with a real hub in place of `workshop_world.StubHub`: the
adapter's requests are answered as the hub answers them; a simulated print is
a job the watcher sees begin, run and end; the pictures kept during it are
placed in it; the stage changes the hub says on its stream are taken as events;
the one observation, sent with the member token, is answered 201 and is on `GET
/surfaces/contributed`; and the hub answers 401 to no token or a wrong one and
403 to a name its table does not hold.
"""

import base64
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from alfred import config
from alfred.core.utils import workshop, workshop_watch
from alfred.core.utils.workshop_record import (
    parse_time,
    timeline,
    to_the_millisecond,
)
from alfred.core.utils.workshop_watch import Watcher
from tests.conftest import apothecary_python
from tests.unit.workshop_world import MemoryStore

pytestmark = pytest.mark.needs_apothecary

# The servers a person runs: never this test's.
NOT_THESE = {6283, 6289}
PORT = int(os.environ.get('ALFRED_FAMILY_APOTHECARY_PORT') or 6292)

# A one-pixel PNG: apothecary keeps a picture by its first bytes.
PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)

# About thirteen seconds of printing on the simulated printer: a dwell after
# each move.
GCODE = (
    'M140 S60\nM104 S200\nG28\nG90\nM109 S200\n'
    + ''.join(
        f'G1 X{10 + i % 5} Y{10 + i % 7} E{i * 0.01:.2f} F1200\nG4 P200\n'
        for i in range(60)
    )
    + 'M104 S0\nM140 S0\nM84\n'
)
PRINTER = '/dev/ttyFAKE1'

# The token the simulated hub seeds for alfred: published, for trying it.
TOKEN = 'simulated-alfred-token'


def listening(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(('127.0.0.1', port)) == 0


@pytest.fixture(scope='module')
def hub(tmp_path_factory):
    assert PORT not in NOT_THESE, f'{PORT} is a server a person runs'
    if listening(PORT):
        pytest.skip(f'something already listens on 127.0.0.1:{PORT}; not touching it')
    root = tmp_path_factory.mktemp('apothecary')
    cache = root / 'cache'
    state = cache / 'simulated' / 'state'
    state.mkdir(parents=True)
    (root / 'home').mkdir()
    (root / 'cwd').mkdir()
    log = (root / 'server.log').open('w')
    server = subprocess.Popen(
        [
            str(apothecary_python()),
            '-m',
            'apothecary',
            'serve',
            '--simulated',
            '--port',
            str(PORT),
        ],
        cwd=root / 'cwd',
        env={
            'PATH': os.environ.get('PATH', ''),
            'HOME': str(root / 'home'),
            'APOTHECARY_CACHE_DIR': str(cache),
            'PYTHONDONTWRITEBYTECODE': '1',
        },
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    base = f'http://127.0.0.1:{PORT}'
    try:
        for _ in range(240):
            if server.poll() is not None:
                pytest.fail(
                    f'apothecary stopped at once:\n{(root / "server.log").read_text()[-2000:]}'
                )
            try:
                if httpx.get(f'{base}/surfaces', timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            pytest.fail('apothecary did not answer in two minutes')
        yield {'base': base}
    finally:
        server.terminate()
        try:
            server.wait(30)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        log.close()
    assert not listening(PORT), 'the simulated server was left running'


class Recording(workshop.HttpTransport):
    """The real transport, keeping what it was asked."""

    seen = []

    def request(self, method, path, params=None, body=None, headers=None):
        self.seen.append((method, path))
        return super().request(method, path, params, body, headers)

    def stream(self, path, params=None):
        self.seen.append(('GET', path))
        return super().stream(path, params)


@pytest.fixture
def watching(hub, monkeypatch):
    Recording.seen = []
    # The wait for a job's last segment, short enough for a trial.
    monkeypatch.setattr(workshop_watch, 'GRACE_SECONDS', 5)
    monkeypatch.setattr(config, 'WORKSHOP_URL', hub['base'])
    monkeypatch.setattr(config, 'WORKSHOP_POLL', 1)
    monkeypatch.setattr(config, 'WORKSHOP_TOKEN', TOKEN)
    monkeypatch.setattr(workshop, 'transport', lambda: Recording(hub['base'], 10))
    return hub


def keep_a_picture(base, name):
    res = httpx.post(
        f'{base}/photos/pictures', params={'name': name}, content=PNG, timeout=10
    )
    assert res.status_code == 201, res.text
    return res.json()


# A segment as a browser's recorder begins one: alfred opens none, so its bytes past
# WebM's first four, which the hub checks, are nothing in particular.
WEBM = b'\x1a\x45\xdf\xa3' + bytes(256)


def add_a_camera(base):
    res = httpx.post(
        f'{base}/sites/garage/cameras', json={'host': 'printer_1'}, timeout=10
    )
    assert res.status_code == 201, res.text
    return res.json()['camera']['name']


def keep_a_recording(base, camera, job_id, seconds):
    res = httpx.post(
        f'{base}/photos/recordings',
        params={'site': 'garage', 'camera': camera, 'job': job_id, 'seconds': seconds},
        content=WEBM,
        timeout=10,
    )
    assert res.status_code == 201, res.text
    return res.json()


def job_ended(base, job_id, within=90.0):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        got = httpx.get(f'{base}/jobs/{job_id}', timeout=10)
        if got.status_code == 200 and got.json()['outcome'] != 'running':
            return got.json()
        time.sleep(0.25)
    pytest.fail(f'job {job_id} still running after {within:.0f} s')


def start_a_print(base):
    kept = httpx.post(
        f'{base}/firmware/printers/prints',
        params={'name': 'watched.gcode', 'machine': 'printer'},
        content=GCODE.encode(),
        timeout=10,
    )
    assert kept.status_code == 201, kept.text
    assert (
        httpx.post(
            f'{base}/firmware/printers/control', json={'port': PRINTER, 'armed': True}
        ).status_code
        == 200
    )
    started = httpx.post(
        f'{base}/firmware/printers/print',
        json={'port': PRINTER, 'file_id': kept.json()['id']},
        timeout=10,
    )
    assert started.status_code == 202, started.text
    return started.json()['job_id']


def test_a_simulated_print_is_watched_lined_up_and_reported(watching):
    base = watching['base']
    watcher = Watcher(store=MemoryStore())
    stop = threading.Event()
    thread = threading.Thread(target=watcher.run, args=(stop,), daemon=True)
    thread.start()
    try:
        camera = add_a_camera(base)
        keep_a_picture(base, 'before-the-print')
        time.sleep(2.5)
        job_id = start_a_print(base)
        time.sleep(3)
        keep_a_picture(base, 'during-one')
        time.sleep(4)
        keep_a_picture(base, 'during-two')
        # The page keeps a camera's last segment at its next read of the board,
        # after the job ended: what it recorded of the last five seconds. The
        # report waits for it.
        ended = job_ended(base, job_id)
        assert ended['outcome'] == 'done'
        segment = keep_a_recording(base, camera, job_id, 5)
        for _ in range(60):
            if watcher.reports.get(job_id, {}).get('state') in (
                'posted',
                'refused',
                'gave_up',
            ):
                break
            time.sleep(1)
        said = watcher.reports.get(job_id)
        assert said and said['state'] == 'posted', (said, watcher.state())
        keep_a_picture(base, 'after-the-print')
        time.sleep(2)
    finally:
        stop.set()
    record = watcher.record(job_id)
    assert (record.outcome, record.kind, record.site) == ('done', 'print', 'garage')
    assert record.watched, 'alfred read the job while it ran'
    seen_stages = [s for s in timeline(record, [])['stages'] if s['stage']]
    listed = (ended.get('detail') or {}).get('stages')
    if listed is None:
        # A hub that says each stage change on its stream, and lists none: the
        # stages rest on the events.
        assert {s['basis'] for s in seen_stages} == {'events'}
    else:
        # A hub that lists the job's stages: they are its own, from when each
        # began, to the millisecond, as alfred keeps a time.
        assert [(s['stage'], s['from'], s['basis']) for s in seen_stages] == [
            (s['stage'], to_the_millisecond(parse_time(s['from'])).isoformat(), 'hub')
            for s in listed
            if s['stage'] not in ('done', 'cancelled', 'failed')
        ]
        assert 'homing' in [s['stage'] for s in seen_stages]  # the G28

    seen = timeline(record, watcher.things())
    # The simulated server keeps pictures of its own (a whiteboard); these four
    # are the ones this run kept, named for the moment and what they were called.
    by_name = {
        name: next(e for e in seen['entries'] if e['name'].endswith(f'-{name}.png'))
        for name in ('before-the-print', 'during-one', 'during-two', 'after-the-print')
    }
    assert by_name['before-the-print']['position'] == 'before'
    assert by_name['during-one']['position'] == 'during'
    assert by_name['during-two']['position'] == 'during'
    assert by_name['during-two']['stage'] == 'printing'
    assert by_name['during-two']['progress'] > by_name['during-one']['progress']
    assert by_name['after-the-print']['position'] == 'after'
    assert {e['time_basis'] for e in by_name.values()} == {'captured'}
    # The segment is lined up with its job, at the stage it started in.
    [recorded] = [e for e in seen['entries'] if e['kind'] == 'recording']
    assert (recorded['path'], recorded['job'], recorded['position']) == (
        segment['path'],
        job_id,
        'during',
    )
    assert recorded['stage'] == 'printing' and recorded['duration'] == 5.0

    kept = httpx.get(
        f'{base}/surfaces/contributed', params={'surface': 'jobs', 'by': 'alfred'}
    ).json()
    [observation] = [o for o in kept['snapshot']['observations'] if o['key'] == job_id]
    assert observation['by'] == 'alfred' and observation['frame'] == 'none'
    assert observation['body']['format'] == 'alfred.job-report/1'
    assert observation['body']['pictures']['during'] >= 2
    assert observation['body']['recordings']['segments'] == 1
    assert 0 < observation['body']['recordings']['seconds'] <= 5.0
    assert re.fullmatch(
        rf'{camera} recorded [45] s of its \d+ s in 1 segment; \d+ pictures? taken '
        'during it.',
        observation['body']['said'],
    ), observation['body']['said']
    assert observation['recorded_at']

    asked = set(Recording.seen)
    assert asked <= {
        ('GET', '/surfaces/jobs'),
        ('GET', '/surfaces/pictures'),
        ('GET', '/surfaces/recordings'),
        ('GET', '/surfaces/events'),
        ('GET', '/surfaces/contributed'),
        ('POST', '/surfaces/contributed'),
    }, asked


def say():
    return workshop.observe(
        at='2026-11-18T12:00:00+00:00', key='no-such-job', body={'format': 'x'}
    )


def test_the_member_token_is_what_the_hub_asks_for(watching, monkeypatch):
    assert say()['by'] == 'alfred'  # 201, with the token
    monkeypatch.setattr(config, 'WORKSHOP_TOKEN', None)
    with pytest.raises(workshop.WorkshopRefused) as seen:
        say()
    assert seen.value.status == 401 and 'ALFRED_WORKSHOP_TOKEN' in str(seen.value)
    monkeypatch.setattr(config, 'WORKSHOP_TOKEN', 'simulated-joe-token')
    with pytest.raises(workshop.WorkshopRefused) as seen:
        say()
    assert seen.value.status == 401 and 'simulated-joe-token' not in str(seen.value)


def test_a_name_the_hub_does_not_hold_is_403(watching, monkeypatch):
    monkeypatch.setattr(workshop, 'MEMBER', 'someone-else')
    with pytest.raises(workshop.WorkshopRefused) as seen:
        say()
    assert seen.value.status == 403


def test_the_stream_is_read_as_the_hub_sends_it(watching):
    keep = threading.Thread(
        target=lambda: (time.sleep(1.5), keep_a_picture(watching['base'], 'streamed'))
    )
    keep.start()
    got = list(workshop.follow(['pictures'], 4))
    keep.join()
    assert isinstance(got[0], workshop.Following) and got[0].names == ('pictures',)
    [kept] = [e for e in got if isinstance(e, workshop.Change)]
    assert kept.surface == 'pictures' and kept.body['kept']['name'].endswith(
        'streamed.png'
    )
    assert kept.body['kept']['taken_at']


def test_this_python_is_not_the_checkouts():
    """A guard on the harness: the server is the checkout's, the test is alfred's."""
    assert Path(apothecary_python()) != Path(sys.executable)
