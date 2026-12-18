"""Transactions: the list's date, amount and kind filters, its search by amount and category, what it adds up to, and
editing, adding and deleting a transaction (with what Undo needs, and a sync that keeps what you changed)."""
import unittest
from datetime import date
from unittest import mock

from sqlalchemy import insert, select, update

from runway.providers import plaidbank, simplefin
from runway.domain import categorize, splits
from runway.storage.models import Account, PlaidAccount, RetailCharge, RetailOrder, Transaction, TxSplit
from runway.server.api import transactions as tx
from runway.server.common import ApiError
from runway.storage import db
from tests.shared import TODAY, LedgerCase, ts


def q(**kw):
    return {k: [str(v)] for k, v in kw.items()}


class Ledger(LedgerCase):
    def setUp(self):
        super().setUp()
        self.acct("chk", "checking", 1000.0)
        self.acct("card", "credit", -200.0)
        self.acct("brk", "investment", 5000.0)
        for tid, acct, posted, amount, payee, cat in [
            ("chk|1", "chk", "2026-09-01", 2500.0, "Acme Payroll", "Paycheck"),
            ("chk|2", "chk", "2026-09-05", -59.28, "Green Grocer", "Groceries"),
            ("chk|3", "chk", "2026-09-10", -500.0, "Transfer to Savings", "Transfer"),
            ("card|4", "card", "2026-09-12", -12.5, "Corner Coffee", "Coffee & Snacks"),
            ("card|5", "card", "2026-09-20", -80.0, "Market", None),
            ("card|6", "card", "2026-08-30", -40.0, "Old Thing", "Ignore"),
        ]:
            self.conn.execute(insert(Transaction).values(id=tid, account_id=acct, posted=posted, amount=amount, payee=payee,
                                                         description=payee.upper(), category=cat, pending=0))
        splits.set_splits(self.conn, "card|5", [{"amount": -50, "category": "Groceries"}, {"amount": -30, "category": "Credit Card Payment"}])

    def ids(self, **kw):
        return sorted(t["id"] for t in tx.api_transactions(self.conn, q(limit=1000, **kw), {})["items"])

    def row(self, tid):
        return self.conn.execute(select(Transaction).where(Transaction.id == tid)).fetchone()


class FilterTests(Ledger):
    def test_dates_both_ends_included(self):
        self.assertEqual(self.ids(**{"from": "2026-09-05", "to": "2026-09-12"}), ["card|4", "chk|2", "chk|3"])
        self.assertEqual(self.ids(**{"from": "2026-09-20"}), ["card|5"])
        self.assertEqual(self.ids(to="2026-09-01"), ["card|6", "chk|1"])
        with self.assertRaises(ApiError):
            self.ids(**{"from": "2026-13-01"})

    def test_amounts_either_way(self):
        self.assertEqual(self.ids(min=50, max=100), ["card|5", "chk|2"])
        self.assertEqual(self.ids(min="59.28", max="59.28"), ["chk|2"])
        self.assertEqual(self.ids(max=-15), ["card|4"])
        with self.assertRaises(ApiError):
            self.ids(min="lots")
        with self.assertRaises(ApiError):
            self.ids(max="nan")

    def test_kind(self):
        self.assertEqual(self.ids(kind="in"), ["chk|1"])
        self.assertEqual(self.ids(kind="out"), ["card|4", "card|5", "chk|2"])
        self.assertEqual(self.ids(kind="transfer"), ["card|5", "chk|3"])
        with self.assertRaises(ApiError):
            self.ids(kind="sideways")

    def test_search_by_amount_category_and_note(self):
        self.assertEqual(self.ids(q="59.28"), ["chk|2"])
        self.assertEqual(self.ids(q="$59.28"), ["chk|2"])
        self.assertEqual(self.ids(q="−2,500"), ["chk|1"])
        self.assertEqual(self.ids(q="coffee"), ["card|4"])
        self.assertEqual(self.ids(q="groc"), ["card|5", "chk|2"])
        self.assertEqual(self.ids(q="paycheck"), ["chk|1"])
        self.conn.execute(update(Transaction).where(Transaction.id == "chk|3").values(notes="For the trip"))
        self.assertEqual(self.ids(q="trip"), ["chk|3"])

    def test_sum_counts_as_the_day_totals_do(self):
        r = tx.api_transactions(self.conn, {}, {})
        self.assertEqual(r["total"], 6)
        self.assertEqual(r["sum"], round(2500 - 59.28 - 12.5 - 50, 2))
        self.assertEqual(tx.api_transactions(self.conn, q(category="Groceries"), {})["sum"], round(-59.28 - 50, 2))
        self.assertEqual(tx.api_transactions(self.conn, q(kind="transfer"), {})["sum"], -530.0)
        self.assertEqual(tx.api_transactions(self.conn, q(q="zzz"), {})["sum"], 0)

    def test_source(self):
        self.conn.execute(insert(Transaction).values(id="chk|pl:x", account_id="chk", posted="2026-09-02", amount=-1.0, pending=0))
        got = {t["id"]: t["source"] for t in tx.api_transactions(self.conn, {}, {})["items"]}
        self.assertEqual((got["chk|1"], got["chk|pl:x"]), ("simplefin", "plaid"))

    def test_bulk_by_filter(self):
        r = tx.api_tx_bulk(self.conn, {}, {"filter": {"account": "card", "ignored": "0"}, "reviewed": True})
        self.assertEqual(r["updated"], 2)
        self.assertEqual(sorted(w["id"] for w in r["was"]), ["card|4", "card|5"])
        with self.assertRaises(ApiError):
            tx.api_tx_bulk(self.conn, {}, {"filter": {"q": "nothing matches this"}, "reviewed": True})


