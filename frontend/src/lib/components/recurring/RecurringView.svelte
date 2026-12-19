<script lang="ts" module>
  import { loadAccounts, staleAccounts } from "$lib/accounts";
  import { actGet, act } from "$lib/act";
  import { loadRecurring, staleRecurring } from "$lib/components/recurring/load";
  // Which items you've opened: they stay open when the page loads again (after a save, a sync), like the classic app.
  const openRecurring = new Set<string>();
</script>

<script lang="ts">
  import { api } from "$lib/api";
  import { app, overviewMemory } from "$lib/app.svelte";
  import MissedAlert from "$lib/components/MissedAlert.svelte";
  import { CARD } from "$lib/components/dashboard/cards";
  import { comingUp, lowestEvent } from "$lib/components/overview/comingUp";
  import EventsList from "$lib/components/overview/EventsList.svelte";
  import { DEFAULT_CUSHION, forecastStatus } from "$lib/components/overview/status";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import { addDays, monthEnd } from "$lib/components/recurring/calendar";
  import MissedGroup from "$lib/components/recurring/MissedGroup.svelte";
  import MonthCalendar from "$lib/components/recurring/MonthCalendar.svelte";
  import RecIcon from "$lib/components/recurring/RecIcon.svelte";
  import RecurringFields from "$lib/components/recurring/RecurringFields.svelte";
  import RecurringItem from "$lib/components/recurring/RecurringItem.svelte";
  import { byDue, monthlyTotal } from "$lib/components/recurring/schedule";
  import { FREQ, validate, type RecurringItem as Item, type RecurringValues, type DismissedSuggestion, type Suggestion } from "$lib/components/recurring/types";
  import { linkCls } from "$lib/components/settings/ui";
  import { Button } from "$lib/components/ui/button";
  import { fmt0, fmtDate, fmtSigned, isoDay, nb } from "$lib/format";
  import type { Account, Missed, Overview } from "$lib/types";
  import { undoable } from "$lib/undo";
  import { cn } from "$lib/utils";
  import { toast } from "svelte-sonner";
  import { tick } from "svelte";

  // The Recurring page. Up top what's coming: Overdue (missed payments, to link or skip), Next 30 days and this month's
  // calendar (both read-only, the Dashboard's Coming up from the same forecast: comingUp), and what Looks recurring in
  // your history. Then every item, in Money in and Money out (each soonest due first, with what they come to a month),
  // with Add and each item's sheet: the only place to reach a paused item, one due later than 30 days and every edit.
  // Without a bank, the items you add by hand still work; a line says what a bank adds. Each part loads on its own, says
  // so when it fails (with Retry), and dims while it loads again; an answer that comes after a newer request is dropped.
  // Today is read again at midnight: the lists, the calendar and how late things are move on with it.

  // #recurring?item=7 (an upcoming item's name links here): that item starts open and comes into view.
  const asked = new URLSearchParams(location.hash.split("?")[1] ?? "").get("item");
  if (asked) openRecurring.add(asked);

  const connected = $derived(!!app.state?.connected);
  let today = $state(isoDay());
  let accounts = $state<Account[]>([]);
  let items = $state<Item[]>([]);
  let suggestions = $state<Suggestion[]>([]);
  let dismissed = $state<DismissedSuggestion[]>([]);
  let loaded = $state(false);    // the first load came in
  let failed = $state(false);    // the latest load didn't: the page says so (no stale list) and offers Retry
  let loading = $state(false);
  let swapped = $state(0);       // bumped when the server's items replace the remembered ones
  let stale = $state(false);     // what's drawn is the remembered list: it isn't current until the server answers
  let itemSeq = 0;

  // Loads (or loads again) this page's data. A failure shows the error in place of the list, never the old list.
  async function load() {
    const n = ++itemSeq;
    loading = true;
    loadForecast();
    try {
      const [a, list] = await Promise.all([loadAccounts(), loadRecurring()]);
      if (n !== itemSeq) return;
      // An item reads its fields once when it's drawn, so the fresh ones replace the remembered ones by drawing them afresh.
      if (stale) swapped++;
      accounts = a; items = list; failed = false; stale = false;
      if (!loaded) start(list, a);
    } catch {
      if (n !== itemSeq) return;
      failed = true; stale = false;   // the remembered list too: it comes down, as the page says it couldn't load
    } finally { if (n === itemSeq) loading = false; }
    if (!failed) await loadSuggestions();
  }
  function start(list: Item[], a: Account[]) {
    // The Add form starts open when there's nothing yet, with your primary account chosen.
    adding = !list.length;
    primary = app.state?.primary_account || a.find((x) => !x.hidden)?.id || "";
    blank.account_id = primary;
    loaded = true;
  }

  // What looks recurring in your history is extra: if it can't be looked up, the rest of the page goes on, and its card
  // says so with Retry.
  let sugLoaded = $state(false), sugLoading = $state(false), sugFailed = $state(false);
  let sugSeq = 0;
  async function loadSuggestions() {
    const n = ++sugSeq;
    if (!connected) { suggestions = []; dismissed = []; return; }
    sugLoading = true;
    try {
      const [s, d] = await Promise.all([api<Suggestion[]>("/api/recurring/suggestions"), api<DismissedSuggestion[]>("/api/recurring/suggestions/dismissed")]);
      if (n !== sugSeq) return;
      suggestions = s; dismissed = d; sugFailed = false;
    } catch {
      if (n !== sugSeq) return;
      suggestions = []; dismissed = []; sugFailed = true;
    } finally { if (n === sugSeq) { sugLoading = false; sugLoaded = true; } }
    if (!dismissed.length) showDismissed = false;
  }

  // What's coming, from the forecast the Dashboard draws (GET /api/overview at its length, a month at least, so the
  // calendar reaches the month's end): Next 30 days and the calendar are comingUp cut at a day. A failure takes the old
  // lists down rather than leaving them looking current.
  let fc = $state.raw<Overview | null>(null);
  let fcFailed = $state(false), fcLoading = $state(false);
  let fcSeq = 0;
  async function loadForecast() {
    const n = ++fcSeq;
    fcLoading = true;
    const days = Math.max(overviewMemory.horizon ?? app.state?.horizon_days ?? 90, 31);
    try {
      const reply = await api<Overview>(`/api/overview?days=${days}`);
      if (n !== fcSeq) return;
      if (!Array.isArray(reply?.events)) throw new Error("No forecast");
      fc = reply; fcFailed = false;
    } catch {
      if (n !== fcSeq) return;
      fc = null; fcFailed = true;
    } finally { if (n === fcSeq) fcLoading = false; }
  }
  // The forecast's day (the server's: "today" is its local time), else this browser's.
  const fcToday = $derived(fc?.today || today);
  const month = $derived(fcToday.slice(0, 7));
  const next30 = $derived(fc ? comingUp(fc, { until: addDays(fcToday, 30) }) : []);
  const thisMonthEvents = $derived(fc ? comingUp(fc, { until: monthEnd(month) }) : []);
  const lowEvent = $derived(fc ? lowestEvent(fc) : null);
  const lowTone = $derived(fc ? forecastStatus(fc.low, app.state?.forecast_cushion ?? DEFAULT_CUSHION) : null);
  const several = $derived((fc?.accounts.length ?? 0) > 1);

  // At the browser's midnight the day moves on: everything is asked for again, so a page left open overnight (or over the
  // 1st) doesn't keep yesterday's lists or last month's calendar.
  let rolled = $state(0);
  $effect(() => {
    void rolled;
    const now = new Date(), wait = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime() - now.getTime() + 1000;
    const timer = setTimeout(() => { today = isoDay(); rolled++; load(); }, wait);
    return () => clearTimeout(timer);
  });
  // The forecast's day is the server's, so when this browser's midnight comes first the reload above still answers with
  // yesterday. Then it asks again every minute (as the Cash Flow tab checks its month), and when the page comes back to
  // the foreground, until the server's day catches up; after that nothing is scheduled.
  const behind = $derived(!!fc?.today && fc.today < today);
  $effect(() => {
    if (!behind) return;
    const check = () => { today = isoDay(); load(); };
    const timer = setInterval(check, 60_000);
    document.addEventListener("visibilitychange", check);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", check); };
  });

  // A new item starts today, monthly, for the primary account.
  const fresh = (): RecurringValues => ({ name: "", account_id: primary, amount: null, amount_mode: "fixed", frequency: "monthly", dates: "", anchor_date: isoDay(), match: "", amount_min: "", amount_max: "", end_date: "", category: "" });
  let primary = "";
  let adding = $state(false);
  let blank: RecurringValues = $state(fresh());
  let showDismissed = $state(false);
  let busy = $state(false);
  let submitted = $state(false);   // after the first Add, the fields that need fixing say so
  let formKey = $state(0);         // a new key starts the fields over (they read the amount once)
  const errors = $derived(submitted ? validate(blank) : {});
  let form = $state<HTMLElement | null>(null);
  // Seen before in this visit: the items are there at once, without their due dates and what's missed (lib/swr.ts), held
  // still and dimmed until the server's answer replaces them.
  const seenAccounts = staleAccounts(), seenItems = staleRecurring();
  if (seenAccounts && seenItems) { accounts = seenAccounts; items = seenItems; stale = true; start(seenItems, seenAccounts); }
  load();

  // Each item's row, to open its sheet from Next 30 days and the calendar.
  const sheets: Record<number, { show: () => void } | undefined> = {};
  const openItem = (id: number) => sheets[id]?.show();

  // Money in and money out, by what the forecast expects (the usual amount, or the fixed one); soonest due first.
  const moneyIn = $derived(items.filter((r) => (r.expected_amount ?? r.amount) > 0).sort(byDue));
  const moneyOut = $derived(items.filter((r) => !((r.expected_amount ?? r.amount) > 0)).sort(byDue));

  // Missed payments until you link or skip them (Undo puts them back), one row per item, each item's newest first: the
  // items that missed the most first, then the one missed longest ago.
  let cleared = $state<string[]>([]);
  const attention = $derived(items.map((r) => ({ r, list: (r.missed ?? []).filter((m) => !cleared.includes(m.key))
    .map((m): Missed => ({ ...m, recurring_id: r.id, account_id: r.account_id, account_name: r.account_name ?? undefined }))
    .sort((a, b) => b.date.localeCompare(a.date)) }))
    .filter((g) => g.list.length)
    .sort((a, b) => b.list.length - a.list.length || a.list.at(-1)!.date.localeCompare(b.list.at(-1)!.date)));
  const missedFor = (r: Item) => (r.missed ?? []).filter((m) => !cleared.includes(m.key)).length;
  // A missed payment linked or skipped changes what the forecast expects.
  const clear = (keys: string[]) => { cleared = [...cleared, ...keys]; loadForecast(); };
  const unclear = (keys: string[]) => { cleared = cleared.filter((x) => !keys.includes(x)); loadForecast(); };

  async function focusForm() { await tick(); form?.querySelector<HTMLInputElement>("input[name=name]")?.focus(); }
  async function openForm() { if (!adding) startOver(); adding = true; await focusForm(); }
  function startOver() { Object.assign(blank, fresh()); submitted = false; formKey++; }
  function cancel() { adding = false; startOver(); }
  async function add() {
    if (busy) return;
    submitted = true;
    if (Object.keys(validate(blank)).length) { await tick(); form?.querySelector<HTMLElement>("[aria-invalid=true]")?.focus(); return; }
    await act(async () => {
      const r = await api<{ linked: number }>("/api/recurring", { method: "POST", body: { ...blank, active: 1 } });
      toast.success(r.linked ? `Added · matched ${r.linked} past transactions` : "Added");
      adding = false; startOver();
      await load();
    }, { busy: (on) => (busy = on) });
  }
  // "Add" on a suggestion adds it as it is (Undo removes it); "Edit first" fills the form with it to adjust.
  const values = (s: Suggestion): RecurringValues => ({ name: s.name, account_id: s.account_id, amount: s.amount, amount_mode: "fixed", frequency: s.frequency, dates: "", anchor_date: s.anchor_date, match: s.match, amount_min: "", amount_max: "", end_date: "", category: "" });
  async function addSuggestion(s: Suggestion) {
    const r = await actGet(() => api<{ id: number; linked: number }>("/api/recurring", { method: "POST", body: { ...values(s), active: 1 } }));
    if (!r) return;
    await load();
    undoable(r.linked ? `Added ${s.name} · matched ${r.linked}` : `Added ${s.name}`, async () => {
      await api(`/api/recurring/${r.id}`, { method: "DELETE" });
      await load();
    });
  }
  async function editSuggestion(s: Suggestion) {
    Object.assign(blank, values(s));
    submitted = false; formKey++; adding = true;
    await focusForm();
  }
  async function dismissSuggestion(s: Suggestion) {
    await act(async () => {
      await api("/api/recurring/suggestions/dismiss", { method: "POST", body: { key: s.key } });
      suggestions = suggestions.filter((x) => x.key !== s.key);
      dismissed = [...dismissed, { key: s.key, account_id: s.account_id, match: s.match, name: s.name, frequency: s.frequency }];
      toast(`Okay, ${s.name} won’t be suggested again`);
    });
  }
  // Putting one back makes it a suggestion again (if it still looks recurring), so look the lists up again.
  async function restoreSuggestion(d: DismissedSuggestion) {
    await act(async () => {
      await api("/api/recurring/suggestions/restore", { method: "POST", body: { key: d.key } });
      await loadSuggestions();
      toast.success(`${d.name ?? d.match} can be suggested again`);
    });
  }
  function toggle(id: number, open: boolean) { if (open) openRecurring.add(String(id)); else openRecurring.delete(String(id)); }

  // "−$12–$15" when the last few came to different amounts, else the usual one.
  function suggestionAmount(s: Suggestion): string {
    const [lo, hi] = [s.amount_low, s.amount_high];
    return lo != null && hi != null && fmt0(lo) !== fmt0(hi) ? `${s.amount > 0 ? "+" : "−"}${fmt0(lo)}–${fmt0(hi)}` : fmtSigned(s.amount);
  }
  const perMonth = (list: Item[], way: string) => { const n = monthlyTotal(list); return n >= 0.5 ? `≈ ${fmt0(n)} a month ${way}` : undefined; };
  // A card's rows run to its edges (the hairlines between them too), like the Dashboard's lists.
  const ROWS = "-mx-3 divide-y divide-border desktop:-mx-[18px] [&_.cell]:px-3 desktop:[&_.cell]:px-[18px]";
