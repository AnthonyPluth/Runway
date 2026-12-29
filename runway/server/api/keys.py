"""Settings › Services: the service keys still saved in Runway, from before they were set as environment variables, and
the services whose key isn't working. Names, counts and what a service said: never a key. Assistants never reach any of
it (mcp_access.BLOCKED)."""
from __future__ import annotations

from ...domain import merchants
from ...providers import finnhub, realie
from ...storage import db, saved_keys
from ...storage import settings_keys as sk
from ..contract import FailingKeys, KeysRemoved, SavedKeys


def _failing(conn) -> FailingKeys:
    """Why each service with a key last couldn't be used, until it works again."""
    logos = merchants.configured(conn)
    return {"realie": realie.last_error(conn),
            "finnhub": finnhub.feed.status()["error"] if db.get_setting(conn, sk.FINNHUB_API_KEY) else None,
            "logodev": db.get_setting(conn, sk.LOGODEV_LAST_ERROR) if logos else None,
            "logodev_name": db.get_setting(conn, sk.LOGODEV_LAST_ERROR_NAME) if logos else None}


def api_keys(conn, _q, _b) -> SavedKeys:
    """How many saved keys a variable also sets (and how many of those differ from it), the names of the ones saved only
    here, and the services that aren't working."""
    return {**saved_keys.summary(conn), "failing": _failing(conn)}   # type: ignore[typeddict-item]


def api_keys_remove(conn, _q, _b) -> KeysRemoved:
    """Delete the saved keys a variable also sets, and only those."""
    return {"removed": saved_keys.remove_copies(conn)}
