"""Runway for iPhone importing store orders (and Carta): its OAuth access token on /api/ext/* (runway/server/handler.py's
_extension and _ext_caller), the only thing taken there, checked as the app's (mcp_oauth.app_grant); every other caller
(no header, the browser extension's old key, an assistant's token, anything made up) is refused; and what an import by
the app records (Settings' "with Runway for iPhone"). Against a real Runway with sign-in, on a database of its own for
the class (ServerCase's own_database); each test removes what it made."""
from datetime import datetime
import hashlib
import json
import os
import threading
import time
import unittest
from unittest import mock

from sqlalchemy import select, update

from runway.domain import retail
from runway.server import handler, mcp_oauth
from runway.server.api.retail import EXT_ROUTES
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.storage.models import OAuthGrant, OAuthToken, RetailOrder
from tests import test_app_sign_in as signin
from tests.retail_support import ORDER, fixture
from tests.test_carta_web import HOLDINGS

REFUSED = {"error": "Sign in to Runway again.", "login": "/auth/login"}   # an rwa_ token that isn't a live one of the app's
NOT_THE_APP = {"error": "Store imports need Runway for iPhone, signed in to Runway."}   # anything else
# Every route the app calls (ios/Runway/StoreEngine and the importers it runs), each with a body it answers 200 to.
ROUTES = [("/api/ext/status", {}), ("/api/ext/start", {"retailer": "target"}),
          ("/api/ext/amazon/transactions", {"html": fixture("transactions-page.html")}),
          ("/api/ext/amazon/order", {"order_number": ORDER, "html": "<html></html>", "final": False}),
          ("/api/ext/target/history", {"purchase_type": "STORE", "data": {"orders": []}}),
          ("/api/ext/target/order", {"order_number": "9", "data": None, "final": False}),
          ("/api/ext/costco/history", {"data": {}}), ("/api/ext/finish", {"retailer": "amazon", "complete": False}),
          ("/api/ext/carta/start", {}), ("/api/ext/carta/data", {"url": "https://app.carta.com/api/portfolio/7/", "data": HOLDINGS}),
          ("/api/ext/carta/finish", {})]
GONE = ["/api/ext/ping", "/api/ext/signin"]   # the browser extension's own: its options page and its sign-in notification
SETTINGS = [*(k for r in retail.RETAILERS for k in (sk.retail_last(r), sk.retail_last_via(r))), sk.CARTA_WEB_LAST,
            sk.CARTA_WEB_LAST_VIA, sk.CARTA_WEB_LAST_ERROR, sk.CARTA_WEB_CAPTURE, "retail_token_hash", "retail_token_used"]
OLD_KEY = "rwx_" + "k" * 43   # the browser extension's key, as it looked (made up)


