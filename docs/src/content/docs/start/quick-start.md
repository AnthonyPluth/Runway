---
title: Quick start
description: Run Runway with Docker or from source, and connect your first bank.
sidebar:
  order: 1
---

## Docker

```bash
git clone https://github.com/AnthonyPluth/Runway.git
cd Runway
cp .env.example .env      # set RUNWAY_PUBLIC_URL, OIDC_ISSUER, OIDC_CLIENT_ID/SECRET, OIDC_ALLOWED_EMAILS
docker compose up -d
```

The image is `ghcr.io/anthonypluth/runway:latest` (Intel/AMD and ARM). Beyond `localhost`, Runway requires sign-in through an OpenID Connect provider such as Authentik, Authelia, Keycloak, Pocket ID, Google or Microsoft Entra. [Install with Docker](/Runway/start/docker/) walks through registering Runway with your provider, the first start, HTTPS and updates.

## From source

You need Python 3.14, [Poetry](https://python-poetry.org/docs/#installation) 2 (`pipx install poetry`) and Node 26 (to build the web app).

```bash
git clone https://github.com/AnthonyPluth/Runway.git
cd Runway
poetry install --no-root                   # the dependencies, into a virtualenv just for Runway
(cd frontend && npm ci && npm run build)   # the web app, into runway/static/app (again after each update)
poetry run python run.py
```

Open `http://localhost:8765`. Your data is in `data/runway.db`. To look around with made-up data first, run `poetry run python run.py demo`.

## First steps

1. **Connect your bank** under **Accounts › Connections**. **SimpleFIN** is the easiest (about $15 a year): create a setup token in [SimpleFIN Bridge](https://beta-bridge.simplefin.org) and paste it in. **Plaid** needs your own developer keys, set as [variables](/Runway/reference/configuration/#service-keys), and reaches further back. Accounts from Plaid wait under **Accounts › Connections** for you to add them.
2. **Give each credit card its statement**, so Runway knows what's due and when: through Plaid where the bank shares statements, or by entering the latest one on the card under **Accounts › Connections**. Set each card's paying account there too.
3. **Choose your forecast account:** click the account name above the balance on **Overview**, or mark the account **Use for the forecast** under Accounts › Connections.
4. **Add your paychecks and bills** on **Recurring**, or accept the ones Runway spots in your history.
5. Optionally add your Ollama server's address for AI categorization under **Settings → Services**, and set [the keys](/Runway/reference/configuration/#service-keys) for home values (Realie), real-time prices (Finnhub) or logos (Logo.dev) as environment variables.

Next: what each page does, starting with the [Dashboard](/Runway/using/overview/); every environment variable is in [Configuration](/Runway/reference/configuration/).
