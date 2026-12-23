"""Fixes from the September 2026 review of the server: sign-in, slow clients, restore, outbound fetches, logos, and
smaller hardening (Carta mock, sync on visit, notifications, secret keys)."""
import base64
import contextlib
import gzip
import json
import os
import socket
import time
import unittest
from datetime import date
from unittest import mock


from cryptography.fernet import Fernet

from sqlalchemy import insert, select

from runway.storage import backup, db, secretbox
from runway.providers import carta, simplefin
from runway.domain import notify
from runway import oidc, server
from runway.storage.models import AuthSession, Merchant, NotifyLog, PushSubscription, Setting
from tests.shared import ServerCase, fetch, own_database

ENV = ("OIDC_ALLOWED_EMAILS", "OIDC_ALLOWED_GROUPS", "OIDC_ALLOW_ANY_USER", "OIDC_TRUST_UNVERIFIED_EMAIL")


class SignInTests(unittest.TestCase):
    def setUp(self):
        own_database(self)   # its sessions are its own, and the environment is put back afterwards
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["OIDC_ALLOWED_EMAILS"] = "me@example.com"

    def test_email_must_be_verified(self):
        ok = {"sub": "u1", "email": "me@example.com"}
        self.assertEqual(oidc.authorize({**ok, "email_verified": True})["email"], "me@example.com")
        self.assertEqual(oidc.authorize({**ok, "email_verified": "true"})["email"], "me@example.com")
        for claim in ({}, {"email_verified": False}, {"email_verified": "false"}, {"email_verified": None}):
            with self.assertRaisesRegex(oidc.OIDCError, "verified"):
                oidc.authorize({**ok, **claim})

    def test_unverified_email_can_be_trusted_on_purpose(self):
        os.environ["OIDC_TRUST_UNVERIFIED_EMAIL"] = "1"
        self.assertEqual(oidc.authorize({"sub": "u1", "email": "me@example.com"})["email"], "me@example.com")

    def test_groups_dont_need_a_verified_email(self):
        os.environ["OIDC_ALLOWED_GROUPS"] = "finance"
        self.assertEqual(oidc.authorize({"sub": "u1", "email": "me@example.com", "groups": ["finance"]})["sub"], "u1")
        with self.assertRaises(oidc.OIDCError):
            oidc.authorize({"sub": "u2", "email": "other@example.com", "groups": ["sales"], "email_verified": True})

    def test_removed_email_ends_sessions(self):
        with db.session() as c:
            c.execute(insert(AuthSession).values(token_hash=oidc._hash("tok"), sub="u1", email="me@example.com",
                                                 name="Me", created=time.time(), expires=time.time() + 3600))
            self.assertEqual(oidc.session_user(c, "tok")["email"], "me@example.com")
        os.environ["OIDC_ALLOWED_EMAILS"] = "someone@example.com"
        with db.session() as c:
            self.assertIsNone(oidc.session_user(c, "tok"))
            self.assertIsNone(c.execute(select(AuthSession.token_hash)).fetchone())   # and it's gone for good
        os.environ["OIDC_ALLOWED_EMAILS"] = "me@example.com"
        with db.session() as c:
            self.assertIsNone(oidc.session_user(c, "tok"))


