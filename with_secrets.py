#!/usr/bin/env python3
"""The Docker image's entry point: runs a command, first fetching Runway's secrets when an Infisical credential is mounted.

    python with_secrets.py python run.py

Without a file at /run/secrets/infisical the command runs at once, with the environment untouched and nothing contacted.
With one, it signs in to the Infisical at INFISICAL_DOMAIN and asks it for the secrets, trying again until it answers, and
this process then becomes the command (execvpe) with them in its environment: they aren't written to disk, and the credential
and its token aren't passed on. Runway never starts without its secrets (check_nothing_is_missing).

It asks through runway/tls.py, like the rest of Runway, and imports that only when there is a credential, so without one it
adds nothing that could fail or take time. Everything below the first constants is the same in the other apps that use it, so
keep what is Runway's own up there, in ask_infisical's import and in check_nothing_is_missing.

What it logs is a count, an HTTP status or a fixed text: never a value, a token, an address, a path that was set or what
Infisical answered.
"""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import time
from typing import NoReturn

APP = "Runway"
DATABASE_URL = "DATABASE_URL"
DATABASE_FILE = "runway.db"        # in the data folder: the SQLite database Runway uses without DATABASE_URL (storage/db.py)
SECRET_KEY = "RUNWAY_SECRET_KEY"
SECRET_KEY_FILE = "secret.key"     # in the data folder: the key Runway made for itself without RUNWAY_SECRET_KEY (storage/secretbox.py)
DATA_DIR = "RUNWAY_DATA"

CREDENTIAL_FILE = "/run/secrets/infisical"
CLIENT_ID = "INFISICAL_UNIVERSAL_AUTH_CLIENT_ID"
CLIENT_SECRET = "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET"

DOMAIN = "INFISICAL_DOMAIN"
PROJECT_ID = "INFISICAL_PROJECT_ID"
ENVIRONMENT = "INFISICAL_ENVIRONMENT"
SECRET_PATH = "INFISICAL_SECRET_PATH"
SETTINGS = (DOMAIN, PROJECT_ID, ENVIRONMENT, SECRET_PATH)

# What a secret in Infisical can't set: how the command is found and what Python or the linker loads into it.
KEPT_NAMES = ("PATH", "HOME")
KEPT_PREFIXES = ("PYTHON", "LD_", "INFISICAL_")

SIGN_IN_PATH = "/v1/auth/universal-auth/login"
SECRETS_PATH = "/v4/secrets"   # with imported secrets from Infisical v0.158.3 on (docs: Install with Docker)
USABLE_ADDRESS = re.compile(r"https?://[^\s\\@?#]+")
USABLE_TOKEN = re.compile(r"[!-~]+")
LARGEST_ANSWER = 5 * 1024 * 1024
CALL_TIMEOUT = 30   # seconds for a whole request, as are the waits between tries, which double from the first to the longest
FIRST_WAIT = 1
LONGEST_WAIT = 60
UNREADABLE = (AttributeError, KeyError, RecursionError, TypeError, ValueError)   # an answer that isn't what Infisical sends


class ConfigError(Exception):
    """A setting or a file that someone has to correct: Runway doesn't start, and trying again wouldn't help."""


class FetchFailed(Exception):
    """Infisical didn't give the secrets this time: tried again."""


