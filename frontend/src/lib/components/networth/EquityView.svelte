<script lang="ts">
  import { api } from "$lib/api";
  import { autosave } from "$lib/autosave";
  import ConfirmButton from "$lib/components/ConfirmButton.svelte";
  import LineChart from "$lib/components/investments/LineChart.svelte";
  import { CARD } from "$lib/components/dashboard/cards";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import Status from "$lib/components/reports/Status.svelte";
  import * as Alert from "$lib/components/ui/alert";
  import { Badge } from "$lib/components/ui/badge";
  import { Button } from "$lib/components/ui/button";
  import { Input } from "$lib/components/ui/input";
  import { barWidth, fmt, fmt0, fmtDate, isoDay, pct, shortMoney } from "$lib/format";
  import { commas } from "$lib/commas";
  import { viewport } from "$lib/phone.svelte";
  import { cn } from "$lib/utils";
  import TriangleAlert from "@lucide/svelte/icons/triangle-alert";
  import { toast } from "svelte-sonner";
  import { EQ_KINDS, isOption, shares, stalePrice, todayIndex, vestingSeries } from "./equity";
  import GrantSheet from "./GrantSheet.svelte";
  import RefreshFailed from "./RefreshFailed.svelte";
  import type { Company, Equity, Grant, GrantBody } from "./types";
  import { act, errMsg } from "$lib/act";

  // Investments › Equity (#investments/equity): stock options, RSUs and shares, what's vested and what it's worth, by
  // company; from Carta or entered by hand. Net worth counts vested equity, and its summary loads afresh when you go back
  // to it. A reload that fails keeps the figures on screen, dimmed while it runs, under a "Couldn't refresh" line; an
  // answer that comes after a newer request is dropped. "Today" (the vesting chart's marker, how old a share price is)
  // is the day on this device's clock (the equity figures carry no day of the server's), read again every minute and
  // when the tab comes back, so a page left open overnight moves on.
  let d = $state<Equity | null>(null), error = $state(""), busy = $state(false);
  let latest = 0;
  async function load() {
    const mine = ++latest;
    busy = true;
    try {
      const r = await api<Equity>("/api/equity");
      if (mine !== latest) return;
      d = r; error = "";
    } catch (err) {
      if (mine !== latest) return;
      error = errMsg(err);
    }
    busy = false;
  }
  load();
  let clock = $state(new Date());
  $effect(() => {
    const tickClock = () => { clock = new Date(); };
    const timer = setInterval(tickClock, 60_000);
    document.addEventListener("visibilitychange", tickClock);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tickClock); };
  });
  const today = $derived(isoDay(clock));

  const c = $derived(d?.carta);
  const lastRead = $derived([c?.web_last, c?.last_sync].filter(Boolean).sort().at(-1));
  const chart = $derived(d?.companies.length ? vestingSeries(d.companies) : null);
  const todayAt = $derived(chart ? todayIndex(chart.xs, today) : null);
  // A color for each company's line, and the muted one for "Other" (the smaller companies added up).
  const CLS = ["s-main", "s-alt", "s-4", "s-5"] as const;
  const clsOf = (name: string, i: number) => (name === "Other" && i === (chart?.lines.length ?? 0) - 1 && i >= CLS.length - 1 ? "s-muted" : CLS[i % CLS.length]);
  const my = (s: string | null | undefined, o: Intl.DateTimeFormatOptions = { month: "short", year: "numeric" }) => (s ? fmtDate(s, o) : "");

  async function post(url: string, body: unknown, msg: string): Promise<boolean> {
    return act(async () => { await api(url, { method: "POST", body }); if (msg) toast(msg); await load(); });
  }
  // Adding a company: a form (Enter adds it), the name required, Add waiting for the save.
  let adding = $state(false), coName = $state(""), coPrice = $state(""), coBusy = $state(false), coErr = $state<string | null>(null);
  const startAdding = () => { adding = true; coName = ""; coPrice = ""; coErr = null; };
  async function addCompany(e: SubmitEvent) {
    e.preventDefault();
    if (coBusy) return;
    if (!coName.trim()) { coErr = "Give the company a name"; (e.currentTarget as HTMLFormElement).querySelector<HTMLInputElement>("input")?.focus(); return; }
    coBusy = true; coErr = null;
    try { await api("/api/equity/companies", { method: "POST", body: { name: coName, share_price: coPrice } }); toast("Company added"); adding = false; await load(); }
    catch (err) { coErr = errMsg(err); }
    finally { coBusy = false; }
  }
  // Carta's last errors, as a plain first line and the reason (Settings → Services, its store imports, is where it's fixed).
  const cartaProblems = $derived([
    c?.last_error ? { title: "Couldn’t sync from Carta", detail: c.last_error } : null,
    c?.web_error ? { title: "Couldn’t read Carta through Runway for iPhone", detail: c.web_error } : null,
  ].filter((x): x is { title: string; detail: string } => !!x));
  let syncing = $state(false);
  async function sync() {
    syncing = true;
    await act(async () => {
      const r = await api<{ companies: number; grants: number }>("/api/carta/sync", { method: "POST" });
      toast(`Carta: ${r.companies} compan${r.companies === 1 ? "y" : "ies"}, ${r.grants} grant${r.grants === 1 ? "" : "s"}`);
    });
    syncing = false;
    await load();
  }
  // The grant side panel: adding to a company, or editing one of its grants.
  let sheetOpen = $state(false), sheetCo = $state<Company | null>(null), sheetGrant = $state<Grant | null>(null);
  function openSheet(co: Company, g: Grant | null) { sheetCo = co; sheetGrant = g; sheetOpen = true; }
  // Saving a grant: the panel closes once it's saved; a refusal stays in the panel, under the form.
  async function saveGrant(body: GrantBody): Promise<string | null> {
    if (!sheetCo) return null;
    try {
      if (sheetGrant) await api(`/api/equity/grants/${encodeURIComponent(sheetGrant.id)}`, { method: "POST", body });
      else await api(`/api/equity/companies/${cid(sheetCo)}/grants`, { method: "POST", body });
    } catch (err) { return errMsg(err); }
    toast(sheetGrant ? "Grant saved" : "Grant added");
    sheetOpen = false;
    await load();
    return null;
  }
  const btn = "inline-flex min-h-10 items-center justify-center gap-1.5 rounded-[10px] bg-card-2 px-3.5 text-sm font-medium text-ink outline-none focus-visible:ring-2 focus-visible:ring-link disabled:opacity-60 phone:min-h-11";
  const cid = (co: Company) => encodeURIComponent(co.id);
