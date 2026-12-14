<script lang="ts">
  import { act } from "$lib/act";
  import { api } from "$lib/api";
  import { app, overviewMemory } from "$lib/app.svelte";
  import { Button } from "$lib/components/ui/button";
  import { overviewFor, takeEarlyOverview } from "$lib/prefetch";
  import type { Overview } from "$lib/types";
  import { undoable } from "$lib/undo";
  import { cn } from "$lib/utils";
  import X from "@lucide/svelte/icons/x";
  import { attentionCount, attentionRows, countLabel, DISMISSED_MAX, listed, SECTIONS, setupDone, type AttentionRow } from "./attention";
  import { setupReview } from "./forecastSheet.svelte";
  import SetupChecklist from "./SetupChecklist.svelte";
  import { dismissSetup } from "./setupDismiss";

  // Needs attention (#overview/attention), a page of its own: everything to look at in sections (attention.ts), each
  // row linking to where it's put right, and getting started in a list of its own, whose checklist opens here. A row is
  // put away like the Overview's alerts (overview_warnings_dismissed, with Undo) and can be brought back. The forecast
  // it reads is the Overview's, at the length last chosen there.
  const days = overviewMemory.horizon ?? app.state?.horizon_days ?? 90;
  let fc = $state.raw<Overview | null>(null);
  let error = $state<Error | null>(null);
  let dismissed = $state<string[]>([]);
  let early = takeEarlyOverview();   // the app's first draw may use the forecast asked for while the state loaded
  function load() {
    error = null;
    const reply = overviewFor(days, early);
    early = null;
    reply.then((d) => { fc = d; dismissed = d.dismissed_warnings ?? []; }, (e: Error) => { if (!fc) error = e; });
  }
  load();

  let more = $state(false);            // "Show N more"
  let showDismissed = $state(false);   // the rows put away, shown again so they can be brought back
  let checklist = $state(false);       // the setup row opens the getting-started checklist below its list
  const rows = $derived(fc ? attentionRows(fc, app.state, dismissed, new Date(), setupReview.open) : []);
  const count = $derived(attentionCount(rows));
  const heldCount = $derived(rows.filter((r) => r.held).length);
  const shown = $derived(listed(rows, { all: more || showDismissed, held: showDismissed }));
  const sections = $derived(SECTIONS.filter((s) => s !== "Setup")
    .map((name) => ({ name, rows: shown.rows.filter((r) => r.section === name) })).filter((s) => s.rows.length));
  const setupRow = $derived(shown.rows.find((r) => r.section === "Setup"));
  const setupFinished = $derived(!!app.state?.setup && setupDone(app.state.setup) === 4);

  // Put away by its message, so one worded differently later (a new problem) shows again. The oldest go first, so the
  // server's limit never turns it down; one that didn't save stays up, and says why.
  const remember = (list: string[]) => api("/api/settings", { method: "POST", body: { overview_warnings_dismissed: list } });
  // Each save replaces the whole list, so they run one at a time, each from the list the one before saved.
  let queue: Promise<unknown> = Promise.resolve();
  function serial<T>(job: () => Promise<T>): Promise<T> {
    const run = queue.then(job, job);
    queue = run.catch(() => { /* a failure is the caller's to show; the next job runs regardless */ });
    return run;
  }
  async function dismiss(key: string) {
    let evicted: string[] = [];   // Undo puts these back too
    const saved = await act(() => serial(async () => {
      const all = [...dismissed.filter((m) => m !== key), key];
      const next = all.slice(-DISMISSED_MAX);
      await remember(next);
      evicted = all.slice(0, all.length - next.length);
      dismissed = next;
    }));
    if (saved) undoable("Alert dismissed", () => restore(key, evicted));
  }
  function restore(key: string, evicted: string[] = []) {
    return serial(async () => {
      const next = [...evicted, ...dismissed.filter((m) => m !== key)];
      await remember(next);   // a failure throws, so Undo's toast (or act) says what went wrong
      dismissed = next;
    });
  }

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
    <a href={r.href} class={cn("flex h-full min-w-0 flex-1 flex-col justify-center pl-3 focus-visible:ring-inset", r.dismiss === null ? "pr-3" : "pr-1", ring)}>
      {@render lines(r.title, r.sub)}
    </a>
    {#if r.dismiss !== null && r.held}
      <button type="button" class={cn("mr-1 h-11 shrink-0 rounded-full px-3 text-[13px] font-medium text-primary", ring)} aria-label={`Show again ${r.title}`}
        onclick={() => act(() => restore(r.dismiss!))}>Show again</button>
    {:else if r.dismiss !== null}
      <button type="button" class={cn(iconButton, "mr-1")} aria-label={`Dismiss ${r.title}`} onclick={() => dismiss(r.dismiss!)}><X class="size-5" aria-hidden="true" /></button>
    {/if}
  </li>
{/snippet}

<div class="mx-auto max-w-2xl">
  <header class="-mr-2 flex items-center gap-2.5 pl-1">
    <h1 class="text-[20px] leading-7 font-semibold">Needs attention</h1>
    {#if fc && count}
      <span role="img" aria-label={countLabel(count)} class="inline-flex h-7 items-center gap-1.5 rounded-full bg-secondary px-2.5 text-[13px] font-medium tabular-nums">
        <span class="size-1.5 rounded-full bg-warning" aria-hidden="true"></span>{count}
      </span>
    {/if}
    <a href="#overview" aria-label="Close" class={cn(iconButton, "ml-auto")}><X class="size-5" aria-hidden="true" /></a>
  </header>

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
    {#if !sections.length && !setupRow}
      <p class="mt-5 px-1 text-[15px] text-muted-foreground">Nothing needs attention.</p>
    {/if}
    {#each sections as s (s.name)}
      <section>
        <h2 class="eyebrow mt-5 flex h-11 items-center px-1">{s.name}</h2>
        <ul class={cn(surface, "divide-y divide-border")}>
          {#each s.rows as r (r.key)}{@render row(r)}{/each}
        </ul>
      </section>
    {/each}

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
        <div class="mt-5"><SetupChecklist {fc} onretry={load} onfinish={() => { location.hash = "#overview"; }} open /></div>
      {/if}
    {/if}

    {#if shown.more || heldCount}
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
