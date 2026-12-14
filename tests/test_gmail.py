"""Gmail, read-only (runway/providers/gmail.py and /api/mailboxes): connecting a mailbox at a stand-in for Google's
hosts, on 127.0.0.1. Ported from Waypoint's tests."""
import base64
import contextlib
import hashlib
import io
import json
import os
import secrets
import threading
import time
import unittest
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from runway import oidc
from runway.server import sync
from runway.providers import gmail
from runway.storage import backup, db, secretbox
from runway.storage import settings_keys as sk
from runway.storage.models import AuthSession, Mailbox, MailboxPending, Setting
from tests.shared import DbCase, ServerCase, fetch

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CLIENT_ID, CLIENT_SECRET = "google-client-1.example", "google-secret-1"
BACK = "#setup/accounts"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def set_client(conn, client_id=CLIENT_ID, client_secret=CLIENT_SECRET) -> None:
    db.set_setting(conn, sk.GOOGLE_CLIENT_ID, client_id)
    db.set_setting(conn, sk.GOOGLE_CLIENT_SECRET, client_secret)


class FakeGoogle(BaseHTTPRequestHandler):
    """Google's token, revoke and Gmail API hosts, as far as Runway uses them."""

    def log_message(self, *a):
        pass

    def moved(self):
        """A redirect to another host (Google.redirect_to): never followed."""
        self.send_response(302)
        self.send_header("Location", self.server.redirect_to + "/token")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def reply(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        g = self.server
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        g.calls.append((self.path, form))
        if g.redirect_to and self.path == "/token":
            return self.moved()
        if self.path == "/revoke":
            if g.revoke_status != 200:
                return self.reply({"error": "backend_error"}, g.revoke_status)
            if form.get("token") not in g.live:
                return self.reply({"error": "invalid_token"}, 400)
            g.live.discard(form["token"])
            g.revoked.append(form["token"])
            return self.reply({})
        if self.path != "/token" or (form.get("client_id"), form.get("client_secret")) != (CLIENT_ID, CLIENT_SECRET):
            return self.reply({"error": "invalid_client"}, 401)
        if form.get("grant_type") == "refresh_token":
            if g.refresh_fails == "unavailable":
                return self.reply({"error": "backend_error"}, 503)
            if g.refresh_fails == "slow_down":
                return self.reply({"error": "rate_limit_exceeded"}, 429)
            if g.refresh_fails == "revoked" or form.get("refresh_token") not in g.live:
                return self.reply({"error": "invalid_grant", "error_description": "Token has been expired or revoked."}, 400)
            return self.reply({"access_token": g.new_access(form["refresh_token"]), "expires_in": 3599, "scope": SCOPE,
                               "token_type": "Bearer"})
        grant = g.grants.pop(form.get("code"), None)
        if not grant or form.get("redirect_uri") != grant["redirect_uri"]:
            return self.reply({"error": "invalid_grant"}, 400)
        if b64(hashlib.sha256(form.get("code_verifier", "").encode()).digest()) != grant["challenge"]:
            return self.reply({"error": "invalid_grant", "error_description": "Bad Request"}, 400)
        access = g.new_access(grant["refresh"])
        out = {"access_token": access, "expires_in": 3599, "scope": grant["scope"], "token_type": "Bearer"}
        if grant["refresh"]:
            out["refresh_token"] = grant["refresh"]
            g.live.add(grant["refresh"])
        self.reply(out)

    def do_GET(self):
        g = self.server
        token = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        g.reads.append((url.path, q))
        if g.redirect_to:
            return self.moved()
        if token not in g.owners:
            return self.reply({"error": "unauthorized"}, 401)
        if g.api_status != 200:
            return self.reply({"error": {"code": g.api_status, "message": "CANARY-GOOGLE-SAID"}}, g.api_status)
        if url.path == "/gmail/v1/users/me/profile":
            return self.reply({"emailAddress": g.owners[token], "messagesTotal": 10, "historyId": "5550001"})
        if url.path == "/gmail/v1/users/me/messages":
            page = int(q.get("pageToken") or 0)
            out = {"messages": [{"id": i, "threadId": i} for i in g.pages[page]], "resultSizeEstimate": 3}
            if page + 1 < len(g.pages):
                out["nextPageToken"] = str(page + 1)
            return self.reply(out)
        message = urllib.parse.unquote(url.path.removeprefix("/gmail/v1/users/me/messages/"))
        if message in g.messages and q.get("format") == "raw":
            return self.reply({"id": message, "raw": g.messages[message]})
        return self.reply({"error": {"code": 404, "message": "Requested entity was not found."}}, 404)


class Google(HTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), FakeGoogle)
        self.reset()
        self._n = 0

    def reset(self):
        self.grants, self.live, self.revoked, self.calls, self.owners, self.emails = {}, set(), [], [], {}, {}
        self.reads, self.pages, self.messages = [], [[]], {}
        self.refresh_fails, self.revoke_status, self.api_status, self.redirect_to = None, 200, 200, None

    def new_access(self, refresh):
        self._n += 1
        token = f"fake-access-{self._n}-{secrets.token_hex(4)}"
        self.owners[token] = self.emails.get(refresh, "unknown@gmail.example")
        self.live.add(token)
        return token

    def hosts(self) -> gmail.Hosts:
        base = f"http://127.0.0.1:{self.server_port}"
        return gmail.Hosts(auth=base + "/auth", token=base + "/token", revoke=base + "/revoke",
                           api=base + "/gmail/v1/users/me", allow_http=True)


class Elsewhere(BaseHTTPRequestHandler):
    """Another host, which a redirect from Google's would send a request to: it records what reaches it."""

    def log_message(self, *a):
        pass

    def answer(self):
        self.server.got.append((self.command, self.path, dict(self.headers)))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    do_GET = do_POST = answer


