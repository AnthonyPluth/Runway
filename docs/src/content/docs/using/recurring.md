---
title: Recurring
description: Paychecks, bills and subscriptions, matched to transactions and flagged when they don't show up.
sidebar:
  order: 5
---

The items the forecast expects: paychecks and other money in, bills and subscriptions out, on any schedule. It works without a bank too, for items you add by hand.

![Runway's Recurring page on a phone: what's overdue, the next 30 days, this month's calendar and every recurring item](../../../../../screenshots/recurring-phone.png)

The page starts with what's coming: **Overdue** (missed payments, below), **Next 30 days**, this month's **calendar**, and what **Looks recurring** in your history. Every item is under **All recurring**, further down.

## Next 30 days and the calendar

**Next 30 days** is the Dashboard's **Coming up**, from the same forecast, for 30 days from today: each paycheck, bill and card statement payment the forecast expects, with "late", "edited", "skipped", "rest" and "Lowest point" as Coming up says them. A card's annual fee shows on its day, with the statement payment it's paid with. Recurring charges on a card aren't listed on their own: they're in that card's statement payment. A paused item isn't in the forecast, so it isn't listed; it's under All recurring.

The **calendar** shows this month with a dot on each day the forecast has something (a hollow amber ring when something that day is late). Its header says what those days take out of cash from today to the month's end ("June · $842 out"); money in, skipped dates and annual fees (already in their card's statement payment) aren't counted. Choose a day, or move between days with the arrow keys, to list what's on it. Both are read-only: click an item's name to open it and change it, or change an amount for one date on the Dashboard.

## The list

Under **All recurring**, items are grouped into **Money in** and **Money out**, late ones first and then by when each is next due ("in 9 days", "tomorrow", "3 days late"), with what each group comes to a month ("≈ $2,400 a month out"). Click a row to open its fields in a panel (a sheet on a phone), each saved as you change it, with **Pause**, **Skip the next one** and **Remove**.

- **Schedules:** weekly, every two weeks, twice a month, monthly, quarterly, twice a year, yearly, specific dates (property tax on April 15 and October 15), or **Once** for money you expect on one date only.
- **Amount:** a fixed amount, the last payment, or the average of the last three. When a fixed amount's recent payments all came to something else, the row says "Usually $87.40" and offers it.
- **Pause** takes an item out of the forecast until you **Resume** it; **Ends on** is the last day it can come; **Skip the next one** leaves out just its next date, with Undo.
- **Category:** an item can have a category, which a transaction matched to it takes when it has none of its own.
- **Logos:** each item shows its merchant's logo from its last matched transaction; click it to choose another.

## Adding an item

**Add** asks for a name, money in or out, the amount, the account, how often and a scheduled date (any date the payment falls on). **Next dates** previews the next three times it would come, moved off weekends and bank holidays by the same schedule the forecast uses. Merchant texts, the end date and an amount range are under **More options**.

![Adding a recurring item, with the preview of its next dates](../../../../../screenshots/flow-recurring-add-preview-desktop.png)

**Looks recurring** suggests items from repeating transactions on your accounts and cards, with the range when the amounts vary: **Add** takes one as it is, **Edit first** fills the form, **Not recurring** hides it. The ones you've hidden are listed under it, with **Restore**.

## Matching

Transactions are matched to their item automatically by merchant text, on the item's account and the same way the money moves, whatever the amount. An item can have several texts, one per line, and an amount range ("Only amounts between $1,500 and $7,000") to leave out other payments with the same text. When several items' texts fit one transaction, the item with the longest text takes it, and of items with texts as long, the one made first. To link one by hand, use the repeat icon on a transaction (on a phone, **Link to a recurring item** in its details); Runway offers to match its text from now on.

Payments for one date are added up, so a paycheck in two deposits is one payment. When a fixed amount comes in short by more than 10%, the rest is still expected until the payment's window closes.

## Missed payments

A payment that didn't come is listed under **Overdue** at the top of Recurring, and under Needs attention, with how late it is. **Link a transaction** lists the unlinked payments on its account around that date; **Skip this one** says it isn't coming, with Undo. An item that missed several is one row ("4 missed since …") with **Skip all** and **Show each**, and once it has missed three or more in a row, **Mark as ended** gives it an end date so the forecast stops expecting it.
