"""The Churning page's API handlers (runway/server/api/churning.py), on the sample data plus a few cards, and Which card?'s
store lookup token (runway/server/api/storelookup.py), on its own and through a signed-in server."""
import http.client
import json
import os
import time
import unittest
import urllib.parse
from datetime import date, timedelta
from unittest import mock

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from sqlalchemy import insert, select

from runway import oidc
from runway.domain import demo
from runway.server.api import churning as api
from runway.server.api import state as state_api
from runway.server.api import storelookup as lookup
from runway.server.common import ApiError, _current
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.storage.models import AuthSession, Setting, User
from tests.shared import TODAY, DbCase, ServerCase, fetch, freeze_today, use_store_lookup

# (date.today() is frozen at shared.TODAY in each test's setUp: the handlers read the clock too)


def q(**kw):
    return {k: [str(v)] for k, v in kw.items()}


class ChurningApiTests(DbCase):
    def setUp(self):
        super().setUp()
        freeze_today(self)
        demo.seed(self.c, TODAY)
        self.c.execute(insert(User).values(sub="u1", first_name="Alex", last_seen=1))

    def add(self, **body):
        return api.api_churn_card_add(self.c, {}, {"owner": "Alex", "issuer": "chase", "opened_on": TODAY.isoformat(), **body})["id"]

    def test_overview_and_cards(self):
        opened = (TODAY - timedelta(days=20)).isoformat()
        gold = self.add(issuer="amex", product="Gold", opened_on=opened, account_id="demo-card", currency="mr",
                        bonus=60000, bonus_spend=6000, annual_fee=325)
        self.add(owner="Sam", product="Freedom Unlimited", authorized_user=True)
        api.api_churn_rate(self.c, {}, {"category": "Groceries", "multiplier": 4}, str(gold))
        api.api_churn_task_add(self.c, {}, {"card_id": gold, "due_on": TODAY.isoformat(), "action": "Downgrade"})
        out = api.api_churning(self.c, {}, {})
        self.assertEqual(out["people"], ["Alex", "Sam"])
        self.assertEqual([c["product"] for c in out["cards"]], ["Gold", "Freedom Unlimited"])
        g = out["cards"][0]
        self.assertGreater(g["spent"], 0)
        self.assertEqual((g["bonus_state"], g["rates"]), ("active", [{"category": "Groceries", "multiplier": 4.0, "portal_only": False}]))
        self.assertEqual(out["five24"]["Sam"]["count"], 0)
        self.assertEqual(out["five24"]["Alex"]["count"], 1)
        self.assertEqual(out["upcoming"][0]["kind"], "task")
        self.assertIn("demo-card", [a["id"] for a in out["accounts"]])
        self.assertIn("chase", [i["key"] for i in out["issuers"]])
        self.assertIn("ur", [c["key"] for c in out["currencies"]])
        api.api_churn_card_update(self.c, {}, {"status": "closed", "closed_on": TODAY.isoformat()}, str(gold))
        self.assertEqual(api.api_churning(self.c, {}, {})["cards"][0]["status"], "closed")
        api.api_churn_card_remove(self.c, {}, {}, str(gold))
        self.assertEqual(len(api.api_churning(self.c, {}, {})["cards"]), 1)

    def test_card_added_with_its_benefits(self):
        cid = self.add(product="Sapphire Reserve", annual_fee=795, benefits=[
            {"name": "Travel credit", "kind": "credit", "amount": 300, "period": "annual"}, {"preset": "priority_pass"}])
        card = next(c for c in api.api_churning(self.c, {}, {})["cards"] if c["id"] == cid)
        self.assertEqual(len(card["benefits"]), 2)
        self.assertIn(("Travel credit", 300.0), [(b["name"], b["amount"]) for b in card["benefits"]])

    def test_a_refused_benefit_refuses_the_whole_card(self):
        before = len(api.api_churning(self.c, {}, {})["cards"])
        with self.assertRaisesRegex(ApiError, "name"), self.c.sa.begin_nested():
            self.add(product="Gone", benefits=[{"name": "Fine"}, {"name": " "}])
        self.assertEqual(len(api.api_churning(self.c, {}, {})["cards"]), before)

    def test_fee_month_follows_the_opening_month(self):
        opened = date(TODAY.year - 2, 3, 10).isoformat()
        cid = self.add(product="Old", opened_on=opened, annual_fee=95, fee_month=11)
        api.api_churn_card_update(self.c, {}, {"fee_month": 12}, str(cid))
        fees = [u for u in api.api_churning(self.c, {}, {})["upcoming"] if u["kind"] == "fee"]
        self.assertTrue(fees)
        self.assertTrue(all(u["date"][5:] == "03-10" for u in fees))

    def test_best_card(self):
        self.add(product="Sapphire Preferred", currency="ur", base_rate=1)
        cid = self.add(owner="Sam", issuer="citi", product="Double Cash", currency="cash", base_rate=2)
        s = self.add(product="Freedom Flex", currency="ur")
        api.api_churn_rate(self.c, {}, {"category": "Restaurants", "multiplier": 3}, str(s))
        out = api.api_churning_best(self.c, q(category="Restaurants", amount=40), {})
        self.assertEqual([c["product"] for c in out["cards"]], ["Freedom Flex", "Double Cash", "Sapphire Preferred"])
        self.assertEqual(out["cards"][0]["value"], 1.8)
        sam = api.api_churning_best(self.c, q(category="Restaurants", owner="Sam"), {})["cards"]
        self.assertEqual([c["id"] for c in sam], [cid])
        self.assertEqual(len(api.api_churning_best(self.c, {}, {})["cards"]), 3)
        for bad in (q(category="Nope"), q(category="Groceries", amount="lots"), q(amount=-5)):
            with self.subTest(bad=bad), self.assertRaises(ApiError):
                api.api_churning_best(self.c, bad, {})

    def test_validation_errors_are_api_errors(self):
        with self.assertRaisesRegex(ApiError, "bank"):
            api.api_churn_card_add(self.c, {}, {"owner": "Alex", "issuer": "?", "product": "X", "opened_on": "2026-01-01"})
        with self.assertRaises(ApiError) as e:
            api.api_churn_card_update(self.c, {}, {}, "abc")
        self.assertEqual(e.exception.status, 404)
        with self.assertRaisesRegex(ApiError, "not found"):
            api.api_churn_card_update(self.c, {}, {"product": "X"}, "123")
        with self.assertRaisesRegex(ApiError, "category"):
            api.api_churn_rate(self.c, {}, {"category": "", "multiplier": 2}, str(self.add(product="X")))
        with self.assertRaisesRegex(ApiError, "cents"):
            api.api_churn_currency(self.c, {}, {"key": "ur"})
        with self.assertRaisesRegex(ApiError, "person"):
            api.api_churn_balance(self.c, {}, {"owner": "", "currency": "ur", "points": 1})
        with self.assertRaisesRegex(ApiError, "card"):
            api.api_churn_task_add(self.c, {}, {"due_on": "2026-01-01", "action": "x"})

    def test_rates_plans_benefits_and_portal(self):
        vx = self.add(issuer="capital_one", product="Venture X", currency="c1", portal_name="Capital One Travel",
                      plan="product_change", plan_target="VentureOne", annual_fee=395,
                      rates=[{"category": "*", "multiplier": 2}, {"category": "Travel", "multiplier": 10, "portal_only": True}])
        out = api.api_churning(self.c, {}, {})
        card = out["cards"][0]
        self.assertEqual((card["base_rate"], card["plan"], card["rates"][0]["portal_only"]), (2.0, "product_change", True))
        self.assertIn("Alex", out["owners"])
        self.assertIn("Travel", [c["name"] for c in out["categories"]])
        self.assertNotIn("Transfer", [c["name"] for c in out["categories"]])
        self.assertEqual(out["base_marker"], "*")
        self.assertEqual([a["key"] for a in out["alert_prefs"]], ["churn_fee", "churn_bonus", "churn_plan", "churn_benefit",
                                                               "churn_apply"])
        self.assertTrue(all(a["on"] and a["label"] for a in out["alert_prefs"]))
        self.assertIn("lounge", [p["key"] for p in out["benefit_presets"]])
        self.assertIn("airline", [g["kind"] for g in out["currency_groups"]])
        self.assertTrue(out["values_as_of"])

        best = api.api_churning_best(self.c, q(category="Travel", amount=100), {})
        self.assertFalse(best["portal"])
        self.assertEqual((best["cards"][0]["multiplier"], best["cards"][0]["portal_option"]["note"]),
                         (2.0, "10x if booked through Capital One Travel"))
        best = api.api_churning_best(self.c, q(category="Travel", portal=1), {})
        self.assertEqual((best["portal"], best["cards"][0]["multiplier"], best["cards"][0]["needs_portal"]), (True, 10.0, True))

        with self.assertRaisesRegex(ApiError, "listed twice"):
            api.api_churn_card_update(self.c, {}, {"rates": [{"category": "Travel", "multiplier": 1}] * 2}, str(vx))
        api.api_churn_rate(self.c, {}, {"category": "Travel", "multiplier": "", "portal_only": True}, str(vx))
        self.assertEqual(api.api_churning(self.c, {}, {})["cards"][0]["rates"], [])

        b = api.api_churn_benefit_add(self.c, {}, {"preset": "travel_credit", "amount": 300}, str(vx))["id"]
        api.api_churn_benefit_update(self.c, {}, {"name": "Capital One Travel credit"}, str(b))
        api.api_churn_benefit_use(self.c, {}, {"amount": 100}, str(b))
        got = api.api_churning(self.c, {}, {})["cards"][0]
        self.assertEqual((got["benefits"][0]["name"], got["benefits"][0]["remaining"], got["net_fee"]),
                         ("Capital One Travel credit", 200.0, 95.0))
        api.api_churn_benefit_unuse(self.c, {}, {}, str(b))
        self.assertEqual(api.api_churning(self.c, {}, {})["cards"][0]["benefits"][0]["remaining"], 300.0)
        with self.assertRaisesRegex(ApiError, "left this period"):
            api.api_churn_benefit_use(self.c, {}, {"amount": 301}, str(b))
        with self.assertRaisesRegex(ApiError, "resets"):
            api.api_churn_benefit_add(self.c, {}, {"name": "X", "period": "daily"}, str(vx))
        with self.assertRaises(ApiError) as e:
            api.api_churn_benefit_use(self.c, {}, {}, "x")
        self.assertEqual(e.exception.status, 404)
        api.api_churn_benefit_remove(self.c, {}, {}, str(b))
        self.assertEqual(api.api_churning(self.c, {}, {})["cards"][0]["benefits"], [])

        done = api.api_churn_plan_done(self.c, {}, {}, str(vx))
        self.assertEqual((done["status"], done["plan_done_on"]), ("product_changed", TODAY.isoformat()))
        self.assertEqual([c["product"] for c in api.api_churning(self.c, {}, {})["cards"]], ["Venture X", "VentureOne"])
        undone = api.api_churn_plan_undo(self.c, {}, {}, str(vx))
        self.assertEqual((undone["status"], undone["new_card_id"]), ("open", None))
        with self.assertRaisesRegex(ApiError, "isn't checked off"):
            api.api_churn_plan_undo(self.c, {}, {}, str(vx))

        t = api.api_churn_task_add(self.c, {}, {"card_id": vx, "due_on": TODAY.isoformat(), "action": "Call"})["id"]
        until = api.api_churn_task_snooze(self.c, {}, {"days": 3}, str(t))["snooze_until"]
        self.assertEqual(until, (TODAY + timedelta(days=3)).isoformat())
        self.assertNotIn("task", [u["kind"] for u in api.api_churning(self.c, {}, {})["upcoming"]])
        with self.assertRaisesRegex(ApiError, "date"):
            api.api_churn_task_snooze(self.c, {}, {"until": "soon"}, str(t))

    def test_wishlist_and_scores(self):
        w = api.api_churn_wish_add(self.c, {}, {"owner": "Alex", "issuer": "chase", "product": "Sapphire Preferred",
                                               "min_score": 760, "bonus": 75000, "currency": "ur"})["id"]
        api.api_churn_score(self.c, {}, {"owner": "Alex", "score": 720, "source": "Experian FICO 8"})
        out = api.api_churning(self.c, {}, {})
        item = out["wishlist"][0]
        self.assertEqual((item["id"], item["ready"], item["blockers"][0]["kind"]), (w, False, "score"))
        self.assertEqual((out["scores"]["Alex"]["score"], out["scores"]["Alex"]["source"]), (720, "Experian FICO 8"))
        api.api_churn_wish_update(self.c, {}, {"min_score": ""}, str(w))
        self.assertTrue(api.api_churning(self.c, {}, {})["wishlist"][0]["ready"])
        r = api.api_churn_wish_applied(self.c, {}, {}, str(w))
        self.assertEqual(r["kind"], "card")
        self.assertIn(r["id"], [c["id"] for c in api.api_churning(self.c, {}, {})["cards"]])
        with self.assertRaisesRegex(ApiError, "already"):
            api.api_churn_wish_applied(self.c, {}, {}, str(w))
        with self.assertRaisesRegex(ApiError, "Pick the bank"):
            api.api_churn_wish_add(self.c, {}, {"owner": "Alex", "product": "X"})
        with self.assertRaisesRegex(ApiError, "credit score"):
            api.api_churn_score(self.c, {}, {"owner": "Alex", "score": "great"})
        with self.assertRaises(ApiError) as e:
            api.api_churn_wish_update(self.c, {}, {}, "nope")
        self.assertEqual(e.exception.status, 404)
        api.api_churn_wish_remove(self.c, {}, {}, str(w))
        self.assertEqual(api.api_churning(self.c, {}, {})["wishlist"], [])

    def test_bank_bonuses(self):
        opened = (TODAY - timedelta(days=10)).isoformat()
        bid = api.api_bank_bonus_add(self.c, {}, {"owner": "Sam", "bank": "Chase", "opened_on": opened, "bonus": 300,
                                                  "account_id": "demo-checking", "dd_total": 1_000_000})["id"]
        out = api.api_churning(self.c, {}, {})
        self.assertEqual(out["people"], ["Alex", "Sam"])
        b = out["bank"][0]
        self.assertEqual((b["bank"], b["progress"]["source"]), ("Chase", "account"))
        self.assertIn("bank_due", [u["kind"] for u in out["upcoming"]])
        api.api_bank_bonus_update(self.c, {}, {"received_on": TODAY.isoformat(), "received_amount": 300}, str(bid))
        out = api.api_churning(self.c, {}, {})
        self.assertEqual(out["bank"][0]["state"], "received")
        self.assertEqual(out["bank_income"], {"Sam": {str(TODAY.year): 300.0}})
        with self.assertRaisesRegex(ApiError, "checking or savings"):
            api.api_bank_bonus_update(self.c, {}, {"account_id": "demo-card"}, str(bid))
        with self.assertRaises(ApiError):
            api.api_bank_bonus_add(self.c, {}, {"owner": "Sam", "bank": "", "opened_on": opened, "bonus": 1})
        api.api_bank_bonus_remove(self.c, {}, {}, str(bid))
        self.assertEqual(api.api_churning(self.c, {}, {})["bank"], [])

    def test_currencies_balances_and_tasks(self):
        key = api.api_churn_currency(self.c, {}, {"name": "Wyndham", "cents": 1.7})["key"]
        api.api_churn_currency(self.c, {}, {"key": "mr", "cents": 2})
        api.api_churn_balance(self.c, {}, {"owner": "Alex", "currency": "mr", "points": 50000})
        out = api.api_churning(self.c, {}, {})
        self.assertEqual(next(c for c in out["currencies"] if c["key"] == key)["cents"], 1.7)
        mr = next(r for r in out["rewards"]["Alex"]["currencies"] if r["currency"] == "mr")
        self.assertEqual(mr["balance_value"], 1000.0)
        api.api_churn_currency_remove(self.c, {}, {}, key)
        api.api_churn_currency_remove(self.c, {}, {}, "mr")
        cur = {c["key"]: c for c in api.api_churning(self.c, {}, {})["currencies"]}
        self.assertNotIn(key, cur)
        self.assertEqual(cur["mr"]["cents"], 1.5)
        card = self.add(product="Freedom")
        t = api.api_churn_task_add(self.c, {}, {"card_id": card, "due_on": "2026-12-01", "action": "Close"})["id"]
        api.api_churn_task_update(self.c, {}, {"done": True}, str(t))
        self.assertEqual(api.api_churning(self.c, {}, {})["tasks"][0]["done"], 1)
        api.api_churn_task_remove(self.c, {}, {}, str(t))
        self.assertEqual(api.api_churning(self.c, {}, {})["tasks"], [])



