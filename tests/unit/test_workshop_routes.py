"""The workshop's routes: the watcher's state, a job's timeline and its report,
and the controls that drive the watcher (test_workshop_settings.py has those).

The app is served as a signed-in user with no database, and the watcher is one
this test fills from the recorded job (`workshop_world`), so no hub, network,
database or ffmpeg is involved. The inventory is the whole of what is mounted
under `/workshop`: a route added later has to be looked at here.
"""

import inspect
import json
import os
from pathlib import Path

import pytest
from fastapi import params
from fastapi.testclient import TestClient

from alfred import config
from alfred.core.errors import Code
from alfred.core.origins import from_alfreds_own_page
from alfred.core.routes import workshop as workshop_routes
from alfred.core.routes.media import MediaItem
from alfred.core.routes.users import current_active_superuser, current_active_user
from alfred.core.utils import workshop, workshop_watch
from alfred.core.utils.workshop_record import parse_time
from alfred.core.utils.workshop_watch import Watcher
from alfred.main import app
from tests.unit.render_harness import OWNER, anonymous, as_user
from tests.unit.workshop_world import (
    JOB_ID,
    PICTURES,
    RECORDINGS,
    SAMPLES,
    at,
    ended,
    job,
)

URL = 'http://127.0.0.1:6283'

# What drives the watcher: everything else under /workshop reads.
CONTROLS = {
    ('PUT', '/workshop/settings'),
    ('PUT', '/workshop/token'),
    ('DELETE', '/workshop/token'),
    ('POST', '/workshop/start'),
    ('POST', '/workshop/stop'),
}

INVENTORY = {
    ('GET', '/workshop'),
    ('GET', '/workshop/settings'),
    ('GET', '/workshop/jobs/{job_id}/timeline'),
    ('GET', '/workshop/jobs/{job_id}/report'),
    ('GET', '/workshop/jobs/{job_id}/timelapse'),
    ('GET', '/workshop/jobs/{job_id}/cut'),
} | CONTROLS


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


def route_of(method, path):
    [route] = [
        r
        for r in app.routes
        if getattr(r, 'path', '') == path and method in getattr(r, 'methods', ())
    ]
    return route


def depends_on(route, dependency):
    return any(
        isinstance(d, params.Depends) and d.dependency is dependency
        for d in route.dependencies
    )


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

    def test_what_changes_anything_is_the_controls_alone(self):
        """alfred watches: every other route there reads."""
        assert {(m, p) for m, p in mounted() if m != 'GET'} == CONTROLS

    @pytest.mark.parametrize('method,path', sorted(INVENTORY))
    def test_each_is_behind_a_session(self, method, path):
        assert depends_on(route_of(method, path), current_active_user)

    @pytest.mark.parametrize('method,path', sorted(CONTROLS))
    def test_each_control_is_an_admin_s_and_no_other_page_s(self, method, path):
        route = route_of(method, path)
        assert depends_on(route, current_active_superuser)
        assert depends_on(route, from_alfreds_own_page)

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
        assert not inspect.iscoroutinefunction(route_of(method, path).endpoint)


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
            'excluded_other_job': 0,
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

    def test_from_a_hub_that_keeps_no_recordings_they_are_not_known(
        self, client, watcher
    ):
        watched_job(watcher)
        body = client.get(f'/workshop/jobs/{JOB_ID}/report').json()
        assert body['recordings'] is None
        assert body['said'].startswith('The hub keeps no recordings; ')
        watcher.take_recordings([])
        body = client.get(f'/workshop/jobs/{JOB_ID}/report').json()
        assert body['recordings']['segments'] == 0
        assert body['said'].startswith('No camera recorded the job; ')

    def test_a_gap_of_nothing_or_less_is_refused_by_the_framework(
        self, client, watcher
    ):
        watched_job(watcher)
        assert (
            client.get(f'/workshop/jobs/{JOB_ID}/report?gap_seconds=0').status_code
            == 422
        )


