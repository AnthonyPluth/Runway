"""The Docker image's entry point (with_secrets.py), run as the container runs it: a process of its own, with a made-up
Infisical CLI on its PATH that answers from a plan and notes what it was given. Every run also checks that no made-up
secret below reached the log."""
import contextlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import with_secrets
from tests.shared import scratch_dir

ROOT = Path(__file__).resolve().parent.parent
CLIENT_ID = "canary-client-id-5581"
CLIENT_VALUE = "canary-client-secret-7720"   # not called a secret: CodeQL takes a name like that for a real one, stored in clear
TOKEN = "canary-access-token-9934"
KEY = "canary-runway-secret-key-0123456789"
DATABASE = "postgresql://runway:canary-password-3307@db:5432/runway"
DATA_FOLDER = "canary-data-folder-6612"   # a path someone set is not for the log either
CREDENTIAL = f"INFISICAL_UNIVERSAL_AUTH_CLIENT_ID={CLIENT_ID}\nINFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET={CLIENT_VALUE}\n"
CANARIES = (CLIENT_ID, CLIENT_VALUE, TOKEN, KEY, DATABASE, DATA_FOLDER, "canary-password-3307")

# The CLI: `calls` gets a line for each call, and plan.json holds what each login and each export answers in turn (the last
# answer repeats).
FAKE_CLI = f"""#!{sys.executable}
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
kind = sys.argv[1]
with open(os.path.join(here, "calls"), "a+") as calls:
    calls.seek(0)
    before = sum(json.loads(line)["argv"][0] == kind for line in calls)
    calls.write(json.dumps({{"argv": sys.argv[1:], "env": dict(os.environ), "pid": os.getpid()}}) + "\\n")
with open(os.path.join(here, "plan.json"), encoding="utf-8") as plan:
    steps = json.load(plan)[kind]
step = steps[min(before, len(steps) - 1)]
sys.stdout.buffer.write(step.get("out", "").encode())
sys.stdout.flush()
sys.stderr.write(step.get("err", ""))
sys.stderr.flush()
time.sleep(step.get("sleep", 0))
sys.exit(step.get("code", 0))
"""

# with_secrets.py with a credential file and waits of the test's own.
START = """
import sys, with_secrets
with_secrets.CREDENTIAL_FILE = sys.argv[1]
with_secrets.CALL_TIMEOUT = float(sys.argv[2])
with_secrets.FIRST_WAIT = float(sys.argv[3])
with_secrets.main(sys.argv[4:])
"""
APP = "import json, os, sys; print(json.dumps({'env': dict(os.environ), 'pid': os.getpid(), 'args': sys.argv[1:]}))"

SIGNED_IN = {"out": TOKEN + "\n"}
WRONG_CREDENTIAL = {"code": 1, "err": f'error: unable to authenticate [status-code=401] [message="Invalid credentials {CLIENT_VALUE}"]\n'}
UNREACHABLE = {"code": 1, "err": f"error: Post http://infisical.example.com: connection refused {CLIENT_ID}\n"}
NOT_FOUND = {"code": 1, "err": f"Request: GET http://infisical.example.com\nResponse Code: 404 Not Found\nMessage: {TOKEN}\n"}


def entry(name, value, **more):
    return {"key": name, "workspace": "p", "value": value, "type": "shared", "secretPath": "/", "secretValueHidden": False} | more


def exported(*entries):
    return {"out": json.dumps(list(entries))}


NEEDED = (entry("DATABASE_URL", DATABASE), entry("RUNWAY_SECRET_KEY", KEY))


@contextlib.contextmanager
def nothing_private_printed(case):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        yield
    for canary in CANARIES:
        case.assertNotIn(canary, out.getvalue())


