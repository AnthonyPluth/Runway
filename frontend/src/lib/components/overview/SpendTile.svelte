<script lang="ts">
  import { barWidth, fmt0, monthShort } from "$lib/format";
  import { cn } from "$lib/utils";
  import type { MonthSpend } from "./monthSpend.svelte";

  // The month's spending as a tile, a link to Budget: what's spent so far, and how that sits against the budgets. The bar
  // is what the budgeted categories have spent of what they're budgeted; the marker is how far through the month we are,
  // so a bar past the marker is ahead of pace. With no budgets, the pace is last month's at this point.
  let { spend }: { spend: MonthSpend } = $props();
</script>

{#await spend.value}
  <div class="h-28 animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div>
{:then [pace, budget]}
  {@const diff = pace.spent - pace.last_same_point}
  {@const budgeted = budget.categories.filter((c) => c.depth === 0 && c.budget && c.budget > 0)}
  {@const total = budgeted.reduce((s, c) => s + (c.available ?? c.budget!), 0)}
  {@const used = budgeted.reduce((s, c) => s + c.spent, 0)}
  {@const through = budget.days_in_month ? budget.day / budget.days_in_month : 0}
  {@const ahead = used - total * through}
  <a href="#budget"
    class="tile flex min-w-0 flex-col transition-colors hover:bg-white/4 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
    <span class="text-[13px] text-muted-foreground">Spent in {monthShort(pace.month)}</span>
    <span class="mt-1 block text-[24px] leading-tight font-semibold tracking-tight tabular-nums">{fmt0(pace.spent)}</span>
    {#if total > 0}
      <span class="relative mt-2.5 block h-1 rounded-full bg-muted" role="img"
        aria-label={`${fmt0(used)} of ${fmt0(total)} budgeted, ${Math.round(through * 100)}% through the month`}>
        <span class={cn("block h-full rounded-full", used > total ? "bg-destructive" : "bg-primary")} style:width={barWidth(used / total)}></span>
        <span class="absolute -top-1 h-3 w-0.5 rounded-full bg-foreground" style:left={barWidth(through)} data-pace-marker></span>
      </span>
      <span class={cn("mt-auto block pt-2 text-[13px] font-medium tabular-nums", Math.abs(ahead) < 1 ? "text-muted-foreground" : ahead > 0 ? "text-warning" : "text-good")}>
        {#if Math.abs(ahead) < 1}On pace{:else}{fmt0(Math.abs(ahead))} {ahead > 0 ? "over" : "under"} pace{/if}
      </span>
    {:else}
      <span class={cn("mt-auto block pt-2 text-[13px] font-medium tabular-nums", Math.abs(diff) < 1 ? "text-muted-foreground" : diff > 0 ? "text-warning" : "text-good")}>
        {#if Math.abs(diff) < 1}About the same as {monthShort(pace.prev_month)}
        {:else}{fmt0(Math.abs(diff))} {diff > 0 ? "more" : "less"} than this point in {monthShort(pace.prev_month)}{/if}
      </span>
    {/if}
  </a>
{:catch}
  <div class="tile flex min-w-0 flex-col justify-center gap-1 text-[13px] text-muted-foreground" data-failed="spending">
    <span>Couldn’t load spending</span>
    <button type="button" class="self-start font-medium text-primary" onclick={spend.retry}>Try again</button>
  </div>
{/await}
