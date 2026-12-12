<script lang="ts">
  import { catLook } from "$lib/categories.svelte";
  import CatIcon from "$lib/components/CatIcon.svelte";
  import Group from "$lib/components/ui/group/Group.svelte";
  import { showTransactions } from "$lib/filters.svelte";
  import { barWidth, fmt0 } from "$lib/format";
  import { cn } from "$lib/utils";
  import type { MonthSpend } from "./monthSpend.svelte";

  // The four budgets closest to their limit, a line each: what's left (or how far over) and a bar. A row opens the
  // category's transactions this month. If the month can't load, the spending tile says so; the budgets just aren't shown.
  let { spend }: { spend: MonthSpend } = $props();
</script>

{#await spend.value then [, budget]}
  {@const budgets = budget.categories.filter((c) => c.depth === 0 && c.budget && c.budget > 0)
    .map((c) => ({ ...c, cap: c.available || c.budget!, pct: c.spent / (c.available || c.budget!) })).sort((a, b) => b.pct - a.pct).slice(0, 4)}
  {#if budgets.length}
    <Group title="Budgets" inset="3.25rem">
      {#snippet action()}<a href="#budget" class="text-[13px] text-primary">See all</a>{/snippet}
      {#each budgets as b (b.name)}
        <button type="button" class="cell" onclick={() => showTransactions({ category: b.name, month: spend.month, scope: "budget" })}>
          <CatIcon name={b.name} size={24} />
          <span class="min-w-0 flex-1">
            <span class="flex items-baseline justify-between gap-2 text-[15px]">
              <span class="truncate">{b.name}</span>
              <span class={cn("shrink-0 text-[13px] tabular-nums", b.pct > 1 ? "font-medium text-destructive" : "text-muted-foreground")}>
                {b.pct > 1 ? `${fmt0(b.spent - b.cap)} over` : `${fmt0(b.cap - b.spent)} left`}<span class="sr-only"> of {fmt0(b.cap)}</span></span>
            </span>
            <span class="mt-1.5 block h-1 overflow-hidden rounded-full bg-muted">
              <span class={cn("block h-full rounded-full", b.pct > 1 && "bg-destructive")} style:width={barWidth(b.pct)}
                style:background={b.pct > 1 ? undefined : catLook(b.name).color}></span>
            </span>
          </span>
        </button>
      {/each}
    </Group>
  {/if}
{:catch}
  <!-- The spending tile says the month couldn't load. -->
{/await}
