<script lang="ts">
  import type { Snippet } from "svelte";
  import { cn } from "$lib/utils";

  // A small rounded label with a dot, like the "Needs attention" pill: the dot and text in the attention amber, on a tint of it,
  // or (`tone="quiet"`) in the muted surface. Given `onclick` it is a button, 44px tall on a phone with a focus ring.
  let { tone = "attention", onclick, children, class: className }: {
    tone?: "attention" | "quiet"; onclick?: () => void; children: Snippet; class?: string;
  } = $props();
  const look = $derived(tone === "attention" ? "bg-warning/15 text-warning" : "bg-card-2 text-ink-2");
  const base = "inline-flex h-[30px] items-center gap-1.5 rounded-full px-2.5 text-[13px] font-medium whitespace-nowrap";
</script>

{#if onclick}
  <button type="button" {onclick} class={cn(base, look, "outline-none focus-visible:ring-2 focus-visible:ring-link phone:min-h-11", className)}>
    <span class="size-[7px] shrink-0 rounded-full bg-current" aria-hidden="true"></span>{@render children()}
  </button>
{:else}
  <span class={cn(base, look, className)}>
    <span class="size-[7px] shrink-0 rounded-full bg-current" aria-hidden="true"></span>{@render children()}
  </span>
{/if}
