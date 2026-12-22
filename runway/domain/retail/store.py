"""What every part of the order import shares: the stores, the error a store's page or Runway's reading of it gives,
and keeping orders, their items and their charges in the database as the parsers read them."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from itertools import count

from sqlalchemy import and_, delete, func, insert, or_, select, update

from ...storage import db
from ...storage import settings_keys as sk
from ...storage.models import RetailCharge, RetailItem, RetailOrder

RETAILERS = ("amazon", "target", "costco")
NAMES = {"amazon": "Amazon", "target": "Target", "costco": "Costco"}
# An emailed receipt for an online purchase (domain/receipts.py): kept as an order with this retailer, but not a store
# (no import, no row in Settings, never matched to a transaction by `match`: it comes already paired with its one).
RECEIPT = "receipt"
# The AI log's purpose for every model request about one: one fixed line each, no reply and no error text, since the
# log is open to assistants and a receipt's items, merchant and amounts come from an email.
RECEIPT_PURPOSE = "receipts"
FIRST_IMPORT_DAYS = 180      # how far back the first import reads
OVERLAP_DAYS = 30            # later imports start this long before the last one (orders ship, charges post)
MAX_ATTEMPTS = 3             # stop asking for an order's details page after this many that couldn't be read
REDATED_DAYS = 7             # a charge listed again under another date is at most this many days from the first
# Why an Amazon order's page couldn't be read, the first word of its note (retail_orders.read_note): the app sent no page,
# the page has no order details, it has them but no items, Amazon sent its fields encrypted, or reading it failed.
UNREAD_REASONS = ("empty", "no_details", "no_items", "encrypted", "error")
NOTE_MAX = 500               # the longest a note may be


class RetailError(ValueError):
    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.code = code   # "signin" or "robot": the store stopped answering, so the app stops this import


def order_key(retailer: str, number: str) -> str:
    return f"{retailer}:{number}"


def item_key(title: str | None) -> str:
    return " ".join((title or "").lower().split())[:160]


# ------------------------------------------------------------------------------------------------ storing orders

def save_order(conn, retailer: str, number: str, **fields) -> str:
    oid = order_key(retailer, number)
    fields = {k: v for k, v in fields.items() if v is not None}
    if conn.execute(select(RetailOrder.id).where(RetailOrder.id == oid)).fetchone():
        if fields:
            conn.execute(update(RetailOrder).where(RetailOrder.id == oid)
                         .values(**fields, updated=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")))
    else:
        conn.execute(insert(RetailOrder).values(id=oid, retailer=retailer, order_number=number, **fields))
    return oid


def save_items(conn, oid: str, items: list[dict]) -> None:
    """Replace an order's items, keeping the category of any item you had already set by hand."""
    i = RetailItem
    kept = {item_key(r["title"]): (r["category"], r["category_source"], r["confidence"])
            for r in conn.execute(select(i.title, i.category, i.category_source, i.confidence)
                                  .where(i.order_id == oid, i.category_source.is_not(None)))}
    conn.execute(delete(RetailItem).where(RetailItem.order_id == oid))
    for n, it in enumerate(items):
        cat, src, conf = kept.get(item_key(it["title"]), (None, None, None))
        conn.execute(insert(RetailItem).values(order_id=oid, position=n, title=it["title"], quantity=it.get("quantity") or 1,
                                               amount=round(it["amount"], 2), department=it.get("department"),
                                               category=cat, category_source=src, confidence=conf))


def save_charge(conn, cid: str, oid: str, day: str, amount: float, payment: str | None) -> None:
    db.upsert(conn, RetailCharge, {"id": cid, "order_id": oid, "date": day, "amount": round(amount, 2), "payment": payment},
              key=["id"], update=["date", "amount", "payment"])


