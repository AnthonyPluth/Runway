"""The services' keys set as environment variables (runway/storage/env_keys.py): each is used in place of a saved one, and
falls back to it; one that can't be used is said by its variable's name; no value is ever shown or logged; and the keys
still saved in Runway, with the copies that can go (runway/storage/saved_keys.py, server/api/keys.py)."""
import base64
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
import urllib.error
import urllib.parse
from datetime import date
from unittest import mock

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import insert, select, update

from runway import server, tls
from runway.domain import demo, merchants, storelookup
from runway.providers import carta, finnhub, gmail, plaid, plaidapi, realie, simplefin
from runway.server import mcp_access, sync
from runway.server.api import connections, investments, keys, state
from runway.server.common import ApiError
from runway.storage import backup, db, env_keys, saved_keys, secretbox
from runway.storage import settings_keys as sk
from runway.storage.models import Asset, Merchant, PlaidItem, Setting
from tests.shared import TODAY, DbCase, ServerCase, fetch, use_keys


def maps_key() -> str:
    """A made-up Apple Maps private key, as the .p8 file has it."""
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def unsupported_key() -> str:
    """A private key on prime192v2, a curve cryptography doesn't have: it raises UnsupportedAlgorithm, not a ValueError. Made
    by naming that curve in place of P-256, whose name (an OID) is as long."""
    der = base64.b64decode("".join(maps_key().splitlines()[1:-1]))
    p256, prime192v2 = bytes.fromhex("06082a8648ce3d030107"), bytes.fromhex("06082a8648ce3d030102")
    return base64.b64encode(der.replace(p256, prime192v2)).decode()


PEM, OTHER_PEM = maps_key(), maps_key()
OTHER_KEY = "another-machines-key-abcdefghijklmnopqrstuvwxyz"
# Every variable: (what it's set to here, another value saved in the database).
VALUES = {
    "SIMPLEFIN_ACCESS_URL": ("https://canary-user:canary-pass@bridge.example/simplefin", "https://u:p@old.example/simplefin"),
    "PLAID_CLIENT_ID": ("canary-plaid-client", "old-plaid-client"),
    "PLAID_SECRET": ("canary-plaid-secret", "old-plaid-secret"),
    "PLAID_ENV": ("sandbox", "production"),
    "REALIE_API_KEY": ("canary-realie-key", "old-realie-key"),
    "FINNHUB_API_KEY": ("canary-finnhub-key", "old-finnhub-key"),
    "LOGODEV_TOKEN": ("pk_canary_logodev", "pk_old_logodev"),
    "LOGODEV_SECRET": ("sk_canary_logodev", "sk_old_logodev"),
    "GOOGLE_CLIENT_ID": ("canary-google-client.example", "old-google-client.example"),
    "GOOGLE_CLIENT_SECRET": ("canary-google-secret", "old-google-secret"),
    "MAPKIT_TEAM_ID": ("CANARYTEAM", "A1B2C3D4E5"),
    "MAPKIT_KEY_ID": ("CANARYKEY1", "F6G7H8I9J0"),
    "MAPKIT_PRIVATE_KEY": (PEM, OTHER_PEM),
    "CARTA_CLIENT_ID": ("canary-carta-client", "old-carta-client"),
    "CARTA_CLIENT_SECRET": ("canary-carta-secret", "old-carta-secret"),
}
ALL_SET = {name: value for name, (value, _) in VALUES.items()}
# What must never be seen: every value, and the private key's own lines.
CANARIES = [v for k, v in ALL_SET.items() if k not in ("PLAID_ENV", "MAPKIT_PRIVATE_KEY")] + ["canary-user", "canary-pass",
                                                                                              *PEM.splitlines()[1:-1]]


class EnvCase(DbCase):
    def setUp(self):
        super().setUp()
        use_keys(self)   # what a test sets in os.environ goes when it ends

    def save(self, *names, **values):
        """Save these keys (their VALUES' saved ones), as when they were typed into Settings."""
        for name in names:
            db.set_setting(self.c, name.lower(), VALUES[name][1])
        for name, value in values.items():
            db.set_setting(self.c, name.lower(), value)

    def rows(self):
        """The service keys' rows, as they're stored."""
        return dict(self.c.execute(select(Setting.key, Setting.value).where(Setting.key.in_(sk.ENV_KEYS))).fetchall())


