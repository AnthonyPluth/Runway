<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { countLabel } from "$lib/components/overview/attention";
  import { cn } from "$lib/utils";
  import { attentionStale, currentCount, loadAttention, openSheet } from "./shell.svelte";

  // How many things need attention, opening them (Needs attention: a sheet on a phone, a drawer on a computer). On a computer
  // a button, "3 need you"; on a phone (`phone`) a pill with the count in a 44px target, named "3 things need attention". The dot is amber while anything
  // needs you, grey when nothing does. Nothing shows until the count is known. When loading it again failed, the count is
  // the earlier one: the dot is hollow, and the button says "out of date" (the pill, in its name); the sheet offers Try again.
  let { phone = false }: { phone?: boolean } = $props();
  $effect(() => { void app.version; if (app.state) loadAttention(); });
  const count = $derived(currentCount());
  const stale = $derived(attentionStale());
  const ring = "outline-none focus-visible:ring-2 focus-visible:ring-link";
</script>

{#if count !== null}
  {@const dot = cn("size-[7px] shrink-0 rounded-full", stale ? cn("border-[1.5px]", count ? "border-warning" : "border-ink-3") : count ? "bg-warning" : "bg-ink-3")}
  {#if phone}
    <button type="button" aria-label={`${count ? countLabel(count) : "Nothing needs attention"}${stale ? ", out of date" : ""}`} data-stale={stale || undefined} aria-haspopup="dialog" data-attention={count}
      onclick={(e) => openSheet("attention", e.currentTarget)} class={cn("flex h-11 min-w-11 cursor-pointer items-center justify-center rounded-full", ring)}>
      <span class="inline-flex h-[30px] items-center gap-1.5 rounded-full bg-card-2 px-2.5 text-[13px] font-medium text-ink tabular-nums" aria-hidden="true">
        <span class={dot}></span>{count}
      </span>
    </button>
  {:else}
    <!-- Named by what it says ("3 need you"), so the name a voice user speaks is the one on screen. -->
    <button type="button" aria-haspopup="dialog" data-attention={count} data-stale={stale || undefined}
      onclick={(e) => openSheet("attention", e.currentTarget)}
      class={cn("inline-flex h-10 shrink-0 cursor-pointer items-center gap-1.5 rounded-[10px] bg-card-2 px-3.5 text-sm font-medium text-ink tabular-nums", ring)}>
      <span class={dot} aria-hidden="true"></span>{count ? `${count} ${count === 1 ? "needs" : "need"} you` : "Nothing needs you"}
      {#if stale}<span class="text-[13px] font-normal text-ink-3">· out of date</span>{/if}
    </button>
  {/if}
{/if}
