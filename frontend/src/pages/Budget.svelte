<script lang="ts">
  import { app } from "$lib/app.svelte";
  import BudgetView from "$lib/components/budget/BudgetView.svelte";
  import NotConnected from "$lib/components/NotConnected.svelte";

  // Budget: the month's budgets. (Recurring paychecks and bills are their own page, #recurring.)
</script>

<h1 class="sr-only">Budget</h1>
{#if !app.state?.connected}
  <NotConnected title="Connect a bank to set a budget"
    text="Budgets track what you spend in each category, from your transactions. The first sync brings in months of history." />
{:else}<BudgetView />{/if}
