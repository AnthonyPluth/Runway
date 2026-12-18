<script lang="ts">
  import { tick, untrack } from "svelte";
  import { app, refreshState, route } from "$lib/app.svelte";
  import { MORE_NAV, PHONE_TABS, currentPage, signOut, signedInUser, syncDot, syncStatus } from "$lib/nav.svelte";
  import { countLabel } from "$lib/components/overview/attention";
  import { currentCount, loadAttention, openSheet, shell } from "$lib/components/shell/shell.svelte";
  import * as Sheet from "$lib/components/ui/sheet";
  import SyncButton from "$lib/components/SyncButton.svelte";
  import { cn } from "$lib/utils";
  import Bell from "@lucide/svelte/icons/bell";
  import Ellipsis from "@lucide/svelte/icons/ellipsis";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";

  // On a phone (lib/phone.svelte.ts): a tab bar docked to the bottom edge with Dashboard, Accounts, Transactions and
  // Cash Flow, and More for the rest (a sheet from the bottom: Needs attention with its count, the other pages, the sync
  // line with Sync now). Hidden on a computer, where the sidebar shows instead.
  // The shared sheet turns into a right-hand panel from 768px (md:). A phone turned sideways is wider than that but still a phone
  // (app.css `desktop:`), and this sheet only shows there, so keep the bottom sheet at every width.
  const SHEET = "gap-0 px-0 pt-2 pb-[calc(env(safe-area-inset-bottom)+1.5rem)] md:top-auto md:bottom-0 md:inset-x-0 md:h-auto md:max-h-[90dvh] md:w-auto md:max-w-none md:rounded-t-2xl md:rounded-b-none md:border-t md:border-l-0 md:pb-[calc(env(safe-area-inset-bottom)+1.5rem)] md:data-[state=open]:slide-in-from-bottom md:data-[state=open]:slide-in-from-right-0 md:data-[state=closed]:slide-out-to-bottom md:data-[state=closed]:slide-out-to-right-0";

  const current = $derived(currentPage());
  const s = $derived(app.state);
  const user = $derived(signedInUser(s));
  const sync = $derived(syncStatus(s));
  const count = $derived(currentCount());
  const inMore = $derived(MORE_NAV.some((x) => x.page === current));
  let open = $state(false);
  let moreBtn = $state<HTMLButtonElement | null>(null);
  // Set when a route change (or Needs attention, which opens a sheet of its own) closes the sheet: focus then goes there, not back onto More.
  let leaving = false;
  // The overdue count on Recurring is as old as the last state: bring it up to date each time the sheet opens.
  // What needs attention, for its row, too (asked once for each version of the data).
  $effect(() => { if (open) untrack(() => { refreshState(true).catch((err) => console.error(err)); loadAttention(); }); });
  // Going to a page closes the sheet.
  $effect(() => { void route.page; untrack(() => { if (open) leaving = true; open = false; }); });
  // Needs attention closes More and opens its own sheet, which gives focus back to More when it closes.
  function toAttention() { leaving = true; open = false; openSheet("attention", moreBtn); }
  const tile = "flex size-[34px] shrink-0 items-center justify-center rounded-[10px] bg-card-2";
  const row = "flex min-h-[60px] items-center gap-3 px-5 py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-link focus-visible:ring-inset";
</script>

