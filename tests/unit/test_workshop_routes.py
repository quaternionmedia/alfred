"""The workshop's routes: the watcher's state, a job's timeline and its report.

The app is served as a signed-in user with no database, and the watcher is one
this test fills from the recorded job (`workshop_world`), so no hub, network,
database or ffmpeg is involved. The inventory is the whole of what is mounted
under `/workshop`: a route added later has to be looked at here.
"""

import inspect
import os

import pytest
from fastapi import params
from fastapi.testclient import TestClient

from alfred import config
from alfred.core.errors import Code
from alfred.core.routes import workshop as workshop_routes
from alfred.core.routes.media import MediaItem
from alfred.core.routes.users import current_active_user
from alfred.core.utils import workshop, workshop_watch
from alfred.core.utils.workshop_record import parse_time
from alfred.core.utils.workshop_watch import Watcher
from alfred.main import app
from tests.unit.render_harness import OWNER, anonymous, as_user
from tests.unit.workshop_world import JOB_ID, PICTURES, SAMPLES, at, ended, job

URL = 'http://127.0.0.1:6283'

INVENTORY = {
    ('GET', '/workshop'),
    ('GET', '/workshop/jobs/{job_id}/timeline'),
    ('GET', '/workshop/jobs/{job_id}/report'),
}


@pytest.fixture
def watcher(monkeypatch):
    fresh = Watcher()
    monkeypatch.setattr(workshop_watch, '_watcher', fresh)
    monkeypatch.setattr(config, 'WORKSHOP_URL', URL)
    return fresh


def watched_job(watcher):
    for clock, stage, progress in SAMPLES:
        watcher.take_jobs([job(stage, progress)], parse_time(at(clock)))
    watcher.take_jobs([ended()])
    watcher.take_pictures(PICTURES)


@pytest.fixture
def client():
    overridden = as_user(app, OWNER)
    yield TestClient(app)
    for dependency in overridden:
        app.dependency_overrides.pop(dependency, None)


def mounted():
    return {
        (method, route.path)
        for route in app.routes
        if getattr(route, 'path', '').startswith('/workshop')
        and hasattr(route, 'methods')
        for method in route.methods
    }


class TestTheRoutes:
    def test_the_inventory_is_exactly_what_is_mounted(self):
        assert mounted() == INVENTORY

    def test_nothing_under_workshop_changes_anything(self):
        """alfred watches: every route there reads."""
        assert {method for method, _ in mounted()} == {'GET'}

    @pytest.mark.parametrize('method,path', sorted(INVENTORY))
    def test_each_is_behind_a_session(self, method, path):
        [route] = [r for r in app.routes if getattr(r, 'path', '') == path]
        assert any(
            isinstance(d, params.Depends) and d.dependency is current_active_user
            for d in route.dependencies
        )

    def test_without_a_session_there_is_nothing(self, monkeypatch):
        overridden = anonymous(app)
        try:
            res = TestClient(app).get('/workshop')
        finally:
            for dependency in overridden:
                app.dependency_overrides.pop(dependency, None)
        assert res.status_code == 401

    @pytest.mark.parametrize('method,path', sorted(INVENTORY))
    def test_no_handler_blocks_the_event_loop(self, method, path):
        [route] = [r for r in app.routes if getattr(r, 'path', '') == path]
        assert not inspect.iscoroutinefunction(route.endpoint)


class TestTheState:
    def test_with_no_hub_it_says_so_and_still_answers(self, client, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        body = client.get('/workshop').json()
        assert body['configured'] is False and 'ALFRED_WORKSHOP_URL' in body['problem']
        assert body['jobs'] == []

    def test_the_jobs_it_has_been_told_of_and_what_it_said(self, client, watcher):
        watched_job(watcher)
        watcher.reports[JOB_ID] = {'state': 'refused', 'status': 403, 'why': 'no'}
        body = client.get('/workshop').json()
        assert body['hub'] == URL and body['pictures_known'] == len(PICTURES)
        assert [j['id'] for j in body['jobs']] == [JOB_ID]
        assert body['reports'][JOB_ID] == {
            'state': 'refused',
            'status': 403,
            'why': 'no',
        }


class TestTheTimeline:
    def test_a_job_s_stages_and_pictures(self, client, watcher):
        watched_job(watcher)
        body = client.get(f'/workshop/jobs/{JOB_ID}/timeline').json()
        assert body['format'] == 'alfred.job-timeline/1'
        assert [s['stage'] for s in body['stages']] == [
            'starting',
            'heating',
            'printing',
            'finishing',
        ]
        assert body['counts'] == {
            'before': 1,
            'during': 6,
            'after': 1,
            'unknown': 1,
            'excluded_other_site': 1,
        }
        assert body['entries'][-1]['position'] == 'unknown'

    def test_a_job_it_was_not_told_of_is_a_404_with_its_code(self, client, watcher):
        res = client.get('/workshop/jobs/nobody/timeline')
        assert (res.status_code, res.json()['code']) == (404, Code.NOT_FOUND.value)

    def test_with_no_hub_it_is_a_503_with_the_reason(self, client, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        res = client.get(f'/workshop/jobs/{JOB_ID}/timeline')
        assert (res.status_code, res.json()['code']) == (503, 'workshop_missing')
        assert res.json()['detail'] == workshop.problem()

    def test_the_library_adds_the_files_modified_while_the_job_ran(
        self, client, watcher, monkeypatch, tmp_path
    ):
        watched_job(watcher)
        inside, outside = tmp_path / 'lapse.mp4', tmp_path / 'old.mp4'
        for path, clock in ((inside, '20:10:00'), (outside, '07:00:00')):
            path.write_bytes(b'x')
            when = parse_time(at(clock)).timestamp()
            os.utime(path, (when, when))
        monkeypatch.setattr(config, 'VIDEO_DIR', str(tmp_path))
        monkeypatch.setattr(
            workshop_routes,
            'describe_library',
            lambda: [
                MediaItem(
                    name=f'videos/{p.name}', kind='video', duration=4.0, size=1, url='u'
                )
                for p in (inside, outside)
            ],
        )
        got = client.get(
            f'/workshop/jobs/{JOB_ID}/timeline', params={'library': 'true'}
        ).json()
        [clip] = [e for e in got['entries'] if e['kind'] == 'clip']
        assert (clip['name'], clip['source'], clip['time_basis'], clip['duration']) == (
            'videos/lapse.mp4',
            'alfred.library',
            'file_modified',
            4.0,
        )
        assert clip['stage'] == 'printing'
        plain = client.get(f'/workshop/jobs/{JOB_ID}/timeline').json()
        assert not [e for e in plain['entries'] if e['kind'] == 'clip']


class TestTheReport:
    def test_the_stages_the_counts_and_the_gaps(self, client, watcher):
        watched_job(watcher)
        body = client.get(
            f'/workshop/jobs/{JOB_ID}/report', params={'gap_seconds': 400}
        ).json()
        assert body['format'] == 'alfred.job-report/1'
        assert [(s['stage'], s['pictures']) for s in body['stages']] == [
            ('starting', 0),
            ('heating', 1),
            ('printing', 4),
            ('finishing', 1),
        ]
        assert [g['seconds'] for g in body['gaps']] == [420.0, 510.0]
        assert body['gaps_total'] == 2

    def test_a_gap_of_nothing_or_less_is_refused_by_the_framework(
        self, client, watcher
    ):
        watched_job(watcher)
        assert (
            client.get(f'/workshop/jobs/{JOB_ID}/report?gap_seconds=0').status_code
            == 422
        )