def made_up_key(curve=None) -> tuple[ec.EllipticCurvePrivateKey, str]:
    """A private key made for the test (never anyone's), and its PEM, as Apple's .p8 file holds it."""
    key = ec.generate_private_key(curve or ec.SECP256R1())
    return key, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()).decode()


def as_request(case, host="127.0.0.1:8765", session=None) -> None:
    """What the handler sets for a request (common._current): the Host it came to and its session, put back after."""
    _current.host, _current.session = host, session
    case.addCleanup(lambda: [delattr(_current, k) for k in ("host", "session") if hasattr(_current, k)])


class MapTokenTests(DbCase):
    """GET /api/churning/maptoken and the store lookup's settings, called as the handler does."""

    def setUp(self):
        super().setUp()
        lookup.forget_issued()
        self.addCleanup(lookup.forget_issued)
        self.key, self.pem = made_up_key()
        as_request(self)
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("RUNWAY_PUBLIC_URL", None)

    def turn_on(self, on=True, **keys):
        """The lookup switched on with Apple's three keys set as variables (or what `keys` says of them)."""
        os.environ.update({"MAPKIT_TEAM_ID": "A1B2C3D4E5", "MAPKIT_KEY_ID": "F6G7H8I9J0", "MAPKIT_PRIVATE_KEY": self.pem, **keys})
        return lookup.api_store_lookup_settings(self.c, {}, {"on": on})

    def raw(self, key):
        row = self.c.execute(select(Setting.value).where(Setting.key == key)).fetchone()
        return row[0] if row else None

    def refused(self, status):
        with self.assertRaises(ApiError) as e:
            lookup.api_maptoken(self.c, {}, {})
        self.assertEqual(e.exception.status, status)
        return e.exception

    def test_off_by_default_and_without_any_credential(self):
        self.assertEqual(lookup.api_store_lookup(self.c, {}, {}),
                         {"on": False, "ready": False, "problems": [],
                          "missing": ["MAPKIT_TEAM_ID", "MAPKIT_KEY_ID", "MAPKIT_PRIVATE_KEY"]})
        self.refused(404)
        self.assertFalse(state_api.api_state(self.c, {}, {})["store_lookup"])
        self.turn_on(on=False)                                   # everything set, the switch off
        self.refused(404)
        self.assertFalse(state_api.api_state(self.c, {}, {})["store_lookup"])
        for missing in ("MAPKIT_TEAM_ID", "MAPKIT_KEY_ID", "MAPKIT_PRIVATE_KEY"):
            with self.subTest(missing=missing):
                self.assertEqual(self.turn_on(**{missing: ""})["missing"], [missing])
                self.refused(404)
                self.assertFalse(state_api.api_state(self.c, {}, {})["store_lookup"])
        self.turn_on()
        self.assertTrue(state_api.api_state(self.c, {}, {})["store_lookup"])

    def test_the_token_is_signed_with_the_key_lasts_five_minutes_and_names_this_runway(self):
        self.turn_on()
        before = int(time.time())
        reply = lookup.api_maptoken(self.c, {}, {})
        self.assertEqual(reply["expires_in"], 300)
        header = jwt.get_unverified_header(reply["token"])
        self.assertEqual((header["alg"], header["kid"], header["typ"]), ("ES256", "F6G7H8I9J0", "JWT"))
        claims = jwt.decode(reply["token"], self.key.public_key(), algorithms=["ES256"])
        self.assertEqual((claims["iss"], claims["scope"], claims["origin"]), ("A1B2C3D4E5", "mapkit_js", "http://127.0.0.1:8765"))
        self.assertEqual(claims["exp"] - claims["iat"], 300)
        self.assertGreaterEqual(claims["iat"], before)
        with self.assertRaises(jwt.InvalidSignatureError):   # not signed with any other key
            jwt.decode(reply["token"], made_up_key()[0].public_key(), algorithms=["ES256"])
        with self.assertRaises(jwt.ExpiredSignatureError):   # read as if 301 seconds later (a leeway the other way)
            jwt.decode(reply["token"], self.key.public_key(), algorithms=["ES256"], leeway=-301,
                       options={"verify_iat": False})

    def test_the_origin_is_the_public_address_else_the_address_asked(self):
        self.turn_on()
        origin = lambda: jwt.decode(lookup.api_maptoken(self.c, {}, {})["token"], options={"verify_signature": False})["origin"]
        for host, want in (("127.0.0.1:8765", "http://127.0.0.1:8765"), ("NAS:80", "http://nas"), ("[::1]:8765", "http://[::1]:8765")):
            with self.subTest(host=host):
                _current.host = host
                self.assertEqual(origin(), want)
        for public, want in (("https://runway.example.com/", "https://runway.example.com"),
                             ("https://Runway.example.com:443", "https://runway.example.com"),
                             ("http://192.168.1.20:8765", "http://192.168.1.20:8765")):
            with self.subTest(public=public), mock.patch.dict(os.environ, {"RUNWAY_PUBLIC_URL": public}):
                self.assertEqual(origin(), want)
        _current.host = "evil.example.com"   # an address Runway doesn't answer to (the handler refuses it first anyway)
        self.refused(404)

    def test_the_private_key_is_encrypted_at_rest_and_never_answered(self):
        body = "".join(self.pem.splitlines()[1:-1])
        replies = [self.turn_on(), lookup.api_store_lookup(self.c, {}, {}), state_api.api_state(self.c, {}, {}),
                   lookup.api_maptoken(self.c, {}, {})]
        for reply in replies:
            text = json.dumps(reply, default=str)
            self.assertNotIn(body[:40], text)
            self.assertNotIn("PRIVATE KEY", text)
        self.assertTrue(replies[0]["ready"])
        self.assertIsNone(self.raw(sk.MAPKIT_PRIVATE_KEY))      # a variable is never copied into the database
        db.set_setting(self.c, sk.MAPKIT_TEAM_ID, "A1B2C3D4E5")
        db.set_setting(self.c, sk.MAPKIT_PRIVATE_KEY, self.pem)   # and one saved before there were variables
        self.assertTrue(self.raw(sk.MAPKIT_PRIVATE_KEY).startswith("enc:v1:"))
        self.assertNotIn(body[:40], self.raw(sk.MAPKIT_PRIVATE_KEY))
        self.assertIn(sk.MAPKIT_PRIVATE_KEY, sk.SECRETS)        # and so encrypted in backups too (secretbox, backup.py)
        self.assertEqual(self.raw(sk.MAPKIT_TEAM_ID), "A1B2C3D4E5")   # the IDs aren't secrets

    def test_a_key_pasted_without_its_line_breaks_or_its_armour_is_taken(self):
        body = "".join(self.pem.splitlines()[1:-1])
        for pasted in (self.pem.replace("\n", ""), self.pem.replace("\n", " "), body, f"  {self.pem}\n"):
            with self.subTest(pasted=pasted[:30]):
                self.turn_on(MAPKIT_PRIVATE_KEY=pasted)
                claims = jwt.decode(lookup.api_maptoken(self.c, {}, {})["token"], self.key.public_key(), algorithms=["ES256"])
                self.assertEqual(claims["iss"], "A1B2C3D4E5")
                lookup.forget_issued()

    def test_what_isnt_a_maps_key_or_an_apple_id_is_never_used_and_the_variable_is_named(self):
        rsa_pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        for name, value, message in (("MAPKIT_PRIVATE_KEY", "not a key", "must be a Maps private key"),
                                     ("MAPKIT_PRIVATE_KEY", made_up_key(ec.SECP384R1())[1], "must be a Maps private key"),
                                     ("MAPKIT_PRIVATE_KEY", rsa_pem, "must be a Maps private key"),
                                     ("MAPKIT_TEAM_ID", "A1B2C3", "Team ID is 10 letters and digits"),
                                     ("MAPKIT_KEY_ID", "F6G7H8I9J0!", "Key ID is 10 letters and digits")):
            with self.subTest(name=name, message=message):
                now = self.turn_on(**{name: value})
                self.assertEqual((now["on"], now["ready"], now["missing"]), (True, False, []))
                [problem] = now["problems"]
                self.assertTrue(problem.startswith(f"{name} isn’t used. "), problem)
                self.assertIn(message, problem)
                self.assertNotIn("".join(line for line in value.splitlines() if "PRIVATE KEY" not in line)[:40], problem)
                self.refused(404)
                self.assertFalse(state_api.api_state(self.c, {}, {})["store_lookup"])

    def test_thirty_tokens_an_hour_for_each_session(self):
        self.turn_on()
        as_request(self, session="session-a")
        for _ in range(30):
            lookup.api_maptoken(self.c, {}, {})
        self.assertIn("Too many store lookups", str(self.refused(429)))
        _current.session = "session-b"                         # another sign-in has its own 30
        lookup.api_maptoken(self.c, {}, {})
        _current.session = "session-a"
        with mock.patch.object(time, "monotonic", return_value=time.monotonic() + 3601):   # an hour on, it can again
            lookup.api_maptoken(self.c, {}, {})

    def test_with_sign_in_off_everyone_shares_one_count(self):
        self.turn_on()
        as_request(self, session=None)
        for _ in range(30):
            lookup.api_maptoken(self.c, {}, {})
        self.refused(429)
        _current.host = "localhost:8765"                       # another device on another address: the same count
        self.refused(429)

    def test_an_off_lookup_doesnt_use_up_the_count(self):
        for _ in range(31):
            self.refused(404)
        self.turn_on()
        lookup.api_maptoken(self.c, {}, {})


