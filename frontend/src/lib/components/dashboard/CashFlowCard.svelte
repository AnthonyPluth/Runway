<script lang="ts">
  import { api } from "$lib/api";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import type { IncomeReport } from "$lib/components/reports/types";
  import { fmt0, monthShort, pct, thisMonth } from "$lib/format";
  import { CARD } from "./cards";

  // Six months of money in against money out (GET /api/reports/income, Cash Flow's Income view), as pairs of bars, with this
  // month's income, spending and the share of income kept so far above them. A link to Cash Flow. If it can't load it says
  // so, with Try again.
  const load = () => api<IncomeReport>(`/api/reports/income?end=${thisMonth()}&months=6`);
  let report = $state(load());
</script>

<section class={CARD} data-testid="cashflow-card">
  <CardHeader title="Cash flow" link="Cash Flow" href="#cashflow" />
  {#await report}
    <div class="h-[180px] animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" aria-busy="true" aria-label="Loading cash flow"></div>
  {:then r}
    {@const now = r.months.at(-1)}
    {@const top = Math.max(1, ...r.months.flatMap((m) => [m.income, m.spending]))}
    <dl class="grid grid-cols-3 gap-2">
      <div><dt class="text-[13px] leading-[18px] text-ink-2">Income</dt><dd class="text-[17px] font-semibold tabular-nums">{fmt0(now?.income ?? 0)}</dd></div>
      <div><dt class="text-[13px] leading-[18px] text-ink-2">Spending</dt><dd class="text-[17px] font-semibold tabular-nums">{fmt0(now?.spending ?? 0)}</dd></div>
      <div><dt class="text-[13px] leading-[18px] text-ink-2">Saved so far</dt><dd class="text-[17px] font-semibold tabular-nums">{now?.rate == null ? "—" : pct(Math.max(0, now.rate))}</dd></div>
    </dl>
    <ul class="mt-3 grid h-24 items-end gap-2" style:grid-template-columns={`repeat(${r.months.length}, minmax(0, 1fr))`}
      aria-label="Income and spending by month">
      {#each r.months as m (m.month)}
        <li class="flex h-full items-end justify-center gap-0.5" aria-label={`${monthShort(m.month)}: income ${fmt0(m.income)}, spending ${fmt0(m.spending)}`}>
          <span class="block w-[42%] max-w-[18px] rounded-t bg-income" style:height={`${(m.income / top) * 100}%`}></span>
          <span class="block w-[42%] max-w-[18px] rounded-t bg-spending" style:height={`${(m.spending / top) * 100}%`}></span>
        </li>
      {/each}
    </ul>
    <div class="mt-1.5 grid gap-2 text-center text-[11px] text-ink-3" style:grid-template-columns={`repeat(${r.months.length}, minmax(0, 1fr))`} aria-hidden="true">
      {#each r.months as m (m.month)}<span>{monthShort(m.month)}</span>{/each}
    </div>
    <div class="mt-2 flex gap-3.5 text-xs text-ink-2" aria-hidden="true">
      <span class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-income"></span>Income</span>
      <span class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-spending"></span>Spending</span>
    </div>
  {:catch}
    <div class="flex min-h-12 items-center justify-between gap-3 text-[13px] text-ink-2" data-failed="cashflow">
      <span>Couldn’t load cash flow</span>
      <button type="button" class="min-h-11 rounded-lg px-1 font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link" onclick={() => (report = load())}>Try again</button>
    </div>
  {/await}
</section>
