<script lang="ts">
  import { api } from "$lib/api";
  import { Button } from "$lib/components/ui/button";
  import NeedsKeys from "./NeedsKeys.svelte";
  import ProblemNote from "./ProblemNote.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import { connectPlaid, plaidSession } from "./plaid.svelte";
  import type { PlaidStatus } from "./types";
  import { helpCls } from "./ui";

  // Accounts › Connections → Connect a bank → Plaid: buttons to connect another bank or card, or an investment account,
  // once its keys are set (PLAID_CLIENT_ID and PLAID_SECRET). Each connection is a row of its own under Bank connections,
  // with its accounts and what's wrong with it, if anything. This row says how many there are ("Keys set" before the
  // first), and that the keys are used with Plaid's sandbox while they are: PLAID_ENV, or an earlier version, may say so. Until a bank is connected it sits collapsed beside SimpleFIN.
  // `status`: the page's request for Plaid's status, shared rather than asked again.
  let { status }: { status?: Promise<PlaidStatus> } = $props();
  let st = $state<PlaidStatus | null>(null);
  let failure = $state<Error | null>(null);
  // svelte-ignore state_referenced_locally
  (status ?? api<PlaidStatus>("/api/plaid/status")).then((s) => { st = s; }, (err) => { failure = err; });
  let connecting = $state("");

  const items = $derived(st?.items ?? []);
  const count = $derived(items.length ? `${items.length} ${items.length === 1 ? "connection" : "connections"}` : st?.configured ? "Keys set" : undefined);

  async function connect(kind: string) {
    connecting = kind;
    await connectPlaid(kind);
    connecting = "";
  }
</script>

<ServiceRow name="Plaid" purpose="Needs your own Plaid developer keys" on={items.length > 0} group="banks" status={count}>
  {#if failure}
    <ProblemNote text="Plaid’s connections didn’t load. Reload the page to try again." detail={failure.message} />
  {:else if !st}
    <p class="text-sm text-muted-foreground">Loading…</p>
  {:else}
    {#if st.configured}
      {#if st.env === "sandbox"}
        <p class={helpCls}>These keys are used with Plaid’s sandbox, its test banks. For real banks, set <code
          class="rounded bg-muted px-1 text-foreground">PLAID_ENV</code> to production.</p>
      {/if}
      <div class="flex flex-wrap gap-2">
        <Button variant={st.items.length ? "outline" : "default"} disabled={!!connecting} onclick={() => connect("bank")}>Connect a bank or card</Button>
        <Button variant="outline" disabled={!!connecting} onclick={() => connect("investments")}>Connect an investment account</Button>
      </div>
    {:else}
      <NeedsKeys service="Plaid" keys={["PLAID_CLIENT_ID", "PLAID_SECRET"]} />
    {/if}
    {#if st.env_problem}<ProblemNote text={st.env_problem} />{/if}
    {#if plaidSession.last}
      {@const l = plaidSession.last}
      <!-- What Plaid support asks for, kept out of the way. -->
      <details class="text-xs text-muted-foreground">
        <summary class="w-fit cursor-pointer select-none hoverable:hover:text-foreground">Details of the last Plaid Link attempt</summary>
        <p class="mt-1 break-words">{l.at} · Link Session ID <code class="rounded bg-muted px-1 text-foreground select-all">{l.sid}</code>{#if l.request}{" · Request ID "}<code
          class="rounded bg-muted px-1 text-foreground select-all">{l.request}</code>{/if}</p>
      </details>
    {/if}
  {/if}
</ServiceRow>