def start_google(case) -> Google:
    """A stand-in for Google's hosts, on a thread, with gmail.HOSTS pointed at it, for the class."""
    google = Google()
    threading.Thread(target=google.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    case.addClassCleanup(google.server_close)
    case.addClassCleanup(google.shutdown)
    patch = mock.patch.object(gmail, "HOSTS", google.hosts())
    patch.start()
    case.addClassCleanup(patch.stop)
    return google


class GoogleCase(ServerCase):
    """Runway with sign-in on (Ana and Ben may sign in), its public address set, the OAuth client's id and secret entered
    in Settings, and Google at 127.0.0.1."""
    env = {"OIDC_ISSUER": "https://idp.example.com", "OIDC_CLIENT_ID": "runway",
           "OIDC_ALLOWED_EMAILS": "ana@example.com,ben@example.com"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ["RUNWAY_PUBLIC_URL"] = cls.base    # put back with the rest of the class's environment
        cls.google = start_google(cls)

    def setUp(self):
        self.google.reset()
        with db.session() as conn:
            for table in (Mailbox, MailboxPending, AuthSession):
                conn.execute(table.__table__.delete())
            set_client(conn)
        self.who = {"ana": self.sign_in("sub-ana", "ana@example.com", "Ana"),
                    "ben": self.sign_in("sub-ben", "ben@example.com", "Ben")}

    def sign_in(self, sub, email, name) -> dict:
        token = secrets.token_urlsafe(24)
        now = time.time()
        with db.session() as conn:
            conn.execute(insert(AuthSession).values(token_hash=oidc._hash(token), sub=sub, email=email, name=name,
                                                    created=now, expires=now + 86400))
        return {"Cookie": f"runway_session={token}"}

    def call(self, who, method, path, body=None):
        return self.req(method, path, body if method != "GET" else None, self.who[who])

    def begin(self, who="ana") -> dict:
        """POST /api/mailboxes/connect: the parameters of the address at Google it sends the browser to."""
        status, started = self.call(who, "POST", "/api/mailboxes/connect", {})
        self.assertEqual(status, 200, started)
        url = urllib.parse.urlsplit(started["url"])
        self.assertEqual(f"{url.scheme}://{url.netloc}{url.path}", self.google.hosts().auth)
        return dict(urllib.parse.parse_qsl(url.query))

    def grant(self, q, address="ana@gmail.example", refresh="refresh-token-ana-1", scope=SCOPE, code=None, **grant) -> str:
        """Google's side of approving: a code for what was asked in `q` (from begin)."""
        code = code or "code-" + secrets.token_hex(6)
        self.google.emails[refresh] = address
        self.google.grants[code] = {"challenge": q["code_challenge"], "refresh": refresh, "scope": scope,
                                    "redirect_uri": q["redirect_uri"], **grant}
        return code

    def connect(self, who="ana", address="ana@gmail.example", refresh="refresh-token-ana-1", scope=SCOPE, code=None,
                **grant) -> str:
        q = self.begin(who)
        code = self.grant(q, address, refresh, scope, code, **grant)
        return self.come_back(who, {"code": code, "state": q["state"]})

    def come_back(self, who, params) -> str:
        status, headers, body = fetch(self.base, "GET", "/api/mailboxes/callback?" + urllib.parse.urlencode(params),
                                      None, self.who[who], follow=False)
        self.assertEqual((status, body), (302, b""))
        return headers["Location"]

    def mailboxes(self, who="ana") -> list[dict]:
        status, body = self.call(who, "GET", "/api/mailboxes")
        self.assertEqual(status, 200)
        return body["mailboxes"]

    def stored(self):
        with db.session() as conn:
            return db.rows(conn.execute(select(Mailbox).order_by(Mailbox.id)))

    def pending(self):
        with db.session() as conn:
            return db.rows(conn.execute(select(MailboxPending)))

    def token_calls(self):
        return [form for path, form in self.google.calls if path == "/token"]


class ConnectTests(GoogleCase):
    def test_the_consent_screen_asks_for_read_only_access_with_pkce(self):
        q = self.begin()
        self.assertEqual((q["scope"], q["access_type"], q["response_type"], q["code_challenge_method"], q["client_id"]),
                         (SCOPE, "offline", "code", "S256", CLIENT_ID))
        self.assertEqual(q["redirect_uri"], self.base + "/api/mailboxes/callback")
        self.assertIn("consent", q["prompt"])
        self.assertNotIn("include_granted_scopes", q)
        [row] = self.pending()
        self.assertEqual((row["state"], row["started_by"], row["redirect_uri"]),
                         (q["state"], "sub-ana", self.base + "/api/mailboxes/callback"))
        self.assertEqual(b64(hashlib.sha256(row["verifier"].encode()).digest()), q["code_challenge"])
        self.assertNotIn(row["verifier"], json.dumps(q))

    def test_the_token_is_kept_encrypted_and_never_given_back(self):
        self.assertEqual(self.connect(refresh="canary-refresh-token"), "/?gmail=connected" + BACK)
        [row] = self.stored()
        self.assertEqual((row["address"], row["status"], row["last_error"]), ("ana@gmail.example", "connected", None))
        self.assertTrue(row["token"].startswith(secretbox.PREFIX))
        self.assertNotEqual(row["token"], "canary-refresh-token")
        self.assertNotIn("canary-refresh-token", row["token"])
        self.assertEqual(secretbox.decrypt(row["token"]), "canary-refresh-token")
        self.assertEqual(self.pending(), [])
        status, body = self.call("ana", "GET", "/api/mailboxes")
        self.assertEqual(status, 200)
        [m] = body["mailboxes"]
        self.assertEqual(m, {"id": row["id"], "address": "ana@gmail.example", "status": "connected", "last_error": None})
        said = json.dumps(body)
        self.assertNotIn("canary-refresh-token", said)
        self.assertNotIn(row["token"], said)
        self.assertNotIn("token", said)

    def test_the_household_can_connect_several_and_connecting_one_again_replaces_its_token(self):
        self.connect("ana", "one@gmail.example", "refresh-one")
        self.connect("ben", "two@gmail.example", "refresh-two")
        for who in ("ana", "ben"):
            self.assertEqual([m["address"] for m in self.mailboxes(who)], ["one@gmail.example", "two@gmail.example"])
        [first, _] = self.stored()
        with db.session() as conn:
            conn.execute(update(Mailbox).where(Mailbox.address == "one@gmail.example").values(
                status="reconnect", last_error="Google no longer lets Runway read this mailbox."))
        self.assertEqual(self.connect("ana", "ONE@gmail.example", "refresh-one-again"), "/?gmail=connected" + BACK)
        rows = {r["address"]: r for r in self.stored()}
        self.assertEqual(sorted(rows), ["one@gmail.example", "two@gmail.example"])
        one = rows["one@gmail.example"]
        self.assertEqual((one["id"], one["status"], one["last_error"]), (first["id"], "connected", None))
        self.assertEqual(secretbox.decrypt(one["token"]), "refresh-one-again")
        self.assertEqual(secretbox.decrypt(rows["two@gmail.example"]["token"]), "refresh-two")

    def test_a_grant_that_isnt_exactly_read_only_is_revoked_and_nothing_is_kept(self):
        for scope in ("https://www.googleapis.com/auth/userinfo.email",
                      SCOPE + " https://www.googleapis.com/auth/gmail.modify",
                      SCOPE + " https://www.googleapis.com/auth/gmail.send",
                      "https://mail.google.com/",
                      "https://www.googleapis.com/auth/gmail.metadata",
                      ""):
            with self.subTest(scope=scope):
                self.google.revoked.clear()
                refresh = "refresh-" + secrets.token_hex(4)
                self.assertEqual(self.connect(refresh=refresh, scope=scope), "/?gmail=scope" + BACK)
                self.assertEqual(self.stored(), [])
                self.assertEqual(self.mailboxes(), [])
                self.assertEqual(self.google.revoked, [refresh])
                self.assertNotIn(refresh, self.google.live)

    def test_a_grant_of_the_wrong_scope_without_a_refresh_token_has_its_access_revoked(self):
        self.assertEqual(self.connect(refresh=None, scope="https://mail.google.com/"), "/?gmail=scope" + BACK)
        self.assertEqual(self.stored(), [])
        [revoked] = self.google.revoked
        self.assertTrue(revoked.startswith("fake-access-"))

    def test_a_return_that_didnt_start_here_stores_nothing(self):
        q = self.begin()
        self.google.grants["code-forged"] = {"challenge": q["code_challenge"], "refresh": "r", "scope": SCOPE,
                                             "redirect_uri": q["redirect_uri"]}
        for who, params in (("ana", {"code": "code-forged", "state": "made-up-state"}),
                            ("ana", {"code": "code-forged", "state": ""}),
                            ("ana", {"code": "code-forged"}),
                            ("ben", {"code": "code-forged", "state": q["state"]}),
                            ("ana", {"code": "code-forged", "state": q["state"]})):
            with self.subTest(who=who, params=sorted(params.items())):
                self.assertEqual(self.come_back(who, params), "/?gmail=refused" + BACK)
        self.assertEqual((self.stored(), self.pending(), self.token_calls()), ([], [], []))

    def test_a_connection_finishes_once_and_not_late(self):
        q = self.begin()
        self.assertEqual(self.come_back("ana", {"code": self.grant(q, refresh="refresh-first"), "state": q["state"]}),
                         "/?gmail=connected" + BACK)
        again = self.grant(q, refresh="refresh-replayed")
        self.assertEqual(self.come_back("ana", {"code": again, "state": q["state"]}), "/?gmail=refused" + BACK)
        late = self.begin()
        with db.session() as conn:
            conn.execute(update(MailboxPending).values(created=time.time() - gmail.PENDING_TTL - 5))
        code = self.grant(late, address="late@gmail.example", refresh="refresh-late")
        self.assertEqual(self.come_back("ana", {"code": code, "state": late["state"]}), "/?gmail=refused" + BACK)
        self.assertEqual(self.come_back("ana", {"code": code, "state": late["state"]}), "/?gmail=refused" + BACK)
        [row] = self.stored()
        self.assertEqual((row["address"], secretbox.decrypt(row["token"])), ("ana@gmail.example", "refresh-first"))
        self.assertEqual(len(self.token_calls()), 1)
        self.assertEqual(self.pending(), [])

    def test_a_code_that_wasnt_issued_for_this_pkce_challenge_is_refused_by_google(self):
        self.assertEqual(self.connect(challenge="not-the-challenge-for-this-verifier"), "/?gmail=failed" + BACK)
        self.assertEqual(self.stored(), [])

    def test_saying_no_at_google_connects_nothing(self):
        q = self.begin()
        self.assertEqual(self.come_back("ana", {"error": "access_denied", "state": q["state"]}), "/?gmail=denied" + BACK)
        self.assertEqual((self.stored(), self.mailboxes()), ([], []))
        self.assertEqual(self.come_back("ana", {"error": "access_denied", "state": q["state"]}), "/?gmail=refused" + BACK)

    def test_coming_back_without_a_code_connects_nothing(self):
        q = self.begin()
        self.assertEqual(self.come_back("ana", {"state": q["state"]}), "/?gmail=refused" + BACK)
        self.assertEqual((self.stored(), self.token_calls()), ([], []))

    def test_a_grant_that_isnt_lasting_is_dropped(self):
        self.assertEqual(self.connect(refresh=None), "/?gmail=failed" + BACK)
        self.assertEqual((self.stored(), self.mailboxes()), ([], []))
        [revoked] = self.google.revoked
        self.assertTrue(revoked.startswith("fake-access-"))

    def test_a_mailbox_google_wont_name_is_dropped(self):
        q = self.begin()
        code = self.grant(q, refresh="refresh-nameless")
        self.google.api_status = 500
        self.assertEqual(self.come_back("ana", {"code": code, "state": q["state"]}), "/?gmail=failed" + BACK)
        self.assertEqual(self.stored(), [])
        self.assertEqual(self.google.revoked, ["refresh-nameless"])

    def test_google_not_answering_connects_nothing(self):
        q = self.begin()
        dead = gmail.Hosts(auth="x", token="http://127.0.0.1:9/token", revoke="http://127.0.0.1:9/revoke",
                           api="http://127.0.0.1:9", allow_http=True)
        with mock.patch.object(gmail, "HOSTS", dead):
            self.assertEqual(self.come_back("ana", {"code": "c", "state": q["state"]}), "/?gmail=failed" + BACK)
        self.assertEqual(self.stored(), [])


class ClientSettingsTests(GoogleCase):
    def test_without_the_client_id_and_secret_gmail_says_it_isnt_set_up(self):
        with db.session() as conn:
            conn.execute(Setting.__table__.delete().where(Setting.key.in_([sk.GOOGLE_CLIENT_ID, sk.GOOGLE_CLIENT_SECRET])))
        status, body = self.call("ana", "GET", "/api/mailboxes")
        self.assertEqual((status, body["configured"], body["client_id"], body["has_secret"], body["mailboxes"]),
                         (200, False, None, False, []))
        status, body = self.call("ana", "POST", "/api/mailboxes/connect", {})
        self.assertEqual(status, 400)
        self.assertIn("client id and secret", body["error"])
        self.assertEqual(self.pending(), [])

    def test_the_client_is_entered_in_settings_and_its_secret_kept_encrypted_and_never_shown(self):
        with db.session() as conn:
            conn.execute(Setting.__table__.delete().where(Setting.key.in_([sk.GOOGLE_CLIENT_ID, sk.GOOGLE_CLIENT_SECRET])))
        status, _ = self.call("ana", "POST", "/api/mailboxes/settings",
                              {"client_id": " google-client-2.example ", "client_secret": "canary-client-secret"})
        self.assertEqual(status, 200)
        status, body = self.call("ana", "GET", "/api/mailboxes")
        self.assertEqual((body["configured"], body["client_id"], body["has_secret"]), (True, "google-client-2.example", True))
        self.assertEqual(body["redirect_uri"], self.base + "/api/mailboxes/callback")
        self.assertNotIn("canary-client-secret", json.dumps(body))
        with db.session() as conn:
            raw = conn.execute(select(Setting.value).where(Setting.key == sk.GOOGLE_CLIENT_SECRET)).scalar()
        self.assertTrue(raw.startswith(secretbox.PREFIX))
        self.call("ana", "POST", "/api/mailboxes/settings", {"client_id": "google-client-3.example", "client_secret": ""})
        with db.session() as conn:
            self.assertEqual(gmail.credentials(conn), ("google-client-3.example", "canary-client-secret"))
        status, body = self.call("ana", "POST", "/api/mailboxes/settings", {"client_id": 7})
        self.assertEqual(status, 400)

    def test_a_secret_this_key_cant_read_isnt_set_up(self):
        with db.session() as conn:
            conn.execute(update(Setting).where(Setting.key == sk.GOOGLE_CLIENT_SECRET).values(value="enc:v1:not-this-keys"))
        status, body = self.call("ana", "POST", "/api/mailboxes/connect", {})
        self.assertEqual(status, 400, body)


class UseTests(GoogleCase):
    def setUp(self):
        super().setUp()
        self.connect("ana", "ana@gmail.example", "refresh-ana")
        [self.row] = self.stored()

    def token(self):
        with db.session() as conn:
            return gmail.access_token(conn, self.row["id"])

    def test_refreshing_gives_an_access_token_for_the_mailbox(self):
        token = self.token()
        self.assertEqual(self.google.owners[token], "ana@gmail.example")
        refresh_calls = [form for form in self.token_calls() if form.get("grant_type") == "refresh_token"]
        self.assertEqual(refresh_calls, [{"grant_type": "refresh_token", "refresh_token": "refresh-ana",
                                          "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}])
        self.assertEqual(self.mailboxes()[0]["status"], "connected")

    def test_a_grant_google_no_longer_honours_shows_as_reconnect(self):
        self.google.live.clear()
        with self.assertRaises(gmail.Reconnect):
            self.token()
        [m] = self.mailboxes()
        self.assertEqual((m["status"], m["last_error"]), ("reconnect", "Google no longer lets Runway read this mailbox."))
        self.connect("ana", "ana@gmail.example", "refresh-ana-new")
        [m] = self.mailboxes()
        self.assertEqual((m["status"], m["last_error"]), ("connected", None))
        self.assertEqual(len(self.stored()), 1)
        self.assertEqual(self.google.owners[self.token()], "ana@gmail.example")

    def test_google_failing_is_an_error_not_a_reconnect(self):
        self.google.refresh_fails = "unavailable"
        with self.assertRaises(gmail.GmailError) as raised:
            self.token()
        self.assertNotIsInstance(raised.exception, gmail.Reconnect)
        [m] = self.mailboxes()
        self.assertEqual((m["status"], m["last_error"]), ("error", "Google refused to refresh the connection just now."))
        self.google.refresh_fails = None
        self.token()
        self.assertEqual(self.mailboxes()[0]["status"], "connected")

    def test_google_unreachable_is_an_error(self):
        dead = gmail.Hosts(auth="x", token="http://127.0.0.1:9/token", revoke="http://127.0.0.1:9/revoke",
                           api="http://127.0.0.1:9", allow_http=True)
        with mock.patch.object(gmail, "HOSTS", dead), self.assertRaises(gmail.GmailError) as raised:
            self.token()
        self.assertNotIsInstance(raised.exception, gmail.Reconnect)
        self.assertEqual(self.mailboxes()[0]["last_error"], "Couldn’t reach Google just now.")

    def test_a_key_that_cant_unlock_the_token_shows_as_reconnect(self):
        with db.session() as conn:
            conn.execute(update(Mailbox).values(token="enc:v1:not-a-token-this-key-made"))
        with self.assertRaises(gmail.Reconnect):
            self.token()
        self.assertEqual(self.mailboxes()[0]["status"], "reconnect")
        self.assertEqual(self.token_calls()[1:], [])

    def test_disconnecting_revokes_at_google_and_deletes(self):
        status, body = self.call("ana", "DELETE", f"/api/mailboxes/{self.row['id']}")
        self.assertEqual((status, body), (200, {"ok": True, "revoked": True}))
        self.assertEqual(self.google.revoked, ["refresh-ana"])
        self.assertEqual((self.stored(), self.mailboxes()), ([], []))

    def test_anyone_in_the_household_can_disconnect_it(self):
        status, body = self.call("ben", "DELETE", f"/api/mailboxes/{self.row['id']}")
        self.assertEqual((status, body), (200, {"ok": True, "revoked": True}))
        self.assertEqual(self.stored(), [])

    def test_a_mailbox_is_deleted_even_when_google_cant_be_told(self):
        self.google.revoke_status = 503
        status, body = self.call("ana", "DELETE", f"/api/mailboxes/{self.row['id']}")
        self.assertEqual((status, body), (200, {"ok": True, "revoked": False}))
        self.assertEqual((self.stored(), self.google.revoked), ([], []))

    def test_a_mailbox_is_deleted_even_when_google_cant_be_reached(self):
        dead = gmail.Hosts(auth="x", token="http://127.0.0.1:9/token", revoke="http://127.0.0.1:9/revoke",
                           api="http://127.0.0.1:9", allow_http=True)
        with mock.patch.object(gmail, "HOSTS", dead):
            status, body = self.call("ana", "DELETE", f"/api/mailboxes/{self.row['id']}")
        self.assertEqual((status, body), (200, {"ok": True, "revoked": False}))
        self.assertEqual(self.stored(), [])

    def test_a_token_google_already_dropped_is_disconnected_all_the_same(self):
        self.google.live.clear()
        status, body = self.call("ana", "DELETE", f"/api/mailboxes/{self.row['id']}")
        self.assertEqual((status, body), (200, {"ok": True, "revoked": True}))
        self.assertEqual(self.stored(), [])

    def test_a_token_the_key_cant_unlock_is_deleted_and_says_it_wasnt_revoked(self):
        with db.session() as conn:
            conn.execute(update(Mailbox).values(token="enc:v1:not-a-token-this-key-made"))
        status, body = self.call("ana", "DELETE", f"/api/mailboxes/{self.row['id']}")
        self.assertEqual((status, body), (200, {"ok": True, "revoked": False}))
        self.assertEqual((self.stored(), self.google.revoked), ([], []))

    def test_an_id_that_isnt_a_mailbox_is_not_found(self):
        for bad in ("abc", "1%20OR%201", "99999999999999999999", "-1", str(self.row["id"] + 1000)):
            with self.subTest(bad=bad):
                self.assertEqual(self.call("ana", "DELETE", f"/api/mailboxes/{bad}")[0], 404)
        self.assertEqual(len(self.stored()), 1)
        self.assertEqual(self.google.revoked, [])


class LapsedTests(GoogleCase):
    """A mailbox lasts as long as the person who connected it may sign in, as their sessions do (oidc.access_lapsed)."""
    def setUp(self):
        super().setUp()
        self.connect("ana", "ana@gmail.example", "refresh-ana")
        self.connect("ben", "ben@gmail.example", "refresh-ben")
        self.ids = {r["address"]: r["id"] for r in self.stored()}

    def test_it_is_kept_as_the_connectors(self):
        self.assertEqual([(r["address"], r["owner_sub"], r["owner_email"]) for r in self.stored()],
                         [("ana@gmail.example", "sub-ana", "ana@example.com"),
                          ("ben@gmail.example", "sub-ben", "ben@example.com")])

    def test_taken_off_the_allow_list_their_mailbox_ends(self):
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "ben@example.com"}):
            self.assertEqual([m["address"] for m in self.mailboxes("ben")], ["ben@gmail.example"])
        self.assertEqual([r["address"] for r in self.stored()], ["ben@gmail.example"])
        self.assertEqual(self.google.revoked, ["refresh-ana"])

    def test_let_in_by_group_their_mailbox_ends_once_they_havent_signed_in_for_the_session_days(self):
        with db.session() as conn:
            oidc.remember_user(conn, "sub-ana", "ana@example.com", "Ana", when=time.time() - 15 * 86400)
            oidc.remember_user(conn, "sub-ben", "ben@example.com", "Ben", when=time.time() - 13 * 86400)
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_GROUPS": "household", "RUNWAY_SESSION_DAYS": "14"}):
            self.assertEqual([m["address"] for m in self.mailboxes("ben")], ["ben@gmail.example"])
        self.assertEqual(self.google.revoked, ["refresh-ana"])

    def test_a_lapsed_mailbox_gets_no_access_token_and_ends(self):
        asked = len(self.token_calls())
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "ben@example.com"}), db.session() as conn:
            with self.assertRaises(gmail.Lapsed):
                gmail.access_token(conn, self.ids["ana@gmail.example"])
            self.assertEqual(self.google.owners[gmail.access_token(conn, self.ids["ben@gmail.example"])], "ben@gmail.example")
        refreshed = [form["refresh_token"] for form in self.token_calls()[asked:]]
        self.assertEqual(refreshed, ["refresh-ben"])
        self.assertEqual([r["address"] for r in self.stored()], ["ben@gmail.example"])
        self.assertEqual(self.google.revoked, ["refresh-ana"])

    def test_connecting_a_mailbox_again_makes_it_the_new_connectors(self):
        self.connect("ben", "ana@gmail.example", "refresh-ana-by-ben")
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "ben@example.com"}):
            self.assertEqual([m["address"] for m in self.mailboxes("ben")], ["ana@gmail.example", "ben@gmail.example"])
        self.assertEqual(self.google.revoked, [])

    def test_while_they_may_sign_in_nothing_ends(self):
        self.assertEqual(len(self.mailboxes("ben")), 2)
        with db.session() as conn:
            self.assertEqual(gmail.end_lapsed(conn), 0)
        self.assertEqual((len(self.stored()), self.google.revoked), (2, []))


