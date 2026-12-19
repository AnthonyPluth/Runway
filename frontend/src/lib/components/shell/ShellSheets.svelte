<script lang="ts">
  import { untrack } from "svelte";
  import { loadAccounts, type LoadedAccount } from "$lib/accounts";
  import { actGet } from "$lib/act";
  import { app, reload, route } from "$lib/app.svelte";
  import BestCard from "$lib/components/churning/BestCard.svelte";
  import { BOTH } from "$lib/components/churning/churning";
  import AttentionPage from "$lib/components/overview/AttentionPage.svelte";
  import TxAdd from "$lib/components/transactions/TxAdd.svelte";
  import * as Sheet from "$lib/components/ui/sheet";
  import { attention, closeSheet, currentCount, returnFocus, shell, type ShellSheet } from "./shell.svelte";

  // The shell's sheets, opened from the header (lib/components/shell/TopBar.svelte, PhoneHeader.svelte) or More: Needs
  // attention, Which card? (the best-card finder, which Cards & rewards points to) and Add a transaction. Each is a bottom sheet
  // on a phone and a drawer on the right on a computer (the shared Sheet), traps focus, closes on Escape, and gives focus
  // back to the control that opened it. Going to a page closes it; focus then follows the page.
  let leaving = false;
  $effect(() => { void route.page; void route.sub; untrack(leave); });
  function leave() { if (shell.open) { leaving = true; closeSheet(); } }

  const setOpen = (name: ShellSheet, v: boolean) => { if (!v && shell.open === name) closeSheet(); };
  const onclose = (e: Event) => { const skip = leaving; leaving = false; returnFocus(e, skip); };

  const count = $derived(currentCount());

  // Add a transaction needs the accounts to choose from, asked for each time it opens.
  let accounts = $state<LoadedAccount[] | null>(null);
  $effect(() => {
    if (shell.open !== "add") return;
    untrack(() => { accounts = null; actGet(loadAccounts).then((a) => { if (shell.open === "add") accounts = a; if (!a) closeSheet(); }); });
  });

  const head = "flex min-h-12 items-center pt-1 pr-14 pl-5 desktop:pt-2";
  const title = "text-[17px] font-semibold text-ink";
</script>

<Sheet.Root bind:open={() => shell.open === "attention", (v) => setOpen("attention", v)}>
  <Sheet.Content class="gap-0 pb-[calc(env(safe-area-inset-bottom)+1.5rem)] md:w-[400px]" aria-describedby={undefined} onCloseAutoFocus={onclose}>
    <div class={head}>
      <Sheet.Title class={title}>Needs attention{count ? ` · ${count}` : ""}</Sheet.Title>
    </div>
    <div class="px-4">
      <AttentionPage sheet onnavigate={leave} />
    </div>
  </Sheet.Content>
</Sheet.Root>

<Sheet.Root bind:open={() => shell.open === "which", (v) => setOpen("which", v)}>
  <Sheet.Content class="gap-0 pb-[calc(env(safe-area-inset-bottom)+1.5rem)] md:w-[400px]" aria-describedby={undefined} onCloseAutoFocus={onclose}>
    <div class={head}>
      <Sheet.Title class={title}>Which card?</Sheet.Title>
    </div>
    <!-- BestCard's controls get a finger's 44px here on a phone. It ranks everyone's cards, so it names each card's owner once
         they belong to more than one person, and reads the date from the server's day (the forecast the shell loads). It
         offers to find the store you're in only while Settings has the store lookup on, with its key saved, and this page
         was served with it on (the page's Content-Security-Policy is what lets Apple's script in). -->
    <div class="px-4 pt-2 phone:[&_button]:min-h-11 phone:[&_input]:min-h-11">
      <BestCard person={BOTH} version={app.version} today={attention.fc?.today} lookup={!!app.state?.store_lookup && !!app.lookupServed} />
    </div>
  </Sheet.Content>
</Sheet.Root>

<Sheet.Root bind:open={() => shell.open === "add", (v) => setOpen("add", v)}>
  <Sheet.Content onCloseAutoFocus={onclose}>
    {#if accounts}
      <TxAdd {accounts} onchanged={reload} onclose={closeSheet} />
    {:else}
      <Sheet.Header><Sheet.Title>Add a transaction</Sheet.Title></Sheet.Header>
      <div class="mx-4 h-64 animate-pulse rounded-xl bg-muted motion-reduce:animate-none" aria-busy="true" aria-label="Loading"></div>
    {/if}
  </Sheet.Content>
</Sheet.Root>