class EachVariable(EnvCase):
    """Every name in settings_keys.ENV_KEYS. One added there needs a row in VALUES, and so is checked here too."""

    def test_the_list(self):
        self.assertEqual(sorted(map(env_keys.variable, sk.ENV_KEYS)), sorted(VALUES))
        self.assertEqual(sorted(VALUES), [
            "CARTA_CLIENT_ID", "CARTA_CLIENT_SECRET", "FINNHUB_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "LOGODEV_SECRET",
            "LOGODEV_TOKEN", "MAPKIT_KEY_ID", "MAPKIT_PRIVATE_KEY", "MAPKIT_TEAM_ID", "PLAID_CLIENT_ID", "PLAID_ENV", "PLAID_SECRET",
            "REALIE_API_KEY", "SIMPLEFIN_ACCESS_URL"])
        self.assertEqual(set(sk.ENV_KEYS) - set(sk.SERVICE_KEYS), {sk.PLAID_ENV})   # a choice, not a key: never on the card

    def test_is_used_with_nothing_saved_and_in_place_of_another_saved_key(self):
        for name, (value, saved) in VALUES.items():
            with self.subTest(name=name):
                key = name.lower()
                os.environ[name] = f"  {value}\n"
                self.assertEqual(db.get_setting(self.c, key), value)
                self.save(name)
                self.assertEqual(db.get_setting(self.c, key), value)
                self.assertEqual(db.get_settings(self.c, [key, sk.HORIZON_DAYS]), {key: value, sk.HORIZON_DAYS: None})
                del os.environ[name]
                self.assertEqual(db.get_setting(self.c, key), saved)

    def test_an_empty_one_is_one_that_isnt_set(self):
        for name, (_, saved) in VALUES.items():
            for empty in ("", "  \n"):
                with self.subTest(name=name, empty=empty):
                    os.environ[name] = empty
                    self.assertIsNone(env_keys.read(name.lower()))
                    self.assertIsNone(env_keys.problem(name.lower()))
                    self.save(name)
                    self.assertEqual(db.get_setting(self.c, name.lower()), saved)

    def test_each_is_decided_on_its_own(self):
        self.save(*VALUES)
        os.environ["PLAID_SECRET"] = ALL_SET["PLAID_SECRET"]
        self.assertEqual({k: v for k, v in db.get_settings(self.c, sk.ENV_KEYS).items() if v != VALUES[k.upper()][1]},
                         {"plaid_secret": ALL_SET["PLAID_SECRET"]})

    def test_a_saved_key_that_cant_be_read_doesnt_matter_while_its_variable_is_set(self):
        with mock.patch.dict(os.environ, RUNWAY_SECRET_KEY=OTHER_KEY):
            self.save(*VALUES)
        secret = [k for k in sk.ENV_KEYS if k in sk.SECRETS]
        os.environ.update(ALL_SET)
        log = io.StringIO()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            self.assertEqual(db.get_settings(self.c, secret), {k: ALL_SET[k.upper()] for k in secret})
            secretbox.encrypt_stored(self.c)   # as at start
        self.assertEqual(log.getvalue(), "")
        self.assertEqual(backup.unreadable_secrets(self.c), [])
        for name in ALL_SET:
            del os.environ[name]
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            self.assertEqual(set(db.get_settings(self.c, secret).values()), {None})
        self.assertEqual(sorted(backup.unreadable_secrets(self.c)), sorted(secret))

    def test_starting_leaves_the_saved_keys_as_they_were(self):
        self.save(*VALUES)
        self.c.commit()
        before = self.rows()
        self.assertEqual(len(before), len(VALUES))
        for env in ({}, ALL_SET):
            with self.subTest(set=bool(env)), mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
                env_keys.log_start()
                db.init(self.path)
                self.assertEqual(self.rows(), before)

    def test_a_restored_backup_lists_as_unreadable_only_the_keys_no_variable_sets(self):
        with mock.patch.dict(os.environ, RUNWAY_SECRET_KEY=OTHER_KEY):
            self.save("REALIE_API_KEY", "FINNHUB_API_KEY")
        self.assertEqual(backup.unreadable_secrets(self.c), [sk.FINNHUB_API_KEY, sk.REALIE_API_KEY])
        os.environ["REALIE_API_KEY"] = ALL_SET["REALIE_API_KEY"]
        self.assertEqual(backup.unreadable_secrets(self.c), [sk.FINNHUB_API_KEY])