class ReconnectTests(GoogleCase):
    """Settings says which mailbox needs connecting again: one Runway's key can't unlock as soon as it's listed, and one
    Google stopped honouring once the daily check has asked. Listing never asks Google."""
    OTHER_KEY = "another-machine-key-abcdefghijklmnopqrstuv"

    def setUp(self):
        super().setUp()
        self.connect("ana", "ana@gmail.example", "refresh-ana")
        with db.session() as conn:
            db.set_setting(conn, sk.GMAIL_LAST_CHECK, None)

    def daily_check(self, now=None):
        sync.check_mailboxes(now)

    def test_a_backup_restored_under_another_key_says_reconnect(self):
        with db.session() as conn:
            raw = backup.dump(conn)
        with mock.patch.dict(os.environ, {"RUNWAY_SECRET_KEY": self.OTHER_KEY}):
            with db.session() as conn:
                backup.restore(conn, backup.load(raw))
            asked = len(self.google.calls)
            status, body = self.call("ana", "GET", "/api/mailboxes")
        self.assertEqual(status, 200)
        [m] = body["mailboxes"]
        self.assertEqual((m["address"], m["status"], m["last_error"]),
                         ("ana@gmail.example", "reconnect", "Runway can’t unlock the saved connection with its current key."))
        self.assertEqual((body["has_secret"], body["configured"]), (False, False))   # its client secret is unreadable too
        self.assertEqual(self.google.calls[asked:], [])
        self.assertEqual(self.mailboxes()[0]["status"], "connected")   # under the key it was saved with, it reads again

    def test_a_grant_revoked_at_google_says_reconnect_after_the_daily_check(self):
        self.google.live.discard("refresh-ana")
        asked = len(self.google.calls)
        self.assertEqual(self.mailboxes()[0]["status"], "connected")   # listing doesn't ask Google
        self.assertEqual(self.google.calls[asked:], [])
        self.daily_check()
        [m] = self.mailboxes()
        self.assertEqual((m["status"], m["last_error"]), ("reconnect", "Google no longer lets Runway read this mailbox."))
        self.connect("ana", "ana@gmail.example", "refresh-ana-again")
        self.assertEqual(self.mailboxes()[0]["status"], "connected")

    def test_the_daily_check_asks_google_once_a_day(self):
        self.daily_check(datetime(2026, 12, 14, 9, 0))
        self.daily_check(datetime(2026, 12, 14, 18, 0))
        self.daily_check(datetime(2026, 12, 15, 6, 0))   # before the next DAILY_SYNC_HOUR
        refreshed = [f for f in self.token_calls() if f.get("grant_type") == "refresh_token"]
        self.assertEqual(len(refreshed), 1)
        self.daily_check(datetime(2026, 12, 15, sync.DAILY_SYNC_HOUR, 1))
        self.assertEqual(len([f for f in self.token_calls() if f.get("grant_type") == "refresh_token"]), 2)

    def test_google_failing_or_asking_to_slow_down_changes_nothing(self):
        dead = gmail.Hosts(auth="x", token="http://127.0.0.1:9/token", revoke="http://127.0.0.1:9/revoke",
                           api="http://127.0.0.1:9", allow_http=True)
        for why in ("unavailable", "slow_down", "unreachable"):
            with self.subTest(why=why):
                with db.session() as conn:
                    db.set_setting(conn, sk.GMAIL_LAST_CHECK, None)
                self.google.refresh_fails = None if why == "unreachable" else why
                with mock.patch.object(gmail, "HOSTS", dead) if why == "unreachable" else contextlib.nullcontext():
                    self.daily_check()
                [m] = self.mailboxes()
                self.assertEqual((m["status"], m["last_error"]), ("connected", None))

    def test_a_mailbox_a_check_found_failing_is_connected_again_by_the_next(self):
        with db.session() as conn:
            conn.execute(update(Mailbox).values(status="error", last_error="Couldn’t reach Google just now."))
        self.daily_check()
        self.assertEqual(self.mailboxes()[0]["status"], "connected")


