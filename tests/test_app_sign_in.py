"""Signing in to Runway for iPhone: the built-in OAuth client (mcp_oauth.APP_CLIENT), its "app" scope and resource, and
POST /auth/app-session, which trades the app's access token for a web session tied to its grant, against a real Runway
with sign-in (runway/server/handler.py). Each class runs on a database of its own (ServerCase's own_database)."""
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import unittest
import urllib.parse
from http.server import HTTPServer
from unittest import mock

from sqlalchemy import func, insert, select, update

from runway import oidc
from runway.server import handler, mcp_access, mcp_oauth
from runway.storage import db
from runway.storage.models import AppLock, AuthSession, OAuthClient, OAuthGrant, OAuthToken, User
from tests import test_mcp_oauth_http as base
from tests.shared import tag
from tests.test_server import Provider

APP = {"client_id": mcp_oauth.APP_CLIENT, "redirect_uris": [mcp_oauth.APP_REDIRECT]}
APP_HEADERS = {"X-Runway": "1"}


class AppServer(base.OAuthServer):
    """A real Runway with sign-in (the test provider), RUNWAY_PUBLIC_URL its own address, and someone signed in."""

    @classmethod
    def setUpClass(cls):
        cls.idp = HTTPServer(("127.0.0.1", 0), Provider)
        threading.Thread(target=cls.idp.serve_forever, daemon=True).start()
        cls.env = {"OIDC_CLIENT_ID": "runway", "OIDC_CLIENT_SECRET": "s3cret", "OIDC_ALLOWED_EMAILS": "me@example.com"}
        super().setUpClass()
        os.environ["OIDC_ISSUER"] = f"http://127.0.0.1:{cls.idp.server_port}"
        os.environ["RUNWAY_PUBLIC_URL"] = cls.base
        oidc._discovery.clear()
        oidc._jwks.clear()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.idp.shutdown()
        cls.idp.server_close()
        oidc._discovery.clear()
        oidc._jwks.clear()

    def setUp(self):
        super().setUp()
        self.clients.append(mcp_oauth.APP_CLIENT)   # forgotten after each test, made again when next asked for
        self.session = self.sign_in_as("me@example.com")
        self.app_resource = self.base + "/app"

    def sign_in_as(self, email):
        """A browser's Runway session for `email`, signed in through the test provider."""
        login = self.http("GET", "/auth/login?next=/")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(login.location).query))
        code = "c-" + tag()
        Provider.issued[code] = {"nonce": q["nonce"], "challenge": q["code_challenge"], "email": email}
        done = self.http("GET", f"/auth/callback?code={code}&state={q['state']}", cookies={"runway_login": login.cookie("runway_login").value})
        self.browser_cookie = done.headers.get_all("Set-Cookie")
        return {"runway_session": done.cookie("runway_session").value}

    def app_page(self, **over):
        return self.authorize(APP, cookies=self.session, resource=self.app_resource, scope="app", **over)

    def app_tokens(self):
        page = self.app_page()
        self.assertEqual(page.status, 200, page.body)
        back = self.answer(page)
        self.assertEqual(back.status, 302, back.body)
        self.assertTrue(back.location.startswith(mcp_oauth.APP_REDIRECT + "?"), back.location)
        self.assertTrue(back.query()["code"].startswith("rwo_"))
        r = self.exchange(APP, back.query()["code"])
        self.assertEqual(r.status, 200, r.body)
        return r.json

    def app_session(self, token, headers=APP_HEADERS, method="POST"):
        return self.http(method, "/auth/app-session", b"" if method == "POST" else None,
                         {**({"Authorization": f"Bearer {token}"} if token else {}), **headers})

    def minted(self):
        """The app's tokens, and the web session it got with them (as a cookie)."""
        t = self.app_tokens()
        r = self.app_session(t["access_token"])
        self.assertEqual(r.status, 200, r.body)
        return t, {"runway_session": r.json["value"]}

    def refresh(self, refresh_token, **over):
        return self.form("/oauth/token", {"grant_type": "refresh_token", "refresh_token": refresh_token,
                                          "client_id": mcp_oauth.APP_CLIENT, **over})

    def state(self, cookie):
        return self.http("GET", "/api/state", cookies=cookie)

    def app_grant(self, column=OAuthGrant.id):
        return self.mine(select(column).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT).order_by(OAuthGrant.id.desc()))

    def app_sessions(self):
        with db.session() as conn:
            return conn.execute(select(func.count()).select_from(AuthSession).where(AuthSession.grant_id.is_not(None))).scalar()


