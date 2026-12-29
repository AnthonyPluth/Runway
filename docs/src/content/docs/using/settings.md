---
title: Settings
description: Categories, rules, optional services, notifications, backups and assistants.
sidebar:
  order: 9
---

Settings has five tabs: **Services**, **Categories**, **Rules**, **Notifications** and **Data**. Your bank connections and their accounts are under [Accounts › Connections](/Runway/using/net-worth/#connections); the old links to Settings' Accounts and Connections tabs open them there.

![Runway's Settings page on a desktop: the Services tab](../../../../../screenshots/setup-desktop.png)

## Services

The optional services, under **Optional** (links to the old Extension tab open it): **AI categorization** on your own Ollama server (its address and model) for [categorizing](/Runway/using/transactions/#ai-categorization) and card lookups, **Email receipts** (Gmail, read-only, [below](#email-receipts)), **Store lookup** (Apple Maps, for [finding the store you're in](/Runway/using/churning/#the-store-youre-in) in Which card?; off unless you turn it on), and **Store imports**, which shows when each of Amazon, Target, Costco and Carta was last imported, lists **Recent orders** (press one to open [its page](/Runway/using/store-imports/)) and points at [Runway for iPhone](/Runway/using/store-imports/), the app that does it. A service with an error says **Needs attention** with the problem in a sentence.

The services' keys aren't entered here: they're [environment variables](/Runway/reference/configuration/#service-keys). Email receipts and Store lookup have a row once their keys are set, and Carta's API is under Store imports once its are, while it's connected, or while its environment is Carta's Playground or the sample data. **Realie** (home values), **Finnhub** (real-time prices) and **Logo.dev** (logos) have nothing to set up but a key, so each has a row only while its key is refused or it keeps failing: **Needs attention**, with the problem and the variable's name. The row goes once the service works again.

**Keys still saved in Runway**, at the top, is there only while Runway holds a key from before that was so. It says how many are also set as variables, so that their copies here aren't used, and how many of those are different from the variable; **Remove copies** (press it twice) deletes those copies and nothing else. It names the keys that are only here, which Runway still uses: [how to move them](/Runway/start/docker/#moving-keys-out-of-settings).

### Email receipts

**Email receipts** connects Gmail mailboxes, read-only, so Runway can find the receipt a shop emailed for an online purchase. Only your own Ollama server reads the receipts, so it's on only once Ollama is set up under **AI categorization** (its address saved); until then the row says only that, and a mailbox already connected stays listed and can still be disconnected there.

It needs a Google OAuth client of your own, made once and set as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (the steps are under [Configuration](/Runway/reference/configuration/#gmail-for-email-receipts)). The row shows once both are set, or while a mailbox is connected. Then choose **Connect Gmail** and the account at Google. Runway asks Google only for read access (`gmail.readonly`); a grant of anything else, or of more, is revoked at Google at once and nothing is kept. Connect as many mailboxes as you like; connecting one again replaces its saved access. Each mailbox's access is stored encrypted and never shown, and a backup holds it encrypted too.

A mailbox Runway can't use shows **Reconnect** and the row says **Needs attention**: one restored from a backup made under another `RUNWAY_SECRET_KEY` at once, and one whose access was revoked at Google once Runway has asked Google, which it does once a day with the daily sync. **Disconnect** (press it twice) revokes the access at Google and forgets the mailbox; if Google can't be reached it's forgotten all the same, and you remove Runway at [myaccount.google.com/permissions](https://myaccount.google.com/permissions). Mailboxes belong to the household, like the bank connections: everyone who can sign in sees and can disconnect them. A mailbox lasts only as long as the person who connected it can sign in: once they can't (taken off `OIDC_ALLOWED_EMAILS`, say), Runway disconnects it the same way. AI assistants ([MCP](/Runway/using/mcp/)) never reach them.

## Categories and rules

[Categories](/Runway/using/transactions/#categories) have one level of subcategories, each with an emoji, a colour and the card its spending goes on. Removing one that's in use asks where its transactions should go. [Rules](/Runway/using/transactions/#rules) categorize, rename, split or send transactions to review.

## Notifications

Web Push to your phone or computer: a card payment coming up, the forecast getting low, a recurring payment that didn't show up, a large charge, a sync that keeps failing, and Cards & rewards' deadlines. Each alert is sent once, and notifications are each person's own. Turn them on from the device that should get them (inside the installed app on an iPhone); the Devices list shows each one. Setting up the app on a phone is in [Phone, backups and Postgres](/Runway/start/deployment/#on-your-phone).

## Data

- **App lock** (Face ID, Touch ID or a passkey before Runway opened on a device) has been removed: a browser that had it on opens straight to Runway after updating, and the encrypted copy of lists it kept on that device is deleted.
- **Backup and restore:** one file holding everything, restorable into SQLite or Postgres. Choosing a file shows what it holds before **Restore** asks you to type `RESTORE`; a copy of what was there is kept in the data directory. See [Backups](/Runway/start/deployment/#backups-and-restore).
- **AI assistants (MCP):** Runway's address for assistants, the ones you've approved and Runway for iPhone (each with **Disconnect**), and the switches that let them change churning, categorize, or change anything. See [AI assistants](/Runway/using/mcp/).
- **Version:** the release you're running.
