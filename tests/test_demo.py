import unittest
from datetime import date

from sqlalchemy import func, select

from runway.providers import gmail
from runway.storage import db, secretbox
from runway.storage import settings_keys as sk
from runway.domain import demo, forecast, networth, portfolio
from runway.domain import retail
from runway.storage.models import Account, Category, Mailbox, Recurring, RetailCharge, RetailItem, RetailOrder, Transaction
from tests.shared import DbCase


@unittest.skipIf(db.using_postgres(), "needs an empty database of its own")
class DemoTests(DbCase):
    def test_seeds_an_empty_database_once(self):
        n = demo.seed(self.c, today=date(2026, 9, 28))
        self.assertGreater(n, 100)
        self.assertEqual(self.c.execute(select(func.count()).select_from(Account)).fetchone()[0], 5)
        self.assertEqual(self.c.execute(select(func.count()).select_from(Recurring)).fetchone()[0], len(demo.BILLS))
        self.assertTrue(db.get_setting(self.c, "simplefin_access_url").endswith(".invalid/simplefin"))
        fc = forecast.build(self.c, date(2026, 9, 28), 30)
        self.assertEqual(fc["warnings"], ["Travel Mastercard: choose which account pays it in Accounts › Connections."])   # one Overview can put away
        card = next(c for c in fc["cards"] if c["id"] == "demo-card")
        self.assertEqual((card["statement_source"], card["last_close"], card["due_date"], card["statement_stale"]),
                         ("manual", "2026-09-28", "2026-10-23", False))
        self.assertGreater(card["statement_balance"], 0)
        self.assertEqual((card["paid_since_close"], card["remaining"]), (0.0, card["statement_balance"]))
        with self.assertRaises(SystemExit):
            demo.seed(self.c)

    def test_the_ai_buttons_data_is_opt_in(self):
        def waiting():
            return self.c.execute(select(func.count()).select_from(Transaction).where(Transaction.needs_review == 1)).scalar()
        demo.seed(self.c, today=date(2026, 9, 28))
        self.assertIsNone(db.get_setting(self.c, "ollama_url"))
        self.assertEqual(waiting(), 0)
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailItem)).scalar(), 0)
        demo.seed_ai_buttons(self.c, today=date(2026, 9, 28))
        self.assertEqual(db.get_setting(self.c, "ollama_url"), "http://ollama.example:11434")
        self.assertEqual(waiting(), 3)
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailItem).where(RetailItem.category.is_(None))).scalar(), 2)
        amazon = retail.status(self.c)["stores"]["amazon"]
        self.assertEqual((amazon["last"], amazon["via"]), ("2026-09-25T09:00:00", "app"))   # Runway for iPhone's import

    def test_the_receipt_is_opt_in(self):
        demo.seed(self.c, today=date(2026, 10, 9))
        self.assertIsNone(self.c.execute(select(Transaction.id).where(Transaction.id == "demo-card|demo-receipt")).scalar())
        demo.seed_receipt(self.c, today=date(2026, 10, 9))
        items = self.c.execute(select(RetailItem.category, RetailItem.quantity).where(RetailItem.order_id == "target:900-0000-0000001")).fetchall()
        self.assertGreater(len(items), 5)
        self.assertEqual(sum(1 for category, _ in items if category is None), 1)
        self.assertTrue(any(qty > 1 for _, qty in items))
        sources = self.c.execute(select(RetailItem.category_source).where(RetailItem.order_id == "target:900-0000-0000001", RetailItem.category.is_not(None))).fetchall()
        self.assertEqual({s for (s,) in sources}, {"manual"})
        tx = self.c.execute(select(Transaction.amount).where(Transaction.id == "demo-card|demo-receipt")).scalar()
        total, subtotal, tax = self.c.execute(select(RetailOrder.total, RetailOrder.subtotal, RetailOrder.tax)
                                              .where(RetailOrder.id == "target:900-0000-0000001")).fetchone()
        self.assertAlmostEqual(-tx, total, places=2)
        self.assertAlmostEqual(subtotal + tax, total, places=2)
        # A warehouse receipt with nothing to match it: a 24-digit number, two items in one category and one with none.
        costco = "costco:210000000000000000000017"
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailCharge)
                                        .where(RetailCharge.order_id == costco, RetailCharge.tx_id.is_(None))).scalar(), 1)
        categories = [c for (c,) in self.c.execute(select(RetailItem.category).where(RetailItem.order_id == costco)).fetchall()]
        self.assertEqual((categories.count("Groceries"), categories.count(None)), (2, 1))

    def test_the_subcategories_are_opt_in_and_hold_transactions_and_receipt_items(self):
        from runway.domain import categories
        demo.seed(self.c, today=date(2026, 10, 9))
        demo.seed_receipt(self.c, today=date(2026, 10, 9))
        self.assertEqual(self.c.execute(select(func.count()).select_from(Category).where(Category.parent.is_not(None))).scalar(), 0)
        demo.seed_subcategories(self.c)
        kids = {c["name"]: c["parent"] for c in categories.all_categories(self.c) if c["parent"]}
        self.assertEqual(kids, {"Pantry": "Groceries", "Snacks & Sweets": "Groceries", "Takeout": "Restaurants"})
        for name in kids:
            self.assertGreater(self.c.execute(select(func.count()).select_from(Transaction).where(Transaction.category == name)).scalar()
                               + self.c.execute(select(func.count()).select_from(RetailItem).where(RetailItem.category == name)).scalar(), 0, name)
        self.assertEqual(self.c.execute(select(RetailItem.category).where(RetailItem.title == "Dark chocolate bar")).scalar(), "Snacks & Sweets")

    def test_the_gmail_mailbox_is_opt_in_made_up_and_its_token_encrypted(self):
        demo.seed(self.c, today=date(2026, 10, 9))
        self.assertEqual((gmail.listing(self.c), gmail.configured(self.c)), ([], False))
        demo.seed_mailbox(self.c, today=date(2026, 10, 9))
        [m] = gmail.listing(self.c)
        self.assertEqual((m["address"], m["status"], m["last_error"]), ("receipts@example.com", "connected", None))
        self.assertTrue(gmail.configured(self.c))
        self.assertEqual(db.get_setting(self.c, sk.GOOGLE_CLIENT_ID), "000000000000-demo.apps.googleusercontent.com")
        token = self.c.execute(select(Mailbox.token)).scalar()
        self.assertTrue(token.startswith(secretbox.PREFIX))
        self.assertEqual(secretbox.decrypt(token), "demo-not-a-token")

    def test_the_mailbox_has_a_made_up_receipt_on_a_purchase_that_its_items_categorize(self):
        demo.seed(self.c, today=date(2026, 10, 9))
        demo.seed_mailbox(self.c, today=date(2026, 10, 9))
        oid = retail.order_key("receipt", demo.DEMO_MESSAGE)
        [(tx_id, order)] = retail.for_transactions(self.c, [r[0] for r in self.c.execute(select(Transaction.id))]).items()
        self.assertEqual((order["order_id"], order["retailer"], order["items"]), (oid, "receipt", 2))
        tx = self.c.execute(select(Transaction).where(Transaction.id == tx_id)).fetchone()
        self.assertEqual((tx["payee"], tx["category"], tx["category_source"]), ("Online Store", "Shopping", "retail"))
        o = retail.order_detail(self.c, oid)
        self.assertEqual((o["payee"], o["url"]), ("Online Store", f"https://mail.google.com/mail/?authuser=receipts%40example.com#all/{demo.DEMO_MESSAGE}"))
        self.assertAlmostEqual(o["subtotal"] + o["tax"], -tx["amount"], places=2)
        self.assertAlmostEqual(sum(i["amount"] for i in o["items"]), o["subtotal"], places=2)
        self.assertEqual(o["charges"][0]["applied"], "category")

    def test_the_brokerage_has_a_gain_a_loss_and_a_flat_day(self):
        demo.seed(self.c, today=date(2026, 10, 9))
        self.assertEqual(portfolio.holdings(self.c), [])   # opt-in, so tests built on the plain sample see no investments
        demo.seed_investments(self.c, date(2026, 10, 9))
        by = {h["ticker"]: h for h in portfolio.holdings(self.c)}
        self.assertEqual(set(by), {"DEMOTM", "DEMOIN", "DEMOSI"})
        self.assertGreater(by["DEMOTM"]["day_change"], 0)
        self.assertLess(by["DEMOIN"]["day_change"], 0)
        self.assertAlmostEqual(by["DEMOTM"]["day_change"], 42 * (284.95 - 281.40), places=2)
        self.assertAlmostEqual(by["DEMOIN"]["day_change_pct"], 67.55 / 68.20 - 1, places=5)
        self.assertLess(abs(by["DEMOSI"]["day_change_pct"]), 0.001)

    def test_the_brokerage_is_in_net_worth_with_the_investments_total(self):
        today = date(2026, 10, 9)
        demo.seed(self.c, today=today)
        before = networth.summary(self.c, today, save=False)
        self.assertNotIn("investments", [g["key"] for g in before["groups"]])
        demo.seed_investments(self.c, today)
        after = networth.summary(self.c, today, save=False)
        group = next(g for g in after["groups"] if g["key"] == "investments")
        self.assertEqual([i["id"] for i in group["items"]], ["pl:demo-brokerage"])
        self.assertEqual(group["total"], portfolio.summary(self.c, today)["total"])
        self.assertGreater(group["total"], 0)
        self.assertAlmostEqual(after["assets"] - before["assets"], group["total"], places=2)

    def test_the_card_has_a_part_payment_since_its_statement(self):
        demo.seed(self.c, today=date(2026, 10, 9))
        card = next(c for c in forecast.build(self.c, date(2026, 10, 9), 30)["cards"] if c["id"] == "demo-card")
        self.assertEqual((card["last_close"], card["paid_since_close"]), ("2026-09-28", demo.PART_PAYMENT))
        self.assertAlmostEqual(card["remaining"], card["statement_balance"] - demo.PART_PAYMENT, places=2)
        self.assertGreater(card["remaining"], 0)


if __name__ == "__main__":
    unittest.main()
