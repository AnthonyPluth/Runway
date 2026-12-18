<script lang="ts" module>
  export type Segment = { label: string; value: number; color: string };
  /** The mock's blues for a bar's segments, in turn (assets by type; a split's categories). */
  export const BLUES = ["#6e9bff", "#4a6fc4", "#8fb2ff", "#33508f"];
</script>

<script lang="ts">
  import { pct } from "$lib/format";
  import { cn } from "$lib/utils";

  // A bar split in proportion to its segments, 2px apart (assets against liabilities; an allocation). Segments of zero or less
  // are left out; each grows by its share of the total, so fractions fill the bar too. It reads as one image with the segments listed ("Assets 80%, Liabilities 20%"); `legend` also draws
  // them under the bar, wrapping to the next line when they don't fit.
  let { segments, label, legend = false, height = 10, class: className }: {
    segments: Segment[]; label: string; legend?: boolean; height?: number; class?: string;
  } = $props();
  const shown = $derived(segments.filter((s) => s.value > 0));
  const total = $derived(shown.reduce((t, s) => t + s.value, 0));
  const summary = $derived(shown.map((s) => `${s.label} ${pct(s.value / total)}`).join(", "));
</script>

<div class={cn("mt-2.5", className)}>
  <div class="flex gap-0.5 overflow-hidden rounded-full" style:height={`${height}px`} role="img" aria-label={`${label}: ${summary}`}>
    {#each shown as s (s.label)}<span class="block" style:flex={s.value / total} style:background={s.color}></span>{/each}
  </div>
  {#if legend}
    <ul class="mt-2 flex flex-wrap gap-x-3.5 gap-y-1 text-xs text-ink-2">
      {#each shown as s (s.label)}
        <li class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px]" style:background={s.color} aria-hidden="true"></span>{s.label} {pct(s.value / total)}</li>
      {/each}
    </ul>
  {/if}
</div>
