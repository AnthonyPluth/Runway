<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { currentPage, pageTitle, syncStatus } from "$lib/nav.svelte";
  import { cn } from "$lib/utils";
  import { closeDetail, detailId } from "$lib/components/transactions/detail.svelte";
  import { closeOrder, orderId } from "$lib/components/orders/orderPage.svelte";
  import ChevronLeft from "@lucide/svelte/icons/chevron-left";
  import CreditCard from "@lucide/svelte/icons/credit-card";
  import AttentionButton from "./AttentionButton.svelte";
  import { openSheet } from "./shell.svelte";

  // The page's header on a phone (a computer has TopBar): the title, on the Dashboard the sync line ("Synced 9:02 AM", a link
  // to the connections when something's wrong), what needs attention, and Which card?. A transaction's details are a page of
  // their own: "Transaction", with a back arrow to the list (as it was: detail.svelte.ts). So is a store order opened
  // from Settings: "Order", with a back arrow to Settings (orders/orderPage.svelte.ts).
  const detail = $derived(!!detailId());
  const order = $derived(!!orderId());
  const title = $derived(detail ? "Transaction" : order ? "Order" : pageTitle());
  const dashboard = $derived(currentPage() === "dashboard");
  const sync = $derived(syncStatus(app.state));
  const ring = "outline-none focus-visible:ring-2 focus-visible:ring-link";
</script>

<header class="mb-1 flex min-h-[52px] items-center gap-1 pl-1 desktop:hidden">
  {#if detail || order}
    <button type="button" aria-label={detail ? "Back to transactions" : "Back to Settings"} title="Back" onclick={detail ? closeDetail : closeOrder}
      class={cn("-ml-3 flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full text-ink", ring)}>
      <ChevronLeft class="size-[22px]" aria-hidden="true" /></button>
  {/if}
  <p class="min-w-0 flex-1 truncate text-[20px] leading-[26px] font-semibold tracking-[-0.01em] text-ink" data-testid="page-title">{title}</p>
  {#if dashboard && sync.text}
    {#if sync.href}
      <a href={sync.href} title={sync.title || undefined}
        class={cn("flex h-11 items-center px-1 text-[13px]", sync.tone === "bad" ? "text-destructive" : "text-warning", ring)}>{sync.text}</a>
    {:else}
      <span title={sync.title || undefined} class={cn("px-1 text-[13px]", sync.tone === "warn" ? "text-warning" : "text-ink-3")}>{sync.text}</span>
    {/if}
  {/if}
  <AttentionButton phone />
  <button type="button" aria-label="Which card to use" aria-haspopup="dialog" onclick={(e) => openSheet("which", e.currentTarget)}
    class={cn("flex h-11 min-w-11 cursor-pointer items-center justify-center rounded-full", ring)}>
    <span class="flex h-[30px] w-10 items-center justify-center rounded-full bg-link/16 text-link" aria-hidden="true"><CreditCard class="size-[18px]" /></span>
  </button>
</header>