</script>

<div class="flex flex-col gap-3" aria-busy={busy}>
{#if error && !d}
  <Status error={new Error(error)} retry={load} what="your equity" />
{:else if !d || !c}<div class="h-40 animate-pulse motion-reduce:animate-none rounded-2xl bg-card" role="status"><span class="sr-only">Loading…</span></div>
{:else}
  {#if error}<RefreshFailed {error} onretry={load} class="mb-0" />{/if}
  {#each cartaProblems as p (p.title)}
    <Alert.Root variant="destructive" data-testid="carta-problem"><TriangleAlert /><Alert.Description>
      <p><span class="font-medium text-foreground">{p.title}</span> · <a class="font-medium underline underline-offset-4" href="#setup/services">Fix in Settings</a></p>
      <p class="text-xs">{p.detail}</p>
    </Alert.Description></Alert.Root>
  {/each}

  <section class={cn(CARD, "transition-opacity", busy && "opacity-60")} aria-busy={busy} data-testid="equity-summary">
    <div class="mb-1.5 flex min-h-8 flex-wrap items-center justify-between gap-2">
      <h2 class="min-w-0 truncate text-[15px] font-semibold text-ink">Equity</h2>
      <span class="-my-1 inline-flex flex-wrap gap-2">
        {#if c.connected}<button type="button" class={btn} disabled={syncing} onclick={sync}>{syncing ? "Reading Carta…" : "Sync from Carta"}</button>{/if}
        <button type="button" class={btn} onclick={startAdding}>Add a company</button>
      </span>
    </div>
    {#if d.companies.length}
      <dl class="grid grid-cols-2 gap-x-4">
        <div class="min-w-0">
          <dt class="text-[13px] leading-[18px] text-ink-2"><span>Vested now</span></dt>
          <dd class="text-[26px] leading-8 font-semibold tracking-[-0.02em] break-words"><Amount value={d.vested_value} signed={false} cents={false} /></dd>
          <dd class="text-[13px] leading-[18px] text-ink-2 tabular-nums">{d.in_networth !== d.vested_value ? `${fmt0(d.in_networth)} counted in net worth` : "counted in net worth"}</dd>
        </div>
        <div class="min-w-0">
          <dt class="text-[13px] leading-[18px] text-ink-2"><span>Still to vest</span></dt>
          <dd class="text-[26px] leading-8 font-semibold tracking-[-0.02em] break-words"><Amount value={d.unvested_value} signed={false} cents={false} /></dd>
          <dd class="text-[13px] leading-[18px] text-ink-2">at today’s share prices</dd>
        </div>
      </dl>
      <p class="mt-2 text-[13px] leading-[18px] text-ink-2">Vested value at the last price you entered, before tax</p>
    {:else}
      <p class="text-[13px] leading-[18px] text-ink-2" data-testid="equity-empty">No equity yet. Add a company for its stock options, RSUs or shares, and what has vested and what it’s worth.</p>
    {/if}
    {#if lastRead}<p class="mt-1 text-[13px] leading-[18px] text-ink-2">From Carta, last read {fmtDate(lastRead)}.</p>{/if}
  </section>

  {#if d.companies.length && chart}
    <section class={cn(CARD, "transition-opacity", busy && "opacity-60")} aria-busy={busy}>
      <CardHeader title="Vesting over time" />
      <LineChart xs={chart.xs.map((x) => fmtDate(x, { month: "short", year: "numeric" }))} labels zero height={200} mark={todayAt == null ? null : { at: todayAt, label: "Today" }} fmtY={shortMoney} fmtTip={fmt}
        series={chart.lines.map((l, i) => ({ ...l, cls: clsOf(l.name, i), step: true }))} />
    </section>
  {/if}

  {#if adding}
    <form class={cn(CARD, "bg-card-2")} data-editor novalidate onsubmit={addCompany}>
      <div class="flex flex-wrap items-end gap-3">
        <label class="flex flex-col gap-1 text-sm">Company<Input class="w-56" bind:value={coName} placeholder="Acme, Inc." autofocus required
          aria-invalid={!!coErr && !coName.trim()} oninput={() => (coErr = null)} /></label>
        <label class="flex flex-col gap-1 text-sm">Share price
          <span class="relative">
            <span class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true">$</span>
            <Input class="w-32 pl-6" type="number" min="0" step="0.01" value={coPrice} {@attach commas} oninput={(e) => (coPrice = e.currentTarget.value)} placeholder="0.00" />
          </span>
        </label>
        <Button type="submit" size="sm" disabled={coBusy}>{coBusy ? "Adding…" : "Add"}</Button>
        <Button type="button" variant="link" size="sm" onclick={() => (adding = false)}>Cancel</Button>
      </div>
      {#if coErr}<p class="mt-2 text-sm text-destructive" role="alert">{coErr}</p>{/if}
    </form>
  {/if}

  {#each d.companies as co (co.id)}
    {@const old = stalePrice(co.price_as_of, today)}
    <section class={cn(CARD, "transition-opacity", busy && "opacity-60")} aria-busy={busy}>
      <div class="mb-2 flex flex-wrap items-center gap-3">
        <h3 class="text-[15px] font-semibold text-ink">{co.name}</h3>{#if co.source === "carta"}<Badge variant="secondary">Carta</Badge>{/if}
        <label class="inline-flex items-center gap-2 text-sm">Share price
          <span class="relative">
            <span class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true">$</span>
            <input type="number" min="0" step="0.01" value={co.share_price ?? ""} {@attach commas} placeholder="0.00"
              class="h-8 w-28 rounded-md border border-input bg-transparent pr-2 pl-6 text-sm phone:h-11 dark:bg-input/30"
              use:autosave={(f) => post(`/api/equity/companies/${cid(co)}`, { share_price: f.value }, "Share price saved")} />
          </span>
        </label>
        <span class="text-[13px] text-ink-2">{co.price_as_of ? `as of ${fmtDate(co.price_as_of, { month: "short", day: "numeric", year: "numeric" })}` : "no price yet"}{#if old}{" · "}<span class="font-medium text-warning" data-testid="stale-price">{old}</span>{/if}</span>
        <label class="inline-flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" class="size-4" checked={!!co.in_networth}
            onchange={(e) => post(`/api/equity/companies/${cid(co)}`, { in_networth: e.currentTarget.checked }, "Saved")} /> Count in net worth
        </label>
        <span class="ml-auto inline-flex gap-1">
          <Button variant="link" size="sm" class="phone:min-h-11" onclick={() => openSheet(co, null)}>Add a grant</Button>
          <ConfirmButton class="phone:min-h-11" confirm="Remove it and its grants?" onconfirm={() => void post(`/api/equity/companies/${cid(co)}/remove`, {}, "Removed")}>Remove</ConfirmButton>
        </span>
      </div>
        {#if co.grants.length && viewport.phone}
          <!-- On a phone, a card per grant with every figure the table has, and actions big enough to tap -->
          <ul class="divide-y divide-border" data-testid="grant-cards">
            {#each co.grants as g (g.id)}
              {@const p = g.quantity ? g.vested / g.quantity : 0}
              <li class="py-3">
                <div class="flex items-baseline justify-between gap-3">
                  <span class="min-w-0 font-medium">{g.label || EQ_KINDS[g.kind]}</span>
                  <span class="font-semibold tabular-nums">{fmt(g.vested_value)}</span>
                </div>
                <div class="text-xs text-muted-foreground">{[g.label ? EQ_KINDS[g.kind] : "", g.expires_on && isOption(g.kind) ? `expires ${my(g.expires_on)}` : ""].filter(Boolean).join(" · ")}</div>
                {@render vesting(g, p)}
                <dl class="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
                  <dt class="text-muted-foreground">Granted</dt><dd class="text-right">{g.granted_on ? my(g.granted_on) : "—"}</dd>
                  <dt class="text-muted-foreground">Shares</dt><dd class="text-right tabular-nums">{shares(g.quantity)}</dd>
                  {#if isOption(g.kind)}<dt class="text-muted-foreground">Strike</dt><dd class="text-right tabular-nums">{fmt(g.strike)}</dd>{/if}
                  <dt class="text-muted-foreground">Still to vest</dt><dd class="text-right tabular-nums">{fmt(g.unvested_value)}</dd>
                </dl>
                {@render actions(co, g, "min-h-11 px-3")}
              </li>
            {/each}
          </ul>
        {:else if co.grants.length}
          <div class="overflow-x-auto">
            <table class="w-full text-sm">
              <thead><tr class="text-xs text-muted-foreground [&>th]:pb-1 [&>th]:font-medium [&>th:not(:first-child)]:pl-3">
                <th class="text-left">Grant</th><th class="text-left max-[700px]:hidden">Granted</th><th class="text-right">Shares</th>
                <th class="text-right max-[700px]:hidden">Strike</th><th class="text-left">Vested</th><th class="text-right">Worth now</th>
                <th class="text-right max-[700px]:hidden">Still to vest</th><th></th>
              </tr></thead>
              <tbody>
                {#each co.grants as g (g.id)}
                  {@const p = g.quantity ? g.vested / g.quantity : 0}
                  <tr class="border-t border-[var(--edge)] align-top [&>td]:py-2 [&>td:not(:first-child)]:pl-3">
                    <td>{g.label || EQ_KINDS[g.kind]}
                      <div class="text-xs text-muted-foreground">{[g.label ? EQ_KINDS[g.kind] : "", g.expires_on && isOption(g.kind) ? `expires ${my(g.expires_on)}` : ""].filter(Boolean).join(" · ")}</div></td>
                    <td class="text-muted-foreground max-[700px]:hidden">{g.granted_on ? my(g.granted_on) : "—"}</td>
                    <td class="text-right tabular-nums">{shares(g.quantity)}</td>
                    <td class="text-right text-muted-foreground tabular-nums max-[700px]:hidden">{isOption(g.kind) ? fmt(g.strike) : "—"}</td>
                    <td class="min-w-32">{@render vesting(g, p)}</td>
                    <td class="text-right tabular-nums">{fmt(g.vested_value)}</td>
                    <td class="text-right text-muted-foreground tabular-nums max-[700px]:hidden">{fmt(g.unvested_value)}</td>
                    <td class="text-right whitespace-nowrap">{@render actions(co, g, "px-1")}</td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
        {/if}
    </section>
  {/each}
{/if}
</div>

{#snippet vesting(g: Grant, p: number)}
  <div class="flex items-center gap-2">
    <span class="h-1.5 flex-1 overflow-hidden rounded-full bg-muted"><i class="block h-full rounded-full bg-[var(--nw-1)]" style:width={barWidth(p)}></i></span>
    <span class="w-9 text-right text-xs tabular-nums">{pct(p)}</span>
  </div>
  <div class="text-xs text-muted-foreground">{shares(g.vested)} of {shares(g.quantity)}{g.fully_vested_on && p < 1 ? ` · all by ${my(g.fully_vested_on)}` : ""}{g.exercised ? ` · ${shares(g.exercised)} exercised` : ""}</div>
  {#if g.problem}<div class="text-xs text-(--low)">{g.problem}</div>{/if}
{/snippet}

{#snippet actions(co: Company, g: Grant, cls: string)}
  <!-- relative: ConfirmButton's screen-reader line stays inside the table's scroll box rather than widening the page -->
  <span class="relative inline-flex gap-1">
    <Button variant="link" size="sm" class={cls} aria-label={`Edit ${g.label || EQ_KINDS[g.kind]}`} onclick={() => openSheet(co, g)}>Edit</Button>
    <ConfirmButton class={cls} confirm="Remove?" onconfirm={() => void post(`/api/equity/grants/${encodeURIComponent(g.id)}/remove`, {}, "Removed")}>Remove</ConfirmButton>
  </span>
{/snippet}

<GrantSheet bind:open={sheetOpen} g={sheetGrant} company={sheetCo?.name ?? ""} onsave={saveGrant} />