class EditTests(Ledger):
    def test_name_note_and_undo(self):
        r = tx.api_tx_update(self.conn, {}, {"payee": "  Green   Grocer Co ", "notes": " weekly shop "}, "chk|2")
        t = self.row("chk|2")
        self.assertEqual((t["payee"], t["notes"]), ("Green Grocer Co", "weekly shop"))
        self.assertEqual((r["tx"]["payee"], r["tx"]["notes"]), ("Green Grocer Co", "weekly shop"))
        self.assertNotIn("channel", r["tx"])   # kept for Runway's own use: in no reply
        tx.api_tx_update(self.conn, {}, {"restore": r["was"]}, "chk|2")
        t = self.row("chk|2")
        self.assertEqual((t["payee"], t["notes"], t["category"]), ("Green Grocer", None, "Groceries"))

    def test_a_synced_ones_date_and_amount_keep_the_banks_beside_them(self):
        r = tx.api_tx_update(self.conn, {}, {"amount": "-61.00", "posted": "2026-09-06"}, "chk|2")
        t = self.row("chk|2")
        self.assertEqual((t["amount"], t["posted"], t["bank_amount"], t["bank_posted"]), (-61.0, "2026-09-06", -59.28, "2026-09-05"))
        tx.api_tx_update(self.conn, {}, {"amount": -62}, "chk|2")
        self.assertEqual(self.row("chk|2")["bank_amount"], -59.28)
        tx.api_tx_update(self.conn, {}, {"amount": -59.28}, "chk|2")
        self.assertIsNone(self.row("chk|2")["bank_amount"])
        tx.api_tx_update(self.conn, {}, {"restore": r["was"]}, "chk|2")
        t = self.row("chk|2")
        self.assertEqual((t["amount"], t["posted"], t["bank_amount"], t["bank_posted"]), (-59.28, "2026-09-05", None, None))

    def test_checks(self):
        for body in ({"amount": "lots"}, {"amount": True}, {"amount": float("inf")}, {"amount": 1e12}, {"posted": "2026-02-30"},
                     {"notes": 5}, {}, {"category": "Groceries"}):
            with self.subTest(body=body), self.assertRaises(ApiError):
                tx.api_tx_update(self.conn, {}, body, "chk|2")
        with self.assertRaises(ApiError) as e:
            tx.api_tx_update(self.conn, {}, {"payee": "x"}, "nope")
        self.assertEqual(e.exception.status, 404)
        self.conn.execute(update(Transaction).where(Transaction.id == "chk|2").values(pending=1))
        with self.assertRaises(ApiError):
            tx.api_tx_update(self.conn, {}, {"amount": -1}, "chk|2")
        tx.api_tx_update(self.conn, {}, {"notes": "fine"}, "chk|2")

    def test_a_split_ones_parts_follow_its_amount_and_come_back_with_undo(self):
        r = tx.api_tx_update(self.conn, {}, {"amount": -100}, "card|5")
        self.assertEqual(sorted(p["amount"] for p in splits.get(self.conn, "card|5")), [-62.5, -37.5])
        self.assertEqual(self.row("card|5")["needs_review"], 0)
        tx.api_tx_update(self.conn, {}, {"restore": r["was"]}, "card|5")
        self.assertEqual(sorted(p["amount"] for p in splits.get(self.conn, "card|5")), [-50.0, -30.0])

    def test_taking_the_category_away(self):
        r = tx.api_tx_update(self.conn, {}, {"category": None}, "card|5")
        t = self.row("card|5")
        self.assertEqual((t["category"], t["is_split"], t["needs_review"]), (None, 0, 1))
        tx.api_tx_update(self.conn, {}, {"restore": r["was"]}, "card|5")
        self.assertEqual(self.row("card|5")["is_split"], 1)

    def test_simplefin_sync_keeps_your_date_and_amount(self):
        payload = lambda amount: {"errors": [], "accounts": [{
            "org": {"name": "Bank"}, "id": "A1", "name": "Checking", "currency": "USD", "balance": "10", "balance-date": ts(TODAY),
            "transactions": [{"id": "t1", "posted": ts(date(2026, 9, 20)), "amount": amount, "description": "SQ *CAFE"}]}]}
        simplefin.store_payload(self.conn, payload("-10.00"), date(2026, 9, 1))
        tx.api_tx_update(self.conn, {}, {"amount": -12.0, "posted": "2026-09-21", "notes": "tip"}, "A1|t1")
        simplefin.store_payload(self.conn, payload("-10.50"), date(2026, 9, 1))
        t = self.row("A1|t1")
        self.assertEqual((t["amount"], t["posted"], t["notes"]), (-12.0, "2026-09-21", "tip"))
        self.assertEqual((t["bank_amount"], t["bank_posted"]), (-10.5, "2026-09-20"))

    def test_plaid_sync_keeps_your_date_and_amount(self):
        self.conn.execute(update(Account).where(Account.id == "chk").values(provider="plaid", plaid_account_id="pa"))
        self.conn.execute(insert(PlaidAccount).values(plaid_account_id="pa", item_id="it"))
        item = {"item_id": "it", "cursor": "c"}
        t1 = {"transaction_id": "x1", "account_id": "pa", "date": "2026-09-20", "amount": 10.0, "name": "CAFE"}
        plaidbank.sync_transactions(self.conn, item, TODAY, ([t1], [], [], "c1"))
        tx.api_tx_update(self.conn, {}, {"amount": -12.0}, "chk|pl:x1")
        plaidbank.sync_transactions(self.conn, item, TODAY, ([], [{**t1, "amount": 11.0, "date": "2026-09-21"}], [], "c2"))
        t = self.row("chk|pl:x1")
        self.assertEqual((t["amount"], t["bank_amount"], t["posted"]), (-12.0, -11.0, "2026-09-21"))

    def test_a_note_follows_a_pending_one_when_it_posts(self):
        self.conn.execute(update(Account).where(Account.id == "chk").values(provider="plaid", plaid_account_id="pa"))
        self.conn.execute(insert(PlaidAccount).values(plaid_account_id="pa", item_id="it"))
        item = {"item_id": "it", "cursor": "c"}
        p = {"transaction_id": "p1", "account_id": "pa", "date": "2026-09-20", "amount": 10.0, "name": "CAFE", "pending": True}
        plaidbank.sync_transactions(self.conn, item, TODAY, ([p], [], [], "c1"))
        tx.api_tx_update(self.conn, {}, {"notes": "with Sam"}, "chk|pl:p1")
        posted = {**p, "transaction_id": "t1", "pending": False, "pending_transaction_id": "p1"}
        plaidbank.sync_transactions(self.conn, item, TODAY, ([posted], [], [], "c2"))
        self.assertEqual(self.row("chk|pl:t1")["notes"], "with Sam")


