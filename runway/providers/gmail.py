"""Gmail, read-only: a household's mailboxes, connected so Runway can find the receipt a shop emailed for an online
purchase (Settings → Accounts → Email receipts). Ported from Waypoint's Gmail provider.

Access: OAuth 2.0 with PKCE, through an OAuth client you make in Google's console (its client id and secret are
settings, entered in Settings). The only scope ever asked for is gmail.readonly: a grant of anything else, or of more,
is revoked at Google at once and nothing is kept. Runway keeps each mailbox's refresh token, encrypted (secretbox), and
trades it for an access token when it reads. Disconnecting revokes the grant at Google, then forgets the mailbox, even
when Google can't be reached (it can still be removed at myaccount.google.com/permissions).

A mailbox lasts only as long as the person who connected it may sign in (oidc.access_lapsed, as with their sessions):
once they can't, it is ended the same way and never read again (end_lapsed, and every access_token). The whole
household still sees and can disconnect every mailbox. One connected without sign-in has nobody's name on it.

Requests go only to Google's sign-in (HOSTS.auth, where the browser is sent), token, revoke and Gmail API addresses,
and never follow a redirect elsewhere. Nothing Google sends back is kept or said: the errors here are fixed sentences.
"""
from __future__ import annotations

import base64
import contextlib
import functools
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select, update

from .. import monitoring, oidc, tls
from ..storage import db, secretbox
from ..storage import settings_keys as sk
from ..storage.models import Mailbox, MailboxPending

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
PENDING_TTL = 600
MAX_PENDING = 1000
TIMEOUT = 15

CONNECTED, RECONNECT, FAILING = "connected", "reconnect", "error"
CANT_UNLOCK = "Runway can’t unlock the saved connection with its current key."


@dataclass(frozen=True)
class Hosts:
    auth: str = "https://accounts.google.com/o/oauth2/v2/auth"
    token: str = "https://oauth2.googleapis.com/token"
    revoke: str = "https://oauth2.googleapis.com/revoke"
    api: str = "https://gmail.googleapis.com/gmail/v1/users/me"
    allow_http: bool = False


HOSTS = Hosts()


class GmailError(Exception):
    pass


class NotConfigured(GmailError):
    pass


class Declined(GmailError):
    pass


class Refused(GmailError):
    pass


class WrongScope(GmailError):
    pass


class Reconnect(GmailError):
    pass


class Lapsed(GmailError):
    pass


class RateLimited(GmailError):
    pass


class MessageGone(GmailError):
    pass


def credentials(conn) -> tuple[str, str] | None:
    """The OAuth client's id and secret from Settings, or None until both are entered."""
    cid = (db.get_setting(conn, sk.GOOGLE_CLIENT_ID) or "").strip()
    secret = db.get_setting(conn, sk.GOOGLE_CLIENT_SECRET) or ""
    return (cid, secret) if cid and secret else None


def configured(conn) -> bool:
    return credentials(conn) is not None


def client(conn) -> dict[str, Any]:
    """The OAuth client as Settings shows it: its id, whether a secret is saved (never the secret) and whether both are.
    A secret this key can't unlock (a backup restored under another RUNWAY_SECRET_KEY) counts as not saved."""
    s = db.get_settings(conn, (sk.GOOGLE_CLIENT_ID, sk.GOOGLE_CLIENT_SECRET))
    client_id, has_secret = s[sk.GOOGLE_CLIENT_ID], bool(s[sk.GOOGLE_CLIENT_SECRET])
    return {"configured": bool((client_id or "").strip()) and has_secret, "client_id": client_id, "has_secret": has_secret}


def _credentials(conn) -> tuple[str, str]:
    c = credentials(conn)
    if not c:
        raise NotConfigured("Gmail isn’t set up: enter the client id and secret from Google’s console first.")
    return c


