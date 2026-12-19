<script lang="ts">
  import HoldingDetail from "$lib/components/investments/HoldingDetail.svelte";
  import InvestmentsView from "$lib/components/investments/InvestmentsView.svelte";
  import RetirementSummary from "$lib/components/investments/RetirementSummary.svelte";
  import EquityView from "$lib/components/networth/EquityView.svelte";
  import SubTabs from "$lib/components/SubTabs.svelte";

  // Investments, in three tabs, each a route of its own: Holdings (#investments), Equity (#investments/equity: Net worth's
  // Equity tab, #networth/equity opens here) and Retirement (#investments/retirement: the plan's headline, with the way to
  // Plan). #investments/holding/<security id> is one holding's page. (The old #networth/investments opens Holdings:
  // lib/app.svelte.ts.)
  let { sub = "" }: { page?: string; sub?: string } = $props();
  const holdingId = $derived.by(() => {
    if (!sub.startsWith("holding/")) return null;
    try { return decodeURIComponent(sub.slice("holding/".length)) || null; } catch { return null; /* a mangled address: the list */ }
  });
  const tab = $derived(sub.split("/")[0] === "equity" ? "equity" : sub.split("/")[0] === "retirement" ? "retirement" : "holdings");
</script>

{#if holdingId}
  {#key holdingId}<HoldingDetail id={holdingId} />{/key}
{:else}
  <h1 class="sr-only">Investments</h1>
  <!-- 44 px tabs on a phone (the shared SubTabs are 40 px), so the page adds no tap target under the minimum. -->
  <SubTabs label="Investments" current={tab} class="mb-3 desktop:mb-4 phone:*:min-h-11"
    tabs={[{ id: "holdings", label: "Holdings", href: "#investments" }, { id: "equity", label: "Equity", href: "#investments/equity" },
      { id: "retirement", label: "Retirement", href: "#investments/retirement" }]} />
  {#if tab === "equity"}
    <EquityView />
  {:else if tab === "retirement"}
    <RetirementSummary />
  {:else}
    <InvestmentsView />
  {/if}
{/if}
