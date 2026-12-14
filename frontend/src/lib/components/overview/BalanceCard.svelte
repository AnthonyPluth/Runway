<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { Segmented } from "$lib/components/ui/toggle-group";
  import { fmt, fmt0, fmt0Down, nb, relDay } from "$lib/format";
  import { balanceAsOf } from "$lib/nav.svelte";
  import type { Overview } from "$lib/types";
  import { cn } from "$lib/utils";
  import ForecastBreakdown from "./ForecastBreakdown.svelte";
  import ForecastChart from "./ForecastChart.svelte";
  import ForecastSettings from "./ForecastSettings.svelte";
  import { DEFAULT_CUSHION, forecastStatus, STATUS_WORDS } from "./status";

  // The Overview's first card: which cash the forecast shows (the account switcher is its label) and for how long, today's
  // balance with whether it holds up (On track, Tight under the cushion, Heads up below zero), the forecast chart and the
  // two facts that matter, the next money in and the lowest point. "What the forecast counts" opens how its last balance
  // is reached (ForecastBreakdown). Display only: the figures are the forecast's own. The chart is green while the balance
  // stays above zero and red when it dips below.
  let { fc, days, shownDays, setDays, onchange }: {
    fc: Overview; days: number; shownDays: number; setDays: (v: string) => void; onchange: () => void;
  } = $props();

  const span = (d: number) => (d === 180 ? "6 months" : `${d} days`);
  const short = (d: number) => (d % 30 === 0 ? `${d / 30}M` : `${d}D`);
  const lowWhen = (f: Overview) => (f.low?.date === f.today ? "today" : relDay(f.low?.date ?? f.today, f.today));

  // "Left out: Mortgage and Utilities, which recurring items already cover; Medical, whose account isn't in the forecast."
  function budgetSkipped(skipped: { category: string; reason: string }[]): string {
    if (!skipped.length) return "";
    const list = (xs: string[]) => (xs.length < 3 ? xs.join(" and ") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1]);
    const by: Record<string, string[]> = {};
    for (const k of skipped) (by[k.reason] ||= []).push(k.category);
    return " Left out: " + Object.entries(by).map(([reason, cats]) => {
      const why = reason.startsWith("a recurring") ? (cats.length > 1 ? "which recurring items already cover" : "which a recurring item already covers")
        : reason.startsWith("its account") ? (cats.length > 1 ? "whose accounts aren't in the forecast" : "whose account isn't in the forecast")
        : reason.startsWith("its card isn't") ? (cats.length > 1 ? "whose cards aren't paid from a forecast account" : "whose card isn't paid from a forecast account")
        : reason.startsWith("its card's statement") ? (cats.length > 1 ? "whose cards' statements are out of date" : "whose card's statement is out of date") : reason;
      return `${list(cats)}, ${why}`;
    }).join("; ") + ".";
  }

  // "Balance as of today, 7:02 AM, including −$375.00 pending": the balance is the bank's plus what's pending.
  function balanceNote(asOf: string | undefined, pending: number): string {
    if (Math.abs(pending) < 0.005) return asOf ?? "";
    const p = `${pending < 0 ? "−" : ""}${fmt(Math.abs(pending))} pending`;
    return asOf ? `${asOf}, including ${p}` : `Including ${p}`;
  }

  const cashNow = $derived(fc.accounts.reduce((s, a) => s + a.balance, 0));
  const low = $derived(fc.low);
  const lowBad = $derived(!!low && low.balance < 0);
  const status = $derived(forecastStatus(low, app.state?.forecast_cushion ?? DEFAULT_CUSHION));
  const lowOn = $derived(lowWhen(fc) === "today" ? "today" : "on " + lowWhen(fc));   // "on Oct 14", or "today"
  const allChecking = $derived(fc.accounts.length > 0 && fc.accounts.every((a) => a.kind === "checking"));
  const lowEvents = $derived(fc.events.filter((e) => e.date === low?.date && e.amount < 0).sort((a, b) => a.amount - b.amount));
  const nextIn = $derived(fc.events.find((e) => e.amount > 0 && e.date > fc.today));
  const asOf = $derived(balanceAsOf(fc.accounts.map((a) => a.balance_date), fc.today, app.state?.last_sync_ok));
  const hasPending = $derived(Math.abs(fc.accounts.reduce((t, a) => t + (a.pending ?? 0), 0)) >= 0.005);
  const note = $derived(balanceNote(asOf?.text, fc.accounts.reduce((s, a) => s + (a.pending ?? 0), 0)));
  // The balance large, its cents muted.
  const money = $derived.by(() => { const s = fmt(cashNow), i = s.lastIndexOf("."); return i < 0 ? [s, ""] : [s.slice(0, i), s.slice(i)]; });
  const lowName = $derived(lowEvents.length ? (lowEvents[0].kind === "card" ? `${lowEvents[0].name.replace(/ statement$/, "")} payment` : lowEvents[0].name) : "");
