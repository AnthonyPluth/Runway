<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { fmt } from "$lib/format";
  import { cn } from "$lib/utils";
  import { accountDayChange } from "./allocation";
  import { gainCls, signed } from "./numbers";
  import type { Holding, InvAccount } from "./types";

  // Each visible investment account: its value and today's change, linking to the account in Accounts › Connections.
  let { accounts, holdings, class: className }: { accounts: InvAccount[]; holdings: Holding[]; class?: string } = $props();
  const shown = $derived(accounts.filter((a) => !a.hidden));
  // Accounts › Connections knows an account by its own id: SimpleFIN's is the position id without "sf:", Plaid's the account_id it is matched to (none: the list without a row to open).
  const settingsId = (a: InvAccount) => (a.source === "simplefin" ? a.id.slice(3) : a.account_id);
  const link = (a: InvAccount) => { const id = settingsId(a); return id ? `#accounts/connections?account=${encodeURIComponent(id)}` : "#accounts/connections"; };
  // The value is the account's balance (which can include cash); today's change comes only from the holdings' lots, so the two can cover different amounts. With no balance, the lots' values stand in.
  const value = (a: InvAccount) => a.balance ?? holdings.reduce((s, h) => s + h.lots.filter((l) => l.account_id === a.id).reduce((t, l) => t + l.value, 0), 0);
</script>

{#if shown.length}
  <section class={cn(CARD, className)} data-testid="accounts-card">
    <CardHeader title="Accounts" />
    <ul>
      {#each shown as a (a.id)}
        {@const day = accountDayChange(a, holdings)}
        <li class="border-t border-[var(--edge)] first:border-t-0">
          <a href={link(a)} class="flex min-h-12 items-center gap-3 rounded-lg py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-link" data-testid="account-row">
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[15px] leading-5 text-ink">{a.name || a.official_name || "Account"}</span>
              {#if a.institution_name}<span class="block truncate text-[13px] leading-[18px] text-ink-2">{a.institution_name}{a.mask ? ` ···${a.mask}` : ""}</span>{/if}
            </span>
            <span class="text-right tabular-nums">
              <span class="block text-[15px] leading-5 font-medium text-ink">{fmt(value(a))}</span>
              <span class={cn("block text-[13px] leading-[18px] text-ink-2", gainCls(day))} data-testid="account-day">{day == null ? "—" : `${signed(day)} today`}</span>
            </span>
          </a>
        </li>
      {/each}
    </ul>
  </section>
{/if}
