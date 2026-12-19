<script lang="ts">
  import { api } from "$lib/api";
  import { Button } from "$lib/components/ui/button";
  import { fmt0 } from "$lib/format";
  import { undoable } from "$lib/undo";
  import { cn } from "$lib/utils";
  import Chip from "./Chip.svelte";
  import { fullDate } from "./churning";
  import FoldedLine from "./FoldedLine.svelte";
  import type { Churning, Found, FoundDraft } from "./types";
  import { act } from "$lib/act";

  // "Found on your accounts": credit card accounts that aren't churning cards yet, each pre-filled from what Runway
  // knows. Add opens the add-card form with it for review (nothing is saved until you save the form); Dismiss hides
  // it, and can be undone.
  let { found, d, busy = false, onadd, onchanged }: {
    found: Found; d: Pick<Churning, "issuers">; busy?: boolean; onadd: (draft: FoundDraft) => void; onchanged: () => void | Promise<void>;
  } = $props();

  const issuer = (key: string) => d.issuers.find((i) => i.key === key)?.name ?? "Other";
  const path = (id: string, what: string) => `/api/churning/found/${encodeURIComponent(id)}/${what}`;
  let showDismissed = $state(false);
  async function post(url: string) {
    await api(url, { method: "POST" });
    await onchanged();
  }
  async function dismiss(x: FoundDraft) {
    await act(async () => {
      await post(path(x.account_id, "dismiss"));
      undoable(`Dismissed ${x.product || x.account_name}`, () => post(path(x.account_id, "undismiss")));
    });
  }
  async function bringBack(id: string) {
    await act(async () => { await post(path(id, "undismiss")); });
  }
</script>

{#if found.drafts.length || found.dismissed.length}
  <section class={cn("mb-4 transition-opacity", busy && "opacity-60")} aria-labelledby="found-title" aria-busy={busy} data-testid="found-cards">
    {#if found.drafts.length}
      <h3 id="found-title" class="mb-1 text-[13px] font-medium text-ink-2">Found on your accounts</h3>
      <ul class="divide-y divide-border rounded-xl bg-card-2">
        {#each found.drafts as x (x.account_id)}
          <li class="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-[15px]">
            <div class="min-w-0 flex-1">
              <div class="leading-5 text-ink">{x.product || x.account_name}{#if x.business}<Chip class="ml-2">Business</Chip>{/if}</div>
              <div class="text-xs text-ink-2">
                {issuer(x.issuer)}{x.owner ? ` · ${x.owner}` : ""}{x.annual_fee ? ` · ${fmt0(x.annual_fee)} annual fee` : ""}{x.opened_on ? ` · opened on or before ${fullDate(x.opened_on)}` : ""}
              </div>
            </div>
            <Button size="sm" onclick={() => onadd(x)} aria-label={`Add ${x.product || x.account_name}`}>Add</Button>
            <Button size="sm" variant="ghost" onclick={() => dismiss(x)} aria-label={`Dismiss ${x.product || x.account_name}`}>Dismiss</Button>
          </li>
        {/each}
      </ul>
    {/if}
    {#if found.dismissed.length}
      <FoldedLine class="mt-2 text-xs" count={found.dismissed.length} noun="dismissed" bind:open={showDismissed} />
      {#if showDismissed}
        <ul class="mt-1 space-y-1 text-xs text-ink-2 opacity-80">
          {#each found.dismissed as x (x.account_id)}
            <li class="flex items-center gap-2">{x.name}<Button variant="link" size="sm" class="h-auto px-0 text-xs" onclick={() => bringBack(x.account_id)} aria-label={`Bring back ${x.name}`}>Bring back</Button></li>
          {/each}
        </ul>
      {/if}
    {/if}
  </section>
{/if}
