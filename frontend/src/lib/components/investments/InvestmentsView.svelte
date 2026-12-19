<script lang="ts">
  import { api } from "$lib/api";
  import BarChart from "$lib/components/investments/BarChart.svelte";
  import AccountsCard from "$lib/components/investments/AccountsCard.svelte";
  import AllocationCard from "$lib/components/investments/AllocationCard.svelte";
  import HandTracked from "$lib/components/investments/HandTracked.svelte";
  import HoldingsTable from "$lib/components/investments/HoldingsTable.svelte";
  import LineChart from "$lib/components/investments/LineChart.svelte";
  import LiveDot from "$lib/components/investments/LiveDot.svelte";
  import WorthALook from "$lib/components/investments/WorthALook.svelte";
  import { applyLiveQuotes, livePrices } from "$lib/components/investments/live";
  import { gainCls, pct, signed } from "$lib/components/investments/numbers";
  import { inv } from "$lib/components/investments/state.svelte";
  import type { Investments, LiveQuotes, Quote } from "$lib/components/investments/types";
  import { CARD } from "$lib/components/dashboard/cards";
  import RefreshFailed from "$lib/components/networth/RefreshFailed.svelte";
  import Status from "$lib/components/reports/Status.svelte";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import RangeSelector from "$lib/components/redesign/RangeSelector.svelte";
  import { plaidProblem } from "$lib/components/settings/plaidErrors";
  import type { PlaidStatus } from "$lib/components/settings/types";
  import * as Alert from "$lib/components/ui/alert";
  import { Badge } from "$lib/components/ui/badge";
  import { Button } from "$lib/components/ui/button";
  import * as Card from "$lib/components/ui/card";
  import { fmt, fmt0, fmtDateTime, plural, shortMoney } from "$lib/format";
  import { cn } from "$lib/utils";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { tick } from "svelte";
  import { errMsg } from "$lib/act";

  // The Holdings tab of Investments (#investments): the portfolio's value and how it did over a period, the allocation,
  // the holdings, and what's around them (the accounts, checks worth a look, dividends, accounts you enter by hand).
  // The page's data: a redraw (another period, a saved edit) keeps the old numbers on screen, dimmed, until the new ones
  // come; if it fails they stay, under a "Couldn't refresh" line. The period is only kept once its numbers have come, so
  // the picker (`shownPeriod`, which shows a choice while it loads) goes back if they don't. An answer that comes after a
  // newer request was made is dropped, so a slow 3M can't replace a 1M picked since.
  let status = $state<PlaidStatus | null>(null);
  let d = $state<Investments | null>(null);
  let error = $state<string | null>(null);
  let busy = $state(false);
  let live = $state<LiveQuotes | null>(null);
  let shownPeriod = $state(inv.period);
  let chartMode = $state<"value" | "return">("value");
  // The clock the "holdings are old" warning reads, kept current while the page is open (a tab left open overnight).
  let now = $state(Date.now());
  $effect(() => {
    const tickNow = () => { now = Date.now(); };
    const timer = setInterval(tickNow, 60_000);
    document.addEventListener("visibilitychange", tickNow);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tickNow); };
  });

  let latest = 0;
  async function load(period = inv.period) {
    const mine = ++latest;
    busy = true;
    try {
      // Both at once: the portfolio doesn't depend on the status to be read (it only reads; with no investment
      // accounts it is an empty answer from the database, no outside calls), the status only says whether to show it.
      // So the answer is dropped when there are no accounts, and a failure of it counts only when there are.
      const portfolio = api<Investments>(`/api/investments?period=${period}`);
      portfolio.catch(() => { /* handled below, or not needed when there are no investment accounts */ });
      const s = await api<PlaidStatus>("/api/plaid/status");
      const data = s.inv_accounts ? await portfolio : null;
      if (mine !== latest) return;
      status = s; d = data; error = null; live = null;
      inv.period = period;
    } catch (err) {
      if (mine !== latest) return;
      error = errMsg(err);
    }
    shownPeriod = inv.period;
    busy = false;
  }
  load();

  // Live prices while this page is open: they re-price the holdings and the totals. Leaving the page stops them.
  $effect(() => {
    if (!d) return;
    const data = d, quotes: Record<string, Quote> = {};
    return livePrices((l) => {
      Object.assign(quotes, l.quotes);
      applyLiveQuotes(data, quotes, l.market);
      live = l;
    });
  });

  const perf = $derived(d?.performance ?? {});
  const beat = $derived(perf.benchmark_return != null && perf.return != null ? perf.return - perf.benchmark_return : null);
  // How far ahead of (or behind) the S&P 500 the period is, in percentage points; level when it rounds to nothing.
  const pts = $derived(beat == null ? null : Number((beat * 100).toFixed(2)));
  const vsBench = $derived(pts == null ? null : pts === 0 ? "level with the S&P 500" : `${pts > 0 ? "+" : "−"}${Math.abs(pts).toFixed(2)} pts vs S&P 500`);
  const periodLabel = (p: string) => (p === "MAX" ? "All" : p);
  const PERIODS = ["1M", "3M", "YTD", "1Y", "2Y", "MAX"];
  const accountCount = $derived(d ? d.accounts.filter((a) => !a.hidden).length : 0);
  const change = $derived(perf.gain ?? perf.return ?? 0);
  // A figure and, under it, its note: the label first, as a reader meets them.
  type Stat = { label: string; value: string; cls?: string; sub?: string };
  const stats = $derived.by((): Stat[] => {
    if (!d) return [];
    return [
      { label: "Today", value: d.day_change == null ? "—" : signed(d.day_change), cls: gainCls(d.day_change), sub: d.day_change_pct == null ? undefined : `${pct(d.day_change_pct, 2)} since the last close` },
      { label: "Total gain", value: signed(d.unrealized_gain), cls: gainCls(d.unrealized_gain),
        sub: d.cost_basis && d.unrealized_gain != null ? `${pct(d.unrealized_gain / d.cost_basis)} on ${fmt0(d.cost_basis)} cost basis` : undefined },
      { label: `Return · ${periodLabel(inv.period)}`, value: pct(perf.return), cls: gainCls(perf.return), sub: `S&P 500 ${pct(perf.benchmark_return)}` },
      { label: "Dividends · 12 mo", value: fmt0(d.income.income_12m), sub: `fees ${fmt(d.income.fees_12m)}` },
    ];
  });
  const lastSync = $derived([status?.last_inv_sync, status?.simplefin_last_sync].filter(Boolean).sort().pop());
  const synced = $derived(lastSync ? fmtDateTime(new Date(lastSync)) : "never");
  // Holdings more than two days old are worth a sync: the line says so in the warning color.
  const syncStale = $derived(!lastSync || now - new Date(lastSync).getTime() > 2 * 864e5);
  const liveTime = $derived(live ? new Date(live.as_of).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" }) : "");

  // The charts start where the chosen period does.
  const charts = $derived.by(() => {
    if (!d) return null;
    const h = d.history;
    const s = Math.max(0, h.dates.findIndex((x) => x >= (perf.start || h.dates[0])));
    const sl = <T,>(arr: T[]) => arr.slice(s);
    const t0 = 1 + (h.twr[s] || 0), b0 = h.benchmark[s];
    return {
      dates: sl(h.dates),
      value: sl(h.value), invested: sl(h.invested),
      twr: sl(h.twr).map((r) => (1 + r) / t0 - 1),
      bench: sl(h.benchmark).map((b) => (b == null || b0 == null ? null : (1 + b) / (1 + b0) - 1)),
    };
  });
  const incomeLabels = $derived(d?.income.months.map((m) => {
    const [yy, mm] = m.split("-").map(Number);
    return new Date(yy, mm - 1, 1).toLocaleDateString("en-US", { month: "short" }) + (mm === 1 ? ` ${String(yy).slice(2)}` : "");
  }) ?? []);

  const CHARTS = [["value", "Value"], ["return", "Return vs S&P 500"]] as const;
  const setPeriod = (label: string) => { shownPeriod = label === "All" ? "MAX" : label; void load(shownPeriod); };
  // "2 holdings need a cost basis": sort those to the top and go to them.
  async function showMissing(e: MouseEvent) {
    e.preventDefault();
    inv.sort = { key: "gain", dir: 1 };
    await tick();
    document.getElementById("inv-holdings")?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  const dim = (on: boolean) => cn("transition-opacity", on && "opacity-60");
</script>

{#if error && !status}
  <Status error={new Error(error)} retry={() => load()} what="your investments" />
{:else if !status}
  <div class="h-40 animate-pulse motion-reduce:animate-none rounded-2xl bg-card" role="status"><span class="sr-only">Loading…</span></div>
{:else if !status.inv_accounts || !d}
  <!-- Nothing to show yet: the same card as a page without a bank (NotConnected), for investment accounts -->
  <Card.Root class="mx-auto mt-6 max-w-xl text-center md:mt-10" data-testid="getting-started">
    <Card.Header>
      <img src="/logo.svg" alt="" width="40" height="40" class="mx-auto mb-2" />
      <Card.Title class="text-xl">Connect a brokerage or retirement account</Card.Title>
      <Card.Description>Its holdings, returns and allocation show up here. For one that only sends a balance, you can enter its holdings by hand.</Card.Description>
    </Card.Header>
    <Card.Content class="flex flex-col items-center gap-3">
      <Button href="#accounts/connections">Connect an investment account</Button>
    </Card.Content>
  </Card.Root>
{:else}
  {#if error}<RefreshFailed {error} onretry={() => load(shownPeriod)} />{/if}

  <!-- Only what the investment sync found wrong: a bank connection's error is shown on that connection, in Accounts › Connections. -->
  {#each status.items.filter((i) => i.sides?.investments?.error) as i (i.item_id)}
    {@const problem = plaidProblem(i.sides!.investments!.error!)}
    <Alert.Root variant="destructive" class="mb-3">
      <TriangleAlert />
      <Alert.Description><p>{i.institution_name || "A connection"}: {problem.text}. <a class="font-medium underline underline-offset-4" href="#accounts/connections">{problem.reconnect ? "Reconnect in Connections" : "See Connections"}</a></p></Alert.Description>
    </Alert.Root>
  {/each}

  <div class="flex flex-col gap-3 wide:grid wide:grid-cols-2 wide:items-start" aria-busy={busy}>
    <section class={cn(CARD, "order-1 wide:order-none", dim(busy))} data-testid="headline" aria-busy={busy}>
      <div class="mb-1 flex min-h-8 items-center justify-between gap-2">
        <h2 class="min-w-0 truncate text-[15px] font-semibold text-ink">Investments</h2>
        <span class={cn("inline-flex items-center gap-1.5 text-[13px]", live?.market === "open" ? "text-ink" : !live && syncStale ? "text-warning" : "text-ink-2")} role="status"
          title={!live || live.market === "open" ? "Stock and ETF prices update as they move while the market is open" : undefined} data-testid="holdings-updated">
          {#if !live}Holdings updated {synced}
          {:else if live.market === "open"}<LiveDot /> Live prices
          {:else}Market closed · latest prices as of {liveTime}{/if}
        </span>
      </div>
      <p class="text-[13px] leading-[18px] text-ink-2">Total value · {plural(accountCount, "account")}</p>
      <p class="text-[30px] leading-9 font-semibold tracking-[-0.02em] break-words" data-testid="headline-total"><Amount value={d.total} signed={false} class="[&_[data-cents]]:text-[19px] [&_[data-cents]]:tracking-normal" /></p>
      <p class="mt-0.5 flex flex-wrap gap-x-2 text-[13px] leading-[18px] tabular-nums">
        {#if perf.gain != null || perf.return != null}
          <span class={cn("font-medium", gainCls(change))} data-testid="period-chip">
            {#if change !== 0}<span aria-hidden="true">{change > 0 ? "▲" : "▼"}</span>{/if}
            {#if perf.gain != null}{signed(perf.gain)} {#if perf.return != null}({pct(perf.return)}){/if}{:else}{pct(perf.return)}{/if} <span class="font-normal text-ink-2">{periodLabel(inv.period)}</span>
          </span>
        {/if}
        {#if vsBench}
          <span class={cn(pts ? gainCls(pts) : "text-ink-2")} data-testid="vs-bench-chip">{vsBench}</span>
        {/if}
      </p>

      <div class="mt-3 flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-[15px] font-semibold text-ink">{chartMode === "value" ? "Value" : "Return vs S&P 500"}</h3>
        <!-- Live prices re-price the totals and holdings; the charts are the last sync's until the next one -->
        {#if live}<Badge variant="secondary" class="font-normal text-muted-foreground" title="Live prices update the totals and holdings above; the charts update with the next sync">Charts as of last sync</Badge>{/if}
      </div>
      <RangeSelector class="mt-1 flex-wrap" label="Chart" options={CHARTS.map(([, l]) => l)} value={CHARTS.find(([k]) => k === chartMode)![1]}
        onchange={(l) => (chartMode = CHARTS.find(([, t]) => t === l)![0])} />
      {#if charts}
        <div class="mt-2">
          {#if chartMode === "value"}
            <div data-testid="chart-value">
              <LineChart xs={charts.dates} height={200} fmtY={shortMoney} fmtTip={fmt} estimateUntil={d.history.estimated_before} table="sr" series={[
                { name: "Value", values: charts.value, cls: "s-main", area: true },
                { name: "Net deposits", values: charts.invested, cls: "s-muted", step: true, dashed: true },
              ]} />
            </div>
          {:else}
            <div data-testid="chart-return">
              <LineChart xs={charts.dates} height={200} zero fmtY={(v) => pct(v, 0)} fmtTip={(v) => pct(v, 2)} estimateUntil={d.history.estimated_before} table="sr" series={[
                { name: "Your portfolio", values: charts.twr, cls: "s-main" },
                { name: "S&P 500", values: charts.bench, cls: "s-muted", dashed: true },
              ]} />
            </div>
          {/if}
        </div>
      {/if}
      <p class="mt-1 text-[13px] leading-[18px] text-ink-2 tabular-nums" data-testid="chart-legend-line">You {pct(perf.return)} · S&amp;P 500 {pct(perf.benchmark_return)}</p>
      <RangeSelector class="mt-2.5" label="Period" options={PERIODS.map(periodLabel)} value={periodLabel(shownPeriod)} onchange={setPeriod} />

      <dl class="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-[var(--edge)] pt-3">
        {#each stats as it (it.label)}
          <div class="min-w-0">
            <dt class="text-[13px] leading-[18px] text-ink-2"><span>{it.label}</span></dt>
            <dd class={cn("text-[17px] leading-6 font-medium tabular-nums break-words", it.cls)}>{it.value}</dd>
            {#if it.sub}<dd class="text-[13px] leading-[18px] text-ink-2 tabular-nums">{it.sub}</dd>{/if}
          </div>
        {/each}
      </dl>
      {#if d.cost_missing}
        <p class="mt-3 text-[13px] text-ink-2">
          <a href="#inv-holdings" class="font-medium text-link underline underline-offset-4" onclick={showMissing}>{d.cost_missing} holding{d.cost_missing === 1 ? "" : "s"} ({fmt0(d.cost_missing_value)}) need a cost basis</a>
        </p>
      {/if}
    </section>

    <!-- On a phone these two are part of the page's own column, so the holdings come between them; beside the top card on a computer they are one column. -->
    <div class="contents wide:order-none wide:flex wide:flex-col wide:gap-3">
      <AllocationCard allocation={d.allocation} class={cn("order-2", dim(busy))} />
      <AccountsCard accounts={d.accounts} holdings={d.holdings} class={cn("order-4", dim(busy))} />
    </div>

    <section class={cn(CARD, "order-3 wide:order-none wide:col-span-2", dim(busy))} aria-busy={busy}>
      <CardHeader title="Holdings" />
      <HoldingsTable holdings={d.holdings} onchanged={load} />
    </section>

    <div class="order-5 wide:order-none wide:col-span-2"><WorthALook checks={d.xray} /></div>

    <section class={cn(CARD, "order-6 wide:order-none", dim(busy))} aria-busy={busy}>
      <CardHeader title="Dividends & interest" />
      <p class="mb-2 text-[13px] leading-[18px] text-ink-2">{fmt(d.income.income_12m)} in the last 12 months</p>
      <BarChart labels={incomeLabels} values={d.income.income} fmtTip={fmt} />
    </section>

    <section class={cn(CARD, "hidden order-7 wide:order-none", dim(busy), "md:block")} aria-busy={busy} data-testid="periods">
      <CardHeader title="By period" />
      <div class="overflow-x-auto">
        <table class="w-full text-[13px]">
          <thead><tr class="text-ink-3"><th class="pb-1 text-left font-medium">Period</th>
            {#each Object.keys(d.periods) as p (p)}<th class="pb-1 pl-2 text-right font-medium sm:pl-3">{p}</th>{/each}</tr></thead>
          <tbody class="tabular-nums [&_td]:py-1.5 [&_td:not(:first-child)]:pl-2 sm:[&_td:not(:first-child)]:pl-3 [&_td]:whitespace-nowrap">
            <tr class="border-t border-[var(--edge)]"><td>Return</td>{#each Object.entries(d.periods) as [k, p] (k)}<td class={cn("text-right", gainCls(p.return))}>{pct(p.return)}</td>{/each}</tr>
            <tr class="border-t border-[var(--edge)]"><td>S&amp;P 500</td>{#each Object.entries(d.periods) as [k, p] (k)}<td class="text-right text-ink-2">{pct(p.benchmark_return)}</td>{/each}</tr>
            <tr class="border-t border-[var(--edge)]"><td>Gain</td>{#each Object.entries(d.periods) as [k, p] (k)}<td class={cn("text-right text-ink-2", gainCls(p.gain))}>{signed(p.gain)}</td>{/each}</tr>
          </tbody>
        </table>
      </div>
    </section>

    <div class="order-7 wide:order-none wide:col-span-2"><HandTracked accounts={d.accounts} seen={status.simplefin_seen} onchanged={load} /></div>
  </div>
{/if}