class ServerTests(ServerCase):
    server_class = server.Server

    def open(self, path, method="GET", body=None, headers=None):
        return fetch(self.base, method, path, body, headers, timeout=10, follow=False)

    def test_trickled_headers_are_hung_up_on(self):
        with mock.patch.object(server.handler, "HEADER_DEADLINE", 1):
            s = socket.create_connection(("127.0.0.1", self.httpd.server_port), timeout=10)
            s.setblocking(False)
            started, closed = time.monotonic(), False
            try:
                s.sendall(b"GET /healthz HTTP/1.1\r\n")
                while time.monotonic() - started < 5 and not closed:
                    s.send(b"X")   # a header byte every 0.1s: each read is quick, the headers never finish
                    time.sleep(0.1)
                    with contextlib.suppress(BlockingIOError):
                        closed = s.recv(1024) == b""
            except OSError:
                closed = True
            elapsed = time.monotonic() - started
            s.close()
        self.assertTrue(closed)
        self.assertLess(elapsed, 3.5)
        self.assertEqual(self.open("/healthz")[0], 200)   # everyone else is served as usual

    def test_restore_waits_for_a_running_sync(self):
        # A restore replaces the whole database (and on Postgres restarts its ids), so not the one the other modules
        # share: that gave test_mcp a grant id that was already taken.
        own_database(self)
        with db.session() as c:
            raw = backup.dump(c)
        headers = {"X-Runway": "1", "Content-Type": "application/octet-stream"}
        with server._sync_lock:
            code, _, body = self.open("/api/restore", "POST", raw, headers)
        self.assertEqual(code, 409)
        self.assertIn("sync is running", json.loads(body)["error"])
        for lock in (server._inv_lock, server._retail_categorize_lock):
            with lock:
                self.assertEqual(self.open("/api/restore", "POST", raw, headers)[0], 409)
        self.assertFalse(server._sync_lock.locked())   # released after refusing
        # Background work other tests started (an order import's categorizing) may still be finishing: wait for it,
        # as someone restoring would, rather than race it.
        for lock in (server._sync_lock, server._inv_lock, server._retail_categorize_lock):
            self.assertTrue(lock.acquire(timeout=30))
            lock.release()
        self.assertEqual(self.open("/api/restore", "POST", raw, headers)[0], 200)

    def test_only_image_logos_are_served(self):
        png = b"\x89PNG\r\n\x1a\n" + bytes(16)
        with db.session() as c:
            c.execute(insert(Merchant).values(id="test:png", name="P", logo=base64.b64encode(png).decode(),
                                              logo_type="image/png"))
            c.execute(insert(Merchant).values(id="test:html", name="H",
                                              logo=base64.b64encode(b"<script>alert(1)</script>").decode(),
                                              logo_type="text/html"))
        code, h, body = self.open("/api/merchants/test:png/logo")
        self.assertEqual((code, body, h["Content-Type"]), (200, png, "image/png"))
        self.assertTrue(any("sandbox" in v for v in h.get_all("Content-Security-Policy")))
        self.assertEqual(self.open("/api/merchants/test:html/logo")[0], 404)

    def test_carta_mock_callback_needs_mock_mode_and_same_site(self):
        with mock.patch.object(carta, "sync") as sync:
            with db.session() as c:
                db.set_setting(c, "carta_env", "production")
            self.assertEqual(self.open("/carta/callback?mock=1")[0], 400)
            with db.session() as c:
                db.set_setting(c, "carta_env", "mock")
            self.assertEqual(self.open("/carta/callback?mock=1", headers={"Sec-Fetch-Site": "cross-site"})[0], 400)
            sync.assert_not_called()
            self.assertEqual(self.open("/carta/callback?mock=1", headers={"Sec-Fetch-Site": "same-origin"})[0], 302)
            sync.assert_called_once()

    def test_a_failed_carta_callback_leads_back_to_services(self):
        # Carta's settings are in Settings › Services; #setup/connections now opens Accounts › Connections.
        back = b'href="/#setup/services">Back to Settings'
        code, _h, body = self.open("/carta/callback?error=access_denied")
        self.assertEqual(code, 400)
        self.assertIn(back, body)
        with db.session() as c:
            db.set_setting(c, "carta_env", "production")
        code, _h, body = self.open("/carta/callback?mock=1")
        self.assertEqual(code, 400)
        self.assertIn(back, body)
        with mock.patch.object(carta, "finish_authorize", side_effect=carta.CartaError("refused")):
            code, _h, body = self.open("/carta/callback?code=x&state=y")
        self.assertEqual(code, 400)   # a proxy (Cloudflare) shows its own page for a 502, hiding what Carta said
        self.assertIn(b"refused", body)
        self.assertIn(b"Carta wasn&#x27;t connected", body)
        self.assertNotIn(b"Carta is connected", body)
        self.assertIn(back, body)

    def test_carta_is_connected_when_only_its_first_read_failed(self):
        press_sync = b"Press Sync on the Carta card to read your equity."
        limited = "Carta is limiting how fast Runway reads. Wait a minute, then press Sync."
        for reason, said in (("Carta answered 500 for portfolios", f"Carta answered 500 for portfolios. {press_sync.decode()}"),
                             (limited, limited)):   # a rate limit's own message already says to press Sync
            with self.subTest(reason=reason):
                with mock.patch.object(carta, "finish_authorize"), \
                        mock.patch.object(carta, "sync", side_effect=carta.CartaTemporary(reason)) as sync:
                    code, _h, body = self.open("/carta/callback?code=x&state=y")
                self.assertEqual(code, 200)
                self.assertIn(b"<h1 style=\"margin-top:12px\">Carta is connected</h1>", body)
                self.assertNotIn(b"wasn&#x27;t connected", body)
                self.assertIn(said.encode(), body)
                self.assertEqual(body.count(b"ress Sync"), 1)
                self.assertIn(b'href="/#setup/services">Back to Settings', body)
                self.assertEqual(sync.call_args.kwargs, {"wait": 25})   # the page is loading, maybe behind Cloudflare
        for error in (carta.CartaError(carta.REFUSED), carta.CartaForbidden(carta.REFUSED)):   # Sync would be refused again
            with self.subTest(error=error), mock.patch.object(carta, "finish_authorize"), \
                    mock.patch.object(carta, "sync", side_effect=error):
                code, _h, body = self.open("/carta/callback?code=x&state=y")
                self.assertEqual(code, 200)
                self.assertIn(b"<h1 style=\"margin-top:12px\">Carta didn&#x27;t allow the read</h1>", body)
                self.assertNotIn(b"Carta is connected", body)
                self.assertIn(b"Carta refused access. Connect again from Settings", body)
                self.assertNotIn(b"Press Sync", body)

    def test_carta_is_not_connected_when_its_sign_in_went_during_the_first_read(self):
        with mock.patch.object(carta, "finish_authorize"), \
                mock.patch.object(carta, "sync", side_effect=carta.CartaNotConnected(carta.SWITCHED)):
            code, _h, body = self.open("/carta/callback?code=x&state=y")
        self.assertEqual(code, 400)
        self.assertIn(b"Carta wasn&#x27;t connected</h1>", body)
        self.assertIn(b"environment was changed in Settings", body)
        self.assertNotIn(b"Carta is connected", body)

    def test_a_second_carta_sync_is_refused(self):
        with carta._syncing:
            code, _h, body = self.open("/api/carta/sync", "POST", b"{}", {"X-Runway": "1", "Content-Type": "application/json"})
        self.assertEqual((code, json.loads(body)["error"]), (409, "A Carta sync is already running. Wait for it to finish."))

    def test_carta_playground_says_it_saves_nothing(self):
        # On the page after signing in, whether or not the first read worked, and in what the web app gets.
        own_database(self)
        note = "Playground reads Carta's sample data and doesn't save it."
        shown = note.replace("'", "&#x27;").encode()
        limited = carta.CartaTemporary("Carta is limiting how fast Runway reads. Wait a minute, then press Sync.")
        for env, connected in (("playground", 200), ("mock", 302), ("production", 302)):
            with self.subTest(env=env):
                with db.session() as c:
                    db.set_setting(c, "carta_env", env)
                self.assertEqual(json.loads(self.open("/api/equity")[2])["carta"]["note"], note if env == "playground" else None)
                with mock.patch.object(carta, "finish_authorize"), mock.patch.object(carta, "sync") as sync:
                    code, h, body = self.open("/carta/callback?code=x&state=y")
                    self.assertEqual(code, connected)
                    if env == "playground":
                        self.assertIn(b"<h1 style=\"margin-top:12px\">Carta is connected</h1>", body)
                        self.assertIn(b">" + shown + b"</p>", body)
                        self.assertIn(b'href="/#setup/services">Back to Settings', body)
                    else:
                        self.assertEqual(h["Location"], "/#networth")
                    sync.side_effect = limited
                    code, _h, body = self.open("/carta/callback?code=x&state=y")
                    self.assertEqual(code, 200)
                    self.assertIn(b"Wait a minute, then press Sync.", body)
                    self.assertEqual(body.count(b"ress Sync"), 1)
                    self.assertEqual(shown in body, env == "playground")

    def test_a_header_is_never_split(self):
        # Any header with a line break in it is refused: the request fails cleanly (500), and nothing of the half-built
        # answer (not the 200, not the injected cookie) goes out.
        def bad_header(handler, _method):
            handler._send(200, b"ok", "text/plain", extra={"X-Next": "/x\r\nSet-Cookie: stolen=1"})
        with mock.patch.object(server.Handler, "_route", bad_header), mock.patch("runway.monitoring.report"):
            code, h, body = self.open("/api/anything")
        self.assertEqual(code, 500)
        self.assertIsNone(h["Set-Cookie"])
        self.assertIsNone(h["X-Next"])
        self.assertIn("reference", json.loads(body)["error"])
        # The same for a cookie queued for whatever the request answers: the 500 goes out without it.
        def bad_cookie(handler, _method):
            handler._set_cookies.append("runway_session=x\r\nX-Injected: 1")
            handler._send(200, b"ok", "text/plain")
        with mock.patch.object(server.Handler, "_route", bad_cookie), mock.patch("runway.monitoring.report"):
            code, h, body = self.open("/api/anything")
        self.assertEqual((code, h["Set-Cookie"], h["X-Injected"]), (500, None, None))
        self.assertIn("reference", json.loads(body)["error"])
        # A redirect somewhere with a line break in it goes home instead.
        def bad_redirect(handler, _method):
            handler._redirect("/x\r\nSet-Cookie: stolen=1")
        with mock.patch.object(server.Handler, "_route", bad_redirect):
            code, h, _ = self.open("/anything")
        self.assertEqual((code, h["Location"], h["Set-Cookie"]), (302, "/", None))