class RedirectTests(GoogleCase):
    """Google answers where it's asked: a redirect would carry the client secret, a refresh token or an access token to
    wherever it points, so none is followed."""
    def setUp(self):
        super().setUp()
        self.elsewhere = HTTPServer(("127.0.0.1", 0), Elsewhere)
        self.elsewhere.got = []
        threading.Thread(target=self.elsewhere.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.elsewhere.server_close)
        self.addCleanup(self.elsewhere.shutdown)
        self.connect("ana", "ana@gmail.example", "refresh-ana")
        [self.row] = self.stored()
        with db.session() as conn:
            self.access = gmail.access_token(conn, self.row["id"])
        self.google.redirect_to = f"http://127.0.0.1:{self.elsewhere.server_port}"

    def test_connecting_doesnt_follow_one_from_the_token_address(self):
        self.assertEqual(self.connect("ben", "ben@gmail.example", "refresh-ben"), "/?gmail=failed" + BACK)
        self.assertEqual([r["address"] for r in self.stored()], ["ana@gmail.example"])
        self.assertEqual(self.elsewhere.got, [])

    def test_refreshing_doesnt_follow_one_from_the_token_address(self):
        with db.session() as conn, self.assertRaises(gmail.GmailError) as raised:
            gmail.access_token(conn, self.row["id"])
        self.assertNotIsInstance(raised.exception, gmail.Reconnect)
        self.assertEqual(self.elsewhere.got, [])

    def test_reading_doesnt_follow_one_from_the_gmail_api(self):
        for read in (lambda: gmail.search(self.access, "from:shop.example"), lambda: gmail.fetch(self.access, "m1")):
            with self.assertRaises(gmail.GmailError):
                read()
        self.assertEqual(self.elsewhere.got, [])
        self.assertGreater(len(self.google.reads), 0)


