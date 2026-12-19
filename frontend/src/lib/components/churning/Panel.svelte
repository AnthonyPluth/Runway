<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import { cn } from "$lib/utils";
  import type { Snippet } from "svelte";

  // One section of Cards & rewards as the redesign draws a card: the surface, a title row (an action or two on the right)
  // and the section's own rows under it. `busy`: the section's own data is loading again, so what's drawn is held still and
  // dimmed until the new answer replaces it. `quiet`: a section put away (closed, paid), at the redesign's 80%.
  let { title, id, busy = false, quiet = false, class: className, action, children }: {
    title: string; id?: string; busy?: boolean; quiet?: boolean; class?: string; action?: Snippet; children: Snippet;
  } = $props();
  const heading = $props.id();
</script>

<section {id} class={cn(CARD, "mb-4 transition-opacity", quiet && "opacity-80", busy && "opacity-60", className)} aria-labelledby={heading} aria-busy={busy}>
  <div class="mb-1.5 flex min-h-8 flex-wrap items-center justify-between gap-x-3 gap-y-1">
    <h3 id={heading} class="min-w-0 truncate text-[15px] font-semibold text-ink">{title}</h3>
    {#if action}<div class="flex shrink-0 flex-wrap items-center gap-2">{@render action()}</div>{/if}
  </div>
  {@render children()}
</section>
