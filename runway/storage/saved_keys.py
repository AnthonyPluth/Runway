"""The service keys still saved in the database, from when they were typed into Settings, for the card there that says
which can go. A key is only ever removed by remove_copies, when someone asks for it, and only one its environment
variable also sets (runway/storage/env_keys.py): nothing here can remove a key Runway has no other copy of."""
from __future__ import annotations

from sqlalchemy import delete, select

from . import env_keys, secretbox
from . import settings_keys as sk
from .models import Setting


def _saved(conn) -> dict[str, str]:
    """Each service key saved in the database, as it's stored (a secret one encrypted)."""
    rows = conn.execute(select(Setting.key, Setting.value).where(Setting.key.in_(list(sk.SERVICE_KEYS)))).fetchall()
    return {r["key"]: r["value"] for r in rows if r["value"]}


def _readable(stored: str) -> str | None:
    """A saved key as it was typed in, or None when it can't be decrypted with the key Runway has now."""
    try:
        return secretbox.decrypt(stored)
    except secretbox.SecretError:
        return None


def summary(conn) -> dict:
    """The saved keys a variable sets too, how many of those hold another value (one that can't be read counts: nobody can
    say it's the same), and the names of those saved only here. SimpleFIN's is saved by its setup token rather than
    typed in, so it's a copy once its variable is set and isn't named before. Nor is one that can't be read: Runway
    doesn't use it."""
    copies = different = 0
    only_here = []
    for key, stored in _saved(conn).items():
        value, used = _readable(stored), env_keys.read(key)
        if used is not None:
            copies += 1
            different += value is None or value.strip() != used.strip()
        elif value is not None and key != sk.SIMPLEFIN_ACCESS_URL:
            only_here.append(sk.SERVICE_KEYS[key])
    return {"copies": copies, "different": different, "only_here": sorted(only_here)}


def remove_copies(conn) -> int:
    """Delete the saved keys that a variable also sets, and say how many went."""
    copies = [key for key in _saved(conn) if env_keys.read(key) is not None]
    conn.execute(delete(Setting).where(Setting.key.in_(copies)))
    return len(copies)
