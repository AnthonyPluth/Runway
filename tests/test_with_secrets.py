"""The Docker image's entry point (with_secrets.py), run as the container runs it: a process of its own, asking a made-up
Infisical over real connections on this machine. Every run also checks that no made-up secret below reached the log."""
import contextlib
import io
import json
import os
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qsl, urlsplit

import with_secrets
from tests.fakes import certs
from tests.shared import scratch_dir

ROOT = Path(__file__).resolve().parent.parent
CLIENT_ID = "canary-client-id-5581"
CLIENT_VALUE = "canary-client-secret-7720"   # not called a secret: CodeQL takes a name like that for a real one, stored in clear
TOKEN = "canary-access-token-9934"
KEY = "canary-runway-secret-key-0123456789"
DATABASE = "postgresql://runway:canary-password-3307@db:5432/runway"
DATA_FOLDER = "canary-data-folder-6612"   # a path someone set is not for the log either
UNENCRYPTED = "Warning: INFISICAL_DOMAIN starts with http://, so the credential and every secret cross the network unencrypted.\n"
CREDENTIAL = f"INFISICAL_UNIVERSAL_AUTH_CLIENT_ID={CLIENT_ID}\nINFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET={CLIENT_VALUE}\n"
CANARIES = (CLIENT_ID, CLIENT_VALUE, TOKEN, KEY, DATABASE, DATA_FOLDER, "canary-password-3307")

SIGN_IN = "/api/v1/auth/universal-auth/login"
SECRETS = "/api/v4/secrets"

# with_secrets.py with a credential file, a time limit and waits of the test's own, noting every connection, lookup and
# program it starts.
START = """
import sys, with_secrets
contacted = open(sys.argv[4], "a", buffering=1)
def note(event, args):
    if event == "socket.connect":
        contacted.write(f"{args[1][0]}:{args[1][1]}\\n")
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "subprocess.Popen", "os.posix_spawn", "os.system"):
        contacted.write(f"{args[0]}\\n")
sys.addaudithook(note)
with_secrets.CREDENTIAL_FILE = sys.argv[1]
with_secrets.CALL_TIMEOUT = float(sys.argv[2])
with_secrets.FIRST_WAIT = float(sys.argv[3])
with_secrets.main(sys.argv[5:])
"""
APP = "import json, os, sys; print(json.dumps({'env': dict(os.environ), 'pid': os.getpid(), 'args': sys.argv[1:]}))"


class Stub(ThreadingHTTPServer):
    """The made-up Infisical: `asked` holds every request, and `steps` what each path answers in turn (the last one
    repeats). A step can hold its answer back, trickle it, never end it, hang up or send something that isn't HTTP."""
    daemon_threads = True

    def __init__(self, case, port=0, certificate=None):
        super().__init__(("127.0.0.1", port), Answer)
        self.asked = []
        self.steps = {SIGN_IN: [SIGNED_IN], SECRETS: [listed(*NEEDED)]}
        self.ended = threading.Event()
        self.scheme = "https" if certificate else "http"
        if certificate:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(certificate.cert, certificate.key)
            self.socket = context.wrap_socket(self.socket, server_side=True)
        self.address = f"{self.scheme}://{'localhost' if certificate else '127.0.0.1'}:{self.server_port}"
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        for undo in (self.server_close, self.shutdown, self.ended.set):
            case.addCleanup(undo)

    def paths(self):
        return [urlsplit(request["target"]).path for request in list(self.asked)]

    def handle_error(self, request, client_address):   # a client that hung up is part of the tests
        pass


class Answer(BaseHTTPRequestHandler):
    server: Stub

    def log_message(self, *_):
        pass

    def answer(self):
        path = urlsplit(self.path).path
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        before = self.server.paths().count(path)
        self.server.asked.append({"method": self.command, "target": self.path, "headers": dict(self.headers.items()), "body": body})
        steps = self.server.steps.get(path, [{"status": 404}])
        step = steps[min(before, len(steps) - 1)]
        self.server.ended.wait(step.get("hold", 0))
        if step.get("hang_up"):
            return
        body = step.get("body", b"")
        head = [f"HTTP/1.1 {step.get('status', 200)} Whatever", *(f"{name}: {value}" for name, value in step.get("headers", {}).items())]
        if "length" in step or not step.get("endless"):
            head.append(f"Content-Length: {step.get('length', len(body))}")
        raw = step.get("raw") or ("\r\n".join([*head, "Connection: close"]) + "\r\n\r\n").encode() + body
        self.close_connection = True
        try:
            if "trickle" in step:
                for byte in raw:
                    self.wfile.write(bytes([byte]))
                    if self.server.ended.wait(step["trickle"]):
                        return
            else:
                self.wfile.write(raw)
            while step.get("endless") and not self.server.ended.is_set():
                self.wfile.write(b" " * 65536)
        except OSError:
            pass

    do_GET = answer
    do_POST = answer
    do_CONNECT = answer   # as a proxy that refuses the tunnel: no step has a path like that


