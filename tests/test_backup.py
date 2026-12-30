import gzip
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from sqlalchemy import func, insert, select, update
from sqlalchemy import inspect as sa_inspect

from runway.storage import backup, db, secretbox
from runway.domain import networth, notify
from runway import server
from runway.storage import settings_keys as sk
from runway.storage.models import (Account, AuthSession, Budget, Category, ChurnBalance, ChurnCard, ChurnCurrency, ChurnWish,
                                   DeletedCharge, Mailbox, MailboxPending, MonthBudget, NotifyLog, OAuthClient, OAuthGrant, OAuthToken,
                                   PlaidItem, Rule, Setting, Transaction)
from tests.shared import add_database, fetch, own_database, serve

db_session = db.session
# The browser extension's key, in settings until migration 0053 removed it.
EXTENSION_KEY = ["retail_token_hash", "retail_token_created", "retail_token_owner", "retail_token_used"]


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.a = own_database(self)
        self.dir = os.path.dirname(self.a)
        self.b = add_database(self, os.path.join(self.dir, "b.db"))

    def fill(self, path):
        c = db.connect(path)
        c.execute(insert(Account).values(id="chk", name="Checking", kind="checking", balance=1234.5))
        c.execute(insert(Transaction), [{"id": f"chk|{i}", "account_id": "chk", "posted": f"2026-09-{i + 1:02d}", "amount": -10.25 * i,
                                         "description": f"SHOP {i}", "payee": "Shop", "category": "Shopping"} for i in range(20)])
        c.execute(insert(Rule).values(match="shop", category="Shopping"))
        networth.save_asset(c, {"name": "House", "kind": "home", "value": 400000}, today=date(2026, 9, 1))
        db.set_setting(c, "finnhub_api_key", "sk-secret")
        c.execute(insert(AuthSession).values(token_hash="h", sub="s", created=0, expires=9e9))
        c.execute(insert(OAuthClient).values(id="rwc_x", name="App", redirect_uris="[]", auth_method="none", created=0))
        c.execute(insert(OAuthGrant).values(client_id="rwc_x", scope="read", resource="https://r/mcp", created=0))
        c.execute(insert(OAuthToken).values(token_hash="t", kind="access", grant_id=1, created=0, expires=9e9))
        c.commit()
        return c

    def test_round_trip(self):
        src = self.fill(self.a)
        raw = backup.dump(src)
        data = backup.load(raw)
        self.assertEqual(data["format"], "runway-backup")
        self.assertNotIn("auth_sessions", data["tables"])          # sessions don't travel
        for t in ("oauth_clients", "oauth_grants", "oauth_codes", "oauth_tokens", "oauth_consents"):
            self.assertNotIn(t, data["tables"])                    # nor assistants connected with OAuth
        dst = db.connect(self.b)
        dst.execute(insert(Account).values(id="old", name="Old stuff"))   # replaced, not merged
        counts = backup.restore(dst, data)
        dst.commit()
        self.assertEqual(counts["transactions"], 20)
        self.assertEqual([r[0] for r in dst.execute(select(Account.id))], ["chk"])
        self.assertEqual(dst.execute(select(func.sum(Transaction.amount))).fetchone()[0],
                         src.execute(select(func.sum(Transaction.amount))).fetchone()[0])
        self.assertEqual(db.get_setting(dst, "finnhub_api_key"), "sk-secret")
        # auto-numbered ids carry on after the restored ones
        dst.execute(insert(Rule).values(match="grocer", category="Groceries"))
        ids = [r[0] for r in dst.execute(select(Rule.id).order_by(Rule.id))]
        self.assertEqual(len(set(ids)), 2)
        src.close(); dst.close()

    def awkward(self, c):
        """Rows with values a restore must put back exactly as they were."""
        c.execute(insert(Account).values(id="a-card:1", name="Card ’ – − \"quoted\" 'single'", kind="credit", balance=-0.01,
                                         display_name="Ünïcödé 🐶 %s :name \\ back\nslash"))
        c.execute(insert(Account).values(id="z-chk", name="Checking", kind="checking", balance=123456789.123456, available=1e-9))
        c.execute(update(Account).where(Account.id == "a-card:1").values(pay_from="z-chk"))   # paid from one stored after it
        c.execute(insert(Transaction).values(id="a-card:1|1", account_id="a-card:1", posted="2026-02-29", amount=-0.1 - 0.2,
                                             description="Line one\nline two\ttab", payee="", notes="x" * 5000))
        c.execute(insert(Transaction).values(id="z-chk|1", account_id="z-chk", posted="2026-09-01", amount=1e12, description="%_LIKE_%",
                                             payee="O'Brien & Sons", category="Income", pending=1, bank_amount=-0.0))
        c.execute(update(Category).where(Category.name == "Groceries").values(pay_with="a-card:1", icon="🛒", color="#aabbcc"))
        c.execute(insert(Budget).values(category="Groceries", amount=0.005, rollover_from="2026-01"))
        c.execute(insert(Rule).values(match="o'brien", category="Income", account_id="z-chk", split='[{"category": "Income", "percent": 100}]'))
        db.set_setting(c, "finnhub_api_key", "sk-secret ’ 🐶")
        db.set_setting(c, sk.card_apr("a-card:1"), "24.99")

    def rows_of(self, c):
        return {t: sorted(map(tuple, p["rows"]), key=repr) for t, p in backup.export(c)["tables"].items()}

    def test_round_trip_keeps_awkward_values(self):
        src = db.connect(self.a)
        self.awkward(src)
        src.execute(insert(DeletedCharge).values(id="a-card:1|2", account_id="a-card:1", posted="2026-02-28", amount=-0.1 - 0.2,
                                                 category="Café ’ 🐶"))
        src.commit()
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], backup.head())   # made at this version's revision: restored as it is
        data["tables"]["accounts"]["rows"].sort(key=lambda r: r[0])   # the card before the account it's paid from
        dst = db.connect(self.b)
        backup.restore(dst, data)
        dst.commit()
        self.assertEqual(self.rows_of(dst), self.rows_of(src))
        src.close(); dst.close()

    def test_a_budgets_own_months_travel(self):
        src = db.connect(self.a)
        src.execute(insert(Budget), [{"category": "Groceries", "amount": 600.0}, {"category": "Shopping", "amount": 300.0}])
        src.execute(insert(MonthBudget), [{"category": "Shopping", "month": "2026-12", "amount": 450.0},
                                          {"category": "Shopping", "month": "2026-07", "amount": 0.0},      # budgets nothing that month
                                          {"category": "Groceries", "month": "2026-12", "amount": 12.34}])  # cents
        src.commit()
        mine = sorted(map(tuple, src.execute(select(MonthBudget.category, MonthBudget.month, MonthBudget.amount))))
        data = backup.load(backup.dump(src))
        self.assertEqual(sorted(map(tuple, data["tables"]["budget_months"]["rows"])), mine)   # it is in the file
        dst = db.connect(self.b)
        dst.execute(insert(Budget).values(category="Old", amount=1.0))   # replaced, not merged
        dst.execute(insert(MonthBudget).values(category="Old", month="2026-01", amount=5.0))
        backup.restore(dst, data)
        dst.commit()
        self.assertEqual(sorted(map(tuple, dst.execute(select(MonthBudget.category, MonthBudget.month, MonthBudget.amount)))), mine)
        self.assertEqual(len(mine), 3)
        src.close(); dst.close()

    def test_an_older_backup_round_trips_through_the_migrations(self):
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0039")   # the schema before foreign keys
        src = db.connect(self.a)
        self.awkward(src)
        src.commit()
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0039")
        dst = db.connect(self.b)
        backup.restore(dst, data)
        dst.commit()
        then, now = backup.export(src)["tables"], backup.export(dst)["tables"]
        def rows(p, cols):   # a table's rows, in these of its columns
            at = [p["columns"].index(c) for c in cols]
            return sorted((tuple(r[i] for i in at) for r in p["rows"]), key=repr)
        self.assertEqual({t: rows(now[t], p["columns"]) for t, p in then.items()},
                         {t: rows(p, p["columns"]) for t, p in then.items()})
        added = {(t, c) for t, p in now.items() if t in then for c in p["columns"] if c not in then[t]["columns"]}
        self.assertEqual(added, {("recurring", "category"), ("retail_orders", "read_note"), ("transactions", "channel")})
        self.assertEqual({v for t, c in added for (v,) in rows(now[t], [c])}, {None})   # columns added since: empty
        self.assertEqual({t: rows(p, p["columns"]) for t, p in now.items() if t not in then},
                         {"budget_months": [], "deleted_charges": [], "mailboxes": [], "receipt_lookups": []})   # tables added since: empty
        if db.using_postgres():   # the database it was brought up to date in is gone, never committed
            self.assertEqual(dst.sa.exec_driver_sql("SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'runway_restore_%%'").scalar(), 0)
        src.close(); dst.close()

    def test_an_older_backup_gets_what_the_migrations_since_change(self):
        # Made at 0031: 0032 shortens the bank's payees, 0036 moves a budget's card to its category, 0040 drops a
        # transaction whose account is gone. Restored here, the backup's data is changed just the same.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0031")
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('chk', 'Checking', 'checking'), ('cc', 'Visa', 'credit')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount, description, payee) VALUES "
                              "('chk|1', 'chk', '2026-09-01', -35.91, 'DIRECT DEBIT TARGET DEBIT CACH TRAN (Cash)', 'Target Cach Tran Cash'), "
                              "('gone|1', 'gone', '2026-09-01', -5, 'CAFE', 'Cafe')")
            c.exec_driver_sql("INSERT INTO budgets(category, amount, pay_with) VALUES ('Groceries', 500, 'cc')")
        src = db.connect(self.a)
        data = backup.load(backup.dump(src))
        self.assertEqual((data["revision"], backup.warning(data)), ("0031", None))
        self.assertNotIn("pay_with", data["tables"]["categories"]["columns"])
        dst = db.connect(self.b)
        counts = backup.restore(dst, data)
        dst.commit()
        self.assertEqual(counts["transactions"], 1)
        self.assertEqual(dict(dst.execute(select(Transaction.id, Transaction.payee)).fetchall()), {"chk|1": "Target"})
        self.assertEqual(dst.execute(select(Category.pay_with).where(Category.name == "Groceries")).scalar(), "cc")
        self.assertEqual(dst.execute(select(Budget.amount)).scalar(), 500)
        # The backup is the copy: restoring it doesn't save one of it (0040 does for a database it changes).
        self.assertFalse([f for f in os.listdir(self.dir) if f.startswith("runway-before-migration")])
        src.close(); dst.close()

    def test_an_older_backup_doesnt_bring_back_an_extension_key_past_its_90_days(self):
        # Made at 0047, when the browser extension's key ended 90 days after it was made: restored after 0048, a key
        # that had passed them stays gone (it had stopped working), as on an update; nothing else in the settings changes.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0047")
        src = db.connect(self.a)
        old = (datetime.now() - timedelta(days=91)).isoformat(timespec="seconds")
        for key, value in (("retail_token_hash", "0" * 64), ("retail_token_created", old),
                           ("retail_token_owner", '{"sub": "u1", "email": null}'), ("retail_token_used", old),
                           ("retail_last_amazon", "2026-01-01")):
            db.set_setting(src, key, value)
        src.commit()
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0047")
        dst = db.connect(self.b)
        backup.restore(dst, data)
        dst.commit()
        self.assertEqual(db.get_settings(dst, EXTENSION_KEY), dict.fromkeys(EXTENSION_KEY))
        self.assertEqual(db.get_setting(dst, "retail_last_amazon"), "2026-01-01")
        src.close(); dst.close()

    def test_a_backup_from_when_there_was_a_browser_extension_restores_without_its_key_or_notifications(self):
        # Made at 0052 with a working extension key (made yesterday, with an owner) and its "sign in to the store"
        # notifications: restored after 0053 the key doesn't come back to life, the notifications log keeps the rest, and
        # which imports the iPhone app did stays as it was.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0052")
        src = db.connect(self.a)
        made = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        for key, value in (("retail_token_hash", "0" * 64), ("retail_token_created", made),
                           ("retail_token_owner", '{"sub": "u1", "email": null}'), ("retail_token_used", made),
                           ("retail_last_amazon", "2026-12-01T09:00:00"), ("retail_last_via_amazon", "app"),
                           ("retail_last_target", "2026-11-20T09:00:00"),
                           ("notify_prefs:u1", '{"card_due": false, "ext_signin": false}')):
            db.set_setting(src, key, value)
        src.execute(insert(NotifyLog), [{"key": "extsignin:amazon", "sent": 1.0, "title": "Sign in to Amazon for Runway"},
                                        {"key": "@0123456789abcdef:extsignin:carta:resumed", "sent": 2.0,
                                         "title": "Sign in to Carta for Runway"},
                                        {"key": "@0123456789abcdef:card:visa:2026-12-15", "sent": 3.0, "title": "Visa payment due"}])
        src.commit()
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0052")
        dst = db.connect(self.b)
        backup.restore(dst, data)
        dst.commit()
        self.assertEqual(db.get_settings(dst, EXTENSION_KEY), dict.fromkeys(EXTENSION_KEY))
        self.assertEqual(db.get_settings(dst, ["retail_last_amazon", "retail_last_via_amazon", "retail_last_target",
                                               "retail_last_via_target"]),
                         {"retail_last_amazon": "2026-12-01T09:00:00", "retail_last_via_amazon": "app",
                          "retail_last_target": "2026-11-20T09:00:00", "retail_last_via_target": None})
        self.assertEqual(dst.execute(select(NotifyLog.key)).scalars(), ["@0123456789abcdef:card:visa:2026-12-15"])
        self.assertNotIn("ext_signin", notify.prefs(dst, "u1"))   # left in the saved choices, and not read
        self.assertFalse(notify.prefs(dst, "u1")["card_due"])
        src.close(); dst.close()

    def test_a_backup_holding_the_browser_extensions_carta_error_restores_without_it(self):
        # Made at 0057 with the Carta error the browser extension left (it names the extension's place in Settings):
        # restored after 0058 it doesn't come back, while one Runway for iPhone's own read saved does, and when Carta was
        # last read, what read it and what was read stay as they were.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0057")
        src = db.connect(self.a)
        kept = {sk.CARTA_WEB_LAST: "2026-11-02", sk.CARTA_WEB_LAST_VIA: "app",
                sk.CARTA_WEB_CAPTURE: '[{"url": "https://app.carta.com/api/me/", "data": {}}]'}
        for key, value in kept.items():
            db.set_setting(src, key, value)
        none_found = "Runway didn't find any grants in what it read from Carta. Download what it read "
        extensions = none_found + "(Settings -> Connections -> Browser extension -> Carta) so the reading can be fixed."
        apps = none_found + "(Settings → Services → Store imports → Carta) so the reading can be fixed."
        for error, restored in ((extensions, None), (apps, apps)):
            db.set_setting(src, sk.CARTA_WEB_LAST_ERROR, error)
            src.commit()
            data = backup.load(backup.dump(src))
            self.assertEqual(data["revision"], "0057")
            dst = db.connect(self.b)
            backup.restore(dst, data)
            dst.commit()
            self.assertEqual(db.get_settings(dst, [*kept, sk.CARTA_WEB_LAST_ERROR]), {**kept, sk.CARTA_WEB_LAST_ERROR: restored})
            dst.close()
        src.close()

    def test_a_backup_from_when_plaid_was_asked_to_refresh_restores_without_it(self):
        # Made at 0049, with a connection's refresh switch (0047) and the last refresh's time: restored after 0050, the
        # connection and the daily sync's own time come back, the refresh's columns and setting don't.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0049")
            c.exec_driver_sql("INSERT INTO plaid_items(item_id, access_token, institution_name, products, refresh, "
                              "refresh_failures, refresh_paused, refresh_paused_at) VALUES "
                              "('item-1', 'access-1', 'Bank', 'transactions', 1, 3, 'Plaid: no (X)', '2026-09-01 10:30:00')")
            c.exec_driver_sql("INSERT INTO settings(key, value) VALUES ('last_plaid_refresh', '2026-09-25T06:30:00'), "
                              "('last_plaid_bank_sync', '2026-09-25T07:00:00')")
        src = db.connect(self.a)
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0049")
        self.assertIn("refresh_paused", data["tables"]["plaid_items"]["columns"])
        dst = db.connect(self.b)
        backup.restore(dst, data)
        dst.commit()
        self.assertEqual(dst.execute(select(PlaidItem.item_id, PlaidItem.institution_name, PlaidItem.products)).fetchall(),
                         [("item-1", "Bank", "transactions")])
        self.assertEqual(db.get_setting(dst, sk.LAST_PLAID_BANK_SYNC), "2026-09-25T07:00:00")
        self.assertIsNone(db.get_setting(dst, "last_plaid_refresh"))
        src.close(); dst.close()

    def test_a_backup_with_app_locks_restores_without_them(self):
        # Made at 0050, before the app lock was removed, and holding app_locks rows (a lock on a sign-in that doesn't
        # travel, with its encrypted cache key share): restored after 0052, the data comes back and the locks don't.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0050")
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, email, created, expires) "
                              "VALUES ('h1', 'u1', 'me@example.com', 1, 2)")
            c.exec_driver_sql("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, unlocked_until, "
                              "created, key_share) VALUES ('dev_1', 'h1', 'Y3JlZA', 'a2V5', -7, 60, 5.5, 1, 'enc:v1:x')")
        src = self.fill(self.a)
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0050")
        self.assertNotIn("app_locks", data["tables"])   # a lock never travelled...
        data["tables"]["app_locks"] = {   # ... but a backup that holds one still restores
            "columns": ["id", "session", "credential_id", "public_key", "alg", "sign_count", "idle", "unlocked_at",
                        "unlocked_until", "created", "last_used", "key_share"],
            "rows": [["dev_1", "h1", "Y3JlZA", "a2V5", -7, 0, 60, None, 5.5, 1.0, None, "enc:v1:x"]]}
        self.assertEqual(backup.preview(data)["warning"], None)
        dst = db.connect(self.b)
        counts = backup.restore(dst, data)
        dst.commit()
        self.assertEqual(counts["transactions"], 20)
        self.assertEqual(dst.execute(select(Account.name)).scalar(), "Checking")
        with db.engine(self.b).connect() as c:
            self.assertNotIn("app_locks", sa_inspect(c).get_table_names())
        src.close(); dst.close()

    def test_a_backup_from_when_openrouter_was_an_ai_provider_restores_without_its_settings(self):
        # Made at 0055 on another machine (its key encrypted under that machine's secret key), with OpenRouter's key, the
        # provider and model settings and Churning's web search switch: restored after 0056 none of them comes back, the
        # key isn't named as one to enter again, and Ollama's address and model stay as they were.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0055")
        src = self.fill(self.a)
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": "another-machine-key-abcdefghijklmnopqrstuv"}):
            elsewhere = {"openrouter_api_key": secretbox.encrypt("sk-or-made-up"), sk.FINNHUB_API_KEY: secretbox.encrypt("fh-made-up")}
        src.execute(update(Setting).where(Setting.key == sk.FINNHUB_API_KEY).values(value=elsewhere[sk.FINNHUB_API_KEY]))
        src.execute(insert(Setting), [{"key": "openrouter_api_key", "value": elsewhere["openrouter_api_key"]},
                                      {"key": "ai_provider", "value": "ollama"}, {"key": "llm_model", "value": "some/model"},
                                      {"key": "card_ai_model", "value": "some/card-model"}, {"key": "churn_ai_web", "value": "0"},
                                      {"key": sk.OLLAMA_URL, "value": "http://localhost:11434"}, {"key": sk.OLLAMA_MODEL, "value": "qwen2.5"}])
        src.commit()
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0055")
        with mock.patch.object(db, "session", lambda p=None: db_session(p or self.b)):
            done = backup.restore_all(data, directory=self.dir)
            self.assertEqual((done["counts"]["transactions"], done["unreadable_secrets"]), (20, [sk.FINNHUB_API_KEY]))
            with db.session() as dst:
                gone = ("openrouter_api_key", "ai_provider", "llm_model", "card_ai_model", "churn_ai_web")
                self.assertEqual(dst.execute(select(Setting.key).where(Setting.key.in_(gone))).fetchall(), [])
                self.assertEqual(db.get_settings(dst, [sk.OLLAMA_URL, sk.OLLAMA_MODEL]),
                                 {sk.OLLAMA_URL: "http://localhost:11434", sk.OLLAMA_MODEL: "qwen2.5"})
        src.close()

    def test_a_backup_from_when_other_points_was_built_in_restores_to_the_banks_own_points(self):
        # Made at 0060, its cards, planned card and balances on the catch-all points currency: restored, 0061 has moved them,
        # and another issuer's card keeps it as a currency of your own.
        from alembic import command
        with db.engine(self.a).begin() as c:
            command.downgrade(db.alembic_config(c), "0060")
        src = self.fill(self.a)
        src.execute(insert(ChurnCard), [{"owner": owner, "issuer": issuer, "product": product, "opened_on": "2026-01-15", "currency": "points"}
                                        for owner, issuer, product in (("Alex", "bank_of_america", "Harbor"), ("Sam", "wells_fargo", "Prairie"),
                                                                       ("Sam", "us_bank", "Summit"))])
        src.execute(insert(ChurnWish).values(owner="Alex", issuer="wells_fargo", product="Meadow", currency="points"))
        src.execute(insert(ChurnBalance), [{"owner": "Alex", "currency": "points", "points": 41250.5, "as_of": "2026-08-30"},
                                           {"owner": "Sam", "currency": "points", "points": 900.0, "as_of": None}])
        src.execute(insert(ChurnCurrency).values(key="points", name="Other points", cents=1.25))
        src.commit()
        data = backup.load(backup.dump(src))
        self.assertEqual(data["revision"], "0060")
        dst = db.connect(self.b)
        backup.restore(dst, data)
        dst.commit()
        rows = lambda *cols: sorted(map(tuple, dst.execute(select(*cols))))
        self.assertEqual(rows(ChurnCard.product, ChurnCard.currency), [("Harbor", "bofa"), ("Prairie", "wf"), ("Summit", "points")])
        self.assertEqual(rows(ChurnWish.product, ChurnWish.currency), [("Meadow", "wf")])
        self.assertEqual(rows(ChurnBalance.owner, ChurnBalance.currency, ChurnBalance.points, ChurnBalance.as_of),
                         [("Alex", "bofa", 41250.5, "2026-08-30"), ("Sam", "points", 900.0, None)])
        self.assertEqual(rows(ChurnCurrency.key, ChurnCurrency.name, ChurnCurrency.cents),
                         [("bofa", "Bank of America points", 1.25), ("points", "Other points", 1.25), ("wf", "Wells Fargo Rewards", 1.25)])
        src.close(); dst.close()

    def test_a_backup_from_before_backups_recorded_their_revision(self):
        # Restored as it is (the migrations it may predate don't run), then the ones since run, with a warning.
        src = self.fill(self.a)
        data = backup.load(backup.dump(src))
        del data["revision"]
        t = data["tables"]["accounts"]
        t["columns"].append("daily_spend")                       # as it had then (0038 dropped it)
        for r in t["rows"]:
            r.append(1)
        data["tables"]["transactions"]["rows"].append(["gone|1", "gone", "2026-09-01", -5.0] + [None] * (len(data["tables"]["transactions"]["columns"]) - 4))
        self.assertEqual(backup.preview(data)["warning"], backup.OLD_BACKUP)
        dst = db.connect(self.b)
        counts = backup.restore(dst, data)
        dst.commit()
        self.assertEqual(counts["transactions"], 20)              # the one whose account isn't there is left out
        self.assertEqual(dst.execute(select(Account.name)).scalar(), "Checking")
        self.assertEqual(db.get_setting(dst, "finnhub_api_key"), "sk-secret")
        src.close(); dst.close()

    def test_an_unversioned_backups_plaid_connections_get_their_sides_once(self):
        # Without a revision: one made before 0037 gets it (an investment-only connection's sync time and error move to
        # inv_*); one made after already has them, and running 0037 over it again would wipe them.
        src = self.fill(self.a)
        src.execute(insert(PlaidItem).values(item_id="inv", access_token="t", products="investments", inv_last_sync="2026-09-01 10:00:00",
                                             inv_error="ITEM_LOGIN_REQUIRED"))
        src.commit()
        after = backup.load(backup.dump(src))
        del after["revision"]
        before = json.loads(json.dumps(after))
        items = before["tables"]["plaid_items"]
        c = items["columns"]
        for r in items["rows"]:   # as 0036 had it: one error and time per connection
            r[c.index("last_sync")], r[c.index("error")] = r[c.index("inv_last_sync")], r[c.index("inv_error")]
        keep = [i for i, name in enumerate(c) if name not in ("inv_last_sync", "inv_error")]
        items["columns"] = [c[i] for i in keep]
        items["rows"] = [[r[i] for i in keep] for r in items["rows"]]
        self.assertEqual((backup.unversioned(before), backup.unversioned(after)), ("0036", "0037"))
        for data in (before, after):
            with self.subTest(at=backup.unversioned(data)):
                dst = db.connect(self.b)
                backup.restore(dst, data)
                dst.commit()
                self.assertEqual(tuple(dst.execute(select(PlaidItem.last_sync, PlaidItem.error, PlaidItem.inv_last_sync,
                                                          PlaidItem.inv_error)).fetchone()),
                                 (None, None, "2026-09-01 10:00:00", "ITEM_LOGIN_REQUIRED"))
                dst.close()
        src.close()

    def test_rows_referring_to_what_the_backup_doesnt_have(self):
        # A database changed by hand (SQLite's own shell doesn't enforce foreign keys) can have them: left out, or let go.
        src = self.fill(self.a)
        data = backup.load(backup.dump(src))
        tx = data["tables"]["transactions"]
        tx["rows"].append(["nobody|1", "nobody", "2026-09-01", -5.0] + [None] * (len(tx["columns"]) - 4))
        cats = data["tables"]["categories"]
        i = cats["columns"].index("pay_with")
        cats["rows"][0][i] = "nobody"
        dst = db.connect(self.b)
        self.assertEqual(backup.restore(dst, data)["transactions"], 20)
        dst.commit()
        self.assertIsNone(dst.execute(select(Category.pay_with).where(Category.name == cats["rows"][0][0])).scalar())
        src.close(); dst.close()

    def test_a_backup_from_a_newer_version_is_refused(self):
        src = self.fill(self.a)
        data = backup.load(backup.dump(src))
        for change in ({"revision": "0999"}, {"version": backup.VERSION + 1}):
            with self.subTest(change=change):
                newer = {**data, **change}
                with self.assertRaisesRegex(ValueError, "newer version of Runway"):
                    backup.load(gzip.compress(json.dumps(newer).encode()))
        dst = db.connect(self.b)
        dst.execute(insert(Account).values(id="kept", name="Kept"))
        with self.assertRaisesRegex(ValueError, "newer version of Runway"):
            backup.restore(dst, {**data, "revision": "0999"})
        self.assertEqual([r[0] for r in dst.execute(select(Account.id))], ["kept"])   # nothing touched
        for bad in (5, ["0040"]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "isn't a Runway backup"):
                backup.load(json.dumps({**data, "revision": bad}).encode())
        src.close(); dst.close()

    def test_rejects_other_files(self):
        for raw in (b"hello", gzip.compress(b'{"format": "something-else"}'), json.dumps({"format": "runway-backup", "version": 99, "tables": {}}).encode()):
            with self.assertRaises(ValueError):
                backup.load(raw)

    def test_backup_from_older_version_with_missing_columns(self):
        src = self.fill(self.a)
        data = backup.load(backup.dump(src))
        t = data["tables"]["accounts"]
        drop = t["columns"].index("logo")                        # pretend an older version didn't have it
        t["columns"].pop(drop)
        t["rows"] = [r[:drop] + r[drop + 1:] for r in t["rows"]]
        t["columns"].append("column_from_the_future"); [r.append(1) for r in t["rows"]]
        dst = db.connect(self.b)
        backup.restore(dst, data)
        self.assertEqual(dst.execute(select(Account.name)).fetchone()[0], "Checking")
        src.close(); dst.close()

    def test_a_backup_from_before_categories_had_cards_keeps_each_budgets_card(self):
        src = self.fill(self.a)
        src.execute(insert(Budget), [{"category": "Groceries", "amount": 500}, {"category": "Shopping", "amount": 100}])
        data = backup.load(backup.dump(src))
        b, c = data["tables"]["budgets"], data["tables"]["categories"]
        b["columns"].append("pay_with")   # as 0034 and earlier had it: on the budget, not the category
        for r in b["rows"]:
            r.append("chk" if r[b["columns"].index("category")] == "Groceries" else None)
        drop = c["columns"].index("pay_with")
        c["columns"].pop(drop)
        c["rows"] = [r[:drop] + r[drop + 1:] for r in c["rows"]]
        del data["revision"]                # and from before backups said which revision they were made at
        self.assertEqual(backup.warning(data), backup.OLD_BACKUP)
        dst = db.connect(self.b)
        backup.restore(dst, data)
        self.assertEqual(dict(dst.execute(select(Category.name, Category.pay_with).where(Category.pay_with.is_not(None))).fetchall()),
                         {"Groceries": "chk"})
        src.close(); dst.close()

    def test_a_column_only_the_database_has_travels(self):
        src = self.fill(self.a)
        src.sa.exec_driver_sql("ALTER TABLE accounts ADD COLUMN legacy_note TEXT")   # not in the schema: SQL on the raw connection
        src.sa.exec_driver_sql("UPDATE accounts SET legacy_note='kept'")
        data = backup.load(backup.dump(src))
        self.assertIn("legacy_note", data["tables"]["accounts"]["columns"])
        dst = db.connect(self.b)
        dst.sa.exec_driver_sql("ALTER TABLE accounts ADD COLUMN legacy_note TEXT")
        backup.restore(dst, data)
        self.assertEqual(dst.sa.exec_driver_sql("SELECT name, legacy_note FROM accounts").fetchall(), [("Checking", "kept")])
        src.close(); dst.close()

    def test_restore_all_holds_off_syncs(self):
        lock = threading.Lock()
        with mock.patch.object(db, "session", lambda p=None: db_session(p or self.b)):
            data = backup.load(backup.dump(self.fill(self.a)))
            with lock, self.assertRaises(backup.Busy):
                backup.restore_all(data, locks=(threading.Lock(), lock), directory=self.dir)
            with db.session() as c:
                self.assertEqual(c.execute(select(func.count()).select_from(Transaction)).scalar(), 0)   # nothing restored
            done = backup.restore_all(data, locks=(lock,), directory=self.dir)
            self.assertFalse(lock.locked())
            self.assertEqual((done["counts"]["transactions"], done["safety_copy"], done["unreadable_secrets"], done["warning"]),
                             (20, None, [], None))   # nothing was here to keep a copy of

    def test_every_secret_has_a_label(self):
        self.assertEqual(set(backup.SECRET_LABELS), set(sk.SECRETS))
        self.assertEqual(backup.unreadable_summary([sk.PLAID_SECRET, "plaid:abc"]), "Plaid secret, 1 Plaid connection")
        self.assertEqual(backup.unreadable_summary([sk.GOOGLE_CLIENT_SECRET, "mailbox:3"]), "Google client secret, 1 Gmail mailbox")
        self.assertEqual(backup.unreadable_summary(["mailbox:3", "mailbox:4", "plaid:abc"]), "1 Plaid connection, 2 Gmail mailboxes")
        self.assertEqual(backup.unreadable_summary([]), "")

    def test_a_gmail_mailbox_travels_encrypted_and_under_another_key_is_named_unreadable(self):
        src = db.connect(self.a)
        db.set_setting(src, sk.GOOGLE_CLIENT_ID, "google-client.example")
        db.set_setting(src, sk.GOOGLE_CLIENT_SECRET, "canary-client-secret")
        src.execute(insert(Mailbox).values(address="sample@example.com", token=secretbox.encrypt("canary-refresh-token"),
                                           status="connected", created=1.0))
        src.execute(insert(MailboxPending).values(state="s", started_by="local", verifier="canary-verifier", created=1.0,
                                                  redirect_uri="http://localhost:8765/api/mailboxes/callback"))
        src.commit()
        [mailbox_id] = src.execute(select(Mailbox.id)).scalars()
        raw = backup.dump(src)
        for secret in (b"canary-refresh-token", b"canary-client-secret", b"canary-verifier"):
            self.assertNotIn(secret, gzip.decompress(raw))
        data = backup.load(raw)
        self.assertNotIn("mailbox_pending", data["tables"])          # a connection in progress at Google doesn't travel
        table = data["tables"]["mailboxes"]
        [row] = table["rows"]
        token = row[table["columns"].index("token")]
        self.assertTrue(token.startswith(secretbox.PREFIX))
        with db.session(self.b) as dst:                                # the same key: it reads as before
            backup.restore(dst, data)
            self.assertEqual(backup.unreadable_secrets(dst), [])
            self.assertEqual(secretbox.decrypt(dst.execute(select(Mailbox.token)).scalar()), "canary-refresh-token")
            self.assertEqual(dst.execute(select(Mailbox.address)).scalar(), "sample@example.com")
        elsewhere = add_database(self, os.path.join(self.dir, "elsewhere.db"))
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": "another-machine-key-abcdefghijklmnopqrstuv"}):
            with db.session(elsewhere) as other:
                backup.restore(other, data)
                unreadable = backup.unreadable_secrets(other)
                self.assertEqual(unreadable, [sk.GOOGLE_CLIENT_SECRET, f"mailbox:{mailbox_id}"])
                self.assertEqual(backup.unreadable_summary(unreadable), "Google client secret, 1 Gmail mailbox")
                self.assertNotIn("sample@example.com", backup.unreadable_summary(unreadable))
                with mock.patch.dict(os.environ, {"GOOGLE_CLIENT_SECRET": "set-elsewhere"}):   # its saved copy isn't used
                    self.assertEqual(backup.unreadable_secrets(other), [f"mailbox:{mailbox_id}"])
        src.close()

    def test_preview_says_what_a_backup_holds(self):
        src = self.fill(self.a)
        src.execute(insert(Budget).values(category="Shopping", amount=200))
        src.commit()
        data = backup.load(backup.dump(src))
        data["tables"]["table_from_the_future"] = {"columns": ["x"], "rows": [[1], [2]]}   # not counted: it isn't restored
        p = backup.preview(data)
        self.assertEqual((p["source"], p["version"]), ("postgres" if db.using_postgres() else "sqlite", backup.VERSION))
        self.assertEqual((p["revision"], p["warning"]), (backup.head(), None))
        self.assertEqual(p["created"], data["created"])
        self.assertEqual({k: p["counts"][k] for k in backup.SUMMARY}, {"accounts": 1, "transactions": 20, "recurring": 0, "budgets": 1})
        self.assertEqual(p["counts"]["total"], sum(len(t["rows"]) for n, t in data["tables"].items() if n != "table_from_the_future"))
        self.assertEqual(backup.counts(src), p["counts"])                    # the live database, counted the same way
        self.assertEqual(backup.counts(db.connect(self.b))["transactions"], 0)
        src.close()

    def test_safety_copy_keeps_what_was_here(self):
        out = os.path.join(self.dir, "copies")
        os.mkdir(out)
        empty = db.connect(self.b)
        self.assertIsNone(backup.safety_copy(empty, out))                    # nothing to keep
        self.assertEqual(os.listdir(out), [])
        src = self.fill(self.a)
        path = backup.safety_copy(src, out)
        assert path is not None
        self.assertEqual(os.path.dirname(path), out)
        self.assertRegex(os.path.basename(path), r"^runway-before-restore-\d{4}-\d\d-\d\d-\d{6}\.json\.gz$")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)         # it holds bank access: private
        with open(path, "rb") as f:
            kept = backup.load(f.read())
        self.assertEqual(len(kept["tables"]["transactions"]["rows"]), 20)
        backup.restore(empty, kept)                                          # and it restores like any backup
        self.assertEqual(empty.execute(select(func.count()).select_from(Transaction)).fetchone()[0], 20)
        src.close(); empty.close()


