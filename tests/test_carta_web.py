"""Carta through Runway for iPhone: finding companies and grants in whatever carta.com's pages load."""
import json
import unittest
from datetime import date

from sqlalchemy import func, insert, select

from runway.providers import carta, carta_web
from runway.domain import equity
from runway.server.api import equity as equity_api
from runway.server.api import retail as retail_api
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.storage.models import EquityCompany, EquityGrant
from tests.shared import DbCase

HOLDINGS = {
    "portfolio": {"id": 7, "holdings": [{
        "issuer_id": 42, "issuer_name": "Acme Robotics, Inc.", "fair_market_value": {"amount": "4.25"},
        "fmv_date": "2026-03-01", "url": "/api/portfolio/7/issuers/42/securities/",
        "option_grants": [{"id": 11, "label": "ES-7", "quantity": "48,000", "exercise_price": "1.00", "option_type": "ISO",
                           "grant_date": "2024-01-10", "vesting_start_date": "2024-01-15",
                           "vesting_schedule": "1/48 monthly with a 1 year cliff", "vested_quantity": 33000,
                           "expiration_date": "2034-01-10"}],
        "certificates": [{"id": 11, "certificate_label": "CS-9", "quantity": 500, "security_type": "Common", "issue_date": "2023-05-01"}],
    }]},
    "links": ["https://app.carta.com/api/portfolio/7/fmv-history/", "https://app.carta.com/logout/", "https://evil.example.com/x"],
}
OTHER = {"results": [{"id": "r1", "label": "RSU-3", "type": "RSU", "quantity": 1200, "grantDate": "2025-06-01",
                      "vestingSchedule": {"name": "4 years quarterly"}, "vestedQuantity": 300,
                      "company": {"name": "Beta Labs", "id": "b9", "fmvPerShare": 12.5}}]}


PK = 5550001
WEB = [
    {"url": f"https://app.carta.com/investors/individual/{PK}/portfolio/#embedded-0",
     "data": {"corporation_pk": PK, "account-name": "Pat Doe's Portfolio", "user_first_name": "Pat"}},
    {"url": f"https://app.carta.com/api/investors/portfolio/fund/{PK}/list/",
     "data": {"count": 2, "results": {"companies": [
         {"name": "Northwind Payments, Inc.", "corporation_id": 900, "landing_url": f"/investors/individual/{PK}/portfolio/900/"},
         {"name": "Harbor Sails, Inc.", "corporation_id": 800}]}}},
    {"url": f"https://app.carta.com/api/profiles/profile/{PK}/", "data": {"legal_name": "Pat Doe's Portfolio", "city": "Somewhere"}},
    {"url": f"https://app.carta.com/api/investors/holdings/portfolio/{PK}/corporation/900/securities/",
     "data": {"option_grants": {"holdings": [
         {"id": 1901, "owner_id": PK, "issuer_id": 900, "label": "ES-452", "quantity": 20619, "unit_descriptor": "option",
          "issue_ts_ms": 1732348800000, "expiration_ts_ms": 2047795200000, "is_canceled": False, "is_expired": False,
          "is_vesting": True, "cumulative_vested_shares": 10739, "sub_type": "ISO", "status": "OUTSTANDING",
          "exercised_quantity": 0, "exercise_price": {"currency": "USD", "amount": "3.50"}},
         {"id": 1902, "owner_id": PK, "issuer_id": 900, "label": "ES-858", "quantity": 3002, "issue_ts_ms": 1769155200000,
          "cumulative_vested_shares": 500, "sub_type": "ISO", "status": "OUTSTANDING", "exercised_quantity": 0,
          "exercise_price": {"currency": "USD", "amount": "4.78"}}],
         "aggregations": {"total_quantity": 23621, "vested_quantity": 11239}},
         "rsus": {"holdings": [], "aggregations": {"total_quantity": 0}}}},
    {"url": f"https://app.carta.com/api/issuers/v1/900/fair-market-value/portfolio/{PK}/",
     "data": {"fair_market_value": {"value": {"currency": "USD", "amount": "4.78"}, "expires_at": None}}},
    {"url": f"https://app.carta.com/api/investors/holdings/portfolio/{PK}/corporation/800/securities/",
     "data": {"option_grants": {"holdings": [
         {"id": 1801, "issuer_id": 800, "label": "ES-65", "quantity": 8000, "is_canceled": True, "is_expired": True,
          "status": "CANCELED", "sub_type": "ISO", "cumulative_vested_shares": 3000, "exercised_quantity": 2000,
          "exercise_price": {"currency": "USD", "amount": "0.50"}}]},
      "certificates": {"holdings": [
          {"id": 1802, "issuer_id": 800, "label": "CS-25", "quantity": 2000, "is_canceled": True, "status": "CANCELED",
           "cumulative_vested_shares": 0, "price": {"currency": "USD", "amount": "0.50"}}]}}},
    {"url": f"https://app.carta.com/api/issuers/v1/800/fair-market-value/portfolio/{PK}/",
     "data": {"fair_market_value": {"value": None, "expires_at": None}}},
]
# What Carta's start page (/home/) loads: the accounts you can switch to, each with the address that opens it.
SWITCHER = "https://app.carta.com/api/fe-platform/account-switcher/"


