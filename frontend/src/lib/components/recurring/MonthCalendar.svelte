<script lang="ts">
  import { CARD } from "$lib/components/dashboard/cards";
  import EventsList from "$lib/components/overview/EventsList.svelte";
  import { fmt0, fmtDate, fmtSigned, monthLabel, parseDate } from "$lib/format";
  import type { ForecastEvent } from "$lib/types";
  import { cn } from "$lib/utils";
  import { monthEnd, monthWeeks, outCents } from "./calendar";

  // This month as a calendar, read-only: a dot on each day the forecast has something (a hollow amber one when something
  // that day is late), and the header's total is what those days take out of cash. A day opens its list under the grid
  // (the same rows as Next 30 days); a recurring item's name opens it. Arrow keys move between days (a week up and down),
  // Home and End to the week's ends; each day says its date, what's on it and the amounts.
  // `events`: the forecast's events for the month (comingUp, cut at the month's end); `today` the forecast's day.
  let { month, today, events, accounts = false, onopen }: {
    month: string; today: string; events: (ForecastEvent & { late_from?: string | null })[]; accounts?: boolean; onopen: (id: number) => void;
  } = $props();

  const weeks = $derived(monthWeeks(month));
  const byDay = $derived.by(() => {
    const out = new Map<string, typeof events>();
    for (const e of events) if (e.date.startsWith(month)) out.set(e.date, [...(out.get(e.date) ?? []), e]);
    return out;
  });
  const shown = $derived(events.filter((e) => e.date.startsWith(month)));
  const out = $derived(outCents(shown));
  const name = $derived(monthLabel(month).replace(/ \d{4}$/, ""));
  // The day whose list is open (and that takes the focus in the grid): today, or the 1st once today is past the month.
  let picked = $state<string | null>(null);
  const selected = $derived(picked && picked.startsWith(month) ? picked : today.startsWith(month) ? today : `${month}-01`);
  const dayEvents = $derived(byDay.get(selected) ?? []);
  const uid = $props.id();
  let grid = $state<HTMLElement | null>(null);

  const WEEKDAYS = [["M", "Monday"], ["T", "Tuesday"], ["W", "Wednesday"], ["T", "Thursday"], ["F", "Friday"], ["S", "Saturday"], ["S", "Sunday"]];
  const late = (list: typeof events) => list.some((e) => e.late_from);
  function label(d: string): string {
    const list = byDay.get(d) ?? [];
    const head = `${parseDate(d).toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })}${d === today ? ", today" : ""}`;
    if (!list.length) return `${head}: nothing in the forecast`;
    return `${head}: ${list.map((e) => `${e.name} ${fmtSigned(e.amount)}${e.late_from ? ", late" : ""}${e.overridden ? (Math.abs(e.amount) < 0.005 ? ", skipped" : ", edited") : ""}`).join("; ")}`;
  }

  async function move(to: string) {
    picked = to;
    await Promise.resolve();
    grid?.querySelector<HTMLButtonElement>(`[data-day-button="${to}"]`)?.focus();
  }
  function onkey(ev: KeyboardEvent) {
    const steps: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    const d = parseDate(selected);
    const dow = (d.getDay() + 6) % 7;
    const step = ev.key in steps ? steps[ev.key] : ev.key === "Home" ? -dow : ev.key === "End" ? 6 - dow : null;
    if (step === null) return;
    ev.preventDefault();
    const day = Math.min(Math.max(d.getDate() + step, 1), Number(monthEnd(month).slice(8)));
    move(`${month}-${String(day).padStart(2, "0")}`);
  }
</script>

<section class={CARD} aria-labelledby={`${uid}-title`} data-testid="recurring-calendar">
  <div class="mb-1.5 flex min-h-8 items-center"><h2 id={`${uid}-title`} class="text-[15px] font-semibold text-ink tabular-nums">{name} · {fmt0(out / 100)} out</h2></div>
  <p class="mb-2 text-[13px] leading-[18px] text-ink-2">
    {#if today.startsWith(month)}Still to come, {fmtDate(today)}–{fmtDate(monthEnd(month))}{:else}As the forecast has it{/if}
  </p>
  <div bind:this={grid} role="grid" aria-label={monthLabel(month)} tabindex="-1" class="outline-none" onkeydown={onkey}>
    <div role="row" class="grid grid-cols-7 gap-1 text-center text-[12px] text-ink-3">
      {#each WEEKDAYS as [short, long], i (i)}<span role="columnheader" aria-label={long}>{short}</span>{/each}
    </div>
    {#each weeks as week, w (w)}
      <div role="row" class="mt-1 grid grid-cols-7 gap-1 text-center text-[12px]">
        {#each week as d, i (d ?? `blank-${w}-${i}`)}
          {#if d}
            {@const list = byDay.get(d) ?? []}
            <div role="gridcell" aria-selected={d === selected}>
              <button type="button" data-day-button={d} tabindex={d === selected ? 0 : -1} aria-label={label(d)} onclick={() => (picked = d)}
                class={cn("relative flex h-11 w-full cursor-pointer flex-col items-center justify-center rounded-lg tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-link desktop:h-[34px]",
                  d < today ? "text-ink-3" : "text-ink-2", d === today && "font-semibold text-ink underline underline-offset-2", d === selected && "bg-card-2 text-ink")}>
                <span aria-hidden="true">{Number(d.slice(8))}</span>
                {#if list.length}
                  <i aria-hidden="true" data-mark={late(list) ? "late" : "due"}
                    class={cn("absolute bottom-1 size-[5px] rounded-full desktop:bottom-0.5", late(list) ? "border border-warning" : "bg-link")}></i>
                {/if}
              </button>
            </div>
          {:else}
            <div role="gridcell" aria-hidden="true"></div>
          {/if}
        {/each}
      </div>
    {/each}
  </div>
  <div class="mt-3 border-t border-border pt-2" id={`${uid}-day`} aria-label={`On ${fmtDate(selected)}`} role="region">
    <p class="mb-1 text-[13px] font-medium text-ink-2">{parseDate(selected).toLocaleDateString("en-US", { weekday: "long", month: "short", day: "numeric" })}</p>
    {#if dayEvents.length}
      <div class="-mx-3"><EventsList events={dayEvents} limit={dayEvents.length} variant="phone" readonly {accounts} {onopen} onchanged={() => {}} /></div>
    {:else}
      <p class="py-2 text-[13px] text-ink-3">Nothing in the forecast{selected < today ? " (it starts today)" : ""}.</p>
    {/if}
  </div>
</section>
