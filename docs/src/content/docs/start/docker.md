---
title: Install with Docker
description: Register Runway with your sign-in provider, start it, and put it on the internet safely.
sidebar:
  order: 2
---

Runway signs you in through your OpenID Connect provider (Authentik, Authelia, Keycloak, Pocket ID, Google, Microsoft Entra, …). The image holds Python, Runway's dependencies and Runway itself; it keeps its data in SQLite under `/data`, or in Postgres if you set `DATABASE_URL`.

## 1. Register Runway with your provider

Create an OIDC / OAuth2 application (a confidential client, authorization code flow):

| Setting | Value |
|---|---|
| Redirect URI | `<RUNWAY_PUBLIC_URL>/auth/callback` |
| Post-logout redirect URI | `<RUNWAY_PUBLIC_URL>/auth/signed-out` (optional) |
| Scopes | `openid email profile` (plus `groups` for group-based access) |
| ID token signing | RS256 (the usual default); PS256, ES256 and EdDSA work too |

Note the issuer URL, client ID and client secret.

## 2. Start it

```bash
git clone https://github.com/AnthonyPluth/Runway.git
cd Runway
cp .env.example .env        # fill in RUNWAY_PUBLIC_URL, OIDC_* and OIDC_ALLOWED_EMAILS
docker compose up -d
docker compose logs -f runway
```

Open `RUNWAY_PUBLIC_URL`. You're sent to your provider to sign in, then back to Runway. If a setting is missing, the container stops with a message saying which one. Sign out with the arrow next to your name at the bottom of the sidebar.

The image is `ghcr.io/anthonypluth/runway:latest`, for Intel/AMD and ARM. Each release is also tagged with its version (`1.2.3`, `1.2`, `1`). To stay on a version, set `image: ghcr.io/anthonypluth/runway:1.2` in `docker-compose.yml`; every released version stays in the registry. The running version is under **Settings → Data**.

## Moving your data from another machine

1. On the old machine: **Settings → Data → Backup → Download a backup** (or `poetry run python run.py backup`).
2. On the server, sign in and go to **Settings → Data → Backup → Restore**, choosing that file. Or copy it into `./data`, stop the container, and run `docker compose run --rm runway python run.py restore /data/<file> --yes`.