class Reply(io.BytesIO):
    headers: dict = {}


class InUse(EnvCase):
    """The services get the variable's key where they use it, whatever is saved."""

    def setUp(self):
        super().setUp()
        self.save(*VALUES)
        os.environ.update(ALL_SET)
        self.asked = []

    def answer(self, req, **_):
        """A service's answer to any request, which it keeps."""
        self.asked.append(req)
        reply = Reply(b'{"link_token": "link-1"}')
        reply.headers = {"Content-Type": "application/json"}
        return reply

    def test_plaid(self):
        with mock.patch.object(tls, "urlopen", self.answer):
            plaid.link_token(self.c)
        [req] = self.asked
        self.assertEqual(req.host, "sandbox.plaid.com")
        sent = req.data.decode() + json.dumps(dict(req.header_items()))
        self.assertIn("canary-plaid-client", sent)
        self.assertIn("canary-plaid-secret", sent)

    def test_realie(self):
        with mock.patch.object(tls, "urlopen", self.answer), self.assertRaises(realie.RealieError):   # (no such home)
            realie.value_estimate(self.c, "1 Sample St, Springfield, IL 62701", TODAY)
        self.assertEqual(self.asked[0].get_header("Authorization"), "canary-realie-key")

    def test_finnhub(self):
        with mock.patch.object(investments.prices, "quote_stream", side_effect=lambda *_a, **_k: iter(())) as stream:
            with contextlib.suppress(AttributeError):   # (a plain iterator has no close)
                list(investments.api_quote_stream(self.c, {}, {}).stream)
        self.assertIs(stream.call_args.kwargs["live"], finnhub.feed)
        self.assertEqual(stream.call_args.kwargs["live_key"], "canary-finnhub-key")

    def test_logo_dev(self):
        with mock.patch.object(tls, "urlopen", self.answer):
            merchants.search(self.c, "Target")
        self.assertEqual(self.asked[0].get_header("Authorization"), "Bearer sk_canary_logodev")
        merchants.site_logos(self.c, ["target.com"])
        urls = []
        merchants.fetch_logos(self.c, opener=lambda req: urls.append(req.full_url) or self.answer(req))
        self.assertIn("token=pk_canary_logodev&", urls[0])

    def test_google(self):
        self.assertEqual(gmail.credentials(self.c), ("canary-google-client.example", "canary-google-secret"))

    def test_carta(self):
        query = urllib.parse.urlsplit(carta.authorize_url(self.c, "https://runway.example.com/carta/callback")).query
        self.assertEqual(dict(urllib.parse.parse_qsl(query))["client_id"], "canary-carta-client")

    def test_apple_maps(self):
        import jwt
        storelookup.switch(self.c, True)
        token = storelookup.token(self.c, "https://runway.example.com")
        self.assertEqual(jwt.get_unverified_header(token)["kid"], "CANARYKEY1")
        public = serialization.load_pem_private_key(PEM.encode(), None).public_key()
        self.assertEqual(jwt.decode(token, public, algorithms=["ES256"], options={"verify_aud": False})["iss"], "CANARYTEAM")

    def test_simplefin(self):
        self.c.commit()
        with mock.patch.object(simplefin, "sync", side_effect=simplefin.SimpleFinError("stop here")) as asked, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), contextlib.suppress(ApiError):
            sync.run_sync()
        self.assertEqual(asked.call_args.args[1], "https://canary-user:canary-pass@bridge.example/simplefin")


