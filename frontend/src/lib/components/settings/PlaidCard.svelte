<script lang="ts">
  import { api } from "$lib/api";
  import { reload } from "$lib/app.svelte";
  import { Button } from "$lib/components/ui/button";
  import { tick } from "svelte";
  import PlaidKeys from "./PlaidKeys.svelte";
  import ProblemNote from "./ProblemNote.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import { connectPlaid, plaidSession } from "./plaid.svelte";
  import type { PlaidStatus } from "./types";
  import { helpCls } from "./ui";

  // Accounts › Connections → Connect a bank → Plaid: its API keys (collapsed once they're set) and buttons to connect another
  // bank or card, or an investment account. Each connection is a row of its own under Bank connections, with its
  // accounts and what's wrong with it, if anything. This row says how many there are ("Keys saved" before the first).
  // Until a bank is connected it sits collapsed beside SimpleFIN.
  // `status`: the page's request for Plaid's status, shared rather than asked again.
  // `onstatus` hands the status read again after saving the keys back to the page, so a card drawn again from `status`
  // starts from it rather than from the one before the keys.
  let { status, onstatus }: { status?: Promise<PlaidStatus>; onstatus?: (s: PlaidStatus) => void } = $props();
  let st = $state<PlaidStatus | null>(null);
  let failure = $state<Error | null>(null);
  let keysOpen = $state(false);
  // svelte-ignore state_referenced_locally
  (status ?? api<PlaidStatus>("/api/plaid/status")).then((s) => { st = s; keysOpen = !s.configured; }, (err) => { failure = err; });
  // After the keys are saved: the status again, swapped in where it is (the rows stay, the keys fold away once set).
  async function keysSaved() {
    try { const s = await api<PlaidStatus>("/api/plaid/status"); st = s; keysOpen = !s.configured; onstatus?.(s); }
    catch { reload(); }   // saved, but the status can't be read: draw the page afresh, which shows what's wrong
  }
  let connecting = $state("");

  const items = $derived(st?.items ?? []);
  const count = $derived(items.length ? `${items.length} ${items.length === 1 ? "connection" : "connections"}` : st?.configured ? "Keys saved" : undefined);

  async function connect(kind: string) {
    connecting = kind;
    await connectPlaid(kind);
    connecting = "";
  }
  async function showKeys() {
    keysOpen = true;
    await tick();
    document.getElementById("plaid-keys")?.scrollIntoView({ block: "nearest" });
  }
</script>

<ServiceRow name="Plaid" purpose="Needs your own Plaid developer keys" on={items.length > 0} group="banks" status={count}>
  {#if failure}
    <ProblemNote text="Plaid’s connections didn’t load. Reload the page to try again." detail={failure.message} />
  {:else if !st}
    <p class="text-sm text-muted-foreground">Loading…</p>
  {:else}
    {#if st.configured}
      <div class="flex flex-wrap gap-2">
        <Button variant={st.items.length ? "outline" : "default"} disabled={!!connecting} onclick={() => connect("bank")}>Connect a bank or card</Button>
        <Button variant="outline" disabled={!!connecting} onclick={() => connect("investments")}>Connect an investment account</Button>
      </div>
    {:else}
      <p class={helpCls}>Plaid needs API keys first: a client ID and secret from your Plaid dashboard.
        {#if !keysOpen}<button type="button" class="font-medium text-foreground underline underline-offset-4" onclick={showKeys}>Add them</button>{/if}</p>
    {/if}
    {#if plaidSession.last}
      {@const l = plaidSession.last}
      <!-- What Plaid support asks for, kept out of the way. -->
      <details class="text-xs text-muted-foreground">
        <summary class="w-fit cursor-pointer select-none hoverable:hover:text-foreground">Details of the last Plaid Link attempt</summary>
        <p class="mt-1 break-words">{l.at} · Link Session ID <code class="rounded bg-muted px-1 text-foreground select-all">{l.sid}</code>{#if l.request}{" · Request ID "}<code
          class="rounded bg-muted px-1 text-foreground select-all">{l.request}</code>{/if}</p>
      </details>
    {/if}
    <PlaidKeys {st} bind:open={keysOpen} onsaved={keysSaved} />
  {/if}
</ServiceRow>
