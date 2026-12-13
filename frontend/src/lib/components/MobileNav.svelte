<script lang="ts">
  import { tick, untrack } from "svelte";
  import { app, refreshState, route } from "$lib/app.svelte";
  import { MAIN_NAV, MONEY_NAV, currentPage, signOut, signedInUser, syncDot, syncStatus, type NavItem } from "$lib/nav.svelte";
  import * as Sheet from "$lib/components/ui/sheet";
  import SyncButton from "$lib/components/SyncButton.svelte";
  import { cn } from "$lib/utils";
  import Ellipsis from "@lucide/svelte/icons/ellipsis";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Settings from "@lucide/svelte/icons/settings";

  // On a phone (lib/phone.svelte.ts): a tab bar docked to the bottom edge with the four pages you use most, and More for
  // the rest (which opens a sheet from the bottom). Hidden on a computer, where the sidebar shows instead. Recurring and
  // Reports are in the sidebar's Day to day group but go in More here: more tabs wouldn't fit a phone's width.
  // The shared sheet turns into a right-hand panel from 768px (md:). A phone turned sideways is wider than that but still a phone
  // (app.css `desktop:`), and this sheet only shows there, so keep the bottom sheet at every width.
  const SHEET = "gap-0 px-4 pt-3 pb-[calc(env(safe-area-inset-bottom)+1rem)] md:top-auto md:bottom-0 md:inset-x-0 md:h-auto md:max-h-[90dvh] md:w-auto md:max-w-none md:rounded-t-2xl md:rounded-b-none md:border-t md:border-l-0 md:pb-[calc(env(safe-area-inset-bottom)+1rem)] md:data-[state=open]:slide-in-from-bottom md:data-[state=open]:slide-in-from-right-0 md:data-[state=closed]:slide-out-to-bottom md:data-[state=closed]:slide-out-to-right-0";
  // The colour of an inactive tab's label and icon: `--nav-inactive` (app.css), the one place its value is set.
  const INACTIVE = "text-[var(--nav-inactive)]";
  const ALL = [...MAIN_NAV.items, ...MONEY_NAV.items];
  const TAB_PAGES = ["overview", "transactions", "budget", "investments"];
  const TABS = TAB_PAGES.map((p) => ALL.find((x) => x.page === p)!);
  const MORE: NavItem[] = [...ALL.filter((x) => !TAB_PAGES.includes(x.page)), { page: "setup", label: "Settings", icon: Settings }];

  const current = $derived(currentPage());
  const s = $derived(app.state);
  const user = $derived(signedInUser(s));
  const sync = $derived(syncStatus(s));
  const inMore = $derived(MORE.some((x) => x.page === current));
  let open = $state(false);
  let moreBtn = $state<HTMLButtonElement | null>(null);
  // Set when a route change closes the sheet: focus then follows the new page, not back onto More.
  let leaving = false;
  // The overdue count on Recurring is as old as the last state: bring it up to date each time the sheet opens.
  $effect(() => { if (open) untrack(() => { refreshState(true).catch((err) => console.error(err)); }); });
  // Going to a page closes the sheet.
  $effect(() => { void route.page; untrack(() => { if (open) leaving = true; open = false; }); });
</script>

