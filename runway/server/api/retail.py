"""Amazon, Target and Costco orders: the Settings page's calls, and Runway for iPhone's (/api/ext/...), which bring the
orders in."""
from __future__ import annotations

import os
from datetime import datetime
import threading
from dataclasses import dataclass

from sqlalchemy import select

from ...providers import carta_web
from ...domain import categorize, retail
from ...storage import db
from ... import monitoring, validate
from ...storage import settings_keys as sk
from ...storage.models import RetailCharge
from ..common import ApiError, row_id, text
from . import transactions


def api_retail(conn, _q, _b):
    return retail.status(conn)


def api_retail_settings(conn, _q, body):
    if "ai" in body:
        db.set_setting(conn, sk.RETAIL_AI, str(validate.flag(body.get("ai"))))
    return {"ok": True}


def api_retail_match(conn, _q, _b):
    """Categorize items still waiting (with the AI, if set up), then match and split again."""
    items = retail.categorize_items(conn)
    out = retail.match_and_apply(conn)
    for ch in conn.execute(select(RetailCharge.id).where(RetailCharge.tx_id.is_not(None),
                                                         RetailCharge.applied.is_not(None))).fetchall():
        r = retail.apply(conn, ch["id"])
        if r in ("split", "category"):
            out[r] += 1
    out["items"] = items
    return out


def api_retail_order(conn, _q, _b, oid):
    try:
        return retail.order_detail(conn, oid)
    except retail.RetailError as e:
        raise ApiError(str(e), 404) from e


def _item_id(item_id) -> int:
    return row_id(item_id, "Item not found")


def api_retail_item(conn, _q, body, item_id):
    """Pick an item's category, or accept the AI's proposed new one (`new_category`: {name, parent}): it's created, then used.
    Sends back what Undo needs (`was`: the items and memory it changes, and the transactions it re-splits), which
    POST /api/retail/items/{id}/restore puts back."""
    category, created = text(body.get("category"), "category"), False
    iid = _item_id(item_id)
    state = retail.item_undo_state(conn, iid)
    was = {**state, "tx": transactions.snapshot(conn, retail.item_transactions(conn, [i["id"] for i in state["items"]]), orders=True)}
    remember = "remember" not in body or validate.on(body["remember"])   # (on unless it's switched off)
    try:
        if body.get("new_category"):
            if not isinstance(body["new_category"], dict):
                raise ApiError("The suggested category has no name")
            category, created = categorize.create_proposed(conn, body["new_category"])
        return {**retail.set_item_category(conn, iid, category, remember),
                "category": category, "created": created, "was": was}
    except (retail.RetailError, ValueError) as e:
        raise ApiError(str(e)) from e


def api_retail_item_restore(conn, _q, body, _item_id):
    """Undo a category picked for an item: the `was` its reply sent."""
    if not isinstance(body.get("was"), dict):
        raise ApiError("Nothing to put back")
    retail.restore_item_state(conn, body["was"])
    if isinstance(body["was"].get("tx"), list):
        transactions.restore(conn, body["was"]["tx"])
    return {"ok": True}


def api_retail_suggest(conn, _q, _b, order_id):
    """The AI's category (or a new one) for each item of the order that has none. Nothing is saved."""
    try:
        return retail.suggest_for_order(conn, order_id)
    except retail.RetailError as e:
        raise ApiError(str(e), 502) from e


def _charge_was(conn, charge_id: str) -> dict:
    """A charge's pairing and its transaction (with its order's items), as Undo puts them back (api_retail_charge_restore)."""
    state = retail.charge_state(conn, charge_id)
    if not state:
        raise ApiError("Charge not found", 404)
    return {"charge": state, "tx": transactions.snapshot(conn, [state["tx_id"]], orders=True) if state["tx_id"] else []}


def api_retail_unlink(conn, _q, _b, charge_id):
    was = _charge_was(conn, charge_id)
    retail.unlink(conn, charge_id)
    return {"ok": True, "was": was}


def api_retail_charge_restore(conn, _q, body, charge_id):
    """Undo "Not this transaction" or "Split by items": the charge paired as it was, and its transaction as it was."""
    was = body.get("was")
    if not isinstance(was, dict) or not isinstance(was.get("charge"), dict) or was["charge"].get("id") != charge_id:
        raise ApiError("Nothing to put back")
    retail.restore_charge(conn, was["charge"])
    if isinstance(was.get("tx"), list):
        transactions.restore(conn, was["tx"])
    return {"ok": True}


def api_retail_link(conn, _q, body, charge_id):
    try:
        return {"result": retail.link(conn, charge_id, text(body.get("tx_id"), "tx_id"))}
    except retail.RetailError as e:
        raise ApiError(str(e)) from e


