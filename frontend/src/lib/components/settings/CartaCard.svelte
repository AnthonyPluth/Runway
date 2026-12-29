<script lang="ts">
  import { api } from "$lib/api";
  import { Button } from "$lib/components/ui/button";
  import { fmtDate } from "$lib/format";
  import { toast } from "svelte-sonner";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import NeedsKeys from "./NeedsKeys.svelte";
  import ProblemNote from "./ProblemNote.svelte";
  import type { CartaStatus } from "./types";
  import { fieldCls, linkCls, selectCls } from "./ui";
  import { act, errMsg } from "$lib/act";
  import { cartaSyncMessage, type CartaSyncResult } from "$lib/carta";

  // Carta (stock options, RSUs and shares) as a row of the store imports' list: read by Runway for iPhone, or through
  // Carta's Portfolio API (which needs Carta to approve your app), or Carta's sample data. The API is shown once your
  // app's keys are set (CARTA_CLIENT_ID and CARTA_CLIENT_SECRET), and while it's connected or in one of Carta's test
  // environments. `onproblem` tells the store imports' row whether the last read went wrong, so it shows that it needs
  // attention.
  let { onproblem, onread }: { onproblem?: (on: boolean) => void; onread?: (on: boolean) => void } = $props();
  let c = $state<CartaStatus | null>(null);
  const viaApi = $derived(!!c && (c.configured || c.connected || c.env !== "production"));
  $effect(() => { onproblem?.(!!(c?.web_error || (viaApi && c?.last_error))); });
  $effect(() => { onread?.(!!c?.web_last); });   // read at least once: the row is On (RetailCard)
  let env = $state("production");
  let syncing = $state(false);

  async function load() {
    c = (await api<{ carta: CartaStatus }>("/api/equity")).carta;
    env = c.env;
  }
  load().catch((err) => toast.error(errMsg(err)));

  const save = () => api("/api/carta/settings", { method: "POST", body: { env } });
  async function changeEnv() { await act(async () => { await save(); await load(); }); }
  async function connect() {
    await act(async () => { await save(); const r = await api<{ url: string }>("/api/carta/connect", { method: "POST", body: { origin: location.origin } }); location.href = r.url; });
  }
  async function sync() {
    syncing = true;
    await act(async () => {
      const r = await api<CartaSyncResult>("/api/carta/sync", { method: "POST" });
      toast.success(cartaSyncMessage(r));
    });
    syncing = false;
    load();
  }
  async function disconnect() {
    await act(async () => { await api("/api/carta/disconnect", { method: "POST" }); toast.success("Disconnected"); load(); });
  }
</script>

{#if c}
  <div class="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-0.5 border-b py-1.5 last:border-b-0">
    <b class="text-sm">Carta</b>
    <span class="text-xs text-muted-foreground">
      {c.web_last ? `last read ${fmtDate(c.web_last)}${c.web_via === "app" ? " with Runway for iPhone" : ""}` : "not read yet"}
      {#if c.web_capture}{" · "}<a class={linkCls} href="/api/carta/capture" download>Download what the app read</a> (to see why something's missing){/if}
    </span>
    {#if c.note}<span class="basis-full text-xs text-muted-foreground" data-testid="carta-note">{c.note}</span>{/if}
  </div>
  {#if c.web_error}<ProblemNote class="my-2" text="Runway for iPhone couldn’t read Carta last time." detail={c.web_error} />{/if}
  {#if viaApi}
    <details class="group mt-1" open={c.connected || c.configured}>
      <summary class="flex cursor-pointer list-none items-center gap-1.5 py-1 text-sm text-muted-foreground select-none [&::-webkit-details-marker]:hidden"
        title="Carta's Portfolio API works only for apps Carta approves. An app made in Carta's developer portal is a Playground app (Carta's test environment, dummy data) until Carta grants it production access. Carta's sample data works without any of that, to see how it looks.">
        <ChevronRight class="size-4 shrink-0 transition-transform group-open:rotate-90" aria-hidden="true" />Carta's API instead (needs Carta to approve your app)</summary>
      <div class="mt-2 flex flex-col gap-3">
        <label class={`${fieldCls} w-full sm:w-72`}>Environment
          <select class={selectCls} bind:value={env} onchange={changeEnv}>
            <option value="production">Carta (your real account)</option>
            <option value="playground">Carta Playground (developer portal test app)</option>
            <option value="mock">Carta's sample data</option>
          </select>
        </label>
        {#if !c.configured && env !== "mock"}<NeedsKeys service="Carta" keys={["CARTA_CLIENT_ID", "CARTA_CLIENT_SECRET"]} />{/if}
        <div class="flex flex-wrap items-center gap-2 text-sm">
          {#if c.connected}
            <span>Connected{c.last_sync ? ` · last read ${fmtDate(c.last_sync)}` : ""}</span>
            <Button variant="outline" size="sm" disabled={syncing} onclick={sync}>{syncing ? "Reading…" : "Sync now"}</Button>
            <Button variant="link" size="sm" onclick={disconnect}>Disconnect</Button>
          {:else if c.configured || env === "mock"}
            <Button variant="outline" onclick={connect}>Connect Carta's API</Button>
          {/if}
        </div>
        {#if c.last_error}<ProblemNote text="Carta’s API didn’t answer as expected last time." detail={c.last_error} />{/if}
      </div>
    </details>
  {/if}
{/if}
