<script lang="ts">
  import { apiCall } from "$lib/contract";
  import { app } from "$lib/app.svelte";
  import BankBadge from "$lib/components/BankBadge.svelte";
  import { Button } from "$lib/components/ui/button";
  import { showTransactions } from "$lib/filters.svelte";
  import * as Popover from "$lib/components/ui/popover";
  import * as Sheet from "$lib/components/ui/sheet";
  import { Segmented } from "$lib/components/ui/toggle-group";
  import { barWidth, fmt, fmt0, monthLabel, monthShort } from "$lib/format";
  import { viewport } from "$lib/phone.svelte";
  import Repeat from "@lucide/svelte/icons/repeat";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import CalendarDays from "@lucide/svelte/icons/calendar-days";
  import { cn } from "$lib/utils";
  import { commas } from "$lib/commas";
  import { toast } from "svelte-sonner";
  import type { BudgetCategory, PayAccount } from "./types";
  import { act } from "$lib/act";
  import { undoable } from "$lib/undo";

  // A row per category: its name (a link to its transactions) with, on the right, what's spent against its budget ("$53 of $350"),
  // which is also the button that opens the row's editor; under them a bar (what's spent against its budget, with a tick for how far
  // through the month it is), and under that what's left ("$297 left"). A spending row that's over says "over by $42" in amber
  // beside its name and fills its bar in amber (the bar stops at the end of its track), so the state is never colour alone. The editor
  // holds everything else: the amount and the months it's for, rollover, the account its spending goes on and the note of what
  // rolled in. A budget that rolls over, or has an amount of its own this month, says so with a small icon before the amount.
  // `budgets` is true in the Categories card. `account` is the card or account its spending goes on (its own, else its parent's,
  // else the one used most; chosen in Settings → Categories), shown in the editor. What's still expected this month
  // (recurring payments that haven't come yet, `expected`) is the bar's lighter part after what's spent.
  // `income`: an income category, whose budget is what's expected to come in and `spent` what has. More is good: its
  // bar is the same grey, going over isn't a warning (its figure is green), and it has no rollover or card.
  // `share`: a row without a budget gets a muted bar of this share (0–1) of the spending in the same card, none when it's undefined.
  // `toggle`: a category with subcategories has a button after its name that shows or hides them (`expanded`); `over` is how
  // many of them are over budget, said beside the button while they are hidden.
  // `locked`: the page isn't sure these figures are the month it's showing (another month is loading, or a reload
  // failed), so every control that changes a budget is off until it is.
  // `onchanged` reloads the page after a change (and after a failed reset, so the row shows what's saved).
  let { c, month, sub = false, budgets = false, income = false, share, toggle, pace, payAccounts, account = null, locked = false, onchanged }: {
    c: BudgetCategory; month: string; sub?: boolean; budgets?: boolean; income?: boolean; share?: number; toggle?: { expanded: boolean; over: number; onclick: () => void }; pace: number; payAccounts: PayAccount[];
    account?: string | null; locked?: boolean; onchanged: () => void;
  } = $props();

  const brand = $derived(account ? app.state?.brands?.[account] : undefined);
  const accountName = $derived(account ? payAccounts.find((x) => x.id === account)?.name ?? brand?.institution ?? undefined : undefined);
  const avail = $derived(c.available ?? c.budget);
  const pct = $derived(avail != null && avail > 0 ? Math.max(0, c.spent / avail) : c.spent > 0 ? 1 : 0);
  const over = $derived(avail != null && c.spent > avail);
  const expected = $derived(c.expected ?? 0);
  const coming = $derived(expected > 0.005);
  // Over once what's still expected comes (and not over already).
  const overSoon = $derived(!income && !over && coming && avail != null && c.spent + expected > avail + 0.005);
  const expShare = $derived(avail != null && avail > 0 ? expected / avail : coming ? 1 : 0);
  const carried = $derived(c.carried ?? 0);
  const showPace = $derived(pace > 0 && pace < 1);
  const warnOver = $derived(over && !income);   // spending over its budget is red; income over what's expected isn't
  // Whole dollars, like the rest of the page; cents only when rounding would make a small amount read as $0.
  const money = (v: number | null) => (v != null && Math.abs(v) >= 0.005 && Math.abs(v) < 0.5 ? fmt(v) : fmt0(v));
  // The one figure on the right: what's left or how far over (a budget), else what's been spent.
  const figure = $derived.by(() => {
    if (c.budget == null || avail == null) return money(c.spent);
    if (income) return over ? `${money(c.spent - avail)} over` : `${money(avail - c.spent)} to come`;
    return over ? `${money(c.spent - avail)} over` : `${money(c.left)} left`;
  });
  // The right-hand button reads "spent of budget"; what's left (or how far over) is the line under the bar, and "over by" sits beside the name.
  const spentOf = $derived(c.budget == null || avail == null ? money(c.spent) : `${money(c.spent)} of ${money(avail)}`);
  const overBy = $derived(warnOver && avail != null ? `over by ${money(c.spent - avail)}` : "");
  // What the bar and figure say beyond the figure itself, for the bar's label, the figure's tooltip and screen readers.
  const notes = $derived.by(() => {
    if (c.budget == null || avail == null) return [];
    if (income) return coming ? [`${money(expected)} scheduled`] : [];
    if (overSoon) return [`${money(c.spent + expected - avail)} over with what’s coming`];
    if (coming) return [`${money(expected)} still coming`];
    return showPace && c.spent > avail * pace * 1.1 ? ["ahead of pace"] : [];
  });
  const detail = $derived(c.budget == null || avail == null ? "" : [`${money(c.spent)} spent of ${money(avail)}`, ...notes].join(", "));
  // The line under the bar: what's left (an income row: still to come, or over), then the notes. A spending row that's over says so beside its name instead (its notes stay in the tooltip and the button's name).
  const under = $derived(c.budget == null || avail == null ? [] : warnOver ? [] : [figure, ...notes]);
  const underTone = $derived(overSoon ? "text-warning" : income && over ? "text-good" : "text-ink-3");
  const status = $derived((warnOver ? [overBy, ...notes] : under).filter(Boolean).join(", "));

  // Rollover is switched in the row's editor; an income category and a subcategory have none.
  const canRoll = $derived(budgets && c.budget != null && !sub && !income);

  // The category name opens Transactions showing exactly what adds up to it (and what's still
  // expected, in its Upcoming).
  function open(e: MouseEvent) {
    e.preventDefault();
    showTransactions({ category: c.name, month, scope: "budget" });
  }

  // A month of its own: a budget's amount for the month on screen only (December's gifts), every other month keeping
  // the usual one (`usual_budget`). The amount is a button that opens its editor (a popover; a sheet from the bottom on a
  // phone): the amount and, in the Categories card once there's a budget, which months it's for ("This month only" or
  // "Usual monthly amount"), with what that means beside it. Nothing is sent until Save; Cancel (or Escape, or a click
  // away) sends nothing. Amounts mean what POST /api/budget says: as the usual amount, an empty box or 0 removes the
  // budget; for the month, an empty box takes it back to the usual amount and 0 budgets nothing that month.
  const ownMonth = $derived(c.month_budget != null);
  const usual = $derived(c.usual_budget ?? c.budget);
  const monthName = $derived(monthShort(month, true));
  const canMonth = $derived(budgets && c.budget != null);   // a month's own amount needs a budget (the API says so too)

  const uid = $props.id();
  const title = $derived(`Edit ${c.name} budget`);
  const fieldName = $derived(`${title}: ${c.budget != null ? money(c.budget) : income && !sub ? "Expected, not set" : "not set"}`
    + (c.budget == null ? "" : canMonth && ownMonth ? `, ${monthName} only` : ", usual monthly amount"));
  const fieldCls = "-my-0.5 inline-flex h-11 min-w-11 shrink-0 cursor-pointer items-center justify-end gap-1.5 rounded-lg px-1.5 text-right text-[15px] font-medium whitespace-nowrap tabular-nums outline-none hover:bg-card-2 focus-visible:ring-2 focus-visible:ring-link disabled:cursor-default disabled:opacity-50 sm:h-9 sm:-my-0";

  type Scope = "month" | "usual";
  let editing = $state(false);
  let at = $state("");   // the month the editor was opened on: what it saves to, whatever is on screen by then
  let scope = $state<Scope>("usual");
  let draft = $state("");
  let typed = false;   // the amount was changed by hand: switching scope keeps it rather than showing that scope's amount
  let saving = $state(false);
  let error = $state("");
  let amountBox = $state<HTMLInputElement>();
  const atName = $derived(monthShort(at || month, true));
  const atLong = $derived(monthLabel(at || month));
  const scopeOf = $derived<Scope>(canMonth ? scope : "usual");
  function amountIn(s: Scope): string {
    const v = s === "month" ? (c.month_budget ?? c.budget) : usual;
    return v == null ? "" : String(v);
  }
  const blank = $derived(draft.trim() === "");
  const zero = $derived(!blank && Number(draft) === 0);
  // Nothing to save: an empty box where there's nothing to clear.
  const nothing = $derived(blank && (scopeOf === "month" ? !ownMonth : c.budget == null));
  // What saving would do, said before anything is sent.
  const scopeNote = $derived(scopeOf === "month"
    ? `Applies to ${atLong} only. Other months keep ${money(usual)}.`
    : `Used in months without their own amount.${ownMonth ? ` ${atLong} keeps its own ${money(c.month_budget)}.` : ""}`);
  const outcome = $derived(scopeOf === "month"
    ? (blank ? (ownMonth ? `No amount takes ${atLong} back to the usual ${money(usual)}.` : `Enter an amount for ${atLong}.`)
      : zero ? `$0 budgets nothing in ${atLong}; other months keep ${money(usual)}.` : "")
    : (blank || zero) && c.budget != null ? `No amount removes the ${c.name} budget from every month, months with their own amount included.` : "");

  function start() {
    if (locked) return;
    at = month; scope = ownMonth ? "month" : "usual"; draft = amountIn(scope); typed = false; error = ""; editing = true;
  }
  function cancel() { editing = false; error = ""; }
  function pickScope(v: string) {
    scope = v as Scope; error = "";
    if (!typed) draft = amountIn(scope);
  }
  function focusAmount(e: Event) {
    e.preventDefault();
    amountBox?.focus();
    amountBox?.select();
  }
  // Another month on screen while the editor is open (and not saving): it closes without sending anything, so nothing
  // can land on a month other than the one it names.
  $effect(() => { if (editing && month !== at && !saving) cancel(); });

  async function save() {
    if (saving || locked || nothing || !editing) return;
    const [name, m, label, s, amount, kept] = [c.name, at, atName, scopeOf, draft.trim(), c.month_budget];
    if (s === "month" && amount === "") { await resetMonth(); return; }
    error = "";
    let failed = "";
    const ok = await act(async () => {
      const body = s === "month" ? { category: name, month: m, amount } : { category: name, amount };
      const r = await apiCall<"POST /api/budget">("/api/budget", { method: "POST", body });
      if (s === "month") {
        const raised = (r.raised ?? []).map((x) => `${x.category} raised to ${fmt0(x.amount)} in ${label} only`);
        toast.success([`${name}: ${money(Number(amount))} in ${label} only`, ...raised].join(" · "));
      } else if (amount === "" || Number(amount) === 0) {
        toast.success(`${name} budget removed`);
      } else {
        const raised = (r.raised ?? []).map((x) => `${x.category} usual amount raised to ${fmt0(x.amount)}`);
        toast.success([`${name}: usual amount ${money(Number(amount))} a month`, ...raised,
          ...(kept != null ? [`${label} keeps its own ${money(kept)}`] : [])].join(" · "));
      }
    }, { busy: (on) => (saving = on), onError: (msg) => (failed = msg) });
    if (ok) { editing = false; onchanged(); return; }
    // The editor stays open with the error, so it can be tried again; if it was closed (or another month came on
    // screen) meanwhile, the error is a toast instead.
    if (editing && month === m) error = failed;
    else { editing = false; toast.error(failed); }
  }

  // The month goes back to the usual amount ("Reset this month to usual" in the editor, or saving an empty amount for the
  // month). The toast's Undo sets the month's own amount again, exactly as it was (0 included), for the month and category
  // it was taken from, whatever is on screen by then. A failed reset leaves the month's amount as it is, with the error
  // in the editor (or a toast, if the editor was closed or another month came on screen meanwhile).
  async function resetMonth() {
    const [name, m, was, label, back] = [c.name, at, c.month_budget, monthShort(at, true), usual];
    const post = (amount: string) => apiCall<"POST /api/budget">("/api/budget", { method: "POST", body: { category: name, month: m, amount } });
    let failed = "";
    const done = await act(async () => {
      await post("");
      if (was != null) {
        undoable(`${name} is back to ${fmt0(back)} in ${label}`, async () => {
          await post(String(was));
          onchanged();
          return `${name}: ${money(was)} in ${label} only`;
        });
      }
    }, { busy: (on) => (saving = on), onError: (msg) => (failed = msg) });
    if (done) editing = false;
    else if (editing && month === m) error = failed;
    else { editing = false; toast.error(failed); }
    onchanged();   // the page reloads either way, so a failed reset shows what's saved again
  }

  // Rolling over: what's left at the end of a month adds to the next, starting this month.
  async function setRollover(on: boolean) {
    await act(async () => {
      await apiCall<"POST /api/budget">("/api/budget", { method: "POST", body: { category: c.name, rollover: on } });
      toast.success(on ? `${c.name} rolls over from this month on` : `${c.name} no longer rolls over`);
    });
    onchanged();
  }
