---
title: Dashboard
description: Net worth, the cash forecast, what's waiting for review, this month's spending, what's coming up, cash flow and your accounts.
sidebar:
  order: 1
---

## Finding your way around

On a computer the sidebar lists **Dashboard**, **Accounts**, **Transactions** (with how many are waiting for review), **Cash Flow**, **Budget**, **Recurring**, **Investments** and **Plan**, then, under **Tools**, **Cards & rewards** and **Settings**; its foot says when Runway last synced ("Synced 9:02 AM", linking to Settings › Connections when a bank needs you). The bar along the top has the page's title, **Search** (it opens the search on Transactions), how many things need you, **Which card?** and **Add** (a transaction by hand). On a tablet the sidebar is a rail of icons, and **Menu** opens it in full.

On a phone the tab bar at the bottom has **Dashboard**, **Accounts**, **Transactions**, **Cash Flow** and **More**. More opens a sheet with **Needs attention** and its count, then Budget, Recurring (with how many items are overdue), Investments, Plan, Cards & rewards and Settings, and the sync line with **Sync now**. The header at the top of each page has its title, the count of what needs attention and the **Which card?** button; on the Dashboard it also says when Runway last synced.

**Needs attention** opens from the count: a sheet from the bottom on a phone, a panel on the right on a computer. Each item links to where it's put right; **✕** puts one away, and what you've put away is listed under **Put away**, with **Bring back**. With nothing to look at the count is grey and the sheet says so.

The old addresses still work and take you to where each page lives now: `#overview` to `#dashboard`, `#networth` to `#accounts` (its Equity tab to `#investments/equity`, Retirement to `#plan`), `#reports/…` to `#cashflow/…`, `#churning/…` to `#cards/…` and `#review` to `#transactions/review`. Until each page is redesigned, Accounts shows the Net worth page, Cash Flow the Reports, Plan Net worth's Retirement and Cards & rewards the Churning page.

The Dashboard is where Runway opens: a card for each thing worth a glance, each linking to the page with the rest. On a phone they're one column, in this order; on a computer they're two, with net worth, spending and cash flow on the left and the forecast, review, coming up and accounts on the right.

