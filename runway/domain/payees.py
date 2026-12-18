"""Shorter merchant names: the ACH and bill-pay words a bank puts after the merchant cut off ("Target Cach Tran Cash"
-> "Target", "Lakeside Bank Baweb Pay Cash" -> "Lakeside Bank"), for payees at sync time (clean_payee, below); migration
0032 gave transactions synced before the shorter names too.

Careful on purpose: a wrong name is worse than a long one. A tail of transfer words is cut only when it has a word in
it that's never part of a merchant's name (an ACH code, often run together with the word before it where the bank
cuts its fixed-width fields: "DEBIT C" + "ACH TRAN" -> "CACH"), so "Apple Pay", "Apple Cash" and "Charlotte's Web"
stay as they are. The bank's full text stays in the transaction's description.

Also the payee a sync gives a transaction from the bank's text (tidy_payee, bank_payee, clean_payee) and the brands you
keep the bank's name for: here rather than in categorize, so the providers and rules can import them at the top.
"""
from __future__ import annotations

import functools
import json
import re
from collections.abc import Collection

from . import brands
from ..storage import db
from ..storage import settings_keys as sk

_LEAD = re.compile(r"^(?:direct deposit|direct dep|dir dep)\s+", re.I)
# Never part of a merchant's name: these mark a tail as the bank's.
_MARKER = re.compile(r"(?:c|debit|credit)?ach|ppd|ccd|baweb|cpurchase")
# Words a bank's tail is made of, but that a merchant's name can end with too ("Apple Pay", "Apple Cash").
_TAIL_WORDS = {"cash", "tran", "trans", "transfer", "xfer", "pay", "pmt", "pymt", "payment", "debit", "credit", "web",
               "purchase", "deposit", "dep", "withdrawal", "wd", "bill", "online", "id"}
_PAY_WORDS = {"pay", "pmt", "pymt", "payment"}


