---
title: Architecture
description: Data sources, how the forecast works, the stack and the security model.
sidebar:
  order: 2
---

## Data sources

| Source | Used for | Needed? |
|---|---|---|
| [SimpleFIN Bridge](https://beta-bridge.simplefin.org) | Balances, transactions and investment positions from your bank and brokerages | SimpleFIN or Plaid |
| [Plaid](https://plaid.com) | Card statements and due dates (Liabilities), balances and transactions for accounts you set to Plaid (Transactions), investment holdings and trades (Investments) | SimpleFIN or Plaid; card statements can be entered by hand instead |
| [Ollama](https://ollama.com) (your own server) | The only AI: category suggestions and card lookups (from the model’s memory, with no web search), sent only to the server whose address is saved in Settings | Optional |
| Yahoo Finance chart data | Daily and live prices, splits and fund names | Automatic |
| [Finnhub](https://finnhub.io) | Real-time stock and ETF trades for the live prices (WebSocket; the free plan covers 50 tickers, for personal use) | Optional |
| [Realie](https://www.realie.ai) | Automated home value estimates | Optional |
| [Logo.dev](https://logo.dev) | Merchant and bank logos Plaid doesn't have | Optional |
| [Gmail](https://mail.google.com) (Google), read-only | Email receipts: Gmail mailboxes connected with your own Google OAuth client, so the receipt a shop emailed for an online purchase can be found (only with Ollama set up) | Optional |

SimpleFIN and Plaid are configured under [Accounts › Connections](/Runway/using/net-worth/#connections), the optional services under [Settings → Services](/Runway/using/settings/#services).

## How it works

- **Forecast:** start from today's balance plus what's pending, add each recurring item on its dates, spend each budget a little every banking day, and subtract each card's payment on its due date (the statement and due date from the issuer through Plaid, or the latest one you entered: `runway/domain/statements.py` has the rules; the whole statement, its minimum or a fixed amount, with the rest and its interest carried into the next one). Nothing is estimated from past spending. [Dashboard](/Runway/using/overview/) has what the user sees.
- **Investment history:** rebuilt from activity where Plaid provides it; otherwise from the position snapshots Runway saves on every sync. Changes in positions between snapshots count as money added or withdrawn, not as gains, and returns are time-weighted.
- **Churning:** spending toward a card's bonus is counted the way Reports counts spending (split transactions by their parts, transfers and card payments left out, refunds lowering it). A bank bonus's direct deposits are deposits categorized as income, or that look like payroll. The banks' bonus rules live in `runway/domain/churning.py` as data, and every estimate says it is one. Points values are community-consensus estimates with an as-of date (`VALUES_AS_OF`), not fetched from anywhere: no bank or aggregator (Plaid included) reports what a point is worth, so they're data you can override per program. Points estimated from spending use a card's normal rates, since a transaction doesn't say whether it was booked through the issuer's portal.

## Stack

Python with a handful of well-known libraries: [SQLAlchemy](https://www.sqlalchemy.org) and [Alembic](https://alembic.sqlalchemy.org) for SQLite/Postgres and migrations (psycopg 3 for Postgres), [PyJWT](https://pyjwt.readthedocs.io) for sign-in tokens, [pywebpush](https://github.com/web-push-libs/pywebpush) for notifications, [python-dateutil](https://dateutil.readthedocs.io) for recurring schedules and [holidays](https://github.com/vacanza/holidays) for bank holidays. The web server is the standard library's. The web app is Svelte 5 and TypeScript (Vite, Tailwind CSS, shadcn-svelte-style components on Bits UI, Lucide icons) with hand-drawn SVG charts and the Geist typeface, built into `runway/static/app/` and served at `/`.

## Security and privacy

To report a vulnerability, or for running Runway safely on the internet, see [SECURITY.md](https://github.com/AnthonyPluth/Runway/blob/main/SECURITY.md). In brief:

- **Your data stays with you.** Everything lives in your database. Outbound calls go only to the services above, and the AI only sees the date, amount, merchant text and account type of transactions you ask it about, plus, with [emailed receipts](/Runway/using/transactions/#splits-and-receipts) set up, the text of the few emails each bank sync finds for a recent online purchase (on your Ollama server only; Gmail is sent that purchase's amount and merchant as the search). Runway sends no error reports or analytics anywhere; errors go to its own log, without secrets or the values of the rows they name.
- **Sign-in on the network is mandatory.** Runway refuses to listen beyond `localhost` without OIDC, unless you explicitly say a proxy handles it.
- **OIDC done carefully:** authorization code flow with PKCE. ID tokens are verified with PyJWT against your provider's published keys (RSA, RSA-PSS, EC or EdDSA; `none` and unexpected algorithms are refused), with issuer, audience, authorized party, expiry, issued-at and nonce checks. Sessions are random tokens stored hashed, in `HttpOnly`, `SameSite=Lax` cookies (`Secure` over HTTPS).
- **Host checking and HTTPS:** Runway only answers to addresses you've configured or that are clearly local, and with sign-in on it won't start with an `http://` `RUNWAY_PUBLIC_URL` unless it's a home-network address.
- **Secrets encrypted at rest:** bank access (SimpleFIN and Plaid access tokens), Gmail access (each mailbox's refresh token), API keys, and the push signing key are stored encrypted (Fernet, with `RUNWAY_SECRET_KEY` or a generated key file), so a copy of the database alone doesn't give them away, and backup files hold them encrypted the same way (restoring elsewhere needs the same key).
- **Browser protections:** a strict Content-Security-Policy (only Runway's own scripts, with a per-page nonce, plus Plaid Link), no framing, `Referrer-Policy: no-referrer`, HSTS over HTTPS. State-changing requests need Runway's own header and are refused from other sites; signing out is a POST. Replies with your data are never kept in the browser's cache (`no-store`): the web app keeps the last one of each in memory, checked with the server each time (ETag), and forgets them when you sign out.
- **Store imports** never see your store passwords: Runway for iPhone reads orders with your sign-in to each store, inside the app, and sends them only to your Runway, on `/api/ext/*`, with its OAuth access token as the only credential (`rwa_…`, checked as the app's: live, for the app's resource and scope, its approver still allowed in; an assistant's token is refused). Those calls can only add orders and Carta grants. Item names and prices go to the AI only if you've turned it on.
- **AI assistants ([MCP](/Runway/using/mcp/))** connect with OAuth, Runway being its own authorization server: each is approved by a signed-in person on a consent page (form token plus a matching cookie, same-site only), with PKCE (S256 only), exact redirect URIs (https, or loopback http), and tokens bound to the `/mcp` address. Tokens and codes are stored hashed; refresh tokens rotate and a replayed one revokes the connection. Read is the default; churning changes need both the scope and the Settings switch. Runway makes no outbound requests for OAuth.
- **The iPhone app** signs in with the same OAuth flow, as a built-in public client (`rwc_runway_ios`, PKCE S256, redirect `runway://auth` only, the one custom scheme Runway accepts and only for that client) with a scope of its own, `app`, that no other client can be given, for a resource of its own (`<RUNWAY_PUBLIC_URL>/app`): its tokens never open `/mcp`, and an assistant's never sign the app in. Besides `/auth/app-session`, its token opens only the store imports (`/api/ext/*`, above); nothing else takes it. It trades its access token (`POST /auth/app-session`, with `X-Runway: 1`) for an ordinary web session for whoever approved it, tied to the approval: it lasts a day, is never renewed, and ends with the approval, which ends when it's disconnected in Settings, revoked by the app, its refresh token is replayed, you sign out in the app, or the approver can no longer sign in. The session gets the same cookie and the same rules as a browser's. Each new one replaces the approval's earlier session. The consent page asks you to allow it only if you just started signing in from the app: iOS doesn't reserve `runway://` for one app, so another app that has your Runway address could start the same flow. It needs Runway's own sign-in (OIDC) and `RUNWAY_PUBLIC_URL`.
- **Hardened server:** request size limits, a timeout for slow clients, a cap on requests handled at once, and errors that never show internals (they log a reference instead). One access-log line per request, without query strings. The container runs as an unprivileged user without extra capabilities, and secrets (`.env`, `data/`, backups) are excluded from Git.