def answered(body, status=200, **more):
    return {"status": status, "body": body if isinstance(body, bytes) else json.dumps(body).encode(), "headers": {"Content-Type": "application/json"}} | more


def entry(name, value, **more):
    return {"id": "made-up", "workspace": "made-up-project", "environment": "prod", "version": 1, "type": "shared", "secretKey": name, "secretValue": value,
            "secretComment": "", "secretPath": "/", "secretValueHidden": False} | more


def folder(*entries, path="/shared"):
    return {"secretPath": path, "environment": "prod", "folderId": "made-up", "secrets": list(entries)}


def listed(*entries, imports=(), **more):
    return answered({"secrets": list(entries), "imports": list(imports)}, **more)


SIGNED_IN = answered({"accessToken": TOKEN, "expiresIn": 600, "accessTokenMaxTTL": 600, "tokenType": "Bearer"})
WRONG_CREDENTIAL = answered({"statusCode": 401, "message": f"Invalid credentials {CLIENT_VALUE}", "error": "Unauthorized"}, 401)
NOT_FOUND = answered({"statusCode": 404, "message": f"Folder not found {TOKEN}"}, 404)
HANGS_UP = {"hang_up": True}
NEEDED = (entry("DATABASE_URL", DATABASE), entry("RUNWAY_SECRET_KEY", KEY))


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as taken:
        return taken.getsockname()[1]


@contextlib.contextmanager
def nothing_private_printed(case):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        yield
    for canary in CANARIES:
        case.assertNotIn(canary, out.getvalue())


