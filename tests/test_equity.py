"""Equity compensation: vesting, what grants are worth, net worth, and reading it from Carta."""
import io
import json
import time
import unittest
import urllib.error
import urllib.parse
from datetime import date
from email.message import Message
from email.utils import formatdate
from unittest import mock

from sqlalchemy import func, select, update

from runway.providers import carta
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.domain import equity, networth
from runway.server.api import equity as equity_api
from runway.server.common import ApiError
from runway.storage.models import EquityCompany, EquityGrant, Setting
from tests.shared import DbCase

TODAY = date(2026, 9, 27)   # not shared.TODAY, the 27th: its grant and vesting dates are written around it


def grant(**kw):
    g = {"kind": "iso", "quantity": 4800, "strike": 1.0, "vest_start": "2024-01-15", "vest_months": 48, "cliff_months": 12,
         "vest_every": 1, "exercised": 0, "vested_reported": None, "granted_on": "2024-01-10"}
    g.update(kw)
    return g


class VestingTests(unittest.TestCase):
    def test_cliff_then_monthly(self):
        g = grant()
        self.assertEqual(equity.vested_on(g, date(2025, 1, 14)), 0)
        self.assertEqual(equity.vested_on(g, date(2025, 1, 15)), 1200)
        self.assertEqual(equity.vested_on(g, date(2025, 2, 14)), 1200)
        self.assertEqual(equity.vested_on(g, date(2025, 2, 15)), 1300)
        self.assertEqual(equity.vested_on(g, date(2030, 1, 1)), 4800)
        self.assertEqual(equity.fully_vested_on(g), "2028-01-15")

    def test_quarterly_and_immediate(self):
        q = grant(cliff_months=None, vest_every=3, vest_months=12, quantity=1200)
        self.assertEqual([equity.vested_on(q, date(2024, m, 20)) for m in (3, 4, 7)], [0, 300, 600])
        self.assertEqual(equity.vested_on(grant(kind="shares", vest_months=None), TODAY), 4800)
        self.assertEqual(equity.vested_on(grant(vest_start="2027-01-01", vest_months=None), TODAY), 0)
        self.assertEqual(equity.schedule(q)[-1], ("2025-01-15", 1200.0))

    def test_values(self):
        g = grant(exercised=500)
        v = equity.value(g, 5.0, 2000)
        self.assertEqual(v["vested_value"], 4 * 1500 + 5 * 500)
        self.assertEqual(v["unvested_value"], 4 * 2800)
        self.assertEqual(v["exercise_cost"], 1500.0)
        self.assertEqual(equity.value(g, 0.5, 2000)["vested_value"], 250.0)
        self.assertEqual(equity.value(grant(kind="rsu", strike=None), 5.0, 100)["vested_value"], 500.0)

    def test_reported_vesting_wins(self):
        self.assertEqual(equity.vested_now(grant(vested_reported=1234), TODAY), 1234)


class Base(DbCase):
    pass


class ModelTests(Base):
    def test_enter_by_hand_and_net_worth(self):
        cid = equity.save_company(self.c, {"name": "Acme", "share_price": 5})
        equity.save_grant(self.c, cid, {"kind": "iso", "quantity": 4800, "strike": 1, "vest_start": "2024-01-15",
                                        "vest_months": 48, "cliff_months": 12})
        equity.save_grant(self.c, cid, {"kind": "rsu", "quantity": 100, "vest_start": "2020-01-01", "vest_months": 12})
        o = equity.overview(self.c, TODAY)
        acme = o["companies"][0]
        self.assertEqual(next(g for g in acme["grants"] if g["kind"] == "iso")["vested"], 3200)
        self.assertEqual(acme["vested_value"], 3200 * 4 + 100 * 5)
        nw = networth.summary(self.c, TODAY, save=False)
        eq = next(g for g in nw["groups"] if g["key"] == "equity")
        self.assertEqual(eq["total"], 13300.0)
        equity.save_company(self.c, {"in_networth": False}, cid)
        self.assertFalse(any(g["key"] == "equity" for g in networth.summary(self.c, TODAY, save=False)["groups"]))

    def test_checks(self):
        cid = equity.save_company(self.c, {"name": "Acme"})
        for bad, msg in [({"kind": "x", "quantity": 1}, "kind"), ({"kind": "iso", "quantity": 10}, "strike"),
                         ({"kind": "rsu", "quantity": 0}, "number of shares"),
                         ({"kind": "rsu", "quantity": 10, "vest_months": 12, "cliff_months": 24}, "cliff"),
                         ({"kind": "iso", "quantity": 10, "strike": 1, "exercised": 11}, "More exercised"),
                         ({"kind": "rsu", "quantity": 10, "vest_start": "soon"}, "date"),
                         ({"kind": "rsu", "quantity": 10, "vest_months": 100000}, "600 months"),
                         ({"kind": "rsu", "quantity": 10, "vest_months": 12, "vest_every": 601}, "600 months"),
                         ({"kind": "rsu", "quantity": 10, "vest_start": "9999-01-01"}, "between 1900 and 2200")]:
            with self.assertRaisesRegex(equity.EquityError, msg):
                equity.save_grant(self.c, cid, bad)
        gid = equity.save_grant(self.c, cid, {"kind": "rsu", "quantity": 10, "vest_start": "2024-01-01", "vest_months": 12})
        self.c.execute(update(EquityGrant).where(EquityGrant.id == gid).values(vest_months=200000))
        self.c.commit()
        g = equity.overview(self.c, TODAY)["companies"][0]["grants"][0]
        self.assertEqual((g["vested"], g["fully_vested_on"], g["schedule"]), (0.0, None, []))
        self.assertIn("vesting", g["problem"])
        with self.assertRaises(equity.EquityError):
            equity.save_company(self.c, {"name": ""})


