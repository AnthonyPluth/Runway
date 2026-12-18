<script lang="ts">
  import { app, syncNow } from "$lib/app.svelte";
  import { cn } from "$lib/utils";
  import RefreshCw from "@lucide/svelte/icons/refresh-cw";

  // The Sync button beside the sync status (sidebar, and the More sheet on a phone). Only with a bank connected.
  // `link` is the words "Sync now" as a link-coloured button after the sync line (the More sheet); the default is the icon alone.
  let { class: className = "", link = false }: { class?: string; link?: boolean } = $props();
  const busy = $derived(!!app.state?.syncing);
</script>

{#if app.state?.connected && link}
  <button type="button" onclick={syncNow} disabled={busy} aria-label="Sync now"
    class={cn("flex min-h-11 shrink-0 cursor-pointer items-center rounded-md text-[13px] font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link disabled:cursor-default disabled:opacity-60", className)}>Sync now</button>
{:else if app.state?.connected}
  <button type="button" onclick={syncNow} disabled={busy} title="Sync now" aria-label="Sync now"
    class={cn("flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-sidebar-accent hover:text-foreground disabled:cursor-default disabled:opacity-60 disabled:hover:bg-transparent", className)}>
    <RefreshCw class={cn("size-3.5", busy && "animate-spin")} aria-hidden="true" />
  </button>
{/if}
