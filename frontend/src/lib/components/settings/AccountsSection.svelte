<script lang="ts">
  import { isBankKind, isCash, isPlaidStub, KIND_GROUPS } from "$lib/accounts";
  import { api } from "$lib/api";
  import { app, reload } from "$lib/app.svelte";
  import { Button } from "$lib/components/ui/button";
  import * as Card from "$lib/components/ui/card";
  import { plural } from "$lib/format";
  import { toast } from "svelte-sonner";
  import { accountName } from "$lib/types";
  import Plus from "@lucide/svelte/icons/plus";
  import { accountFocus } from "./accountFocus.svelte";
  import AccountRow from "./AccountRow.svelte";
  import { bankConnections, sortWarnings } from "./bankConnections";
  import ConnectionRow from "./ConnectionRow.svelte";
  import NewFromPlaid from "./NewFromPlaid.svelte";
  import RowsSkeleton from "./RowsSkeleton.svelte";
  import PlaidCard from "./PlaidCard.svelte";
  import { ignoredAccounts, undecidedAccounts } from "./plaidAccounts";
  import SimpleFinCard from "./SimpleFinCard.svelte";
  import type { DeletedAccount, PlaidStatus, SettingsAccount } from "./types";
  import { linkCls } from "./ui";
  import { act } from "$lib/act";

  // Accounts › Connections (Settings → Accounts until it moved): your bank connections and their accounts on one page. "Bank connections" has a row per
  // connection (a Plaid login, or a bank SimpleFIN brings in) that opens to the connection's own actions and its accounts,
  // each with everything it can change; "Connect a bank" at its foot opens SimpleFIN's and Plaid's setup (the setup token,
  // Plaid's keys). Accounts no connection brings in, and the hidden and deleted ones, are listed under "Other accounts";
  // the optional services (OptionalServices: the store imports, AI, ...) are in Settings → Services. The forecast account can be chosen here or on
  // Overview. Hiding or showing an account moves its row without loading the page again. The accounts are given
  // (`accounts`), or loaded (`load`): the page shows at once, and connecting a bank works even if they don't load.
  let { accounts: given, load }: { accounts?: SettingsAccount[]; load?: () => Promise<SettingsAccount[]> } = $props();
  let loaded = $state<SettingsAccount[] | null>(null);
  let accountsFailed = $state<Error | null>(null);
  // svelte-ignore state_referenced_locally
  load?.().then((r) => (loaded = r), (e) => (accountsFailed = e instanceof Error ? e : new Error(String(e))));
  const accounts = $derived(given ?? loaded ?? []);
  let hiddenNow = $state<Record<string, boolean>>({});
  const moved = (id: string, on: boolean) => { hiddenNow = { ...hiddenNow, [id]: on }; };
  const list = $derived(accounts.map((a) => (a.id in hiddenNow ? { ...a, hidden: hiddenNow[a.id] } : a)));

  const cash = $derived(list.filter((a) => isCash(a.kind)));
  const byName = $derived(Object.fromEntries(accounts.map((a) => [a.id, accountName(a)])));

  // Hidden accounts are tucked into a collapsed line, like the deleted ones below; a link to one of them opens it.
  const hiddenList = $derived(list.filter((a) => a.hidden));
  let showHidden = $state(false);
  const hiddenOpen = $derived(showHidden || hiddenList.some((a) => a.id === accountFocus.id));

  // Plaid's connections and accounts: its rows, the "New from Plaid" group and linking an account to one. Without
  // Plaid this is an empty list; if it doesn't load, the page says so where Plaid's connections would be.
  let plaid = $state<PlaidStatus | null>(null);
  let plaidFailed = $state(false);
  // The request Plaid's card in Connect a bank starts from too; once it reads the status again (keys saved), that one.
  let plaidReq = $state(api<PlaidStatus>("/api/plaid/status"));
  // svelte-ignore state_referenced_locally
  plaidReq.then((r) => (plaid = r), () => (plaidFailed = true));
  function plaidRead(s: PlaidStatus) { plaid = s; plaidFailed = false; plaidReq = Promise.resolve(s); }
  const waiting = $derived(undecidedAccounts(plaid));
  const mine = $derived(accounts.filter((a) => !isPlaidStub(a.id) && isBankKind(a.kind)));

  // Which connection an account belongs to depends on Plaid's status, so the rows wait for it: drawn before, an account
  // would show under another row (or Other accounts) first, and a link to it would open it there, then lose it.
  const ready = $derived((!!plaid || plaidFailed) && (!!given || !!loaded));
  const simplefin = $derived(!!app.state?.simplefin);
  const grouped = $derived(bankConnections(list, plaid, simplefin));
  // SimpleFIN's messages: each on the row of the bank it names; the rest, about SimpleFIN as a whole, under the rows.
  const sfWarnings = $derived(sortWarnings(app.state?.simplefin_warnings ?? [],
    grouped.connections.filter((c) => c.provider === "simplefin").map((c) => c.name)));
  const sfGeneral = $derived(sfWarnings.general);
  const groups = $derived(KIND_GROUPS.map(([title, kinds]) => ({ title, list: grouped.other.filter((a) => (kinds as readonly string[]).includes(a.kind)) }))
    .filter((g) => g.list.length));

  // The ways to connect a bank: open to start with until one is connected.
  let connecting = $state(!app.state?.connected);

  // Accounts you deleted, which syncs leave out until you restore one (runway/domain/deleted_accounts.py).
  let deleted = $state<DeletedAccount[]>([]);
  api<DeletedAccount[]>("/api/accounts/deleted").then((r) => (deleted = Array.isArray(r) ? r : []), () => {});
  let showDeleted = $state(false);
  let restoring = $state("");
  async function restore(d: DeletedAccount) {
    await act(async () => {
      await api(`/api/accounts/${encodeURIComponent(d.id)}/restore`, { method: "POST" });
      toast.success(`${d.name || "The account"} comes back with the next sync`);
      deleted = deleted.filter((x) => x.id !== d.id);   // off the list in place: it only returns with the next sync
    }, { busy: (on) => (restoring = on ? d.id : "") });
  }
