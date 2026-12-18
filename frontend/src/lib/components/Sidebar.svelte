<script lang="ts">
  import { app, route } from "$lib/app.svelte";
  import { MAIN_NAV, TOOLS_NAV, currentPage, signOut, signedInUser, syncDot, syncStatus, type NavGroup, type NavItem } from "$lib/nav.svelte";
  import { tablet } from "$lib/rail.svelte";
  import SyncButton from "$lib/components/SyncButton.svelte";
  import * as Sheet from "$lib/components/ui/sheet";
  import { cn } from "$lib/utils";
  import LogOut from "@lucide/svelte/icons/log-out";
  import Menu from "@lucide/svelte/icons/menu";

  const current = $derived(currentPage());
  const s = $derived(app.state);
  const user = $derived(signedInUser(s));
  const userName = $derived(user ? user.name || user.email || "Signed in" : "");
  const initials = $derived(userName.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join(""));
  const sync = $derived(syncStatus(s));

  // On a tablet (lib/rail.svelte.ts) the sidebar is a 72px rail of icons and Menu opens a sheet with the full labels, the account and
  // sync details and sign-out. The sheet closes on going to a page, and when the screen stops being a tablet's.
  let menu = $state(false);
  $effect(() => { void route.page; void route.sub; menu = false; });
  $effect(() => { if (!tablet.rail) menu = false; });

  // In the rail a link's label is its tooltip: out of view until hover or keyboard focus, but still its accessible name.
  const tip = "rail:pointer-events-none rail:absolute rail:left-full rail:z-30 rail:ml-3 rail:rounded-md rail:border rail:border-border rail:bg-popover rail:px-2 rail:py-1 rail:text-xs rail:font-medium rail:whitespace-nowrap rail:text-popover-foreground rail:opacity-0 rail:shadow-md rail:transition-opacity rail:group-hover/nav:opacity-100 rail:group-focus-visible/nav:opacity-100";
</script>