class StoreImportServer(signin.AppServer):
    """The signed-in person (user-1, me@example.com) with Runway for iPhone set up."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.tidy)
        self.app = self.app_tokens()["access_token"]
        # Categorizing after a finish runs on a thread of its own, after the answer: not this test's business.
        later = mock.patch.object(retail, "categorize_and_apply")
        self.later = later.start()
        self.addCleanup(later.stop)

    def tidy(self):
        with db.session() as conn:
            for k in SETTINGS:
                db.set_setting(conn, k, None)

    def ext(self, path, body=None, token=None, headers=None):
        """An /api/ext/ call as the app makes it: a JSON body and a bearer token, no cookie or X-Runway."""
        return self.http("POST", path, json.dumps({} if body is None else body).encode(),
                         {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {}),
                          **(headers or {})})

    def setting(self, key):
        with db.session() as conn:
            return db.get_setting(conn, key)

    def refused_everywhere(self, token, why="", answer=REFUSED, headers=None):
        """The same 401 on every route, and nothing done: no import noted."""
        for path, body in ROUTES:
            r = self.ext(path, body, token, headers)
            self.assertEqual((r.status, r.json), (401, answer), f"{why} {path}")
            self.assertEqual(r.headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertIsNone(self.setting(sk.retail_last("amazon")), why)
        self.assertIsNone(self.setting(sk.CARTA_WEB_LAST), why)


class AppTokenTests(StoreImportServer):

    def test_the_routes_are_the_ones_the_app_calls(self):
        self.assertEqual(sorted(EXT_ROUTES), sorted(path for path, _ in ROUTES))

    def test_the_app_opens_every_import_route(self):
        for path, body in ROUTES:
            r = self.ext(path, body, self.app)
            self.assertEqual(r.status, 200, f"{path}: {r.body}")
            # Read by the app with URLSession, not by a page in a browser: nothing else may read it.
            self.assertEqual(r.headers["Cross-Origin-Resource-Policy"], "same-origin", path)
        r = self.ext("/api/ext/start", {"retailer": "target"}, self.app)
        self.assertIn("store", r.json["detail_urls"])
        self.assertEqual(set(r.json["order_pages"]), {"store", "online"})   # where to find an order's items otherwise
        self.assertEqual(self.ext("/api/ext/start", {"retailer": "walmart"}, self.app).status, 400)
        r = self.ext("/api/ext/target/history", {"purchase_type": "STORE", "data": {"orders": []}}, self.app)
        self.assertEqual(r.json["more"], False)

    def test_a_path_or_method_that_isnt_one_is_not_found_before_the_token_is_looked_at(self):
        for token in (self.app, None, OLD_KEY):
            for path in ("/api/ext/nothing", *GONE):
                self.assertEqual(self.ext(path, {"retailer": "amazon"}, token).status, 404, f"{token} {path}")
            r = self.http("GET", "/api/ext/status", headers={"Authorization": f"Bearer {token}"} if token else {})
            self.assertEqual(r.status, 404, token)

    def test_a_body_over_the_limit_or_not_an_object_is_refused(self):
        with mock.patch.object(handler, "MAX_EXT_BODY", 64):
            r = self.ext("/api/ext/amazon/order", {"order_number": "1", "html": "x" * 100}, self.app)
            self.assertEqual((r.status, r.json), (413, {"error": "That request is too large."}))
            self.assertEqual(self.ext("/api/ext/status", {"x": "y"}, self.app).status, 200)
        r = self.http("POST", "/api/ext/status", b"[1]", {"Authorization": f"Bearer {self.app}"})
        self.assertEqual((r.status, r.json), (400, {"error": "Bad JSON"}))

    def test_an_app_call_notes_the_grants_use(self):
        with db.session() as conn:
            conn.execute(update(OAuthGrant).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT).values(last_used=None))
        self.assertEqual(self.ext("/api/ext/status", {}, self.app).status, 200)
        self.assertIsNotNone(self.app_grant(OAuthGrant.last_used))               # Settings' connected apps list shows it

    def test_store_pages_that_stop_an_import(self):
        robot = '<html><title>Robot Check</title><form action="/errors/validateCaptcha"></form></html>'
        r = self.ext("/api/ext/amazon/order", {"order_number": ORDER, "html": robot}, self.app)
        self.assertEqual((r.status, r.json["code"]), (400, "robot"))    # the app stops, and the order keeps its tries
        r = self.ext("/api/ext/amazon/order", {"order_number": ORDER, "html": "<html></html>", "final": False}, self.app)
        self.assertEqual((r.status, r.json), (200, {"read": False}))
        with db.session() as conn:
            self.assertEqual(conn.execute(select(RetailOrder.attempts)
                                          .where(RetailOrder.id == retail.order_key("amazon", ORDER))).fetchone()[0] or 0, 0)
        # Stopped early: the last import's date stays put. Categorizing carries on after the answer.
        self.later.reset_mock()
        self.assertEqual(self.ext("/api/ext/finish", {"retailer": "amazon", "complete": False}, self.app).status, 200)
        for _ in range(50):
            if self.later.called:
                break
            threading.Event().wait(0.05)
        self.assertEqual(self.later.call_args[0][1], "amazon")
        self.assertIsNone(self.setting(sk.retail_last("amazon")))


class RefusedTests(StoreImportServer):
    """Anything but a live token of the app's: a 401 on every route, and nothing done."""

    def test_no_token_garbage_or_the_old_extension_key_is_refused(self):
        for header in (None, "Bearer nope", f"Bearer {OLD_KEY}", f"Basic {OLD_KEY}", OLD_KEY, "Bearer ", f"Bearer {self.app} x"):
            self.refused_everywhere(None, str(header), NOT_THE_APP, {"Authorization": header} if header else None)

    def test_the_old_extension_key_is_refused_even_with_its_hash_still_stored(self):
        # As if a backup made after the key was removed somehow brought it back: nothing reads it any more.
        with db.session() as conn:
            db.set_setting(conn, "retail_token_hash", hashlib.sha256(OLD_KEY.encode()).hexdigest())
        self.refused_everywhere(OLD_KEY, "old key", NOT_THE_APP)
        self.assertIsNone(self.setting("retail_token_used"))
        looks_like_a_key = "rwa_" + "k" * 43   # nor does an rwa_ token that matches that hash
        with db.session() as conn:
            db.set_setting(conn, "retail_token_hash", hashlib.sha256(looks_like_a_key.encode()).hexdigest())
        self.refused_everywhere(looks_like_a_key, "rwa_ key")

    def test_an_assistants_token_is_refused(self):
        assistant = self.tokens(self.client(), scope="read write")["access_token"]
        self.assertTrue(assistant.startswith("rwa_"))
        self.assertEqual(self.rpc(assistant, "ping").status, 200)                # it works where it's for
        self.refused_everywhere(assistant, "assistant")

    def test_an_expired_token_is_refused(self):
        with db.session() as conn:
            conn.execute(update(OAuthToken).where(OAuthToken.kind == "access").values(expires=time.time() - 1))
        self.refused_everywhere(self.app, "expired")

    def test_a_revoked_grant_is_refused(self):
        with db.session() as conn:
            mcp_oauth.revoke_grant(conn, self.app_grant(), "test")
        self.refused_everywhere(self.app, "revoked")

    def test_a_grant_for_another_resource_is_refused(self):
        with db.session() as conn:
            conn.execute(update(OAuthGrant).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT).values(resource=self.resource))
        self.refused_everywhere(self.app, "resource")

    def test_without_sign_in_or_an_issuer_its_refused(self):
        with mock.patch.dict(os.environ, {"OIDC_ISSUER": ""}):
            r = self.ext("/api/ext/status", {}, self.app)
            self.assertEqual((r.status, r.json), (401, REFUSED))
        with mock.patch.object(mcp_oauth, "issuer", return_value=None):
            r = self.ext("/api/ext/status", {}, self.app)
            self.assertEqual((r.status, r.json), (401, REFUSED))
        self.assertEqual(self.ext("/api/ext/status", {}, self.app).status, 200)  # (and fine once they're back)

    def test_a_made_up_token_is_refused_however_its_sent(self):
        for header in ("Bearer rwa_nonsense", "bearer rwa_nonsense", "Bearer rwa_", "BEARER " + self.app.replace("rwa_", "rwa_x")):
            r = self.http("POST", "/api/ext/status", b"{}", {"Authorization": header})
            self.assertEqual((r.status, r.json), (401, REFUSED), header)
        self.refused_everywhere("rwa_nonsense", "made up")

    def test_taken_off_the_sign_in_list_ends_the_app_here_too(self):
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "someone-else@example.com"}):
            r = self.ext("/api/ext/status", {}, self.app)
            self.assertEqual((r.status, r.json), (401, REFUSED))
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "user_removed")   # saved, though the answer was a 401
        self.assertIsNone(self.mine(select(OAuthToken.token_hash).where(OAuthToken.grant_id == self.app_grant())))
        self.refused_everywhere(self.app, "back on the list")                     # still ended

    def test_the_app_token_opens_nothing_else(self):
        bearer = {"Authorization": f"Bearer {self.app}", **signin.APP_HEADERS}
        r = self.http("GET", "/api/retail", headers=bearer)
        self.assertEqual(r.status, 401)
        self.assertEqual(r.json["login"], "/auth/login")
        self.assertEqual(self.http("POST", "/api/retail/settings", b"{}", {"Content-Type": "application/json", **bearer}).status, 401)
        self.assertEqual(self.rpc(self.app, "ping").status, 401)
        self.assertEqual(self.ext("/api/ext/status", {}, self.app).status, 200)  # (it's live)

    def test_the_extensions_key_and_download_are_gone_from_settings(self):
        app = {"X-Runway": "1", "Content-Type": "application/json"}
        for method, path in (("POST", "/api/retail/token"), ("POST", "/api/retail/token/remove"),
                             ("GET", "/api/retail/extension.zip")):
            r = self.http(method, path, b"{}" if method == "POST" else None, app, cookies=self.session)
            self.assertEqual(r.status, 404, path)
        self.assertEqual(self.setting("retail_token_hash"), None)
        st = self.http("GET", "/api/retail", cookies=self.session).json
        self.assertFalse({"token", "token_created", "token_used", "token_problem"} & set(st))