<Sheet.Root bind:open>
  <Sheet.Content class={SHEET} aria-describedby={undefined}
    onCloseAutoFocus={(e) => { e.preventDefault(); const skip = leaving; leaving = false; if (!skip) tick().then(() => moreBtn?.focus()); }}>
    <div class="flex min-h-12 items-center pr-14 pl-5">
      <Sheet.Title class="text-[17px] font-semibold text-ink">More</Sheet.Title>
    </div>
    <button type="button" class={cn(row, "w-full cursor-pointer text-left")} aria-haspopup="dialog" onclick={toAttention}
      aria-label={count ? `Needs attention, ${countLabel(count)}` : "Needs attention"}>
      <span class={cn(tile, "text-warning")} aria-hidden="true"><Bell class="size-[18px]" /></span>
      <span class="min-w-0 flex-1 text-[15px] font-medium text-ink">Needs attention</span>
      {#if count !== null}
        <span class="inline-flex h-[30px] items-center gap-1.5 rounded-full bg-card-2 px-2.5 text-[13px] font-medium text-ink tabular-nums" aria-hidden="true">
          <span class={cn("size-[7px] rounded-full", count ? "bg-warning" : "bg-ink-3")}></span>{count}
        </span>
      {/if}
    </button>
    <!-- One column upright; a phone on its side is short, so the rows go in two. -->
    <nav class="landscape:grid landscape:grid-cols-2" aria-label="More pages">
      {#each MORE_NAV as item (item.page)}
        {@const here = current === item.page}
        <a href={`#${item.page}`} aria-current={here ? "page" : undefined} class={cn(row, "border-t border-border")}>
          <span class={cn(tile, here ? "text-link" : "text-ink-2")} aria-hidden="true"><item.icon class="size-[18px]" /></span>
          <span class="flex min-w-0 flex-1 flex-col">
            <span class={cn("text-[15px] text-ink", here && "font-medium")}>{item.label}</span>
            {#if item.sub}<span class="truncate text-[13px] leading-[18px] text-ink-2">{item.sub}</span>{/if}
          </span>
          {#if item.page === "recurring" && s?.recurring_missed}<span class="shrink-0 text-[13px] text-warning">{s.recurring_missed} overdue</span>{/if}
          <ChevronRight class="size-4 shrink-0 text-ink-3" aria-hidden="true" />
        </a>
      {/each}
    </nav>
    <div class="flex flex-col px-5 pt-3.5">
      <div class="flex min-w-0 flex-wrap items-center gap-x-1.5 text-[13px] text-ink-2" role="status" title={sync.title}>
        {#if sync.href}
          <a href={sync.href} class={cn("flex min-h-11 items-center underline underline-offset-4", sync.tone === "warn" ? "text-warning" : "text-destructive")}>{sync.text}</a>
        {:else}
          <span>{sync.text}</span>
        {/if}
        {#if s?.connected}<span aria-hidden="true">·</span>{/if}
        <SyncButton link />
      </div>
      {#if sync.detail}<span class="text-[13px] text-ink-3">{sync.detail}</span>{/if}
    </div>
    {#if user || s?.version}
      <div class="flex min-h-11 items-center justify-between gap-4 px-5 text-[13px] text-ink-3">
        {#if user}<a href="/auth/logout" onclick={signOut} class="flex min-h-11 min-w-0 items-center">Sign out {user.email ?? ""}</a>{:else}<span></span>{/if}
        {#if s?.version}<span class="shrink-0">Runway {s.version}</span>{/if}
      </div>
    {/if}
  </Sheet.Content>
</Sheet.Root>

<!-- Docked to the bottom edge, over the page at 96% of the background, with a hairline along its top; the tabs are 48px
     tall, and below them the home indicator's inset (at least 6px). Its top is `--tabbar-h` above the screen's bottom
     (app.css: 1px + 6px + 48px + the inset); the page's bottom padding, the toasts and a sticky form footer all follow it.
     The current tab's icon sits on a blue tint, in blue, and its label is white; the others are ink-3. -->
<nav aria-label="Main" {...(open || shell.open ? { inert: true } : {})} class="fixed inset-x-0 bottom-0 z-50 border-t border-border bg-background/96 px-1.5 pt-1.5 pb-[max(6px,env(safe-area-inset-bottom))] desktop:hidden">
  <div class="grid grid-cols-5">
    {#each PHONE_TABS as item (item.page)}
      {@const on = current === item.page && !open}
      <a href={`#${item.page}`} aria-current={on ? "page" : undefined}
        class={cn("flex min-h-12 min-w-0 flex-col items-center justify-center gap-[3px] text-center text-[11px] leading-[14px] font-medium outline-none focus-visible:ring-2 focus-visible:ring-link", on ? "text-ink" : "text-ink-3")}>
        <span class={cn("rounded-[14px] px-3.5 py-[3px]", on && "bg-link/16 text-link")}><item.icon class="size-[22px]" aria-hidden="true" /></span>
        <span class="max-w-full truncate">{item.label}</span>
      </a>
    {/each}
    <button type="button" bind:this={moreBtn} aria-expanded={open} aria-haspopup="dialog" onclick={() => (open = !open)}
      class={cn("flex min-h-12 min-w-0 cursor-pointer flex-col items-center justify-center gap-[3px] text-[11px] leading-[14px] font-medium outline-none focus-visible:ring-2 focus-visible:ring-link", open || inMore ? "text-ink" : "text-ink-3")}>
      <span class={cn("relative rounded-[14px] px-3.5 py-[3px]", (open || inMore) && "bg-link/16 text-link")}><Ellipsis class="size-[22px]" aria-hidden="true" />
        <!-- A sync problem shows here too, so it's seen without opening the sheet. -->
        {#if sync.href}<span class={cn("absolute top-0.5 right-2.5 size-2 rounded-full ring-2 ring-background", syncDot(sync.tone))} data-testid="sync-dot"></span>{/if}
      </span>More{#if sync.href}<span class="sr-only">{`, ${sync.text}`}</span>{/if}
    </button>
  </div>
</nav>
