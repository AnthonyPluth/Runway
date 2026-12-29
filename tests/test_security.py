"""Hardening for running Runway on the internet: headers, errors, limits, redirects, secrets at rest, sync status."""
import gzip
import json
import os
import re
import tempfile
import threading
import unittest
from unittest import mock

from sqlalchemy import insert, select

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from runway.storage import backup, db, secretbox
from runway.domain import categories, storelookup
from runway import oidc, server
from runway.providers import simplefin
from runway.storage.models import PlaidItem, Setting, SyncLog
from tests.shared import ServerCase, add_database, database_path, fetch, own_database, use_keys
from tests.test_web_app import built_app, serving


class SafeNextTests(unittest.TestCase):
    def test_only_paths_on_this_site(self):
        for good in ("/", "/#budget", "/plaid/oauth?oauth_state_id=abc"):
            self.assertEqual(oidc.safe_next(good), good)
        for bad in ("//evil.com", "/\\evil.com", "/\\\\evil.com", "https://evil.com", "evil.com", "/\tx", "/a\r\nSet-Cookie: x", "", None):
            self.assertEqual(oidc.safe_next(bad), "/", bad)


class PublicUrlTests(unittest.TestCase):
    def setUp(self):
        self.saved = dict(os.environ)
        os.environ.update({"OIDC_ISSUER": "https://auth.example.com", "OIDC_CLIENT_ID": "runway", "OIDC_ALLOWED_EMAILS": "me@example.com"})

    def tearDown(self):
        os.environ.clear(); os.environ.update(self.saved)

    def problems(self, url, **env):
        os.environ["RUNWAY_PUBLIC_URL"] = url
        os.environ.update(env)
        return oidc.check_config()

    def test_https_required_on_the_internet(self):
        self.assertTrue(any("https://" in p for p in self.problems("http://runway.example.com")))
        self.assertEqual(self.problems("https://runway.example.com"), [])
        for home in ("http://192.168.1.20:8765", "http://nas:8765", "http://runway.local", "http://localhost:8765", "http://box.tail12.ts.net"):
            self.assertEqual(self.problems(home), [], home)
        self.assertEqual(self.problems("http://runway.example.com", RUNWAY_ALLOW_INSECURE_HTTP="1"), [])