class Checked(EnvCase):
    """Apple's three and PLAID_ENV are checked as Settings checked them: one that isn't right is never used."""
    WRONG = {"MAPKIT_TEAM_ID": "canary-1", "MAPKIT_KEY_ID": "canary-2", "MAPKIT_PRIVATE_KEY": "canary-3", "PLAID_ENV": "canary-4"}

    def test_one_that_isnt_right_is_never_used_and_its_variable_is_named(self):
        for name, value in self.WRONG.items():
            with self.subTest(name=name):
                key = name.lower()
                os.environ[name] = value
                self.assertIsNone(db.get_setting(self.c, key))
                problem = env_keys.problem(key)
                self.assertTrue(problem.startswith(f"{name} isn’t used. "), problem)
                self.assertNotIn("canary", problem)
                self.save(name)
                self.assertEqual(db.get_setting(self.c, key), VALUES[name][1])   # as if it weren't set
                os.environ[name] = VALUES[name][0]                               # put right
                self.assertEqual((db.get_setting(self.c, key), env_keys.problem(key)), (VALUES[name][0], None))

    def test_a_private_key_on_a_curve_that_isnt_supported_is_one_that_isnt_right(self):
        bad = unsupported_key()
        with self.assertRaises(UnsupportedAlgorithm):
            serialization.load_der_private_key(base64.b64decode(bad), password=None)
        os.environ["MAPKIT_PRIVATE_KEY"] = bad
        self.assertIsNone(db.get_setting(self.c, sk.MAPKIT_PRIVATE_KEY))
        self.assertTrue(env_keys.problem(sk.MAPKIT_PRIVATE_KEY).startswith("MAPKIT_PRIVATE_KEY isn’t used. "))
        self.assertNotIn(bad, env_keys.problem(sk.MAPKIT_PRIVATE_KEY))
        self.assertIsNotNone(state.api_state(self.c, {}, {}))

    def test_a_plaid_environment_saved_before_is_used_until_its_variable_is_set(self):
        self.save(PLAID_ENV="sandbox")
        os.environ.update(PLAID_CLIENT_ID="live-client", PLAID_SECRET="live-secret")
        self.assertEqual(plaidapi.base_url(self.c), plaidapi.HOSTS["sandbox"])
        st = connections.api_plaid_status(self.c, {}, {})
        self.assertEqual((st["configured"], st["env"]), (True, "sandbox"))   # what the Plaid row says it from
        os.environ["PLAID_ENV"] = "production"
        self.assertEqual(plaidapi.base_url(self.c), plaidapi.HOSTS["production"])
        self.assertEqual(connections.api_plaid_status(self.c, {}, {})["env"], "production")

    def test_settings_and_connections_say_so(self):
        os.environ.update(self.WRONG)
        now = storelookup.status(self.c)
        self.assertEqual((now["ready"], now["missing"]), (False, []))
        self.assertEqual([p.split(" ")[0] for p in now["problems"]], ["MAPKIT_TEAM_ID", "MAPKIT_KEY_ID", "MAPKIT_PRIVATE_KEY"])
        st = connections.api_plaid_status(self.c, {}, {})
        self.assertEqual((st["env"], st["env_problem"]), ("production", "PLAID_ENV isn’t used. It must be production or sandbox."))
        self.assertEqual(plaidapi.base_url(self.c), plaidapi.HOSTS["production"])
        self.assertNotIn("canary", json.dumps([now, st]))

    def test_the_forms_settings_took(self):
        os.environ.update(MAPKIT_TEAM_ID=" a1b2c 3d4e5 ", MAPKIT_PRIVATE_KEY=PEM.replace("\n", " "), PLAID_ENV="Sandbox")
        self.assertEqual(db.get_setting(self.c, sk.MAPKIT_TEAM_ID), "A1B2C3D4E5")
        self.assertEqual(db.get_setting(self.c, sk.MAPKIT_PRIVATE_KEY), PEM)
        os.environ["MAPKIT_PRIVATE_KEY"] = "".join(PEM.splitlines()[1:-1])   # one line, as an .env file can hold it
        self.assertEqual(db.get_setting(self.c, sk.MAPKIT_PRIVATE_KEY), PEM)


