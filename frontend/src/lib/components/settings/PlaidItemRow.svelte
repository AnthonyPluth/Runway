<script lang="ts">
  import { isPlaidStub } from "$lib/accounts";
  import { api } from "$lib/api";
  import { reload } from "$lib/app.svelte";
  import { Badge } from "$lib/components/ui/badge";
  import { Button } from "$lib/components/ui/button";
  import { ConfirmDialog } from "$lib/components/ui/confirm-dialog";
  import { fmtDateTime, plural } from "$lib/format";
  import { cn } from "$lib/utils";
  import { toast } from "svelte-sonner";
  import { openPlaidLink } from "./plaid.svelte";
  import { plaidProblem } from "./plaidErrors";
  import type { PlaidItem, SettingsAccount } from "./types";
  import { accountName } from "$lib/types";
  import type { PlaidRefresh } from "$lib/api-types";
  import { checkCls, linkCls, warnText } from "./ui";
  import { act } from "$lib/act";
  import { apiCall } from "$lib/contract";

  // What a Plaid connection's row in Settings → Accounts opens to: that it's Plaid's, when it was made and last synced (or
  // what's wrong), Sync/Reconnect and Remove, and refreshing early. The row lists its accounts below this. `mine` (your
  // accounts) names the cards it only brings statements for.
  let { it, items, mine = [] }: { it: PlaidItem; items: PlaidItem[]; mine?: SettingsAccount[] } = $props();

  const utc = (t: string) => new Date(t.replace(" ", "T") + "Z");
  // Two connections to the same institution look alike, so each says when it was made (with the time, if there's a twin).
  const connectedOn = $derived.by(() => {
    const d = it.created_at ? utc(it.created_at) : null;
    if (!d || isNaN(d.getTime())) return "Plaid · ";
    const twin = items.some((o) => o !== it && (o.institution_name || "") === (it.institution_name || ""));
    return `Plaid · connected ${twin ? fmtDateTime(d) : d.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric" })} · `;
  });
  // Beside an error, the time is when it last synced without one.
  const synced = $derived.by(() => {
    const t = it.last_sync;
    if (!t) return it.error ? "" : "not synced";
    const d = utc(t);
    const when = isNaN(d.getTime()) ? t : fmtDateTime(d);
    return it.error ? `last successful sync ${when}` : `synced ${when}`;
  });
  const duplicate = $derived.by(() => {
    const d = (it.duplicates || [])[0];
    if (!d) return "";
    const other = items.find((o) => o.item_id === d.item_id);
    const same = d.shared === it.accounts.length && d.shared === (other?.accounts.length ?? -1);
    const inst = it.institution_name || "";
    return `${same ? `Same ${d.shared === 1 ? "account" : `${d.shared} accounts`} as the other ${inst} connection`
      : `${d.shared} of these accounts ${d.shared === 1 ? "is" : "are"} also in the other ${inst} connection`}, so ${d.shared === 1 ? "it's" : "they're"} counted twice. Remove one of the two.`;
  });

  // Bank and card accounts wait until matched or left out (ignored); an investment account is left out as account_id "ignore".
  const accounts = $derived(it.bank ? it.accounts.filter((p) => p.type !== "investment") : it.accounts);
  // Cards it reads only the statements of: matched to yours, whose transactions still come through SimpleFIN.
  const statementsFor = $derived(accounts.flatMap((p) => {
    const a = p.account_id ? mine.find((m) => m.id === p.account_id) : undefined;
    return a && !isPlaidStub(a.id) && a.provider !== "plaid" ? [`${accountName(a)}${p.mask ? ` ··${p.mask}` : ""}`] : [];
  }));
  const waiting = $derived(accounts.filter((p) => !p.account_id && !p.ignored).length);
  const problem = $derived(it.error ? plaidProblem(it.error) : null);
  // A plain bank connection needs no label; one that only brings in card statements, or investments, says so.
  const kind = $derived(it.bank ? (it.products.includes("transactions") ? "" : "card statements") : "investments");

  // What Remove does (plaid.remove_item): an investment connection's accounts go with their holdings and activity; a bank
  // connection's accounts that SimpleFIN also has go back to it, and the ones only Plaid had keep their history.
  const n = (k: number, one: string, many: string) => `${k} ${k === 1 ? one : many}`;
  const investments = $derived(it.bank ? 0 : it.accounts.length);
  const viaSimplefin = $derived(it.bank ? accounts.filter((p) => p.account_id && !isPlaidStub(p.account_id)).length : 0);
  const plaidOnly = $derived(it.bank ? accounts.filter((p) => isPlaidStub(p.account_id)).length : 0);
  let removing = $state(false);

  let syncing = $state(false);
  async function sync() {
    syncing = true;
    await act(async () => {
      const r = await api<{ bank?: boolean; new_transactions?: number; statements?: number; holdings?: number; transactions?: number }>(
        `/api/plaid/items/${encodeURIComponent(it.item_id)}/sync`, { method: "POST" });
      toast.success(r.bank ? `Synced · ${plural(r.new_transactions ?? 0, "new transaction")} · ${plural(r.statements ?? 0, "statement")}`
        : `Synced ${plural(r.holdings ?? 0, "holding")}, ${r.transactions ?? 0} ${r.transactions === 1 ? "activity" : "activities"}`);
    });
    reload();
  }
  // Refreshing early (Plaid's Transactions Refresh, before the daily sync): only a connection that brings in transactions.
  // Turning it on again after a pause tries again; the server clears the pause either way.
  const refreshable = $derived(it.bank && it.products.includes("transactions"));
  // What the switch says once saved: the server's reply replaces the row's copy here, so only the switch and its pause
  // note change. Reloading the page for it would redraw every connection (and the rest of the tab) under your finger.
  let saved = $state<PlaidRefresh | null>(null);
  $effect(() => { void it; saved = null; });   // fresher data from the server (a sync paused it) replaces what the switch last said
  const refreshOn = $derived(saved ? saved.refresh : !!it.refresh);
  const pausedWhy = $derived(saved ? saved.refresh_paused : it.refresh_paused);
  const pausedAt = $derived(saved ? saved.refresh_paused_at : it.refresh_paused_at);
  const paused = $derived(refreshOn && pausedWhy ? pausedWhy : "");
  const pausedOn = $derived.by(() => {
    const d = pausedAt ? utc(pausedAt) : null;
    return d && !isNaN(d.getTime()) ? ` · since ${fmtDateTime(d)}` : "";
  });
  let savingRefresh = $state(false);
  async function setRefresh(e: Event) {
    const box = e.currentTarget as HTMLInputElement;
    const on = box.checked;
    const ok = await act(async () => {
      saved = await apiCall<"POST /api/plaid/items/{id}/refresh">(`/api/plaid/items/${encodeURIComponent(it.item_id)}/refresh`,
        { method: "POST", body: { on } });
      toast.success(on ? "Refreshes early from now on" : "Waits for the daily sync from now on");
    }, { busy: (b) => (savingRefresh = b) });
    if (!ok) box.checked = !on;   // as it was: nothing changed
  }
  async function reconnect() {
    await act(async () => { if (await openPlaidLink(it.item_id, "update")) reload(); });
  }
  async function remove() {
    if (!(await act(async () => { await api(`/api/plaid/items/${encodeURIComponent(it.item_id)}/remove`, { method: "POST" }); toast.success("Connection removed"); reload(); }))) return false;
  }