class Container(unittest.TestCase):
    """A container's worth of state: the credential file (not there until a test writes it), the data folder, the
    environment and the Infisical it asks."""

    def setUp(self):
        self.dir = Path(scratch_dir(self))
        self.credential = self.dir / "credential"
        self.contacted = self.dir / "contacted"
        self.data = self.dir / DATA_FOLDER
        self.data.mkdir()
        self.infisical = Stub(self)
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.dir), "LC_ALL": "C.UTF-8", "RUNWAY_DATA": str(self.data),
                    "INFISICAL_DOMAIN": self.infisical.address, "INFISICAL_PROJECT_ID": "made-up-project"}

    def plan(self, sign_in=(SIGNED_IN,), secrets=None):
        self.infisical.asked.clear()
        self.infisical.steps = {SIGN_IN: list(sign_in), SECRETS: list(secrets or [listed(*NEEDED)])}

    def begin(self, *command, timeout=30, wait=0.01, **env):
        args = [sys.executable, "-c", START, str(self.credential), str(timeout), str(wait), str(self.contacted), *(command or (sys.executable, "-c", APP))]
        started = subprocess.Popen(args, cwd=ROOT, env={k: v for k, v in (self.env | env).items() if v is not None},
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(started.communicate)
        self.addCleanup(started.kill)
        return started

    def run_to_the_end(self, *command, **options):
        started = self.begin(*command, **options)
        started.out, started.err = started.communicate(timeout=60)
        for canary in CANARIES:
            self.assertNotIn(canary, started.err)
        return started

    def app(self, **options):
        """What the app saw once it ran, and the log. It must be the process that was started, not a child of it."""
        done = self.run_to_the_end(**options)
        self.assertEqual(done.returncode, 0, done.err)
        seen = json.loads(done.out)
        self.assertEqual(seen["pid"], done.pid)
        return seen, done.err

    def refused(self, says, **options):
        done = self.run_to_the_end(**options)
        self.assertEqual((done.returncode, done.out), (1, ""))
        self.assertIn("Runway didn't start.", done.err)
        self.assertIn(says, done.err)


class WithoutCredentialFileTests(Container):
    def test_the_command_replaces_the_wrapper_with_the_environment_untouched(self):
        env = self.env | {"INFISICAL_TOKEN": "left-alone", "DATABASE_URL": "postgresql://own", "EMPTY": ""}
        seen, err = self.app(INFISICAL_TOKEN="left-alone", DATABASE_URL="postgresql://own", EMPTY="")
        self.assertEqual((seen["env"], err, self.infisical.asked, self.contacted.read_text()), (env, "", [], ""))

    def test_nothing_is_required_of_the_environment(self):
        _, err = self.app(INFISICAL_DOMAIN=None, INFISICAL_PROJECT_ID=None)
        self.assertEqual(err, "")

    def test_nothing_that_could_fail_or_take_time_is_imported_for_it(self):
        look = ("import json, os, sys, with_secrets\nwith_secrets.CREDENTIAL_FILE = sys.argv[1]\n"
                "os.execvpe = lambda *_: print(json.dumps(list(sys.modules)))\ntry: with_secrets.main(['x'])\nexcept Exception: pass")
        done = subprocess.run([sys.executable, "-S", "-c", look, str(self.credential)], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=60)
        imported = set(json.loads(done.stdout.splitlines()[0]))
        self.assertIn("with_secrets", imported)
        self.assertEqual({name for name in imported if name.split(".")[0] in ("runway", "httpx", "ssl", "socket", "http", "urllib")}, set())

    def test_the_commands_own_arguments_and_exit_status_come_through(self):
        done = self.run_to_the_end(sys.executable, "-c", "import sys; print(sys.argv[1:]); sys.exit(7)", "--yes", "a b")
        self.assertEqual((done.returncode, done.out), (7, "['--yes', 'a b']\n"))

    def test_the_command_gets_back_the_signals_python_ignores(self):
        done = self.run_to_the_end("/bin/sh", "-c", "kill -PIPE $$; echo ignored")
        self.assertEqual((done.returncode, done.out), (-signal.SIGPIPE, ""))

    def test_a_command_that_is_not_there_ends_as_in_a_shell(self):
        done = self.run_to_the_end("no-such-command")
        self.assertEqual((done.returncode, done.err), (127, "no-such-command can't be run (No such file or directory).\n"))


class CredentialFileTests(Container):
    def test_a_file_that_cannot_be_used_stops_the_start_without_a_retry(self):
        for name, text, says in (
            ("empty", "", "doesn't hold a usable INFISICAL_UNIVERSAL_AUTH_CLIENT_ID"),
            ("no secret", f"INFISICAL_UNIVERSAL_AUTH_CLIENT_ID={CLIENT_ID}\n", "doesn't hold a usable INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET"),
            ("blank secret", CREDENTIAL + "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=''\n", "doesn't hold a usable INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET"),
            ("not NAME=value", CREDENTIAL + CLIENT_VALUE, "Line 3 of"),
        ):
            with self.subTest(name):
                self.credential.write_text(text)
                self.refused(says)
        self.assertEqual(self.infisical.asked, [])

    def test_a_folder_that_docker_made_for_a_missing_host_file_is_named_as_such(self):
        self.credential.mkdir()
        self.refused("is a folder. Docker makes one when the host file it should mount doesn't exist.")

    def test_a_link_to_nothing_is_not_taken_for_no_file(self):
        self.credential.symlink_to(self.dir / "gone")
        self.refused("is a link to a file that isn't there")

    def test_a_file_the_user_may_not_read_says_which_user(self):
        self.credential.write_bytes(b"\xff\xfe")
        self.refused(f"It must be a text file that UID {os.getuid()} can read.")
        with mock.patch("builtins.open", side_effect=PermissionError), self.assertRaisesRegex(with_secrets.ConfigError, "can't be read"):
            with_secrets.read_credential()

    def test_the_dotenv_forms_people_write(self):
        self.credential.write_bytes(f"\ufeff# the machine identity\r\n\r\nexport INFISICAL_UNIVERSAL_AUTH_CLIENT_ID = '{CLIENT_ID}'\r\n"
                                    f"INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=\"{CLIENT_VALUE}=\"\r\nOTHER=x\r\n".encode())
        with mock.patch.object(with_secrets, "CREDENTIAL_FILE", str(self.credential)):
            self.assertEqual(with_secrets.read_credential(), {"INFISICAL_UNIVERSAL_AUTH_CLIENT_ID": CLIENT_ID,
                                                              "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET": f"{CLIENT_VALUE}="})

    def test_the_address_and_the_project_are_required_with_it(self):
        self.credential.write_text(CREDENTIAL)
        self.refused("INFISICAL_DOMAIN must be set", INFISICAL_DOMAIN=None)
        self.refused("INFISICAL_DOMAIN must be set", INFISICAL_DOMAIN=" ")
        self.refused("INFISICAL_PROJECT_ID must be set", INFISICAL_PROJECT_ID="")
        self.assertEqual(self.infisical.asked, [])

    def test_an_address_that_cannot_be_right_is_refused_before_anything_is_sent(self):
        self.credential.write_text(CREDENTIAL)
        host = f"127.0.0.1:{self.infisical.server_port}"
        self.refused("INFISICAL_DOMAIN must be the full address", INFISICAL_DOMAIN=host)
        for address in ("", host, f"ftp://{host}", f"http://someone:word@{host}", f"http://{host}?a=b", f"http://{host}#a", f"http://{host}\\@x.example.com",
                        "https:///api", "https://a b", "https://infisical.example.com:port", "https://infisical.example.com:99999", "https://[::1"):
            with self.subTest(address):
                self.assertIsNone(with_secrets.api_address(address))
        self.assertEqual((self.infisical.asked, self.contacted.read_text()), ([], ""))

    def test_the_address_with_or_without_a_slash_or_api(self):
        for given, used in (
            ("https://infisical.example.com", "https://infisical.example.com/api"),
            ("https://infisical.example.com/", "https://infisical.example.com/api"),
            ("https://infisical.example.com/api", "https://infisical.example.com/api"),
            ("https://infisical.example.com/api/", "https://infisical.example.com/api"),
            ("http://infisical:8080//", "http://infisical:8080/api"),
            ("https://home.example.com/infisical/", "https://home.example.com/infisical/api"),
            ("https://api", "https://api/api"),
            ("http://[fd00::7]:8080", "http://[fd00::7]:8080/api"),
        ):
            with self.subTest(given):
                self.assertEqual(with_secrets.api_address(given), used)


class NormalStartTests(Container):
    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)

    def test_the_app_gets_the_secrets_and_no_credential(self):
        self.plan(secrets=[listed(*NEEDED, entry("OIDC_CLIENT_SECRET", "from Infisical"))])
        seen, err = self.app(OIDC_CLIENT_SECRET="from the container", TZ="Europe/Paris", INFISICAL_TOKEN="canary-stray-token",
                             INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET="canary-stray-secret", INFISICAL_UNIVERSAL_AUTH_ACCESS_TOKEN="canary-stray-access")
        self.assertEqual(seen["env"], self.env | {"TZ": "Europe/Paris", "OIDC_CLIENT_SECRET": "from Infisical", "DATABASE_URL": DATABASE,
                                                  "RUNWAY_SECRET_KEY": KEY})
        self.assertEqual(err, f"Getting Runway's secrets from Infisical.\n{UNENCRYPTED}Secrets read from Infisical: 3.\n")

    def test_awkward_values_arrive_as_they_are(self):
        awkward = {"PEM": "-----BEGIN-----\nab+/=\n", "QUOTES": "it's \"$HOME\" `x` \\n", "UNICODE": "’é漢", "EMPTY": "", "SPACES": "  a b  "}
        self.plan(secrets=[listed(*NEEDED, *(entry(*pair) for pair in awkward.items()))])
        seen, _ = self.app()
        self.assertEqual({name: seen["env"][name] for name in awkward}, awkward)

    def test_names_the_container_needs_cannot_come_from_infisical(self):
        kept = ("PATH", "HOME", "PYTHONPATH", "PYTHONSTARTUP", "LD_PRELOAD", "LD_LIBRARY_PATH", "INFISICAL_TOKEN", "INFISICAL_DOMAIN")
        self.plan(secrets=[listed(*NEEDED, *(entry(name, "/hostile") for name in kept))])
        seen, err = self.app()
        self.assertEqual(seen["env"], self.env | {"DATABASE_URL": DATABASE, "RUNWAY_SECRET_KEY": KEY})
        self.assertIn("Ignored 8 more", err)

    def test_exactly_two_requests_are_sent_and_only_to_infisical(self):
        elsewhere = Stub(self)
        self.app(DATABASE_URL="postgresql://canary-not-for-infisical", OIDC_CLIENT_SECRET="canary-not-for-infisical", INFISICAL_TOKEN="canary-stray-token",
                 HTTPS_PROXY=elsewhere.address, ALL_PROXY=elsewhere.address, INFISICAL_API_URL=elsewhere.address)
        always = {"Accept-Encoding": "identity", "Host": f"127.0.0.1:{self.infisical.server_port}", "Accept": "application/json", "User-Agent": "Runway",
                  "Connection": "close"}
        body = {"clientId": CLIENT_ID, "clientSecret": CLIENT_VALUE}
        sign_in, secrets = self.infisical.asked
        self.assertEqual(json.loads(sign_in.pop("body")), body)
        self.assertEqual(sign_in, {"method": "POST", "target": "/api/v1/auth/universal-auth/login",
                                   "headers": always | {"Content-Type": "application/json", "Content-Length": str(len(json.dumps(body)))}})
        self.assertEqual(secrets, {"method": "GET", "headers": always | {"Authorization": f"Bearer {TOKEN}"}, "body": b"",
                                   "target": "/api/v4/secrets?projectId=made-up-project&environment=prod&secretPath=%2F&includeImports=true&recursive=false"
                                             "&expandSecretReferences=true&includePersonalOverrides=false"})
        self.assertEqual(set(self.contacted.read_text().split()), {"127.0.0.1", f"127.0.0.1:{self.infisical.server_port}"})
        self.assertEqual(elsewhere.asked, [])

    def test_another_environment_and_path(self):
        self.app(INFISICAL_ENVIRONMENT="staging", INFISICAL_SECRET_PATH="/runway & more")
        asked = dict(parse_qsl(urlsplit(self.infisical.asked[1]["target"]).query))
        self.assertEqual((asked["environment"], asked["secretPath"]), ("staging", "/runway & more"))

    def test_the_folders_own_secrets_win_then_the_last_import(self):
        self.plan(secrets=[listed(*NEEDED, entry("OWN", "own"), imports=[
            folder(entry("OWN", "first"), entry("BOTH", "first"), entry("FIRST", "first"), entry("RUNWAY_SECRET_KEY", "first", secretValueHidden=True)),
            folder(entry("OWN", "last"), entry("BOTH", "last"), entry("LAST", "last"))])])
        seen, err = self.app()
        self.assertEqual({name: seen["env"].get(name) for name in ("OWN", "BOTH", "FIRST", "LAST", "RUNWAY_SECRET_KEY")},
                         {"OWN": "own", "BOTH": "last", "FIRST": "first", "LAST": "last", "RUNWAY_SECRET_KEY": KEY})
        self.assertIn("Secrets read from Infisical: 6.", err)

    def test_everything_can_come_from_an_import(self):
        self.plan(secrets=[listed(imports=[folder(*NEEDED)])])
        self.assertEqual(self.app()[0]["env"]["DATABASE_URL"], DATABASE)

    def test_https_is_checked_against_the_authorities_the_container_trusts(self):
        made = certs.make(str(self.dir), "localhost")
        secure = Stub(self, certificate=made)
        started = self.begin(wait=60, INFISICAL_DOMAIN=secure.address)
        started.stderr.readline()
        self.assertIn("No usable answer from Infisical to the sign-in.", started.stderr.readline())
        self.assertEqual(secure.asked, [])
        seen, err = self.app(INFISICAL_DOMAIN=secure.address, SSL_CERT_FILE=made.ca)
        self.assertEqual((seen["env"]["DATABASE_URL"], secure.paths()), (DATABASE, [SIGN_IN, SECRETS]))
        self.assertNotIn("Warning", err)

    def test_a_proxy_for_https_is_only_asked_for_a_tunnel(self):
        proxy = Stub(self)
        started = self.begin(wait=60, INFISICAL_DOMAIN="https://infisical.example.com", HTTPS_PROXY=proxy.address)
        started.stderr.readline()
        self.assertIn("No usable answer from Infisical to the sign-in.", started.stderr.readline())
        [asked] = proxy.asked
        self.assertEqual((asked["method"], asked["target"], asked["body"]), ("CONNECT", "infisical.example.com:443", b""))
        for canary in CANARIES:
            self.assertNotIn(canary, str(asked))
        self.assertEqual(set(self.contacted.read_text().split()), {"127.0.0.1", f"127.0.0.1:{proxy.server_port}"})

    def test_a_proxy_for_http_is_used_unless_no_proxy_names_infisical(self):
        """It reads everything, as whoever is between the two containers can (docs: Install with Docker, "https or http")."""
        proxy = Stub(self)
        self.app(HTTP_PROXY=proxy.address)
        self.assertEqual((proxy.paths(), self.infisical.asked), ([SIGN_IN, SECRETS], []))
        self.app(HTTP_PROXY=proxy.address, NO_PROXY="127.0.0.1")
        self.assertEqual((len(proxy.asked), self.infisical.paths()), (2, [SIGN_IN, SECRETS]))

    def test_the_wrapper_inside_the_wrapper_works(self):
        again = [sys.executable, "-c", START, str(self.credential), "30", "0.01", str(self.contacted), sys.executable, "-c", APP]
        done = self.run_to_the_end(*again)
        self.assertEqual(done.returncode, 0, done.err)
        self.assertEqual(json.loads(done.out)["env"]["DATABASE_URL"], DATABASE)


