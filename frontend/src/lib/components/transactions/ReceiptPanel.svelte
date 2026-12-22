<script lang="ts">
  import { act } from "$lib/act";
  import { api } from "$lib/api";
  import { chargePath, OrderView, type Undoable } from "$lib/components/orders/order.svelte";
  import OrderItems from "$lib/components/orders/OrderItems.svelte";
  import { isReceipt, storeName, unlinkText } from "$lib/components/orders/retail";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import StackedBar, { BLUES } from "$lib/components/redesign/StackedBar.svelte";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmtDate } from "$lib/format";
  import { cn } from "$lib/utils";
  import Mail from "@lucide/svelte/icons/mail";
  import Receipt from "@lucide/svelte/icons/receipt";
  import { toast } from "svelte-sonner";
  import type { Tx } from "./types";

  // A transaction's receipt in its details (TxDetail), as the signed-off design draws it. Split by the receipt's items
  // and still as they make it, one list: each category with its part of the charge, then Edit split and "Not this
  // transaction" (Undo split in its place right after splitting here). Otherwise the receipt (an emailed one from Gmail,
  // or a store's order): its items by category (OrderItems), Split by items and "Not this receipt" (with an Undo); and a
  // split that's no longer what the items make it (a bar, then each category and its part, with Edit split) above it.
  // Gmail is only read. A transaction with no receipt never shows this.
  // The order's other charges (an order paid in several) are listed under it, as the order lists them.
  // `stale`: the transaction couldn't be read again, so nothing here splits it. `onCard`: drawn on a card (the panel
  // beside the list), so the receipt sits on a darker inset; on a page it takes the card's colour instead.
  // `onedit`: open the split editor (with the button to give focus back to). `showsSplit` is set while the split by
  // items shows here, with its own Edit split. Call loadCategories() before showing it.
  let { t, family, stale = false, onCard = false, onchanged, onedit, showsSplit = $bindable(false) }: {
    t: Tx & { retail: NonNullable<Tx["retail"]> }; family?: string[]; stale?: boolean; onCard?: boolean;
    onchanged: () => void; onedit?: (from: HTMLButtonElement | null) => void; showsSplit?: boolean;
  } = $props();

  const view = new OrderView(() => t.retail.order_id ?? "", () => onchanged);
  view.load();

  const o = $derived(view.order);
  const email = $derived(!!o && isReceipt(o));
  // This transaction's charge in the order; the others are another transaction's (or none's yet).
  const mine = $derived(o?.charges.find((c) => c.tx_id === t.id));
  const others = $derived(o?.charges.filter((c) => c !== mine) ?? []);
  // One line per category: Edit split can leave two parts in one (with different notes), and this is a summary by
  // category, so their amounts are added up, in cents so nothing drifts.
  const splitParts = $derived.by(() => {
    if (!t.is_split || mine?.applied !== "split") return [];
    const cents = new Map<string | null, number>();
    for (const s of t.splits ?? []) cents.set(s.category, (cents.get(s.category) ?? 0) + Math.round(s.amount * 100));
    return [...cents].map(([category, c]) => ({ category, amount: c / 100 }));
  });
  // While the receipt loads, a split transaction's split is taken to be its items' (the usual case), so the row's own
  // Split button doesn't show and then go; a receipt that couldn't be loaded leaves it to the row.
  $effect(() => { showsSplit = o ? splitParts.length > 0 : !view.failed && !!t.is_split; });
  const extra = $derived(!o ? "" : o.shipping ? " + tax & shipping" : o.tax ? " + tax" : "");
  // Whether a line's item count is exact from what the panel has. The rule is runway/domain/retail/split.py's: `allocate`
  // spreads this charge over the items with a price above zero (`apply` has already left the others out), and `_shipment`
  // narrows them to the items of one shipment when the charge is less than the order's total; an item with no category
  // goes into a fallback line that nothing in the reply names. So the count is known only when every item has a category
  // and a price, and the charge is the whole order; otherwise a line shows its amount alone.
  const countsKnown = $derived(!!o && o.items.every((x) => x.category && x.amount > 0)
    && (!o.total || Math.abs(t.amount) >= o.total - 0.01));
  function count(category: string | null | undefined) {
    if (!countsKnown) return undefined;
    const n = (o?.items ?? []).filter((x) => x.category === category).length;
    return n ? `${n} item${n === 1 ? "" : "s"}${extra}` : undefined;
  }
  // The split is still what the items make it: every item is counted (countsKnown), the split has their categories and
  // each part is its items' share of the charge to the cent (the server rounds each down or up to add up: split.py).
  const merged = $derived.by(() => {
    if (!o || !splitParts.length || !countsKnown) return false;
    const own = new Map<string, number>();
    for (const x of o.items) own.set(x.category!, (own.get(x.category!) ?? 0) + Math.round(x.amount * 100));
    const all = [...own.values()].reduce((n, c) => n + c, 0);
    const charge = Math.abs(Math.round(t.amount * 100));
    return own.size === splitParts.length && splitParts.every((p) => {
      const c = own.get(p.category ?? "");
      return c !== undefined && Math.abs(Math.abs(p.amount) * 100 - charge * c / all) <= 1;
    });
  });
  const when = $derived(o?.placed ? fmtDate(o.placed, { month: "short", day: "numeric" }) : "");
  const sub = $derived(!o ? "" : [email ? "Email receipt" : o.payment || "", when, mine?.applied === "category" ? "categorized by its items" : ""]
    .filter(Boolean).join(" · "));
  const surface = $derived(onCard ? "bg-black/25" : "bg-card");

  // Split by items: what failed is said here, with a retry; the transaction stays as it was (the server splits it in one
  // go or not at all). `was` is kept while the details are open, for Undo split.
  let applying = $state(false);
  let applyError = $state("");
  let was = $state<Undoable["was"] | null>(null);
  let editButton = $state<HTMLButtonElement | null>(null);
  async function splitByItems() {
    if (!mine || applying) return;
    const id = mine.id;
    applying = true; applyError = "";
    const r = await view.undoablePost(chargePath(id, "apply"), chargePath(id, "restore"), undefined, () => "Split by items",
      (m) => (applyError = m));
    applying = false;
    if (r) was = r.was;
  }
  async function undoSplit() {
    const id = mine?.id, back = was;
    if (!id || !back) return;
    await act(async () => {
      await api(chargePath(id, "restore"), { method: "POST", body: { was: back } });
      was = null;
      toast("Split undone");
      view.changed();
    });
  }
  function notThis() {
    if (!mine || !o) return;
    view.undoablePost(chargePath(mine.id, "unlink"), chargePath(mine.id, "restore"), undefined, () => "Unmatched, and the transaction is back as it was");
  }
  const staleTitle = "Refresh this transaction first";
  const btn = "min-h-10 flex-1 cursor-pointer rounded-[12px] bg-card-2 px-3.5 text-sm font-medium text-ink outline-none hover:bg-card-2/80 focus-visible:ring-2 focus-visible:ring-link disabled:cursor-default disabled:opacity-50 phone:min-h-11";
  const link = "inline-flex min-h-9 items-center rounded-lg px-1 text-[13px] font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link disabled:opacity-50 phone:min-h-11";