class FakeCarta:
    """Carta's API as this code expects it: portfolios -> issuers -> option grants, RSUs, certificates, FMVs."""

    def __init__(self):
        self.calls = []
        self.token_posts = []
        self.data = {
            "portfolios": {"portfolios": [{"id": "p1", "name": "Alex"}]},
            "portfolios/p1/issuers": {"issuers": [{"id": "42", "legalName": "Acme Robotics, Inc."}], "nextPageToken": None},
            "portfolios/p1/issuers/42/optionGrants": {"optionGrants": [
                {"id": "og1", "label": "ES-7", "quantity": {"value": "4800"}, "exercisePrice": {"amount": "1.00", "currency": "USD"},
                 "optionType": "ISO", "issueDate": "2024-01-10", "vestingStartDate": "2024-01-15",
                 "vestingSchedule": {"name": "1/48 monthly, 1 year cliff"}, "vestedQuantity": 3300, "exercisedQuantity": 0,
                 "grantExpirationDate": "2034-01-10"}]},
            "portfolios/p1/issuers/42/fairMarketValues": {"fairMarketValues": [
                {"effectiveDate": "2025-06-01", "value": {"amount": "3.10"}}, {"effectiveDate": "2026-03-01", "value": {"amount": "4.25"}}]},
            "portfolios/p1/issuers/42/certificates": {"certificates": [{"id": "cs9", "label": "CS-9", "quantity": 500, "issueDate": "2023-05-01"}]},
        }

    def __call__(self, req):
        url = urllib.parse.urlsplit(req.full_url)
        if req.get_method() == "POST":
            self.token_posts.append(dict(urllib.parse.parse_qsl(req.data.decode())))
            return io.BytesIO(json.dumps({"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600}).encode())
        path = url.path.split("/v1alpha1/", 1)[1]
        self.calls.append((path, req.headers.get("Authorization")))
        if path not in self.data:
            raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps(self.data[path]).encode())


class FakeTime:
    """The clock and the sleep carta.py paces its requests with: a sleep moves the clock, and is kept."""

    def __init__(self):
        self.now, self.slept = 1000.0, []

    def clock(self):
        return self.now

    def sleep(self, secs):
        self.slept.append(secs)
        self.now += secs

    @property
    def waits(self):
        """The sleeps that weren't only the gap between two requests."""
        return [s for s in self.slept if s > carta.MIN_GAP]


def use_app(conn, env, client_id, secret):
    """Carta in this environment, with these keys of an app made in its developer portal (saved ones, as before variables)."""
    carta.set_env(conn, env)
    db.set_setting(conn, sk.CARTA_CLIENT_ID, client_id)
    db.set_setting(conn, sk.CARTA_CLIENT_SECRET, secret)


class CartaBase(Base):
    """Carta's API with a clock of its own, so nothing here really waits."""

    def setUp(self):
        super().setUp()
        self.time = FakeTime()
        for name, fake in (("_clock", self.time.clock), ("_sleep", self.time.sleep), ("_next_request", 0.0)):
            p = mock.patch.object(carta, name, fake)
            p.start()
            self.addCleanup(p.stop)


class CartaTests(CartaBase):
    def test_sign_in_and_sync(self):
        api = FakeCarta()
        use_app(self.c, "production", "cid", "sec")
        url = carta.authorize_url(self.c, "https://runway.example.com/carta/callback")
        qs = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.assertTrue(url.startswith("https://login.app.carta.com/o/authorize/"))
        self.assertEqual((qs["client_id"], qs["scope"]), ("cid", carta.SCOPES))
        self.assertEqual(set(qs["scope"].split(" ")), {"read_portfolio_info", "read_portfolio_securities",
                                                       "read_portfolio_issuervaluations"})
        with self.assertRaises(carta.CartaError):
            carta.finish_authorize(self.c, "code-1", "not-the-state", opener=api)
        carta.authorize_url(self.c, "https://runway.example.com/carta/callback")
        state = db.get_setting(self.c, "carta_oauth_state").split(" ")[0]
        carta.finish_authorize(self.c, "code-1", state, opener=api)
        self.assertEqual(api.token_posts[0]["redirect_uri"], "https://runway.example.com/carta/callback")
        raw = self.c.execute(select(Setting.value).where(Setting.key == "carta_access_token")).fetchone()[0]
        self.assertTrue(raw.startswith("enc:"))
        out = carta.sync(self.c, opener=api)
        self.assertEqual(out, {"companies": 1, "grants": 2})
        self.assertTrue(all(auth == "Bearer at-1" for _, auth in api.calls))
        o = equity.overview(self.c, TODAY)
        acme = o["companies"][0]
        self.assertEqual((acme["name"], acme["share_price"], acme["price_as_of"]), ("Acme Robotics, Inc.", 4.25, "2026-03-01"))
        og = next(g for g in acme["grants"] if g["kind"] == "iso")
        self.assertEqual((og["quantity"], og["strike"], og["vest_months"], og["cliff_months"], og["vested"], og["expires_on"]),
                         (4800, 1.0, 48, 12, 3300, "2034-01-10"))
        shares = next(g for g in acme["grants"] if g["kind"] == "shares")
        self.assertEqual(shares["vested"], 500)
        self.assertEqual(acme["vested_value"], round(3300 * 3.25 + 500 * 4.25, 2))
        carta.sync(self.c, opener=api)
        self.assertEqual(self.c.execute(select(func.count()).select_from(EquityGrant)).fetchone()[0], 2)

    def test_refresh_and_refusal(self):
        api = FakeCarta()
        use_app(self.c, "production", "cid", "sec")
        db.set_setting(self.c, "carta_access_token", "old")
        db.set_setting(self.c, "carta_refresh_token", "rt-0")
        db.set_setting(self.c, "carta_token_expires", str(int(time.time()) - 10))
        carta.sync(self.c, opener=api)
        self.assertEqual(api.token_posts[0], {"grant_type": "refresh_token", "refresh_token": "rt-0"})

        def refuse(req):
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b"{}"))
        with self.assertRaises(carta.CartaError):
            carta.sync(self.c, opener=refuse)
        self.assertIn("refused", db.get_setting(self.c, "carta_last_error"))

    def test_a_rotated_token_and_the_error_survive_a_failed_sync(self):
        use_app(self.c, "production", "cid", "sec")
        db.set_setting(self.c, "carta_access_token", "old")
        db.set_setting(self.c, "carta_refresh_token", "rt-0")
        db.set_setting(self.c, "carta_token_expires", str(int(time.time()) - 10))
        self.c.commit()

        def rotate_then_fail(req):
            if req.get_method() == "POST":
                return io.BytesIO(json.dumps({"access_token": "at-2", "refresh_token": "rt-2", "expires_in": 3600}).encode())
            raise urllib.error.HTTPError(req.full_url, 500, "oops", {}, io.BytesIO(b"{}"))
        with self.assertRaises(carta.CartaError):
            carta.sync(self.c, opener=rotate_then_fail)
        self.c.rollback()
        self.assertEqual(db.get_setting(self.c, "carta_refresh_token"), "rt-2")
        self.assertIn("500", db.get_setting(self.c, "carta_last_error"))

    def test_playground_apps_sign_in_at_the_playground(self):
        api = FakeCarta()
        use_app(self.c, "playground", "pg-cid", "pg-sec")
        url = carta.authorize_url(self.c, "https://runway.example.com/carta/callback")
        self.assertTrue(url.startswith("https://login.playground.carta.team/o/authorize/"))
        state = db.get_setting(self.c, "carta_oauth_state").split(" ")[0]
        seen = []
        carta.finish_authorize(self.c, "code-1", state, opener=lambda req: seen.append(req.full_url) or api(req))
        carta.sync(self.c, opener=lambda req: seen.append(req.full_url) or api(req))
        self.assertEqual(seen[0], "https://login.playground.carta.team/o/access_token/")
        self.assertTrue(all(u.startswith("https://api.playground.carta.team/") for u in seen[1:]))

    def test_choosing_another_environment_disconnects_and_keeps_the_keys(self):
        use_app(self.c, "production", "cid", "sec")
        db.set_setting(self.c, "carta_access_token", "at-1")
        self.assertEqual(equity_api.api_carta_settings(self.c, {}, {"env": "production"}), {"ok": True})   # the same one again
        self.assertTrue(carta.settings(self.c)["connected"])
        equity_api.api_carta_settings(self.c, {}, {"env": "playground"})
        now = carta.settings(self.c)
        self.assertEqual((now["env"], now["connected"], now["configured"]), ("playground", False, True))
        self.assertIsNone(db.get_setting(self.c, "carta_access_token"))
        with self.assertRaises(ApiError):
            equity_api.api_carta_settings(self.c, {}, {"env": "elsewhere"})

    def test_a_refused_sign_in_never_repeats_the_keys(self):
        use_app(self.c, "production", "canary-client", "canary-secret")
        carta.authorize_url(self.c, "https://runway.example.com/carta/callback")
        state = db.get_setting(self.c, "carta_oauth_state").split(" ")[0]

        def refuse(req):
            raise urllib.error.HTTPError(req.full_url, 400, "no", {}, io.BytesIO(b"no app canary-client:canary-secret"))
        with self.assertRaises(carta.CartaError) as cm:
            carta.finish_authorize(self.c, "code-1", state, opener=refuse)
        self.assertIn("refused the sign-in (400)", str(cm.exception))
        self.assertNotIn("canary", str(cm.exception))

    def test_schedule_names(self):
        self.assertEqual(carta._schedule("1/48 monthly, 1 year cliff"), (48, 12, 1))
        self.assertEqual(carta._schedule("4 years quarterly, 12 month cliff"), (48, 12, 3))
        self.assertEqual(carta._schedule(None), (None, None, 1))


