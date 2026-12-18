---
title: Settings
description: Accounts, bank connections, categories, rules, notifications, backups and assistants.
sidebar:
  order: 9
---

Settings has five tabs: **Accounts**, **Categories**, **Rules**, **Notifications** and **Data**. Accounts holds your bank connections, their accounts and the optional services; links to the old Connections tab open it.

![Runway's Settings page on a desktop: the Accounts tab](../../../../../screenshots/setup-desktop.png)

## Bank connections

The **Bank connections** card has a row per connection: the bank's logo, its name, the accounts it brings in (with their last digits when the bank gives them) and a pill saying where it stands: **Synced**, or what needs you in the warning colour (**Reconnect**, **Sync failed**, **Needs attention**, **Counted twice**, **Needs a decision**). Two logins at the same bank (two people's, say) are two rows, told apart by their accounts. Each Plaid connection is a row of its own; SimpleFIN brings in every bank you added at SimpleFIN Bridge with one setup token, and each of those banks is a row.

A row opens to the connection itself, then its accounts, each with everything below under [Accounts](#accounts):

- A Plaid connection says when it was connected and last synced, or what's wrong in a sentence, with **Sync** (or **Reconnect** when the bank wants you to sign in again) and **Remove**. A card it only brings statements for (its transactions come through SimpleFIN) is named there.
- A SimpleFIN bank says when SimpleFIN last synced and what SimpleFIN said about that bank, with a link to SimpleFIN Bridge (where banks are added and removed) and **Replace the setup token**.

An error shows only on the connection it belongs to: a Plaid connection's problem is on its row, never under SimpleFIN. What SimpleFIN says that names no bank is shown under the rows.

**Connect a bank**, at the foot of the card, opens the two ways to connect one (open to start with until a bank is connected), one open at a time:

- **SimpleFIN** (recommended, about $15 a year): create a setup token in [SimpleFIN Bridge](https://beta-bridge.simplefin.org) and paste it in. The first sync pulls about six months of history, with balances, transactions and investment positions.
- **Plaid**, with your own developer keys: up to two years of history, and card statements, due dates and loan terms (Plaid Liabilities) where the bank shares them. Banks that sign you in on their own site send you back to `<RUNWAY_PUBLIC_URL>/plaid/oauth`: add that address under Allowed redirect URIs in the Plaid Dashboard.

You can mix the two account by account. Switching an account's source keeps its history; transactions both providers have are matched up so nothing is counted twice.

The optional services follow, under **Optional**: **AI categorization** on your own Ollama server (its address and model) for [categorizing](/Runway/using/transactions/#ai-categorization) and card lookups, **Email receipts** (Gmail, read-only, [below](#email-receipts)), **Realie** for home values, **Finnhub** for real-time prices, **Logo.dev** for merchant and bank logos, and **Store imports**, which shows when each of Amazon, Target, Costco and Carta was last imported and points at [Runway for iPhone](/Runway/using/store-imports/), the app that does it. A service with an error says **Needs attention** with the problem in a sentence. Keys are hidden as you type and stored encrypted.

### Email receipts

**Email receipts** connects Gmail mailboxes, read-only, so Runway can find the receipt a shop emailed for an online purchase. Only your own Ollama server reads the receipts, so it's on only once Ollama is set up under **AI categorization** (its address saved); until then the row says only that, and a mailbox already connected stays listed and can still be disconnected there.

It needs a Google OAuth client of your own, made once (the steps are under [Configuration](/Runway/reference/configuration/#gmail-for-email-receipts)): enter its **Client id** and **Client secret**, then **Connect Gmail** and choose the account at Google. Runway asks Google only for read access (`gmail.readonly`); a grant of anything else, or of more, is revoked at Google at once and nothing is kept. Connect as many mailboxes as you like; connecting one again replaces its saved access. Each mailbox's access is stored encrypted and never shown, and a backup holds it encrypted too.

A mailbox Runway can't use shows **Reconnect** and the row says **Needs attention**: one restored from a backup made under another `RUNWAY_SECRET_KEY` at once, and one whose access was revoked at Google once Runway has asked Google, which it does once a day with the daily sync. **Disconnect** (press it twice) revokes the access at Google and forgets the mailbox; if Google can't be reached it's forgotten all the same, and you remove Runway at [myaccount.google.com/permissions](https://myaccount.google.com/permissions). Mailboxes belong to the household, like the bank connections: everyone who can sign in sees and can disconnect them. A mailbox lasts only as long as the person who connected it can sign in: once they can't (taken off `OIDC_ALLOWED_EMAILS`, say), Runway disconnects it the same way. AI assistants ([MCP](/Runway/using/mcp/)) never reach them.

**Sync** runs once a day at 7 AM in Runway's time zone (`TZ`), late enough for overnight ACH, and whenever you press **Sync now** in the sidebar.

A Plaid connection's sync brings in what Plaid has fetched from the bank by then: Runway doesn't use Plaid's paid Transactions Refresh to have it fetch early.

## Accounts

Every account from your banks, under the connection that brings it in, with its source, balance and last sync. Accounts no connection brings in any more (a removed Plaid connection's, say) are under **Other accounts**, with the hidden and deleted ones. A link to an account (an alert in Needs attention, say) opens its connection and the account.

- **Rename or hide** an account from its row. A hidden account is left out of lists, totals, the forecast and the investment pages; its transactions are kept.
- **Use for the forecast** marks the account Overview forecasts.
- **Credit cards:** the card's **Statement** (the issuer's through Plaid, or the one you enter: closing date, balance, due date and minimum), the account that pays it and how (**Pay:** in full, the minimum or a fixed amount).
- **Loans:** the interest rate and monthly payment, from the lender through Plaid or entered by you, for the loan's paydown on Net worth and in the retirement plan.
- **Owner:** whose account it is, a label for Churning and the retirement plan.
- **Delete** an account, its transactions, statements and the rules that only apply to it. It stays deleted through syncs; **Restore** under the list brings it back with the next sync.
  - When something depends on the account (its recurring items, the rules that only apply to it, budgets paid with it, cards paid from it, the home or car it's the loan for, the churning card it is, or the forecast's account), the confirmation lists it with counts and **Delete** waits for you to say where it goes: pick an account in **Move these to…** (another card for a card, typically the one that replaces a reissued card; a checking or savings account for either; another loan for a loan), or tick **Delete them with the account instead**. Moved recurring items keep their edits, skips and the payments linked to them on other accounts; their payments now match on the new account. A bank bonus linked to the account, the account's own payment settings and the amounts you changed on its forecast don't move: they're listed with their counts too, and the bonus stays without an account. The move and the delete happen together, or not at all, and restoring the account later doesn't take back what moved.

## Categories and rules

[Categories](/Runway/using/transactions/#categories) have one level of subcategories, each with an emoji, a colour and the card its spending goes on. Removing one that's in use asks where its transactions should go. [Rules](/Runway/using/transactions/#rules) categorize, rename, split or send transactions to review.

## Notifications

Web Push to your phone or computer: a card payment coming up, the forecast getting low, a recurring payment that didn't show up, a large charge, a sync that keeps failing, and Churning's deadlines. Each alert is sent once, and notifications are each person's own. Turn them on from the device that should get them (inside the installed app on an iPhone); the Devices list shows each one. Setting up the app on a phone is in [Phone, backups and Postgres](/Runway/start/deployment/#on-your-phone).

## Data

- **App lock** (Face ID, Touch ID or a passkey before Runway opened on a device) has been removed: a browser that had it on opens straight to Runway after updating, and the encrypted copy of lists it kept on that device is deleted.
- **Backup and restore:** one file holding everything, restorable into SQLite or Postgres. Choosing a file shows what it holds before **Restore** asks you to type `RESTORE`; a copy of what was there is kept in the data directory. See [Backups](/Runway/start/deployment/#backups-and-restore).
- **AI assistants (MCP):** Runway's address for assistants, the ones you've approved and Runway for iPhone (each with **Disconnect**), and the switches that let them change churning, categorize, or change anything. See [AI assistants](/Runway/using/mcp/).
- **Version:** the release you're running.
