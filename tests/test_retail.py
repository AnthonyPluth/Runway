"""Amazon and Target orders: reading what Runway for iPhone sends, matching charges to transactions, and splitting."""
import json
from datetime import UTC, date, datetime, timedelta
from unittest import mock

from bs4 import BeautifulSoup, NavigableString
from sqlalchemy import delete, func, insert, select, update

from runway.domain import categorize, retail, splits
from runway.storage import db
from runway import monitoring
from runway.domain.retail import store
from runway.storage.models import Account, AiLog, RetailCharge, RetailItem, RetailItemMemory, RetailOrder, Transaction
from runway.server import mcp_server
from runway.server.api import retail as api_retail
from runway.server.api import transactions as api_tx
from tests.shared import freeze_today
from tests.retail_support import AI, ORDER, Base, fake_ai, fixture


def paid(day, amount, number=ORDER, card="Visa"):
    """A row of Amazon's newer Transactions page, as its data has it."""
    return {"formattedDate": day, "formattedAmount": amount, "statementDescriptor": "AMZN Mktp US",
            "orderData": [{"orderDisplayString": f"Order #{number}",
                           "orderDetailsUrl": f"/gp/your-account/order-details?orderID={number}"}],
            "paymentMethodDisplayStringData": {"paymentMethodName": card, "paymentMethodNumber": {"lastDigits": "1234"}}}


def payments_page(*rows, key=None):
    """Amazon's newer Transactions page with these rows, and more after `key`."""
    state = {"props": {"pageProps": {
        "token": "made-up-token", "request": {"locale": "en-US", "widgetName": "ViewTransactions"},
        "state": {"transactionResponseState": {
            "hasMore": bool(key), "lastEvaluatedPageKey": key,
            "visibleTransactionResponse": {"transactionList": list(rows)}}}}}}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(state)}</script></body></html>'


def payments_data(*rows, key=None):
    """A further page of it: the data Amazon answers with."""
    return {"displayResponse": {"transactionsList": list(rows), **({"lastEvaluatedKey": key} if key else {})}}


