"""The workshop's hub, as alfred reaches it -- from here and nowhere else.

A sibling app, apothecary, drives a printer and a router and keeps what it
knows as *surfaces*: the jobs, the pictures its cameras took, a machine's last
poll. alfred watches them, lines the pictures up against a job's stages, and
says what it found back. It drives nothing: no machine command is sent, ever.

This module is the one place that knows how the hub is reached, and it is
optional as the audio engine is: with no hub set (`workshop_settings`: kept with
`PUT /workshop/settings`, else `ALFRED_WORKSHOP_URL`) there is nothing to ask,
and `problem()` says so. It sends exactly two kinds of request,
and refuses any other before it leaves the process (`allowed`):

- `GET /surfaces`, `GET /surfaces/<name>` and the event stream
  `GET /surfaces/events`, which read;
- `POST /surfaces/contributed`, which says what alfred found (`observe`).

What it offers alfred:

- `read_jobs()`, `read_pictures()`, `read_observed()` -- the surfaces as the
  hub keeps them now;
- `follow(names, seconds)` -- the hub's server-sent events, parsed (`parse`)
  and read (`interpret`) into `Change`, `Following`, `Missed`, `Comment` and
  `Unreadable`;
- `observe(...)` -- one observation, kept by the hub or refused with its reason;
- `status()` -- whether there is a hub, and whether it answers.

Every failure is a `WorkshopError` with one line for a person naming the hub:
`NoWorkshop` (none configured), `WorkshopRefused` (the hub answered 4xx: its
status is kept) and `WorkshopFailed` (it could not be reached, broke, or
answered something that is not an answer).
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable, Iterator, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from alfred import config
from alfred.core.utils import workshop_settings

# The name the hub's member table knows alfred by.
MEMBER = 'alfred'

# What the hub's change events and observations are formatted as.
CHANGE_FORMAT = 'apothecary.surface-change/1'

# How the hub's per-member secret is sent: a bearer token, on an observation.
TOKEN_HEADER = 'Authorization'

# The largest body the hub keeps in one observation, in bytes.
BODY_MOST = 16 * 1024

# A failure's line, at most.
REASON_LIMIT = 300

# `GET /surfaces` and `GET /surfaces/<name>`: the list, a surface, the stream.
READ_PATH = re.compile(r'/surfaces(?:/[a-z][a-z0-9_]{0,39})?')
OBSERVE_PATH = '/surfaces/contributed'
WORD = re.compile(r'[a-z][a-z_]{0,39}')


class WorkshopError(Exception):
    """The hub could not be asked, or would not say. The message is one line."""


class NoWorkshop(WorkshopError):
    """There is no hub to ask: none configured, or the setting is not an address."""


class WorkshopRefused(WorkshopError):
    """The hub answered, and said no: `status` is its 4xx."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


class WorkshopFailed(WorkshopError):
    """The hub could not be reached, broke, or answered nonsense."""


class NotAllowed(WorkshopError):
    """A request this module does not make. Raised before anything is sent."""


# --- what may be asked -------------------------------------------------------


def allowed(method: str, path: str) -> bool:
    """Whether alfred makes this request of the hub: a read of a surface, or
    the one observation. Nothing else, the machines' own routes among it."""
    method = method.upper()
    if method == 'GET':
        return READ_PATH.fullmatch(path) is not None
    if method == 'POST':
        return path == OBSERVE_PATH
    return False


# --- server-sent events, parsed ---------------------------------------------


@dataclass(frozen=True)
class Frame:
    """One thing on the wire: an event with its fields, or a comment line."""

    event: str
    data: str = ''
    id: Optional[str] = None
    comment: bool = False