class ReadingTests(GoogleCase):
    def setUp(self):
        super().setUp()
        self.connect("ana", "ana@gmail.example", "refresh-ana")
        [row] = self.stored()
        with db.session() as conn:
            self.access = gmail.access_token(conn, row["id"])
        sleep = mock.patch.object(gmail.time, "sleep")
        self.slept = sleep.start()
        self.addCleanup(sleep.stop)

    def test_a_search_reads_every_page(self):
        self.google.pages = [["m1", "m2"], ["m3"], []]
        self.assertEqual(gmail.search(self.access, "from:shop.example receipt"), ["m1", "m2", "m3"])
        listed = [q for path, q in self.google.reads if path.endswith("/messages")]
        self.assertEqual([q.get("pageToken") for q in listed], [None, "1", "2"])
        self.assertEqual({q["q"] for q in listed}, {"from:shop.example receipt"})

    def test_the_newest_few_take_one_request(self):
        self.google.pages = [["m1", "m2", "m3", "m4"], ["m5"]]
        self.assertEqual(gmail.newest(self.access, '"54.97" fernhill', 3), ["m1", "m2", "m3"])
        listed = [q for path, q in self.google.reads if path.endswith("/messages")]
        self.assertEqual(listed, [{"q": '"54.97" fernhill', "maxResults": "3"}])

    def test_a_message_is_fetched_whole(self):
        self.google.messages["m/1"] = "UmVjZWlwdA"
        self.assertEqual(gmail.fetch(self.access, "m/1"), {"id": "m/1", "raw": "UmVjZWlwdA"})
        [(path, q)] = [r for r in self.google.reads if "/messages/" in r[0]]
        self.assertEqual((path, q), ("/gmail/v1/users/me/messages/m%2F1", {"format": "raw"}))

    def test_a_message_that_is_gone_says_so_at_once(self):
        with self.assertRaises(gmail.MessageGone):
            gmail.fetch(self.access, "gone")
        self.assertEqual(len([r for r in self.google.reads if r[0].endswith("/gone")]), 1)

    def test_being_asked_to_slow_down_waits_then_gives_up(self):
        self.google.api_status = 429
        with self.assertRaises(gmail.RateLimited) as raised:
            gmail.fetch(self.access, "m1")
        self.assertEqual(self.slept.call_count, gmail.RATE_ATTEMPTS - 1)
        self.assertNotIn("CANARY", str(raised.exception))

    def test_google_failing_is_tried_again_then_an_error(self):
        self.google.api_status = 500
        with self.assertRaises(gmail.GmailError) as raised:
            gmail.search(self.access, "receipt")
        self.assertEqual(len(self.google.reads) - 1, gmail.FETCH_ATTEMPTS)   # (the profile, when it connected)
        self.assertNotIn("CANARY", str(raised.exception))


