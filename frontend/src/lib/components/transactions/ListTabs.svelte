<script lang="ts" module>
  export type View = "posted" | "scheduled" | "all";
</script>

<script lang="ts">
  import { cn } from "$lib/utils";
  import { tick } from "svelte";

  // The list's three views as plain text tabs with an underline on the one showing: Posted (what has happened), Scheduled
  // (what's projected to come) and All activity (both together). One state of the page, not a route, so they're buttons.
  const TABS: { id: View; label: string }[] = [{ id: "posted", label: "Posted" }, { id: "scheduled", label: "Scheduled" }, { id: "all", label: "All activity" }];
  let { view = $bindable("posted"), controls }: { view?: View; controls?: string } = $props();

  // Arrow keys move between the tabs, as in a tab list (only the current one is in the tab order).
  async function key(e: KeyboardEvent) {
    const i = TABS.findIndex((t) => t.id === view);
    const next = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? TABS.length - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const list = e.currentTarget as HTMLElement;
    view = TABS[(next + TABS.length) % TABS.length].id;
    await tick();   // the selected tab is the new one only once the DOM has updated
    list.querySelector<HTMLElement>("[aria-selected=true]")?.focus();
  }
</script>

<div role="tablist" aria-label="Which transactions to list" tabindex="-1" onkeydown={key} class="mb-3 flex gap-6 border-b border-border">
  {#each TABS as t (t.id)}
    <button type="button" role="tab" id={`tx-tab-${t.id}`} aria-selected={view === t.id} aria-controls={controls} tabindex={view === t.id ? 0 : -1} onclick={() => (view = t.id)}
      class={cn("relative -mb-px inline-flex min-h-11 cursor-pointer items-center text-[15px] font-medium transition-colors focus-visible:rounded focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        "after:absolute after:inset-x-0 after:bottom-0 after:h-0.5 after:rounded-full after:content-['']",
        view === t.id ? "text-foreground after:bg-primary" : "text-muted-foreground hover:text-foreground")}>{t.label}</button>
  {/each}
</div>