class AtStart(EnvCase):
    def lines(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            env_keys.log_start()
        return out.getvalue().splitlines()

    def test_the_log_counts_the_variables_in_use(self):
        self.assertEqual(self.lines(), ["Service keys set as environment variables: 0"])
        os.environ.update(ALL_SET, FINNHUB_API_KEY="", CARTA_CLIENT_ID=" ")
        self.assertEqual(self.lines(), ["Service keys set as environment variables: 13"])

    def test_one_that_cant_be_used_is_named_and_not_counted(self):
        os.environ.update(ALL_SET, MAPKIT_TEAM_ID="canary")
        count, warning = self.lines()
        self.assertEqual(count, "Service keys set as environment variables: 14")
        self.assertTrue(warning.startswith("Warning: MAPKIT_TEAM_ID isn’t used."), warning)
        self.assertNotIn("canary", warning)

    def test_a_key_on_a_curve_that_isnt_supported_doesnt_stop_the_start(self):
        os.environ["MAPKIT_PRIVATE_KEY"] = unsupported_key()
        count, warning = self.lines()
        self.assertEqual(count, "Service keys set as environment variables: 0")
        self.assertTrue(warning.startswith("Warning: MAPKIT_PRIVATE_KEY isn’t used."), warning)

    def test_a_real_start_says_it(self):
        """run.py itself, up to where it can't listen: the port is one this test holds."""
        import socket
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))
            held.listen()
            env = {**os.environ, **ALL_SET, "RUNWAY_DATA": os.path.dirname(self.path) or ".", "PYTHONUNBUFFERED": "1"}
            env.pop("DATABASE_URL", None)
            done = subprocess.run([sys.executable, "run.py", "--host", "127.0.0.1", "--port", str(held.getsockname()[1]), "--no-sync"],
                                  env=env, cwd=db.ROOT, capture_output=True, text=True, timeout=120)
        said = done.stdout + done.stderr
        self.assertIn("Service keys set as environment variables: 15", said)
        for canary in CANARIES:
            self.assertNotIn(canary, said)


class Card(EnvCase):
    """What Settings › Services says of the keys still saved in Runway, and removing the copies."""

    def summary(self):
        return saved_keys.summary(self.c)

    def test_nothing_saved_or_only_variables_is_no_card(self):
        nothing = {"copies": 0, "different": 0, "only_here": []}
        self.assertEqual(self.summary(), nothing)
        os.environ.update(ALL_SET)
        self.assertEqual(self.summary(), nothing)
        self.save(PLAID_ENV="sandbox", HORIZON_DAYS="45")   # neither is one of the fourteen keys
        self.assertEqual(self.summary(), nothing)

    def test_counts_the_copies_and_the_ones_that_differ_and_names_the_rest(self):
        self.save("PLAID_CLIENT_ID", "PLAID_SECRET", "REALIE_API_KEY", "FINNHUB_API_KEY", "MAPKIT_PRIVATE_KEY")
        self.assertEqual(self.summary(), {"copies": 0, "different": 0, "only_here": [
            "Apple Maps private key", "Finnhub API key", "Plaid client ID", "Plaid secret", "Realie API key"]})
        os.environ.update(PLAID_CLIENT_ID=" old-plaid-client ", PLAID_SECRET=ALL_SET["PLAID_SECRET"],
                          MAPKIT_PRIVATE_KEY=OTHER_PEM.replace("\n", " "))
        self.assertEqual(self.summary(), {"copies": 3, "different": 1, "only_here": ["Finnhub API key", "Realie API key"]})

    def test_the_key_simplefins_setup_token_gave_counts_only_once_its_variable_is_set(self):
        self.save("SIMPLEFIN_ACCESS_URL")
        self.assertEqual(self.summary(), {"copies": 0, "different": 0, "only_here": []})
        os.environ["SIMPLEFIN_ACCESS_URL"] = ALL_SET["SIMPLEFIN_ACCESS_URL"]
        self.assertEqual(self.summary(), {"copies": 1, "different": 1, "only_here": []})

    def test_a_copy_that_cant_be_read_counts_as_different_and_can_go(self):
        with mock.patch.dict(os.environ, RUNWAY_SECRET_KEY=OTHER_KEY):
            self.save("PLAID_SECRET")
        self.assertEqual(self.summary(), {"copies": 0, "different": 0, "only_here": []})   # Runway doesn't use it
        os.environ["PLAID_SECRET"] = VALUES["PLAID_SECRET"][1]
        self.assertEqual(self.summary(), {"copies": 1, "different": 1, "only_here": []})
        self.assertEqual(saved_keys.remove_copies(self.c), 1)
        self.assertEqual(self.rows(), {})

    def test_an_unusable_variable_makes_no_copy(self):
        self.save("MAPKIT_TEAM_ID")
        os.environ["MAPKIT_TEAM_ID"] = "canary"
        self.assertEqual(self.summary(), {"copies": 0, "different": 0, "only_here": ["Apple Maps Team ID"]})
        self.assertEqual(saved_keys.remove_copies(self.c), 0)
        self.assertEqual(self.rows(), {"mapkit_team_id": "A1B2C3D4E5"})

    def test_removing_deletes_only_the_rows_a_variable_also_sets(self):
        self.save(*VALUES, HORIZON_DAYS="45")
        carta.set_env(self.c, "playground")
        os.environ.update({k: ALL_SET[k] for k in ("PLAID_CLIENT_ID", "PLAID_SECRET", "PLAID_ENV", "GOOGLE_CLIENT_ID")})
        before = self.rows()
        self.assertEqual(keys.api_keys_remove(self.c, {}, {}), {"removed": 3})
        self.assertEqual(self.rows(), {k: v for k, v in before.items() if k not in ("plaid_client_id", "plaid_secret", "google_client_id")})
        self.assertEqual((db.get_setting(self.c, sk.HORIZON_DAYS), carta.settings(self.c)["env"]), ("45", "playground"))
        self.assertEqual(self.summary()["copies"], 0)
        self.assertEqual(keys.api_keys_remove(self.c, {}, {}), {"removed": 0})

    def test_reading_the_card_changes_nothing(self):
        self.save(*VALUES)
        os.environ.update(ALL_SET)
        before = self.rows()
        reply = keys.api_keys(self.c, {}, {})
        self.assertEqual((reply["copies"], reply["different"], reply["only_here"]), (14, 14, []))
        self.assertEqual(self.rows(), before)

    def test_assistants_never_reach_it(self):
        for path in ("/api/settings/keys", "/api/settings/keys/remove"):
            self.assertTrue(mcp_access.blocked(path))
            self.assertIn(path, [p for _m, p, _ in server.ROUTES])


