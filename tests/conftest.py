"""Shared test configuration and fixtures.

`STATIC_DIR` is set before anything imports `alfred.main`, which mounts a
StaticFiles directory at import time and raises if it is missing.

`DB_NAME` is settled here for the same reason: `alfred.config` reads it once,
at import, and every database handle in the app defaults to it.
"""

from os import environ

if not environ.get('STATIC_DIR'):
    environ['STATIC_DIR'] = 'tests/dist'

# JWTs need a key to sign with, and nothing in pytest.yml provides one -- the
# dev stack reads it from `.secret_key`, which the test container does not
# load. Without it every login answers 500 (PyJWT is handed None), so no test
# could hold a session. Test-only: nothing outside pytest ever sees it.
if not environ.get('ALFRED_SECRET_KEY'):
    environ['ALFRED_SECRET_KEY'] = 'test-only-signing-key-never-used-outside-pytest'

# Each xdist worker gets a database of its own.
#
# The `needs_db` tier runs the whole app in-process against a real MongoDB, and
# the suite runs with `-n auto`. Sharing one database, one worker's projects
# would turn up in another's "you only see your own" assertions, and every
# worker's startup seeding would race the others'. Only when DB_URL is set:
# without it there is no database to share and nothing to name.
#
# The base is remembered in its own variable because workers inherit the
# controller's environment -- deriving it from DB_NAME again would stack a
# second suffix onto the controller's.
if environ.get('DB_URL'):
    _base = environ.setdefault(
        'ALFRED_TEST_DB_BASE', environ.get('DB_NAME') or 'alfred'
    )
    environ['DB_NAME'] = f"{_base}_test_{environ.get('PYTEST_XDIST_WORKER', 'main')}"

import itertools  # noqa: E402
import shutil  # noqa: E402

import pytest  # noqa: E402
from otto.models import Clip, Edl, TemplateData  # noqa: E402

# --- what alfred keeps for itself ---------------------------------------------
#
# The workshop's kept settings and token are files in ALFRED_STATE_DIR, read on
# every request made of the hub. Each test has a folder of its own, made only
# where something is kept, so none reads what another kept, or what this
# machine's alfred keeps in ~/.local/state/alfred.

_state_folders = itertools.count()


@pytest.fixture(autouse=True)
def _a_state_folder_of_its_own(monkeypatch, tmp_path_factory):
    from alfred import config

    folder = tmp_path_factory.getbasetemp() / 'alfred-state' / str(next(_state_folders))
    monkeypatch.setattr(config, 'STATE_DIR', str(folder))
    return folder


# --- environment markers --------------------------------------------------
#
# Registering a marker in pyproject.toml only names it; nothing acts on it.
# Without this hook a needs_docker test on a machine with no docker binary
# raises FileNotFoundError from subprocess, which reads as a broken test suite
# rather than an absent tool. `./al pytest` runs in a container that has no
# Docker CLI, so that is not a hypothetical.
#
# Skip on absence, never on failure: if the tool is present and the test fails,
# that is a real result and must stay red.


def _has_docker():
    return shutil.which('docker') is not None