class SyncOnVisitTests(unittest.TestCase):
    def setUp(self):
        own_database(self)
        with db.session() as c:
            db.set_setting(c, "simplefin_access_url", "https://u:p@bridge.example/simplefin")

    def test_a_skipped_sync_isnt_an_attempt(self):
        with server._sync_lock:
            self.assertEqual(server.sync_on_visit(), {"started": False})
        with db.session() as c:
            self.assertIsNone(db.get_setting(c, "last_auto_sync_attempt"))   # the next visit still syncs
        with mock.patch.object(server.sync, "_sync_everything"):
            self.assertEqual(server.sync_on_visit(), {"started": True})
        with db.session() as c:
            self.assertIsNotNone(db.get_setting(c, "last_auto_sync_attempt"))


class LimitsTests(unittest.TestCase):
    def test_numbers_have_a_ceiling(self):
        self.assertEqual(db.number("1e12"), 1e12)
        for huge in ("1e13", "-1e300", 10 ** 15):
            with self.assertRaises(ValueError):
                db.number(huge)

    def test_a_month_is_near_today(self):
        from runway.server.common import ApiError, _month_range
        start, end = _month_range({"month": ["2026-09"]})
        self.assertEqual((start.isoformat(), end.isoformat()), ("2026-09-01", "2026-10-01"))
        for far in ("9999-11", "1999-01"):   # a rollover budget would be added up month by month to get there
            with self.assertRaises(ApiError):
                _month_range({"month": [far]})

    def test_the_answer_is_json(self):
        # An overflowed sum (inf) would otherwise go out as `Infinity`, which no browser reads.
        from runway.server import handler
        h = handler.Handler.__new__(handler.Handler)
        sent = []
        h._send = lambda status, body, *a, **k: sent.append((status, body))
        with self.assertRaises(ValueError):
            h._json(200, {"total": float("inf")})
        self.assertEqual(sent, [])


