<script lang="ts">
  import { loadAccounts } from "$lib/accounts";
  import AccountsSummary from "$lib/components/networth/AccountsSummary.svelte";
  import SubTabs from "$lib/components/SubTabs.svelte";
  import AccountsSection from "$lib/components/settings/AccountsSection.svelte";

  // Accounts, in two tabs: Accounts (#accounts: net worth and a card for each type of account, AccountsSummary) and
  // Connections (#accounts/connections: the bank connections and their accounts, which were Settings → Accounts; the old
  // #setup/accounts and #setup/connections links come here). Each tab loads only what it shows.
  let { sub = "" }: { page?: string; sub?: string } = $props();
  const tab = $derived(sub === "connections" ? "connections" : "accounts");
</script>

<h1 class="sr-only">Accounts</h1>
<!-- 44 px tabs on a phone (the shared SubTabs are 40 px), so the page adds no tap target under the minimum. -->
<SubTabs label="Accounts" current={tab} class="mb-3 desktop:mb-4 phone:*:min-h-11"
  tabs={[{ id: "accounts", label: "Accounts", href: "#accounts" }, { id: "connections", label: "Connections", href: "#accounts/connections" }]} />

{#if tab === "connections"}
  <div class="flex flex-col gap-6"><AccountsSection load={() => loadAccounts()} /></div>
{:else}
  <AccountsSummary />
{/if}
