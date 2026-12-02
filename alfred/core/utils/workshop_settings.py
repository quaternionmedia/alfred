"""What alfred follows the workshop with, and where each came from.

Four settings: the hub's address (`hub`), the seconds between the watcher's reads
of it (`poll`), whether the watcher follows it as alfred starts (`start`), and the
token alfred says what it found with. Each is what was kept -- through
`PUT /workshop/settings` and `PUT /workshop/token`, by a person or by the hub that
started alfred -- else the environment's (`ALFRED_WORKSHOP_URL`,
`ALFRED_WORKSHOP_POLL`, `ALFRED_WORKSHOP_START`, `ALFRED_WORKSHOP_TOKEN`), else the
default: no hub, `WORKSHOP_POLL_DEFAULT` seconds, and following wherever a hub is
named.

What is kept is two files in `ALFRED_STATE_DIR`, each written whole and readable
by this account alone: `workshop.json`, the settings; `workshop-token`, the token
and the hub it was kept for. A token is sent to the hub it was given for and to no
other: the kept one to the hub it was kept for, the environment's to the
environment's hub. A hub chosen since is sent neither. No route answers a token
back, and no sentence here repeats one.

Every read is of the files as they stand, so a setting kept takes effect from the
next request made of the hub; `workshop_watch.retune` wakes a watcher that runs.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlsplit

from alfred import config

SETTINGS_FORMAT = 'alfred.workshop-settings/1'
TOKEN_FORMAT = 'alfred.workshop-token/1'
SETTINGS_FILE = 'workshop.json'
TOKEN_FILE = 'workshop-token'
# Where a kept file that does not read is moved when settings are next kept.
SET_ASIDE = '.unreadable'
NAMES = ('hub', 'poll', 'start')
# Seconds the watcher may be kept to between reads of the hub. The hub's stream
# says each change as it happens; this is how fine a stage's bounds are known.
POLL_SECONDS = (1, 60)
# The longest token kept: the hub's are far shorter.
TOKEN_MOST = 1024


@dataclass(frozen=True)
class Settings:
    """The workshop's settings as they stand."""

    hub: Optional[str]
    poll: float
    start: bool
    # The member's secret from the hub's table. Never in a repr, a log or a state.
    token: Optional[str] = field(default=None, repr=False, compare=False)
    # Where each came from: "kept", "environment" or "default"; the token's is
    # "kept", "environment" or None where none is sent.
    came_from: dict = field(default_factory=dict, compare=False)
    # The hub the kept token is for, or None where none is kept.
    token_kept_for: Optional[str] = field(default=None, compare=False)


def folder() -> Path:
    return Path(config.STATE_DIR)


def settings_path() -> Path:
    return folder() / SETTINGS_FILE


def token_path() -> Path:
    return folder() / TOKEN_FILE


# --- reading ------------------------------------------------------------------


def _kept_read(quiet: bool = False) -> dict:
    """What was kept, or nothing where nothing was. A file that does not read --
    not JSON, not UTF-8, not readable by this account -- is a ValueError, and with
    `quiet` read as nothing kept."""
    path = settings_path()
    try:
        text = path.read_text(encoding='utf-8')
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        if quiet:
            return {}
        raise ValueError(
            f'it cannot be read ({getattr(exc, "strerror", None) or type(exc).__name__})'
        ) from None
    try:
        data = json.loads(text)
    except ValueError:
        if quiet:
            return {}
        raise ValueError('it is not JSON') from None
    if not isinstance(data, dict) or not isinstance(data.get('settings'), dict):
        if quiet:
            return {}
        raise ValueError('it holds no settings')
    return {k: v for k, v in data['settings'].items() if k in NAMES}


