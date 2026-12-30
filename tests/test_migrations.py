"""The schema comes from Alembic migrations; they must match runway/storage/schema.py, and older databases must upgrade."""
import json
import os
import unittest
from datetime import date, timedelta
from unittest import mock

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, insert, select

from runway.storage import db, schema, secretbox
from runway.storage.models import (Account, CardStatement, Category, ChurnBenefit, ChurnCard, ChurnRate, ChurnScore,
                                   ChurnTask, ChurnWish, DeletedAccount, DeletedCharge, InvAccount, LoanTerms, ManualStatement,
                                   MonthBudget, Recurring, Rule, Setting, Transaction)
from tests.shared import database_path, fetch, scratch_dir, serve


def drift(path):
    """Differences between the database and schema.py, as Alembic's autogenerate would see them."""
    with open(os.path.join(os.path.dirname(db.__file__), "migrations", "env.py")) as f:
        src = f.read()
    ns = {}
    exec(src[src.index("def same_type"):src.index("def skip_pk")], ns)
    with db.engine(path).connect() as c:
        diffs = compare_metadata(MigrationContext.configure(c, opts={"compare_type": ns["same_type"]}), schema.metadata)
    pk = lambda t, col: col in {c.name for c in schema.metadata.tables[t].primary_key}
    return [d for d in diffs
            if not (isinstance(d, tuple) and d[0] == "remove_table" and d[1].name == "alembic_version")
            and not (isinstance(d, list) and d[0][0] == "modify_nullable" and pk(d[0][2], d[0][3]))]


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.path = database_path(self, "m.db")

    def test_fresh_database_matches_schema(self):
        db.init(self.path)
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).connect() as c:
            head = ScriptDirectory.from_config(db.alembic_config()).get_current_head()
            self.assertEqual(c.exec_driver_sql("SELECT version_num FROM alembic_version").scalar(), head)

    def test_database_from_before_migrations_is_upgraded(self):
        # An early Runway database: a couple of tables, missing columns added later, no alembic_version.
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, display_name TEXT, org TEXT, "
                              "currency TEXT DEFAULT 'USD', balance REAL DEFAULT 0, available REAL, balance_date TEXT, "
                              "kind TEXT DEFAULT 'checking', closing_day INTEGER, due_day INTEGER, pay_from TEXT, "
                              "owed_positive INTEGER DEFAULT 0, in_forecast INTEGER DEFAULT 1, daily_spend INTEGER DEFAULT 0, "
                              "hidden INTEGER DEFAULT 0)")
            c.exec_driver_sql("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
            c.exec_driver_sql("INSERT INTO accounts(id, name, daily_spend) VALUES ('a1', 'Checking', 1)")
        db.init(self.path)
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            row = conn.execute(select(Account.name, Account.owner)).fetchone()
            self.assertEqual((row["name"], row["owner"]), ("Checking", None))
            self.assertGreater(conn.execute(select(func.count()).select_from(Category)).fetchone()[0], 10)
        db.init(self.path)   # starting again changes nothing

    def test_database_from_before_migrations_without_accounts_yet_is_upgraded(self):
        # The tables it lacks are made as the baseline had them, columns later migrations drop again included.
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        db.init(self.path)
        self.assertEqual(drift(self.path), [])

    def test_database_from_before_migrations_keeps_daily_spend_switched_back_on(self):
        # One that had v4's one-time switch-off (and noted it) before migrations came in: it isn't done again.
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, daily_spend INTEGER DEFAULT 0)")
            c.exec_driver_sql("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
            c.exec_driver_sql("INSERT INTO accounts(id, name, daily_spend) VALUES ('a1', 'Checking', 1)")
            c.exec_driver_sql("INSERT INTO settings(key, value) VALUES ('migrated_daily_spend_off', '1')")
        from alembic import command
        with db.engine(self.path).begin() as c:   # what db.migrate does, as far as 0036 (0038 drops the column)
            db._upgrade_legacy(c)
            command.stamp(db.alembic_config(c), db.BASELINE)
            command.upgrade(db.alembic_config(c), "0036")
        with db.engine(self.path).begin() as c:
            self.assertEqual(c.exec_driver_sql("SELECT daily_spend FROM accounts").scalar(), 1)
            self.assertIsNone(c.exec_driver_sql("SELECT key FROM settings WHERE key='migrated_daily_spend_off'").scalar())
        db.init(self.path)
        self.assertEqual(drift(self.path), [])

    def test_0026_switches_daily_spend_off_once(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0025")
        with db.engine(self.path).begin() as c:
            # Going back notes the switch-off as done, so the older version doesn't do it again at start-up
            self.assertEqual(c.exec_driver_sql("SELECT value FROM settings WHERE key='migrated_daily_spend_off'").scalar(), "1")
            c.exec_driver_sql("INSERT INTO accounts(id, name, daily_spend) VALUES ('a1', 'Checking', 1), ('a2', 'Savings', 0)")
        for flag, want in (("1", {"a1": 1, "a2": 0}),     # done before (and a1 switched back on since): left alone
                           (None, {"a1": 0, "a2": 0}),    # never done: switched off
                           ("", {"a1": 0, "a2": 0})):     # an empty note reads as not done, as db.get_setting has it
            with self.subTest(flag=flag):
                with db.engine(self.path).begin() as c:
                    c.exec_driver_sql("UPDATE accounts SET daily_spend=1 WHERE id='a1'")
                    c.exec_driver_sql("DELETE FROM settings WHERE key='migrated_daily_spend_off'")
                    if flag is not None:
                        # raw SQL: on the raw connection, with a parameter either database's driver takes
                        c.execute(sa.text("INSERT INTO settings(key, value) VALUES ('migrated_daily_spend_off', :v)"), {"v": flag})
                    command.upgrade(db.alembic_config(c), "0036")
                with db.engine(self.path).begin() as c:
                    self.assertEqual(dict(c.exec_driver_sql("SELECT id, daily_spend FROM accounts").fetchall()), want)
                    self.assertIsNone(c.exec_driver_sql("SELECT key FROM settings WHERE key='migrated_daily_spend_off'").scalar())
                    command.downgrade(db.alembic_config(c), "0025")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")   # and on to 0038, which drops the column
            self.assertNotIn("daily_spend", {col["name"] for col in sa.inspect(c).get_columns("accounts")})
            self.assertEqual(c.exec_driver_sql("SELECT name FROM accounts WHERE id='a1'").scalar(), "Checking")
        db.init(self.path)
        self.assertEqual(drift(self.path), [])

    def test_plaid_account_counted_twice_is_retired(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0011")
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("INSERT INTO accounts(id, name, plaid_account_id) VALUES ('sf', 'Freedom', 'p1'), "
                              "('pl:p1', 'Freedom ••9999', 'p1'), ('pl:p2', 'Savings', 'p2')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            got = {r["id"]: (r["plaid_account_id"], r["hidden"])
                   for r in conn.execute(select(Account.id, Account.plaid_account_id, Account.hidden))}
        self.assertEqual(got, {"sf": ("p1", 0), "pl:p1": (None, 1), "pl:p2": ("p2", 0)})
        self.assertEqual(drift(self.path), [])

    def test_churning_data_survives_0019(self):
        # Rates, cards, tasks and point values from before plans, benefits and portal-only rates came in.
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0018")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("portal_only", {col["name"] for col in sa.inspect(c).get_columns("churn_rates")})
            c.exec_driver_sql("INSERT INTO churn_cards(id, owner, issuer, product, opened_on, currency, annual_fee) "
                              "VALUES (1, 'Alex', 'citi', 'AAdvantage Platinum', '2025-11-01', 'airline', 99)")
            c.exec_driver_sql("INSERT INTO churn_rates(card_id, category, multiplier) VALUES (1, 'Travel', 2), (1, 'Gas', 2)")
            c.exec_driver_sql("INSERT INTO churn_currencies(key, name, cents) VALUES ('hotel', 'Hotel points', 0.7)")
            c.exec_driver_sql("INSERT INTO churn_tasks(card_id, due_on, action) VALUES (1, '2026-10-01', 'Call')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            rates = [tuple(r) for r in conn.execute(select(ChurnRate.card_id, ChurnRate.category, ChurnRate.multiplier,
                                                           ChurnRate.portal_only)
                                                    .order_by(ChurnRate.category))]
            self.assertEqual(rates, [(1, "Gas", 2.0, 0), (1, "Travel", 2.0, 0)])
            card = conn.execute(select(ChurnCard.currency, ChurnCard.plan, ChurnCard.plan_remind_days,
                                       ChurnCard.hide_upcoming)).fetchone()
            self.assertEqual(tuple(card), ("airline", "undecided", 14, 0))
            self.assertIsNone(conn.execute(select(ChurnTask.snooze_until)).fetchone()[0])
            # A portal rate beside the normal one in the same category is allowed now
            conn.execute(insert(ChurnRate).values(card_id=1, category="Travel", multiplier=10, portal_only=1))
            conn.execute(insert(ChurnBenefit).values(card_id=1, name="Lounge"))
            conn.execute(insert(ChurnWish).values(owner="Alex", product="Gold", issuer="amex"))
            conn.execute(insert(ChurnScore).values(owner="Alex", as_of="2026-09-01", score=720))
        db.init(self.path)   # starting again changes nothing

    def test_downgrade_plans_become_product_changes(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0020")
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("INSERT INTO churn_cards(id, owner, issuer, product, opened_on, plan) VALUES "
                              "(1, 'Alex', 'chase', 'Sapphire', '2025-01-01', 'downgrade'), "
                              "(2, 'Alex', 'chase', 'Ink', '2025-01-01', 'close')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            plans = [r[0] for r in conn.execute(select(ChurnCard.plan).order_by(ChurnCard.id))]
        self.assertEqual(plans, ["product_change", "close"])

    def test_0024_adds_the_oauth_tables_and_drops_the_old_key(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0023")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("oauth_grants", sa.inspect(c).get_table_names())
            c.exec_driver_sql("INSERT INTO settings(key, value) VALUES ('mcp_token_hash', 'abc'), ('mcp_token_created', 'x'), "
                              "('mcp_allow_writes', '1')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.engine(self.path).begin() as c:
            left = dict(c.exec_driver_sql("SELECT key, value FROM settings WHERE key IN "
                                          "('mcp_token_hash', 'mcp_token_created', 'mcp_allow_writes')").fetchall())
            self.assertEqual(left, {"mcp_allow_writes": "1"})                     # the old key is gone; the switch stays
            self.assertLessEqual({"oauth_clients", "oauth_grants", "oauth_codes", "oauth_tokens", "oauth_consents"},
                                 set(sa.inspect(c).get_table_names()))
        self.assertEqual(drift(self.path), [])

    def test_0027_adds_benefit_guests(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0026")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("guests", {col["name"] for col in sa.inspect(c).get_columns("churn_benefits")})
            c.exec_driver_sql("INSERT INTO churn_cards(id, owner, issuer, product, opened_on) VALUES (1, 'Alex', 'amex', 'Gold', '2025-01-01')")
            c.exec_driver_sql("INSERT INTO churn_benefits(id, card_id, name, kind) VALUES (1, 1, 'Lounge access', 'access')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual(tuple(conn.execute(select(ChurnBenefit.name, ChurnBenefit.guests)).fetchone()), ("Lounge access", None))
        self.assertEqual(drift(self.path), [])

    def test_0028_adds_loan_terms(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0027")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("loan_terms", sa.inspect(c).get_table_names())
            self.assertNotIn("interest_rate", {col["name"] for col in sa.inspect(c).get_columns("accounts")})
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind, balance) VALUES ('mtg', 'Mortgage', 'loan', -250000)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual(tuple(conn.execute(select(Account.kind, Account.balance, Account.interest_rate,
                                                       Account.monthly_payment)).fetchone()), ("loan", -250000, None, None))
            conn.execute(insert(LoanTerms).values(plaid_account_id="p", item_id="i", interest_rate=6.25))
        self.assertEqual(drift(self.path), [])

    def test_0029_adds_a_cards_purchase_apr(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0028")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("purchase_apr", {col["name"] for col in sa.inspect(c).get_columns("card_statements")})
            c.exec_driver_sql("INSERT INTO card_statements(plaid_account_id, item_id, last_statement_balance) VALUES ('p', 'i', 640.5)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual(tuple(conn.execute(select(CardStatement.last_statement_balance, CardStatement.purchase_apr)).fetchone()),
                             (640.5, None))
        self.assertEqual(drift(self.path), [])

    def test_0030_adds_manual_statements_and_deleted_accounts(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0029")
        with db.engine(self.path).begin() as c:
            self.assertFalse({"manual_statements", "deleted_accounts"} & set(sa.inspect(c).get_table_names()))
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('cc', 'Visa', 'credit')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            conn.execute(insert(ManualStatement).values(account_id="cc", statement_date="2026-09-10", balance=812.4, due_date="2026-10-05"))
            conn.execute(insert(DeletedAccount).values(id="old", name="Old card"))
            row = conn.execute(select(ManualStatement.balance, ManualStatement.minimum_payment, ManualStatement.entered_at)).fetchone()
            self.assertEqual((row["balance"], row["minimum_payment"]), (812.4, None))
            self.assertTrue(row["entered_at"])
            self.assertTrue(conn.execute(select(DeletedAccount.deleted_at)).scalar())
            self.assertEqual(conn.execute(select(Account.name)).scalar(), "Visa")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:   # and back down
            command.downgrade(db.alembic_config(c), "0029")
            self.assertFalse({"manual_statements", "deleted_accounts"} & set(sa.inspect(c).get_table_names()))

    def test_0031_writes_down_the_amount_range_existing_recurring_items_matched(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0030")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("amount_min", {col["name"] for col in sa.inspect(c).get_columns("recurring")})
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('cc', 'Visa', 'credit'), ('chk', 'Checking', 'checking')")
            c.exec_driver_sql("INSERT INTO recurring(id, name, account_id, amount, frequency, anchor_date, match, amount_mode) VALUES "
                              "(1, 'Prime', 'cc', -14.99, 'monthly', '2026-01-01', 'amazon', 'fixed'), "
                              "(2, 'Electric', 'chk', -120, 'monthly', '2026-01-01', 'comed', 'avg3'), "
                              "(3, 'Paycheck', 'chk', 5000, 'semimonthly', '2026-01-01', 'acme', NULL), "
                              "(4, 'Whatever', 'chk', 0, 'monthly', '2026-01-01', NULL, 'last')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount, recurring_id) "
                              "VALUES ('cc|1', 'cc', '2026-01-01', -14.99, 1)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual([tuple(r) for r in conn.execute(select(Recurring.amount_min, Recurring.amount_max, Recurring.amount_since)
                                                              .order_by(Recurring.id))],
                             [(10.49, 19.49, None), (48.0, 192.0, None), (3500.0, 6500.0, None), (None, None, None)])
            self.assertEqual(tuple(conn.execute(select(Transaction.recurring_id, Transaction.recurring_linked_by)).fetchone()), (1, None))

    def test_0032_shortens_the_banks_payees_and_leaves_yours(self):
        from alembic import command
        from runway.domain import recurring
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0031")
        target, loan = "DIRECT DEBIT TARGET DEBIT CACH TRAN (Cash)", "DIRECT DEBIT LAKESIDE BANK BAWEB PAY (Cash)"
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('chk', 'Checking', 'checking')")
        with db.session(self.path) as conn:
            txs = [
                {"id": "chk|1", "account_id": "chk", "posted": "2026-09-01", "amount": -35.91, "description": target,
                 "payee": "Target Cach Tran Cash"},
                {"id": "chk|2", "account_id": "chk", "posted": "2026-09-02", "amount": -47.02,
                 "description": "DIRECT DEBIT TARGET DEBIT CPURCHASE (Cash)", "payee": "Target C Cash"},
                {"id": "chk|3", "account_id": "chk", "posted": "2026-09-03", "amount": -12.00, "description": target,
                 "payee": "Groceries Run"},                                   # a name you gave it
                {"id": "chk|4", "account_id": "chk", "posted": "2026-08-08", "amount": -512.40, "description": loan,
                 "payee": "Lakeside Bank Baweb Pay Cash", "recurring_id": 1},
                {"id": "chk|5", "account_id": "chk", "posted": "2026-09-05", "amount": -9.00, "description": "ACME ACH",
                 "payee": "Acme Ach"},                                        # a rule renames to it
                {"id": "chk|pl:6", "account_id": "chk", "posted": "2026-09-06", "amount": -5.00, "description": target,
                 "payee": "Target Cach Tran Cash", "merchant_id": "ent-x"},  # Plaid named the merchant
                {"id": "chk|7", "account_id": "chk", "posted": "2026-09-07", "amount": -5.00, "description": "APPLE CASH",
                 "payee": "Apple Cash"},
            ]
            conn.execute(insert(Transaction), [{"recurring_id": None, "merchant_id": None, **t} for t in txs])
            conn.execute(insert(Rule).values(match="acme", rename="Acme Ach"))
            items = [
                {"id": 1, "name": "Lakeside Bank Baweb Pay Cash", "account_id": "chk", "amount": -512.40, "frequency": "monthly",
                 "anchor_date": "2026-08-08", "match": "lakeside bank baweb pay cash", "amount_min": 358.68, "amount_max": 666.12},
                {"id": 2, "name": "Car", "account_id": "chk", "amount": -512.40, "frequency": "monthly",
                 "anchor_date": "2026-08-08", "match": "lakeside bank baweb pay cash\nloan"},
                {"id": 3, "name": "Groceries Run", "account_id": "chk", "amount": -12, "frequency": "weekly",
                 "anchor_date": "2026-09-03", "match": "groceries run"},
            ]
            conn.execute(insert(Recurring), [{"amount_min": None, "amount_max": None, **r} for r in items])
            conn.execute(insert(schema.merchant_logos).values(key="target cach tran cash", website="target.com", hidden=0))
            db.set_setting(conn, "recurring_suggestions_dismissed", '["chk|target c cash|weekly", "chk|apple cash|monthly"]')
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual(dict(conn.execute(select(Transaction.id, Transaction.payee)).fetchall()), {
                "chk|1": "Target", "chk|2": "Target", "chk|3": "Groceries Run", "chk|4": "Lakeside Bank", "chk|5": "Acme Ach",
                "chk|pl:6": "Target Cach Tran Cash", "chk|7": "Apple Cash"})
            self.assertEqual([tuple(r) for r in conn.execute(select(Recurring.name, Recurring.match).order_by(Recurring.id))], [
                ("Lakeside Bank", "lakeside bank baweb pay cash\nlakeside bank"), ("Car", "lakeside bank baweb pay cash\nloan\nlakeside bank"),
                ("Groceries Run", "groceries run")])
            self.assertEqual(dict(conn.execute(select(schema.merchant_logos.c.key, schema.merchant_logos.c.website)).fetchall()),
                             {"target cach tran cash": "target.com", "target": "target.com"})
            self.assertEqual(json.loads(db.get_setting(conn, "recurring_suggestions_dismissed")),
                             ["chk|apple cash|monthly", "chk|target c cash|weekly", "chk|target|weekly"])
            # The next loan payment, synced with the shorter name, still finds its recurring item.
            conn.execute(insert(Transaction).values(id="chk|8", account_id="chk", posted="2026-09-08", amount=-512.40,
                                                    description=loan, payee="Lakeside Bank"))
            recurring.auto_match(conn, [1])
            self.assertEqual(conn.execute(select(Transaction.recurring_id).where(Transaction.id == "chk|8")).scalar(), 1)

    def test_0033_clears_hidden_on_every_investment_account(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0032")
        with db.engine(self.path).begin() as c:
            c.exec_driver_sql("INSERT INTO plaid_items(item_id, access_token, institution_name, products) VALUES "
                              "('fid', 't', 'Fidelity Investments', 'investments')")
            c.exec_driver_sql("INSERT INTO inv_accounts(id, item_id, name, hidden, source, institution, account_id) VALUES "
                              "('p1', 'fid', 'Left out by me', 1, 'plaid', NULL, NULL), "
                              "('p2', 'fid', 'Shown', 0, 'plaid', NULL, NULL), "
                              "('sf:dup', 'sf', 'Brokerage (6702)', 1, 'simplefin', 'Fidelity', NULL), "
                              "('sf:401k', 'sf', 'Fidelity 401(k)', 1, 'simplefin', 'Fidelity NetBenefits', NULL)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual(dict(conn.execute(select(InvAccount.id, InvAccount.hidden)).fetchall()),
                             {"p1": 0, "p2": 0, "sf:dup": 0, "sf:401k": 0})   # real twins are left out by portfolio, not by this

    def test_0034_gives_brands_their_names_and_leaves_yours(self):
        from alembic import command
        from runway.domain import recurring, rules
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0034-1")
        mktp, digital = "AMZN Mktp US*2K3AB1", "AMZN Digital*RT4QW2"
        with db.session(self.path) as conn:
            txs = [
                {"id": "chk|1", "account_id": "chk", "posted": "2026-09-01", "amount": -35.91, "description": mktp, "payee": "Amzn Mktp Us"},
                {"id": "chk|2", "account_id": "chk", "posted": "2026-09-02", "amount": -9.99, "description": digital, "payee": "Amzn Digital"},
                {"id": "chk|3", "account_id": "chk", "posted": "2026-09-03", "amount": -12.00, "description": "WM SUPERCENTER #123",
                 "payee": "Wm Supercenter"},
                {"id": "chk|4", "account_id": "chk", "posted": "2026-09-03", "amount": -12.00, "description": mktp,
                 "payee": "Birthday Gift"},                                   # a name you gave it
                {"id": "chk|5", "account_id": "chk", "posted": "2026-09-05", "amount": -9.00, "description": "TARGET T-1234",
                 "payee": "Target T-1234"},                                   # a rule renames to it
                {"id": "chk|pl:6", "account_id": "chk", "posted": "2026-09-06", "amount": -5.00, "description": mktp,
                 "payee": "Amzn Mktp Us", "merchant_id": "ent-x"},           # Plaid named the merchant
                {"id": "chk|7", "account_id": "chk", "posted": "2026-09-07", "amount": -50.00, "description": "COSTCO GAS #0123",
                 "payee": "Costco Gas"},                                      # not a brand's name
                {"id": "chk|8", "account_id": "chk", "posted": "2026-09-08", "amount": -6.50, "description": "UBER *EATS",
                 "payee": "Uber Eats"},                                       # the brand's name already
                {"id": "chk|9", "account_id": "chk", "posted": "2026-09-09", "amount": -11.99, "description": "SPOTIFY USA 8777781161",
                 "payee": "Spotify Usa"},
                {"id": "chk|13", "account_id": "chk", "posted": "2026-09-09", "amount": -11.99, "description": "SPOTIFY*USA 877-778-1161",
                 "payee": "Spotify Usa"},                                     # not what a sync makes of its text ("Spotify")
                {"id": "chk|12", "account_id": "chk", "posted": "2026-09-10", "amount": -40.00, "description": "WAL-MART SUPERCENTER #1234",
                 "payee": "Walmart Supercenter"},                             # the provider's own name, not the bank's text
            ]
            conn.execute(insert(Transaction), [{"recurring_id": None, "merchant_id": None, **t} for t in txs])
            conn.execute(insert(Rule).values(match="target", rename="Target T-1234"))
            items = [
                {"id": 1, "name": "Amzn Digital", "account_id": "chk", "amount": -9.99, "frequency": "monthly",
                 "anchor_date": "2026-09-02", "match": None},
                {"id": 2, "name": "Music", "account_id": "chk", "amount": -11.99, "frequency": "monthly",
                 "anchor_date": "2026-09-09", "match": "spotify usa"},
                {"id": 3, "name": "Birthday Gift", "account_id": "chk", "amount": -12, "frequency": "yearly",
                 "anchor_date": "2026-09-03", "match": "birthday gift"},
            ]
            conn.execute(insert(Recurring), [{"amount_min": None, "amount_max": None, **r} for r in items])
            conn.execute(insert(schema.merchant_logos).values(key="amzn mktp us", website="amazon.com", hidden=1))
            conn.execute(insert(schema.merchant_logos).values(key="wm supercenter", website="walmart.com", hidden=0))
            conn.execute(insert(schema.merchant_logos).values(key="walmart", website="example.com", hidden=0))   # chosen already
            conn.execute(insert(Rule).values(match="amzn digital", match_mode="exact", category="Subscriptions"))
            db.set_setting(conn, "recurring_suggestions_dismissed", '["chk|amzn digital|monthly", "chk|costco gas|weekly"]')
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "0034")
        with db.session(self.path) as conn:
            self.assertEqual(dict(conn.execute(select(Transaction.id, Transaction.payee)).fetchall()), {
                "chk|1": "Amazon", "chk|2": "Amazon", "chk|3": "Walmart", "chk|4": "Birthday Gift", "chk|5": "Target T-1234",
                "chk|pl:6": "Amzn Mktp Us", "chk|7": "Costco Gas", "chk|8": "Uber Eats", "chk|9": "Spotify",
                "chk|12": "Walmart Supercenter", "chk|13": "Spotify Usa"})
            # Each description still has the bank's text: an item matching it keeps its text (written out when it matched
            # by name), without taking in every Amazon order; Spotify's bank text still has "spotify usa".
            self.assertEqual([tuple(r) for r in conn.execute(select(Recurring.name, Recurring.match).order_by(Recurring.id))], [
                ("Amazon", "amzn digital"), ("Music", "spotify usa"), ("Birthday Gift", "birthday gift")])
            logos = schema.merchant_logos.c
            self.assertEqual({k: (w, h) for k, w, h in conn.execute(select(logos.key, logos.website, logos.hidden)).fetchall()},
                             {"amzn mktp us": ("amazon.com", 1), "amazon": ("amazon.com", 1), "wm supercenter": ("walmart.com", 0),
                              "walmart": ("example.com", 0)})
            self.assertEqual(json.loads(db.get_setting(conn, "recurring_suggestions_dismissed")),
                             ["chk|amazon|monthly", "chk|amzn digital|monthly", "chk|costco gas|weekly"])
        with db.engine(self.path).begin() as c:
            # Matching below is today's code, which reads today's recurring columns (0041's, on this 0034 database).
            c.exec_driver_sql("ALTER TABLE recurring ADD COLUMN category TEXT")
        with db.session(self.path) as conn:
            # The next Kindle payment, synced with the brand's name, still finds its recurring item, and an Amazon order doesn't.
            conn.execute(insert(Transaction), [
                {"id": "chk|10", "account_id": "chk", "posted": "2026-10-02", "amount": -9.99, "description": digital, "payee": "Amazon"},
                {"id": "chk|11", "account_id": "chk", "posted": "2026-10-02", "amount": -9.99, "description": "AMAZON.COM*ZZ1",
                 "payee": "Amazon"}])
            recurring.auto_match(conn, [1])
            self.assertEqual(dict(conn.execute(select(Transaction.id, Transaction.recurring_id).where(
                Transaction.id.in_(["chk|10", "chk|11"]))).fetchall()), {"chk|10": 1, "chk|11": None})
            # The rule made from the bank's name still matches it (exactly, as made), not the other Amazon order.
            rule = {"match": "amzn digital", "match_mode": "exact"}
            self.assertTrue(rules.matches(rule, {"payee": "Amazon", "description": digital, "amount": -9.99}))
            self.assertFalse(rules.matches(rule, {"payee": "Amazon", "description": "AMAZON.COM*ZZ1", "amount": -9.99}))

    def test_0036_moves_each_budgets_card_to_its_category(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0035")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("pay_with", {x["name"] for x in sa.inspect(c).get_columns("categories")})
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('cc', 'Visa', 'credit'), ('chk', 'Checking', 'checking')")
            c.exec_driver_sql("INSERT INTO categories(name, parent) VALUES ('Crafts', NULL), ('Pottery', 'Crafts'), ('Aquarium', NULL)")
            c.exec_driver_sql("INSERT INTO budgets(category, amount, pay_with) VALUES ('Crafts', 300, 'cc'), ('Pottery', 80, 'chk'), "
                              "('Aquarium', 50, NULL), ('Gone', 20, 'cc')")   # a budget whose category was removed by hand
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            paid = dict(conn.execute(select(Category.name, Category.pay_with)).fetchall())
            self.assertEqual({k: paid[k] for k in ("Crafts", "Pottery", "Aquarium")}, {"Crafts": "cc", "Pottery": "chk", "Aquarium": None})
            self.assertEqual(sum(1 for v in paid.values() if v), 2)   # nothing else got one
            self.assertEqual(conn.execute(select(func.count()).select_from(schema.budgets)).scalar(), 4)   # budgets stay
            conn.execute(sa.update(Category).where(Category.name == "Aquarium").values(pay_with="chk"))   # no budget's? still kept
        with db.engine(self.path).begin() as c:   # and back down: a budget's category's choice goes back to it
            command.downgrade(db.alembic_config(c), "0035")
            self.assertEqual(dict(c.exec_driver_sql("SELECT category, pay_with FROM budgets").fetchall()),
                             {"Crafts": "cc", "Pottery": "chk", "Aquarium": "chk", "Gone": None})
            self.assertNotIn("pay_with", {x["name"] for x in sa.inspect(c).get_columns("categories")})

    def test_0038_drops_what_nothing_reads(self):
        from alembic import command
        db.init(self.path)
        instr = "SELECT count(*) FROM pg_proc WHERE proname = 'instr' AND pronamespace = current_schema()::regnamespace"
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0037")
        with db.engine(self.path).begin() as c:
            if c.dialect.name == "postgresql":
                self.assertEqual(c.exec_driver_sql(instr).scalar(), 1)
            c.exec_driver_sql("INSERT INTO accounts(id, name, daily_spend) VALUES ('chk', 'Checking', 1)")
            c.exec_driver_sql("INSERT INTO churn_cards(id, owner, issuer, product, opened_on, fee_month) "
                              "VALUES (1, 'Alex', 'chase', 'Sapphire', '2025-03-10', 11)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("daily_spend", {col["name"] for col in sa.inspect(c).get_columns("accounts")})
            self.assertNotIn("fee_month", {col["name"] for col in sa.inspect(c).get_columns("churn_cards")})
            self.assertEqual(c.exec_driver_sql("SELECT name FROM accounts").scalar(), "Checking")
            self.assertEqual(c.exec_driver_sql("SELECT opened_on FROM churn_cards").scalar(), "2025-03-10")
            if c.dialect.name == "postgresql":
                self.assertEqual(c.exec_driver_sql(instr).scalar(), 0)
            self.assertEqual(c.execute(select(db.instr("hello", "ll"))).scalar(), 3)   # what queries use instead
        self.assertEqual(drift(self.path), [])

    def test_0045_moves_recurring_items_off_a_retired_plaid_account(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0044")
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind, hidden, plaid_account_id) VALUES "
                              "('pl:p1', 'Old copy', 'credit', 1, NULL), ('card', 'Card A', 'credit', 0, 'p1'), "
                              "('pl:p2', 'Unused', 'credit', 1, NULL), "            # hidden, matched to nothing
                              "('pl:p3', 'Own', 'credit', 0, 'p3'), "               # its own account, in use
                              "('pl:p4', 'Old too', 'credit', 1, NULL), ('gone', 'Card C', 'credit', 1, 'p4'), "
                              "('chk', 'Checking', 'checking', 0, NULL)")
            c.exec_driver_sql("INSERT INTO recurring(id, name, account_id, amount, frequency, anchor_date) VALUES "
                              "(1, 'Gym', 'pl:p1', -30, 'monthly', '2026-09-05'), (2, 'Club', 'pl:p2', -10, 'monthly', '2026-09-06'), "
                              "(3, 'Fee', 'pl:p3', -5, 'monthly', '2026-09-07'), (4, 'Box', 'pl:p4', -20, 'monthly', '2026-09-08'), "
                              "(5, 'Rent', 'chk', -900, 'monthly', '2026-09-01')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount, recurring_id) "
                              "VALUES ('pl:p1|1', 'pl:p1', '2026-08-05', -30, 1)")
            c.exec_driver_sql("INSERT INTO overrides(key, amount) VALUES ('rec:1:2026-10-05', -35)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            self.assertEqual(dict(conn.execute(select(Recurring.id, Recurring.account_id).order_by(Recurring.id)).fetchall()),
                             {1: "card", 2: "pl:p2", 3: "pl:p3", 4: "pl:p4", 5: "chk"})
            self.assertEqual(conn.execute(select(Transaction.account_id, Transaction.recurring_id)).fetchone(), ("pl:p1", 1))
        with db.engine(self.path).begin() as c:   # and back down, leaving them where they are
            command.downgrade(db.alembic_config(c), "0044")
            self.assertEqual(c.exec_driver_sql("SELECT account_id FROM recurring WHERE id = 1").scalar(), "card")

    def test_0046_adds_deleted_charges_that_go_with_their_card(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0045")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("deleted_charges", sa.inspect(c).get_table_names())
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('card', 'Card A', 'credit')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount) VALUES ('card|1', 'card', '2026-09-12', -40)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            self.assertEqual(conn.execute(select(func.count()).select_from(Transaction)).scalar(), 1)   # transactions stay
            conn.execute(insert(DeletedCharge).values(id="card|2", account_id="card", posted="2026-09-14", amount=-25.0))
            self.assertIsNotNone(conn.execute(select(DeletedCharge.deleted_at)).scalar())
            with self.assertRaises(sa.exc.IntegrityError):   # a kept charge belongs to an account that's there
                with conn.sa.begin_nested():
                    conn.execute(insert(DeletedCharge).values(id="x|1", account_id="nobody", posted="2026-09-14", amount=-1.0))
            conn.execute(sa.delete(schema.accounts).where(schema.accounts.c.id == "card"))   # and goes with it
            self.assertEqual(conn.execute(select(func.count()).select_from(DeletedCharge)).scalar(), 0)
        with db.engine(self.path).begin() as c:   # and back down
            command.downgrade(db.alembic_config(c), "0045")
            self.assertNotIn("deleted_charges", sa.inspect(c).get_table_names())

    def test_0048_removes_an_extension_key_already_past_its_90_days_and_keeps_the_rest(self):
        import hashlib
        from datetime import datetime, timedelta
        from alembic import command
        keys = ("retail_token_hash", "retail_token_created", "retail_token_owner", "retail_token_used")
        token = "rwx_made-up-key-for-the-test"
        now = datetime.now()
        at = lambda days, seconds=0: (now - timedelta(days=days, seconds=seconds)).isoformat(timespec="seconds")
        db.init(self.path)
        for made, kept in ((at(90, 5), False),     # had passed its 90 days: it had stopped working, and stays stopped
                           (at(400), False),
                           (at(89, -5), True),     # still inside them: it carries on, and no longer expires
                           (at(0), True),
                           ("garbled", True),      # a date the older version couldn't read never expired
                           ("", True),
                           (None, True)):
            with self.subTest(made=made):
                with db.engine(self.path).begin() as c:
                    command.downgrade(db.alembic_config(c), "0047")
                    c.execute(sa.delete(Setting).where(Setting.key.in_([*keys, "retail_last_amazon"])))
                    c.execute(insert(Setting), [{"key": "retail_token_hash", "value": hashlib.sha256(token.encode()).hexdigest()},
                                                {"key": "retail_token_created", "value": made},
                                                {"key": "retail_token_owner", "value": '{"sub": "u1", "email": "a@example.com"}'},
                                                {"key": "retail_token_used", "value": at(1)},
                                                {"key": "retail_last_amazon", "value": "2026-01-01"}])
                with db.engine(self.path).begin() as c:   # to 0048 only: 0053 removes every key (the extension is gone)
                    command.upgrade(db.alembic_config(c), "0048")
                with db.session(self.path) as conn:
                    got = db.get_settings(conn, keys)
                    self.assertEqual(all(v is None for v in got.values()), not kept, got)
                    if kept:
                        self.assertEqual(got["retail_token_hash"], hashlib.sha256(token.encode()).hexdigest())
                        self.assertEqual(got["retail_token_created"], made)   # left exactly as it was
                        self.assertEqual(got["retail_token_used"], at(1))
                    self.assertEqual(db.get_setting(conn, "retail_last_amazon"), "2026-01-01")   # nothing else changes
        with db.engine(self.path).begin() as c:   # and back down, nothing changed
            command.downgrade(db.alembic_config(c), "0047")
            self.assertEqual(c.execute(select(func.count()).select_from(Setting).where(Setting.key.in_(keys))).scalar(), 4)
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])

    def test_0049_removes_the_copies_of_an_amazon_charge_the_repeated_page_saved(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0048")
            c.exec_driver_sql("INSERT INTO retail_orders(id, retailer, order_number) VALUES ('amazon:111-1', 'amazon', '111-1')")
            c.exec_driver_sql("INSERT INTO retail_orders(id, retailer, order_number) VALUES ('target:9', 'target', '9')")
            rows = []

            def charges(charge, n, used=()):
                order = "target:9" if charge.startswith("target") else "amazon:111-1"
                rows.extend({"id": f"{charge}|{i}", "order_id": order, "date": "2026-10-10", "amount": -4.77,
                             "tx_id": f"t{i}" if i in used else None} for i in range(1, n + 1))
            charges("amazon|111-1|2026-10-10|-477", 60, used=(1, 10))   # read 60 times; two of its copies matched
            charges("amazon|111-1|2026-10-11|-999", 120)                # charged twice that day, read 60 times
            charges("amazon|111-1|2026-10-12|-500", 61)
            charges("amazon|111-1|2026-10-13|-100", 2)                  # charged twice, read once: both real
            charges("target|9|2026-10-10|-477", 60)                     # another store: not Runway's to touch here
            c.execute(insert(schema.retail_charges), rows)
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "0049")   # (0059 removes more of them)
            left = {r[0] for r in c.execute(select(schema.retail_charges.c.id))}
        amazon = sorted(i for i in left if i.startswith("amazon"))
        self.assertEqual(amazon, ["amazon|111-1|2026-10-10|-477|1", "amazon|111-1|2026-10-10|-477|10",
                                  "amazon|111-1|2026-10-11|-999|1", "amazon|111-1|2026-10-11|-999|2",
                                  "amazon|111-1|2026-10-12|-500|1", "amazon|111-1|2026-10-12|-500|2",
                                  "amazon|111-1|2026-10-13|-100|1", "amazon|111-1|2026-10-13|-100|2"])
        self.assertEqual(len(left) - len(amazon), 60)
        with db.engine(self.path).begin() as c:   # and back down, nothing changes
            command.downgrade(db.alembic_config(c), "0048")
            self.assertEqual(c.execute(select(func.count()).select_from(schema.retail_charges)).scalar(), len(left))
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])

    def points(self, name, cards=(), planned=(), balances=(), cents=None):
        """What 0061 makes of cards and planned cards ((owner, issuer, currency)), balances ((owner, currency, points, day))
        and a value of your own for points, in a database of their own: (its path, those cards, planned cards and balances
        after, and the churn_currencies rows)."""
        from alembic import command
        path = database_path(self, f"{name}.db")
        db.init(path)
        with db.engine(path).begin() as c:
            command.downgrade(db.alembic_config(c), "0060")
        with db.engine(path).begin() as c:
            for n, (owner, issuer, currency) in enumerate(cards, 1):
                c.execute(insert(schema.churn_cards).values(id=n, owner=owner, issuer=issuer, product=f"Card {n}", currency=currency,
                                                            opened_on="2026-01-15", status="closed" if n == 1 else "open",
                                                            bonus=1000 * n, bonus_earned_on="2026-03-01"))
            for n, (owner, issuer, currency) in enumerate(planned, 1):
                c.execute(insert(schema.churn_wishlist).values(id=n, owner=owner, issuer=issuer, product=f"Plan {n}", currency=currency,
                                                               status="applied" if n == 1 else "wanted"))
            for owner, currency, points, day in balances:
                c.execute(insert(schema.churn_balances).values(owner=owner, currency=currency, points=points, as_of=day))
            if cents is not None:
                c.execute(insert(schema.churn_currencies).values(key="points", name="Other points", cents=cents))
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(path), [])
        return (path, *self.points_now(path))

    def points_now(self, path):
        t = schema
        with db.engine(path).begin() as c:
            rows = lambda q: [tuple(r) for r in c.execute(q)]
            return (rows(select(t.churn_cards.c.owner, t.churn_cards.c.issuer, t.churn_cards.c.currency).order_by(t.churn_cards.c.id)),
                    rows(select(t.churn_wishlist.c.owner, t.churn_wishlist.c.issuer, t.churn_wishlist.c.currency).order_by(t.churn_wishlist.c.id)),
                    rows(select(t.churn_balances.c.owner, t.churn_balances.c.currency, t.churn_balances.c.points, t.churn_balances.c.as_of)
                         .order_by(t.churn_balances.c.owner, t.churn_balances.c.currency)),
                    rows(select(t.churn_currencies.c.key, t.churn_currencies.c.name, t.churn_currencies.c.cents, t.churn_currencies.c.kind)
                         .order_by(t.churn_currencies.c.key)))

    def test_0061_moves_bank_of_america_and_wells_fargo_points_to_their_own_currencies(self):
        # Every card and balance on points can be told apart: they move, whatever a card's status, with your value.
        from alembic import command
        from runway.domain import churning
        cards = [("Alex", "bank_of_america", "points"), ("Alex", "bank_of_america", "points"), ("Alex", "wells_fargo", "cash"),
                 ("Alex", "chase", "ur"), ("Sam", "wells_fargo", "points")]
        planned = [("Alex", "wells_fargo", "points"), ("Sam", "bank_of_america", "points"), ("Sam", "wells_fargo", None)]
        balances = [("Alex", "points", 41250.5, "2026-08-30"), ("Alex", "ur", 900.0, "2026-09-01"), ("Sam", "points", 12000.0, None)]
        path, *after = self.points("moves", cards, planned, balances, cents=1.25)
        self.assertEqual(after, [
            [("Alex", "bank_of_america", "bofa"), ("Alex", "bank_of_america", "bofa"), ("Alex", "wells_fargo", "cash"),
             ("Alex", "chase", "ur"), ("Sam", "wells_fargo", "wf")],
            [("Alex", "wells_fargo", "wf"), ("Sam", "bank_of_america", "bofa"), ("Sam", "wells_fargo", None)],
            [("Alex", "bofa", 41250.5, "2026-08-30"), ("Alex", "ur", 900.0, "2026-09-01"), ("Sam", "wf", 12000.0, None)],
            [("bofa", "Bank of America points", 1.25, None), ("wf", "Wells Fargo Rewards", 1.25, None)]])
        totals = lambda out: {o: (r["value"], r["balance_value"]) for o, r in out["rewards"].items()}
        with db.session(path) as conn:
            now = churning.overview(conn, date(2026, 9, 29))
        self.assertEqual({o: [x["name"] for x in r["currencies"]] for o, r in now["rewards"].items()},
                         {"Alex": ["Bank of America points", "Chase Ultimate Rewards", "Cash back"], "Sam": ["Wells Fargo Rewards"]})
        self.assertNotIn("Other points", [x["name"] for x in now["currencies"]] + [x["currency_name"] for x in now["cards"]])
        with db.engine(path).begin() as c:   # and back down: as it was
            command.downgrade(db.alembic_config(c), "0060")
        self.assertEqual(self.points_now(path), (cards, planned, balances, [("points", "Other points", 1.25, None)]))
        was = {"points": {"name": "Other points", "kind": "other", "cents": 1.0}}   # the built-in it had then
        with mock.patch.dict(churning.CURRENCIES, was), db.session(path) as conn:
            before = churning.overview(conn, date(2026, 9, 29))
        self.assertIn("Other points", [x["name"] for x in before["rewards"]["Alex"]["currencies"]])
        self.assertEqual(totals(now), totals(before))   # the same totals, under other names

    def test_0061_keeps_what_cant_be_told_apart_under_a_currency_of_your_own(self):
        from alembic import command
        from runway.domain import churning
        cards = [("Alex", "bank_of_america", "points"), ("Alex", "wells_fargo", "points"),   # both banks: whose points is the balance?
                 ("Kim", "wells_fargo", "cash"), ("Lee", "bank_of_america", "points"), ("Sam", "bank_of_america", "points"),
                 ("Sam", "us_bank", "points")]
        planned = [("Alex", "us_bank", "points"), ("Kim", "bank_of_america", "points")]
        balances = [("Alex", "points", 100.0, "2026-09-01"), ("Kim", "points", 200.0, "2026-09-02"),   # Kim: no card on points
                    ("Lee", "points", 300.0, "2026-09-03"), ("Sam", "points", 400.0, "2026-09-04")]     # Sam: another issuer's card too
        path, *after = self.points("stays", cards, planned, balances)
        self.assertEqual(after, [
            [("Alex", "bank_of_america", "bofa"), ("Alex", "wells_fargo", "wf"), ("Kim", "wells_fargo", "cash"),
             ("Lee", "bank_of_america", "bofa"), ("Sam", "bank_of_america", "bofa"), ("Sam", "us_bank", "points")],
            [("Alex", "us_bank", "points"), ("Kim", "bank_of_america", "bofa")],
            [("Alex", "points", 100.0, "2026-09-01"), ("Kim", "points", 200.0, "2026-09-02"),
             ("Lee", "bofa", 300.0, "2026-09-03"), ("Sam", "points", 400.0, "2026-09-04")],
            [("points", "Other points", 1.0, "other")]])   # no value of yours: at the 1 cent it was, and none on the others
        with db.session(path) as conn:
            mine = churning.values(conn)["points"]
            self.assertEqual((mine["name"], mine["cents"], mine["custom"], mine["kind"]), ("Other points", 1.0, True, "other"))
            with self.assertRaisesRegex(churning.ChurnError, "Card 6 earns it"):
                churning.remove_currency(conn, "points")
            churning.save_card(conn, {"currency": "cash"}, 6)
            churning.remove_currency(conn, "points")   # like any other of your own, once no card earns it
            self.assertNotIn("points", churning.values(conn))
        with db.engine(path).begin() as c:   # and back down: two of one person's balances are one again
            c.execute(insert(schema.churn_balances), [{"owner": "Lee", "currency": "wf", "points": 25.5, "as_of": "2026-09-20"}])
            command.downgrade(db.alembic_config(c), "0060")
        _, _, totals, values = self.points_now(path)
        self.assertEqual((totals, values), ([("Lee", "points", 325.5, "2026-09-20")], []))

    def test_0061_keeps_your_value_only_for_what_uses_it(self):
        us_bank = [("Sam", "us_bank", "points")]
        for name, cards, planned, balances, values in [
            ("card", [("Alex", "wells_fargo", "points")], [], [], [("wf", "Wells Fargo Rewards", 0.8, None)]),
            ("plan", [], [("Alex", "bank_of_america", "points")], [], [("bofa", "Bank of America points", 0.8, None)]),
            ("another-issuer", us_bank, [], [], [("points", "Other points", 0.8, "other")]),
            ("another-planned", [], us_bank, [], [("points", "Other points", 0.8, "other")]),
            ("balance", [], [], [("Alex", "points", 5.0, None)], [("points", "Other points", 0.8, "other")]),
            ("both", [("Alex", "wells_fargo", "points"), *us_bank], [], [],
             [("points", "Other points", 0.8, "other"), ("wf", "Wells Fargo Rewards", 0.8, None)]),
            ("nothing", [("Alex", "wells_fargo", "cash")], [], [], []),
        ]:
            with self.subTest(name):
                self.assertEqual(self.points(name, cards, planned, balances, cents=0.8)[-1], values)
        self.assertEqual(self.points("empty")[-1], [])

    def test_0050_drops_the_plaid_refresh_switch_and_its_setting(self):
        from alembic import command
        db.init(self.path)
        cols = lambda c: {col["name"] for col in sa.inspect(c).get_columns("plaid_items")}
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0049")
        with db.engine(self.path).begin() as c:
            self.assertLessEqual({"refresh", "refresh_failures", "refresh_paused", "refresh_paused_at"}, cols(c))
            c.exec_driver_sql("INSERT INTO plaid_items(item_id, access_token, institution_name, products, cursor, refresh, "
                              "refresh_failures, refresh_paused, refresh_paused_at) VALUES "
                              "('bank', 't1', 'Bank', 'transactions', 'cur-1', 1, 3, 'Plaid: no (X)', '2026-09-01 10:30:00'), "
                              "('cards', 't2', 'Cards', 'transactions', NULL, 0, 0, NULL, NULL)")
            c.exec_driver_sql("INSERT INTO plaid_accounts(plaid_account_id, item_id, type) VALUES "
                              "('b1', 'bank', 'depository'), ('c1', 'cards', 'credit')")
            c.exec_driver_sql("INSERT INTO settings(key, value) VALUES ('last_plaid_refresh', '2026-09-25T06:30:00'), "
                              "('last_plaid_bank_sync', '2026-09-25T07:00:00')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:
            self.assertFalse({"refresh", "refresh_failures", "refresh_paused", "refresh_paused_at"} & cols(c))
            self.assertEqual(c.exec_driver_sql("SELECT item_id, institution_name, products, cursor FROM plaid_items "
                                               "ORDER BY item_id").fetchall(),
                             [("bank", "Bank", "transactions", "cur-1"), ("cards", "Cards", "transactions", None)])
            self.assertEqual(c.exec_driver_sql("SELECT key, value FROM settings WHERE key IN ('last_plaid_refresh', 'last_plaid_bank_sync')").fetchall(),
                             [("last_plaid_bank_sync", "2026-09-25T07:00:00")])   # the daily sync's own time stays
        with db.engine(self.path).begin() as c:   # and back down: the switch again, set as 0047 sets it
            command.downgrade(db.alembic_config(c), "0049")
            self.assertEqual(c.exec_driver_sql("SELECT item_id, refresh, refresh_failures, refresh_paused FROM plaid_items "
                                               "ORDER BY item_id").fetchall(), [("bank", 1, 0, None), ("cards", 0, 0, None)])

    def test_0051_ties_a_session_to_the_iphone_apps_grant_and_it_goes_with_the_grant(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0050")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("grant_id", {col["name"] for col in sa.inspect(c).get_columns("auth_sessions")})
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, email, created, expires) "
                              "VALUES ('h1', 'u1', 'me@example.com', 1, 2)")
            c.exec_driver_sql("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, created) "
                              "VALUES ('dev_1', 'h1', 'Y3JlZA', 'a2V5', -7, 60, 1)")
            c.exec_driver_sql("INSERT INTO oauth_grants(id, client_id, sub, email, scope, resource, created) "
                              "VALUES (7, 'rwc_runway_ios', 'u1', 'me@example.com', 'app', 'https://runway.example/app', 1)")
        def fk_off(c):   # as db.migrate does: on SQLite, foreign keys off while auth_sessions is made again
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("PRAGMA foreign_keys=OFF")
                c.commit()
            c.begin()
        with db.engine(self.path).connect() as c:   # to 0051 only: 0052 drops app_locks
            fk_off(c)
            command.upgrade(db.alembic_config(c), "0051")
            c.commit()
        with db.engine(self.path).begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("PRAGMA foreign_keys=ON")
            q = lambda sql: c.exec_driver_sql(sql).fetchall()
            self.assertEqual(q("SELECT token_hash, grant_id FROM auth_sessions"), [("h1", None)])   # sign-ins stay, as browsers'
            self.assertEqual(q("SELECT session FROM app_locks"), [("h1",)])                          # with their locks
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, email, created, expires, grant_id) "
                              "VALUES ('h2', 'u1', 'me@example.com', 1, 2, 7)")
            with self.assertRaises(sa.exc.IntegrityError):   # a session belongs to a grant that's there
                with c.begin_nested():
                    c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, created, expires, grant_id) "
                                      "VALUES ('h3', 'u1', 1, 2, 99)")
            c.exec_driver_sql("DELETE FROM oauth_grants WHERE id = 7")   # and goes with it
            self.assertEqual(q("SELECT token_hash FROM auth_sessions"), [("h1",)])
            c.exec_driver_sql("INSERT INTO oauth_grants(id, client_id, scope, resource, created) "
                              "VALUES (8, 'rwc_runway_ios', 'app', 'r', 1)")
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, created, expires, grant_id) VALUES ('h4', 'u1', 1, 2, 8)")
            c.exec_driver_sql("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, created) "
                              "VALUES ('dev_4', 'h4', 'Y3JlZA', 'a2V5', -7, 60, 1)")
        with db.engine(self.path).connect() as c:   # and back down: the app's sessions end, with their locks
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("PRAGMA foreign_keys=OFF")   # as db.migrate does
                c.commit()
            c.begin()
            command.downgrade(db.alembic_config(c), "0050")
            self.assertNotIn("grant_id", {col["name"] for col in sa.inspect(c).get_columns("auth_sessions")})
            self.assertEqual(c.exec_driver_sql("SELECT token_hash FROM auth_sessions").fetchall(), [("h1",)])
            self.assertEqual(c.exec_driver_sql("SELECT id FROM app_locks").fetchall(), [("dev_1",)])

    def test_0055_adds_gmail_mailboxes_one_per_address_and_connections_in_progress(self):
        from alembic import command
        db.init(self.path)
        tables = lambda c: set(sa.inspect(c).get_table_names())
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0054")
        with db.engine(self.path).begin() as c:
            self.assertFalse({"mailboxes", "mailbox_pending"} & tables(c))
            c.exec_driver_sql("INSERT INTO settings(key, value) VALUES ('ollama_url', 'http://localhost:11434'), ('ai_provider', 'ollama')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:
            self.assertEqual([col["name"] for col in sa.inspect(c).get_columns("mailboxes")],
                             ["id", "address", "token", "status", "last_error", "created", "owner_sub", "owner_email"])
            self.assertEqual([col["name"] for col in sa.inspect(c).get_columns("mailbox_pending")],
                             ["state", "started_by", "verifier", "created", "redirect_uri"])
            c.exec_driver_sql("INSERT INTO mailboxes(address, token, status, created) VALUES "
                              "('a@example.com', 'enc:v1:x', 'connected', 1), ('b@example.com', 'enc:v1:y', 'connected', 2)")
            self.assertEqual(c.exec_driver_sql("SELECT id, address FROM mailboxes ORDER BY id").fetchall(),
                             [(1, "a@example.com"), (2, "b@example.com")])
            c.exec_driver_sql("INSERT INTO mailbox_pending(state, started_by, verifier, created, redirect_uri) "
                              "VALUES ('s1', 'local', 'v1', 1, 'http://localhost:8765/api/mailboxes/callback')")
            self.assertEqual(c.exec_driver_sql("SELECT value FROM settings WHERE key = 'ollama_url'").scalar(), "http://localhost:11434")
        with self.assertRaises(sa.exc.IntegrityError), db.engine(self.path).begin() as c:   # one row per address
            c.exec_driver_sql("INSERT INTO mailboxes(address, token, status, created) VALUES ('a@example.com', 'z', 'connected', 3)")
        with db.engine(self.path).begin() as c:   # and back down: both go, the rest stays
            command.downgrade(db.alembic_config(c), "0054")
            self.assertFalse({"mailboxes", "mailbox_pending"} & tables(c))
            self.assertEqual(c.exec_driver_sql("SELECT value FROM settings WHERE key = 'ollama_url'").scalar(), "http://localhost:11434")

    def test_0056_removes_openrouters_settings_and_keeps_ollamas(self):
        from alembic import command
        db.init(self.path)
        kept = [("auto_ai_on_sync", "0"), ("last_llm_error", "Ollama HTTP 404: model not found"),
                ("ollama_model", "qwen2.5"), ("ollama_url", "http://localhost:11434"), ("retail_ai", "1")]
        gone = [("ai_provider", "ollama"), ("card_ai_model", "some/card-model"), ("churn_ai_web", "0"),
                ("llm_model", "some/model"), ("openrouter_api_key", "enc:v1:not-a-real-key")]
        rows = "SELECT key, value FROM settings ORDER BY key"
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0055")
            c.exec_driver_sql("DELETE FROM settings")
            c.execute(insert(Setting), [{"key": k, "value": v} for k, v in kept + gone])
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:
            self.assertEqual(c.exec_driver_sql(rows).fetchall(), kept)   # Ollama's address and model as they were
        with db.engine(self.path).begin() as c:   # and back down: only the provider comes back, for the address
            command.downgrade(db.alembic_config(c), "0055")
            self.assertEqual(c.exec_driver_sql(rows).fetchall(), sorted([*kept, ("ai_provider", "ollama")]))

    def test_0056_deletes_an_ollama_address_saved_while_openrouter_was_chosen(self):
        from alembic import command
        db.init(self.path)
        for provider in ([], [("ai_provider", "openrouter")]):   # unset, or anything but "ollama"
            with db.engine(self.path).begin() as c:
                command.downgrade(db.alembic_config(c), "0055")
                c.exec_driver_sql("DELETE FROM settings")
                c.execute(insert(Setting), [{"key": k, "value": v} for k, v in [*provider, ("ollama_model", "qwen2.5"), ("ollama_url", "http://old-host:11434"), ("retail_ai", "1")]])
            with db.engine(self.path).begin() as c:
                command.upgrade(db.alembic_config(c), "head")
            with db.engine(self.path).begin() as c:
                self.assertEqual(c.exec_driver_sql("SELECT key, value FROM settings ORDER BY key").fetchall(), [("retail_ai", "1")])

    def test_0057_adds_receipt_lookups_one_per_transaction(self):
        from alembic import command
        db.init(self.path)
        tables = lambda c: set(sa.inspect(c).get_table_names())
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0056")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("receipt_lookups", tables(c))
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('card', 'Card', 'credit')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount, description) "
                              "VALUES ('t1', 'card', '2026-09-20', -54.97, 'FERNHILL OUTFITTERS')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:
            self.assertEqual([col["name"] for col in sa.inspect(c).get_columns("receipt_lookups")],
                             ["tx_id", "tries", "last_try", "outcome", "mailbox_id", "message_id"])
            c.exec_driver_sql("INSERT INTO receipt_lookups(tx_id) VALUES ('t1')")
            self.assertEqual(c.exec_driver_sql("SELECT tx_id, tries, outcome FROM receipt_lookups").fetchall(), [("t1", 0, None)])
        with self.assertRaises(sa.exc.IntegrityError), db.engine(self.path).begin() as c:   # one row per transaction
            c.exec_driver_sql("INSERT INTO receipt_lookups(tx_id, tries) VALUES ('t1', 1)")
        with db.engine(self.path).begin() as c:   # and back down: it goes, the transaction stays
            command.downgrade(db.alembic_config(c), "0056")
            self.assertNotIn("receipt_lookups", tables(c))
            self.assertEqual(c.exec_driver_sql("SELECT id FROM transactions").fetchall(), [("t1",)])

    def test_0058_clears_the_browser_extensions_carta_error_and_keeps_the_apps(self):
        from alembic import command
        db.init(self.path)
        none_found = "Runway didn't find any grants in what it read from Carta. Download what it read "
        extensions = none_found + "(Settings -> Connections -> Browser extension -> Carta) so the reading can be fixed."
        apps = none_found + "(Settings → Services → Store imports → Carta) so the reading can be fixed."
        rest = [("carta_web_capture", secretbox.encrypt('[{"url": "https://app.carta.com/api/me/", "data": {}}]')),
                ("carta_web_last", "2026-11-02"), ("carta_web_last_via", "app")]

        def upgraded(error):   # the Carta settings after going up from 0057 with this error saved
            with db.engine(self.path).begin() as c:
                command.downgrade(db.alembic_config(c), "0057")
                c.execute(sa.delete(Setting).where(Setting.key.like("carta_web_%")))
                c.execute(insert(Setting), [{"key": k, "value": v} for k, v in [*rest, ("carta_web_last_error", error)]])
            with db.engine(self.path).begin() as c:
                command.upgrade(db.alembic_config(c), "head")
            with db.session(self.path) as conn:
                return conn.execute(select(Setting.key, Setting.value).where(Setting.key.like("carta_web_%"))
                                    .order_by(Setting.key)).fetchall()

        self.assertEqual(upgraded(extensions), rest)   # the extension's goes, the rest stays as it was
        self.assertEqual(drift(self.path), [])
        opened = db.session
        with mock.patch.dict(os.environ, {"RUNWAY_DATA": os.path.dirname(self.path)}), \
                mock.patch.object(db, "session", lambda p=None: opened(p or self.path)):
            status, _, raw = fetch(serve(self), "GET", "/api/equity")
        self.assertEqual(status, 200, raw)
        carta = json.loads(raw)["carta"]
        self.assertEqual((carta["web_error"], carta["web_last"], carta["web_via"], carta["web_capture"]),
                         (None, "2026-11-02", "app", True))
        with db.engine(self.path).begin() as c:   # and back down, it doesn't come back
            command.downgrade(db.alembic_config(c), "0057")
            self.assertEqual(c.execute(select(func.count()).select_from(Setting).where(Setting.key == "carta_web_last_error")).scalar(), 0)
        self.assertEqual(upgraded(apps), sorted([*rest, ("carta_web_last_error", apps)]))   # the iPhone app's own stays

    def test_0059_removes_repeated_amazon_charges_and_keeps_paired_ones(self):
        from alembic import command
        db.init(self.path)
        orders = [("amazon", n) for n in ("paired", "unpaired", "said-not", "applied", "apart", "chain", "refund", "both", "one")]
        orders += [("target", "9"), ("costco", "8"), ("receipt", "7")]
        rows: list[dict] = []

        def charges(order, day, numbers, amount=-4.77, **values):   # copies of one charge, numbered as an import numbers them
            retailer = dict((n, r) for r, n in orders)[order]
            rows.extend({"id": f"{retailer}|{order}|{day}|{round(amount * 100)}|{n}", "order_id": f"{retailer}:{order}", "date": day,
                         "amount": amount, "payment": "Visa ****1234", "tx_id": None, "match_source": None, "not_tx": None,
                         "applied": None, **values} for n in numbers)
        charges("paired", "2026-10-10", [4], tx_id="t1", match_source="auto", applied='{"category": "Shopping"}')
        charges("paired", "2026-10-10", [n for n in range(1, 12) if n != 4])   # 10 copies the same day, and 60 the next
        charges("paired", "2026-10-11", range(1, 61))
        charges("unpaired", "2026-10-10", range(1, 31))
        charges("unpaired", "2026-10-12", range(1, 31), not_tx="[]")   # (a pairing you undid and made again leaves an empty list)
        charges("said-not", "2026-10-10", [1], not_tx='["t2"]')
        charges("said-not", "2026-10-12", [1, 2])
        charges("applied", "2026-10-10", [2], applied='{"category": "Shopping"}')   # its transaction is gone
        charges("applied", "2026-10-10", [1])
        charges("apart", "2026-10-01", [1])      # 20 days apart: two charges
        charges("apart", "2026-10-21", [1])
        charges("chain", "2026-10-01", [1])      # each within 7 days of the next: copies of one
        charges("chain", "2026-10-08", [1])
        charges("chain", "2026-10-15", [1])
        charges("chain", "2026-10-23", [1])      # 8 days after the last: another
        charges("refund", "2026-10-10", [1])
        charges("refund", "2026-10-11", [1], amount=4.77)
        charges("refund", "2026-10-12", [1], amount=-4.78)
        charges("both", "2026-10-10", [1], tx_id="t3", match_source="auto")   # each its own transaction: both stay
        charges("both", "2026-10-12", [1], tx_id="t4", match_source="manual")
        charges("both", "2026-10-13", [1])
        charges("one", "2026-10-10", [1])
        others = len(rows)
        for order in ("9", "8", "7"):
            charges(order, "2026-10-10", range(1, 4))
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0058")
            c.execute(insert(schema.retail_orders), [{"id": f"{r}:{n}", "retailer": r, "order_number": n} for r, n in orders])
            c.execute(insert(schema.retail_charges), rows)
        read = lambda c: {r["id"]: dict(r) for r in c.execute(select(schema.retail_charges)).mappings()}
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
            left = read(c)
        self.assertEqual(sorted(left), sorted([
            "amazon|paired|2026-10-10|-477|4",
            "amazon|unpaired|2026-10-12|-477|1",
            "amazon|said-not|2026-10-10|-477|1",
            "amazon|applied|2026-10-10|-477|2",
            "amazon|apart|2026-10-01|-477|1", "amazon|apart|2026-10-21|-477|1",
            "amazon|chain|2026-10-15|-477|1", "amazon|chain|2026-10-23|-477|1",
            "amazon|refund|2026-10-10|-477|1", "amazon|refund|2026-10-11|477|1", "amazon|refund|2026-10-12|-478|1",
            "amazon|both|2026-10-10|-477|1", "amazon|both|2026-10-12|-477|1",
            "amazon|one|2026-10-10|-477|1", *(r["id"] for r in rows[others:])]))
        before = {r["id"]: r for r in rows}
        self.assertEqual(left, {i: before[i] for i in left})   # what's left is as it was
        self.assertEqual([i for i, r in before.items() if (r["tx_id"] or r["applied"] or r["not_tx"] not in (None, "[]"))
                          and i not in left], [])
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:   # and back down, and up again, nothing changes
            command.downgrade(db.alembic_config(c), "0058")
            self.assertEqual(read(c), left)
            command.upgrade(db.alembic_config(c), "head")
            self.assertEqual(read(c), left)

    def test_0053_removes_the_browser_extensions_key_and_sign_in_notifications_and_keeps_the_rest(self):
        from alembic import command
        db.init(self.path)
        who = "@0123456789abcdef"   # notify._log_key's prefix for a person, with sign-in (made up)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0052")
            c.execute(insert(Setting), [
                {"key": "retail_token_hash", "value": "0" * 64}, {"key": "retail_token_created", "value": "2026-11-01T09:00:00"},
                {"key": "retail_token_owner", "value": '{"sub": "u1", "email": null}'},
                {"key": "retail_token_used", "value": "2026-12-01T09:00:00"},
                {"key": "retail_last_amazon", "value": "2026-12-01T09:00:00"}, {"key": "retail_last_via_amazon", "value": "app"},
                {"key": "retail_last_target", "value": "2026-11-20T09:00:00"},   # the extension's: no via, and it stays so
                {"key": "carta_web_last", "value": "2026-12-01"}, {"key": "carta_web_last_via", "value": "app"},
                {"key": "notify_prefs:u1", "value": json.dumps({"card_due": False, "ext_signin": False})}])
            c.execute(insert(schema.notify_log), [
                {"key": "extsignin:amazon", "sent": 1.0, "title": "Sign in to Amazon for Runway"},
                {"key": "extsignin:carta:resumed", "sent": 2.0, "title": "Sign in to Carta for Runway"},
                {"key": f"{who}:extsignin:target", "sent": 3.0, "title": "Sign in to Target for Runway"},
                {"key": f"{who}:extsignin:costco:resumed", "sent": 4.0, "title": "Sign in to Costco for Runway"},
                {"key": f"{who}:card:visa:2026-12-15", "sent": 5.0, "title": "Visa payment due"},
                {"key": "syncfail:2026-12-01", "sent": 6.0, "title": "Runway can't sync with your bank"},
                {"key": "card:extsignin:2026-12-15", "sent": 7.0, "title": "A card named like it"}])
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            self.assertEqual(conn.execute(select(Setting.key, Setting.value).where(Setting.key.like("retail_%") | Setting.key.like("carta_web_%")
                                                 | (Setting.key == "notify_prefs:u1")).order_by(Setting.key)).fetchall(),
                             [("carta_web_last", "2026-12-01"), ("carta_web_last_via", "app"),
                              ("notify_prefs:u1", json.dumps({"card_due": False, "ext_signin": False})),   # left: prefs ignores it
                              ("retail_last_amazon", "2026-12-01T09:00:00"), ("retail_last_target", "2026-11-20T09:00:00"),
                              ("retail_last_via_amazon", "app")])
            self.assertEqual(conn.execute(select(schema.notify_log.c.key).order_by(schema.notify_log.c.sent)).scalars(),
                             [f"{who}:card:visa:2026-12-15", "syncfail:2026-12-01", "card:extsignin:2026-12-15"])
        with db.engine(self.path).begin() as c:   # and back down, nothing comes back
            command.downgrade(db.alembic_config(c), "0051")
            self.assertEqual(c.execute(select(func.count()).select_from(Setting).where(Setting.key.like("retail_token_%"))).scalar(), 0)

    def test_0060_adds_the_read_note_and_asks_again_for_recent_amazon_orders_without_items(self):
        from alembic import command
        db.init(self.path)
        ago = lambda days: (date.today() - timedelta(days=days)).isoformat()
        # {order: (details, attempts, placed, its charges' dates, attempts after)}
        orders = {"amazon:recent": (0, 3, None, [ago(5), ago(10)], 0),
                  "amazon:null": (None, 3, None, [ago(10)], 0),
                  "amazon:placed": (0, 2, ago(59), [], 0),
                  "amazon:old": (0, 3, None, [ago(90)], 3),
                  "amazon:still-charged": (0, 3, None, [ago(62), ago(10)], 3),      # its first charge is what counts
                  "amazon:placed-long-ago": (0, 3, ago(90), [ago(10)], 3),          # and only when it has no placed date
                  "amazon:undated": (0, 3, None, [], 3),
                  "amazon:read": (1, 2, ago(12), [ago(10)], 2),
                  "target:recent": (0, 3, ago(10), [ago(10)], 3),
                  "costco:recent": (0, 3, ago(10), [ago(10)], 3)}
        cols = lambda c: [col["name"] for col in sa.inspect(c).get_columns("retail_orders")]
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0059")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("read_note", cols(c))
            for oid, (details, attempts, placed, charges, _) in orders.items():
                retailer, number = oid.split(":")
                c.execute(insert(schema.retail_orders).values(id=oid, retailer=retailer, order_number=number, details=details,
                                                              attempts=attempts, placed=placed, updated="2026-01-02 03:04:05"))
                for n, day in enumerate(charges):
                    c.execute(insert(schema.retail_charges).values(id=f"{oid}|{n}", order_id=oid, date=day, amount=-4.77))
            c.execute(insert(schema.retail_items).values(order_id="amazon:read", title="Desk lamp", amount=4.77))
        rows = "SELECT id, details, attempts, placed, updated FROM retail_orders ORDER BY id"
        with db.engine(self.path).begin() as c:
            before = c.exec_driver_sql(rows).fetchall()
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        after = [(oid, details, orders[oid][4], placed, updated) for oid, details, _, placed, updated in before]
        kept = lambda c: [c.execute(select(func.count()).select_from(t)).scalar() for t in (schema.retail_charges, schema.retail_items)]
        with db.engine(self.path).begin() as c:
            self.assertEqual(cols(c)[-1], "read_note")
            self.assertEqual([tuple(r) for r in c.exec_driver_sql(rows)], after)
            self.assertEqual(c.exec_driver_sql("SELECT DISTINCT read_note FROM retail_orders").fetchall(), [(None,)])
            children = kept(c)
            self.assertEqual(children, [sum(len(o[3]) for o in orders.values()), 1])
        with db.engine(self.path).begin() as c:   # and back down: the column goes, the rest stays (the attempts too)
            command.downgrade(db.alembic_config(c), "0059")
            self.assertNotIn("read_note", cols(c))
            self.assertEqual([tuple(r) for r in c.exec_driver_sql(rows)], after)
            self.assertEqual(kept(c), children)

    def test_0054_adds_where_a_purchase_was_made_and_the_transactions_already_there_have_none(self):
        from alembic import command
        db.init(self.path)
        cols = lambda c: {col["name"] for col in sa.inspect(c).get_columns("transactions")}
        rows = "SELECT id, posted, amount, payee, category, notes FROM transactions ORDER BY id"
        kept = [("chk|2", "2026-12-02", -9.0, "Web Shop", None, None),
                ("chk|pl:t1", "2026-12-01", -24.5, "Corner Grocer", "Groceries", "weekly shop")]
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0053")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("channel", cols(c))
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('chk', 'Checking', 'checking')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount, payee, category, notes) VALUES "
                              "('chk|pl:t1', 'chk', '2026-12-01', -24.5, 'Corner Grocer', 'Groceries', 'weekly shop'), "
                              "('chk|2', 'chk', '2026-12-02', -9.0, 'Web Shop', NULL, NULL)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:
            self.assertEqual(c.exec_driver_sql(rows).fetchall(), kept)
            self.assertEqual(c.exec_driver_sql("SELECT id, channel FROM transactions ORDER BY id").fetchall(),
                             [("chk|2", None), ("chk|pl:t1", None)])   # not filled in: a sync sets it as it reads one
            c.exec_driver_sql("UPDATE transactions SET channel = 'in_store' WHERE id = 'chk|pl:t1'")
        with db.engine(self.path).begin() as c:   # and back down: the column goes, the transactions stay as they were
            command.downgrade(db.alembic_config(c), "0053")
            self.assertNotIn("channel", cols(c))
            self.assertEqual(c.exec_driver_sql(rows).fetchall(), kept)

    def test_0047_plaid_refresh_switch_from_the_accounts_already_stored(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0046")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("refresh", {col["name"] for col in sa.inspect(c).get_columns("plaid_items")})
            c.exec_driver_sql("INSERT INTO plaid_items(item_id, access_token, products) VALUES "
                              "('bank', 't1', 'transactions,liabilities'), ('cards', 't2', 'transactions'), "
                              "('empty', 't3', 'transactions'), ('inv', 't4', 'investments'), ('odd', 't5', 'transactions')")
            c.exec_driver_sql("INSERT INTO plaid_accounts(plaid_account_id, item_id, type) VALUES "
                              "('b1', 'bank', 'credit'), ('b2', 'bank', 'depository'), "   # a card and a checking account
                              "('c1', 'cards', 'credit'), ('c2', 'cards', 'credit'), "     # cards only
                              "('o1', 'odd', NULL)")                                        # Plaid didn't say
        with db.engine(self.path).begin() as c:   # to 0047 only: 0050 drops these columns again
            command.upgrade(db.alembic_config(c), "0047")
            got = {r[0]: tuple(r[1:]) for r in c.exec_driver_sql(
                "SELECT item_id, refresh, refresh_failures, refresh_paused, refresh_paused_at FROM plaid_items")}
            self.assertEqual(got, {"bank": (1, 0, None, None), "cards": (0, 0, None, None), "empty": (None, 0, None, None),
                                   "inv": (None, 0, None, None), "odd": (1, 0, None, None)})
        with db.engine(self.path).begin() as c:   # and back down, the connections as they were
            command.downgrade(db.alembic_config(c), "0046")
            self.assertFalse({"refresh", "refresh_failures", "refresh_paused", "refresh_paused_at"}
                             & {col["name"] for col in sa.inspect(c).get_columns("plaid_items")})
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM plaid_items").scalar(), 5)

    def test_0052_drops_app_locks_and_keeps_the_sign_ins(self):
        from alembic import command
        db.init(self.path)
        tables = lambda c: set(sa.inspect(c).get_table_names())
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0051")
        with db.engine(self.path).begin() as c:
            self.assertIn("app_locks", tables(c))
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, email, created, expires) "
                              "VALUES ('h1', 'u1', 'me@example.com', 1, 2), ('h2', 'u1', 'me@example.com', 1, 2)")
            c.exec_driver_sql("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, unlocked_until, "
                              "created, key_share) VALUES ('dev_1', 'h1', 'Y3JlZA', 'a2V5', -7, 60, 5.5, 1, 'enc:v1:x')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.engine(self.path).begin() as c:
            self.assertNotIn("app_locks", tables(c))   # the lock and its key share go...
            self.assertEqual(c.exec_driver_sql("SELECT token_hash FROM auth_sessions ORDER BY token_hash").fetchall(),
                             [("h1",), ("h2",)])     # ... the sign-ins stay, as if it had never been on
        with db.engine(self.path).begin() as c:   # and back down: the table again, empty, as 0044 and 0051 left it
            command.downgrade(db.alembic_config(c), "0051")
            self.assertIn("key_share", {col["name"] for col in sa.inspect(c).get_columns("app_locks")})
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM app_locks").scalar(), 0)
            c.exec_driver_sql("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, created) "
                              "VALUES ('dev_2', 'h2', 'Y3JlZA', 'a2V5', -7, 60, 1)")
            c.exec_driver_sql("DELETE FROM auth_sessions WHERE token_hash = 'h2'")   # and it goes with its sign-in again
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM app_locks").scalar(), 0)

    def test_0044_adds_the_key_share_to_app_locks_and_it_goes_with_the_row(self):
        from alembic import command
        db.init(self.path)
        cols = lambda c: {col["name"] for col in sa.inspect(c).get_columns("app_locks")}
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0043")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("key_share", cols(c))
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, email, created, expires) "
                              "VALUES ('h1', 'u1', 'me@example.com', 1, 2)")
            c.exec_driver_sql("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, unlocked_until, "
                              "created) VALUES ('dev_1', 'h1', 'Y3JlZA', 'a2V5', -7, 60, 5.5, 1)")
        with db.engine(self.path).begin() as c:   # to 0044 only: 0052 drops the table
            command.upgrade(db.alembic_config(c), "0044")
            self.assertEqual(c.exec_driver_sql("SELECT id, credential_id, unlocked_until, key_share FROM app_locks").fetchall(),
                             [("dev_1", "Y3JlZA", 5.5, None)])   # the lock as it was, without a share until asked
            c.exec_driver_sql("UPDATE app_locks SET key_share = 'enc:v1:x'")
            c.exec_driver_sql("DELETE FROM auth_sessions")   # the share goes with the row, which goes with the sign-in
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM app_locks").scalar(), 0)
        with db.engine(self.path).begin() as c:   # and back down
            command.downgrade(db.alembic_config(c), "0043")
            self.assertNotIn("key_share", cols(c))
            self.assertIn("app_locks", sa.inspect(c).get_table_names())

    def test_0043_adds_app_locks_that_go_with_their_sign_in(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0042")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("app_locks", sa.inspect(c).get_table_names())
            c.exec_driver_sql("INSERT INTO auth_sessions(token_hash, sub, email, created, expires) "
                              "VALUES ('h1', 'u1', 'me@example.com', 1, 2), ('h2', 'u1', 'me@example.com', 1, 2)")
        with db.engine(self.path).begin() as c:   # to 0043 only: 0052 drops the table
            command.upgrade(db.alembic_config(c), "0043")
        with db.engine(self.path).begin() as c:
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM auth_sessions").scalar(), 2)   # sign-ins stay
            ins = ("INSERT INTO app_locks(id, session, credential_id, public_key, alg, idle, created) "
                   "VALUES ('{}', '{}', 'Y3JlZA', 'a2V5', -7, 60, 1)")
            c.exec_driver_sql(ins.format("dev_1", "h1"))
            self.assertEqual(c.exec_driver_sql("SELECT sign_count, unlocked_until FROM app_locks").fetchone()[:],
                             (0, None))   # a new lock: no counter yet, and locked
            with self.assertRaises(sa.exc.IntegrityError):   # a lock belongs to a sign-in that's there
                with c.begin_nested():
                    c.exec_driver_sql(ins.format("dev_2", "nobody"))
            with self.assertRaises(sa.exc.IntegrityError):   # and a sign-in has one at most
                with c.begin_nested():
                    c.exec_driver_sql(ins.format("dev_3", "h1"))
            c.exec_driver_sql("DELETE FROM auth_sessions WHERE token_hash = 'h1'")   # and goes with it
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM app_locks").scalar(), 0)
        with db.engine(self.path).begin() as c:   # and back down
            command.downgrade(db.alembic_config(c), "0042")
            self.assertNotIn("app_locks", sa.inspect(c).get_table_names())
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM auth_sessions").scalar(), 1)

    def test_0042_adds_budget_months_and_keeps_every_budget_as_it_was(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0041")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("budget_months", sa.inspect(c).get_table_names())
            c.exec_driver_sql("INSERT INTO budgets(category, amount, rollover_from) VALUES ('Groceries', 450.5, '2026-03'), "
                              "('Travel', 100, NULL)")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        with db.session(self.path) as conn:
            from runway.domain import budgets
            rows = budgets.load(conn)
            self.assertEqual({k: (r["amount"], r["rollover_from"], r["months"]) for k, r in rows.items()},
                             {"Groceries": (450.5, "2026-03", {}), "Travel": (100.0, None, {})})
            self.assertEqual([budgets.amount_in(rows["Groceries"], m) for m in ("2025-01", "2026-12")], [450.5, 450.5])
            conn.execute(insert(MonthBudget).values(category="Travel", month="2026-12", amount=900))
            self.assertEqual(budgets.amount_in(budgets.load(conn)["Travel"], "2026-12"), 900.0)
            with self.assertRaises(sa.exc.IntegrityError):   # a month's amount belongs to a budget that's there
                with conn.sa.begin_nested():
                    conn.execute(insert(MonthBudget).values(category="Nowhere", month="2026-12", amount=1))
            conn.execute(sa.delete(schema.budgets).where(schema.budgets.c.category == "Travel"))   # and goes with it
            self.assertEqual(conn.execute(select(func.count()).select_from(MonthBudget)).scalar(), 0)
        with db.engine(self.path).begin() as c:   # and back down
            command.downgrade(db.alembic_config(c), "0041")
            self.assertNotIn("budget_months", sa.inspect(c).get_table_names())
            self.assertEqual(c.exec_driver_sql("SELECT count(*) FROM budgets").scalar(), 1)

    def test_0039_moves_categories_nested_too_deep_up(self):
        # Deeper nesting was briefly allowed: Runway flattened it at every start; now this migration does, once.
        from alembic import command
        from runway.domain import categories
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0038")
            c.exec_driver_sql("INSERT INTO categories(name, parent) VALUES ('Food', NULL), ('Eating Out', 'Food'), "
                              "('Burgers', 'Eating Out'), ('Sliders', 'Burgers'), ('Lost', 'Gone'), ('Lost Too', 'Lost'), "
                              "('Under Lost', 'Lost Too'), ('Loop A', 'Loop B'), ('Loop B', 'Loop A')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            parents = dict(conn.execute(select(Category.name, Category.parent)).fetchall())
            self.assertEqual({k: parents[k] for k in ("Food", "Eating Out", "Burgers", "Sliders", "Lost", "Lost Too", "Under Lost",
                                                      "Loop A", "Loop B")},
                             {"Food": None, "Eating Out": "Food", "Burgers": "Food", "Sliders": "Food",
                              "Lost": "Gone", "Lost Too": "Lost", "Under Lost": "Lost",   # an orphan counts as top-level
                              "Loop A": "Loop B", "Loop B": "Loop A"})                    # a loop is left alone
            self.assertTrue(all(c["depth"] <= 1 for c in categories.all_categories(conn) if not c["name"].startswith("Loop")))

    def test_0040_keeps_a_copy_then_removes_what_refers_to_nothing(self):
        import contextlib
        import io
        import stat
        from alembic import command
        from runway.storage import backup
        data = scratch_dir(self)   # where a Postgres database's copy goes (RUNWAY_DATA); a SQLite one's is beside it
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0039")
        with db.engine(self.path).begin() as c:
            for sql in (
                "INSERT INTO accounts(id, name, kind, pay_from) VALUES ('chk', 'Checking', 'checking', NULL), "
                "('cc', 'Visa', 'credit', 'gone'), ('pl:p1', 'Brokerage', 'investment', NULL)",
                "INSERT INTO transactions(id, account_id, posted, amount, recurring_id) VALUES ('chk|1', 'chk', '2026-09-01', -5, 7), "
                "('gone|1', 'gone', '2026-09-01', -9.99, NULL), ('gone|2', 'gone', '2026-09-02', -1, NULL)",
                "INSERT INTO tx_splits(tx_id, amount, category) VALUES ('gone|1', -5, 'Groceries'), ('chk|1', -5, 'Groceries')",
                "INSERT INTO retail_orders(id, retailer, order_number) VALUES ('amazon:1', 'amazon', '1')",
                "INSERT INTO retail_charges(id, order_id, date, amount, tx_id, match_source, applied) VALUES "
                "('amazon:1:a', 'amazon:1', '2026-09-01', -9.99, 'gone|1', 'auto', '{}'), "
                "('amazon:2:a', 'amazon:2', '2026-09-01', -3, NULL, NULL, NULL)",
                "INSERT INTO recurring(id, name, account_id, amount, frequency, anchor_date) VALUES "
                "(7, 'Streaming', 'gone', -9.99, 'monthly', '2026-09-01'), (8, 'Rent', 'chk', -1500, 'monthly', '2026-09-01')",
                "INSERT INTO overrides(key, amount) VALUES ('rec:7:2026-10-01', -12), ('rec:8:2026-10-01', -1400), "
                "('card:gone:2026-10-05', -50), ('stmt:pl:gone:2026-09-10', 60), ('card:cc:2026-10-05', -40), "
                "('card:pl:p1:2026-10-05', -1)",
                "INSERT INTO recurring_dismissed(key) VALUES ('rec:7:2026-08-01'), ('rec:8:2026-08-01')",
                "INSERT INTO rules(match, category, account_id) VALUES ('cafe', 'Coffee & Snacks', 'gone'), ('rent', 'Rent', 'chk')",
                "INSERT INTO manual_statements(account_id, statement_date, balance, due_date) VALUES "
                "('gone', '2026-09-10', 10, '2026-10-05'), ('cc', '2026-09-10', 20, '2026-10-05')",
                "INSERT INTO categories(name, pay_with) VALUES ('Crafts', 'gone'), ('Pottery', 'cc')",
                "INSERT INTO assets(id, name, kind, loan_account_id) VALUES (1, 'Home', 'home', 'gone')",
                "INSERT INTO asset_values(asset_id, date, value) VALUES (1, '2026-09-01', 400000), (99, '2026-09-01', 1)",
                "INSERT INTO churn_cards(id, owner, issuer, product, opened_on, account_id, changed_from) VALUES "
                "(1, 'Alex', 'chase', 'Sapphire', '2025-01-01', 'gone', 999), (2, 'Alex', 'chase', 'Freedom', '2025-01-01', 'cc', NULL)",
                "INSERT INTO churn_rates(card_id, category, multiplier) VALUES (1, 'Travel', 2), (999, 'Travel', 3)",
                "INSERT INTO churn_benefits(id, card_id, name) VALUES (5, 999, 'Lounge'), (6, 1, 'Credit')",
                "INSERT INTO churn_benefit_uses(benefit_id, period_start, used_on) VALUES (5, '2026-01-01', '2026-01-02'), "
                "(6, '2026-01-01', '2026-01-02')",
                "INSERT INTO equity_grants(id, company_id, kind, quantity) VALUES ('g1', 'nobody', 'rsu', 10)",
                "INSERT INTO settings(key, value) VALUES ('card_pay_mode:gone', 'fixed'), ('card_apr:pl:gone', '20'), "
                "('card_apr:cc', '24.99')",
            ):
                c.exec_driver_sql(sql)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"RUNWAY_DATA": data}), contextlib.redirect_stdout(out), \
                db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        log = out.getvalue()
        # What went is logged as counts by table, never ids or values.
        self.assertIn("removed 2 rows from transactions", log)
        self.assertIn("cleared what 1 row in transactions referred to", log)
        self.assertNotRegex(log, r"gone|9\.99|Streaming|amazon|cafe")
        # A copy of everything first, private, that restores what was there.
        where = data if db.using_postgres() else os.path.dirname(self.path)
        copies = [f for f in os.listdir(where) if f.startswith("runway-before-migration-0040-")]
        self.assertEqual(len(copies), 1)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(where, copies[0])).st_mode), 0o600)
        with open(os.path.join(where, copies[0]), "rb") as f:
            kept = backup.load(f.read())
        self.assertEqual(kept["revision"], "0039")
        self.assertEqual(len(kept["tables"]["transactions"]["rows"]), 3)
        with db.engine(self.path).begin() as c:
            # raw SQL: what the migration left, on the raw connection (text() so Postgres takes LIKE's %)
            q = lambda sql: sorted(tuple(r) for r in c.execute(sa.text(sql)).fetchall())
            self.assertEqual(q("SELECT id, recurring_id FROM transactions"), [("chk|1", None)])
            self.assertEqual(q("SELECT tx_id FROM tx_splits"), [("chk|1",)])
            self.assertEqual(q("SELECT id, tx_id, match_source, applied FROM retail_charges"), [("amazon:1:a", None, None, None)])
            self.assertEqual(q("SELECT id FROM recurring"), [(8,)])
            self.assertEqual(q("SELECT key FROM overrides"), [("card:cc:2026-10-05",), ("card:pl:p1:2026-10-05",), ("rec:8:2026-10-01",)])
            self.assertEqual(q("SELECT key FROM recurring_dismissed"), [("rec:8:2026-08-01",)])
            self.assertEqual(q("SELECT account_id FROM rules"), [("chk",)])
            self.assertEqual(q("SELECT account_id FROM manual_statements"), [("cc",)])
            self.assertEqual(q("SELECT name, pay_with FROM categories WHERE name IN ('Crafts', 'Pottery')"), [("Crafts", None), ("Pottery", "cc")])
            self.assertEqual(q("SELECT id, pay_from FROM accounts WHERE id = 'cc'"), [("cc", None)])
            self.assertEqual(q("SELECT name, loan_account_id FROM assets"), [("Home", None)])
            self.assertEqual(q("SELECT asset_id FROM asset_values"), [(1,)])
            self.assertEqual(q("SELECT id, account_id, changed_from FROM churn_cards"), [(1, None, None), (2, "cc", None)])
            self.assertEqual(q("SELECT card_id FROM churn_rates"), [(1,)])
            self.assertEqual(q("SELECT id FROM churn_benefits"), [(6,)])
            self.assertEqual(q("SELECT benefit_id FROM churn_benefit_uses"), [(6,)])
            self.assertEqual(q("SELECT id FROM equity_grants"), [])
            self.assertEqual(q("SELECT key FROM settings WHERE key LIKE 'card_%'"), [("card_apr:cc",)])
        # From now on the database keeps it so.
        with db.session(self.path) as conn, self.assertRaises(sa.exc.IntegrityError):
            conn.execute(insert(Transaction).values(id="x|1", account_id="nobody", posted="2026-09-01", amount=-1))
        with db.session(self.path) as conn:
            conn.execute(sa.delete(Account).where(Account.id == "chk"))
            self.assertEqual(conn.execute(select(func.count()).select_from(Transaction)).scalar(), 0)   # CASCADE
            self.assertEqual(conn.execute(select(func.count()).select_from(Rule)).scalar(), 0)
            self.assertEqual(conn.execute(select(func.count()).select_from(Recurring)).scalar(), 0)
            conn.execute(sa.delete(Account).where(Account.id == "cc"))
            self.assertIsNone(conn.execute(select(Category.pay_with).where(Category.name == "Pottery")).scalar())   # SET NULL
            self.assertIsNone(conn.execute(select(ChurnCard.account_id).where(ChurnCard.id == 2)).scalar())
        with db.engine(self.path).begin() as c:   # and back down: the keys go
            command.downgrade(db.alembic_config(c), "0039")
            self.assertEqual([fk for t in ("transactions", "churn_cards") for fk in sa.inspect(c).get_foreign_keys(t)], [])

    def test_0040_saves_no_copy_when_nothing_refers_to_nothing(self):
        from alembic import command
        data = scratch_dir(self)
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0039")
            c.exec_driver_sql("INSERT INTO accounts(id, name) VALUES ('chk', 'Checking')")
            c.exec_driver_sql("INSERT INTO transactions(id, account_id, posted, amount) VALUES ('chk|1', 'chk', '2026-09-01', -5)")
        with mock.patch.dict(os.environ, {"RUNWAY_DATA": data}), db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        for where in (data, os.path.dirname(self.path)):
            self.assertFalse([f for f in os.listdir(where) if f.startswith("runway-before-migration")])
        with db.session(self.path) as conn:
            self.assertEqual(conn.execute(select(Transaction.id)).scalars(), ["chk|1"])

    def test_0041_gives_recurring_items_a_category_they_start_without(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0040")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("category", {col["name"] for col in sa.inspect(c).get_columns("recurring")})
            c.exec_driver_sql("INSERT INTO accounts(id, name, kind) VALUES ('chk', 'Checking', 'checking')")
            c.exec_driver_sql("INSERT INTO recurring(id, name, account_id, amount, frequency, anchor_date) "
                              "VALUES (1, 'Water', 'chk', -40, 'monthly', '2026-09-05')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        with db.session(self.path) as conn:
            self.assertEqual(tuple(conn.execute(select(Recurring.name, Recurring.category)).fetchone()), ("Water", None))
        self.assertEqual(drift(self.path), [])

    @unittest.skipIf(db.using_postgres(), "SQLite only: it makes a table again to change it")
    def test_migrating_doesnt_cascade_on_sqlite(self):
        # Batch mode drops the old copy of a table it changes; with foreign keys on, that would take every row referring
        # to it along. db.migrate keeps them off while it migrates.
        from alembic import command
        db.init(self.path)
        with db.session(self.path) as conn:
            conn.execute(insert(Account).values(id="chk", name="Checking"))
            conn.execute(insert(Transaction).values(id="chk|1", account_id="chk", posted="2026-09-01", amount=-5))
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0036")   # 0038's way back remakes accounts
        db.migrate(self.path)
        with db.session(self.path) as conn:
            self.assertEqual(conn.execute(select(Transaction.id)).scalars(), ["chk|1"])
            self.assertEqual(conn.sa.exec_driver_sql("PRAGMA foreign_keys").scalar(), 1)   # and on again for everything else

    def test_0037_gives_each_side_of_a_plaid_connection_its_own_error_and_time(self):
        from alembic import command
        db.init(self.path)
        with db.engine(self.path).begin() as c:
            command.downgrade(db.alembic_config(c), "0036")
        with db.engine(self.path).begin() as c:
            self.assertNotIn("inv_error", {x["name"] for x in sa.inspect(c).get_columns("plaid_items")})
            c.exec_driver_sql("INSERT INTO plaid_items(item_id, access_token, products, last_sync, error) VALUES "
                              "('inv', 't', 'investments', '2026-09-01 10:00:00', 'ITEM_LOGIN_REQUIRED'), "
                              "('old', 't', NULL, '2026-09-02 10:00:00', NULL), "
                              "('bank', 't', 'liabilities,transactions', '2026-09-03 10:00:00', 'X'), "
                              "('cards', 't', 'liabilities', NULL, 'Y'), "
                              "('mix', 't', 'investments,transactions', '2026-09-04 10:00:00', 'Z')")
        with db.engine(self.path).begin() as c:
            command.upgrade(db.alembic_config(c), "head")
        self.assertEqual(drift(self.path), [])
        cols = "item_id, last_sync, error, inv_last_sync, inv_error"
        with db.engine(self.path).begin() as c:
            got = {r[0]: tuple(r[1:]) for r in c.exec_driver_sql(f"SELECT {cols} FROM plaid_items")}
        self.assertEqual(got, {"inv": (None, None, "2026-09-01 10:00:00", "ITEM_LOGIN_REQUIRED"),
                               "old": (None, None, "2026-09-02 10:00:00", None),
                               "bank": ("2026-09-03 10:00:00", "X", None, None),
                               "cards": (None, "Y", None, None),
                               "mix": ("2026-09-04 10:00:00", "Z", None, None)})   # only ever synced as a bank one
        with db.engine(self.path).begin() as c:   # and back down: each gets the side it was synced as
            c.exec_driver_sql("UPDATE plaid_items SET inv_error = 'W', inv_last_sync = '2026-09-05 10:00:00' WHERE item_id = 'mix'")
            command.downgrade(db.alembic_config(c), "0036")
            got = {r[0]: tuple(r[1:]) for r in c.exec_driver_sql("SELECT item_id, last_sync, error FROM plaid_items")}
        self.assertEqual(got, {"inv": ("2026-09-01 10:00:00", "ITEM_LOGIN_REQUIRED"), "old": ("2026-09-02 10:00:00", None),
                               "bank": ("2026-09-03 10:00:00", "X"), "cards": (None, "Y"), "mix": ("2026-09-04 10:00:00", "Z")})

    @unittest.skipUnless(db.using_postgres(), "Postgres only: SQLite has one writer at a time anyway")
    def test_processes_starting_together_take_turns_migrating(self):
        # Several copies of Runway (or parallel tests) starting on one empty Postgres database used to collide creating
        # alembic_version ("duplicate key value violates unique constraint pg_type_typname_nsp_index").
        import threading
        errors = []

        def start(path):
            try:
                db.migrate(path)
            except Exception as e:
                errors.append(e)
        path = database_path(self, "together.db")   # on Postgres the path only picks the test's own schema
        threads = [threading.Thread(target=start, args=(path,)) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertFalse([t for t in threads if t.is_alive()], "the migrations are stuck waiting on each other")
        self.assertEqual(errors, [])
        self.assertEqual(drift(path), [])

    @unittest.skipUnless(db.using_postgres(), "Postgres only: the lock is Postgres's")
    def test_a_tests_own_schema_migrates_without_waiting_for_another(self):
        # Each test's own schema has its own lock, so parallel tests don't all queue on one (the whole Postgres run
        # used to wait on it). Two migrations of the same schema still take turns (the test above).
        import threading
        held, free = database_path(self, "held.db"), database_path(self, "free.db")
        db.migrate(held)
        with db.engine(held).connect() as other:                            # hold held's lock, as a migration would
            other.exec_driver_sql(f"SELECT pg_advisory_xact_lock({db.SCHEMA_LOCK}, hashtext(current_schema()))")
            waiting = threading.Thread(target=db.migrate, args=(held,))
            waiting.start()
            db.migrate(free)                                                 # another schema: doesn't wait
            self.assertEqual(drift(free), [])
            waiting.join(1)
            self.assertTrue(waiting.is_alive())                             # the same schema: waits for its turn
            other.rollback()                                                  # the lock goes with the transaction
        waiting.join(30)
        self.assertFalse(waiting.is_alive())

    def test_connection_wrapper(self):
        db.init(self.path)
        with db.session(self.path) as conn:
            r = conn.execute(insert(Rule).values(match="50% off", category="Shopping"))
            self.assertTrue(r.lastrowid)
            row = conn.execute(select(Rule.id, Rule.match).where(Rule.match.like("50%"))).fetchone()
            self.assertEqual((row[0], row["match"], dict(row)["id"]), (r.lastrowid, "50% off", r.lastrowid))
            self.assertEqual(conn.execute(select(db.instr("hello", "ll"))).fetchone()[0], 3)
            conn.execute(insert(Setting).values(key="n", value=5))   # loose typing, as in SQLite
            self.assertEqual(db.get_setting(conn, "n"), "5")


if __name__ == "__main__":
    unittest.main()
