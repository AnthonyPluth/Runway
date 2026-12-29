"""The names of the rows in the settings table, in one place.

Settings are plain key/value rows (db.get_setting / db.set_setting), so a mistyped key isn't an error: it just reads
as never set. Every key the app uses is named here, and tests/test_settings_keys.py fails if code passes a string
literal instead. Renaming a value here orphans what's already saved, so a rename needs a migration too.
"""
from __future__ import annotations

from datetime import date

# Syncing: when each kind of sync last ran (ISO timestamps), for the schedule and for Settings.
LAST_SYNC_OK = "last_sync_ok"                      # the last bank sync that worked
LAST_SYNC_WARNINGS = "last_sync_warnings"          # JSON: what the banks said on that sync (a login to renew, say)
LAST_SIMPLEFIN_WARNINGS = "last_simplefin_warnings"  # JSON: the part of those SimpleFIN said (the rest is Plaid's)
LAST_AUTO_SYNC_ATTEMPT = "last_auto_sync_attempt"  # the last sync started by itself, worked or not
LAST_INV_SYNC = "last_inv_sync"
LAST_PLAID_BANK_SYNC = "last_plaid_bank_sync"
LAST_PLAID_INV_SYNC = "last_plaid_inv_sync"

# SimpleFIN
SIMPLEFIN_ACCESS_URL = "simplefin_access_url"
SIMPLEFIN_BACKFILL = "simplefin_backfill"            # JSON: accounts seen, and those whose history was fetched
SIMPLEFIN_HOLDINGS_SEEN = "simplefin_holdings_seen"  # JSON: investment accounts that reported holdings
SF_RAW_PREFIX = "sf_raw:"                            # + account id: the last raw holdings, for re-reading them


def sf_raw(acct_id: str) -> str:
    return f"{SF_RAW_PREFIX}{acct_id}"


# Plaid
PLAID_CLIENT_ID = "plaid_client_id"
PLAID_SECRET = "plaid_secret"
PLAID_ENV = "plaid_env"
PLAID_REDIRECT_URI = "plaid_redirect_uri"
PLAID_PENDING_LINK = "plaid_pending_link"      # JSON: the Link session in progress


def plaid_stmt_note(item_id: str) -> str:
    """Why a Plaid item's statements couldn't be fetched, if they couldn't."""
    return f"plaid_stmt_note:{item_id}"


# AI, on your own Ollama server only (categorize.ai_access). (The outside AI service's key, the provider choice and its
# models, and Churning's web search switch were removed by migration 0056.)
OLLAMA_URL = "ollama_url"   # the Ollama server's address: the AI is set up while it's saved
OLLAMA_MODEL = "ollama_model"   # its model (categorizing and card lookups); unset means categorize.OLLAMA_MODEL
LAST_LLM_ERROR = "last_llm_error"
AUTO_AI_ON_SYNC = "auto_ai_on_sync"   # "1"/"0"; on unless switched off

# General preferences
PRIMARY_ACCOUNT = "primary_account"
HORIZON_DAYS = "horizon_days"
FORECAST_CUSHION = "forecast_cushion"   # the forecast's cushion, in whole dollars: it reads Tight when its low is under it; unset means $500
SETUP_DISMISSED = "setup_dismissed"
OVERVIEW_WARNINGS_DISMISSED = "overview_warnings_dismissed"   # JSON: the Overview's alerts put away, each by its message
LAST_BACKUP = "last_backup"   # when a backup was last downloaded from Settings (ISO, the machine's local time)


# How each credit card's statements are paid, for the forecast (runway/domain/forecast.py's payment_plan)
def card_pay_mode(card_id: str) -> str:
    """How the card is paid: "full" (the default: every statement paid in full), "minimum" or "fixed"."""
    return f"card_pay_mode:{card_id}"


def card_pay_amount(card_id: str) -> str:
    """With "fixed": what's paid toward each statement, in dollars."""
    return f"card_pay_amount:{card_id}"


def card_apr(card_id: str) -> str:
    """The card's APR, in percent, for the interest on a balance carried from one statement to the next."""
    return f"card_apr:{card_id}"