def parse(lines: Iterable[str]) -> Iterator[Frame]:
    """Server-sent events from lines (no line ending) of a stream.

    A comment (`: still here`) is a `Frame` at once; an event is one when its
    blank line arrives, with `message` for an event that names none, its `data`
    lines joined by newlines, and the last `id`. A stream that ends inside an
    event drops it, as the standard has it: the event was never finished. A
    field it does not know (`retry`) is ignored.
    """
    event, data, last = None, [], None
    for raw in lines:
        line = raw.rstrip('\r\n')
        if not line:
            if data or event is not None:
                yield Frame(event or 'message', '\n'.join(data), last)
            event, data, last = None, [], None
            continue
        if line.startswith(':'):
            yield Frame('comment', line[1:].lstrip(' '), comment=True)
            continue
        name, colon, value = line.partition(':')
        if colon and value.startswith(' '):
            value = value[1:]
        if name == 'event':
            event = value
        elif name == 'data':
            data.append(value)
        elif name == 'id' and '\0' not in value:
            last = value


@dataclass(frozen=True)
class Change:
    """A surface's owner said it changed: `body` is what it is now."""

    seq: int
    surface: str
    key: Optional[str]
    at: Optional[str]
    body: Any
    frame: str = 'none'


@dataclass(frozen=True)
class Following:
    """The stream's opening: the surfaces it follows."""

    names: Tuple[str, ...]


@dataclass(frozen=True)
class Missed:
    """The reader fell behind and `count` changes were let go: read again."""

    count: int


@dataclass(frozen=True)
class Comment:
    text: str


@dataclass(frozen=True)
class Unreadable:
    """A frame that is not one the hub is known to send, or is malformed."""

    why: str


def interpret(frame: Frame):
    """What a frame says: a `Change`, `Following`, `Missed`, `Comment`, or an
    `Unreadable` that says why not. Never raises."""
    if frame.comment:
        return Comment(frame.data)
    try:
        data = json.loads(frame.data)
    except ValueError:
        return Unreadable(f'{frame.event}: its data is not JSON')
    if not isinstance(data, dict):
        return Unreadable(f'{frame.event}: its data is not an object')
    if frame.event == 'change':
        seq = data.get('seq')
        if data.get('format') != CHANGE_FORMAT:
            return Unreadable(f'change: not {CHANGE_FORMAT}')
        if isinstance(seq, bool) or not isinstance(seq, int):
            return Unreadable('change: no seq')
        if not isinstance(data.get('surface'), str):
            return Unreadable('change: no surface')
        key, at = data.get('key'), data.get('at')
        return Change(
            seq=seq,
            surface=data['surface'],
            key=key if isinstance(key, str) else None,
            at=at if isinstance(at, str) else None,
            body=data.get('body'),
            frame=data.get('frame') if isinstance(data.get('frame'), str) else 'none',
        )
    if frame.event == 'surfaces':
        names = data.get('following')
        if isinstance(names, list) and all(isinstance(n, str) for n in names):
            return Following(tuple(names))
        return Unreadable('surfaces: no list of names')
    if frame.event == 'missed':
        count = data.get('missed')
        if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
            return Missed(count)
        return Unreadable('missed: no count')
    return Unreadable(f'an event this reader does not know: {frame.event}')


# --- configuration ----------------------------------------------------------


def hub_url() -> Optional[str]:
    """The hub as the settings stand: kept, else the environment's."""
    return workshop_settings.current().hub


def _token() -> Optional[str]:
    """The token sent to the hub as the settings stand, or None."""
    return workshop_settings.current().token


def describe(url=None) -> Optional[str]:
    """The hub's address as it may be shown and stored: no credentials, no
    query."""
    url = url if url is not None else hub_url()
    if not url:
        return None
    parts = urlsplit(url)
    host = parts.hostname or ''
    if ':' in host:
        host = f'[{host}]'
    if parts.port:
        host = f'{host}:{parts.port}'
    return urlunsplit((parts.scheme, host, parts.path.rstrip('/'), '', ''))