class NothingLeaksTests(GoogleCase):
    CANARIES = ("CANARY-CODE-7Q2X", "CANARY-REFRESH-TOKEN-4M8")

    def database_text(self) -> str:
        with db.session() as conn:
            return json.dumps([db.rows(conn.execute(select(t))) for t in (Mailbox, MailboxPending, Setting)], default=str)

    def test_no_token_or_code_reaches_the_log_the_database_or_an_answer(self):
        out, said = io.StringIO(), []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            said.append(self.connect(refresh="CANARY-REFRESH-TOKEN-4M8", code="CANARY-CODE-7Q2X"))
            [row] = self.stored()
            with db.session() as conn:
                access = gmail.access_token(conn, row["id"])
            self.google.live.clear()
            with db.session() as conn, self.assertRaises(gmail.Reconnect) as raised:
                gmail.access_token(conn, row["id"])
            said.append(str(raised.exception))
            said.append(self.connect(refresh="CANARY-REFRESH-TOKEN-4M8", code="CANARY-CODE-7Q2X-B"))
            said.append(self.connect(refresh="CANARY-REFRESH-TOKEN-4M8", code="CANARY-CODE-7Q2X-C", challenge="wrong"))
            said.append(self.connect(refresh="CANARY-REFRESH-TOKEN-4M8-X", code="CANARY-CODE-7Q2X-D",
                                     scope="https://mail.google.com/"))
            said.append(json.dumps(self.call("ana", "GET", "/api/mailboxes")))
            database = self.database_text()
            said.append(json.dumps(self.call("ana", "DELETE", f"/api/mailboxes/{row['id']}")))
        self.assertTrue(access)
        for canary in self.CANARIES:
            self.assertNotIn(canary, out.getvalue())
            self.assertNotIn(canary, database)
            self.assertNotIn(canary, json.dumps(said))
        self.assertNotIn(access, out.getvalue() + database + json.dumps(said))


