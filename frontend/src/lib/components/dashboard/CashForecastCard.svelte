<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { budgetSkipped } from "$lib/components/overview/budgetSkipped";
  import { balanceNote } from "$lib/components/overview/balanceNote";
  import { attentionRows } from "$lib/components/overview/attention";
  import ForecastBreakdown from "$lib/components/overview/ForecastBreakdown.svelte";
  import ForecastChart from "$lib/components/overview/ForecastChart.svelte";
  import ForecastSettings from "$lib/components/overview/ForecastSettings.svelte";
  import { setupReview } from "$lib/components/overview/forecastSheet.svelte";
  import { DEFAULT_CUSHION, forecastStatus, STATUS_WORDS } from "$lib/components/overview/status";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmt0Down, nb, relDay } from "$lib/format";
  import { balanceAsOf } from "$lib/nav.svelte";
  import type { Overview } from "$lib/types";
  import { cn } from "$lib/utils";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { CARD } from "./cards";

  // The cash forecast as a card: which cash it shows (the account name opens the forecast settings) and for how long, today's
  // balance, whether it holds up (On track, Tight under the cushion, Heads up below zero) with "What the forecast counts"
  // beside it, the stepped chart with its lowest point ringed, and a row for each thing that leaves something out of the
  // forecast. Every figure is the forecast's own; the Dashboard keeps the loading, the length, the retries.
  let { fc, days, shownDays, requested, failed, dismissed, setDays, retry, onchange }: {
    fc: Overview; days: number; shownDays: number;
    /** A different length is on its way. */
    requested: number | null;
    /** The last request that failed while a forecast is on screen. */
    failed: { days: number } | null;
    /** The messages put away on Needs attention. */
    dismissed: string[];
    setDays: (v: string) => void; retry: () => void; onchange: () => void;
  } = $props();

  const RANGES: Record<number, string> = { 30: "Next month", 60: "Next 2 months", 90: "Next 3 months", 180: "Next 6 months" };
  const rangeLabel = (d: number) => RANGES[d] ?? `Next ${d} days`;
  // The status line's length, as it has always read ("stays above $900 for 3 months").
  const LENGTHS: Record<number, string> = { 30: "1 month", 60: "2 months", 90: "3 months", 180: "6 months" };
  const forLabel = (d: number) => LENGTHS[d] ?? `${d} days`;
  const span = (d: number) => (d === 180 ? "6 months" : `${d} days`);
  // The range picker shows the length asked for until it arrives (or fails, which puts it back).
  const selected = $derived(requested ?? days);
  const rangeOptions = $derived([...new Set([30, 60, 90, 180, selected])].sort((a, b) => a - b));

  const rows = $derived(attentionRows(fc, app.state, dismissed, new Date(), setupReview.open));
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

  const ring = "outline-none focus-visible:ring-2 focus-visible:ring-link";
</script>

<section class={CARD} data-testid="balance-card" id="forecast">
  <CardHeader title="Cash forecast" link="Full schedule" href={`#transactions?view=scheduled&days=${shownDays}`} />
  <div class="flex items-center justify-between gap-3">
    <div class="flex min-w-0 flex-1 text-ink-2">
      <ForecastSettings phone label={fc.accounts.map((a) => a.name).join(" + ") || (fc.accounts.length > 0 && fc.accounts.every((a) => a.kind === "checking") ? "Checking" : "Cash")}
        onhorizon={(d) => setDays(String(d))} {onchange} />
    </div>
    <div class="relative shrink-0">
      <select aria-label="Forecast range" value={String(selected)} onchange={(e) => setDays(e.currentTarget.value)}
        class={cn("h-11 cursor-pointer appearance-none rounded-md bg-transparent pr-5 pl-2 text-right text-[13px] text-ink-2 [&>option]:bg-popover [&>option]:text-popover-foreground", ring)}>
        {#each rangeOptions as d (d)}<option value={String(d)}>{rangeLabel(d)}</option>{/each}
      </select>
      <ChevronDown class="pointer-events-none absolute top-1/2 right-0 size-4 -translate-y-1/2 text-ink-3" aria-hidden="true" />
    </div>
  </div>

  <p class="text-[30px] leading-9 font-semibold tracking-[-0.02em] tabular-nums">
    <span class="sr-only">{fmt(cashNow)}</span>
    <span aria-hidden="true">{money[0]}<span class="text-[19px] tracking-normal text-ink-3">{money[1]}</span></span>
  </p>

  {#if low && status && fc.accounts.length}
    <div class="mt-0.5 flex items-center gap-2 text-[15px] leading-5">
      <span class={cn("size-[7px] shrink-0 rounded-full", dot)} aria-hidden="true"></span>
      <p class="min-w-0">
        <span class="font-semibold">{STATUS_WORDS[status]}</span><span class="text-ink-2">{" · "}
        {#if status === "heads-up"}dips to {fmt0Down(low.balance)} {nb(when(low.date))}
        {:else if status === "tight"}gets down to {fmt0Down(low.balance)} {nb(when(low.date))}
        {:else}stays above {fmt0Down(low.balance)} for {nb(forLabel(shownDays))}{/if}</span>
      </p>
      <ForecastBreakdown {fc} trigger="icon" skipped={fc.budget ? budgetSkipped(fc.budget.skipped).trim() : ""} />
    </div>
  {/if}

  {#if note && (asOf?.stale || Math.abs(pending) >= 0.005)}
    <p class={cn("text-[13px]", asOf?.stale ? "text-warning" : "text-ink-2")}>{note}</p>
  {/if}
  {#if requested !== null}
    <p class="text-[13px] text-ink-2" role="status">Updating to {span(requested)}… Showing the {span(shownDays)} forecast until it arrives.</p>
  {/if}
  {#if failed}
    <div class="flex items-center justify-between gap-3 text-[13px] text-destructive" role="alert">
      <span class="min-w-0">{failed.days === shownDays ? `Couldn’t refresh the ${span(failed.days)} forecast. Showing the previous data.` : `Couldn’t load ${span(failed.days)}. Showing the previous ${span(shownDays)} forecast.`}</span>
      <Button variant="ghost" class="h-11 min-w-11 shrink-0 px-2 text-[13px]" onclick={retry}>Retry</Button>
    </div>
  {/if}

  <div class="mt-3"><ForecastChart {fc} variant="phone" /></div>

  {#if forecastRows.length}
    <ul class="mt-2 [&>li]:border-t [&>li]:border-border" aria-label="Changes the forecast">
      {#each forecastRows as r (r.key)}
        <li>
          <a href={`/${r.href}`} class={cn("flex min-h-12 items-center gap-3 rounded-lg py-1.5", ring)}>
            <TriangleAlert class="size-[18px] shrink-0 text-warning" aria-hidden="true" />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[15px] leading-5">{r.headline ?? r.title}</span>
              <span class="block truncate text-[13px] leading-[18px] text-ink-2">{r.why ?? r.sub}</span>
            </span>
            <ChevronRight class="size-4 shrink-0 text-ink-3" aria-hidden="true" />
          </a>
        </li>
      {/each}
    </ul>
  {/if}
</section>
