<script lang="ts" module>
  // Rows you opened stay open when the page redraws after a save or a sync.
  const openRows = new Set<string>();
</script>

<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { fmtDateTime, serverTime } from "$lib/format";
  import { cn } from "$lib/utils";
  import Check from "@lucide/svelte/icons/check";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import type { Snippet } from "svelte";
  import { accountFocus } from "./accountFocus.svelte";
  import type { BankConnection } from "./bankConnections";
  import BankIcon from "./BankIcon.svelte";
  import PlaidItemRow from "./PlaidItemRow.svelte";
  import { plaidProblem } from "./plaidErrors";
  import ProblemNote from "./ProblemNote.svelte";
  import SimpleFinSetup from "./SimpleFinSetup.svelte";
  import type { PlaidItem, SettingsAccount } from "./types";
  import { helpCls, linkCls } from "./ui";

  // One bank connection in Accounts › Connections' "Bank connections": the bank's logo in a tile, its name, its accounts
  // (so two logins at one bank can be told apart; each account is named on one row only, bankConnections) and where it stands, in a pill: "Synced", or what needs you in
  // the warning tone. It opens to what the connection is and its own actions (Plaid's Sync, Reconnect, Remove and
  // refreshing early; SimpleFIN's bridge and setup token), then its accounts, each with everything it can change
  // (`account`). A link to one of its accounts (#accounts/connections?account=<id>) opens it.
  let { c, items = [], mine = [], warnings = [], account }: {
    c: BankConnection; items?: PlaidItem[]; mine?: SettingsAccount[];
    /** SimpleFIN's messages about this bank. */
    warnings?: string[];
    account: Snippet<[SettingsAccount]>;
  } = $props();

  const st = $derived(app.state);
  const log = $derived(st?.last_log);
  const failed = $derived(c.provider === "simplefin" && !!log && !log.ok);
  const problem = $derived(c.item?.error ? plaidProblem(c.item.error) : null);
  const waiting = $derived(c.item ? c.item.accounts.filter((p) => (c.item!.bank ? p.type !== "investment" : true)
    && !p.account_id && !p.ignored).length : 0);
  const synced = $derived(c.item ? !!c.item.last_sync : !!log?.ok);
  // What the pill says: what needs you first, in words; else whether it has synced.
  const status = $derived(
    problem ? (problem.reconnect ? "Reconnect" : "Can’t sync")
    : (c.item?.duplicates ?? []).length ? "Counted twice"
    : failed ? "Sync failed"
    : warnings.length ? "Needs attention"
    : waiting ? "Needs a decision"
    : synced ? "Synced" : "Not synced yet");
  const warn = $derived(status !== "Synced" && status !== "Not synced yet");

  const when = $derived(log?.at ? fmtDateTime(serverTime(log.at)) : "");
  function isFocusedItem(): boolean { return !!accountFocus.item && c.item?.item_id === accountFocus.item; }
  // svelte-ignore state_referenced_locally
  let open = $state(openRows.has(c.key) || c.accounts.some((a) => a.id === accountFocus.id) || isFocusedItem());
  // A link to one of its accounts while the page is showing opens it too (the account's row then opens itself); a link
  // to its Plaid connection (?item=<item id>) opens only this row, matched by the connection rather than by the accounts
  // whose transactions it brings (a card it only brings statements for is listed, and named, under SimpleFIN).
  $effect.pre(() => {
    if (accountFocus.id && c.accounts.some((a) => a.id === accountFocus.id)) { open = true; openRows.add(c.key); }
    if (isFocusedItem()) { open = true; openRows.add(c.key); accountFocus.item = ""; }
  });
  function toggled(e: Event) {
    open = (e.currentTarget as HTMLDetailsElement).open;
    if (open) openRows.add(c.key); else openRows.delete(c.key);
  }
  let replacing = $state(false);
  // A Plaid login whose accounts other rows name has nothing of its own to be told apart by from another login at the
  // same bank, so its line says when it was made.
  // Another login at the same bank is one with the same name, case and surrounding spaces ignored. That is narrower than
  // the backend's duplicate check (plaid.duplicates), which also matches on institution_id: the connections list doesn't
  // carry institution_id, so two logins at one institution under different names aren't told apart here.
  const bank = (n?: string | null) => (n || "").trim().toLowerCase();
  const made = $derived(c.namesNone && c.item?.created_at
    && items.some((o) => o.item_id !== c.item!.item_id && bank(o.institution_name) === bank(c.item!.institution_name))
    ? serverTime(c.item.created_at) : null);
  const line = $derived(c.names.length || (made && !isNaN(made.getTime()))
    ? [...c.names, ...(made && !isNaN(made.getTime()) ? [`connected ${fmtDateTime(made)}`] : [])].join(" · ") : "No accounts yet");
</script>

<details class="group" {open} ontoggle={toggled} data-connection={c.key}>
  <summary class="flex min-h-16 cursor-pointer list-none items-center gap-3 px-4 py-2.5 select-none hover:bg-muted/40 [&::-webkit-details-marker]:hidden">
    <span class="flex size-10 shrink-0 items-center justify-center rounded-xl bg-muted" aria-hidden="true">
      {#if c.item || !c.accounts.length}<BankIcon name={c.name} />{:else}<BankIcon id={c.accounts[0].id} />{/if}
    </span>
    <span class="flex min-w-0 flex-1 flex-col">
      <span class="truncate font-semibold" data-bank>{c.name}</span>
      <span class="line-clamp-2 text-sm text-muted-foreground [overflow-wrap:anywhere]">{line}</span>
    </span>
    <span data-status={warn ? "warn" : synced ? "on" : "off"} class={cn("inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium whitespace-nowrap",
      warn ? "bg-warning/15 text-warning" : synced ? "bg-good/15 text-good" : "bg-muted text-muted-foreground")}>
      {#if status === "Synced"}<Check class="size-3.5" aria-hidden="true" />{/if}{status}</span>
    <ChevronRight class="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden="true" />
  </summary>

  <div class="flex flex-col gap-3 px-4 pt-1 pb-4 sm:pl-[4.25rem]">
    {#if c.item}
      <PlaidItemRow it={c.item} {items} {mine} />
    {:else}
      <p class="text-sm text-muted-foreground">SimpleFIN · {log ? (log.ok ? `synced ${when}` : `last sync failed ${when}`) : "not synced yet"}</p>
      {#each c.plaidNotes ?? [] as note (note)}<p class="text-sm text-muted-foreground">{note}</p>{/each}
      {#if failed}<ProblemNote text="The last sync didn’t finish. Runway tries again with the next one." detail={log?.message} />{/if}
      {#each warnings as w (w)}<p class="text-sm text-warning">{w}</p>{/each}
      <p class={helpCls}>This bank is added and removed at <a class={linkCls} href="https://beta-bridge.simplefin.org" target="_blank"
        rel="noopener">SimpleFIN Bridge</a>; SimpleFIN brings in every bank there with one setup token.</p>
      {#if !st?.simplefin_from_env}
        <div>
          <button type="button" class="text-sm text-muted-foreground underline underline-offset-4 hover:text-foreground phone:min-h-11" aria-expanded={replacing}
            onclick={() => (replacing = !replacing)}>Replace the setup token</button>
        </div>
        {#if replacing}<SimpleFinSetup ondone={() => (replacing = false)} />{/if}
      {/if}
    {/if}
    {#if c.accounts.length}
      <div class="border-t" role="group" aria-label={`${c.name} accounts`}>
        {#each c.accounts as a (a.id)}{@render account(a)}{/each}
      </div>
    {/if}
  </div>
</details>