def _has_ffmpeg():
    """Resolve ffmpeg the way the code under test does, not via PATH.

    A PATH check is wrong here and quietly costs coverage: moviepy encodes
    through imageio_ffmpeg's bundled binary, so the real encode test passes on
    machines with no ffmpeg on PATH at all -- this one included. Probing PATH
    skipped a test that was passing, which is worse than the error it was
    meant to prevent, because a skip looks like a pass.
    """
    if shutil.which('ffmpeg'):
        return True
    try:
        import imageio_ffmpeg

        return bool(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return False


def _has_imagemagick():
    """Not "is convert installed" -- "can it draw text".

    The binary being present proves nothing: the API image had ImageMagick
    and zero fonts, because a bind mount of an empty host directory replaced
    the image's font directory. `convert` ran fine and every text template
    returned None. The only probe worth making is the operation itself.
    """
    try:
        from moviepy.editor import TextClip

        return TextClip('probe', fontsize=12, color='white') is not None
    except Exception:
        return False


def _has_db():
    """Whether this run was given a database, not whether it answers.

    Absence skips; a database that was promised and does not answer fails,
    loudly, in the `api` fixture. pytest.yml always provides one, so a skipped
    `needs_db` test there would be the database tier quietly not running --
    exactly the skip-that-looks-like-a-pass this file is careful about. Never
    falls back to localhost: a developer's own MongoDB on 27017 is not a test
    database.
    """
    return bool(environ.get('DB_URL'))


def apothecary_python():
    """The Python of the apothecary checkout `ALFRED_FAMILY_APOTHECARY` names
    (the variable `./al family` reads for a sibling checkout), or None: no
    checkout named, or one with no `.venv` of its own. Nothing is installed
    into it and nothing is written to it."""
    named = environ.get('ALFRED_FAMILY_APOTHECARY', '').strip()
    if not named:
        return None
    from pathlib import Path

    for candidate in ('bin/python', 'Scripts/python.exe'):
        path = Path(named).expanduser() / '.venv' / candidate
        if path.is_file():
            return path
    return None


def _has_apothecary():
    return apothecary_python() is not None


_EXTERNAL_TOOLS = {
    'needs_docker': (_has_docker, 'no docker binary available'),
    'needs_ffmpeg': (_has_ffmpeg, 'no ffmpeg available to moviepy'),
    'needs_imagemagick': (_has_imagemagick, 'ImageMagick cannot render text here'),
    'needs_db': (_has_db, 'DB_URL is not set, so there is no MongoDB to test against'),
    'needs_apothecary': (
        _has_apothecary,
        'ALFRED_FAMILY_APOTHECARY names no apothecary checkout with a .venv, '
        'so there is no simulated server to watch (docs/workshop.md)',
    ),
}


def pytest_collection_modifyitems(config, items):
    available = {marker: probe() for marker, (probe, _) in _EXTERNAL_TOOLS.items()}
    for item in items:
        for marker, (_, reason) in _EXTERNAL_TOOLS.items():
            if marker in item.keywords and not available[marker]:
                item.add_marker(pytest.mark.skip(reason=reason))


# --- builders -------------------------------------------------------------
#
# Tests build configs as plain dicts wherever the point is what the API
# accepts, and as models where the point is engine behavior. The dict form is
# what actually arrives over HTTP, so validating models built from dicts
# tests the real path.


def clip_dict(**overrides):
    """A minimal video clip as the editor would serialise it."""
    base = {
        'type': 'video',
        'name': 'https://example.test/clip.mp4',
        'duration': 5.0,
        'inpoint': 0.0,
        'outpoint': 5.0,
        'start': 0.0,
    }
    base.update(overrides)
    return base


def edl_dict(clips=None, **overrides):
    base = {'clips': clips if clips is not None else [clip_dict()]}
    base.update(overrides)
    return base


def render_dict(**overrides):
    """A render request as the API would receive it."""
    base = {
        'edl': edl_dict(),
        'name': 'test render',
        'project': 'testproject',
        'width': 1920,
        'height': 1080,
        'fps': 30.0,
    }
    base.update(overrides)
    return base


@pytest.fixture
def template_clip():
    """A clip needing no media file, so the engine can build it offline.

    Named for a real template: the engine refuses any name outside its
    registry, and this one said `color`, which is not a template.
    """
    return Clip(
        type='template',
        name='makeColor',
        duration=1.0,
        data=TemplateData(color='#ff0000'),
    )


@pytest.fixture
def template_edl(template_clip):
    return Edl(clips=[template_clip])


# --- fakes ----------------------------------------------------------------


class FakeHeadResponse:
    """Stands in for `requests.head` in `otto.getdata.download`."""

    def __init__(self, content_type='video/mp4', content_length='1000'):
        self.headers = {}
        if content_type is not None:
            self.headers['content-type'] = content_type
        if content_length is not None:
            self.headers['content-length'] = content_length


@pytest.fixture
def fake_head(monkeypatch):
    """Install a fake HEAD; returns a setter for the response to serve."""

    state = {'response': FakeHeadResponse()}

    def _head(url, allow_redirects=False):
        return state['response']

    monkeypatch.setattr('otto.getdata.head', _head)

    def _set(**kwargs):
        state['response'] = FakeHeadResponse(**kwargs)

    return _set


@pytest.fixture
def recorded_downloads(monkeypatch):
    """Record calls to `download_url` instead of fetching anything."""
    calls = []

    def _download_url(url, filename):
        calls.append((url, filename))

    monkeypatch.setattr('otto.getdata.download_url', _download_url)
    return calls


@pytest.fixture
def recorded_encode(monkeypatch):
    """Capture the kwargs `renderMultitrack` hands the encoder.

    Asserting on what the encoder is *asked* for keeps output-selection tests
    fast and deterministic; actually encoding is IS-4's job.
    """
    calls = []

    def _write_videofile(self, filename, **kwargs):
        # `size` comes off the clip, not the kwargs: the requested resolution
        # is baked into the composite rather than passed to the encoder, so
        # without capturing it here nothing can assert that moviesize survived
        # the trip from renderMultitrack into the clip graph.
        calls.append({'filename': filename, 'size': tuple(self.size), **kwargs})

    monkeypatch.setattr(
        'moviepy.video.VideoClip.VideoClip.write_videofile',
        _write_videofile,
        raising=True,
    )
    return calls