def _free():
    """A charge that holds nothing but what the store listed: it has no transaction, gave none a split or category, and
    was never told which transaction it isn't. Only such a charge may be removed."""
    c = RetailCharge
    return and_(c.tx_id.is_(None), c.applied.is_(None), or_(c.not_tx.is_(None), c.not_tx.in_(("", "[]"))))


def _charges(conn, orders: list[str]) -> dict[tuple[str, int], list[dict]]:
    """{(order id, cents): the charges of that amount kept for the order, by date}, with whether each is `free`."""
    c = RetailCharge
    out: dict[tuple[str, int], list[dict]] = {}
    for part in db.chunks(orders):
        for r in db.rows(conn.execute(select(c.id, c.order_id, c.date, c.amount, c.payment, _free().label("free"))
                                      .where(c.order_id.in_(part)).order_by(c.date, c.id))):
            out.setdefault((r["order_id"], round(r["amount"] * 100)), []).append(r)
    return out


def save_listed_charge(conn, retailer: str, number: str, day: str, cents: int, n: int, payment: str | None) -> None:
    """The nth charge of this amount an import finds listed for an order on this day: the nth one kept with that date,
    or a new one. (The date in a charge's id is the one it was first listed under, which `join_redated` may have changed
    since, so it's never what a charge is found by.)"""
    oid = order_key(retailer, number)
    kept = _charges(conn, [oid])
    that_day = [ch["id"] for ch in kept.get((oid, cents), []) if ch["date"] == day]
    if n <= len(that_day):
        cid = that_day[n - 1]
    else:
        taken = {ch["id"] for charges in kept.values() for ch in charges}
        cid = next(i for i in (f"{retailer}|{number}|{day}|{cents}|{m}" for m in count(n)) if i not in taken)
    save_charge(conn, cid, oid, day, cents / 100, payment)


def join_redated(conn, listed: dict[tuple[str, int], dict[str, int]], read_to: str | None) -> None:
    """A store lists a charge under one date and a few days later under another (the day it completed): that's one
    charge. `listed` is what the import has found so far, {(order id, cents): {date: how many}}, and `read_to` the date
    it has read back to, newest first (None: all of the store's history).

    A charge kept under a date the import has read past without finding it there is the one it found for that order and
    amount at most REDATED_DAYS away: it takes the new date and keeps its id, its transaction and what you said about
    it, and the one just saved under the new date goes. Until the import has read past both dates they stay two, since
    the store may list both. Only a charge that's `_free` is ever removed: two paired with transactions stay two."""
    c = RetailCharge

    def apart(a: dict, b: dict) -> int:
        return abs((date.fromisoformat(a["date"]) - date.fromisoformat(b["date"])).days)

    def near(a: dict, b: dict) -> bool:
        return a["date"] != b["date"] and apart(a, b) <= REDATED_DAYS

    def remove(ch: dict) -> bool:   # False when it isn't free any more (a sync paired it just now, say)
        return conn.execute(delete(c).where(c.id == ch["id"], _free())).rowcount > 0

    for key, charges in _charges(conn, sorted({oid for oid, _ in listed})).items():
        left = dict(listed.get(key, {}))
        found: list[dict] = []   # those the store lists: as many for a date as it has there
        gone: list[dict] = []    # the rest
        for ch in sorted(charges, key=lambda ch: bool(ch["free"])):   # the paired ones first
            if read_to is None or read_to < ch["date"]:
                left[ch["date"]] = left.get(ch["date"], 0) - 1
                (found if left[ch["date"]] >= 0 else gone).append(ch)
        new = [ch for ch in found if ch["free"]]
        for old in gone:
            to = min((ch for ch in new if near(old, ch)), key=lambda ch: apart(old, ch), default=None)
            if to:
                new.remove(to)
                if remove(to):
                    conn.execute(update(c).where(c.id == old["id"]).values(date=to["date"], payment=to["payment"]))
            elif old["free"] and any(near(old, ch) for ch in found):
                remove(old)   # the one with the new date is paired already: that's the one to keep


