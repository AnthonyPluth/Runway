<script lang="ts">
  import { KIND_LABEL } from "$lib/accounts";
  import { api } from "$lib/api";
  import { app, syncNow } from "$lib/app.svelte";
  import AcctLabel from "$lib/components/AcctLabel.svelte";
  import NotConnected from "$lib/components/NotConnected.svelte";
  import { changeOver, NW_RANGES, points, rangeOptions, readoutDates, shownRange, type RangeKey } from "$lib/components/dashboard/netWorth";
  import { CARD } from "$lib/components/dashboard/cards";
  import AccountPanel, { type PanelAccount } from "$lib/components/networth/AccountPanel.svelte";
  import AssetPanel from "$lib/components/networth/AssetPanel.svelte";
  import RefreshFailed from "$lib/components/networth/RefreshFailed.svelte";
  import { valueSource } from "$lib/components/networth/homeValues";
  import type { NetWorth, NwGroup } from "$lib/components/networth/types";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import LineReadout from "$lib/components/redesign/LineReadout.svelte";
  import RangeSelector from "$lib/components/redesign/RangeSelector.svelte";
  import StackedBar from "$lib/components/redesign/StackedBar.svelte";
  import { itemAccounts } from "$lib/components/settings/bankConnections";
  import { plaidProblem } from "$lib/components/settings/plaidErrors";
  import type { PlaidStatus } from "$lib/components/settings/types";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmt0, fmtDate, fmtSigned0, nb } from "$lib/format";
  import { viewport } from "$lib/phone.svelte";
  import { undoable } from "$lib/undo";
  import { cn } from "$lib/utils";
  import Plus from "@lucide/svelte/icons/plus";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";
  import { toast } from "svelte-sonner";
  import { act, errMsg } from "$lib/act";

  // Accounts' first tab: net worth (its history, assets against liabilities), then a card for each type of account or
  // asset with its total and what's in it, from GET /api/networth. A row opens its panel (an account's balance and whether
  // it counts, an asset's value and actions); an account whose bank login needs you again says so, with Reconnect, which
  // opens that bank's row in Accounts › Connections (as Connections opens the tab).

  // Loading again (after an edit) keeps the old numbers on screen until the new ones come; if that fails, they stay under
  // a "Couldn't refresh" line with Retry, so they never look current when they aren't.
  let d = $state.raw<NetWorth | null>(null);
  let error = $state<string | null>(null);
  async function load() {
    try { d = await api<NetWorth>("/api/networth"); error = null; }
    catch (err) { error = errMsg(err); }
  }
  load();

  // The accounts a Plaid login reads whose login needs you again (Settings' "Reconnect"), each with that login's item id
  // (the first such login, where two read it), which its Reconnect link opens. Only a flag on their rows: when Plaid's status can't be read the rows just don't
  // carry it, as before there was one.
  let reconnect = $state.raw(new Map<string, string>());
  api<PlaidStatus>("/api/plaid/status").then((s) => {
    const failing = (s.items ?? []).filter((it) => it.error && plaidProblem(it.error).reconnect);
    reconnect = new Map(failing.flatMap((it) => itemAccounts(it).filter((p) => p.account_id)
      .map((p): [string, string] => [p.account_id!, it.item_id])).reverse());
  }).catch(() => { /* the flag is extra: without Plaid's status the rows show as they would with no login to fix */ });

  // The chart's range (1M, 3M, 1Y): the change, the line and the axis follow it. Ranges with no history that old aren't offered.
  let picked = $state<RangeKey>("1y");
  const label = (k: RangeKey) => NW_RANGES.find(([key]) => key === k)![1];
  const keyOf = (l: string) => NW_RANGES.find(([, lbl]) => lbl === l)![0];
  const axisDate = (s: string, today: string) => fmtDate(s, s.slice(0, 4) === today.slice(0, 4) ? { month: "short", day: "numeric" } : { month: "short", year: "numeric" });

  // A card for each type with something in it: an asset type with accounts or assets, debts only while something is owed
  // (cards paid off leave no $0 card). The server's groups, in its order; on a computer the first two go under net worth.
  const owesAnything = (g: NwGroup) => g.items.some((i) => Math.abs(i.value) >= 0.005);
  const groups = $derived(d?.groups.filter((g) => (g.side === "asset" ? g.items.length > 0 : owesAnything(g))) ?? []);
  const hasAssetItems = $derived(!!d?.assets_list.length);
  const kindLabel = (k: string) => (KIND_LABEL as Record<string, string>)[k] ?? (k ? k[0].toUpperCase() + k.slice(1) : "Account");
  // Asset types can be added to from their card.
  const ADDABLE: Record<string, string> = { home: "home", vehicle: "vehicle", other: "other" };

  async function setLeftOut(id: string, out: boolean) {
    await api(`/api/accounts/${encodeURIComponent(id)}`, { method: "POST", body: { networth_hidden: out ? 1 : 0 } });
    await load();
  }
  // Leave an account out of net worth (or bring it back). It stays everywhere else; only these totals and the history from
  // today on change.
  async function leaveOut(id: string, name: string, out: boolean) {
    await act(async () => {
      await setLeftOut(id, out);
      if (out) undoable(`${name} is left out of net worth`, async () => { await setLeftOut(id, false); });
      else toast(`${name} is counted again`);
    });
  }

  // "Not counted": a total when there are many (only when they're all assets or all debts; adding the two means nothing),
  // and a list to bring them back.
  let showExcluded = $state(false);
  const owes = (kind: string) => kind === "credit" || kind === "loan";
  const excludedTotal = $derived.by(() => {
    const ex = d?.excluded ?? [];
    return ex.length && ex.every((a) => owes(a.kind) === owes(ex[0].kind)) ? ex.reduce((sum, a) => sum + a.balance, 0) : null;
  });

  // The side panels: an asset (or adding one of a kind) or an account. What they show is looked up in the page's data by
  // id, so it stays current after a save.
  let assetOpen = $state(false), acctOpen = $state(false);
  let assetId = $state<number | null>(null), addKind = $state("home"), acctId = $state<string | null>(null);
  const panelAsset = $derived(assetId == null ? null : d?.assets_list.find((a) => a.id === assetId) ?? null);
  const panelAcct = $derived.by((): PanelAccount | null => {
    if (!d || acctId == null) return null;
    for (const g of d.groups) {
      const i = g.items.find((it) => it.type === "account" && String(it.id) === acctId);
      if (i) return { id: acctId, name: i.name, org: i.org ?? null, balance: i.value, as_of: i.as_of, synced: i.synced, counted: true };
    }
    const x = d.excluded.find((a) => a.id === acctId);
    return x ? { id: x.id, name: x.name, org: x.org, balance: x.balance, counted: false } : null;
  });
  const openAsset = (id: number) => { assetId = id; assetOpen = true; };
  const openAdd = (kind: string) => { assetId = null; addKind = kind; assetOpen = true; };
  const openAccount = (id: string) => { acctId = id; acctOpen = true; };

  const btn = "inline-flex min-h-10 items-center justify-center gap-1.5 rounded-[10px] bg-card-2 px-3.5 text-sm font-medium text-ink outline-none focus-visible:ring-2 focus-visible:ring-link disabled:opacity-60 phone:min-h-11";
  const textLink = "rounded-md font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link phone:min-h-11 phone:min-w-11";