def save_settings(conn, client_id: str | None, client_secret: str | None) -> None:
    """The client id as given (None leaves it, "" clears it); the secret only when one is given."""
    if client_id is not None:
        db.set_setting(conn, sk.GOOGLE_CLIENT_ID, client_id.strip() or None)
    if client_secret and client_secret.strip():
        db.set_setting(conn, sk.GOOGLE_CLIENT_SECRET, client_secret.strip())


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Google answers where it's asked. A redirect would carry a token (urllib keeps the Authorization header, and a
    form's body) to wherever it points, so none is followed: it fails as an HTTP error."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(req: urllib.request.Request) -> Any:
    with tls.urlopen(req, timeout=TIMEOUT, allow_http=HOSTS.allow_http, handlers=(_NoRedirects(),)) as r:
        body = r.read().decode()
    return json.loads(body) if body.strip() else {}


def _post(url: str, form: dict[str, str]) -> Any:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(), method="POST", headers={
        "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json", "User-Agent": "Runway/0.1"})
    return _open(req)


def _get(url: str, access_token: str) -> Any:
    return _open(urllib.request.Request(url, headers={
        "Authorization": f"Bearer {access_token}", "Accept": "application/json", "User-Agent": "Runway/0.1"}))


def _refused_grant(e: urllib.error.HTTPError) -> bool:
    try:
        said = json.loads(e.read().decode())
    except (ValueError, OSError):
        return False
    return isinstance(said, dict) and said.get("error") == "invalid_grant"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def start(conn, started_by: str, redirect_uri: str, now: float | None = None) -> str:
    """Where to send the browser to approve read-only access at Google. The connection in progress is kept for
    PENDING_TTL seconds, for `started_by` alone to finish."""
    client_id, _secret = _credentials(conn)
    now = time.time() if now is None else now
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    conn.execute(delete(MailboxPending).where(MailboxPending.created < now - PENDING_TTL))
    conn.execute(delete(MailboxPending).where(MailboxPending.state.in_(
        select(MailboxPending.state).order_by(MailboxPending.created.desc()).offset(MAX_PENDING - 1))))
    db.insert_ignore(conn, MailboxPending, {"state": state, "started_by": started_by, "verifier": verifier, "created": now,
                                            "redirect_uri": redirect_uri})
    params = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": SCOPE,
              "access_type": "offline", "prompt": "consent select_account", "state": state,
              "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256"}
    return HOSTS.auth + "?" + urllib.parse.urlencode(params)


def finish(conn, started_by: str, params: dict[str, str], now: float | None = None, owner_sub: str | None = None,
           owner_email: str | None = None) -> str:
    """Back from Google: the connection in progress is used up (whatever happens next), the code traded for tokens,
    and the mailbox kept with its refresh token, encrypted, as the signed-in person's (owner_sub and owner_email; None
    without sign-in) for as long as they may sign in. Returns its address. Raises Refused for a state that
    isn't one in progress (made up, used already, too old, or someone else's), Declined when Google says no,
    WrongScope (after revoking it) for a grant that isn't exactly gmail.readonly, and GmailError otherwise."""
    now = time.time() if now is None else now
    state = params.get("state") or ""
    row = conn.execute(select(MailboxPending.started_by, MailboxPending.verifier, MailboxPending.created,
                              MailboxPending.redirect_uri).where(MailboxPending.state == state)).fetchone() if state else None
    if row:
        conn.execute(delete(MailboxPending).where(MailboxPending.state == state))
    conn.commit()
    if not row or now - row["created"] > PENDING_TTL or not secrets.compare_digest(str(row["started_by"]), started_by):
        raise Refused("This connection didn’t start here, or took too long.")
    if params.get("error"):
        raise Declined("Google didn’t connect the mailbox.")
    code = params.get("code") or ""
    if not code:
        raise Refused("Google’s answer was missing its code.")
    client_id, client_secret = _credentials(conn)
    try:
        tokens = _post(HOSTS.token, {"grant_type": "authorization_code", "code": code, "redirect_uri": row["redirect_uri"],
                                     "code_verifier": row["verifier"], "client_id": client_id, "client_secret": client_secret})
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GmailError("Google refused the connection, or couldn’t be reached.") from e
    tokens = tokens if isinstance(tokens, dict) else {}
    refresh, access = tokens.get("refresh_token"), tokens.get("access_token")
    refresh = refresh if isinstance(refresh, str) and refresh else None
    if not isinstance(access, str) or not access:
        if refresh:
            _revoke_quietly(refresh)
        raise GmailError("Google didn’t return access.")
    if set(str(tokens.get("scope") or "").split()) != {SCOPE}:
        _revoke_quietly(refresh or access)
        raise WrongScope("Runway needs permission to read your email, and Google didn’t give it.")
    if not refresh:
        _revoke_quietly(access)
        raise GmailError("Google didn’t grant lasting access. Remove Runway at myaccount.google.com/permissions and connect again.")
    try:
        profile = _get(HOSTS.api + "/profile", access)
    except (urllib.error.URLError, OSError, ValueError) as e:
        _revoke_quietly(refresh)
        raise GmailError("Google connected, but Runway couldn’t read which mailbox it is.") from e
    address = str(profile.get("emailAddress") or "").strip().lower() if isinstance(profile, dict) else ""
    if not address:
        _revoke_quietly(refresh)
        raise GmailError("Google connected, but Runway couldn’t read which mailbox it is.")
    keep(conn, address, refresh, now, owner_sub, owner_email)
    return address


