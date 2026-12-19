<script lang="ts">
  import { ApiError } from "$lib/api";
  import { errMsg } from "$lib/act";
  import { apiCall } from "$lib/contract";
  import LineChart from "$lib/components/investments/LineChart.svelte";
  import LiveDot from "$lib/components/investments/LiveDot.svelte";
  import CostBasisEditor from "$lib/components/investments/CostBasisEditor.svelte";
  import { livePrices, repriceHolding } from "$lib/components/investments/live";
  import { gainCls, pct, qty, signed } from "$lib/components/investments/numbers";
  import type { HoldingPage, Quote } from "$lib/components/investments/types";
  import RefreshFailed from "$lib/components/networth/RefreshFailed.svelte";
  import { Button } from "$lib/components/ui/button";
  import { CARD } from "$lib/components/dashboard/cards";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import RangeSelector from "$lib/components/redesign/RangeSelector.svelte";
  import Status from "$lib/components/reports/Status.svelte";
  import * as Card from "$lib/components/ui/card";
  import { fmt, fmtDate, pct as share } from "$lib/format";
  import { cn } from "$lib/utils";
  import ArrowLeft from "@lucide/svelte/icons/arrow-left";
  import Pencil from "@lucide/svelte/icons/pencil";
  import { onMount } from "svelte";

  // One holding: its price and how the day went, a chart of the price over a period, your position in it and where it is
  // held, from GET /api/investments/holding/<id>. Opened from a row of the Holdings list (#investments/holding/<id>).
  // Live prices re-price the page while it's open, as they do on Investments; the chart is the last sync's.
  let { id }: { id: string } = $props();

  const PERIODS = ["1M", "3M", "YTD", "1Y", "2Y", "All"];
  const periodLabel = (p: string) => (p === "MAX" ? "All" : p);

  let d = $state<HoldingPage | null>(null);
  let missing = $state(false);           // the server doesn't know this id (sold, or the account is gone)
  let error = $state<string | null>(null);
  let busy = $state(false);
  let period = $state("1Y");
  let shownPeriod = $state("1Y");        // the picker, which shows the choice while it loads and goes back if that fails
  let editing = $state(false);
  let live = $state(false);
  // What the server said the holding and the portfolio were worth, to work out the share of the portfolio as the price moves.
  let base = { value: 0, total: 0 };

  let latest = 0;   // the newest request; an older one that finishes after it is dropped, so a slow 3M can't replace a 1M picked since
  async function load(p = period) {
    const mine = ++latest;
    busy = true;
    try {
      const r = await apiCall<"GET /api/investments/holding/{id}">(`/api/investments/holding/${encodeURIComponent(id)}?period=${p}`);
      if (mine !== latest) return;
      d = r; missing = false; error = null; period = p;
      base = { value: r.holding.value, total: r.total };
    } catch (e) {
      if (mine !== latest) return;
      if (e instanceof ApiError && e.status === 404) { d = null; missing = true; error = null; }
      else error = errMsg(e);
    }
    shownPeriod = period;
    busy = false;
  }
  void load();
  onMount(() => window.scrollTo?.(0, 0));   // (the list's place is kept for the way back: HoldingsTable)

  $effect(() => {
    if (!d) return;
    const h = d.holding, quotes: Record<string, Quote> = {};
    return livePrices((l) => {
      Object.assign(quotes, l.quotes);
      const q = h.ticker ? quotes[h.ticker] : undefined;
      repriceHolding(h, q, l.market);
      if (q && h.quantity) {
        const total = base.total - base.value + h.value;
        h.allocation = total > 0 ? h.value / total : 0;
      }
      live = !!h.live;
    });
  });

  const h = $derived(d?.holding ?? null);
  const hist = $derived(d?.history ?? null);
  const symbol = $derived(h?.ticker && !h.ticker.includes(":") ? h.ticker : "");
  // Since the period began: the price now against the close then (the live price once there is one).
  const since = $derived.by(() => {
    if (!h || !hist || hist.start_price == null || h.price == null) return null;
    const change = h.price - hist.start_price;
    return { change, pct: hist.start_price ? change / hist.start_price : null };
  });
  const arrow = (x: number | null | undefined) => (x == null || x === 0 ? "" : x > 0 ? "▲" : "▼");
  const hasCost = $derived(!!h && h.gain != null);
  const editable = $derived(!!h && !(h.is_cash || h.asset_class === "Not reported"));
  const avgCost = $derived(h && hasCost && h.quantity ? h.cost_basis / h.quantity : null);
  /** A lot's gain as a fraction of what it cost, or null without a cost basis. */
  const lotGain = (value: number, cost: number | null) => (cost ? value / cost - 1 : null);
  const lotValue = (quantity: number, fallback: number) => (h?.price != null ? quantity * h.price : fallback);
  const fmtPrice = (v: number) => (v >= 1000 ? fmt(v).replace(/\.00$/, "") : fmt(v));
  const done = (changed: boolean) => { editing = false; if (changed) void load(); };
