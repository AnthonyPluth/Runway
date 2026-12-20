<script lang="ts">
  import { api } from "$lib/api";
  import { app, refreshState } from "$lib/app.svelte";
  import { autosave } from "$lib/autosave";
  import { Button } from "$lib/components/ui/button";
  import Switch from "$lib/components/transactions/Switch.svelte";
  import Info from "@lucide/svelte/icons/info";
  import { toast } from "svelte-sonner";
  import SecretInput from "./SecretInput.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import { fieldCls, inputCls, rowCls } from "./ui";
  import { act, errMsg } from "$lib/act";

  // Which card?'s store lookup (#751): Apple Maps finds the places around you, in your browser, and Which card? ranks your
  // cards for the store you're in. Off unless switched on here. Runway keeps the MapKit JS key (a Team ID, a Key ID and
  // the private key, which is stored encrypted and never comes back) and signs the short-lived token the browser
  // shows Apple. The location goes from the browser to Apple only.
  interface Status { on: boolean; team_id: string | null; key_id: string | null; key_saved: boolean; ready: boolean }
  let st = $state<Status | null>(null);
  let loadError = $state("");
  let team = $state(""), keyId = $state("");
  const shown = (r: Status) => { st = r; team = r.team_id ?? ""; keyId = r.key_id ?? ""; };
  const load = () => api<Status>("/api/storelookup").then((r) => { shown(r); loadError = ""; }).catch((err) => { loadError = errMsg(err); });
  load();

  // Each field saves on its own, checked first (a mistyped ID or a key that isn't Apple's shows its error under it).
  // A save updates the saved state, and the one field it saved (as the server normalized it) only if it's unchanged since
  // it was sent: the other field, perhaps being typed, is left alone.
  async function save(body: Record<string, unknown>, sent?: { field: "team" | "keyId"; value: string }) {
    const r = await api<Status>("/api/storelookup/settings", { method: "POST", body });
    st = r;
    if (sent?.field === "team" && team === sent.value) team = r.team_id ?? "";
    if (sent?.field === "keyId" && keyId === sent.value) keyId = r.key_id ?? "";
    await refreshState();
  }
  type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
  const saveTeam = (f: Field) => save({ team_id: f.value }, { field: "team", value: f.value });
  const saveKeyId = (f: Field) => save({ key_id: f.value }, { field: "keyId", value: f.value });
  async function saveKey(f: Field) {
    if (!f.value.trim()) return;
    await save({ private_key: f.value });
    f.value = "";
    toast.success("Key saved.");
  }
  const clearKey = () => act(() => save({ clear_key: true }));
  // The switch's sub-line while it's on: a missing credential first, then a page served before the lookup was on (Apple's
  // script is let in only by a page served with it on, so it needs a reload), else the lookup is working.
  const onSub = (r: Status) => !r.ready ? "On, but a key is missing. Add it below."
    : app.lookupServed === false ? "On. Reload Runway to start using it." : "On. Which card? offers to find the store.";
  const toggle = (on: boolean) => act(() => save({ on }));
</script>

<!-- On once it's switched on with the key saved; Off with the key saved and the switch off; Not set otherwise. -->
<ServiceRow name="Store lookup" purpose="Apple Maps · finds the store you’re in for Which card?" tag="New" on={!!st?.ready}
  status={st && !st.ready && st.team_id && st.key_id && st.key_saved ? "Off" : undefined}>
  {#if st}
    <Switch checked={st.on} label="Find the store I’m in for Which card?" onchange={toggle}
      sub={st.on ? onSub(st) : "Off. Which card? never asks for your location."} />
    <div class="flex min-h-10 items-center justify-between gap-3 border-t pt-3 text-sm">
      <span class="text-muted-foreground">Provider</span><span class="font-medium">Apple Maps</span>
    </div>
    <div class={rowCls}>
      <label class={`${fieldCls} w-full sm:w-40`}>Team ID
        <input class={`${inputCls} phone:h-11`} bind:value={team} autocomplete="off" autocapitalize="characters" spellcheck="false" use:autosave={saveTeam} /></label>
      <label class={`${fieldCls} w-full sm:w-40`}>Key ID
        <input class={`${inputCls} phone:h-11`} bind:value={keyId} autocomplete="off" autocapitalize="characters" spellcheck="false" use:autosave={saveKeyId} /></label>
    </div>
    <div class={rowCls}>
      <SecretInput label="Private key" class="w-full sm:w-72" placeholder={st.key_saved ? "Key saved" : "paste the .p8 file"} save={saveKey} />
      {#if st.key_saved}<Button variant="link" onclick={clearKey}>Remove key</Button>{/if}
    </div>
    <p class="flex items-start gap-2 rounded-lg bg-muted/50 p-3 text-sm text-muted-foreground">
      <Info class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>Your location goes from your phone straight to Apple Maps to find nearby stores. Runway doesn’t see or save it.</span>
    </p>
  {:else if loadError}
    <p class="text-sm text-muted-foreground">Couldn’t load the store lookup’s settings: {loadError}
      <Button variant="link" class="h-auto p-0" onclick={load}>Retry</Button></p>
  {:else}
    <div class="h-24 animate-pulse rounded-lg bg-muted motion-reduce:animate-none" aria-busy="true" aria-label="Loading"></div>
  {/if}
</ServiceRow>
