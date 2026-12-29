"""The HTTP server: who may reach what (sign-in, the CSRF checks, the iPhone app's and assistants' tokens), security
headers, request limits, reading a request's body, sending the answer, and serve(). The API's routes are answered by
routes.dispatch, OAuth for /mcp by oauth_http.py, and the web app's files by static.py."""
from __future__ import annotations

import contextlib
import html
from http.cookies import SimpleCookie
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.parse
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from ..providers import carta
from ..storage import db, env_keys, secretbox
from . import mcp_oauth, mcp_server
from .. import monitoring, oidc
from ..domain import retail, storelookup
from ..storage import settings_keys as sk
from . import mcp_http, oauth_http, routes, static, sync
from .common import (NOT_READ, ApiError, BadJson, Response, _current, body_etag, etag_matches, header_value, host_allowed,
                     server_error)
from .oauth_http import OAUTH_METADATA, OAUTH_PUBLIC
from .sync import background_sync
from .api.retail import EXT_ROUTES, MAX_EXT_BODY, ExtCaller

# Files anyone may fetch: the sign-in pages' look, and what a phone needs to install Runway (it fetches the manifest
# without cookies). None of them hold any data.
PUBLIC_FILES = {"/page.css", "/logo.svg", "/logo-180.png", "/fonts/Geist-Variable.woff2", "/manifest.webmanifest", "/sw.js",
                "/icon-192.png", "/icon-512.png", "/icon-maskable-512.png"}

MAX_JSON_BODY = 1024 * 1024          # API requests are small; anything bigger is refused before it's read
APP_SESSION_SECONDS = 86400          # the iPhone app's web session (POST /auth/app-session): a day, never renewed
REQUEST_TIMEOUT = 60                 # seconds a client may stall while sending or receiving (slow-client protection)
HEADER_DEADLINE = 30                 # seconds to send the request line and headers in all, however it's trickled in
MIN_BODY_RATE = 16 * 1024            # bytes a second a request body must average, on top of REQUEST_TIMEOUT
MAX_CONCURRENT_REQUESTS = 64
CARTA_CALLBACK_WAIT = 25             # seconds the first read after connecting Carta may wait out Carta's limit (a page is loading)
# An OAuth access token in an /api/ext/ call: the only kind taken there, checked as Runway for iPhone's (_ext_caller)
APP_BEARER = re.compile(rf"Bearer\s+{re.escape(mcp_oauth.ACCESS_PREFIX)}\S*", re.I)

# Why a change was refused (the CSRF checks), shown as the app's error message: what was refused, and the usual fix.
NOT_SAME_SITE = ("Blocked a request that didn’t come from Runway’s own address. If you run Runway behind a proxy, check "
                 "RUNWAY_PUBLIC_URL and RUNWAY_ALLOWED_HOSTS.")
NO_APP_HEADER = ("Blocked a change that didn’t come from Runway’s app (it was missing the X-Runway header). Reload the page "
                 "and try again; if you run Runway behind a proxy, make sure it passes that header on.")

# Plaid Link (Settings → Accounts) loads its script and iframe from Plaid; nothing else comes from elsewhere, except
# Apple's MapKit JS while the store lookup is on (MAPKIT_ORIGINS).
PLAID_ORIGINS = "https://cdn.plaid.com"
PLAID_API = "https://production.plaid.com https://sandbox.plaid.com"
# Which card?'s store lookup (domain/storelookup.py), only while it's on with its credentials saved: MapKit JS's script
# (mapkit.core.js and its services library) and its requests (the token check and the points-of-interest search) are on
# Apple's MapKit hosts. A search draws no map, so Apple's other entries for MapKit JS (workers, blob: and images for
# the map's tiles, WebAssembly for drawing it, frames for Look Around) aren't added.
MAPKIT_ORIGINS = "https://*.apple-mapkit.com"


