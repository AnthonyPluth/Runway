<script lang="ts">
  import { app, syncNow } from "$lib/app.svelte";
  import { cn } from "$lib/utils";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";

  // The Sync button beside the sync status (sidebar, and the More sheet on a phone). Only with a bank connected.
  // `labelled` is the larger button with the words "Sync now" beside its icon (the More sheet); the default is the icon alone.
  let { class: className = "", labelled = false }: { class?: string; labelled?: boolean } = $props();
  const busy = $derived(!!app.state?.syncing);
</script>

{#if app.state?.connected}
  <button type="button" onclick={syncNow} disabled={busy} title="Sync now" aria-label="Sync now"
    class={cn("flex shrink-0 cursor-pointer items-center justify-center transition-colors disabled:cursor-default disabled:opacity-60",
      labelled ? "h-11 gap-2 rounded-xl bg-secondary px-4 text-sm text-foreground hover:bg-secondary/80 disabled:hover:bg-secondary"
        : "size-7 rounded-md text-muted-foreground hover:bg-sidebar-accent hover:text-foreground disabled:hover:bg-transparent", className)}>
    <RefreshCw class={cn(labelled ? "size-4" : "size-3.5", busy && "animate-spin")} aria-hidden="true" />{#if labelled}Sync now{/if}
  </button>
{/if}
