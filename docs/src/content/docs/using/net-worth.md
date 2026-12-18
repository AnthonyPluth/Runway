---
title: Accounts
description: Your net worth, every account and asset by type, your bank connections, equity grants, and the retirement planner.
sidebar:
  order: 7
---

**Accounts** (a tab on a phone, in the sidebar on a computer; the old `#networth` link opens it) shows your net worth and everything that makes it up. Net worth's **Equity** and **Retirement** views are still reached from Investments and Plan.

![Runway's Accounts page on a desktop: net worth with its chart, assets against liabilities, and a card for each type of account](../../../../../screenshots/networth-desktop.png)

## Net worth and your accounts

- **Accounts** and **Connections** tabs are at the top, then **Sync now**, **Add an asset** and **Connections** (which opens the [Connections](#connections) tab).
- **Net worth** is every account plus homes, vehicles and anything else you own, minus cards and loans, recorded each day you open Runway. The change over 1M, 3M or 1Y ("+$4,210 (2.9%) over 1 year") is measured from the latest snapshot at least that old. A range shows up once there is a snapshot that old, and the choice appears only when there are two or more to pick from. Until there are two days of history, it says the history builds up each day you open Runway. Pointing at the chart shows that day's total. Under it, **Assets** and **Liabilities**, with a bar of one against the other.
- **A card for each type** (Cash, Investments, Equity (vested), Real estate, Vehicles, Other assets, Credit cards, Loans) with its total and its accounts and assets, the largest first. A type with nothing in it, and debts that are all $0, have no card. An account whose bank login needs you to sign in again says **Needs reconnecting**, with **Reconnect**, which opens that bank's row under [Connections](#connections).
- **Open a row** to see an account's balance and whether it counts in net worth (turn it off to leave it out; it's listed under **Not counted**, with **Count it again**), or an asset's value and its actions. **+ Add** on Real estate, Vehicles and Other assets adds one of that kind.
- **Homes** can be valued automatically through [Realie](https://www.realie.ai) (a key under Settings → Services, each home looked up at most weekly) or by hand; vehicles and other assets by hand, with a yearly change if you like.
- **Loans go down between updates:** a loan with an interest rate and monthly payment (the lender's through Plaid, or what you enter under [Connections](#your-accounts)) is paid down month by month from its last balance, so a home's equity grows even when the bank doesn't send a new balance.
- If the page can't load the numbers again after a change, it keeps the earlier ones under **Couldn’t refresh**, with **Retry**.

## Connections

**Connections** (`#accounts/connections`, the second tab at the top of Accounts; it was Settings → Accounts, and the old `#setup/connections` and `#setup/accounts` links open it) holds your bank connections and their accounts. The optional services (AI, email receipts, home values, prices, logos, store imports) stay in [Settings → Services](/Runway/using/settings/#services).

### Bank connections

The **Bank connections** card has a row per connection: the bank's logo, its name, the accounts it brings in (with their last digits when the bank gives them) and a pill saying where it stands: **Synced**, or what needs you in the warning colour (**Reconnect**, **Sync failed**, **Needs attention**, **Counted twice**, **Needs a decision**). Two logins at the same bank (two people's, say) are two rows, told apart by their accounts, or by when each was connected when a login has none of its own to name. Each Plaid connection is a row of its own; SimpleFIN brings in every bank you added at SimpleFIN Bridge with one setup token, and each of those banks is a row.

A row opens to the connection itself, then its accounts, each with everything below under [Your accounts](#your-accounts):

- A Plaid connection says when it was connected and last synced, or what's wrong in a sentence, with **Sync** (or **Reconnect** when the bank wants you to sign in again) and **Remove**. A card it only brings statements for (its transactions come through SimpleFIN) is named on its SimpleFIN row, with a note that its statements come from Plaid (holdings, for an investment account); the Plaid row only counts it. A login that names none of its own accounts shows "connected" and the date. Accounts you've hidden are named only under "hidden accounts" (a count on a row that has nothing else).
- A SimpleFIN bank says when SimpleFIN last synced and what SimpleFIN said about that bank, with a link to SimpleFIN Bridge (where banks are added and removed) and **Replace the setup token**.

An error shows only on the connection it belongs to: a Plaid connection's problem is on its row, never under SimpleFIN. What SimpleFIN says that names no bank is shown under the rows.

**Connect a bank**, at the foot of the card, opens the two ways to connect one (open to start with until a bank is connected), one open at a time:

- **SimpleFIN** (recommended, about $15 a year): create a setup token in [SimpleFIN Bridge](https://beta-bridge.simplefin.org) and paste it in. The first sync pulls about six months of history, with balances, transactions and investment positions.
- **Plaid**, with your own developer keys: up to two years of history, and card statements, due dates and loan terms (Plaid Liabilities) where the bank shares them. Banks that sign you in on their own site send you back to `<RUNWAY_PUBLIC_URL>/plaid/oauth`: add that address under Allowed redirect URIs in the Plaid Dashboard.

You can mix the two account by account. Switching an account's source keeps its history; transactions both providers have are matched up so nothing is counted twice.

**Sync** runs once a day at 7 AM in Runway's time zone (`TZ`), late enough for overnight ACH, and whenever you press **Sync now** in the sidebar.

A Plaid connection's sync brings in what Plaid has fetched from the bank by then: Runway doesn't use Plaid's paid Transactions Refresh to have it fetch early.

### Your accounts

Every account from your banks, under the connection that brings it in, with its source, balance and last sync. Accounts no connection brings in any more (a removed Plaid connection's, say) are under **Other accounts**, with the hidden and deleted ones. A link to an account (an alert in Needs attention, say) opens its connection and the account.

- **Rename or hide** an account from its row. A hidden account is left out of lists, totals, the forecast and the investment pages; its transactions are kept.
- **Use for the forecast** marks the account Overview forecasts.
- **Credit cards:** the card's **Statement** (the issuer's through Plaid, or the one you enter: closing date, balance, due date and minimum), the account that pays it and how (**Pay:** in full, the minimum or a fixed amount).
- **Loans:** the interest rate and monthly payment, from the lender through Plaid or entered by you, for the loan's paydown on Accounts and in the retirement plan.
- **Owner:** whose account it is, a label for Churning and the retirement plan.
- **Delete** an account, its transactions, statements and the rules that only apply to it. It stays deleted through syncs; **Restore** under the list brings it back with the next sync.
  - When something depends on the account (its recurring items, the rules that only apply to it, budgets paid with it, cards paid from it, the home or car it's the loan for, the churning card it is, or the forecast's account), the confirmation lists it with counts and **Delete** waits for you to say where it goes: pick an account in **Move these to…** (another card for a card, typically the one that replaces a reissued card; a checking or savings account for either; another loan for a loan), or tick **Delete them with the account instead**. Moved recurring items keep their edits, skips and the payments linked to them on other accounts; their payments now match on the new account. A bank bonus linked to the account, the account's own payment settings and the amounts you changed on its forecast don't move: they're listed with their counts too, and the bonus stays without an account. The move and the delete happen together, or not at all, and restoring the account later doesn't take back what moved.

## Equity

Stock options (ISO and NSO), RSUs, restricted stock and shares, each with its vesting schedule (cliff, monthly or quarterly), exercise price and exercises. Runway shows what has vested and what's to come at each company's latest share price, before tax, and counts the vested part in net worth; a price about three months old is flagged. The vesting chart has a line per company. Enter grants by hand, or read them from **Carta** with [Runway for iPhone](/Runway/using/store-imports/).

## Retirement

A planner that projects your investments year by year to the age you plan for, across 1,000 simulated market paths, with the chance your money lasts and a word for it (**Likely** at 85% or more, **Uncertain** from 70%, **Unlikely** below).

![The retirement projection, with the chance the money lasts and the chart by age](../../../../../screenshots/flow-retirement-review-projection-desktop.png)

- **It starts from your numbers.** The first visit opens on **Review your assumptions**: each person's birth year and retirement age, saving, spending in retirement, the planning age, returns and inflation, with where each of Runway's figures comes from. Spending is your average over the last six full months as Reports counts it; saving is what went into your investments in the last 12 months. Change anything, then **Show my projection** saves the plan. **Start over** goes back to Runway's figures.
- **Two people:** each person's saving stops at their own retirement, and spending comes from the investments once both have retired.
- **Homes, other assets and equity** stack on top of the investments until the year you choose to sell each into the plan; from then its proceeds (before selling costs and tax) are in the investments. A home's loan is paid down to what will still be owed that year. Vehicles are left out.
- **Loans:** a student or personal loan is listed with what's owed and paid down on its terms, and once it's paid off its payment comes off your spending in the projection. The page says, for each loan, whether its payment is in your spending and when it ends.
- **Income in retirement** (Social Security, pensions) and one-off events go under **Assumptions**.
- Figures are in today's dollars; a switch shows them in future dollars instead. The plan itself doesn't change.