<Sheet.Root bind:open>
  <Sheet.Content class={SHEET} aria-describedby={undefined}
    onCloseAutoFocus={(e) => { e.preventDefault(); const skip = leaving; leaving = false; if (!skip) tick().then(() => moreBtn?.focus()); }}>
    <div class="mb-2 flex min-h-11 items-center pr-12">
      <Sheet.Title class="text-[17px] font-semibold">More</Sheet.Title>
    </div>
    <!-- One column upright; a phone on its side is short, so the rows go in two. -->
    <nav class="landscape:grid landscape:grid-cols-2 landscape:gap-x-6" aria-label="More pages">
      {#each MORE as item (item.page)}
        {@const here = current === item.page}
        <a href={`#${item.page}`} aria-current={here ? "page" : undefined} class="flex min-h-14 items-center gap-3 border-t border-border">
          <item.icon class={cn("size-[22px] shrink-0", here ? "text-foreground" : "text-muted-foreground")} aria-hidden="true" />
          <span class={cn("min-w-0 flex-1 text-base text-foreground", here && "font-medium")}>{item.label}</span>
          {#if item.page === "recurring" && s?.recurring_missed}<span class="shrink-0 text-[13px] text-warning">{s.recurring_missed} overdue</span>{/if}
          <ChevronRight class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        </a>
      {/each}
    </nav>
    <div class="mt-4 flex items-center gap-3">
      <div class="flex min-w-0 flex-1 flex-col" role="status" title={sync.title}>
        <div class="flex items-center gap-3">
          <span class="flex size-[22px] shrink-0 items-center justify-center"><span class={cn("size-2 rounded-full", syncDot(sync.tone))}></span></span>
          {#if sync.href}
            <a href={sync.href} class={cn("flex min-h-11 items-center text-sm underline underline-offset-4", sync.tone === "warn" ? "text-warning" : "text-destructive")}>{sync.text}</a>
          {:else}
            <span class="text-sm text-foreground">{sync.text}</span>
          {/if}
        </div>
        {#if sync.detail}<span class="pl-[34px] text-[13px] text-muted-foreground">{sync.detail}</span>{/if}
      </div>
      <SyncButton labelled />
    </div>
    {#if user || s?.version}
      <div class="flex min-h-11 items-center justify-between gap-4 text-[13px] text-muted-foreground">
        {#if user}<a href="/auth/logout" onclick={signOut} class="flex min-h-11 min-w-0 items-center">Sign out {user.email ?? ""}</a>{:else}<span></span>{/if}
        {#if s?.version}<span class="shrink-0">Runway {s.version}</span>{/if}
      </div>
    {/if}
  </Sheet.Content>
</Sheet.Root>

<!-- A floating pill, inset 12px from the screen's sides and lifted 12px (plus the safe-area inset, so the home indicator is
     below it) off the bottom, drawn as frosted glass: a solid popover surface where `backdrop-filter` isn't supported, and
     where it is the popover surface at 60% over a 28px blur that also saturates what scrolls behind it, so text behind the pill is soft and
     doesn't read as words. No outline (the
     border is transparent, kept so the width doesn't change), a faint highlight along the top edge and a soft drop shadow.
     The tabs are 48px tall (56px less the 4px padding each side). The bar's top is `--tabbar-h` above the screen's bottom
     (app.css: 1px border twice + 56px + 12px + the inset: 70px with no inset, 104px with an iPhone's 34px); the page's bottom
     padding, the toasts and a sticky form footer all follow it. The inactive labels are `--nav-inactive` (#b9bec7 in app.css), lighter than muted-foreground, so they stay at 4.5:1 or better over the glass
     (measured: docs/src/content/docs/contributing/development.md, "The phone tab bar"). -->
<nav aria-label="Main" {...(open ? { inert: true } : {})} class="fixed inset-x-3 bottom-[calc(env(safe-area-inset-bottom)+0.75rem)] z-50 rounded-[22px] border border-transparent bg-popover shadow-[inset_0_1px_0_rgb(255_255_255/0.2),0_18px_40px_-16px_rgb(0_0_0/0.8)] supports-[backdrop-filter]:bg-popover/60 supports-[backdrop-filter]:backdrop-blur-[28px] supports-[backdrop-filter]:backdrop-saturate-200 desktop:hidden">
  <div class="grid h-[56px] grid-cols-5 items-stretch gap-0 p-1 min-[380px]:gap-0.5">
    {#each TABS as item (item.page)}
      {@const on = current === item.page && !open}
      <a href={`#${item.page}`} aria-current={on ? "page" : undefined} aria-label={item.short && !item.label.startsWith(item.short) ? item.label : undefined}
        class={cn("relative flex min-w-0 flex-col items-center justify-center gap-0.5 rounded-full text-[10px] tracking-tight min-[380px]:text-[11px] min-[380px]:tracking-normal", on ? "bg-foreground/12 text-foreground" : INACTIVE)}>
        <item.icon class={cn("size-5", on && "stroke-[2.25]")} aria-hidden="true" />
        <!-- The short label shows ("Invest"); the rest of the name is read, so the name still starts with what's on screen. -->
        <span class="max-w-full truncate">{#if item.short && item.label.startsWith(item.short)}{item.short}<span class="sr-only">{item.label.slice(item.short.length)}</span>{:else}{item.short ?? item.label}{/if}</span>
        {#if item.page === "transactions" && s?.review_count}
          <span class="absolute top-1 left-1/2 ml-2 min-w-4 rounded-full bg-primary px-1 text-center text-[10px] leading-4 font-semibold text-primary-foreground tabular-nums">{s.review_count > 99 ? "99+" : s.review_count}</span>
        {/if}
      </a>
    {/each}
    <button type="button" bind:this={moreBtn} aria-expanded={open} aria-haspopup="dialog" onclick={() => (open = !open)}
      class={cn("flex min-w-0 cursor-pointer flex-col items-center justify-center gap-0.5 rounded-full text-[10px] tracking-tight min-[380px]:text-[11px] min-[380px]:tracking-normal", open || inMore ? "bg-foreground/12 text-foreground" : INACTIVE)}>
      <span class="relative"><Ellipsis class="size-5" aria-hidden="true" />
        <!-- A sync problem shows here too, so it's seen without opening the sheet. -->
        {#if sync.href}<span class={cn("absolute -top-0.5 -right-1 size-2 rounded-full ring-2 ring-popover", syncDot(sync.tone))} data-testid="sync-dot"></span>{/if}
      </span>More{#if sync.href}<span class="sr-only">{`, ${sync.text}`}</span>{/if}
    </button>
  </div>
</nav>
