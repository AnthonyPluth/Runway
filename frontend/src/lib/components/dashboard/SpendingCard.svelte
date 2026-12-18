<script lang="ts">
  import type { MonthSpend } from "$lib/components/overview/monthSpend.svelte";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { fmt0, monthShort } from "$lib/format";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import { CARD, overBudgetLine } from "./cards";

  // This month's spending: the total so far, how it sits against last month at the same day, both months as lines added up
  // day by day (GET /api/month_pace), and one line naming the categories over budget (GET /api/budget, the Budget page's),
  // a link to Budget; with none over, no line. If the month can't load it says so, with Try again.
  let { spend }: { spend: MonthSpend } = $props();

  const longMonth = (m: string) => { const [y, mo] = m.split("-").map(Number); return new Date(y, mo - 1, 1).toLocaleDateString("en-US", { month: "long" }); };
  const H = 100, W = 1000;
  const LAST = "#5d636e";   // last month's line: the design's grey
</script>

<section class={CARD} data-testid="spending-card">
  <CardHeader title="Spending" link="Budget" href="#budget" />
  {#await spend.value}
    <div class="h-[196px] animate-pulse rounded-xl bg-card-2 motion-reduce:animate-none" aria-busy="true" aria-label="Loading spending"></div>
  {:then [pace, budget]}
    {@const diff = pace.spent - pace.last_same_point}
    {@const n = Math.max(budget.days_in_month, pace.last.length, pace.this.length, 2)}
    {@const top = Math.max(1, ...pace.this, ...pace.last) * 1.05}
    {@const x = (i: number) => (i / (n - 1)) * W}
    {@const y = (v: number) => H - (v / top) * H}
    {@const line = (vs: number[]) => vs.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("")}
    {@const over = overBudgetLine(budget)}
    {@const at = pace.this.length - 1}
    <p class="text-[30px] leading-9 font-semibold tracking-[-0.02em] tabular-nums" data-testid="spent">{fmt0(pace.spent)}</p>
    <p class="text-[13px] leading-[18px] text-ink-2">this month · {#if Math.abs(diff) < 1}about the same as this time in {longMonth(pace.prev_month)}{:else}{fmt0(Math.abs(diff))} {diff > 0 ? "more" : "less"} than this time in {longMonth(pace.prev_month)}{/if}</p>
    <div class="relative mt-2.5">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" class="block w-full overflow-visible" style:height={`${H}px`} role="img"
        aria-label={`Spending added up day by day: ${fmt0(pace.spent)} so far in ${longMonth(pace.month)}, ${fmt0(pace.last_same_point)} at this point in ${longMonth(pace.prev_month)} and ${fmt0(pace.last_total)} in all of it`}>
        <path d={`M0 ${H / 2}H${W}`} stroke="rgb(255 255 255 / 6%)" vector-effect="non-scaling-stroke" />
        {#if pace.last.length}<path d={line(pace.last)} fill="none" stroke={LAST} stroke-width="2" stroke-dasharray="4 4" vector-effect="non-scaling-stroke" />{/if}
        {#if pace.this.length}<path d={line(pace.this)} fill="none" stroke="var(--primary)" stroke-width="2" vector-effect="non-scaling-stroke" />{/if}
      </svg>
      {#if at >= 0}
        <span class="absolute size-2.5 rounded-full bg-primary shadow-[0_0_0_2px_var(--card)]" aria-hidden="true"
          style:left={`calc(${(at / (n - 1)) * 100}% - 5px)`} style:top={`${y(pace.this[at]) - 5}px`}></span>
      {/if}
      <div class="mt-1.5 flex justify-between text-[11px] leading-[14px] text-ink-3" aria-hidden="true">
        <span>{monthShort(pace.month)} 1</span><span>Today</span><span>{monthShort(pace.month)} {budget.days_in_month}</span>
      </div>
    </div>
    <ul class="mt-2 flex gap-3.5 text-xs text-ink-2" aria-hidden="true">
      <li class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px] bg-primary"></span>{longMonth(pace.month)}</li>
      <li class="flex items-center gap-1.5"><span class="size-2.5 rounded-[3px]" style:background={LAST}></span>{longMonth(pace.prev_month)}</li>
    </ul>
    {#if over}
      <a href="#budget" class="mt-1.5 flex min-h-12 items-center gap-3 rounded-lg border-t border-border py-1.5 outline-none focus-visible:ring-2 focus-visible:ring-link" data-testid="over-budget">
        <span class="size-[7px] shrink-0 rounded-full bg-warning" aria-hidden="true"></span>
        <span class="min-w-0 flex-1 text-[15px] leading-5">{over}</span>
        <ChevronRight class="size-4 shrink-0 text-ink-3" aria-hidden="true" />
      </a>
    {/if}
  {:catch}
    <div class="flex min-h-12 items-center justify-between gap-3 text-[13px] text-ink-2" data-failed="spending">
      <span>Couldn’t load spending</span>
      <button type="button" class="min-h-11 rounded-lg px-1 font-medium text-link outline-none focus-visible:ring-2 focus-visible:ring-link" onclick={spend.retry}>Try again</button>
    </div>
  {/await}
</section>
