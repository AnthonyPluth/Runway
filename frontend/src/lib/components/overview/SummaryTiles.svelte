<script lang="ts">
  import { api } from "$lib/api";
  import { gainCls, signed } from "$lib/components/investments/numbers";
  import type { NetWorth } from "$lib/components/networth/types";
  import { fmt0, fmtDate, thisMonth } from "$lib/format";
  import { cn } from "$lib/utils";
  import InvestmentsCard from "./InvestmentsCard.svelte";
  import type { MonthSpend } from "./monthSpend.svelte";
  import SpendTile from "./SpendTile.svelte";

  // The tiles under the balance card, each a link to its page: this month's spending, net worth with its change this
  // month, and (with an investment account) investments. Each loads on its own and says so if it can't. Two across on a
  // phone, with investments under them; side by side from `lg` up, however many there are.
  let { spend }: { spend: MonthSpend } = $props();
  const month = thisMonth();
  const loadWorth = () => api<NetWorth>("/api/networth");
  let worth = $state(loadWorth());

  const tile = "tile flex flex-col min-w-0 transition-colors hover:bg-white/4 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

  // Net worth's change is measured from the snapshot on or before
  // the month's first day, and only from that: snapshots are saved when the numbers are viewed, so an older one would
  // pass an earlier month's change off as this month's.
  const baseOf = (h: NetWorth["history"]) => h.filter((p) => p.date <= `${month}-01`).at(-1) ?? null;
  // Days from a snapshot to the month's first day: past a few, the change is labelled with where it starts from.
  const gapDays = (d: string) => Math.round((Date.parse(`${month}-01T00:00:00Z`) - Date.parse(`${d}T00:00:00Z`)) / 864e5);
</script>

<div data-testid="summary-tiles" class="grid grid-cols-2 gap-3 lg:auto-cols-fr lg:grid-flow-col lg:grid-cols-none">
  <SpendTile {spend} />
  {#await worth}
    <div class="h-28 animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div>
  {:then nw}
    {@const base = baseOf(nw.history)}
    {@const change = base ? nw.net - base.net : null}
    <a href="#networth" class={tile}>
      <span class="text-[13px] text-muted-foreground">Net worth</span>
      <span class="mt-1 block text-[24px] leading-tight font-semibold tracking-tight tabular-nums">{fmt0(nw.net)}</span>
      <span class={cn("mt-auto block pt-2 text-[13px] font-medium tabular-nums", gainCls(change) || "text-muted-foreground")}>
        {#if change == null}No change yet this month{:else}{signed(change)}<span class="font-normal text-muted-foreground"> {base && base.date < `${month}-01` && gapDays(base.date) > 3 ? `since ${fmtDate(base.date, { month: "short", day: "numeric", year: "numeric" })}` : "this month"}</span>{/if}
      </span>
    </a>
  {:catch}
    <div class="tile flex min-w-0 flex-col justify-center gap-1 text-[13px] text-muted-foreground" data-failed="networth">
      <span>Couldn’t load net worth</span>
      <button type="button" class="self-start font-medium text-primary" onclick={() => (worth = loadWorth())}>Try again</button>
    </div>
  {/await}
  <InvestmentsCard class="col-span-2 lg:col-span-1" />
</div>
