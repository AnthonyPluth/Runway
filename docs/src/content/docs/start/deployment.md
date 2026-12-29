---
title: Phone, backups and Postgres
description: Runway on your phone, backups and restore, and the database.
sidebar:
  order: 3
---

Running Runway on a server is in [Install with Docker](/Runway/start/docker/). This page covers the rest of a deployment.

## On your phone

Open Runway in Safari on your iPhone, tap **Share → Add to Home Screen**, and open it from the new icon: it runs full screen like an app. For notifications (iOS 16.4 or later), go to **Settings → Notifications** inside the installed app and tap **Turn on notifications**; on a computer, the same button works in Chrome, Edge, Firefox or Safari. Both need Runway served over `https://`.

![Runway's Dashboard on a phone](../../../../../screenshots/overview-top-phone.png)

Notifications are sent with Web Push, signed and end-to-end encrypted, straight to your browser's push service (Apple's, Google's or Mozilla's). No third-party notification service is involved.

## Backups and restore

A backup is one gzip'd JSON file holding every table. It works across databases, so it's also how you move Runway between machines or from SQLite to Postgres.

```bash
poetry run python run.py backup                  # writes runway-backup-YYYY-MM-DD.json.gz
poetry run python run.py restore <file> [--yes]  # replaces everything with the backup (stop Runway first)
```

The same is under **Settings → Data**, which also shows when a backup was last downloaded. Backups include your bank access, and any service key still saved in Runway, encrypted with `RUNWAY_SECRET_KEY` (restoring elsewhere needs the same key, or you connect the banks again). [Service keys set as variables](/Runway/reference/configuration/#service-keys) aren't in them. Sign-in sessions and assistants' connections aren't included: reconnect those after a restore.

- **In Settings,** choosing a file shows what it holds (when it was made, from which database, how many accounts, transactions, recurring items and budgets), and **Restore** says how many transactions it replaces and asks you to type `RESTORE`. Before replacing anything, Runway saves what was there as `runway-before-restore-<date-time>.json.gz` in the data directory (`./data`, or `/data` in Docker); restore that file the same way to go back, and delete it once you no longer need it.
- **From the command line,** stop Runway first (`docker compose stop runway`, then `docker compose run --rm runway python run.py restore /data/<file>`), so a sync can't mix its rows in.
- **From an older version:** a backup records the database version it was made with, and restoring one from an older version brings its data up to date the way updating Runway would have. A backup from a newer version than the one you're running is refused: update first.

## Postgres

Set `DATABASE_URL` (`postgresql://user:password@host:5432/db`; the driver is already installed). Runway creates its tables on first start; restore a backup to bring your data along. Without `DATABASE_URL`, Runway uses SQLite in its data directory.

## Migrations

Runway keeps its schema up to date by itself: on every start it applies any new migrations, on SQLite and Postgres alike. A migration that has to remove data saves a backup of the whole database in the data directory first (`runway-before-migration-<number>-<date-time>.json.gz`) and logs how many rows it removed from each table. That copy holds your bank access too (encrypted), so delete it once you're happy with the result.
