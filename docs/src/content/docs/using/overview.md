---
title: Overview
description: The cash-flow forecast, what's coming up, and the setup checklist.
sidebar:
  order: 1
---

## Finding your way around

On a computer the sidebar lists **Dashboard**, **Accounts**, **Transactions** (with how many are waiting for review), **Cash Flow**, **Budget**, **Recurring**, **Investments** and **Plan**, then, under **Tools**, **Cards & rewards** and **Settings**; its foot says when Runway last synced ("Synced 9:02 AM", linking to Settings › Connections when a bank needs you). The bar along the top has the page's title, **Search** (it opens the search on Transactions), how many things need you, **Which card?** and **Add** (a transaction by hand). On a tablet the sidebar is a rail of icons, and **Menu** opens it in full.

On a phone the tab bar at the bottom has **Dashboard**, **Accounts**, **Transactions**, **Cash Flow** and **More**. More opens a sheet with **Needs attention** and its count, then Budget, Recurring (with how many items are overdue), Investments, Plan, Cards & rewards and Settings, and the sync line with **Sync now**. The header at the top of each page has its title, the count of what needs attention and the **Which card?** button; on the Dashboard it also says when Runway last synced.

**Needs attention** opens from the count: a sheet from the bottom on a phone, a panel on the right on a computer. Each item links to where it's put right; **✕** puts one away, and what you've put away is listed under **Put away**, with **Bring back**. With nothing to look at the count is grey and the sheet says so.

The old addresses still work and take you to where each page lives now: `#overview` to `#dashboard`, `#networth` to `#accounts` (its Equity tab to `#investments/equity`, Retirement to `#plan`), `#reports/…` to `#cashflow/…`, `#churning/…` to `#cards/…` and `#review` to `#transactions/review`. Until each page is redesigned, Dashboard shows the Overview below, Accounts the Net worth page, Cash Flow the Reports, Plan Net worth's Retirement and Cards & rewards the Churning page.

Overview is the forecast: your chosen account's balance, day by day, for the next 30 days to 6 months.

