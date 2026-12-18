<script lang="ts">
  import EquityView from "$lib/components/networth/EquityView.svelte";
  import RetirementView from "$lib/components/networth/RetirementView.svelte";
  import SubTabs from "$lib/components/SubTabs.svelte";

  // What's left of Net worth until Investments and Plan get pages of their own (#699): its Equity view (#investments/equity)
  // and its Retirement view (#plan). Its summary is the Accounts page now (pages/Accounts.svelte), which Summary opens.
  let { sub = "" }: { sub?: string } = $props();
</script>

<div class="mb-4 flex items-center gap-1">
  <h1 class="text-[34px] leading-[1.05] font-extrabold tracking-[-0.035em]">Net worth</h1>
</div>
<SubTabs label="Net worth" current={sub === "retirement" ? "retirement" : "equity"} tabs={[
  { id: "summary", label: "Summary", href: "#accounts" },
  { id: "equity", label: "Equity", href: "#investments/equity" },
  { id: "retirement", label: "Retirement", href: "#plan" },
]} />

{#if sub === "retirement"}
  <RetirementView />
{:else}
  <EquityView />
{/if}
