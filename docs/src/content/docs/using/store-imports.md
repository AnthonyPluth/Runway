---
title: Store orders and grants
description: Bring in Amazon, Target, Costco and Carta orders and grants with Runway for iPhone.
sidebar:
  order: 10
---

Amazon, Target and Costco don't offer an API for your own order history, so [Runway for iPhone](/Runway/start/ios/#store-imports-amazon-target-costco-carta) reads it the way their websites do, signed in to each store inside the app, and sends it to **your** Runway. Runway then matches each card charge to its order and splits the transaction by what you bought ($84 at Target: $52 Groceries, $32 Household).
A matched transaction has a receipt icon on Transactions (the **Has receipt** pill lists them all): click it to see what was in the order, category by category. Under Settings → Services → Store imports, pressing an order in **Recent orders** opens it on a page of its own (a sheet on a computer or tablet): its card charges, then one row per category, largest first, with that category's items inside. Items with no category are listed first, with **Choose category** (and **Suggest**, when AI is set up). Press an item to change its category; it applies to that item in every order. **Split by items**, **Not this transaction** and an item's category can each be undone from their message. The transaction's details show the order too, with **Split by items** and, once split, the split by category (see [Splits and receipts](/Runway/using/transactions/#splits-and-receipts)).

- **Amazon:** your Payments → Transactions pages (every card charge, with its order number; Amazon charges each
  shipment separately) and each order's details page. Runway opens these as a desktop browser would, because the phone
  layout has no order details it can read; Amazon's sign-in stays a phone page.
- **Target:** online orders and in-store purchases linked to your Target account (Target Circle, the Wallet barcode,
  a saved card or your phone number at the register).
- **Costco:** your warehouse, gas station and car wash receipts, as costco.com's Orders & Purchases page lists them,
  each with all of its items (instant savings are taken off the items they're for). Your Costco sign-in never leaves
  the phone: only the receipts go to Runway. Orders placed on costco.com aren't read yet.
- **Carta:** your stock options, RSUs and shares, and each company's latest share price, as carta.com shows them to
  you. It opens the portfolios in your Carta account list (up to three) and the holdings pages Carta links to, only
  on app.carta.com. When a page won't open, the rest is still read and saved, but the import counts as failed: the date
  of the last read stays, and a warning in Settings and on Equity says some holdings may be out of date until a read
  opens every page. It reads only; it never follows sign-out, exercise, accept or download links. Carta signs you out
  often, so you choose in the app how often it is read (every day, about once a week or about once a month); reading it
  less often means fewer sign-ins. When a read finds no grants, the message in Settings and on Equity ends with the
  pages it opened and the addresses it saved replies from, their numbers blanked, to show where the read went. Runway
  saves the last read (encrypted) so you can download it when something is missing: only the replies that can hold your
  grants or lead to them, not Carta's support chat or menus, and not the data that a page outside your holdings comes
  with (the start page's is your profile) unless a grant is in it. "…" stands in for the value of anything Carta names
  as an email, a support PIN or a sign-in token or key, also in the addresses in a reply. A read that an older version
  of Runway saved is cleaned the same way when you download it. The file still holds your name, companies and grants,
  and any email or token that Carta gives another name, so look through it before you share it.

The app sends pages only to the Runway you're signed in to, and Runway never sees your store passwords.

:::note
The browser extension that used to do this has been removed; imports now come from Runway for iPhone. If you still have the extension installed, remove it: it no longer works, and the key you made for it is gone.
:::

## What it needs

Setting up the app, signing in to each store and when imports run are on the [iPhone app](/Runway/start/ios/#store-imports-amazon-target-costco-carta) page. In short:

- Store imports need an iPhone and a Runway with sign-in turned on. Without an iPhone there is no store import: enter grants by hand ([Equity](/Runway/using/investments/#equity)) and categorize or split a charge yourself ([Transactions](/Runway/using/transactions/)).
- They run only while the app is open in the foreground, because iOS gives apps no dependable background time. Nothing imports by itself while the phone is idle, and nothing imports from a computer.
- When a store has signed you out, the app shows **needs sign-in** for it. Runway sends no notification for that.

When a store's last import was done by the app, Settings says so: **imported … with Runway for iPhone**.

## If Runway is behind a sign-in proxy

The app's imports are calls to `/api/ext/*`, so a proxy in front of Runway (Authelia, Cloudflare Access, …) must let those through to Runway. Runway checks the app's own sign-in (its OAuth access token) on every one of those calls. What it opens is what the app does: bring in orders and Carta grants, which Runway then matches to your card transactions (setting their category and splits) and to your equity; it can't read your finances, settings or bank connections.

## When a store changes its site

The stores' order pages aren't documented, so an import can stop working when a store changes its site. The app only fetches pages; Runway reads them, so the fix is usually a Runway update.

- **Amazon** gives its payments history after the first page as data rather than pages, and the importer asks for it that way. If Amazon answers with a page it already gave, the import stops there, reads that page once, and tries again from the same date next time. A charge Amazon lists under another date a few days later (the day it completed) stays one charge, with the transaction it was matched to. An order whose page can't be read is tried again on the next few imports, then left alone. Runway keeps a short note on the order of why (the app sent no page, the page had no order details or no items, Amazon sent it encrypted, or reading it failed) and of what the page was like, in names and counts only, never the page's text. Settings doesn't show it: it is `read_note` in the order's API reply, which [an assistant](/Runway/using/mcp/) reads with `get_order`.
- **Target** says "too many requests" now and then. The importer waits it out and slows down, and gives up until the next import if it keeps happening. An order whose page can't be read is tried again on the next few imports, then left alone.
- **Bot checks:** a store may ask you to answer a robot check. The import stops for that store and the app shows **needs sign-in**; tap **Sign in** and answer the check in the store's page.