def account(n: int | str, **kw) -> dict:
    return {"name": f"Pat Doe's account {n}", "id": f"organization_pk:{n}", "accountType": "portfolio",
            "url": f"/api/profiles/landing-page-redirect/o/{n}/", **kw}


def landing(n: int | str) -> str:
    return f"https://app.carta.com/api/profiles/landing-page-redirect/o/{n}/"


PORTFOLIO = f"https://app.carta.com/investors/individual/{PK}/portfolio/"
HOLDINGS_URL = "https://app.carta.com/api/portfolio/7/"
# Made-up sign-in and support-chat details of the kind Carta's pages carry: none is ever saved.
EMAIL, PIN, TOKEN = "pat.doe@example.com", "pin-made-up-0417", "tok-made-up-4f9a"
CHAT = {"config": {"userToken": TOKEN, "apiKey": TOKEN}, "users": [{"email": EMAIL, "support_pin": PIN}]}
PROFILE = {"user": {"email": EMAIL, "support_pin": PIN, "access_token": TOKEN, "first_name": "Pat"}}
HOME = "https://app.carta.com/home/"


class ReadTests(unittest.TestCase):
    def test_finds_companies_and_grants(self):
        found = carta_web.read([{"url": "a", "data": HOLDINGS}, {"url": "b", "data": OTHER}])
        companies = {c["id"]: c for c in found["companies"]}
        self.assertEqual(companies["carta:42"]["name"], "Acme Robotics, Inc.")
        self.assertEqual((companies["carta:42"]["price"], companies["carta:42"]["price_date"]), (4.25, "2026-03-01"))
        self.assertEqual((companies["carta:b9"]["name"], companies["carta:b9"]["price"]), ("Beta Labs", 12.5))
        grants = {g["id"]: (cid, g) for cid, g, _ in found["grants"]}
        cid, og = grants["carta-web:option:11"]
        self.assertEqual((cid, og["kind"], og["quantity"], og["strike"], og["vest_months"], og["cliff_months"], og["vested_reported"]),
                         ("carta:42", "iso", 48000.0, 1.0, 48, 12, 33000.0))
        cid, cs = grants["carta-web:shares:11"]
        self.assertEqual((cid, cs["kind"], cs["quantity"]), ("carta:42", "shares", 500.0))
        cid, rsu = grants["carta-web:rsu:r1"]
        self.assertEqual((cid, rsu["kind"], rsu["vest_months"], rsu["vest_every"]), ("carta:b9", "rsu", 48, 3))

    def test_carta_web_app_shapes(self):
        found = carta_web.read(WEB)
        self.assertEqual([(c["id"], c["name"], c["price"]) for c in found["companies"]],
                         [("carta:900", "Northwind Payments, Inc.", 4.78)])
        grants = {g["id"]: (cid, g) for cid, g, _ in found["grants"]}
        self.assertEqual(sorted(grants), ["carta-web:option:1901", "carta-web:option:1902"])
        cid, g = grants["carta-web:option:1901"]
        self.assertEqual((cid, g["kind"], g["label"], g["quantity"], g["strike"], g["vested_reported"], g["exercised"]),
                         ("carta:900", "iso", "ES-452", 20619.0, 3.5, 10739.0, 0.0))
        self.assertEqual((g["granted_on"], g["expires_on"]), ("2024-11-23", "2034-11-22"))
        self.assertEqual(found["gone"], ["carta-web:option:1801", "carta-web:shares:1802"])

    def test_company_known_only_by_number(self):
        found = carta_web.read([WEB[3]])
        self.assertEqual([(c["id"], c["name"]) for c in found["companies"]], [("carta:900", "Carta company 900")])
        self.assertEqual(len(found["grants"]), 2)


