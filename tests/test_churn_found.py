"""Churning: credit cards found on your accounts (runway/domain/churn_found.py) and the AI's suggestions for them."""
import io
import json
import unittest
import urllib.error
from unittest import mock

from sqlalchemy import insert, select

from runway.domain import categorize, churn_found, churning
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.storage.models import Account, ChurnCard, PlaidAccount, PlaidItem
from runway.server.api import churning as api
from runway.server.api import state as api_state
from runway.server.common import ApiError
from tests.shared import DbCase, add_acct, add_tx


class CleanProductTests(unittest.TestCase):
    def test_real_account_names(self):
        for name, issuer, display, want in [
            ("Chase Sapphire Reserve (8814)", "chase", None, "Sapphire Reserve"),
            ("Citi®/AAdvantage® Platinum Select® World Elite Mastercard®-9201 (9201)", "citi", None, "AAdvantage Platinum Select"),
            ("Blue Cash Everyday® (5508)", "amex", None, "Blue Cash Everyday"),
            ("Premium Rewards Visa Signature- 4417 (4417)", "chase", None, "Premium Rewards"),
            ("Venture X (7731)", "capital_one", None, "Venture X"),
            ("CREDIT CARD (3392)", "chase", "My Visa", "My Visa"),
            ("CREDIT CARD (3392)", "chase", None, ""),
            ("Costco Anywhere Visa® Card by Citi-6620 (6620)", "citi", None, "Costco Anywhere"),
            ("Capital One Venture Rewards ••4321", "capital_one", None, "Venture Rewards"),
            ("Freedom Unlimited x9876", "other", None, "Freedom Unlimited"),
            ("Venture X 7731", "capital_one", None, "Venture X"),
            ("DISCOVER IT CARD (1234)", "discover", None, "DISCOVER IT"),
            ("Discover it Chrome", "discover", None, "Discover it Chrome"),
            ("The Platinum Card® from American Express (1009)", "amex", None, "The Platinum"),
            ("Blue Cash Preferred® Card from American Express", "amex", None, "Blue Cash Preferred"),
            ("WORLD OF HYATT (1234)", "chase", None, "WORLD OF HYATT"),
            ("Chase World of Hyatt Credit Card", "chase", None, "World of Hyatt"),
            ("Ink Business Preferred World Mastercard (5555)", "chase", None, "Ink Business Preferred"),
            ("Southwest Rapid Rewards Plus Visa World", "chase", None, "Southwest Rapid Rewards Plus"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(churn_found.clean_product(name, issuer, display), want)


class IssuerTests(unittest.TestCase):
    def test_matches_known_issuers_by_name(self):
        for org, want in [("Chase Bank Alex", "chase"), ("Citibank Online", "citi"), ("Capital One Sam", "capital_one"),
                          ("American Express", "amex"), ("Bank of America", "bank_of_america"), ("U.S. Bank", "us_bank"),
                          ("Barclaycard US", "barclays"), ("Citizens Bank", "other"), (None, "other"), ("Some Credit Union", "other")]:
            with self.subTest(org=org):
                self.assertEqual(churn_found.match_issuer(org), want)

    def test_falls_back_to_the_next_text(self):
        self.assertEqual(churn_found.match_issuer("", "Capital One"), "capital_one")


class FoundTests(DbCase):
    def account(self, id, name, **kw):
        add_acct(self.c, id, "credit", name=name, owner="Alex", org="Chase Bank Alex", **kw)

    def tx(self, id, account, posted, amount, payee="Shop", description=""):
        add_tx(self.c, account, posted, amount, id=id, payee=payee, description=description)

    def drafts(self):
        return {d["account_id"]: d for d in churn_found.found(self.c)["drafts"]}

    def test_prefills_a_draft_from_the_account(self):
        self.account("a1", "Chase Sapphire Reserve (8814)")
        self.tx("t1", "a1", "2024-03-02", -10)
        self.tx("t2", "a1", "2025-03-05", -550, "ANNUAL MEMBERSHIP FEE")
        self.tx("t3", "a1", "2026-03-07", -795, description="Annual Fee")
        self.tx("t4", "a1", "2026-04-01", 795, description="Annual fee refund")
        d = self.drafts()["a1"]
        self.assertEqual((d["issuer"], d["product"], d["owner"], d["business"]), ("chase", "Sapphire Reserve", "Alex", 0))
        self.assertEqual(d["annual_fee"], 795.0)
        self.assertNotIn("fee_month", d)
        self.assertEqual((d["opened_on"], d["opened_on_estimate"]), ("2024-03-02", True))
        self.assertNotIn("family", d)

    def test_no_transactions_and_no_fee(self):
        self.account("a1", "Venture X (7731)")
        d = self.drafts()["a1"]
        self.assertEqual((d["opened_on"], d["annual_fee"]), (None, None))

    def test_joint_owner_is_left_for_you_and_business_is_by_name(self):
        self.c.execute(insert(Account).values(id="j", name="Ink Business Cash (1111)", kind="credit", owner="Joint"))
        self.c.execute(insert(Account).values(id="k", name="Ink Cash (2222)", kind="credit", owner=""))
        d = self.drafts()
        self.assertEqual((d["j"]["owner"], d["j"]["business"], d["k"]["owner"], d["k"]["business"]), ("", 1, "", 0))

    def test_issuer_from_the_plaid_institution(self):
        self.c.execute(insert(PlaidItem).values(item_id="i1", access_token="x", institution_name="Capital One"))
        self.c.execute(insert(PlaidAccount).values(plaid_account_id="p1", item_id="i1"))
        self.c.execute(insert(Account).values(id="a2", name="Quicksilver", kind="credit", org="Unknown", plaid_account_id="p1"))
        self.assertEqual(self.drafts()["a2"]["issuer"], "capital_one")

    def test_leaves_out_hidden_linked_dismissed_and_other_kinds(self):
        self.account("shown", "Shown (1)")
        self.account("hidden", "Hidden (2)", hidden=1)
        self.account("linked", "Linked (3)")
        self.account("gone", "Dismissed (4)")
        self.c.execute(insert(Account).values(id="chk", name="Checking", kind="checking"))
        churning.save_card(self.c, {"owner": "Alex", "issuer": "chase", "product": "Linked", "opened_on": "2024-01-01",
                                    "account_id": "linked"})
        churn_found.dismiss(self.c, "gone")
        out = churn_found.found(self.c)
        self.assertEqual([d["account_id"] for d in out["drafts"]], ["shown"])
        self.assertEqual([x["account_id"] for x in out["dismissed"]], ["gone"])

    def test_dismiss_is_remembered_and_undone(self):
        self.account("a1", "One (1)")
        api.api_churn_found_dismiss(self.c, {}, {}, "a1")
        self.assertEqual(json.loads(db.get_setting(self.c, sk.CHURN_FOUND_DISMISSED)), ["a1"])
        self.assertEqual(api.api_churning_found(self.c, {}, {})["drafts"], [])
        api.api_churn_found_undismiss(self.c, {}, {}, "a1")
        self.assertEqual([d["account_id"] for d in api.api_churning_found(self.c, {}, {})["drafts"]], ["a1"])
        with self.assertRaises(ApiError):
            api.api_churn_found_dismiss(self.c, {}, {}, "nope")

    def test_a_draft_saves_as_a_card(self):
        self.account("a1", "Chase Sapphire Reserve (8814)")
        self.tx("t1", "a1", "2024-03-02", -10)
        d = self.drafts()["a1"]
        card_id = churning.save_card(self.c, {k: d[k] for k in ("owner", "issuer", "product", "business", "account_id", "opened_on")})
        self.assertEqual(self.c.execute(select(ChurnCard.product).where(ChurnCard.id == card_id)).scalar(), "Sapphire Reserve")
        self.assertEqual(churn_found.found(self.c)["drafts"], [])


class SuggestTests(DbCase):
    def setUp(self):
        super().setUp()
        names = {c["name"] for c in churning.spending_categories(self.c)}
        assert {"Travel", "Restaurants"} <= names, names
        db.set_setting(self.c, sk.OLLAMA_URL, "http://localhost:11434")
        self.prompts = []

    def caller(self, reply):
        """A stand-in for categorize.chat: the reply (or an exception to raise)."""
        def call(server, model, prompt):
            self.prompts.append(prompt)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return call

    REPLY = json.dumps({
        "family": "Sapphire", "currency": "ur", "base_rate": 1, "annual_fee": 550, "portal_name": "Chase Travel",
        "rates": [{"category": "travel", "multiplier": 3}, {"category": "Restaurants", "multiplier": 3},
                  {"category": "Made Up", "multiplier": 5}, {"category": "Travel", "multiplier": 8, "portal_only": True}],
        "benefits": [{"name": "Travel credit", "kind": "credit", "amount": 300, "period": "annual"},
                     {"name": "Lounge", "kind": "bogus", "amount": 50, "period": "weekly"}],
    })

    def test_validates_and_keeps_only_what_runway_has(self):
        out = churn_found.suggest(self.c, "chase", "Sapphire Reserve", self.caller(self.REPLY))
        self.assertEqual((out["family"], out["currency"], out["base_rate"], out["annual_fee"], out["portal_name"]),
                         ("Sapphire", "ur", 1.0, 550.0, "Chase Travel"))
        self.assertEqual(out["rates"], [{"category": "Travel", "multiplier": 3.0, "portal_only": 0},
                                        {"category": "Restaurants", "multiplier": 3.0, "portal_only": 0},
                                        {"category": "Travel", "multiplier": 8.0, "portal_only": 1}])
        self.assertEqual(out["benefits"], [{"name": "Travel credit", "kind": "credit", "amount": 300.0, "period": "annual", "basis": None, "guests": None},
                                           {"name": "Lounge", "kind": "other", "amount": None, "period": "annual", "basis": None, "guests": None}])
        self.assertEqual(sorted(out), ["annual_fee", "base_rate", "benefits", "bonus", "currency", "family", "portal_name", "rates"])
        self.assertIsNone(out["bonus"])

    def test_drops_unknown_currencies_and_clamps_numbers(self):
        reply = json.dumps({"currency": "bitcoin", "base_rate": 9999, "annual_fee": -5, "family": 12,
                            "benefits": [{"name": "Big", "kind": "credit", "amount": 1e9}, "junk", {"kind": "credit"}]})
        out = churn_found.suggest(self.c, "other", "Mystery", self.caller("Sure!\n```json\n" + reply + "\n```"))
        self.assertIsNone(out["currency"])
        self.assertEqual((out["base_rate"], out["annual_fee"], out["family"]), (churn_found.MAX_RATE, 0.0, "12"))
        self.assertEqual(out["benefits"][0]["amount"], churn_found.MAX_CREDIT)
        self.assertEqual(len(out["benefits"]), 1)
        out = churn_found.suggest(self.c, "chase", "X", self.caller(json.dumps({"currency": "Chase Ultimate Rewards"})))
        self.assertEqual(out["currency"], "ur")

    def test_the_request_carries_the_bank_and_card_name_only(self):
        self.c.execute(insert(Account).values(id="acct-secret-1", name="Chase Sapphire Reserve (8814)", kind="credit",
                                              owner="Alex", org="Chase Bank Alex", balance=-4321.99))
        churn_found.suggest(self.c, "chase", "Sapphire Reserve (8814)", self.caller("{}"))
        (prompt,) = self.prompts
        self.assertIn("Bank: Chase", prompt)
        self.assertIn('"Sapphire Reserve"', prompt)
        for private in ("acct-secret-1", "Alex", "4321", "8814"):
            self.assertNotIn(private, prompt)

    def test_failures(self):
        with self.assertRaisesRegex(RuntimeError, "failed.*boom"):
            churn_found.suggest(self.c, "chase", "X", self.caller(TimeoutError("boom")))
        with self.assertRaisesRegex(RuntimeError, "expected format. Small models often do this; try a larger one in Settings."):
            churn_found.suggest(self.c, "chase", "X", self.caller("I don't know"))
        with self.assertRaises(churning.ChurnError):
            churn_found.suggest(self.c, "nope", "X", self.caller("{}"))
        with self.assertRaises(churning.ChurnError):
            churn_found.suggest(self.c, "chase", "  ", self.caller("{}"))
        self.assertEqual(len(self.prompts), 2)
        db.set_setting(self.c, sk.OLLAMA_URL, None)
        with self.assertRaisesRegex(churning.ChurnError, "^Add an Ollama address in Settings first.$"):
            churn_found.suggest(self.c, "chase", "X", self.caller("{}"))
        self.assertEqual(len(self.prompts), 2)

    def test_the_endpoint_reports_errors(self):
        with mock.patch("runway.domain.categorize.chat", self.caller(self.REPLY)):
            out = api.api_churn_suggest(self.c, {}, {"issuer": "chase", "product": "Sapphire Reserve"})
        self.assertEqual(out["currency"], "ur")
        with mock.patch("runway.domain.categorize.chat", self.caller(OSError("down"))):
            with self.assertRaises(ApiError) as cm:
                api.api_churn_suggest(self.c, {}, {"issuer": "chase", "product": "Sapphire Reserve"})
        self.assertEqual(cm.exception.status, 502)
        with self.assertRaises(ApiError) as cm:
            api.api_churn_suggest(self.c, {}, {"issuer": "chase"})
        self.assertEqual(cm.exception.status, 400)

    def test_answers_from_the_models_memory_without_a_web_search(self):
        db.set_setting(self.c, "churn_ai_web", "1")   # left behind by an older version: read by nothing
        churn_found.suggest(self.c, "chase", "Sapphire Reserve", self.caller("{}"))
        (prompt,) = self.prompts
        self.assertIn("Answer from what you know. Card offers change often: leave out anything you can't be sure is still current.", prompt)
        self.assertNotIn("Search the web", prompt)
        self.assertNotIn('"sources"', prompt)

    def test_the_prompt_asks_for_the_bonus_fee_and_benefits(self):
        churn_found.suggest(self.c, "chase", "Sapphire Reserve", self.caller("{}"))
        (prompt,) = self.prompts
        for asked in ('"bonus"', '"spend"', '"months"', '"annual_fee"', '"portal_name"', '"basis"', '"guests"',
                      "never guess", "Travel", "Restaurants"):
            self.assertIn(asked, prompt)

    def test_the_prompt_offers_the_banks_own_points_and_no_catch_all(self):
        reply = json.dumps({"currency": "Bank of America points"})
        self.assertEqual(churn_found.suggest(self.c, "bank_of_america", "Harbor Points", self.caller(reply))["currency"], "bofa")
        self.assertIsNone(churn_found.suggest(self.c, "us_bank", "Summit", self.caller('{"currency": "points"}'))["currency"])
        self.assertIn("bofa = Bank of America points; wf = Wells Fargo Rewards;", self.prompts[0])
        self.assertNotIn("Other points", self.prompts[0])

    def test_reads_the_json_out_of_prose_with_its_bonus(self):
        reply = ("Here is what I know:\n\n```json\n" + json.dumps({
            "currency": "ur", "annual_fee": 795,
            "bonus": {"amount": 100000, "spend": 5000, "months": 3},
            "benefits": [{"name": "Priority Pass", "kind": "access", "period": "annual", "basis": "anniversary", "guests": 2},
                         {"name": "Dining credit", "kind": "credit", "amount": 150, "period": "semiannual", "basis": "calendar", "guests": 4}],
            "sources": ["https://creditcards.chase.com/rewards-credit-cards/sapphire/reserve"],
        }) + "\n```\n\nNote that offers change.")
        out = churn_found.suggest(self.c, "chase", "Sapphire Reserve", self.caller(reply))
        self.assertEqual((out["currency"], out["annual_fee"]), ("ur", 795.0))
        self.assertEqual(out["bonus"], {"amount": 100000.0, "spend": 5000.0, "months": 3})
        self.assertEqual(out["benefits"], [
            {"name": "Priority Pass", "kind": "access", "amount": None, "period": "annual", "basis": "anniversary", "guests": 2},
            {"name": "Dining credit", "kind": "credit", "amount": 150.0, "period": "semiannual", "basis": "calendar", "guests": None}])
        self.assertNotIn("sources", out)   # a model's links aren't passed on: nothing searched for them

    def test_a_bonus_without_an_amount_is_dropped_and_numbers_clamped(self):
        out = churn_found.suggest(self.c, "chase", "X", self.caller(json.dumps({"bonus": {"spend": 4000}})))
        self.assertIsNone(out["bonus"])
        reply = json.dumps({"bonus": {"amount": 1e12, "spend": -3, "months": 99}})
        out = churn_found.suggest(self.c, "chase", "X", self.caller(reply))
        self.assertEqual(out["bonus"], {"amount": churn_found.MAX_BONUS, "spend": 0.0, "months": 24})


def _response(body: dict):
    resp = mock.MagicMock()
    resp.__enter__.return_value.read.return_value = json.dumps(body).encode()
    return resp


class ChatRequestTests(DbCase):
    """What actually goes to your Ollama server for a card suggestion (the HTTP call mocked): a plain chat request, with
    nothing private and no web search."""

    REPLY = {"choices": [{"message": {"content": 'Found it. {"annual_fee": 95}'}}]}

    def setUp(self):
        super().setUp()
        db.set_setting(self.c, sk.OLLAMA_URL, "http://localhost:11434")

    def sent(self, urlopen) -> dict:
        (req,), _ = urlopen.call_args
        return json.loads(req.data.decode())

    def test_card_suggestions_send_nothing_private(self):
        self.c.execute(insert(Account).values(id="acct-secret-1", name="Chase Sapphire Reserve (8814)", kind="credit",
                                              owner="Alex", org="Chase Bank Alex", balance=-4321.99))
        with mock.patch("runway.tls.urlopen", return_value=_response(self.REPLY)) as urlopen:
            out = churn_found.suggest(self.c, "chase", "Sapphire Reserve (8814)")
        body = self.sent(urlopen)
        self.assertEqual(out["annual_fee"], 95.0)
        for private in ("acct-secret-1", "Alex", "4321", "8814"):
            self.assertNotIn(private, json.dumps(body))

    def test_ollama_gets_a_plain_chat_request_to_your_server_and_no_web_search(self):
        api_state.api_settings(self.c, {}, {"ollama_url": "gpu-box:11434/"})
        self.assertEqual(db.get_setting(self.c, sk.OLLAMA_URL), "http://gpu-box:11434")
        with mock.patch("runway.tls.urlopen", return_value=_response(self.REPLY)) as urlopen:
            out = churn_found.suggest(self.c, "chase", "Sapphire Reserve")
        (req,), _ = urlopen.call_args
        body = self.sent(urlopen)
        self.assertEqual(req.full_url, "http://gpu-box:11434/v1/chat/completions")
        self.assertNotIn("Authorization", req.headers)
        self.assertEqual(body["model"], categorize.OLLAMA_MODEL)
        for absent in ("tools", "plugins", "provider"):
            self.assertNotIn(absent, body)
        self.assertNotIn("web", out)

    def test_an_unreachable_ollama_server_says_so(self):
        api_state.api_settings(self.c, {}, {"ollama_url": "http://localhost:11434"})
        with mock.patch("runway.tls.urlopen", side_effect=urllib.error.URLError("Connection refused")):
            with self.assertRaises(RuntimeError) as cm:
                churn_found.suggest(self.c, "chase", "Sapphire Reserve")
        self.assertIn("Ollama isn't reachable at http://localhost", str(cm.exception))   # (the error text is scrubbed: no port)
        self.assertIn("Connection refused", str(cm.exception))

    def test_card_lookups_use_the_ollama_model_set_in_settings(self):
        models = []

        def call(server, model, prompt):
            models.append(model)
            return "{}"
        churn_found.suggest(self.c, "chase", "Sapphire Reserve", call)
        db.set_setting(self.c, sk.OLLAMA_MODEL, "qwen2.5")
        churn_found.suggest(self.c, "chase", "Sapphire Reserve", call)
        self.assertEqual(models, [categorize.OLLAMA_MODEL, "qwen2.5"])

    def test_a_server_error_is_reported_and_not_retried(self):
        down = urllib.error.HTTPError("u", 502, "Bad Gateway", {}, io.BytesIO(b"upstream error"))
        with mock.patch("runway.tls.urlopen", side_effect=down) as urlopen, \
                self.assertRaisesRegex(RuntimeError, "The AI request failed after .*Ollama HTTP 502"):
            churn_found.suggest(self.c, "chase", "Sapphire Reserve")
        self.assertEqual(urlopen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
