<script lang="ts">
  import type { RecurringItem } from "$lib/components/recurring/types";
  import { Button } from "$lib/components/ui/button";
  import { cn } from "$lib/utils";
  import X from "@lucide/svelte/icons/x";
  import TxDetail from "./TxDetail.svelte";
  import type { Tx } from "./types";

  // A transaction's details (TxDetail) where the list's address puts them (detail.svelte.ts): a panel beside the list on a
  // computer (`side`), headed "Transaction" with a close button, and closed with Escape too; elsewhere a page in the
  // list's place, whose way back is the header's arrow on a phone (this keeps a close button on a tablet, which has none).
  // `t` is null while it loads, when there's no such transaction (`missing`: deleted, or a link to one that's gone), or
  // when it couldn't be loaded (`error`, with a Retry: `onretry`). `stale` is why the copy shown couldn't be read again
  // after a change (with a retry: `onrefresh`): it may be out of date, so it says so and the split editor stays shut.
  let { t, missing = false, error = "", stale = "", side = false, phone = false, recurring, family, onsave, onchanged, onpatched, onclose, onretry, onrefresh }: {
    t: Tx | null; missing?: boolean; error?: string; stale?: string; side?: boolean; phone?: boolean; recurring: RecurringItem[]; family?: string[];
    onsave: (t: Tx, category: string) => Promise<boolean | void>; onchanged: () => void; onpatched?: (t: Partial<Tx>) => void;
    onclose: () => void; onretry?: () => void; onrefresh?: () => void;
  } = $props();
  let el = $state<HTMLElement | null>(null);
  /** Put the keyboard on the details, so they're read first (not the first field: a phone's keyboard would cover them). */
  export const focus = () => el?.focus({ preventScroll: true });

  // Escape closes the panel unless something inside it takes Escape itself (a picker, a field's own). Popovers and dialogs
  // opened from it sit outside it, so their Escape never reaches here.
  function onkeydown(e: KeyboardEvent) {
    if (e.key !== "Escape" || e.defaultPrevented || !side) return;
    e.preventDefault();
    onclose();
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<section bind:this={el} data-tx-detail tabindex="-1" aria-labelledby="tx-detail-title" {onkeydown}
  class={cn("outline-none", side ? "sticky top-[76px] max-h-[calc(100dvh-92px)] overflow-y-auto rounded-2xl bg-card px-[18px] py-4" : "pb-4")}>
  <div class={cn("flex min-h-8 items-center justify-between gap-2", phone ? "sr-only" : "mb-3")}>
    <h2 id="tx-detail-title" class="text-[15px] font-semibold">Transaction</h2>
    {#if !phone}
      <button type="button" aria-label="Close" title="Close" onclick={onclose}
        class="-mr-2 flex size-10 cursor-pointer items-center justify-center rounded-full text-ink-3 outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-link">
        <X class="size-4" aria-hidden="true" /></button>
    {/if}
  </div>
  {#if t}
    {#if stale}
      <div role="alert" class="mb-3 rounded-xl bg-muted px-3 py-2 text-sm">
        <p>Couldn’t refresh this transaction, so what’s shown may be out of date: {stale}</p>
        <Button class="mt-2" variant="outline" size="sm" onclick={onrefresh}>Try again</Button>
      </div>
    {/if}
    {#key t.id}<TxDetail {t} stale={!!stale} {side} {recurring} {family} {onsave} {onchanged} {onpatched} {onclose} />{/key}
  {:else if error}
    <div role="alert" class="py-6 text-center text-sm">
      <p>Couldn’t load this transaction: {error}</p>
      <Button class="mt-3" variant="outline" onclick={onretry}>Try again</Button>
    </div>
  {:else if missing}
    <p class="py-6 text-center text-sm text-muted-foreground" role="status">This transaction isn’t here any more.</p>
    <div class="flex justify-center"><Button variant="outline" onclick={onclose}>Back to transactions</Button></div>
  {:else}
    <div class="h-40 animate-pulse rounded-xl bg-muted motion-reduce:animate-none" role="status" aria-busy="true"><span class="sr-only">Loading…</span></div>
  {/if}
</section>