class SignInFlowTests(AppServer):

    def test_the_unauthenticated_check_says_this_runway_has_sign_in(self):
        r = self.http("GET", "/api/state")
        self.assertEqual(r.status, 401)
        self.assertEqual(r.json["login"], "/auth/login")

    def test_the_metadata_is_the_assistants_and_doesnt_offer_the_app_scope(self):
        r = self.http("GET", "/.well-known/oauth-authorization-server")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json, mcp_oauth.authorization_server_metadata(self.base))
        self.assertNotIn("app", r.json["scopes_supported"])
        self.assertEqual(r.json["authorization_endpoint"], self.base + "/oauth/authorize")

    def test_the_app_signs_in_with_pkce_and_gets_tokens_for_the_app_resource(self):
        page = self.app_page()
        self.assertEqual(page.status, 200)
        self.assertIn(b"<title>Runway for iPhone wants to sign in as you", page.body)
        self.assertIn(b"signed in as <b>me@example.com</b>", page.body)
        self.assertIn(b"Only allow this if you just started signing in from the Runway app", page.body)
        for box in (b'name="churning"', b'name="categorize"', b'name="write"'):   # nothing to opt in to
            self.assertNotIn(box, page.body)
        self.assertIn("form-action 'self' runway:;", page.headers["Content-Security-Policy"])
        t = self.app_tokens()
        self.assertEqual((t["scope"], t["token_type"], t["expires_in"]), ("app", "Bearer", mcp_oauth.ACCESS_TTL))
        self.assertTrue(t["access_token"].startswith("rwa_"))
        self.assertTrue(t["refresh_token"].startswith("rwr_"))
        with db.session() as conn:
            grant = conn.execute(select(OAuthGrant).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT)).fetchone()
            client = conn.execute(select(OAuthClient).where(OAuthClient.id == mcp_oauth.APP_CLIENT)).fetchone()
        self.assertEqual((grant["scope"], grant["resource"], grant["sub"], grant["email"]),
                         ("app", self.app_resource, "user-1", "me@example.com"))
        self.assertEqual((client["name"], client["redirect_uris"], client["auth_method"], client["secret_hash"]),
                         ("Runway for iPhone", '["runway://auth"]', "none", None))

    def test_the_scope_is_app_or_nothing(self):
        for scope in ("read", "app read", "write", "churning:write", ""):
            r = self.authorize(APP, cookies=self.session, resource=self.app_resource, scope=scope)
            self.assertEqual(r.status, 302, scope)
            self.assertTrue(r.location.startswith(mcp_oauth.APP_REDIRECT + "?"))
            self.assertEqual(r.query()["error"], "invalid_scope", scope)
        self.assertEqual(self.authorize(APP, cookies=self.session, resource=self.app_resource, scope=None).status, 200)
        self.assertEqual(self.authorize(APP, cookies=self.session, resource=None, scope="app").status, 200)

    def test_pkce_s256_is_required(self):
        for over in ({"code_challenge_method": None}, {"code_challenge_method": "plain"}, {"code_challenge": None},
                     {"code_challenge": "short"}):
            r = self.app_page(**over)
            self.assertEqual(r.status, 302, over)
            self.assertEqual(r.query()["error"], "invalid_request", over)
        back = self.answer(self.app_page())
        code = back.query()["code"]
        r = self.exchange(APP, code, code_verifier=None)
        self.assertEqual((r.status, r.json["error"]), (400, "invalid_request"))
        r = self.exchange(APP, code, code_verifier="wrong-" + "y" * 40)
        self.assertEqual((r.status, r.json["error"]), (400, "invalid_grant"))

    def test_a_deny_goes_back_to_the_app(self):
        back = self.answer(self.app_page(), decision="deny")
        self.assertEqual(back.status, 302)
        self.assertTrue(back.location.startswith(mcp_oauth.APP_REDIRECT + "?"))
        self.assertEqual(back.query()["error"], "access_denied")

    def test_the_redirect_is_runway_auth_exactly(self):
        for wrong in ("runway://auth/", "runway://other", "runway://auth?x=1", "https://example.com/callback",
                      "http://127.0.0.1:5000/callback"):
            r = self.authorize({**APP, "redirect_uris": [wrong]}, cookies=self.session, resource=self.app_resource)
            self.assertEqual(r.status, 400, wrong)   # shown here, never sent anywhere
        r = self.exchange({**APP, "redirect_uris": ["runway://other"]}, self.answer(self.app_page()).query()["code"])
        self.assertEqual((r.status, r.json["error"]), (400, "invalid_grant"))

    def test_the_resource_is_the_apps_not_the_mcp_endpoint(self):
        r = self.authorize(APP, cookies=self.session, resource=self.resource, scope="app")
        self.assertEqual((r.status, r.query()["error"]), (302, "invalid_target"))
        r = self.exchange(APP, self.answer(self.app_page()).query()["code"], resource=self.resource)
        self.assertEqual((r.status, r.json["error"]), (400, "invalid_target"))
        c = self.client()
        r = self.authorize(c, cookies=self.session, resource=self.app_resource)
        self.assertEqual((r.status, r.query()["error"]), (302, "invalid_target"))

    def test_no_other_app_can_have_the_app_scope_or_redirect(self):
        c = self.client()
        r = self.authorize(c, cookies=self.session, scope="app")
        self.assertEqual((r.status, r.query()["error"]), (302, "invalid_scope"))
        self.assertTrue(r.location.startswith(base.CALLBACK))
        r = self.authorize(c, cookies=self.session, scope="read app")
        self.assertEqual((r.status, r.query()["error"]), (302, "invalid_scope"))
        self.assertEqual(self.authorize({**c, "redirect_uris": [mcp_oauth.APP_REDIRECT]}, cookies=self.session).status, 400)
        self.assertEqual(self.register(redirect_uris=[mcp_oauth.APP_REDIRECT]).status, 400)
        self.assertEqual(self.register(redirect_uris=["myapp://callback"]).status, 400)   # custom schemes stay refused
        self.assertEqual(self.register(scope="app").status, 400)

    def test_registering_cant_take_or_change_the_apps_client(self):
        self.app_tokens()   # the built-in client is there
        r = self.register(client_id=mcp_oauth.APP_CLIENT, client_name="Runway  for IPHONE", token_endpoint_auth_method="client_secret_post")
        self.assertEqual((r.status, r.json["error"]), (400, "invalid_client_metadata"))   # nor borrow its name
        r = self.register(client_id=mcp_oauth.APP_CLIENT, token_endpoint_auth_method="client_secret_post")
        self.assertEqual(r.status, 201)
        self.assertNotEqual(r.json["client_id"], mcp_oauth.APP_CLIENT)
        with db.session() as conn:
            client = conn.execute(select(OAuthClient).where(OAuthClient.id == mcp_oauth.APP_CLIENT)).fetchone()
        self.assertEqual((client["redirect_uris"], client["auth_method"], client["kind"]), ('["runway://auth"]', "none", "app"))

    def test_approve_keeps_the_app_scope_to_the_app(self):
        c = self.client()
        with db.session() as conn:
            mcp_oauth.get_client(conn, mcp_oauth.APP_CLIENT)
            params = {"redirect_uri": "x", "code_challenge": base.CHALLENGE, "resource": "r"}
            mcp_oauth.approve(conn, {**params, "client_id": mcp_oauth.APP_CLIENT}, frozenset({"read", "write"}), "u", None)
            mcp_oauth.approve(conn, {**params, "client_id": c["client_id"]}, frozenset({"read", "app"}), "u", None)
            got = dict(conn.execute(select(OAuthGrant.client_id, OAuthGrant.scope)
                                    .where(OAuthGrant.client_id.in_(self.clients))).fetchall())
        self.assertEqual(got, {mcp_oauth.APP_CLIENT: "app", c["client_id"]: "read"})

    def test_housekeeping_keeps_the_built_in_client(self):
        self.app_tokens()
        old = time.time() - 9 * 86400
        with db.session() as conn:
            conn.execute(update(OAuthClient).where(OAuthClient.id == mcp_oauth.APP_CLIENT).values(created=old))
            conn.execute(update(OAuthGrant).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT).values(revoked=old - 60 * 86400))
            mcp_oauth.housekeeping(conn)                                           # its only grant gone, long ago
            self.assertEqual(conn.execute(select(func.count()).select_from(OAuthGrant)
                                          .where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT)).scalar(), 0)
            with mock.patch.object(mcp_oauth, "MAX_UNCONSENTED", 1):   # and the cleanup when an app registers
                other = mcp_oauth.register(conn, {"redirect_uris": [base.CALLBACK]})
        self.clients.append(other["client_id"])
        self.assertEqual(self.mine(select(OAuthClient.id).where(OAuthClient.id == mcp_oauth.APP_CLIENT)), mcp_oauth.APP_CLIENT)


