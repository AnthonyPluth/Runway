<script lang="ts">
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import LineReadout from "$lib/components/redesign/LineReadout.svelte";
  import RangeSelector from "$lib/components/redesign/RangeSelector.svelte";
  import { fmt, fmtDate, fmtSigned0 } from "$lib/format";
  import { cn } from "$lib/utils";
  import { CARD } from "./cards";
  import { changeOver, NW_RANGES, points, rangeOptions, readoutDates, shownRange, type RangeKey } from "./netWorth";
  import type { Worth } from "./worth.svelte";

  // The Dashboard's first card: net worth, its change over the chosen range, the history as a line, and the ranges the
  // history has (1M, 3M, 1Y: the Net worth page's). The figures are the Net worth page's own (GET /api/networth, which the
  // Accounts card shares). Its title links to Accounts. Loading, it holds its place; failing, it says so with Try again.
  let { worth }: { worth: Worth } = $props();

  let picked = $state<RangeKey>("1y");
  const label = (k: RangeKey) => NW_RANGES.find(([key]) => key === k)![1];
  const keyOf = (l: string) => NW_RANGES.find(([, label]) => label === l)![0];
  const axisDate = (s: string, today: string) => fmtDate(s, s.slice(0, 4) === today.slice(0, 4) ? { month: "short", day: "numeric" } : { month: "short", year: "numeric" });
</script>

<section class={CARD} data-testid="networth-card">
  <CardHeader title="Net worth" link="Accounts" href="#accounts" />
  {#await worth.value}
    <div class="h-[236px] animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" aria-busy="true" aria-label="Loading net worth"></div>
  {:then d}
    {@const range = shownRange(d, picked)}
    {@const ch = changeOver(d, range)}
    {@const pts = points(d, range)}
    {@const dates = readoutDates(pts.map((p) => p.date), d.today)}
    {@const options = rangeOptions(d)}
    <p class="text-[30px] leading-9 font-semibold tracking-[-0.02em]" data-testid="nw-amount"><Amount value={d.net} signed={false} class="[&_[data-cents]]:text-[19px] [&_[data-cents]]:tracking-normal" /></p>
    {#if ch}
      <p class="mt-0.5 text-[13px] leading-[18px] text-ink-2" data-testid="nw-change">
        <span class={cn("tabular-nums", ch.change >= 0 ? "text-positive" : "text-warning")}>{fmtSigned0(ch.change)}{ch.share ? ` (${ch.share.replace(/^[+−]/, "")})` : ""}</span> {ch.over}
      </p>
    {/if}
    {#if d.history.length >= 2}
      <LineReadout class="mt-2.5" values={pts.map((p) => p.net)} label="Net worth" format={fmt} points={dates.points} tags={dates.tags} height={130} />
      <div class="mt-1.5 flex justify-between text-[11px] leading-[14px] text-ink-3" aria-hidden="true">
        <span>{axisDate(pts[0].date, d.today)}</span><span>Today</span>
      </div>
      {#if options.length > 1}
        <RangeSelector class="mt-2.5" label="Net worth range" options={options.map((o) => o.label)} value={label(range)} onchange={(l) => (picked = keyOf(l))} />
      {/if}
    {:else}
      <p class="mt-3 text-[13px] text-ink-2" data-testid="nw-no-history">History builds up each day you open Runway</p>
    {/if}
  {:catch}
    <div class="flex min-h-12 items-center justify-between gap-3 text-[13px] text-ink-2" data-failed="networth">
      <span>Couldn’t load net worth</span>
      <button type="button" class="min-h-11 rounded-lg px-1 font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link" onclick={worth.retry}>Try again</button>
    </div>
  {/await}
</section>
