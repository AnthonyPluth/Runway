<script lang="ts">
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import { cn } from "$lib/utils";

  // The title row of a card: the title, and on the right a link ("See all ›"). The link is a real link when given an
  // `href` and a button when given `onaction`; with neither there is just the title. It is 44px tall on a phone (the
  // negative margin keeps the row's own height), and has a visible focus ring.
  let { title, link = "See all", href, onaction, class: className }: {
    title: string; link?: string; href?: string; onaction?: () => void; class?: string;
  } = $props();
  const cls = "-my-1.5 flex min-h-11 items-center gap-0.5 rounded-lg px-1 text-[13px] font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link";
</script>

<div class={cn("mb-1.5 flex min-h-8 items-center justify-between gap-2", className)}>
  <h3 class="min-w-0 truncate text-[15px] font-semibold text-ink">{title}</h3>
  {#if href}
    <a {href} class={cls}>{link}<ChevronRight class="size-3.5" aria-hidden="true" /></a>
  {:else if onaction}
    <button type="button" class={cls} onclick={onaction}>{link}<ChevronRight class="size-3.5" aria-hidden="true" /></button>
  {/if}
</div>