# Settings kept for one account, named by its id: deleting the account removes them (deleted_accounts.remove).
# tests/test_deleted_accounts.py fails if a key named by an account id isn't listed here.
PER_ACCOUNT = (sf_raw, card_pay_mode, card_pay_amount, card_apr)


# Merchant names
BRAND_NAMES_OFF = "brand_names_off"   # JSON: brands whose transactions keep the bank's name (payees.keep_bank_name)

# Recurring items
RECURRING_SUGGESTIONS_DISMISSED = "recurring_suggestions_dismissed"   # JSON: keys of suggestions marked "not recurring"

# Churning
CHURN_FOUND_DISMISSED = "churn_found_dismissed"   # JSON: ids of credit card accounts marked "not a churning card" (found on your accounts)

# Notifications
NOTIFY_PREFS = "notify_prefs"             # JSON: without sign-in, and where a person who hasn't chosen yet starts from


def notify_prefs(user_sub: str) -> str:
    """What one signed-in person wants to be told about (JSON, like NOTIFY_PREFS)."""
    return f"notify_prefs:{user_sub}"


VAPID_PRIVATE_KEY = "vapid_private_key"   # web push signing key, made on first use

# Retirement planner
RETIREMENT_PLAN = "retirement_plan"   # JSON: the whole plan


def fire(field: str) -> str:
    """A figure changed on the old financial-independence card (read only, to seed a new plan)."""
    return f"fire_{field}"


# Carta (API sign-in)
CARTA_ENV = "carta_env"
CARTA_CLIENT_ID = "carta_client_id"
CARTA_CLIENT_SECRET = "carta_client_secret"
CARTA_ACCESS_TOKEN = "carta_access_token"
CARTA_REFRESH_TOKEN = "carta_refresh_token"
CARTA_TOKEN_EXPIRES = "carta_token_expires"
CARTA_OAUTH_STATE = "carta_oauth_state"
CARTA_REDIRECT_URI = "carta_redirect_uri"
CARTA_MOCK_ON = "carta_mock_on"
CARTA_LAST_SYNC = "carta_last_sync"
CARTA_LAST_ERROR = "carta_last_error"
# Carta (read from the website)
CARTA_WEB_CAPTURE = "carta_web_capture"   # JSON: what was read so far
CARTA_WEB_LAST = "carta_web_last"
CARTA_WEB_LAST_VIA = "carta_web_last_via"   # "app": that last read came from Runway for iPhone (nothing: from before it, the browser extension)
CARTA_WEB_LAST_ERROR = "carta_web_last_error"

# Gmail, read-only (runway/providers/gmail.py): the OAuth client made in Google's console, for Email receipts
GOOGLE_CLIENT_ID = "google_client_id"
GOOGLE_CLIENT_SECRET = "google_client_secret"
GMAIL_LAST_CHECK = "gmail_last_check"   # when the daily check last asked Google about each mailbox (gmail.check_all)

# Realie (home values)
REALIE_API_KEY = "realie_api_key"
REALIE_LAST_ERROR = "realie_last_error"   # JSON: why the last lookup failed, and the key it was made with (realie.last_error)


def realie_calls(day: date) -> str:
    """Realie lookups made in the month of day (its free tier is counted per month)."""
    return f"realie_calls:{day:%Y-%m}"


# Live stock prices (Finnhub)
FINNHUB_API_KEY = "finnhub_api_key"

# Store lookup for Which card? (runway/server/api/storelookup.py): Apple Maps through MapKit JS, in the browser. The
# server only signs the browser's short-lived MapKit JS tokens with the private key; it never sees a location.
STORE_LOOKUP = "store_lookup"               # "1": Which card? offers to find the store you're in (off unless switched on)
MAPKIT_TEAM_ID = "mapkit_team_id"           # the Apple Developer Team ID (the token's issuer)
MAPKIT_KEY_ID = "mapkit_key_id"             # the Key ID of the Maps private key (the token's kid)
MAPKIT_PRIVATE_KEY = "mapkit_private_key"   # that private key (an ES256 key, as PEM), which signs the tokens


