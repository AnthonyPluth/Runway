<script lang="ts">
  import CategorySelect from "$lib/components/CategorySelect.svelte";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import { Button } from "$lib/components/ui/button";
  import { catLook } from "$lib/categories.svelte";
  import { barWidth, fmt } from "$lib/format";
  import { cn } from "$lib/utils";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import type { Snippet } from "svelte";
  import { itemName, numberLine, orderLinkText, shortName, type RetailOrder } from "./retail";
  import type { OrderView } from "./order.svelte";

  // An order's items by category, largest total first (OrderDetail under a row or on the order's page, ReceiptPanel in a
  // transaction's details): each category a button that opens its items, and pressing an item picks its category, which
  // applies to it in every order. Items with none come first, in a card of their own. Under them the order's lines, the
  // store's number for it and the link there.
  // `family`: from a list filtered by a category, that category and its subcategories. Only their items show (all of them
  // a click away), with an estimate of their share of the tax and shipping, as the transaction's part counts it.
  // `parts`: a transaction split by these items: each category's part of it in place of its items' total, with the share
  // of tax and shipping that makes them add up, and the parts' total in place of the order's lines.
  // `surface`: what the cards are drawn on. `head` and `actions` go at the top and the bottom of the categories' card.
  let { view, order, family, parts, surface, head, actions }: {
    view: OrderView; order: RetailOrder; family?: string[]; parts?: { category: string | null; amount: number }[];
    surface: string; head?: Snippet; actions?: Snippet;
  } = $props();

  type Item = RetailOrder["items"][number];
  const uid = $props.id();
  let showAll = $state(false);
  let open = $state<string[]>([]);
  const toggle = (c: string) => (open = open.includes(c) ? open.filter((x) => x !== c) : [...open, c]);
  const hovers = typeof matchMedia === "function" && matchMedia("(hover: hover)").matches;

  const cents = (n: number) => Math.round(n * 100);
  const mine = $derived(family?.length ? order.items.filter((x) => x.category && family.includes(x.category)) : []);
  const shown = $derived(mine.length && !showAll ? mine : order.items);
  const loose = $derived(shown.filter((x) => !x.category));
  const groups = $derived.by(() => {
    const by = new Map<string, Item[]>();
    for (const i of shown) if (i.category) by.set(i.category, [...(by.get(i.category) ?? []), i]);
    return [...by].map(([category, items]) => {
      const own = items.reduce((n, i) => n + cents(i.amount), 0);
      const part = parts?.find((p) => p.category === category);
      const total = part ? Math.abs(cents(part.amount)) : own;
      return { category, items, amount: total / 100, share: (total - own) / 100 };
    }).sort((a, b) => b.amount - a.amount);
  });
  const largest = $derived(Math.max(0, ...groups.map((g) => g.amount)));
  const total = $derived(parts ? parts.reduce((n, p) => n + Math.abs(cents(p.amount)), 0) / 100 : order.total);
  const extraName = $derived(order.shipping ? "tax & shipping" : "tax");
  // Their share of the tax and shipping (less any discount): the order's total over its items, in proportion.
  function extras(sum: number): string {
    if (order.total == null || !order.subtotal || order.subtotal <= 0) return "+ tax & shipping";
    const share = sum * (order.total - order.subtotal) / order.subtotal;
    return cents(share) > 0 ? `+ ~${fmt(share)} tax & shipping` : "";
  }
  const number = $derived(numberLine(order));
  const suggestionFor = (i: Item) => view.suggestions[i.id];
  const button = "min-h-11 min-w-0 flex-1 cursor-pointer rounded-[12px] bg-card-2 px-3.5 text-sm font-medium outline-none hover:bg-card-2/80 focus-visible:ring-2 focus-visible:ring-link disabled:cursor-default disabled:opacity-50";
  const link = "inline-flex min-h-9 shrink-0 cursor-pointer items-center rounded-lg text-sm font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link phone:min-h-11";
</script>

