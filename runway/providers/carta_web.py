"""Carta through Runway for iPhone: your equity as carta.com shows it to you, with the sign-in you gave the app.

Carta's API needs Carta to approve each app, so instead Runway for iPhone (ios/) opens Carta out of sight,
notes the data requests Carta's own pages make, fetches the same addresses again (reads only, same site), and sends
the replies here, with the address of each page it opened. Carta's start page only names your accounts: Runway answers
with the ones to open, where your holdings are. Carta's web app isn't documented, so everything is read loosely: any
object that looks like a security (an id and a quantity, plus an exercise price, an option type, a vesting schedule or a
certificate) is a grant, and the nearest company around it is its company. What the app read is kept (Settings -> Accounts -> Store imports ->
Carta -> download) so the reading can be improved when Carta's pages differ from what's expected: only the replies that
can hold a grant or lead to one, without the emails, PINs and tokens in them (see _saved). A read with
pages that wouldn't open saves what it found, but isn't a full one: it keeps a warning and the day of the last full read.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from collections import Counter
from datetime import date

from sqlalchemy import delete, insert, select, update

from . import carta
from ..storage import db
from ..storage import settings_keys as sk
from ..storage.models import EquityCompany, EquityGrant

APP_HOST = "app.carta.com"
START_URL = f"https://{APP_HOST}/"
CARTA_HOSTS = re.compile(r"(^|\.)carta\.com$")
# Addresses in Carta's replies worth reading too (holdings, grants, valuations), and ones never to touch.
FOLLOW = re.compile(r"portfolio|holding|securit|grant|option|certificate|vest|fmv|fair.?market|valuation|equity|issuer|compan|rsu", re.I)
NEVER = re.compile(r"logout|log-out|signout|sign-out|delete|remove|cancel|accept|exercise|sign|consent|download|export|upload|\.pdf", re.I)
# What Carta's pages load around your holdings (its support chat, analytics, menus, messages, documents and tasks): a reply
# whose path has one of these parts isn't saved. Only what can't hold a grant belongs here; an address that isn't known is saved.
PAGE_CHROME = ("/support-hub/", "/fe-platform/pendo-config/", "/fe-platform/global-nav-config/", "/communication-center/",
               "/data-rooms/", "/api/tasks/", "/list_cached/")
# Who you are to Carta and what signs you in, by key, written so that Carta's two spellings (userKey, user_key) are one:
# their values are never saved, and neither is any key's that has "email" in it or ends in "token".
PRIVATE = frozenset({"supportpin", "accesspin", "userkey", "apikey", "licensekey", "sierrauserassertion"})
BLANK = "…"
MAX_CAPTURE = 6_000_000     # characters of replies kept per import
MAX_FOLLOW = 60
MAX_OPEN = 3    # accounts opened from one list of them
MAX_NAMED = 8   # addresses named when a read found nothing

_COMPANY_NAME = ("issuerName", "companyName", "legalName", "corporationName", "issuerLegalName", "organizationName")
_COMPANY_ID = ("issuerId", "companyId", "corporationId", "organizationId")
_PRICE = ("fairMarketValue", "latestFairMarketValue", "fmv", "fmvPerShare", "currentFmv", "sharePrice", "pricePerShare",
          "currentSharePrice", "preferredPrice")
_SECURITY_SIGNS = ("exercisePrice", "strikePrice", "optionType", "vestingSchedule", "vestingStartDate", "certificateLabel",
                   "securityType", "grantDate", "quantityVested", "vestedQuantity", "exercisedQuantity", "cumulativeVestedShares")


class CartaWebError(ValueError):
    pass


def carta_url(url: str) -> bool:
    u = urllib.parse.urlsplit(url or "")
    return u.scheme == "https" and bool(CARTA_HOSTS.search((u.hostname or "").lower()))


def _app_address(text) -> str | None:
    """An address in a reply (a relative one is the app's own) as a full one, if it's on app.carta.com and not one never to
    touch: the rest of carta.com is Carta's public site, with nothing of yours on it."""
    if not isinstance(text, str) or not text:
        return None
    try:
        url = urllib.parse.urljoin(START_URL, text)
        u = urllib.parse.urlsplit(url)
    except ValueError:   # not an address
        return None
    # The whole of it, so not one with a user name or a port either.
    if u.scheme != "https" or u.netloc.lower() != APP_HOST or NEVER.search(url):
        return None
    return url.split("#")[0]


def start(conn) -> dict:
    db.set_setting(conn, sk.CARTA_WEB_CAPTURE, json.dumps([]))
    return {"start_url": START_URL, "max_follow": MAX_FOLLOW}


def _capture(conn) -> list:
    try:
        return json.loads(db.get_setting(conn, sk.CARTA_WEB_CAPTURE) or "[]")
    except ValueError:
        return []


_EMBEDDED = re.compile(r"#embedded-\d+$")   # what the app adds to a page's address for the data the page came with
_ADDRESS = re.compile(r"https?://|/", re.I)


def _worth_saving(entry: dict) -> bool:
    """Whether a reply can hold a grant or lead to one: from Carta's app and not one of PAGE_CHROME. The data a page outside
    /investors/ came with (the start page's is your profile) is saved only when there's a grant in it: where your holdings
    live in Carta isn't certain."""
    u = urllib.parse.urlsplit(entry["url"])
    if u.netloc.lower() != APP_HOST or any(part in f"{u.path}/" for part in PAGE_CHROME):
        return False
    return u.path.startswith("/investors/") or not _EMBEDDED.search(entry["url"]) or _holds_grant(entry)


def _holds_grant(entry: dict) -> bool:
    """Also one that's no longer yours: finish() removes it."""
    try:
        found = read([entry])
        return bool(found["grants"] or found["gone"])
    except (AttributeError, TypeError, ValueError):   # data the reader can't follow: once saved, it would stop finish() too
        return False


def _private(key: str) -> bool:
    flat = re.sub(r"[^a-z0-9]", "", key.lower())
    return flat in PRIVATE or "email" in flat or flat.endswith("token")


def _blanked(data):
    """A reply as it's saved: the value of every private key in it, at any depth, is blanked, and so is one in the query of
    an address in it."""
    if isinstance(data, dict):
        return {k: BLANK if _private(k) else _blanked(v) for k, v in data.items()}
    if isinstance(data, list):
        return [_blanked(v) for v in data]
    return _blanked_address(data) if isinstance(data, str) and _ADDRESS.match(data) else data


def _blanked_address(url: str) -> str:
    """An address as it's saved: the same, for the private keys in its query (or after its #)."""
    return re.sub(r"([?&#]([^?&#=]+)=)[^&#]*", lambda m: m[1] + BLANK if _private(m[2]) else m[0], url)


def _saved(url: str, data, opens: list[str]) -> dict | None:
    """A reply as it's saved, or None when it isn't worth saving. A list of accounts that isn't leaves only the pages it
    opens (`opens`), so another list doesn't open them again."""
    entry = {"url": _blanked_address(url), "data": _blanked(data)}
    if _worth_saving(entry):
        return entry
    return {**entry, "data": _blanked({"accounts": [{"url": u} for u in opens]})} if opens else None


def clean(capture: list) -> list:
    """A saved read as it would be saved now: one from before Runway left anything out has it all."""
    entries = (_saved(c["url"], c["data"], _accounts(c["url"], c["data"])) if "data" in c else {"url": _blanked_address(c["url"])}
               for c in capture)
    return [e for e in entries if e]


def last_read(conn) -> list:
    """The pages and replies of the last read, for the file Settings downloads."""
    return clean(_capture(conn))


def _links(data, found: set) -> None:
    """Carta addresses mentioned in a reply that look like they hold equity data."""
    if isinstance(data, dict):
        for v in data.values():
            _links(v, found)
    elif isinstance(data, list):
        for v in data[:500]:
            _links(v, found)
    elif isinstance(data, str) and len(data) < 400 and data.startswith(("http://", "https://", "/api/")):
        url = _app_address(data)
        if url and FOLLOW.search(data):
            found.add(url)


# Where carta.com's portfolio pages read your companies, each company's securities and its fair market value. Pages
# don't always leave a note of every data request they make (the browser keeps only so many), so these are read too.
_PORTFOLIO_PAGE = re.compile(r"/investors/(?:individual|fund)/(\d+)/")
_COMPANY_LIST = re.compile(r"/api/investors/portfolio/fund/(\d+)/list/")
_BY_COMPANY = (re.compile(r"/corporation/(\d+)/"), re.compile(r"/issuers/(?:v\d+/)?(\d+)/"))
_FMV = re.compile(r"/issuers/(?:v\d+/)?(\d+)/fair-market-value/")


def _known(url: str, data, found: set) -> None:
    pk = None
    if isinstance(data, dict) and str(data.get("corporation_pk") or "").isdigit():
        pk = str(data["corporation_pk"])
    elif (m := _PORTFOLIO_PAGE.search(url)):
        pk = m.group(1)
    if pk:
        found.add(urllib.parse.urljoin(START_URL, f"/api/investors/portfolio/fund/{pk}/list/"))
    if (m := _COMPANY_LIST.search(url)) and isinstance(data, dict):
        pk = m.group(1)
        companies = (data.get("results") or {}).get("companies") if isinstance(data.get("results"), dict) else None
        for c in companies or []:
            cid = str((c or {}).get("corporation_id") or "")
            if cid.isdigit():
                found.add(urllib.parse.urljoin(START_URL, f"/api/investors/holdings/portfolio/{pk}/corporation/{cid}/securities/"))
                found.add(urllib.parse.urljoin(START_URL, f"/api/issuers/v1/{cid}/fair-market-value/portfolio/{pk}/"))


def _accounts(url: str, data) -> list[str]:
    """The pages to open, from Carta's list of the accounts you can switch to: the ones it calls a portfolio (an
    investor's holdings), or all of them when it calls none that."""
    if "/account-switcher/" not in urllib.parse.urlsplit(url).path or not isinstance(data, dict):
        return []
    listed = data.get("accounts")
    accounts = [a for a in listed if isinstance(a, dict)] if isinstance(listed, list) else []
    accounts = [a for a in accounts if a.get("accountType") == "portfolio"] or accounts
    pages = [page for a in accounts if (page := _app_address(a.get("url")))]
    return list(dict.fromkeys(pages))[:MAX_OPEN]


def ingest(conn, url: str, data) -> dict:
    """One reply the app read from Carta, or one page it opened (`{"page": true}`, kept as its address alone, with no
    "data"). Returns more Carta addresses worth reading (`follow`) and pages worth opening (`open`), also from a reply
    that isn't worth saving."""
    if not carta_url(url):
        raise CartaWebError("Only replies from carta.com are read")
    page = isinstance(data, dict) and len(data) == 1 and data.get("page") is True
    cap = _capture(conn)
    replies = [c for c in cap if "data" in c]
    opened = {u for c in replies for u in _accounts(c["url"], c["data"])}   # answered already, in this import
    to_open = [u for u in _accounts(url, data) if _blanked_address(u) not in opened]
    entry = {"url": _blanked_address(url)} if page else _saved(url, data, to_open)
    size = sum(len(json.dumps(c["data"])) for c in replies)
    # A page and a reply from the same address are both kept, and so are two replies whose addresses only a blanked part told apart.
    have = {(c["url"], "data" in c) for c in cap}
    kept = (entry is not None and (url, not page) not in have and entry not in cap
            and size + len(json.dumps(entry.get("data"))) <= MAX_CAPTURE)
    if kept:
        cap.append(entry)
        db.set_setting(conn, sk.CARTA_WEB_CAPTURE, json.dumps(cap))
    found: set = set()
    _links(data, found)
    _known(url, data, found)
    return {"follow": sorted(found - {c["url"] for c in cap if "data" in c})[:20],
            # Only from a list that was kept: the ones already opened are read back from there.
            "open": to_open if kept else []}


# ------------------------------------------------------------------------------------------------ reading

def _company_of(d: dict) -> dict | None:
    flat = {k: d.get(k) for k in d if not isinstance(d.get(k), (dict, list))}
    name = carta._pick(flat, *_COMPANY_NAME)
    if not name and carta._pick(flat, *_COMPANY_ID) and isinstance(d.get("name"), str):
        name = d["name"]   # e.g. Carta's list of your companies: {"name": ..., "corporation_id": ...}
    for key in ("issuer", "company", "corporation", "organization"):
        sub = d.get(key)
        if isinstance(sub, dict):
            inner = _company_of(sub) or ({"name": sub.get("name"), "id": sub.get("id"),
                                          "price": carta._num(carta._pick(sub, *_PRICE))} if sub.get("name") else None)
            if inner:
                return inner
    if not name:
        return None
    cid = carta._pick(d, *_COMPANY_ID)
    return {"name": str(name), "id": str(cid) if cid else None, "price": carta._num(carta._pick(d, *_PRICE)),
            "price_date": carta._day(carta._pick(d, "fairMarketValueDate", "fmvDate", "valuationDate", "effectiveDate"))}


_GONE = ("CANCELED", "CANCELLED", "EXPIRED", "TERMINATED", "FORFEITED", "REPURCHASED", "TRANSFERRED", "CONVERTED")


def _gone(d: dict) -> bool:
    """A grant that's no longer yours (canceled, expired, forfeited), which Carta still lists."""
    if any(d.get(k) is True for k in ("is_canceled", "isCanceled", "is_expired", "isExpired", "is_terminated", "isTerminated")):
        return True
    return str(d.get("status") or "").upper() in _GONE


def _security(d: dict) -> dict | None:
    flat = {k: v for k, v in d.items()}
    if not any(carta._pick(flat, s) not in (None, "") for s in _SECURITY_SIGNS):
        return None
    kinds = " ".join(str(carta._pick(flat, k) or "") for k in ("optionType", "subType", "securityType", "type", "label", "kind")).lower()
    if carta._pick(flat, "exercisePrice", "strikePrice", "optionType") is not None or "option" in kinds:
        hint = "option"
    elif "rsu" in kinds or "restricted stock unit" in kinds:
        hint = "rsu"
    elif "rsa" in kinds or "restricted stock award" in kinds:
        hint = "rsa"
    else:
        hint = "shares"
    g = carta._grant(flat, hint)
    if g:   # the web app numbers each kind of security on its own: keep an option and a certificate with the same id apart
        g["id"] = f"carta-web:{hint}:{g['id'].split(':', 1)[1]}"
    return g


def read(capture: list) -> dict:
    """Companies and grants in everything the app read."""
    companies: dict[str, dict] = {}
    grants: dict[str, tuple[str, dict, dict]] = {}
    gone: set[str] = set()

    def company_key(c: dict) -> str:
        key = f"carta:{c['id']}" if c.get("id") else "carta:" + re.sub(r"[^a-z0-9]+", "-", c["name"].lower()).strip("-")
        have = companies.setdefault(key, {"id": key, "name": c["name"], "price": None, "price_date": None})
        if have["name"] is None:
            have["name"] = c["name"]
        if c.get("price") and (not have["price"] or (c.get("price_date") or "") >= (have["price_date"] or "")):
            have["price"], have["price_date"] = c["price"], c.get("price_date")
        return key

    def walk(obj, ctx: str | None, depth: int = 0):
        if depth > 30:
            return
        if isinstance(obj, dict):
            g = _security(obj)
            # A security's own name is not a company's; a company inside it (its issuer) is.
            c = _company_of({k: v for k, v in obj.items() if isinstance(v, dict)} if g else obj)
            here = company_key(c) if c else ctx
            if g:
                # A security that says which company issued it belongs to that company, even when the company's
                # name is in another reply (Carta's holdings replies give only the issuer's number).
                issuer = carta._pick({k: v for k, v in obj.items() if not isinstance(v, (dict, list))}, *_COMPANY_ID)
                owner = f"carta:{issuer}" if issuer else here
                if owner and _gone(obj):
                    gone.add(g["id"])
                elif owner:
                    grants[g["id"]] = (owner, g, obj)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    walk(v, here, depth + 1)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, ctx, depth + 1)

    for c in capture:
        url, data = c.get("url") or "", c.get("data")
        by_url = next((f"carta:{m.group(1)}" for rx in _BY_COMPANY if (m := rx.search(url))), None)
        if (m := _FMV.search(url)) and isinstance(data, dict):
            price = carta._num(carta._pick(data, *_PRICE))
            if price:
                company_key({"id": m.group(1), "name": None, "price": price, "price_date": None})
        walk(data, by_url)
    for cid, _, _ in grants.values():   # a company known only by its number
        have = companies.setdefault(cid, {"id": cid, "name": None, "price": None, "price_date": None})
        if not have["name"]:
            have["name"], have["unnamed"] = f"Carta company {cid.split(':', 1)[1]}", True
    used = {cid for cid, _, _ in grants.values()}
    return {"companies": [c for k, c in companies.items() if k in used], "grants": list(grants.values()),
            "gone": sorted(gone - set(grants))}


