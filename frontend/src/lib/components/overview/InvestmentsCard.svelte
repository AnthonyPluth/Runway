<script lang="ts">
  import type { InvestmentsSummary } from "$lib/api-types";
  import { apiCall } from "$lib/contract";
  import LiveDot from "$lib/components/investments/LiveDot.svelte";
  import { livePrices } from "$lib/components/investments/live";
  import { gainCls, pct, signed } from "$lib/components/investments/numbers";
  import type { Quote } from "$lib/components/investments/types";
  import { Button } from "$lib/components/ui/button";
  import { fmt0 } from "$lib/format";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import { cn } from "$lib/utils";
  import { applyLive } from "./investmentsCard";

  // The Overview's Investments tile: the total, today's change, the last month's trend and the biggest movers. The
  // whole card opens Investments. If it can't load it says so rather than show figures that may be old; with no
  // investment accounts there is no card.
  // `variant="phone"` is the closing list's row: the total, and under "Investments" today's change in dollars (no percentage,
  // trend or movers). Live prices still re-price it.
  let { class: className, variant = "" }: { class?: string; variant?: "" | "phone" } = $props();
  let base = $state.raw<InvestmentsSummary | null>(null);
  let shown = $state.raw<InvestmentsSummary | null>(null);
  let failed = $state(false);
  let market = $state<string | null>(null);   // set once live prices have come: the dot shows while the market is open

  function load() {
    failed = false;
    apiCall<"GET /api/investments/summary">("/api/investments/summary").then(
      (s) => { base = shown = s; market = null; },
      () => { failed = true; base = shown = null; });   // no figures from before: they would look current
  }
  load();

  // Live prices while the Overview is open: they re-price the total and today's change. Leaving the page stops them.
  $effect(() => {
    const b = base;
    if (!b || b.empty) return;
    const quotes: Record<string, Quote> = {};
    return livePrices((l) => {
      Object.assign(quotes, l.quotes);
      shown = applyLive(b, quotes, l.market);
      market = l.market;
    });
  });

  const s = $derived(shown);
  const arrow = (x: number | null | undefined) => (x == null || x === 0 ? "" : x > 0 ? "▲ " : "▼ ");
  const W = 96, H = 36;
  const line = $derived.by(() => {
    const t = s?.trend ?? [];
    if (t.length < 2) return "";
    const lo = Math.min(...t), hi = Math.max(...t), span = hi - lo || 1;
    return t.map((v, i) => `${((i / (t.length - 1)) * W).toFixed(1)},${(H - 3 - ((v - lo) / span) * (H - 6)).toFixed(1)}`).join(" ");
  });
  const trendUp = $derived((s?.trend.at(-1) ?? 0) >= (s?.trend[0] ?? 0));
</script>

{#if variant === "phone"}
  {#if failed}
    <li class="flex min-h-[58px] items-center gap-3 px-3" data-testid="investments-card">
      <span class="min-w-0 flex-1 text-[15px]">Investments</span>
      <button type="button" class="h-11 min-w-11 shrink-0 rounded-md px-1 text-[13px] font-medium text-primary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onclick={load}>Couldn’t load · Try again</button>
    </li>
  {:else if s && !s.empty}
    <li data-testid="investments-card">
      <a href="#investments" class="flex min-h-[58px] items-center gap-3 px-3 py-2 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset">
        <span class="min-w-0 flex-1">
          <span class="block text-[15px] leading-[18px]">Investments</span>
          {#if s.day_change != null}
            <span class={cn("block text-[13px] leading-[18px] tabular-nums", gainCls(s.day_change) || "text-muted-foreground")}>{signed(s.day_change)} today</span>
          {/if}
        </span>
        <span class="shrink-0 text-[15px] font-medium tabular-nums">{fmt0(s.total)}</span>
        <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      </a>
    </li>
  {/if}
{:else if failed}
  <section class={cn("tile flex min-w-0 flex-col justify-center gap-1 text-[13px] text-muted-foreground", className)} data-testid="investments-card">
    <span>Couldn't load investments</span>
    <Button variant="link" size="sm" class="h-auto self-start px-0" onclick={load}>Try again</Button>
  </section>
{:else if s && !s.empty}
  <section class={cn("min-w-0", className)} data-testid="investments-card">
    <a href="#investments" class="tile flex h-full flex-col transition-colors hover:bg-white/4 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
      <div class="flex items-center gap-2">
        <h2 class="text-[13px] font-normal text-muted-foreground">Investments</h2>
        {#if market === "open"}<span class="inline-flex items-center gap-1.5 text-[12px] text-foreground/80"><LiveDot /> Live</span>{/if}
      </div>
      <div class="mt-1 flex items-end justify-between gap-3">
        <div class="text-[24px] leading-tight font-semibold tracking-tight tabular-nums">{fmt0(s.total)}</div>
        {#if line}
          <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} class={cn("h-7 w-16 shrink-0", trendUp ? "text-good" : "text-loss")} preserveAspectRatio="none" role="img" aria-label="Value over the last month">
            <polyline points={line} fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
          </svg>
        {/if}
      </div>
      {#if s.day_change != null}
        <p class={cn("mt-auto pt-2 text-[13px] font-medium tabular-nums", gainCls(s.day_change) || "text-muted-foreground")}>
          <span aria-hidden="true">{arrow(s.day_change)}</span>{signed(s.day_change)}{#if s.day_change_pct != null} ({pct(s.day_change_pct, 2)}){/if}
          <span class="font-normal text-muted-foreground"> today</span>
        </p>
      {/if}
      {#if s.movers.length}
        <ul class="mt-2 flex flex-wrap gap-1.5" aria-label="Biggest movers today">
          {#each s.movers as m (m.ticker)}
            <li class="inline-flex items-center gap-1.5 rounded-full bg-muted px-2 py-0.5 text-[12px] tabular-nums">
              <span class="font-semibold">{m.ticker}</span><span class={gainCls(m.day_change_pct)}>{pct(m.day_change_pct, 1)}</span>
            </li>
          {/each}
        </ul>
      {/if}
    </a>
  </section>
{/if}