class Stopped(BaseException):
    """The container was asked to stop before Runway started (a BaseException, so nothing on the way up catches it)."""

    def __init__(self, signum: int) -> None:
        super().__init__(signum)
        self.signum = signum


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def read_credential() -> dict[str, str] | None:
    """The machine identity's client id and secret from the mounted file, or None when nothing is mounted."""
    try:
        with open(CREDENTIAL_FILE, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        if os.path.lexists(CREDENTIAL_FILE):
            raise ConfigError(f"{CREDENTIAL_FILE} is a link to a file that isn't there.") from None
        return None
    except IsADirectoryError:
        raise ConfigError(f"{CREDENTIAL_FILE} is a folder. Docker makes one when the host file it should mount doesn't exist.") from None
    except (OSError, UnicodeDecodeError):
        raise ConfigError(f"{CREDENTIAL_FILE} can't be read. It must be a text file that UID {os.getuid()} can read.") from None
    found = {}
    for number, line in enumerate(lines, 1):
        text = line.strip().removeprefix("export ").strip()
        if not text or text.startswith("#"):
            continue
        name, equals, value = text.partition("=")
        if not equals:
            raise ConfigError(f"Line {number} of {CREDENTIAL_FILE} isn't NAME=value.")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found[name.strip()] = value
    for name in (CLIENT_ID, CLIENT_SECRET):
        if not found.get(name) or not found[name].isprintable():
            raise ConfigError(f"{CREDENTIAL_FILE} doesn't hold a usable {name}.")
    return {name: found[name] for name in (CLIENT_ID, CLIENT_SECRET)}


def api_address(domain: str) -> str | None:
    """Where Infisical's API is, from the address someone set (with or without /api or a slash at its end), or None when that
    isn't an address the credential could safely be sent to."""
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(domain)
        if not USABLE_ADDRESS.fullmatch(domain) or not parts.hostname or parts.port == 0:
            return None
    except ValueError:
        return None
    path = parts.path.rstrip("/")
    return f"{parts.scheme}://{parts.netloc}{path if path.endswith('/api') else path + '/api'}"


def read_settings() -> dict[str, str]:
    settings = {name: os.environ.get(name, "").strip() for name in SETTINGS}
    for name in (DOMAIN, PROJECT_ID):
        if not settings[name]:
            raise ConfigError(f"{CREDENTIAL_FILE} is mounted, so {name} must be set.")
    address = api_address(settings[DOMAIN])
    if address is None:
        raise ConfigError(f"{DOMAIN} must be the full address of your Infisical, starting with https:// (or http://).")
    return settings | {DOMAIN: address, ENVIRONMENT: settings[ENVIRONMENT] or "prod", SECRET_PATH: settings[SECRET_PATH] or "/"}


def ask_infisical(step: str, url: str, headers: dict[str, str], body: dict[str, str] | None = None) -> bytes:
    """One request to Infisical and what it answered: a POST with a body, a GET without."""
    import urllib.error
    import urllib.request

    from runway import tls

    class NoRedirects(urllib.request.HTTPRedirectHandler):
        """A redirect could take the credential or the token to another host."""
        def redirect_request(self, *_args: object, **_kwargs: object) -> None:
            return None

    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {"Accept": "application/json", "User-Agent": APP} | headers)
    deadline = time.monotonic() + CALL_TIMEOUT
    try:
        with tls.urlopen(request, CALL_TIMEOUT, allow_http=url.startswith("http://"), handlers=(NoRedirects(),), deadline=deadline) as answer:
            text: bytes = answer.read(LARGEST_ANSWER + 1)
    except urllib.error.HTTPError as e:
        e.close()
        if 300 <= e.code < 400:
            raise FetchFailed(f"Infisical answered {step} with a redirect (HTTP {e.code}), which is never followed. "
                              f"{DOMAIN} must be the address it leads to.") from None
        raise FetchFailed(f"Infisical answered {step} with HTTP {e.code}.") from None
    except tls.NETWORK_ERRORS:
        if time.monotonic() >= deadline:
            raise FetchFailed(f"Infisical didn't answer {step} within {CALL_TIMEOUT} s.") from None
        raise FetchFailed(f"No usable answer from Infisical to {step}. Is it running, and is {DOMAIN} right?") from None
    if len(text) > LARGEST_ANSWER:
        raise FetchFailed(f"Infisical's answer to {step} is too large to be right.")
    return text


def fetch(credential: dict[str, str], settings: dict[str, str]) -> dict[str, str]:
    from urllib.parse import urlencode

    signed_in = ask_infisical("the sign-in", settings[DOMAIN] + SIGN_IN_PATH, {"Content-Type": "application/json"},
                              {"clientId": credential[CLIENT_ID], "clientSecret": credential[CLIENT_SECRET]})
    wanted = {"projectId": settings[PROJECT_ID], "environment": settings[ENVIRONMENT], "secretPath": settings[SECRET_PATH],
              "includeImports": "true", "recursive": "false", "expandSecretReferences": "true", "includePersonalOverrides": "false"}
    return read_secrets(ask_infisical("the request for secrets", f"{settings[DOMAIN]}{SECRETS_PATH}?{urlencode(wanted)}",
                                      {"Authorization": f"Bearer {read_token(signed_in)}"}))


def read_token(answer: bytes) -> str:
    try:
        token = json.loads(answer)["accessToken"]
        if USABLE_TOKEN.fullmatch(token):
            return str(token)
    except UNREADABLE:
        pass
    raise FetchFailed("Infisical answered the sign-in without a token.")