class Failing(EnvCase):
    """The services whose key is refused, or that keep failing: said until they work again."""

    def failing(self):
        return keys.api_keys(self.c, {}, {})["failing"]

    def look_up(self, answer):
        with mock.patch.object(tls, "urlopen", side_effect=answer), contextlib.suppress(realie.RealieError):
            realie.value_estimate(self.c, "1 Sample St, Springfield, IL 62701", TODAY)

    @staticmethod
    def http(code, body=b"{}"):
        return urllib.error.HTTPError("https://app.realie.ai/x", code, "no", {}, io.BytesIO(body))

    def test_realie_until_a_lookup_works(self):
        os.environ["REALIE_API_KEY"] = "canary-realie-key"
        self.assertEqual(self.failing(), {"realie": None, "finnhub": None, "logodev": None, "logodev_name": None})
        self.look_up(self.http(401))
        self.assertEqual(self.failing()["realie"], "Realie didn't accept the API key. Check REALIE_API_KEY.")
        self.c.rollback()   # it's kept even when the refresh that failed is undone
        self.assertIsNotNone(self.failing()["realie"])
        self.look_up(self.http(404))   # Realie answered: it doesn't know the home, which says nothing about the key
        self.assertIsNone(self.failing()["realie"])
        self.look_up(self.http(500, b'{"message": "no canary-realie-key here"}'))
        self.assertEqual(self.failing()["realie"], "Realie error (no … here)")
        os.environ["REALIE_API_KEY"] = "another-key"   # that was about the old key
        self.assertIsNone(self.failing()["realie"])

    def test_realie_a_key_that_cant_be_sent_is_never_quoted(self):
        os.environ["REALIE_API_KEY"] = "canary\nkey"
        with mock.patch.object(tls, "urlopen") as asked:
            self.look_up(None)
        self.assertEqual(self.failing()["realie"], "REALIE_API_KEY isn't a Realie API key.")
        asked.assert_not_called()

    def test_logo_dev_only_while_its_key_is_set(self):
        db.set_setting(self.c, sk.LOGODEV_LAST_ERROR, "HTTP 401")
        db.set_setting(self.c, sk.LOGODEV_LAST_ERROR_NAME, "HTTP 403")
        self.assertEqual((self.failing()["logodev"], self.failing()["logodev_name"]), (None, None))
        os.environ["LOGODEV_TOKEN"] = ALL_SET["LOGODEV_TOKEN"]
        self.assertEqual((self.failing()["logodev"], self.failing()["logodev_name"]), ("HTTP 401", "HTTP 403"))