class AddTests(Ledger):
    def test_add_list_and_delete(self):
        r = tx.api_tx_create(self.conn, {}, {"account": "chk", "posted": "2026-09-15", "payee": "Farmers Market", "amount": "-23.40",
                                             "category": "Groceries", "notes": "cash"})
        t = self.row(r["id"])
        self.assertTrue(r["id"].startswith("chk|manual:"))
        self.assertEqual((t["amount"], t["category"], t["category_source"], t["needs_review"], t["notes"], t["pending"]),
                         (-23.4, "Groceries", "manual", 0, "cash", 0))
        listed = {x["id"]: x for x in tx.api_transactions(self.conn, q(account="chk"), {})["items"]}
        self.assertEqual(listed[r["id"]]["source"], "manual")
        tx.api_tx_update(self.conn, {}, {"amount": -25, "posted": "2026-09-16"}, r["id"])
        t = self.row(r["id"])
        self.assertEqual((t["amount"], t["bank_amount"], t["bank_posted"]), (-25.0, None, None))
        with self.assertRaises(ApiError):
            tx.api_tx_update(self.conn, {}, {"payee": " "}, r["id"])
        tx.api_tx_delete(self.conn, {}, {}, r["id"])
        self.assertIsNone(self.row(r["id"]))

    def test_without_a_category_it_waits_in_review(self):
        r = tx.api_tx_create(self.conn, {}, {"account": "card", "posted": "2026-09-15", "payee": "Cash", "amount": 5})
        self.assertEqual((self.row(r["id"])["category"], self.row(r["id"])["needs_review"]), (None, 1))

    def test_checks(self):
        good = {"account": "chk", "posted": "2026-09-15", "payee": "X", "amount": -1}
        for bad in ({"account": "nope"}, {"account": "brk"}, {"posted": "soon"}, {"amount": ""}, {"amount": "x"}, {"payee": ""},
                    {"category": "Not a category"}):
            with self.subTest(bad=bad), self.assertRaises(ApiError):
                tx.api_tx_create(self.conn, {}, {**good, **bad})

    def test_synced_transactions_can_be_deleted_whether_reviewed_or_not(self):
        for needs_review, tid in ((0, "chk|2"), (1, "card|4")):
            with self.subTest(needs_review=needs_review):
                self.conn.execute(update(Transaction).where(Transaction.id == tid).values(needs_review=needs_review))
                tx.api_tx_delete(self.conn, {}, {}, tid)
                self.assertIsNone(self.row(tid))
                self.assertNotIn(tid, self.ids())

    def test_deleting_missing_transaction_fails(self):
        with self.assertRaises(ApiError):
            tx.api_tx_delete(self.conn, {}, {}, "chk|manual:nope")

    def test_deleting_one_lets_go_of_its_parts_and_order(self):
        r = tx.api_tx_create(self.conn, {}, {"account": "chk", "posted": "2026-09-15", "payee": "Shop", "amount": -10})
        splits.set_splits(self.conn, r["id"], [{"amount": -6, "category": "Groceries"}, {"amount": -4, "category": "Shopping"}])
        self.conn.execute(insert(RetailOrder).values(id="o1", retailer="amazon", order_number="1"))
        self.conn.execute(insert(RetailCharge).values(id="c1", order_id="o1", date="2026-09-15", amount=-10, tx_id=r["id"]))
        tx.api_tx_delete(self.conn, {}, {}, r["id"])
        self.assertIsNone(self.conn.execute(select(TxSplit.id).where(TxSplit.tx_id == r["id"])).fetchone())
        self.assertIsNone(self.conn.execute(select(RetailCharge.tx_id).where(RetailCharge.id == "c1")).scalar())