def content_security_policy(nonce: str | None = None, maps: bool = False) -> str:
    """Only Runway's own scripts run (the page's <script> tags carry a per-response nonce; scripts they add, like Plaid
    Link, are trusted through 'strict-dynamic'). No framing, no plugins, no <base> tricks. `maps`: the app's page while
    the store lookup is on, which lets MapKit JS's script and requests in (MAPKIT_ORIGINS); without it the policy is
    exactly what it is with the lookup off."""
    apple = f" {MAPKIT_ORIGINS}" if maps and nonce else ""
    scripts = f"'nonce-{nonce}' 'strict-dynamic' 'self' {PLAID_ORIGINS}{apple}" if nonce else "'self'"
    return ("default-src 'self'; "
            f"script-src {scripts}; "
            "style-src 'self' 'unsafe-inline'; "     # inline style attributes (and Plaid Link) need this
            "img-src 'self' data:; font-src 'self'; "
            f"connect-src 'self' {PLAID_API}{apple}; "
            f"frame-src {PLAID_ORIGINS}; worker-src 'self'; manifest-src 'self'; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def permissions_policy(location: bool = False) -> str:
    """No camera, microphone, payment or USB, ever. `location`: the app's page while the store lookup is usable, which
    may then ask for the location (only once you tap for it); everything else, and the page with the lookup off,
    allows none."""
    return f"camera=(), microphone=(), geolocation=({'self' if location else ''}), payment=(), usb=()"


AUTH_PATHS = {"/auth/login", "/auth/callback", "/auth/logout", "/auth/signed-out", "/auth/app-session"}


def _same_site_get(path: str) -> bool:
    """A GET that uses something up (common.same_site: the store lookup's hourly tokens, one count for everyone with
    sign-in off), so it takes the same-site check every change does. Read from the route the router matches, so no way
    of writing its address that the router answers (a trailing slash, extra slashes) skips the check."""
    hit = routes.match("GET", path)
    return hit is not None and hit.route.same_site


def trace_name(path: str) -> str:
    """A request's name in the error log: its route (/api/transactions/{id}/category), never the ids, names or searches
    in the address, so nothing of yours is in the name."""
    if path.startswith("/api/"):
        if path in EXT_ROUTES:
            return path
        found = routes.match(None, path)   # the route table's own pattern (by any method)
        return found.route.pattern if found else "/api/*"   # nothing answers it (a 404)
    if path in AUTH_PATHS or path in OAUTH_PUBLIC or path in OAUTH_METADATA or path in ("/mcp", "/oauth/authorize", "/carta/callback"):
        return path
    if path.startswith(("/.well-known/", "/oauth/")):
        return path[:path.index("/", 1)] + "/*"   # nothing answers it (a 404)
    return "/"   # the web app's page (and its own routes, like /plaid/oauth)


class Handler(BaseHTTPRequestHandler):
    server_version = "Runway"
    sys_version = ""                  # don't advertise the Python version
    timeout = REQUEST_TIMEOUT
    _set_cookies: list[str]           # cookies for this request's answer, whatever it is (see _user and end_headers)

    def setup(self):
        super().setup()
        self._deadline(HEADER_DEADLINE)

    def finish(self):
        self._deadline(None)
        super().finish()

    def _deadline(self, seconds: float | None) -> None:
        """REQUEST_TIMEOUT is per read, so a client sending a byte every few seconds would never hit it. Server hangs up
        once this overall deadline passes (None: no deadline, while Runway itself is working)."""
        set_deadline = getattr(self.server, "set_deadline", None)
        if set_deadline:
            set_deadline(self.connection, seconds)

    def _read_body(self, n: int) -> bytes:
        self._deadline(REQUEST_TIMEOUT + n / MIN_BODY_RATE)
        try:
            return self.rfile.read(n)
        finally:
            self._deadline(None)

    def log_message(self, fmt, *args):
        pass   # the standard per-request line includes query strings (sign-in codes); log_request writes our own

    def log_request(self, code="-", size="-"):
        # One line per request, path only (no query string: /auth/callback carries sign-in codes).
        path = urllib.parse.urlsplit(getattr(self, "path", "") or "").path
        if path == "/healthz":
            return   # the container health check, every minute
        started = getattr(self, "_started", None)
        ms = f" {int((time.monotonic() - started) * 1000)}ms" if started else ""
        print(f"{self.client_address[0]} {getattr(self, 'command', '-')} {path} {code}{ms}", flush=True)

    def _security_headers(self, nonce: str | None = None, csp: str | None = None, location: bool = False) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", csp or content_security_policy(nonce))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", permissions_policy(location))
        if oidc.config()["secure_cookie"]:   # served over https: tell browsers never to use plain http
            self.send_header("Strict-Transport-Security", "max-age=31536000")

    def page_policy(self, nonce: str) -> tuple[str, bool]:
        """The app's page's Content-Security-Policy, and whether it may ask for the location: MapKit JS let in and the
        location allowed only while the store lookup is usable, read as the page is served (a page loaded before it
        was switched on gets them at its next load)."""
        with db.session() as conn:
            maps = storelookup.usable(conn)
        return content_security_policy(nonce, maps=maps), maps

    def _send(self, status: int, body: bytes, ctype: str = "application/json", cache: str = "no-store",
              nonce: str | None = None, extra: dict[str, str] | None = None, csp: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self._security_headers(nonce, csp)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _error(self, e: BaseException) -> None:
        """An unexpected failure: log the details, show only a reference to them (common.server_error)."""
        err = server_error(e, self.command, trace_name(urllib.parse.urlsplit(self.path).path))
        self._json(err.status, {"error": str(err)})

    def _body_length(self, limit: int) -> int | None:
        """The request's Content-Length, or None (after answering) if it's missing a number or too big."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > limit:
            self.close_connection = True
            self._json(413 if n > limit else 400, {"error": "That request is too large." if n > limit else "Bad request."})
            return None
        return n

    def _json(self, status: int, obj, etag: bool = False) -> None:
        # allow_nan=False: an inf (an overflowed sum) would go out as `Infinity`, which isn't JSON; a ValueError here
        # is a bug, answered as one (_error).
        body = json.dumps(obj, allow_nan=False).encode()
        if not etag:
            return self._send(status, body)
        # A read of the API: its ETag hashes the reply itself, so a 304 means the copy the app kept (in memory) says
        # exactly what this would. Still no-store: nothing lands in the browser's disk cache.
        tag = body_etag(body)
        if etag_matches(self.headers.get("If-None-Match"), tag):
            return self._not_modified(tag, "no-store")
        self._send(status, body, extra={"ETag": tag})

    def _not_modified(self, etag: str, cache: str) -> None:
        self.send_response(304)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache)
        self._security_headers()
        self.end_headers()

    def _read_json(self, limit: int, empty: Any = BadJson) -> Any:
        """The request's JSON body, of at most `limit` bytes; `empty` when it has none (a BadJson if it must have one).
        NOT_READ once it has answered a body that's too large, or a Content-Length that isn't a number. Raises BadJson
        for anything that isn't JSON, nesting deeper than Python reads included (a RecursionError)."""
        n = self._body_length(limit)
        if n is None:
            return NOT_READ
        if not n:
            if empty is BadJson:
                raise BadJson("There's no body")
            return empty
        try:
            return json.loads(self._read_body(n).decode())
        except (ValueError, RecursionError) as e:   # (JSONDecodeError and UnicodeDecodeError are ValueErrors)
            raise BadJson(type(e).__name__) from None

    def _respond(self, r: Response) -> None:
        """A route's answer that isn't JSON (common.Response): a download, a logo, a stream."""
        # Every header value a route chose, checked before anything is sent (common.header_value).
        ctype, cache = header_value(r.content_type), header_value(r.cache)
        etag = header_value(r.etag) if r.etag else None
        csp = header_value(r.csp) if r.csp else None
        headers = {header_value(k): header_value(v) for k, v in r.headers.items()}
        if etag and etag_matches(self.headers.get("If-None-Match"), etag):
            return self._not_modified(etag, cache)
        self.send_response(r.status)
        self.send_header("Content-Type", ctype)
        for k, v in headers.items():
            self.send_header(k, v)
        if r.stream is None:
            self.send_header("Content-Length", str(len(r.body)))
        self.send_header("Cache-Control", cache)
        if etag:
            self.send_header("ETag", etag)
        if r.stream is not None:
            self.send_header("X-Accel-Buffering", "no")   # a reverse proxy (nginx) would otherwise hold the events back
        self._security_headers()
        if csp:
            self.send_header("Content-Security-Policy", csp)   # on top of the usual one (a logo opened directly is inert)
        self.end_headers()
        if r.stream is not None:
            return self._stream(r.stream)
        if self.command != "HEAD":
            self.wfile.write(r.body)
            if r.sent:
                r.sent()

    def _stream(self, events: Generator[bytes]) -> None:
        """Server-Sent Events, each piece sent as it comes, until the stream ends or the page is closed."""
        self.close_connection = True
        try:
            if self.command == "HEAD":   # (the stream is never started)
                return
            for piece in events:
                self.wfile.write(piece)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass   # the page was closed
        finally:
            events.close()

    def _host_ok(self) -> bool:
        # Refuse requests addressed to hostnames we don't know (DNS-rebinding protection).
        return host_allowed(self.headers.get("Host") or "")

    def _cookie(self, name: str) -> str | None:
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except Exception:
            return None
        return c[name].value if name in c else None

    def _user(self, renew: bool = False) -> dict | None:
        """The signed-in person, or None. Without OIDC configured everyone is 'local'. renew: a session in use is kept
        going (see oidc.renew_session), and its cookie goes out again with this answer, with the new end."""
        if not oidc.enabled():
            return {"name": None, "email": None, "local": True}
        token = self._cookie("runway_session")
        with db.session() as conn:
            user = oidc.session_user(conn, token, cut_off=mcp_oauth.revoke_grant)
            if user and token and renew and (max_age := oidc.renew_session(conn, token)):
                self._set_cookies.append(self._cookie_header("runway_session", token, max_age))
        return user

    def _app_session(self) -> None:
        """POST /auth/app-session from Runway for iPhone: its OAuth access token (Authorization: Bearer, for the app's
        own resource and scope: mcp_oauth.app_grant; an assistant's never is) for a web session for whoever approved
        it, which the app puts in its web view. The session is a sign-in's like any other (the same cookie) but tied
        to the grant (it ends with it) and lasting APP_SESSION_SECONDS, never renewed: the app asks for a new one each
        time it opens, which replaces the grant's earlier one (oidc.create_session).

        Like every change, it needs X-Runway: 1 (a page on another site can't send that without CORS approval, which
        Runway never gives) and passes the same-site check: the app sends no Origin, and a browser would need CORS
        approval to send the Authorization header anyway. The token is the credential, never a cookie, so it can't be
        forged across sites. 401 with no sign-in of Runway's own (OIDC off), no OAuth issuer, or a token that isn't a
        live one of the app's; one whose approver may no longer sign in also ends its grant (mcp_oauth.access_grant)."""
        if self.headers.get("X-Runway") != "1":
            return self._json(403, {"error": NO_APP_HEADER})
        if (n := self._body_length(mcp_oauth.MAX_BODY)) is None:
            return None
        if n:
            self._read_body(n)   # nothing in it is used; read, so the connection's next request starts clean
        iss = mcp_oauth.issuer(self.headers.get("Host"))
        made = None
        if iss is not None and oidc.enabled():
            with db.session() as conn:
                grant = mcp_oauth.app_grant(conn, self.headers.get("Authorization"), iss)
                name = oidc.user_name(conn, grant["sub"]) if grant is not None else None
            if grant is not None:
                with db.session() as conn:   # a transaction of its own, which create_session starts (see there)
                    made = oidc.create_session(conn, grant["sub"], grant["email"], name, APP_SESSION_SECONDS, grant["id"])
        if made is None:
            self.close_connection = True
            return self._json(401, {"error": "Sign in to Runway again.", "login": "/auth/login"})
        token, max_age = made
        self._set_cookies.append(self._cookie_header("runway_session", token, max_age))
        self._json(200, {"name": "runway_session", "value": token, "max_age": max_age,
                         "secure": bool(oidc.config()["secure_cookie"])})

    def end_headers(self):
        # A renewed session (_user), on whatever this request answers. Taken before sending, so a cookie send_header
        # refuses isn't sent again on the error that follows.
        cookies, self._set_cookies = getattr(self, "_set_cookies", None) or [], []
        for ck in cookies:
            self.send_header("Set-Cookie", ck)
        super().end_headers()

    def _redirect(self, location: str, cookies: list[str] | None = None) -> None:
        if "\r" in location or "\n" in location:   # a redirect somewhere odd goes home instead of failing (see send_header)
            location = "/"
        self.send_response(302)
        self.send_header("Location", location)
        for ck in cookies or []:
            self.send_header("Set-Cookie", ck)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()

    @staticmethod
    def _page_html(title: str, inner: str, center: bool = True) -> bytes:
        """One of the few pages the server draws itself: `inner` (already escaped) in a card, in the web app's look."""
        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · Runway</title><link rel="icon" href="/logo.svg"><link rel="stylesheet" href="/page.css"></head>
<body><main style="max-width:520px;margin:12vh auto"><div class="card"{' style="text-align:center"' if center else ''}>
<img src="/logo.svg" width="48" height="48" alt=""><h1 style="margin-top:12px">{html.escape(title)}</h1>
{inner}</div></main></body></html>""".encode()

    def _page(self, status: int, title: str, message: str, link: tuple[str, str] | None = None,
              other: tuple[str, str] | None = None, cookies: list[str] | None = None) -> None:
        """A message with up to two buttons: `link` is the main one, `other` a secondary (a different account, say)."""
        buttons = "".join(f'<a class="btn{" primary" if i == 0 else ""}" href="{html.escape(href)}">{html.escape(text)}</a>'
                          for i, (href, text) in enumerate(x for x in (link, other) if x))
        inner = (f'<p class="help" style="margin:0 auto 16px">{html.escape(message)}</p>\n'
                 + (f'<div class="actions center">{buttons}</div>' if buttons else ''))
        self._send(status, self._page_html(title, inner), "text/html; charset=utf-8",
                   extra={"Set-Cookie": cookies[0]} if cookies else None)

    def _cookie_header(self, name: str, value: str, max_age: int, path: str = "/") -> str:
        secure = "; Secure" if oidc.config()["secure_cookie"] else ""
        return f"{name}={value}; Path={path}; Max-Age={max_age}; HttpOnly; SameSite=Lax{secure}"

    def _auth_routes(self, url) -> bool:
        """/auth/* pages. Returns True if handled."""
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        if url.path == "/auth/login":
            if not oidc.enabled():
                self._redirect("/"); return True
            try:
                with db.session() as conn:
                    target, state = oidc.start_login(conn, q.get("next") or "/", q.get("prompt") == "select_account")
            except oidc.OIDCError as e:
                self._page(502, "Can't reach sign-in", str(e), ("/auth/login", "Try again")); return True
            self._redirect(target, [self._cookie_header("runway_login", state, oidc.LOGIN_TTL, "/auth")]); return True
        if url.path == "/auth/callback":
            try:
                with db.session() as conn:
                    token, nxt = oidc.finish_login(conn, q, self._cookie("runway_login"))
            except oidc.NotAllowed as e:
                self._not_allowed(e.who); return True
            except oidc.OIDCError as e:
                self._page(403, "Couldn't sign you in", str(e), ("/auth/login", "Try again")); return True
            days = oidc.config()["session_days"]
            self._redirect(nxt, [self._cookie_header("runway_session", token, days * 86400),
                                 self._cookie_header("runway_login", "", 0, "/auth")]); return True
        if url.path == "/auth/logout":
            # Signing out is a POST from the app (see _logout), so another site can't sign you out with a link or image.
            self._page(405, "Sign out from Runway", "To sign out, use the Sign out button in Runway.", ("/", "Open Runway")); return True
        if url.path == "/auth/signed-out":
            self._page(200, "Signed out", "You've signed out of Runway.", ("/auth/login", "Sign in again")); return True
        return False

    def _not_allowed(self, who: str) -> None:
        """Signed in at the provider, but not someone Runway lets in. Trying again would sign the same account straight
        back in, so the way out is choosing another account (or signing out at the provider). The fix for the operator
        goes to the log, not to whoever was refused."""
        print(f"[sign-in] refused {who!r}: not in OIDC_ALLOWED_EMAILS or OIDC_ALLOWED_GROUPS (add them there to let them in)",
              flush=True)
        c = oidc.config()
        end = oidc.provider_sign_out(c)
        provider = urllib.parse.urlsplit(c["issuer"]).hostname or "your sign-in provider"
        self._page(403, "Not authorized", f"{who} isn’t allowed to use this Runway. Ask whoever runs it to add you, or sign in "
                   "with a different account.", ("/auth/login?prompt=select_account", "Use a different account"),
                   (end, f"Sign out of {provider}") if end else None)

    def send_response(self, code, message=None):
        self._responded = True
        super().send_response(code, message)

    def send_header(self, keyword, value):
        # Python's server writes a header as given, so a line break in one would end it and start a header (or a body)
        # of someone else's choosing: response splitting. Every header goes through here and none may carry one. The
        # answer so far is dropped, so the request fails as any bug does (_handle answers 500), never half-sent.
        if any(c in f"{keyword}{value}" for c in "\r\n"):
            self._headers_buffer = []
            self._responded = False
            raise ValueError("A response header can't contain a line break")
        super().send_header(keyword, value)

    def _dispatch(self, method: str) -> None:
        self._deadline(None)   # the headers are in
        self._started, self._responded = time.monotonic(), False
        self._set_cookies = []
        self._handle(method)

    def _handle(self, method: str) -> None:
        try:
            self._route(method)
        except Exception as e:   # never show internals; never leave the browser hanging
            if not self._responded:
                self._error(e)
            else:
                monitoring.report()

    def _same_site(self, form: bool = False) -> bool:
        """A state-changing request must come from Runway's own pages (defense in depth beside the X-Runway header).
        form: a page's own <form> post, which browsers send with Origin "null" under Referrer-Policy: no-referrer; it
        counts when the browser also says it's same-origin."""
        site = (self.headers.get("Sec-Fetch-Site") or "").lower()
        if site == "cross-site":
            return False
        origin = self.headers.get("Origin")
        if origin == "null" and form:
            return site == "same-origin"
        if origin:   # "null" (sandboxed frames, file: pages) is never Runway
            return origin != "null" and host_allowed(urllib.parse.urlsplit(origin).netloc)
        return True

    def _logout(self) -> None:
        """POST /auth/logout from the app: end the session and say where to go next (the provider's sign-out page).
        Signing out in Runway for iPhone's web view (a session its grant made) signs the app out: the grant ends, with
        its tokens and sessions (mcp_oauth.revoke_grant), and it goes to the signed-out page, not the provider's (the
        app's web view never signed in there)."""
        token = self._cookie("runway_session")
        with db.session() as conn:
            grant_id = oidc.session_grant(conn, token) if oidc.enabled() else None
            if grant_id is not None:
                mcp_oauth.revoke_grant(conn, grant_id, "signed_out")
                target = "/auth/signed-out"
            else:
                target = oidc.logout(conn, token) if oidc.enabled() else "/"
        body = json.dumps({"redirect": target}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie", self._cookie_header("runway_session", "", 0))
        self._security_headers()
        self.end_headers()
        self.wfile.write(body)

    def _route(self, method: str) -> None:
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/healthz" and method == "GET":   # container health check: says nothing about your data
            return self._send(200, b"ok", "text/plain")
        if not self._host_ok():
            return self._send(403, b"Runway doesn't recognise this address. Add it to RUNWAY_ALLOWED_HOSTS.", "text/plain")
        if url.path.startswith("/api/ext/"):   # Runway for iPhone's store imports (its token): no sign-in
            return self._extension(method, url.path)
        if url.path == "/mcp":   # MCP over HTTP, served here: an OAuth access token instead of a sign-in
            return self._mcp_rpc(method)
        if url.path.startswith(("/.well-known/", "/oauth/")) and url.path != "/oauth/authorize":
            return oauth_http.app_calls(self, method, url)   # OAuth an app calls itself: no sign-in, no same-site checks (see OAUTH_PUBLIC)
        if ((method != "GET" or _same_site_get(url.path)) and url.path != "/oauth/authorize"   # (the consent form checks its own)
                and not self._same_site()):
            return self._json(403, {"error": NOT_SAME_SITE})
        if url.path.startswith("/auth/") and method == "GET" and self._auth_routes(url):
            return
        if url.path == "/auth/app-session":   # Runway for iPhone: its OAuth token for a web session
            return self._app_session() if method == "POST" else self._send(405, b"", "text/plain", extra={"Allow": "POST"})
        if url.path == "/auth/logout" and method == "POST":
            if self.headers.get("X-Runway") != "1":
                return self._json(403, {"error": NO_APP_HEADER})
            return self._logout()
        # The look of the sign-in pages is public; everything else needs you signed in.
        if url.path not in PUBLIC_FILES:
            self.user = self._user(renew=url.path.startswith("/api/"))   # API answers are never cached, so a new cookie is safe there
            if not self.user:
                if url.path.startswith("/api/"):
                    return self._json(401, {"error": "You've been signed out.", "login": "/auth/login"})
                back = (url.path or "/") + ("?" + url.query if url.query else "")   # e.g. /plaid/oauth?oauth_state_id=…
                return self._redirect("/auth/login?next=" + urllib.parse.quote(back, safe=""))
        if url.path == "/oauth/authorize":   # approving an assistant: you, signed in
            return oauth_http.authorize(self, method, url)
        if url.path == "/carta/callback" and method == "GET":
            return self._carta_callback(url)
        if not url.path.startswith("/api/"):
            if method != "GET":
                return self._send(405, b"", "text/plain")
            return static.serve(self, url.path)
        # State-changing calls must carry a custom header, which a foreign web page can't add without CORS approval.
        if method != "GET" and self.headers.get("X-Runway") != "1":
            return self._json(403, {"error": NO_APP_HEADER})
        hit = routes.match(method, url.path)
        body: Any = {}
        if hit is not None and hit.route.upload:   # a file (a backup), as it is
            n = self._body_length(hit.route.upload)
            if n is None:
                return
            body = self._read_body(n) if n else b""
        elif method in ("POST", "DELETE"):
            try:
                body = self._read_json(MAX_JSON_BODY, {})
            except BadJson:
                return self._json(400, {"error": "Bad JSON"})
            if body is NOT_READ:
                return
            if not isinstance(body, dict):
                return self._json(400, {"error": "Bad JSON"})
        if hit is None:
            return self._json(404, {"error": "Not found"})
        q = urllib.parse.parse_qs(url.query)
        _current.user = getattr(self, "user", None)
        _current.host = self.headers.get("Host")
        # Which sign-in this is (its hash, never the token), for what's counted per session; None with sign-in off.
        _current.session = oidc.session_key(self._cookie("runway_session")) if oidc.enabled() else None
        try:
            result = routes.dispatch(hit, q, body)
        except ApiError as e:
            return self._json(e.status, {"error": str(e), **e.extra})
        if isinstance(result, Response):
            return self._respond(result)
        return self._json(200, result, etag=method == "GET")

    def _carta_callback(self, url) -> None:
        """Back from approving Runway at Carta: trade the code for a token, read your equity, and go to Net worth (from
        Carta's Playground there's nothing new there, so a page says so instead)."""
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        back = ("/#setup/services", "Back to Settings")
        if q.get("error"):
            return self._page(400, "Carta wasn't connected", q.get("error_description") or q["error"], back)
        try:
            with db.session() as conn:
                if q.get("mock"):
                    # The mock environment has no sign-in to prove this came from Settings, so a link from another site
                    # mustn't be able to start a sync.
                    if (db.get_setting(conn, sk.CARTA_ENV) != "mock"
                            or (self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site"):
                        return self._page(400, "Carta wasn't connected", "Connect Carta from Settings.", back)
                else:
                    carta.finish_authorize(conn, q.get("code", ""), q.get("state", ""))
        except carta.CartaError as e:
            # Not a 502: Cloudflare in front of Runway replaces a 502's page with its own, and the reason is lost.
            return self._page(400, "Carta wasn't connected", str(e), back)
        try:
            with db.session() as conn:
                note = carta.settings(conn)["note"]
                carta.sync(conn, wait=CARTA_CALLBACK_WAIT)
        except carta.CartaNotConnected as e:   # disconnected, or another environment chosen, while it was reading
            return self._page(400, "Carta wasn't connected", str(e), back)
        except carta.CartaError as e:   # the sign-in is saved: only this first read failed
            said = [f"{str(e).rstrip('.')}."]
            temporary = isinstance(e, carta.CartaTemporary)   # after refused access, Sync would only be refused again
            if temporary and "press Sync" not in said[0]:   # a rate limit's message already says it
                said.append("Press Sync on the Carta card to read your equity.")
            if note:
                said.append(note)
            return self._page(200, "Carta is connected" if temporary else "Carta didn't allow the read", " ".join(said), back)
        if note:
            return self._page(200, "Carta is connected", note, back)
        self._redirect("/#networth")

    def _ext_caller(self) -> tuple[ExtCaller | None, dict | None]:
        """Who an /api/ext/ call is from, or the 401's reply. Only Runway for iPhone's OAuth access token (rwa_...) is
        taken (mcp_oauth.app_grant: live, the app's resource and scope, its approver still allowed in, with sign-in and
        an OAuth issuer, as POST /auth/app-session asks), so an assistant's token (for /mcp) is refused here, and so is
        anything else: no header, or the browser extension's old key (rwx_...), which nothing reads any more. A grant
        whose approver may no longer sign in is revoked (mcp_oauth.access_grant), and that's saved with the refusal
        (the session commits)."""
        sent = self.headers.get("Authorization")
        if not APP_BEARER.fullmatch((sent or "").strip()):
            return None, {"error": "Store imports need Runway for iPhone, signed in to Runway."}
        with db.session() as conn:
            iss = mcp_oauth.issuer(self.headers.get("Host"))
            grant = mcp_oauth.app_grant(conn, sent, iss) if oidc.enabled() and iss is not None else None
            if grant is None:
                return None, {"error": "Sign in to Runway again.", "login": "/auth/login"}
            return ExtCaller(grant["sub"]), None

    def _extension(self, method: str, path: str) -> None:
        """A call from Runway for iPhone, importing a store's orders (or Carta's grants). It carries the app's OAuth
        access token (_ext_caller): a bearer token, which a web page can't send on your behalf, so it needs no sign-in
        or same-site checks. The app's token opens nothing else here but /auth/app-session."""
        fn = EXT_ROUTES.get(path)
        if method != "POST" or not fn:
            return self._json(404, {"error": "Not found"})
        caller, refused = self._ext_caller()
        if caller is None:
            self.close_connection = True
            return self._json(401, refused)
        try:
            body = self._read_json(MAX_EXT_BODY, {})
        except BadJson:
            return self._json(400, {"error": "Bad JSON"})
        if body is NOT_READ:
            return
        if not isinstance(body, dict):
            return self._json(400, {"error": "Bad JSON"})
        try:
            with db.session() as conn:
                result = fn(conn, body, caller)
            return self._json(200, result)   # once it's saved, so the app's next call sees it
        except RecursionError:   # a page nested deeper than anything a store sends
            return self._json(400, {"error": "Bad JSON"})
        except retail.RetailError as e:
            return self._json(400, {"error": str(e), **({"code": e.code} if e.code else {})})
        except Exception as e:
            if db.is_busy(e):
                return self._json(503, {"error": routes.BUSY})
            raise

    def _mcp_rpc(self, method: str) -> None:
        """POST /mcp: MCP's Streamable HTTP transport, answered by runway/server/mcp_server.py's handle() in this process, for an
        OAuth access token issued for this address (mcp_http.authorized), within its scope, the allowlists and the writes
        switch (mcp_http.local_fetch). One JSON-RPC message per POST, answered with application/json; notifications get
        202. There is no server-to-client stream, so GET is 405."""
        if method != "POST":
            return self._send(405, b"", "text/plain", extra={"Allow": "POST"})
        if not self._mcp_origin_ok():   # a web page in a browser (DNS rebinding); real clients send no Origin
            return self._json(403, {"error": "Origin not allowed."})
        iss = mcp_oauth.issuer(self.headers.get("Host"))
        sent = self.headers.get("Authorization")
        with db.session() as conn:
            access = mcp_http.authorized(conn, sent, mcp_oauth.resource(iss) if iss else None)
        if access is None:
            self.close_connection = True
            # RFC 9728: where to find out how to get a token; invalid_token only when one was sent (RFC 6750 §3.1)
            challenge = 'Bearer realm="Runway"' + (f', resource_metadata="{mcp_oauth.resource_metadata_url(iss)}"' if iss else "")
            if sent:
                challenge += ', error="invalid_token"'
            why = ("Connect with OAuth: add this address to your assistant and approve it in Runway." if iss
                   else mcp_oauth.unavailable_reason())
            return self._send(401, json.dumps({"error": why}).encode(), extra={"WWW-Authenticate": challenge})
        try:
            msg = self._read_json(MAX_JSON_BODY, None)
        except BadJson:
            return self._json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        if msg is NOT_READ:
            return
        if not isinstance(msg, dict):   # a batch or something else: one message per POST
            return self._json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Send one JSON-RPC message per request"}})
        reply = mcp_server.handle(msg, mcp_http.fetch_for(access))
        if reply is None:
            return self._send(202, b"")
        return self._json(200, reply)

    def _mcp_origin_ok(self) -> bool:
        """No Origin (an app, not a web page), or this Runway's own address. Anything else, and "null", is refused."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return origin != "null" and urllib.parse.urlsplit(origin).netloc.lower() == (self.headers.get("Host") or "").strip().lower()

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("GET")   # same answer without the body (_send and _send_file skip it for HEAD)

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")


class Server(ThreadingHTTPServer):
    """The standard threaded server, with a cap on requests handled at once so a flood can't exhaust the machine."""
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, *a, **k):
        self._slots = threading.BoundedSemaphore(MAX_CONCURRENT_REQUESTS)
        self._deadlines: dict = {}
        self._deadlines_lock = threading.Lock()
        self._closed = threading.Event()
        super().__init__(*a, **k)
        threading.Thread(target=self._hang_up_late, daemon=True).start()

    def set_deadline(self, sock, seconds: float | None) -> None:
        with self._deadlines_lock:
            if seconds is None:
                self._deadlines.pop(sock, None)
            else:
                self._deadlines[sock] = time.monotonic() + seconds

    def _hang_up_late(self) -> None:
        """Close connections past their deadline (see Handler._deadline), so trickling clients can't hold every slot."""
        while not self._closed.wait(0.5):
            now = time.monotonic()
            with self._deadlines_lock:
                late = [sock for sock, t in self._deadlines.items() if t < now]
                for sock in late:
                    del self._deadlines[sock]
            for sock in late:
                with contextlib.suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)   # the handler's blocked read returns, and it finishes

    def server_close(self):
        self._closed.set()
        super().server_close()

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], OSError):
            return   # the client went away (or was hung up on): nothing worth a traceback
        monitoring.report()

    def process_request(self, request, client_address):
        if not self._slots.acquire(timeout=REQUEST_TIMEOUT):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def serve(host: str = "127.0.0.1", port: int = 8765, auto_sync: bool = True) -> None:
    problems = secretbox.check_config()
    if problems:
        raise SystemExit("\n".join(problems))
    if not os.environ.get("RUNWAY_SECRET_KEY"):
        monitoring.log(f"Note: set RUNWAY_SECRET_KEY. Without it, the key that encrypts your saved bank access and API keys is "
              f"{secretbox.key_file_path()}: losing that file means reconnecting them, and whoever can read the data folder has "
              f"the key along with the database.")
    if oidc.enabled():
        problems = oidc.check_config()
        if problems:
            raise SystemExit("Sign-in (OIDC) isn't set up correctly:\n  - " + "\n  - ".join(problems))
    elif host not in ("127.0.0.1", "localhost", "::1") and os.environ.get("RUNWAY_ALLOW_NO_AUTH") != "1":
        raise SystemExit("Runway is set to accept connections from other devices, so it needs sign-in.\n"
                         "Set OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, RUNWAY_PUBLIC_URL and OIDC_ALLOWED_EMAILS\n"
                         "(or RUNWAY_ALLOW_NO_AUTH=1 if a proxy in front of Runway already handles sign-in).")
    env_keys.log_start()
    db.init()   # migrations included: repairs for data saved by earlier versions are among them (0039)
    sync.AUTO_SYNC = auto_sync   # sync_on_visit reads it there
    if auto_sync:
        threading.Thread(target=background_sync, daemon=True).start()
    httpd = Server((host, port), Handler)
    where = f"http://localhost:{port}" if host in ("127.0.0.1", "localhost") else f"port {port} on all network addresses"
    monitoring.log(f"Runway is running at {where}  (data: {db.describe()})"
                   f"{'  · sign-in via ' + oidc.config()['issuer'] if oidc.enabled() else ''}")
    with contextlib.suppress(KeyboardInterrupt):
        httpd.serve_forever()