FMV = "portfolios/p1/issuers/42/fairMarketValues"
CERTIFICATES = "portfolios/p1/issuers/42/certificates"
SYNCED = {"companies": 1, "grants": 2}


class CartaLimitTests(CartaBase):
    """Carta's rate limit (10 requests a second, 300 a minute), and an address the sign-in may not read."""

    def setUp(self):
        super().setUp()
        use_app(self.c, "production", "cid", "sec")
        db.set_setting(self.c, "carta_access_token", "at-1")
        self.c.commit()
        self.api = FakeCarta()
        self.refusals = {}   # path -> the (status, headers) to answer first, one for each request, before the data
        self.sent = []       # (when, path) of every request

    def carta(self, req):
        path = urllib.parse.urlsplit(req.full_url).path.split("/v1alpha1/", 1)[1]
        self.sent.append((self.time.now, path))
        if self.refusals.get(path):
            status, headers = self.refusals[path].pop(0)
            msg = Message()
            for k, v in headers.items():
                msg[k] = v
            raise urllib.error.HTTPError(req.full_url, status, "no", msg, io.BytesIO(b'{"message": "API rate limit exceeded"}'))
        return self.api(req)

    def sync(self, **kw):
        return carta.sync(self.c, opener=self.carta, today=TODAY, **kw)

    def last_error(self):
        return db.get_setting(self.c, "carta_last_error")

    def assert_limited(self, why="Carta is limiting how fast Runway reads", asked="a minute", **kw):
        with self.assertRaises(carta.CartaTemporary) as e:
            self.sync(**kw)
        self.c.rollback()
        self.assertEqual(str(e.exception), f"{why}. Wait {asked}, then press Sync.")
        self.assertEqual(self.last_error(), str(e.exception))

    def test_waits_as_long_as_carta_says(self):
        """The header, then the number of seconds the read waits before it asks again."""
        for headers, wait in (({"RateLimit-Reset": "3"}, 3), ({"RateLimit-Reset": "3", "Retry-After": "9"}, 3),
                              ({"Retry-After": "7"}, 7), ({"RateLimit-Reset": "soon", "Retry-After": "7"}, 7),
                              ({"RateLimit-Reset": "30"}, 30), ({"RateLimit-Reset": "0"}, 1),
                              ({"RateLimit-Reset": "1.5"}, 2), ({"Retry-After": "Wed, 01 Jan 2020 00:00:00 GMT"}, 1),
                              ({"Retry-After": "Wed, 01 Jan 99999 00:00:00 GMT"}, 2), ({"Retry-After": "later"}, 2)):
            for status in (429, 503):
                with self.subTest(headers=headers, status=status):
                    self.time.slept.clear()
                    self.refusals = {FMV: [(status, headers)]}
                    self.assertEqual(self.sync(), SYNCED)
                    self.assertEqual(self.time.waits, [wait])
                    self.assertIsNone(self.last_error())

    def test_never_asks_again_before_carta_said_to(self):
        """More than one wait may take stops the sync at once, and the error says how long Carta asked for."""
        for headers, wait in (({"RateLimit-Reset": "31"}, "a minute"), ({"RateLimit-Reset": "60"}, "a minute"),
                              ({"RateLimit-Reset": "61"}, "2 minutes"), ({"RateLimit-Reset": "600"}, "10 minutes"),
                              ({"Retry-After": "7000"}, "117 minutes"), ({"Retry-After": "7201"}, "3 hours"),
                              ({"Retry-After": formatdate(time.time() + 890, usegmt=True)}, "15 minutes")):
            for status, why in ((429, "Carta is limiting how fast Runway reads"), (503, "Carta's API isn't available right now")):
                with self.subTest(headers=headers, status=status):
                    self.time.slept.clear()
                    self.sent.clear()
                    self.refusals = {FMV: [(status, headers)]}
                    self.assert_limited(why, wait)
                    self.assertEqual(self.time.waits, [])
                    self.assertEqual([p for _, p in self.sent].count(FMV), 1)

    def test_retry_after_can_be_a_date(self):
        self.refusals = {FMV: [(429, {"Retry-After": formatdate(time.time() + 20, usegmt=True)})]}
        self.assertEqual(self.sync(), SYNCED)
        self.assertEqual(len(self.time.waits), 1)
        self.assertTrue(10 < self.time.waits[0] <= 20, self.time.waits)

    def test_waits_longer_each_time_when_carta_gives_no_time(self):
        self.refusals = {CERTIFICATES: [(429, {}), (429, {})]}
        self.assertEqual(self.sync(), SYNCED)
        self.assertEqual(self.time.waits, [2, 4])

    def test_gives_up_after_four_more_tries(self):
        self.refusals = {CERTIFICATES: [(429, {"RateLimit-Reset": "2"})] * 9}
        self.assert_limited()
        self.assertEqual(self.time.waits, [2, 2, 2, 2])
        self.assertEqual([p for _, p in self.sent].count(CERTIFICATES), 5)

    def test_an_unavailable_carta_is_not_called_a_rate_limit(self):
        self.refusals = {CERTIFICATES: [(503, {})] * 9}
        self.assert_limited("Carta's API isn't available right now")
        self.assertEqual(self.time.waits, [2, 4, 8, 16])

    def test_a_busy_token_address_is_not_a_refused_sign_in(self):
        """Neither when Runway renews the sign-in, where Sync tries again, nor when you connect, where it can't."""
        for status, why in ((429, "Carta is limiting how often Runway signs in"), (503, "Carta's API isn't available right now")):
            def busy(req, status=status):
                self.assertEqual(req.get_method(), "POST")
                raise urllib.error.HTTPError(req.full_url, status, "no", {"Retry-After": "120"}, io.BytesIO(b'{"message": "no"}'))
            with self.subTest(status=status):
                db.set_setting(self.c, "carta_refresh_token", "rt-0")
                db.set_setting(self.c, "carta_token_expires", str(int(time.time()) - 10))
                self.c.commit()
                with self.assertRaises(carta.CartaTemporary) as e:
                    carta.sync(self.c, opener=busy, today=TODAY)
                self.c.rollback()
                self.assertEqual(str(e.exception), f"{why}. Wait 2 minutes, then press Sync.")
                self.assertEqual(self.last_error(), str(e.exception))
                self.assertEqual(db.get_setting(self.c, "carta_refresh_token"), "rt-0")
                carta.authorize_url(self.c, "https://runway.example.com/carta/callback")
                state = db.get_setting(self.c, "carta_oauth_state").split(" ")[0]
                with self.assertRaises(carta.CartaTemporary) as e:
                    carta.finish_authorize(self.c, "code-1", state, opener=busy)
                self.assertEqual(str(e.exception), f"{why}. Wait 2 minutes, then connect again from Settings.")

    def test_one_sync_at_a_time(self):
        """A second one doesn't start (which isn't a failed sync), and the next may, also after one that failed."""
        self.refusals = {FMV: [(429, {"RateLimit-Reset": "3"})]}
        second, sleep = [], self.time.sleep

        def press_sync_again(secs):
            sleep(secs)
            if secs == 3:
                with db.session() as c, self.assertRaises(carta.CartaSyncing) as e:
                    carta.sync(c, opener=self.fail, today=TODAY)
                second.append((str(e.exception), self.last_error()))
        with mock.patch.object(carta, "_sleep", press_sync_again):
            self.assertEqual(self.sync(), SYNCED)
        self.assertEqual(second, [("A Carta sync is already running. Wait for it to finish.", None)])
        self.assertIsNone(self.last_error())
        self.refusals = {FMV: [(500, {})]}
        with self.assertRaises(carta.CartaTemporary):
            self.sync()
        self.c.rollback()
        self.assertEqual(self.sync(), SYNCED)

    def test_one_sync_waits_a_minute_in_all(self):
        """Shared by its requests, and less when the caller has less time; a wait that doesn't fit isn't started."""
        busy = lambda *resets: [(429, {"RateLimit-Reset": r} if r else {}) for r in resets]
        for refusals, wait, waited in (
                ({"portfolios": busy("25"), FMV: busy("25"), CERTIFICATES: busy("25")}, {}, [25, 25]),
                ({FMV: busy("30", "30", "30")}, {}, [30, 30]),
                ({FMV: busy(None, None, None, None)}, {"wait": 25}, [2, 4, 8]),
                ({"portfolios": busy("45")}, {"wait": 25}, [])):
            with self.subTest(wait=wait, waited=waited):
                self.time.slept.clear()
                self.refusals = refusals
                self.assert_limited(**wait)
                self.assertEqual(self.time.waits, waited)
        self.refusals = {FMV: busy("30", "30")}   # the whole minute, and Carta answers after it
        self.assertEqual(self.sync(), SYNCED)

    def test_requests_are_a_quarter_second_apart(self):
        """Also the first of a sync right after another one; a request that took longer than that adds no wait."""
        self.sync()
        self.sync()
        gaps = [b - a for (a, _), (b, _) in zip(self.sent, self.sent[1:], strict=False)]
        self.assertGreater(len(gaps), 10)
        self.assertEqual(set(gaps), {0.25})
        self.time.slept.clear()

        def slow(req):
            self.time.now += 1
            return self.api(req)
        self.time.now += 1
        carta.sync(self.c, opener=slow, today=TODAY)
        self.assertEqual(self.time.slept, [])

    def test_nothing_is_saved_while_it_waits(self):
        """A save under way would keep the rest of Runway from writing (SQLite takes one writer at a time)."""
        self.refusals = {CERTIFICATES: [(429, {"RateLimit-Reset": "3"})]}
        saved, sleep = [], self.time.sleep

        def look(secs):
            sleep(secs)
            saved.append(self.c.execute(select(func.count()).select_from(EquityCompany)).fetchone()[0])
        with mock.patch.object(carta, "_sleep", look):
            self.assertEqual(self.sync(), SYNCED)
        self.assertEqual(self.time.waits, [3])
        self.assertEqual(set(saved), {0})
        self.assertEqual(self.c.execute(select(func.count()).select_from(EquityCompany)).fetchone()[0], 1)

    def test_a_refused_price_keeps_the_one_it_has(self):
        self.sync()
        self.api.data[CERTIFICATES]["certificates"][0]["quantity"] = 750
        self.refusals = {FMV: [(403, {})]}
        self.assertEqual(self.sync(), {**SYNCED, "prices": False})
        acme = equity.overview(self.c, TODAY)["companies"][0]
        self.assertEqual((acme["share_price"], acme["price_as_of"]), (4.25, "2026-03-01"))
        self.assertEqual(next(g for g in acme["grants"] if g["kind"] == "shares")["quantity"], 750)
        self.assertEqual(db.get_setting(self.c, "carta_last_sync"), TODAY.isoformat())
        self.assertIn("connect it again", self.last_error())   # what the Carta card and Equity show
        self.assertEqual(self.sync(), SYNCED)
        self.assertIsNone(self.last_error())

    def test_any_other_refusal_still_stops_the_sync(self):
        for path, status in ((CERTIFICATES, 403), ("portfolios", 403), (FMV, 401)):
            with self.subTest(path=path, status=status):
                self.refusals = {path: [(status, {})]}
                with self.assertRaisesRegex(carta.CartaError, "^Carta refused access") as e:
                    self.sync()
                self.assertNotIsInstance(e.exception, carta.CartaTemporary)   # pressing Sync again won't help
                self.c.rollback()
                self.assertIn("refused access", self.last_error())
                self.assertEqual(self.c.execute(select(func.count()).select_from(EquityCompany)).fetchone()[0], 0)