class OutboundTests(unittest.TestCase):
    def test_push_hosts(self):
        for ok in ("https://fcm.googleapis.com/fcm/send/abc", "https://updates.push.services.mozilla.com/wpush/v2/x",
                   "https://web.push.apple.com/QG", "https://wns2-par02p.notify.windows.com/w/?token=x"):
            self.assertTrue(notify.push_host_allowed(ok), ok)
        for bad in ("https://169.254.169.254/latest", "https://evil.example/x", "https://fcm.googleapis.com.evil.example/",
                    "https://localhost/x",
                    # an address urllib and requests read differently: refused outright rather than read around
                    "https://evil.example\\@fcm.googleapis.com/x", "https://user@fcm.googleapis.com/x",
                    "https://fcm.googleapis.com/x y", "http://fcm.googleapis.com/x", "https://fcm.googleapis.com:x/",
                    "https://fcm.googleapis.com\t/x"):
            self.assertFalse(notify.push_host_allowed(bad), bad)
        with mock.patch.dict(os.environ, {"RUNWAY_PUSH_HOSTS": "ntfy.example.org"}):
            self.assertTrue(notify.push_host_allowed("https://ntfy.example.org/up123"))
            self.assertTrue(notify.push_host_allowed("http://ntfy.example.org:8080/up123"))   # yours: plain http and a port
            self.assertFalse(notify.push_host_allowed("https://x@ntfy.example.org/up123"))

    def test_simplefin_addresses_must_be_public(self):
        for url in ("https://127.0.0.1/claim", "https://10.0.0.5/simplefin", "https://[::1]/x", "https://169.254.169.254/",
                    "http://bridge.simplefin.org/claim"):
            with self.assertRaises(simplefin.SimpleFinError, msg=url):
                simplefin.check_address(url)
        token = base64.b64encode(b"https://192.168.1.10/claim/abc").decode()
        with mock.patch.object(simplefin, "_opener") as opener:
            with self.assertRaises(simplefin.SimpleFinError):
                simplefin.claim_setup_token(token)
            opener.assert_not_called()
        with mock.patch.object(socket, "getaddrinfo",
                               return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]):
            simplefin.check_address("https://beta-bridge.simplefin.org/simplefin")   # a public address is fine