class TokenTests(AppServer):

    def test_the_app_token_doesnt_open_mcp_and_an_assistants_doesnt_open_the_app_session(self):
        t = self.app_tokens()["access_token"]
        with db.session() as conn:
            mcp_access.set_allow_all(conn, True)   # whatever the assistants' switches say
        r = self.rpc(t, "ping")
        self.assertEqual(r.status, 401)
        self.assertIn('error="invalid_token"', r.headers["WWW-Authenticate"])
        assistant = self.tokens(self.client(), scope="read write")["access_token"]
        self.assertEqual(self.rpc(assistant, "ping").status, 200)
        self.assertEqual(self.app_session(assistant).status, 401)
        self.assertEqual(self.app_sessions(), 0)

    def test_refresh_rotates_and_a_reused_refresh_token_ends_the_app(self):
        t, cookie = self.minted()
        r = self.refresh(t["refresh_token"])
        self.assertEqual(r.status, 200, r.body)
        self.assertEqual(r.json["scope"], "app")
        self.assertTrue(r.json["access_token"].startswith("rwa_") and r.json["refresh_token"].startswith("rwr_"))
        s = self.app_session(r.json["access_token"])
        self.assertEqual(s.status, 200)
        cookie = {"runway_session": s.json["value"]}                               # (it replaced the earlier one)
        self.assertEqual(self.state(cookie).status, 200)
        again = self.refresh(t["refresh_token"])                                   # the old one, used again
        self.assertEqual((again.status, again.json["error"]), (400, "invalid_grant"))
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "refresh_reuse")
        self.assertEqual(self.state(cookie).status, 401)                          # its web view is signed out at once
        self.assertEqual(self.app_sessions(), 0)
        self.assertEqual(self.app_session(r.json["access_token"]).status, 401)
        self.assertEqual(self.refresh(r.json["refresh_token"]).status, 400)

    def test_a_refresh_may_name_the_app_scope_and_nothing_else(self):
        t = self.app_tokens()
        r = self.refresh(t["refresh_token"], scope="app", resource=self.app_resource)
        self.assertEqual(r.status, 200, r.body)
        for scope in ("read", "app read", "write"):
            r2 = self.refresh(r.json["refresh_token"], scope=scope)
            self.assertEqual((r2.status, r2.json["error"]), (400, "invalid_scope"), scope)
        r3 = self.refresh(r.json["refresh_token"], resource=self.resource)
        self.assertEqual((r3.status, r3.json["error"]), (400, "invalid_target"))
        assistant = self.client()
        at = self.tokens(assistant)
        r4 = self.form("/oauth/token", {"grant_type": "refresh_token", "refresh_token": at["refresh_token"],
                                        "client_id": assistant["client_id"], "scope": "read app"})
        self.assertEqual((r4.status, r4.json["error"]), (400, "invalid_scope"))
        r5 = self.refresh(at["refresh_token"])                                     # an assistant's, by the app's client
        self.assertEqual((r5.status, r5.json["error"]), (400, "invalid_grant"))

    def test_revoking_at_oauth_revoke_ends_the_app_and_its_web_session(self):
        t, cookie = self.minted()
        r = self.form("/oauth/revoke", {"token": t["refresh_token"], "client_id": mcp_oauth.APP_CLIENT})
        self.assertEqual(r.status, 200)
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "revoked_by_client")
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.app_session(t["access_token"]).status, 401)
        self.assertEqual(self.refresh(t["refresh_token"]).status, 400)