class AmazonPagesTests(Base):
    def test_transactions_page(self):
        r = retail.amazon_transactions(self.c, fixture("transactions-page.html"))
        self.assertEqual(r["orders"], ["123-4567890-1234567"])            # its items are still to be read
        self.assertIn("ppw-widgetState", r["next_form"])                   # and there's another page
        charges = self.c.execute(select(RetailCharge.date, RetailCharge.amount, RetailCharge.payment)
                                 .order_by(RetailCharge.date)).fetchall()
        self.assertEqual([tuple(c) for c in charges],
                         [("2024-10-09", -28.79, "Mastercard ****1234"), ("2024-10-11", -45.19, "Visa ****1234")])
        retail.amazon_transactions(self.c, fixture("transactions-page.html"))   # the same page again changes nothing
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailCharge)).fetchone()[0], 2)

    def test_stops_paging_at_the_start_date(self):
        with mock.patch.object(store, "since", return_value="2024-10-10"):
            r = retail.amazon_transactions(self.c, fixture("transactions-page.html"))
        self.assertIsNone(r["next_form"])
        self.assertEqual([tuple(c) for c in self.c.execute(select(RetailCharge.date))], [("2024-10-11",)])

    def test_signed_out(self):
        with self.assertRaises(retail.RetailError):
            retail.amazon_transactions(self.c, '<html><form name="signIn" action="/ap/signin"></form></html>')

    def test_order_details(self):
        self.assertEqual(retail.amazon_order(self.c, ORDER, fixture(f"order-details-{ORDER}.html")), {"read": True, "items": 4})
        o = self.c.execute(select(RetailOrder)).fetchone()
        self.assertEqual((o["placed"], o["total"], o["subtotal"], o["tax"], o["payment"], o["details"]),
                         ("2024-09-08", 60.88, 57.69, 3.19, "Prime Visa 1111", 1))
        items = self.c.execute(select(RetailItem.title, RetailItem.amount).order_by(RetailItem.position)).fetchall()
        self.assertEqual([i["amount"] for i in items], [7.49, 18.95, 9.98, 21.27])
        self.assertTrue(items[2]["title"].startswith("The Crucible"))

    def test_unreadable_order_is_retried_a_few_times(self):
        for _ in range(retail.MAX_ATTEMPTS):
            self.assertEqual(store.need_details(self.c, "amazon", [ORDER]) if _ else [ORDER], [ORDER])
            self.assertEqual(retail.amazon_order(self.c, ORDER, "<html>nothing here</html>"), {"read": False})
        self.assertEqual(store.need_details(self.c, "amazon", [ORDER]), [])   # given up on

    def test_sign_in_and_robot_pages_dont_use_up_tries(self):
        pages = {"signin": '<html><form name="signIn" method="post" action="https://www.amazon.com/ap/signin"></form></html>',
                 "robot": '<html><title>Robot Check</title><form action="/errors/validateCaptcha">'
                          '<input id="captchacharacters"></form></html>'}
        for code, html in pages.items():
            for _ in range(retail.MAX_ATTEMPTS + 1):
                with self.assertRaises(retail.RetailError) as e:
                    retail.amazon_order(self.c, ORDER, html)
                self.assertEqual(e.exception.code, code)
            with self.assertRaises(retail.RetailError):
                retail.amazon_transactions(self.c, html)
        store.save_order(self.c, "amazon", ORDER)
        self.assertEqual(store.need_details(self.c, "amazon", [ORDER]), [ORDER])   # still to be read
        # An ordinary order page links to sign-in too: that isn't being signed out.
        self.assertEqual(retail.amazon_order(self.c, ORDER, fixture(f"order-details-{ORDER}.html"))["read"], True)

    def test_a_changed_order_notes_when_in_utc(self):
        oid = store.save_order(self.c, "amazon", ORDER)
        self.c.execute(update(RetailOrder).where(RetailOrder.id == oid).values(updated=None))
        store.save_order(self.c, "amazon", ORDER)   # nothing to change: not noted
        self.assertIsNone(self.c.execute(select(RetailOrder.updated)).fetchone()[0])
        store.save_order(self.c, "amazon", ORDER, total=12.5)
        updated = self.c.execute(select(RetailOrder.updated)).fetchone()[0]
        self.assertRegex(updated, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")   # as the column's own default writes it
        self.assertLess(abs((datetime.fromisoformat(updated) - datetime.now(UTC).replace(tzinfo=None)).total_seconds()), 5)

    def test_only_the_last_try_in_an_import_counts(self):
        for _ in range(retail.MAX_ATTEMPTS + 2):
            retail.amazon_order(self.c, ORDER, "<html>nothing here</html>", final=False)
        self.assertEqual(store.need_details(self.c, "amazon", [ORDER]), [ORDER])
        retail.amazon_order(self.c, ORDER, "<html>nothing here</html>", final=True)
        self.assertEqual(self.c.execute(select(RetailOrder.attempts)).fetchone()[0], 1)

    def test_same_charge_on_two_pages_is_two_charges(self):
        page = fixture("transactions-page.html")
        r = retail.amazon_transactions(self.c, page)
        self.assertIn("-CA$28.79", page)
        nxt = page.replace("-CA$28.79", "-CA$31.20")   # a page of its own, with the $45.19 charge of the first one again
        r = retail.amazon_transactions(self.c, nxt, r["seen"])
        self.assertFalse(r["repeated"])
        self.assertEqual([c["amount"] for c in self.c.execute(select(RetailCharge.amount).order_by(RetailCharge.amount))],
                         [-45.19, -45.19, -31.20, -28.79])

    def test_a_page_given_again_with_another_paging_state_is_read_once(self):
        # Amazon answers "the next page" with the charges it already gave and a new paging state: the same page.
        page = fixture("transactions-page.html")
        r = retail.amazon_transactions(self.c, page)
        state = r["next_form"]["ppw-widgetState"]
        self.assertIn(state, page)
        again = retail.amazon_transactions(self.c, page.replace(state, state + "2"), r["seen"])
        self.assertTrue(again["repeated"])
        self.assertEqual(again["next_form"], {**r["next_form"], "ppw-widgetState": state + "2"})   # as the page gave it
        self.assertEqual((again["orders"], again["read"], again["seen"]), ([], 2, r["seen"]))
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailCharge)).fetchone()[0], 2)

    def test_a_data_page_given_again_with_another_key_is_read_once(self):
        r = retail.amazon_transactions(self.c, payments_page(paid("March 20, 2026", "-$12.00"), key="key-1"))
        rows = [paid("March 18, 2026", "-$9.50"), paid("March 17, 2026", "-$8.25")]
        r = retail.amazon_transactions(self.c, "", r["seen"], data=payments_data(*rows, key="key-2"), page=r["next_form"])
        self.assertFalse(r["repeated"])
        again = retail.amazon_transactions(self.c, "", r["seen"], data=payments_data(*rows, key="key-3"), page=r["next_form"])
        self.assertTrue(again["repeated"])
        self.assertEqual((again["next_form"]["exclusiveStartKey"], again["orders"]), ("key-3", []))
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailCharge)).fetchone()[0], 3)

    def test_empty_pages_are_told_apart_by_their_paging_state(self):
        def page(state):   # Amazon's page with no payments listed on it, and a next one
            return ('<form action="/cpe/yourpayments/transactions" method="post"><input name="ppw-widgetState" type="hidden" '
                    f'value="{state}" /><input name="ie" type="hidden" value="UTF-8" /><span class="a-button"><input '
                    'name="ppw-widgetEvent:DefaultNextPageNavigationEvent:{}" type="submit" /></span></form>')
        r = retail.amazon_transactions(self.c, page("one"))
        self.assertEqual((r["read"], r["repeated"]), (0, False))
        r = retail.amazon_transactions(self.c, page("two"), r["seen"])
        self.assertFalse(r["repeated"])
        self.assertTrue(retail.amazon_transactions(self.c, page("two"), r["seen"])["repeated"])

    def test_the_same_page_again_in_an_import_is_read_once(self):
        # Amazon answering the request for the next page with the page it already gave: read once, and the app
        # stops (rather than saving each charge again every time round, as many times as it pages). `next_form` stays,
        # so an importer older than 1.4.1 (the browser extension's), which doesn't look at `repeated`, doesn't take it
        # for a finished import.
        r = retail.amazon_transactions(self.c, fixture("transactions-page.html"))
        self.assertFalse(r["repeated"])
        again = retail.amazon_transactions(self.c, fixture("transactions-page.html"), r["seen"])
        self.assertTrue(again["repeated"])
        self.assertEqual(again["next_form"], r["next_form"])
        self.assertEqual(again["orders"], [])
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailCharge)).fetchone()[0], 2)

    def test_newer_transactions_page_and_its_data_pages(self):
        html = payments_page(paid("October 11, 2024", "-$45.19"), key="key-1")
        r = retail.amazon_transactions(self.c, html)
        self.assertEqual(r["orders"], [ORDER])
        first = r["next_form"]
        self.assertEqual((first["exclusiveStartKey"], first["token"], first["locale"], first["widgetName"]),
                         ("key-1", "made-up-token", "en-US", "ViewTransactions"))

        data = payments_data(paid("October 9, 2024", "-$28.79", card="Mastercard"), key="key-2")
        r = retail.amazon_transactions(self.c, "", r["seen"], data=data, page=first)
        self.assertEqual(r["next_form"], {**first, "exclusiveStartKey": "key-2"})
        last = payments_data(paid("October 2, 2024", "-$3.50"))
        r = retail.amazon_transactions(self.c, "", r["seen"], data=last, page=r["next_form"])
        self.assertIsNone(r["next_form"])   # Amazon has no more
        charges = self.c.execute(select(RetailCharge.date, RetailCharge.amount, RetailCharge.payment)
                                 .order_by(RetailCharge.date)).fetchall()
        self.assertEqual([tuple(c) for c in charges], [("2024-10-02", -3.5, "Visa ****1234"),
                                                       ("2024-10-09", -28.79, "Mastercard ****1234"),
                                                       ("2024-10-11", -45.19, "Visa ****1234")])

    def test_a_data_page_needs_what_it_was_asked_for_with(self):
        data = {"displayResponse": {"transactionsList": []}}
        for page in (None, {}, {"exclusiveStartKey": ""}):
            with self.assertRaises(retail.RetailError):
                retail.amazon_transactions(self.c, "", data=data, page=page)
        with self.assertRaises(retail.RetailError):   # not Amazon's reply
            retail.amazon_transactions(self.c, "", data={"nothing": 1}, page={"exclusiveStartKey": "k"})
        with mock.patch("amazonorders.transactions.TransactionsPage._parse_transaction_list", side_effect=AttributeError), \
                self.assertRaises(retail.RetailError):   # an amazon-orders release without the method it reads with
            retail.amazon_transactions(self.c, "", data=data, page={"exclusiveStartKey": "k"})

    # ------------------------------------------------------------------ why an order's page couldn't be read

    SECRET = "Zebrafinch"   # on every page below, in all of its text and more: never in a note

    def order_page(self, change=lambda page: None):
        """The order's page with SECRET all over it, and with `change` made to it."""
        page = BeautifulSoup(fixture(f"order-details-{ORDER}.html"), "html.parser")
        change(page)
        for text in [t for t in page.find_all(string=True) if type(t) is NavigableString and t.strip()]:
            text.replace_with(f"{text} {self.SECRET}")
        for tag in page.find_all(["div", "a", "img"]):
            tag["title"] = tag["data-was"] = self.SECRET
        page.body["class"] = page.body["id"] = self.SECRET
        return str(page)

    def without_items(self, page):
        for part in page.select("[data-component='purchasedItems']"):
            part.clear()

    def encrypted(self, page):
        for part in page.select("[data-component='purchasedItems'], [data-component='shippingAddress']"):
            part.clear()
            part.append(page.new_tag("div", attrs={"class": "csd-encrypted-sensitive"}, string=self.SECRET))

    def with_links_to_nowhere(self, page):   # the library takes a link's address for granted: a KeyError
        for link in page.select("[data-component='itemTitle'] a"):
            del link["href"]

    def note(self, number=ORDER):
        return self.c.execute(select(RetailOrder.read_note)
                              .where(RetailOrder.id == retail.order_key("amazon", number))).fetchone()[0]

    def test_an_order_that_cant_be_read_notes_why_and_nothing_the_page_says(self):
        def viewport(page):
            page.head.append(page.new_tag("meta", attrs={"name": "Viewport", "content": self.SECRET}))
            self.without_items(page)
        pages = [("", "empty", "has none; items 0"),
                 (" \n", "empty", "has none; items 0"),
                 (f"<html><p>{self.SECRET}</p></html>", "no_details", "has none; items 0"),
                 (self.order_page(lambda page: page.select_one("div#orderDetails").unwrap()), "no_details", "has none; items 4"),
                 (self.order_page(self.without_items), "no_items", "has div#orderDetails; items 0"),
                 (self.order_page(viewport), "no_items", "has div#orderDetails, viewport; items 0"),
                 (self.order_page(self.encrypted), "encrypted", "has div#orderDetails, csd-encrypted-sensitive; items 0"),
                 (self.order_page(self.with_links_to_nowhere), "error; KeyError", "has div#orderDetails; items 4")]
        for final in (False, True):
            for html, why, has in pages:
                with self.subTest(why=why, has=has, final=final):
                    self.assertEqual(retail.amazon_order(self.c, ORDER, html, final=final), {"read": False})
                    size = len(html.encode())
                    self.assertRegex(self.note(), f"^{why}; {size} bytes; {has}(, 0)*$")   # numbers and Runway's own names
                    self.assertNotIn(self.SECRET.lower(), self.note().lower())
                    self.assertIn(why.partition(";")[0], store.UNREAD_REASONS)

    def test_an_error_is_noted_by_its_name_only(self):
        from amazonorders.exception import AmazonOrdersError
        parse = "amazonorders.orders.AmazonOrders.parse_order"
        for error, page in ((AmazonOrdersError(self.SECRET), self.order_page()), (ValueError(self.SECRET), self.order_page()),
                            (RecursionError(self.SECRET), f"<p>{self.SECRET}</p>")):
            with self.subTest(error=type(error).__name__), mock.patch(parse, side_effect=error):
                self.assertEqual(retail.amazon_order(self.c, ORDER, page), {"read": False})
                self.assertTrue(self.note().startswith(f"error; {type(error).__name__}; {len(page.encode())} bytes; has "))
                self.assertNotIn(self.SECRET, self.note())
        # A page that can't be looked through at all, here for its size either (half a character, which JSON can carry).
        with mock.patch(parse, side_effect=RecursionError(self.SECRET)), \
                mock.patch("bs4.BeautifulSoup", side_effect=RecursionError(self.SECRET)):
            retail.amazon_order(self.c, ORDER, "<p>\ud83d</p>")
        self.assertEqual(self.note(), "error; RecursionError; 10 bytes")

    def test_the_note_is_the_latest_reads_and_goes_once_the_items_are_read(self):
        readable = fixture(f"order-details-{ORDER}.html")
        for final in (False, True):   # a successful read of either kind clears it
            retail.amazon_order(self.c, ORDER, self.order_page(self.without_items), final=False)
            self.assertTrue(self.note().startswith("no_items; "))
            retail.amazon_order(self.c, ORDER, "", final=True)
            self.assertTrue(self.note().startswith("empty; "))
            self.assertEqual(retail.amazon_order(self.c, ORDER, readable, final=final), {"read": True, "items": 4})
            self.assertIsNone(self.note())
            self.assertEqual(self.c.execute(select(func.count()).select_from(RetailItem)).scalar(), 4)
            retail.amazon_order(self.c, ORDER, "")   # read already: nothing left to explain
            self.assertIsNone(self.note())
            self.c.execute(delete(RetailOrder))

    def test_a_note_is_capped_and_a_sign_in_page_leaves_none(self):
        oid = store.save_order(self.c, "amazon", ORDER)
        with self.assertRaises(retail.RetailError):
            retail.amazon_order(self.c, ORDER, '<html><form name="signIn" action="/ap/signin"></form></html>')
        self.assertIsNone(self.note())
        store.note_unread(self.c, oid, "no_items; " + "x" * 900)
        self.assertEqual(self.note(), ("no_items; " + "x" * 900)[:500])

    def test_reads_back_to_amazon_orders_whose_details_never_came(self):
        self.since.stop()
        try:
            db.set_setting(self.c, "retail_last_amazon", (datetime.now() - timedelta(days=1)).isoformat())
            usual = retail.since(self.c, "amazon")
            old = (date.fromisoformat(usual) - timedelta(days=45)).isoformat()
            oid = store.save_order(self.c, "amazon", ORDER)   # from the transactions page: no placed date yet
            store.save_charge(self.c, f"amazon|{ORDER}|1", oid, old, -60.88, None)
            self.assertEqual(retail.since(self.c, "amazon"), old)
            self.c.execute(update(RetailOrder).values(attempts=retail.MAX_ATTEMPTS))
            self.assertEqual(retail.since(self.c, "amazon"), usual)
        finally:
            self.since.start()


