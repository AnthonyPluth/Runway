<script lang="ts">
  import { api } from "$lib/api";
  import { loadCategories } from "$lib/categories.svelte";
  import EmptyLine from "$lib/components/EmptyLine.svelte";
  import SubTabs from "$lib/components/SubTabs.svelte";
  import BankForm from "$lib/components/churning/BankForm.svelte";
  import BankList from "$lib/components/churning/BankList.svelte";
  import Benefits from "$lib/components/churning/Benefits.svelte";
  import FoldedLine from "$lib/components/churning/FoldedLine.svelte";
  import FoundCards from "$lib/components/churning/FoundCards.svelte";
  import CardForm from "$lib/components/churning/CardForm.svelte";
  import CardList from "$lib/components/churning/CardList.svelte";
  import Figures from "$lib/components/churning/Figures.svelte";
  import Panel from "$lib/components/churning/Panel.svelte";
  import Planned from "$lib/components/churning/Planned.svelte";
  import Rewards from "$lib/components/churning/Rewards.svelte";
  import Upcoming from "$lib/components/churning/Upcoming.svelte";
  import { BOTH, bankOrder, cardOrder, feesDue, five24Line, mine } from "$lib/components/churning/churning";
  import type { Churning, Found, FoundDraft, Wish } from "$lib/components/churning/types";
  import { Button } from "$lib/components/ui/button";
  import { openSheet } from "$lib/components/shell/shell.svelte";
  import { Segmented } from "$lib/components/ui/toggle-group";
  import { CARD } from "$lib/components/dashboard/cards";
  import { fmt0, isoDay } from "$lib/format";

  // Cards & rewards (the old Churning): credit cards and bank accounts opened for their sign-up bonuses, for you and your
  // partner. #cards is the Overview (Upcoming, Planned, Which card?, Rewards), #cards/cards the cards, #cards/benefits the
  // card benefits and #cards/bank the bank account bonuses; the figures above the tabs cover both cards and bank bonuses.
  // Which card? is the shell's (the header button), so the Overview only points to it. The data loads once for the page and
  // dims while it loads again; an answer that comes after a newer request is dropped. The server's day (`d.today`) decides
  // what is due, and a page left open past midnight asks again, so a fee or a credit doesn't keep yesterday's date.
  let { sub = "" }: { sub?: string } = $props();

  let d = $state.raw<Churning | null>(null);
  let failed = $state(false);   // the last load of the page's data failed (what shows, if anything, may be out of date)
  let loading = $state(false);
  let seq = 0;
  async function load() {
    const n = ++seq;
    loading = true;
    try {
      const reply = await api<Churning>("/api/churning");
      if (n !== seq) return;
      d = reply; failed = false;
    } catch {
      if (n !== seq) return;
      failed = true;
    } finally { if (n === seq) loading = false; }
  }
  // Credit card accounts that aren't churning cards yet: an extra on the page, so it never blocks it; when it can't be
  // loaded, the Cards tab says so in one line.
  let found = $state.raw<Found | null>(null);
  let foundFailed = $state(false), foundLoading = $state(false);
  let foundSeq = 0;
  async function loadFound() {
    const n = ++foundSeq;
    foundLoading = true;
    try {
      const f = await api<Found>("/api/churning/found");
      if (n !== foundSeq) return;
      found = Array.isArray(f?.drafts) ? f : null; foundFailed = false;
    } catch {
      if (n !== foundSeq) return;
      found = null; foundFailed = true;
    } finally { if (n === foundSeq) foundLoading = false; }
  }
  const refresh = () => Promise.all([load(), loadFound()]);
  load();
  loadFound();

  // At this browser's midnight everything is asked for again; the server's day can still be behind (it's the server's
  // clock), so it asks again every minute, and when the page comes back to the foreground, until the server's day catches up.
  let today = $state(isoDay());
  // Counts the midnights passed: the effect reads it, so each one schedules the next (a page open for days keeps refreshing).
  let midnights = $state(0);
  $effect(() => {
    void midnights;
    const now = new Date(), wait = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime() - now.getTime() + 1000;
    const timer = setTimeout(() => { today = isoDay(); midnights += 1; refresh(); }, wait);
    return () => clearTimeout(timer);
  });
  const behind = $derived(!!d?.today && d.today < today);
  $effect(() => {
    if (!behind) return;
    const check = () => { today = isoDay(); load(); };
    const timer = setInterval(check, 60_000);
    document.addEventListener("visibilitychange", check);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", check); };
  });
  // Categories are already loaded when Runway opens; this only refreshes them, so a failure keeps what's there (and is logged).
  loadCategories().catch((err) => console.error(err));

  // Whose cards to show: one person, or everyone (the default when there's more than one).
  let person = $state(BOTH);
  const people = $derived(d ? (person === BOTH ? d.people : [person]) : []);
  const cards = $derived(d ? [...mine(d.cards, person)].sort(cardOrder) : []);
  const bank = $derived(d ? [...mine(d.bank, person)].sort(bankOrder) : []);
  const upcoming = $derived(d ? mine(d.upcoming, person) : []);
  let showClosed = $state(false), showDoneBank = $state(false);
  const closedCards = $derived(cards.filter((c) => c.status !== "open"));
  const visibleCards = $derived(showClosed ? cards : cards.filter((c) => c.status === "open"));
  // Bonuses that are paid (or the account closed) are tucked into a collapsed group under the ones still in play.
  const openBank = $derived(bank.filter((b) => b.state !== "received" && b.state !== "closed"));
  const doneBank = $derived(bank.filter((b) => b.state === "received" || b.state === "closed"));

  // A brand-new page: no cards, bank bonuses or plans yet. There's no Overview to show: just the way to add a card.
  const noData = $derived(!!d && !d.cards.length && !d.bank.length && !d.wishlist.length && !d.tasks.length);
  // The tab is the route's first part, so a link into one card (#cards/cards/12), benefit or bank bonus opens its tab.
  const first = $derived(sub.split("/")[0]);
  const tab = $derived(first === "benefits" ? "benefits" : first === "bank" ? "bank" : first === "cards" || noData ? "cards" : "overview");
  const tabs = $derived([
    ...(noData ? [] : [{ id: "overview", href: "#cards", label: "Overview" }]),
    { id: "cards", href: "#cards/cards", label: "Cards" }, { id: "benefits", href: "#cards/benefits", label: "Benefits" },
    { id: "bank", href: "#cards/bank", label: "Bank bonuses" },
  ]);
  // Best card ranks open cards, and Rewards shows what linked cards earned or a balance you entered: with neither they'd be empty.
  const hasOpenCards = $derived(cards.some((c) => c.status === "open"));
  const hasRewards = $derived(people.some((p) => d?.rewards[p]?.currencies.some((r) => r.earned + r.bonuses > 0 || r.balance != null)));
  // With nothing to show, Rewards is one line; "Add a balance" opens the card, which is where balances are entered.
  let addingBalance = $state(false);

  // Over 5/24 is a warning; someone with no cards on file isn't.
  const over = (p: string) => !!d?.five24[p] && !d.five24[p].under;
  const fees = $derived(d ? feesDue(cards.filter((c) => c.status === "open"), d.today) : { total: 0, count: 0 });
  const activeCards = $derived(cards.filter((c) => c.bonus_state === "active"));
  const activeBank = $derived(bank.filter((b) => b.state === "active" || b.state === "met"));
  const incomeYears = $derived(d ? [...new Set(people.flatMap((p) => Object.keys(d!.bank_income[p] ?? {})))].sort().reverse() : []);

  // The open form is remembered by id, so it keeps its place when the data behind it is reloaded (a benefit was marked
  // used, a plan checked off) and shows the card's new figures.
  let formId = $state<number | "new" | null>(null);
  let draft = $state<FoundDraft | null>(null);   // a found account being added: the new-card form starts from it
  const addCard = (x: FoundDraft | null = null) => { bankFormId = null; draft = x; formId = "new"; };
  const drafts = $derived((found?.drafts ?? []).filter((x) => !person || !x.owner || x.owner === person));
  let bankFormId = $state<number | "new" | null>(null);
  const form = $derived(formId === "new" ? "new" : (d?.cards.find((c) => c.id === formId) ?? null));
  const bankForm = $derived(bankFormId === "new" ? "new" : (d?.bank.find((b) => b.id === bankFormId) ?? null));
  const closeForm = (changed: boolean) => { formId = null; draft = null; bankFormId = null; if (changed) refresh(); };
  // "I applied" on a planned item: the new card or bank bonus opens in its form, in its tab, to fill in the rest.
  async function applied(kind: Wish["kind"], id: number) {
    await load();
    showClosed = false;
    if (kind === "card") { bankFormId = null; formId = id; location.hash = "#cards/cards"; }
    else { formId = null; bankFormId = id; location.hash = "#cards/bank"; }
  }