class MissingSecretTests(Container):
    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)
        self.plan(secrets=[listed(NEEDED[0])])

    def test_no_key_anywhere_stops_the_start_rather_than_making_a_new_one(self):
        self.refused("RUNWAY_SECRET_KEY is in neither Infisical nor the container's environment")
        self.refused("RUNWAY_SECRET_KEY is in neither Infisical nor the container's environment", RUNWAY_SECRET_KEY="")
        self.assertEqual(list(self.data.iterdir()), [])

    def test_a_data_folder_that_came_from_infisical_is_not_logged(self):   # DATA_FOLDER is a canary, so every run checks its own
        self.plan(secrets=[listed(NEEDED[0], entry("RUNWAY_DATA", str(self.data)))])
        self.refused("there is no secret.key in the data folder", RUNWAY_DATA=None)
        self.plan(secrets=[listed(NEEDED[1], entry("RUNWAY_DATA", str(self.data)))])
        self.refused("there is no runway.db in the data folder", RUNWAY_DATA=None)

    def test_an_empty_key_in_infisical_does_not_hide_a_missing_one(self):
        self.plan(secrets=[listed(NEEDED[0], entry("RUNWAY_SECRET_KEY", ""))])
        self.refused("RUNWAY_SECRET_KEY is in neither", RUNWAY_SECRET_KEY=KEY)

    def test_a_key_in_the_containers_environment_is_enough(self):
        seen, _ = self.app(RUNWAY_SECRET_KEY=KEY)
        self.assertEqual(seen["env"]["RUNWAY_SECRET_KEY"], KEY)

    def test_a_key_file_in_the_data_folder_is_enough(self):
        (self.data / "secret.key").write_text("made up")
        seen, _ = self.app()
        self.assertNotIn("RUNWAY_SECRET_KEY", seen["env"])


