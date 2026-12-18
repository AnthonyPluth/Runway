<script lang="ts">
  import { act } from "$lib/act";
  import { app } from "$lib/app.svelte";
  import { attention, bringBack, currentRows, loadAttention, putAway } from "$lib/components/shell/shell.svelte";
  import { Button } from "$lib/components/ui/button";
  import { cn } from "$lib/utils";
  import X from "@lucide/svelte/icons/x";
  import { attentionCount, countLabel, listed, SECTIONS, setupDone, type AttentionRow } from "./attention";
  import SetupChecklist from "./SetupChecklist.svelte";
  import { dismissSetup } from "./setupDismiss";

  // Needs attention: everything to look at (attention.ts), each row linking to where it's put right, and getting
  // started in a list of its own, whose checklist opens here. A row is put away like the Dashboard's alerts
  // (overview_warnings_dismissed, with Undo) and can be brought back. What it lists is the shell's (shell.svelte.ts), the
  // same as the header's count. `sheet`: drawn in the shell's sheet (a phone) or drawer (a computer), whose title says
  // what it is: the open rows in one list, then the ones put away. Otherwise the page #dashboard/attention, in sections.
  let { sheet = false, onnavigate }: { sheet?: boolean; onnavigate?: () => void } = $props();
  loadAttention(true);   // fresh each time it opens; what was there stays up until the new answer arrives
  const fc = $derived(attention.fc);
  const error = $derived(attention.error);
  const busy = $derived(attention.loading);
  const load = () => loadAttention(true);

  let more = $state(false);            // "Show N more"
  let showDismissed = $state(false);   // the rows put away, shown again so they can be brought back
  let checklist = $state(false);       // the setup row opens the getting-started checklist below its list
  const rows = $derived(fc ? currentRows() : []);
  const count = $derived(attentionCount(rows));
  const heldRows = $derived(rows.filter((r) => r.held));
  const heldCount = $derived(heldRows.length);
  const shown = $derived(sheet ? { rows: rows.filter((r) => !r.held), more: 0 } : listed(rows, { all: more || showDismissed, held: showDismissed }));
  const sections = $derived(SECTIONS.filter((s) => s !== "Setup")
    .map((name) => ({ name, rows: shown.rows.filter((r) => r.section === name) })).filter((s) => s.rows.length));
  const setupRow = $derived(shown.rows.find((r) => r.section === "Setup"));
  const setupFinished = $derived(!!app.state?.setup && setupDone(app.state.setup) === 4);
  const dismiss = putAway;
  const restore = (key: string) => bringBack(key);

  const ring = "focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";
  const surface = "-mx-2 overflow-hidden rounded-2xl bg-card";
  const iconButton = cn("flex size-11 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:text-foreground", ring);
</script>