{#snippet label(i: Item)}
  <span class="min-w-0 flex-1 truncate text-[15px] text-ink" title={i.title}>{#if i.quantity > 1}<span class="text-ink-3 tabular-nums">{`${i.quantity}× `}</span>{/if}{itemName(order.retailer, i.title)}</span>
{/snippet}
{#snippet suggest()}
  <button type="button" class={cn(button, "text-link")} aria-label={view.asking ? "Suggesting…" : "Suggest categories"} aria-busy={view.asking || undefined}
    disabled={view.asking} title="For the items with no category; it can propose a new one" onclick={view.suggest}>{view.asking ? "Suggesting…" : "Suggest"}</button>
{/snippet}
{#snippet line(name: string, value: number, strong = false)}
  <div class="flex min-h-[30px] items-center justify-between gap-3">
    <span class={cn("text-sm", strong ? "font-semibold text-ink" : "text-ink-2")}>{name}</span>
    <Amount {value} signed={false} class={strong ? "text-[15px] font-semibold text-ink" : "text-sm text-ink-2"} />
  </div>
{/snippet}

<div class="flex min-w-0 flex-col gap-3.5" data-order-items>
  {#if order.items.length}
    {#if loose.length}
      <div class={cn("flex flex-col gap-2.5 rounded-2xl px-4 pt-3 pb-3.5", surface)} data-needs-category>
        <p class="text-sm font-medium text-warning">{loose.length === 1 ? "1 item needs a category" : `${loose.length} items need a category`}</p>
        {#each loose as i (i.id)}
          <div class="flex flex-col gap-2.5">
            <div class="flex items-center gap-3">{@render label(i)}<Amount value={i.amount} signed={false} class="text-[15px] text-ink" /></div>
            <div class="flex gap-2">
              <CategorySelect value="" label={`Category for ${itemName(order.retailer, i.title)}`} class={cn(button, "text-ink")}
                onchange={(v) => v && view.setItemCategory({ id: i.id, title: itemName(order.retailer, i.title) }, v)}>Choose category</CategorySelect>
              {#if loose.length === 1}{@render suggest()}{/if}
            </div>
            {#if suggestionFor(i)}
              {@const s = suggestionFor(i)}
              <Button size="sm" variant="outline" class="h-auto min-h-9 justify-start py-1 text-left text-xs whitespace-normal phone:min-h-11"
                aria-label={`${s.new_category ? `Create ${s.new_category.name} and use it` : `Use ${s.category}`} for ${itemName(order.retailer, i.title)}`}
                onclick={() => view.useSuggestion(s)}>{s.new_category ? `New: ${s.new_category.name}` : `Use ${s.category}`}</Button>
            {/if}
          </div>
        {/each}
        {#if loose.length > 1}<div class="flex">{@render suggest()}</div>{/if}
      </div>
    {/if}

    <div class={cn("overflow-hidden rounded-2xl", surface)}>
      {@render head?.()}
      {#each groups as g, n (g.category)}
        {@const isOpen = open.includes(g.category)}
        <div class={cn(n > 0 && "border-t border-border")} data-order-category={g.category}>
          <button type="button" aria-expanded={isOpen} aria-controls={isOpen ? `${uid}-${n}` : undefined} onclick={() => toggle(g.category)}
            class="flex w-full cursor-pointer items-center gap-3 px-4 py-3 text-left outline-none hover:bg-white/[0.03] focus-visible:ring-2 focus-visible:ring-link focus-visible:ring-inset">
            <span aria-hidden="true" class="flex size-10 shrink-0 items-center justify-center rounded-[12px] bg-card-2 text-lg">{catLook(g.category).icon}</span>
            <span class="flex min-w-0 flex-1 flex-col gap-[7px]">
              <span class="flex items-baseline justify-between gap-3">
                <span class="min-w-0 truncate text-[15px] font-semibold text-ink">{g.category}</span>
                <Amount value={g.amount} signed={false} class="text-[15px] font-semibold text-ink" />
              </span>
              <span aria-hidden="true" class="block h-1 rounded-full bg-card-2"><span class="block h-1 rounded-full bg-primary" style:width={barWidth(largest ? g.amount / largest : 0)}></span></span>
              {#if !isOpen}<span class="truncate text-[13px] text-ink-2" data-names>{g.items.map((i) => shortName(order.retailer, i.title)).join(", ")}</span>{/if}
            </span>
            <ChevronRight class={cn("size-4 shrink-0 text-ink-3", isOpen && "rotate-90")} aria-hidden="true" />
          </button>
          {#if isOpen}
            <ul id={`${uid}-${n}`} class="pb-2" aria-label={`${g.category} items`}>
              {#each g.items as i (i.id)}
                <!-- The picker's button covers the row, so the whole row is the target and the name and price stay text. -->
                <li class="relative flex min-h-11 items-center gap-3 py-1 pr-11 pl-[68px]">
                  {@render label(i)}
                  <span id={`${uid}-price-${i.id}`}><Amount value={i.amount} signed={false} class="text-[15px] text-ink" /></span>
                  <CategorySelect value={i.category ?? ""} label={`Category for ${itemName(order.retailer, i.title)}`} describedby={`${uid}-price-${i.id}`}
                    class="absolute inset-0 w-full hover:bg-white/[0.03] focus-visible:ring-2 focus-visible:ring-link focus-visible:ring-inset"
                    onchange={(v) => v && view.setItemCategory({ id: i.id, title: itemName(order.retailer, i.title) }, v)}>
                    <!-- Nothing drawn: with no content at all the picker would show its own button over the row. -->
                    <span></span>
                  </CategorySelect>
                </li>
              {/each}
              {#if parts && cents(g.share) !== 0}
                <li class="flex min-h-8 items-center gap-3 pr-11 pb-1 pl-[68px]">
                  <span class="flex-1 text-sm text-ink-2">Share of {extraName}</span>
                  <Amount value={g.share} signed={false} class="text-sm text-ink-2" />
                </li>
              {/if}
            </ul>
          {/if}
        </div>
      {/each}

      {#if mine.length}
        <div class="flex flex-wrap items-center gap-x-3 border-t border-border px-4 text-[13px] text-ink-2">
          {#if !showAll && !parts}<span class="tabular-nums">{extras(mine.reduce((n, x) => n + x.amount, 0))}</span>{/if}
          {#if mine.length < order.items.length}
            <button type="button" class={cn(link, "ml-auto text-[13px]")} onclick={() => (showAll = !showAll)}>
              {showAll ? `Only the ${family![0]} items` : `Show all ${order.items.length} items`}</button>
          {/if}
        </div>
      {/if}

      <div class="border-t border-border px-4 pt-2.5 pb-3" data-order-totals>
        {#if !parts}
          {#if order.subtotal != null}{@render line("Items", order.subtotal)}{/if}
          {#if order.shipping}{@render line("Shipping", order.shipping)}{/if}
          {#if order.tax != null}{@render line("Tax", order.tax)}{/if}
        {/if}
        {#if total != null}{@render line("Total", total, true)}{/if}
        {#if actions}<div class="mt-2.5 flex flex-wrap gap-2 empty:hidden">{@render actions()}</div>{/if}
      </div>
    </div>
  {:else}
    <div class={cn("flex flex-col gap-3 rounded-2xl px-4 py-3.5", surface)}>
      <p class="text-sm text-ink-2">{order.details ? (order.retailer === "receipt" ? "No items on this receipt." : "No items in this order.") : "Runway hasn't read this order's items yet; they come with the next import."}</p>
      {#if actions}<div class="flex flex-wrap gap-2 empty:hidden">{@render actions()}</div>{/if}
    </div>
  {/if}

  <div class="flex flex-col gap-0.5 px-1">
    <!-- One of the few lines spelled out: without it a pick here looks like it changes only this order. -->
    {#if order.items.length}<p class="text-[13px] leading-[18px] text-ink-3">{hovers ? "Click" : "Tap"} an item to change its category. It applies in every order.</p>{/if}
    {#if number || order.url}
      <div class="flex min-h-11 items-center justify-between gap-3">
        <span class="min-w-0 truncate text-[13px] text-ink-3 tabular-nums">{number}</span>
        {#if order.url}<a class={link} href={order.url} target="_blank" rel="noopener noreferrer">{orderLinkText(order)}</a>{/if}
      </div>
    {/if}
  </div>
</div>