class DatabaseTests(Container):
    """Runway makes a SQLite database when it has no DATABASE_URL, which looks like lost data to someone who forgot to move
    theirs to Infisical."""

    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)
        self.plan(secrets=[listed(NEEDED[1])])

    def test_no_database_anywhere_stops_the_start_rather_than_making_an_empty_one(self):
        says = "DATABASE_URL is in neither Infisical nor the container's environment, and there is no runway.db in the data folder."
        self.refused(says)
        self.refused(says, DATABASE_URL="")   # what docker-compose.yml passes when .env has none
        self.plan(secrets=[listed(NEEDED[1], entry("DATABASE_URL", ""))])
        self.refused(says, DATABASE_URL=DATABASE)   # Infisical's wins, as for every other secret
        self.assertEqual(list(self.data.iterdir()), [])

    def test_a_sqlite_database_already_in_the_data_folder_is_enough(self):
        (self.data / "runway.db").touch()
        seen, _ = self.app()
        self.assertNotIn("DATABASE_URL", seen["env"])
        self.assertEqual(seen["env"]["RUNWAY_SECRET_KEY"], KEY)

    def test_a_database_address_is_used_whether_or_not_there_is_a_sqlite_database(self):
        for sqlite in (False, True):
            with self.subTest(sqlite=sqlite):
                if sqlite:
                    (self.data / "runway.db").touch()
                self.plan(secrets=[listed(NEEDED[1])])
                self.assertEqual(self.app(DATABASE_URL="postgresql://own")[0]["env"]["DATABASE_URL"], "postgresql://own")
                self.plan(secrets=[listed(*NEEDED)])
                self.assertEqual(self.app()[0]["env"]["DATABASE_URL"], DATABASE)

    def test_without_a_credential_file_runway_makes_its_database_as_ever(self):
        self.credential.unlink()
        self.assertEqual(self.app()[1], "")