class LocalTests(ServerCase):
    """Without sign-in, and without RUNWAY_PUBLIC_URL: the address you're using decides where Google sends you back."""
    unset = ("OIDC_ISSUER", "RUNWAY_PUBLIC_URL")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.google = start_google(cls)

    def setUp(self):
        with db.session() as conn:
            conn.execute(MailboxPending.__table__.delete())
            set_client(conn)

    def started(self, origin):
        status, started = self.req("POST", "/api/mailboxes/connect", {"origin": origin} if origin else {})
        self.assertEqual(status, 200, started)
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(started["url"]).query))

    def test_google_returns_to_the_address_youre_using(self):
        self.assertEqual(self.started(self.base)["redirect_uri"], self.base + "/api/mailboxes/callback")
        with db.session() as conn:
            self.assertEqual(conn.execute(select(MailboxPending.started_by)).scalars(), ["local"])
        self.assertIsNone(self.req("GET", "/api/mailboxes")[1]["redirect_uri"])

    def test_an_address_runway_doesnt_answer_to_isnt_used(self):
        self.assertEqual(self.started("https://elsewhere.example")["redirect_uri"],
                         "http://localhost:8765/api/mailboxes/callback")
        self.assertEqual(self.started(None)["redirect_uri"], "http://localhost:8765/api/mailboxes/callback")

    def test_without_sign_in_anyone_here_can_finish_what_they_started(self):
        q = self.started(self.base)
        self.google.reset()
        self.google.emails["refresh-local"] = "home@gmail.example"
        self.google.grants["code-local"] = {"challenge": q["code_challenge"], "refresh": "refresh-local", "scope": SCOPE,
                                            "redirect_uri": q["redirect_uri"]}
        status, headers, _ = fetch(self.base, "GET", "/api/mailboxes/callback?" + urllib.parse.urlencode(
            {"code": "code-local", "state": q["state"]}), follow=False)
        self.assertEqual((status, headers["Location"]), (302, "/?gmail=connected" + BACK))
        [m] = self.req("GET", "/api/mailboxes")[1]["mailboxes"]
        self.assertEqual(m["address"], "home@gmail.example")
        with db.session() as conn:
            self.assertEqual(conn.execute(select(Mailbox.owner_sub, Mailbox.owner_email)).fetchone(), (None, None))
        self.assertEqual(self.req("DELETE", f"/api/mailboxes/{m['id']}")[1], {"ok": True, "revoked": True})

    def test_without_sign_in_nothing_ends(self):
        self.google.reset()
        with db.session() as conn:
            conn.execute(Mailbox.__table__.delete())
            for address, owner in (("home@gmail.example", None), ("was-signed-in@gmail.example", "sub-gone")):
                self.google.emails[f"refresh-{address}"] = address
                self.google.live.add(f"refresh-{address}")
                gmail.keep(conn, address, f"refresh-{address}", 1.0, owner, owner and "gone@example.com")
        self.assertEqual([m["address"] for m in self.req("GET", "/api/mailboxes")[1]["mailboxes"]],
                         ["home@gmail.example", "was-signed-in@gmail.example"])
        with db.session() as conn:
            self.assertEqual(gmail.end_lapsed(conn), 0)
            for m in gmail.listing(conn):
                self.assertEqual(self.google.owners[gmail.access_token(conn, m["id"])], m["address"])
        self.assertEqual(self.google.revoked, [])


