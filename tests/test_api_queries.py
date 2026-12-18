"""The pages that list things (Accounts, Recurring, the app's state) ask the database a fixed number of questions, not
a few more for every account or item; and they answer as pinned in tests/fixtures/api_queries_golden.json, the answers
they gave when they asked row by row, for the data ListPageTests seeds. A change meant to change an answer rewrites the
file:

    RUNWAY_WRITE_GOLDEN=1 python -m unittest tests.test_api_queries
"""
import json
import os
from datetime import timedelta
from unittest import mock

from sqlalchemy import event, insert

from runway.domain import demo, recurring, statements
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.storage.models import (Account, CardStatement, Override, PlaidAccount, PlaidItem, Recurring,
                                   RecurringDismissed, Transaction)
from runway.server import routes
from runway.server.api import accounts, recurring as api_recurring, state
from tests.shared import TODAY, DbCase, freeze_today

GOLDEN = os.path.join(os.path.dirname(__file__), "fixtures", "api_queries_golden.json")

# (date.today() is frozen at shared.TODAY in each test's setUp: the handlers read the clock too)



class Queries:
    """Counts the statements a connection runs."""

    def __init__(self, conn):
        self.n = 0
        event.listen(conn.sa, "before_cursor_execute", self.count)
        self.conn = conn

    def count(self, *_a):
        self.n += 1

    def of(self, fn) -> int:
        before = self.n
        fn()
        return self.n - before


class ListPageTests(DbCase):
    def setUp(self):
        super().setUp()
        freeze_today(self)
        demo.seed(self.c, TODAY)
        self.cards = 0
        self.add(3)

    def add(self, n: int) -> None:
        """n more of everything a list page has a row for: cards (from Plaid, with statements, and entered by hand, with
        a payment plan), and recurring items with payments, a skipped date and a dismissed miss."""
        c = self.c
        for _ in range(n):
            i = self.cards = self.cards + 1
            item, pa = f"item-{i}", f"pa-{i}"
            c.execute(insert(PlaidItem).values(item_id=item, access_token="x", institution_name=f"Card Bank {i}",
                                               products="transactions,liabilities"))
            c.execute(insert(PlaidAccount).values(plaid_account_id=pa, item_id=item, mask=f"{1000 + i}"))
            c.execute(insert(CardStatement).values(plaid_account_id=pa, item_id=item, purchase_apr=20 + i,
                                                   last_statement_date=(TODAY - timedelta(days=10)).isoformat(),
                                                   next_due_date=(TODAY + timedelta(days=15)).isoformat(),
                                                   last_statement_balance=100.0 * i, minimum_payment=25))
            c.execute(insert(Account).values(id=f"plaid-card-{i}", name=f"Plaid Card {i}", kind="credit", balance=-50.0 * i,
                                             plaid_account_id=pa, provider="plaid"))
            db.set_setting(c, sk.plaid_stmt_note(item), f"note {i}")
            c.execute(insert(Account).values(id=f"hand-card-{i}", name=f"Hand Card {i}", kind="credit", balance=-20.0 * i))
            statements.add(c, f"hand-card-{i}", {"statement_date": (TODAY - timedelta(days=5 + i)).isoformat(),
                                                 "due_date": (TODAY + timedelta(days=20)).isoformat(), "balance": 80 + i})
            db.set_setting(c, sk.card_pay_mode(f"hand-card-{i}"), "fixed")
            db.set_setting(c, sk.card_pay_amount(f"hand-card-{i}"), str(40 + i))
            db.set_setting(c, sk.card_apr(f"plaid-card-{i}"), "19.9")
            rid = c.execute(insert(Recurring).values(name=f"Club {i}", account_id=f"hand-card-{i}", amount=-9.0 - i,
                                                     frequency="monthly", anchor_date=(TODAY - timedelta(days=95)).isoformat(),
                                                     match=f"club {i}")).lastrowid
            for k in range(3):
                c.execute(insert(Transaction).values(id=f"hand-card-{i}|club-{k}", account_id=f"hand-card-{i}",
                                                     posted=(TODAY - timedelta(days=95 - 30 * k)).isoformat(), amount=-9.0 - i,
                                                     payee=f"Club {i}", recurring_id=rid, pending=0))
            c.execute(insert(Override).values(key=f"rec:{rid}:{(TODAY + timedelta(days=30)).isoformat()}", amount=0))
            c.execute(insert(RecurringDismissed).values(key=f"rec:{rid}:{(TODAY - timedelta(days=35)).isoformat()}"))

    STATE_SETTINGS = ((sk.SIMPLEFIN_ACCESS_URL, "https://u:p@bridge.example/simplefin"), (sk.FINNHUB_API_KEY, "fh-x"),
                      (sk.HORIZON_DAYS, "120"), (sk.FORECAST_CUSHION, "750"), (sk.AUTO_AI_ON_SYNC, "0"),
                      (sk.LAST_SYNC_WARNINGS, '["Bank: hello"]'), (sk.LAST_SIMPLEFIN_WARNINGS, '["Bank: hello"]'),
                      (sk.PRIMARY_ACCOUNT, "demo-checking"), (sk.OLLAMA_URL, "http://localhost:11434"),
                      (sk.OLLAMA_MODEL, "some-model"), (sk.LAST_BACKUP, "2026-09-01T10:00:00+00:00"))   # (an offset: a bare time is read in the host's zone)

    def answers(self) -> dict:
        """What the list pages answer now, as JSON (key order kept: it's the order the page reads)."""
        for k, v in self.STATE_SETTINGS:
            db.set_setting(self.c, k, v)
        now = state.api_state(self.c, {}, {})
        self.assertEqual((now["simplefin"], now["ai_configured"], now["horizon_days"], now["auto_ai_on_sync"],
                          now["ollama_model"], now["finnhub_configured"]), (True, True, 120, False, "some-model", True))
        self.assertEqual(now["setup"]["primary"], True)
        self.assertEqual(state.api_state(self.c, {}, {}), now)
        now["database"] = "sqlite"    # (it names the engine the tests run on)
        # (missed_run is newer than the pinned answers: tests/test_recurring.py's MissedGroupTests check it)
        rec = [{k: v for k, v in it.items() if k != "missed_run"} for it in api_recurring.api_recurring(self.c, {}, {})]
        out = json.loads(json.dumps({"accounts": accounts.api_accounts(self.c, {}, {}), "recurring": rec,
                                     "missed": recurring.missed(self.c, TODAY), "state": now}, default=str))
        for a in out["accounts"]:
            for st in a.get("statements", []):
                st["entered_at"] = "(when it was entered)"    # the clock's, not the frozen day's
        out["state"]["last_log"]["at"] = "(when the sample data was made)"
        # (brands is keyed by account and built from a query with no ORDER BY: Postgres returns the rows in another order
        # than SQLite; what's pinned is each account's brand, not the order of the keys)
        out["state"]["brands"] = dict(sorted(out["state"]["brands"].items()))
        return out

    def test_the_pages_answer_as_pinned(self):
        got = self.answers()
        if os.environ.get("RUNWAY_WRITE_GOLDEN"):
            with open(GOLDEN, "w") as f:
                json.dump(got, f, indent=1)
                f.write("\n")
        with open(GOLDEN) as f:
            want = json.load(f)
        for page in want:
            with self.subTest(page=page):
                self.assertEqual(json.dumps(got[page]), json.dumps(want[page]))

    def test_the_number_of_queries_doesnt_grow_with_the_rows(self):
        q = Queries(self.c)
        pages = {"accounts": lambda: accounts.api_accounts(self.c, {}, {}),
                 "recurring": lambda: api_recurring.api_recurring(self.c, {}, {}),
                 "missed": lambda: recurring.missed(self.c, TODAY),
                 "state": lambda: state.api_state(self.c, {}, {})}
        few = {name: q.of(fn) for name, fn in pages.items()}
        self.add(6)
        many = {name: q.of(fn) for name, fn in pages.items()}
        self.assertEqual(many, few)