def problem() -> Optional[str]:
    """Why no hub can be asked right now, or None when one can. Configuration
    only: whether it answers is `status()`'s question, and costs a request."""
    url = hub_url()
    if not url:
        return (
            'No workshop is configured: keep the address of apothecary\'s hub '
            '(PUT /workshop/settings) or set ALFRED_WORKSHOP_URL to it, such as '
            'http://127.0.0.1:6283 (docs/workshop.md).'
        )
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        return f'ALFRED_WORKSHOP_URL must be an http(s) URL, not {describe(url)!r}.'
    return None


# --- talking to it ----------------------------------------------------------


class HttpTransport:
    """The real way to the hub: `httpx`, no proxy from the environment (the
    hub is on this machine), no redirects followed."""

    def __init__(self, url: str, timeout: float):
        self.url = url.rstrip('/')
        self.timeout = timeout

    def request(self, method, path, params=None, body=None, headers=None):
        import httpx

        with httpx.Client(timeout=self.timeout, trust_env=False) as client:
            res = client.request(
                method,
                self.url + path,
                params=params or None,
                json=body,
                headers=headers or None,
            )
        try:
            answer = res.json()
        except ValueError:
            answer = None
        return res.status_code, answer

    def stream(self, path, params=None):
        import httpx

        with httpx.Client(timeout=self.timeout, trust_env=False) as client:
            with client.stream('GET', self.url + path, params=params or None) as res:
                if res.status_code != 200:
                    res.read()
                    raise WorkshopRefused(
                        f'it answered {res.status_code} to the stream', res.status_code
                    )
                yield from res.iter_lines()


def transport():
    """What reaches the hub. A test replaces it with a stand-in that answers
    from memory; no running process does."""
    return HttpTransport(hub_url(), config.WORKSHOP_TIMEOUT)


def _line(text) -> str:
    for token in {_token(), config.WORKSHOP_TOKEN} - {None, ''}:
        text = str(text).replace(token, '…')
    lines = str(text).strip().splitlines()
    line = lines[0].strip() if lines else ''
    where = describe()
    if where and where not in line:
        line = (
            f'the workshop at {where}: {line}'
            if line
            else f'the workshop at {where} failed'
        )
    if len(line) > REASON_LIMIT:
        line = line[: REASON_LIMIT - 3].rstrip() + '...'
    return line


def _guard(method, path, params):
    if not allowed(method, path):
        raise NotAllowed(f'alfred does not make {method} {path} of the workshop')
    for name in params or ():
        if not WORD.fullmatch(name):
            raise NotAllowed(f'{name!r} is not a word a surface is asked with')
    reason = problem()
    if reason:
        raise NoWorkshop(reason)


def _call(method, path, params=None, body=None, headers=None):
    """`method path`, answered as (status, parsed JSON or None). The one place a
    request to the hub is made, and it blocks. Only what `allowed` names is
    sent; a transport's own failure is a `WorkshopFailed`."""
    _guard(method, path, params)
    try:
        return transport().request(method, path, params, body, headers)
    except WorkshopError:
        raise
    except Exception as exc:  # noqa: BLE001 - unreachable, timed out, or worse
        raise WorkshopFailed(_line(str(exc) or type(exc).__name__)) from exc


def _stream(path, params=None):
    """The hub's stream, line by line: the second place a request is made, and
    reading it blocks until the hub says something or the stream ends."""
    _guard('GET', path, params)
    try:
        yield from transport().stream(path, params)
    except WorkshopError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise WorkshopFailed(_line(str(exc) or type(exc).__name__)) from exc


def _detail(answer) -> str:
    detail = answer.get('detail') if isinstance(answer, dict) else None
    return detail if isinstance(detail, str) else ''


def _read(path, **words):
    status, answer = _call('GET', path, words)
    if 400 <= status < 500:
        raise WorkshopRefused(
            _line(f'it refused this ({status}): {_detail(answer)}'), status
        )
    if status != 200 or not isinstance(answer, dict):
        raise WorkshopFailed(_line(f'it failed ({status}): {_detail(answer)}'))
    return answer