class BulkDeleteTests(Ledger):
    """Many at once (api_tx_bulk_delete): the same clean-up as deleting one, all or nothing."""

    def bulk(self, **body):
        return tx.api_tx_bulk_delete(self.conn, {}, body)

    def test_deletes_exactly_the_ids_given(self):
        r = self.bulk(ids=["chk|1", "card|4", "chk|1"])
        self.assertEqual(r, {"ok": True, "deleted": 2})
        self.assertEqual(self.ids(), ["card|5", "card|6", "chk|2", "chk|3"])

    def test_unknown_ids_are_skipped(self):
        self.assertEqual(self.bulk(ids=["chk|1", "chk|nope"])["deleted"], 1)
        self.assertEqual(self.bulk(ids=["chk|nope"])["deleted"], 0)
        self.assertEqual(len(self.ids()), 5)

    def test_deletes_every_one_a_filter_matches(self):
        r = self.bulk(filter={"account": "card"})
        self.assertEqual(r["deleted"], 3)
        self.assertEqual(self.ids(), ["chk|1", "chk|2", "chk|3"])

    def test_lets_go_of_parts_and_order_charges_like_deleting_one(self):
        self.conn.execute(insert(RetailOrder).values(id="o1", retailer="amazon", order_number="1"))
        self.conn.execute(insert(RetailCharge).values(id="c1", order_id="o1", date="2026-09-20", amount=-80, tx_id="card|5"))
        self.conn.execute(insert(RetailCharge).values(id="c2", order_id="o1", date="2026-09-05", amount=-59.28, tx_id="chk|2"))
        self.bulk(ids=["card|5", "chk|2"])
        self.assertIsNone(self.conn.execute(select(TxSplit.id).where(TxSplit.tx_id == "card|5")).fetchone())
        for charge in ("c1", "c2"):
            row = self.conn.execute(select(RetailCharge.tx_id, RetailCharge.applied, RetailCharge.match_source)
                                    .where(RetailCharge.id == charge)).fetchone()
            self.assertEqual(tuple(row), (None, None, None))
        self.assertEqual(len(self.ids()), 4)

    def test_one_linked_to_a_recurring_item_goes_cleanly(self):
        self.conn.execute(update(Transaction).where(Transaction.id.in_(["chk|1", "chk|2"])).values(recurring_id=7, recurring_linked_by="manual"))
        self.assertEqual(self.bulk(ids=["chk|1", "chk|2"])["deleted"], 2)
        self.assertEqual(self.ids(), ["card|4", "card|5", "card|6", "chk|3"])

    def test_nothing_chosen_is_refused_and_nothing_deleted(self):
        for body in ({}, {"ids": []}, {"ids": "chk|1"}, {"ids": [1, 2]}, {"ids": [None]}, {"filter": {"account": "nope"}}):
            with self.subTest(body=body), self.assertRaisesRegex(ApiError, "Select some transactions first"):
                self.bulk(**body)
        self.assertEqual(len(self.ids()), 6)

    def test_more_than_the_most_is_refused_and_nothing_deleted(self):
        with mock.patch.object(categorize, "MAX_BULK", 3):
            self.assertEqual(self.bulk(ids=["chk|1", "chk|2", "chk|3"])["deleted"], 3)
            with self.assertRaisesRegex(ApiError, "Delete at most 3 transactions at once"):
                self.bulk(ids=["card|4", "card|5", "card|6", "chk|nope"])
        with mock.patch.object(categorize, "MAX_BULK", 2), self.assertRaisesRegex(ApiError, "Delete at most 2 transactions at once"):
            self.bulk(filter={"account": "card"})
        self.assertEqual(self.ids(), ["card|4", "card|5", "card|6"])

    def test_a_failure_part_way_deletes_nothing(self):
        real, calls = tx.delete, []

        def flaky(*a, **kw):
            calls.append(1)
            if len(calls) == 4:   # the second chunk's parts
                raise RuntimeError("disk full")
            return real(*a, **kw)
        with mock.patch.object(db, "CHUNK", 2), mock.patch.object(tx, "delete", flaky), self.assertRaises(RuntimeError):
            self.bulk(ids=["chk|1", "chk|2", "chk|3", "card|4", "card|5"])
        self.assertGreaterEqual(len(calls), 4)
        self.assertEqual(len(self.ids()), 6)
        self.assertEqual(len(self.conn.execute(select(TxSplit.id).where(TxSplit.tx_id == "card|5")).fetchall()), 2)


