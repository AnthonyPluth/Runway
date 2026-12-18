<script lang="ts">
  import { loadAccounts, staleAccounts, type LoadedAccount } from "$lib/accounts";
  import { loadRecurring, staleRecurring } from "$lib/components/recurring/load";
  import { api } from "$lib/api";
  import { apiCall } from "$lib/contract";
  import { app, refreshState, route } from "$lib/app.svelte";
  import { catLabel, catPath, categories, loadCategories, staleCategories } from "$lib/categories.svelte";
  import AiLog from "$lib/components/transactions/AiLog.svelte";
  import AiButton from "$lib/components/AiButton.svelte";
  import AiSuggest from "$lib/components/transactions/AiSuggest.svelte";
  import ReviewGroups from "$lib/components/transactions/ReviewGroups.svelte";
  import ListTabs, { type View } from "$lib/components/transactions/ListTabs.svelte";
  import FilterChips from "$lib/components/transactions/FilterChips.svelte";
  import ReviewCard from "$lib/components/transactions/ReviewCard.svelte";
  import TxTable from "$lib/components/transactions/TxTable.svelte";
  import TxSheet from "$lib/components/transactions/TxSheet.svelte";
  import TxPanel from "$lib/components/transactions/TxPanel.svelte";
  import TxPills, { type Pill } from "$lib/components/transactions/TxPills.svelte";
  import { closeDetail, detailClosed, detailId, openDetail } from "$lib/components/transactions/detail.svelte";
  import { tablet } from "$lib/rail.svelte";
  import { tick, untrack } from "svelte";
  import Plus from "@lucide/svelte/icons/plus";
  import NotConnected from "$lib/components/NotConnected.svelte";
  import Upcoming from "$lib/components/transactions/Upcoming.svelte";
  import { comingUp } from "$lib/components/overview/comingUp";
  import { ruleOffer } from "$lib/components/transactions/remember.svelte";
  import { restoreTx, type Was } from "$lib/components/transactions/restore";
  import type { RecurringItem } from "$lib/components/recurring/types";
  import type { RuleOffer, Tx, UpcomingEvent } from "$lib/components/transactions/types";
  import { Button } from "$lib/components/ui/button";
  import * as Card from "$lib/components/ui/card";
  import { Input } from "$lib/components/ui/input";
  import { NativeSelect } from "$lib/components/ui/native-select";
  import { amountLabel, isFiltered, KINDS, rangeLabel, toQuery, txFilters, txShow, type TxFilters } from "$lib/filters.svelte";
  import { viewport } from "$lib/phone.svelte";
  import SlidersHorizontal from "@lucide/svelte/icons/sliders-horizontal";
  import { fmtSigned, plural } from "$lib/format";
  import DateRange from "$lib/components/transactions/DateRange.svelte";
  import MoreFilters from "$lib/components/transactions/MoreFilters.svelte";
  import { syncStatus } from "$lib/nav.svelte";
  import { undoable } from "$lib/undo";
  import { undoBatched } from "$lib/undoBatch";
  import { cn } from "$lib/utils";
  import { accountName, type Overview } from "$lib/types";
  import { toast } from "svelte-sonner";
  import Search from "@lucide/svelte/icons/search";
  import X from "@lucide/svelte/icons/x";
  import { act, errMsg } from "$lib/act";
  import { ReviewMode } from "$lib/components/transactions/review.svelte";
  import ReviewBar from "$lib/components/transactions/ReviewBar.svelte";
  import { TxListing } from "$lib/components/transactions/txList.svelte";

  // Transactions (#transactions) and its To review filter (#transactions/review) share one list: same filters, same columns.
  // Changing a category saves immediately; in Review the transaction then leaves the list. `sub`: a transaction whose
  // details are open (#transactions/<id>; detail.svelte.ts reads it from the address).
  let { page = "transactions", sub: _sub = "" }: { page?: string; sub?: string } = $props();
  // svelte-ignore state_referenced_locally
  const review = page === "review";
  // The Overview's "Full schedule" opens #transactions?view=scheduled: the view is read once, as the page opens, before
  // TxListing rewrites the address to just the filters (so it doesn't stay there, and choosing a tab doesn't change it).
  // "days" is the forecast length the Overview was showing, so the schedule lists what that forecast did; it's read the same way, and ignored unless it's a whole number of days.
  const openedParams = new URLSearchParams(route.query);
  const opened = openedParams.get("view");
  const openedDays = /^\d{1,4}$/.test(openedParams.get("days") ?? "") ? Number(openedParams.get("days")) : 0;
  const txs = new TxListing(review);
  const rv = new ReviewMode(txs, { accept: (t) => accept(t), save: (t, category) => save(t, category) });

  // What the page needs before the list: categories, accounts (for the filter) and recurring items (for ↻).
  // Seen before in this visit, they're there at once (without balances and due dates: lib/swr.ts) while they load again;
  // if that fails they come down with an error rather than stay as if current.
  type Setup = { accounts: LoadedAccount[]; recurring: RecurringItem[] };
  const seenCats = staleCategories(), seenAccounts = staleAccounts(), seenRecurring = staleRecurring();
  let ready = $state<Setup | null>(seenCats && seenAccounts && seenRecurring ? { accounts: seenAccounts, recurring: seenRecurring } : null);
  if (seenCats && seenAccounts && seenRecurring) categories.list = seenCats;
  let setupError = $state("");
  async function loadSetup() {
    setupError = "";
    try {
      const [, accounts, recurring] = await Promise.all([loadCategories(), loadAccounts(), loadRecurring()]);
      ready = { accounts, recurring };
    } catch (err) { ready = null; setupError = errMsg(err); }
  }
  loadSetup();
  // Upcoming (projected) items for the forecast account, and recurring charges on cards, on All only.
  // Loaded again in place after an amount is changed there; the old ones stay on screen until the new ones arrive.
  let upcoming = $state<UpcomingEvent[]>([]);
  let upcomingError = $state(false);
  // The host's day, from the same answer ("Today" is its local time, not the browser's); it's asked again at the
  // browser's midnight, so a page left open doesn't keep yesterday's.
  let hostToday = $state("");
  let rolled = $state(0);
  $effect(() => {
    if (review) return;
    void rolled;
    const now = new Date(), next = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime() - now.getTime() + 1000;
    const timer = setTimeout(() => { rolled++; loadUpcoming(); }, next);
    return () => clearTimeout(timer);
  });
  function loadUpcoming() {
    if (review) return;
    api<Overview>(`/api/overview?days=${openedDays > 0 ? openedDays : app.state?.horizon_days || 90}`).then((fc) => { upcoming = comingUp(fc, { charges: true }) as UpcomingEvent[]; upcomingError = false; hostToday = fc.today || hostToday; },
      () => { upcoming = []; upcomingError = true; });   // not the old ones: they'd look current
  }
  loadUpcoming();

  let selecting = $state(false);
  // Which of the list's views shows (All only): the posted transactions, what's scheduled (projected), or both together.
  let view = $state<View>(!review && (opened === "scheduled" || opened === "all") ? opened : "posted");
  const showPosted = $derived(review || view !== "scheduled");
  const showUpcoming = $derived(!review && view !== "posted");
  // On a phone: the filters behind one button, the review card behind a summary line. Both stay as the person left them.
  let filtersOpen = $state(false);
  let reviewOpen = $state(false);
  let barShown = $state(false);   // the sticky review bar is up (ReviewCard): leave it room at the end of the page
  // How many of the secondary filters are on (the search and the primary chips aren't counted: they stay in view).
  const filterCount = $derived((txs.f.account ? 1 : 0) + (txs.f.category ? 1 : 0) + (txs.f.from || txs.f.to ? 1 : 0) + (txs.f.kind ? 1 : 0) + (txs.f.min || txs.f.max ? 1 : 0));

  // The review card (All only): what is waiting for review, loaded on its own so the filters of the list below don't
  // narrow it. A decision takes the transaction out of it at once; an undo loads it again (reloadWas).
  let queue = $state<Tx[]>([]);
  let queueTotal = $state(0);
  // The queue is asked for again whole (loadQueue) after a change, and a batch is added to its end (moreQueue). Each
  // whole request takes a number and only the latest one's reply is applied, so a slow old answer can't bring back a
  // transaction just decided or put an old total back; a decision on the card counts as a newer request too. A batch
  // waits for a whole request in flight (its offset is from the queue as that leaves it) and is dropped if one starts
  // meanwhile; it never makes a whole one stale.
  let queueSeq = 0;
  let refresh: Promise<void> | null = null;
  let lastRefresh = 0;
  function loadQueue(): Promise<void> {
    if (review) return Promise.resolve();
    const mine = ++queueSeq;
    const run = (async () => {
      try {
        const r = await apiCall<"GET /api/transactions">(`/api/transactions?${new URLSearchParams({ review: "1", limit: "20", offset: "0" })}`);
        if (mine !== queueSeq) return;
        queue = r.items.filter((t) => t.needs_review); queueTotal = r.total;
      } catch { if (mine === queueSeq) { queue = []; queueTotal = 0; } }   // the card is an extra: without it the list and To review still work
      finally { if (lastRefresh === mine) refresh = null; }
    })();
    refresh = run; lastRefresh = mine;
    return run;
  }
  loadQueue();
  /** The next batch of the queue, added to the end: what's loaded is still the first of it (a decided one has left the
   *  server's queue too), so the next starts after them. */
  async function moreQueue() {
    if (review) return;
    while (refresh) await refresh;
    const mine = queueSeq;
    try {
      const r = await apiCall<"GET /api/transactions">(`/api/transactions?${new URLSearchParams({ review: "1", limit: "20", offset: String(queue.length) })}`);
      if (mine !== queueSeq) return;
      const have = new Set(queue.map((t) => t.id));
      queue = [...queue, ...r.items.filter((t) => t.needs_review && !have.has(t.id))]; queueTotal = r.total;
    } catch { /* the card goes on with what it has; To review has the rest */ }
  }
  // Something changed in the list (a row accepted, a bulk change, an undo): the card follows.
  const changed = () => { loadQueue(); loadUncategorized(); refreshDetail(); return txs.load(); };

  // The pills over the list (TxPills): All, To review (this page's review list, at its own address), Uncategorized (the
  // category filter's "Uncategorized") and Has receipt. One is on at a time; each keeps the search, account and dates.
  const pill = $derived<Pill>(review ? "review" : txs.f.category === "__none__" ? "uncategorized" : txs.f.receipt ? "receipt" : "all");
  // How many have no category (as All counts them, without what's marked Ignore): asked for again after a change.
  let uncategorized = $state<number | null>(null);
  let uncategorizedSeq = 0;
  async function loadUncategorized() {
    const mine = ++uncategorizedSeq;
    try {
      const r = await apiCall<"GET /api/transactions">(`/api/transactions?${new URLSearchParams({ limit: "1", offset: "0", category: "__none__", ignored: "0" })}`);
      if (mine === uncategorizedSeq) uncategorized = r.total;
    } catch { if (mine === uncategorizedSeq) uncategorized = null; }   // the pill goes on without its count
  }
  $effect(() => { void app.state?.review_count; if (app.state?.connected) untrack(loadUncategorized); });   // a category set anywhere moves both
  /** The filters that go along from one pill to the next (not Uncategorized's category, nor Has receipt). */
  const carried = (f: TxFilters): TxFilters => ({ ...f, category: f.category === "__none__" ? "" : f.category, receipt: "" });
  function pick(p: Pill) {
    if (p === pill) return;
    if (p === "review") { Object.assign(txFilters.review, carried(txs.f)); location.hash = "#transactions/review"; return; }
    const next = { category: p === "uncategorized" ? "__none__" : carried(txs.f).category, receipt: p === "receipt" ? "1" : "" };
    if (!review) { txs.setMore(next); return; }
    Object.assign(txFilters.transactions, carried(txs.f), next);
    const qs = toQuery(txFilters.transactions);
    location.hash = `#transactions${qs ? `?${qs}` : ""}`;
  }

  const shownEvents = (events: UpcomingEvent[]) => {
    const a = txs.applied, q = a.q.trim().toLowerCase();
    return events.filter((e) => (!q || e.name.toLowerCase().includes(q)) && (!a.account || e.account_id === a.account) &&
      (!a.category || (a.category === "__none__" ? !e.category : catPath(e.category).includes(a.category))) &&
      (!a.from || e.date >= a.from) && (!a.to || e.date <= a.to) && (!a.min || Math.abs(e.amount) >= Number(a.min) - 0.005) &&
      (!a.max || Math.abs(e.amount) <= Number(a.max) + 0.005) && (a.kind !== "transfer") && !a.receipt &&
      (!a.kind || (a.kind === "in" ? e.amount > 0 : e.amount < 0)));
  };

  /**
   * In Review a transaction leaves the queue as soon as you've decided (and the keyboard moves on); `send` then saves
   * it. If that fails it comes back where it was, and a toast says why. Elsewhere the row stays and updates once saved.
   * `done` gets the reply; null when it failed.
   */
  async function decide<R>(t: Tx, send: () => Promise<R>, done: (r: R) => void | Promise<void>): Promise<boolean> {
    const name = t.payee || t.description || "this transaction";
    if (!(review && txs.list)) {
      return act(async () => { await done(await send()); });
    }
    const at = txs.list.items.findIndex((x) => x.id === t.id);
    const next = at < 0 ? undefined : (txs.list.items[at + 1] ?? txs.list.items[at - 1])?.id;
    if (at >= 0) {
      txs.list.items.splice(at, 1);
      if (txs.count > 0) txs.count--;
      if (txs.list.total > 0) txs.list.total--;
      if (txs.list.items.length) rv.focusAfter(next);
    }
    try {
      await done(await send());
      if (txs.list && !txs.list.items.length) { await txs.load(); await rv.focusAfter(undefined); }
      return true;
    } catch (err) {
      if (txs.list && at >= 0 && !txs.list.items.some((x) => x.id === t.id)) {
        txs.list.items.splice(Math.min(at, txs.list.items.length), 0, t);
        txs.count++; txs.list.total++;
        if (rv.keyed) { rv.keyed = t.id; rv.focusAfter(t.id); }
      }
      toast.error(`Couldn’t save ${name}`, { description: errMsg(err) });
      return false;
    }
  }

  /** Loads again only the transactions a change touched (its reply's `was`: the order's other charges too), given the
   *  categories it was from and to (txList.reloadRows). */
  const reloadWas = (was: Was[], category?: string) => {
    loadQueue();
    return txs.reloadRows(was.map((w) => w.id),
      [category, ...was.flatMap((w) => [w.category, ...(w.splits ?? []).map((s) => s.category)])]);
  };

  /** Keep the category it has and take it out of Review (whoever set it). */
  function accept(t: Tx): Promise<boolean> {
    const category = t.category ?? "";
    return decide(t, () => api<{ was: Was[] }>(`/api/transactions/${encodeURIComponent(t.id)}/accept`, { method: "POST" }), (r) => {
      undoBatched(`Accepted ${category}`, async () => { await restoreTx(r.was); await reloadWas(r.was); }, { description: t.payee || t.description || undefined });
      refreshState();
      if (!review) { t.needs_review = 0; t.category_source = "manual"; loadQueue(); }
    });
  }

  /** The review card's Accept: the category it shows, through the existing accept (the one it has) or save (another). */
  async function decideCard(t: Tx, category: string): Promise<boolean> {
    queueSeq++;   // an answer still on its way was asked before this decision: don't let it bring the transaction back
    const ok = category !== (t.category ?? "") ? await save(t, category) : await accept(t);
    if (!ok) { loadQueue(); return false; }
    // The accept or save has already asked for the queue again (that answer is the newer one and wins, refilling it
    // too); until it lands the card moves on with the transaction taken out.
    if (queue.some((x) => x.id === t.id)) { queue = queue.filter((x) => x.id !== t.id); queueTotal = Math.max(0, queueTotal - 1); }
    txs.reloadRows([t.id]);
    return true;
  }

  // The category filter the list was loaded with, when it's a category: a split transaction's part in it is what shows.
  const only = $derived(txs.applied.category && txs.applied.category !== "__none__" ? txs.applied.category : "");

  // Saves a category picked for a transaction; false when it couldn't be saved (the picker then shows the saved one again).
  // The toast says what it was, so a wrong pick (or a slip of the keyboard) can be taken back; changes made one after
  // another share it ("3 changed · Undo"). Its main button offers to use the category for the merchant from now on.
  async function save(t: Tx, category: string): Promise<boolean> {
    if (t.match && only) return savePart(t, category);
    const prev = t.category ?? "";
    return decide(t, () => api<{ also_updated: number; offer_rule: RuleOffer | null; was: Was[] }>(
      `/api/transactions/${encodeURIComponent(t.id)}/category`, { method: "POST", body: { category } }), async (r) => {
      const offer = r.offer_rule ? ruleOffer(t.id, category, r.offer_rule, txs.load) : null;
      undoBatched(offer ? category : prev === category ? `Accepted ${category}` : `${prev || "Uncategorized"} → ${category}`,
        async () => { await restoreTx(r.was); await reloadWas(r.was, category); },
        { description: offer?.description || t.payee || t.description || undefined, also: offer?.also });
      refreshState();
      if (r.also_updated) { await txs.load(); return; }
      if (!review) {
        t.category = category; t.needs_review = 0; t.category_source = "manual";
        reloadWas(r.was, category);   // the rows as saved, the sum above the list (and a filter they may have left) follow
      }
    });
  }

  // Only the part shown changes (its order's items, when an order split it); the whole transaction takes the category
  // once every part has it. The list loads again: the part may have left the filter.
  async function savePart(t: Tx, category: string) {
    return act(async () => {
      const r = await api<{ was: Was[] }>(`/api/transactions/${encodeURIComponent(t.id)}/category`, { method: "POST", body: { category, only } });
      undoable(`${t.match!.categories.join(", ")} → ${category}`, async () => { await restoreTx(r.was); await txs.load(); },
        { description: t.payee || t.description || undefined });
      refreshState();
      await txs.load();
    });
  }

  // A transaction's details, at their own address (detail.svelte.ts): a page in the list's place on a phone, a tablet or
  // a narrow window (`pageForm`), a panel beside the list on a computer. Shown by id, so they show the list's latest copy after a reload;
  // the one they were opened with if it has left the list (as in Review), or, opened from a link, the one asked for.
  const openId = $derived(detailId());
  // The panel needs the room of a computer's window (1200 px and up): narrower, beside the list, both would be cramped.
  const narrowQuery = typeof matchMedia === "function" ? matchMedia("(max-width: 1199px)") : null;
  let narrow = $state(narrowQuery?.matches ?? false);
  $effect(() => {
    if (!narrowQuery) return;
    const follow = (e: MediaQueryListEvent) => { narrow = e.matches; };
    narrowQuery.addEventListener("change", follow);
    return () => narrowQuery.removeEventListener("change", follow);
  });
  const pageForm = $derived(viewport.phone || tablet.rail || narrow);
  let detailTx = $state<Tx | null>(null);
  let detailMissing = $state(false);
  let detailError = $state("");
  let refreshError = $state("");
  const shown = $derived(openId ? (txs.list?.items.find((x) => x.id === openId) ?? (detailTx?.id === openId ? detailTx : null)) : null);
  let panel = $state<TxPanel>();
  async function loadDetail(id: string) {
    detailMissing = false; detailError = ""; refreshError = "";
    try {
      const r = await apiCall<"GET /api/transactions">(`/api/transactions?${new URLSearchParams({ limit: "1", offset: "0", id })}`);
      if (detailId() !== id) return;
      if (r.items[0]) detailTx = r.items[0]; else detailMissing = true;
    } catch (err) { if (detailId() === id) detailError = errMsg(err); }
  }
  // Its details after a change made there (a recurring link, a split): the open transaction's own copy is read again, so a
  // transaction the list doesn't hold (a link's, older than the list's first rows) doesn't keep what it had. When that
  // read fails the panel says its copy may be out of date (`refreshError`, with a retry) and holds back the split editor.
  async function refreshDetail() {
    const id = detailId();
    if (!id) return;
    try {
      const r = await apiCall<"GET /api/transactions">(`/api/transactions?${new URLSearchParams({ limit: "1", offset: "0", id })}`);
      if (detailId() !== id) return;
      if (r.items[0]) detailTx = r.items[0]; else { detailTx = null; detailMissing = true; }
      refreshError = "";
    } catch (err) { if (detailId() === id) refreshError = errMsg(err); }
  }
  function openTx(t: Tx) { detailTx = t; detailMissing = false; detailError = ""; refreshError = ""; openDetail(t.id); }
  // Opening: the details get the keyboard (and on a phone the page starts at its top); a link to one the list doesn't
  // have loads it. Closing (the back arrow, the browser's Back, Escape, ✕): the list comes back scrolled where it was
  // (phone), and the keyboard goes back to the row.
  let wasOpen = "";
  $effect(() => {
    const id = openId;
    untrack(() => {
      const before = wasOpen;
      wasOpen = id;
      if (id && id !== before) {
        if (!(txs.list?.items.some((x) => x.id === id) || detailTx?.id === id)) loadDetail(id);
        if (!before && pageForm) window.scrollTo(0, 0);
        tick().then(() => panel?.focus());
      } else if (!id && before) {
        const y = detailClosed();
        tick().then(() => {
          if (pageForm) window.scrollTo(0, y);
          const row = [...document.querySelectorAll<HTMLElement>("[data-tx]")].find((r) => r.dataset.tx === before);
          row?.querySelector<HTMLElement>("[data-open]")?.focus({ preventScroll: pageForm });
        });
      }
    });
  });
  // A category saved from the details: as from the row, and their copy follows (it may have left Review's list).
  async function saveFromDetail(t: Tx, category: string) {
    const ok = await save(t, category);
    if (ok && detailTx?.id === t.id) detailTx = { ...detailTx, category, needs_review: 0, category_source: "manual", is_split: 0, splits: [] };
    return ok;
  }

  // A new transaction to add, in a sheet.
  let sheetOpen = $state(false);
  function openAdd() { sheetOpen = true; }

  let ai = $state<AiSuggest>();
  let aiStatus = $state<"idle" | "asking" | "asked">("idle");
  let aiLog = $state<AiLog>();
