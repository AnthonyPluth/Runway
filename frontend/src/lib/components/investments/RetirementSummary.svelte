<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { Report } from "$lib/components/reports/chart.svelte";
  import Status from "$lib/components/reports/Status.svelte";
  import { fmt0, plural } from "$lib/format";
  import { cn } from "$lib/utils";
  import { verdict, VERDICT_TIP } from "./planner";
  import { headline, loadPlan, storedDollars } from "./retirement";

  // Investments › Retirement: the plan's headline, with the figures and the wording the planner has (the chance the money
  // lasts and its verdict, what's invested at retirement, what's left or when it runs out), and the way to the planner
  // itself, which lives under Plan: nothing is edited here. It reads the plan the planner would open with, in the dollars
  // (today's or future) this browser looks at the plan in.
  const plan = new Report(loadPlan);
  const loaded = $derived(plan.data);
  const top = $derived(loaded ? headline(loaded.plan, storedDollars()) : null);
  const successCls = (s: number) => (s >= 0.85 ? "text-[var(--good)]" : s >= 0.7 ? "text-[var(--warning)]" : "text-[var(--low)]");
</script>

<div aria-busy={plan.loading}>
  {#if plan.error && !loaded}
    <Status error={plan.error} retry={() => plan.load()} what="your retirement plan" />
  {:else if !loaded || !top}
    <div class="h-40 animate-pulse motion-reduce:animate-none rounded-2xl bg-card" role="status"><span class="sr-only">Loading…</span></div>
  {:else}
    <section class={cn(CARD, "transition-opacity", plan.loading && "opacity-60")} aria-busy={plan.loading} data-testid="retirement-summary">
      <CardHeader title="Retirement plan" link="Open Plan" href="#plan" />
      {#if top.state === "projection"}
        {@const shown = top.shown}
        {@const future = top.dollars === "future"}
        {#if loaded.plan.current > 0}
          <p class="mb-3 text-[13px] leading-[18px] text-ink-2" data-testid="starting-from">Starting from <span class="font-medium text-ink tabular-nums">{fmt0(loaded.plan.current)}</span> invested today{loaded.accounts ? ` (${plural(loaded.accounts, "account")})` : ""}</p>
        {/if}
        <dl class="grid gap-x-8 gap-y-3 sm:grid-cols-3">
          <div>
            <dt class="text-[13px] leading-[18px] text-ink-2">Chance your money lasts</dt>
            <dd class="flex items-baseline gap-2">
              <span class={cn("text-[26px] leading-8 font-semibold tabular-nums", successCls(shown.success))}>{Math.round(shown.success * 100)}%</span>
              <span class={cn("rounded-full border border-current/30 px-2 py-0.5 text-xs font-medium", successCls(shown.success))} title={VERDICT_TIP} data-testid="verdict">{verdict(shown.success)}</span>
            </dd>
            <dd class="text-[13px] leading-[18px] text-ink-2">to age {top.plan.plan_to_age}, across 1,000 simulated market paths</dd>
          </div>
          <div>
            <dt class="text-[13px] leading-[18px] text-ink-2">Invested at retirement{future ? ` · ${shown.years[shown.retireIndex]}` : ""}</dt>
            <dd class="text-[26px] leading-8 font-semibold tabular-nums">{fmt0(shown.atRetirement)}</dd>
            <dd class="text-[13px] leading-[18px] text-ink-2 tabular-nums">{fmt0(shown.low[shown.retireIndex])} – {fmt0(shown.high[shown.retireIndex])} likely</dd>
          </div>
          <div>
            {#if shown.runsOutAge != null}
              <dt class="text-[13px] leading-[18px] text-ink-2">Runs out</dt>
              <dd class="text-[26px] leading-8 font-semibold tabular-nums text-[var(--low)]">age {shown.runsOutAge}</dd>
            {:else}
              <dt class="text-[13px] leading-[18px] text-ink-2">Left at age {top.plan.plan_to_age}{future ? ` · ${shown.years[shown.years.length - 1]}` : ""}</dt>
              <dd class="text-[26px] leading-8 font-semibold tabular-nums">{fmt0(shown.atEnd)}</dd>
              {#if shown.lowRunsOutAge != null}<dd class="text-[13px] leading-[18px] text-ink-2">in poor markets it runs out at {shown.lowRunsOutAge}</dd>{/if}
            {/if}
          </div>
        </dl>
        <p class="mt-3 text-[13px] leading-[18px] text-ink-2">The full planner, with every input, lives under Plan.</p>
      {:else if top.state === "empty"}
        <p class="py-2 text-[15px] text-ink" data-testid="retirement-empty">Nothing to plan from yet</p>
        <p class="text-[13px] leading-[18px] text-ink-2">Runway plans from your investment accounts. Connect one, or enter holdings by hand, and the planner starts from real numbers.</p>
      {:else if top.state === "review"}
        <p class="py-2 text-[15px] text-ink" data-testid="retirement-review">Review your assumptions</p>
        <p class="text-[13px] leading-[18px] text-ink-2">Open Plan to check Runway’s figures and show your projection.</p>
      {:else}
        <p class="py-2 text-[13px] text-ink-2">{top.agesOk ? "Enter a birth year and retirement age to see the projection." : "Fix the ages in Plan to see the projection."}</p>
      {/if}
    </section>
  {/if}
</div>