</script>

<div class="py-1.5" data-budget-row>
  <div class="flex items-center gap-2">
    <div class="flex min-w-0 flex-1 items-center gap-1">
      <a href="#transactions" onclick={open} title={c.name}
        class={cn("-my-0.5 flex h-11 min-w-0 items-center rounded-md text-[15px] hover:underline sm:my-0 sm:h-9", sub ? "pl-3 text-ink-2" : "text-ink")}><span class="truncate">{c.name}</span></a>
      {#if toggle}
        <button type="button" onclick={toggle.onclick} aria-expanded={toggle.expanded} data-subs-toggle
          aria-label={`${toggle.expanded ? "Hide" : "Show"} ${c.name} subcategories${!toggle.expanded && toggle.over ? `, ${toggle.over} ${toggle.over === 1 ? "subcategory" : "subcategories"} over budget` : ""}`}
          class="-my-0.5 inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center gap-0.5 rounded-md text-ink-3 hover:bg-card-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-link focus-visible:outline-none sm:my-0 sm:h-9 sm:w-9">
          {#if !toggle.expanded && toggle.over}<span class="text-xs text-warning" aria-hidden="true" data-subs-over>▲</span>{/if}
          <ChevronRight class={cn("size-4 transition-transform motion-reduce:transition-none", toggle.expanded && "rotate-90")} aria-hidden="true" />
        </button>
      {/if}
      {#if overBy}<span class="shrink-0 text-[13px] whitespace-nowrap text-warning tabular-nums" data-over>{overBy}</span>{/if}
    </div>
    <!-- The amount is the button that opens the editor: what's spent against the budget (else what's spent). Its name says the budget amount, which months it is, and the status. -->
    {#if viewport.phone}
      <button type="button" disabled={locked} onclick={start} aria-haspopup="dialog" aria-expanded={editing}
        aria-label={`${fieldName}, ${spentOf}${status ? `, ${status}` : ""}`} title={detail || undefined} class={fieldCls} data-budget-field>{@render field()}</button>
    {:else}
      <Popover.Root bind:open={() => editing, (o) => (o ? start() : cancel())}>
        <Popover.Trigger disabled={locked} aria-label={`${fieldName}, ${spentOf}${status ? `, ${status}` : ""}`} title={detail || undefined} class={fieldCls} data-budget-field>{@render field()}</Popover.Trigger>
        <Popover.Content role="dialog" class="w-80" align="end" onOpenAutoFocus={focusAmount} aria-labelledby={`${uid}-title`}>
          <h2 id={`${uid}-title`} class="mb-3 text-[15px] font-semibold">{title}</h2>
          {@render editor()}
        </Popover.Content>
      </Popover.Root>
    {/if}
  </div>
  {#if c.budget != null}
    <div class="relative mt-0.5 h-1.5 rounded-full bg-foreground/10" role="img" title={detail}
      aria-label={income ? `${Math.round(pct * 100)}% of expected income received${coming ? `, ${Math.round(expShare * 100)}% more scheduled` : ""}`
        : `${Math.round(pct * 100)}% of budget used${coming ? `, ${Math.round(expShare * 100)}% more coming` : ""}`}>
      <!-- What's still coming: drawn from the start, under what's spent, so the lighter part shows after it. -->
      {#if coming && !over}
        <div class={cn("absolute inset-y-0 left-0 rounded-full opacity-45", overSoon ? "bg-warning" : "bg-ink-3")}
          style:width={barWidth(pct + expShare)} data-expected></div>
      {/if}
      <div class={cn("relative h-full rounded-full", warnOver ? "bg-warning" : "bg-ink-3")} style:width={barWidth(pct)}></div>
      {#if showPace}
        <div class="absolute -top-[3px] -bottom-[3px] w-0.5 rounded-sm bg-ink" style:left={`${(pace * 100).toFixed(1)}%`}
          title="Where you'd be at an even pace today"></div>
      {/if}
    </div>
    {#if under.length}
      <p class={cn("mt-1 text-[13px] tabular-nums", underTone)} data-budget-under>{#if overSoon}<span aria-hidden="true">▲</span> {/if}{under.join(" · ")}</p>
    {/if}
  {:else if share != null && share > 0}
    <div class="relative mt-0.5 h-1.5 rounded-full bg-foreground/10" role="img" aria-label={`${Math.round(share * 100)}% of the spending without a budget`}>
      <div class="h-full rounded-full bg-ink-3/60" style:width={barWidth(share)}></div>
    </div>
  {/if}
</div>

{#if viewport.phone}
  <Sheet.Root bind:open={() => editing, (o) => { if (!o) cancel(); }}>
    <Sheet.Content onOpenAutoFocus={focusAmount} data-budget-sheet>
      <Sheet.Header class="pb-0">
        <Sheet.Title>{title}</Sheet.Title>
      </Sheet.Header>
      <div class="px-4 pb-4">{@render editor()}</div>
    </Sheet.Content>
  </Sheet.Root>
{/if}

{#snippet field()}
  {#if canRoll && c.rollover_from}<Repeat class="size-3 shrink-0 text-primary" aria-hidden="true" data-rolls-over />{/if}
  {#if canMonth && ownMonth}<CalendarDays class="size-3 shrink-0 text-primary" aria-hidden="true" data-own-month />{/if}
  <span class="min-w-0">{spentOf}</span>
{/snippet}

<!-- The editor: the amount, which months it's for and what that means, then Save and Cancel. -->
{#snippet editor()}
  <!-- novalidate: step="10" is only the arrow keys' increment; any amount (25, 123.45) is a valid budget. -->
  <form class="flex flex-col gap-3" data-budget-editor novalidate onsubmit={(e) => { e.preventDefault(); save(); }}>
    <!-- What's behind the row's one figure: spent against the budget, what's still coming, and the account it's spent on. -->
    <div class="flex flex-col gap-0.5 text-sm tabular-nums" data-budget-summary>
      <p><span class="font-semibold">{money(c.spent)}</span> {income ? "received" : "spent"}{c.budget != null ? ` of ${money(avail)}` : income ? "" : " this month"}</p>
      {#each notes as n (n)}<p class="text-xs text-muted-foreground">{n}</p>{/each}
      {#if carried > 0.005 && c.budget != null}<p class="text-xs text-muted-foreground">{fmt0(c.budget)} + {money(carried)} rolled over from earlier months</p>{/if}
      {#if account}
        <p class="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
          <BankBadge accountId={account} name={accountName ?? ""} size="size-4 rounded-md text-[9px]" />Spending goes on {accountName ?? "this account"}
        </p>
      {/if}
    </div>
    <div class="flex flex-col gap-1.5">
      <label for={`${uid}-amount`} class="text-xs text-muted-foreground">Amount</label>
      <span class="relative">
        <span aria-hidden="true" class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-base text-muted-foreground md:text-sm">$</span>
        <!-- 16px text on a phone, so the browser doesn't zoom in on it. Read-only (not disabled) while saving, so it keeps focus. -->
        <input bind:this={amountBox} id={`${uid}-amount`} type="number" min="0" step="10" value={draft} {@attach commas} readonly={saving}
          placeholder={income ? "Expected" : "No budget"} aria-describedby={`${uid}-scope-note ${uid}-outcome`}
          oninput={(e) => { draft = e.currentTarget.value; typed = true; error = ""; }}
          class="h-11 w-full rounded-lg border border-input bg-transparent pr-3 pl-6 text-base tabular-nums outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:h-9 md:text-sm dark:bg-input/30" />
      </span>
    </div>
    {#if canMonth}
      <div class="flex flex-col gap-1.5">
        <span class="text-xs text-muted-foreground" aria-hidden="true">Applies to</span>
        <Segmented label="Applies to" value={scope} class="w-full" onchange={pickScope}
          options={[{ value: "month", label: "This month only", disabled: saving }, { value: "usual", label: "Usual monthly amount", disabled: saving }]} />
      </div>
    {:else}
      <p class="text-xs text-muted-foreground">Applies to: <span class="font-medium text-foreground">usual monthly amount</span></p>
    {/if}
    <p id={`${uid}-scope-note`} class="text-xs text-muted-foreground" data-scope-note>{scopeNote}</p>
    <p id={`${uid}-outcome`} class="text-xs text-foreground empty:hidden" data-outcome>{outcome}</p>
    {#if error}<p role="alert" class="text-sm text-destructive">{error}</p>{/if}
    {#if locked}<p class="text-xs text-muted-foreground" data-locked>Saving is off until the page’s figures are up to date.</p>{/if}
    {#if canRoll}
      <button type="button" aria-pressed={!!c.rollover_from} disabled={locked} onclick={() => setRollover(!c.rollover_from)} data-rollover
        title={c.rollover_from ? `What's left each month carries into the next (since ${monthShort(c.rollover_from, true)}). Click to stop.`
          : "Carry what's left at the end of each month into the next"}
        class={cn("inline-flex min-h-11 cursor-pointer items-center gap-1.5 self-start rounded-md border px-2.5 text-sm whitespace-nowrap hover:bg-muted focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:cursor-default disabled:opacity-50 sm:min-h-8",
          c.rollover_from ? "border-primary/40 text-primary" : "border-input text-muted-foreground")}>
        <Repeat class="size-3.5" aria-hidden="true" />{c.rollover_from ? "Rolls over" : "Roll over"}
      </button>
    {/if}
    {#if canMonth && ownMonth}
      <Button variant="link" size="sm" class="h-auto min-h-11 self-start px-0 py-2 sm:min-h-0" disabled={saving || locked} onclick={resetMonth} data-month-reset
        aria-label={`Reset this month to usual: ${c.name} back to ${fmt0(usual)} in ${atName}`}>Reset this month to usual</Button>
    {/if}
    <div class="flex items-center justify-end gap-2">
      <Button variant="outline" size="sm" onclick={cancel}>Cancel</Button>
      <Button type="submit" size="sm" disabled={saving || locked || nothing}>{saving ? "Saving…" : "Save"}</Button>
    </div>
  </form>
{/snippet}
