<script lang="ts">
  import { api } from "$lib/api";
  import CategorySelect from "$lib/components/CategorySelect.svelte";
  import { Button } from "$lib/components/ui/button";
    import { Input } from "$lib/components/ui/input";
  import { fmt } from "$lib/format";
  import { cn } from "$lib/utils";
  import { catParentOf } from "$lib/categories.svelte";
  import { commas } from "$lib/commas";
  import Chip from "./Chip.svelte";
  import { fullDate, isTravel } from "./churning";
  import type { BestCard } from "./types";
  import { debounced, latestOnly } from "$lib/debounce";

  // Which card to use for a purchase: pick a category (and an amount, if you like) and the open cards are ranked by
  // what they return. A card still short of its sign-up bonus says so: spending there may be worth more.
  // showOwner left out (the shell's Which card? sheet, which ranks everyone's cards): the owner shows once the cards ranked
  // belong to more than one person, as Cards & rewards shows it when more than one person is included. It is asked once,
  // at the open category ("Anything (base rates)"); `today` is the server's day, for the bonus's date.
  let { person, version, showOwner, today }: { person: string; version: number; showOwner?: boolean; today?: string } = $props();
  // Some rates only count when you book through the issuer's travel portal: for travel, tick the box if you will, and
  // those count.
  let category = $state(""), amount = $state(""), portal = $state(false);
  let ranked = $state<BestCard[] | null>(null);
  // Travel by its name, or any category a card has a portal-only rate for (a travel category called something else).
  const travel = $derived(isTravel(category, catParentOf(category)) ||
    (!!category && !!ranked?.some((c) => c.needs_portal || c.portal_option)));
  let failed = $state(false), loading = $state(true);
  let tries = $state(0);   // Try again counts up, which asks again at once

  // Typing an amount (or picking another category) asks once you pause for DEBOUNCE_MS, and a slow answer to an old
  // question never replaces the answer to the newer one. The first ask, a reload of the page's data and Try again go at once.
  const DEBOUNCE_MS = 300;
  const latest = latestOnly();
  let started = false, seenVersion = -1, seenTries = 0;
  async function ask(path: string) {
    const current = latest.begin();
    try {
      const r = await api<{ cards: BestCard[] }>(path);
      if (!current()) return;
      ranked = r.cards; failed = false;
    } catch {
      if (!current()) return;
      failed = true;
    }
    loading = false;
  }
  const later = debounced(ask, DEBOUNCE_MS);
  $effect(() => {
    const params = new URLSearchParams({ category, owner: person, amount: amount && Number(amount) > 0 ? amount : "" });
    if (portal && travel) params.set("portal", "1");
    const path = `/api/churning/best?${params}`;
    const now = !started || version !== seenVersion || tries !== seenTries;
    started = true; seenVersion = version; seenTries = tries;
    loading = true;
    if (now) { ask(path); return; }
    later.call(path);
    return later.cancel;
  });
  const push = $derived(ranked?.filter((c) => c.bonus) ?? []);
  const owners = $derived(showOwner ?? new Set(ranked?.map((c) => c.owner)).size > 1);
</script>

<!-- Which card?, as the shell's sheet draws it: what to ask (a category, an amount, the portal) and the answer, the best card
     first on its own panel with the rest under "Next best". -->
<div class="flex flex-wrap items-end gap-3">
  <label class="flex min-w-56 flex-1 flex-col gap-1 text-[13px] text-ink-2">A purchase in
    <CategorySelect bind:value={category} blank="Anything (base rates)" label="Category of the purchase" exclude={(x) => !!x.is_transfer || !!x.is_income} />
  </label>
  <label class="flex flex-col gap-1 text-[13px] text-ink-2">Amount <span class="sr-only">(optional)</span>
    <span class="relative">
      <span class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-2" aria-hidden="true">$</span>
      <Input type="number" min="0" step="1" class="w-32 pl-6" bind:value={amount} {@attach commas} placeholder="optional" />
    </span>
  </label>
  {#if travel}
    <label class="inline-flex items-center gap-2 pb-2 text-[15px] text-ink"><input type="checkbox" class="size-4" bind:checked={portal} />I'll book through the issuer's travel portal</label>
  {/if}
</div>
{#if failed}
  <p class="mt-4 flex flex-wrap items-center gap-x-2 text-[13px] text-ink-2" role="status">
    Couldn’t rank your cards just now.
    <Button variant="link" size="sm" class="h-auto px-0" onclick={() => tries++}>Try again</Button>
  </p>
{:else if !ranked}
  <div class="mt-4 space-y-2" aria-busy="true" aria-label="Ranking your cards">
    {#each [0, 1, 2] as i (i)}<div class="h-10 animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none"></div>{/each}
  </div>
{:else if !ranked.length}<p class="mt-4 text-[13px] text-ink-2">No open cards{person ? ` for ${person}` : ""} yet.</p>
{:else}
  {#if push.length}
    <p class="mt-4 rounded-xl bg-warning/10 px-3 py-2 text-[13px] leading-[18px] text-ink">
      Put spending on <b>{push[0].product}</b>{owners ? ` (${push[0].owner})` : ""} to hit its bonus: {fmt(push[0].bonus!.remaining)} to go by {fullDate(push[0].bonus!.deadline, today)}.
    </p>
  {/if}
  <ol class={cn("mt-3 transition-opacity", loading && "opacity-60")} aria-busy={loading}>
    {#each ranked as c, i (c.id)}
      {@const detail = `${c.multiplier}x ${c.currency} at ${c.cents}¢${c.bonus ? ` · bonus: ${fmt(c.bonus.remaining)} to go` : ""}`}
      <li class={cn(i === 0 ? "rounded-2xl bg-[linear-gradient(135deg,#2a3a63,#1a2236)] p-4" : "py-2.5", i > 1 && "border-t border-border")} data-best={i === 0 || undefined}>
        {#if i === 1}<span class="mb-1 block text-[13px] font-semibold text-ink-2">Next best</span>{/if}
        <div class="flex items-center gap-3">
          {#if i > 0}<span class="w-5 text-right text-[13px] text-ink-2 tabular-nums">{i + 1}</span>{/if}
          <div class="min-w-0 flex-1">
            {#if i === 0}<span class="block text-[13px] text-ink-2">Use</span>{/if}
            <div class={cn("flex flex-wrap items-center gap-1.5 text-ink", i === 0 ? "text-[22px] leading-7 font-semibold" : "text-[15px] leading-5")}>{c.product}{#if owners}<span class="text-[15px] font-normal text-ink-2"> · {c.owner}</span>{/if}
              {#if c.needs_portal}<Chip>Via {c.portal_name ?? "the issuer's portal"}</Chip>{/if}</div>
            <div class="mt-0.5 text-[13px] leading-[18px] text-ink-2">{detail}</div>
            {#if c.note}<div class={cn("text-[13px] leading-[18px]", c.portal_option ? "text-link" : "text-ink-2")}>{c.note}</div>{/if}
          </div>
          <div class="text-right">
            <div class="text-[15px] font-medium text-ink tabular-nums">{c.return_pct.toFixed(1)}%</div>
            {#if c.value != null}<div class="text-[13px] text-ink-2 tabular-nums">{fmt(c.value)}</div>{/if}
          </div>
        </div>
      </li>
    {/each}
  </ol>
{/if}
