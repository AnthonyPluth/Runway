"""Encrypting the secrets Runway keeps: bank access (SimpleFIN access URL, Plaid access tokens), Gmail access (each
mailbox's refresh token), API keys, the push-notification signing key. A copy of the database on its own (a Postgres
dump, a stolen disk image of just the database, a misplaced file) doesn't give those away.

The key comes from RUNWAY_SECRET_KEY (a long random string; best, since it lives apart from the data), or else from
a key file Runway creates next to the database (RUNWAY_DATA/secret.key). Values are stored as "enc:v1:<Fernet token>";
anything without that prefix is plaintext from an earlier version and is encrypted at the next start (see
encrypt_stored). Backups hold the secrets encrypted too (runway/storage/backup.py): restoring one elsewhere needs the same
key, or the keys are set as environment variables (runway/storage/env_keys.py) and the connections made again.

Changing keys: set the new RUNWAY_SECRET_KEY and keep the old one in RUNWAY_SECRET_KEY_OLD (or keep secret.key) for
one start; Runway re-encrypts everything with the new key. Keep the old key as long as you keep backups made with
it: a backup's secrets are under the key of the time, and restoring one later needs that key in RUNWAY_SECRET_KEY_OLD
for a start (encrypt_stored then moves them to the current key).
"""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import os
import threading
from typing import Literal, TypeGuard, overload

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import select, update

from .. import monitoring
from . import env_keys, settings_keys
from .models import Mailbox, PlaidItem, Setting

PREFIX = "enc:v1:"
KEY_FILE = "secret.key"
MIN_KEY_LENGTH = 32
_MARK_LABEL = b"runway-key-mark-v1"   # what mark()'s key is derived for, so it's never the encryption key itself

# settings rows that hold secrets (the rest of the settings table is ordinary preferences)
SECRET_SETTINGS = settings_keys.SECRETS

_lock = threading.Lock()
_cache: dict[tuple, MultiFernet] = {}


class SecretError(Exception):
    """A stored secret can't be decrypted with the keys Runway has (the key changed or was lost)."""


@functools.lru_cache(maxsize=8)
def _from_passphrase(text: str) -> bytes:
    # RUNWAY_SECRET_KEY should be a long random string, but may be a passphrase: scrypt makes guessing it slow.
    return base64.urlsafe_b64encode(hashlib.scrypt(text.encode(), salt=b"runway-secretbox", n=2 ** 15, r=8, p=1,
                                                   maxmem=64 * 1024 * 1024, dklen=32))


def _from_passphrase_v1(text: str) -> bytes:
    """How earlier versions made the key (one SHA-256), still read so secrets saved then are re-encrypted at start."""
    return base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest())


def _data_dir() -> str:
    from . import db   # db imports this module
    return db.data_dir()


def key_file_path() -> str:
    return os.path.join(_data_dir(), KEY_FILE)


@overload
def _read_or_make_key_file(create: Literal[True]) -> bytes: ...
@overload
def _read_or_make_key_file(create: bool) -> bytes | None: ...
def _read_or_make_key_file(create: bool) -> bytes | None:
    path = key_file_path()
    try:
        with open(path, "rb") as f:
            return f.read().strip()
    except FileNotFoundError:
        if not create:
            return None
    key = Fernet.generate_key()
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:   # another process made it first
        with open(path, "rb") as f:
            return f.read().strip()
    with os.fdopen(fd, "wb") as f:
        f.write(key + b"\n")
    return key


def check_config() -> list[str]:
    """Problems that should stop Runway from starting."""
    k = os.environ.get("RUNWAY_SECRET_KEY") or ""
    if k and len(k) < MIN_KEY_LENGTH:
        return [f"RUNWAY_SECRET_KEY must be at least {MIN_KEY_LENGTH} characters (try: openssl rand -base64 32)"]
    return []