class AmazonChangedDateTests(Base):
    """Amazon lists a charge under one date, and a few days later under another: it's the same charge."""
    OTHER = "113-0000000-0000000"   # another order, charged before all of these: a page with it reads back past them

    def listed(self, *pages):
        """An import that reads these pages, each a list of (day, amount) for ORDER; the last one ends the history."""
        r = retail.amazon_transactions(self.c, payments_page(*pages[0], key="key-1" if len(pages) > 1 else None))
        for n, rows in enumerate(pages[1:], 2):
            data = payments_data(*rows, key=f"key-{n}" if n < len(pages) else None)
            r = retail.amazon_transactions(self.c, "", r["seen"], data=data, page=r["next_form"])
        return r

    def earlier(self, day="March 1, 2026"):
        return paid(day, "-$5.00", self.OTHER)

    def charges(self):
        c = RetailCharge
        return [tuple(r) for r in self.c.execute(select(c.date, c.tx_id).where(c.order_id == retail.order_key("amazon", ORDER))
                                                 .order_by(c.date, c.id))]

    def pair(self, day, tid, **values):
        """The charge on this day is this transaction."""
        self.tx(tid, day, -60.88, "AMAZON MKTPL*2K3AB1")
        self.c.execute(update(RetailCharge).where(RetailCharge.date == day).values(tx_id=tid, match_source="auto", **values))

    def test_a_charge_whose_date_changes_stays_one_charge(self):
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1", applied='{"category": "Shopping"}', not_tx='["t0"]')
        c = RetailCharge
        before = dict(self.c.execute(select(c).where(c.tx_id == "t1")).fetchone())
        for _ in range(2):   # the import that finds the new date, and the next one
            self.listed([paid("March 14, 2026", "-$60.88", card="Mastercard"), self.earlier()])
            rows = db.rows(self.c.execute(select(c).where(c.order_id == before["order_id"])))
            self.assertEqual(rows, [{**before, "date": "2026-03-14", "payment": "Mastercard ****1234"}])

    def test_the_date_can_change_to_an_earlier_one(self):
        self.listed([paid("March 14, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-14", "t1")
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.assertEqual(self.charges(), [("2026-03-12", "t1")])

    def test_a_charge_on_each_date_in_one_import_is_two_charges(self):
        rows = [paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()]
        self.listed(rows)
        self.assertEqual(self.charges(), [("2026-03-12", None), ("2026-03-14", None)])
        self.pair("2026-03-12", "t1")
        for pages in ([rows], [rows[:1], rows[1:]]):   # on one page, or the older one on the next
            self.listed(*pages)
            self.assertEqual(self.charges(), [("2026-03-12", "t1"), ("2026-03-14", None)])

    def test_the_older_date_is_looked_for_on_the_pages_after(self):
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1")
        r = retail.amazon_transactions(self.c, payments_page(paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$7.00"), key="key-1"))
        two = [("2026-03-12", "t1"), ("2026-03-14", None)]
        # The page ends on 12 March, so the charge could still be on the next one.
        self.assertEqual([c for c in self.charges() if c != ("2026-03-12", None)], two)
        retail.amazon_transactions(self.c, "", r["seen"], data=payments_data(self.earlier(), key="key-2"), page=r["next_form"])
        self.assertEqual(self.charges(), [("2026-03-12", None), ("2026-03-14", "t1")])   # the first is the $7.00 one

    def test_an_old_payment_above_the_newer_ones_doesnt_count_as_reading_back(self):
        # One still in progress, say, listed first: the page still ends on 14 March, and 12 March is on the next.
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1")
        self.listed([self.earlier(), paid("March 14, 2026", "-$60.88")], [paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.assertEqual(self.charges(), [("2026-03-12", "t1"), ("2026-03-14", None)])

    def test_a_date_before_what_is_read_is_still_a_date_amazon_listed(self):
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1")
        with mock.patch.object(store, "since", return_value="2026-03-13"):
            self.listed([paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.assertEqual(self.charges(), [("2026-03-12", "t1"), ("2026-03-14", None)])

    def test_the_first_charge_of_all_has_nothing_before_it_to_read_back_to(self):
        self.listed([paid("March 12, 2026", "-$60.88")])
        self.pair("2026-03-12", "t1")
        self.listed([paid("March 14, 2026", "-$60.88")])   # and Amazon has no more
        self.assertEqual(self.charges(), [("2026-03-14", "t1")])

    def test_an_import_that_stops_early_leaves_it_to_the_next(self):
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1")
        page = payments_page(paid("March 14, 2026", "-$60.88"), key="key-1")
        r = retail.amazon_transactions(self.c, page)
        self.assertTrue(retail.amazon_transactions(self.c, page, r["seen"])["repeated"])   # Amazon gives it again: it ends here
        self.assertEqual(self.charges(), [("2026-03-12", "t1"), ("2026-03-14", None)])   # it could be two, so none is lost
        self.listed([paid("March 14, 2026", "-$60.88"), self.earlier()])
        self.assertEqual(self.charges(), [("2026-03-14", "t1")])

    def test_what_a_charge_was_paired_with_is_never_lost(self):
        # The new date's charge was the one paired (a sync ran between two pages, say): that one stays.
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        r = retail.amazon_transactions(self.c, payments_page(paid("March 14, 2026", "-$60.88"), key="key-1"))
        self.pair("2026-03-14", "t2")
        retail.amazon_transactions(self.c, "", r["seen"], data=payments_data(self.earlier()), page=r["next_form"])
        self.assertEqual(self.charges(), [("2026-03-14", "t2")])
        # Each paired with a transaction of its own: two charges, whatever Amazon lists now.
        self.c.execute(delete(RetailCharge))
        self.listed([paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t3")
        self.pair("2026-03-14", "t4")
        self.listed([paid("March 14, 2026", "-$60.88"), self.earlier()])
        self.assertEqual(self.charges(), [("2026-03-12", "t3"), ("2026-03-14", "t4")])

    def test_a_charge_paired_while_it_was_being_looked_at_is_kept(self):
        self.listed([paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1")
        read = store._charges

        def then_a_sync(conn, orders):   # pairs the other one, after it was read as unpaired
            out = read(conn, orders)
            self.pair("2026-03-14", "t2")
            return out
        with mock.patch.object(store, "_charges", then_a_sync):
            store.join_redated(self.c, {(retail.order_key("amazon", ORDER), -6088): {"2026-03-14": 1}}, "2026-03-01")
        self.assertEqual(self.charges(), [("2026-03-12", "t1"), ("2026-03-14", "t2")])

    def test_two_charges_whose_date_changes_stay_two(self):
        twice = lambda day: [paid(day, "-$60.88"), paid(day, "-$60.88"), self.earlier()]
        self.listed(twice("March 12, 2026"))
        c = RetailCharge
        before = [r["id"] for r in self.c.execute(select(c.id).where(c.amount == -60.88).order_by(c.id))]
        self.assertEqual(len(before), 2)
        for _ in range(2):
            self.listed(twice("March 14, 2026"))
            self.assertEqual([tuple(r) for r in self.c.execute(select(c.id, c.date).where(c.amount == -60.88).order_by(c.id))],
                             [(i, "2026-03-14") for i in before])

    def test_one_of_two_charges_on_a_day_changes_date(self):
        self.listed([paid("March 12, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()])
        for i, r in enumerate(self.c.execute(select(RetailCharge.id).where(RetailCharge.amount == -60.88)
                                             .order_by(RetailCharge.id)).fetchall(), 1):
            self.tx(f"t{i}", "2026-03-13", -60.88, "AMAZON MKTPL*2K3AB1")
            self.c.execute(update(RetailCharge).where(RetailCharge.id == r["id"]).values(tx_id=f"t{i}"))
        for _ in range(2):
            self.listed([paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()])
            self.assertEqual(self.charges(), [("2026-03-12", "t1"), ("2026-03-14", "t2")])

    def test_only_the_same_amount_within_a_week_is_the_same_charge(self):
        for day, amount, dates in (("March 20, 2026", "-$60.88", ["2026-03-12", "2026-03-20"]),   # eight days on
                                   ("March 19, 2026", "-$60.88", ["2026-03-19"]),                 # seven
                                   ("March 14, 2026", "-$60.87", ["2026-03-12", "2026-03-14"]),
                                   ("March 14, 2026", "$60.88", ["2026-03-12", "2026-03-14"])):   # its refund
            with self.subTest(day=day, amount=amount):
                self.c.execute(delete(RetailCharge))
                self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
                self.listed([paid(day, amount), self.earlier()])
                self.assertEqual([d for d, _ in self.charges()], dates)

    def test_a_later_charge_on_the_old_date_is_a_charge_of_its_own(self):
        # The first charge's id still has the date it was first listed under: a charge on that date doesn't take its place.
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.pair("2026-03-12", "t1")
        self.listed([paid("March 14, 2026", "-$60.88"), self.earlier()])
        for _ in range(2):
            self.listed([paid("March 14, 2026", "-$60.88"), paid("March 12, 2026", "-$60.88"), self.earlier()])
            self.assertEqual(self.charges(), [("2026-03-12", None), ("2026-03-14", "t1")])

    def test_a_kept_copy_is_the_charge_whatever_its_number(self):
        # Migration 0059 keeps the paired copy, which may be numbered 10: the charge listed once is that one.
        oid = store.save_order(self.c, "amazon", ORDER)
        store.save_charge(self.c, f"amazon|{ORDER}|2026-03-12|-6088|10", oid, "2026-03-12", -60.88, None)
        self.listed([paid("March 12, 2026", "-$60.88"), self.earlier()])
        self.assertEqual(self.charges(), [("2026-03-12", None)])


class SplitTests(Base):
    def test_order_splits_its_transaction_by_item(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-11", -60.88, "AMAZON MKTPL*ZX81J2", "Shopping", "rule")
        self.tx("t2", "2024-09-11", -60.88, "SHELL OIL")           # same amount, not Amazon
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        out = retail.finish(self.c, "amazon", caller=AI)
        self.assertEqual((out["matched"], out["split"]), (1, 1))
        parts = splits.get(self.c, "t1")
        self.assertEqual(round(sum(p["amount"] for p in parts), 2), -60.88)
        # Groceries: tea 18.95 + bags 21.27 = 40.22 of 57.69, so 69.7% of the $60.88 charge
        self.assertEqual(self.parts("t1"), [("Groceries", -42.44), ("Entertainment", -10.53), ("Shopping", -7.91)])
        self.assertIn("Ziploc", parts[0]["note"])
        self.assertFalse(self.row("t2")["is_split"])

    def test_one_category_just_categorizes(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "Amazon.com*RT4", None)
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=fake_ai({"": "Groceries"}))
        t = self.row("t1")
        self.assertEqual((t["category"], t["category_source"], t["is_split"]), ("Groceries", "retail", 0))

    def test_without_ai_items_take_the_transactions_category(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Shopping", "rule")
        out = retail.finish(self.c, "amazon")
        self.assertEqual((out["items"]["left"], out["category"], out["split"]), (4, 0, 0))   # nothing to go on: left as it was
        self.assertEqual(tuple(self.row("t1"))[6:8], ("Shopping", "rule"))
        # Once you categorize one item, the rest share the transaction's category.
        item = self.c.execute(select(RetailItem.id).where(RetailItem.title.like("Organic%"))).fetchone()["id"]
        retail.set_item_category(self.c, item, "Groceries")
        self.assertEqual(self.parts("t1"), [("Shopping", -40.88), ("Groceries", -20.0)])

    def test_your_own_choices_are_left_alone(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Gifts & Donations", "manual")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        self.assertEqual((self.row("t1")["category"], self.row("t1")["is_split"]), ("Gifts & Donations", 0))
        charge = self.c.execute(select(RetailCharge.id, RetailCharge.tx_id)).fetchone()
        self.assertEqual(charge["tx_id"], "t1")                            # matched, just not changed
        self.assertEqual(retail.apply(self.c, charge["id"], force=True), "split")   # unless you ask

    def test_a_split_you_edited_is_left_alone(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Shopping", "rule")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        splits.set_splits(self.c, "t1", [{"amount": -30.88, "category": "Groceries"}, {"amount": -30, "category": "Shopping"}])
        item = self.c.execute(select(RetailItem.id).where(RetailItem.title.like("The Crucible%"))).fetchone()["id"]
        retail.set_item_category(self.c, item, "Shopping")
        self.assertEqual(self.parts("t1"), [("Groceries", -30.88), ("Shopping", -30.0)])

    def test_what_apply_says_in_each_case(self):
        self.assertEqual(retail.apply(self.c, "nope"), "unmatched")
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US")                  # no category yet
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        charge = self.c.execute(select(RetailCharge.id)).fetchone()["id"]
        t = self.row("t1")
        self.assertEqual((t["category"], t["is_split"]), ("Groceries", 1))   # a split names its first part
        self.assertEqual(retail.apply(self.c, charge), "same")               # nothing changed since
        # Every item the same category now: the split goes and the transaction just takes it.
        self.c.execute(update(RetailItem).values(category="Shopping"))
        self.assertEqual(retail.apply(self.c, charge), "category")
        t = self.row("t1")
        self.assertEqual((t["category"], t["category_source"], t["is_split"], self.parts("t1")), ("Shopping", "retail", 0, []))
        self.assertEqual(json.loads(self.c.execute(select(RetailCharge.applied)).fetchone()[0]),
                         {"parts": [], "category": "Shopping", "prev": {"category": None, "source": None}})
        self.assertEqual(retail.apply(self.c, charge), "same")
        self.c.execute(update(RetailCharge).values(amount=5))                  # a refund keeps its category
        self.assertEqual(retail.apply(self.c, charge), "same")
        self.c.execute(delete(Transaction))
        self.assertEqual(retail.apply(self.c, charge), "unmatched")

    def test_a_model_that_fails_leaves_items_to_their_departments(self):
        oid = store.save_order(self.c, "amazon", "113-0000000-0000000", details=1)
        store.save_items(self.c, oid, [{"title": "Coffee", "amount": 30.0, "department": "Grocery & Gourmet Food"},
                                         {"title": "Mystery", "amount": 5.0}])
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")

        def broken(*_a):
            raise RuntimeError("model is down")
        self.assertEqual(retail.categorize_items(self.c, caller=broken), {"memory": 0, "ai": 0, "department": 1, "left": 1})
        log = self.c.execute(select(AiLog.purpose, AiLog.ok, AiLog.message)).fetchone()
        self.assertEqual(tuple(log), ("orders", 0, "model is down"))

    LEAKY = ("Ollama HTTP 401: bad key for https://user:hunter2@ollama.example/v1/chat?key=sk-v1-abc123 "
             "while categorizing order 987654321 (card 4111111111111111)")

    def assert_scrubbed(self, text):
        for private in ("hunter2", "sk-v1-abc123", "987654321", "4111111111111111"):
            self.assertNotIn(private, text)
        self.assertIn("Ollama HTTP 401", text)

    def test_a_failed_item_request_is_logged_scrubbed_like_the_transaction_categorizer(self):
        oid = store.save_order(self.c, "amazon", "113-0000000-0000000", details=1)
        store.save_items(self.c, oid, [{"title": "Coffee", "amount": 30.0, "department": "Grocery & Gourmet Food"}])
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")

        def broken(*_a):
            raise RuntimeError(self.LEAKY)
        retail.categorize_items(self.c, caller=broken)
        logged = self.c.execute(select(AiLog.message)).fetchone()["message"]
        self.assert_scrubbed(logged)
        self.assertEqual(logged, monitoring.public_text(self.LEAKY)[:500])
        self.c.execute(delete(AiLog))
        group = [{"posted": "2024-09-10", "amount": -5.0, "kind": "checking", "payee": "Cafe", "description": "Cafe"}]
        with self.assertRaises(RuntimeError):
            categorize.ask_model(self.c, [group], caller=broken)
        self.assertEqual(self.c.execute(select(AiLog.message)).fetchone()["message"], logged)

    def test_a_failed_transaction_request_raises_scrubbed_text_but_keeps_the_status(self):
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        group = [{"posted": "2024-09-10", "amount": -5.0, "kind": "checking", "payee": "Cafe", "description": "Cafe"}]

        def broken(*_a):
            raise RuntimeError(self.LEAKY)
        with self.assertRaises(RuntimeError) as cm:
            categorize.ask_model(self.c, [group], caller=broken)
        self.assertTrue(str(cm.exception).startswith("The AI request failed: "))
        self.assert_scrubbed(str(cm.exception))
        self.assertEqual(str(cm.exception), "The AI request failed: " + monitoring.public_text(self.LEAKY)[:300])

    def test_a_failed_order_suggestion_is_scrubbed_in_the_log_and_the_error(self):
        oid = store.save_order(self.c, "amazon", "113-0000000-0000000", details=1)
        store.save_items(self.c, oid, [{"title": "Coffee", "amount": 30.0}])
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")

        def broken(*_a):
            raise RuntimeError(self.LEAKY)
        with mock.patch.object(monitoring, "public_text", wraps=monitoring.public_text) as scrub:
            with self.assertRaises(retail.RetailError) as cm:
                retail.suggest_for_order(self.c, oid, caller=broken)
        scrub.assert_called_once_with(self.LEAKY)
        self.assertTrue(str(cm.exception).startswith("The AI request failed: "))
        self.assert_scrubbed(str(cm.exception))
        logged = self.c.execute(select(AiLog.message, AiLog.ok)).fetchone()
        self.assertEqual(logged["ok"], 0)
        self.assert_scrubbed(logged["message"])

    def test_items_of_the_orders_named_are_the_only_ones_categorized(self):
        mine = store.save_order(self.c, "receipt", "msg-1", details=1)
        other = store.save_order(self.c, "amazon", "113-0000000-0000000", details=1)
        store.save_items(self.c, mine, [{"title": "Ziploc bags", "amount": 5.0}])
        store.save_items(self.c, other, [{"title": "Ziploc bags", "amount": 5.0}])
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        self.assertEqual(retail.categorize_items(self.c, caller=AI, orders=[mine])["ai"], 1)
        got = dict(self.c.execute(select(RetailItem.order_id, RetailItem.category)).fetchall())
        self.assertEqual(got, {mine: "Groceries", other: None})
        self.assertEqual(retail.categorize_items(self.c, caller=AI, orders=[])["ai"], 0)

    def test_an_emailed_receipts_charge_has_only_same_amount_candidates_and_never_counts_as_unmatched(self):
        freeze_today(self, date(2024, 10, 1))
        oid = store.save_order(self.c, "receipt", "msg-1", details=1)
        store.save_charge(self.c, "receipt|msg-1", oid, "2024-09-10", -12.5, None)
        self.tx("t1", "2024-09-11", -12.5, "FERNHILL OUTFITTERS")
        self.tx("t2", "2024-09-12", -40.0, "FERNHILL OUTFITTERS")
        self.assertEqual([r["id"] for r in retail.candidates(self.c, "receipt|msg-1")], ["t1"])
        self.assertEqual(retail.match(self.c), 0)
        self.assertEqual(retail.unmatched_count(self.c), 0)

    def test_item_category_is_remembered_and_resplits(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Shopping", "rule")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        item = self.c.execute(select(RetailItem.id, RetailItem.title)
                              .where(RetailItem.title.like("The Crucible%"))).fetchone()
        retail.set_item_category(self.c, item["id"], "Shopping")
        self.assertEqual(self.parts("t1"), [("Groceries", -42.44), ("Shopping", -18.44)])
        # The same book in another order gets Shopping without asking the model.
        oid = store.save_order(self.c, "amazon", "112-0000000-0000000", details=1)
        store.save_items(self.c, oid, [{"title": item["title"], "amount": 9.98}])
        retail.categorize_items(self.c, caller=fake_ai({}))
        self.assertEqual(tuple(self.c.execute(select(RetailItem.category, RetailItem.category_source)
                                              .where(RetailItem.order_id == oid)).fetchone()),
                         ("Shopping", "memory"))

    def test_unlink_restores_and_isnt_matched_again(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Shopping", "rule")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        charge = self.c.execute(select(RetailCharge.id)).fetchone()["id"]
        retail.unlink(self.c, charge)
        t = self.row("t1")
        self.assertEqual((t["is_split"], t["category"], t["category_source"]), (0, "Shopping", "rule"))
        retail.match_and_apply(self.c)
        self.assertIsNone(self.c.execute(select(RetailCharge.tx_id)).fetchone()["tx_id"])
        self.assertEqual(retail.link(self.c, charge, "t1"), "split")   # you can still pick it yourself

    def _split_order(self):
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Shopping", "rule")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        return self.c.execute(select(RetailCharge.id)).fetchone()["id"]

    def charge(self):
        return dict(self.c.execute(select(RetailCharge.tx_id, RetailCharge.match_source, RetailCharge.not_tx, RetailCharge.applied)).fetchone())

    def test_undo_not_this_transaction(self):
        charge = self._split_order()
        before, parts = self.charge(), self.parts("t1")
        r = api_retail.api_retail_unlink(self.c, {}, {}, charge)
        self.assertEqual(self.row("t1")["is_split"], 0)
        api_retail.api_retail_charge_restore(self.c, {}, {"was": r["was"]}, charge)
        self.assertEqual(self.charge(), before)
        self.assertEqual(self.parts("t1"), parts)

    def test_undo_split_by_items(self):
        charge = self._split_order()
        api_retail.api_retail_unlink(self.c, {}, {}, charge)
        retail.link(self.c, charge, "t1")
        splits.clear(self.c, "t1")   # you categorized it yourself, as one thing
        self.c.execute(update(Transaction).where(Transaction.id == "t1").values(category="Groceries", category_source="manual"))
        before = self.charge()
        r = api_retail.api_retail_apply(self.c, {}, {}, charge)
        self.assertEqual(self.row("t1")["is_split"], 1)
        api_retail.api_retail_charge_restore(self.c, {}, {"was": r["was"]}, charge)
        t = self.row("t1")
        self.assertEqual((t["is_split"], t["category"]), (0, "Groceries"))
        self.assertEqual(self.charge(), before)

    def test_undo_an_items_category_puts_back_the_memory_items_and_split(self):
        self._split_order()
        item = self.c.execute(select(RetailItem.id).where(RetailItem.title.like("The Crucible%"))).fetchone()["id"]
        parts = self.parts("t1")
        items = [tuple(r) for r in self.c.execute(select(RetailItem.id, RetailItem.category, RetailItem.category_source).order_by(RetailItem.id))]
        r = api_retail.api_retail_item(self.c, {}, {"category": "Shopping"}, str(item))
        self.assertNotEqual(self.parts("t1"), parts)
        api_retail.api_retail_item_restore(self.c, {}, {"was": r["was"]}, str(item))
        self.assertEqual(self.parts("t1"), parts)
        self.assertEqual([tuple(r) for r in self.c.execute(select(RetailItem.id, RetailItem.category, RetailItem.category_source).order_by(RetailItem.id))], items)
        self.assertIsNone(self.c.execute(select(RetailItemMemory.category)).fetchone())   # nothing was remembered before

    def test_undo_checks_what_it_is_sent(self):
        charge = self._split_order()
        from runway.server.common import ApiError
        for body in ({}, {"was": "x"}, {"was": {"charge": {"id": "other"}}}):
            with self.subTest(body=body), self.assertRaises(ApiError):
                api_retail.api_retail_charge_restore(self.c, {}, body, charge)
        with self.assertRaises(ApiError):
            api_retail.api_retail_item_restore(self.c, {}, {}, "1")
        with self.assertRaises(ApiError):
            api_retail.api_retail_item(self.c, {}, {"category": "Shopping"}, "abc")

    def test_pending_transaction_that_posts_is_matched_again(self):
        self.amazon_order_with_charge()
        self.tx("pend", "2024-09-09", -60.88, "AMZN Mktp US", "Shopping", "rule")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)
        # The bank replaces the pending transaction with a posted one (its parts carry over, as a sync does).
        self.tx("posted", "2024-09-11", -60.88, "AMZN Mktp US", "Shopping", "rule")
        splits.carry_over(self.c, "pend", "posted", -60.88)
        self.c.execute(delete(Transaction).where(Transaction.id == "pend"))
        retail.match_and_apply(self.c)
        self.assertEqual(self.c.execute(select(RetailCharge.tx_id)).fetchone()["tx_id"], "posted")
        self.assertEqual(len(self.parts("posted")), 3)

    def test_closest_date_wins(self):
        self.amazon_order_with_charge()
        self.tx("late", "2024-09-18", -60.88, "AMZN Mktp US")
        self.tx("near", "2024-09-10", -60.88, "AMZN Mktp US")
        self.tx("early", "2024-09-01", -60.88, "AMZN Mktp US")       # before the window
        retail.match(self.c)
        self.assertEqual(self.c.execute(select(RetailCharge.tx_id)).fetchone()["tx_id"], "near")

    def test_two_orders_that_could_be_either_transaction_are_left_to_you(self):
        other = "111-0000000-0000001"
        self.amazon_order_with_charge(day="2024-09-09")
        store.save_order(self.c, "amazon", other)
        store.save_charge(self.c, f"amazon|{other}|x", retail.order_key("amazon", other), "2024-09-11", -60.88, None)
        self.tx("a", "2024-09-11", -60.88, "AMZN Mktp US")
        self.tx("b", "2024-09-12", -60.88, "AMZN Mktp US")
        self.assertEqual(retail.match(self.c), 0)
        # Far enough apart that each has its own: matched.
        self.c.execute(update(RetailCharge)
                       .where(RetailCharge.order_id == retail.order_key("amazon", other)).values(date="2024-10-01"))
        self.tx("c", "2024-10-02", -60.88, "AMZN Mktp US")
        self.assertEqual(retail.match(self.c), 2)
        got = {r["order_id"]: r["tx_id"] for r in self.c.execute(select(RetailCharge.order_id, RetailCharge.tx_id))}
        self.assertEqual(got, {retail.order_key("amazon", ORDER): "a", retail.order_key("amazon", other): "c"})


class TransactionCategoryTests(Base):
    """Picking a category for a transaction sets the category of every item on its order."""

    def setUp(self):
        super().setUp()
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-10", -60.88, "AMZN Mktp US", "Shopping", "rule")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)   # split three ways, items by the AI

    def items(self):
        return [tuple(r) for r in self.c.execute(
            select(RetailItem.category, RetailItem.category_source, RetailItem.confidence).order_by(RetailItem.id))]

    def test_every_item_follows_and_the_transaction_stays_whole(self):
        self.assertTrue(self.row("t1")["is_split"])
        r = api_tx.api_tx_category(self.c, None, {"category": "Gifts & Donations"}, "t1")
        self.assertEqual(self.items(), [("Gifts & Donations", "manual", 1)] * 4)
        t = self.row("t1")
        self.assertEqual((t["category"], t["category_source"], t["is_split"]), ("Gifts & Donations", "manual", 0))
        self.assertEqual(self.parts("t1"), [])
        # a later re-apply (an item recategorized elsewhere) leaves your choice alone
        charge = self.c.execute(select(RetailCharge.id)).fetchone()["id"]
        self.assertEqual(retail.apply(self.c, charge), "manual")
        # nothing was remembered for the same items in other orders
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailItemMemory)).scalar(), 0)
        self.assertIn("items", r["was"][0])

    def test_a_refunds_category_leaves_the_orders_items_alone(self):
        oid = retail.order_key("amazon", ORDER)
        before_items, before_parts = self.items(), self.parts("t1")
        self.tx("back", "2024-09-20", 20.0, "AMZN Mktp US Refund", "Shopping", "rule")
        store.save_charge(self.c, f"amazon|{ORDER}|r", oid, "2024-09-20", 20.0, None)
        self.c.execute(update(RetailCharge).where(RetailCharge.id == f"amazon|{ORDER}|r").values(tx_id="back"))
        api_tx.api_tx_category(self.c, None, {"category": "Refunds"}, "back")
        self.assertEqual(self.row("back")["category"], "Refunds")
        self.assertEqual((self.items(), self.parts("t1")), (before_items, before_parts))

    def test_undo_puts_back_the_split_and_each_items_own_category(self):
        # awkward values: an item picked by hand, one with no category at all, a fractional confidence
        ids = sorted(self.c.execute(select(RetailItem.id)).scalars())
        self.c.execute(update(RetailItem).where(RetailItem.id == ids[0]).values(category_source="manual", confidence=1))
        self.c.execute(update(RetailItem).where(RetailItem.id == ids[-1]).values(category=None, category_source=None, confidence=None))
        self.c.execute(update(RetailItem).where(RetailItem.id == ids[-2]).values(confidence=0.123))
        before_items, before_parts, before = self.items(), self.parts("t1"), tuple(self.row("t1"))
        r = api_tx.api_tx_bulk(self.c, None, {"ids": ["t1"], "category": "Gifts & Donations"})
        self.assertNotEqual(self.items(), before_items)
        self.assertEqual(api_tx.api_tx_bulk(self.c, None, {"restore": r["was"]})["updated"], 1)
        self.assertEqual(self.items(), before_items)
        self.assertEqual(self.parts("t1"), before_parts)
        self.assertEqual(tuple(self.row("t1")), before)

    def test_a_category_filter_shows_the_part_and_a_pick_changes_only_its_items(self):
        got = api_tx.api_transactions(self.c, {"category": ["Groceries"]}, None)
        self.assertEqual(got["family"], ["Groceries"])
        self.assertEqual(got["items"][0]["match"], {"amount": -42.44, "categories": ["Groceries"]})
        self.assertNotIn("match", api_tx.api_transactions(self.c, {}, None)["items"][0])   # no filter: the whole thing
        before_items, before_parts = self.items(), self.parts("t1")
        r = api_tx.api_tx_category(self.c, None, {"category": "Gifts & Donations", "only": "Groceries"}, "t1")
        self.assertTrue(r["part"])
        # the tea and the bags (the Groceries items) follow; the sash and the crucible keep theirs
        self.assertEqual(self.parts("t1"), [("Gifts & Donations", -42.44), ("Entertainment", -10.53), ("Shopping", -7.91)])
        self.assertEqual([c for c, _s, _n in self.items()].count("Gifts & Donations"), 2)
        self.assertEqual(self.c.execute(select(func.count()).select_from(RetailItemMemory)).scalar(), 0)
        api_tx.api_tx_bulk(self.c, None, {"restore": r["was"]})   # Undo puts the items and the parts back
        self.assertEqual((self.items(), self.parts("t1")), (before_items, before_parts))

    def test_when_every_part_ends_up_one_category_the_transaction_takes_it(self):
        api_tx.api_tx_bulk(self.c, None, {"ids": ["t1"], "category": "Shopping", "only": "Groceries"})
        self.assertEqual(self.parts("t1"), [("Shopping", -50.35), ("Entertainment", -10.53)])
        api_tx.api_tx_category(self.c, None, {"category": "Shopping", "only": "Entertainment"}, "t1")
        t = self.row("t1")
        self.assertEqual((t["category"], t["is_split"]), ("Shopping", 0))
        self.assertEqual(self.parts("t1"), [])

    def test_bulk_sets_items_of_each_selected_order(self):
        self.tx("t9", "2024-09-10", -5.0, "CORNER STORE", "Shopping", "rule")   # no order
        api_tx.api_tx_bulk(self.c, None, {"ids": ["t1", "t9"], "category": "Groceries"})
        self.assertEqual(self.items(), [("Groceries", "manual", 1)] * 4)
        self.assertEqual(self.row("t9")["category"], "Groceries")
        self.c.execute(update(RetailItem).values(category="Shopping", category_source="ai"))
        api_tx.api_tx_bulk(self.c, None, {"ids": ["t1"], "reviewed": True})   # no category: items stay
        self.assertEqual(self.items(), [("Shopping", "ai", 1)] * 4)

    def test_an_order_paid_twice_follows_unless_the_other_is_yours(self):
        oid = retail.order_key("amazon", ORDER)
        self.tx("t2", "2024-09-12", -10.0, "AMZN Mktp US", "Shopping", "rule")
        self.tx("t3", "2024-09-13", -10.0, "AMZN Mktp US", "Gifts & Donations", "manual")
        for cid, day, tid in (("y", "2024-09-12", "t2"), ("z", "2024-09-13", "t3")):
            store.save_charge(self.c, f"amazon|{ORDER}|{cid}", oid, day, -10.0, None)
            self.c.execute(update(RetailCharge).where(RetailCharge.id == f"amazon|{ORDER}|{cid}").values(tx_id=tid))
        retail.apply(self.c, f"amazon|{ORDER}|y")
        before_t2 = self.parts("t2")
        self.assertTrue(before_t2)   # split by the order's items
        r = api_tx.api_tx_category(self.c, None, {"category": "Groceries"}, "t1")
        self.assertEqual(self.items(), [("Groceries", "manual", 1)] * 4)
        t2, t3 = self.row("t2"), self.row("t3")
        self.assertEqual((t2["category"], t2["category_source"], t2["is_split"]), ("Groceries", "retail", 0))
        self.assertEqual((t3["category"], t3["category_source"]), ("Gifts & Donations", "manual"))
        self.assertEqual({w["id"] for w in r["was"]}, {"t1", "t2", "t3"})
        api_tx.api_tx_bulk(self.c, None, {"restore": r["was"]})
        self.assertEqual(self.parts("t2"), before_t2)
        self.assertEqual(self.row("t3")["category"], "Gifts & Donations")
        self.assertTrue(self.row("t1")["is_split"])
        # After the undo the other charge is Runway's split again: changing an item re-splits it.
        item = self.c.execute(select(RetailItem.id).where(RetailItem.order_id == oid).order_by(RetailItem.id)).fetchone()[0]
        retail.set_item_category(self.c, item, "Pharmacy", remember=False)
        self.assertIn("Pharmacy", [p[0] for p in self.parts("t2")])


class TransactionsListTests(Base):
    def test_charges_and_refunds_carry_their_order(self):
        from runway import server
        oid = retail.order_key("amazon", "111-2222222-3333333")
        self.c.execute(insert(RetailOrder).values(id=oid, retailer="amazon", order_number="111-2222222-3333333",
                                                  details=1))
        self.c.execute(insert(RetailItem).values(order_id=oid, position=0, title="Cable", quantity=1, amount=12.99))
        self.tx("buy", "2024-09-09", -12.99, "AMAZON MKTPL")
        self.tx("back", "2024-09-20", 12.99, "AMAZON REFUND")
        self.tx("other", "2024-09-10", -5.00, "COFFEE")
        store.save_charge(self.c, "c1", oid, "2024-09-09", -12.99, None)
        store.save_charge(self.c, "c2", oid, "2024-09-20", 12.99, None)
        self.c.execute(update(RetailCharge).where(RetailCharge.id == "c1").values(tx_id="buy"))
        self.c.execute(update(RetailCharge).where(RetailCharge.id == "c2").values(tx_id="back"))
        by = {t["id"]: t["retail"] for t in server.api_transactions(self.c, {}, None)["items"]}
        self.assertEqual((by["buy"]["order_id"], by["buy"]["items"], by["buy"]["retailer"]), (oid, 1, "amazon"))
        self.assertEqual(by["back"]["order_id"], oid)          # a refund shows the order it came from, too
        self.assertIsNone(by["other"])

    def test_an_emailed_receipt_shows_on_its_transaction_with_its_item_count(self):
        from runway import server
        oid = store.save_order(self.c, "receipt", "msg-1", channel="email", details=1)
        store.save_items(self.c, oid, [{"title": "Trail socks", "amount": 8.0}, {"title": "Water bottle", "amount": 4.5}])
        self.tx("buy", "2024-09-09", -12.5, "FERNHILL OUTFITTERS")
        store.save_charge(self.c, "receipt|msg-1", oid, "2024-09-09", -12.5, None)
        self.c.execute(update(RetailCharge).where(RetailCharge.id == "receipt|msg-1").values(tx_id="buy", match_source="receipt"))
        by = {t["id"]: t["retail"] for t in server.api_transactions(self.c, {}, None)["items"]}
        self.assertEqual((by["buy"]["order_id"], by["buy"]["retailer"], by["buy"]["items"]), (oid, "receipt", 2))


class AppViewsTests(Base):
    """What the Orders page and Settings read: an order's details, the charges a transaction might be, the summary."""

    def setUp(self):
        super().setUp()
        self.c.execute(update(Account).where(Account.id == "card").values(display_name="My Card", owner="Sam"))
        self.amazon_order_with_charge()
        self.tx("t1", "2024-09-11", -60.88, "AMAZON MKTPL*ZX81J2", "Shopping", "rule")
        self.tx("t2", "2024-09-12", -60.88, "SHELL OIL")
        self.tx("t3", "2024-09-20", -9.99, "AMZN Mktp US")
        self.tx("t4", "2024-09-25", 4.0, "AMZN refund")
        self.oid = retail.order_key("amazon", ORDER)
        store.save_charge(self.c, "ref", self.oid, "2024-09-24", 4.0, None)
        retail.target_history(self.c, {"orders": [{"order_number": "5555", "placed_date": "2024-09-05",
                                                   "summary": {"grand_total": 12.49}}]}, "STORE")
        db.set_setting(self.c, "ollama_url", "http://localhost:11434")
        retail.finish(self.c, "amazon", caller=AI)

    def test_order_detail(self):
        o = retail.order_detail(self.c, self.oid)
        self.assertEqual(list(o), ["id", "retailer", "order_number", "channel", "placed", "total", "subtotal", "tax", "shipping",
                                   "payment", "details", "read_note", "items", "charges", "url"])
        self.assertEqual(o["items"][2], {"id": 3, "title": "The Crucible: A Play in Four Acts", "quantity": 1.0, "amount": 9.98,
                                         "department": None, "category": "Entertainment", "category_source": "ai",
                                         "confidence": 0.9})
        self.assertEqual(o["charges"], [
            {"id": f"amazon|{ORDER}|x", "date": "2024-09-09", "amount": -60.88, "payment": None, "tx_id": "t1",
             "match_source": "auto", "posted": "2024-09-11", "payee": "AMAZON MKTPL*ZX81J2", "description": "AMAZON MKTPL*ZX81J2",
             "account_name": "My Card (Sam)", "applied": "split"},
            {"id": "ref", "date": "2024-09-24", "amount": 4.0, "payment": None, "tx_id": "t4", "match_source": "auto",
             "posted": "2024-09-25", "payee": "AMZN refund", "description": "AMZN refund", "account_name": "My Card (Sam)",
             "applied": None}])
        t = retail.order_detail(self.c, retail.order_key("target", "5555"))
        self.assertEqual((t["items"], t["details"], t["url"]), ([], 0, "https://www.target.com/orders"))
        self.assertEqual(t["charges"][0]["account_name"], None)   # not matched: nothing joined
        with self.assertRaises(retail.RetailError):
            retail.order_detail(self.c, "amazon:nope")

    def test_the_api_says_why_orders_have_no_items(self):
        numbers = [f"113-0000000-000000{n}" for n in range(1, 6)]
        for number, html in zip(numbers, ("", "", "<html><p>Oat milk</p></html>", '<div id="orderDetails">Oat milk</div>'), strict=False):
            retail.amazon_order(self.c, number, html)
        last = store.save_order(self.c, "amazon", numbers[4])   # not tried yet: counted, with no reason
        self.c.execute(update(RetailOrder).where(RetailOrder.id == last).values(details=None))
        stores = api_retail.api_retail(self.c, {}, {})["stores"]
        self.assertEqual({k: v["unread"] for k, v in stores.items()},
                         {"amazon": {"count": 5, "reasons": {"empty": 2, "no_details": 1, "no_items": 1}},
                          "target": {"count": 1, "reasons": {}}, "costco": {"count": 0, "reasons": {}}})
        self.assertEqual(stores["amazon"]["orders"] - stores["amazon"]["read"], 5)
        order = lambda number: api_retail.api_retail_order(self.c, {}, {}, retail.order_key("amazon", number))
        self.assertEqual(order(numbers[3])["read_note"], "no_items; 37 bytes; has div#orderDetails; items 0, 0, 0, 0")
        shown = mcp_server.order(lambda _path, _q: order(numbers[3]), {"order_id": f"amazon:{numbers[3]}"})
        self.assertEqual(shown["read_note"], order(numbers[3])["read_note"])   # the assistants' get_order has it too
        self.assertIsNone(order(numbers[4])["read_note"])
        self.assertIsNone(order(ORDER)["read_note"])

    def test_an_emailed_receipts_detail_names_the_payee_and_links_the_message(self):
        from runway.storage.models import Mailbox, ReceiptLookup
        self.c.execute(insert(Mailbox).values(id=7, address="sam+shop@example.com", token="x", status="connected"))
        oid = store.save_order(self.c, "receipt", "18c0ffee", channel="email", total=12.5, details=1)
        store.save_items(self.c, oid, [{"title": "Trail socks", "amount": 12.5}])
        self.tx("r1", "2024-09-21", -12.5, "FERNHILL OUTFITTERS")
        store.save_charge(self.c, "receipt|18c0ffee", oid, "2024-09-21", -12.5, None)
        self.c.execute(update(RetailCharge).where(RetailCharge.id == "receipt|18c0ffee").values(tx_id="r1", match_source="receipt"))
        self.c.execute(insert(ReceiptLookup).values(tx_id="r1", tries=0, outcome="found", mailbox_id=7, message_id="18c0ffee"))
        o = retail.order_detail(self.c, oid)
        self.assertEqual((o["retailer"], o["payee"], o["url"]),
                         ("receipt", "FERNHILL OUTFITTERS", "https://mail.google.com/mail/?authuser=sam%2Bshop%40example.com#all/18c0ffee"))
        self.assertEqual([i["title"] for i in o["items"]], ["Trail socks"])
        self.assertNotIn("payee", retail.order_detail(self.c, self.oid))   # a store's: as before
        retail.unlink(self.c, "receipt|18c0ffee")   # Not this receipt: still named by the transaction it was found for
        self.assertEqual(retail.order_detail(self.c, oid)["payee"], "FERNHILL OUTFITTERS")
        self.c.execute(delete(Mailbox).where(Mailbox.id == 7))   # its mailbox disconnected: no link
        self.assertIsNone(retail.order_detail(self.c, oid)["url"])

    def test_candidates(self):
        got = retail.candidates(self.c, f"amazon|{ORDER}|x")
        self.assertEqual([r["id"] for r in got], ["t1", "t2", "t3"])   # same amount first, then the store's by date
        self.assertEqual(got[0], {"id": "t1", "posted": "2024-09-11", "amount": -60.88, "payee": "AMAZON MKTPL*ZX81J2",
                                  "description": "AMAZON MKTPL*ZX81J2", "account_name": "My Card (Sam)"})
        with self.assertRaises(retail.RetailError):
            retail.candidates(self.c, "nope")

    def test_for_transactions(self):
        want = {"order_id": self.oid, "charge_id": f"amazon|{ORDER}|x", "retailer": "amazon", "order_number": ORDER,
                "channel": "online", "items": 4}
        self.assertEqual(retail.for_transactions(self.c, ["t1", "t2", "t4"]), {"t1": want, "t4": {**want, "charge_id": "ref"}})
        self.assertEqual(retail.for_transactions(self.c, []), {})

    def test_status_and_unmatched(self):
        st = retail.status(self.c)
        self.assertEqual(st["stores"]["target"], {"name": "Target", "last": None, "via": None, "orders": 1, "read": 0, "matched": 0,
                                                  "unmatched": 0, "unread": {"count": 1, "reasons": {}}})
        self.assertEqual({k: v for k, v in st["stores"]["amazon"].items() if k != "last"},
                         {"name": "Amazon", "via": None, "orders": 1, "read": 1, "matched": 2, "unmatched": 0,
                          "unread": {"count": 0, "reasons": {}}})
        self.assertEqual(st["recent"], [
            {"id": self.oid, "retailer": "amazon", "order_number": ORDER, "channel": "online", "placed": "2024-09-08",
             "total": 60.88, "details": 1, "items": 4, "charges": 1, "matched": 1},
            {"id": "target:5555", "retailer": "target", "order_number": "5555", "channel": "store", "placed": "2024-09-05",
             "total": 12.49, "details": 0, "items": 0, "charges": 1, "matched": 0}])
        recent = (freeze_today(self) - timedelta(days=20)).isoformat()
        store.save_charge(self.c, "target|7777", store.save_order(self.c, "target", "7777"), recent, -5.0, None)
        self.assertEqual([retail.unmatched_count(self.c), retail.unmatched_count(self.c, "target"),
                          retail.unmatched_count(self.c, "amazon")], [1, 1, 0])
        self.assertEqual(retail.status(self.c)["recent"][0]["id"], "target:7777")   # no date yet: first
