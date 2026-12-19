<script lang="ts">
  import { app } from "$lib/app.svelte";
  import NotConnected from "$lib/components/NotConnected.svelte";
  import SubTabs from "$lib/components/SubTabs.svelte";
  import Breakdown from "$lib/components/reports/Breakdown.svelte";
  import Cashflow from "$lib/components/reports/Cashflow.svelte";
  import Income from "$lib/components/reports/Income.svelte";
  import Merchants from "$lib/components/reports/Merchants.svelte";
  import Trends from "$lib/components/reports/Trends.svelte";

  // Cash Flow: five views of where the money went, each a route of its own (#cashflow/trends). Cash flow is the default.
  // The tab ids are the old Reports' (#reports/<tab> is redirected here), so a shared link keeps opening the same view.
  let { sub = "" }: { page?: string; sub?: string } = $props();
  const TABS = [
    { id: "cashflow", label: "Cash flow", view: Cashflow },
    { id: "breakdown", label: "Breakdown", view: Breakdown },
    { id: "merchants", label: "Merchants", view: Merchants },
    { id: "income", label: "Income", view: Income },
    { id: "trends", label: "Over time", view: Trends },
  ];
  const tab = $derived(TABS.find((t) => t.id === sub) ?? TABS[0]);
</script>

<h1 class="sr-only">Cash Flow</h1>
<!-- 44 px tabs on a phone (the shared SubTabs are 40 px), so the page adds no tap target under the minimum. -->
<SubTabs label="Cash Flow" current={tab.id} class="mb-3 desktop:mb-4 phone:*:min-h-11"
  tabs={TABS.map((t) => ({ id: t.id, label: t.label, href: t.id === "cashflow" ? "#cashflow" : `#cashflow/${t.id}` }))} />
{#if app.state?.connected}
  <tab.view />
{:else}
  <NotConnected title="Connect a bank to see where your money goes"
    text="Cash Flow is built from your transactions: income and spending, trends, merchants and more. The first sync brings in months of history." />
{/if}
