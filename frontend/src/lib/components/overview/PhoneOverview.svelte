<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmt0Down, nb, relDay } from "$lib/format";
  import { balanceAsOf, syncStatus } from "$lib/nav.svelte";
  import type { Overview } from "$lib/types";
  import { cn } from "$lib/utils";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { attentionCount, attentionRows, countLabel } from "./attention";
  import { balanceNote } from "./balanceNote";
  import { budgetSkipped } from "./budgetSkipped";
  import CardsTable from "./CardsTable.svelte";
  import { comingUp } from "./comingUp";
  import EventsList from "./EventsList.svelte";
  import ForecastBreakdown from "./ForecastBreakdown.svelte";
  import ForecastChart from "./ForecastChart.svelte";
  import ForecastSettings from "./ForecastSettings.svelte";
  import { setupReview } from "./forecastSheet.svelte";
  import type { MonthSpend } from "./monthSpend.svelte";
  import { DEFAULT_CUSHION, forecastStatus, STATUS_WORDS } from "./status";
  import SummaryTiles from "./SummaryTiles.svelte";

  // The Overview at phone width (Overview.svelte draws it in place of the desktop markup, and keeps loading, the forecast's
  // length, retries and the Needs attention route): a one-line header with the sync text and the count of what needs
  // attention, the hero (account and range pickers, the balance, whether the forecast holds up, the chart), the rows that
  // change the forecast, Coming up, Credit cards and a closing list of three rows. Every figure is the forecast's own.
  // Lists sit 8px from the screen's edges and text 20px from them, inside <main>'s own 16px padding.
  let { fc, days, shownDays, requested, failed, spend, dismissed, setDays, retry, onchange }: {
    fc: Overview; days: number; shownDays: number;
    /** A different length is on its way. */
    requested: number | null;
    /** The last request that failed while a forecast is on screen. */
    failed: { days: number } | null;
    spend: MonthSpend;
    /** The messages put away on Needs attention. */
    dismissed: string[];
    setDays: (v: string) => void; retry: () => void; onchange: () => void;
  } = $props();

  const RANGES: Record<number, string> = { 30: "1 month", 60: "2 months", 90: "3 months", 180: "6 months" };
  const rangeLabel = (d: number) => RANGES[d] ?? `${d} days`;
  const span = (d: number) => (d === 180 ? "6 months" : `${d} days`);
  // The range picker shows the length asked for until it arrives (or fails, which puts it back).
  const selected = $derived(requested ?? days);
  const rangeOptions = $derived([...new Set([30, 60, 90, 180, selected])].sort((a, b) => a - b));

  const sync = $derived(syncStatus(app.state));
  const rows = $derived(attentionRows(fc, app.state, dismissed, new Date(), setupReview.open));
  const count = $derived(attentionCount(rows));
  // Only what changes the forecast has a row here; everything else is on Needs attention.
  const forecastRows = $derived(rows.filter((r) => r.forecast && !r.held));

  const low = $derived(fc.low);
  const status = $derived(forecastStatus(low, app.state?.forecast_cushion ?? DEFAULT_CUSHION));
  const dot = $derived(status === "heads-up" ? "bg-destructive" : status === "tight" ? "bg-warning" : "bg-good");
  const when = (d: string) => { const r = relDay(d, fc.today); return r === "today" || r === "tomorrow" ? r : `on ${r}`; };
  const cashNow = $derived(fc.accounts.reduce((s, a) => s + a.balance, 0));
  const money = $derived.by(() => { const s = fmt(cashNow), i = s.lastIndexOf("."); return i < 0 ? [s, ""] : [s.slice(0, i), s.slice(i)]; });
  const asOf = $derived(balanceAsOf(fc.accounts.map((a) => a.balance_date), fc.today, app.state?.last_sync_ok));
  const pending = $derived(fc.accounts.reduce((s, a) => s + (a.pending ?? 0), 0));
  const note = $derived(balanceNote(asOf?.text, pending));

  const coming = $derived(comingUp(fc));
  // The biggest payment on the lowest day: the one that takes the balance there.
  const lowEvent = $derived(low ? fc.events.filter((e) => e.date === low.date && e.amount < 0).sort((a, b) => a.amount - b.amount)[0] ?? null : null);

  const ring = "focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";
  const surface = "-mx-2 overflow-hidden rounded-2xl bg-card";
  const heading = "mt-5 -mb-0 flex min-h-11 items-center justify-between px-1";
</script>

