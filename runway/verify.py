"""`python run.py verify [page or flow…]`: run the real app on made-up data and capture proof that it works.

Makes a temporary database, fills it with demo.seed (as `run.py demo` does), and runs frontend/verify/verify.mjs
(Playwright), which gives every page, flow and check a demo server of its own (`serve` below) on a fresh copy of that
data, so what one shows never depends on what another did: a partial run (`PAGES=...`) writes the same images a full
one does. VERIFY_JOBS of them run at once (workers; default the CPU count, at most MAX_JOBS, fewer on a busy machine;
1 runs them one at a time). Pages are visited, and screenshotted, at phone (an iPhone 17 Pro Max, 440×956) and desktop
widths. Never touches your own data: each server gets its own folder and SQLite database, and none of your Postgres,
sign-in, bank or error-report settings.

Built to give the same answer on a busy machine as on an idle one:
- One run at a time per machine (machine_lock): a second waits for the first rather than both racing for the CPU.
- It waits (a while) for the machine's load to drop before it starts, scales its waits with the load it finds, and runs
  fewer workers the busier the machine already is (worker_count).
- A page or flow that fails is run again, on a fresh copy of the demo data, up to ATTEMPTS times in all.
- All or nothing: artifacts/verify/ gets the images only when every page and flow passed (report.json's "ok"); after a
  failure it holds the report, the failed steps' images and, under unverified/, what was captured, never as a result.
- Its output also goes to a log file of its own (artifacts/verify-logs/), named for the run.
Returns the exit code: 0 when every page and flow passed, 1 when one failed, 2 when it couldn't start, 3 when another
run held the machine for too long.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import fcntl
import json
import math
import os
import secrets
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from typing import Any, TextIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "artifacts", "verify")
LOGS = os.path.join(ROOT, "artifacts", "verify-logs")
KEEP_LOGS = 20


# The frozen clock. Demo data is built relative to today (transactions, due dates, the budget month, chart axes), so an
# image would change every day it's taken. The server and the demo seed run under libfaketime as if it were this moment
# (stopped there: the wall clock does not advance, the monotonic clocks do, so timeouts and waits still work), and
# verify.mjs sets the browser's clock to the same day with Playwright's page.clock (the run passes it FROZEN_DAY as --day).
# libfaketime also breaks Python's timed lock waits and time.sleep: verify_site/sitecustomize.py rebuilds them for these
# processes. Linux only: macOS has no LD_PRELOAD.
FROZEN_DAY = "2026-06-17"
FROZEN_TIME = f"{FROZEN_DAY} 12:00:00"
LIBFAKETIME_INSTALL = "sudo apt-get install -y libfaketime"
_LIBFAKETIME_DIRS = ("/usr/lib/x86_64-linux-gnu/faketime", "/usr/lib/aarch64-linux-gnu/faketime", "/usr/lib/faketime",
                     "/usr/local/lib/faketime", "/usr/lib64/faketime")
SITE_DIR = os.path.join(ROOT, "runway", "verify_site")
FROZEN_CLOCK_ENV = "RUNWAY_VERIFY_FROZEN_CLOCK"   # verify_site/sitecustomize.py's FROZEN_ENV

# The machine-wide lock: one file every checkout on the machine shares (worktrees and clones alike), so concurrent runs
# queue. flock is let go of when the process holding it ends, however it ends, so a killed run never leaves it held.
LOCK_FILE = os.environ.get("RUNWAY_VERIFY_LOCK", "/tmp/runway-verify.lock")
LOCK_WAIT = float(os.environ.get("RUNWAY_VERIFY_LOCK_WAIT", 60 * 60))   # seconds; then it gives up (exit 3)
# The machine's load: above BUSY runnable tasks per CPU it waits, up to LOAD_WAIT seconds, before it starts.
BUSY = 1.5
LOAD_WAIT = float(os.environ.get("RUNWAY_VERIFY_LOAD_WAIT", 10 * 60))
MAX_SCALE = 8.0   # the most the load stretches a wait by (times the attempt)
ATTEMPTS = 3      # a page or flow that fails is run this many times in all before the run fails
# Workers: how many pages and flows run at once, each a browser of its own and each item a demo server of its own.
JOBS_ENV = "VERIFY_JOBS"
MAX_JOBS = 4


def find_libfaketime(exists=os.path.isfile, platform: str = sys.platform) -> str | None:
    """The path of libfaketime.so.1, or None when it isn't installed (or this isn't Linux, where LD_PRELOAD works)."""
    if not platform.startswith("linux"):
        return None
    for d in _LIBFAKETIME_DIRS:
        if exists(p := os.path.join(d, "libfaketime.so.1")):
            return p
    return None


def libfaketime_missing_message() -> str:
    return ("verify: libfaketime isn't installed, and make verify needs it to freeze the clock so its images only change when "
            f"the UI or its data does. On Debian/Ubuntu: {LIBFAKETIME_INSTALL}. verify runs on Linux (the dev container and CI); "
            "macOS doesn't support LD_PRELOAD.")


def frozen_env(env: dict[str, str], lib: str) -> dict[str, str]:
    """env with the process's wall clock stopped at FROZEN_TIME (a time of day the server prints, like "as of 12:00:18 PM",
    would otherwise change every run). Monotonic clocks keep running, so timeouts and waits still work; file times stay real.
    verify_site/ comes first on PYTHONPATH, for the timed waits libfaketime breaks. Python loads one `sitecustomize`,
    the first on the path, so it shadows any other (the environment's own); these demo processes have none of their own."""
    path = os.pathsep.join(p for p in (SITE_DIR, env.get("PYTHONPATH", "")) if p)
    return {**env, "LD_PRELOAD": lib, "FAKETIME": FROZEN_TIME, "NO_FAKE_STAT": "1", "DONT_FAKE_MONOTONIC": "1",
            "FAKETIME_DONT_FAKE_MONOTONIC": "1", "PYTHONPATH": path, FROZEN_CLOCK_ENV: "1"}


# What the demo processes (the seed, each demo server, verify.mjs's browser run and tools/control's session) keep of the
# caller's environment: an allowlist, so no credential in a developer's shell (a provider's API key, a GitHub or cloud
# token, Runway's own database, sign-in or bank settings) ever reaches them, whatever it's called. What's here is what
# Python, Node, Chromium and the frozen clock need to run as they do for the caller: where programs, the home folder,
# temporary files, the time zone (the demo's "today" and the browser's noon are both local time), the locale, fonts and
# certificates are.
KEPT_ENV = frozenset({"PATH", "HOME", "USER", "LOGNAME", "SHELL", "TERM", "TMPDIR", "TZ", "TZDIR", "LANG", "LANGUAGE",
                      "VIRTUAL_ENV", "LD_LIBRARY_PATH", "NODE_PATH", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR", "CI"})
KEPT_ENV_PREFIXES = ("LC_", "PYTHON", "PLAYWRIGHT_", "XDG_", "FONTCONFIG_")
# Outbound HTTP from a demo process goes to a proxy that isn't there (the discard port on the loopback address), so it
# fails at once instead of reaching the internet; the loopback addresses (its own server, the signed-in demo's issuer)
# are reached directly.
NO_OUTSIDE = "http://127.0.0.1:9"
NO_PROXY_FOR = "127.0.0.1,localhost"


def kept_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The caller's environment (os.environ by default) cut down to KEPT_ENV and KEPT_ENV_PREFIXES, with the dead proxy."""
    env = {k: v for k, v in (os.environ if base is None else base).items() if k in KEPT_ENV or k.startswith(KEPT_ENV_PREFIXES)}
    env.update(HTTP_PROXY=NO_OUTSIDE, HTTPS_PROXY=NO_OUTSIDE, http_proxy=NO_OUTSIDE, https_proxy=NO_OUTSIDE,
               NO_PROXY=NO_PROXY_FOR, no_proxy=NO_PROXY_FOR)
    return env


def clean_env(data: str, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment for the demo seed, server and browser run: kept_env (nothing from the caller's setup that could
    point it at real data or carry a credential), its own folder and SQLite database, and no syncing."""
    env = kept_env(base)
    env.update(RUNWAY_DATA=data, RUNWAY_NO_SYNC="1", PYTHONUNBUFFERED="1")
    return env


# The signed-in demo server: the same demo data with sign-in on, for the flows that need a sign-in. Its
# issuer is never contacted: nobody signs in, the browser is handed the session seed_session made (its token passed in
# SESSION_ENV). Only ever this loopback server and its throwaway database.
SESSION_ENV = "RUNWAY_VERIFY_SESSION"
DEMO_EMAIL = "demo@example.com"


def signed_in_env(env: dict[str, str], public_url: str) -> dict[str, str]:
    return {**env, "OIDC_ISSUER": "http://127.0.0.1:9/verify-sign-in", "OIDC_CLIENT_ID": "runway-verify",
            "RUNWAY_PUBLIC_URL": public_url, "OIDC_ALLOWED_EMAILS": DEMO_EMAIL}


# The services' keys a demo server starts with, as the environment variables they're set as: all made up, and none of them
# the caller's (KEPT_ENV leaves those out). Always Google's OAuth client, for the demo's connected mailbox, and the store
# lookup's Apple Maps key, whose switch the demo leaves off. A flow's "keys" (tools/control start --keys) asks for more:
# "set" adds Plaid's and Carta's (not there otherwise: a sync would then ask Plaid, which nothing stands in for), and
# "saved" also saves all nine in the demo's database, as when they were typed into Settings, with a Finnhub and a Realie
# key that are only there: Settings' "Keys still saved in Runway".
KEYS = ("set", "saved")
_GOOGLE = {"GOOGLE_CLIENT_ID": "000000000000-demo.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "demo-not-a-secret"}
_PLAID_AND_CARTA = {"PLAID_CLIENT_ID": "demo-plaid-client", "PLAID_SECRET": "demo-not-a-secret",
                    "CARTA_CLIENT_ID": "demo-carta-client", "CARTA_CLIENT_SECRET": "demo-not-a-secret"}
_SAVED_ONLY = {"finnhub_api_key": "demo-not-a-key", "realie_api_key": "demo-not-a-key"}


def key_env(keys: str | None = None) -> dict[str, str]:
    """The made-up service keys of a demo server, as its environment variables: `keys` is one of KEYS, or None for what
    every one gets. The Apple Maps private key is made afresh each time, and signs nothing Apple would take."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())   # nosemgrep: python.cryptography.security.insufficient-ec-key-size.insufficient-ec-key-size -- Apple's ES256 tokens require P-256, and this is a throwaway demo key
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    maps = {"MAPKIT_TEAM_ID": "A1B2C3D4E5", "MAPKIT_KEY_ID": "F6G7H8I9J0", "MAPKIT_PRIVATE_KEY": pem}
    return {**_GOOGLE, **maps, **(_PLAID_AND_CARTA if keys else {})}


def save_keys() -> int:
    """`python -m runway.verify save-keys`, which `serve --keys saved` runs in its demo server's environment: saves the
    keys set there in the demo's database too, and _SAVED_ONLY's. Only ever a demo server's own SQLite database."""
    if os.environ.get(FROZEN_CLOCK_ENV) != "1" or os.environ.get("DATABASE_URL"):
        print("verify: save-keys is only for a demo server's own data (serve --keys saved runs it)", file=sys.stderr)
        return 2
    from .domain import storelookup  # noqa: F401  (tidies the Apple Maps ones, so what's saved is what the server uses)
    from .storage import db, env_keys
    from .storage import settings_keys as sk
    with db.session() as conn:
        for key in sk.SERVICE_KEYS:
            if value := env_keys.read(key) or _SAVED_ONLY.get(key):
                db.set_setting(conn, key, value)
    return 0


def seed_session(conn, token: str) -> None:
    """`run.py demo --signed-in`: a signed-in browser for the signed-in demo server, with the token in SESSION_ENV."""
    from sqlalchemy import insert

    from . import oidc
    from .storage.models import AuthSession
    now = time.time()
    conn.execute(insert(AuthSession).values(token_hash=oidc.session_key(token), sub="demo", email=DEMO_EMAIL, name="Demo",
                                            created=now, expires=now + 86400))
    oidc.remember_user(conn, "demo", DEMO_EMAIL, "Demo", "Demo", now)


def server_command(port: int) -> list[str]:
    """run.py on the loopback address only: without --host it takes RUNWAY_HOST, and a demo server shouldn't listen on
    every address (nor refuse to start for lack of the sign-in that clean_env removes)."""
    return [sys.executable, os.path.join(ROOT, "run.py"), "--host", "127.0.0.1", "--port", str(port), "--no-sync"]


_PR_SET_PDEATHSIG = 1


def die_with_parent(parent: int | None = None, sig: int = signal.SIGTERM) -> None:
    """Asks Linux to send this process `sig` when the process that started it ends, however it ends (killed included), so
    a demo server (or the browser run) never outlives the run that started it. Kept across exec. Best effort elsewhere.
    Called first thing in the child. `parent`: the pid that started it, taken before it did: when that process already
    ended (before the request was made, which then watches whoever took the child in), the child is sent `sig` now."""
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_PDEATHSIG, int(sig))
    if parent is not None and os.getppid() != parent:
        os.kill(os.getpid(), sig)


def server_env(data: str, port: int, lib: str, signed_in: bool, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of an item's demo server on `data`: clean_env, under the frozen clock, and for a signed-in one the
    sign-in at its own address (localhost: the browser keeps its session cookie there). Never the session's token."""
    env = frozen_env(clean_env(data, {k: v for k, v in (os.environ if base is None else base).items() if k != SESSION_ENV}), lib)
    return signed_in_env(env, f"http://localhost:{port}") if signed_in else env


# The stand-in services. With FAKES_ENV=1 (run.py verify and tools/control start set it), `serve` starts two beside each
# demo server, on loopback ports of their own (tests/fakes/): a SimpleFIN bridge over real TLS, so connecting it, Sync
# now and a sync that fails can be driven in the app, and the price service, so a price refresh brings back the demo's
# prices. That demo server alone is told about them (fakes_env); every other outbound request still goes to the dead
# proxy. They hold made-up data only, end with the demo server (die_with_parent) and leave nothing outside its folder.
FAKES_ENV = "RUNWAY_VERIFY_FAKES"
FAKES_DIR = "fakes"         # in the demo server's data folder: the bridge's throwaway authority and the bundle with it
FAKES_FILE = "fakes.json"   # there too: where the stand-ins listen, for verify.mjs and tools/control (a flow's `bank` step)
FAKE_START_WAIT = 30.0      # seconds a stand-in gets to say it is listening
STAND_IN_ENV = "RUNWAY_SIMPLEFIN_STAND_IN"   # runway/providers/simplefin.py's STAND_IN_ENV (tests/test_verify_fakes.py checks)


class FakesFailed(Exception):
    """A stand-in service didn't start."""


FAKE_PROCESSES: list[subprocess.Popen[bytes]] = []   # the stand-ins this process started (a test stops them through it)


def _start_fake(module: str, args: list[str], parent: int, wait: float) -> dict[str, Any]:
    """Starts tests/fakes/<module>.py and returns the line of JSON it prints once it is listening, with its pid. It gets
    kept_env (no credential, the dead proxy) and the real clock, and ends when `parent` does. Its errors go where this
    process's do."""
    if not os.path.isfile(os.path.join(ROOT, "tests", "fakes", f"{module}.py")):
        raise FakesFailed(f"verify: tests/fakes/{module}.py isn't here: {FAKES_ENV}=1 needs the repository's tests/ folder")
    proc = subprocess.Popen([sys.executable, "-m", f"tests.fakes.{module}", *args], cwd=ROOT, env=kept_env(),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            preexec_fn=lambda: die_with_parent(parent))   # (single-threaded here; a prctl call and a check)
    assert proc.stdout is not None
    fd, line, end = proc.stdout.fileno(), b"", time.monotonic() + wait
    try:
        while not line.endswith(b"\n"):
            left = end - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                proc.kill()
                raise FakesFailed(f"verify: the stand-in {module} wasn't listening after {wait:.0f} seconds")
            chunk = os.read(fd, 4096)
            if not chunk:   # it ended (its error is in this process's stderr)
                raise FakesFailed(f"verify: the stand-in {module} ended before it was listening (exit {proc.wait()})")
            line += chunk
        ready = json.loads(line)
    except ValueError:
        proc.kill()
        raise FakesFailed(f"verify: the stand-in {module} said {line[:200]!r}, not where it listens") from None
    finally:
        proc.stdout.close()   # it prints nothing more
    if not isinstance(ready, dict):
        proc.kill()
        raise FakesFailed(f"verify: the stand-in {module} said {line[:200]!r}, not where it listens")
    FAKE_PROCESSES.append(proc)
    return {**ready, "pid": proc.pid}


def start_fakes(data: str, parent: int, wait: float = FAKE_START_WAIT) -> dict[str, Any]:
    """Starts the stand-ins for the demo server on `data`, and returns where they are:
    {"simplefin": {name, address, port, ca, bundle, pid}, "prices": {address, port, url, pid}}, also written to
    <data>/FAKES_FILE. Everything they leave on disk is under <data>/FAKES_DIR: the bridge's throwaway authority (its
    certificate only: it may sign for the bridge's made-up name alone, tests/fakes/certs.py) and the bundle the demo
    server trusts, the system's certificates plus that authority. They end when `parent` does. FakesFailed when one
    doesn't start."""
    folder = os.path.join(data, FAKES_DIR)
    os.mkdir(folder, 0o700)
    bridge = _start_fake("simplefin_server", ["--dir", folder, "--today", FROZEN_DAY], parent, wait)
    prices = _start_fake("prices_server", ["--today", FROZEN_DAY], parent, wait)
    for key in ("name", "address", "port", "ca", "bundle"):
        if key not in bridge:
            raise FakesFailed(f"verify: the stand-in simplefin_server didn't say its {key}")
    if "url" not in prices:
        raise FakesFailed("verify: the stand-in prices_server didn't say its url")
    fakes = {"simplefin": bridge, "prices": prices}
    fd = os.open(os.path.join(data, FAKES_FILE), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(fakes, f)
    return fakes


def fakes_env(env: Mapping[str, str], fakes: Mapping[str, Any]) -> dict[str, str]:
    """A demo server's environment with its stand-ins (start_fakes): the bridge's made-up name opened at its loopback
    port (simplefin.py's stand-in), reached directly (the one addition to NO_PROXY; everything else still goes to the
    dead proxy) and trusted through a bundle of the system's certificates plus its throwaway authority; and the price
    service at the stand-in's address."""
    bridge = fakes["simplefin"]
    direct = f"{env.get('NO_PROXY', NO_PROXY_FOR)},{bridge['name']}"
    return {**env, "SSL_CERT_FILE": bridge["bundle"], "NO_PROXY": direct, "no_proxy": direct,
            STAND_IN_ENV: f"{bridge['name']}={bridge['address']}:{bridge['port']}", "RUNWAY_PRICES_URL": fakes["prices"]["url"]}


def serve(argv: list[str]) -> int:
    """`python -m runway.verify serve --parent PID --seed S --data D --port P [--signed-in] [--keys set|saved]`: what
    verify.mjs (PID) runs for each page, flow and check. Copies the seeded data S into D, a new folder (one that exists is
    refused: no item shares another's data), and becomes the demo server on it (exec), on port P, its output in
    D/server.log. With --keys it starts with more made-up service keys (KEYS). With FAKES_ENV=1 it first starts the
    stand-in services beside it (start_fakes). It ends when verify.mjs does (die_with_parent, asked for
    before anything else, so even one killed while this copies), and the stand-ins with it; ended before the exec, it
    removes the copy it made."""
    p = argparse.ArgumentParser(prog="python -m runway.verify serve")
    p.add_argument("--parent", type=int, required=True)
    p.add_argument("--seed", required=True)
    p.add_argument("--data", required=True)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--signed-in", action="store_true")
    p.add_argument("--keys", choices=KEYS)
    a = p.parse_args(argv)
    made = [False]   # D is this process's own copy (not a folder that was already there)

    def ended(signum: int, _frame: object) -> None:   # until the exec, which puts the default back
        if made[0]:
            shutil.rmtree(a.data, ignore_errors=True)
        os._exit(128 + signum)
    signal.signal(signal.SIGTERM, ended)
    die_with_parent(a.parent)
    lib = find_libfaketime()
    if not lib:
        print(libfaketime_missing_message(), file=sys.stderr)
        return 2
    try:
        made[0] = not os.path.lexists(a.data)
        shutil.copytree(a.seed, a.data)   # FileExistsError for a folder that's already there
    except OSError as e:
        if made[0]:
            shutil.rmtree(a.data, ignore_errors=True)
        print(f"verify: couldn't copy the demo data into {a.data}: {e.strerror or e}", file=sys.stderr)
        return 2
    log = os.open(os.path.join(a.data, "server.log"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.dup2(log, 1)
    os.dup2(log, 2)
    os.close(log)
    os.chdir(ROOT)
    command = server_command(a.port)
    env = {**server_env(a.data, a.port, lib, a.signed_in), **key_env(a.keys)}
    me = os.getpid()
    if a.keys == "saved" and subprocess.run([sys.executable, "-m", "runway.verify", "save-keys"], cwd=ROOT, env=env,
                                            preexec_fn=lambda: die_with_parent(me)).returncode:
        return 2   # (why is in server.log, as below)
    if os.environ.get(FAKES_ENV) == "1":
        try:
            env = fakes_env(env, start_fakes(a.data, me))
        except (FakesFailed, OSError) as e:   # said in server.log, whose end verify.mjs prints before it removes the folder
            print(str(e) if isinstance(e, FakesFailed) else f"verify: couldn't start the stand-in services: {e.strerror or e}", file=sys.stderr)
            return 2
    os.execve(command[0], command, env)
    return 1   # (execve doesn't return)


# What make verify seeds (run.py demo's options): every page and flow runs on the demo data with all of them.
SEED_OPTIONS = ("ai-buttons", "investments", "receipt", "subcategories", "mailbox", "signed-in")


def seed_demo(folder: str, lib: str, options: tuple[str, ...] | list[str] = SEED_OPTIONS,
              token: str = "") -> subprocess.CompletedProcess[str]:
    """`run.py demo` with these of SEED_OPTIONS, into `folder` (its own SQLite database), under the frozen clock. With
    "signed-in", the session it adds is for `token`. ValueError for an option that isn't one of SEED_OPTIONS."""
    if unknown := sorted(set(options) - set(SEED_OPTIONS)):
        raise ValueError(f"verify: unknown seed option {', '.join(unknown)} (one of {', '.join(SEED_OPTIONS)})")
    env = {**frozen_env(clean_env(folder), lib), **({SESSION_ENV: token} if "signed-in" in options else {})}
    return subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), "demo", *(f"--{o}" for o in SEED_OPTIONS if o in options)],
                          env=env, cwd=ROOT, capture_output=True, text=True)


def seed(argv: list[str]) -> int:
    """`python -m runway.verify seed --data D [--investments ...]`: the demo data make verify seeds, or some of it, made
    in D (a new folder) under the frozen clock, for frontend/verify/control.mjs's session, which serves copies of it
    with `serve`. A signed-in seed's session is for the token in RUNWAY_VERIFY_SESSION."""
    p = argparse.ArgumentParser(prog="python -m runway.verify seed")
    p.add_argument("--data", required=True)
    for o in SEED_OPTIONS:
        p.add_argument(f"--{o}", action="store_true")
    a = p.parse_args(argv)
    options = [o for o in SEED_OPTIONS if getattr(a, o.replace("-", "_"))]
    token = os.environ.get(SESSION_ENV, "")
    if "signed-in" in options and not token:
        print(f"verify: --signed-in needs the session's token in {SESSION_ENV}", file=sys.stderr)
        return 2
    lib = find_libfaketime()
    if not lib:
        print(libfaketime_missing_message(), file=sys.stderr)
        return 2
    try:
        os.makedirs(a.data)   # a new folder: never on top of data that's already there
    except OSError as e:
        print(f"verify: couldn't make {a.data} for the demo data: {e.strerror or e}", file=sys.stderr)
        return 2
    done = seed_demo(a.data, lib, options, token)
    if done.returncode:
        shutil.rmtree(a.data, ignore_errors=True)
        print(f"verify: couldn't fill the demo database:\n{done.stdout}{done.stderr}", file=sys.stderr)
        return 2
    return 0


# --- Sharing the machine -------------------------------------------------------------------------------------------

def _span(seconds: float) -> str:
    return f"{seconds / 60:.0f} minutes" if seconds >= 120 else f"{seconds:.0f} seconds"


def lock_holders(fd: int, locks: str = "/proc/locks") -> set[int]:
    """The processes holding a lock on fd's file, from /proc/locks (empty when it can't be read)."""
    st = os.fstat(fd)
    me = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}"
    out = set()
    try:
        with open(locks) as f:
            for line in f:
                parts = line.split()
                if "->" in parts:   # a waiter, listed under the holder
                    continue
                if len(parts) > 5 and parts[5] == me and parts[4].isdigit():
                    out.add(int(parts[4]))
    except OSError:
        pass
    return out


def ancestors(pid: int | None = None) -> set[int]:
    """pid (this process by default) and the processes that started it, up to init."""
    out, pid = set(), os.getpid() if pid is None else pid
    while pid > 1 and pid not in out:
        out.add(pid)
        try:
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return out


def _cmdline(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()[:120] or "?"
    except OSError:
        return "?"


class MachineBusy(Exception):
    """Another run held the machine-wide lock for longer than this one would wait."""


class LockUnusable(Exception):
    """The lock path is something other than a regular file (a symlink, a directory, a FIFO) or can't be opened."""


# Opened without following a symlink, and without blocking on a FIFO: in a shared /tmp another user could put either at
# the lock's name, and the holder truncates and writes the file it opens.
_LOCK_FLAGS = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def _open_lock(path: str) -> int:
    """The lock file's descriptor: made if missing, readable and writable by every user (each user's run on the machine
    takes the same lock), and always a regular file at `path` itself. LockUnusable otherwise."""
    try:
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | _LOCK_FLAGS, 0o666)   # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions -- the lock holds only a pid and a path, no data; every user's run must be able to take it; opened O_NOFOLLOW and checked to be a regular file
            writable = True
        except PermissionError:   # another user's file, made before the chmod below: flock works on a file opened to read
            fd, writable = os.open(path, os.O_RDONLY | _LOCK_FLAGS), False
    except OSError as e:   # ELOOP: a symlink at the path; anything else that keeps it from being opened
        raise LockUnusable(f"verify: can't use the machine lock {path} ({e.strerror}): it must be a regular file, not a "
                           "symlink. Remove it, or set RUNWAY_VERIFY_LOCK to another path") from None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise LockUnusable(f"verify: can't use the machine lock {path}: it isn't a regular file (a directory or a FIFO?). "
                           "Remove it, or set RUNWAY_VERIFY_LOCK to another path")
    if writable:
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o666)   # nosemgrep: python.lang.security.audit.insecure-file-permissions.insecure-file-permissions -- so another user's run on the machine can take the lock too; it holds only a pid and a path
    return fd


@contextlib.contextmanager
def machine_lock(path: str | None = None, max_wait: float | None = None, *, say: Callable[[str], None] = print,
                 poll: float = 1.0, now: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> Iterator[None]:
    """Holds the machine-wide verify lock for the block: waits (saying so, and who holds it) while another run has it, up
    to max_wait seconds, then raises MachineBusy. The holder writes who it is into the file for the next one to read."""
    path = path or LOCK_FILE
    max_wait = LOCK_WAIT if max_wait is None else max_wait
    fd = _open_lock(path)
    try:
        start, told = now(), None
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                holders = lock_holders(fd)
                if holders & ancestors():   # `flock <file> make verify`: the run it started is the one holding it
                    yield
                    return
                waited = now() - start
                holder = os.pread(fd, 300, 0).decode(errors="replace").strip() or ", ".join(
                    f"pid {p}: {_cmdline(p)}" for p in sorted(holders)) or "another process"
                if waited >= max_wait:
                    raise MachineBusy(f"verify: another verify ({holder}) has held the machine for {_span(waited)}; "
                                      f"gave up waiting (RUNWAY_VERIFY_LOCK_WAIT sets how long, in seconds)") from None
                if told is None or now() - told >= 60:
                    say(f"verify: another verify is running on this machine ({holder}), waiting... "
                        f"({_span(waited)} so far, {_span(max_wait)} at most)")
                    told = now()
                sleep(poll)
        with contextlib.suppress(OSError):
            os.ftruncate(fd, 0)
            os.pwrite(fd, f"pid {os.getpid()} in {ROOT}, since {time.strftime('%H:%M:%S')}".encode(), 0)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                os.ftruncate(fd, 0)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def cpu_count() -> int:
    try:
        return len(os.sched_getaffinity(0)) or 1
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def load_per_cpu(load: Callable[[], tuple[float, float, float]] = os.getloadavg, cpus: Callable[[], int] = cpu_count) -> float:
    """The last minute's load average per CPU: 1.0 is a machine that's just busy, 10 one where each CPU has ten takers."""
    try:
        return load()[0] / max(1, cpus())
    except OSError:
        return 0.0


def _running(path: str = "/proc/loadavg") -> int:
    """The tasks running or ready to run this moment, from /proc/loadavg's "running/total" (counting this one)."""
    with open(path) as f:
        return int(f.read().split()[3].split("/")[0])


def busy_now(samples: int = 20, every: float = 0.1, *, running: Callable[[], int] = _running, cpus: Callable[[], int] = cpu_count,
             sleep: Callable[[float], None] = time.sleep) -> float:
    """The CPUs other work keeps busy now, per CPU: the tasks ready to run (not counting this one), averaged over a couple
    of seconds. Not the minute's load average, which still counts a run that ended a minute ago (a `make verify` right
    after another would see its own last run and take fewer workers). The minute's average where this can't be read."""
    try:
        counts = []
        for i in range(samples):
            counts.append(max(0, running() - 1))
            if i < samples - 1:
                sleep(every)
        return sum(counts) / len(counts) / max(1, cpus())
    except (OSError, ValueError, IndexError):
        return load_per_cpu(cpus=cpus)


def wait_for_quiet(max_wait: float | None = None, *, busy: float = BUSY, say: Callable[[str], None] = print,
                   load: Callable[[], float] = load_per_cpu, poll: float = 5.0, now: Callable[[], float] = time.monotonic,
                   sleep: Callable[[float], None] = time.sleep) -> float:
    """Waits while the machine is busier than `busy` per CPU, up to max_wait seconds, and returns the load it starts at
    (a run that starts busy anyway scales its waits by it)."""
    max_wait = LOAD_WAIT if max_wait is None else max_wait
    start, told = now(), None
    while (ratio := load()) > busy and now() - start < max_wait:
        if told is None or now() - told >= 60:
            say(f"verify: the machine is busy (load {ratio:.1f} per CPU, more than {busy}), waiting for it to settle... "
                f"({_span(now() - start)} so far, {_span(max_wait)} at most)")
            told = now()
        sleep(poll)
    if ratio > busy:
        say(f"verify: still busy (load {ratio:.1f} per CPU) after {_span(max_wait)}; going ahead with longer waits")
    return ratio


def time_scale(ratio: float, attempt: int = 1) -> float:
    """How much longer than on an idle machine each wait may take: the load per CPU (at least 1, at most MAX_SCALE),
    times the attempt, so a retry is also more patient."""
    return round(min(MAX_SCALE, max(1.0, ratio)) * attempt, 2)


def requested_jobs(env: Mapping[str, str] | None = None) -> int | None:
    """VERIFY_JOBS: the number of workers asked for, or None for the default. ValueError for anything but a whole number
    of 1 or more."""
    text = (os.environ if env is None else env).get(JOBS_ENV, "").strip()
    if not text:
        return None
    if not text.isdigit() or int(text) < 1:
        raise ValueError(f"verify: {JOBS_ENV} is a whole number of workers, 1 or more (1 runs one page or flow at a time), not {text!r}")
    return int(text)


def worker_count(requested: int | None, ratio: float, cpus: int) -> int:
    """How many workers run at once. Asked for (VERIFY_JOBS): that many. Otherwise one per CPU the machine has to spare,
    at most MAX_JOBS: each worker keeps about a CPU busy (its browser and its demo server), so the work already on the
    machine (`ratio`, per CPU: busy_now) takes its share of the CPUs first, and a busy machine runs one at a time. A worker the
    machine has no CPU for would only make every page slower, and the slow ones time out."""
    if requested is not None:
        return requested
    spare = math.floor(cpus * (1 - ratio) + 0.5)   # the CPUs the load leaves, rounded: 4 CPUs at 0.3 per CPU leave 3
    return max(1, min(MAX_JOBS, cpus, spare))


def verify_holder(path: str | None = None) -> str | None:
    """Who holds the machine's verify lock now ("pid … in …"), or None when nobody does. Only looks (/proc/locks): never
    takes it, so a waiting `make verify` isn't held up by the look."""
    path = path or LOCK_FILE
    try:
        fd = os.open(path, os.O_RDONLY | _LOCK_FLAGS)
    except OSError:
        return None   # no lock file (no run since the machine started), or one that isn't a file: nothing holds it
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode) or not (holders := lock_holders(fd)):
            return None
        return os.pread(fd, 300, 0).decode(errors="replace").strip() or ", ".join(f"pid {p}: {_cmdline(p)}" for p in sorted(holders))
    finally:
        os.close(fd)


def status() -> dict[str, Any]:
    """`python -m runway.verify status`: what frontend/verify/control.mjs checks before it starts a session, as JSON: the
    frozen clock (libfaketime, the day), how busy the machine is now (busy_now, against BUSY) and whether a make verify
    is running (it never takes the lock: a session is long-lived)."""
    ratio = busy_now()
    return {"libfaketime": find_libfaketime(), "libfaketime_install": LIBFAKETIME_INSTALL, "frozen_day": FROZEN_DAY,
            "frozen_time": FROZEN_TIME, "cpus": cpu_count(), "busy_per_cpu": round(ratio, 2), "busy_limit": BUSY,
            "busy": ratio > BUSY, "verify_running": verify_holder()}


def load_with(ratio: float, jobs: int, cpus: int) -> float:
    """The load per CPU a run should expect once its own workers are running: what's there now plus a CPU per worker
    (each one's browser and server), for scaling its waits (time_scale)."""
    return ratio + jobs / max(1, cpus)


# --- A run -----------------------------------------------------------------------------------------------------------

class RunLog:
    """What the run prints, also written to a log file of its own (never a fixed name another run could share)."""

    def __init__(self, folder: str | None = None, keep: int = KEEP_LOGS, out: TextIO | None = None):
        folder = folder or LOGS
        os.makedirs(folder, exist_ok=True)
        old = sorted(f for f in os.listdir(folder) if f.startswith("verify-") and f.endswith(".log"))
        for f in old[:max(0, len(old) - keep + 1)]:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(folder, f))
        now = time.time()   # the name sorts by when the run started: the oldest are the ones cleared
        stamp = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.{int(now * 1e6) % 1_000_000:06d}"
        self.path = os.path.join(folder, f"verify-{stamp}-{os.getpid()}.log")
        self._file = open(self.path, "x", encoding="utf-8")   # noqa: SIM115 -- open for the run, closed by close()
        self._out = out or sys.stdout

    def say(self, line: str, err: bool = False) -> None:
        print(line, file=sys.stderr if err else self._out, flush=True)
        self._file.write(line + "\n")
        self._file.flush()

    def close(self) -> None:
        self._file.close()


def _plain(item: str) -> str:
    return item.split(":", 1)[-1]


def summary(failed: dict[str, list[str]], flaky: dict[str, list[str]], total: int) -> list[str]:
    """The lines that end a run: what failed and why (the first problem of each), and what passed only on a retry."""
    lines = []
    for item, problems in sorted(flaky.items()):
        lines.append(f"  flaky: {item} failed, then passed when run again: {problems[0] if problems else ''}")
    for item, problems in sorted(failed.items()):
        lines.append(f"  FAIL: {item}: {problems[0] if problems else 'failed'}")
        lines.extend(f"        {p}" for p in problems[1:4])
    if failed:
        lines.append(f"verify: FAILED: {len(failed)} of {total} pages and flows ({', '.join(_plain(i) for i in sorted(failed))}), "
                     f"after up to {ATTEMPTS} attempts each. screenshots/ is untouched; artifacts/verify/ has the report, each failed "
                     "step's -FAILED- image and, under unverified/, what was captured")
    else:
        lines.append(f"verify: OK, {total} pages and flows")
    return lines


# An item's latest result: (the folder its round wrote to, verify.mjs's entry for it: id, ok, files, failed_files, problems).
Result = tuple[str, dict[str, Any]]


def publish(out: str, results: dict[str, Result], report: dict[str, Any], stage_id: str) -> None:
    """Swaps out's contents for this run's at once (built in a new folder beside it, then renamed into place). The images
    go at the top only when every item passed (report["ok"], and then report["files"] lists them); after a failure they go
    under unverified/, beside the report and the failed steps' -FAILED- images, so nothing from a failed run can pass
    for a result (tools/sync_screenshots.py reads the report, and copies nothing from a failed run)."""
    parent = os.path.dirname(out)
    os.makedirs(parent, exist_ok=True)
    stage = os.path.join(parent, f".verify-new-{stage_id}")
    shutil.rmtree(stage, ignore_errors=True)
    images = stage if report["ok"] else os.path.join(stage, "unverified")
    os.makedirs(images)
    files = []
    for folder, item in results.values():
        for f in item.get("files", []):
            if os.path.isfile(src := os.path.join(folder, f)):
                shutil.copyfile(src, os.path.join(images, f))
                files.append(f)
        for f in item.get("failed_files", []):
            if os.path.isfile(src := os.path.join(folder, f)):
                shutil.copyfile(src, os.path.join(stage, f))
        if "first_run" in item:   # --twice: the first run's version of each image that came out different
            first_folder, differ = item.pop("first_run")
            os.makedirs(first := os.path.join(stage, "unverified", "first-run"), exist_ok=True)
            for f in differ:
                shutil.copyfile(os.path.join(first_folder, f), os.path.join(first, f))
    report["files"] = sorted(files) if report["ok"] else []
    with open(os.path.join(stage, "report.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    old = os.path.join(parent, f".verify-old-{stage_id}")
    if os.path.exists(out):
        os.rename(out, old)
    os.rename(stage, out)
    shutil.rmtree(old, ignore_errors=True)


def run(pages: list[str], twice: bool = False) -> int:
    frontend = os.path.join(ROOT, "frontend")
    if not os.path.isdir(os.path.join(frontend, "node_modules", "@playwright")):
        print("verify: the web app's packages aren't installed. Run: cd frontend && npm ci", file=sys.stderr)
        return 2
    if not os.path.isfile(os.path.join(ROOT, "runway", "static", "app", "index.html")):
        print("verify: the web app isn't built. Run: cd frontend && npm run build (make verify does it)", file=sys.stderr)
        return 2
    node = shutil.which("node")
    if not node:
        print("verify: Node isn't installed (the web app needs it too).", file=sys.stderr)
        return 2
    lib = find_libfaketime()
    if not lib:
        print(libfaketime_missing_message(), file=sys.stderr)
        return 2
    try:
        requested = requested_jobs()
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    log = RunLog()
    log.say(f"verify: this run's log is {log.path}")
    try:
        with machine_lock(say=log.say):
            ratio = wait_for_quiet(say=log.say)
            jobs = worker_count(requested, busy_now() if requested is None else 0.0, cpu_count())
            return _run(pages, twice, node, lib, ratio, jobs, log)
    except MachineBusy as e:
        log.say(str(e), err=True)
        return 3
    except LockUnusable as e:
        log.say(str(e), err=True)
        return 2
    finally:
        log.say(f"verify: log in {log.path}")
        log.close()


def retrying(run_round: Callable[[int, list[str] | None], dict[str, Any] | None], say: Callable[[str], None] = print,
             attempts: int = ATTEMPTS) -> tuple[dict[str, Result], dict[str, list[str]], list[str]] | None:
    """Runs a round (`run_round(attempt, only)`: verify.mjs on fresh servers and data, only those items when given), then
    the items that failed again, up to `attempts` rounds in all. Returns each item's last result, the items that passed
    only on a retry (with the problems they had), and the items the run covers; None when a round can't run at all."""
    results: dict[str, Result] = {}
    flaky: dict[str, list[str]] = {}
    planned: list[str] = []
    pending: list[str] | None = None   # None: everything the pages select
    for attempt in range(1, attempts + 1):
        # A round that died before it said what it covers ("run") is run again whole.
        report = run_round(attempt, None if pending is None or "run" in pending else pending)
        if report is None:
            return None
        if not planned or "run" in planned:
            planned = [i["id"] for i in report["items"]]
            results.pop("run", None)
        for item in report["items"]:
            before = results.get(item["id"])
            if item["ok"] and before and not before[1]["ok"]:
                flaky[item["id"]] = before[1]["problems"]
            results[item["id"]] = (report["out"], item)
        pending = sorted(i for i, (_, item) in results.items() if not item["ok"])
        if not pending:
            break
        if attempt < attempts:
            say(f"verify: {len(pending)} failed ({', '.join(_plain(i) for i in pending)}): running "
                f"{'it' if len(pending) == 1 else 'them'} again on a fresh copy of the demo data (attempt {attempt + 1} of {attempts})")
    return results, flaky, planned


def _run(pages: list[str], twice: bool, node: str, lib: str, ratio: float, jobs: int, log: RunLog) -> int:
    work = tempfile.mkdtemp(prefix="runway-verify-")
    seed = os.path.join(work, "seed")
    os.makedirs(seed)
    token = secrets.token_urlsafe(32)
    try:
        seeded = seed_demo(seed, lib, SEED_OPTIONS, token)
        if seeded.returncode:
            log.say(f"verify: couldn't fill the demo database:\n{seeded.stdout}{seeded.stderr}", err=True)
            return 2

        known: list[str] = []   # every page, flow and check there is (verify.mjs's all_items), for the sync

        def run_round(attempt: int, only: list[str] | None, name: str = "", workers: int = jobs, reverse: bool = False) -> dict[str, Any] | None:
            scale = time_scale(load_with(max(ratio, load_per_cpu()), workers, cpu_count()), attempt)
            got = _round(os.path.join(work, name or f"round-{attempt}"), seed, pages, only, scale, attempt, node, token, log,
                         workers, reverse)
            if got and got.get("all_items") and not known:
                known.extend(got["all_items"])
            return got

        done = retrying(run_round, log.say)
        if done is None:
            return 2
        results, flaky, planned = done
        if twice and all(item["ok"] for _, item in results.values()):
            # One at a time and in the opposite order, whatever the first run did: an image that depends on the number of
            # workers, on the order or on what ran before it differs.
            log.say("verify: --twice: everything again, on fresh data, one at a time and in reverse order, to check each image "
                    "comes out byte for byte the same")
            again = run_round(2, None, "again", workers=1, reverse=True)
            if again is None:
                return 2
            for item in again["items"]:
                first = results.get(item["id"])
                differ = differing(first[0], again["out"], first[1]["files"]) if first else []
                if not item["ok"] or differ:
                    problems = [f"the same tree gave different images the second time: {', '.join(differ)}"] if differ else item["problems"]
                    # Both versions are kept, for comparing: the second run's under unverified/, the first's under unverified/first-run/.
                    first_run = {"first_run": (first[0], differ)} if first and differ else {}
                    results[item["id"]] = (again["out"], {**item, "ok": False, "problems": problems, **first_run})
        failed = {i: item["problems"] for i, (_, item) in results.items() if not item["ok"]}
        ok = not failed and bool(results)
        report = {"ok": ok, "limited": bool(pages), "pages": pages, "items": planned, "failed": failed, "flaky": flaky,
                  "attempts": ATTEMPTS, "load_per_cpu": round(ratio, 2), "jobs": jobs, "log": log.path, "all_items": known}
        publish(OUT, results, report, os.path.basename(log.path).removesuffix(".log"))
        for line in summary(failed, flaky, len(planned)):
            log.say(line, err=line.lstrip().startswith(("FAIL", "verify: FAILED")))
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


def differing(first: str, second: str, files: list[str]) -> list[str]:
    """The images that aren't byte for byte the same in the two folders (or missing from the second)."""
    out = []
    for f in files:
        b = os.path.join(second, f)
        with open(os.path.join(first, f), "rb") as x:
            if not os.path.isfile(b):
                out.append(f)
                continue
            with open(b, "rb") as y:
                if x.read() != y.read():
                    out.append(f)
    return out


def round_command(node: str, seed: str, folder: str, out: str, pages: list[str], only: list[str] | None, scale: float,
                  attempt: int, workers: int, reverse: bool = False) -> list[str]:
    """verify.mjs's command line for a round: every item on a demo server of its own (`serve`, run by this Python) on a
    copy of `seed` made under `folder`, `workers` at once."""
    return [node, os.path.join(ROOT, "frontend", "verify", "verify.mjs"), "--seed", seed, "--work", folder, "--python", sys.executable,
            "--out", out, "--jobs", str(workers), "--day", FROZEN_DAY, "--time-scale", str(scale), "--attempt", str(attempt),
            *(["--reverse"] if reverse else []), *(["--only", ",".join(only)] if only else []), *pages]


def _round(folder: str, seed: str, pages: list[str], only: list[str] | None, scale: float, attempt: int, node: str, token: str,
           log: RunLog, workers: int = 1, reverse: bool = False) -> dict[str, Any] | None:
    """One pass of the browser over the pages and flows (`only` those items, when given), each on a demo server and a
    fresh copy of the seeded data of its own, `workers` at once. Returns verify.mjs's report, or None for a run that can't
    work (a malformed flow, an unknown page); a run that crashed reports its unfinished items as failed, to be tried again."""
    servers = os.path.join(folder, "servers")
    out = os.path.join(folder, "out")
    os.makedirs(servers)
    log.say(f"verify: attempt {attempt}: {'one page or flow at a time' if workers == 1 else f'{workers} pages and flows at a time'}, "
            f"each on a demo server and a fresh copy of the demo data of its own; waits up to {scale}x as long as on an idle machine")
    # The browser run ends with this one (die_with_parent), and its servers with it, should this process be killed.
    me = os.getpid()
    browser = subprocess.Popen(round_command(node, seed, servers, out, pages, only, scale, attempt, workers, reverse),
                               cwd=os.path.join(ROOT, "frontend"), env={**clean_env(seed), SESSION_ENV: token, FAKES_ENV: "1"},
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                               preexec_fn=lambda: die_with_parent(me))   # (single-threaded here; a prctl call and a check)
    try:
        assert browser.stdout is not None
        for line in browser.stdout:
            log.say(line.rstrip("\n"))
        code = browser.wait()
    finally:
        if browser.poll() is None:   # this process was interrupted: the browser run and its servers go too
            browser.kill()
            browser.wait()
        if browser.stdout:
            browser.stdout.close()
    try:
        with open(os.path.join(out, "report.json")) as f:
            report: dict[str, Any] = json.load(f)
    except (OSError, ValueError):
        if code == 2:
            return None   # verify.mjs refused the run (it said why)
        return _crashed(only, f"the browser run ended with code {code} before it wrote its report")
    if code == 2 and not report.get("items"):
        return None
    if code not in (0, 1):   # it died part way: what it didn't finish is in the report as failed ("not run")
        log.say(f"verify: the browser run ended with code {code}", err=True)
    return {**report, "out": out}


def _crashed(only: list[str] | None, why: str) -> dict[str, Any]:
    return {"out": "", "items": [{"id": i, "ok": False, "files": [], "problems": [why]} for i in (only or ["run"])]}


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        sys.exit(serve(sys.argv[2:]))
    if sys.argv[1:2] == ["seed"]:
        sys.exit(seed(sys.argv[2:]))
    if sys.argv[1:2] == ["save-keys"]:
        sys.exit(save_keys())
    if sys.argv[1:2] == ["status"]:
        print(json.dumps(status()))
        sys.exit(0)
    if sys.argv[1:2] == ["env"]:   # what control.mjs starts its session with: kept_env, never the caller's whole environment
        print(json.dumps(kept_env()))
        sys.exit(0)
    sys.exit("usage: python -m runway.verify serve --parent PID --seed S --data D --port P [--signed-in] [--keys set|saved] "
             "(make verify runs it), "
             "seed --data D [--investments ...], status or env (frontend/verify/control.mjs runs those three)")
