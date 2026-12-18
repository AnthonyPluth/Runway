<script lang="ts">
  import { signInUrl } from "$lib/api";
  import { app, boot, route, whenBooted } from "$lib/app.svelte";
  import MobileNav from "$lib/components/MobileNav.svelte";
  import Sidebar from "$lib/components/Sidebar.svelte";
  import PhoneHeader from "$lib/components/shell/PhoneHeader.svelte";
  import ShellSheets from "$lib/components/shell/ShellSheets.svelte";
  import TopBar from "$lib/components/shell/TopBar.svelte";
  import { Button } from "$lib/components/ui/button";
  import * as Alert from "$lib/components/ui/alert";
  import * as Card from "$lib/components/ui/card";
  import { Toaster } from "$lib/components/ui/sonner";
  import type { Component } from "svelte";

  // Every page in pages/ is picked up here by name: pages/Budget.svelte is #budget. A page gets the route it was opened
  // at (`page`, e.g. "review" for Transactions' To review filter) and the part after the slash (`sub`). Each page's code
  // loads the first time you open it, so the app starts quickly; once loaded it's kept.
  type Page = Component<{ page: string; sub: string }>;
  const modules = import.meta.glob<{ default: Page }>("./pages/*.svelte");
  const LOADERS: Record<string, () => Promise<{ default: Page }>> = {};
  for (const [file, load] of Object.entries(modules)) {
    LOADERS[file.slice("./pages/".length, -".svelte".length).toLowerCase()] = load;
  }
  // Routes that open another page: To review is a tab of Transactions, and #setup is Settings. The redesign's routes open
  // today's pages until each gets its own (Accounts is Net worth, Cash Flow Reports, Cards & rewards Churning, Plan Net
  // worth's Retirement, Investments' Equity Net worth's Equity). The old routes (#overview, #networth,
  // ...) are redirected to these in lib/app.svelte.ts.
  const ALIASES: Record<string, string> = {
    review: "transactions", setup: "settings", accounts: "networth", cashflow: "reports", cards: "churning", plan: "networth",
  };
  /** The page file and the `sub` it's given for a route. */
  function pageFor(page: string, sub: string): [name: string, sub: string] {
    if (page === "plan") return ["networth", "retirement"];
    if (page === "investments" && sub.split("/")[0] === "equity") return ["networth", "equity"];
    const name = ALIASES[page] ?? page;
    return LOADERS[name] ? [name, sub] : ["dashboard", ""];   // anything else (a typo) opens the Dashboard
  }
  const loaded: Record<string, Page> = $state({});
  let loadError = $state("");
  const target = $derived(pageFor(route.page, route.sub));
  const current = $derived(target[0]);
  $effect(() => {
    const name = current;
    if (loaded[name]) return;
    loadError = "";
    LOADERS[name]().then((m) => { loaded[name] = m.default; })
      .catch((err) => { console.error(err); loadError = "This page couldn't be loaded. Check your connection and try again."; });
  });
  // Start fetching the other pages once the first one is up, so moving around later is instant. A failed preload says nothing:
  // it only saves time, and opening that page tries again (and says so, above, if it fails then).
  whenBooted(() => setTimeout(() => Object.values(LOADERS).forEach((load) => load().catch(() => { /* a failed preload says nothing: see above */ })), 1500));
</script>

<!-- On a phone in the installed app the page runs under the status bar (viewport-fit=cover): a solid strip keeps what scrolls
     by from showing through behind the clock, and the page starts below it, with a little room (main's top padding, --page-top in app.css). -->
<div aria-hidden="true" class="fixed inset-x-0 top-0 z-40 h-[env(safe-area-inset-top)] bg-background desktop:hidden"></div>

<div class="flex min-h-dvh flex-col desktop:flex-row">
  <Sidebar />
  <div class="flex min-w-0 flex-1 flex-col">
  <TopBar />
  <main class="min-w-0 flex-1 p-4 pt-[var(--page-top)] pb-[calc(var(--tabbar-h)+2rem)] desktop:p-6 wide:p-8">
    <div class="mx-auto max-w-7xl">
      <PhoneHeader />
      {#if app.sessionExpired}
        <!-- Above the page, which stays drawn underneath, so an open edit isn't lost; signing in is up to you. -->
        <Alert.Root class="sticky top-[calc(env(safe-area-inset-top)+0.5rem)] z-30 mb-4 flex flex-wrap items-center justify-between gap-3 shadow-lg">
          <Alert.Description>Your session expired. Sign in again — what you’re editing stays on this page until you do.</Alert.Description>
          <Button size="sm" onclick={() => { location.href = signInUrl(); }}>Sign in</Button>
        </Alert.Root>
      {/if}
      {#if app.bootError && !app.state}
        <Card.Root class="mx-auto mt-10 max-w-md">
          <Card.Header>
            <Card.Title>Can't reach Runway</Card.Title>
            <Card.Description>{app.bootError}</Card.Description>
          </Card.Header>
          <Card.Content><Button variant="outline" onclick={boot}>Try again</Button></Card.Content>
        </Card.Root>
      {:else if loadError && !loaded[current]}
        <Card.Root class="mx-auto mt-10 max-w-md">
          <Card.Header><Card.Title>Couldn't open this page</Card.Title><Card.Description>{loadError}</Card.Description></Card.Header>
          <Card.Content><Button variant="outline" onclick={() => location.reload()}>Try again</Button></Card.Content>
        </Card.Root>
      {:else if app.state && loaded[current]}
        <!-- Cards & rewards' tabs (cards, benefits, bank bonuses) are one page's views of the same data, so they aren't redrawn;
             nor is Transactions when a transaction's details open (#transactions/<id>): the list stays as it was under them. -->
        {#key `${route.page}/${["cards", "transactions", "review"].includes(route.page) ? "" : route.sub}/${app.version}`}
          {@const Page = loaded[current]}
          <Page page={route.page} sub={target[1]} />
        {/key}
      {:else}
        <div class="space-y-4" aria-busy="true" aria-label="Loading">
          <div class="h-9 w-48 animate-pulse motion-reduce:animate-none rounded-md bg-muted"></div>
          <div class="grid gap-4 md:grid-cols-3">{#each [0, 1, 2] as i (i)}<div class="h-28 animate-pulse motion-reduce:animate-none rounded-xl bg-muted"></div>{/each}</div>
          <div class="h-72 animate-pulse motion-reduce:animate-none rounded-xl bg-muted"></div>
        </div>
      {/if}
    </div>
  </main>
  </div>
</div>
<MobileNav />
<ShellSheets />
<Toaster />