</script>

<section class="rounded-2xl border border-edge bg-card p-4 md:p-5" style:--chart-1={lowBad ? "var(--destructive)" : "var(--good)"} data-testid="balance-card">
  <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
    <ForecastSettings label={fc.accounts.map((a) => a.name).join(" + ") || (allChecking ? "Checking" : "Cash")}
      onhorizon={(d) => setDays(String(d))} {onchange} />
    <!-- Bound through a getter and setter: the selection is whatever `days` says (the length on screen), so a request that fails leaves it where it was. -->
    <Segmented label="Forecast length" bind:value={() => String(days), setDays} class="shrink-0 bg-transparent p-0"
      options={[...new Set([30, 60, 90, 180, days])].sort((a, b) => a - b).map((d) => ({ value: String(d), label: short(d) }))} />
  </div>

  <div class="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1.5">
    <div class="text-[40px] leading-none font-extrabold tracking-[-0.04em] tabular-nums md:text-[48px]">
      <span class="sr-only">{fmt(cashNow)}</span>
      <span aria-hidden="true">{money[0]}<span class="text-[0.55em] font-semibold tracking-normal text-muted-foreground">{money[1]}</span></span>
    </div>
    <!-- Whether it holds up, in a line beside the balance: the low the balance stays above, the day it gets down under the
         cushion, or the day it dips below zero. -->
    {#if low && status && fc.accounts.length}
      <p class={cn("text-[15px] leading-snug font-medium", status === "heads-up" ? "text-destructive" : status === "tight" ? "text-warning" : "text-good")}>
        <span class="font-semibold">{STATUS_WORDS[status]}</span> ·
        {#if status === "heads-up"}dips to {fmt0Down(low.balance)} {nb(lowOn)}
        {:else if status === "tight"}gets down to {fmt0Down(low.balance)} {nb(lowOn)}
        {:else}stays above {fmt0Down(low.balance)} for {nb(span(shownDays))}{/if}
      </p>
    {/if}
  </div>
  <!-- The balance's date is said only when it matters: it's out of date, or part of it is still pending. -->
  {#if note && (asOf?.stale || hasPending)}<p class={cn("mt-1.5 text-[13px]", asOf?.stale ? "text-warning" : "text-muted-foreground")}>{note}</p>{/if}
  {#if fc.accounts.length > 1}
    <p class="mt-1 text-[13px] text-muted-foreground">{fc.accounts.length} accounts combined</p>
  {/if}

  <div class="mt-3"><ForecastChart {fc} compact /></div>

  <!-- The two facts that matter, on a line, and what the line spends besides scheduled items (your budgets, and nothing
       else) behind "What the forecast counts", a sheet. -->
  <div class="mt-3 flex flex-wrap items-baseline gap-x-6 gap-y-1.5 border-t border-border pt-3 text-[13px] text-muted-foreground">
    {#if low && fc.accounts.length}
      <dl class="contents">
        <div class="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
          <dt>Next money in</dt>
          {#if nextIn}
            <dd class="text-[15px] font-semibold text-foreground tabular-nums">{fmt0(nextIn.amount)}</dd>
            <dd class="truncate">{nextIn.name} · {relDay(nextIn.date, fc.today)}</dd>
          {:else}<dd>Nothing scheduled</dd>{/if}
        </div>
        <div class="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
          <dt>Lowest point</dt>
          <dd class={cn("text-[15px] font-semibold tabular-nums", lowBad ? "text-destructive" : "text-foreground")}>{fmt0Down(low.balance)}</dd>
          <dd class="truncate">{lowWhen(fc)}{#if lowName}{" · "}{lowName}{/if}</dd>
        </div>
      </dl>
    {/if}
    <ForecastBreakdown {fc} skipped={fc.budget ? budgetSkipped(fc.budget.skipped).trim() : ""} />
  </div>
</section>