class FailureTests(Container):
    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)
        environment = mock.patch.dict(os.environ, self.env, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def fetch_fails(self, says):
        with mock.patch.object(with_secrets, "CREDENTIAL_FILE", str(self.credential)), nothing_private_printed(self), \
                self.assertRaises(with_secrets.FetchFailed) as failed:
            with_secrets.fetch(with_secrets.read_credential(), with_secrets.read_settings())
        self.assertEqual(str(failed.exception), says)
        self.assertTrue(failed.exception.__suppress_context__ or failed.exception.__context__ is None)

    def test_every_failure_of_the_sign_in_says_one_fixed_thing(self):
        silent = "No usable answer from Infisical to the sign-in. Is it running, and is INFISICAL_DOMAIN right?"
        no_token = "Infisical answered the sign-in without a token."
        for says, step in (
            ("Infisical answered the sign-in with HTTP 401.", WRONG_CREDENTIAL),
            ("Infisical answered the sign-in with HTTP 500.", answered(CLIENT_ID.encode(), 500)),
            (silent, HANGS_UP),
            (silent, {"raw": f"{CLIENT_ID} isn't HTTP\r\n\r\n".encode()}),
            (no_token, answered(b"")),
            (no_token, answered(b"null")),
            (no_token, answered([TOKEN])),
            (no_token, answered({"token": TOKEN})),
            (no_token, answered({"accessToken": ""})),
            (no_token, answered({"accessToken": 5})),
            (no_token, answered({"accessToken": f"{TOKEN} {TOKEN}"})),
            (no_token, answered({"accessToken": f"{TOKEN}\r\nX-More: 1"})),
            (no_token, answered({"accessToken": f"{TOKEN}é"})),
            (no_token, answered(f"<html>{CLIENT_ID}</html>".encode())),
            (no_token, answered(b"[" * 200_000)),
        ):
            with self.subTest(says, step=str(step)[:120]):
                self.plan(sign_in=[step])
                self.fetch_fails(says)
                self.assertEqual(self.infisical.paths(), [SIGN_IN])

    def test_every_failure_of_the_list_says_one_fixed_thing(self):
        silent = "No usable answer from Infisical to the request for secrets. Is it running, and is INFISICAL_DOMAIN right?"
        unreadable = "Infisical's list of secrets couldn't be read."
        nothing = "Infisical has no secrets to use in that project, environment and path."
        hidden = "Infisical hides the secrets' values from this machine identity: it needs permission to read them."
        for says, step in (
            ("Infisical answered the request for secrets with HTTP 403.", answered(KEY.encode(), 403)),
            ("Infisical answered the request for secrets with HTTP 404.", NOT_FOUND),
            (silent, HANGS_UP),
            (nothing, listed()),
            (nothing, answered({"secrets": [], "imports": None})),
            (nothing, listed(entry("PATH", "/x"))),
            (unreadable, answered(b"")),
            (unreadable, answered(b"null")),
            (unreadable, answered(b"\xff\xfe" + KEY.encode())),
            (unreadable, answered(f'{{"secrets": [{KEY}'.encode())),
            (unreadable, answered(b'{"secrets":' + b"[" * 200_000)),
            (unreadable, answered(listed(*NEEDED)["body"][:-1], length=len(listed(*NEEDED)["body"]))),
            (unreadable, answered({"DATABASE_URL": DATABASE})),
            (unreadable, answered({"secrets": [KEY]})),
            (unreadable, answered({"secrets": [*NEEDED], "imports": [KEY]})),
            (unreadable, answered({"secrets": [*NEEDED], "imports": {"secrets": []}})),
            (unreadable, listed(*NEEDED, {"secretKey": "NO_VALUE"})),
            (unreadable, listed(entry("A=B", KEY))),
            (unreadable, listed(entry("", KEY))),
            (unreadable, listed(entry("NUL", f"{KEY}\0"))),
            (unreadable, listed(entry("NUMBER", 5))),
            (unreadable, listed(entry("HALF", "\ud800"))),
            (hidden, listed(*NEEDED, entry("OIDC_CLIENT_SECRET", "<hidden-by-infisical>", secretValueHidden=True))),
            (hidden, listed(*NEEDED, imports=[folder(entry("OIDC_CLIENT_SECRET", "", secretValueHidden=True))])),
        ):
            with self.subTest(says, step=str(step)[:120]):
                self.plan(secrets=[step])
                self.fetch_fails(says)
                self.assertEqual(self.infisical.paths(), [SIGN_IN, SECRETS])

    def test_a_redirect_is_never_followed(self):
        elsewhere = Stub(self)
        for status in (301, 302, 303, 307, 308):
            for says, path, plan in (("the sign-in", SIGN_IN, "sign_in"), ("the request for secrets", SECRETS, "secrets")):
                for to in (elsewhere.address + path, self.infisical.address + path + "/", "ftp://infisical.example.com/"):
                    with self.subTest(status=status, path=path, to=to):
                        self.plan(**{plan: [{"status": status, "headers": {"Location": to}}]})
                        self.fetch_fails(f"Infisical answered {says} with a redirect (HTTP {status}), which is never followed. "
                                         "INFISICAL_DOMAIN must be the address it leads to.")
                        self.assertEqual(self.infisical.paths(), [SIGN_IN, SECRETS][:1 if path == SIGN_IN else 2])
        self.assertEqual(elsewhere.asked, [])

    def test_an_answer_that_is_too_large_is_given_up_on(self):
        large = with_secrets.LARGEST_ANSWER + 1
        for says, step in (("the sign-in", {"endless": True}), ("the sign-in", {"endless": True, "length": 10**12}), ("the sign-in", answered(b" " * large)),
                           ("the request for secrets", {"endless": True})):
            with self.subTest(says, step=str(step)[:60]):
                self.plan(**{"sign_in" if says == "the sign-in" else "secrets": [step]})
                self.fetch_fails(f"Infisical's answer to {says} is too large to be right.")
        self.plan(secrets=[answered(listed(*NEEDED)["body"].ljust(with_secrets.LARGEST_ANSWER))])
        self.assertEqual(self.app()[0]["env"]["DATABASE_URL"], DATABASE)

    def test_a_slow_answer_is_given_up_on_even_while_it_trickles(self):
        slow_body = b"HTTP/1.1 200 OK\r\nContent-Length: 200\r\n\r\n" + b" " * 200
        for says, plan in (("the sign-in", "sign_in"), ("the request for secrets", "secrets")):
            for step in ({"hold": 20}, {"trickle": 0.05, "headers": {"X-Pad": "y" * 200}}, {"trickle": 0.05, "raw": slow_body}):
                with self.subTest(says, step=str(step)[:60]), mock.patch.object(with_secrets, "CALL_TIMEOUT", 0.6):
                    self.plan(**{plan: [step]})
                    asked = time.monotonic()
                    self.fetch_fails(f"Infisical didn't answer {says} within 0.6 s.")
                    self.assertLess(time.monotonic() - asked, 5)

    def test_it_waits_longer_each_time_up_to_a_minute(self):
        waits = []
        answers = [with_secrets.FetchFailed("No.")] * 9 + [{"A": "b"}]
        with mock.patch.object(with_secrets, "fetch", side_effect=answers), mock.patch.object(with_secrets.time, "sleep", waits.append), \
                nothing_private_printed(self):
            self.assertEqual(with_secrets.fetch_until_it_works({}, {"INFISICAL_DOMAIN": "https://infisical.example.com/api"}), {"A": "b"})
        self.assertEqual(waits, [1, 2, 4, 8, 16, 32, 60, 60, 60])

    def test_the_app_starts_only_once_the_secrets_are_there(self):
        self.plan(sign_in=[HANGS_UP, WRONG_CREDENTIAL, SIGNED_IN], secrets=[NOT_FOUND, listed(), listed(*NEEDED)])
        seen, err = self.app()
        self.assertEqual(seen["env"]["RUNWAY_SECRET_KEY"], KEY)
        self.assertEqual(self.infisical.paths(), [SIGN_IN, SIGN_IN, SIGN_IN, SECRETS, SIGN_IN, SECRETS, SIGN_IN, SECRETS])
        self.assertEqual(err.count("Runway starts once it has its secrets; trying again in"), 4)
        for raw in ("Invalid credentials", "Folder not found", "127.0.0.1", "made-up-project"):
            self.assertNotIn(raw, err)

    def test_the_app_starts_once_an_infisical_that_was_down_is_up(self):
        port = free_port()
        started = self.begin(wait=0.1, INFISICAL_DOMAIN=f"http://127.0.0.1:{port}")
        started.stderr.readline()
        self.assertEqual(started.stderr.readline(), UNENCRYPTED)
        self.assertIn("No usable answer from Infisical to the sign-in.", started.stderr.readline())
        self.assertIsNone(started.poll())
        late = Stub(self, port=port)
        out, _ = started.communicate(timeout=60)
        self.assertEqual((json.loads(out)["env"]["DATABASE_URL"], late.paths()), (DATABASE, [SIGN_IN, SECRETS]))


class StopTests(Container):
    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)

    def stopped(self, started, signum=signal.SIGTERM):
        asked = time.monotonic()
        started.send_signal(signum)
        out, err = started.communicate(timeout=30)
        self.assertLess(time.monotonic() - asked, 10)
        self.assertEqual((started.returncode, out), (128 + signum, ""))
        self.assertTrue(err.endswith("Stopped before Runway started.\n"), err)

    def test_while_it_waits_to_try_again(self):
        for signum in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signum):
                self.plan(sign_in=[HANGS_UP])
                started = self.begin(wait=60)
                self.assertIn("Getting Runway's secrets", started.stderr.readline())
                self.assertEqual(started.stderr.readline(), UNENCRYPTED)
                self.assertIn("trying again in 60.0 s.", started.stderr.readline())
                self.stopped(started, signum)

    def test_while_a_request_is_in_flight(self):
        trickles = {"trickle": 0.02, "headers": {"X-Pad": "y" * 5000}}
        for name, plan, requests in (("sign-in held", {"sign_in": [{"hold": 60}]}, 1), ("sign-in trickling", {"sign_in": [trickles]}, 1),
                                     ("secrets held", {"secrets": [{"hold": 60}]}, 2)):
            with self.subTest(name):
                self.plan(**plan)
                started = self.begin()
                until = time.monotonic() + 30
                while len(self.infisical.asked) < requests and time.monotonic() < until:
                    time.sleep(0.02)
                self.assertEqual(len(self.infisical.asked), requests)
                self.stopped(started)


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    def test_every_command_in_the_image_goes_through_the_wrapper(self):
        self.assertIn('\nENTRYPOINT ["python", "/app/with_secrets.py"]\nCMD ["python", "run.py"]\n', self.dockerfile)
        self.assertRegex(self.dockerfile, r"(?m)^COPY .*\bwith_secrets\.py\b.* \./$")

    def test_the_image_is_built_from_python_and_node_alone(self):
        images = re.findall(r"(?m)^FROM (?:--platform=\S+ )?(\S+)", self.dockerfile)
        self.assertEqual({re.sub(r":[\w.-]+@sha256:[0-9a-f]{64}$", "", image) for image in images}, {"python", "node"})
        self.assertEqual(set(re.findall(r"--from=(\S+)", self.dockerfile)), {"deps", "web"})

    def test_the_files_it_looks_for_are_runways(self):
        from runway.storage import db, secretbox
        with mock.patch.dict(os.environ, {with_secrets.DATA_DIR: scratch_dir(self)}):
            self.assertEqual(db.db_path(), os.path.join(os.environ[with_secrets.DATA_DIR], with_secrets.DATABASE_FILE))
            self.assertEqual(secretbox.key_file_path(), os.path.join(os.environ[with_secrets.DATA_DIR], with_secrets.SECRET_KEY_FILE))
        with mock.patch.dict(os.environ, {with_secrets.DATABASE_URL: DATABASE}):
            self.assertEqual(db.database_url(), DATABASE)
        self.assertTrue(re.search(rf"\b{with_secrets.SECRET_KEY}\b", (ROOT / "runway/storage/secretbox.py").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