def keep(conn, address: str, refresh_token: str, now: float, owner_sub: str | None = None,
         owner_email: str | None = None) -> None:
    """Keep a mailbox connected with its refresh token, encrypted, as whoever connected it: connecting the same address
    again replaces the token, and makes it the new connector's."""
    db.upsert(conn, Mailbox, {"address": address, "token": secretbox.encrypt(refresh_token), "status": CONNECTED,
                              "last_error": None, "created": now, "owner_sub": owner_sub, "owner_email": owner_email},
              key=["address"], update=["token", "status", "last_error", "owner_sub", "owner_email"])


def _revoke_quietly(token: str) -> None:
    with contextlib.suppress(urllib.error.URLError, OSError, ValueError):
        _post(HOSTS.revoke, {"token": token})


def _unlocks(token: str | None) -> bool:
    try:
        secretbox.decrypt(token)
    except secretbox.SecretError:
        return False
    return True


def listing(conn) -> list[dict[str, Any]]:
    """The connected mailboxes: never their tokens. One whose token Runway's key can't unlock (a backup restored under
    another RUNWAY_SECRET_KEY) says reconnect: that much is known here, without asking Google."""
    out = []
    for m in db.rows(conn.execute(select(Mailbox.id, Mailbox.address, Mailbox.status, Mailbox.last_error, Mailbox.token)
                                  .order_by(Mailbox.id))):
        if not _unlocks(m.pop("token")):
            m.update(status=RECONNECT, last_error=CANT_UNLOCK)
        out.append(m)
    return out


def _find(conn, mailbox_id: int) -> Any:
    return conn.execute(select(Mailbox.id, Mailbox.token, Mailbox.owner_sub, Mailbox.owner_email)
                        .where(Mailbox.id == mailbox_id)).fetchone()


def lapsed(conn, mailbox: Any, now: float | None = None) -> str | None:
    """Why a mailbox must end because of who connected it, or None: oidc.access_lapsed for its owner_sub and
    owner_email. One connected without sign-in has no owner and never ends this way."""
    if not mailbox["owner_sub"]:
        return None
    return oidc.access_lapsed(conn, mailbox["owner_sub"], mailbox["owner_email"], now)


def _mark(conn, mailbox_id: int, status: str, error: str | None) -> None:
    conn.execute(update(Mailbox).where(Mailbox.id == mailbox_id).values(status=status, last_error=error))
    conn.commit()


