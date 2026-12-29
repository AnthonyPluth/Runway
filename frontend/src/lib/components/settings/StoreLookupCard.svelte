<script lang="ts">
  import { api } from "$lib/api";
  import { app, refreshState } from "$lib/app.svelte";
  import { Button } from "$lib/components/ui/button";
  import Switch from "$lib/components/transactions/Switch.svelte";
  import Info from "@lucide/svelte/icons/info";
  import NeedsKeys from "./NeedsKeys.svelte";
  import ProblemNote from "./ProblemNote.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import { act, errMsg } from "$lib/act";

  // Which card?'s store lookup (#751): Apple Maps finds the places around you, in your browser, and Which card? ranks your
  // cards for the store you're in. Off unless switched on here. Runway has the MapKit JS key (a Team ID, a Key ID and
  // the private key, set outside it as environment variables: `missing` names the ones that aren't, `problems` says what's
  // wrong with one that can't be used) and signs the short-lived token the browser shows Apple. The location goes from
  // the browser to Apple only. Without the key there's no row, unless the lookup is on.
  interface Status { on: boolean; ready: boolean; missing: string[]; problems: string[] }
  let st = $state<Status | null>(null);
  let loadError = $state("");
  const load = () => api<Status>("/api/storelookup").then((r) => { st = r; loadError = ""; }).catch((err) => { loadError = errMsg(err); });
  load();

  // The switch's sub-line while it's on: a missing credential first, then a page served before the lookup was on (Apple's
  // script is let in only by a page served with it on, so it needs a reload), else the lookup is working.
  const onSub = (r: Status) => !r.ready ? "On, but a key is missing."
    : app.lookupServed === false ? "On. Reload Runway to start using it." : "On. Which card? offers to find the store.";
  const toggle = (on: boolean) => act(async () => {
    st = await api<Status>("/api/storelookup/settings", { method: "POST", body: { on } });
    await refreshState();
  });
</script>

{#if st ? st.on || !st.missing.length : loadError}
  <!-- On once it's switched on with the key set; Off with the key set and the switch off; Not set otherwise. -->
  <ServiceRow name="Store lookup" purpose="Apple Maps · finds the store you’re in for Which card?" tag="New" on={!!st?.ready}
    status={st && !st.on && !st.problems.length ? "Off" : undefined} warn={!!st?.problems.length}>
    {#if st}
      <Switch checked={st.on} label="Find the store I’m in for Which card?" onchange={toggle}
        sub={st.on ? onSub(st) : "Off. Which card? never asks for your location."} />
      {#each st.problems as p (p)}<ProblemNote text={p} />{/each}
      {#if st.missing.length}<NeedsKeys service="Store lookup" keys={st.missing} />{/if}
      <div class="flex min-h-10 items-center justify-between gap-3 border-t pt-3 text-sm">
        <span class="text-muted-foreground">Provider</span><span class="font-medium">Apple Maps</span>
      </div>
      <p class="flex items-start gap-2 rounded-lg bg-muted/50 p-3 text-sm text-muted-foreground">
        <Info class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        <span>Your location goes from your phone straight to Apple Maps to find nearby stores. Runway doesn’t see or save it.</span>
      </p>
    {:else}
      <p class="text-sm text-muted-foreground">Couldn’t load the store lookup’s settings: {loadError}
        <Button variant="link" class="h-auto p-0" onclick={load}>Retry</Button></p>
    {/if}
  </ServiceRow>
{/if}