def read_surface(name: str, **words) -> Any:
    """A surface's snapshot, as the hub reads it now."""
    answer = _read(f'/surfaces/{name}', **words)
    snapshot = answer.get('snapshot')
    if not isinstance(snapshot, dict):
        raise WorkshopFailed(_line(f'{name} answered no snapshot'))
    return snapshot


def _listed(name, key, **words) -> list:
    found = read_surface(name, **words).get(key)
    if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
        raise WorkshopFailed(_line(f'{name} did not list its {key}'))
    return found


def read_jobs() -> list:
    """The hub's jobs, as `GET /surfaces/jobs` lists them: running first, then
    the newest. Each is a job without its log."""
    return _listed('jobs', 'jobs')


def read_pictures() -> list:
    """The pictures the hub holds, newest first, each with its `taken_at`."""
    return _listed('pictures', 'pictures')


def read_recordings() -> Optional[list]:
    """The segments the hub's cameras recorded during its jobs, newest first,
    each with its job, its start and its length; None from a hub that keeps no
    recordings (it names no such surface)."""
    try:
        return _listed('recordings', 'recordings')
    except WorkshopRefused as exc:
        if exc.status == 404:
            return None
        raise


def read_observed() -> list:
    """What alfred has already said to the hub about its jobs."""
    return _listed('contributed', 'observations', surface='jobs', by=MEMBER)


def follow(names: Iterable[str], seconds: int) -> Iterator[Any]:
    """The hub's changes to `names` for `seconds`, each read by `interpret`.
    Ends when the hub ends the stream."""
    params = {'names': ','.join(names), 'seconds': str(int(seconds))}
    for frame in parse(_stream('/surfaces/events', params)):
        yield interpret(frame)


def observe(*, at: str, key: str, body: dict) -> dict:
    """Say what the record of one job shows, about the `jobs` surface, in no
    frame. The observation as the hub kept it; `WorkshopRefused` when it would
    not (403: alfred is not in its member table; 404: no such surface; 422: the
    body or frame), with its reason; `ValueError` for a body over its limit."""
    if len(json.dumps(body).encode('utf-8')) > BODY_MOST:
        raise ValueError(f'an observation body is at most {BODY_MOST} bytes')
    chosen = workshop_settings.current()
    token = chosen.token
    status, answer = _call(
        'POST',
        OBSERVE_PATH,
        headers={TOKEN_HEADER: f'Bearer {token}'} if token else None,
        body={
            'by': MEMBER,
            'at': at,
            'surface': 'jobs',
            'frame': 'none',
            'key': key,
            'body': body,
        },
    )
    if status == 201 and isinstance(answer, dict):
        return answer
    if status == 401:
        raise WorkshopRefused(
            _line(
                'the hub wants a token for alfred: it hands one over with '
                'PUT /workshop/token, or set ALFRED_WORKSHOP_TOKEN to the secret in '
                f"the hub's member table ({_detail(answer)})"
                if not token
                else "the hub did not accept alfred's "
                + (
                    'kept token'
                    if chosen.came_from.get('token') == 'kept'
                    else 'ALFRED_WORKSHOP_TOKEN'
                )
                + f' ({_detail(answer)})'
            ),
            status,
        )
    if status == 403:
        raise WorkshopRefused(
            _line(
                f"the hub's member table does not name {MEMBER!r} ({_detail(answer)})"
            ),
            status,
        )
    if 400 <= status < 500:
        raise WorkshopRefused(
            _line(f'it refused the observation ({status}): {_detail(answer)}'), status
        )
    raise WorkshopFailed(_line(f'it failed ({status}): {_detail(answer)}'))


def status() -> dict:
    """Whether a hub is configured and whether it answers, as {configured, ok,
    detail}. Blocking: it lists the surfaces."""
    configured = bool(hub_url())
    reason = problem()
    if reason:
        return {'configured': configured, 'ok': False, 'detail': reason}
    try:
        _read('/surfaces')
    except WorkshopError as exc:
        return {'configured': True, 'ok': False, 'detail': str(exc)}
    return {'configured': True, 'ok': True, 'detail': None}