def _token_read() -> Optional[Tuple[str, str]]:
    """The kept token and the hub it was kept for, `(hub, token)`, or None where
    none is kept. ValueError for a file that cannot be read, whose message never
    holds what is in it."""
    path = token_path()
    try:
        text = path.read_text(encoding='ascii')
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(
            f'{path} cannot be read ({type(exc).__name__}): forget the token '
            '(DELETE /workshop/token) and keep it again'
        ) from None
    try:
        data = json.loads(text)
        hub, token = data['hub'], data['token']
        if (
            data.get('format') != TOKEN_FORMAT
            or not isinstance(hub, str)
            or not isinstance(token, str)
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError(
            f'{path} cannot be read (it names no hub it is for): forget the token '
            '(DELETE /workshop/token) and keep it again'
        ) from None
    return (hub, token) if token.strip() else None


def hub_problem(value) -> Optional[str]:
    """Why `value` cannot be kept as the hub, in a sentence, or None where it can:
    an origin, `http(s)://host[:port]`, as apothecary's hub is reached."""
    if not isinstance(value, str):
        return 'the hub is an address, http://host[:port]'
    parts = urlsplit(value.strip())
    try:
        host = parts.hostname
        parts.port  # noqa: B018 - raises for a port that is not a number
    except ValueError:
        return f'the hub {value!r} has a port that is not a number'
    if parts.scheme not in ('http', 'https') or not host:
        return f'the hub {value!r} is not an address: give http://host[:port]'
    if (
        parts.username
        or parts.password
        or parts.path.strip('/')
        or parts.query
        or parts.fragment
    ):
        return f'the hub {value!r} is not an origin: give http://host[:port], no path'
    return None


def _problems_of(values: dict) -> list:
    found = []
    for name in values:
        if name not in NAMES:
            found.append(
                f'{name!r} is no workshop setting; they are {", ".join(NAMES)}'
            )
    if 'hub' in values:
        problem = hub_problem(values['hub'])
        if problem:
            found.append(problem)
    if 'poll' in values:
        low, high = POLL_SECONDS
        poll = values['poll']
        if (
            isinstance(poll, bool)
            or not isinstance(poll, int)
            or not low <= poll <= high
        ):
            found.append(f'poll is a whole number of seconds from {low} to {high}')
    if 'start' in values and not isinstance(values['start'], bool):
        found.append('whether alfred follows the hub as it starts is true or false')
    return found


def problems() -> list:
    """Each setting that cannot be read as it stands, in a sentence: a kept file
    that does not read, a kept value that cannot be used, a token file that does
    not read. Empty where every one reads."""
    found = []
    try:
        kept = _kept_read()
    except ValueError as exc:
        found.append(
            f'{settings_path()} does not read ({exc}): keep the settings again, and it '
            f'is set aside as {SETTINGS_FILE}{SET_ASIDE}'
        )
        kept = {}
    found += [f'{p} (kept in {settings_path()})' for p in _problems_of(kept)]
    try:
        _token_read()
    except ValueError as exc:
        found.append(str(exc))
    return found


def current() -> Settings:
    """The settings as they stand. A kept value that cannot be used now is left
    out, so its setting is the environment's or the default (`problems` says so);
    a token file that does not read is no token."""
    kept = {
        name: value
        for name, value in _kept_read(quiet=True).items()
        if not _problems_of({name: value})
    }
    try:
        token_kept = _token_read()
    except ValueError:
        token_kept = None
    came = {}

    def chosen(name, from_env, default):
        if name in kept:
            came[name] = 'kept'
            return kept[name]
        if from_env is not None:
            came[name] = 'environment'
            return from_env
        came[name] = 'default'
        return default

    hub = chosen('hub', config.WORKSHOP_URL, None)
    hub = hub.strip().rstrip('/') if isinstance(hub, str) else hub
    poll = chosen('poll', config.WORKSHOP_POLL, config.WORKSHOP_POLL_DEFAULT)
    start = chosen('start', config.WORKSHOP_START, True)
    token, came['token'] = None, None
    if token_kept is not None and hub is not None and token_kept[0] == hub:
        token, came['token'] = token_kept[1], 'kept'
    elif config.WORKSHOP_TOKEN and hub is not None and _env_hub() == hub:
        token, came['token'] = config.WORKSHOP_TOKEN, 'environment'
    return Settings(
        hub=hub,
        poll=poll,
        start=bool(start),
        token=token,
        came_from=came,
        token_kept_for=token_kept[0] if token_kept is not None else None,
    )


def _env_hub() -> Optional[str]:
    url = config.WORKSHOP_URL
    return url.strip().rstrip('/') if url else None


# --- keeping ------------------------------------------------------------------


def keep(changes) -> Settings:
    """Keep any of `hub`, `poll` and `start` over what was kept; `null` takes a
    choice back to the environment's or the default. ValueError naming each that
    cannot be kept, and nothing is written then."""
    if not isinstance(changes, dict):
        raise ValueError('the settings are an object of the settings to change')
    taken_back = {
        name for name, value in changes.items() if value is None and name in NAMES
    }
    values = {name: value for name, value in changes.items() if name not in taken_back}
    found = _problems_of(values)
    if found:
        raise ValueError('; '.join(found))
    try:
        kept = _kept_read()
    except ValueError:
        # What it holds is kept beside, not read as fewer settings.
        kept = {}
        path = settings_path()
        try:
            os.replace(path, path.with_name(path.name + SET_ASIDE))
        except OSError as exc:
            raise ValueError(
                f'{path} does not read, and cannot be set aside: {exc.strerror}'
            ) from None
    for name in taken_back:
        kept.pop(name, None)
    for name, value in values.items():
        kept[name] = value.strip().rstrip('/') if name == 'hub' else value
    _write_whole(
        settings_path(),
        json.dumps({'format': SETTINGS_FORMAT, 'settings': kept}, indent=2) + '\n',
    )
    return current()


def _header_value(text: str) -> bool:
    return text.isascii() and text.isprintable() and ' ' not in text


def keep_token(token) -> Settings:
    """Keep the token the hub gave alfred, for the hub as the settings now stand,
    readable by this account alone. ValueError for no hub to keep it for, or a
    value alfred could not send in a header; the message never repeats it."""
    if (
        not isinstance(token, str)
        or not token.strip()
        or len(token.strip()) > TOKEN_MOST
        or not _header_value(token.strip())
    ):
        raise ValueError(
            "a token is the one the hub's member table holds for alfred: no spaces, "
            f'line breaks or characters beyond ASCII, at most {TOKEN_MOST} of them'
        )
    hub = current().hub
    if hub is None:
        raise ValueError(
            'no hub is set to keep a token for: keep one first (PUT /workshop/settings)'
        )
    _write_whole(
        token_path(),
        json.dumps({'format': TOKEN_FORMAT, 'hub': hub, 'token': token.strip()}) + '\n',
    )
    return current()


def forget_token() -> Settings:
    """The kept token removed; the environment's, if any, is sent again.
    ValueError for one that cannot be removed."""
    path = token_path()
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        raise ValueError(
            f'{path} cannot be removed ({type(exc).__name__}): remove it where alfred runs'
        ) from None
    return current()


def _write_whole(path: Path, text: str) -> None:
    """`text` written beside `path` and moved over it, readable by this account
    alone; a folder made for it is one only this account can enter, and one
    that is there already is left as it is."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.writing')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as out:
            fd = -1
            out.write(text)
    finally:
        if fd != -1:
            os.close(fd)
    os.replace(temporary, path)


# --- saying ------------------------------------------------------------------


def described(settings: Settings, started: bool) -> dict:
    """The settings as a page or the hub reads them: each value and where it came
    from, the token only as whether one is set, each problem, and whether the
    watcher is started. Nothing secret is in it."""
    return {
        'hub': settings.hub,
        'poll': settings.poll,
        'start': settings.start,
        'token': {
            'set': bool(settings.token),
            'from': settings.came_from.get('token'),
            'kept_for': settings.token_kept_for,
        },
        'from': {name: settings.came_from.get(name) for name in NAMES},
        'problems': problems(),
        'listener': {'started': started},
    }