class BackupServerTests(unittest.TestCase):
    """POST /api/backup/inspect, and the copy POST /api/restore keeps of what it replaces. A restore replaces the whole
    database, so the test has one of its own: on Postgres, restoring the shared one reset its tables' ids under the
    other modules' tests (test_mcp got a grant id that was already taken)."""
    HEADERS = {"X-Runway": "1", "Content-Type": "application/octet-stream"}

    def setUp(self):
        self.data = os.path.dirname(own_database(self))   # RUNWAY_DATA, where the safety copy goes
        self.base = serve(self, server.Server)

    def post(self, path, body):
        status, _, raw = fetch(self.base, "POST", path, body, self.HEADERS, timeout=10)
        return status, json.loads(raw)

    def get(self, path, method="GET"):
        status, _, raw = fetch(self.base, method, path, timeout=10)
        return status, raw

    def test_downloading_a_backup_records_when(self):
        self.assertIsNone(json.loads(self.get("/api/state")[1])["last_backup"])   # never downloaded
        self.assertEqual(self.get("/api/backup", "HEAD")[0], 200)
        self.assertIsNone(json.loads(self.get("/api/state")[1])["last_backup"])   # a HEAD isn't a download
        before = datetime.now().replace(microsecond=0)
        code, raw = self.get("/api/backup")
        self.assertEqual(code, 200)
        self.assertIn("tables", backup.load(raw))
        stamp = None
        for _ in range(50):   # recorded once the file has been sent, so just after the client has it
            with db.session() as c:
                stamp = db.get_setting(c, sk.LAST_BACKUP)
            if stamp:
                break
            time.sleep(0.05)
        self.assertLessEqual(before, datetime.fromisoformat(stamp))           # the machine's local time, no offset stored
        got = json.loads(self.get("/api/state")[1])["last_backup"]
        self.assertTrue(got.startswith(stamp))                                 # sent with its UTC offset
        self.assertEqual(datetime.fromisoformat(got).replace(tzinfo=None), datetime.fromisoformat(stamp))

    def test_inspect_then_restore_keeps_a_copy(self):
        with db.session() as c:
            c.execute(insert(Account).values(id="test:bk", name="Checking", kind="checking", balance=10))
            c.execute(insert(Transaction).values(id="test:bk|1", account_id="test:bk", posted="2026-09-01", amount=-5,
                                                 description="COFFEE"))
        with db.session() as c:
            raw, here = backup.dump(c), backup.counts(c)
        code, got = self.post("/api/backup/inspect", raw)
        self.assertEqual(code, 200)
        self.assertEqual(got["counts"], here)                                # this backup is of what's here
        self.assertEqual(got["current"], here)
        self.assertIn(got["database"], ("sqlite", "postgres"))
        self.assertEqual(self.post("/api/backup/inspect", b"hello"), (400, {"error": "That file isn't a Runway backup."}))
        self.assertFalse([f for f in os.listdir(self.data) if f.startswith("runway-before-restore-")])   # inspecting changes nothing

        code, got = self.post("/api/restore", raw)
        self.assertEqual(code, 200)
        path = got["safety_copy"]
        self.assertEqual(os.path.dirname(path), self.data)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path, "rb") as f:
            self.assertEqual(backup.preview(backup.load(f.read()))["counts"], here)
        self.assertIsNone(got["warning"])

    def test_restoring_a_backup_from_before_revisions_warns(self):
        with db.session() as c:
            c.execute(insert(Account).values(id="test:old", name="Checking", kind="checking", balance=10))
            data = backup.export(c)
        del data["revision"]
        raw = gzip.compress(json.dumps(data, default=str).encode())
        code, got = self.post("/api/backup/inspect", raw)
        self.assertEqual((code, got["warning"]), (200, backup.OLD_BACKUP))   # said before you restore it
        code, got = self.post("/api/restore", raw)
        self.assertEqual((code, got["warning"], got["accounts"]), (200, backup.OLD_BACKUP, 1))


