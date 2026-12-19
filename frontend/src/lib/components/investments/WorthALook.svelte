<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { cn } from "$lib/utils";
  import type { Investments } from "./types";

  // The checks that aren't fine: a card each (amber title for "worth a look", muted for a note). When all are fine,
  // one line says so instead. What the checks compute is the server's (`xray`); this only picks what to show.
  let { checks }: { checks: Investments["xray"] } = $props();
  const open = $derived(checks.filter((c) => !c.ok));
</script>

{#if open.length}
  <section class={CARD} data-testid="worth-a-look">
    <CardHeader title="Worth a look" />
    <ul class="grid gap-2 md:grid-cols-2 wide:grid-cols-3">
      {#each open as c (c.name)}
        <li class="rounded-xl bg-card-2 p-3" data-testid="check-card">
          <p class={cn("text-[15px] leading-5 font-medium", c.info ? "text-ink-2" : "text-warning")}>{c.name}</p>
          <p class="mt-1 text-[13px] leading-[18px] text-ink-2">{c.detail}</p>
        </li>
      {/each}
    </ul>
  </section>
{:else if checks.length}
  <p class="px-1 text-[13px] text-ink-2" data-testid="checks-fine">All checks look fine</p>
{/if}