class CartaSwitchTests(CartaBase):
    """Another environment chosen in Settings, and connected, while a sync is running: from another connection to the
    database, as another request of the web app's would."""
    APIS = {"production": "api.carta.com", "playground": "api.playground.carta.team", "mock": "mock-api.carta.com"}

    def start(self, env, expires=3600):
        use_app(self.c, env, f"{env}-cid", f"{env}-sec")
        for k, v in (("access_token", f"{env}-at"), ("refresh_token", f"{env}-rt"), ("token_expires", str(int(time.time()) + expires)),
                     ("last_sync", None), ("last_error", None)):
            db.set_setting(self.c, f"carta_{k}", v)
        self.c.commit()
        self.api, self.sent = FakeCarta(), []   # sent: (host, Authorization) of every request

    def switch(self, env):
        with db.session() as c:
            use_app(c, env, f"{env}-cid", f"{env}-sec")
            db.set_setting(c, "carta_access_token", f"{env}-at")
            db.set_setting(c, "carta_refresh_token", f"{env}-rt")
            db.set_setting(c, "carta_token_expires", str(int(time.time()) + 3600))

    def answer(self, req):
        self.sent.append((urllib.parse.urlsplit(req.full_url).netloc, req.get_header("Authorization")))
        return self.api(req)

    def assert_stopped(self, old, new, opener):
        """The sync says why it stopped; nothing it read is saved, and the new environment's sign-in is as it was."""
        with self.assertRaisesRegex(carta.CartaNotConnected, "environment was changed in Settings"):
            carta.sync(self.c, opener=opener, today=TODAY)
        self.c.rollback()
        for t in (EquityCompany, EquityGrant):
            self.assertEqual(self.c.execute(select(func.count()).select_from(t)).fetchone()[0], 0)
        kept = db.get_settings(self.c, [f"carta_{k}" for k in ("env", "access_token", "refresh_token", "last_sync", "last_error")])
        self.assertEqual(list(kept.values()), [new, f"{new}-at", f"{new}-rt", None, carta.SWITCHED])
        self.assertEqual({(h, a) for h, a in self.sent if h in self.APIS.values()} - {(self.APIS[old], f"Bearer {old}-at")}, set())

    def test_a_switch_during_a_wait(self):
        """Nothing goes to the other environment, whose sample grants mustn't be saved as real ones, or the other way."""
        for old, new in (("production", "playground"), ("playground", "production"), ("production", "mock")):
            with self.subTest(old=old, new=new):
                self.start(old)
                sleep = self.time.sleep

                def switch_in_settings(secs, sleep=sleep, new=new):
                    sleep(secs)
                    if secs == 3:
                        self.switch(new)

                def limited_once(req):
                    if req.full_url.split("?")[0].endswith(FMV) and not self.time.waits:
                        self.sent.append((urllib.parse.urlsplit(req.full_url).netloc, req.get_header("Authorization")))
                        raise urllib.error.HTTPError(req.full_url, 429, "no", {"RateLimit-Reset": "3"}, io.BytesIO(b"{}"))
                    return self.answer(req)
                self.time.slept.clear()
                with mock.patch.object(carta, "_sleep", switch_in_settings):
                    self.assert_stopped(old, new, limited_once)
                self.assertEqual(self.time.waits, [3])
                self.assertEqual(len(self.sent), 3)   # the portfolios, their companies and the refused price: no retry

    def test_a_switch_during_the_last_request(self):
        """Once everything is read, before it's saved."""
        def switch_at_the_end(req):
            if req.full_url.split("?")[0].endswith(CERTIFICATES):
                self.switch("playground")
            return self.answer(req)
        self.start("production")
        self.assert_stopped("production", "playground", switch_at_the_end)

    def test_a_switch_while_the_sign_in_is_renewed(self):
        """The renewed token isn't kept: it would be the old environment's, sent to the new one's addresses."""
        def switch_and_renew(req):
            if req.get_method() == "POST":
                self.switch("playground")
            return self.answer(req)
        self.start("production", expires=-10)
        self.assert_stopped("production", "playground", switch_and_renew)
        self.assertEqual([h for h, _ in self.sent], ["login.app.carta.com"])