</script>

{#snippet group(title: string, list: Item[], way: string)}
  {#if list.length}
    {@const footer = perMonth(list, way)}
    <section class={CARD} aria-label={title}>
      <CardHeader {title} />
      <div class={ROWS}>
        {#each list as r (r.id)}
          <RecurringItem bind:this={sheets[r.id]} {r} {accounts} {today} missed={missedFor(r)} open={openRecurring.has(String(r.id))} focus={asked === String(r.id)}
            ontoggle={(o) => toggle(r.id, o)} onsaved={(list) => { items = list; loadForecast(); }} />
        {/each}
      </div>
      {#if footer}<p class="mt-1 text-[13px] text-ink-2 tabular-nums">{footer}</p>{/if}
    </section>
  {/if}
{/snippet}

{#snippet dismissedList()}
  {#if dismissed.length}
    <div class="mt-2 text-[13px] text-ink-2" role="region" aria-label="Dismissed suggestions">
      <p>{dismissed.length} dismissed ·
        <button type="button" class={linkCls} aria-expanded={showDismissed} onclick={() => (showDismissed = !showDismissed)}>{showDismissed ? "Hide" : "Show"}</button></p>
      {#if showDismissed}
        <ul class="mt-2 flex flex-col gap-1.5">
          {#each dismissed as d (d.key)}
            <li class="flex items-center gap-3">
              <span class="flex min-w-0 flex-1 flex-col">
                <span class="truncate text-ink">{d.name ?? d.match}</span>
                <span class="text-xs">{nb(FREQ[d.frequency] ?? d.frequency)}{d.account_name ? ` · ${d.account_name}` : ""}</span>
              </span>
              <Button variant="outline" size="sm" aria-label={`Restore ${d.name ?? d.match}`} onclick={() => restoreSuggestion(d)}>Restore</Button>
            </li>
          {/each}
        </ul>
      {/if}
    </div>
  {/if}
{/snippet}

<!-- What looks recurring in your history: a quieter card (suggestions, not your items), each with Add, Edit first and
     Not recurring, then what you've dismissed, to restore. -->
{#snippet looksRecurring()}
  <section class={cn(CARD, "opacity-80 transition-opacity", sugLoading && sugLoaded && "opacity-50")} aria-labelledby="looks-recurring" aria-busy={sugLoading}>
    <div class="mb-1.5 flex min-h-8 items-center"><h2 id="looks-recurring" class="text-[15px] font-semibold text-ink">Looks recurring</h2></div>
    {#if sugFailed}
      <p class="flex flex-wrap items-center gap-x-2 py-2 text-[13px] text-ink-2">Couldn’t look through your history.
        <Button variant="outline" size="sm" disabled={sugLoading} onclick={loadSuggestions}>{sugLoading ? "Retrying…" : "Retry"}</Button></p>
    {:else if suggestions.length}
      <div class={ROWS}>
        {#each suggestions as s (s.key)}
          <div class="cell flex-wrap" data-suggestion={s.key}>
            <RecIcon id={s.account_id} />
            <span class="flex min-w-0 flex-1 flex-col gap-0.5">
              <span class="truncate text-[15px] text-ink">{s.name}</span>
              <span class="text-[13px] text-ink-2">{nb(FREQ[s.frequency] ?? s.frequency)} · {nb(`${s.count}×`)} · {nb(`last ${fmtDate(s.anchor_date)}`)}</span>
            </span>
            <span class={cn("shrink-0 text-[15px] font-medium tabular-nums", s.amount > 0 && "text-good")}>{suggestionAmount(s)}</span>
            <span class="flex shrink-0 gap-1 basis-full pl-10">
              <Button variant="outline" size="sm" aria-label={`Add ${s.name}`} onclick={() => addSuggestion(s)}>Add</Button>
              <Button variant="ghost" size="sm" aria-label={`Edit ${s.name} first`} onclick={() => editSuggestion(s)}>Edit first</Button>
              <Button variant="ghost" size="sm" class="text-ink-2" aria-label={`${s.name} is not recurring`} onclick={() => dismissSuggestion(s)}>Not recurring</Button>
            </span>
          </div>
        {/each}
      </div>
    {:else}
      <p class="py-2 text-[13px] text-ink-2">Nothing new looks recurring in your history.</p>
    {/if}
    {@render dismissedList()}
  </section>
{/snippet}

{#snippet forecastPlaceholder(label: string)}
  <div class="animate-pulse motion-reduce:animate-none" role="status" aria-label={label}>
    {#each [0, 1, 2] as i (i)}<div class="my-3 h-4 rounded bg-card-2"></div>{/each}
  </div>
{/snippet}

<h1 class="sr-only">Recurring</h1>
{#if !connected}
  <p class="mb-3 text-sm text-ink-2">No bank connected, so payments aren’t matched or spotted. <a class="font-medium text-link" href="#accounts/connections">Connect a bank</a></p>
{/if}

{#if failed}
  <div class={cn(CARD, "mb-3 flex flex-wrap items-center gap-3 desktop:mb-4")} role="alert">
    <p class="min-w-0 flex-1 text-sm">Couldn’t load your recurring items.</p>
    <Button variant="outline" size="sm" disabled={loading} onclick={load}>{loading ? "Retrying…" : "Retry"}</Button>
  </div>
{/if}

<!-- Phone: Overdue, Next 30 days, the calendar, Looks recurring. Wide screens: the first two on the left, the others on the
     right. The markup keeps the phone's order, so focus follows it. -->
<div class="grid min-w-0 gap-3 wide:grid-cols-2 wide:items-start wide:gap-4">
  <div class="flex min-w-0 flex-col gap-3 wide:gap-4">
    {#if loaded && !failed && attention.length}
      <section class={cn(CARD, "transition-opacity", loading && !stale && "opacity-60")} aria-labelledby="recurring-overdue" aria-busy={loading}>
        <div class="mb-1.5 flex min-h-8 items-center"><h2 id="recurring-overdue" class="text-[15px] font-semibold text-ink">Overdue</h2></div>
        <div class={ROWS} inert={stale}>
          {#each attention as { r, list } (r.id)}
            {#if list.length === 1}
              <MissedAlert m={list[0]} {today} ondone={(k) => clear([k])} onundone={(k) => unclear([k])} />
            {:else}
              <MissedGroup {r} {list} {today} ondone={clear} onundone={unclear} onchanged={load} />
            {/if}
          {/each}
        </div>
      </section>
    {/if}

    <section class={cn(CARD, "transition-opacity", fcLoading && fc && "opacity-60")} aria-labelledby="recurring-next" aria-busy={fcLoading} data-testid="recurring-next">
      <div class="mb-1.5 flex min-h-8 items-center"><h2 id="recurring-next" class="text-[15px] font-semibold text-ink">Next 30 days</h2></div>
      {#if fcFailed}
        <div class="flex flex-wrap items-center gap-3 py-2" role="alert">
          <p class="min-w-0 flex-1 text-sm">Couldn’t load what’s coming up.</p>
          <Button variant="outline" size="sm" disabled={fcLoading} onclick={loadForecast}>{fcLoading ? "Retrying…" : "Retry"}</Button>
        </div>
      {:else if !fc}
        {@render forecastPlaceholder("Loading what’s coming up")}
      {:else if next30.length}
        <div class="-mx-3"><EventsList events={next30} limit={next30.length} variant="phone" readonly accounts={several} {lowEvent} {lowTone} onopen={openItem} onchanged={() => {}} /></div>
      {:else}
        <p class="py-2 text-[13px] text-ink-2">Nothing in the forecast for the next 30 days.</p>
      {/if}
    </section>
  </div>

  <div class="flex min-w-0 flex-col gap-3 wide:gap-4">
    {#if fc}
      <div class={cn("transition-opacity", fcLoading && "opacity-60")} aria-busy={fcLoading}>
        {#key month}<MonthCalendar {month} today={fcToday} events={thisMonthEvents} accounts={several} onopen={openItem} />{/key}
      </div>
    {:else if !fcFailed}
      <section class={CARD} aria-label="Calendar">{@render forecastPlaceholder("Loading the calendar")}</section>
    {/if}
    {#if connected && (sugLoaded || sugFailed)}{@render looksRecurring()}{/if}
  </div>
</div>

<!-- Every item: Add, the add form, then Money in and Money out. -->
<section class="mt-6" aria-labelledby="recurring-all">
  <div class="mb-2 flex min-h-11 items-center justify-between gap-3 px-1">
    <h2 id="recurring-all" class="text-[15px] font-semibold text-ink">All recurring</h2>
    {#if loaded && !failed}
      <Button variant="outline" size="sm" title="You can also start one from any transaction, with its repeat button" disabled={stale} onclick={openForm}>Add</Button>
    {/if}
  </div>
  {#if !loaded && !failed}
    <!-- Shaped like the list it stands in for: rows of a logo, two lines and an amount. -->
    <div class={cn(CARD, "animate-pulse motion-reduce:animate-none")} role="status" aria-label="Loading recurring items">
      {#each [0, 1, 2, 3] as i (i)}
        <div class="flex items-center gap-3 py-2.5">
          <div class="size-7 shrink-0 rounded-md bg-card-2"></div>
          <div class="flex flex-1 flex-col gap-1.5"><div class="h-3.5 w-36 max-w-full rounded bg-card-2"></div><div class="h-3 w-52 max-w-full rounded bg-card-2/60"></div></div>
          <div class="h-3.5 w-16 shrink-0 rounded bg-card-2"></div>
        </div>
      {/each}
    </div>
  {:else if loaded && !failed}
    {#if stale}<p class="mb-3 px-1 text-xs text-ink-2" role="status">Refreshing…</p>{/if}
    <!-- While the remembered list shows, nothing on it can be used: it has no due dates yet. -->
    <div inert={stale} aria-busy={stale || loading} class={cn("transition-opacity", (stale || loading) && "opacity-60")}>
    {#key swapped}
    {#if adding}
      <section class={cn(CARD, "mb-3 desktop:mb-4")} bind:this={form} aria-labelledby="add-recurring">
        <h3 id="add-recurring" class="mb-3 text-[15px] font-semibold text-ink">Add a recurring item</h3>
        <form novalidate onsubmit={(e) => { e.preventDefault(); add(); }}>
          {#key formKey}<RecurringFields bind:v={blank} {accounts} {errors} />{/key}
          <div class="mt-4 flex items-center gap-2">
            <Button type="submit" disabled={busy}>{busy ? "Adding…" : "Add"}</Button>
            {#if items.length}<Button type="button" variant="link" onclick={cancel}>Cancel</Button>{/if}
          </div>
        </form>
      </section>
    {/if}
    <div class="grid min-w-0 gap-3 wide:grid-cols-2 wide:items-start wide:gap-4">
      {@render group("Money in", moneyIn, "in")}
      {@render group("Money out", moneyOut, "out")}
    </div>
    {/key}
    </div>
  {/if}
</section>