class AttributionTests(StoreImportServer):

    def finish(self, retailer="amazon", **body):
        r = self.ext("/api/ext/finish", {"retailer": retailer, **body}, self.app)
        self.assertEqual(r.status, 200, r.body)

    def test_an_app_import_is_noted_as_the_apps_and_one_from_before_it_reads_as_it_was(self):
        with db.session() as conn:   # imported by the browser extension, before the app: nothing says what did it
            db.set_setting(conn, sk.retail_last("target"), "2026-11-20T09:00:00")
        self.finish()
        self.assertEqual(self.setting(sk.retail_last_via("amazon")), "app")
        last = self.setting(sk.retail_last("amazon"))
        self.assertIsNotNone(last)
        st = self.http("GET", "/api/retail", cookies=self.session).json["stores"]
        self.assertEqual((st["amazon"]["last"], st["amazon"]["via"]), (last, "app"))
        self.assertEqual((st["target"]["last"], st["target"]["via"]), ("2026-11-20T09:00:00", None))
        r = self.ext("/api/ext/status", {}, self.app)
        zoned = lambda when: datetime.fromisoformat(when).astimezone().isoformat(timespec="seconds")   # the machine's offset added
        self.assertEqual(r.json, {"unmatched": {"amazon": 0, "target": 0, "costco": 0},
                                  "last": {"amazon": zoned(last), "target": zoned("2026-11-20T09:00:00"), "costco": None,
                                           "carta": None}})
        self.assertIsNotNone(datetime.fromisoformat(r.json["last"]["amazon"]).tzinfo)
        # An import that couldn't read everything leaves the last one, and what did it, as they were.
        with db.session() as conn:
            db.set_setting(conn, sk.retail_last_via("amazon"), None)
        self.finish(complete=False)
        self.assertEqual(self.setting(sk.retail_last("amazon")), last)
        self.assertIsNone(self.setting(sk.retail_last_via("amazon")))

    def test_carta_read_by_the_app_is_noted_as_the_apps(self):
        self.assertEqual(self.ext("/api/ext/carta/start", {}, self.app).status, 200)
        r = self.ext("/api/ext/carta/data", {"url": "https://app.carta.com/api/portfolio/7/", "data": HOLDINGS}, self.app)
        self.assertEqual(r.status, 200, r.body)
        r = self.ext("/api/ext/carta/finish", {}, self.app)
        self.assertEqual((r.status, r.json["grants"] > 0), (200, True))
        self.assertEqual(self.setting(sk.CARTA_WEB_LAST_VIA), "app")
        carta = self.http("GET", "/api/equity", cookies=self.session).json["carta"]
        self.assertEqual((carta["web_last"], carta["web_via"]), (self.setting(sk.CARTA_WEB_LAST), "app"))
        self.assertEqual(self.ext("/api/ext/status", {}, self.app).json["last"]["carta"], carta["web_last"])


if __name__ == "__main__":
    unittest.main()
