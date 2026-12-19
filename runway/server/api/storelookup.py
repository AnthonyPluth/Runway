"""Store lookup (domain/storelookup.py): its settings, and the MapKit JS token Which card? asks for when it looks up the
store you're in. The browser sends Runway neither the location nor the places Apple finds: no route here takes them."""
from __future__ import annotations

import threading
import time
import urllib.parse
from collections import deque

from ...domain import storelookup
from ... import oidc
from ... import validate
from ..common import ApiError, _current, host_allowed, same_site, text

TOKENS_PER_HOUR = 30   # for each signed-in session, and for everyone together when sign-in is off
HOUR = 3600
_issued: dict[str, deque[float]] = {}   # when each session's tokens of the last hour were made (in memory only)
_issued_lock = threading.Lock()
NO_LOOKUP = "Store lookup isn't on."
TOO_MANY = "Too many store lookups this hour. Pick a category instead, or try again later."


def api_store_lookup(conn, _q, _b):
    """For Settings: the switch, the Team ID and Key ID, and whether a private key is saved (never the key)."""
    return storelookup.status(conn)


def api_store_lookup_settings(conn, _q, body):
    """Change the switch, the Team ID, the Key ID or the private key (`clear_key` removes it). Each is checked before
    anything is saved; the reply is what Settings shows, without the key."""
    try:
        storelookup.save(conn, on=validate.on(body["on"]) if "on" in body else None,
                         team_id=text(body["team_id"], "team_id") if "team_id" in body else None,
                         key_id=text(body["key_id"], "key_id") if "key_id" in body else None,
                         key=text(body["private_key"], "private_key") or None if "private_key" in body else None,
                         clear_key=validate.on(body.get("clear_key")))
    except storelookup.StoreLookupError as e:
        raise ApiError(str(e)) from e
    return storelookup.status(conn)


def own_origin() -> str | None:
    """This Runway's origin, as a browser sends it in Origin (scheme, host and a port other than the scheme's own):
    RUNWAY_PUBLIC_URL's, else http:// and the address this request came to. None when neither makes one."""
    public = oidc.config()["public_url"]
    if public:
        scheme, netloc = urllib.parse.urlsplit(public)[:2]
    else:
        scheme, netloc = "http", (getattr(_current, "host", None) or "").strip()
        if not netloc or not host_allowed(netloc):
            return None
    try:
        p = urllib.parse.urlsplit(f"{scheme}://{netloc}")
        host, port = p.hostname, p.port
    except ValueError:
        return None
    if scheme not in ("http", "https") or not host:
        return None
    host = f"[{host}]" if ":" in host else host
    return f"{scheme}://{host}" if port in (None, {"http": 80, "https": 443}[scheme]) else f"{scheme}://{host}:{port}"


def _take_one(who: str, now: float) -> bool:
    """Count a token for `who`, unless it already had TOKENS_PER_HOUR in the last hour. Sessions with none left in the
    last hour are forgotten as it goes."""
    with _issued_lock:
        for k in list(_issued):
            times = _issued[k]
            while times and times[0] <= now - HOUR:
                times.popleft()
            if not times:
                del _issued[k]
        times = _issued.setdefault(who, deque())
        if len(times) >= TOKENS_PER_HOUR:
            return False
        times.append(now)
        return True


def forget_issued() -> None:
    """Start every session's count again (the tests)."""
    with _issued_lock:
        _issued.clear()


@same_site
def api_maptoken(conn, _q, _b):
    """A MapKit JS token for this page (storelookup.token: 5 minutes, this Runway's origin), for a signed-in session.
    404 while the lookup is off or a credential is missing; 429 past TOKENS_PER_HOUR in an hour for the session (one
    count for everyone when sign-in is off)."""
    origin = own_origin()
    if origin is None or not storelookup.usable(conn):
        raise ApiError(NO_LOOKUP, 404)
    who = getattr(_current, "session", None) or "local"
    if not _take_one(who, time.monotonic()):
        raise ApiError(TOO_MANY, 429)
    token = storelookup.token(conn, origin)
    if token is None:
        raise ApiError(NO_LOOKUP, 404)
    return {"token": token, "expires_in": storelookup.TOKEN_SECONDS}