class ImportTests(Ledger):
    """Many at once, as from a statement (api_tx_import)."""

    def imp(self, rows, account="chk"):
        return tx.api_tx_import(self.conn, {}, {"account": account, "transactions": rows})

    def test_rows_are_checked_one_by_one_and_the_good_ones_added(self):
        r = self.imp([{"posted": "2026-09-14", "payee": "  Farmers   Market ", "amount": "-23.40", "category": "Groceries", "notes": "cash"},
                      {"posted": "soon", "payee": "X", "amount": -1},
                      {"posted": "2026-09-14", "payee": "", "amount": -1},
                      {"posted": "2026-09-14", "payee": "X", "amount": ""},
                      {"posted": "2026-09-14", "payee": "X", "amount": "lots"},
                      {"posted": "2026-09-14", "payee": "X", "amount": -1, "category": "Not a category"},
                      "not a row",
                      {"posted": "2026-09-15", "payee": "Refund", "amount": 7}])
        self.assertEqual((r["ok"], r["added"], r["skipped"]), (True, 2, 6))
        self.assertEqual([x["status"] for x in r["rows"]], ["added"] + ["error"] * 6 + ["added"])
        self.assertEqual([x["i"] for x in r["rows"]], list(range(8)))
        self.assertEqual(r["rows"][1]["error"], "Enter a date like 2026-09-30")
        self.assertIn("Unknown category", r["rows"][5]["error"])
        first, refund = self.row(r["rows"][0]["id"]), self.row(r["rows"][7]["id"])
        self.assertTrue(first["id"].startswith("chk|manual:"))
        self.assertEqual((first["payee"], first["amount"], first["category"], first["category_source"], first["needs_review"], first["notes"]),
                         ("Farmers Market", -23.4, "Groceries", "manual", 0, "cash"))
        self.assertEqual((refund["amount"], refund["category"], refund["needs_review"]), (7.0, None, 1))
        tx.api_tx_delete(self.conn, {}, {}, refund["id"])

    def test_duplicates_of_what_is_there_and_within_the_batch_are_skipped(self):
        r = self.imp([{"posted": "2026-09-05", "payee": "green  GROCER", "amount": "-59.28"},
                      {"posted": "2026-09-05", "payee": "Green Grocer", "amount": -59.27},
                      {"posted": "2026-09-06", "payee": "Green Grocer", "amount": -59.28},
                      {"posted": "2026-09-06", "payee": "Green  grocer", "amount": "-59.280"},
                      {"posted": "2026-09-05", "payee": "Green Grocer", "amount": -59.28, "category": "Groceries"}])
        self.assertEqual([(x["status"], x.get("of")) for x in r["rows"]],
                         [("duplicate", "chk|2"), ("added", None), ("added", None), ("duplicate", r["rows"][2]["id"]), ("duplicate", "chk|2")])
        self.assertEqual((r["added"], r["skipped"]), (2, 3))
        again = self.imp([{"posted": "2026-09-06", "payee": "Green Grocer", "amount": -59.28}])
        self.assertEqual((again["added"], again["rows"][0]["of"]), (0, r["rows"][2]["id"]))
        other = self.imp([{"posted": "2026-09-05", "payee": "Green Grocer", "amount": -59.28}], "card")
        self.assertEqual(other["added"], 1)

    def test_rules_categorize_what_has_no_category(self):
        from runway.domain import rules
        rules.save(self.conn, {"match": "corner bakery", "category": "Groceries"})
        r = self.imp([{"posted": "2026-09-14", "payee": "Corner Bakery", "amount": -8},
                      {"posted": "2026-09-14", "payee": "Corner Bakery #2", "amount": -9, "category": "Coffee & Snacks"}])
        a, b = (self.row(x["id"]) for x in r["rows"])
        self.assertEqual((a["category"], a["category_source"], a["needs_review"]), ("Groceries", "rule", 0))
        self.assertEqual((b["category"], b["category_source"]), ("Coffee & Snacks", "manual"))

    def test_refusals(self):
        row = {"posted": "2026-09-14", "payee": "X", "amount": -1}
        for account, rows in (("nope", [row]), ("brk", [row]), ("chk", []), ("chk", "rows"), ("chk", [row] * (tx.MAX_IMPORT + 1))):
            with self.subTest(account=account, rows=str(rows)[:20]), self.assertRaises(ApiError):
                self.imp(rows, account)
        self.assertEqual(self.imp([{**row, "amount": -i} for i in range(1, tx.MAX_IMPORT + 1)])["added"], tx.MAX_IMPORT)


if __name__ == "__main__":
    unittest.main()