</script>

{#snippet row(a: SettingsAccount)}<AccountRow {a} {cash} {byName} {plaid} {mine} onhidden={moved} />{/snippet}

<!-- Its choices include "Same as" one of your accounts, so it waits for them: without, it could only add new ones. -->
{#if given || loaded}<NewFromPlaid {waiting} left={ignoredAccounts(plaid)} {mine} />{/if}

<Card.Root class="gap-0 overflow-hidden py-0">
  <Card.Header class="px-4 pt-5 pb-3 sm:px-6"><Card.Title>Bank connections</Card.Title></Card.Header>
  <div class="divide-y border-t">
    {#if accountsFailed}
      <div class="flex flex-col items-start gap-2 px-4 py-4 sm:px-6">
        <p class="text-sm">Your accounts didn’t load, so the connections can’t be listed. Connecting a bank still works.</p>
        <p class="text-xs text-muted-foreground">{accountsFailed.message}</p>
        <Button variant="outline" size="sm" onclick={reload}>Try again</Button>
      </div>
    {:else if !ready}<div class="p-3"><RowsSkeleton /></div>{/if}
    {#each ready ? grouped.connections : [] as c (c.key)}
      <ConnectionRow {c} items={plaid?.items ?? []} {mine} warnings={c.provider === "simplefin" ? sfWarnings.byBank[c.name] ?? [] : []} account={row} />
    {:else}
      {#if ready && !accountsFailed}<p class="px-4 py-6 text-center text-sm text-muted-foreground sm:px-6">No banks connected yet.</p>{/if}
    {/each}
    {#if plaidFailed}<p class="px-4 py-3 text-sm text-warning sm:px-6">Plaid’s connections didn’t load. Reload the page to try again.</p>{/if}
    {#if simplefin && sfGeneral.length}
      <div class="flex flex-col gap-1 px-4 py-3 sm:px-6" aria-label="SimpleFIN">
        {#each sfGeneral as w (w)}<p class="text-sm text-warning">SimpleFIN: {w}</p>{/each}
      </div>
    {/if}
    <div>
      <button type="button" class="flex min-h-12 w-full items-center gap-3 px-4 py-2 text-left font-medium text-primary hover:bg-muted/40 sm:px-6"
        aria-expanded={connecting} onclick={() => (connecting = !connecting)}>
        <span class="flex size-10 shrink-0 items-center justify-center" aria-hidden="true"><Plus class="size-5" /></span>Connect a bank</button>
      {#if connecting}
        <div class="flex flex-col gap-3 px-4 pb-4 sm:px-6" aria-label="Ways to connect a bank" role="group">
          <SimpleFinCard accounts={list} />
          <PlaidCard status={plaidReq} onstatus={plaidRead} />
        </div>
      {/if}
    </div>
  </div>
</Card.Root>

{#if ready && !accountsFailed && (groups.length || hiddenList.length || deleted.length)}
  <Card.Root>
    <Card.Header class="px-4 sm:px-6"><Card.Title>Other accounts</Card.Title>
      {#if plaidFailed}<Card.Description>Plaid’s connections didn’t load, so the accounts Plaid brings in are listed here for now.</Card.Description>
      {:else if groups.length}<Card.Description>Not brought in by any of the connections above.</Card.Description>{/if}</Card.Header>
    <Card.Content class="px-4 sm:px-6">
      {#each groups as g (g.title)}
        <section class="mb-4 last:mb-0" aria-label={g.title}>
          <h3 class="mb-1 text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">{g.title}</h3>
          {#each g.list as a (a.id)}{@render row(a)}{/each}
        </section>
      {/each}
      {#if hiddenList.length}
        <section class="mt-4 border-t pt-3 text-sm text-muted-foreground first:mt-0 first:border-t-0 first:pt-0" aria-label="Hidden accounts">
          <p>{plural(hiddenList.length, "hidden account")} ·
            <button type="button" class={linkCls} aria-expanded={hiddenOpen} onclick={() => (showHidden = !hiddenOpen)}>{hiddenOpen ? "Hide" : "Show"}</button></p>
          <p class="text-xs">Left out of lists, totals and the forecast; their transactions are kept.</p>
          {#if hiddenOpen}
            <div class="mt-2">{#each hiddenList as a (a.id)}{@render row(a)}{/each}</div>
          {/if}
        </section>
      {/if}
      {#if deleted.length}
        <section class="mt-4 border-t pt-3 text-sm text-muted-foreground first:mt-0 first:border-t-0 first:pt-0" aria-label="Deleted accounts">
          <p>{plural(deleted.length, "deleted account")} ·
            <button type="button" class={linkCls} aria-expanded={showDeleted} onclick={() => (showDeleted = !showDeleted)}>{showDeleted ? "Hide" : "Show"}</button></p>
          {#if showDeleted}
            <ul class="mt-2 flex flex-col gap-1.5"
              title="Restoring one lets the next sync bring it back, with whatever history the bank still offers (and a card linked to Plaid linked again); what was deleted with it doesn’t come back.">
              {#each deleted as d (d.id)}
                <li class="flex items-center gap-3"><span class="min-w-0 flex-1 truncate text-foreground">{d.name || d.id}</span>
                  <Button variant="outline" size="sm" disabled={!!restoring} onclick={() => restore(d)}>{restoring === d.id ? "Restoring…" : "Restore"}</Button></li>
              {/each}
            </ul>
          {/if}
        </section>
      {/if}
    </Card.Content>
  </Card.Root>
{/if}
