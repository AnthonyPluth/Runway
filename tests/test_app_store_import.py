"""Runway for iPhone importing store orders (and Carta) the way the browser extension does: its OAuth access token on
/api/ext/* (runway/server/handler.py's _extension and _ext_caller), checked only as the app's (mcp_oauth.app_grant),
never as the extension's key; what each kind of token gets and doesn't; and what an import by the app records (who
hears about it, and Settings' "with Runway for iPhone"). Against a real Runway with sign-in, on a database of its own
for the class (ServerCase's own_database); each test removes what it made."""
from datetime import datetime
import hashlib
import json
import os
import time
import unittest
from unittest import mock

from sqlalchemy import delete, select, update

from runway.domain import notify, retail
from runway.server import handler, mcp_oauth
from runway.storage import db
from runway.storage import settings_keys as sk
from runway.storage.models import NotifyLog, OAuthGrant, OAuthToken
from tests import test_app_sign_in as signin
from tests.test_carta_web import HOLDINGS

REFUSED = {"error": "Sign in to Runway again.", "login": "/auth/login"}
ROUTES = [("/api/ext/ping", {}), ("/api/ext/status", {}), ("/api/ext/start", {"retailer": "target"}),
          ("/api/ext/finish", {"retailer": "amazon"}), ("/api/ext/signin", {"retailer": "amazon"})]
SETTINGS = [*(k for r in retail.RETAILERS for k in (sk.retail_last(r), sk.retail_last_via(r))), sk.CARTA_WEB_LAST,
            sk.CARTA_WEB_LAST_VIA, sk.CARTA_WEB_LAST_ERROR, sk.CARTA_WEB_CAPTURE]


class StoreImportServer(signin.AppServer):
    """The signed-in person (user-1, me@example.com) with the extension's key and Runway for iPhone both set up."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.tidy)
        self.app = self.app_tokens()["access_token"]
        with db.session() as conn:
            self.key = retail.new_token(conn, {"sub": "user-1", "email": "me@example.com"})
        # Categorizing after a finish runs on a thread of its own, after the answer: not this test's business.
        later = mock.patch.object(retail, "categorize_and_apply")
        later.start()
        self.addCleanup(later.stop)

    def tidy(self):
        with db.session() as conn:
            retail.remove_token(conn)
            for k in SETTINGS:
                db.set_setting(conn, k, None)
            conn.execute(delete(NotifyLog).where(NotifyLog.key.like("extsignin:%")))

    def ext(self, path, body=None, token=None, headers=None):
        """An /api/ext/ call as the extension or the app makes it: a JSON body and a bearer token, no cookie or X-Runway."""
        return self.http("POST", path, json.dumps({} if body is None else body).encode(),
                         {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {}),
                          **(headers or {})})

    def setting(self, key):
        with db.session() as conn:
            return db.get_setting(conn, key)

    def refused_everywhere(self, token, why=""):
        """The app's 401 on every route, and nothing done: no import noted, no notification remembered."""
        for path, body in ROUTES:
            r = self.ext(path, body, token)
            self.assertEqual((r.status, r.json), (401, REFUSED), f"{why} {path}")
        self.assertIsNone(self.setting(sk.retail_last("amazon")), why)
        with db.session() as conn:
            self.assertIsNone(conn.execute(select(NotifyLog.key).where(NotifyLog.key.like("extsignin:%"))).fetchone(), why)