{#snippet link(item: NavItem, badge?: number)}
  {@const here = current === item.page}
  <a href={`#${item.page}`} aria-current={here ? "page" : undefined}
    class={cn("group/nav relative flex min-h-10 shrink-0 items-center gap-3 rounded-[10px] px-2.5 text-sm font-medium text-ink-2 transition-colors hover:bg-card-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-link focus-visible:outline-none",
      "rail:size-11 rail:min-h-0 rail:justify-center rail:px-0",
      here && "bg-card-2 text-ink rail:before:absolute rail:before:-left-2 rail:before:h-5 rail:before:w-1 rail:before:rounded-r-full rail:before:bg-link")}>
    <item.icon class={cn("size-[18px] rail:size-5", here && "text-link")} aria-hidden="true" />
    <span class={tip}>{item.label}</span>
    {#if badge}<span class="ml-auto text-xs text-ink-3 tabular-nums rail:absolute rail:top-0 rail:right-0 rail:ml-0 rail:h-4 rail:min-w-4 rail:rounded-full rail:bg-primary rail:px-1 rail:text-center rail:text-[10px] rail:leading-4 rail:font-semibold rail:text-primary-foreground">{badge}<span class="sr-only">{" to review"}</span></span>{/if}
  </a>
{/snippet}

<!-- A group's small muted label. The rail has no room for it (its divider still marks the split), but the Menu sheet does. -->
{#snippet groupLabel(g: NavGroup, inRail: boolean)}
  <p class={cn("px-2.5 pt-4 pb-1.5 text-xs text-ink-3", !inRail && "rail:hidden")}>{g.label}</p>
{/snippet}

<!-- A page in the Menu sheet, with its full label. -->
{#snippet menuLink(item: NavItem, badge?: number)}
  <a href={`#${item.page}`} aria-current={current === item.page ? "page" : undefined} onclick={() => (menu = false)}
    class={cn("flex h-10 items-center gap-2.5 rounded-md px-2 text-sm hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", current === item.page && "bg-accent font-medium")}>
    <item.icon class="size-4" aria-hidden="true" />
    <span>{item.label}</span>
    {#if badge}<span class="ml-auto text-xs text-ink-3 tabular-nums">{badge}<span class="sr-only">{" to review"}</span></span>{/if}
  </a>
{/snippet}

<!-- Who's signed in, the sync status and its button, and sign-out: the sidebar's foot, and the Menu sheet's on a tablet. -->
{#snippet account()}
  {#if user}
    <div class="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-medium">{initials}</div>
  {/if}
  <div class="flex min-w-0 flex-1 flex-col">
    {#if user}<span class="truncate text-sm font-medium" title={user.email ?? ""}>{userName}</span>{/if}
    <!-- A problem links to Accounts › Connections, with the bank's message on a line of its own (not only on hover). -->
    <div class="flex min-w-0 flex-col text-[13px] text-ink-3" title={sync.title} role="status">
      {#if sync.href}
        <a href={sync.href} onclick={() => (menu = false)} class={cn("flex items-center gap-1.5 underline-offset-4 hover:underline", sync.tone === "warn" ? "text-warning" : "text-destructive")}>
          <span class={cn("size-[7px] shrink-0 rounded-full", syncDot(sync.tone))}></span>{sync.text}
        </a>
      {:else}
        <span class="flex items-center gap-2"><span class={cn("size-[7px] shrink-0 rounded-full", syncDot(sync.tone))}></span>{sync.text}</span>
      {/if}
      {#if sync.detail}<span class="truncate pl-3">{sync.detail}</span>{/if}
    </div>
  </div>
  <SyncButton />
  {#if user}
    <a href="/auth/logout" onclick={signOut} title="Sign out" aria-label="Sign out" class="text-muted-foreground hover:text-foreground">
      <LogOut class="size-4" />
    </a>
  {/if}
{/snippet}

<!-- On a phone (see lib/phone.svelte.ts), MobileNav (a tab bar at the bottom) takes the sidebar's place. From 768 to 1023 px this is
     a 72px rail; from 1024 px up the full sidebar. The rail sits above the page and its top bar (z-30), so a link's tooltip isn't
     hidden behind them. -->
<aside class="sticky top-0 hidden h-dvh w-[232px] shrink-0 flex-col gap-0.5 border-r border-border bg-sidebar px-2.5 py-4 desktop:flex rail:z-40 rail:w-[72px] rail:items-center rail:px-2">
  <a href="#dashboard" title={s?.version ? `Runway ${s.version}` : undefined}
    class="group/nav relative mb-1 flex items-center gap-2.5 rounded-md px-2.5 pt-1.5 pb-[18px] text-base font-semibold text-ink focus-visible:ring-2 focus-visible:ring-link focus-visible:outline-none rail:mb-3 rail:size-11 rail:justify-center rail:p-0">
    <img src="/logo.svg" alt="" width="26" height="26" /><span class="rail:hidden">Runway</span><span class={cn(tip, "wide:hidden")}>Runway</span>
  </a>
  <nav class="flex flex-col gap-0.5 rail:items-center" aria-label="Main">
    {#each MAIN_NAV.items as item (item.page)}{@render link(item, item.page === "transactions" ? s?.review_count : undefined)}{/each}
    <div class="mx-0 my-2 hidden h-px w-8 bg-border rail:block" role="presentation"></div>
    {@render groupLabel(TOOLS_NAV, false)}
    {#each TOOLS_NAV.items as item (item.page)}{@render link(item)}{/each}
  </nav>
  <div class="flex-1"></div>
  <div class="flex items-center gap-2.5 p-2.5 rail:hidden">
    {@render account()}
  </div>
  <Sheet.Root bind:open={menu}>
    <Sheet.Trigger aria-label={sync.href ? `Menu, ${sync.text}` : "Menu"}
      class="group/nav relative mt-1 hidden size-11 cursor-pointer items-center justify-center rounded-md text-sidebar-foreground transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none rail:flex">
      <Menu class="size-5" aria-hidden="true" />
      <!-- A sync problem shows on the rail too, so it's seen without opening the menu. -->
      {#if sync.href}<span class={cn("absolute top-1.5 right-1.5 size-2 rounded-full ring-2 ring-sidebar", syncDot(sync.tone))} data-testid="sync-dot"></span>{/if}
      <span class={tip} aria-hidden="true">Menu</span>
    </Sheet.Trigger>
    <Sheet.Content side="left" class="md:w-80">
      <Sheet.Header>
        <Sheet.Title class="flex items-center gap-2.5"><img src="/logo.svg" alt="" width="24" height="24" />Runway
          {#if s?.version}<span class="text-xs font-normal text-muted-foreground">{s.version}</span>{/if}</Sheet.Title>
        <Sheet.Description class="sr-only">All pages, your account and the sync status.</Sheet.Description>
      </Sheet.Header>
      <nav class="flex flex-col gap-1 px-4" aria-label="All pages">
        {#each MAIN_NAV.items as item (item.page)}
          {@render menuLink(item, item.page === "transactions" ? s?.review_count : undefined)}
        {/each}
        {@render groupLabel(TOOLS_NAV, true)}
        {#each TOOLS_NAV.items as item (item.page)}{@render menuLink(item)}{/each}
      </nav>
      <div class="mt-auto flex items-center gap-2.5 border-t border-border p-4">
        {@render account()}
      </div>
    </Sheet.Content>
  </Sheet.Root>
</aside>