class SettingsTests(DbCase):
    def setUp(self):
        super().setUp()
        freeze_today(self)

    def test_get_settings_is_get_setting_for_each(self):
        db.set_setting(self.c, sk.HORIZON_DAYS, "45")
        db.set_setting(self.c, sk.FINNHUB_API_KEY, "fh-secret")
        db.set_setting(self.c, sk.LAST_LLM_ERROR, "")
        keys = [sk.HORIZON_DAYS, sk.FINNHUB_API_KEY, sk.LAST_LLM_ERROR, sk.PRIMARY_ACCOUNT]
        self.assertEqual(db.get_settings(self.c, keys), {k: db.get_setting(self.c, k) for k in keys})
        self.assertEqual(db.get_settings(self.c, keys)[sk.FINNHUB_API_KEY], "fh-secret")
        self.assertEqual(db.get_settings(self.c, []), {})

    def test_a_secret_counts_as_set_only_if_it_can_be_read(self):
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": "another-machines-key-abcdefghijklmnopqrstuvwxyz"}):
            db.set_setting(self.c, sk.REALIE_API_KEY, "realie-elsewhere")
            db.set_setting(self.c, sk.FINNHUB_API_KEY, "finnhub-elsewhere")
        db.set_setting(self.c, sk.SIMPLEFIN_ACCESS_URL, "https://u:p@bridge.example/simplefin")
        db.set_setting(self.c, sk.LOGODEV_TOKEN, "pk_readable_here")
        self.c.commit()
        with mock.patch("builtins.print"):
            got = routes.dispatch(routes.match("GET", "/api/state"), {}, {})
        self.assertEqual((got["finnhub_configured"], got["simplefin"], got["logodev_configured"],
                          got["realie_configured"], got["connected"]), (False, True, True, False, True))