def api_retail_apply(conn, _q, _b, charge_id):
    """Split this charge's transaction by its items even if you had categorized it yourself (with what Undo needs)."""
    was = _charge_was(conn, charge_id)
    return {"result": retail.apply(conn, charge_id, force=True), "was": was}


def api_retail_candidates(conn, _q, _b, charge_id):
    try:
        return retail.candidates(conn, charge_id)
    except retail.RetailError as e:
        raise ApiError(str(e), 404) from e


# Runway for iPhone's calls (/api/ext/...), signed with its OAuth access token rather than a sign-in (Handler._extension).
# Each takes one page the app read from the store, and says what to fetch next. (They were the browser extension's
# first: the app runs the same importers, so the routes and their answers are the ones the extension had.)

@dataclass(frozen=True)
class ExtCaller:
    """Who made an /api/ext/ call: Runway for iPhone, approved by `sub` (Handler._ext_caller)."""
    sub: str


TARGET_DETAIL_URLS = {
    # {base} is Target's order API as the app found it on target.com, {key} its API key, {order} the order.
    "store": ["{base}/{order}/store_order_details?key={key}"],
    # An online order's details, as its page on target.com reads them (with its items in packages[].order_lines).
    "online": ["https://api.target.com/post_orders/v1/{order}?key={key}", "https://api.target.com/post_orders/v1/{order}",
               "{base}/{order}/orders?key={key}", "{base}/orders/{order}?key={key}"],
}
# The order's own page on target.com, for orders none of those addresses answer: the app loads it, sees which
# addresses it called for the order's items, reads them, and remembers them for the next orders.
TARGET_ORDER_PAGES = {
    "store": "https://www.target.com/orders/stores/{order}",
    "online": "https://www.target.com/orders/{order}",
}


# Costco's receipts come from one GraphQL service, which the app asks for `max_days` of receipts at a time,
# from `since` to today. The requests are made from costco.com's own account page, so they're the site's own kind of
# request: the page keeps its sign-in in localStorage, and `storage_headers` says which header each stored value goes
# in ({header: [localStorage key, text put before the value]}). The sign-in itself never leaves the page: each reply
# is posted to /api/ext/costco/history. If costco.com's page changes, this is what to change (the app only
# does as it's told here).
COSTCO_GRAPHQL_CONFIG = {
    "url": retail.COSTCO_GRAPHQL,
    "query": retail.COSTCO_QUERY,
    "max_days": retail.COSTCO_MAX_DAYS,
    "variables": {"documentType": "all", "documentSubType": "all"},   # warehouse, gas station and car wash receipts
    # The page that sets up the sign-in in localStorage (costco.com's account app; its own address for Orders &
    # Purchases is .../myaccount/#/app/<id>/ordersandpurchases, which the app follows a link to if needed).
    "page": "https://www.costco.com/myaccount/",
    "headers": {"Content-Type": "application/json-patch+json", "costco.env": "ecom", "costco.service": "restOrders",
                "client-identifier": "481b1aec-aa3b-454b-b81b-48187e28f205"},   # the site's own, the same for everyone
    "storage_headers": {"costco-x-authorization": ["idToken", "Bearer "], "costco-x-wcs-clientId": ["clientID", ""]},
}


# Target's order history: the address its orders page uses for online orders, which answers for store purchases too,
# 100 orders a page. (The older address, which the page's In-store tab still uses, takes 10 a page and gives a store
# purchase no order number, only a receipt id.) The app tries `url` first and falls back to `fallback_url` if
# that isn't answered. {base} is the older API's address as the app found it, {key} its API key.
TARGET_HISTORY = {
    "url": "https://api.target.com/post_orders/v1/orders/history?page_number={page}&page_size={size}"
           "&order_purchase_type={type}&key={key}",
    "page_size": 100,
    "fallback_url": "{base}/order_history?page_number={page}&page_size={size}&order_purchase_type={type}"
                    "&pending_order=true&shipt_status=true&key={key}",
    "fallback_page_size": 10,
}


def ext_start(conn, body, _caller: ExtCaller):
    r = body.get("retailer")
    if r not in retail.RETAILERS:
        raise retail.RetailError("Unknown store")
    return {"since": retail.since(conn, r), "detail_urls": TARGET_DETAIL_URLS if r == "target" else None,
            "order_pages": TARGET_ORDER_PAGES if r == "target" else None,
            "history": TARGET_HISTORY if r == "target" else None,
            "graphql": COSTCO_GRAPHQL_CONFIG if r == "costco" else None,
            "version": os.environ.get("RUNWAY_VERSION") or "dev"}


def ext_amazon_transactions(conn, body, _caller: ExtCaller):
    seen, data, page = body.get("seen"), body.get("data"), body.get("page")
    return retail.amazon_transactions(conn, str(body.get("html") or ""), seen if isinstance(seen, dict) else None,
                                      data=data if isinstance(data, dict) else None,
                                      page=page if isinstance(page, dict) else None)