class Container(unittest.TestCase):
    """A container's worth of state: the credential file (not there until a test writes it), the data folder, the
    environment and the CLI."""

    def setUp(self):
        self.dir = Path(scratch_dir(self))
        self.credential = self.dir / "credential"
        self.data = self.dir / DATA_FOLDER
        self.data.mkdir()
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        cli = self.bin / "infisical"
        cli.write_text(FAKE_CLI)
        cli.chmod(0o755)
        self.plan(login=[SIGNED_IN], export=[exported(*NEEDED)])
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.dir), "LC_ALL": "C.UTF-8", "RUNWAY_DATA": str(self.data),
                    "INFISICAL_DOMAIN": "https://infisical.example.com", "INFISICAL_PROJECT_ID": "made-up-project"}

    def plan(self, **steps):
        (self.bin / "plan.json").write_text(json.dumps(steps), encoding="utf-8")

    def calls(self):
        log = self.bin / "calls"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def begin(self, *command, timeout=30, wait=0.01, **env):
        args = [sys.executable, "-c", START, str(self.credential), str(timeout), str(wait), *(command or (sys.executable, "-c", APP))]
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
        self.assertEqual((seen["env"], err, self.calls()), (env, "", []))

    def test_nothing_is_required_of_the_environment(self):
        _, err = self.app(INFISICAL_DOMAIN=None, INFISICAL_PROJECT_ID=None)
        self.assertEqual(err, "")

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
        self.assertEqual(self.calls(), [])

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
        self.refused("INFISICAL_DOMAIN must be the full address", INFISICAL_DOMAIN="infisical.example.com")
        self.assertEqual(self.calls(), [])

    def test_an_image_without_the_cli_says_so(self):
        self.credential.write_text(CREDENTIAL)
        (self.bin / "infisical").unlink()
        self.refused("The Infisical CLI can't be run (No such file or directory).")


class NormalStartTests(Container):
    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)

    def test_the_app_gets_the_secrets_and_no_credential(self):
        self.plan(login=[SIGNED_IN], export=[exported(*NEEDED, entry("OIDC_CLIENT_SECRET", "from Infisical"))])
        seen, err = self.app(OIDC_CLIENT_SECRET="from the container", TZ="Europe/Paris", INFISICAL_TOKEN="canary-stray-token",
                             INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET="canary-stray-secret", INFISICAL_UNIVERSAL_AUTH_ACCESS_TOKEN="canary-stray-access")
        self.assertEqual(seen["env"], self.env | {"TZ": "Europe/Paris", "OIDC_CLIENT_SECRET": "from Infisical", "DATABASE_URL": DATABASE,
                                                  "RUNWAY_SECRET_KEY": KEY})
        self.assertEqual(err, "Getting Runway's secrets from Infisical.\nSecrets read from Infisical: 3.\n")

    def test_awkward_values_arrive_as_they_are(self):
        awkward = {"PEM": "-----BEGIN-----\nab+/=\n", "QUOTES": "it's \"$HOME\" `x` \\n", "UNICODE": "’é漢", "EMPTY": "", "SPACES": "  a b  "}
        self.plan(login=[SIGNED_IN], export=[exported(*NEEDED, *(entry(*pair) for pair in awkward.items()))])
        seen, _ = self.app()
        self.assertEqual({name: seen["env"][name] for name in awkward}, awkward)

    def test_names_the_container_needs_cannot_come_from_infisical(self):
        kept = ("PATH", "HOME", "PYTHONPATH", "PYTHONSTARTUP", "LD_PRELOAD", "LD_LIBRARY_PATH", "INFISICAL_TOKEN", "INFISICAL_DOMAIN")
        self.plan(login=[SIGNED_IN], export=[exported(*NEEDED, *(entry(name, "/hostile") for name in kept))])
        seen, err = self.app()
        self.assertEqual(seen["env"], self.env | {"DATABASE_URL": DATABASE, "RUNWAY_SECRET_KEY": KEY})
        self.assertIn("Ignored 8 more", err)

    def test_what_the_cli_is_given(self):
        self.app(DATABASE_URL="postgresql://not-for-the-cli", LOG_LEVEL="trace", INFISICAL_TOKEN="stray", HTTPS_PROXY="http://proxy.example.com")
        login, export = self.calls()
        self.assertEqual(login["argv"], ["login", "--method=universal-auth", "--plain", "--silent"])
        self.assertEqual(export["argv"], ["export", "--format=json", "--projectId=made-up-project", "--env=prod", "--path=/", "--silent"])
        both = {"PATH": self.env["PATH"], "HOME": self.env["HOME"], "HTTPS_PROXY": "http://proxy.example.com", "INFISICAL_DOMAIN": self.env["INFISICAL_DOMAIN"],
                "INFISICAL_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1", "INFISICAL_DISABLE_UPDATE_CHECK": "1"}
        for call in (login, export):
            call["env"].pop("LC_CTYPE", None)
        self.assertEqual(login["env"], both | {"INFISICAL_UNIVERSAL_AUTH_CLIENT_ID": CLIENT_ID, "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET": CLIENT_VALUE})
        self.assertEqual(export["env"], both | {"INFISICAL_UNIVERSAL_AUTH_ACCESS_TOKEN": TOKEN})

    def test_another_environment_and_path(self):
        self.app(INFISICAL_ENVIRONMENT="staging", INFISICAL_SECRET_PATH="/runway")
        self.assertEqual(self.calls()[1]["argv"][3:5], ["--env=staging", "--path=/runway"])

    def test_the_wrapper_inside_the_wrapper_works(self):
        again = [sys.executable, "-c", START, str(self.credential), "30", "0.01", sys.executable, "-c", APP]
        done = self.run_to_the_end(*again)
        self.assertEqual(done.returncode, 0, done.err)
        self.assertEqual(json.loads(done.out)["env"]["DATABASE_URL"], DATABASE)


