---
title: Configuration
description: Every environment variable Runway reads.
sidebar:
  order: 1
---

Settings that belong to the app (bank connections, categories, rules) live in **Settings** and are stored in the database. Everything about how and where Runway runs, and the [keys of the services it uses](#service-keys), is set with environment variables, in `.env` for Docker (start from [`.env.example`](https://github.com/AnthonyPluth/Runway/blob/main/.env.example)) or in the environment for a source checkout.

| Variable | Default | What it does |
|---|---|---|
| `RUNWAY_PUBLIC_URL` | | The address you open Runway at, e.g. `https://runway.example.com`. Required with sign-in; also the OAuth issuer AI assistants ([MCP](/Runway/using/mcp/)) and the iPhone app sign in through, so neither can connect without it. |
| `OIDC_ISSUER` | | Your identity provider's issuer URL. Setting it turns sign-in on. |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | | The client registered with your provider. Leave the secret empty for a public (PKCE-only) client. |
| `OIDC_ALLOWED_EMAILS` | | Comma-separated emails allowed in. An email counts only if your provider marks it verified (`email_verified`). Taking an email off ends that person's sessions, the AI assistants they approved ([MCP](/Runway/using/mcp/)), the iPhone app's sign-in, their devices' notifications and the Gmail mailboxes they connected for Email receipts. |
| `OIDC_ALLOWED_GROUPS` | | Comma-separated groups (from the `groups` claim) allowed in. Groups are checked at sign-in, so an AI assistant someone approved, or a Gmail mailbox they connected, keeps working until `RUNWAY_SESSION_DAYS` after they last signed in. |
| `OIDC_ALLOW_ANY_USER` | | `1` lets in anyone your provider signs in. Only for a provider you fully control. |
| `RUNWAY_SESSION_DAYS` | `14` | Days a session lasts unused. Using Runway keeps it going, for up to 90 days after signing in. |
| `RUNWAY_PUSH_HOSTS` | | Extra push-service hosts notifications may be sent to (Google, Mozilla, Apple and Windows push always work), e.g. a self-hosted UnifiedPush server. |
| `RUNWAY_SECRET_KEY` | | Encrypts the bank and Gmail access Runway saves, and any service key still saved in it (at least 32 characters: `openssl rand -base64 32`). Without it, Runway makes `secret.key` in `RUNWAY_DATA`. |
| `RUNWAY_SECRET_KEY_OLD` | | The previous key, for one start after changing `RUNWAY_SECRET_KEY`; everything is re-encrypted with the new one. Also the way to restore a backup made under an earlier key: keep old keys as long as you keep backups made with them. |
| `RUNWAY_ALLOW_INSECURE_HTTP` | | `1` allows an `http://` `RUNWAY_PUBLIC_URL` on an internet address. Don't. |
| `RUNWAY_ALLOW_NO_AUTH` | | `1` runs without sign-in on the network, for when a proxy in front already handles it. |
| `DATABASE_URL` | | `postgresql://user:password@host:5432/db` to use Postgres instead of the built-in SQLite file. |
| `RUNWAY_DATA` | `./data` (`/data` in Docker) | Where the SQLite database lives. |
| `RUNWAY_HOST` / `RUNWAY_PORT` | `127.0.0.1` / `8765` | Address and port to listen on (`0.0.0.0` in Docker). |
| `RUNWAY_NO_SYNC` | | `1` turns off the automatic background sync. |
| `TZ` | America/New_York (Docker image); the system's otherwise | Decides what "today" is for forecasts and budgets, and when the daily sync runs. |

With no `OIDC_ISSUER`, Runway refuses to listen beyond `localhost` unless `RUNWAY_ALLOW_NO_AUTH` is set. See [Install with Docker](/Runway/start/docker/) and [SECURITY.md](https://github.com/AnthonyPluth/Runway/blob/main/SECURITY.md).

## Service keys

The keys of the services Runway connects to. All are optional: set the ones for what you use, in `.env`, in [Infisical](#secrets-from-infisical) or in the environment, and start Runway again (`docker compose up -d`). Its log then says how many it found, never what they are.

| Variable | What it's for | Where to get it |
|---|---|---|
| `PLAID_CLIENT_ID` / `PLAID_SECRET` | [Plaid](/Runway/using/net-worth/#connections), one of the two ways to connect a bank | [dashboard.plaid.com](https://dashboard.plaid.com), under Developers → Keys. The secret is the one for `PLAID_ENV`. |
| `PLAID_ENV` | Which Plaid the keys are for: `production` (the default) or `sandbox`, Plaid's test banks. One chosen in Settings in an earlier version stays in use until you set this. | |
| `SIMPLEFIN_ACCESS_URL` | [SimpleFIN](/Runway/using/net-worth/#connections), the other way. You don't need it: pasting a setup token in Accounts › Connections saves the access in Runway. | [From a setup token](/Runway/start/docker/#simplefin-in-a-variable) |
| `REALIE_API_KEY` | [Home values](/Runway/using/net-worth/) | A free key from [Realie](https://www.realie.ai/real-estate-data-api) |
| `FINNHUB_API_KEY` | [Real-time stock prices](/Runway/using/investments/#prices) | A free key from [Finnhub](https://finnhub.io/register) |
| `LOGODEV_TOKEN` | Merchant, bank and stock logos | The free publishable key (`pk_…`) from [Logo.dev](https://www.logo.dev). Don't limit it to particular websites: Runway asks from its server. |
| `LOGODEV_SECRET` | Finding a logo by the merchant's name | Logo.dev's secret key (`sk_…`), on a plan that has it |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | [Email receipts](/Runway/using/settings/#email-receipts) | [Your own Google OAuth client](#gmail-for-email-receipts) |
| `MAPKIT_TEAM_ID` / `MAPKIT_KEY_ID` / `MAPKIT_PRIVATE_KEY` | [The store you're in](/Runway/using/churning/#the-store-youre-in), in Which card? | [A MapKit JS key](/Runway/using/churning/#the-store-youre-in) from your Apple Developer account |
| `CARTA_CLIENT_ID` / `CARTA_CLIENT_SECRET` | [Carta's own API](/Runway/using/investments/#equity), for an app Carta approved or its Playground | Your app in Carta's developer portal |

- A variable wins over a key saved in Runway by an earlier version, which took them in Settings. One that's empty counts as not set, and so does one that can't be right (a `PLAID_ENV` that is neither value, an Apple ID that isn't 10 letters and digits, a private key that isn't one): the log and Settings name the variable, never its value.
- `MAPKIT_PRIVATE_KEY` is the `.p8` file Apple gave you. In `.env` put it on one line: only the part between its `BEGIN` and `END` lines, with the line breaks taken out. The whole file works where a value can have several lines, such as in Infisical.
- While Realie, Finnhub or Logo.dev refuses its key or keeps failing, [Settings → Services](/Runway/using/settings/#services) has a row that says so.
- Use the same Plaid, Google and Carta values for as long as you keep the connections made with them: a bank, a mailbox or Carta connected through one app has to be connected again under another.

### Redirect URIs

Three of the services send you back to Runway after you sign in with them, and only to an address you registered there first:

| Service | Redirect URI | Where to add it |
|---|---|---|
| Plaid | `<RUNWAY_PUBLIC_URL>/plaid/oauth` | Allowed redirect URIs, in the Plaid Dashboard's API settings |
| Google | `<RUNWAY_PUBLIC_URL>/api/mailboxes/callback` | Authorized redirect URIs, on the OAuth client |
| Carta | `<RUNWAY_PUBLIC_URL>/carta/callback` | The app's redirect URI, in Carta's developer portal |

Without `RUNWAY_PUBLIC_URL`, on your own machine, use the address you open Runway at instead, such as `http://localhost:8765/carta/callback`.

## Secrets from Infisical

The Docker image can fetch any of these variables from your own Infisical when it starts; see [Secrets from Infisical](/Runway/start/docker/#secrets-from-infisical). It does so only when a credential file is mounted at `/run/secrets/infisical`, holding `INFISICAL_UNIVERSAL_AUTH_CLIENT_ID` and `INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET` as `NAME=value` lines. These say where to look, and do nothing without that file:

| Variable | Default | What it does |
|---|---|---|
| `INFISICAL_DOMAIN` | | Your Infisical's address, e.g. `https://infisical.example.com`, with or without `/api` at the end. Required with the file. With `http://`, the credential and the secrets [cross the network unencrypted](/Runway/start/docker/#https-or-http). |
| `INFISICAL_PROJECT_ID` | | The id of the project that holds Runway's secrets. Required with the file. |
| `INFISICAL_ENVIRONMENT` | `prod` | The environment's slug. |
| `INFISICAL_SECRET_PATH` | `/` | The folder in it. Folders below it aren't read. |

## Advanced

Rarely needed, so `.env.example` leaves them out. They work when set in `.env` (Docker passes everything in it to Runway) or in the environment.

| Variable | Default | What it does |
|---|---|---|
| `OIDC_SCOPES` | `openid email profile` | Add `groups` if your provider needs it to send group membership. |
| `OIDC_TRUST_UNVERIFIED_EMAIL` | | `1` lets `OIDC_ALLOWED_EMAILS` match an email your provider doesn't mark verified. Only for a provider where nobody can register or change their own email (Microsoft Entra ID never sends `email_verified`). |
| `RUNWAY_ALLOWED_HOSTS` | | Extra host names Runway answers to (local IPs, `*.local`, bare names and Tailscale names always work). |

## Gmail for Email receipts

[Email receipts](/Runway/using/settings/#email-receipts) reads Gmail with a Google OAuth client that **you** create in your own Google Cloud project, so no one else's app sits between your mailbox and your server. Its id and secret are the variables `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project (any name, such as "Runway").
2. **APIs & Services → Library**: enable the **Gmail API**.
3. **APIs & Services → OAuth consent screen**: choose **External**, give it a name and your email, and add one scope, `https://www.googleapis.com/auth/gmail.readonly`. Runway asks for nothing else, so it can't send, delete, label or change anything.
4. Set the publishing status to **In production** (**Publish app**). Leave it unverified: Google doesn't need to review an app only your household uses, and whoever connects a mailbox clicks through its "Google hasn't verified this app" warning once.

   :::caution[Don't leave it in "Testing"]
   While an app is in **Testing**, Google expires its refresh tokens after 7 days, so every mailbox would turn to **Reconnect** weekly.
   :::
5. **APIs & Services → Credentials → Create credentials → OAuth client ID**: choose **Web application** and add the **authorized redirect URI** `<RUNWAY_PUBLIC_URL>/api/mailboxes/callback`, such as

   ```
   https://runway.example.com/api/mailboxes/callback
   ```

   Without `RUNWAY_PUBLIC_URL`, on your own machine, it's the address you open Runway at instead, such as `http://localhost:8765/api/mailboxes/callback`.
6. Set the client ID as `GOOGLE_CLIENT_ID` and the secret as `GOOGLE_CLIENT_SECRET`, and start Runway again. **Settings → Services** now has an **Email receipts** row: choose **Connect Gmail** there, pick the Google account and agree to read-only access.

Access is read-only: Runway asks Google only for `gmail.readonly`, and a grant of anything else, or of more, is revoked at Google at once and nothing is kept. It talks only to Google's sign-in, token, revoke and Gmail API addresses. **Disconnect** under the mailbox tells Google to revoke Runway's access, then forgets the mailbox, even when Google can't be reached; you can always remove Runway at [myaccount.google.com/permissions](https://myaccount.google.com/permissions) too, and once Runway's daily check (with the daily sync) has asked Google, the row asks you to reconnect it.