<div class="mx-auto max-w-2xl" data-testid="phone-overview">
  <header class="-mr-0.5 box-border flex h-[52px] items-center gap-1 pt-2 pl-1">
    <h1 class="min-w-0 flex-1 text-[20px] leading-7 font-semibold tracking-[-0.01em]">Overview</h1>
    {#if sync.text}
      {#if sync.href && (sync.tone === "warn" || sync.tone === "bad")}
        <a href={sync.href} title={sync.title || undefined}
          class={cn("flex h-11 min-w-11 items-center px-1.5 text-[13px]", sync.tone === "bad" ? "text-destructive" : "text-warning", ring)}>{sync.text}</a>
      {:else}
        <span title={sync.title || undefined}
          class={cn("flex h-11 items-center px-1.5 text-[13px]", sync.tone === "bad" ? "text-destructive" : sync.tone === "warn" ? "text-warning" : "text-muted-foreground")}>{sync.text}</span>
      {/if}
    {/if}
    {#if count}
      <a href="#overview/attention" aria-label={countLabel(count)} class={cn("flex h-11 min-w-11 items-center justify-center rounded-full px-1.5", ring)}>
        <span class="inline-flex h-7 items-center gap-1.5 rounded-full bg-secondary px-2.5 text-[13px] font-medium tabular-nums" aria-hidden="true">
          <span class="size-1.5 rounded-full bg-warning"></span>{count}
        </span>
      </a>
    {/if}
  </header>

  <section class="mt-1 px-1" data-testid="balance-card" id="forecast">
    <div class="flex items-center justify-between gap-3">
      <div class="flex min-w-0 flex-1">
        <ForecastSettings phone label={fc.accounts.map((a) => a.name).join(" + ") || (fc.accounts.length > 0 && fc.accounts.every((a) => a.kind === "checking") ? "Checking" : "Cash")}
          onhorizon={(d) => setDays(String(d))} {onchange} />
      </div>
      <div class="relative shrink-0">
        <select aria-label="Forecast range" onchange={(e) => setDays(e.currentTarget.value)}
          class={cn("h-11 cursor-pointer appearance-none rounded-md bg-transparent pr-5 pl-2 text-right text-[13px] font-medium text-muted-foreground [&>option]:bg-popover [&>option]:text-popover-foreground", ring)}>
          {#each rangeOptions as d (d)}<option value={String(d)} selected={d === selected}>{rangeLabel(d)}</option>{/each}
        </select>
        <ChevronDown class="pointer-events-none absolute top-1/2 right-0 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
      </div>
    </div>

    <p class="text-[32px] leading-[1.15] font-semibold tracking-[-0.02em] tabular-nums">
      <span class="sr-only">{fmt(cashNow)}</span>
      <span aria-hidden="true">{money[0]}<span class="text-[20px] font-semibold tracking-normal text-muted-foreground">{money[1]}</span></span>
    </p>

    {#if low && status && fc.accounts.length}
      <div class="mt-1 flex items-center gap-2 text-[15px] leading-snug">
        <span class={cn("size-2 shrink-0 rounded-full", dot)} aria-hidden="true"></span>
        <p class="min-w-0">
          <span class="font-semibold">{STATUS_WORDS[status]}</span><span class="text-muted-foreground">{" · "}
          {#if status === "heads-up"}dips to {fmt0Down(low.balance)} {nb(when(low.date))}
          {:else if status === "tight"}gets down to {fmt0Down(low.balance)} {nb(when(low.date))}
          {:else}stays above {fmt0Down(low.balance)} for {nb(rangeLabel(shownDays))}{/if}</span>
        </p>
        <ForecastBreakdown {fc} trigger="icon" skipped={fc.budget ? budgetSkipped(fc.budget.skipped).trim() : ""} />
      </div>
    {/if}

    {#if note && (asOf?.stale || Math.abs(pending) >= 0.005)}
      <p class={cn("text-[13px]", asOf?.stale ? "text-warning" : "text-muted-foreground")}>{note}</p>
    {/if}
    {#if requested !== null}
      <p class="text-[13px] text-muted-foreground" role="status">Updating to {span(requested)}… Showing the {span(shownDays)} forecast until it arrives.</p>
    {/if}
    {#if failed}
      <div class="flex items-center justify-between gap-3 text-[13px] text-destructive" role="alert">
        <span class="min-w-0">{failed.days === shownDays ? `Couldn’t refresh the ${span(failed.days)} forecast. Showing the previous data.` : `Couldn’t load ${span(failed.days)}. Showing the previous ${span(shownDays)} forecast.`}</span>
        <Button variant="ghost" class="h-11 min-w-11 shrink-0 px-2 text-[13px]" onclick={retry}>Retry</Button>
      </div>
    {/if}

    <div class="mt-5"><ForecastChart {fc} variant="phone" /></div>
  </section>

  {#if forecastRows.length}
    <ul class={cn(surface, "mt-4 [&>li+li]:border-t [&>li+li]:border-border")} aria-label="Changes the forecast">
      {#each forecastRows as r (r.key)}
        <li>
          <a href={`/${r.href}`} class={cn("flex h-[58px] items-center gap-3 px-3 hover:bg-white/4 focus-visible:ring-inset", ring)}>
            <TriangleAlert class="size-[18px] shrink-0 text-warning" aria-hidden="true" />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[15px] leading-[18px] font-medium">{r.headline ?? r.title}</span>
              <span class="block truncate text-[13px] leading-[18px] text-muted-foreground">{r.why ?? r.sub}</span>
            </span>
            <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          </a>
        </li>
      {/each}
    </ul>
  {/if}

  <section>
    <div class={heading}>
      <h2 class="text-[15px] font-semibold">Coming up</h2>
      {#if coming.length > 6}
        <a href={`#transactions?view=scheduled&days=${shownDays}`} class={cn("-mr-1 flex min-h-11 min-w-11 items-center gap-0.5 rounded-md pl-1 text-[13px] font-medium text-primary", ring)}>
          Full schedule<span class="sr-only">, all {coming.length}</span><ChevronRight class="size-3.5" aria-hidden="true" />
        </a>
      {/if}
    </div>
    <div class={surface}>
      <EventsList events={coming} limit={6} variant="phone" accounts={fc.accounts.length > 1} {lowEvent} lowTone={status} onchanged={onchange} />
    </div>
  </section>

  <section>
    <div class={heading}>
      <h2 class="text-[15px] font-semibold">Credit cards</h2>
      <span class="text-[13px] text-muted-foreground">Statement due</span>
    </div>
    <div class={surface}><CardsTable cards={fc.cards} variant="phone" onchanged={onchange} /></div>
  </section>

  <div class={cn(surface, "mt-5")}><SummaryTiles {spend} variant="phone" /></div>
</div>