def need_details(conn, retailer: str, numbers) -> list[str]:
    """Which of these orders still need their details read."""
    out = []
    for n in dict.fromkeys(numbers):
        r = conn.execute(select(RetailOrder.details, RetailOrder.attempts)
                         .where(RetailOrder.id == order_key(retailer, n))).fetchone()
        if r and not r["details"] and (r["attempts"] or 0) < MAX_ATTEMPTS:
            out.append(n)
    return out


def since(conn, retailer: str) -> str:
    """The earliest date the app should read back to this time."""
    last = db.get_setting(conn, sk.retail_last(retailer))
    if last:
        start = datetime.fromisoformat(last).date() - timedelta(days=OVERLAP_DAYS)
    else:
        start = date.today() - timedelta(days=FIRST_IMPORT_DAYS)
    # Back far enough for orders whose items are still to be read (an import that couldn't read them, say), so
    # they're listed again and their details asked for. An Amazon order only learns when it was placed from its
    # details, so until then its first charge stands in.
    o = RetailOrder
    first_charge = select(func.min(RetailCharge.date)).where(RetailCharge.order_id == o.id).scalar_subquery()
    r = conn.execute(select(func.min(func.coalesce(o.placed, first_charge)).label("placed"))
                     .where(o.retailer == retailer, func.coalesce(o.details, 0) == 0,
                            func.coalesce(o.attempts, 0) < MAX_ATTEMPTS)).fetchone()
    if r and r["placed"] and r["placed"] < start.isoformat():
        return r["placed"]
    return start.isoformat()


def tried(conn, oid: str, final: bool) -> dict:
    """An order's details couldn't be read. Only the app's last try at it in an import counts towards giving
    up on it, so one import (reading an order more than one way) uses at most one of its tries."""
    if final:
        conn.execute(update(RetailOrder).where(RetailOrder.id == oid)
                     .values(attempts=func.coalesce(RetailOrder.attempts, 0) + 1))
    return {"read": False}


def note_unread(conn, oid: str, note: str | None) -> None:
    """Keep why an order's details couldn't be read this time, in place of what the read before it left, or (None) nothing
    now that they have been. An order whose items are read already takes no note: there's nothing left to explain."""
    o = RetailOrder
    q = update(o).where(o.id == oid)
    if note is not None:
        q, note = q.where(func.coalesce(o.details, 0) == 0), note[:NOTE_MAX]
    conn.execute(q.values(read_note=note))


def unread(conn, retailer: str) -> dict:
    """How many of a store's orders have no items yet and, of those with a note, how many for each reason."""
    o = RetailOrder
    count, reasons = 0, dict.fromkeys(UNREAD_REASONS, 0)
    for r in conn.execute(select(o.read_note, func.count().label("orders"))
                          .where(o.retailer == retailer, func.coalesce(o.details, 0) == 0).group_by(o.read_note)):
        count += r["orders"]
        reason = (r["read_note"] or "").partition(";")[0]
        if reason in reasons:
            reasons[reason] += r["orders"]
    return {"count": count, "reasons": {k: n for k, n in reasons.items() if n}}


def orders_of(conn, tx_ids: list[str], refunds: bool = True) -> dict[str, list[str]]:
    """{tx id: the orders its charges pay for (or, with `refunds`, its refunds came from)}. A charge pairs with one
    transaction and a transaction with one charge (`match` and `link` see to both), so this is one order each; an
    order paid in several charges shows up under each of their transactions."""
    c = RetailCharge
    out: dict[str, list[str]] = {}
    for part in db.chunks(tx_ids):
        q = select(c.tx_id, c.order_id).where(c.tx_id.in_(part))
        if not refunds:
            q = q.where(c.amount <= 0)
        for r in conn.execute(q.order_by(c.id)):
            out.setdefault(r["tx_id"], []).append(r["order_id"])
    return out