class TestTheTimelapse:
    def lapse(self, client, **params):
        return client.get(f'/workshop/jobs/{JOB_ID}/timelapse', params=params)

    def test_the_pictures_taken_in_the_job_as_image_clips_at_the_hub(
        self, client, watcher
    ):
        watched_job(watcher)
        body = self.lapse(client, seconds_each=1).json()
        assert body['format'] == 'alfred.job-timelapse/1' and body['pictures'] == 6
        first = body['edl']['clips'][0]
        assert (first['type'], first['start'], first['duration']) == ('image', 0.0, 1)
        assert first['name'].startswith(f'{URL}/photos/pictures/file?path=captures/')
        assert body['name'] == 'Timelapse of bracket'

    def test_a_server_that_does_not_allow_the_hub_says_so_and_still_gives_the_edit(
        self, client, watcher, monkeypatch
    ):
        monkeypatch.setattr(config, 'REMOTE_MEDIA_HOSTS', frozenset())
        watched_job(watcher)
        body = self.lapse(client).json()
        assert body['renderable'] is False and body['edl']['clips']
        assert 'ALFRED_REMOTE_MEDIA_HOSTS' in body['problems'][0]

    def test_a_server_that_allows_it_can_take_the_edit_as_it_stands(
        self, client, watcher, monkeypatch
    ):
        monkeypatch.setattr(config, 'REMOTE_MEDIA_HOSTS', frozenset({'127.0.0.1'}))
        watched_job(watcher)
        body = self.lapse(client).json()
        assert (body['renderable'], body['problems']) == (True, [])

    def test_a_job_with_no_picture_in_it_is_not_renderable_and_says_why(
        self, client, watcher
    ):
        watched_job(watcher)
        watcher.take_pictures([])
        body = self.lapse(client).json()
        assert body['renderable'] is False
        assert body['problems'] == ['no picture was taken during the job']

    def test_a_time_each_picture_is_shown_that_is_not_a_time_is_refused(
        self, client, watcher
    ):
        watched_job(watcher)
        assert self.lapse(client, seconds_each=0).status_code == 422

    def test_with_no_hub_it_is_the_same_503(self, client, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        assert self.lapse(client).json()['code'] == 'workshop_missing'

    def test_nothing_is_created_or_rendered(self, client, watcher):
        watched_job(watcher)
        assert self.lapse(client).status_code == 200


class TestTheCut:
    def cut(self, client, **params):
        return client.get(f'/workshop/jobs/{JOB_ID}/cut', params=params)

    def test_each_stage_as_video_clips_of_the_hub_s_recordings(
        self, client, watcher, monkeypatch
    ):
        monkeypatch.setattr(config, 'REMOTE_MEDIA_HOSTS', frozenset({'127.0.0.1'}))
        watched_job(watcher)
        watcher.take_recordings(RECORDINGS)
        body = self.cut(client, each=5).json()
        assert body['format'] == 'alfred.job-cut/1' and body['seconds'] == 15.0
        first = body['edl']['clips'][0]
        assert (first['type'], first['inpoint'], first['outpoint']) == (
            'video',
            0.0,
            5.0,
        )
        assert first['name'].startswith(f'{URL}/photos/recordings/file?path=captures/')
        assert [s['stage'] for s in body['stages']] == [
            'starting',
            'heating',
            'printing',
            'finishing',
        ]
        assert body['name'] == 'The print of bracket, by stage'
        # The hub's recorder writes WebM where the browser can; the renderer
        # fetches MP4 alone among videos, and the answer says so.
        assert body['types'] == {'video/webm': 3}
        assert (body['renderable'], body['problems']) == (
            False,
            [
                '3 of the 3 clips name recordings of video/webm, and the renderer '
                'fetches video/mp4 alone among videos'
            ],
        )

    def test_recordings_the_renderer_fetches_are_renderable(
        self, client, watcher, monkeypatch
    ):
        monkeypatch.setattr(config, 'REMOTE_MEDIA_HOSTS', frozenset({'127.0.0.1'}))
        watched_job(watcher)
        watcher.take_recordings(
            [
                {**r, 'type': 'video/mp4', 'path': r['path'][:-4] + 'mp4'}
                for r in RECORDINGS
            ]
        )
        body = self.cut(client, each=5).json()
        assert body['types'] == {'video/mp4': 3}
        assert (body['renderable'], body['problems']) == (True, [])

    def test_a_hub_the_server_may_not_fetch_from_is_said_beside_the_type(
        self, client, watcher, monkeypatch
    ):
        monkeypatch.setattr(config, 'REMOTE_MEDIA_HOSTS', frozenset())
        watched_job(watcher)
        watcher.take_recordings(RECORDINGS)
        body = self.cut(client, each=5).json()
        assert body['renderable'] is False and len(body['problems']) == 2
        assert 'ALFRED_REMOTE_MEDIA_HOSTS' in body['problems'][0]
        assert 'video/webm' in body['problems'][1]

    def test_one_camera_alone(self, client, watcher):
        watched_job(watcher)
        watcher.take_recordings(RECORDINGS)
        body = self.cut(client, each=600, camera='camera_2').json()
        assert body['seconds'] == 60.0 and body['camera'] == 'camera_2'

    def test_a_job_nobody_recorded_is_not_renderable_and_says_why(
        self, client, watcher
    ):
        watched_job(watcher)
        body = self.cut(client).json()
        assert body['renderable'] is False and body['edl']['clips'] == []
        assert body['problems'] == ['no recording of the job was kept']
        named = self.cut(client, camera='camera_9').json()
        assert named['problems'] == ['no recording of the job was kept from camera_9']

    def test_a_length_that_is_not_one_is_refused(self, client, watcher):
        watched_job(watcher)
        assert self.cut(client, each=0).status_code == 422

    def test_with_no_hub_it_is_the_same_503(self, client, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', None)
        assert self.cut(client).json()['code'] == 'workshop_missing'


ANSWERS = Path(__file__).parents[2] / 'website' / 'e2e' / 'workshop-answers.js'
ANSWERS_HEAD = '''/**
 * What alfred's own routes answer for the recorded job of
 * tests/unit/workshop_world.py (a print of half an hour; pictures before it, in
 * it, after it, with no time and from another site's camera; two cameras'
 * recordings of it and one of another job), taken from `GET /workshop`,
 * `GET /workshop/jobs/{id}/timeline` and `.../report?gap_seconds=120`.
 * workshop.spec.js answers the page's reads with it, as no hub runs in this stack.
 * tests/unit/test_workshop_routes.py makes it, and fails when it is not what
 * the routes answer: ALFRED_WRITE_PAGE_ANSWERS=1 writes it again.
 */
module.exports = '''


class TestThePagesAnswers:
    """The page test's answers are a copy of the routes', not an account of
    them: made here from the routes, and compared with the file."""

    def test_the_page_test_answers_what_the_routes_answer(
        self, client, watcher, monkeypatch
    ):
        monkeypatch.setattr(config, 'WORKSHOP_POLL', 10)
        watched_job(watcher)
        watcher.take_recordings(RECORDINGS)
        watcher.reports[JOB_ID] = {
            'state': 'posted',
            'attempts': 1,
            'at': '2026-11-16T20:30:25+00:00',
            'segments': len(RECORDINGS) - 1,
        }
        made = {
            'state': client.get('/workshop').json(),
            'timeline': client.get(f'/workshop/jobs/{JOB_ID}/timeline').json(),
            'report': client.get(
                f'/workshop/jobs/{JOB_ID}/report', params={'gap_seconds': 120}
            ).json(),
        }
        text = ANSWERS_HEAD + json.dumps(made, indent=2, sort_keys=True) + '\n'
        if os.environ.get('ALFRED_WRITE_PAGE_ANSWERS'):
            ANSWERS.write_text(text)
        assert ANSWERS.read_text() == text, (
            'website/e2e/workshop-answers.js is not what the routes answer: '
            'ALFRED_WRITE_PAGE_ANSWERS=1 pytest tests/unit/test_workshop_routes.py '
            'writes it again'
        )
