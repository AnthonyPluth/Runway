"""The keys of the services Runway connects to, set as environment variables.

Each is the variable named as its settings key in capitals (settings_keys.ENV_KEYS): REALIE_API_KEY is realie_api_key.
db.get_settings asks here first, so a variable wins over a key saved in the database, and everything that uses a key
gets it without knowing where it came from. An empty variable is one that isn't set, and each is decided on its own.

Nothing here returns, logs or says a value except read(): a message names the variable.
"""
from __future__ import annotations

import functools
import os
from collections.abc import Callable

from .. import monitoring
from . import settings_keys as sk

_KEYS = frozenset(sk.ENV_KEYS)
_checks: dict[str, Callable[[str], str | None]] = {}


def variable(key: str) -> str:
    """The environment variable a key is set as."""
    return key.upper()


def check(key: str, fn: Callable[[str], str | None]) -> None:
    """Have `fn` check a key's variable, and give it back as it's used (the module that uses the key says how: this one
    can't import it). A ValueError means it isn't one, saying what it should be and nothing of what it is."""
    _checks[key] = fn
    _checked.cache_clear()


@functools.lru_cache(maxsize=64)   # a private key is parsed to check it, and settings are read on every request
def _checked(key: str, text: str) -> tuple[str | None, str | None]:
    """A variable's text as (the value to use, why it can't be used), one of them None."""
    fn = _checks.get(key)
    if fn is None:
        return text, None
    try:
        return fn(text), None
    except ValueError as e:
        return None, f"{variable(key)} isn’t used. {e}"


def _look_up(key: str) -> tuple[str | None, str | None]:
    text = os.environ.get(variable(key), "").strip() if key in _KEYS else ""
    return _checked(key, text) if text else (None, None)


def read(key: str) -> str | None:
    """The key its variable sets, without the whitespace around it; None when the variable isn't set, is empty or holds
    something that can't be used (problem() says what)."""
    return _look_up(key)[0]


def problem(key: str) -> str | None:
    """Why a key's variable is set but isn't used, for people; None when there's nothing wrong."""
    return _look_up(key)[1]


def log_start() -> None:
    """At start: how many of the variables are in use (a count only), and any that's set but can't be."""
    monitoring.log(f"Service keys set as environment variables: {sum(read(k) is not None for k in sk.ENV_KEYS)}")
    for key in sk.ENV_KEYS:
        why = problem(key)
        if why:
            monitoring.log(f"Warning: {why}")
