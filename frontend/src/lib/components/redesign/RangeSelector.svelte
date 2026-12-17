<script lang="ts">
  import { cn } from "$lib/utils";

  // A chart's range as a group of toggle buttons (1M, 3M, 6M, 1Y, All), the chosen one pressed (`aria-pressed`). Each
  // button is 32px tall on desktop and 44px on a phone, and shows a focus ring.
  let { value = $bindable("1Y"), options = ["1M", "3M", "6M", "1Y", "All"], label = "Range", onchange, class: className }: {
    value?: string; options?: string[]; label?: string; onchange?: (v: string) => void; class?: string;
  } = $props();
  const pick = (o: string) => { value = o; onchange?.(o); };
</script>

<div class={cn("flex gap-0.5", className)} role="group" aria-label={label}>
  {#each options as o (o)}
    <button type="button" aria-pressed={o === value} onclick={() => pick(o)}
      class={cn("min-h-8 min-w-[38px] rounded-lg px-2 text-[13px] font-medium text-ink-3 outline-none focus-visible:ring-2 focus-visible:ring-link phone:min-h-11 phone:min-w-11",
        "aria-pressed:bg-card-2 aria-pressed:text-ink")}>{o}</button>
  {/each}
</div>