![Runway's Overview page on a desktop: the checking balance, the 90-day forecast chart, what's coming up, tiles for this month's spending, net worth and investments, budgets and credit cards](../../../../../screenshots/overview-desktop.png)

## On a phone

On a phone the Overview is laid out for a small screen; the desktop and the tablet's rail are unchanged for now.

- **The header** is the app's own (above): the page's name, the sync text ("Synced 9:02 AM", amber or red with a link when a bank needs you), the count of what needs attention and **Which card?**. The alerts themselves, **Dismiss** and the setup checklist are in Needs attention, not here.
- **The hero** has the forecast account's name (tap it for the forecast settings) and a **Forecast range** picker (1, 2, 3 or 6 months) on one line, then the balance and a status in words: **On track** (stays above an amount for the range), **Tight** (gets down to an amount under your cushion, $500 unless you change it in the forecast settings, today, tomorrow or on a day) or **Heads up** (dips below zero). The info button at its end opens **What the forecast counts**. The chart under it is a step line with a ring on the lowest point, at most two gridlines and a label for each month; drag across it (or use the arrow keys, Home, End and **L**) for a day's readout.
- **Rows that change the forecast** come next, one for each thing that leaves something out of it (a card with no paying account, say), each opening where it's put right. With none, there is no list.
- **Coming up** lists the next six items, each with its date, name, amount and, where it applies, "late", "rest", "edited" or "skipped"; the lowest point is marked on the payment that takes the balance there. Tap an amount to change it for that date, with Undo. **Full schedule** opens the Scheduled view on Transactions.
- **Credit cards** lists each card with when its statement is due, what the forecast pays, its minimum and its balance, and the amount due, which you can tap to correct.
- **The closing list** is three rows: what you've spent this month (Budget), investments with today's change, if you have an investment account, and net worth.

## The forecast

- **The chart** draws the forecast account's projected balance, with the end balance written out. Hover over it (drag sideways on a phone) for a day's balance and what happens that day. From the keyboard, Tab to the chart, then the arrow keys step a day, Home and End go to the first and last day, **L** goes to the lowest day, and Escape puts the readout away. **Lowest point** beside the headline names that day.
- **The headline** says it in words beside the balance: "On track · stays above $2,084 for 120 days", "Tight · gets down to $300 on Oct 14" when the lowest point is at or above zero but under your cushion, or "Heads up" with the day it dips below zero. **Next money in** and **Lowest point** are on a line under the chart. **What the forecast counts** at its end opens the sum behind the forecast: today’s balance, the money coming in, bills and card payments going out, what your budgets take from the account, and the balance that leaves on the last day, with every scheduled item listed and what the forecast leaves out: cards with no statement, and cards with no paying account.
- **Length:** 1M, 2M, 3M or 6M at the top of the card. Click the account name above the balance to choose the forecast account and the default length. The same settings set the **Cushion**, $500 to start: the lowest point must stay at or above it to read **On track**. An account can also be chosen under Settings → Accounts (**Use for the forecast**); it's marked **Forecast** there.
- **Coming up** is a row an item: its date on a tile, its name, and its category and account under the name. Hover an amount for the balance after it, and **Full schedule** lists every item. The same list, a day at a time under its date, is **Upcoming · projected** at the top of Transactions, in italics so projected rows aren't mistaken for posted ones.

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

The first alert shows as a banner, with **+N more** for the rest. Each links to its fix: a card without a statement opens that card's Statement in Settings → Accounts, a card with no paying account opens Settings → Accounts, a recurring payment that didn't show up offers **Link a transaction** and **Skip this one**, and big payments the forecast leaves out (payments over $1,000 in the last 90 days that aren't transfers or recurring items) open Recurring so you can add them.

**Dismiss** puts an alert away, with Undo; it stays away while its message reads the same and comes back when the problem changes. **Show dismissed** brings one back.

### The Needs attention page

Needs attention also has a page of its own (`#dashboard/attention`), with how many things are left beside its title and **×** back to the Dashboard. Each row says what it's about over the problem in a few words, and opens where it's put right. The sections, each only when it has something in it:

- **Forecast:** no account to forecast yet, which opens the forecast settings.
- **Connections:** a sync that failed, with what went wrong; bank data more than a day old ("Updated 3 days ago"); and what each bank said on the last sync, the bank's name over its message. Each opens the bank connections in Settings → Accounts.
- **Cards:** the forecast's warnings about cards, the card's name over the problem ("No paying account · choose one", "No statement · enter one").
- **Recurring:** big payments the forecast leaves out, and each recurring item whose payment didn't show up ("5 days late · expected Jun 12", or "2 missed since May 5" for more than one), which opens the item on Recurring. Linking the payment or skipping it is done there.

![The Needs attention page on a phone: a card with no paying account, recurring payments that didn't show up, and the setup row](../../../../../screenshots/flow-attention-phone-list-phone.png)

The first seven rows show, with **Show N more** for the rest. **×** on a row puts it away, with Undo, as Dismiss does on the Overview: it stays away while it reads the same, and a recurring item comes back when it misses another payment. **Show N dismissed** lists the rows put away, dimmed, each with **Show again**, and **Hide dismissed** puts them out of sight again. With nothing left, the page says "Nothing needs attention."

While the setup checklist is up, getting started is a row of its own at the end: **Finish setting up** with how many of the four steps are done, or **Setup is done** once they all are. Tapping it opens the checklist on the page, straight to its review when every step is done; **Finish setup** there goes back to the Overview, and **×** puts the checklist away as its own **Dismiss** does.

## The rest of the page

- **Spent this month:** a tile that opens Budget. A bar shows what your budgeted categories have spent against what they're budgeted, with a marker for how far through the month it is and a line saying how far over or under pace you are; with no budgets, the line compares with the same point last month.
- **Net worth:** a tile with the total and its change this month, linking to Net worth.
- **Investments:** with an investment account, a tile shows the portfolio's value, today's change, the last month as a small line and the three holdings that moved most today, with live prices while the market is open. It opens Investments.
- **Budgets:** the four closest to their limit, with what's left or how far over. A row opens that category's transactions this month.
- **Credit cards:** what each card still has due on its latest statement and when, with its balance when that differs. Click an amount due to correct it.

## The setup checklist

A new Runway opens with four steps: connect a bank, choose your forecast account, add paychecks and bills, set budgets. Each has a line on what it means, and the later steps wait until there's an account. When all four are done the card shrinks to one line; **Review your forecast** on it opens a review of what the forecast uses (the account, the next income, upcoming bills, card payments that need attention, the budgets in the forecast), each with an **Edit** link. **Finish setup** puts the checklist away, with Undo. To see the review again, open the forecast settings from the account name and choose **Review your setup**; on a phone, that opens the [Needs attention page](#the-needs-attention-page), where setup is.
