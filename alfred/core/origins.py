"""Which requests may change how alfred follows the workshop.

The workshop's controls -- `PUT /workshop/settings`, `PUT` and `DELETE
/workshop/token`, `POST /workshop/start` and `/workshop/stop` -- change where
alfred reads from and what secret it sends. They are an admin's
(`current_active_superuser`), and a session is a bearer token, which a browser
never adds to a request by itself. Under `ALFRED_DEV_SKIP_AUTH` every caller is
the dev user, an admin, so a page open in a browser on this machine could make
the browser send them to loopback, and a page whose name is re-pointed at
127.0.0.1 (DNS rebinding) could too. `judge` refuses, for those writes:

- one sent to a name that is not `localhost` or an address: a rebinding page's
  requests carry the name it was loaded from, whether or not its browser sends
  an Origin;
- one the browser marks `Sec-Fetch-Site: cross-site`;
- one whose `Origin` is not alfred's own page at the address it was sent to;
- one that is not `Content-Type: application/json`: no page on another site can
  send that without asking first (a CORS preflight), which alfred never answers,
  however old its browser or whatever it sends of Origin.

A client that is not a browser -- apothecary's server forwarding its window,
curl -- sends no Origin and no Sec-Fetch-Site; it reaches alfred at
127.0.0.1 and says its body is JSON, and is judged by its session alone.
"""

import ipaddress
from typing import Optional, Tuple
from urllib.parse import urlsplit

from fastapi import Request

from .errors import Code, Refusal

WHY = 'docs/workshop.md#who-may'
JSON = 'application/json'


def _host_name(host: str) -> str:
    """The name in a `Host` header: lower-cased, without its port or brackets."""
    host = host.strip().lower()
    if host.startswith('['):
        end = host.find(']')
        return host[1:end] if end > 0 else host[1:]
    name, colon, port = host.rpartition(':')
    return name if colon and port.isdigit() else host


def _not_rebound(name: str) -> bool:
    """A name a page could not have been re-pointed from: `localhost`, which a
    browser keeps to this machine, or an address, which no lookup is made of."""
    if name == 'localhost':
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def judge(headers) -> Optional[Tuple[int, str]]:
    """Why a write to the workshop's controls is refused, as `(status, detail)`,
    or None where it is not. See the module's docstring."""
    host = (headers.get('host') or '').strip().lower()
    if not _not_rebound(_host_name(host)):
        return 403, (
            'alfred takes changes to its workshop only sent to localhost or an '
            f'address, not to {_host_name(host)[:100]!r}, a name a page could have '
            f'been re-pointed from ({WHY})'
        )
    if (headers.get('sec-fetch-site') or '').strip().lower() == 'cross-site':
        return 403, (
            'alfred takes no change to its workshop from a page a browser marks as '
            f'another site (Sec-Fetch-Site: cross-site) ({WHY})'
        )
    origin = headers.get('origin')
    if origin is not None:
        parts = urlsplit(origin.strip().lower().rstrip('/'))
        if parts.scheme not in ('http', 'https') or parts.netloc != host:
            return 403, (
                'alfred takes no change to its workshop from a page at '
                f'{origin[:100]!r}: only from its own ({WHY})'
            )
    kind = (headers.get('content-type') or '').split(';', 1)[0].strip().lower()
    if kind != JSON:
        return 415, (
            f'the workshop\'s controls take Content-Type: {JSON}, with or without a '
            f'body ({WHY})'
        )
    return None


def from_alfreds_own_page(request: Request) -> None:
    """A dependency: refuse what `judge` refuses, with its code."""
    refused = judge(request.headers)
    if refused is not None:
        status, detail = refused
        code = Code.JSON_REQUIRED if status == 415 else Code.PAGE_REFUSED
        raise Refusal(code, detail)