</script>

<div class="flex flex-col gap-2">
  <div class="flex flex-wrap items-start gap-x-3 gap-y-2">
    <span class="flex min-w-0 flex-1 flex-col gap-0.5">
      <span class="flex flex-wrap items-center gap-1.5 text-sm text-muted-foreground">{connectedOn}{synced}
        {#if it.env === "sandbox"}<Badge variant="secondary">sandbox</Badge>{/if}
        {#if kind}<Badge variant="secondary">{kind}</Badge>{/if}</span>
      {#if problem}<span class="text-sm text-warning">{problem.text}</span>{/if}
      {#if problem?.detail}
        <details class="text-xs text-muted-foreground">
          <summary class="w-fit cursor-pointer select-none hoverable:hover:text-foreground">Details</summary>
          <p class="mt-0.5 font-mono break-words select-all">{problem.detail}</p>
        </details>
      {/if}
    </span>
    <span class="flex items-center gap-1 whitespace-nowrap">
      {#if problem?.reconnect}<Button size="sm" onclick={reconnect}>Reconnect</Button>
      {:else}<Button variant="outline" size="sm" disabled={syncing} onclick={sync}>{syncing ? "Syncing…" : "Sync"}</Button>{/if}
      <Button variant="link" size="sm" onclick={() => (removing = true)}>Remove</Button>
    </span>
  </div>
  {#if duplicate}<p class={cn("text-sm", warnText)}>{duplicate}</p>{/if}
  {#if !accounts.length}<p class="text-sm text-muted-foreground">No accounts yet</p>
  {:else if waiting}<p class="text-sm text-muted-foreground">{waiting} {waiting === 1 ? "account needs" : "accounts need"} a decision under New from Plaid</p>{/if}
  {#if statementsFor.length}
    <p class="text-sm text-muted-foreground">Brings in the statements of {statementsFor.join(", ")}; {statementsFor.length === 1 ? "its" : "their"} transactions come through SimpleFIN.</p>
  {/if}
  {#if refreshable}
    <label class={checkCls} title="Asks Plaid to fetch new transactions from the bank before the daily sync. Off, they come in with the daily sync as usual.">
      <input type="checkbox" checked={refreshOn} disabled={savingRefresh} onchange={setRefresh} />
      Refresh transactions early</label>
    {#if paused}<p class={cn("text-sm", warnText)}>Refresh paused: {paused}{pausedOn}</p>{/if}
  {/if}
</div>

<ConfirmDialog bind:open={removing} title={`Remove ${it.institution_name || "this connection"}?`} confirmLabel="Remove" busyLabel="Removing…"
  destructive onconfirm={remove}>
  {#snippet description()}
    <p>Revokes Runway’s access at Plaid. You’d have to connect it again from scratch.</p>
    {#if investments || viaSimplefin || plaidOnly}
      <ul class="list-disc space-y-1 pl-5">
        {#if investments}<li>Deletes {n(investments, "investment account", "investment accounts")} with {investments === 1 ? "its" : "their"} holdings and activity.</li>{/if}
        {#if viaSimplefin}<li>{n(viaSimplefin, "account that also comes", "accounts that also come")} through SimpleFIN {viaSimplefin === 1 ? "keeps" : "keep"} syncing there.</li>{/if}
        {#if plaidOnly}<li>{n(plaidOnly, "account only Plaid had keeps its", "accounts only Plaid had keep their")} history but {plaidOnly === 1 ? "stops" : "stop"} updating.</li>{/if}
      </ul>
    {/if}
    <p><a class={linkCls} href="#setup/advanced" onclick={() => (removing = false)}>Download a backup first</a></p>
  {/snippet}
</ConfirmDialog>