class Mark(EnvCase):
    """What the database keeps to notice that a Realie or Logo.dev key changed: nothing to check a guess of the key with."""
    KEY = "canary-realie-key"

    def test_takes_runways_secret_to_make(self):
        made = secretbox.mark(self.KEY)
        self.assertEqual((secretbox.mark(self.KEY), secretbox.mark(None), secretbox.mark("")), (made, "", ""))
        self.assertNotEqual(secretbox.mark("another-key"), made)
        self.assertFalse(hashlib.sha256(self.KEY.encode()).hexdigest().startswith(made))
        with mock.patch.dict(os.environ, RUNWAY_SECRET_KEY=OTHER_KEY):
            self.assertNotEqual(secretbox.mark(self.KEY), made)
        with mock.patch.dict(os.environ, RUNWAY_SECRET_KEY=""):   # secret.key instead
            from_file = secretbox.mark(self.KEY)
            self.assertEqual(secretbox.mark(self.KEY), from_file)
        self.assertNotEqual(from_file, made)

    def test_whats_saved_isnt_the_keys_own_hash(self):
        os.environ.update(REALIE_API_KEY=self.KEY, LOGODEV_TOKEN=ALL_SET["LOGODEV_TOKEN"], LOGODEV_SECRET=ALL_SET["LOGODEV_SECRET"])
        realie._remember(self.c, self.KEY, "it failed")
        merchants._new_keys(self.c)
        saved = str(db.get_settings(self.c, (sk.REALIE_LAST_ERROR, sk.LOGODEV_KEYS)))
        for key in (self.KEY, ALL_SET["LOGODEV_TOKEN"], ALL_SET["LOGODEV_SECRET"]):
            self.assertIn(secretbox.mark(key), saved)
            self.assertNotIn(hashlib.sha256(key.encode()).hexdigest()[:16], saved)

    def test_under_a_new_secret_key_an_old_error_is_forgotten_and_logos_are_looked_up_once_more(self):
        os.environ.update(REALIE_API_KEY=self.KEY, LOGODEV_TOKEN=ALL_SET["LOGODEV_TOKEN"])
        realie._remember(self.c, self.KEY, "it failed")
        merchants._new_keys(self.c)
        self.c.execute(insert(Merchant).values(id="site:a.example", logo_url="", logo=None, logo_checked="2026-01-01"))

        def checked():
            return self.c.execute(select(Merchant.logo_checked).where(Merchant.id == "site:a.example")).scalar()
        merchants._new_keys(self.c)
        self.assertEqual((realie.last_error(self.c), checked()), ("it failed", "2026-01-01"))
        os.environ["RUNWAY_SECRET_KEY"] = OTHER_KEY
        self.assertIsNone(realie.last_error(self.c))
        merchants._new_keys(self.c)
        self.assertIsNone(checked())
        self.c.execute(update(Merchant).values(logo_checked="2026-02-02"))
        merchants._new_keys(self.c)                             # once: the mark is the new secret's now
        self.assertEqual(checked(), "2026-02-02")


class SetupToken(EnvCase):
    def test_isnt_exchanged_while_simplefins_variable_is_set(self):
        with mock.patch.object(simplefin, "claim_setup_token", return_value="https://u:p@new.example/simplefin") as claim, \
                mock.patch.object(simplefin, "check_address"), \
                mock.patch.object(simplefin, "fetch_accounts", return_value={"accounts": []}):
            os.environ["SIMPLEFIN_ACCESS_URL"] = ALL_SET["SIMPLEFIN_ACCESS_URL"]
            with self.assertRaises(ApiError) as e:
                connections.api_connect(self.c, {}, {"token": "a-setup-token"})
            claim.assert_not_called()
            self.assertEqual(e.exception.status, 409)
            self.assertIn("SIMPLEFIN_ACCESS_URL", str(e.exception))
            self.assertEqual(self.rows(), {})
            self.assertTrue(state.api_state(self.c, {}, {})["simplefin_from_env"])
            del os.environ["SIMPLEFIN_ACCESS_URL"]
            connections.api_connect(self.c, {}, {"token": "a-setup-token"})
            claim.assert_called_once()
        self.assertEqual(db.get_setting(self.c, sk.SIMPLEFIN_ACCESS_URL), "https://u:p@new.example/simplefin")
        self.assertFalse(state.api_state(self.c, {}, {})["simplefin_from_env"])


