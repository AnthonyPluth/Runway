"""Amazon: the Payments → Transactions pages list every card charge with its order number (Amazon charges each
shipment separately), and each order's details page lists its items. Both are read with the `amazon-orders` library's
parsers."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile

from .. import store
from ..store import (RetailError, join_redated, need_details, note_unread, order_key, save_items, save_listed_charge,
                     save_order, tried)
from .common import read_day


def _payment(method: str | None, last4: str | None) -> str | None:
    """"Visa ****1234" (Amazon's own wording usually has the last digits already)."""
    method = " ".join((method or "").split())
    if last4 and last4 not in method:
        method = f"{method} {last4}".strip()
    return method or None


def _amazon_config():
    from amazonorders.conf import AmazonOrdersConfig   # amazon-orders is heavy: loaded only when an Amazon page comes in
    # A config file that doesn't exist: nothing is read from (or written to) ~/.config/amazonorders.
    return AmazonOrdersConfig(config_path=os.path.join(tempfile.gettempdir(), "runway-amazonorders-none.yml"),
                              data={"warn_on_missing_required_field": True})


def _signed_out(html: str) -> bool:
    return bool(re.search(r"<form[^>]+name=['\"]signIn['\"]|ap/signin", html[:200_000])) and "apx-transaction" not in html


def _amazon_blocked(html: str) -> RetailError | None:
    """Amazon showed its sign-in or robot-check page instead of an order (its order pages link to sign-in anyway, so
    only the sign-in form itself counts)."""
    head = html[:200_000]
    if re.search(r"/errors/validateCaptcha|captchacharacters|<title>[^<]*Robot Check", head, re.I):
        return RetailError("Amazon asked to check you're not a robot. Open amazon.com in this browser, answer it, then "
                           "import again.", "robot")
    if re.search(r"<form[^>]+name=['\"]signIn['\"]|id=['\"]ap_email['\"]", head):
        return RetailError("Amazon asked to sign in. Sign in to Amazon in this browser, then try again.", "signin")
    return None


AMAZON_ORDER = re.compile(r"^(?:\d{3}|D\d{2})-\d{7}-\d{7}$")


def _page_key(txs, next_form) -> str:
    """What a page of transactions holds, so the same page sent twice in one import is known (Amazon answering a
    request for the next page with the one it already gave). What to ask for the page after it with isn't part of it, as
    Amazon gives the same rows again with a new one; only a page with no rows has nothing else to be known by."""
    rows = [(t.order_number, str(t.completed_date), t.grand_total, t.payment_method) for t in txs]
    page = [rows, None if rows else next_form]
    return "page|" + hashlib.sha256(json.dumps(page, sort_keys=True, default=str).encode()).hexdigest()


_LISTED = re.compile(r"(.+)\|(\d{4}-\d\d-\d\d)\|(-?\d+)")   # a charge's key in `seen`: order number, date, cents


def _listed(seen: dict[str, int]) -> dict[tuple[str, int], dict[str, int]]:
    """The charges this import has found so far: {(order id, cents): {date: how many}}."""
    out: dict[tuple[str, int], dict[str, int]] = {}
    for k, n in seen.items():
        if m := _LISTED.fullmatch(k):
            out.setdefault((order_key("amazon", m[1]), int(m[3])), {})[m[2]] = n
    return out


def amazon_transactions(conn, html: str, seen: dict | None = None, data: dict | None = None,
                        page: dict | None = None) -> dict:
    """One page of Amazon's Payments → Transactions. Saves each charge and refund against its order.

    The first page is always the page's HTML. Amazon's newer Transactions page then gives further pages as data: the
    app sends that reply as `data`, with `page`, the `next_form` it asked for it with.

    Returns what the app should do next: `next_form` (what to ask for the next page with: posted back to the
    same page, or, when it has an `exclusiveStartKey`, sent to Amazon's transactions data address; None when this
    page reaches back past `since`), `orders`, the order numbers whose details it should send, `repeated` when this
    page was one already read (and nothing on it is saved again), and `seen`, which it sends back with the next page
    (so the same charge twice across two pages is still two charges, and a charge whose date Amazon has changed is
    known once the import has read back past its old one: `store.join_redated`)."""
    # amazon-orders (and BeautifulSoup) are heavy: loaded only when an Amazon page comes in.
    from amazonorders.exception import AmazonOrdersError
    from amazonorders.transactions import TransactionsPage
    cfg = _amazon_config()
    if data is not None:
        txs, next_form = _data_page(cfg, data, page)
    else:
        from bs4 import BeautifulSoup
        if _signed_out(html):
            raise RetailError("Amazon asked to sign in. Sign in to Amazon in this browser, then try again.", "signin")
        blocked = _amazon_blocked(html)
        if blocked:
            raise blocked
        try:
            txs, next_form = TransactionsPage(cfg).parse_page(BeautifulSoup(html, cfg.bs4_parser))
        except AmazonOrdersError as e:
            raise RetailError(f"Runway couldn't read Amazon's transactions page: {e}") from e
    seen = {str(k): int(v) for k, v in (seen or {}).items() if isinstance(v, int)}
    key = _page_key(txs, next_form)
    if key in seen:   # read already in this import: saving it again would count each of its charges twice
        # `next_form` stays as the page gave it: an importer older than 1.4.1 (the browser extension's) doesn't look at
        # `repeated`, and would take None for the end of the history and mark the import complete after reading only its first page.
        return {"next_form": next_form, "orders": [], "read": len(txs), "seen": seen, "repeated": True}
    seen[key] = 1
    start = store.since(conn, "amazon")
    numbers: list[str] = []
    oldest: str | None = None
    last: str | None = None   # the date the page ends on, which the next one carries on from
    for t in txs:
        day = read_day(t.completed_date)
        oldest = min(oldest or day, day) if day else oldest
        last = day or last
        number = (t.order_number or "").strip()
        if not day or not AMAZON_ORDER.match(number) or t.grand_total is None:
            continue   # a payment that isn't for an order (a gift card reload, a bank refund line, ...)
        cents = round(t.grand_total * 100)
        k = f"{number}|{day}|{cents}"
        seen[k] = seen.get(k, 0) + 1   # the same amount twice on one day for one order: two charges
        if day < start:
            continue
        save_order(conn, "amazon", number)
        save_listed_charge(conn, "amazon", number, day, cents, seen[k], _payment(t.payment_method, t.payment_method_last_4))
        numbers.append(number)
    if last or not next_form:
        join_redated(conn, _listed(seen), last if next_form else None)
    more = bool(next_form and oldest and oldest >= start)
    return {"next_form": next_form if more else None, "orders": need_details(conn, "amazon", numbers), "read": len(txs),
            "seen": seen, "repeated": False}


def _data_page(cfg, data: dict, page: dict | None):
    """A further page of Amazon's newer Transactions page: its transactions data reply, read as amazon-orders reads
    it, and what to ask for the page after it with (`page` with the reply's last key)."""
    from amazonorders.exception import AmazonOrdersError
    from amazonorders.transactions import TransactionsPage
    if not isinstance(page, dict) or not page.get("exclusiveStartKey"):
        raise RetailError("Runway couldn't read Amazon's transactions: that page wasn't one it asked for")
    try:
        display = data["displayResponse"]
        # amazon-orders reads this reply in `get_page`, which fetches it too; Runway for iPhone does the fetching. The
        # method is private, so a release that renames it is read as a changed page (AttributeError), not a crash.
        txs = TransactionsPage(cfg)._parse_transaction_list(display["transactionsList"])
    except (AmazonOrdersError, AttributeError, KeyError, TypeError, ValueError) as e:
        raise RetailError("Runway couldn't read Amazon's transactions: Amazon may have changed the page") from e
    last = display.get("lastEvaluatedKey")
    return txs, ({**page, "exclusiveStartKey": last} if last and txs else None)


ENCRYPTED = "csd-encrypted-sensitive"   # the class of what Amazon sends encrypted, for the page's own scripts to decrypt
# What else a page that couldn't be read is checked for: {its name in the note: how it's found}.
PAGE_MARKS = {ENCRYPTED: f".{ENCRYPTED}", "viewport": 'meta[name="viewport" i]', "signIn": 'form[name="signIn"], #ap_email'}


def _unread_note(cfg, html: str, error: Exception | None = None) -> str:
    """Why an order's page couldn't be read (one of store.UNREAD_REASONS, and an error's class name), then what the page
    was like: its size, which of the library's order-details sections and of PAGE_MARKS it has, and how many items each
    of the library's item selectors finds anywhere on it, in the library's order. For example:
    "no_items; 34012 bytes; has div#orderDetails, viewport; items 0, 0, 0, 0".

    The page says who bought what and where it went, so nothing from it is kept, an error's message included (it can
    quote the page): the note is made only of numbers and of names written here and in the library."""
    from amazonorders.exception import AmazonOrdersError
    from bs4 import BeautifulSoup
    size = f"{len(html.encode('utf-8', 'surrogatepass'))} bytes"   # (JSON can carry half of a character)
    try:
        page = BeautifulSoup(html, cfg.bs4_parser)
        sections = [css for css in cfg.selectors.ORDER_DETAILS_ENTITY_SELECTOR if page.select_one(css)]
        marks = [name for name, css in PAGE_MARKS.items() if page.select_one(css)]
        items = [len(page.select(css)) for css in cfg.selectors.ITEM_ENTITY_SELECTOR]
    except Exception as e:   # the page can't even be looked through
        return f"error; {type(error or e).__name__}; {size}"
    if not html.strip():
        reason = "empty"
    elif error and (sections or not isinstance(error, AmazonOrdersError)):   # (its own error is how it says "no section")
        reason = f"error; {type(error).__name__}"
    elif ENCRYPTED in marks:   # (or only one field was, on a page with something else wrong too: the counts help tell)
        reason = "encrypted"
    else:
        reason = "no_items" if sections else "no_details"
    return f"{reason}; {size}; has {', '.join(sections + marks) or 'none'}; items {', '.join(map(str, items))}"


def amazon_order(conn, number: str, html: str, final: bool = True) -> dict:
    """An Amazon order's details page: its items and totals. A page that can't be read leaves a note on the order of why.
    A sign-in or robot-check page raises (with its code) without using up one of the order's tries."""
    from amazonorders.orders import AmazonOrders   # heavy: loaded only when an Amazon page comes in
    number = (number or "").strip()
    if not AMAZON_ORDER.match(number):
        raise RetailError("That isn't an Amazon order number")
    blocked = _amazon_blocked(html)
    if blocked:
        raise blocked
    oid = save_order(conn, "amazon", number)
    cfg = _amazon_config()
    try:
        order = AmazonOrders.parse_order(html, cfg, order_number=number)
        items = [{"title": " ".join((i.title or "").split()) or "Item", "quantity": i.quantity or 1,
                  "amount": (i.price or 0) * (i.quantity or 1)} for i in order.items]
    except Exception as e:   # whatever the library makes of a page it doesn't know (a KeyError, say): the note says which
        note_unread(conn, oid, _unread_note(cfg, html, e))
        return tried(conn, oid, final)
    if not items:
        note_unread(conn, oid, _unread_note(cfg, html))
        return tried(conn, oid, final)
    pay = _payment(order.payment_method, order.payment_method_last_4)
    save_order(conn, "amazon", number, channel="online", placed=read_day(order.order_placed_date),
               total=order.grand_total, subtotal=order.subtotal, tax=order.estimated_tax,
               shipping=order.shipping_total, payment=pay, details=1)
    save_items(conn, oid, items)
    note_unread(conn, oid, None)
    return {"read": True, "items": len(items)}