class MissingSecretTests(Container):
    def setUp(self):
        super().setUp()
        self.credential.write_text(CREDENTIAL)
        self.plan(login=[SIGNED_IN], export=[exported(NEEDED[0])])

    def test_no_key_anywhere_stops_the_start_rather_than_making_a_new_one(self):
        self.refused("RUNWAY_SECRET_KEY is in neither Infisical nor the container's environment")
        self.refused("RUNWAY_SECRET_KEY is in neither Infisical nor the container's environment", RUNWAY_SECRET_KEY="")
        self.assertEqual(list(self.data.iterdir()), [])

    def test_a_data_folder_that_came_from_infisical_is_not_logged(self):
        self.plan(login=[SIGNED_IN], export=[exported(NEEDED[0], entry("RUNWAY_DATA", str(self.data)))])
        self.refused("there is no secret.key in the data folder", RUNWAY_DATA=None)
        self.plan(login=[SIGNED_IN], export=[exported(NEEDED[1], entry("RUNWAY_DATA", str(self.data)))])
        self.refused("there is no runway.db in the data folder", RUNWAY_DATA=None)

    def test_an_empty_key_in_infisical_does_not_hide_a_missing_one(self):
        self.plan(login=[SIGNED_IN], export=[exported(NEEDED[0], entry("RUNWAY_SECRET_KEY", ""))])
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
        self.plan(login=[SIGNED_IN], export=[exported(NEEDED[1])])

    def test_no_database_anywhere_stops_the_start_rather_than_making_an_empty_one(self):
        says = "DATABASE_URL is in neither Infisical nor the container's environment, and there is no runway.db in the data folder."
        self.refused(says)
        self.refused(says, DATABASE_URL="")   # what docker-compose.yml passes when .env has none
        self.plan(login=[SIGNED_IN], export=[exported(NEEDED[1], entry("DATABASE_URL", ""))])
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
                self.plan(login=[SIGNED_IN], export=[exported(NEEDED[1])])
                self.assertEqual(self.app(DATABASE_URL="postgresql://own")[0]["env"]["DATABASE_URL"], "postgresql://own")
                self.plan(login=[SIGNED_IN], export=[exported(*NEEDED)])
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

    def test_every_failure_says_one_fixed_thing(self):
        unreadable = "Infisical's list of secrets couldn't be read."
        nothing = "Infisical has no secrets to use in that project, environment and path."
        for says, login, export in (
            ("Infisical answered the sign-in with HTTP 401.", WRONG_CREDENTIAL, None),
            ("No usable answer from Infisical to the sign-in. Is it running, and is INFISICAL_DOMAIN right?", UNREACHABLE, None),
            ("Infisical answered the sign-in without a token.", {"out": "\n"}, None),
            ("Infisical answered the sign-in without a token.", {"out": f"Welcome {TOKEN}\n"}, None),
            ("Infisical answered the request for secrets with HTTP 404.", SIGNED_IN, NOT_FOUND),
            ("No usable answer from Infisical to the request for secrets. Is it running, and is INFISICAL_DOMAIN right?", SIGNED_IN, UNREACHABLE),
            (nothing, SIGNED_IN, exported()),
            (nothing, SIGNED_IN, exported(entry("PATH", "/x"))),
            (unreadable, SIGNED_IN, {"out": ""}),
            (unreadable, SIGNED_IN, {"out": "null"}),
            (unreadable, SIGNED_IN, {"out": f"[{KEY}"}),
            (unreadable, SIGNED_IN, {"out": json.dumps({"DATABASE_URL": DATABASE})}),
            (unreadable, SIGNED_IN, exported(entry("A=B", KEY))),
            (unreadable, SIGNED_IN, exported(entry("", KEY))),
            (unreadable, SIGNED_IN, exported(entry("NUL", f"{KEY}\0"))),
            (unreadable, SIGNED_IN, exported(entry("NUMBER", 5))),
            (unreadable, SIGNED_IN, exported(entry("HALF", "\ud800"))),
            ("Infisical hides the secrets' values from this machine identity: it needs permission to read them.", SIGNED_IN,
             exported(*NEEDED, entry("OIDC_CLIENT_SECRET", "<hidden-by-infisical>", secretValueHidden=True))),
        ):
            with self.subTest(says, export=export):
                self.plan(login=[login], export=[export])
                self.fetch_fails(says)

    def test_a_call_that_hangs_is_given_up_on(self):
        self.plan(login=[{"sleep": 60}])
        with mock.patch.object(with_secrets, "CALL_TIMEOUT", 0.2):
            self.fetch_fails("Infisical didn't answer the sign-in within 0.2 s.")

    def test_it_waits_longer_each_time_up_to_a_minute(self):
        waits = []
        answers = [with_secrets.FetchFailed("No.")] * 9 + [{"A": "b"}]
        with mock.patch.object(with_secrets, "fetch", side_effect=answers), mock.patch.object(with_secrets.time, "sleep", waits.append), \
                nothing_private_printed(self):
            self.assertEqual(with_secrets.fetch_until_it_works({}, {}), {"A": "b"})
        self.assertEqual(waits, [1, 2, 4, 8, 16, 32, 60, 60, 60])

    def test_the_app_starts_only_once_the_secrets_are_there(self):
        self.plan(login=[UNREACHABLE, WRONG_CREDENTIAL, SIGNED_IN], export=[NOT_FOUND, exported(), exported(*NEEDED)])
        seen, err = self.app()
        self.assertEqual(seen["env"]["RUNWAY_SECRET_KEY"], KEY)
        self.assertEqual([call["argv"][0] for call in self.calls()], ["login", "login", "login", "export", "login", "export", "login", "export"])
        self.assertEqual(err.count("Runway starts once it has its secrets; trying again in"), 4)
        for raw in ("Invalid credentials", "connection refused", "infisical.example.com"):
            self.assertNotIn(raw, err)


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
                self.plan(login=[UNREACHABLE])
                started = self.begin(wait=60)
                self.assertIn("Getting Runway's secrets", started.stderr.readline())
                self.assertIn("trying again in 60.0 s.", started.stderr.readline())
                self.stopped(started, signum)

    def test_during_a_call_to_the_cli(self):
        self.plan(login=[{"sleep": 60}])
        started = self.begin()
        until = time.monotonic() + 30
        while not self.calls() and time.monotonic() < until:
            time.sleep(0.02)
        cli = self.calls()[0]["pid"]
        self.stopped(started)
        with self.assertRaises(ProcessLookupError):
            os.kill(cli, 0)


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")

    def test_every_command_in_the_image_goes_through_the_wrapper(self):
        self.assertIn('\nENTRYPOINT ["python", "/app/with_secrets.py"]\nCMD ["python", "run.py"]\n', self.dockerfile)
        self.assertRegex(self.dockerfile, r"(?m)^COPY .*\bwith_secrets\.py\b.* \./$")

    def test_the_cli_comes_from_a_pinned_image(self):
        self.assertRegex(self.dockerfile, r"(?m)^FROM infisical/cli:\d+\.\d+\.\d+@sha256:[0-9a-f]{64} AS infisical$")
        self.assertRegex(self.dockerfile, r"(?m)^COPY --from=infisical /bin/infisical /usr/local/bin/infisical$")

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
