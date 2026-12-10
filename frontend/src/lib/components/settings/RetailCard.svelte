<script lang="ts">
  import { api } from "$lib/api";
  import { app, refreshState } from "$lib/app.svelte";
  import OrderDetail from "$lib/components/orders/OrderDetail.svelte";
  import { orderLabel } from "$lib/components/orders/retail";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmtDate, relTime } from "$lib/format";
  import { cn } from "$lib/utils";
  import { toast } from "svelte-sonner";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import type { Snippet } from "svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import type { RecentOrder, RetailStatus } from "./types";
  import { checkCls, helpCls, linkCls, warnText } from "./ui";
  import { act, errMsg } from "$lib/act";

  // Store imports: what Runway for iPhone has imported from each store (`children` adds Carta's row to that list; an
  // import the app did says so, one from before it doesn't), where to read how to set the app up, and the recent
  // orders, each opening to its items and charges. Its row under Accounts is On once a store has been imported, and
  // needs attention (`problem`) when Carta's last read went wrong.
  let { children, problem = false, carta = false }: { children?: Snippet; problem?: boolean; carta?: boolean } = $props();
  let data = $state<RetailStatus | null>(null);
  let error = $state("");
  let opened = $state(new Set<string>());
  let matching = $state(false);

  async function load() {
    try { data = await api<RetailStatus>("/api/retail"); error = ""; } catch (err) { error = errMsg(err); }
  }
  load();
  // Anything you change here but the counts closes the open orders, as the classic card did when it redrew.
  async function again() { opened = new Set(); await load(); }
  // A match you make (or undo) in an open order: update the counts, leaving the order open.
  async function recount() { try { data = await api<RetailStatus>("/api/retail", { keep: true }); } catch { /* keep what's shown */ } }

  async function setAi(e: Event) {
    await act(async () => { await api("/api/retail/settings", { method: "POST", body: { ai: (e.currentTarget as HTMLInputElement).checked } }); toast.success("Saved"); });
  }
  async function matchAgain() {
    matching = true;
    await act(async () => {
      const out = await api<{ matched: number; split: number; category: number }>("/api/retail/match", { method: "POST" });
      toast.success(`${out.matched} newly matched · ${out.split} split · ${out.category} categorized`);
      refreshState(); await again();
    });
    matching = false;
  }
  function toggle(id: string) {
    const next = new Set(opened);
    if (next.has(id)) next.delete(id); else next.add(id);
    opened = next;
  }
  const orderState = (o: RecentOrder) => !o.details ? "items not read" : !o.charges ? "no charge" : o.matched === o.charges ? "matched" : `${o.charges - (o.matched ?? 0)} not matched`;
  // `carta`: Carta has been read (its row is in this list too), so a Runway that only imports Carta is On as well.
  const imported = $derived(carta || (!!data && Object.values(data.stores).some((s) => s.last || s.orders)));
</script>

<ServiceRow name="Store imports" purpose="Amazon, Target, Costco and Carta, read by Runway for iPhone" on={imported} warn={problem}>
  {#if error}
    <p class="text-sm text-muted-foreground">{error}</p>
  {:else if !data}
    <p class="text-sm text-muted-foreground">Loading…</p>
  {:else}
    {@const r = data}
    <p class={helpCls}>Runway for iPhone reads your orders and your Carta grants with your sign-in to each store, and sends them
      here. <a class={linkCls} href="https://anthonypluth.github.io/Runway/start/ios/" target="_blank" rel="noopener">How to set it up</a></p>

    <div class="flex flex-col">
      {#each (["amazon", "target", "costco"] as const) as k (k)}
        {@const s = r.stores[k]}
        <div class="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-0.5 border-b py-1.5 last:border-b-0">
          <b class="text-sm">{s.name}</b>
          <span class="text-xs text-muted-foreground">
            {#if !s.last && !s.orders}not imported yet
            {:else}{s.orders} order{s.orders === 1 ? "" : "s"} · {s.matched} charge{s.matched === 1 ? "" : "s"} matched{#if s.unmatched}{" · "}<span class={warnText}
              title="Charges with no transaction: paid with a card that isn't in Runway, or not posted yet">{s.unmatched} not matched</span>{/if}{#if s.last}{` · imported ${relTime(s.last)}${s.via === "app" ? " with Runway for iPhone" : ""}`}{/if}{/if}
          </span>
        </div>
      {/each}
      {@render children?.()}
    </div>

    <div class="flex flex-wrap items-center gap-3">
      {#if app.state?.ai_configured}
        <label class={checkCls}><input type="checkbox" checked={r.ai} onchange={setAi} /> Categorize items with AI</label>
      {/if}
      {#if r.recent.length}<Button variant="outline" size="sm" disabled={matching} onclick={matchAgain}>{matching ? "Working…" : "Match and split again"}</Button>{/if}
    </div>

    {#if r.recent.length}
      <details class="group">
        <summary class="flex cursor-pointer list-none items-center gap-1.5 py-1 text-sm text-muted-foreground select-none [&::-webkit-details-marker]:hidden">
          <ChevronRight class="size-4 shrink-0 transition-transform group-open:rotate-90" aria-hidden="true" />Recent orders</summary>
        <div class="mt-1 flex flex-col">
          {#each r.recent as o (o.id)}
            {@const st = orderState(o)}
            <div class="border-b last:border-b-0">
              <button type="button" class="grid w-full cursor-pointer grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-0.5 rounded-md px-1 py-2 text-left text-sm hover:bg-muted/50 sm:grid-cols-[4.5rem_1fr_6rem_8rem_auto]"
                aria-expanded={opened.has(o.id)} onclick={() => toggle(o.id)}>
                <span class="text-xs text-muted-foreground">{o.placed ? fmtDate(o.placed) : ""}</span>
                <span class="min-w-0 truncate">{orderLabel(o)} <span class="text-xs text-muted-foreground">{o.order_number}</span></span>
                <span class="text-right tabular-nums">{o.total != null ? fmt(o.total) : ""}</span>
                <span class={cn("text-xs max-sm:col-start-2", o.charges && o.matched === o.charges ? "text-muted-foreground" : warnText)}>{st}</span>
                <ChevronRight class={cn("size-4 text-muted-foreground transition-transform max-sm:hidden", opened.has(o.id) && "rotate-90")} aria-hidden="true" />
              </button>
              {#if opened.has(o.id)}<div class="pb-3"><OrderDetail orderId={o.id} onchange={recount} /></div>{/if}
            </div>
          {/each}
        </div>
      </details>
    {/if}
  {/if}
</ServiceRow>
