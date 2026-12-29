---
title: Investments
description: Holdings, performance against the S&P 500, live prices, equity grants and the retirement plan's headline.
sidebar:
  order: 4
---

Investments has three tabs, each with a link of its own: **Holdings** (`#investments`), **Equity** (`#investments/equity`) and **Retirement** (`#investments/retirement`). Holdings shows the performance of your brokerage and retirement accounts, from the positions SimpleFIN or Plaid report; accounts neither can see into, like some 401(k)s, can be tracked by hand.

![Runway's Investments page on a desktop: the total and its chart, the allocation, and the holdings table](../../../../../screenshots/investments-desktop.png)

## Holdings

- **The headline card:** your total value, the gain over the chosen period (dollars and percent) and how far ahead of or behind the S&P 500 you are, the chart and, under it, **Today** (the change since the last close), **Total gain** (against cost basis), **Return** for the period beside the S&P 500's, and **Dividends** over the last 12 months with the fees.
- **The chart** switches between your value with your net deposits and your time-weighted return against the S&P 500. The period selector (1M, 3M, YTD, 1Y, 2Y, All) sets the headline, the figures and the chart together; the benchmark and your deposits are drawn as grey dashed lines. On a computer a **By period** card lists the return, the S&P 500 and the gain for every period.
- **Holdings:** each with Today, Total gain and Value, then shares, price, weight and cost basis on a wide screen. On a phone the holdings are a list, with a **Today / Total / Weight** switch for what each row's pill shows; tap the switch's chosen option again to sort by it.
- **Allocation** by asset class, account, sector or top holdings, **Accounts** with each investment account's value and today's change, and **Worth a look**: the checks that need attention (a single holding or account that's most of the portfolio, uninvested cash, fees paid, an emergency fund of less than three months' spending, holdings without a cost basis), or "All checks look fine".
- **Cost basis** can be edited per share where the institution's figure is wrong or missing: click the figure; leave it empty to go back to the institution's.

## Equity

Stock options (ISO and NSO), RSUs, restricted stock and shares, each with its vesting schedule (cliff, monthly or quarterly), exercise price and exercises. Runway shows what has vested and what's still to vest at each company's latest share price, before tax, and counts the vested part in [net worth](/Runway/using/net-worth/); a price about three months old is flagged. The vesting chart has a line per company. Enter companies and grants by hand (**Add a company**, **Add a grant**; each company's share price saves as you type, and **Count in net worth** is a box), or read them from **Carta** with [Runway for iPhone](/Runway/using/store-imports/) (**Sync from Carta**). The old `#networth/equity` link opens this tab.

Reading through Carta's own API instead (Settings → Services → Store imports, for an app Carta approved whose [`CARTA_CLIENT_ID` and `CARTA_CLIENT_SECRET`](/Runway/reference/configuration/#service-keys) are set) keeps under Carta's limit on how fast it may be read: Runway leaves a quarter of a second between requests and, when Carta asks it to slow down, waits as long as Carta says, up to 30 seconds at a time and a minute in all. When Carta asks for longer than that, the sync stops and says how long to wait before you sync again. Share prices need the `read_portfolio_issuervaluations` scope, which your app must have ticked in Carta's developer portal. A connection made before Runway asked for that scope can't read them: disconnect Carta's API in Settings and connect it again. Until then each company keeps the share price it has. Changing Carta's environment in Settings stops a sync that's running, and nothing from it is saved. A connection to Carta's Playground, its test environment, makes the same reads to try the sign-in, but its sample companies and grants are never saved: the Carta row in Settings says so, and **Sync now** answers "Carta test read: 1 company, 2 grants (not saved)" (with its own counts) instead of "Carta: 1 company, 2 grants".

![Equity on a desktop: vested and still-to-vest figures, the vesting chart and a company with its grant](../../../../../screenshots/flow-investments-equity-equity-desktop.png)

## Retirement

The plan's headline: the chance your money lasts with its word (**Likely**, **Uncertain** or **Unlikely**), what's invested at retirement and what's left at the planning age, or when it runs out, in the dollars (today's or future) you chose in [Plan](/Runway/using/plan/). **Open Plan** opens the planner, where every input is; nothing is edited here. Until you've confirmed a first plan the card asks you to review your assumptions in Plan.

![The Retirement tab with the plan's headline figures](../../../../../screenshots/flow-retirement-review-summary-desktop.png)

## A holding's page

Click a holding's name (tap its row on a phone) for its page: the price, today's change, a price chart over the chosen period, **Your position** (value, share of the portfolio, shares, average cost, today's and total gain), **Held in** for each account holding it, and the dividends it paid over the last 12 months.

![A holding's page, with its price chart and position](../../../../../screenshots/flow-investments-holding-holding-desktop.png)

## Prices

Daily prices come from Yahoo Finance. While the market is open, prices update live; with a free [Finnhub](https://finnhub.io) key ([`FINNHUB_API_KEY`](/Runway/reference/configuration/#service-keys)) they become real-time trades for up to 50 of your stocks and ETFs, with Yahoo for the rest. Live prices re-price the totals and holdings; the charts are the last sync's. "Holdings updated …" turns amber once they're more than two days old.

## How it's worked out

- **History** is rebuilt from activity where Plaid provides it, otherwise from the position snapshots Runway saves on every sync. A change in positions between snapshots counts as money added or withdrawn, not as a gain, and returns are time-weighted.
- **Which accounts count:** every investment account, unless you hide it in Accounts › Connections, which also leaves it out of the retirement plan. An account both SimpleFIN and Plaid send is counted once.
- **Tracked by hand:** an account with a balance but no holdings sits under "Accounts without automatic holdings" at the bottom. Enter its shares and your contribution split, and Runway invests each new deposit accordingly, warning when the funds you entered drift from the synced balance.
- **Logos** come from Logo.dev with [a key](/Runway/reference/configuration/#service-keys): a stock's by its ticker, a fund's by its fund family.
