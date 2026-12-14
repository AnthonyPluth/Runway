"""Email receipts' Gmail connections (Settings → Accounts): the OAuth client's settings, connecting a mailbox read-only
at Google and coming back, listing them and disconnecting one. runway/providers/gmail.py does the work. A mailbox is
the signed-in person's who connected it for as long as they may sign in (gmail.end_lapsed); the whole household sees
and can disconnect each one. Assistants never reach any of it (mcp_access.BLOCKED)."""
from __future__ import annotations

import os

from ... import oidc
from ...providers import gmail
from ..common import ApiError, Response, _current, public_address, row_id, text

CALLBACK = "/api/mailboxes/callback"
# How a return from Google went, for the page it lands on (ReceiptsCard.svelte says it in words): the error's kind,
# never what it says or what Google sent.
BACK = {gmail.Declined: "denied", gmail.Refused: "refused", gmail.WrongScope: "scope"}


def _person() -> tuple[str | None, str | None]:
    """The signed-in person's sub and email, or (None, None) without sign-in."""
    user = getattr(_current, "user", None) or {}
    return (user.get("sub"), user.get("email")) if oidc.enabled() else (None, None)


def _started_by() -> str:
    """Who is connecting a mailbox: the signed-in person (their sub), or "local" without sign-in."""
    return _person()[0] or "local"


def redirect_uri(origin: str | None = None) -> str:
    """Where Google sends the browser back to: Runway's public address (or the one you're using) + CALLBACK. It must be
    an authorized redirect URI of the OAuth client in Google's console."""
    return public_address(origin) + CALLBACK


def api_mailboxes(conn, _q, _b):
    """The connected mailboxes (address, status, last error; never a token), and the OAuth client's settings: its id,
    whether a secret is saved, and the redirect URI when RUNWAY_PUBLIC_URL decides it (else the page's own address).
    A mailbox whose connector can no longer sign in is ended first, so none is listed that can't be used."""
    gmail.end_lapsed(conn)
    return {**gmail.client(conn), "redirect_uri": redirect_uri() if os.environ.get("RUNWAY_PUBLIC_URL") else None,
            "mailboxes": [{"id": m["id"], "address": m["address"], "status": m["status"], "last_error": m["last_error"]}
                          for m in gmail.listing(conn)]}


def api_mailbox_settings(conn, _q, body):
    """The OAuth client's id and secret, from Google's console. The secret is only ever replaced, never shown."""
    client_id = text(body.get("client_id"), "client_id") if "client_id" in body else None
    gmail.save_settings(conn, client_id, text(body.get("client_secret"), "client_secret"))
    return {"ok": True}


def api_mailbox_connect(conn, _q, body):
    """Where to send the browser to approve read-only access at Google."""
    try:
        return {"url": gmail.start(conn, _started_by(), redirect_uri(text(body.get("origin"), "origin") or None))}
    except gmail.NotConfigured as e:
        raise ApiError(str(e)) from e


def api_mailbox_callback(conn, q, _b) -> Response:
    """Back from Google: keep the mailbox, and go to Settings → Accounts with how it went (?gmail=...)."""
    params = {k: v[0] for k, v in q.items() if v}
    sub, email = _person()
    try:
        gmail.finish(conn, _started_by(), params, owner_sub=sub, owner_email=email)
        outcome = "connected"
    except gmail.GmailError as e:
        outcome = next((code for kind, code in BACK.items() if isinstance(e, kind)), "failed")
    return Response(b"", "text/plain", status=302, headers={"Location": f"/?gmail={outcome}#setup/accounts"})


def api_mailbox_disconnect(conn, _q, _b, mailbox_id: str):
    """Revoke a mailbox at Google, then forget it, even when Google can't be reached: `revoked` says whether it was told."""
    try:
        revoked = gmail.disconnect(conn, row_id(mailbox_id))
    except KeyError:
        raise ApiError("Not found", 404) from None
    return {"ok": True, "revoked": revoked}
