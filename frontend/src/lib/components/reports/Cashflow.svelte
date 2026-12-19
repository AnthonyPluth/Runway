<script lang="ts">
  import { api } from "$lib/api";
  import MonthPicker, { shiftMonth } from "$lib/components/MonthPicker.svelte";
  import { CARD } from "$lib/components/dashboard/cards";
  import Amount from "$lib/components/redesign/Amount.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import Row from "$lib/components/redesign/Row.svelte";
  import { Button } from "$lib/components/ui/button";
  import { showTransactions } from "$lib/filters.svelte";
  import { fmt0, fmtSigned0, monthLabel, pct, plural, thisMonth } from "$lib/format";
  import { isPhone } from "$lib/phone.svelte";
  import { cn } from "$lib/utils";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import Bars from "./Bars.svelte";
  import { monthTick, Report } from "./chart.svelte";
  import { catFilter, drill } from "./look";
  import Sankey from "./Sankey.svelte";
  import { reportState as st } from "./state.svelte";
  import Status from "./Status.svelte";
  import Swatch from "./Swatch.svelte";
  import type { Cashflow, IncomeReport, MerchantsReport } from "./types";

  // Cash flow: one month's summary (income, spending, saved, and six months of income against spending), where it went
  // and its top merchants, then the month as a Sankey with the same numbers as a table. A month that isn't over yet is
  // "so far", in muted text: on the 1st, rent is out and the paycheck isn't in, and that's no verdict on the month.
  // It shows this month until you pick another, and moves on with the calendar while it's open (a tab left open over
  // the 1st), unless you've picked one. The month picker shows the month asked for, so a failed load can't leave it
  // on the one before. The summary's card is always there: its month picker, and under it the loading, empty or failed
  // state; each of the six-month bars and the top merchants fails and retries on its own.
  const follow = () => {
    if (st.month && (st.monthPicked || st.month === thisMonth())) return false;
    st.month = thisMonth(); st.monthPicked = false;
    return true;
  };
  follow();
  const monthFirst = (m: string) => `${m}-01`;
  const report = new Report(() => api<Cashflow>(`/api/cashflow?month=${st.month}`));
  const months = new Report(() => api<IncomeReport>(`/api/reports/income?end=${st.month}&months=6`));
  // Each load keeps the month it was asked for (`dataKey`), so a drill-down from the merchants opens the month those
  // totals describe even when the cash flow already moved on, and an older answer never lands after a newer one.
  const merchants = new Report(() => api<MerchantsReport>(`/api/reports/merchants?start=${monthFirst(st.month!)}&end=${monthFirst(shiftMonth(st.month!, 1))}`), () => st.month);
  const loadAll = () => { report.load(); months.load(); merchants.load(); };
  $effect(() => {
    const check = () => { now = thisMonth(); if (follow()) loadAll(); };
    const timer = setInterval(check, 60_000);
    document.addEventListener("visibilitychange", check);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", check); };
  });
  function pick(m: string) {
    st.month = m;
    st.monthPicked = m !== thisMonth();
    loadAll();
  }
  const shift = (n: number) => pick(shiftMonth(st.month!, n));
  const share = (v: number, t: number) => (t > 0 ? pct(v / t) : "");
  const signed = (n: number) => fmtSigned0(n).replace(/^\+/, "");
  let now = $state(thisMonth());   // the calendar's month, kept current by the timer below
  const monthName = (m: string) => monthLabel(m).split(" ")[0];
  const cf = $derived(report.data);
  const asking = $derived(st.month! >= now);   // the month asked for is still under way
</script>

