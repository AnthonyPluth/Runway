<script lang="ts" module>
  export type Pill = "all" | "review" | "uncategorized" | "receipt";
</script>

<script lang="ts">
  import { cn } from "$lib/utils";

  // The list's quick filters, one at a time, under the search: All, To review (the review list, with its keys and bulk
  // actions, and how many are waiting), Uncategorized (how many have no category) and Has receipt (charges matched to a
  // store order or an emailed receipt). Each keeps the search, account and dates (the page carries them across).
  let { current, review = 0, uncategorized = null, onpick, class: className }: {
    current: Pill; review?: number; uncategorized?: number | null; onpick: (p: Pill) => void; class?: string;
  } = $props();
  const count = (n: number | null | undefined) => (n ? ` · ${n.toLocaleString("en-US")}` : "");
  const pills = $derived<{ id: Pill; label: string }[]>([
    { id: "all", label: "All" },
    { id: "review", label: `To review${count(review)}` },
    { id: "uncategorized", label: `Uncategorized${count(uncategorized)}` },
    { id: "receipt", label: "Has receipt" },
  ]);
</script>

<div role="group" aria-label="Show" data-pills class={cn("-mx-4 mb-3 flex gap-1 overflow-x-auto px-4 [scrollbar-width:none] md:mx-0 md:px-0 [&::-webkit-scrollbar]:hidden", className)}>
  {#each pills as p (p.id)}
    <button type="button" aria-pressed={p.id === current} onclick={() => onpick(p.id)}
      class={cn("inline-flex h-9 shrink-0 cursor-pointer items-center justify-center rounded-full px-3 phone:min-w-11 text-[13px] font-medium whitespace-nowrap tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-link phone:h-11",
        p.id === current ? "bg-ink text-background" : "bg-card text-ink-2 hover:text-ink")}>{p.label}</button>
  {/each}
</div>