class SecretsTests(unittest.TestCase):
    def setUp(self):
        self.path = own_database(self)
        self.dir = os.path.dirname(self.path)
        self.c = db.connect(self.path)
        self.addCleanup(self.c.close)

    def raw(self, key):
        return self.c.execute(select(Setting.value).where(Setting.key == key)).fetchone()[0]

    def test_secret_settings_are_encrypted(self):
        db.set_setting(self.c, "finnhub_api_key", "fh-123")
        db.set_setting(self.c, "ollama_model", "some-model")                # not a secret: stored as is
        self.assertTrue(self.raw("finnhub_api_key").startswith("enc:v1:"))
        self.assertNotIn("fh-123", self.raw("finnhub_api_key"))
        self.assertEqual(db.get_setting(self.c, "finnhub_api_key"), "fh-123")
        self.assertEqual(self.raw("ollama_model"), "some-model")

    def test_plaintext_from_older_versions_is_encrypted_at_start(self):
        self.c.execute(insert(Setting).values(key="plaid_secret", value="plain-secret"))
        self.c.execute(insert(PlaidItem).values(item_id="i1", access_token="access-plain"))
        self.assertEqual(secretbox.encrypt_stored(self.c), 2)
        self.assertTrue(self.raw("plaid_secret").startswith("enc:v1:"))
        tok = self.c.execute(select(PlaidItem.access_token)).fetchone()[0]
        self.assertTrue(tok.startswith("enc:v1:"))
        self.assertEqual(secretbox.decrypt(tok), "access-plain")
        self.assertEqual(secretbox.encrypt_stored(self.c), 0)              # nothing left to do

    def test_backups_carry_secrets_encrypted(self):
        db.set_setting(self.c, "realie_api_key", "rl-key")
        self.c.execute(insert(PlaidItem).values(item_id="i1", access_token=secretbox.encrypt("access-1")))
        # a value saved by a version before encryption goes out encrypted too
        self.c.execute(insert(Setting).values(key="finnhub_api_key", value="fh-plain"))
        raw = backup.dump(self.c)
        for secret in (b"rl-key", b"access-1", b"fh-plain"):
            self.assertNotIn(secret, gzip.decompress(raw))
        data = backup.load(raw)
        settings = {r[0]: r[1] for r in data["tables"]["settings"]["rows"]}
        self.assertTrue(settings["realie_api_key"].startswith("enc:v1:"))
        self.assertTrue(settings["finnhub_api_key"].startswith("enc:v1:"))
        self.assertTrue(data["tables"]["plaid_items"]["rows"][0][1].startswith("enc:v1:"))
        # restored under the same key, they read as before
        other = add_database(self, os.path.join(self.dir, "o.db"))
        with db.session(other) as c2:
            backup.restore(c2, data)
            self.assertEqual(backup.unreadable_secrets(c2), [])
        with db.session(other) as c2:
            self.assertTrue(c2.execute(select(Setting.value)
                                       .where(Setting.key == "realie_api_key")).fetchone()[0].startswith("enc:v1:"))
            self.assertEqual(db.get_setting(c2, "realie_api_key"), "rl-key")
        # under another key they can't be read, and the restore says which
        elsewhere = database_path(self, "e.db")
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": "another-machine-key-abcdefghijklmnopqrstuv"}):
            db.init(elsewhere)
            with db.session(elsewhere) as c3:
                backup.restore(c3, data)
                self.assertEqual(backup.unreadable_secrets(c3), ["finnhub_api_key", "realie_api_key", "plaid:i1"])
                self.assertIsNone(db.get_setting(c3, "realie_api_key"))

    def test_key_rotation_and_a_wrong_key(self):
        db.set_setting(self.c, "finnhub_api_key", "sk-1")
        old = os.environ["RUNWAY_SECRET_KEY"]
        new = "a-brand-new-key-abcdefghijklmnopqrstuvwxyz"
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": new, "RUNWAY_SECRET_KEY_OLD": old}):
            self.assertEqual(db.get_setting(self.c, "finnhub_api_key"), "sk-1")      # read with the old key
            secretbox.encrypt_stored(self.c)                                          # and moved to the new one
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": new}):
            self.assertEqual(db.get_setting(self.c, "finnhub_api_key"), "sk-1")
        # the original key alone can't read it any more: treated as not entered, never a crash
        self.assertIsNone(db.get_setting(self.c, "finnhub_api_key"))

    def test_short_keys_are_refused(self):
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": "short"}):
            self.assertTrue(secretbox.check_config())


