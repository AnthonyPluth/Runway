<script lang="ts">
  import type { Component } from "svelte";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Amount from "./Amount.svelte";
  import { cn } from "$lib/utils";

  // One line of a list: an icon tile, two lines of text (the second lighter) and the amount on the right, in green when
  // money comes in. A link when given an `href`, a button when given `onclick`, otherwise a plain row. At least 48px tall,
  // so it is a comfortable tap target on a phone; long text is cut with an ellipsis rather than pushing the amount away.
  // `plain`: the amount is a total in whole dollars, with no sign or green (a merchant's money out), not a single movement.
  // `chevron`: a › at the end, for a row that leads on (Which card?'s list of the stores close by).
  let { icon: Icon, title, sub, amount, plain = false, chevron = false, href, onclick, class: className }: {
    icon?: Component<{ class?: string; "aria-hidden"?: "true" }>; title: string; sub?: string; amount?: number; plain?: boolean;
    chevron?: boolean; href?: string; onclick?: () => void; class?: string;
  } = $props();
  const base = "flex min-h-12 w-full items-center gap-3 py-1.5 text-left outline-none";
  const ring = "rounded-lg focus-visible:ring-2 focus-visible:ring-link";
</script>

{#snippet body()}
  {#if Icon}<span class="grid size-[34px] shrink-0 place-items-center rounded-[10px] bg-card-2 text-ink-2"><Icon class="size-[18px]" aria-hidden="true" /></span>{/if}
  <span class="min-w-0 flex-1">
    <span class="block truncate text-[15px] leading-5 text-ink">{title}</span>
    {#if sub}<span class="block truncate text-[13px] leading-[18px] text-ink-2">{sub}</span>{/if}
  </span>
  {#if amount !== undefined}<Amount value={amount} signed={!plain} cents={!plain} class="text-[15px] font-medium" />{/if}
  {#if chevron}<ChevronRight class="size-4 shrink-0 text-ink-3" aria-hidden="true" />{/if}
{/snippet}

{#if href}
  <a {href} class={cn(base, ring, className)}>{@render body()}</a>
{:else if onclick}
  <button type="button" {onclick} class={cn(base, ring, className)}>{@render body()}</button>
{:else}
  <div class={cn(base, className)}>{@render body()}</div>
{/if}