def read_secrets(answer: bytes) -> dict[str, str]:
    """The secrets in Infisical's answer. The folder's own win, then those of the import listed last, as in Infisical."""
    secrets = {}
    seen = set()
    ignored = 0
    try:
        listed = json.loads(answer)
        own_then_imports = [listed, *reversed(listed.get("imports") or [])]
        for entry in [entry for folder in own_then_imports for entry in folder["secrets"]]:
            name = entry["secretKey"]
            if name in seen:
                continue
            seen.add(name)
            if entry.get("secretValueHidden"):
                raise FetchFailed("Infisical hides the secrets' values from this machine identity: it needs permission to read them.")
            value = entry["secretValue"]
            os.fsencode(name + value)   # raises for half a character, which no environment can hold
            if not name or "=" in name or "\0" in name + value:
                raise ValueError
            if name in KEPT_NAMES or name.startswith(KEPT_PREFIXES):
                ignored += 1
            else:
                secrets[name] = value
    except UNREADABLE:
        raise FetchFailed("Infisical's list of secrets couldn't be read.") from None
    if not secrets:
        raise FetchFailed("Infisical has no secrets to use in that project, environment and path.")
    log(f"Secrets read from Infisical: {len(secrets)}.")
    if ignored:
        log(f"Ignored {ignored} more: {', '.join(KEPT_NAMES)} and names starting with {', '.join(KEPT_PREFIXES)} can't come from Infisical.")
    return secrets


def fetch_until_it_works(credential: dict[str, str], settings: dict[str, str]) -> dict[str, str]:
    log(f"Getting {APP}'s secrets from Infisical.")
    if settings[DOMAIN].startswith("http://"):
        log(f"Warning: {DOMAIN} starts with http://, so the credential and every secret cross the network unencrypted.")
    wait = FIRST_WAIT
    while True:
        try:
            return fetch(credential, settings)
        except FetchFailed as failure:
            log(f"{failure} {APP} starts once it has its secrets; trying again in {wait} s.")
        time.sleep(wait)
        wait = min(wait * 2, LONGEST_WAIT)


def check_nothing_is_missing(env: dict[str, str]) -> None:
    """Refuses to start where Runway would quietly make something new in place of what wasn't found: an empty database, which
    looks like lost data, or a key that can't read what was saved. Both are fine where the data folder already holds one."""
    data = env.get(DATA_DIR) or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    if not env.get(DATABASE_URL) and not os.path.exists(os.path.join(data, DATABASE_FILE)):
        raise ConfigError(f"{DATABASE_URL} is in neither Infisical nor the container's environment, and there is no {DATABASE_FILE} in the data "
                          f"folder. {APP} would start on a new, empty database. Add {DATABASE_URL} to Infisical. For a new install without "
                          f"Postgres, start {APP} once without {CREDENTIAL_FILE}.")
    key_file = os.path.join(data, SECRET_KEY_FILE)
    if not env.get(SECRET_KEY) and not os.path.exists(key_file):
        raise ConfigError(f"{SECRET_KEY} is in neither Infisical nor the container's environment, and there is no {SECRET_KEY_FILE} in the data "
                          f"folder. {APP} would make a new key, and what was saved under the old one couldn't be read. Add {SECRET_KEY} to Infisical.")


def become(command: list[str], env: dict[str, str]) -> NoReturn:
    """Replaces this process with the command, so it is the container's main process and gets the signals sent to it."""
    # Python ignores these two at its start, and what is ignored stays ignored across exec.
    for python_ignores in (signal.SIGPIPE, signal.SIGXFSZ):
        signal.signal(python_ignores, signal.SIG_DFL)
    try:
        os.execvpe(command[0], command, env)
    except OSError as e:
        log(f"{command[0]} can't be run ({e.strerror}).")
        sys.exit(127 if isinstance(e, FileNotFoundError) else 126)


def stop(signum: int, _frame: object) -> NoReturn:
    raise Stopped(signum)


def main(command: list[str]) -> NoReturn:
    if not command:
        sys.exit("usage: with_secrets.py command [argument ...]")
    try:
        credential = read_credential()
        if credential is None:
            become(command, dict(os.environ))
        for asked_to_stop in (signal.SIGTERM, signal.SIGINT):
            signal.signal(asked_to_stop, stop)
        secrets = fetch_until_it_works(credential, read_settings())
        # Without a stray credential or token of Infisical's; its settings stay, for with_secrets.py run inside the container.
        env = {name: value for name, value in os.environ.items() if name in SETTINGS or not name.startswith("INFISICAL_")} | secrets
        check_nothing_is_missing(env)
        become(command, env)
    except ConfigError as e:
        sys.exit(f"{APP} didn't start. {e}")
    except Stopped as e:
        log(f"Stopped before {APP} started.")
        sys.exit(128 + e.signum)


if __name__ == "__main__":
    main(sys.argv[1:])
