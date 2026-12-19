<script lang="ts">
  import * as Popover from "$lib/components/ui/popover";
  import { CARD } from "$lib/components/dashboard/cards";
  import StackedBar, { BLUES } from "$lib/components/redesign/StackedBar.svelte";
  import { cn } from "$lib/utils";
  import { fmt0, pct as share } from "$lib/format";
  import Check from "@lucide/svelte/icons/check";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import { foldAllocation } from "./allocation";
  import { inv } from "./state.svelte";
  import type { AllocKey, Investments } from "./types";

  let { allocation, class: className }: { allocation: Investments["allocation"]; class?: string } = $props();

  const ALLOC: [AllocKey, string][] = [["asset_class", "Asset class"], ["account", "Account"], ["sector", "Sector"], ["holding", "Top holdings"]];
  // The bar's colors are the mock's blues, lightest to darkest, then a pale blue; "Other" is grey.
  const COLORS = [...BLUES, "#b9cfff", "#7a8499"];
  const color = (i: number, other?: boolean) => (other ? "#5d636e" : COLORS[i % COLORS.length]);

  let open = $state(false);
  const rows = $derived(foldAllocation(allocation[inv.allocTab] ?? []));
  const label = $derived(ALLOC.find(([k]) => k === inv.allocTab)?.[1] ?? "");
  const pick = (k: AllocKey) => { inv.allocTab = k; open = false; };
</script>

<section class={cn(CARD, className)} data-testid="allocation">
  <div class="mb-1.5 flex min-h-8 items-center justify-between gap-2">
    <h3 class="min-w-0 truncate text-[15px] font-semibold text-ink">Allocation</h3>
    <Popover.Root bind:open>
      <Popover.Trigger class="-my-1.5 inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg bg-card-2 px-3 text-[13px] text-ink outline-none focus-visible:ring-2 focus-visible:ring-link phone:min-h-11"
        aria-label={`Allocation by: ${label}`}>
        <span class="text-ink-2">By</span> {label}
        <ChevronDown class="size-4 opacity-70" aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Content class="w-48 p-1" align="end">
        <div class="flex flex-col" role="group" aria-label="Allocation by">
          {#each ALLOC as [key, text] (key)}
            <button type="button" class="flex min-h-9 cursor-pointer items-center justify-between rounded-md px-2 text-left text-sm hover:bg-muted phone:min-h-11"
              aria-pressed={inv.allocTab === key} onclick={() => pick(key)}>
              {text}{#if inv.allocTab === key}<Check class="size-4 text-primary" aria-hidden="true" />{/if}
            </button>
          {/each}
        </div>
      </Popover.Content>
    </Popover.Root>
  </div>
  {#if rows.length}
    <div data-testid="alloc-bar">
      <StackedBar label={`Allocation by ${label}`} height={12} segments={rows.map((r, i) => ({ label: r.name, value: r.share, color: color(i, r.other) }))} />
    </div>
    <ul class="mt-3 grid grid-cols-2 gap-x-6 gap-y-1.5 text-[13px]" data-testid="alloc-legend">
      {#each rows as r, i (r.name)}
        <li class="flex min-w-0 items-center gap-2" data-testid="alloc-row">
          <span class="size-2.5 shrink-0 rounded-[3px]" style:background={color(i, r.other)} aria-hidden="true"></span>
          <span class="min-w-0 flex-1 truncate text-ink">{r.name}</span>
          <span class="tabular-nums text-ink-2">{share(r.share)}</span>
          <span class="hidden w-20 text-right text-ink-2 tabular-nums md:block">{fmt0(r.value)}</span>
        </li>
      {/each}
    </ul>
  {:else}
    <p class="py-4 text-[13px] text-ink-2">Nothing to split by {label.toLowerCase()} yet.</p>
  {/if}
</section>