class CartaPlaygroundTests(CartaBase):
    """Carta's Playground: its sample companies are read, which tries the sign-in, and never saved into Equity."""

    def read(self, env, api=None):
        """A sync in an environment that's just been connected: its result, and the addresses it read."""
        api = api or FakeCarta()
        use_app(self.c, env, "cid", "sec")
        db.set_setting(self.c, "carta_access_token", "at-1")
        self.c.commit()
        out = carta.sync(self.c, opener=api, today=TODAY)
        return out, [path for path, _ in api.calls]

    def saved(self):
        """Every column of every company, then of every grant."""
        return [[tuple(r) for r in self.c.execute(select(*t.__table__.columns).order_by(t.id))] for t in (EquityCompany, EquityGrant)]

    def test_playground_reads_everything_and_saves_nothing(self):
        """Not into an empty Equity, and not over what's there, even a company and a grant with the sample data's ids."""
        out, read = self.read("playground")
        self.assertEqual(out, {**SYNCED, "saved": False})
        self.assertEqual(self.saved(), [[], []])
        self.assertIsNone(db.get_setting(self.c, "carta_last_sync"))
        self.assertIsNone(db.get_setting(self.c, "carta_last_error"))

        cid = equity.save_company(self.c, {"name": "Beta Kites", "share_price": 2})
        equity.save_grant(self.c, cid, {"kind": "rsu", "quantity": 10})
        self.assertEqual(self.read("production"), (SYNCED, read))
        before = self.saved()
        self.assertEqual([len(rows) for rows in before], [2, 3])
        db.set_setting(self.c, "carta_last_sync", "2026-08-01")
        other = FakeCarta()
        other.data["portfolios/p1/issuers"]["issuers"][0]["legalName"] = "Sample Company 1"
        other.data[FMV]["fairMarketValues"][1]["value"] = {"amount": "99"}
        other.data[CERTIFICATES]["certificates"][0]["quantity"] = 7
        self.assertEqual(self.read("playground", other), ({**SYNCED, "saved": False}, read))
        self.assertEqual(self.saved(), before)
        self.assertEqual(db.get_setting(self.c, "carta_last_sync"), "2026-08-01")

    def test_the_other_environments_save(self):
        for env in ("mock", "production"):
            with self.subTest(env=env):
                for co in self.saved()[0]:
                    equity.remove_company(self.c, co[0])
                db.set_setting(self.c, "carta_last_sync", None)
                self.assertEqual(self.read(env)[0], SYNCED)
                self.assertEqual([len(rows) for rows in self.saved()], [1, 2])
                self.assertEqual(db.get_setting(self.c, "carta_last_sync"), TODAY.isoformat())

    def test_playground_still_says_what_carta_refused(self):
        """What the sign-in may read is what a Playground connection is for trying."""
        def refuse(path, status):
            api = FakeCarta()

            def answer(req):
                if urllib.parse.urlsplit(req.full_url).path.endswith(path):
                    raise urllib.error.HTTPError(req.full_url, status, "no", {}, io.BytesIO(b"{}"))
                return api(req)
            return answer
        self.read("playground")
        out = carta.sync(self.c, opener=refuse("/fairMarketValues", 403), today=TODAY)
        self.assertEqual(out, {**SYNCED, "prices": False, "saved": False})
        self.assertEqual(db.get_setting(self.c, "carta_last_error"), carta.NO_PRICES)
        self.read("playground")
        self.assertIsNone(db.get_setting(self.c, "carta_last_error"))
        with self.assertRaisesRegex(carta.CartaError, "^Carta refused access"):
            carta.sync(self.c, opener=refuse("/certificates", 403), today=TODAY)
        self.c.rollback()
        self.assertIn("refused access", db.get_setting(self.c, "carta_last_error"))
        self.assertEqual(self.saved(), [[], []])


if __name__ == "__main__":
    unittest.main()