class AppSessionTests(AppServer):

    def test_the_app_gets_a_web_session_like_a_browsers(self):
        t = self.app_tokens()
        r = self.app_session(t["access_token"])
        self.assertEqual(r.status, 200, r.body)
        self.assertEqual(set(r.json), {"name", "value", "max_age", "secure"})
        self.assertEqual((r.json["name"], r.json["max_age"], r.json["secure"]), ("runway_session", 86400, False))
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        # The cookie it also sets is the browser sign-in's, attribute for attribute.
        made = r.headers.get_all("Set-Cookie")
        self.assertEqual(made, [f"runway_session={r.json['value']}; Path=/; Max-Age=86400; HttpOnly; SameSite=Lax"])
        browser = next(c for c in self.browser_cookie if c.startswith("runway_session="))
        self.assertEqual(re.sub(r"=[^;]*;|Max-Age=\d+", "", made[0]), re.sub(r"=[^;]*;|Max-Age=\d+", "", browser))
        cookie = {"runway_session": r.json["value"]}
        s = self.state(cookie)
        self.assertEqual(s.status, 200)
        self.assertEqual(s.json["user"], {"sub": "user-1", "email": "me@example.com", "name": "Alex"})
        with db.session() as conn:
            row = conn.execute(select(AuthSession).where(AuthSession.token_hash == oidc.session_key(r.json["value"]))).fetchone()
        self.assertEqual((row["grant_id"], row["sub"], row["email"], row["id_token"]), (self.app_grant(), "user-1", "me@example.com", None))
        self.assertAlmostEqual(row["expires"] - row["created"], handler.APP_SESSION_SECONDS, delta=1)
        self.assertEqual(self.app_session(t["access_token"]).status, 200)      # each launch asks again: a new session,
        self.assertEqual(self.app_sessions(), 1)                                # which replaces the earlier one

    def test_it_needs_post_the_app_header_and_a_live_app_token(self):
        t = self.app_tokens()["access_token"]
        r = self.app_session(t, headers={})
        self.assertEqual((r.status, r.json["error"]), (403, handler.NO_APP_HEADER))
        r = self.app_session(t, method="GET")
        self.assertEqual((r.status, r.headers["Allow"]), (405, "POST"))
        self.assertEqual(self.app_session(t, headers={**APP_HEADERS, "Origin": "https://evil.example"}).status, 403)
        self.assertEqual(self.app_session(t, headers={**APP_HEADERS, "Sec-Fetch-Site": "cross-site"}).status, 403)
        self.assertEqual(self.app_session(None).status, 401)
        self.assertEqual(self.app_session("rwa_nonsense").status, 401)
        self.assertEqual(self.http("POST", "/auth/app-session", b"", {"Authorization": f"Basic {t}", **APP_HEADERS}).status, 401)
        r = self.http("POST", "/auth/app-session", b"", {**APP_HEADERS}, cookies=self.session)   # a browser's cookie isn't the token
        self.assertEqual(r.status, 401)
        self.assertEqual(self.app_sessions(), 0)

    def test_an_expired_or_revoked_token_gets_no_session(self):
        t = self.app_tokens()
        with db.session() as conn:
            conn.execute(update(OAuthToken).where(OAuthToken.kind == "access").values(expires=time.time() - 1))
        self.assertEqual(self.app_session(t["access_token"]).status, 401)
        fresh = self.refresh(t["refresh_token"]).json["access_token"]
        with db.session() as conn:
            mcp_oauth.revoke_grant(conn, self.app_grant(), "test")
        self.assertEqual(self.app_session(fresh).status, 401)
        self.assertEqual(self.app_sessions(), 0)

    def test_the_session_is_never_renewed_and_ends_at_its_end(self):
        _t, cookie = self.minted()
        near = time.time() + 3 * 86400 - 3600   # where a browser's session would be moved on
        with db.session() as conn:
            conn.execute(update(AuthSession).where(AuthSession.grant_id.is_not(None)).values(expires=near))
        for _ in range(2):
            r = self.state(cookie)
            self.assertEqual(r.status, 200)
            self.assertIsNone(r.headers.get("Set-Cookie"))
        with db.session() as conn:
            self.assertEqual(conn.execute(select(AuthSession.expires).where(AuthSession.grant_id.is_not(None))).scalar(), near)
            conn.execute(update(AuthSession).where(AuthSession.grant_id.is_not(None)).values(expires=time.time() - 1))
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.app_sessions(), 1)   # kept (unusable) until the app's next session replaces it, for its lock

    def test_disconnecting_it_in_settings_ends_the_app_and_its_web_session(self):
        t, cookie = self.minted()
        listed = self.http("GET", "/api/mcp-settings", cookies=self.session).json["connections"]
        app = [c for c in listed if c["client"] == mcp_oauth.APP_NAME]
        self.assertEqual([(c["scope"], c["who"]) for c in app], [(["app"], "me@example.com")])
        r = self.http("POST", f"/api/mcp-settings/connections/{app[0]['id']}/revoke", b"{}",
                      {"Content-Type": "application/json", **APP_HEADERS}, cookies=self.session)
        self.assertEqual(r.status, 200, r.body)
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "revoked_in_settings")
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.app_session(t["access_token"]).status, 401)
        self.assertEqual(self.refresh(t["refresh_token"]).status, 400)
        self.assertEqual(self.state(self.session).status, 200)                   # the browser that did it stays signed in
        self.assertEqual([c for c in self.http("GET", "/api/mcp-settings", cookies=self.session).json["connections"]
                          if c["client"] == mcp_oauth.APP_NAME], [])

    def test_signing_out_in_the_app_signs_the_app_out(self):
        t, cookie = self.minted()
        r = self.http("POST", "/auth/logout", b"", APP_HEADERS, cookies=cookie)
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json, {"redirect": "/auth/signed-out"})
        self.assertIn("runway_session=; Path=/; Max-Age=0", r.headers["Set-Cookie"])
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "signed_out")
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.refresh(t["refresh_token"]).status, 400)
        self.assertEqual(self.state(self.session).status, 200)                   # the browser's sign-in is its own

    def test_signing_out_in_a_browser_leaves_the_app_signed_in(self):
        t, cookie = self.minted()
        self.assertEqual(self.http("POST", "/auth/logout", b"", APP_HEADERS, cookies=self.session).status, 200)
        self.assertEqual(self.state(self.session).status, 401)
        self.assertEqual(self.state(cookie).status, 200)
        self.assertIsNone(self.app_grant(OAuthGrant.revoked))
        self.assertEqual(self.refresh(t["refresh_token"]).status, 200)

    def test_taken_off_the_sign_in_list_ends_the_app(self):
        t, cookie = self.minted()
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "someone-else@example.com"}):
            self.assertEqual(self.app_session(t["access_token"]).status, 401)
            self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "user_removed")
            self.assertEqual(self.state(cookie).status, 401)
            r = self.refresh(t["refresh_token"])
            self.assertEqual((r.status, r.json["error"]), (400, "invalid_grant"))
        self.assertEqual(self.app_sessions(), 0)
        self.assertEqual(self.app_session(t["access_token"]).status, 401)        # back on the list: still ended

    def test_a_session_ends_on_its_own_once_its_approver_is_removed(self):
        _t, cookie = self.minted()
        with mock.patch.dict(os.environ, {"OIDC_ALLOWED_EMAILS": "someone-else@example.com"}):
            self.assertEqual(self.state(cookie).status, 401)                     # the web view, before the app asks again
        self.assertEqual(self.app_sessions(), 0)
        self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "user_removed")   # the grant ends with it ...
        self.assertEqual(self.app_session(_t["access_token"]).status, 401)            # ... so access coming back
        self.assertEqual(self.refresh(_t["refresh_token"]).status, 400)               # doesn't bring the app back

    def test_with_groups_the_session_ends_with_the_last_sign_ins_window(self):
        t = self.app_tokens()
        groups = {"OIDC_ALLOWED_GROUPS": "household", "RUNWAY_SESSION_DAYS": "14"}
        with mock.patch.dict(os.environ, groups):
            with db.session() as conn:
                conn.execute(update(User).where(User.sub == "user-1").values(last_seen=time.time() - 13.75 * 86400))
            r = self.app_session(t["access_token"])
            self.assertEqual(r.status, 200, r.body)
            self.assertLessEqual(r.json["max_age"], 6 * 3600 + 5)                # not past when they'd sign in again
            cookie = {"runway_session": r.json["value"]}
            self.assertEqual(self.state(cookie).status, 200)
            with db.session() as conn:
                conn.execute(update(User).where(User.sub == "user-1").values(last_seen=time.time() - 20 * 86400))
            self.assertEqual(self.state(cookie).status, 401)
            self.assertEqual(self.app_session(t["access_token"]).status, 401)
            self.assertEqual(self.app_grant(OAuthGrant.revoked_reason), "sign_in_lapsed")

    def test_a_leftover_session_of_a_revoked_grant_is_refused(self):
        _t, cookie = self.minted()
        with db.session() as conn:   # a grant marked revoked without its sessions removed (as a crash might leave it)
            conn.execute(update(OAuthGrant).where(OAuthGrant.client_id == mcp_oauth.APP_CLIENT).values(revoked=time.time()))
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.app_sessions(), 0)

    def test_the_app_lock_treats_it_as_a_new_sign_in(self):
        _t, cookie = self.minted()
        r = self.http("GET", "/api/lock", cookies=cookie)
        self.assertEqual(r.status, 200)
        self.assertFalse(r.json["on"])                                           # a new session starts without a lock
        key = oidc.session_key(cookie["runway_session"])
        with db.session() as conn:
            conn.execute(insert(AppLock).values(id="dev_" + tag(), session=key, credential_id="Y3JlZA", public_key="a2V5",
                                                alg=-7, idle=60, created=time.time()))
        r = self.state(cookie)
        self.assertEqual((r.status, r.json.get("locked")), (423, True))         # locked like any session's
        self.assertEqual(self.state(self.session).status, 200)                  # and only that one
        with db.session() as conn:
            mcp_oauth.revoke_grant(conn, self.app_grant(), "test")
            self.assertEqual(conn.execute(select(func.count()).select_from(AppLock).where(AppLock.session == key)).scalar(), 0)

    def test_opening_the_app_again_keeps_its_lock_locked(self):
        t, cookie = self.minted()
        key = oidc.session_key(cookie["runway_session"])
        with db.session() as conn:
            conn.execute(insert(AppLock).values(id="dev_" + tag(), session=key, credential_id="Y3JlZA", public_key="a2V5",
                                                alg=-7, idle=60, created=time.time(), unlocked_until=time.time() + 600))
        self.assertEqual(self.state(cookie).status, 200)                         # unlocked for now
        r = self.app_session(t["access_token"])                                 # the app opened again
        self.assertEqual(r.status, 200, r.body)
        again = {"runway_session": r.json["value"]}
        r = self.state(again)
        self.assertEqual((r.status, r.json.get("locked")), (423, True))         # the lock came along, locked
        self.assertEqual(self.state(cookie).status, 401)                         # and the earlier session is gone
        self.assertEqual(self.app_sessions(), 1)                                 # no pile of them

    def test_the_lock_outlives_the_session_running_out_and_any_tidying(self):
        t, cookie = self.minted()
        key = oidc.session_key(cookie["runway_session"])
        with db.session() as conn:
            conn.execute(insert(AppLock).values(id="dev_" + tag(), session=key, credential_id="Y3JlZA", public_key="a2V5",
                                                alg=-7, idle=60, created=time.time()))
            conn.execute(update(AuthSession).where(AuthSession.token_hash == key).values(expires=time.time() - 1))
        self.assertEqual(self.state(cookie).status, 401)                         # the day is over ...
        with db.session() as conn:
            oidc.logout(conn, None)                                              # ... and a browser's sign-out tidies up
        r = self.app_session(t["access_token"])                                 # the app opens again
        self.assertEqual(r.status, 200, r.body)
        r = self.state({"runway_session": r.json["value"]})
        self.assertEqual((r.status, r.json.get("locked")), (423, True))         # still locked
        self.assertEqual(self.app_sessions(), 1)

    def test_launches_at_once_leave_one_session_and_it_is_locked(self):
        t, cookie = self.minted()
        with db.session() as conn:
            conn.execute(insert(AppLock).values(id="dev_" + tag(), session=oidc.session_key(cookie["runway_session"]),
                                                credential_id="Y3JlZA", public_key="a2V5", alg=-7, idle=60, created=time.time()))
        with ThreadPoolExecutor(6) as pool:
            got = list(pool.map(lambda _: self.app_session(t["access_token"]), range(6)))
        made = [r.json["value"] for r in got if r.status == 200]
        self.assertTrue(made)
        self.assertEqual(self.app_sessions(), 1)                                 # one survives ...
        for value in made:                                                       # ... and none of them opens unlocked
            self.assertIn(self.state({"runway_session": value}).status, (401, 423))

    def test_a_new_app_session_replaces_the_earlier_one(self):
        t, cookie = self.minted()
        r = self.app_session(t["access_token"])
        self.assertEqual(r.status, 200, r.body)
        self.assertEqual(self.state(cookie).status, 401)
        self.assertEqual(self.state({"runway_session": r.json["value"]}).status, 200)
        self.assertEqual(self.state(self.session).status, 200)                  # a browser's own sign-in is untouched
        self.assertEqual(self.app_sessions(), 1)


