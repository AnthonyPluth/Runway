"""Store lookup for Which card?: the web app asks Apple Maps (MapKit JS, in the browser) for the places around you, and
ranks your cards for the store you're in. Runway has the MapKit JS credentials (a Team ID, a Key ID and the private
key: MAPKIT_TEAM_ID, MAPKIT_KEY_ID and MAPKIT_PRIVATE_KEY, checked here and never sent to the browser) and signs the
short-lived token MapKit JS asks for. The location and the places found go from the browser to Apple only: nothing here
takes them, stores them or logs them."""
from __future__ import annotations

import base64
import binascii
import re
import time

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from ..storage import db, env_keys
from ..storage import settings_keys as sk

TOKEN_SECONDS = 300          # a token lasts 5 minutes; MapKit JS asks for another when it needs one
SCOPE = "mapkit_js"
# A Team ID and a Key ID are each 10 letters and digits, as Apple shows them.
APPLE_ID = re.compile(r"[A-Z0-9]{10}")
KEYS = (sk.MAPKIT_TEAM_ID, sk.MAPKIT_KEY_ID, sk.MAPKIT_PRIVATE_KEY)
SETTINGS = (sk.STORE_LOOKUP, *KEYS)
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(.*?)-----END [A-Z ]*PRIVATE KEY-----", re.S)


class StoreLookupError(ValueError):
    """A credential isn't what MapKit JS needs: says what to fix, never what it is."""


def ready(values: dict) -> bool:
    """Whether Which card? may look the store up, from these settings (SETTINGS, as db.get_settings reads them):
    switched on, with all three credentials set."""
    return values.get(sk.STORE_LOOKUP) == "1" and all(values.get(k) for k in KEYS)


def usable(conn) -> bool:
    """ready(), read from the database."""
    return ready(db.get_settings(conn, SETTINGS))


def status(conn) -> dict:
    """What Settings shows: the switch, the variables of the credentials that aren't set, and why one that is can't be
    used (never what any of them is)."""
    s = db.get_settings(conn, SETTINGS)
    problems = {k: env_keys.problem(k) for k in KEYS}
    return {"on": s[sk.STORE_LOOKUP] == "1", "ready": ready(s),
            "missing": [env_keys.variable(k) for k in KEYS if not s[k] and not problems[k]],
            "problems": [p for p in problems.values() if p]}


def apple_id(text: str, what: str) -> str | None:
    """A Team ID or Key ID as it's used (spaces dropped, capitals), or None for an empty one. StoreLookupError otherwise."""
    s = re.sub(r"\s+", "", text or "").upper()
    if not s:
        return None
    if not APPLE_ID.fullmatch(s):
        raise StoreLookupError(f"The {what} is 10 letters and digits, as Apple's developer site shows it.")
    return s


def private_key(text: str) -> str:
    """The private key as it was set (the .p8 file Apple gave you, whole, even with its line breaks lost on the way, or
    just the part between its BEGIN and END lines), as PEM. It must be an ES256 key (P-256), the kind Apple makes for
    Maps. StoreLookupError otherwise, saying nothing of what it was."""
    found = _PEM.search(text or "")
    body = re.sub(r"\s+", "", found.group(1) if found else (text or ""))
    try:
        key = serialization.load_der_private_key(base64.b64decode(body, validate=True), password=None)
    except (binascii.Error, ValueError, TypeError, UnsupportedAlgorithm):   # (the last: a curve cryptography doesn't have)
        key = None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise StoreLookupError("It must be a Maps private key: the whole .p8 file Apple gave you, from "
                               "-----BEGIN PRIVATE KEY----- to -----END PRIVATE KEY-----.")
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


env_keys.check(sk.MAPKIT_TEAM_ID, lambda text: apple_id(text, "Team ID"))
env_keys.check(sk.MAPKIT_KEY_ID, lambda text: apple_id(text, "Key ID"))
env_keys.check(sk.MAPKIT_PRIVATE_KEY, private_key)


def switch(conn, on: bool) -> None:
    """Turn the lookup on or off."""
    db.set_setting(conn, sk.STORE_LOOKUP, "1" if on else "0")


def token(conn, origin: str, now: float | None = None) -> str | None:
    """A MapKit JS token for a page at `origin` (its scheme, host and port, as the browser sends it in Origin): ES256,
    signed with the private key, issued by the Team ID under the Key ID, for MapKit JS only, lasting
    TOKEN_SECONDS. None when the lookup isn't usable (switched off, or a credential missing)."""
    s = db.get_settings(conn, SETTINGS)
    key = s[sk.MAPKIT_PRIVATE_KEY]
    if not ready(s) or not key:
        return None
    issued = int(time.time() if now is None else now)
    claims = {"iss": s[sk.MAPKIT_TEAM_ID], "iat": issued, "exp": issued + TOKEN_SECONDS, "scope": SCOPE, "origin": origin}
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": s[sk.MAPKIT_KEY_ID], "typ": "JWT"})