def _plain(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def _bank_tail(words: list[str]) -> bool:
    """Whether these last words of a payee are the bank's: all transfer words, with one that only a bank writes
    (an ACH code, "web pay", or a letter cut off a fixed-width field before another transfer word: "Target C Cash")."""
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if _MARKER.fullmatch(w) or (w == "web" and nxt in _PAY_WORDS) or (len(w) == 1 and w.isalpha() and nxt in _TAIL_WORDS):
            return True
    return False


def _noise(w: str) -> bool:
    return bool(_MARKER.fullmatch(w)) or w in _TAIL_WORDS or (len(w) == 1 and w.isalpha())


def shorten(name: str | None) -> str:
    """The payee without the bank's transfer words after the merchant (and "Direct Deposit" before it), when they're
    clearly the bank's; otherwise as it was."""
    s = " ".join((name or "").split())
    rest = _LEAD.sub("", s)
    words = rest.split(" ")
    plain = [_plain(w) for w in words]
    cut = len(words)
    while cut > 1 and _noise(plain[cut - 1]):
        cut -= 1
    if cut == len(words) or not _bank_tail(plain[cut:]):
        return s
    return " ".join(words[:cut])


def from_bank(payee: str | None, description: str | None) -> bool:
    """Whether a payee is (a tidied piece of) the bank's own text, rather than a name you gave it: nothing records a
    rename, but a name you typed rarely has every word in the bank's description."""
    desc = re.sub(r"[^a-z0-9 ]", "", (description or "").lower())   # plain like the payee's words ("joe's" -> "joes")
    return bool(desc) and all(_plain(w) in desc for w in (payee or "").split())


def bank_tailed(text: str | None) -> bool:
    """Whether a bank's text ends in its transfer words (so a payee made from it was shortened)."""
    s = " ".join((text or "").split())
    return bool(s) and shorten(s) != s


@functools.lru_cache(maxsize=4096)
def short_match(text: str) -> str | None:
    """For a rule's text made from a long payee ("target cach tran cash"): the shorter name that payee has now
    ("target"), so the rule still matches transactions synced since. None if it's no shorter."""
    t = " ".join((text or "").lower().split())
    short = shorten(t).lower()
    return short if short != t and len(short) >= 3 else None


# ---------------------------------------------------------------------------------------------------------
# The payee a sync gives a transaction from the bank's text.

# Processor prefixes that hide the real merchant name.
_PREFIX = re.compile(
    r"^(?:tst\s*\*|sq\s*\*|dd\s*\*|py\s*\*|sp\s*\*|pp\s*\*|paypal\s*\*|toast\s*\*|clover\s*\*|"
    r"pos\s+(?:purchase\s+)?|debit card purchase\s+|direct debit\s+|ach debit\s+|ach credit\s+|"
    r"checkcard\s+\d*\s*|purchase authorized on\s+\d+/\d+\s+)",
    re.I,
)
_KEEP_SECOND = {"eats", "prime", "music", "one", "pass", "plus"}  # "UBER *EATS" differs from "UBER *TRIP"
_BRAND_STAR = re.compile(r"^([A-Za-z][A-Za-z0-9&'.]{1,20})\s*\*\s*\S")   # "LYFT   *SCHD AIR" -> "LYFT"
_TRAILING_NOISE = re.compile(
    r"(\s+-\s+\d.*$|\s+#+\s*\d+.*$|\s*##\d+.*$|\s+\d{3,}.*$|\s+\(cash\)$|\s+x{3,}\d*.*$|\s+-\s*$)", re.I
)


def tidy_payee(raw: str | None) -> str:
    """The bank's text without processor prefixes, order codes and trailing numbers, in title case: the payee before
    `shorten` cuts the bank's transfer words."""
    if not raw:
        return ""
    s = re.sub(r"\s+", " ", raw).strip()
    for _ in range(2):
        s = _PREFIX.sub("", s).strip()
    m = _BRAND_STAR.match(s)
    if m:
        nxt = s[m.end() - 1 :].split(" ")[0].lower()
        s = f"{m.group(1)} {nxt}" if nxt in _KEEP_SECOND else m.group(1)
    s = re.sub(r"\s*\*\s*[A-Za-z0-9]{5,}$", "", s)  # trailing order codes: "AMZN Mktp US*2K3AB1"
    s = s.replace("*", " ")
    prev = None
    while prev != s:
        prev = s
        s = _TRAILING_NOISE.sub("", s).strip(" -")
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        s = re.sub(r"\s+", " ", raw).strip()
    return " ".join(w[:1].upper() + w[1:].lower() if w.isupper() or w.islower() else w for w in s.split(" "))


def bank_payee(raw: str | None) -> str:
    """The payee the bank's text gives on its own: tidied, without its transfer words ("Target Debit Cach Tran" ->
    "Target"), but not yet the brand's name ("Amzn Mktp Us")."""
    return shorten(tidy_payee(raw))


def clean_payee(raw: str | None, keep_bank: Collection[str] = ()) -> str:
    """The payee a sync gives a transaction from the bank's text: `bank_payee`, or the brand's own name for a big
    merchant ("AMZN Mktp US*2K3" -> "Amazon": brands.merchant_name), except for the brands in `keep_bank` (the ones
    you chose to keep the bank's name for: kept_bank_names)."""
    name = bank_payee(raw)
    brand = brands.merchant_name(name)
    return brand if brand and brand not in keep_bank else name


def kept_bank_names(conn) -> set[str]:
    """The brands whose transactions keep the bank's name instead of the brand's (Use the bank's name, for all)."""
    try:
        names = json.loads(db.get_setting(conn, sk.BRAND_NAMES_OFF) or "[]")
    except ValueError:
        return set()
    return {n for n in names if isinstance(n, str)} if isinstance(names, list) else set()


def keep_bank_name(conn, brand: str, keep: bool) -> None:
    """Keep the bank's name for this brand's transactions from now on (or go back to the brand's)."""
    names = kept_bank_names(conn)
    names = names | {brand} if keep else names - {brand}
    db.set_setting(conn, sk.BRAND_NAMES_OFF, json.dumps(sorted(names)))