class MapTokenServerTests(ServerCase):
    """The token through a real server with sign-in on: only for a signed-in session, and counted per session."""
    env = {"OIDC_ISSUER": "http://127.0.0.1:9/test-sign-in", "OIDC_CLIENT_ID": "runway-test", "OIDC_ALLOWED_EMAILS": "alex@example.com"}
    unset = ("RUNWAY_PUBLIC_URL",)

    def setUp(self):
        lookup.forget_issued()
        self.addCleanup(lookup.forget_issued)
        self.tokens = [f"test-session-{n}-{time.time_ns()}" for n in range(2)]
        with db.session() as conn:
            for t in self.tokens:
                conn.execute(insert(AuthSession).values(token_hash=oidc.session_key(t), sub="alex", email="alex@example.com",
                                                        name="Alex", created=time.time(), expires=time.time() + 3600))
        use_store_lookup(self, made_up_key()[1])
        self.addCleanup(self.forget)

    def forget(self):
        with db.session() as conn:
            conn.execute(AuthSession.__table__.delete().where(AuthSession.token_hash.in_([oidc.session_key(t) for t in self.tokens])))

    def token(self, session=None):
        headers = {"Cookie": f"runway_session={session}"} if session else {}
        status, _, raw = fetch(self.base, "GET", "/api/churning/maptoken", headers=headers)
        return status, json.loads(raw or b"{}")

    def test_a_signed_out_request_is_refused(self):
        self.assertEqual(self.token()[0], 401)
        self.assertEqual(self.token("not-a-session")[0], 401)
        status, reply = self.token(self.tokens[0])
        self.assertEqual(status, 200)
        self.assertEqual(jwt.decode(reply["token"], options={"verify_signature": False})["origin"], self.base)

    def test_the_thirty_first_in_an_hour_is_refused_for_that_session_only(self):
        for _ in range(30):
            self.assertEqual(self.token(self.tokens[0])[0], 200)
        status, reply = self.token(self.tokens[0])
        self.assertEqual(status, 429)
        self.assertIn("Too many store lookups", reply["error"])
        self.assertEqual(self.token(self.tokens[1])[0], 200)