class ImportTests(DbCase):
    def test_import(self):
        self.assertEqual(carta_web.start(self.c)["start_url"], "https://app.carta.com/")
        r = carta_web.ingest(self.c, "https://app.carta.com/api/portfolio/7/", HOLDINGS)
        self.assertEqual(r["follow"], ["https://app.carta.com/api/portfolio/7/fmv-history/",
                                       "https://app.carta.com/api/portfolio/7/issuers/42/securities/"])
        carta_web.ingest(self.c, "https://app.carta.com/api/other/", OTHER)
        with self.assertRaises(carta_web.CartaWebError):
            carta_web.ingest(self.c, "https://evil.example.com/api", OTHER)
        self.assertEqual(carta_web.finish(self.c), {"companies": 2, "grants": 3, "pages": 2})
        o = equity.overview(self.c, date(2026, 9, 27))
        acme = next(c for c in o["companies"] if c["name"].startswith("Acme"))
        self.assertEqual((acme["source"], acme["share_price"]), ("carta", 4.25))
        self.assertEqual(acme["vested_value"], round(33000 * 3.25 + 500 * 4.25, 2))
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/api/portfolio/7/", HOLDINGS)
        carta_web.finish(self.c)
        self.assertEqual(self.c.execute(select(func.count()).select_from(EquityGrant)).fetchone()[0], 3)
        self.assertTrue(carta.settings(self.c)["web_last"])

    def test_import_web_app_shapes(self):
        carta_web.start(self.c)
        follow = carta_web.ingest(self.c, WEB[0]["url"], WEB[0]["data"])["follow"]
        self.assertEqual(follow, [f"https://app.carta.com/api/investors/portfolio/fund/{PK}/list/"])
        follow = carta_web.ingest(self.c, WEB[1]["url"], WEB[1]["data"])["follow"]
        self.assertIn(f"https://app.carta.com/api/investors/holdings/portfolio/{PK}/corporation/900/securities/", follow)
        self.assertIn(f"https://app.carta.com/api/issuers/v1/800/fair-market-value/portfolio/{PK}/", follow)
        for c in WEB[2:]:
            carta_web.ingest(self.c, c["url"], c["data"])
        self.assertEqual(carta_web.finish(self.c), {"companies": 1, "grants": 2, "pages": len(WEB)})
        o = equity.overview(self.c, date(2026, 9, 28))
        self.assertEqual([c["name"] for c in o["companies"]], ["Northwind Payments, Inc."])
        self.c.execute(insert(EquityGrant).values(id="carta-web:option:1801", company_id="carta:900", kind="iso",
                                                  quantity=8000, source="carta"))
        carta_web.start(self.c)
        for c in WEB:
            carta_web.ingest(self.c, c["url"], c["data"])
        carta_web.finish(self.c)
        self.assertEqual(self.c.execute(select(func.count()).select_from(EquityGrant)).fetchone()[0], 2)

    def test_nothing_found_says_so(self):
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/api/me/", {"user": {"name": "Alex"}})
        self.assertEqual(carta_web.finish(self.c)["grants"], 0)
        self.assertIn("Download what it read", carta.settings(self.c)["web_error"])
        self.assertTrue(carta.settings(self.c)["web_capture"])

    def test_a_read_with_a_page_that_wouldnt_open_is_saved_and_keeps_the_last_reads_day_and_a_warning(self):
        def web() -> dict:
            return {k: v for k, v in carta.settings(self.c).items() if k in ("web_last", "web_via", "web_error")}

        db.set_setting(self.c, sk.CARTA_WEB_LAST, "2026-03-02")   # an earlier read, by the browser extension
        db.set_setting(self.c, sk.CARTA_WEB_LAST_ERROR, "An older warning.")
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/api/portfolio/7/", HOLDINGS)
        self.assertEqual(carta_web.finish(self.c, date(2026, 3, 9), via="app", skipped=1),
                         {"companies": 1, "grants": 2, "pages": 1, "skipped": 1})
        self.assertEqual(self.c.execute(select(func.count()).select_from(EquityGrant)).scalar(), 2)
        partial = ("Runway couldn't open 1 of Carta's pages, so some holdings may be out of date. "
                   "It will try again at the next import.")
        self.assertEqual(web(), {"web_last": "2026-03-02", "web_via": None, "web_error": partial})
        carta_web.finish(self.c, date(2026, 3, 9), via="app", skipped=2)
        self.assertEqual(web()["web_error"], partial.replace("open 1 of", "open 2 of"))
        # The next one that opens every page is a full read again.
        self.assertEqual(carta_web.finish(self.c, date(2026, 3, 10), via="app"), {"companies": 1, "grants": 2, "pages": 1})
        self.assertEqual(web(), {"web_last": "2026-03-10", "web_via": "app", "web_error": None})

    def test_a_first_read_with_a_page_that_wouldnt_open_isnt_a_full_one(self):
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/api/portfolio/7/", HOLDINGS)
        carta_web.finish(self.c, via="app", skipped=1)
        s = carta.settings(self.c)
        self.assertEqual((s["web_last"], s["web_via"]), (None, None))
        self.assertIn("couldn't open 1 of Carta's pages", s["web_error"])

    def test_a_read_with_a_page_that_wouldnt_open_still_drops_a_grant_carta_calls_canceled(self):
        self.c.execute(insert(EquityCompany).values(id="carta:800", name="Harbor Sails, Inc.", source="carta"))
        self.c.execute(insert(EquityGrant).values(id="carta-web:option:1801", company_id="carta:800", kind="iso", quantity=8000,
                                                  source="carta"))
        carta_web.start(self.c)
        for c in WEB:
            carta_web.ingest(self.c, c["url"], c["data"])
        carta_web.finish(self.c, skipped=1)
        self.assertEqual(sorted(self.c.execute(select(EquityGrant.id)).scalars()), ["carta-web:option:1901", "carta-web:option:1902"])

    def test_nothing_found_also_says_how_many_pages_wouldnt_open(self):
        db.set_setting(self.c, sk.CARTA_WEB_LAST, "2026-03-02")
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/home/", {"page": True})
        for skipped, ending in ((1, "Read: app.carta.com /home/. 1 page wouldn't open."),
                                (2, "Read: app.carta.com /home/. 2 pages wouldn't open.")):
            self.assertEqual(carta_web.finish(self.c, skipped=skipped), {"companies": 0, "grants": 0, "pages": 0, "skipped": skipped})
            s = carta.settings(self.c)
            self.assertTrue(s["web_error"].startswith("Runway didn't find any grants"), s["web_error"])
            self.assertTrue(s["web_error"].endswith(ending), s["web_error"])
            self.assertEqual(s["web_last"], "2026-03-02")
        carta_web.start(self.c)   # nothing read at all: nothing to name
        carta_web.finish(self.c, skipped=1)
        self.assertTrue(carta.settings(self.c)["web_error"].endswith("so the reading can be fixed. 1 page wouldn't open."))

    def test_the_app_says_how_many_pages_wouldnt_open(self):
        def finish(body: dict) -> tuple:
            db.set_setting(self.c, sk.CARTA_WEB_LAST, "2026-03-02")
            carta_web.start(self.c)
            carta_web.ingest(self.c, "https://app.carta.com/api/portfolio/7/", HOLDINGS)
            reply = retail_api.EXT_ROUTES["/api/ext/carta/finish"](self.c, body, None)
            s = carta.settings(self.c)
            return reply.get("skipped"), s["web_last"] == "2026-03-02", bool(s["web_error"])

        for n in (1, 100):
            self.assertEqual(finish({"skipped": n}), (n, True, True), n)
        # An app from before this sends nothing; anything that isn't a count of pages is none, too.
        for body in ({}, *({"skipped": v} for v in (0, -1, 101, 1000, 1.5, "x", "1", True, None, [1], {}))):
            self.assertEqual(finish(body), (None, False, False), body)

    def test_opens_the_portfolio_the_account_list_names_once(self):
        carta_web.start(self.c)
        accounts = {"accounts": [account(1, accountType="company"), account(5550002)]}
        self.assertEqual(carta_web.ingest(self.c, SWITCHER, accounts), {"follow": [], "open": [landing(5550002)]})
        self.assertEqual(carta_web.ingest(self.c, SWITCHER, accounts)["open"], [])
        # Another address naming it again, with one more: only the new one.
        again = {"accounts": [account(5550002), account(5550003)]}
        self.assertEqual(carta_web.ingest(self.c, SWITCHER + "?page=2", again)["open"], [landing(5550003)])
        self.assertEqual(carta_web.ingest(self.c, SWITCHER + "?page=3", again)["open"], [])
        carta_web.start(self.c)   # the next import opens it again
        self.assertEqual(carta_web.ingest(self.c, SWITCHER, accounts)["open"], [landing(5550002)])

    def test_opens_every_account_when_none_is_called_a_portfolio(self):
        carta_web.start(self.c)
        r = carta_web.ingest(self.c, SWITCHER, {"accounts": [account(1, accountType="company"), account(2, accountType=None)]})
        self.assertEqual(r["open"], [landing(1), landing(2)])

    def test_opens_only_app_carta_com_and_at_most_three(self):
        carta_web.start(self.c)
        bad = ["https://evil.example.com/o/1/", "//evil.example.com/o/1/", "https://carta.com/o/1/", "https://www.carta.com/o/1/",
               "http://app.carta.com/o/1/", "https://pat@app.carta.com/o/1/", "https://app.carta.com@evil.example.com/o/1/",
               "https://app.carta.com.evil.example.com/o/1/", "javascript:alert(1)", "https://[", "/logout/?next=/o/1/", "", None, 7]
        accounts = [*(account(n, url=u) for n, u in enumerate(bad)), "not an account", *(account(n) for n in range(101, 106))]
        self.assertEqual(carta_web.ingest(self.c, SWITCHER, {"accounts": accounts}),
                         {"follow": [], "open": [landing(101), landing(102), landing(103)]})
        # The two left out aren't opened by reading the same list again.
        self.assertEqual(carta_web.ingest(self.c, SWITCHER + "?page=2", {"accounts": accounts})["open"], [])

    def test_only_an_account_list_is_opened(self):
        carta_web.start(self.c)
        for url, data in (("https://app.carta.com/api/me/", {"accounts": [account(1)]}),
                          ("https://app.carta.com/api/me/?from=/account-switcher/", {"accounts": [account(1)]}),
                          (SWITCHER, [account(1)]), (SWITCHER + "?page=2", {"accounts": {"1": account(1)}}),
                          (SWITCHER + "?page=3", None)):
            self.assertEqual(carta_web.ingest(self.c, url, data)["open"], [], url)

    def test_an_account_list_that_isnt_kept_opens_nothing(self):
        # Once the capture is full nothing more is kept, so there's no use in more pages (and nothing to say what was opened).
        from unittest import mock
        carta_web.start(self.c)
        with mock.patch.object(carta_web, "MAX_CAPTURE", 10):
            self.assertEqual(carta_web.ingest(self.c, SWITCHER, {"accounts": [account(1)]})["open"], [])

    def test_a_page_the_app_opened_is_kept_as_its_address_and_names_your_companies(self):
        carta_web.start(self.c)
        page = f"https://app.carta.com/investors/individual/{PK}/portfolio/"
        companies = f"https://app.carta.com/api/investors/portfolio/fund/{PK}/list/"
        self.assertEqual(carta_web.ingest(self.c, page, {"page": True}), {"follow": [companies], "open": []})
        self.assertEqual(json.loads(db.get_setting(self.c, sk.CARTA_WEB_CAPTURE)), [{"url": page}])
        carta_web.ingest(self.c, page, {"page": True})   # opened again: kept once
        self.assertEqual(json.loads(db.get_setting(self.c, sk.CARTA_WEB_CAPTURE)), [{"url": page}])
        # A reply from the page's own address is still kept, and a page isn't counted as a reply.
        carta_web.ingest(self.c, page, {"results": []})
        self.assertEqual(json.loads(db.get_setting(self.c, sk.CARTA_WEB_CAPTURE)), [{"url": page}, {"url": page, "data": {"results": []}}])
        self.assertEqual(carta_web.finish(self.c)["pages"], 1)
        with self.assertRaises(carta_web.CartaWebError):
            carta_web.ingest(self.c, "https://evil.example.com/investors/individual/1/portfolio/", {"page": True})

    def test_never_wanders_to_cartas_marketing_pages(self):
        carta_web.start(self.c)
        products = {"products": [{"url": "https://carta.com/lp-portfolio-analytics/"}, {"url": "https://www.carta.com/equity-management/"},
                                 {"url": "https://carta.com/api/portfolio/7/"}, {"url": "https://support.carta.com/s/equity/"}]}
        self.assertEqual(carta_web.ingest(self.c, "https://app.carta.com/api/fe-platform/home-products/", products), {"follow": [], "open": []})
        self.assertEqual(carta_web.ingest(self.c, SWITCHER, {"accounts": [account(1, url="https://carta.com/lp-portfolio-analytics/")]}),
                         {"follow": [], "open": []})
        self.assertEqual(carta_web.ingest(self.c, "https://carta.com/equity-management/", {"page": True}), {"follow": [], "open": []})

    def test_nothing_found_names_what_was_read_by_path_only(self):
        carta_web.start(self.c)
        carta_web.ingest(self.c, f"{PORTFOLIO}#embedded-0", {"user": {"email": EMAIL}})
        carta_web.ingest(self.c, f"{PORTFOLIO}#embedded-1", {"chat": {"token": TOKEN}})
        carta_web.ingest(self.c, f"{SWITCHER}?email={EMAIL}&token={TOKEN}", {"accounts": [account(5550002)], "token": TOKEN})
        carta_web.finish(self.c)
        error = carta.settings(self.c)["web_error"]
        self.assertTrue(error.endswith("so the reading can be fixed. Read: app.carta.com /investors/individual/#/portfolio/ (embedded) x2, "
                                       "app.carta.com /api/fe-platform/account-switcher/"), error)
        for value in (EMAIL, TOKEN, "Pat Doe", "5550002"):
            self.assertNotIn(value, error)
        carta_web.start(self.c)   # nothing read at all: nothing to name
        carta_web.finish(self.c)
        self.assertTrue(carta.settings(self.c)["web_error"].endswith("so the reading can be fixed."))

    def test_what_was_read_names_pages_first_blanks_numbers_and_stops_at_eight(self):
        carta_web.start(self.c)
        for n in range(1, 12):
            carta_web.ingest(self.c, f"https://app.carta.com/api/{'x' * n}/{n}/", {"n": n})
        for n in (900, 800):
            carta_web.ingest(self.c, f"https://app.carta.com/investors/individual/{PK}/portfolio/{n}/", {"page": True})
        carta_web.finish(self.c)
        read = carta.settings(self.c)["web_error"].split(" Read: ")[1]
        self.assertEqual(read.split(", "), ["app.carta.com /investors/individual/#/portfolio/#/ x2",
                                            *(f"app.carta.com /api/{'x' * n}/#/" for n in range(1, 8))])

    def capture(self) -> list:
        """What a read saved, as the file Settings downloads has it."""
        return json.loads(equity_api.api_carta_capture(self.c, {}, {}).body)

    def no_private_values(self) -> None:
        """Neither what a read saved nor its download has a made-up email, PIN or token in it."""
        for saved in (equity_api.api_carta_capture(self.c, {}, {}).body.decode(), json.dumps(carta_web._capture(self.c))):
            for value in (EMAIL, PIN, TOKEN):
                self.assertNotIn(value, saved)

    def test_saves_the_holdings_and_not_cartas_support_chat_or_your_profile(self):
        sent = [(f"{HOME}#embedded-0", PROFILE),
                ("https://app.carta.com/api/support-hub/config/", CHAT), ("https://support-hub.app.carta.com/api/config/", CHAT),
                (HOLDINGS_URL, HOLDINGS)]
        carta_web.start(self.c)
        for url, data in sent:
            carta_web.ingest(self.c, url, data)
        self.assertEqual(self.capture(), [{"url": HOLDINGS_URL, "data": HOLDINGS}])
        self.assertEqual(carta_web._capture(self.c), self.capture())
        self.no_private_values()
        self.assertEqual(carta_web.read(self.capture()), carta_web.read([{"url": url, "data": data} for url, data in sent]))
        self.assertEqual(carta_web.finish(self.c), {"companies": 1, "grants": 2, "pages": 1})

    def test_the_data_a_page_outside_investors_came_with_is_saved_only_when_a_grant_is_in_it(self):
        carta_web.start(self.c)
        page = "https://app.carta.com/my-equity/#embedded-1"   # a made-up new home for the portfolio
        carta_web.ingest(self.c, f"{HOME}#embedded-0", PROFILE)
        carta_web.ingest(self.c, f"{HOME}#embedded-1", {"company": {"name": "Acme Robotics, Inc.", "id": 42}, **PROFILE})   # a company, no grant
        carta_web.ingest(self.c, page, {**HOLDINGS, **PROFILE})
        blank = {"user": {"email": "…", "support_pin": "…", "access_token": "…", "first_name": "Pat"}}
        self.assertEqual(self.capture(), [{"url": page, "data": {**HOLDINGS, **blank}}])
        self.no_private_values()
        self.assertEqual(carta_web.finish(self.c), {"companies": 1, "grants": 2, "pages": 1})
        # Under /investors/ it's saved with or without one.
        carta_web.start(self.c)
        carta_web.ingest(self.c, f"{PORTFOLIO}#embedded-0", PROFILE)
        self.assertEqual(self.capture(), [{"url": f"{PORTFOLIO}#embedded-0", "data": blank}])

    def test_a_canceled_grant_in_a_pages_data_outside_investors_is_removed_from_equity(self):
        carta_web.start(self.c)
        carta_web.ingest(self.c, HOLDINGS_URL, HOLDINGS)
        carta_web.finish(self.c)
        company = HOLDINGS["portfolio"]["holdings"][0]
        canceled = {"securities": [{**company["option_grants"][0], "issuer_id": 42, "status": "CANCELED"}]}
        carta_web.start(self.c)
        carta_web.ingest(self.c, HOLDINGS_URL, {"holdings": [{**company, "option_grants": []}]})
        carta_web.ingest(self.c, "https://app.carta.com/my-equity/#embedded-0", canceled)   # nothing but the canceled one
        self.assertEqual(carta_web.finish(self.c), {"companies": 1, "grants": 1, "pages": 2})
        self.assertEqual(list(self.c.execute(select(EquityGrant.id)).scalars()), ["carta-web:shares:11"])

    def test_a_pages_data_the_reader_cant_follow_isnt_saved(self):
        odd = {"company": {"name": {"en": "Acme Robotics, Inc."}}, "corporation_pk": PK}
        carta_web.start(self.c)
        self.assertEqual(carta_web.ingest(self.c, f"{HOME}#embedded-0", odd),
                         {"follow": [f"https://app.carta.com/api/investors/portfolio/fund/{PK}/list/"], "open": []})
        self.assertEqual(self.capture(), [])
        db.set_setting(self.c, sk.CARTA_WEB_CAPTURE, json.dumps([{"url": f"{HOME}#embedded-0", "data": odd}, {"url": HOME}]))
        self.assertEqual(self.capture(), [{"url": HOME}])   # nor does one saved before stop the download

    def test_which_replies_are_saved(self):
        app = "https://app.carta.com"
        chrome = [f"{app}{path}" for path in (
            "/api/support-hub/config/", "/api/fe-platform/pendo-config/", "/api/fe-platform/global-nav-config/?v=2",
            "/api/communication-center/unread/", "/api/data-rooms/7/", "/api/tasks/", "/api/tasks", "/api/profiles/list_cached/")]
        elsewhere = ["https://support-hub.app.carta.com/api/me/", "https://carta.com/api/portfolio/7/", "https://api.carta.com/v1/me/",
                     "https://pat@app.carta.com/api/me/"]
        embedded = [f"{app}/home/#embedded-0", f"{app}/home/#/investors/#embedded-1", f"{app}/home/?next=/investors/#embedded-0"]
        saved = [HOLDINGS_URL, SWITCHER, f"{PORTFOLIO}#embedded-0", f"{app}/api/fe-platform/home-products/", f"{app}/api/profiles/profile/7/",
                 # An address Runway doesn't know is saved, and so is one with a listed name in only a piece of its path, or in its query.
                 f"{app}/api/something-new/", f"{app}/api/data-rooms-holdings/7/", f"{app}/api/investors/tasks/", f"{app}/api/me/?from=/support-hub/"]
        carta_web.start(self.c)
        for url in (*chrome, *elsewhere, *embedded, *saved):
            carta_web.ingest(self.c, url, {"n": 1})
        self.assertEqual([c["url"] for c in self.capture()], saved)

    def test_a_saved_reply_has_no_emails_pins_or_tokens(self):
        private = ("email", "user_email", "confirmed_extra_emails", "support_pin", "access_pin", "token", "userToken", "userKey", "apiKey",
                   "licenseKey", "sierraUserAssertion", "chatToken", "refresh_token",
                   "userEmail", "supportPin", "api_key",   # the same names, spelled Carta's other way
                   "emailAddress", "primary_email", "contactEmails", "email-verified")   # any key with an email in its name
        kept = {"id": 7, "name": "Acme Robotics, Inc.", "tokens": 3, "token_count": 4, "pinned": True, "key": "k", "none": None}
        reply = {**kept, **dict.fromkeys(private, TOKEN), "deep": [[{"a": {"token": {"value": TOKEN}, "confirmed_extra_emails": [EMAIL], **kept}}]]}
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/api/me/", reply)
        self.assertEqual(self.capture(), [{"url": "https://app.carta.com/api/me/", "data": {
            **kept, **dict.fromkeys(private, "…"), "deep": [[{"a": {"token": "…", "confirmed_extra_emails": "…", **kept}}]]}}])
        self.assertEqual(reply["token"], TOKEN)   # what was sent isn't changed

    def test_a_saved_address_has_no_emails_or_tokens(self):
        carta_web.start(self.c)
        reply, page = "https://app.carta.com/api/portfolio/9/?page_token={}&email={}&size=2", "https://app.carta.com/home/?from=x#access_token={}"
        for _ in range(2):   # saved once, as any address is
            carta_web.ingest(self.c, reply.format(TOKEN, EMAIL), {"n": 1})
            carta_web.ingest(self.c, page.format(TOKEN), {"page": True})
        carta_web.ingest(self.c, reply.format(TOKEN + "-2", EMAIL), {"n": 2})   # the next part of the same list
        self.assertEqual(self.capture(), [{"url": reply.format("…", "…"), "data": {"n": 1}}, {"url": page.format("…")},
                                          {"url": reply.format("…", "…"), "data": {"n": 2}}])

    def test_an_address_in_a_saved_reply_has_no_emails_or_tokens(self):
        def reply(token: str, email: str) -> dict:
            return {"next": f"/api/portfolio/9/?page_token={token}&size=2#email={email}", "n": 1, "none": None,
                    "documents": [{"href": f"https://files.example.com/a?access_token={token}&v=1"}, f"HTTP://files.example.com/?user_email={email}"],
                    "note": "Is a=b&token=c? Yes/no", "plain": "https://files.example.com/a?v=1&key=k"}
        carta_web.start(self.c)
        r = carta_web.ingest(self.c, "https://app.carta.com/api/me/", reply(TOKEN, EMAIL))
        self.assertEqual(r["follow"], [f"https://app.carta.com/api/portfolio/9/?page_token={TOKEN}&size=2"])   # the app reads it as Carta gave it
        self.assertEqual(self.capture(), [{"url": "https://app.carta.com/api/me/", "data": reply("…", "…")}])
        self.no_private_values()

    def test_an_account_whose_address_has_a_token_is_opened_once(self):
        carta_web.start(self.c)
        accounts = {"accounts": [account(n, url=f"/api/profiles/landing-page-redirect/o/{n}/?login_token={TOKEN}") for n in (1, 2)]}
        first = carta_web.ingest(self.c, "https://api.carta.com/account-switcher/", {"accounts": accounts["accounts"][:1]})
        self.assertEqual(first["open"], [f"{landing(1)}?login_token={TOKEN}"])
        self.assertEqual(carta_web.ingest(self.c, SWITCHER, accounts)["open"], [f"{landing(2)}?login_token={TOKEN}"])
        self.assertEqual(carta_web.ingest(self.c, SWITCHER + "?page=2", accounts)["open"], [])
        self.no_private_values()

    def test_a_read_saved_before_is_downloaded_without_the_support_chat_your_profile_or_the_private_values(self):
        def holdings(email: str, token: str) -> dict:
            return {**HOLDINGS, "viewer": {"primaryEmail": email, "photo": f"/photo/?session_token={token}"}}
        before = [{"url": HOME}, {"url": f"{HOME}#embedded-0", "data": PROFILE},
                  {"url": "https://app.carta.com/api/support-hub/config/", "data": CHAT},
                  {"url": "https://support-hub.app.carta.com/api/config/", "data": CHAT},
                  {"url": f"{HOLDINGS_URL}?token={TOKEN}", "data": holdings(EMAIL, TOKEN)}]
        db.set_setting(self.c, sk.CARTA_WEB_CAPTURE, json.dumps(before))
        self.assertEqual(self.capture(), [{"url": HOME}, {"url": f"{HOLDINGS_URL}?token=…", "data": holdings("…", "…")}])
        body = equity_api.api_carta_capture(self.c, {}, {}).body.decode()
        for value in (EMAIL, PIN, TOKEN):
            self.assertNotIn(value, body)

    def test_a_reply_that_isnt_saved_still_says_what_to_read_next(self):
        carta_web.start(self.c)
        companies = f"https://app.carta.com/api/investors/portfolio/fund/{PK}/list/"
        self.assertEqual(carta_web.ingest(self.c, f"{HOME}#embedded-0", {"corporation_pk": PK, "email": EMAIL}), {"follow": [companies], "open": []})
        # The page's own address names the companies too.
        self.assertEqual(carta_web.ingest(self.c, f"{HOME}?next=/investors/individual/{PK}/portfolio/#embedded-0", PROFILE),
                         {"follow": [companies], "open": []})
        self.assertEqual(carta_web.ingest(self.c, "https://app.carta.com/api/tasks/", {"url": "/api/portfolio/7/fmv/"})["follow"],
                         ["https://app.carta.com/api/portfolio/7/fmv/"])
        self.assertEqual(self.capture(), [])

    def test_an_account_list_that_isnt_saved_is_opened_once(self):
        accounts = {"accounts": [account(1, accountType="company"), account(5550002)], "email": EMAIL}
        for elsewhere in ("https://api.carta.com/account-switcher/", "https://app.carta.com/account-switcher/#embedded-0"):
            carta_web.start(self.c)
            self.assertEqual(carta_web.ingest(self.c, elsewhere, accounts)["open"], [landing(5550002)])
            self.assertEqual(self.capture(), [{"url": elsewhere, "data": {"accounts": [{"url": landing(5550002)}]}}])   # nothing but what it opened
            for url in (elsewhere, SWITCHER.replace("app.", "api."), SWITCHER):
                self.assertEqual(carta_web.ingest(self.c, url, accounts)["open"], [], url)

    def test_nothing_found_counts_only_the_replies_that_were_saved(self):
        carta_web.start(self.c)
        carta_web.ingest(self.c, "https://app.carta.com/home/", {"page": True})
        carta_web.ingest(self.c, f"{HOME}#embedded-0", CHAT)
        carta_web.ingest(self.c, "https://app.carta.com/api/support-hub/config/", CHAT)
        for n in (7, 8):
            carta_web.ingest(self.c, f"https://app.carta.com/api/profiles/profile/{n}/", {"city": "Somewhere"})
        self.assertEqual(carta_web.finish(self.c), {"companies": 0, "grants": 0, "pages": 2})
        error = carta.settings(self.c)["web_error"]
        self.assertTrue(error.endswith(" Read: app.carta.com /home/, app.carta.com /api/profiles/profile/#/ x2"), error)

    def test_a_later_import_keeps_what_carta_left_out_and_drops_what_is_gone(self):
        from unittest import mock

        def grant(gid, qty, **kw):
            return {"id": gid, "kind": "iso", "label": None, "quantity": qty, "strike": 1.0, "granted_on": "2024-01-10",
                    "vest_start": "2024-01-15", "vest_months": kw.get("months"), "cliff_months": 12, "vest_every": kw.get("every", 1),
                    "exercised": 0.0, "vested_reported": None, "expires_on": None}
        first = {"companies": [{"id": "carta:42", "name": "Acme", "price": 4.25, "price_date": "2026-03-01"}],
                 "grants": [("carta:42", grant("carta:1", 100.0, months=48, every=3), {"a": 1}),
                            ("carta:42", grant("carta:2", 50.0, months=48), {"b": 2})], "gone": []}
        again = {"companies": [{"id": "carta:42", "name": "Carta company 42", "unnamed": True, "price": None, "price_date": None}],
                 "grants": [("carta:42", grant("carta:1", 120.0), {"a": 3})], "gone": ["carta:2"]}
        for found in (first, again):
            with mock.patch.object(carta_web, "read", return_value=found):
                carta_web.finish(self.c)
            if found is first:
                self.c.execute(insert(EquityGrant).values(id="m1", company_id="carta:42", kind="rsu", quantity=5,
                                                          source="manual"))
        company = dict(self.c.execute(select(EquityCompany.id, EquityCompany.name, EquityCompany.share_price,
                                             EquityCompany.price_as_of, EquityCompany.source)).fetchone())
        self.assertEqual(company, {"id": "carta:42", "name": "Acme", "share_price": 4.25, "price_as_of": "2026-03-01", "source": "carta"})
        g = EquityGrant
        grants = [tuple(r) for r in self.c.execute(
            select(g.id, g.quantity, g.vest_months, g.vest_every, g.source, g.raw, g.vested_reported_on.is_not(None)).order_by(g.id))]
        self.assertEqual(grants, [("carta:1", 120.0, 48, 3, "carta", '{"a":3}', 1), ("m1", 5.0, None, 1, "manual", None, 0)])


if __name__ == "__main__":
    unittest.main()