class ProviderTests(DbCase):
    def setUp(self):
        super().setUp()
        set_client(self.c)

    def test_unfinished_connections_are_pruned_and_bounded(self):
        for i in range(3):
            gmail.start(self.c, "sub-a", "https://r.example/api/mailboxes/callback", now=1000.0 + i)
        gmail.start(self.c, "sub-a", "https://r.example/api/mailboxes/callback", now=1000.0 + gmail.PENDING_TTL + 1.5)
        self.assertEqual(len(self.c.execute(select(MailboxPending.state)).fetchall()), 2)
        with mock.patch.object(gmail, "MAX_PENDING", 3):
            for i in range(6):
                gmail.start(self.c, "sub-a", "https://r.example/api/mailboxes/callback", now=5000.0 + i)
        self.assertEqual(len(self.c.execute(select(MailboxPending.state)).fetchall()), 3)

    def test_finishing_late_is_refused_and_uses_the_connection_up(self):
        url = gmail.start(self.c, "sub-a", "https://r.example/cb", now=1000.0)
        state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))["state"]
        with self.assertRaises(gmail.Refused):
            gmail.finish(self.c, "sub-a", {"code": "c", "state": state}, now=1000.0 + gmail.PENDING_TTL + 1)
        self.assertEqual(self.c.execute(select(MailboxPending.state)).fetchall(), [])
        self.assertEqual(self.c.execute(select(Mailbox.id)).fetchall(), [])

    def test_not_configured(self):
        db.set_setting(self.c, sk.GOOGLE_CLIENT_SECRET, None)
        self.assertFalse(gmail.configured(self.c))
        with self.assertRaises(gmail.NotConfigured):
            gmail.start(self.c, "sub-a", "https://r.example/cb")

    def test_a_mailbox_that_isnt_there_cant_be_used_or_disconnected(self):
        with self.assertRaises(gmail.GmailError):
            gmail.access_token(self.c, 12345)
        with self.assertRaises(KeyError):
            gmail.disconnect(self.c, 12345)

    def test_encrypting_what_is_stored_covers_the_tokens(self):
        self.c.execute(insert(Mailbox).values(address="a@gmail.example", token="refresh-in-the-clear", status="connected",
                                              created=1.0))
        self.c.execute(insert(Mailbox).values(address="b@gmail.example", token="enc:v1:not-a-token-this-key-made",
                                              status="connected", created=1.0))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(secretbox.encrypt_stored(self.c), 1)
        self.assertIn("Gmail mailbox", out.getvalue())
        token = self.c.execute(select(Mailbox.token).where(Mailbox.address == "a@gmail.example")).scalar()
        self.assertTrue(token.startswith(secretbox.PREFIX))
        self.assertEqual(secretbox.decrypt(token), "refresh-in-the-clear")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(secretbox.encrypt_stored(self.c), 0)

    def test_with_sign_in_one_connected_without_it_has_no_owner_and_never_ends(self):
        gmail.keep(self.c, "home@gmail.example", "refresh-home", 1.0)
        gmail.keep(self.c, "gone@gmail.example", "refresh-gone", 1.0, "sub-gone", "gone@example.com")
        with mock.patch.dict(os.environ, {"OIDC_ISSUER": "https://idp.example.com", "OIDC_CLIENT_ID": "runway",
                                          "OIDC_ALLOWED_EMAILS": "someone@example.com"}), \
                mock.patch.object(gmail, "_revoke", return_value=True) as revoke, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(gmail.end_lapsed(self.c, now=2.0), 1)
        self.assertIn("Disconnected 1 Gmail mailbox(es) whose connector can no longer sign in.", out.getvalue())
        self.assertNotIn("gone@", out.getvalue())
        self.assertEqual([m["address"] for m in gmail.listing(self.c)], ["home@gmail.example"])
        revoke.assert_called_once_with("refresh-gone")

    def test_an_address_is_connected_once(self):
        self.c.execute(insert(Mailbox).values(address="a@gmail.example", token="t", status="connected", created=1.0))
        with self.assertRaises(IntegrityError):
            self.c.execute(insert(Mailbox).values(address="a@gmail.example", token="u", status="connected", created=2.0))


if __name__ == "__main__":
    unittest.main()