class BothTokensTests(StoreImportServer):

    def test_the_key_and_the_app_both_open_the_import(self):
        for who, token in (("key", self.key), ("app", self.app)):
            self.assertEqual(self.ext("/api/ext/ping", {}, token).json, {"ok": True}, who)
            r = self.ext("/api/ext/status", {}, token)
            self.assertEqual((r.status, r.json["unmatched"]), (200, {"amazon": 0, "target": 0, "costco": 0}), who)
            self.assertEqual("last" in r.json, who == "app", who)   # the key's reply is the counts alone, as before
            r = self.ext("/api/ext/start", {"retailer": "target"}, token)
            self.assertEqual(r.status, 200, who)
            self.assertIn("store", r.json["detail_urls"])
            self.assertEqual(self.ext("/api/ext/start", {"retailer": "walmart"}, token).status, 400, who)   # same errors
            r = self.ext("/api/ext/target/history", {"purchase_type": "STORE", "data": {"orders": []}}, token)
            self.assertEqual((r.status, r.json["more"]), (200, False), who)
            self.assertEqual(self.ext("/api/ext/finish", {"retailer": "amazon"}, token).status, 200, who)
            self.assertEqual(self.ext("/api/ext/signin", {"retailer": "amazon"}, token).status, 200, who)
            self.assertEqual(self.ext("/api/ext/signin", {"retailer": "walmart"}, token).status, 400, who)
            # The same not-found, for a path or a method that isn't one, before the token is looked at.
            self.assertEqual(self.ext("/api/ext/nothing", {}, token).status, 404, who)
            r = self.http("GET", "/api/ext/ping", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(r.status, 404, who)
            self.assertEqual(r.headers["Cross-Origin-Resource-Policy"], "cross-origin")

    def test_a_body_over_the_limit_is_refused_for_both(self):
        with mock.patch.object(handler, "MAX_EXT_BODY", 64):
            for who, token in (("key", self.key), ("app", self.app)):
                r = self.ext("/api/ext/amazon/order", {"order_number": "1", "html": "x" * 100}, token)
                self.assertEqual((r.status, r.json), (413, {"error": "That request is too large."}), who)
                self.assertEqual(self.ext("/api/ext/ping", {"x": "y"}, token).status, 200, who)
        for who, token in (("key", self.key), ("app", self.app)):
            r = self.http("POST", "/api/ext/ping", b"[1]", {"Authorization": f"Bearer {token}"})
            self.assertEqual((r.status, r.json), (400, {"error": "Bad JSON"}), who)

    def test_an_app_call_notes_the_grants_use_and_not_the_keys(self):
        with db.session() as conn:
            conn.execute(update(OAuthGrant).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT).values(last_used=None))
        self.assertEqual(self.ext("/api/ext/ping", {}, self.app).status, 200)
        self.assertIsNotNone(self.app_grant(OAuthGrant.last_used))               # Settings' connected apps list shows it
        self.assertIsNone(self.setting(sk.RETAIL_TOKEN_USED))
        self.assertEqual(self.ext("/api/ext/ping", {}, self.key).status, 200)
        self.assertIsNotNone(self.setting(sk.RETAIL_TOKEN_USED))

    def test_the_key_is_refused_as_it_always_was(self):
        for token, why in ((None, "unknown"), ("nope", "unknown"), ("rwx_" + "x" * 43, "unknown")):
            r = self.ext("/api/ext/ping", {}, token)
            self.assertEqual((r.status, r.json), (401, {"error": retail.REFUSALS[why]}), token)
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "someone-else@example.com"}):
            r = self.ext("/api/ext/ping", {}, self.key)
            self.assertEqual((r.status, r.json), (401, {"error": retail.REFUSALS["owner_gone"]}))


class AppTokenRefusedTests(StoreImportServer):
    """Every way an rwa_ token isn't a live one of the app's: the app's 401, and never a try as the extension's key."""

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
            r = self.ext("/api/ext/ping", {}, self.app)
            self.assertEqual((r.status, r.json), (401, REFUSED))
        with mock.patch.object(mcp_oauth, "issuer", return_value=None):
            r = self.ext("/api/ext/ping", {}, self.app)
            self.assertEqual((r.status, r.json), (401, REFUSED))
        self.assertEqual(self.ext("/api/ext/ping", {}, self.app).status, 200)  # (and fine once they're back)

    def test_a_made_up_token_is_refused_however_its_sent(self):
        for header in ("Bearer rwa_nonsense", "bearer rwa_nonsense", "Bearer rwa_", "BEARER " + self.app.replace("rwa_", "rwa_x")):
            r = self.http("POST", "/api/ext/ping", b"{}", {"Authorization": header})
            self.assertEqual((r.status, r.json), (401, REFUSED), header)
        self.refused_everywhere("rwa_nonsense", "made up")

    def test_an_rwa_token_never_falls_through_to_the_key(self):
        looks_like_a_key = "rwa_" + "k" * 43
        with db.session() as conn:   # the extension's key, were it checked as one, would be this
            db.set_setting(conn, sk.RETAIL_TOKEN_HASH, hashlib.sha256(looks_like_a_key.encode()).hexdigest())
        r = self.ext("/api/ext/ping", {}, looks_like_a_key)
        self.assertEqual((r.status, r.json), (401, REFUSED))
        self.assertIsNone(self.setting(sk.RETAIL_TOKEN_USED))

    def test_taken_off_the_sign_in_list_ends_the_app_here_too(self):
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "someone-else@example.com"}):
            r = self.ext("/api/ext/ping", {}, self.app)
            self.assertEqual((r.status, r.json), (401, REFUSED))
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "user_removed")   # saved, though the answer was a 401
        self.assertIsNone(self.mine(select(OAuthToken.token_hash).where(OAuthToken.grant_id == self.app_grant())))
        self.refused_everywhere(self.app, "back on the list")                     # still ended

    def test_the_app_token_opens_nothing_else(self):
        bearer = {"Authorization": f"Bearer {self.app}", **signin.APP_HEADERS}
        r = self.http("GET", "/api/retail", headers=bearer)
        self.assertEqual(r.status, 401)
        self.assertEqual(r.json["login"], "/auth/login")
        self.assertEqual(self.http("POST", "/api/retail/token", b"{}", {"Content-Type": "application/json", **bearer}).status, 401)
        self.assertEqual(self.http("GET", "/api/retail/extension.zip", headers=bearer).status, 401)
        self.assertEqual(self.rpc(self.app, "ping").status, 401)
        self.assertEqual(self.ext("/api/ext/ping", {}, self.app).status, 200)  # (it's live)


