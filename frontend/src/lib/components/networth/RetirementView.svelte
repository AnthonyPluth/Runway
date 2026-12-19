<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import RetirementPlanner from "$lib/components/investments/RetirementPlanner.svelte";
  import { loadPlan } from "$lib/components/investments/retirement";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { Report } from "$lib/components/reports/chart.svelte";
  import Status from "$lib/components/reports/Status.svelte";
  import { cn } from "$lib/utils";

  // The Plan page's body (#plan): the retirement planner. The plan comes with the investments data (it starts from the
  // portfolio's value and history), which works without any investment accounts: the planner then starts from Runway's
  // own figures. `accounts`: how many investment accounts that starting value adds up (the ones Investments counts).
  const plan = new Report(loadPlan);
  const loaded = $derived(plan.data);
</script>

{#if plan.error && !loaded}
  <Status error={plan.error} retry={() => plan.load()} what="your plan" />
{:else if !loaded}
  <div class="h-40 animate-pulse motion-reduce:animate-none rounded-2xl bg-card" role="status"><span class="sr-only">Loading…</span></div>
{:else}
  <section class={cn(CARD, "transition-opacity", plan.loading && "opacity-60")} aria-busy={plan.loading}>
    <CardHeader title="Retirement planner" />
    <RetirementPlanner data={loaded.plan} accounts={loaded.accounts} />
  </section>
{/if}