class RestoreCommandTests(unittest.TestCase):
    """python run.py restore: the same restore as the web's (a copy first, what can't be read, the warning)."""

    def run_py(self, data_dir, *args, stdin=None):
        env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}   # a SQLite database of its own
        env.update(RUNWAY_DATA=data_dir, RUNWAY_SECRET_KEY="k" * 40)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return subprocess.run([sys.executable, os.path.join(root, "run.py"), *args], env=env, input=stdin, capture_output=True,
                              text=True, timeout=120, cwd=root)

    def test_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "src"), os.path.join(tmp, "dst")
            os.mkdir(src); os.mkdir(dst)
            made = self.run_py(src, "demo")
            self.assertEqual(made.returncode, 0, made.stderr)
            out = os.path.join(tmp, "b.json.gz")
            self.assertEqual(self.run_py(src, "backup", out).returncode, 0)
            with open(out, "rb") as f:
                data = backup.load(f.read())
            del data["revision"]                                          # from before backups recorded it
            old = os.path.join(tmp, "old.json.gz")
            with open(old, "wb") as f:
                f.write(gzip.compress(json.dumps(data, default=str).encode()))

            r = self.run_py(dst, "restore", old, stdin="no\n")
            self.assertEqual(r.returncode, 1)
            self.assertIn("Nothing changed.", r.stderr)
            self.assertIn("Stop Runway first", r.stdout)
            self.assertIn(backup.OLD_BACKUP, r.stdout)                    # warned before asking

            r = self.run_py(dst, "restore", old, "--yes")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Restored", r.stdout)
            self.assertNotIn("A copy of what was here", r.stdout)        # an empty database: nothing to keep
            self.assertIn(f"Note: {backup.OLD_BACKUP}", r.stdout)

            r = self.run_py(dst, "restore", out, "--yes")                 # again, over what's there now
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("A copy of what was here before is at " + dst, r.stdout)
            self.assertNotIn("Note:", r.stdout)
            self.assertTrue([f for f in os.listdir(dst) if f.startswith("runway-before-restore-")])
            self.assertNotIn("can't be read", r.stdout)

            # Secrets this key can't read (made under another): named as Settings has them, Plaid's as a count, never
            # a connection's id.
            data["revision"] = backup.head()
            data["tables"]["settings"]["rows"] += [[sk.FINNHUB_API_KEY, "enc:v1:not-this-key"],
                                                   [sk.CARTA_ACCESS_TOKEN, "enc:v1:x"], [sk.CARTA_REFRESH_TOKEN, "enc:v1:y"]]
            items = data["tables"]["plaid_items"]
            for item_id in ("item-sekrit-1", "item-sekrit-2"):
                items["rows"].append([{"item_id": item_id, "access_token": "enc:v1:not-this-key"}.get(c) for c in items["columns"]])
            locked = os.path.join(tmp, "locked.json.gz")
            with open(locked, "wb") as f:
                f.write(gzip.compress(json.dumps(data, default=str).encode()))
            r = self.run_py(dst, "restore", locked, "--yes")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("These can't be read with this Runway's secret key: Finnhub API key, Carta sign-in, "
                          "2 Plaid connections.", r.stdout)
            self.assertNotIn("sekrit", r.stdout + r.stderr)
            self.assertNotIn(sk.FINNHUB_API_KEY, r.stdout)

            data["revision"] = "0999"
            with open(old, "wb") as f:
                f.write(gzip.compress(json.dumps(data, default=str).encode()))
            r = self.run_py(dst, "restore", old, "--yes")
            self.assertEqual(r.returncode, 1)
            self.assertIn("newer version of Runway", r.stderr)