def _named(capture: list) -> str:
    """Where a read went, for the sentence that says it found nothing: each address's host and path only (no query, and
    nothing of the replies), with every number (an account's, a company's) blanked. The pages it opened come first."""
    names: Counter[str] = Counter()
    for c in sorted(capture, key=lambda c: "data" in c):
        u = urllib.parse.urlsplit(c.get("url") or "")
        embedded = " (embedded)" if u.fragment.startswith("embedded-") else ""
        names[re.sub(r"\d+", "#", f"{u.hostname} {u.path or '/'}") + embedded] += 1
    return ", ".join(name if n == 1 else f"{name} x{n}" for name, n in list(names.items())[:MAX_NAMED])


def finish(conn, today: date | None = None, via: str | None = None, skipped: int = 0) -> dict:
    """Save what was read: Carta's companies and grants replace the ones Carta sent before. A read that found grants
    also notes what did it (`via`: "app" for Runway for iPhone; None was the browser extension), for Settings. When some
    of Carta's pages wouldn't open (`skipped`, how many), what was read is saved the same way, but the last read's day
    and what did it stay as they were, with a warning that some holdings may be old."""
    capture = _capture(conn)
    replies = sum("data" in c for c in capture)
    found = read(capture)
    if not found["grants"]:
        named = _named(capture)
        unopened = f"{'.' if named else ''} {skipped} page{'' if skipped == 1 else 's'} wouldn't open." if skipped else ""
        db.set_setting(conn, sk.CARTA_WEB_LAST_ERROR, "Runway didn't find any grants in what it read from Carta. Download what "
                                                      "it read (Settings → Services → Store imports → Carta) so the reading can be fixed."
                                                      + (f" Read: {named}" if named else "") + unopened)
        return {"companies": 0, "grants": 0, "pages": replies, **({"skipped": skipped} if skipped else {})}
    today = today or date.today()
    today_iso = today.isoformat()
    for c in found["companies"]:
        row = conn.execute(select(EquityCompany.id).where(EquityCompany.id == c["id"])).fetchone()
        when = c["price_date"] or (today_iso if c["price"] else None)
        if row:   # a company Carta gave no name for this time keeps the one it has
            ec = EquityCompany   # the CASE and COALESCEs, decided here: what Carta didn't send leaves the stored value
            conn.execute(update(ec).where(ec.id == c["id"]).values(
                name=ec.name if c.get("unnamed") else c["name"],
                share_price=ec.share_price if c["price"] is None else c["price"],
                price_as_of=ec.price_as_of if when is None else when, source="carta"))
        else:
            conn.execute(insert(EquityCompany).values(id=c["id"], name=c["name"], share_price=c["price"], price_as_of=when,
                                                      source="carta"))
    for cid, g, raw in found["grants"]:
        carta._save_grant(conn, cid, g, raw, today)
    for gid in found["gone"]:   # canceled or expired since the last import
        conn.execute(delete(EquityGrant).where(EquityGrant.id == gid, EquityGrant.source == "carta"))
    counts = {"companies": len(found["companies"]), "grants": len(found["grants"]), "pages": replies}
    if skipped:
        db.set_setting(conn, sk.CARTA_WEB_LAST_ERROR, f"Runway couldn't open {skipped} of Carta's pages, so some holdings may be "
                                                      "out of date. It will try again at the next import.")
        return {**counts, "skipped": skipped}
    db.set_setting(conn, sk.CARTA_WEB_LAST, today_iso)
    db.set_setting(conn, sk.CARTA_WEB_LAST_VIA, via)
    db.set_setting(conn, sk.CARTA_WEB_LAST_ERROR, None)
    return counts
