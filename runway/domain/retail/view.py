"""What the app shows of orders: the order under a transaction, an order's page, and the import's status in Settings."""
from __future__ import annotations

import json
import urllib.parse
from typing import Any

from sqlalchemy import case, func, select

from ...storage import db
from ...storage import settings_keys as sk
from ...storage.models import Account, Mailbox, ReceiptLookup, RetailCharge, RetailItem, RetailOrder, Transaction
from .match import unmatched_count
from .store import NAMES, RECEIPT, RETAILERS, RetailError, unread


def _item_count():
    """How many items an order has, for a query on retail_orders: (SELECT COUNT(*) FROM retail_items ...)."""
    return (select(func.count()).select_from(RetailItem).where(RetailItem.order_id == RetailOrder.id)
            .scalar_subquery())


def for_transactions(conn, tx_ids: list[str]) -> dict[str, dict]:
    """{tx_id: {order_id, retailer, order_number, items}} for transactions that are store charges (or refunds), or that
    have their emailed receipt (retailer RECEIPT)."""
    if not tx_ids:
        return {}
    c, o = RetailCharge, RetailOrder
    out = {}
    for chunk in db.chunks(tx_ids):
        for r in conn.execute(
                select(c.tx_id, c.id.label("charge_id"), o.id, o.retailer, o.order_number, o.channel,
                       _item_count().label("items"))
                .join(o, o.id == c.order_id).where(c.tx_id.in_(chunk))):
            out[r["tx_id"]] = {"order_id": r["id"], "charge_id": r["charge_id"], "retailer": r["retailer"],
                               "order_number": r["order_number"], "channel": r["channel"], "items": r["items"]}
    return out


def order_detail(conn, oid: str) -> dict:
    ro, i, rc, t = RetailOrder, RetailItem, RetailCharge, Transaction
    o = conn.execute(select(ro.id, ro.retailer, ro.order_number, ro.channel, ro.placed, ro.total, ro.subtotal, ro.tax,
                            ro.shipping, ro.payment, ro.details, ro.read_note).where(ro.id == oid)).fetchone()
    if not o:
        raise RetailError("Order not found")
    out = dict(o)
    out["items"] = db.rows(conn.execute(
        select(i.id, i.title, i.quantity, i.amount, i.department, i.category, i.category_source, i.confidence)
        .where(i.order_id == oid).order_by(i.position, i.id)))
    charges = db.rows(conn.execute(
        select(rc.id, rc.date, rc.amount, rc.payment, rc.tx_id, rc.match_source, rc.applied, t.posted, t.payee, t.description,
               db.account_label_expr().label("account_name"))
        .outerjoin(t, t.id == rc.tx_id).outerjoin(Account, Account.id == t.account_id)
        .where(rc.order_id == oid).order_by(rc.date, rc.id)))
    for c in charges:
        applied = json.loads(c.pop("applied") or "null")
        c["applied"] = ("split" if applied and applied.get("parts") else "category" if applied else None)
    out["charges"] = charges
    if o["retailer"] == RECEIPT:
        out.update(_receipt(conn, o["order_number"], charges))
        return out
    out["url"] = (f"https://www.amazon.com/gp/your-account/order-details?orderID={o['order_number']}" if o["retailer"] == "amazon"
                  else "https://www.costco.com/myaccount/" if o["retailer"] == "costco"
                  else "https://www.target.com/orders")
    return out


def _receipt(conn, message_id: str, charges: list[dict]) -> dict:
    """An emailed receipt's name and link: its transaction's payee in place of a store's, and the message in Gmail, in
    the mailbox it was found in (no link once that mailbox is disconnected)."""
    lr, t = ReceiptLookup, Transaction
    found = conn.execute(select(t.payee, t.description, Mailbox.address).select_from(lr)
                         .outerjoin(t, t.id == lr.tx_id).outerjoin(Mailbox, Mailbox.id == lr.mailbox_id)
                         .where(lr.message_id == message_id).order_by((lr.outcome == "found").desc(), lr.tx_id)).fetchone()
    paid = next((c for c in charges if c["tx_id"]), None)
    payee = ((paid and (paid["payee"] or paid["description"])) or (found and (found["payee"] or found["description"]))
             or None)
    url = (f"https://mail.google.com/mail/?authuser={urllib.parse.quote(found['address'], safe='')}"
           f"#all/{urllib.parse.quote(message_id, safe='')}" if found and found["address"] else None)
    return {"payee": payee, "url": url}


def status(conn) -> dict:
    out: dict[str, Any] = {"ai": (db.get_setting(conn, sk.RETAIL_AI, "1") or "1") == "1", "stores": {}}
    c, o = RetailCharge, RetailOrder
    for r in RETAILERS:
        counts = conn.execute(
            select(func.count().label("orders"), func.sum(case((o.details == 1, 1), else_=0)).label("read"))
            .where(o.retailer == r)).fetchone()
        matched = conn.execute(select(func.count()).select_from(c).join(o, o.id == c.order_id)
                               .where(o.retailer == r, c.tx_id.is_not(None))).scalar()
        out["stores"][r] = {"name": NAMES[r], "last": db.get_setting(conn, sk.retail_last(r)),
                            "via": db.get_setting(conn, sk.retail_last_via(r)),   # "app": Runway for iPhone did it
                            "orders": counts["orders"] or 0, "read": counts["read"] or 0, "matched": matched,
                            "unmatched": unmatched_count(conn, r), "unread": unread(conn, r)}
    def charge_count(*where):
        return select(func.count()).select_from(c).where(c.order_id == o.id, c.amount < 0, *where).scalar_subquery()
    out["recent"] = db.rows(conn.execute(
        select(o.id, o.retailer, o.order_number, o.channel, o.placed, o.total, o.details, _item_count().label("items"),
               charge_count().label("charges"), charge_count(c.tx_id.is_not(None)).label("matched"))
        .where(o.retailer.in_(RETAILERS)).order_by(func.coalesce(o.placed, "9999").desc(), o.id).limit(60)))
    return out