# Merchant logos (Logo.dev)
LOGODEV_TOKEN = "logodev_token"     # the publishable key (pk_...)
LOGODEV_SECRET = "logodev_secret"   # the secret key (sk_...), optional: Brand Search, for better name matches
LOGODEV_LAST_ERROR = "logodev_last_error"            # why the last lookup by website failed
LOGODEV_LAST_ERROR_NAME = "logodev_last_error_name"  # ... and by name
LOGODEV_KEYS = "logodev_keys"       # the keys (merchants._keys_mark, not the keys themselves) the last lookups were made with
LOGODEV_THEME = "logodev_theme"     # the theme (merchants.THEME) the stored Logo.dev logos were fetched for

# Retailer order import. ("retail_token_hash", "retail_token_created", "retail_token_owner" and "retail_token_used", the
# browser extension's key, were removed by migration 0053.)
RETAIL_AI = "retail_ai"   # "1"/"0"; on unless switched off

# MCP (runway/server/mcp_access.py). ("mcp_token_hash" and "mcp_token_created", the old key's, were removed by migration 0024.)
MCP_ALLOW_WRITES = "mcp_allow_writes"   # "1": assistants allowed churning:write may make the changes in mcp_access.WRITABLE (off unless switched on)
MCP_ALLOW_CATEGORIZE = "mcp_allow_categorize"   # "1": assistants allowed categorize:write may make the changes in mcp_access.CATEGORIZABLE (off unless switched on)
MCP_ALLOW_ALL = "mcp_allow_all"   # "1": assistants allowed "write" may make any change mcp_access.writable_routes opens (off unless switched on)


def retail_last(retailer: str) -> str:
    return f"retail_last_{retailer}"


def retail_last_via(retailer: str) -> str:
    """"app" when the store's last complete import (retail_last) came from Runway for iPhone; nothing: from before it (the
    browser extension)."""
    return f"retail_last_via_{retailer}"


def retail_summary(retailer: str) -> str:
    return f"retail_summary_{retailer}"


# Rows that hold secrets, or what was read from a service you signed in to: stored encrypted (runway/storage/secretbox.py),
# and encrypted in backups too (runway/storage/backup.py).
SECRETS = frozenset({SIMPLEFIN_ACCESS_URL, PLAID_SECRET, REALIE_API_KEY, FINNHUB_API_KEY, LOGODEV_TOKEN, LOGODEV_SECRET,
                     VAPID_PRIVATE_KEY, CARTA_CLIENT_SECRET, CARTA_ACCESS_TOKEN, CARTA_REFRESH_TOKEN, PLAID_PENDING_LINK,
                     CARTA_WEB_CAPTURE, GOOGLE_CLIENT_SECRET, MAPKIT_PRIVATE_KEY})

# The keys of the services Runway connects to, by what each is called. Each is set as the environment variable of its
# name in capitals (runway/storage/env_keys.py): REALIE_API_KEY is realie_api_key. One saved here by an earlier version,
# when they were typed into Settings, is still used while its variable isn't set.
SERVICE_KEYS = {
    SIMPLEFIN_ACCESS_URL: "SimpleFIN access URL",
    PLAID_CLIENT_ID: "Plaid client ID", PLAID_SECRET: "Plaid secret",
    REALIE_API_KEY: "Realie API key",
    FINNHUB_API_KEY: "Finnhub API key",
    LOGODEV_TOKEN: "Logo.dev publishable key", LOGODEV_SECRET: "Logo.dev secret key",
    GOOGLE_CLIENT_ID: "Google client ID", GOOGLE_CLIENT_SECRET: "Google client secret",
    MAPKIT_TEAM_ID: "Apple Maps Team ID", MAPKIT_KEY_ID: "Apple Maps Key ID", MAPKIT_PRIVATE_KEY: "Apple Maps private key",
    CARTA_CLIENT_ID: "Carta client ID", CARTA_CLIENT_SECRET: "Carta client secret",
}
# Everything read from a variable: the keys, and which of Plaid's environments they are for.
ENV_KEYS = (*SERVICE_KEYS, PLAID_ENV)
