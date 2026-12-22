<script lang="ts">
  import { tick, untrack } from "svelte";
  import { api } from "$lib/api";
  import CategorySelect from "$lib/components/CategorySelect.svelte";
  import Row from "$lib/components/redesign/Row.svelte";
  import { Button } from "$lib/components/ui/button";
    import { Input } from "$lib/components/ui/input";
  import { fmt } from "$lib/format";
  import { cn } from "$lib/utils";
  import { categories, catParentOf, loadCategories } from "$lib/categories.svelte";
  import { commas } from "$lib/commas";
  import List from "@lucide/svelte/icons/list";
  import MapPin from "@lucide/svelte/icons/map-pin";
  import Chip from "./Chip.svelte";
  import { fullDate, isTravel } from "./churning";
  import { placeCategory, placeIcon } from "./placeCategory";
  import { Blocked, NoLocation, TooMany, clearlyNearest, findPlaces, locationPermission, type Place } from "./storeLookup";
  import type { BestCard } from "./types";
  import { debounced, latestOnly } from "$lib/debounce";

  // Which card to use for a purchase: pick a category (and an amount, if you like) and the open cards are ranked by
  // what they return, the top three shown. A card still short of its sign-up bonus says so: spending there may be worth more.
  // showOwner left out (the shell's Which card? sheet, which ranks everyone's cards): the owner shows once the cards ranked
  // belong to more than one person, as Cards & rewards shows it when more than one person is included. It is asked once,
  // at the open category ("Anything (base rates)"); `today` is the server's day, for the bonus's date.
  // `lookup`: the store lookup is on (Settings › Services, with its Apple Maps key saved), so Which card? can find the
  // store you're in and rank for it (storeLookup.ts). Off, nothing about it shows or runs.
  let { person, version, showOwner, today, lookup = false }:
    { person: string; version: number; showOwner?: boolean; today?: string; lookup?: boolean } = $props();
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
  // question never replaces the answer to the newer one. The first ask, a reload of the page's data, Try again and a
  // store picked go at once.
  const DEBOUNCE_MS = 300;
  const latest = latestOnly();
  let started = false, seenVersion = -1, seenTries = 0, soon = false;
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
    const now = !started || version !== seenVersion || tries !== seenTries || soon;
    started = true; seenVersion = version; seenTries = tries; soon = false;
    loading = true;
    if (now) { ask(path); return; }
    later.call(path);
    return later.cancel;
  });
  const push = $derived(ranked?.filter((c) => c.bonus) ?? []);
  const owners = $derived(showOwner ?? new Set(ranked?.map((c) => c.owner)).size > 1);

  // The store lookup, per the mock signed off in #751. `mode` is what the sheet shows above (or around) the picker:
  //   plain    today's picker (the lookup off, the location blocked, an iPhone app that can't give it, or "Pick a category instead")
  //   offer    "Find the store I'm in": the browser (or the iPhone) would ask for the location, so only a tap on Use my location does
  //   looking  "Finding where you are…", the picker usable meanwhile
  //   found    one store clearly nearest: ranked for its category, with the others under "Wrong store?"
  //   unsure   a few places close by: "Where are you?", base rates until one is picked
  //   none     nothing found, or the search failed: today's picker with "No store found nearby." and Try again
  //   nowhere  the location didn't come: the same, with "Couldn’t get your location."
  //   busy     Runway refused the token, this hour's lookups used up: today's picker with that said, and no Try again
  // A lookup's answer is used only while it's the latest thing asked: picking a category by hand, Try again or closing
  // the sheet leaves an older one unheard.
  type Spot = Place & { category: string | null };
  type Mode = "plain" | "offer" | "looking" | "found" | "unsure" | "none" | "nowhere" | "busy";
  let mode = $state<Mode>("plain");
  let places = $state<Spot[]>([]);
  let store = $state<Spot | null>(null);
  let pin = $state<HTMLElement>(), pickerAt = $state<HTMLElement>();
  const lookups = latestOnly();
  const uid = $props.id();
  const anything = (s: Spot) => s.category ?? "Anything";

  async function look(tapped: boolean) {
    const current = lookups.begin();
    const looking = () => { mode = "looking"; store = null; };
    if (tapped) { looking(); tick().then(() => pin?.focus()); }   // Use my location (or Try again) is gone: the line that took its place
    try {
      const { state, status } = await locationPermission();
      if (!current()) return;
      if (state === "denied") { mode = "plain"; return; }
      if (state === "prompt" && !tapped) { mode = "offer"; return; }   // the browser's prompt only ever follows a tap
      looking();
      const found = await findPlaces({ granted: state === "granted", status });
      if (!current()) return;
      const list = categories.list.length ? categories.list : await loadCategories().then(() => categories.list, () => []);
      if (!current()) return;
      places = found.places.map((p) => ({ ...p, category: placeCategory(p.kind, list) }));
      if (!places.length) mode = "none";
      else if (clearlyNearest(found)) choose(places[0], false);
      else { mode = "unsure"; category = ""; }
    } catch (e) {
      if (!current()) return;
      mode = e instanceof Blocked ? "plain" : e instanceof TooMany ? "busy" : e instanceof NoLocation ? "nowhere" : "none";
    }
  }
  $effect(() => {
    if (!lookup) { lookups.cancel(); mode = "plain"; return; }
    untrack(() => look(false));
    return () => lookups.cancel();
  });

  // A store picked (or found): ranked for its category at once.
  function choose(s: Spot, focus = true) {
    lookups.cancel();
    const next = s.category ?? "";
    if (next !== category) soon = true;
    store = s; category = next; mode = "found";
    if (focus) tick().then(() => pin?.focus());
  }
  // Back to today's picker, at base rates.
  function plain() {
    lookups.cancel();
    store = null; category = ""; mode = "plain";
    tick().then(() => pickerAt?.querySelector("button")?.focus());
  }
  // A category picked by hand replaces the store, and any lookup still running.
  function picked() {
    if (mode === "plain") lookups.cancel();   // one that hasn't heard yet whether it may use the location
    if (mode === "looking" || mode === "unsure") { lookups.cancel(); store = null; mode = "plain"; }
  }
  const pinText = $derived(mode === "looking" ? "Finding where you are…"
    : mode === "found" && store ? `${store.name} · ${anything(store)}`
    : mode === "unsure" ? "A few places are close by" : "");