{#snippet lines(title: string, sub: string, subClass = "text-muted-foreground")}
  <span class="truncate text-[15px] leading-5">{title}</span>
  <span class={cn("truncate text-[13px] leading-[18px]", subClass)}>{sub}</span>
{/snippet}

{#snippet row(r: AttentionRow)}
  <li class={cn("flex h-[58px] items-center", r.held && "opacity-80")}>
    <a href={r.href} onclick={() => onnavigate?.()} class={cn("flex h-full min-w-0 flex-1 flex-col justify-center pl-3 focus-visible:ring-inset", r.dismiss === null ? "pr-3" : "pr-1", ring)}>
      {@render lines(r.title, r.sub)}
    </a>
    {#if r.dismiss !== null && r.held}
      {@const again = sheet ? "Bring back" : "Show again"}
      <button type="button" class={cn("mr-1 h-11 shrink-0 rounded-full px-3 text-[13px] font-medium text-primary", ring)} aria-label={`${again} ${r.title}`}
        onclick={() => act(() => restore(r.dismiss!))}>{again}</button>
    {:else if r.dismiss !== null}
      <button type="button" class={cn(iconButton, "mr-1")} aria-label={`Dismiss ${r.title}`} onclick={() => dismiss(r.dismiss!)}><X class="size-5" aria-hidden="true" /></button>
    {/if}
  </li>
{/snippet}

<div class={sheet ? "" : "mx-auto max-w-2xl"}>
  {#if !sheet}
  <header class="-mr-2 flex items-center gap-2.5 pl-1">
    <h1 class="text-[20px] leading-7 font-semibold">Needs attention</h1>
    {#if fc && count}
      <span role="img" aria-label={countLabel(count)} class="inline-flex h-7 items-center gap-1.5 rounded-full bg-secondary px-2.5 text-[13px] font-medium tabular-nums">
        <span class="size-1.5 rounded-full bg-warning" aria-hidden="true"></span>{count}
      </span>
    {/if}
    <a href="#dashboard" aria-label="Close" class={cn(iconButton, "ml-auto")}><X class="size-5" aria-hidden="true" /></a>
  </header>
  {/if}

  {#if error && !fc}
    <div class="mt-5 px-1">
      <p role="alert" class="text-[15px]">Couldn’t load what needs attention: {error.message}</p>
      <Button class="mt-3 h-11" variant="outline" onclick={load}>Try again</Button>
    </div>
  {:else if !fc}
    <ul class={cn(surface, "mt-5 divide-y divide-border")} aria-busy="true" aria-label="Loading">
      {#each [0, 1, 2] as i (i)}
        <li class="flex h-[58px] flex-col justify-center gap-2 pl-3">
          <div class="h-3.5 w-40 animate-pulse rounded bg-muted motion-reduce:animate-none"></div>
          <div class="h-3 w-56 animate-pulse rounded bg-muted motion-reduce:animate-none"></div>
        </li>
      {/each}
    </ul>
  {:else}
    {#if error}
      <!-- Loading it again failed: what's below is the earlier answer, so say so (the reason in the tooltip) and offer Try again. -->
      <div role="alert" title={error.message} class="mt-1 flex items-center gap-2 pl-1 text-[13px]">
        <span class="min-w-0 flex-1"><span class="font-medium text-warning">Couldn’t refresh</span> <span class="text-ink-3">· showing what was loaded before</span></span>
        <button type="button" class={cn("h-11 shrink-0 rounded-full px-3 font-medium text-primary disabled:opacity-60", ring)} disabled={busy} onclick={load}>
          {busy ? "Trying again…" : "Try again"}
        </button>
      </div>
    {/if}
    {#if !sections.length && !setupRow}
      <p class="mt-5 px-1 text-[15px] text-muted-foreground">Nothing needs attention.</p>
    {/if}
    {#if sheet}
      {@const open = shown.rows.filter((r) => r.section !== "Setup")}
      {#if open.length}
        <ul class={cn(surface, "mt-1 divide-y divide-border")} aria-label="Open">
          {#each open as r (r.key)}{@render row(r)}{/each}
        </ul>
      {/if}
    {:else}
      {#each sections as s (s.name)}
        <section>
          <h2 class="eyebrow mt-5 flex h-11 items-center px-1">{s.name}</h2>
          <ul class={cn(surface, "divide-y divide-border")}>
            {#each s.rows as r (r.key)}{@render row(r)}{/each}
          </ul>
        </section>
      {/each}
    {/if}

    {#if setupRow}
      <ul class={cn(surface, "mt-5")} aria-label="Getting started">
        <li class="flex h-[58px] items-center">
          <button type="button" class={cn("flex h-full min-w-0 flex-1 flex-col items-start justify-center pr-1 pl-3 text-left focus-visible:ring-inset", ring)}
            aria-expanded={checklist} aria-controls={checklist ? "setup-checklist" : undefined} onclick={() => (checklist = !checklist)}>
            {@render lines(setupRow.title, setupRow.sub, setupFinished ? "text-primary" : "text-muted-foreground")}
          </button>
          <button type="button" class={cn(iconButton, "mr-1")} aria-label={`Dismiss ${setupRow.title}`} onclick={dismissSetup}><X class="size-5" aria-hidden="true" /></button>
        </li>
      </ul>
      {#if checklist}
        <div class="mt-5"><SetupChecklist {fc} onretry={load} onfinish={() => { onnavigate?.(); location.hash = "#dashboard"; }} open /></div>
      {/if}
    {/if}

    {#if sheet}
      {#if heldCount}
        <section>
          <h2 class="mt-5 flex h-11 items-center px-1 text-[12px] font-medium text-ink-3">Put away</h2>
          <ul class={cn(surface, "divide-y divide-border")}>
            {#each heldRows as r (r.key)}{@render row(r)}{/each}
          </ul>
        </section>
      {/if}
    {:else if shown.more || heldCount}
      <ul class={cn(surface, "mt-5 divide-y divide-border")}>
        {#if shown.more}
          <li><button type="button" class={cn("h-[46px] w-full text-center text-[15px] text-primary focus-visible:ring-inset", ring)}
            onclick={() => (more = true)}>Show {shown.more} more</button></li>
        {/if}
        {#if heldCount}
          <li><button type="button" class={cn("h-[46px] w-full text-center text-[15px] text-primary focus-visible:ring-inset", ring)}
            aria-expanded={showDismissed} onclick={() => (showDismissed = !showDismissed)}>{showDismissed ? "Hide dismissed" : `Show ${heldCount} dismissed`}</button></li>
        {/if}
      </ul>
    {/if}
  {/if}
</div>