class NeverShown(ServerCase):
    """Every value a canary: none in /api/state, in any other reply, in an error or in the log, with every request to a
    service failing in a way that repeats what it was sent."""
    env = {**ALL_SET, "SIMPLEFIN_ACCESS_URL": "https://canary-user:canary-pass@127.0.0.1:9/simplefin"}
    unset = ("RUNWAY_PUBLIC_URL", "OIDC_ISSUER")
    # What ends in a stream, or is a download that holds the settings encrypted.
    LEFT_OUT = ("/api/investments/stream",)

    def setUp(self):
        with db.session() as conn:
            demo.seed(conn, date.today())
            demo.seed_investments(conn, date.today())
            conn.execute(insert(Asset).values(name="Sample House", kind="home", value=1, address="1 Sample St, Springfield, IL 62701",
                                              auto_update=1))
            self.home = conn.execute(select(Asset.id).where(Asset.name == "Sample House")).scalar()
            conn.execute(insert(PlaidItem).values(item_id="canary-item", access_token=secretbox.encrypt("access-sandbox-1"),
                                                  institution_name="Sample Bank", products="transactions", env="sandbox"))
            storelookup.switch(conn, True)

    def test_no_value_in_any_reply_error_or_the_log(self):
        def refuse(req, *a, **k):
            url = req if isinstance(req, str) else req.full_url
            sent = "" if isinstance(req, str) else f"{dict(req.header_items())} {(req.data or b'').decode(errors='replace')}"
            if len(asked) % 2:
                raise urllib.error.URLError(f"refused: {url}")
            asked.append(url)
            raise urllib.error.HTTPError(url, 400, "no", {}, io.BytesIO(json.dumps(
                {"error_code": "INVALID", "error_message": sent, "error": sent, "message": sent}).encode()))
        asked: list[str] = []
        log, seen = io.StringIO(), {}
        gets = sorted({p for m, p, _ in server.ROUTES if m == "GET" and "{" not in p and p not in self.LEFT_OUT})
        posts = [("/api/sync", {}), ("/api/investments/sync", {}), (f"/api/assets/{self.home}/refresh", {}),
                 ("/api/plaid/link_token", {"kind": "bank"}), ("/api/connect", {"token": "aHR0cHM6Ly94"}), ("/api/carta/sync", {}),
                 ("/api/merchants/logo", {"name": "Target", "website": "target.com"}), ("/api/settings/keys/remove", {})]
        with mock.patch.object(tls, "urlopen", side_effect=refuse), contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            for path in gets:
                seen[f"GET {path}"] = fetch(self.base, "GET", path, headers={"X-Runway": "1"}, follow=False)
            for path, body in posts:
                asked.clear()
                seen[f"POST {path}"] = fetch(self.base, "POST", path, json.dumps(body).encode(),
                                             {"X-Runway": "1", "Content-Type": "application/json"}, follow=False)
                self.assertNotEqual(seen[f"POST {path}"][0], 404, path)
            env_keys.log_start()
        self.assertGreater(len(gets), 40)
        self.assertEqual(seen["GET /api/state"][0], 200)
        self.assertEqual({k for k, v in seen.items() if v[0] == 404}, {"GET /api/plaid/oauth_resume"})   # (nothing to resume)
        for what, (_status, headers, body) in {**seen, "the log": (0, {}, log.getvalue().encode())}.items():
            text = body.decode(errors="replace") + json.dumps(dict(headers))
            for canary in CANARIES:
                self.assertNotIn(canary, text, what)
                self.assertNotIn(canary, text.replace("\\n", "\n"), what)


if __name__ == "__main__":
    unittest.main()