</script>

<h1 class="sr-only">Cards & rewards</h1>
{#if d && d.people.length > 1}
  <div class="mb-3 flex justify-end">
    <Segmented label="Whose" value={person || "all"} onchange={(v) => (person = v === "all" ? BOTH : v)}
      options={[...d.people.map((p) => ({ value: p, label: p })), { value: "all", label: d.people.length > 2 ? "Everyone" : "Both" }]} />
  </div>
{/if}

{#if !d}
  {#if failed}
    <section class={CARD}>
      <p class="text-[15px] text-ink" role="alert">Couldn’t load Cards & rewards. Check your connection and try again.</p>
      <Button class="mt-3" variant="outline" onclick={refresh}>Try again</Button>
    </section>
  {:else}
    <!-- The page's shape while it loads: the figures, the tabs and a list. -->
    <div aria-busy="true" aria-label="Loading Cards & rewards">
      <div class="mb-4 h-[84px] animate-pulse motion-reduce:animate-none rounded-2xl bg-card"></div>
      <div class="mb-4 h-10 w-72 max-w-full animate-pulse motion-reduce:animate-none rounded-[10px] bg-card"></div>
      <div class="space-y-3 rounded-2xl bg-card p-4">
        {#each [0, 1, 2, 3] as i (i)}<div class="h-12 animate-pulse motion-reduce:animate-none rounded-lg bg-card-2"></div>{/each}
      </div>
    </div>
  {/if}
{:else}
  {#if failed}
    <p class="mb-4 flex flex-wrap items-center gap-x-2 rounded-xl bg-warning/10 px-3 py-2 text-[13px] text-ink" role="alert">
      Couldn’t refresh this page, so what’s shown may be out of date.
      <Button variant="link" size="sm" class="h-auto px-0" onclick={refresh}>Try again</Button>
    </p>
  {/if}

  {#if !noData}
    <Figures items={[
      ...(people.length === 1
        ? [{ label: `${people[0]}’s 5/24`, value: five24Line(d.five24[people[0]], d.today).count, sub: five24Line(d.five24[people[0]], d.today).next, amber: over(people[0]) }]
        : people.length === 0
          ? [{ label: "5/24", value: "0/24", sub: "Add cards you’ve opened in the last 24 months" }]
          : people.map((p) => ({ label: `${p}’s 5/24`, value: five24Line(d!.five24[p], d!.today).count, sub: five24Line(d!.five24[p], d!.today).next, amber: over(p) }))),
      { label: "Annual fees within 30 days", value: fmt0(fees.total), sub: fees.count ? `${fees.count} card${fees.count === 1 ? "" : "s"}` : "None due" },
      { label: "Bonuses in progress", value: String(activeCards.length + activeBank.length),
        sub: [activeCards.length ? `${activeCards.length} card${activeCards.length === 1 ? "" : "s"}, ${fmt0(activeCards.reduce((s, c) => s + Math.max(0, (c.bonus_spend ?? 0) - (c.spent ?? 0)), 0))} left to spend` : "",
          activeBank.length ? `${activeBank.length} bank, ${fmt0(activeBank.reduce((s, b) => s + b.bonus, 0))}` : ""].filter(Boolean).join(" · ") || "None right now" },
    ]} />
  {/if}

  <!-- 44 px tabs on a phone (the shared SubTabs are 40 px), so the page adds no tap target under the minimum. -->
  <SubTabs label="Cards & rewards sections" current={tab} class="mb-3 desktop:mb-4 phone:*:min-h-11" {tabs} />

  {#if tab === "overview"}
    <Upcoming items={upcoming} cards={cards.filter((c) => c.status === "open")} today={d.today} showOwner={people.length > 1} busy={loading} onchanged={load} />
    <Planned {d} {person} showOwner={people.length > 1} busy={loading} onchanged={load} onapplied={applied} />
    {#if hasOpenCards}
      <!-- Which card? is the shell's sheet (the header button, one tap from any page): the Overview opens that one view, not a second copy. -->
      <Panel title="Which card?">
        <p class="text-[13px] leading-[18px] text-ink-2">Pick a category, and an amount if you like: your open cards ranked by what they return.</p>
        <Button class="mt-3" variant="outline" onclick={(e) => openSheet("which", e.currentTarget)}>Open Which card?</Button>
      </Panel>
    {/if}
    {#if hasRewards || addingBalance}<Rewards {d} {people} busy={loading} onchanged={load} />
    {:else}<EmptyLine label="Rewards" message="no points tracked yet" action="Add a balance" onaction={() => (addingBalance = true)} />{/if}
  {:else if tab === "cards"}
    <Panel title="Cards" busy={loading}>
      {#snippet action()}<Button size="sm" onclick={() => addCard()}>Add a card</Button>{/snippet}
      <!-- Until the first card is added (dismissing found cards doesn't count), say what the page is for. -->
      {#if !d.cards.length}
        <div class="mb-3 space-y-1 text-[13px] leading-[18px] text-ink-2" data-testid="churning-intro">
          <p>Cards & rewards keeps track of the cards you open for their bonuses: annual fees and when to cancel, credits to use before they lapse, how many cards you’ve opened lately (5/24), and bank bonuses you’re working on.</p>
          <p>Add a card, or add one Runway found on your accounts below.</p>
        </div>
      {/if}
      {#if form}{#key `${formId}:${draft?.account_id ?? ""}`}<CardForm c={form === "new" ? null : form} {d} {person} {draft} onclose={closeForm} onchanged={load} />{/key}{/if}
      {#if foundFailed}
        <p class="mb-4 flex flex-wrap items-center gap-x-2 text-[13px] text-ink-2" data-testid="found-failed">
          Couldn’t check your accounts for cards to add.
          <Button variant="link" size="sm" class="h-auto px-0" onclick={loadFound}>Try again</Button>
        </p>
      {/if}
      {#if found && (drafts.length || found.dismissed.length)}<FoundCards found={{ ...found, drafts }} {d} busy={foundLoading} onadd={(x) => addCard(x)} onchanged={loadFound} />{/if}
      {#if visibleCards.length}
        <CardList cards={visibleCards} {d} showOwner={people.length > 1} onedit={(c) => { draft = null; formId = c.id; }} onchanged={load} />
      {/if}
      {#if closedCards.length}<FoldedLine class={visibleCards.length ? "mt-4" : ""} count={closedCards.length} noun="closed" bind:open={showClosed} />{/if}
    </Panel>
  {:else if tab === "benefits"}
    <Benefits {cards} showOwner={people.length > 1} busy={loading} onchanged={load} />
  {:else}
    {#if !bank.length && !bankForm}
      <EmptyLine label="Bank bonuses" message="none yet" action="Add a bank bonus" onaction={() => (bankFormId = "new")} />
    {:else}
      <Panel title="Bank bonuses" busy={loading}>
        {#snippet action()}<Button size="sm" onclick={() => (bankFormId = "new")}>Add a bank bonus</Button>{/snippet}
        {#if bankForm}{#key bankFormId}<BankForm b={bankForm === "new" ? null : bankForm} {d} {person} onclose={closeForm} />{/key}{/if}
        {#if openBank.length}
          <BankList bonuses={openBank} {d} showOwner={people.length > 1} onedit={(b) => (bankFormId = b.id)} />
        {/if}
        {#if doneBank.length}
          <div class="mt-4" data-testid="done-bank">
            <FoldedLine count={doneBank.length} noun="paid or closed" bind:open={showDoneBank} />
            {#if showDoneBank}<div class="mt-2 opacity-80"><BankList bonuses={doneBank} {d} showOwner={people.length > 1} onedit={(b) => (bankFormId = b.id)} /></div>{/if}
          </div>
        {/if}
      </Panel>
    {/if}
    {#if incomeYears.length}
      <Panel title="Bonus money by year" busy={loading}>
        <table class="w-full max-w-md text-[13px]">
          <thead><tr class="text-ink-2 [&>th]:py-1 [&>th]:font-normal"><th class="text-left">Year</th>{#each people as p (p)}<th class="text-right">{p}</th>{/each}</tr></thead>
          <tbody>
            {#each incomeYears as y (y)}
              <tr class="border-t border-border text-[15px] [&>td]:py-1.5"><td>{y}</td>{#each people as p (p)}<td class="text-right tabular-nums">{fmt0(d.bank_income[p]?.[y] ?? 0)}</td>{/each}</tr>
            {/each}
          </tbody>
        </table>
      </Panel>
    {/if}
  {/if}
{/if}