<div aria-busy={report.loading || months.loading || merchants.loading} class="flex flex-col gap-3">
  <section class={cn(CARD, "transition-opacity", report.loading && "opacity-60")} aria-busy={report.loading} data-testid="cashflow-summary">
    <div class="mb-1.5 flex min-h-8 flex-wrap items-center justify-between gap-2">
      <h2 class="min-w-0 truncate text-[15px] font-semibold text-ink">{asking ? `${monthName(st.month!)} so far` : "Summary"}</h2>
      <MonthPicker class="bg-card-2" labelClass="min-w-28 bg-transparent shadow-none dark:bg-transparent" month={st.month!} onchange={pick} />
    </div>
    {#if report.error}
      <Status compact error={report.error} retry={() => report.load()} what={monthLabel(st.month!)} />
    {:else if !cf}
      <div class="h-40 animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" role="status"><span class="sr-only">Loading…</span></div>
    {:else if !cf.income.length && !cf.spending.length}
      <p class="py-6 text-center text-sm text-ink-2">Nothing in {cf.month >= now ? `${monthName(cf.month)} yet` : monthLabel(cf.month)} ·
        <Button variant="link" size="sm" class="h-auto px-0 py-0 phone:min-h-11" onclick={() => shift(-1)}>Go back a month</Button></p>
    {:else}
      <!-- Whole dollars that add up: money in and out rounded, what's left over the difference of the two. -->
      {@const tin = Math.round(cf.total_in)}
      {@const tout = Math.round(cf.total_out)}
      {@const left = tin - tout}
      {@const short = monthName(cf.month)}
      {@const open = cf.month >= now}
      {@const bad = left < 0 && !open}
      {@const verdict = open ? (left >= 0 ? `Left over so far in ${short}` : `Spent more than came in so far in ${short}`)
        : left >= 0 ? "Left over" : "Spent more than came in"}
      <dl class="grid grid-cols-3 gap-2">
        <div><dt class="text-[13px] leading-[18px] text-ink-2">Income</dt><dd class="text-[22px] leading-7 font-semibold"><Amount value={tin} signed={false} cents={false} /></dd></div>
        <div><dt class="text-[13px] leading-[18px] text-ink-2">Spending</dt><dd class="text-[22px] leading-7 font-semibold"><Amount value={tout} signed={false} cents={false} /></dd></div>
        <div><dt class="text-[13px] leading-[18px] text-ink-2">Saved</dt><dd class={cn("text-[22px] leading-7 font-semibold", bad && "text-destructive")} data-saved><Amount value={left} signed={false} cents={false} /></dd></div>
      </dl>
      <p class={cn("mt-2 text-[13px] leading-[18px]", bad ? "font-semibold text-destructive" : "text-ink-2")} data-verdict>{verdict}{#if tin > 0}<span class="font-normal text-ink-2">{" · "}Savings rate {pct(left / tin)}</span>{/if}</p>
      <p class="text-[13px] leading-[18px] text-ink-3">Spending leaves out card payments and transfers.</p>
      <div class={cn("mt-3 transition-opacity", months.loading && "opacity-60")} aria-busy={months.loading}>
        {#if months.error}
          <Status compact error={months.error} retry={() => months.load()} what="the six months" />
        {:else if !months.data}
          <div class="h-32 animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" role="status"><span class="sr-only">Loading…</span></div>
        {:else}
          {@const d = months.data}
          {@const title = (i: number) => `${monthLabel(d.months[i].month)}${d.months[i].month === now ? " (so far)" : ""}`}
          <Bars grouped height={isPhone() ? 130 : 180} labels={d.months.map((r) => monthTick(r.month))} partial={d.months.at(-1)?.month === now}
            series={[{ name: "Income", color: "var(--income)", values: d.months.map((r) => r.income) },
              { name: "Spending", color: "var(--spending)", values: d.months.map((r) => r.spending) }]}
            label="Income and spending, last six months" tipTitle={title}
            onpick={(i, name) => showTransactions(drill({ month: d.months[i].month, kind: name === "Income" ? "in" : name === "Spending" ? "out" : "" }))}
            pickTitle={(i, name) => `See transactions: ${name ? name.toLowerCase() : "everything"}, ${title(i)}`} />
          <div class="mt-2 flex gap-3.5 text-xs text-ink-2" aria-hidden="true">
            <span class="inline-flex items-center"><Swatch color="var(--income)" />Income</span><span class="inline-flex items-center"><Swatch color="var(--spending)" />Spending</span>
          </div>
        {/if}
      </div>
    {/if}
  </section>

  {#if cf && !report.error && (cf.income.length || cf.spending.length)}
    {@const short = monthName(cf.month)}
    {@const open = cf.month >= now}
    {@const left = Math.round(cf.total_in) - Math.round(cf.total_out)}
    {@const cats = cf.spending.slice().sort((a, b) => b.value - a.value).slice(0, 6)}
    {@const mx = Math.max(1, ...cats.map((c) => c.value))}
    <div class="grid gap-3 desktop:grid-cols-2">
      <section class={cn(CARD, "transition-opacity", report.loading && "opacity-60")} data-testid="where-it-went">
        <CardHeader title="Where it went" link="Breakdown" href="#cashflow/breakdown" />
        {#if cats.length}
          <ul>
            {#each cats as c, i (c.name)}
              <li>
                <button type="button" onclick={() => showTransactions(drill({ month: cf.month, category: catFilter(c.name) }))}
                  title={`See transactions: ${c.name}, ${monthLabel(cf.month)}`}
                  class="block min-h-11 w-full rounded-lg py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-link">
                  <span class="flex items-baseline justify-between gap-3 text-[15px] leading-5"><span class="min-w-0 truncate text-ink">{c.name}</span><span class="tabular-nums text-ink">{fmt0(c.value)}</span></span>
                  <span class="mt-1.5 block h-2 overflow-hidden rounded-full bg-card-2" aria-hidden="true"><i class={cn("block h-full rounded-full", i === 0 ? "bg-primary" : "bg-[#5d636e]")} style:width={`${(c.value / mx) * 100}%`}></i></span>
                </button>
              </li>
            {/each}
          </ul>
        {:else}
          <p class="py-4 text-center text-sm text-ink-2">No spending in {monthLabel(cf.month)}.</p>
        {/if}
      </section>

      <section class={cn(CARD, "transition-opacity", merchants.loading && "opacity-60")} aria-busy={merchants.loading} data-testid="top-merchants">
        <CardHeader title="Top merchants" link="Merchants" href="#cashflow/merchants" />
        {#if merchants.error}
          <Status compact error={merchants.error} retry={() => merchants.load()} what="the top merchants" />
        {:else if !merchants.data}
          <div class="h-24 animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" role="status"><span class="sr-only">Loading…</span></div>
        {:else if merchants.data.merchants.length}
          <div class="divide-y divide-[var(--edge)]">
            {#each merchants.data.merchants.slice(0, 4) as x (x.name)}
              <Row title={x.name} sub={plural(x.count, "transaction")} amount={x.total} plain onclick={() => showTransactions(drill({ q: x.name, month: merchants.dataKey ?? cf.month }))} />
            {/each}
          </div>
        {:else}
          <p class="py-4 text-center text-sm text-ink-2">No merchants in {monthLabel(merchants.dataKey ?? cf.month)}.</p>
        {/if}
      </section>
    </div>

    <section class={cn(CARD, "transition-opacity", report.loading && "opacity-60")}>
      <CardHeader title={`${short} cash flow`} />
      <Sankey {cf} monthName={short} />
      <details class="group mt-2" open={isPhone()}>
        <summary class="flex w-fit cursor-pointer list-none items-center gap-1.5 text-sm text-ink-2 select-none hover:text-ink phone:min-h-11 [&::-webkit-details-marker]:hidden">
          <ChevronRight class="size-4 shrink-0 transition-transform group-open:rotate-90" aria-hidden="true" />Show as table
        </summary>
        <table class="mt-2 w-full max-w-xl text-sm">
          {#snippet head(title: string)}
            <tr class="text-left text-xs text-ink-2 [&>th]:pb-1 [&>th]:pt-3 [&>th]:font-medium"><th>{title}</th><th class="text-right">{title === "Money in" ? "Amount" : ""}</th><th class="text-right">{title === "Money in" ? "Share" : ""}</th></tr>
          {/snippet}
          {#snippet row(name: string, v: number, sh: string, indent = "")}
            <tr class="border-t border-[var(--edge)] [&>td]:py-1.5">
              <td class={cn("w-full max-w-0", indent && "pl-7")}><span class="block truncate" title={indent ? `${indent} > ${name}` : name}>{#if indent}<span class="text-ink-2">{indent} &gt;</span> {/if}{name}</span></td>
              <td class="pl-3 text-right whitespace-nowrap tabular-nums">{fmt0(v)}</td><td class="pl-3 text-right text-ink-2 tabular-nums">{sh}</td>
            </tr>
          {/snippet}
          <tbody>
            {@render head("Money in")}
            {#each cf.income as n (n.name)}{@render row(n.name, n.value, share(n.value, cf.total_in))}{/each}
            {@render head("Money out")}
            {#each cf.spending as n (n.name)}
              {@render row(n.name, n.value, share(n.value, cf.total_out))}
              {#each n.children as k (k.name)}{@render row(k.name, k.value, share(k.value, cf.total_out), n.name)}{/each}
            {/each}
            <tr class="border-t border-[var(--edge)] font-semibold [&>td]:py-1.5"><td>{open ? "Left over so far" : "Left over"}</td><td class="pl-3 text-right whitespace-nowrap tabular-nums">{signed(left)}</td><td></td></tr>
          </tbody>
        </table>
      </details>
    </section>
  {/if}
</div>
