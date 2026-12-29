# Security

Runway holds bank access and financial history, so security reports are welcome and taken seriously.

## Reporting a vulnerability

Please report it privately through GitHub: the repository's **Security** tab → **Report a vulnerability**
([open a private report](https://github.com/AnthonyPluth/Runway/security/advisories/new)). Don't open
a public issue for a security problem. Include what you found, how to reproduce it, and the version (shown under
Settings → Data). You'll get an answer within a week, and a fix is released as soon as it's ready.

## Supported versions

Only the latest release gets security fixes. Update with `docker compose pull && docker compose up -d`.

## Running Runway safely

See [Putting Runway on the internet](https://anthonypluth.github.io/Runway/start/docker/#putting-runway-on-the-internet) in the docs: HTTPS in front, sign-in
limited to you, a `RUNWAY_SECRET_KEY`, and private backups. The iPhone app signs in with OAuth as whoever approved it, and is signed out at once
when it's disconnected under Settings → Data → Connected assistants, when you sign out in the app, or when that
person can no longer sign in. Besides its web session, its token opens only the store imports
(`/api/ext/*`), where it is the only credential accepted; an assistant's token opens neither.

## Service keys

The keys of the services Runway connects to (Plaid, Realie, Finnhub, Logo.dev, Google, Apple Maps, Carta, and
SimpleFIN's access if you choose) are environment variables (`runway/storage/env_keys.py`), so they don't have to be in
the database or in its backups.

- **What Runway does with one:** it uses it in its own requests to that service, and says only whether it's set. No
  value is in a reply to the web app, an error or the log, which names the variable; at start the log counts how many
  are in use. To notice that a Realie or Logo.dev key changed, the database keeps a short keyed hash of it, which can't
  be used to check a guess of the key without Runway's own secret key. The services themselves need two in an address
  your browser opens: the client id in the sign-in links of Google and Carta, and the Apple Maps Team and Key IDs in
  the token MapKit JS gets. None of those is a secret.
- **Keys saved by an earlier version**, which took them in Settings, stay in the database, encrypted, and are used while
  their variable isn't set. Runway never deletes one by itself: **Remove copies** under Settings → Services deletes the
  ones a variable also sets. Backups made before that still hold them. AI assistants can't reach that card or its
  button.
- **What this doesn't protect against:** whoever controls the host, or can run commands in the container, can read the
  running app's environment.

`tests/test_env_keys.py` checks each variable, and that no reply, error or log line holds a value.

## Secrets from Infisical (optional)

Runway's own secrets (`RUNWAY_SECRET_KEY`, `DATABASE_URL`, `OIDC_CLIENT_SECRET` and the like) are environment
variables. With a credential file mounted at `/run/secrets/infisical`, the image's entry point (`with_secrets.py`)
fetches them at each start from the Infisical at `INFISICAL_DOMAIN` and hands them to Runway in memory: they aren't
written to disk and aren't in the container's settings (`docker inspect`). Without the file nothing is fetched or sent.

- **What is sent:** two requests, to that address and no other: `POST /api/v1/auth/universal-auth/login` with the
  machine identity's client id and secret, then `GET /api/v4/secrets` with the access token that gave, the project's
  id, the environment and the path. Nothing about your finances. They go through the same `tls.urlopen` as Runway's
  other requests: certificates are checked, a proxy set on the container is used, and a redirect is refused rather
  than followed, since it could take the credential to another host.
- **`https://` or `http://`:** with an `https://` address the credential is encrypted on the way. With `http://` it
  isn't, and neither are the access token and every secret that comes back: anyone who can read the traffic between
  the two containers, or a proxy set for `http://` addresses, has them all, `RUNWAY_SECRET_KEY` included. Use
  `http://` only when both containers share a private Docker network on one machine. Each start with it logs a warning.
- **What it logs:** counts, HTTP status codes and fixed texts, never a value, a token, an address, the data folder's
  path or what Infisical answered.
- **When something is missing:** Runway doesn't start without its secrets. It refuses to start rather than make a
  new key when it finds none, or a new, empty database when it has neither a `DATABASE_URL` nor a SQLite file.
- **What this doesn't protect against:** whoever controls the host, or can run commands in the container, can read
  the running app's environment, and the credential file stays readable to the app, so whoever takes over the app
  can read whatever that machine identity can. Give the identity read access to Runway's secrets only, keep the
  file's mode at 0400, owned by the container's user (1000), and keep the access token's lifetime short in Infisical
  (the entry point drops the token when Runway starts, but doesn't revoke it).

See [Secrets from Infisical](https://anthonypluth.github.io/Runway/start/docker/#secrets-from-infisical);
`tests/test_with_secrets.py` checks it against a local HTTP server (the exact requests, no other connection, no redirect
followed, nothing secret in the log).

## One household, not one account per person

Runway has no accounts of its own: sign-in decides who gets in, and everyone who gets in (`OIDC_ALLOWED_EMAILS`,
`OIDC_ALLOWED_GROUPS`) sees and can change everything. That includes the bank connections, the Gmail
mailboxes anyone connected for Email receipts, the assistants anyone connected, the "let assistants change churning"
and "change anything" switches, the backup (which holds the bank access, and any service key still saved in Runway,
encrypted with `RUNWAY_SECRET_KEY`) and restoring one. A Gmail mailbox, like an assistant's approval, lasts only as long as the
person who connected it may sign in. An account's owner and a card's owner are labels that say whose something
is, not who may see it. That's by design: it's built for one person or one household. Don't let in anyone you
wouldn't hand your finances to, and don't share one Runway between households.
