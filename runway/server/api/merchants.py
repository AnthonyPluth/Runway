"""Merchant logos: serving one, and choosing one."""
from __future__ import annotations

import hashlib
from typing import Any

from ...domain import merchants
from ... import validate
from ..common import ApiError, Response, text


def api_merchant_logo_file(conn, _q, _b, mid) -> Response:
    """A merchant's logo, as an image. Kept by the browser but checked each time (its ETag), so it's gone at sign-out on
    a shared machine; opened by itself, it's inert (a sandbox)."""
    found = merchants.logo(conn, mid)
    if not found or found[1] not in merchants.TYPES:   # a backup can hold anything; only ever serve an image
        return Response(b"", "text/plain", 404)
    data = found[0]
    ctype = next(t for t in sorted(merchants.TYPES) if t == found[1])   # Runway's own string for it, not the stored one
    return Response(data, ctype, cache="private, no-cache", etag='"' + hashlib.sha256(data).hexdigest()[:20] + '"',
                    csp="default-src 'none'; sandbox")


def api_merchant_logo_options(conn, q, _b):
    """For choosing a merchant's logo: what you chose, and the brands Logo.dev's Brand Search finds for its name."""
    name = (q.get("name", [""])[0] or "").strip()
    out: dict[str, Any] = {"choice": merchants.choice(conn, name), "searchable": merchants.searchable(conn),
           "configured": merchants.configured(conn), "candidates": [], "error": None}
    if name and out["searchable"]:
        found = merchants.search(conn, name)
        if found is None:
            out["error"] = merchants._why
        else:
            out["candidates"] = found[:6]
    return out


def api_merchant_logo(conn, _q, body):
    """Choose the logo for every transaction from a merchant: a website's, none, or (neither) Runway's own pick."""
    try:
        merchants.choose(conn, text(body.get("name"), "name"), text(body.get("website"), "website").strip() or None, validate.on(body.get("hidden")))
    except ValueError as e:
        raise ApiError(str(e)) from e
    return {"ok": True}


def api_holding_logo_options(conn, q, _b):
    """For choosing a holding's logo on Investments: what you chose, and the brands Logo.dev's Brand Search finds for
    its name. A holding is identified by its `group`, which Investments gives each row."""
    try:
        choice = merchants.holding_choice(conn, q.get("group", [""])[0])
    except ValueError as e:
        raise ApiError(str(e)) from e
    name = (q.get("name", [""])[0] or "").strip()
    out: dict[str, Any] = {"choice": choice, "searchable": merchants.searchable(conn),
                           "configured": merchants.configured(conn), "candidates": [], "error": None}
    if name and out["searchable"]:
        found = merchants.search(conn, name)
        if found is None:
            out["error"] = merchants._why
        else:
            out["candidates"] = found[:6]
    return out


def api_holding_logo(conn, _q, body):
    """Choose a holding's logo: a website's, none (its letter), or (neither) Runway's own pick, by ticker or fund family."""
    try:
        merchants.choose_holding(conn, text(body.get("group"), "group"), text(body.get("website"), "website").strip() or None, validate.on(body.get("hidden")))
    except ValueError as e:
        raise ApiError(str(e)) from e
    return {"ok": True}