</script>

{#snippet worthCard(n: NetWorth)}
  {@const range = shownRange(n, picked)}
  {@const ch = changeOver(n, range)}
  {@const pts = points(n, range)}
  {@const dates = readoutDates(pts.map((p) => p.date), n.today)}
  {@const options = rangeOptions(n)}
  <section class={CARD} data-testid="accounts-networth">
    <CardHeader title="Net worth" />
    <p class="text-[30px] leading-9 font-semibold tracking-[-0.02em]" data-testid="nw-headline"><Amount value={n.net} signed={false} class="[&_[data-cents]]:text-[19px] [&_[data-cents]]:tracking-normal" /></p>
    {#if ch}
      <p class="mt-0.5 text-[13px] leading-[18px] text-ink-2" data-testid="nw-change">
        <span class={cn("tabular-nums", ch.change >= 0 ? "text-positive" : "text-warning")}>{fmtSigned0(ch.change)}{ch.share ? ` (${ch.share.replace(/^[+−]/, "")})` : ""}</span> {ch.over}
      </p>
    {/if}
    {#if n.history.length >= 2}
      <LineReadout class="mt-2.5" values={pts.map((p) => p.net)} label="Net worth" format={fmt} points={dates.points} tags={dates.tags} height={viewport.phone ? 110 : 150} />
      <div class="mt-1.5 flex justify-between text-[11px] leading-[14px] text-ink-3" aria-hidden="true">
        <span>{axisDate(pts[0].date, n.today)}</span><span>Today</span>
      </div>
      {#if options.length > 1}
        <RangeSelector class="mt-2.5" label="Net worth range" options={options.map((o) => o.label)} value={label(range)} onchange={(l) => (picked = keyOf(l))} />
      {/if}
    {:else}
      <p class="mt-3 text-[13px] text-ink-2" data-testid="nw-no-history">History builds up each day you open Runway</p>
    {/if}
    <dl class="mt-3 grid grid-cols-2 gap-2.5">
      <div><dt class="text-[13px] leading-[18px] text-ink-2">Assets</dt><dd class="font-semibold"><Amount value={n.assets} signed={false} cents={false} /></dd></div>
      <div><dt class="text-[13px] leading-[18px] text-ink-2">Liabilities</dt><dd class="font-semibold"><Amount value={n.liabilities} signed={false} cents={false} /></dd></div>
    </dl>
    <StackedBar label="Assets and liabilities" segments={[
      { label: "Assets", value: n.assets, color: "var(--primary)" },
      { label: "Liabilities", value: n.liabilities, color: "#5d636e" },
    ]} />
  </section>
{/snippet}

{#snippet groupCard(g: NwGroup)}
  <section class={CARD} data-group={g.key} aria-labelledby={`group-${g.key}`}>
    <div class="mb-1.5 flex min-h-8 items-center justify-between gap-2">
      <h2 id={`group-${g.key}`} class="flex min-w-0 items-center gap-2 text-[15px] font-semibold text-ink">
        {#if g.key === "investments"}<a href="#investments" class={cn(textLink, "-my-1.5 inline-flex items-center text-ink")} aria-label="Investments, open the Investments page">{g.label}</a>
        {:else if g.key === "equity"}<a href="#investments/equity" class={cn(textLink, "-my-1.5 inline-flex items-center text-ink")}>{g.label}</a>
        {:else}<span class="truncate">{g.label}</span>{/if}
        {#if ADDABLE[g.key]}<button type="button" class={cn(textLink, "text-[13px]")} aria-label={`Add to ${g.label}`} onclick={() => openAdd(ADDABLE[g.key])}>+ Add</button>{/if}
      </h2>
      <span class="text-[15px] font-medium text-ink-2"><Amount value={g.total} signed={false} cents={false} /></span>
    </div>
    <ul class="[&>li+li]:border-t [&>li+li]:border-border">
      {#each g.items as i (`${i.type}:${i.id}`)}
        {@const relink = i.type === "account" ? reconnect.get(String(i.id)) : undefined}
        {#snippet body()}
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[15px] leading-5 text-ink">{#if i.type === "account"}<AcctLabel id={String(i.id)} name={i.name} />{:else}{i.name}{/if}</span>
            <span class="block truncate text-[13px] leading-[18px] text-ink-2">
              {#if i.type === "account"}{i.org ?? ""}{#if relink}{i.org ? " · " : ""}<span class="text-warning">Needs reconnecting</span>{/if}
              {:else if i.type === "equity"}Vested{i.as_of ? ` · share price as of ${fmtDate(i.as_of)}` : ""}{i.source === "carta" ? " · from Carta" : ""}
              {:else}{valueSource(i.source)}{i.as_of ? ` · ${fmtDate(i.as_of)}` : ""}{/if}{i.equity != null && i.loan ? ` · ${fmt(i.equity)} equity after ${i.loan.name}` : ""}
            </span>
          </span>
          <span class="sr-only">, {fmt(i.value)}</span>
        {/snippet}
        <li class="relative flex items-center gap-3">
          {#if i.type === "equity"}
            <a href="#investments/equity" class="flex min-h-12 min-w-0 flex-1 items-center gap-3 rounded-lg py-1.5 outline-none after:absolute after:inset-0 focus-visible:ring-2 focus-visible:ring-link" aria-label={`${i.name}, in the Equity view`}>{@render body()}</a>
          {:else}
            <button type="button" class="flex min-h-12 min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-lg py-1.5 text-left outline-none after:absolute after:inset-0 focus-visible:ring-2 focus-visible:ring-link"
              onclick={() => (i.type === "asset" ? openAsset(Number(i.id)) : openAccount(String(i.id)))}>{@render body()}</button>
          {/if}
          {#if relink}
            <a href={`#accounts/connections?item=${encodeURIComponent(relink)}`} class={cn(btn, "relative z-10 min-h-[34px] px-3 text-[13px]")} aria-label={`Reconnect ${i.name}`}>Reconnect</a>
          {/if}
          <Amount value={i.value} signed={false} class="text-[15px] font-medium" />
        </li>
      {/each}
    </ul>
  </section>
{/snippet}

{#if error && !d}
  <div class={CARD}>
    <p class="text-sm">Something went wrong: {error}</p>
    <Button class="mt-3" variant="outline" onclick={load}>Try again</Button>
  </div>
{:else if !d}
  <div class="space-y-3" aria-busy="true" aria-label="Loading accounts">
    <div class="h-72 animate-pulse rounded-2xl bg-card motion-reduce:animate-none"></div>
    <div class="h-40 animate-pulse rounded-2xl bg-card motion-reduce:animate-none"></div>
  </div>
{:else if !app.state?.connected && !hasAssetItems}
  <NotConnected title="Connect a bank to track your net worth"
    text="Runway adds up your accounts and keeps the history as it grows. The first sync brings in your balances."
    secondary={{ label: "Add an asset by hand", onclick: () => openAdd("home") }} />
{:else}
  {#if error}<RefreshFailed {error} onretry={load} />{/if}
  <div class="mb-3 flex flex-wrap gap-2 phone:-mx-2 desktop:mb-4" data-testid="accounts-actions">
    {#if app.state?.connected}
      <button type="button" class={btn} onclick={syncNow} disabled={!!app.state?.syncing}>
        <RefreshCw class={cn("size-4", app.state?.syncing && "animate-spin")} aria-hidden="true" />Sync now
      </button>
    {/if}
    <button type="button" class={btn} onclick={() => openAdd("home")}><Plus class="size-4" aria-hidden="true" />Add an asset</button>
    <a href="#accounts/connections" class={btn}>Connections</a>
  </div>
  <div class="grid items-start gap-3 desktop:gap-4 wide:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]" data-testid="accounts">
    <div class="flex min-w-0 flex-col gap-3 desktop:gap-4">
      {@render worthCard(d)}
      {#each groups.slice(0, 2) as g (g.key)}{@render groupCard(g)}{/each}
    </div>
    <div class="flex min-w-0 flex-col gap-3 desktop:gap-4">
      {#each groups.slice(2) as g (g.key)}{@render groupCard(g)}{/each}
      {#if d.excluded.length}
        <section class={cn(CARD, "text-[13px] text-ink-2")} data-testid="not-counted">
          <p>
            Not counted: {#if d.excluded.length > 3}{d.excluded.length} accounts{excludedTotal != null ? ` (${fmt0(excludedTotal)})` : ""}{:else}{d.excluded.map((a) => nb(`${a.name} ${fmt0(a.balance)}`)).join(" · ")}{/if}
            · <button type="button" class={textLink} aria-expanded={showExcluded} onclick={() => (showExcluded = !showExcluded)}>{showExcluded ? "Hide" : "Show"}</button>
          </p>
          {#if showExcluded}
            <ul class="mt-1 text-sm text-ink [&>li+li]:border-t [&>li+li]:border-border">
              {#each d.excluded as a (a.id)}
                <li class="flex items-center justify-between gap-3 py-2">
                  <span class="min-w-0"><button type="button" class="flex max-w-full cursor-pointer rounded-md underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-link phone:min-h-11 phone:items-center" onclick={() => openAccount(a.id)}><AcctLabel id={a.id} name={a.name} /></button><span class="block text-xs text-ink-2">{a.org ? `${a.org} · ` : ""}{kindLabel(a.kind)}</span></span>
                  <span class="flex shrink-0 items-center gap-3">
                    <span class="tabular-nums">{fmt(a.balance)}</span>
                    <button type="button" class={cn(btn, "min-h-[34px] text-[13px]")} aria-label={`Count ${a.name} in net worth again`} onclick={() => leaveOut(a.id, a.name, false)}>Count it again</button>
                  </span>
                </li>
              {/each}
            </ul>
          {/if}
        </section>
      {/if}
    </div>
  </div>
{/if}

{#if d}
  <AssetPanel bind:open={assetOpen} a={panelAsset} kind={addKind} {d} onchanged={load} />
  <AccountPanel bind:open={acctOpen} acct={panelAcct} onchange={(counted) => panelAcct && leaveOut(panelAcct.id, panelAcct.name, !counted)} />
{/if}
