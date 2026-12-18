"""Runway's web server: the JSON API, the web app's files, and the background sync. Standard library only.

handler.py serves requests (who may reach what, security headers, limits, reading bodies, sending answers) and has
serve(); routes.py maps each API path to its handler in api/, one module per area, and answers it (dispatch), for the
web app and /mcp (mcp_http.py) alike; oauth_http.py is OAuth for /mcp and its consent page; static.py sends the web
app's files; sync.py keeps the data fresh; common.py holds what they share. The names below are re-exported so
`from runway import server; server.serve()` and the tests keep working. They are references, not the state itself: to
change or patch a module's setting (sync.AUTO_SYNC, static.STATIC, ...), do it on the module that owns it.
"""
# ruff: noqa: F401
from __future__ import annotations

from .common import ApiError, host_allowed
from .sync import _inv_lock, _sync_lock, daily_due, plaid_due, run_sync, sync_on_visit
from .handler import Handler, MAX_JSON_BODY, Server, ThreadingHTTPServer, serve
from .routes import ROUTES
from .api.backups import MAX_RESTORE_BODY
from .api.budget import api_budget, api_budget_set, budget_carry
from .api.categories import api_rule_add
from .api.connections import (
    api_plaid_exchange, api_plaid_item_sync, api_plaid_link_token, api_plaid_match, api_plaid_oauth_resume,
    api_plaid_status
)
from .api.investments import api_cost_basis, api_tracked_get, live_tickers
from .api.merchants import api_logodev_settings
from .api.recurring import api_recurring, api_recurring_add
from .api.reports import api_cashflow
from .api.retail import _retail_categorize_lock, api_retail_item
from .api.state import api_overview, api_settings, api_state, setup_steps
from .api.transactions import api_ai_apply, api_transactions, api_tx_accept, api_tx_bulk, api_tx_brand_name