The backup holds your bank access, and any service key still saved in Runway, encrypted with your `RUNWAY_SECRET_KEY`: set the same key on the server (or copy `secret.key` into its `./data`) before restoring. Under a different key they can't be read: put the old key in `RUNWAY_SECRET_KEY_OLD` for one start and Runway re-encrypts them, or connect the banks again and set the keys as [variables](/Runway/reference/configuration/#service-keys). Service keys that are variables already aren't in the backup: bring them along with your `.env`. See [Backups](/Runway/start/deployment/#backups-and-restore).

## Postgres (optional)

Set `DATABASE_URL` in `.env` (`postgresql://runway:password@db-host:5432/runway`) and restart. Runway creates its tables on first start and applies schema migrations whenever a new version starts; restore a backup to bring your data along. `docker-compose.yml` has a commented-out `db` service if you want Postgres alongside Runway.

## Putting Runway on the internet

Runway is built to be reachable from anywhere, set up like this:

1. **HTTPS in front.** A reverse proxy with a certificate (Caddy, Traefik, nginx) or Tailscale Funnel, with `RUNWAY_PUBLIC_URL` set to that `https://` address. Runway refuses to start with a plain `http://` internet address. If the proxy runs on the same machine, publish the port on localhost only (`"127.0.0.1:8765:8765"` in `docker-compose.yml`).
2. **Sign-in limited to you.** `OIDC_ALLOWED_EMAILS` and/or `OIDC_ALLOWED_GROUPS`; avoid `OIDC_ALLOW_ANY_USER`. Turn on two-factor sign-in at your provider. Everyone you let in shares one Runway: the same accounts, settings, bank connections and backups. Let in only people you'd hand your finances to ([SECURITY.md](https://github.com/AnthonyPluth/Runway/blob/main/SECURITY.md)).
3. **A secret key.** `RUNWAY_SECRET_KEY` (`openssl rand -base64 32`), kept in your password manager. It encrypts the bank access Runway saves. Without it, the key is `./data/secret.key`: back it up with the database. To change it, put the old one in `RUNWAY_SECRET_KEY_OLD` for one start, and keep it as long as you keep backups made with it.
4. **Rate limiting at the proxy** (optional): Runway caps how many requests it handles at once, and the proxy can limit requests per address.
5. **Backups kept private.** They hold your transactions, and your bank access encrypted with your key.
6. **Updates.** `docker compose pull && docker compose up -d` (or let Watchtower do it). Migrations run on start; take a backup first if you like to be careful.
7. **AI assistants** connect with OAuth at `<RUNWAY_PUBLIC_URL>/mcp` ([AI assistants](/Runway/using/mcp/)). Behind a forward-auth proxy (`RUNWAY_ALLOW_NO_AUTH=1`), exempt `/mcp`, `/oauth/register`, `/oauth/token`, `/oauth/revoke` and `/.well-known/oauth-*` from it, and keep `/oauth/authorize` behind it.

## Secrets from Infisical

Optional. Runway can fetch its secrets from your own [Infisical](https://infisical.com) each time the container starts, so they aren't kept in `.env` or in the container's settings. Without the credential file below nothing changes: the container starts as it always has and never contacts Infisical.

Your Infisical must be v0.158.3 (February 2026) or newer. With an older one, secrets that a folder imports from another folder are left out without a word, or, before v0.150.0, the request for secrets is answered with HTTP 404.

You need a machine identity in Infisical with Universal Auth, a client secret for it, and read access to the one project, environment and path that hold Runway's secrets. Give it nothing else, and make one for each app.

1. **Write the credential file** with a text editor, named `infisical`, beside `docker-compose.yml` and not in `./data`:

   ```ini
   INFISICAL_UNIVERSAL_AUTH_CLIENT_ID=the client id
   INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=the client secret
   ```

   The container runs as user 1000, so that user has to be able to read it, and nobody else should (if you set another `user:`, use that one):

   ```bash
   sudo chown 1000:1000 infisical && sudo chmod 0400 infisical
   ```

2. **Mount it** at `/run/secrets/infisical` and say where your Infisical is, in `docker-compose.yml`:

   ```yaml
   services:
     runway:
       environment:
         INFISICAL_DOMAIN: https://infisical.example.com
         INFISICAL_PROJECT_ID: the project's id
       volumes:
         - ./data:/data
         - ./infisical:/run/secrets/infisical:ro
   ```

   The environment is `prod` and the path is `/` unless you set `INFISICAL_ENVIRONMENT` and `INFISICAL_SECRET_PATH` ([Configuration](/Runway/reference/configuration/#secrets-from-infisical)). Use an `https://` address: [why](#https-or-http).

3. **Start it** with `docker compose up -d`. The log says how many secrets were read, never which or what.

A secret in Infisical has the name of the [variable](/Runway/reference/configuration/) it sets and wins over a variable of the same name on the container. `PATH`, `HOME` and names starting with `PYTHON`, `LD_` or `INFISICAL_` are ignored. Keep `RUNWAY_PORT` and `RUNWAY_HOST` as ordinary variables: the container's health check reads the port and doesn't see what came from Infisical. A secret you change in Infisical takes effect at the next restart. Secrets a folder imports are read too: the folder's own win, then those of the import listed last.

### https or http

At each start Runway sends your Infisical the client id and secret, and gets every secret back.

- **`https://`**: all of it is encrypted, and Runway checks the certificate first. If your certificate comes from an authority of your own, mount that authority's certificate and set `SSL_CERT_FILE` to its path in the container.
- **`http://`**: none of it is encrypted. Anyone who can read the traffic between the two containers gets the credential and all of Runway's secrets, the key to its saved data included, and so does a proxy set with `HTTP_PROXY` unless `NO_PROXY` names your Infisical. Use it only when both containers share a private Docker network on the same machine, never across your home network. Runway still starts, and logs a warning each time.

Runway doesn't follow a redirect, because it could take the credential somewhere else. If your proxy sends `http://` on to `https://`, set `INFISICAL_DOMAIN` to the `https://` address: with the other one the start fails, and the credential has already crossed the network unencrypted.

### Moving an existing install

The order matters: `RUNWAY_SECRET_KEY` decrypts what Runway has saved, and a different one can't read it.

1. Download a backup (**Settings → Data → Backup**).
2. Copy the values you use now into Infisical under the same names, exactly as they are and without any quotes around them: `RUNWAY_SECRET_KEY` and `DATABASE_URL` first, then the others, such as `OIDC_CLIENT_SECRET`. If you use the built-in SQLite database, there is no `DATABASE_URL` to copy. If you never set `RUNWAY_SECRET_KEY`, your key is the file `./data/secret.key`: leave it there, and don't add a key to Infisical.
3. Mount the credential file and start Runway as above, with the old variables still in place. Check that the log says the secrets were read and names the database you expect, and that your accounts still sync.
4. Remove the old variables from `.env`, delete the `RUNWAY_SECRET_KEY`, `DATABASE_URL` and `OIDC_CLIENT_SECRET` lines under `runway` in `docker-compose.yml`, and run `docker compose up -d` again. `RUNWAY_PUBLIC_URL`, `OIDC_ISSUER` and `OIDC_CLIENT_ID` stay in `.env`, where the Compose file asks for them, and so does `POSTGRES_PASSWORD` if you use its `db` service, which doesn't read Infisical.

To go back, put the variables and the lines back and remove the mount.

### When Infisical can't be reached

Runway never starts without its secrets. It keeps trying, waiting up to a minute between tries, and starts by itself once Infisical answers. Until then nothing listens on its port, so after a few minutes Docker shows the container as unhealthy. A running Runway doesn't need Infisical until its next restart.

| The log says | Look at |
|---|---|
| No usable answer from Infisical, or it didn't answer within 30 s | Whether Infisical is running, `INFISICAL_DOMAIN`, that the container can reach it, and that [its certificate is trusted](#https-or-http) |
| answered with a redirect | `INFISICAL_DOMAIN`: it must be the address the redirect leads to, usually the `https://` one |
| answered the sign-in with HTTP 401 or 403 | The client id and secret in the credential file. After changing it, run `docker compose up -d --force-recreate runway` |
| answered the request for secrets with HTTP 403 or 404 | `INFISICAL_PROJECT_ID`, the environment, the path, what the machine identity may read, and that Infisical is v0.158.3 or newer |
| has no secrets to use | The environment and the path |
| Runway didn't start | The rest of that line: a setting or a file to correct. Runway stops; if Docker starts it again, it says the same until you do |

Runway also refuses to start when `DATABASE_URL` is in neither Infisical nor the container's variables and there is no `runway.db` in the data folder, because it would otherwise make a new, empty database; and when `RUNWAY_SECRET_KEY` is in neither and there is no `secret.key` there, because it would otherwise make a new key. An old `runway.db` still in the folder from before you moved to Postgres counts as one: without `DATABASE_URL`, Runway starts on that.

For a new install on the built-in SQLite database, start Runway once without the credential file, so that it makes `runway.db`, and then mount it.

### Running commands

`docker compose run` fetches the secrets by itself. `docker compose exec` starts a command beside the running app, without them, so put `python with_secrets.py` in front. Without it, a command doesn't know your `DATABASE_URL` and uses a SQLite database in the data folder instead, making an empty one if need be: a backup made that way is empty.

```bash
docker compose exec runway python with_secrets.py python run.py backup /data/backup.json.gz
```

## Moving keys out of Settings

Earlier versions took the keys of Plaid, Realie, Finnhub, Logo.dev, Google, Apple Maps and Carta in Settings. They're [environment variables](/Runway/reference/configuration/#service-keys) now. Updating changes nothing: a key saved in Runway is still used until its variable is set, and Runway never deletes one by itself. While any are left, **Settings → Services** has a **Keys still saved in Runway** card at the top, which names the ones that are only there.

1. Download a backup (**Settings → Data → Backup**).
2. Find each key where you keep it or on the service's own page. Runway never shows a saved one. For Plaid, Google and Carta use the values you use now: what's connected with one app has to be connected again under another.
3. Set the [variables](/Runway/reference/configuration/#service-keys) in `.env`, or in [Infisical](#secrets-from-infisical) under the same names, and run `docker compose up -d`. If your Plaid keys are its sandbox's, set `PLAID_ENV=sandbox` too. If you chose the sandbox in an earlier version, it stays in use until `PLAID_ENV` is set: to move to production keys, set `PLAID_ENV=production` with them. The log says how many it found.
4. Check that your accounts still sync. The card now says how many of the saved keys are also set outside Runway, and how many of those are different. A different one isn't an error: Runway uses the variable, so make sure that's the right value.
5. Choose **Remove copies**. It deletes only the saved keys whose variable is set.

A backup made before that still holds the old keys, encrypted with your `RUNWAY_SECRET_KEY`. Restoring it brings the copies back, and the card with them.

### SimpleFIN in a variable

SimpleFIN's access is saved when you paste a setup token in Accounts › Connections, and it can stay there: the card doesn't ask you to move it. To keep it with your other secrets instead, exchange a setup token yourself. A token works once, so make a new one in [SimpleFIN Bridge](https://beta-bridge.simplefin.org), then:

```bash
curl -X POST -H "Content-Length: 0" "$(echo 'the setup token' | base64 --decode)"
```

It prints an address starting with `https://`. Set it as `SIMPLEFIN_ACCESS_URL` and run `docker compose up -d`. Keep it as private as a password: whoever has it can read your accounts.

While that variable is set, Runway takes no setup token (Accounts › Connections has no field for one). When SimpleFIN asks for a new one, do the same again and replace the variable's value.

## Notes

- Installing Runway on an iPhone and push notifications both need an `https://` `RUNWAY_PUBLIC_URL`. So does the iPhone app: it signs in through Runway's own sign-in (OIDC) at that address, and can't sign in behind a forward-auth proxy (`RUNWAY_ALLOW_NO_AUTH=1`). Notifications go through Apple's, Google's or Mozilla's push service, so the server needs outbound HTTPS to them.
- **Plaid:** banks that sign you in on their own site send you back to `<RUNWAY_PUBLIC_URL>/plaid/oauth`. Add it under **Allowed redirect URIs** in the Plaid Dashboard. Google and Carta have [theirs](/Runway/reference/configuration/#redirect-uris).
- A session ends after 14 days without using Runway (`RUNWAY_SESSION_DAYS`) and at most 90 days after signing in; someone let in by `OIDC_ALLOWED_GROUPS` signs in again after 14 days, so leaving the group takes effect. Signing out ends the Runway session and your provider session.
- Runway answers only to addresses that are yours: `RUNWAY_PUBLIC_URL`'s host, local IPs, `*.local`, plain names like `nas`, and Tailscale names. Add others with `RUNWAY_ALLOWED_HOSTS`.
- Already signing in through a proxy (Authelia forward-auth, Cloudflare Access, oauth2-proxy)? Leave `OIDC_ISSUER` empty, set `RUNWAY_ALLOW_NO_AUTH=1`, and don't expose port 8765 except through that proxy.