class AttributionTests(StoreImportServer):

    def finish(self, token, retailer="amazon", **body):
        with mock.patch.object(notify, "ext_resumed", wraps=notify.ext_resumed) as resumed:
            r = self.ext("/api/ext/finish", {"retailer": retailer, **body}, token)
        self.assertEqual(r.status, 200, r.body)
        return resumed.call_args.args[1:]

    def test_an_app_import_is_noted_as_the_apps_and_a_key_import_clears_it(self):
        with db.session() as conn:
            retail.remove_token(conn)                                            # the approver's, with no key at all
        self.assertEqual(self.finish(self.app), ("amazon", "user-1"))
        self.assertEqual(self.setting(sk.retail_last_via("amazon")), "app")
        last = self.setting(sk.retail_last("amazon"))
        self.assertIsNotNone(last)
        st = self.http("GET", "/api/retail", cookies=self.session).json["stores"]
        self.assertEqual((st["amazon"]["last"], st["amazon"]["via"], st["target"]["via"]), (last, "app", None))
        r = self.ext("/api/ext/status", {}, self.app)
        zoned = datetime.fromisoformat(last).astimezone().isoformat(timespec="seconds")   # the machine's offset added
        self.assertEqual(r.json["last"], {"amazon": zoned, "target": None, "costco": None, "carta": None})
        self.assertIsNotNone(datetime.fromisoformat(r.json["last"]["amazon"]).tzinfo)
        # An import that couldn't read everything leaves the last one, and what did it, as they were.
        with db.session() as conn:
            self.key = retail.new_token(conn, {"sub": "user-1", "email": "me@example.com"})
        self.finish(self.key, complete=False)
        self.assertEqual(self.setting(sk.retail_last_via("amazon")), "app")
        self.assertEqual(self.finish(self.key), ("amazon", "user-1"))           # the key's maker, as before
        self.assertIsNone(self.setting(sk.retail_last_via("amazon")))
        self.assertIsNone(self.http("GET", "/api/retail", cookies=self.session).json["stores"]["amazon"]["via"])
        self.assertEqual(self.finish(self.app, complete=False), ("amazon", "user-1"))
        self.assertIsNone(self.setting(sk.retail_last_via("amazon")))

    def test_carta_read_by_the_app_is_noted_as_the_apps(self):
        for who, token, via in (("app", self.app, "app"), ("key", self.key, None)):
            self.assertEqual(self.ext("/api/ext/carta/start", {}, token).status, 200, who)
            r = self.ext("/api/ext/carta/data", {"url": "https://app.carta.com/api/portfolio/7/", "data": HOLDINGS}, token)
            self.assertEqual(r.status, 200, r.body)
            with mock.patch.object(notify, "ext_resumed", wraps=notify.ext_resumed) as resumed:
                r = self.ext("/api/ext/carta/finish", {}, token)
            self.assertEqual((r.status, r.json["grants"] > 0), (200, True), who)
            self.assertEqual(resumed.call_args.args[1:], ("carta", "user-1"), who)
            self.assertEqual(self.setting(sk.CARTA_WEB_LAST_VIA), via, who)
            carta = self.http("GET", "/api/equity", cookies=self.session).json["carta"]
            self.assertEqual((carta["web_last"], carta["web_via"]), (self.setting(sk.CARTA_WEB_LAST), via), who)
            self.assertEqual(self.ext("/api/ext/status", {}, self.app).json["last"]["carta"], carta["web_last"], who)

    def test_the_app_is_never_sent_a_sign_in_notification(self):
        with mock.patch.object(notify, "send_all", return_value={"sent": 1, "failed": []}) as sent:
            for store in ("amazon", "carta"):
                r = self.ext("/api/ext/signin", {"retailer": store}, self.app)
                self.assertEqual((r.status, r.json), (200, {"notified": False, "why": "app"}), store)
            self.assertEqual(sent.call_count, 0)
            with db.session() as conn:
                self.assertIsNone(conn.execute(select(NotifyLog.key).where(NotifyLog.key.like("extsignin:%"))).fetchone())
            # The key's call, unchanged: told to the key's maker, once.
            self.assertEqual(self.ext("/api/ext/signin", {"retailer": "amazon"}, self.key).json, {"notified": True, "why": None})
            self.assertEqual(sent.call_args.kwargs["to"], "user-1")
            self.assertEqual(self.ext("/api/ext/signin", {"retailer": "amazon"}, self.key).json, {"notified": False, "why": "already"})
        r = self.ext("/api/ext/signin", {"retailer": "target"}, self.key)       # no device has notifications on
        self.assertEqual(r.json, {"notified": False, "why": "no_devices"})


if __name__ == "__main__":
    unittest.main()