</script>

<div class="mx-auto flex max-w-2xl flex-col gap-3" data-testid="holding-page">
  <a href="#investments" class="-mb-1 -ml-2 inline-flex min-h-11 w-fit items-center gap-1.5 rounded-lg px-2 text-[13px] font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link">
    <ArrowLeft class="size-4" aria-hidden="true" /> Investments
  </a>

  {#if missing}
    <Card.Root data-testid="holding-missing">
      <Card.Content class="text-center">
        <p class="font-medium">This holding isn't in your portfolio any more</p>
        <Button class="mt-3" variant="outline" href="#investments">Back to Investments</Button>
      </Card.Content>
    </Card.Root>
  {:else if error && !d}
    <Status error={new Error(error)} retry={() => load()} what="this holding" />
  {:else if !d || !h || !hist}
    <div class="space-y-3" aria-busy="true" aria-label="Loading">
      <div class="h-24 animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div>
      <div class="h-64 animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div>
    </div>
  {:else}
    {#if error}<RefreshFailed {error} onretry={() => load(shownPeriod)} class="mb-0" />{/if}
    <section class={cn(CARD, "transition-opacity", busy && "opacity-60")} aria-busy={busy} data-testid="holding-header">
      <h1 class="min-w-0 truncate text-[15px] font-semibold text-ink">{symbol || h.name || "Holding"}</h1>
      {#if symbol && h.name}<p class="text-[13px] leading-[18px] text-ink-2">{h.name}</p>{/if}
      <p class="mt-1 flex items-center gap-2 text-[30px] leading-9 font-semibold tracking-[-0.02em]" data-testid="holding-price">
        {#if h.price == null}—{:else}<Amount value={h.price} signed={false} class="[&_[data-cents]]:text-[19px] [&_[data-cents]]:tracking-normal" />{/if}
        {#if live}<LiveDot class="size-[9px]" label="Live price" />{/if}
      </p>
      {#if h.day_change != null}
        <p class={cn("mt-0.5 text-[13px] leading-[18px] font-medium tabular-nums", gainCls(h.day_change))} data-testid="holding-today">
          {#if h.day_change !== 0}<span aria-hidden="true">{arrow(h.day_change)}</span>{/if}
          {signed(h.day_change)}{#if h.day_change_pct != null}{" "}({pct(h.day_change_pct, 2)}){/if} <span class="font-normal text-ink-2">today</span>
        </p>
      {/if}
      <div class="mt-3">
        {#if hist.dates.length > 1}
          <LineChart xs={hist.dates} height={200} fmtY={fmtPrice} fmtTip={fmt} table="sr"
            series={[{ name: symbol || h.name || "Price", values: hist.prices, cls: "s-main", area: true }]} />
        {:else}
          <p class="py-10 text-center text-[13px] text-ink-2">No price history for this period</p>
        {/if}
        {#if hist.start_price != null && since}
          <p class="mt-1 text-[13px] leading-[18px] text-ink-2 tabular-nums" data-testid="holding-since">
            {fmt(hist.start_price)} on {fmtDate(hist.dates[0], { month: "short", day: "numeric", year: "numeric" })} ·
            <span class={gainCls(since.change)}>{signed(since.change)}{#if since.pct != null}{" "}({pct(since.pct)}){/if}</span> since
          </p>
        {/if}
        <RangeSelector class="mt-2.5" label="Period" options={PERIODS} value={periodLabel(shownPeriod)} onchange={(l) => { shownPeriod = l === "All" ? "MAX" : l; void load(shownPeriod); }} />
      </div>
    </section>

    <section class={cn(CARD, "transition-opacity", busy && "opacity-60")} aria-busy={busy}>
      <CardHeader title="Your position" />
      <dl class="divide-y divide-[var(--edge)] text-[15px] tabular-nums [&>div]:flex [&>div]:min-h-11 [&>div]:items-center [&>div]:justify-between [&>div]:gap-4 [&>div]:py-1.5" data-testid="holding-position">
        <div><dt class="text-ink-2">Market value</dt><dd class="font-medium text-ink">{fmt(h.value)}</dd></div>
        <div><dt class="text-ink-2">Share of portfolio</dt><dd class="text-ink">{share(h.allocation)}</dd></div>
        <div><dt class="text-ink-2">Shares</dt><dd class="text-ink">{qty(h.quantity)}</dd></div>
        <div>
          <dt class="text-ink-2">Average cost</dt>
          <dd>
            {#if editable}
              <button type="button" class="group inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-md border border-dashed border-transparent px-1.5 outline-none hover:border-border focus-visible:border-border focus-visible:ring-2 focus-visible:ring-link"
                aria-expanded={editing} title="Edit cost basis" onclick={() => (editing = !editing)}>
                <span class={cn("underline decoration-dotted decoration-from-font underline-offset-4", !hasCost && "text-link")}>{hasCost && avgCost != null ? fmt(avgCost) : "No cost basis"}</span>
                <Pencil class="size-3 opacity-70" aria-hidden="true" />
              </button>
            {:else}<span class="text-ink-2">{hasCost && avgCost != null ? fmt(avgCost) : "—"}</span>{/if}
          </dd>
        </div>
        <div><dt class="text-ink-2">Today</dt>
          <dd class={gainCls(h.day_change)}>{h.day_change == null ? "—" : signed(h.day_change)}{#if h.day_change_pct != null}{" "}({pct(h.day_change_pct, 2)}){/if}</dd></div>
        <div><dt class="text-ink-2">Total gain</dt>
          <dd class={gainCls(h.gain)}>{h.gain == null ? "—" : signed(h.gain)}{#if h.gain_pct != null}{" "}({pct(h.gain_pct)}){/if}</dd></div>
      </dl>
      {#if editing}
        <div class="mt-2 rounded-lg bg-card-2 p-3" data-editor><CostBasisEditor holding={h} ondone={done} /></div>
      {/if}
    </section>

    <section class={cn(CARD, "transition-opacity", busy && "opacity-60")} aria-busy={busy}>
      <CardHeader title="Held in" />
      <ul data-testid="holding-accounts">
        {#each h.lots as l (l.account_id)}
          {@const value = lotValue(l.quantity, l.value)}
          {@const gain = lotGain(value, l.cost_basis)}
          <li class="flex min-h-12 items-center justify-between gap-3 border-t border-[var(--edge)] py-1.5 first:border-t-0">
            <span class="min-w-0">
              <span class="block truncate text-[15px] leading-5 text-ink">{l.account_name}</span>
              <span class="block text-[13px] leading-[18px] text-ink-2 tabular-nums">{qty(l.quantity)} shares · {l.per_share != null ? `avg ${fmt(l.per_share)}` : "No cost basis"}</span>
            </span>
            <span class="flex shrink-0 flex-col items-end tabular-nums">
              <span class="text-[15px] leading-5 font-medium text-ink">{fmt(value)}</span>
              <span class={cn("text-[13px] leading-[18px]", gain == null ? "text-ink-2" : gainCls(gain))}>{gain == null ? "—" : pct(gain)}</span>
            </span>
          </li>
        {/each}
      </ul>
    </section>

    {#if d.dividends_12m > 0}
      <section class={cn(CARD, "transition-opacity", busy && "opacity-60")}>
        <CardHeader title="Dividends" />
        <p class="text-[13px] leading-[18px] text-ink-2">{fmt(d.dividends_12m)} in the last 12 months</p>
      </section>
    {/if}
  {/if}
</div>