def _box() -> MultiFernet:
    env, old = os.environ.get("RUNWAY_SECRET_KEY") or "", os.environ.get("RUNWAY_SECRET_KEY_OLD") or ""
    ident = (env, old, _data_dir())
    with _lock:
        if ident not in _cache:
            keys = []
            if env:
                keys += [Fernet(_from_passphrase(env)), Fernet(_from_passphrase_v1(env))]
                if old:
                    keys += [Fernet(_from_passphrase(old)), Fernet(_from_passphrase_v1(old))]
                file_key = _read_or_make_key_file(create=False)   # secrets encrypted before the env key was set
            else:
                file_key = _read_or_make_key_file(create=True)
            if file_key:
                keys.append(Fernet(file_key))
            _cache[ident] = MultiFernet(keys)
        return _cache[ident]


def _primary_key() -> bytes:
    env = os.environ.get("RUNWAY_SECRET_KEY") or ""
    return _from_passphrase(env) if env else _read_or_make_key_file(create=True)


def _primary() -> Fernet:
    """The key new secrets are encrypted with (the first of _box's keys)."""
    return Fernet(_primary_key())


def is_encrypted(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value: str | None) -> str | None:
    if value is None or value == "" or is_encrypted(value):
        return value
    return PREFIX + _box().encrypt(str(value).encode()).decode()


def decrypt(value: str | None) -> str | None:
    if not is_encrypted(value):
        return value
    try:
        return _box().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken as e:
        raise SecretError("Runway can't unlock a saved secret with its current key (was RUNWAY_SECRET_KEY changed, or "
                          f"{KEY_FILE} lost?). Put the old key back, or set that service key as an environment "
                          "variable, or make that connection again.") from e


def mark(value: str | None) -> str:
    """Something to keep in the database to notice later that a key changed: the start of its HMAC-SHA256, under a key made
    from Runway's own secret for this alone. Without that secret it can't be used to check a guess of the key. Under
    another RUNWAY_SECRET_KEY every mark is another one, so each key looks changed once, and nothing re-encrypts them."""
    if not value:
        return ""
    under = hmac.digest(_primary_key(), _MARK_LABEL, "sha256")
    return hmac.new(under, value.encode(), "sha256").hexdigest()[:16]


def reencrypt(value: str | None) -> str | None:
    """Plaintext → encrypted; encrypted with an older key → encrypted with the current one."""
    if not is_encrypted(value):
        return encrypt(value)
    token = value[len(PREFIX):].encode()
    try:
        _primary().decrypt(token)
        return value   # already under the current key
    except InvalidToken:
        return PREFIX + _box().rotate(token).decode()


def _cannot_read(key: str) -> None:
    """Say at start that a saved secret can't be read, and what to do; nothing when its variable is used instead."""
    if key not in settings_keys.SERVICE_KEYS:
        monitoring.log(f"Warning: the saved {key} can't be decrypted with the current key; put the old key back, or make "
                       "that connection again.")
    elif env_keys.read(key) is None:
        monitoring.log(f"Warning: the saved {key} can't be decrypted with the current key; set {env_keys.variable(key)} instead.")


def encrypt_stored(conn) -> int:
    """Encrypt (or re-encrypt with the current key) every stored secret. Runs at start-up; returns how many changed."""
    changed = 0
    keys = sorted(SECRET_SETTINGS)
    for r in conn.execute(select(Setting.key, Setting.value).where(Setting.key.in_(keys))).fetchall():
        try:
            new = reencrypt(r["value"])
        except InvalidToken:
            _cannot_read(r["key"])
            continue
        if new != r["value"]:
            conn.execute(update(Setting).where(Setting.key == r["key"]).values(value=new))
            changed += 1
    for r in conn.execute(select(PlaidItem.item_id, PlaidItem.access_token)).fetchall():
        try:
            new = reencrypt(r["access_token"])
        except InvalidToken:
            monitoring.log("Warning: a Plaid connection's access can't be decrypted with the current key; reconnect it.")
            continue
        if new != r["access_token"]:
            conn.execute(update(PlaidItem).where(PlaidItem.item_id == r["item_id"]).values(access_token=new))
            changed += 1
    for r in conn.execute(select(Mailbox.id, Mailbox.token)).fetchall():
        try:
            new = reencrypt(r["token"])
        except InvalidToken:
            monitoring.log("Warning: a Gmail mailbox's access can't be decrypted with the current key; connect it again.")
            continue
        if new != r["token"]:
            conn.execute(update(Mailbox).where(Mailbox.id == r["id"]).values(token=new))
            changed += 1
    return changed