class WithoutAnIssuer(AppServer):

    def test_no_issuer_no_app_session(self):
        t = self.app_tokens()["access_token"]
        with mock.patch.object(mcp_oauth, "issuer", return_value=None):
            self.assertEqual(self.app_session(t).status, 401)
        self.assertEqual(self.app_sessions(), 0)
        self.assertEqual(self.app_session(t).status, 200)


class WithoutSignIn(base.OAuthServer):
    """No sign-in of Runway's own (OIDC off), with RUNWAY_PUBLIC_URL set: the app just opens Runway."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ["RUNWAY_PUBLIC_URL"] = cls.base

    def setUp(self):
        super().setUp()
        self.clients.append(mcp_oauth.APP_CLIENT)

    def test_the_unauthenticated_check_opens_runway(self):
        self.assertEqual(self.http("GET", "/api/state").status, 200)

    def test_no_app_session_without_sign_in(self):
        page = self.authorize(APP, resource=self.base + "/app", scope="app")
        self.assertEqual(page.status, 400, page.body)
        self.assertIn("opens it without signing in", page.body.decode() if isinstance(page.body, bytes) else page.body)
        self.assertIsNone(page.headers.get("Set-Cookie"))
        s = self.http("POST", "/auth/app-session", b"", {"Authorization": "Bearer rwa_nothing", **APP_HEADERS})
        self.assertEqual(s.status, 401)
        self.assertIsNone(s.headers.get("Set-Cookie"))

if __name__ == "__main__":
    unittest.main()