</script>

<!-- The page's title is the header's (TopBar, PhoneHeader); this heading is for screen readers, and where Review puts the
     keyboard once it's caught up. -->
<h1 bind:this={rv.heading} tabindex="-1" class="sr-only">Transactions</h1>
{#if review}
<header class={cn("mb-3 flex flex-wrap items-center justify-end gap-3", openId && pageForm && "hidden")}>
  <!-- Review's count of what's left under these filters; All's is in the line under the filters, with what they add up to. -->
  {#if txs.list && app.state?.connected && txs.count}<span class="mr-auto text-sm text-muted-foreground tabular-nums">{txs.count} to go</span>{/if}
  {#if app.state?.ai_configured}
    {#if txs.list && txs.count > 0}
      <AiButton busy={aiStatus === "asking"} busyLabel="Suggesting…" label={aiStatus === "asked" ? "Ask again" : "Suggest categories"}
        onclick={() => ai?.run()} />
    {/if}
  {:else if app.state?.connected}
    <p class="text-sm text-muted-foreground">AI suggestions: <a href="#setup/connections" class="font-medium text-primary">Settings › Connections</a></p>
  {/if}
</header>
{/if}

{#if !app.state?.connected}
  <NotConnected title={review ? "Connect a bank to review transactions" : "Connect a bank to see your transactions"} />
{:else}
{#if setupError}
  <Card.Root><Card.Content>
    <p class="text-sm">Something went wrong: {setupError}</p>
    <Button class="mt-3" variant="outline" onclick={loadSetup}>Try again</Button>
  </Card.Content></Card.Root>
{:else if !ready}
  <div class="h-40 animate-pulse motion-reduce:animate-none rounded-xl bg-muted"></div>
{:else}
  {@const accounts = ready.accounts}
  {@const recurring = ready.recurring}
  <!-- On a computer the details are a panel beside the list (which stays in view); on a phone, a tablet or a narrow window
       a page in its place. -->
  <div class={cn(openId && !pageForm && "grid grid-cols-[minmax(0,1fr)_380px] items-start gap-4")}>
  <div class={cn("min-w-0", openId && pageForm && "hidden")}>
  {#if review}
    <AiSuggest bind:this={ai} bind:status={aiStatus} onasked={(failed) => aiLog?.refresh(failed)} onchanged={txs.load} />
    {#if app.state?.ai_configured}<AiLog bind:this={aiLog} />{/if}
  {/if}

  <div class="mb-3 flex w-full items-center gap-2">
    <div class="relative min-w-0 flex-1">
      <Search class="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
      <Input type="search" placeholder="Search" aria-label="Search transactions" title="Merchant, bank’s text, category, note or amount" class="h-11 w-full rounded-full pl-10"
        value={txs.f.q} oninput={(e) => txs.search(e.currentTarget.value)} />
    </div>
    {#if viewport.phone}
      <!-- The secondary filters (account, category, dates, kind, amount) sit behind this one button; the active ones stay summarized below. -->
      <Button variant="outline" class={cn("h-11 shrink-0 rounded-full", filterCount && "border-primary bg-primary/15 text-primary")} aria-expanded={filtersOpen} aria-controls="tx-filters"
        aria-label={filterCount ? `Filters (${filterCount} on)` : "Filters"} onclick={() => (filtersOpen = !filtersOpen)}>
        <SlidersHorizontal aria-hidden="true" />Filters{#if filterCount}<span class="tabular-nums" data-filter-count>{filterCount}</span>{/if}
      </Button>
    {/if}
    {#if !review}
      <!-- Add a transaction by hand; on a computer it's the top bar's Add (TopBar). -->
      <Button variant="outline" class="size-11 shrink-0 rounded-full p-0 desktop:hidden" aria-label="Add" title="Add a transaction by hand" onclick={openAdd}><Plus aria-hidden="true" /></Button>
    {/if}
  </div>
  <TxPills current={pill} review={app.state?.review_count ?? 0} {uncategorized} onpick={pick} />
  {#if !review && !viewport.phone}
    <!-- On a phone the account is one of the secondary filters, in the panel below. -->
    <FilterChips f={txs.f} accounts={accounts.filter((a) => a.kind !== "investment")} onaccount={txs.load} />
  {/if}

  <div id="tx-filters" class={cn("mb-3 flex flex-wrap items-center gap-2", viewport.phone && !filtersOpen && !isFiltered(txs.f) && "hidden")}>
    {#if !viewport.phone || filtersOpen}
    {#if review || viewport.phone}
    <NativeSelect aria-label="Account" class="h-10 max-sm:min-w-0 max-sm:flex-[1_1_40%] sm:max-w-48" bind:value={txs.f.account} onchange={txs.load}>
      <option value="">All accounts</option>
      {#each accounts.filter((a) => a.kind !== "investment") as a (a.id)}<option value={a.id}>{accountName(a)}</option>{/each}
    </NativeSelect>
    {/if}
    <NativeSelect aria-label="Category" class="h-10 max-sm:min-w-0 max-sm:flex-[1_1_40%] sm:max-w-52" bind:value={txs.f.category} onchange={txs.load}>
      <option value="">All categories</option>
      <option value="__none__">Uncategorized</option>
      {#each categories.list as c (c.name)}<option value={c.name}>{c.icon ? `${c.icon}  ` : ""}{catLabel(c, " · ")}</option>{/each}
    </NativeSelect>
    <DateRange from={txs.f.from} to={txs.f.to} note={txs.f.scope === "budget" ? "Budget accounts" : ""} onchange={txs.setDates} />
    <MoreFilters kind={txs.f.kind} min={txs.f.min} max={txs.f.max} onchange={txs.setMore} />
    {:else}
      <!-- Closed on a phone: what is on, each with its own ✕ (the account too). -->
      {#if txs.f.account}{@render chip((() => { const a = accounts.find((x) => x.id === txs.f.account); return a ? accountName(a) : txs.f.account; })(), "Show every account", () => { txs.f.account = ""; txs.load(); })}{/if}
      {#if txs.f.category}{@render chip(txs.f.category === "__none__" ? "Uncategorized" : txs.f.category, "Show every category", () => { txs.f.category = ""; txs.load(); })}{/if}
      {#if txs.f.from || txs.f.to}{@render chip(rangeLabel(txs.f.from, txs.f.to), "Show all dates", () => txs.setDates("", ""))}{/if}
    {/if}
    {#if txs.f.kind}{@render chip(KINDS.find((k) => k.value === txs.f.kind)?.label ?? txs.f.kind, "Show every kind", () => txs.setMore({ kind: "" }))}{/if}
    {#if txs.f.min || txs.f.max}{@render chip(amountLabel(txs.f.min, txs.f.max), "Any amount", () => txs.setMore({ min: "", max: "" }))}{/if}
    {#if isFiltered(txs.f)}
      <Button variant="link" size="sm" class="h-auto px-1 py-0" onclick={txs.clearFilters}>Clear filters</Button>
    {/if}
  </div>

  {#if review}<ReviewBar {rv} />{/if}
  {#if !review && queue.length}
    <ReviewCard items={queue} total={queueTotal} rows={txs.list?.items ?? []} bind:open={reviewOpen} onbar={(v) => (barShown = v)} onsubmit={decideCard} onmore={moreQueue} />
  {/if}

  {#if !review}<ListTabs bind:view controls="tx-view" />{/if}
  <div id="tx-view" role={review ? undefined : "tabpanel"} aria-labelledby={review ? undefined : `tx-tab-${view}`}>
  {#if !review && txs.list && showPosted}
    <!-- How many, and what they add up to (as the day totals count: transfers aren't money in or out). Not up to date
         after a failed reload, so it's dimmed then. -->
    <p class={cn("mb-4 text-sm text-muted-foreground tabular-nums", (txs.refreshError || txs.stale) && "opacity-50")} data-summary>
      {plural(txs.list.total, "transaction")} · <span title={txs.applied.kind === "transfer" ? undefined : "Transfers not counted"}>{fmtSigned(txs.list.sum ?? 0)} net</span>
      {#if txs.ignoredCount !== 0 || txShow.ignored}
        · {txs.ignoredCount == null ? "Ignored" : `${txs.ignoredCount} ignored`} <button type="button" class="cursor-pointer font-medium text-primary"
          aria-expanded={txShow.ignored} aria-label={`${txShow.ignored ? "Hide" : "Show"} ignored transactions`}
          onclick={() => { txShow.ignored = !txShow.ignored; txs.load(); }}>{txShow.ignored ? "Hide" : "Show"}</button>
      {/if}
    </p>
  {/if}

  {#if showUpcoming}
    {#if upcomingError}
      <p class="mb-3 text-sm text-muted-foreground" data-testid="upcoming-failed">Couldn’t load what’s coming up.
        <Button variant="link" size="sm" class="h-auto p-0" onclick={loadUpcoming}>Retry</Button></p>
    {/if}
    <Upcoming events={shownEvents(upcoming)} oneAccount={!!txs.applied.account} expanded={view === "scheduled"} onchanged={loadUpcoming} />
    {#if view === "scheduled" && !upcomingError && !shownEvents(upcoming).length}
      <Card.Root><Card.Content class="py-6 text-center text-sm text-muted-foreground" data-testid="nothing-scheduled">
        {isFiltered(txs.f) ? "Nothing scheduled matches these filters." : "Nothing scheduled in the next few months."}
      </Card.Content></Card.Root>
    {/if}
  {/if}

  {#if txs.refreshError && txs.list}
    <div role="alert" class="mb-3 flex flex-wrap items-center gap-x-2 rounded-lg bg-warning/10 px-3 py-2 text-sm">
      <span>Couldn’t refresh</span><span class="text-muted-foreground">· {txs.refreshError}</span>
      <Button variant="link" size="sm" class="ml-auto h-auto p-0" onclick={txs.load}>Retry</Button>
    </div>
  {/if}
  <!-- A failed load of the list says so in every view: the scheduled items are filtered by what loaded last. -->
  {#if txs.listError && !txs.list}
    <Card.Root><Card.Content>
      <p class="text-sm">Something went wrong: {txs.listError}</p>
      <Button class="mt-3" variant="outline" onclick={txs.load}>Try again</Button>
    </Card.Content></Card.Root>
  {:else if !showPosted}
    <!-- Scheduled only: the projected items above are the list. -->
  {:else if !txs.list}
    <div class="h-40 animate-pulse motion-reduce:animate-none rounded-xl bg-muted" role="status" aria-busy="true"><span class="sr-only">Loading…</span></div>
  {:else if !txs.list.items.length}
    {@const sync = syncStatus(app.state).text}
    <Card.Root><Card.Content class="py-6 text-center text-sm text-muted-foreground">
      {#if txs.filtered}
        <p bind:this={rv.caughtUp} tabindex="-1" class="outline-none">No transactions match these filters.</p>
        <Button class="mt-3" variant="outline" onclick={txs.clearFilters}>Clear filters</Button>
      {:else if review}
        <p bind:this={rv.caughtUp} tabindex="-1" class="outline-none">All caught up.</p>
        <p class="mt-1"><a href="#transactions" class="font-medium text-primary">See all transactions</a> or check back after the next sync.</p>
      {:else}
        <p bind:this={rv.caughtUp} tabindex="-1" class="outline-none">No transactions yet. The first sync brings in months of history.</p>
        {#if sync}<p class="mt-1 text-xs">{sync}</p>{/if}
      {/if}
    </Card.Content></Card.Root>
  {:else}
    <!-- The remembered rows while the fresh ones load: not known to be current, so dimmed and not to be used yet. -->
    <div inert={txs.stale} aria-busy={txs.stale} class={txs.stale ? "opacity-60" : ""} data-testid="tx-rows">
    {#if review && rv.grouped}
      <ReviewGroups items={txs.list.items} onapplied={rv.groupApplied} onchanged={txs.load} />
    {:else}
      {#key txs.loads}
        <TxTable items={txs.list.items} total={txs.list.total} {review} {recurring} {only} family={txs.list.family} oneAccount={!!txs.applied.account} every={txs.everyFilter}
          bind:selecting focused={rv.keyed} onsave={save} onaccept={accept} onchanged={changed} onmore={txs.more} onopen={openTx} open={openId} today={hostToday} />
      {/key}
    {/if}
    </div>
  {/if}
  </div>

  {#if app.state?.logodev_configured}
    <p class="mt-3 text-xs text-muted-foreground"><a class="underline underline-offset-4 hover:text-foreground" href="https://logo.dev" target="_blank" rel="noopener">Logos provided by Logo.dev</a></p>
  {/if}
  </div>

  {#if openId}
    <TxPanel bind:this={panel} t={shown} missing={detailMissing} error={detailError} stale={refreshError} onrefresh={refreshDetail} side={!pageForm} phone={viewport.phone} {recurring} family={txs.list?.family}
      onsave={saveFromDetail} onchanged={changed} onclose={closeDetail} onretry={() => loadDetail(openId)}
      onpatched={(x) => { if (detailTx && x.id === detailTx.id) detailTx = { ...detailTx, ...x }; }} />
  {/if}
  </div>

  <TxSheet bind:open={sheetOpen} {accounts} account={txs.applied.account} onchanged={changed} />
{/if}
{/if}

<!-- While the review bar sticks above the tab bar (phone), room for it at the end, so the last row can scroll clear of it. -->
{#if barShown && !(openId && pageForm)}<div class="h-[var(--review-bar-h)]" data-review-bar-clearance aria-hidden="true"></div>{/if}

<!-- Review's keys are the list's: not while its details are a page in its place. -->
<svelte:window onkeydown={(e) => { if (!(openId && pageForm)) rv.onkey(e); }} />

{#snippet chip(label: string, clear: string, onclear: () => void)}
  <span class="inline-flex h-8 items-center gap-1 rounded-full bg-primary/15 pr-1 pl-3 text-sm text-primary">
    {label}
    <button type="button" class="flex size-6 cursor-pointer items-center justify-center rounded-full hover:bg-primary/20" aria-label={clear} title={clear}
      onclick={onclear}><X class="size-3.5" /></button>
  </span>
{/snippet}