</script>

<!-- Which card?, as the shell's sheet draws it: what to ask (a category, an amount, the portal) and the answer, the best card
     first on its own panel with the rest under "Next best". With the store lookup on, the store you're in comes first
     (or the button that finds it, or the places close by), as the mock signed off in #751 lays it out. -->
{#snippet amountField()}
  <label class="flex flex-col gap-1 text-[13px] text-ink-2">Amount <span class="sr-only">(optional)</span>
    <span class="relative">
      <span class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-2" aria-hidden="true">$</span>
      <Input type="number" min="0" step="1" class="w-32 pl-6" bind:value={amount} {@attach commas} placeholder="optional" />
    </span>
  </label>
  {#if travel}
    <label class="inline-flex items-center gap-2 pb-2 text-[15px] text-ink"><input type="checkbox" class="size-4" bind:checked={portal} />I'll book through the issuer's travel portal</label>
  {/if}
{/snippet}

{#snippet picker()}
  <div class={cn("flex flex-wrap items-end gap-3", mode !== "plain" && "mt-3")} bind:this={pickerAt}>
    <label class="flex min-w-56 flex-1 flex-col gap-1 text-[13px] text-ink-2">A purchase in
      <CategorySelect bind:value={category} onchange={picked} blank="Anything (base rates)" label="Category of the purchase" exclude={(x) => !!x.is_transfer || !!x.is_income} />
    </label>
    {@render amountField()}
  </div>
{/snippet}

<!-- The places close by: each one picks that store (ranked for its category), and the last row goes back to the picker. -->
{#snippet spots(heading: string, list: Spot[])}
  <p id="{uid}-places" class="mt-4 mb-1 text-[13px] font-semibold text-ink-2">{heading}</p>
  <ul class="divide-y divide-border" aria-labelledby="{uid}-places">
    {#each list as s (s.name)}
      <li><Row icon={placeIcon(s.kind)} title={`${s.name} · ${anything(s)}`} chevron onclick={() => choose(s)} /></li>
    {/each}
    <li><Row icon={List} title="Pick a category instead" chevron onclick={plain} /></li>
  </ul>
{/snippet}

{#snippet ranking()}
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
      {#each ranked.slice(0, 3) as c, i (c.id)}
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
{/snippet}

{#if mode === "offer"}
  <div class="rounded-[14px] bg-card p-3">
    <div class="flex items-start gap-3">
      <span class="grid size-[34px] shrink-0 place-items-center rounded-[10px] bg-link/16 text-link"><MapPin class="size-[18px]" aria-hidden="true" /></span>
      <div class="min-w-0 flex-1">
        <p class="text-[15px] leading-5 font-semibold text-ink">Find the store I’m in</p>
        <p class="text-[13px] leading-[18px] text-ink-2">Uses your location once each time you open this. It isn’t saved.</p>
      </div>
    </div>
    <Button class="mt-3 w-full" onclick={() => look(true)}>Use my location</Button>
  </div>
{:else if mode === "none" || mode === "nowhere"}
  <p class="flex items-center justify-between gap-2 text-[13px] leading-[18px] text-ink-2" role="status">
    {mode === "none" ? "No store found nearby." : "Couldn’t get your location."}
    <Button variant="link" size="sm" class="h-auto px-1" onclick={() => look(true)}>Try again</Button>
  </p>
{:else if mode === "busy"}
  <p class="text-[13px] leading-[18px] text-ink-2" role="status">Too many lookups this hour. Try again later.</p>
{/if}
{#if pinText}
  <p bind:this={pin} tabindex="-1" role="status" class={cn("flex min-h-6 items-center gap-2 text-[13px] leading-[18px] text-ink-2 outline-none",
    mode === "looking" && "lookup-pulse")}>
    <MapPin class="size-3.5 shrink-0" aria-hidden="true" /><span class="min-w-0">{pinText}</span>
  </p>
{/if}
{#if mode === "found"}
  {@render ranking()}
  <div class="mt-4 flex flex-wrap items-end gap-3">{@render amountField()}</div>
  {@render spots("Wrong store?", places.filter((s) => s.name !== store?.name))}
{:else}
  {#if mode === "unsure"}{@render spots("Where are you?", places)}{/if}
  {@render picker()}
  {@render ranking()}
{/if}

<style>
  /* "Finding where you are…" pulses gently while it looks, and holds still where reduced motion is asked for. Its own class,
     not Tailwind's animate-pulse, which make verify reads as a loading placeholder: verify's STILL stops it for a capture. */
  .lookup-pulse { animation: lookup-pulse 1.4s ease-in-out infinite; }
  @keyframes lookup-pulse { 50% { opacity: 0.35; } }
  @media (prefers-reduced-motion: reduce) { .lookup-pulse { animation: none; } }
</style>
