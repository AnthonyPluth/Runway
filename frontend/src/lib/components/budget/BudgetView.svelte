<script lang="ts" module>
  import { actGet, errMsg } from "$lib/act";
  // The month you're looking at survives redraws (a sync, moving to Transactions and back), like the classic app.
  let budgetMonth: string | null = null;
  // Which categories have their subcategories showing: collapsed unless opened, remembered on this device.
  const OPEN_KEY = "runway.budget.open";
  function loadOpen(): Set<string> {
    try {
      const v = JSON.parse(localStorage.getItem(OPEN_KEY) ?? "[]") as unknown;
      return new Set(Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
    } catch { return new Set(); }   // storage unavailable or not ours: everything collapsed
  }
</script>

<script lang="ts">
  import type { Snippet } from "svelte";
  import { apiCall } from "$lib/contract";
  import { loadCategories } from "$lib/categories.svelte";
  import BudgetRow from "$lib/components/budget/BudgetRow.svelte";
  import BudgetSuggest from "$lib/components/budget/BudgetSuggest.svelte";
  import type { BudgetCategory, BudgetMonth, Family } from "$lib/components/budget/types";
  import MonthPicker from "$lib/components/MonthPicker.svelte";
  import { Button } from "$lib/components/ui/button";
  import * as Alert from "$lib/components/ui/alert";
  import * as Card from "$lib/components/ui/card";
  import { fmt0, monthLabel, monthShort, plural, thisMonth } from "$lib/format";
  import { cn } from "$lib/utils";
  import { tablet } from "$lib/rail.svelte";
  import { commas } from "$lib/commas";
  import { toast } from "svelte-sonner";

  // `month` is the month asked for; `b` is what's drawn, and its own `month` is the one on screen. They differ while
  // another month loads or after it failed: the old figures stay, labelled, and can't be edited.
  let month = $state(budgetMonth ?? thisMonth());
  let b = $state<BudgetMonth | null>(null);
  let failure = $state<{ month: string; message: string } | null>(null);
  let loading = $state(false);
  let opened = $state(loadOpen());
  function toggleOpen(name: string) {
    const next = new Set(opened);
    if (!next.delete(name)) next.add(name);
    opened = next;
    try { localStorage.setItem(OPEN_KEY, JSON.stringify([...next])); } catch { /* not remembered: it still works until the page is left */ }
  }

  // Load the month again after every change; what's on screen stays until the new numbers arrive
  // (and only the latest request draws, if you click through months quickly).
  let seq = 0;
  async function refresh() {
    const n = ++seq, asked = month;
    loading = true;   // a failure stays up (and edits stay off) until a load succeeds
    try {
      await loadCategories();
      const r = await apiCall<"GET /api/budget">(`/api/budget?month=${asked}`);
      if (n === seq) { b = r; failure = null; loading = false; budgetMonth = r.month; }
    } catch (err) { if (n === seq) { failure = { month: asked, message: errMsg(err) }; loading = false; } }
  }
  refresh();

  function pick(m: string) {
    month = m;
    // Back to the month on screen: the other month's answer is ignored and its failure dropped; only a failed reload
    // of this very month still needs one.
    if (b && m === b.month && failure?.month !== m) { seq++; failure = null; loading = false; return; }
    refresh();
  }

  const shown = $derived(b?.month ?? month);
  const elsewhere = $derived(!!b && b.month !== month);   // another month is asked for than the one drawn
  // Budget changes are off while the figures may not be the month's: another month is pending or failed, or a reload
  // of this one failed. They come back once a load succeeds or you return to the month on screen.
  const locked = $derived(!!b && (elsewhere || !!failure));

  // A subcategory's budget can raise its parent's (the parent's covers its subcategories'): the toast says so.
  async function saveBudget(category: string, amount: string) {
    const r = await actGet(() => apiCall<"POST /api/budget">("/api/budget", { method: "POST", body: { category, amount } }));
    if (!r) return;
    const raised = (r.raised ?? []).map((x) => `${x.category} raised to ${fmt0(x.amount)}`);
    toast.success(amount ? ["Budget saved", ...raised].join(" · ") : "Budget removed");
    refresh();
  }
  let newCat = $state("");
  function addBudget(e: Event & { currentTarget: HTMLInputElement }) {
    if (newCat) saveBudget(newCat, e.currentTarget.value); else toast.error("Choose a category first");
  }

  // The card or account a category's spending goes on (Settings → Categories): its own, else the nearest parent's
  // with one, else the one used most for it.
  function accountOf(c: BudgetCategory, bm: BudgetMonth): string | null {
    const chosen = (name: string) => bm.categories.find((x) => x.name === name)?.pay_with;
    return c.pay_with || c.path.slice(0, -1).reverse().map(chosen).find(Boolean) || c.usual_account || null;
  }

  // Families: a top-level category plus everything under it. A category's "spent" already includes its subcategories.
  function familiesOf(list: BudgetCategory[]): Family[] {
    const families: Family[] = [];
    for (const c of list) {
      if (!c.depth) families.push({ top: c, kids: [] });
      else families.find((f) => f.top.name === c.top)?.kids.push(c);
    }
    return families;
  }
  // The budgets that count toward a total: one only when nothing above it has one, so nested budgets aren't counted twice.
  function counting(list: BudgetCategory[]): BudgetCategory[] {
    const budgeted = new Set(list.filter((c) => c.budget != null).map((c) => c.name));
    return list.filter((c) => c.budget != null && !c.path.slice(0, -1).some((a) => budgeted.has(a)));
  }

  const view = $derived.by(() => {
    if (!b) return null;
    const families = familiesOf(b.categories);
    const counted = new Set(counting(b.categories));
    const countsToward = (c: BudgetCategory) => counted.has(c);
    const isBudgeted = (f: Family) => f.top.budget != null || f.kids.some((k) => k.budget != null);
    const inBudget = families.filter(isBudgeted);
    const notBudget = families.filter((f) => !isBudgeted(f) && f.top.spent > 0.005);
    const unusedTops = families.filter((f) => !isBudgeted(f) && !(f.top.spent > 0.005));
    // Totals without double counting: a parent's budget covers its subcategories. What's left is each budget's own
    // remainder added up: one that's over doesn't eat into what another still has (its overage is counted apart).
    // A budget that rolls over has what earlier months left on top of its own amount (`available`).
    let totBudget = 0, totCarried = 0, totSpent = 0, totLeft = 0, totOver = 0, overCount = 0;
    for (const f of inBudget) for (const c of [f.top, ...f.kids]) if (countsToward(c)) {
      const avail = c.available ?? c.budget!;
      totBudget += c.budget!; totCarried += c.carried ?? 0; totSpent += c.spent;
      totLeft += Math.max(0, avail - c.spent);
      if (c.spent - avail > 0.005) { totOver += c.spent - avail; overCount++; }
    }
    const allSpent = families.reduce((s, f) => s + Math.max(0, f.top.spent), 0);
    // Income: what's expected to come in (its budgets) against what has. It never counts toward the spending totals.
    const incomeRows = b.income_rows ?? [];
    const income = familiesOf(incomeRows).filter((f) => [f.top, ...f.kids].some((c) => c.budget != null || c.spent > 0.005));
    const incomeExpected = counting(incomeRows).reduce((s, c) => s + c.budget!, 0);
    const incomeUnbudgeted = incomeRows.filter((c) => c.budget == null);
    // The bars of rows without a budget are shares of the spending outside the budgets.
    const otherTotal = notBudget.reduce((t, f) => t + Math.max(0, f.top.spent), 0);
    // A budget with an amount of its own this month makes the total this month's, not every month's.
    const varies = [...counted].some((c) => c.month_budget != null);
    return { inBudget, notBudget, unusedTops, otherTotal, totBudget, varies, totCarried, totSpent, totLeft, totOver, overCount, otherSpent: allSpent - totSpent,
      income, incomeExpected, incomeUnbudgeted,
      // pace: the share of the month gone, counting today as half gone (at the end of today the marker would sit a
      // day ahead of the date all day long)
      pace: b.month !== thisMonth() ? (b.day >= b.days_in_month ? 1 : 0) : Math.max(0, b.day - 0.5) / b.days_in_month };
  });
</script>

{#snippet family(f: Family, budgets: boolean, bm: BudgetMonth, pace: number, income = false, total = 0)}
  {@const kids = f.kids.filter((k) => budgets || k.spent > 0.005)}
  {@const expanded = opened.has(f.top.name)}
  {@const overKids = kids.filter((k) => k.budget != null && k.spent > (k.available ?? k.budget) + 0.005).length}
  {#each [f.top, ...(kids.length && !expanded ? [] : kids)] as c (c.name)}
    <BudgetRow {c} month={bm.month} sub={c !== f.top} {budgets} {income} {pace} payAccounts={bm.pay_accounts} account={income ? null : accountOf(c, bm)}
      toggle={c === f.top && kids.length ? { expanded, over: income ? 0 : overKids, onclick: () => toggleOpen(f.top.name) } : undefined}
      share={!income && !budgets && total > 0 ? Math.max(0, c.spent) / total : undefined} {locked} onchanged={refresh} />
  {/each}
{/snippet}

<!-- A card: a semibold title and a small chip with the period on the first line, then its rows (no separators). -->
{#snippet card(title: string, period: string, body: Snippet, hint?: string)}
  <section class="mb-5 min-w-0 rounded-2xl border border-[var(--edge)] bg-card px-4 pt-4 pb-3">
    <div class="flex items-center justify-between gap-3">
      <h2 class="text-[17px] font-semibold tracking-[-0.01em]">{title}</h2>
      <span class="rounded-md border px-2 py-0.5 text-xs whitespace-nowrap text-muted-foreground tabular-nums">{period}</span>
    </div>
    {#if hint}<p class="mt-0.5 text-[13px] text-muted-foreground">{hint}</p>{/if}
    <div class="mt-2">{@render body()}</div>
  </section>
{/snippet}

<!-- On a tablet (lib/rail.svelte.ts) the month leads and the actions follow beside it when they fit, else on a row of their own (never
     squeezed or overlapping); the markup is in that order, so focus and reading order match what's drawn. Elsewhere: actions, then month. -->
{#snippet suggest()}<BudgetSuggest month={shown} {locked} onchanged={refresh} />{/snippet}
{#snippet picker()}<MonthPicker month={shown} onchange={pick} class="phone:flex-1" labelClass="phone:min-w-0 phone:flex-1" />{/snippet}
<div class="mb-6 flex flex-wrap items-center justify-end gap-4 phone:flex-nowrap phone:gap-2 rail:justify-between rail:gap-y-3">
  {#if tablet.rail}{@render picker()}{@render suggest()}{:else}{@render suggest()}{@render picker()}{/if}
</div>

{#if b && (elsewhere || failure)}
  <div class="mb-6 space-y-2">
    {#if loading}
      <div role="status" class="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-card px-4 py-3 text-sm">
        <span>{elsewhere ? "Loading" : "Refreshing"} {monthLabel(month)}…</span>
        {#if elsewhere}<Button variant="outline" size="sm" onclick={() => pick(b!.month)}>Back to {monthLabel(b.month)}</Button>{/if}
      </div>
    {:else if failure}
      <Alert.Root variant="destructive" class="flex flex-wrap items-center justify-between gap-3">
        <Alert.Description>
          <p>{failure.month === b.month ? `Couldn’t refresh ${monthLabel(b.month)}. Showing the last figures loaded.`
            : `Couldn’t load ${monthLabel(failure.month)}. Showing ${monthLabel(b.month)}.`}</p>
        </Alert.Description>
        <div class="flex gap-2">
          {#if elsewhere}<Button variant="outline" size="sm" onclick={() => pick(b!.month)}>Back to {monthLabel(b.month)}</Button>{/if}
          <Button variant="outline" size="sm" onclick={refresh}>Retry</Button>
        </div>
      </Alert.Root>
    {/if}
    {#if elsewhere}<p class="text-sm text-muted-foreground">Showing {monthLabel(b.month)}</p>{/if}
  </div>
{/if}

{#if failure && !b}
  <Card.Root>
    <Card.Content>
      <p class="text-sm">Something went wrong: {failure.message}</p>
      <Button class="mt-3" variant="outline" onclick={refresh}>Try again</Button>
    </Card.Content>
  </Card.Root>
{:else if !b || !view}
  <div class="h-40 animate-pulse motion-reduce:animate-none rounded-xl bg-muted"></div>
{:else}
  {@const v = view}
  {@const over = v.totLeft < 0.005 && v.totOver > 0.005}
  {@const period = `${monthShort(b.month)} 1–${b.day > 0 ? b.day : b.days_in_month}`}
  {@const paceWord = v.totBudget <= 0 || v.pace <= 0 || v.pace >= 1 ? "" : v.totSpent > (v.totBudget + v.totCarried) * v.pace * 1.1 ? "ahead of pace" : v.totSpent < (v.totBudget + v.totCarried) * v.pace * 0.9 ? "under pace" : "on pace"}
  <!-- The headline: what's spent in the budgeted categories, what's left of the budgets and the pace, and the rest in one line. -->
  <section class="mb-6">
    <div class="text-[15px] text-muted-foreground">Spent in budgeted categories</div>
    <div class={cn("text-[44px] leading-none font-extrabold tracking-[-0.04em] tabular-nums md:text-[56px]", over && "text-destructive")}>{fmt0(v.totSpent)}</div>
    <p class={cn("mt-2 text-[15px] tabular-nums", over ? "font-semibold text-destructive" : "text-muted-foreground")}>
      {v.totBudget <= 0 ? "Set a budget below" : [v.totLeft > 0.005 || !v.totOver ? `${fmt0(v.totLeft)} left of ${fmt0(v.totBudget)}${v.varies ? ` in ${monthShort(b.month)}` : ""}` : "",
        v.totOver > 0.005 ? `▲ ${fmt0(v.totOver)} over in ${plural(v.overCount, "budget")}` : "", paceWord].filter(Boolean).join(" · ")}
    </p>
    <p class="mt-1 text-[13px] text-muted-foreground tabular-nums">
      {[`${fmt0(v.otherSpent + b.uncategorized)} other spending${b.uncategorized > 0 ? `, incl. ${fmt0(b.uncategorized)} uncategorized` : ""}`,
        b.income || v.incomeExpected > 0.005 ? `${fmt0(b.income)} money in${v.incomeExpected > 0.005 ? ` of ${fmt0(v.incomeExpected)} expected` : ""}` : "",
        v.totCarried > 0.005 ? `${fmt0(v.totCarried)} rolled over into the budgets` : ""].filter(Boolean).join(" · ")}
    </p>
  </section>

  {#snippet incomeRows()}{#each v.income as f (f.top.name)}{@render family(f, true, b!, v.pace, true)}{/each}{/snippet}
  {#snippet budgetRows()}
    {#if v.inBudget.length}
      {#each v.inBudget as f (f.top.name)}{@render family(f, true, b!, v.pace)}{/each}
    {:else}
      <p class="py-2 text-sm text-muted-foreground">No budgets yet. Set one below.</p>
    {/if}
  {/snippet}
  {#snippet otherRows()}
    {#each v.notBudget as f (f.top.name)}{@render family(f, false, b!, v.pace, false, v.otherTotal)}{/each}
    {#if v.unusedTops.length || v.incomeUnbudgeted.length}
      <div class="flex min-h-12 items-center gap-2.5 pt-1">
        <select bind:value={newCat} disabled={locked} aria-label="Category to budget"
          class="h-11 min-w-0 cursor-pointer sm:h-9 rounded-lg border border-transparent bg-transparent text-primary py-1 pr-8 pl-2.5 text-sm outline-none hover:border-input focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 [&_option]:bg-popover">
          <option value="">Another category…</option>
          {#snippet choice(c: BudgetCategory)}
            <option value={c.name}>{c.parent ? `${c.parent} > ${c.name}` : c.name}</option>
          {/snippet}
          {#each v.unusedTops.flatMap((f) => [f.top, ...f.kids]) as c (c.name)}{@render choice(c)}{/each}
          {#if v.incomeUnbudgeted.length}
            <optgroup label="Income">{#each v.incomeUnbudgeted as c (c.name)}{@render choice(c)}{/each}</optgroup>
          {/if}
        </select>
        <span class="group/money relative ml-auto inline-flex items-center">
          <span aria-hidden="true" class="pointer-events-none absolute left-2 hidden text-sm text-muted-foreground group-focus-within/money:inline">$</span>
          <input type="number" min="0" step="10" placeholder="Budget" aria-label="Budget for the chosen category" disabled={locked} {@attach commas} onchange={addBudget}
            class="h-11 w-20 rounded-md border border-transparent bg-transparent py-1 pr-1 pl-2 sm:h-8 focus:pl-5 text-sm tabular-nums outline-none placeholder:text-primary hover:border-input focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 sm:w-24" />
        </span>
      </div>
    {/if}
  {/snippet}

  {#if v.income.length}{@render card("Income", period, incomeRows)}{/if}
  {@render card("Budgets", period, budgetRows, v.inBudget.length ? "Tap an amount to change a budget." : undefined)}
  {@render card("Not budgeted", period, otherRows, v.notBudget.length ? "Tap an amount to set a budget." : undefined)}
{/if}