</script>

{#snippet editSplit()}
  <button type="button" bind:this={editButton} class={btn} disabled={stale} title={stale ? staleTitle : undefined}
    onclick={() => onedit?.(editButton)}>Edit split</button>
{/snippet}
{#snippet undoButton()}
  <button type="button" class={btn} onclick={undoSplit}>Undo split</button>
{/snippet}
{#snippet notThisButton()}
  <button type="button" class={btn} title={email ? "This receipt isn't this transaction's" : "This charge isn't this transaction"}
    onclick={notThis}>{unlinkText(o!)}</button>
{/snippet}

<div class="flex flex-col gap-4" data-receipt>
  {#if view.failed && !o}
    <p class="rounded-xl bg-muted px-3 py-2 text-sm" role="alert">Couldn’t load the receipt: {view.failed}
      <Button variant="link" size="sm" class="h-auto p-0" onclick={view.load}>Retry</Button></p>
  {:else if !o}
    <div class="h-24 animate-pulse rounded-xl bg-muted motion-reduce:animate-none" role="status" aria-busy="true"><span class="sr-only">Loading the receipt…</span></div>
  {:else}
    {#if splitParts.length && !merged}
      <section aria-labelledby={`split-${t.id}`} data-receipt-split>
        <h4 id={`split-${t.id}`} class="text-[13px] leading-[18px] font-medium text-ink">Split by receipt items</h4>
        <StackedBar label="Split by receipt items" height={12}
          segments={splitParts.map((s, i) => ({ label: s.category ?? "", value: Math.abs(s.amount), color: BLUES[i % BLUES.length] }))} />
        <ul class="mt-1.5 flex flex-col [&>*+*]:shadow-[inset_0_1px_0_var(--border)]">
          {#each splitParts as s, i (s.category)}
            {@const n = count(s.category)}
            <li class="flex min-h-[42px] items-center gap-3 py-1.5">
              <i class="size-2.5 shrink-0 rounded-[3px]" style:background={BLUES[i % BLUES.length]} aria-hidden="true"></i>
              <span class="min-w-0 flex-1"><span class="block truncate text-[15px] leading-5 text-ink">{s.category}</span>
                {#if n}<span class="block truncate text-[13px] leading-[18px] text-ink-2">{n}</span>{/if}</span>
              <Amount value={s.amount} class="text-[15px] font-medium" />
            </li>
          {/each}
        </ul>
        <div class="mt-2.5 flex gap-2">
          {@render editSplit()}
          {#if was}{@render undoButton()}{/if}
        </div>
      </section>
    {/if}

    <section class="flex flex-col gap-3" aria-label={merged ? "Split by receipt items" : email ? "Receipt from Gmail" : storeName(o)}
      data-receipt-split={merged ? "" : undefined}>
      {#if !merged}
        <div class="flex items-center gap-2 px-1">
          <span class="text-ink-2">{#if email}<Mail class="size-4" aria-hidden="true" />{:else}<Receipt class="size-4" aria-hidden="true" />{/if}</span>
          <span class="min-w-0 flex-1 text-[13px]">
            <b class="block truncate font-medium text-ink">{email ? "Receipt from Gmail" : storeName(o)}</b>
            {#if sub}<span class="block truncate leading-[18px] text-ink-2 tabular-nums">{sub}</span>{/if}
          </span>
        </div>
      {/if}
      {#if view.failed}<p class="px-1 text-xs text-ink-2" role="alert">Couldn’t refresh this receipt · <Button variant="link" size="sm" class="h-auto p-0 text-xs" onclick={view.load}>Retry</Button></p>{/if}

      {#if merged}
        <OrderItems {view} order={o} {family} {surface} parts={splitParts}>
          {#snippet head()}
            <div class="px-4 pt-3.5 pb-1.5">
              <h4 class="text-[15px] font-semibold text-ink">Split by receipt items</h4>
              <p class="mt-0.5 text-[13px] text-ink-2">{[`${email ? "Email receipt" : storeName(o!)}${when ? `, ${when}` : ""}`,
                o!.shipping ? "tax & shipping included" : o!.tax ? "tax included" : ""].filter(Boolean).join(" · ")}</p>
            </div>
          {/snippet}
          {#snippet actions()}
            {@render editSplit()}
            {#if was}{@render undoButton()}{:else if mine}{@render notThisButton()}{/if}
          {/snippet}
        </OrderItems>
      {:else}
        <OrderItems {view} order={o} {family} {surface}>
          {#snippet actions()}
            {#if mine && mine.amount < 0 && !mine.applied && o!.items.length}
              <button type="button" class={btn} disabled={stale || applying} title={stale ? staleTitle : "Replace the category you set with the receipt's items"}
                onclick={splitByItems}>{applying ? "Splitting…" : "Split by items"}</button>
            {/if}
            {#if mine}{@render notThisButton()}{/if}
          {/snippet}
        </OrderItems>
      {/if}
      {#if applyError}
        <p class="px-1 text-xs text-destructive" role="alert">Couldn’t split it by items, so it’s as it was: {applyError}
          <Button variant="link" size="sm" class="h-auto p-0 text-xs" disabled={stale} onclick={splitByItems}>Retry</Button></p>
      {/if}

      {#if others.length}
        <div class={cn("flex flex-col gap-2 rounded-2xl px-4 py-3 text-[13px]", surface)}>
          <span class="text-ink-2">Other charges for this order</span>
          {#each others as c (c.id)}
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span class="text-ink-2 tabular-nums">{c.amount > 0 ? "Refund" : "Charged"} {fmtDate(c.date)} · {fmt(Math.abs(c.amount))}</span>
              {#if c.tx_id}
                <span class="text-ink">→ {c.payee || c.description || ""} {c.posted ? fmtDate(c.posted) : ""}</span>
              {:else}
                <button type="button" class={cn(link, "ml-auto")} disabled={!!view.picking[c.id]} onclick={() => view.pick(c.id)}>Pick one…</button>
              {/if}
            </div>
            {#if view.picking[c.id]}
              {#await view.picking[c.id] then list}
                <div class="flex flex-col items-start gap-1 pl-4">
                  {#each list as x (x.id)}
                    <button type="button" class={link} onclick={() => view.post(chargePath(c.id, "link"), { tx_id: x.id }, "Matched")}>
                      {fmtDate(x.posted)} · {x.payee || x.description} · {fmt(x.amount)}</button>
                  {:else}
                    <span class="text-xs text-ink-2">No transactions near that date and amount.</span>
                  {/each}
                </div>
              {/await}
            {/if}
          {/each}
        </div>
      {/if}
    </section>
  {/if}
</div>
