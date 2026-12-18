<script lang="ts">
  import CatIcon from "$lib/components/CatIcon.svelte";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import type { Tx } from "$lib/components/transactions/types";
  import { apiCall } from "$lib/contract";
  import { CARD } from "./cards";

  // The transactions waiting for review (Transactions' To review queue, the same request): the first three, each a link to
  // the queue, and "Review all N". Nothing to review, or a queue that can't load, leaves the card out: the queue is still on
  // Transactions, and Needs attention counts it.
  const queue = apiCall<"GET /api/transactions">(`/api/transactions?${new URLSearchParams({ review: "1", limit: "3", offset: "0" })}`)
    .then((r) => ({ items: r.items.filter((t: Tx) => t.needs_review).slice(0, 3), total: r.total }));
</script>

{#await queue then q}
  {#if q.items.length}
    <section class={CARD} data-testid="review-card">
      <CardHeader title="Transactions to review" link={`Review all ${q.total}`} href="#review" />
      <ul class="[&>li+li]:border-t [&>li+li]:border-border">
        {#each q.items as t (t.id)}
          <li>
            <a href="#review" class="flex min-h-12 items-center gap-3 rounded-lg py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-link">
              <span class="grid size-[34px] shrink-0 place-items-center rounded-[10px] bg-card-2"><CatIcon name={t.category} size={20} /></span>
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[15px] leading-5 text-ink">{t.payee || t.description || ""}</span>
                {#if t.category}<span class="block truncate text-[13px] leading-[18px] text-ink-2">{t.category}</span>
                {:else}<span class="block truncate text-[13px] leading-[18px] text-warning">Choose category</span>{/if}
              </span>
              <Amount value={t.amount} class="text-[15px] font-medium" />
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
{:catch}
  <!-- Left out: see above. -->
{/await}