def ext_amazon_order(conn, body, _caller: ExtCaller):
    return retail.amazon_order(conn, str(body.get("order_number") or ""), str(body.get("html") or ""),
                               final=body.get("final", True) is not False)


def ext_costco_history(conn, body, _caller: ExtCaller):
    return retail.costco_history(conn, body.get("data"))


def ext_target_history(conn, body, _caller: ExtCaller):
    return retail.target_history(conn, body.get("data"), body.get("purchase_type"))


def ext_target_order(conn, body, _caller: ExtCaller):
    return retail.target_order(conn, str(body.get("order_number") or ""), body.get("data"),
                               final=body.get("final", True) is not False)


_retail_categorize_lock = threading.Lock()


_categorize_waiting: set[str] = set()   # retailers with a categorizing thread waiting for the lock (one is enough)
_categorize_waiting_lock = threading.Lock()


def _categorize_retail(retailer: str) -> None:
    with _retail_categorize_lock:   # one at a time ("Import both" finishes Amazon, then Target)
        with _categorize_waiting_lock:
            _categorize_waiting.discard(retailer)   # from here on, a new finish needs a run of its own
        try:
            with db.session() as conn:
                retail.categorize_and_apply(conn, retailer)
        except Exception:
            monitoring.report()


def _categorize_later(retailer: str) -> None:
    """Start a categorizing thread for this retailer, unless one is already waiting its turn: it picks up everything
    saved by then, so a burst of finishes doesn't pile up threads (and AI calls)."""
    with _categorize_waiting_lock:
        if retailer in _categorize_waiting:
            return
        _categorize_waiting.add(retailer)
    threading.Thread(target=_categorize_retail, args=(retailer,), daemon=True).start()


# What a complete import notes did it (sk.retail_last_via, sk.CARTA_WEB_LAST_VIA), for Settings: Runway for iPhone. One
# from before the app has nothing there (the browser extension's), and is left as it is.
VIA = "app"


def ext_finish(conn, body, _caller: ExtCaller):
    """Matches and answers straight away; categorizing the new items (the AI model can take a while, longer than
    the app should wait) carries on after the answer, once this request's writes are saved. A complete import notes
    that Runway for iPhone did it (retail.finish's `via`)."""
    retailer = body.get("retailer")
    out = retail.finish(conn, retailer, complete=body.get("complete", True) is not False, categorize_now=False, via=VIA)
    conn.commit()
    _categorize_later(retailer)
    return out


def ext_carta_data(conn, body, _caller: ExtCaller):
    try:
        return carta_web.ingest(conn, str(body.get("url") or ""), body.get("data"))
    except carta_web.CartaWebError as e:
        raise retail.RetailError(str(e)) from e


def _skipped(body) -> int:
    """How many of Carta's pages wouldn't open (`skipped`, which an app from before it was counted doesn't send): from 1 to
    100, and anything else is none."""
    n = body.get("skipped")
    return n if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 100 else 0


def ext_carta_finish(conn, body, _caller: ExtCaller):
    return carta_web.finish(conn, via=VIA, skipped=_skipped(body))


def _zoned(when: str | None) -> str | None:
    """A last-import time as saved (the machine's local time, no zone) with the machine's offset, so the app can tell
    when it was wherever it is (AGENTS.md, "Time zones"); None for none or one that doesn't read as a time."""
    try:
        return datetime.fromisoformat(when).astimezone().isoformat(timespec="seconds") if when else None
    except ValueError:
        return None


def ext_status(conn, body, _caller: ExtCaller):
    """Charges still without a transaction, now (you may have matched some yourself since the last import), and when
    each store (and Carta) was last imported in full: a store's local date and time with the machine's UTC offset, a
    day for Carta, or None."""
    return {"unmatched": {r: retail.unmatched_count(conn, r) for r in retail.RETAILERS},
            "last": {**{r: _zoned(db.get_setting(conn, sk.retail_last(r))) for r in retail.RETAILERS},
                     "carta": db.get_setting(conn, sk.CARTA_WEB_LAST)}}


# Each takes (conn, body, caller: ExtCaller).
EXT_ROUTES = {
    "/api/ext/status": ext_status,
    "/api/ext/carta/start": lambda conn, body, _caller: carta_web.start(conn),
    "/api/ext/carta/data": ext_carta_data,
    "/api/ext/carta/finish": ext_carta_finish,
    "/api/ext/start": ext_start,
    "/api/ext/amazon/transactions": ext_amazon_transactions,
    "/api/ext/amazon/order": ext_amazon_order,
    "/api/ext/target/history": ext_target_history,
    "/api/ext/target/order": ext_target_order,
    "/api/ext/costco/history": ext_costco_history,
    "/api/ext/finish": ext_finish,
}
MAX_EXT_BODY = 16 * 1024 * 1024      # one store page (Amazon's order pages are large)