class MapTokenCrossSiteTests(ServerCase):
    """With sign-in off the hourly count is everyone's: a page on another site can't spend it, since the token's GET
    takes the same-site check every change does."""
    unset = ("RUNWAY_PUBLIC_URL", "OIDC_ISSUER")
    app_header = False   # the web app sends no X-Runway on a GET

    def setUp(self):
        lookup.forget_issued()
        self.addCleanup(lookup.forget_issued)
        use_store_lookup(self, made_up_key()[1])

    def raw_get(self, target, headers):
        """A GET's status, its request target sent exactly as written (an absolute address too)."""
        host = urllib.parse.urlsplit(self.base).netloc
        conn = http.client.HTTPConnection(host, timeout=20)
        try:
            conn.request("GET", target, headers=headers)
            return conn.getresponse().status
        finally:
            conn.close()

    def test_another_sites_page_is_refused_and_uses_up_nothing(self):
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Origin": "https://evil.example"}, {"Origin": "null"}):
            with self.subTest(headers=headers):
                for _ in range(31):
                    self.assertEqual(self.req("GET", "/api/churning/maptoken", headers=headers)[0], 403)
        # Every other way of writing the address that the router still answers as this route.
        for path in ("/api/churning/maptoken/", "/api/churning/maptoken//", "///api/churning/maptoken/",
                     "/api/churning/maptoken/?x=1", self.base + "/api/churning/maptoken/"):
            with self.subTest(path=path):
                for _ in range(31):
                    self.assertEqual(self.raw_get(path, {"Sec-Fetch-Site": "cross-site"}), 403)
        for _ in range(30):   # Runway's own page still has the whole hour's count
            self.assertEqual(self.req("GET", "/api/churning/maptoken", headers={"Sec-Fetch-Site": "same-origin"})[0], 200)
        self.assertEqual(self.req("GET", "/api/churning/maptoken", headers={"Sec-Fetch-Site": "same-origin"})[0], 429)


if __name__ == "__main__":
    unittest.main()
