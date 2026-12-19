<script lang="ts" module>
  export type Figure = { label: string; value: string; sub?: string; amber?: boolean };
</script>

<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import { cn } from "$lib/utils";

  // The few figures a page opens with, in one card (5/24, fees due, bonuses in progress): the figure at full strength, its
  // label and a note under it. Amber, the one colour for what needs you, marks the figure that does.
  let { items, class: className }: { items: Figure[]; class?: string } = $props();
</script>

<dl class={cn(CARD, "mb-4 grid grid-cols-2 gap-x-4 gap-y-3 desktop:grid-cols-[repeat(auto-fit,minmax(11rem,1fr))] phone:[&>:last-child:nth-child(odd)]:col-span-2", className)}>
  {#each items as it (it.label)}
    <div class="flex min-w-0 flex-col" data-amber={it.amber || undefined}>
      <dt class="order-2 mt-0.5 text-[13px] leading-[18px] text-ink-2"><span>{it.label}</span></dt>
      <dd class={cn("order-1 text-xl leading-7 font-semibold tracking-[-0.02em] tabular-nums break-words", it.amber ? "text-warning" : "text-ink")}>{it.value}</dd>
      {#if it.sub}<dd class="order-3 text-[13px] leading-[18px] text-ink-2 tabular-nums">{it.sub}</dd>{/if}
    </div>
  {/each}
</dl>