def access_token(conn, mailbox_id: int, now: float | None = None) -> str:
    """A fresh access token for reading the mailbox, from its refresh token. One whose connector can no longer sign in
    is ended instead (Lapsed). A grant Google no longer honours (or a token Runway's key can't unlock) marks it to
    reconnect (Reconnect); Google failing otherwise marks it failing."""
    return _refresh(conn, mailbox_id, now, note_failures=True)


def check(conn, mailbox_id: int, now: float | None = None) -> None:
    """Ask Google whether it still honours the mailbox's grant (a refresh, as access_token does): one it no longer
    honours, or one Runway's key can't unlock, is marked to reconnect; one it honours is marked connected. Google
    unreachable, refusing for another reason or asking Runway to slow down changes nothing. One whose connector can no
    longer sign in is ended."""
    with contextlib.suppress(GmailError):
        _refresh(conn, mailbox_id, now, note_failures=False)


def check_all(conn, now: float | None = None) -> None:
    """check() every mailbox: the daily check (server/sync.py), so the Settings row says which needs reconnecting."""
    for mailbox_id in list(conn.execute(select(Mailbox.id).order_by(Mailbox.id)).scalars()):
        check(conn, mailbox_id, now)


def _refresh(conn, mailbox_id: int, now: float | None, note_failures: bool) -> str:
    """access_token, and check with note_failures False: then Google failing leaves the mailbox's status as it was."""
    row = _find(conn, mailbox_id)
    if not row:
        raise GmailError("That mailbox isn’t connected.")
    if lapsed(conn, row, now):
        end(conn, mailbox_id)
        raise Lapsed("The person who connected this mailbox can no longer sign in, so it was disconnected.")
    try:
        refresh = secretbox.decrypt(row["token"])
    except secretbox.SecretError as e:
        _mark(conn, mailbox_id, RECONNECT, CANT_UNLOCK)
        raise Reconnect("This connection can’t be unlocked any more.") from e
    client_id, client_secret = _credentials(conn)
    try:
        tokens = _post(HOSTS.token, {"grant_type": "refresh_token", "refresh_token": refresh or "",
                                     "client_id": client_id, "client_secret": client_secret})
    except urllib.error.HTTPError as e:
        if _refused_grant(e):
            _mark(conn, mailbox_id, RECONNECT, "Google no longer lets Runway read this mailbox.")
            raise Reconnect("Google no longer lets Runway read this mailbox.") from e
        if note_failures:
            _mark(conn, mailbox_id, FAILING, "Google refused to refresh the connection just now.")
        raise GmailError("Google refused to refresh the connection just now.") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        if note_failures:
            _mark(conn, mailbox_id, FAILING, "Couldn’t reach Google just now.")
        raise GmailError("Couldn’t reach Google just now.") from e
    token = tokens.get("access_token") if isinstance(tokens, dict) else None
    if not isinstance(token, str) or not token:
        if note_failures:
            _mark(conn, mailbox_id, FAILING, "Google didn’t return access.")
        raise GmailError("Google didn’t return access.")
    _mark(conn, mailbox_id, CONNECTED, None)
    return token


def _revoke(token: str | None) -> bool:
    """Whether Google no longer holds the grant: revoked now, or (400) already gone."""
    if not token:
        return False
    try:
        _post(HOSTS.revoke, {"token": token})
    except urllib.error.HTTPError as e:
        return e.code == 400
    except (urllib.error.URLError, OSError, ValueError):
        return False
    return True


def end(conn, mailbox_id: int) -> bool:
    """Forget the mailbox, then revoke its grant at Google: forgotten first, so it's gone even when Google can't be
    told (or its token can't be unlocked). Returns whether Google was told."""
    row = _find(conn, mailbox_id)
    if not row:
        return False
    try:
        token = secretbox.decrypt(row["token"])
    except secretbox.SecretError:
        token = None
    conn.execute(delete(Mailbox).where(Mailbox.id == mailbox_id))
    conn.commit()
    return _revoke(token)


