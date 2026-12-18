<script lang="ts">
  import type { NwGroup } from "$lib/components/networth/types";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import StackedBar from "$lib/components/redesign/StackedBar.svelte";
  import { plural } from "$lib/format";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import { CARD } from "./cards";
  import type { Worth } from "./worth.svelte";

  // What you have and owe, by type (the Net worth page's groups, from the reply the Net worth card shares): a bar of the
  // assets by type, then a row a type with how many it holds and its total, each a link to Accounts. Groups with nothing in
  // them (an asset type at $0, debts all paid off) are left out, as the Net worth page leaves them out.
  let { worth }: { worth: Worth } = $props();

  // The design's blues, one an asset type in turn.
  const BLUES = ["#6e9bff", "#4a6fc4", "#8fb2ff", "#33508f"];
  const owesAnything = (g: NwGroup) => g.items.some((i) => Math.abs(i.value) >= 0.005);
  const shown = (gs: NwGroup[]) => gs.filter((g) => (g.side === "asset" ? g.total > 0 : owesAnything(g)));
</script>

<section class={CARD} data-testid="accounts-card">
  <CardHeader title="Accounts" link="All accounts" href="#accounts" />
  {#await worth.value}
    <div class="h-40 animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" aria-busy="true" aria-label="Loading accounts"></div>
  {:then d}
    {@const assets = d.groups.filter((g) => g.side === "asset" && g.total > 0)}
    {@const groups = shown(d.groups)}
    {#if assets.length}
      <StackedBar label="Assets by type" segments={assets.map((g, i) => ({ label: g.label, value: g.total, color: BLUES[i % BLUES.length] }))} />
    {/if}
    {#if groups.length}
      <ul class="mt-2 [&>li+li]:border-t [&>li+li]:border-border">
        {#each groups as g (g.key)}
          <li>
            <a href="#accounts" class="flex min-h-12 items-center gap-3 rounded-lg py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-link">
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[15px] leading-5 text-ink">{g.label}</span>
                <span class="block truncate text-[13px] leading-[18px] text-ink-2">{plural(g.items.length, "account")}</span>
              </span>
              <Amount value={Math.abs(g.total)} signed={false} cents={false} class="text-[15px] font-medium" />
              <ChevronRight class="size-4 shrink-0 text-ink-3" aria-hidden="true" />
            </a>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="py-2 text-[13px] text-ink-2">No balances yet. The first sync brings them in.</p>
    {/if}
  {:catch}
    <div class="flex min-h-12 items-center justify-between gap-3 text-[13px] text-ink-2" data-failed="accounts">
      <span>Couldn’t load accounts</span>
      <button type="button" class="min-h-11 rounded-lg px-1 font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link" onclick={worth.retry}>Try again</button>
    </div>
  {/await}
</section>
