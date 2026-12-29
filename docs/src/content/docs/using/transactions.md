---
title: Transactions
description: The transaction list, review, categories, rules, splits and receipts.
sidebar:
  order: 2
---

Every transaction from your banks, one quiet list, with a **To review** filter for the ones waiting on a category.

![Runway's Transactions page on a desktop: the filters, a transaction waiting for review, the Posted, Scheduled and All activity tabs and the list](../../../../../screenshots/transactions-top-desktop.png)

## The list

- **All, To review, Uncategorized, Has receipt.** Pills under the search narrow the list one way at a time: **To review** (with how many are waiting) is the review list ([Review](#review) below), **Uncategorized** (with how many have no category) is the category filter's Uncategorized, and **Has receipt** shows only charges matched to a store order or an emailed receipt. Each keeps the search, the account and the dates. The old `#review` address opens To review.
- **Search and filters.** The search matches the merchant, the bank's text, the category, your note, or an amount typed as a number. Beside it are the account, the category and the dates (This month, Last 3 months, This year, All time, or your own range, which can reach ahead of today); under **More**, the kind (money in, out or transfers) and an amount range. On a phone, the account, category, dates and More sit behind one **Filters** button, which shows how many are on. Active filters show as chips you can remove, and **Clear filters** clears them all. The filters are part of the page's address, so a reload, Back or a bookmark keeps them.
- **Posted, Scheduled, All activity.** Three tabs above the list: **Posted** (the transactions, and the first one you see), **Scheduled** (what the forecast expects, in italics) and **All activity** (the scheduled ones above the posted ones). The line under the filters says how many transactions match and what they add up to.
- **One row each, newest first, by day.** Each day ("Today", "Yesterday", "Dec 8", with the year when it isn't this year's) has its own card. A row has a tile with the merchant's logo (or its first letter), the merchant's name in bold, and under it one muted line, "Checking · Household": the account (left out when the list is filtered to one) and the category, **Choose category** in amber when it has none, then a receipt icon when the charge has a receipt. On the right, the amount (spending with a minus; money in green with a plus) and, when it's waiting for review, **Needs review** beneath it. **Pending** comes first in the muted line and dims the amount; a transfer or card payment has a small ⇄ before its category; a split one says "Split · 3 parts". There are no category emoji or bank badges here; emoji stay in the category picker and in Settings.
- **Details:** click a transaction (its name, or anywhere on its row that isn't a button). On a computer they open in a panel beside the list, which stays in view; **Escape** or ✕ closes it and puts you back on the row. On a phone, a tablet or a narrower window they’re a page of their own, and the back arrow, ✕ or Back returns to the list as you left it, with its filters and where you'd scrolled to. The details have an address of their own (`#transactions/<id>`), so a reload keeps them open. Change the name, category, date, amount or note; each saves when you leave the field, with Undo. It also shows the account, the bank's own text, who set the category, and the split, recurring item or receipt. **Exclude from reports and budgets** marks it Ignore; **This is a transfer** gives it the Transfer category. A date or amount you change on a synced transaction stays yours.
- **Merchant names** are tidied from the bank's text: processor prefixes ("SQ *", "TST*"), store numbers and ACH words come off, and big brands get their own name ("AMZN Mktp US*2K3AB1" is Amazon). The bank's text stays under the details, with **Use the bank's name** to put it back, for one transaction or for the brand.
- **Logos** come from Plaid, and with a free Logo.dev key ([`LOGODEV_TOKEN`](/Runway/reference/configuration/#service-keys)) from Logo.dev for the rest. Click a logo to choose another, or none.
- **Add** (the top bar's on a computer, + beside the search on a phone) records a transaction the bank doesn't have, such as cash. It counts in reports and budgets; the account's balance still comes from the bank.
- **Delete** from a transaction's details, or tick several and use **Delete** in the bar above the list (up to 2,000 at once). Deleting asks first and can't be undone; a bank-synced transaction may come back on a later sync. A deleted charge still counts toward its card's next payment in the forecast while the card's balance has it.

## Bulk editing

Tick transactions (Shift-click for a range) to give them a category, rename their merchant or accept their categories together. With every row ticked, **Select all 212** takes in every one the filters match. On a phone, **Select** makes a tap on a row tick it.

## Review

A transaction with no category, or one a rule or the AI wasn't sure of, waits on **To review** (`#transactions/review`). A card at the top of All shows them one at a time ("To review · 1 of 12") with the suggested category, two others from your recent transactions and **Other…** for the full picker; **Accept** saves and moves on, **Skip** comes back to it later. On To review, each row's ✓ accepts it, and **Accept all ≥ 90%** accepts every one Runway is that sure of. On a computer, **j** and **k** move between rows, **Enter** accepts, **c** opens the category, **i** marks Ignore, **t** Transfer and **s** opens the split editor. Changes made one after another share one toast ("3 changed · Undo").

On a phone the review card starts as one line with **Review next**, and when you scroll past it a bar with **Skip** and **Accept** sticks above the tab bar.

![The review bar on a phone, with Skip and Accept above the tab bar](../../../../../screenshots/flow-transactions-review-bar-phone-bar-phone.png)

## Categories

Categories have one level of subcategories, each with an emoji and a colour, under Settings → Categories. Pick a category from the category on a row's muted line (or from the details): type to narrow the list ("gro" for Groceries), arrows move, Enter picks. A subcategory is indented under its parent, and searching writes it as "Snacks & Sweets · Groceries". Hover a category for the whole path.

![The category picker open on a phone](../../../../../screenshots/flow-transactions-category-picker-open-phone.png)

When you pick a category, the toast offers **Always for** the merchant: a rule, with how many other transactions it would change, so nothing writes a rule behind your back. What you've categorized **Ignore** stays off the list unless you choose **Show** on the "N ignored" line.

## Rules

Settings → Rules. A rule has conditions (the merchant contains, is or starts with some text; the amount is in a range; money in or out; a particular account) and actions (set a category, rename the merchant, split by percentages, or send it to Review). When several match, the most specific wins. A preview shows what a rule would match before you save it, and **Apply to past transactions** says how many it would change and asks, with Undo. Built-in rules handle card payments and transfers.

## AI categorization

Optional, on your own [Ollama](https://ollama.com) server, the only AI Runway uses: enter its address under Settings → Services → AI categorization (from Docker, an address the container can reach, such as `http://host.docker.internal:11434`), and the requests go only to that server. For each new merchant the model is sent the payee, the bank's description, one recent amount, the date and the account type, plus your category names and examples of how you've categorized; never account names or numbers.

Earlier versions could also send these requests to an outside AI service. Upgrading deletes its key and model settings, so an instance that used it has AI off until you enter an Ollama address: new merchants wait on To review, as they do with no AI set up.

Suggestions show as High, Medium or Low. Confident ones can be applied during sync; the rest wait on To review, where **Suggest categories** lists the biggest merchants with **Apply all High**, and a merchant you **Skip** isn't asked about again. Every AI call is logged under Settings → Services. Every button that asks the AI has a sparkles icon.

## Splits and receipts

- **Split transactions:** a $100 run to Target can be $60 Groceries and $40 Shopping. The editor shows what's left to assign and splits evenly in one click; Save waits until the parts add up. Budgets, reports and filters count each part on its own, and filtered by a category a split transaction shows just its part ("−$42.44 of $60.88").
- **Receipts:** with [store imports from Runway for iPhone](/Runway/using/store-imports/), a card charge matched to an Amazon, Target or Costco order has a receipt icon after its category (and shows under **Has receipt**). Click it for the order's card charges and its items, one row per category with its total, largest first; open a category to see its items, and press an item to change its category (the AI's, if set up, or one you picked, which sticks for that item in every order). Items with no category are listed first. Under a category filter it shows only that category's items, with **Show all** for the rest. Runway splits the charge by what you bought, tax and shipping shared out. Costco's names in capitals are shown without their stock codes; the full name is the row's tooltip.
- **A receipt in the details:** a transaction's details show its receipt right under the top: **Receipt from Gmail** for an emailed one (or the store's order), the items by category, then the tax and the total. **Split by items** there splits the charge by the receipt's items; the details then show one list headed **Split by receipt items**, where each category's amount is its part of the charge, tax included (an open category shows its **Share of tax**), and the parts always add up to the charge to the cent. If you change the split by hand, it's shown in a section of its own above the items. **Edit split** opens the split editor, and right after splitting, **Undo split** (as well as the message's Undo) puts the transaction back exactly as it was. If splitting fails, the details say why, with a retry, and the transaction stays as it was. **Not this receipt** (or **Not this transaction** for a store order) unpairs it, with an Undo. A transaction with no receipt shows nothing about receipts. While a transaction couldn't be refreshed, it can't be split from here.
- **Emailed receipts:** with a Gmail mailbox connected (Settings → Services → Email receipts), an [Ollama server](#ai-categorization) set up and **Categorize items with AI** on (Settings, store imports), each bank sync looks for the receipt of recent online purchases: money out on a card or checking account, posted in the last 14 days. It skips recurring charges, bills, transfers, income, card payments, store orders' charges, transactions you split or categorized yourself (or a rule did), and anything bought in a shop (the bank says so, or its text has a card reader's mark such as "SQ \*", "POS", "TAP" or a store number). It searches the mailbox once for the amount and the merchant, around the day it posted, and reads at most the three newest emails found, as plain text, on your Ollama server and nowhere else. Runway itself checks the answer: the total must match the charge to the cent and appear in the email, and each item must be named there. A receipt found has its items categorized and splits the charge as a store order does, except that the split's parts get no note naming the items, so nothing from the email shows on the transaction or reaches an assistant connected to Runway; when the AI is unsure of an item, the transaction also waits on To review. The transaction then has a receipt icon too: click it for the receipt, headed by the merchant's name and marked **From your email receipt**, with its items and their categories (changed as a store order's are), and **Open the email** to see it in Gmail. Where the category is said to have been set, it reads **from receipt**. If it isn't that purchase's receipt, **Not this receipt** puts the transaction back as it was and Runway doesn't look for its receipt again. Not finding one is never shown: a purchase is tried at most once a day and three times in all, then left alone. Only the items, the total and the email's id are kept, never the email itself (its subject, sender or text), and Gmail is only ever read.

![A receipt open on a phone, listing the order's items](../../../../../screenshots/flow-transactions-receipt-receipt-phone.png)

![A transaction's details on a phone, split by its receipt's items](../../../../../screenshots/flow-transactions-receipt-split-phone-split-phone.png)
