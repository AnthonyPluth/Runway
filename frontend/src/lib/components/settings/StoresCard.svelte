<script lang="ts">
  import { onMount } from "svelte";
  import ConfirmButton from "$lib/components/ConfirmButton.svelte";
  import { Button } from "$lib/components/ui/button";
  import { relTime } from "$lib/format";
  import { setCartaEvery, storeImport, storeSignIn, storeSignOut, storesStatus, subscribeStores, type StoreStatus, type StoresStatus } from "$lib/storesBridge";
  import { dangerGhost, fieldCls, helpCls, selectCls, warnText } from "./ui";
  import { act } from "$lib/act";
  import ServiceRow from "./ServiceRow.svelte";

  // Settings → Accounts → Stores, in the iPhone app only (StoreImportsSection decides): the app signs in to each store on
  // the phone and imports its orders (Carta's grants too), and this card shows where each one stands and drives it over
  // the native bridge (lib/storesBridge.ts). The app announces every change, so the card follows it.
  let status = $state<StoresStatus | null>(null);
  let error = $state("");

  onMount(() => {
    const stop = subscribeStores((s) => { status = s; });
    run(storesStatus);
    return stop;
  });

  // One call to the phone; its reply is the new status, a refusal shows as the card's error line.
  async function run(fn: () => Promise<StoresStatus>) {
    error = "";
    await act(async () => { status = await fn(); }, { onError: (m) => { error = m; } });
  }
  const busy = $derived(!!status?.running);
  const problem = (s: StoreStatus) => s.state === "needsSignIn" || (s.state === "signedIn" && s.last?.ok === false);
  const FREQUENCY = [[1, "Every day"], [7, "About once a week"], [30, "About once a month"]] as const;
  const onFrequency = (e: Event) => run(() => setCartaEvery(Number((e.currentTarget as HTMLSelectElement).value) as 1 | 7 | 30));
</script>

<ServiceRow name="Stores" purpose="Amazon, Target, Costco and Carta, read in this app"
  on={!!status?.stores.some((s) => s.state === "signedIn" || s.state === "importing")} warn={!!status?.stores.some(problem)}>
  <p class={helpCls}>This app reads your Amazon, Target and Costco orders and your Carta grants with your sign-in to each store, and sends them to
    Runway. Sign in once here; the app imports about once a day when you open it.</p>
  {#if error}<p class="text-sm text-destructive" role="alert">{error}</p>{/if}
  {#if !status}
    {#if !error}<p class="text-sm text-muted-foreground">Loading…</p>{/if}
  {:else}
    <div class="flex flex-col">
      {#each status.stores as s (s.id)}
        <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b py-2 last:border-b-0" data-store={s.id}>
          <div class="flex min-w-0 flex-1 basis-48 flex-col gap-0.5">
            <b class="text-sm">{s.name}</b>
            <span class="text-xs text-muted-foreground">
              {#if s.state === "notSetUp"}Not set up{#if s.last && !s.last.ok} · <span class="text-destructive">{s.last.message}</span>{/if}
              {:else if s.state === "importing"}{s.progress || "Importing…"}
              {:else if s.state === "needsSignIn"}<span class={warnText}>Needs sign-in</span>{s.last ? ` · ${s.last.message}` : ""}
              {:else if !s.last}Signed in, not imported yet
              {:else if s.last.ok}Last imported {relTime(s.last.at)}: {s.last.message}
              {:else}<span class="text-destructive">{s.last.message}</span> ({relTime(s.last.at)}){/if}
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            {#if s.state === "notSetUp" || s.state === "needsSignIn"}
              <Button variant="outline" size="sm" disabled={busy} onclick={() => run(() => storeSignIn(s.id))}>Sign in</Button>
            {:else}
              <Button variant="outline" size="sm" disabled={busy} onclick={() => run(() => storeImport(s.id))}>Import now</Button>
            {/if}
            {#if s.state !== "notSetUp"}
              <ConfirmButton variant="ghost" class={dangerGhost} disabled={busy} confirm={`Sign out of ${s.name} on this phone?`}
                onconfirm={() => run(() => storeSignOut(s.id))}>Sign out</ConfirmButton>
            {/if}
          </div>
        </div>
      {/each}
    </div>
    <label class={`${fieldCls} w-full sm:w-72`}>Read Carta
      <select class={`${selectCls} phone:h-11`} value={String(status.cartaEvery)} disabled={busy} onchange={onFrequency}>
        {#each FREQUENCY as [days, label] (days)}<option value={String(days)}>{label}</option>{/each}
      </select>
    </label>
  {/if}
</ServiceRow>
