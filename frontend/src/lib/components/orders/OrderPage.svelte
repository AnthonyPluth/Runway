<script lang="ts">
  import * as Sheet from "$lib/components/ui/sheet";
  import { viewport } from "$lib/phone.svelte";
  import { tick, untrack } from "svelte";
  import OrderDetail from "./OrderDetail.svelte";
  import { closeOrder, orderChanged, orderClosed, orderId } from "./orderPage.svelte";

  // The order the address asks for (orderPage.svelte.ts): on a phone a page in Settings' place, whose way back is the
  // header's arrow; on a computer or tablet a sheet from the right. Settings draws it, and hides itself under the page.
  const id = $derived(orderId());
  const phone = $derived(viewport.phone);
  // The one the sheet shows while it slides away, once the address has moved on.
  let last = "";
  const current = $derived.by(() => (id ? (last = id) : last));

  let el = $state<HTMLElement | null>(null);
  const focusRow = (order: string) => [...document.querySelectorAll<HTMLElement>("[data-order]")]
    .find((r) => r.dataset.order === order)?.focus({ preventScroll: true });
  // On a phone: opening starts the page at its top with the keyboard on it; closing puts Settings back where it was,
  // and the keyboard on the order's row. (The sheet does its own focus.)
  let wasOpen = "";
  $effect(() => {
    const now = id;
    untrack(() => {
      const before = wasOpen;
      wasOpen = now;
      if (now && !before) {
        if (!phone) return;
        window.scrollTo(0, 0);
        tick().then(() => el?.focus({ preventScroll: true }));
      } else if (!now && before) {
        const y = orderClosed();
        if (phone) tick().then(() => { window.scrollTo(0, y); focusRow(before); });
      }
    });
  });
</script>

{#if id && phone}
  <section bind:this={el} tabindex="-1" aria-label="Order" class="outline-none" data-order-page>
    {#key id}<OrderDetail orderId={id} page onchange={orderChanged} />{/key}
  </section>
{/if}

<Sheet.Root bind:open={() => !!id && !phone, (o) => { if (!o) closeOrder(); }}>
  <Sheet.Content class="gap-3.5 bg-background px-5 py-3.5" data-order-page onCloseAutoFocus={(e) => { e.preventDefault(); focusRow(current); }}>
    <Sheet.Title class="pr-10 text-base font-semibold">Order</Sheet.Title>
    {#key current}<OrderDetail orderId={current} page onchange={orderChanged} />{/key}
  </Sheet.Content>
</Sheet.Root>