![Runway's Dashboard on a computer: net worth with its chart, this month's spending against last month, cash flow, the cash forecast, what's coming up and the accounts by type](../../../../../screenshots/overview-desktop.png)

- **Net worth:** the total, its change over the chosen range ("+$10,001 (10.0%) over 1 year", or "since Mar 3" when the oldest snapshot is later than the range), and the history as a line; point at it (or drag along it on a phone) for a day's figure. **1M**, **3M** and **1Y** pick the range, once there's history that old. **Accounts** opens Accounts.
- **Cash forecast:** the forecast account's balance today and whether it holds up (see [The forecast](#the-forecast)). **Full schedule** opens the Scheduled view on Transactions.
- **Transactions to review:** the first three waiting for review, with their category or **Choose category**, and **Review all N**, which opens Transactions' To review list. With nothing waiting, there is no card.
- **Spending:** what you've spent this month and how that compares with the same day last month, both months as lines added up day by day, and, when any budget is over, one line naming them ("Over budget in Dining out and Shopping"), which opens Budget. **Budget** opens Budget too.
- **Coming up:** the next four items in the forecast on a phone, five on a computer, each with its date, name and amount and, where it applies, "late", "rest", "edited" or "skipped"; the lowest point is marked on the payment that takes the balance there. Tap an amount to change it for that date, with Undo. **Recurring** opens Recurring.
- **Cash flow:** this month's income, spending and the share of income saved so far, over six months of income against spending as pairs of bars. **Cash Flow** opens Cash Flow.
- **Accounts:** a bar of your assets by type, then a row for each type (cash, credit cards, investments, property, loans) with how many it holds and its total, each opening Accounts.

Each card loads on its own. While it loads it holds its place; if it can't, it says so with **Try again**, and never leaves the last figures on screen looking current. Before a bank is connected, the Dashboard is the [setup checklist](#the-setup-checklist).

The header on a phone says when Runway last synced ("Synced 9:02 AM", amber or red with a link when a bank needs you), beside the count of what needs attention. Alerts, **Dismiss** and, on a phone, the setup checklist are in [Needs attention](#needs-attention), not on the Dashboard.

## The forecast

The **Cash forecast** card is your chosen account's balance, day by day, for the next 30 days to 6 months.

- **The account and length:** the account's name (tap it for the forecast settings) and the length (**Next month**, **Next 2 months**, **Next 3 months** or **Next 6 months**) are on one line, then the balance.
- **The status** says it in words: **On track** ("stays above $2,084 for 3 months"), **Tight** ("gets down to $258 on Jan 1") when the lowest point is at or above zero but under your cushion, or **Heads up** with the day it dips below zero. The info button at its end opens **What the forecast counts**: today’s balance, the money coming in, bills and card payments going out, what your budgets take from the account, and the balance that leaves on the last day, with every scheduled item listed and what the forecast leaves out: cards with no statement, and cards with no paying account.
- **The chart** is a step line with a ring on the lowest point and a label for each month. Hover over it (drag sideways on a phone) for a day's balance and what happens that day. From the keyboard, Tab to the chart, then the arrow keys step a day, Home and End go to the first and last day, **L** goes to the lowest day, and Escape puts the readout away.
- **Rows that change the forecast** come under the chart, one for each thing that leaves something out of it (a card with no paying account, say), each opening where it's put right. With none, there is no list.
- **Settings:** the forecast settings choose the forecast account and the default length, and set the **Cushion**, $500 to start: the lowest point must stay at or above it to read **On track**. An account can also be chosen under Settings → Accounts (**Use for the forecast**); it's marked **Forecast** there.
- **Every item:** **Upcoming · projected** at the top of Transactions lists the same items a day at a time under its date, in italics so projected rows aren't mistaken for posted ones.

### What moves the balance

- **The starting point** is the bank's balance plus what's pending, in and out. A line under the balance says so while something is pending ("Balance as of today, including −$375.00 pending") or the balance is out of date. A bank whose balance already has the pending charges taken out isn't charged them twice.
- **Recurring items** on their dates: paychecks, bills and subscriptions from [Recurring](/Runway/using/recurring/). A payment due on a weekend or bank holiday lands on the next business day, a paycheck on the business day before.
- **Credit card payments** come out of the paying account on each card's due date. The statement balance, closing date, due date and minimum come from the issuer through Plaid where the bank shares them; for any other card, enter the latest statement on the card under Settings → Accounts. By default a statement is paid in full; beside the paying account you can choose **Pay: minimum** or **a fixed amount** instead, and whatever's already been paid since the statement closed comes off it.
- **Future statements** are estimated from what you've planned, not from past spending: the charges so far this cycle, then each cycle's budgets paid with the card, the card's recurring items, and any annual fee on a churning card. Under **Upcoming** on Transactions, a projected card payment expands to show the estimate ("Charged so far", the budgets and the recurring charges).
- **Budgets** are spent a little each banking day on their account or card, so a day's balance is after that day's budgeted spending. A note under the chart says how much a month that is, and which budgets are left out (one on an account that isn't in the forecast).
- **Nothing is estimated from past spending** on the account itself: only scheduled items, card payments and budgets move the balance.

### Adjusting it

- Click any upcoming amount to change it for that date only, with Undo. For a repeating item, **From now on** in the same message makes it the item's amount. A recurring item's name opens it on Recurring.
- **Known limitation:** with more than one account in the forecast, a transfer between them counts only as money out unless you add the matching money in on the other account as its own recurring item.

## Needs attention

What needs you is counted in the header (on a computer, the top bar): tap the count for a sheet from the bottom on a phone, a panel on the right on a computer. Each item links to its fix: a card without a statement opens that card's Statement in Settings → Accounts, a card with no paying account opens Settings → Accounts, a recurring payment that didn't show up opens the item on Recurring, where you can link the payment or skip it, and big payments the forecast leaves out (payments over $1,000 in the last 90 days that aren't transfers or recurring items) open Recurring so you can add them.

### The Needs attention page

Needs attention also has a page of its own (`#dashboard/attention`), with how many things are left beside its title and **×** back to the Dashboard. Each row says what it's about over the problem in a few words, and opens where it's put right. The sections, each only when it has something in it:

- **Forecast:** no account to forecast yet, which opens the forecast settings.
- **Connections:** a sync that failed, with what went wrong; bank data more than a day old ("Updated 3 days ago"); and what each bank said on the last sync, the bank's name over its message. Each opens the bank connections in Settings → Accounts.
- **Cards:** the forecast's warnings about cards, the card's name over the problem ("No paying account · choose one", "No statement · enter one").
- **Recurring:** big payments the forecast leaves out, and each recurring item whose payment didn't show up ("5 days late · expected Jun 12", or "2 missed since May 5" for more than one), which opens the item on Recurring. Linking the payment or skipping it is done there.

![The Needs attention page on a phone: a card with no paying account, recurring payments that didn't show up, and the setup row](../../../../../screenshots/flow-attention-phone-list-phone.png)

The first seven rows show, with **Show N more** for the rest. **×** on a row puts it away, with Undo, as it does in the sheet: it stays away while it reads the same, and a recurring item comes back when it misses another payment. **Show N dismissed** lists the rows put away, dimmed, each with **Show again**, and **Hide dismissed** puts them out of sight again. With nothing left, the page says "Nothing needs attention."

While the setup checklist is up, getting started is a row of its own at the end: **Finish setting up** with how many of the four steps are done, or **Setup is done** once they all are. Tapping it opens the checklist on the page, straight to its review when every step is done; **Finish setup** there goes back to the Dashboard, and **×** puts the checklist away as its own **Dismiss** does.

## The setup checklist

A new Runway opens with four steps (on a computer they stay at the top of the Dashboard until you finish or dismiss them): connect a bank, choose your forecast account, add paychecks and bills, set budgets. Each has a line on what it means, and the later steps wait until there's an account. When all four are done the card shrinks to one line; **Review your forecast** on it opens a review of what the forecast uses (the account, the next income, upcoming bills, card payments that need attention, the budgets in the forecast), each with an **Edit** link. **Finish setup** puts the checklist away, with Undo. To see the review again, open the forecast settings from the account name and choose **Review your setup**; on a phone, that opens the [Needs attention page](#the-needs-attention-page), where setup is.
