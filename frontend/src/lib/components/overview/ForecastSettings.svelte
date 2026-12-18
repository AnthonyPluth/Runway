<script lang="ts">
  import { loadAccounts } from "$lib/accounts";
  import { isCash } from "$lib/accounts";
  import { viewport } from "$lib/phone.svelte";
  import { api } from "$lib/api";
  import { app, refreshState } from "$lib/app.svelte";
  import { autosave } from "$lib/autosave";
  import * as Sheet from "$lib/components/ui/sheet";
  import { fieldCls, inputCls, selectCls } from "$lib/components/settings/ui";
  import { accountName, type Account } from "$lib/types";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import { toast } from "svelte-sonner";
  import { forecastSheet, setupReview } from "./forecastSheet.svelte";
  import { DEFAULT_CUSHION } from "./status";
  import { Button } from "$lib/components/ui/button";
  import { tick } from "svelte";
  import { act, errMsg } from "$lib/act";

  // Overview's forecast settings: the account the forecast shows, how far it looks and the cushion under which it reads Tight. The account's name above the balance is the trigger, so switching account is one click away; anything
  // else can open it too (see forecastSheet.svelte.ts). Saved like Settings used to (POST /api/settings), then
  // Overview loads its figures again in place (`onchange`), so the sheet stays open.
  // `phone` is the phone Overview's account picker: its names at 15px/500 in a 44px-tall button, cut off with an ellipsis.
  let { label, onhorizon, onchange, phone = false }: {
    label: string; onhorizon?: (days: number) => void; onchange?: () => void; phone?: boolean;
  } = $props();

  const uid = $props.id();
  let cash = $state<Account[]>([]);
  const st = $derived(app.state!);
  // With a single checking account and no choice made yet, that's the one the forecast shows.
  const onlyChecking = $derived(cash.filter((a) => a.kind === "checking").length === 1 ? cash.find((a) => a.kind === "checking")!.id : "");

  // The account list, each time the sheet opens (from its trigger or from elsewhere).
  $effect(() => {
    if (!forecastSheet.open) return;
    loadAccounts().then(
      (all) => (cash = all.filter((a) => !a.hidden && (isCash(a.kind)))),
      (err) => toast.error(errMsg(err)));
  });

  async function setPrimary(e: Event) {
    await act(async () => {
      await api("/api/settings", { method: "POST", body: { primary_account: (e.currentTarget as HTMLSelectElement).value } });
      toast.success("Primary account saved"); await refreshState(); onchange?.();
    });
  }
  async function reviewSetup() {
    setupReview.open = true; forecastSheet.open = false;
    if (viewport.phone) { location.hash = "#dashboard/attention"; return; }   // on a phone, setup is on Needs attention
    await tick();
    document.getElementById("setup-checklist")?.scrollIntoView({ block: "start" });
  }
  async function setHorizon(f: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement) {
    const days = Number(f.value);
    await api("/api/settings", { method: "POST", body: { horizon_days: days } });
    // Overview loads the new length in place, so the sheet stays open and the page isn't drawn afresh.
    await refreshState(); onhorizon?.(days);
  }
  async function setCushion(f: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement) {
    const cushion = f.value === "" ? "" : Number(f.value);   // left empty, it goes back to $500, which the field then shows
    await api("/api/settings", { method: "POST", body: { forecast_cushion: cushion } });
    // The headline reads its status again in place, so the sheet stays open.
    await refreshState();
    if (f.value === "") f.value = String(app.state?.forecast_cushion ?? DEFAULT_CUSHION);
    onchange?.();
  }
</script>

<Sheet.Root bind:open={forecastSheet.open}>
  <Sheet.Trigger aria-label={`Forecast settings, ${label}`}
    class={phone
      ? "inline-flex h-11 min-w-0 cursor-pointer items-center gap-1 rounded-md text-[15px] font-medium text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      : "-mx-1.5 inline-flex cursor-pointer items-center gap-1.5 rounded-md px-1.5 py-0.5 text-[15px] text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"}>
    {#if phone}<span class="truncate">{label}</span>{:else}{label}{/if}<ChevronDown class={phone ? "size-4 shrink-0" : "size-4"} aria-hidden="true" />
  </Sheet.Trigger>
  <Sheet.Content>
    <Sheet.Header>
      <Sheet.Title>Forecast settings</Sheet.Title>
    </Sheet.Header>
    <div class="flex flex-col gap-4 px-4 pb-4">
      <label class={fieldCls}>Primary account
        <select class={selectCls} value={st.primary_account || onlyChecking} onchange={setPrimary}>
          {#if cash.length > 1 || !st.primary_account}<option value="">Choose…</option>{/if}
          {#each cash as a (a.id)}<option value={a.id}>{accountName(a)}</option>{/each}
        </select>
      </label>
      <label class={fieldCls}>Default forecast length (days)
        <input class={inputCls} type="number" min="14" max="365" value={st.horizon_days} use:autosave={setHorizon} />
      </label>
      <div class="flex flex-col gap-1.5">
        <label class={fieldCls}>Cushion (dollars)
          <input class={inputCls} type="number" min="0" step="1" value={st.forecast_cushion ?? DEFAULT_CUSHION}
            aria-describedby={`${uid}-cushion`} use:autosave={setCushion} />
        </label>
        <p id={`${uid}-cushion`} class="text-[13px] text-muted-foreground">The forecast reads Tight when its lowest point is under this.</p>
      </div>
      <!-- Brings back the final step of getting started, "Review your forecast". -->
      <Button variant="outline" onclick={reviewSetup}>Review your setup</Button>
    </div>
  </Sheet.Content>
</Sheet.Root>
