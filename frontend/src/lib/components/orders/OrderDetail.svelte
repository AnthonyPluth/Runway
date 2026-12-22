<script lang="ts">
  import { route } from "$lib/app.svelte";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import { Button } from "$lib/components/ui/button";
  import { listHref, openDetail } from "$lib/components/transactions/detail.svelte";
  import { fmt, fmtDate } from "$lib/format";
  import { cn } from "$lib/utils";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import OrderItems from "./OrderItems.svelte";
  import { isReceipt, storeName, unlinkText, type RetailOrder } from "./retail";
  import { chargePath, OrderView } from "./order.svelte";
  import { closeOrder } from "./orderPage.svelte";

  // An Amazon, Target or Costco order, or an emailed receipt: the card charges it was paid with, then its items by
  // category (OrderItems). `onchange` runs after anything here changes a transaction.
  // `page`: the order's own page (OrderPage), headed by its store, date and total; under a row on Transactions the row
  // says those. `family`: from a list filtered by a category, that category and its subcategories.
  // Call loadCategories() before showing it.
  let { orderId, family, page = false, onchange }: { orderId: string; family?: string[]; page?: boolean; onchange?: () => void } = $props();

  const view = new OrderView(() => orderId, () => onchange);
  view.load();
  const { post, undoablePost, pick } = view;
  const surface = $derived(page ? "bg-card" : "bg-black/25");

  type Charge = RetailOrder["charges"][number];
  // What a charge's card says under its first line. With several charges, each starts with its own date and amount.
  function says(o: RetailOrder, c: Charge): string {
    const own = o.charges.length > 1 ? [fmtDate(c.date), `${fmt(Math.abs(c.amount))}${c.amount > 0 && !c.tx_id ? " refund" : ""}`] : [];
    const rest = c.tx_id ? [c.account_name || "", c.applied === "split" ? "split by items" : c.applied ? "categorized by items" : ""]
      : ["Not posted yet, or a card not in Runway"];
    return [...own, ...rest].filter(Boolean).join(" · ");
  }
  const matched = (c: Charge) => `${c.amount > 0 ? "Refund matched" : "Matched"} to ${[c.payee || c.description || "a transaction", c.posted ? fmtDate(c.posted) : ""].filter(Boolean).join(", ")}`;
  // The transaction's details: over the list when this is Transactions (keeping its filters), else their own address.
  const onList = () => route.page === "transactions" || route.page === "review";
  const txHref = (id: string) => (onList() ? listHref().replace(/(\?|$)/, `/${encodeURIComponent(id)}$1`) : `#transactions/${encodeURIComponent(id)}`);
  function openTx(e: MouseEvent, id: string) {
    if (!onList() || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    openDetail(id);
  }
  const link = "inline-flex min-h-9 cursor-pointer items-center rounded-lg px-1 text-[13px] font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link phone:min-h-11";
</script>

<div class="flex min-w-0 flex-col gap-3.5 text-sm">
  {#if view.missing}
    <div class="flex flex-col items-center gap-3 py-6 text-center">
      <p class="text-muted-foreground" role="status">This order isn’t here any more.</p>
      {#if page}<Button variant="outline" onclick={closeOrder}>Back to Settings</Button>{/if}
    </div>
  {:else if view.failed && !view.order}
    <p class="rounded-lg bg-muted/40 p-4 text-muted-foreground" role="alert">{view.failed} <Button variant="link" size="sm" class="h-auto p-0" onclick={view.load}>Retry</Button></p>
  {:else if !view.order}
    <div class="h-16 animate-pulse motion-reduce:animate-none rounded-md bg-muted" aria-busy="true"></div>
  {:else}
    {@const o = view.order}
    {#if view.failed}<p class="text-xs text-muted-foreground" role="alert">Couldn’t refresh this order · <Button variant="link" size="sm" class="h-auto p-0 text-xs" onclick={view.load}>Retry</Button></p>{/if}
    {#if page}
      <div class="flex items-center gap-3">
        <span aria-hidden="true" class="flex size-12 shrink-0 items-center justify-center rounded-[12px] bg-card-2 text-lg font-semibold text-ink-2">{storeName(o).charAt(0).toUpperCase()}</span>
        <div class="min-w-0 flex-1">
          <h3 class="truncate text-[17px] font-semibold text-ink">{storeName(o)}</h3>
          <p class="mt-0.5 text-sm text-ink-2 tabular-nums">{[o.placed ? fmtDate(o.placed, { month: "short", day: "numeric", year: "numeric" }) : "",
            isReceipt(o) ? "From your email receipt" : o.channel === "store" ? "In store" : "", isReceipt(o) ? "" : o.payment || ""].filter(Boolean).join(" · ")}</p>
        </div>
        {#if o.total != null}<Amount value={o.total} signed={false} class="text-[22px] font-semibold text-ink" />{/if}
      </div>
    {:else if isReceipt(o)}
      <p class="px-1 text-[13px] text-ink-2">From your email receipt</p>
    {/if}

    {#each o.charges as c (c.id)}
      <div class="flex flex-col" data-charge>
        {#if c.tx_id}
          <a href={txHref(c.tx_id)} onclick={(e) => openTx(e, c.tx_id!)}
            class={cn("flex min-h-[60px] items-center gap-3 rounded-2xl px-4 py-2.5 outline-none hover:bg-card-2/60 focus-visible:ring-2 focus-visible:ring-link", surface)}>
            <span class="min-w-0 flex-1">
              <span class="block text-[15px] font-medium text-ink">{matched(c)}</span>
              <span class="mt-0.5 block text-[13px] text-ink-2 tabular-nums">{says(o, c)}</span>
            </span>
            <ChevronRight class="size-4 shrink-0 text-ink-3" aria-hidden="true" />
          </a>
          <div class="flex flex-wrap justify-end gap-x-4 px-1">
            {#if c.amount < 0 && !c.applied && o.items.length}
              <button type="button" class={link} title="Replace the category you set with the order's items"
                onclick={() => undoablePost(chargePath(c.id, "apply"), chargePath(c.id, "restore"), undefined, () => "Split by items")}>Split by items</button>
            {/if}
            <button type="button" class={link} title={isReceipt(o) ? "This receipt isn't that transaction's" : "This charge isn't that transaction"}
              onclick={() => undoablePost(chargePath(c.id, "unlink"), chargePath(c.id, "restore"), undefined, () => "Unmatched, and the transaction is back as it was")}>{unlinkText(o)}</button>
          </div>
        {:else}
          <div class={cn("flex min-h-[60px] items-center gap-3 rounded-2xl py-2 pr-2 pl-4", surface)}>
            <div class="min-w-0 flex-1">
              <p class="flex items-center gap-2 text-[15px] font-medium text-ink"><span aria-hidden="true" class="size-2 shrink-0 rounded-full bg-warning"></span>No matching transaction</p>
              <p class="mt-0.5 pl-4 text-[13px] text-ink-2 tabular-nums">{says(o, c)}</p>
            </div>
            <button type="button" class="min-h-11 shrink-0 cursor-pointer rounded-[12px] bg-card-2 px-4 text-sm font-medium text-ink outline-none hover:bg-card-2/80 focus-visible:ring-2 focus-visible:ring-link disabled:cursor-default disabled:opacity-50"
              disabled={!!view.picking[c.id]} onclick={() => pick(c.id)}>Pick one</button>
          </div>
          {#if view.picking[c.id]}
            {#await view.picking[c.id] then list}
              <div class="flex flex-col items-start px-4 pt-1">
                {#each list as t (t.id)}
                  <button type="button" class={cn(link, "max-w-full text-left break-words")} onclick={() => post(chargePath(c.id, "link"), { tx_id: t.id }, "Matched")}>
                    <span class="min-w-0">{fmtDate(t.posted)} · {t.payee || t.description} · {fmt(t.amount)} <span class="text-ink-2">{t.account_name}</span></span>
                  </button>
                {:else}
                  <span class="py-1 text-xs text-muted-foreground">No transactions near that date and amount.</span>
                {/each}
              </div>
            {/await}
          {/if}
        {/if}
      </div>
    {:else}
      <p class="px-1 text-xs text-muted-foreground">No card charges for this order yet.</p>
    {/each}

    <OrderItems {view} order={o} {family} {surface} />
  {/if}
</div>