def end_lapsed(conn, now: float | None = None) -> int:
    """End every mailbox whose connector can no longer sign in (lapsed), as Disconnect does. Returns how many. Without
    sign-in, nothing ends."""
    if not oidc.enabled():
        return 0
    now = time.time() if now is None else now
    ended = 0
    for m in db.rows(conn.execute(select(Mailbox.id, Mailbox.owner_sub, Mailbox.owner_email))):
        if lapsed(conn, m, now):
            end(conn, m["id"])
            ended += 1
    if ended:
        monitoring.log(f"Disconnected {ended} Gmail mailbox(es) whose connector can no longer sign in.")
    return ended


def disconnect(conn, mailbox_id: int) -> bool:
    """Disconnect a mailbox (end). Returns whether Google was told; KeyError for a mailbox that isn't connected."""
    if not _find(conn, mailbox_id):
        raise KeyError(mailbox_id)
    return end(conn, mailbox_id)


# ------------------------------------------------------------------------------------------------ reading

SEARCH_PAGE = 500
MAX_FOUND = 100_000
FETCH_ATTEMPTS = 3
RATE_ATTEMPTS = 6


def _api(path: str, token: str, params: Mapping[str, str | list[str]] | None = None) -> Any:
    url = HOSTS.api + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    try:
        return _get(url, token)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise MessageGone("That message is gone.") from e
        if e.code == 429:
            raise RateLimited("Google asked Runway to slow down; the scan carries on next time.") from e
        raise GmailError("Google refused a request while reading the mailbox.") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GmailError("Couldn’t reach Google while reading the mailbox.") from e


def _retrying(call: Callable[[], Any]) -> dict[str, Any]:
    for attempt in range(RATE_ATTEMPTS):
        try:
            found = call()
        except MessageGone:
            raise
        except RateLimited:
            if attempt == RATE_ATTEMPTS - 1:
                raise
            time.sleep(2 ** attempt)
            continue
        except GmailError:
            if attempt >= FETCH_ATTEMPTS - 1:
                raise
            time.sleep(0.2 * (attempt + 1))
            continue
        return found if isinstance(found, dict) else {}
    raise GmailError("Couldn’t reach Google while reading the mailbox.")


def search_pages(token: Callable[[], str], query: str) -> Iterator[list[str]]:
    """The ids of the messages a Gmail search (`q`, as typed in Gmail) finds, a page at a time. `token` is asked
    for each page, so a long search can be handed a fresh access token."""
    page: str | None = None
    while True:
        params = {"q": query, "maxResults": str(SEARCH_PAGE), **({"pageToken": page} if page else {})}
        found = _retrying(functools.partial(_api, "/messages", token(), params))
        listed = found.get("messages")
        ids = [str(m["id"]) for m in listed or [] if isinstance(m, dict) and m.get("id")]
        if ids:
            yield ids
        page = found.get("nextPageToken")
        if not page:
            return


def search(token: str, query: str) -> list[str]:
    """Every id a search finds (up to MAX_FOUND)."""
    ids: list[str] = []
    for page in search_pages(lambda: token, query):
        ids += page
        if len(ids) >= MAX_FOUND:
            break
    return ids[:MAX_FOUND]


def newest(token: str, query: str, limit: int) -> list[str]:
    """The ids of the newest `limit` messages a search finds (Gmail lists the newest first): one request."""
    found = _retrying(functools.partial(_api, "/messages", token, {"q": query, "maxResults": str(limit)}))
    listed = found.get("messages")
    return [str(m["id"]) for m in listed or [] if isinstance(m, dict) and m.get("id")][:limit]


def fetch(token: str, message_id: str) -> dict[str, Any]:
    """One message, whole (format=raw: the email as it was sent, base64url-encoded in "raw")."""
    quoted = urllib.parse.quote(message_id, safe="")
    return _retrying(lambda: _api(f"/messages/{quoted}", token, {"format": "raw"}))
