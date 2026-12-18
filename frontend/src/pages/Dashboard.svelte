<script lang="ts">
  import { overviewFor, takeEarlyOverview } from "$lib/prefetch";
  import { app, overviewMemory, route } from "$lib/app.svelte";
  import AccountsCard from "$lib/components/dashboard/AccountsCard.svelte";
  import CashFlowCard from "$lib/components/dashboard/CashFlowCard.svelte";
  import CashForecastCard from "$lib/components/dashboard/CashForecastCard.svelte";
  import ComingUpCard from "$lib/components/dashboard/ComingUpCard.svelte";
  import NetWorthCard from "$lib/components/dashboard/NetWorthCard.svelte";
  import SpendingCard from "$lib/components/dashboard/SpendingCard.svelte";
  import ToReviewCard from "$lib/components/dashboard/ToReviewCard.svelte";
  import { worth as loadWorth } from "$lib/components/dashboard/worth.svelte";
  import AttentionPage from "$lib/components/overview/AttentionPage.svelte";
  import { setupReview } from "$lib/components/overview/forecastSheet.svelte";
  import { monthSpend } from "$lib/components/overview/monthSpend.svelte";
  import SetupChecklist from "$lib/components/overview/SetupChecklist.svelte";
  import { attention as attentionList, useForecast } from "$lib/components/shell/shell.svelte";
  import { Button } from "$lib/components/ui/button";
  import { viewport } from "$lib/phone.svelte";
  import { untrack } from "svelte";

  // The Dashboard: net worth first, then the cash forecast, what's waiting for review, this month's spending, what's coming
  // up, cash flow and the accounts by type; one column on a phone, two on a computer (net worth, spending and cash flow on
  // the left). The page title, the sync line and what needs attention are the shell's (PhoneHeader, TopBar, the sidebar).
  let { sub = "" }: { sub?: string } = $props();
  // #dashboard/attention is Needs attention, a page of its own that loads what it needs (AttentionPage): nothing else
  // here is loaded or drawn there. Each route draws the page afresh, so this holds for its life.
  const attentionPage = untrack(() => sub) === "attention";
  const connected = $derived(app.state?.connected);
  const setup = $derived(app.state?.setup);
  // Until you finish or dismiss it; with all four steps done it ends in the review of the forecast, which the forecast
  // settings can bring back.
  const setupLeft = $derived((!!setup && !setup.dismissed) || setupReview.open);
  // A reopened review doesn't outlive leaving the Dashboard, but goes along to Needs attention, where setup is on a phone.
  $effect(() => () => { if (route.page !== "dashboard" || route.sub !== "attention") setupReview.open = false; });
  const toForecast = () => document.getElementById("forecast")?.scrollIntoView({ block: "start" });
  const initial = overviewMemory.horizon ?? app.state?.horizon_days ?? 90;

  // The selected length is always the one on screen: a request only replaces `shown` (data, chart, sentence and the length
  // controls together) when it succeeds. Another length (or a change) keeps the forecast on screen until the new one
  // arrives, and only the latest request draws, if you click through lengths quickly.
  let shown = $state.raw(overviewMemory.last);
  let requested = $state<number | null>(overviewMemory.last && overviewMemory.last.days !== initial ? initial : null);   // a different length is on its way
  const days = $derived(shown?.days ?? requested ?? initial);
  let failed = $state<{ days: number } | null>(null);   // the last request that failed while a forecast is on screen
  let error = $state<Error | null>(null);
  let seq = 0;
  let intent = initial;   // the length the newest request asked for
  let picked = false;   // …and whether it was chosen (not just a refresh), so only a chosen length that arrives is remembered
  // The app's first draw may use the forecast main.ts asked for while the state was loading (lib/prefetch.ts).
  let early = attentionPage ? null : takeEarlyOverview();
  function load(d: number) {
    const n = ++seq;
    intent = d;
    requested = shown && shown.days !== d ? d : null;
    const reply = overviewFor(d, early);
    early = null;   // only the first request; every later one asks the server
    reply.then(
      (fc) => {
        if (n !== seq) return;
        shown = { fc, days: d }; overviewMemory.last = shown; requested = null; failed = null; error = null;
        if (picked) overviewMemory.horizon = d;   // the successful length is the one remembered, never a failed request
        useForecast(fc);
      },
      (e: Error) => {
        if (n !== seq) return;
        if (!shown) { error = e; return; }
        failed = { days: d };   // stays up (not a toast) until a replacement arrives or another length is chosen
        intent = shown.days; picked = false; requested = null;
      });
  }
  if (!attentionPage) load(initial);
  function setDays(v: string) { failed = null; picked = true; load(Number(v)); }
  const refresh = () => load(intent);
  const retry = () => { const d = failed!.days; picked = d !== shown!.days; load(d); };

  // What's put away on Needs attention (the shell's list, lib/components/shell/shell.svelte.ts): the forecast card leaves
  // those rows out.
  const dismissed = $derived(attentionList.dismissed);
  // This month's spending and net worth, each one request shared by the cards that show it.
  const spend = attentionPage ? null : monthSpend();
  const worth = attentionPage ? null : loadWorth();
</script>

{#if attentionPage}
  <AttentionPage />
{:else if !connected}
  <SetupChecklist welcome />
{:else}
  <h1 class="sr-only">Dashboard</h1>
  {#if error && !shown}
    <div class="rounded-2xl bg-card p-5">
      <p class="text-sm">Something went wrong: {error.message}</p>
      <Button class="mt-3" variant="outline" onclick={() => { error = null; load(intent); }}>Try again</Button>
    </div>
  {:else if !shown}
    <div class="space-y-4" aria-busy="true"><div class="h-64 animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div><div class="h-64 animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div></div>
  {:else}
    {@const fc = shown.fc}
    {#snippet forecast()}
      <CashForecastCard {fc} {days} shownDays={shown!.days} {requested} {failed} {dismissed} {setDays} {retry} onchange={refresh} />
    {/snippet}
    {#if viewport.phone}
      <div class="mx-auto flex max-w-2xl flex-col gap-3" data-testid="dashboard">
        <NetWorthCard worth={worth!} />
        {@render forecast()}
        <ToReviewCard />
        <SpendingCard spend={spend!} />
        <ComingUpCard {fc} limit={4} onchange={refresh} />
        <CashFlowCard />
        <AccountsCard worth={worth!} />
      </div>
    {:else}
      {#if setupLeft}<div class="mb-4"><SetupChecklist {fc} onretry={refresh} onfinish={toForecast} /></div>{/if}
      <div class="grid items-start gap-4 wide:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]" data-testid="dashboard">
        <div class="flex min-w-0 flex-col gap-4">
          <NetWorthCard worth={worth!} />
          <SpendingCard spend={spend!} />
          <CashFlowCard />
        </div>
        <div class="flex min-w-0 flex-col gap-4">
          {@render forecast()}
          <ToReviewCard />
          <ComingUpCard {fc} limit={5} onchange={refresh} />
          <AccountsCard worth={worth!} />
        </div>
      </div>
    {/if}
  {/if}
{/if}