class BackupSizeTests(unittest.TestCase):
    def test_a_gzip_bomb_is_refused(self):
        bomb = gzip.compress(b"0" * (2 * 1024 * 1024))
        with mock.patch.object(backup, "MAX_UNPACKED", 1024 * 1024):
            with self.assertRaisesRegex(ValueError, "too large"):
                backup.load(bomb)
        with self.assertRaisesRegex(ValueError, "isn't a Runway backup"):
            backup.load(gzip.compress(b"{not json"))
        with self.assertRaisesRegex(ValueError, "isn't a Runway backup"):
            backup.load(b"\x1f\x8b" + b"garbage")


class NotifyTests(unittest.TestCase):
    def setUp(self):
        self.path = own_database(self)

    def test_alert_is_remembered_even_if_the_run_fails_after_sending(self):
        alert = {"key": "test:1", "title": "Hello", "body": "b"}
        with db.session(self.path) as c:
            c.execute(insert(PushSubscription).values(endpoint="https://fcm.googleapis.com/x", p256dh="k", auth="a",
                                                      device="d", created=0))
        with mock.patch.object(notify, "alerts", return_value=[alert]), \
                mock.patch.object(notify, "send_all", side_effect=RuntimeError("after sending")) as send:
            with self.assertRaises(RuntimeError):
                with db.session(self.path) as c:
                    notify.run(c, date(2026, 9, 28))
            send.assert_called_once()
        with db.session(self.path) as c:   # rolled back, but the alert was saved first: it won't go out twice
            self.assertIsNotNone(c.execute(select(NotifyLog.key).where(NotifyLog.key == "test:1")).fetchone())


class SecretKeyTests(unittest.TestCase):
    def setUp(self):
        self.path = own_database(self, RUNWAY_SECRET_KEY="correct horse battery staple, but longer than 32")
        secretbox._cache.clear()
        self.addCleanup(secretbox._cache.clear)
        self.c = db.connect(self.path)
        self.addCleanup(self.c.close)       # (cleanups run last first: the connection closes before the database goes)

    def test_passphrase_is_stretched_and_old_keys_still_open(self):
        key = os.environ["RUNWAY_SECRET_KEY"]
        self.assertNotEqual(secretbox._from_passphrase(key), secretbox._from_passphrase_v1(key))
        legacy = secretbox.PREFIX + Fernet(secretbox._from_passphrase_v1(key)).encrypt(b"sk-old").decode()
        self.c.execute(insert(Setting).values(key="finnhub_api_key", value=legacy))
        self.assertEqual(db.get_setting(self.c, "finnhub_api_key"), "sk-old")      # saved by an earlier version
        self.assertEqual(secretbox.encrypt_stored(self.c), 1)                    # moved to the stretched key
        stored = self.c.execute(select(Setting.value).where(Setting.key == "finnhub_api_key")).fetchone()[0]
        Fernet(secretbox._from_passphrase(key)).decrypt(stored[len(secretbox.PREFIX):].encode())
        self.assertEqual(db.get_setting(self.c, "finnhub_api_key"), "sk-old")


if __name__ == "__main__":
    unittest.main()