class HttpTests(ServerCase):
    server_class = server.Server

    def open(self, path, method="GET", body=None, headers=None):
        return fetch(self.base, method, path, body, headers, timeout=10)

    def api(self, method, path, body=None, headers=None):
        h = {"X-Runway": "1", "Content-Type": "application/json", **(headers or {})}
        code, _, raw = self.open(path, method, json.dumps(body).encode() if body is not None else None, h)
        return code, json.loads(raw or b"{}")

    def test_security_headers_and_script_nonce(self):
        with tempfile.TemporaryDirectory() as static, serving(static):
            built_app(static)
            code, h, page = self.open("/")
            second = self.open("/")[1]["Content-Security-Policy"]
        self.assertEqual(code, 200)
        csp = h["Content-Security-Policy"]
        nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
        self.assertIn(f'<script nonce="{nonce}" type="module"'.encode(), page)
        for d in ("frame-ancestors 'none'", "object-src 'none'", "base-uri 'none'"):
            self.assertIn(d, csp)
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertEqual(h["Referrer-Policy"], "no-referrer")
        self.assertEqual(h["Server"].strip(), "Runway")                           # no Python version
        self.assertNotEqual(nonce, re.search(r"'nonce-([^']+)'", second).group(1))
        self.assertIn("frame-ancestors 'none'", self.open("/api/state")[1]["Content-Security-Policy"])

    # The page's Content-Security-Policy as main sent it before the store lookup (its nonce aside): with the lookup off
    # it must still be exactly this.
    BEFORE_LOOKUP = ("default-src 'self'; script-src 'nonce-{nonce}' 'strict-dynamic' 'self' https://cdn.plaid.com; "
                     "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
                     "connect-src 'self' https://production.plaid.com https://sandbox.plaid.com; frame-src https://cdn.plaid.com; "
                     "worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
                     "frame-ancestors 'none'")
    API_POLICY = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
                  "connect-src 'self' https://production.plaid.com https://sandbox.plaid.com; frame-src https://cdn.plaid.com; "
                  "worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
                  "frame-ancestors 'none'")

    def page_policy(self) -> tuple[str, str]:
        with tempfile.TemporaryDirectory() as static, serving(static):
            built_app(static)
            csp = self.open("/")[1]["Content-Security-Policy"]
        return csp, re.search(r"'nonce-([^']+)'", csp).group(1)

    def lookup(self, on=None, **keys):
        """The store lookup switched on or off (None leaves it), and Apple's keys set as variables."""
        os.environ.update(keys)
        if on is not None:
            with db.session() as conn:
                storelookup.switch(conn, on)

    def test_the_policy_is_mains_until_the_store_lookup_is_on_with_its_credentials(self):
        self.addCleanup(self.lookup, on=False)
        use_keys(self)   # (what `lookup` sets goes when the test ends)
        key = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                                    serialization.NoEncryption()).decode()
        for settings in ({}, {"on": True}, {"MAPKIT_TEAM_ID": "A1B2C3D4E5", "MAPKIT_KEY_ID": "F6G7H8I9J0", "MAPKIT_PRIVATE_KEY": key, "on": False},
                         {"on": True, "MAPKIT_PRIVATE_KEY": ""}):
            with self.subTest(settings=list(settings)):
                self.lookup(**settings)
                csp, nonce = self.page_policy()
                self.assertEqual(csp, self.BEFORE_LOOKUP.format(nonce=nonce))
                self.assertEqual(self.open("/api/state")[1]["Content-Security-Policy"], self.API_POLICY)
        self.lookup(on=True, MAPKIT_PRIVATE_KEY=key)
        csp, nonce = self.page_policy()
        before = self.BEFORE_LOOKUP.format(nonce=nonce)
        # Apple's MapKit hosts added to script-src and connect-src, and nothing else changed.
        self.assertEqual(csp, before.replace("https://cdn.plaid.com; style-src", "https://cdn.plaid.com https://*.apple-mapkit.com; style-src")
                         .replace("https://sandbox.plaid.com; frame-src", "https://sandbox.plaid.com https://*.apple-mapkit.com; frame-src"))
        self.assertEqual(csp.count("apple-mapkit"), 2)
        self.assertEqual(self.open("/api/state")[1]["Content-Security-Policy"], self.API_POLICY)   # (no script runs in a reply)
        self.lookup(on=False)
        csp, nonce = self.page_policy()
        self.assertEqual(csp, self.BEFORE_LOOKUP.format(nonce=nonce))

    def test_only_runways_own_page_may_ask_for_the_location_and_only_while_the_lookup_is_usable(self):
        self.addCleanup(self.lookup, on=False)
        use_keys(self)   # (what `lookup` sets goes when the test ends)
        mains = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
        allowed = "camera=(), microphone=(), geolocation=(self), payment=(), usb=()"
        key = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                                    serialization.NoEncryption()).decode()

        def policies() -> tuple[str, str, str]:
            with tempfile.TemporaryDirectory() as static, serving(static):
                built_app(static)
                page = self.open("/")[1]["Permissions-Policy"]
                asset = self.open("/assets/index-abc.js")[1]["Permissions-Policy"]
            return page, asset, self.open("/api/state")[1]["Permissions-Policy"]

        # Off, on without its credentials, and credentials without the switch: main's policy everywhere.
        for settings in ({}, {"on": True}, {"MAPKIT_TEAM_ID": "A1B2C3D4E5", "MAPKIT_KEY_ID": "F6G7H8I9J0", "MAPKIT_PRIVATE_KEY": key, "on": False}):
            with self.subTest(settings=list(settings)):
                self.lookup(**settings)
                self.assertEqual(policies(), (mains, mains, mains))
        self.lookup(on=True)
        self.assertEqual(policies(), (allowed, mains, mains))   # the app's page only
        self.lookup(on=False)
        self.assertEqual(policies(), (mains, mains, mains))

    def test_errors_dont_show_internals(self):
        # A value that can't be read is a 400 saying which one; a handler's own failure, a 500 with only a reference.
        code, body = self.api("GET", "/api/transactions?limit=x")
        self.assertEqual((code, body["error"]), (400, "The limit must be a whole number"))
        with mock.patch.object(categories, "all_categories", side_effect=RuntimeError("secret detail")):
            code, body = self.api("GET", "/api/categories")
        self.assertEqual(code, 500)
        self.assertNotIn("secret detail", body["error"])
        self.assertIn("reference", body["error"])

    def test_request_limits(self):
        code, _ = self.api("POST", "/api/settings", headers={"Content-Length": str(server.MAX_JSON_BODY + 1)})
        self.assertEqual(code, 413)
        code, _, _ = self.open("/api/settings", "POST", b"[1,2]", {"X-Runway": "1", "Content-Type": "application/json"})
        self.assertEqual(code, 400)

    def test_cross_site_requests_are_refused(self):
        self.assertEqual(self.api("POST", "/api/settings", {"horizon_days": 90}, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.api("POST", "/api/settings", {"horizon_days": 90}, {"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.api("POST", "/api/settings", {"horizon_days": 90}, {"Origin": "null"})[0], 403)
        self.assertEqual(self.api("POST", "/api/settings", {"horizon_days": 90}, {"Origin": self.base})[0], 200)

    def test_static_files(self):
        code, h, body = self.open("/../server/handler.py")
        self.assertNotIn(b"def serve", body)                                        # never outside static/
        code, h, body = self.open("/sw.js", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(h["Content-Encoding"], "gzip")
        self.assertIn(b"service worker", gzip.decompress(body))
        self.assertEqual(self.open("/sw.js", headers={"If-None-Match": h["ETag"]})[0], 304)
        code, _, body = self.open("/healthz", "HEAD")
        self.assertEqual((code, body), (200, b""))


class SyncStatusTests(unittest.TestCase):
    def setUp(self):
        own_database(self)
        self.addCleanup(setattr, server.sync, "AUTO_SYNC", True)
        with db.session() as c:
            db.set_setting(c, "simplefin_access_url", "https://u:p@bridge.example/simplefin")

    def test_a_failed_sync_is_recorded(self):
        with mock.patch.object(simplefin, "sync", side_effect=simplefin.SimpleFinError("SimpleFIN is down")):
            with self.assertRaises(server.ApiError):
                server.run_sync()
        with db.session() as c:
            last = c.execute(select(SyncLog.ok, SyncLog.message).order_by(SyncLog.id.desc()).limit(1)).fetchone()
            self.assertEqual((last["ok"], last["message"]), (0, "SimpleFIN is down"))
            self.assertIsNone(db.get_setting(c, "last_sync_ok"))

    def test_no_sync_means_no_sync_on_visit(self):
        server.sync.AUTO_SYNC = False
        with mock.patch.object(threading, "Thread") as t:
            self.assertEqual(server.sync_on_visit(), {"started": False})
            t.assert_not_called()


if __name__ == "__main__":
    unittest.main()
