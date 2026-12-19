<script lang="ts">
  import { api } from "$lib/api";
  import { CARD } from "$lib/components/dashboard/cards";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import RangeSelector from "$lib/components/redesign/RangeSelector.svelte";
  import { showTransactions } from "$lib/filters.svelte";
  import { fmt0, fmtSigned0, monthLabel, monthShort, pct, plural, thisMonth } from "$lib/format";
  import { cn } from "$lib/utils";
  import Bars from "./Bars.svelte";
  import { monthTick, Report } from "./chart.svelte";
  import { drill } from "./look";
  import { monthsLabels, reportState as st } from "./state.svelte";
  import Status from "./Status.svelte";
  import Swatch from "./Swatch.svelte";
  import type { IncomeReport } from "./types";

  // Income: money in and money out each month side by side, what was left over, and the savings rate. The tiles are
  // this year so far whatever the months control says (it sets only the chart and its table). The server leaves out
  // the months before your first transaction, so the year's count is the months with history. The year isn't over, so
  // a shortfall is "so far" and not flagged red (like Cash flow's month in progress), and this month is drawn faint.
  const IN = "var(--income)", OUT = "var(--spending)";
  const report = new Report(() => api<IncomeReport>(`/api/reports/income?end=${thisMonth()}&months=${st.months}`));
  const rate = (r: number | null) => (r == null ? "—" : pct(r));
  /** The year's tiles in whole dollars that add up: money in and out rounded, left over what's between them. */
  function year(y: IncomeReport["year"]) {
    const i = Math.round(y.income), o = Math.round(y.spending), left = i - o;
    return { i, o, left, rate: i > 0 ? pct(left / i) : null };
  }
</script>

{#if !report.data || report.error}
  <Status error={report.error} retry={() => report.load()} />
{:else}
  {@const d = report.data}
  {@const y = year(d.year)}
  {@const now = thisMonth()}
  {@const title = (i: number) => `${monthLabel(d.months[i].month)}${d.months[i].month === now ? " (so far)" : ""}`}
  <div aria-busy={report.loading} class={cn("flex flex-col gap-3 transition-opacity", report.loading && "opacity-60")}>
    <section class={CARD} data-testid="income-year">
      <CardHeader title="This year" />
      <dl class="grid grid-cols-2 gap-x-2 gap-y-3 desktop:grid-cols-4">
        <div><dt class="text-[13px] leading-[18px] text-ink-2">Income</dt><dd class="text-[22px] leading-7 font-semibold"><Amount value={y.i} signed={false} cents={false} /></dd><dd class="text-[13px] leading-[18px] text-ink-3">{plural(d.year.months, "month")} so far</dd></div>
        <div><dt class="text-[13px] leading-[18px] text-ink-2">Spending</dt><dd class="text-[22px] leading-7 font-semibold"><Amount value={y.o} signed={false} cents={false} /></dd><dd class="text-[13px] leading-[18px] text-ink-3">not card payments or transfers</dd></div>
        <div><dt class="text-[13px] leading-[18px] text-ink-2">Saved</dt><dd class="text-[22px] leading-7 font-semibold"><Amount value={y.left} signed={false} cents={false} /></dd></div>
        {#if y.rate}<div><dt class="text-[13px] leading-[18px] text-ink-2">Savings rate</dt><dd class="text-[22px] leading-7 font-semibold tabular-nums">{y.rate}</dd></div>{/if}
      </dl>
    </section>

    <section class={CARD}>
      <CardHeader title="Income and spending by month" />
      <RangeSelector label="Months" class="mb-2 flex-wrap" options={monthsLabels} value={`${st.months} months`}
        onchange={(v) => { st.months = parseInt(v); report.load(); }} />
      <div class="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
        <span class="inline-flex items-center"><Swatch color={IN} />Income</span><span class="inline-flex items-center"><Swatch color={OUT} />Spending</span>
      </div>
      <Bars grouped labels={d.months.map((r) => monthTick(r.month, d.months.length > 12 && r.month.endsWith("-01")))}
        partial={d.months.at(-1)?.month === now}
        series={[{ name: "Income", color: IN, values: d.months.map((r) => r.income) }, { name: "Spending", color: OUT, values: d.months.map((r) => r.spending) }]}
        label="Income and spending by month" tipTitle={title}
        onpick={(i, name) => showTransactions(drill({ month: d.months[i].month, kind: name === "Income" ? "in" : name === "Spending" ? "out" : "" }))}
        pickTitle={(i, name) => `See transactions: ${name ? name.toLowerCase() : "everything"}, ${title(i)}`}>
        {#snippet extra(i)}
          <div class="flex justify-between gap-3 text-muted-foreground"><span>Saved</span><span class="tabular-nums">{fmtSigned0(Math.round(d.months[i].income) - Math.round(d.months[i].spending)).replace(/^\+/, "")}</span></div>
        {/snippet}
      </Bars>
    </section>

    <section class={CARD}>
      <CardHeader title="Month by month" />
      <table class="w-full text-sm">
        <thead>
          <tr class="text-left text-xs text-ink-2 [&>th]:pb-2 [&>th]:font-medium [&>th+th]:pl-4">
            <th>Month</th><th class="text-right">Income</th><th class="text-right">Spending</th><th class="text-right">Saved</th><th class="text-right max-sm:hidden">Savings rate</th>
          </tr>
        </thead>
        <tbody>
          {#each d.months.slice().reverse() as r (r.month)}
            {@const left = Math.round(r.income) - Math.round(r.spending)}
            <tr class="border-t border-[var(--edge)] [&>td]:py-2.5 [&>td+td]:pl-4 [&>td+td]:whitespace-nowrap">
              <td class="lg:whitespace-nowrap"><span class="max-lg:hidden">{monthLabel(r.month)}</span><span class="lg:hidden">{monthShort(r.month, true)}</span>{#if r.month === now}<span class="text-ink-2">{" (so far)"}</span>{/if}</td>
              <td class="text-right tabular-nums">{fmt0(r.income)}</td>
              <td class="text-right tabular-nums">{fmt0(r.spending)}</td>
              <td class={cn("text-right tabular-nums", left < 0 && r.month !== now && "text-(--low)")}>{fmtSigned0(left).replace(/^\+/, "")}</td>
              <td class="text-right text-ink-2 tabular-nums max-sm:hidden">{rate(r.rate)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </section>
  </div>
{/if}
