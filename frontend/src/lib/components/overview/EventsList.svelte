<script lang="ts">
  import { api } from "$lib/api";
  import { app } from "$lib/app.svelte";
  import AmountEdit from "$lib/components/AmountEdit.svelte";
  import BankBadge from "$lib/components/BankBadge.svelte";
  import CatIcon from "$lib/components/CatIcon.svelte";
  import Logo from "$lib/components/Logo.svelte";
  import { Badge } from "$lib/components/ui/badge";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmtDate, fmtDow, fmtSigned, isoDay } from "$lib/format";
  import ChevronRight from "@lucide/svelte/icons/chevron-right";
  import ChevronUp from "@lucide/svelte/icons/chevron-up";
  import type { ForecastEvent } from "$lib/types";
  import { undoable } from "$lib/undo";
  import { toast } from "svelte-sonner";
  import EstimateBreakdown from "./EstimateBreakdown.svelte";
  import { estimateTitle } from "./estimate";
  import type { ForecastStatus } from "./status";
  import { act, actGet } from "$lib/act";

  // What's coming up. Click an amount to change just that one occurrence; a recurring item's name opens it in Recurring, to
  // change every one. A churning card's annual fee (kind "fee") says which card payment it's in, instead of a balance.
  // `limit` is how many show before
  // "Show all"; `accounts` adds each one's account (Transactions shows several accounts' items together). After an amount
  // changes, `onchanged` loads the page's forecast again (in place: the page isn't drawn afresh).
  // `quiet`: no category emoji or bank badge on the logo (Transactions's quieter rows): the item's first letter in a tile instead.
  // `marked`: set each row apart from a posted transaction (Transactions lists them above real ones, under
  // a heading that already says they're projected): an italic name. Amounts are untouched.
  // `compact` (Overview): a row an item, each with its date on a tile where the logo would be and its category and account
  // on a line under the name; no day headings, and the balance after an item is its amount's tooltip. "Show all" is the
  // caller's to offer (Overview's "Full schedule").
  // `variant="phone"` (the phone Overview) is a list of one-line rows on a surface the caller draws: the date, the name, then
  // "late", "rest", "edited" and "skipped" as words, the amount with its cents muted. A second line says "Lowest point"
  // (`lowEvent` is the outflow on the lowest day, `lowTone` the colour of the chart's marker), an annual fee, or the
  // account (with `accounts`). It lists the first `limit` and never expands: the caller links to the full schedule.
  // `readonly` (phone rows only; Recurring's Next 30 days and its calendar): the amounts can't be changed there, so no
  // amount editor and no reset; the words (edited, skipped, late, rest) stay. `onopen` (phone rows only): a recurring
  // item's name is a button that opens it on the page you're on, instead of a link to Recurring.
  let { events, limit = 8, accounts = false, marked = false, quiet = false, compact = false, variant = "", lowEvent = null, lowTone = null, all = $bindable(false), readonly = false, onopen, onchanged }: {
    events: (ForecastEvent & { late_from?: string | null })[];
    limit?: number; accounts?: boolean; marked?: boolean; quiet?: boolean; compact?: boolean; variant?: "" | "phone";
    lowEvent?: ForecastEvent | null; lowTone?: ForecastStatus | null; all?: boolean; readonly?: boolean; onopen?: (id: number) => void; onchanged: () => void;
  } = $props();
  const phone = $derived(variant === "phone");
  const todayIso = isoDay();
  const shown = $derived(all && !phone ? events : events.slice(0, limit));
  // Estimated statements whose breakdown is open under the row (by the row's id): its asterisk toggles it.
  let explained = $state<Record<string, boolean>>({});
  const uid = $props.id();
  const toggle = (rid: string) => (explained[rid] = !explained[rid]);
  // The row's text is a second way to open the breakdown (keyboard: Enter or Space, when the text itself has the focus).
  function onKey(ev: KeyboardEvent, rid: string) {
    if (ev.target !== ev.currentTarget || (ev.key !== "Enter" && ev.key !== " ")) return;
    ev.preventDefault();
    toggle(rid);
  }
  // A day at a time, under its date, with no dividers inside a day. A bank settles a day's payments together, so the
  // projected balance shows once a day for each account, under the day's items: the balance after its last item that day
  // (an annual fee or a recurring charge on a card is a card charge: it never moves one).
  const days = $derived.by(() => {
    type Ev = (typeof events)[number];
    const out: { date: string; rows: { e: Ev; i: number }[]; balances: { account?: string | null; amount: number; after: Ev }[] }[] = [];
    shown.forEach((e, i) => {
      if (out.at(-1)?.date !== e.date) out.push({ date: e.date, rows: [], balances: [] });
      out.at(-1)!.rows.push({ e, i });
    });
    for (const d of out) {
      const last = new Map<string, Ev>();
      for (const { e } of d.rows) if (e.kind !== "fee" && e.balance_after != null) last.set(e.account_id ?? "", e);
      d.balances = [...last.values()].map((e) => ({ account: e.account, amount: e.balance_after ?? 0, after: e }));
    }
    return out;
  });

  // What a recurring item had before its own amount changed (POST /api/overrides, /api/recurring/{id}/amount), for Undo.
  type Previous = { amount: number; amount_mode: string | null; amount_since: string | null; amount_min: number | null; amount_max: number | null };
  const restoreItem = (id: number, previous: Previous) => api(`/api/recurring/${id}/amount`, { method: "POST", body: { restore: previous } });

  // A changed amount is for that date only, with Undo; for a repeating item, "From now on" makes it the item's amount
  // instead. A one-time item has only the one date, so the server changes the item itself (Recurring shows it).
  async function change(e: ForecastEvent, value: number) {
    // An edit is what the occurrence comes to in all: on "the rest" of one paid in parts, what's paid so far is added.
    const sign = e.amount < 0 ? -1 : 1;
    const total = Math.round(sign * (value + Math.abs(e.paid_so_far ?? 0)) * 100) / 100;
    const key = e.key!;
    // This date's own edit as it was (a total, like this one), to put back on Undo; none if it had none.
    const before = e.overridden ? Math.round((e.amount + (e.paid_so_far ?? 0)) * 100) / 100 : null;
    const r = await actGet(() => api<{ item?: { id: number; name: string }; previous?: Previous }>("/api/overrides", { method: "POST", body: { key, amount: total } }));
    if (!r) return;
    onchanged();
    if (r.item && r.previous) {
      const { item, previous } = r;
      undoable(`${item.name} is ${fmt(Math.abs(total))} now`, async () => { await restoreItem(item.id, previous); onchanged(); });
      return;
    }
    const day = key.startsWith("rec:") ? key.split(":")[2] : e.date;
    const putBack = () => api("/api/overrides", before === null ? { method: "DELETE", body: { key } } : { method: "POST", body: { key, amount: before } });
    const rid = e.recurring_id;
    undoable(`Changed for ${fmtDate(day)} only`, async () => { await putBack(); onchanged(); },
      rid ? { also: { label: "From now on", run: () => fromNowOn(rid, e.name, key, total) } } : {});
  }
  // "From now on": the new amount becomes the item's (a fixed amount, if it was learned from the payments), and this
  // date's edit goes. Undo puts the item back as it was, and the date's edit with it.
  async function fromNowOn(id: number, name: string, key: string, total: number) {
    const { previous } = await api<{ previous: Previous }>(`/api/recurring/${id}/amount`, { method: "POST", body: { amount: total, key } });
    onchanged();
    undoable(`${name} is ${fmt(Math.abs(total))} from now on`, async () => {
      await restoreItem(id, previous);
      await api("/api/overrides", { method: "POST", body: { key, amount: total } });
      onchanged();
    }, { description: previous.amount_mode && previous.amount_mode !== "fixed" ? "A fixed amount now, not one from recent payments" : undefined });
  }
  async function reset(e: ForecastEvent) {
    await act(async () => { await api("/api/overrides", { method: "DELETE", body: { key: e.key } }); toast.success("Back to the usual amount"); onchanged(); });
  }
</script>

{#snippet phoneRow(e: ForecastEvent & { late_from?: string | null }, first: boolean, rid: string, open: boolean, clickable: boolean, after: { amount: number } | undefined)}
  {@const fee = e.kind === "fee"}
  {@const isLow = !!lowEvent && e === lowEvent}
  {@const account = accounts && !!e.account && !fee}
  {@const second = fee || isLow || account}
  <div class={["relative flex flex-wrap items-center gap-x-3 px-3", second ? "min-h-[58px]" : "min-h-[46px]", !first && "border-t border-border"]} data-projected={marked || undefined}>
    <time class="w-12 shrink-0 text-[13px] text-muted-foreground" datetime={e.date} title={fmtDow(e.date)}>
      <span class="sr-only">{e.date === todayIso ? "Today" : fmtDow(e.date)}</span><span aria-hidden="true">{fmtDate(e.date)}</span>
    </time>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (a button only when `clickable`) -->
    <div class={["min-w-0 flex-1 py-2", clickable && "cursor-pointer"]}
      role={clickable ? "button" : undefined} tabindex={clickable ? 0 : undefined}
      aria-expanded={clickable ? open : undefined} aria-controls={clickable ? `${uid}-${rid}` : undefined}
      onclick={clickable ? () => toggle(rid) : undefined} onkeydown={clickable ? (ev) => onKey(ev, rid) : undefined}>
      <div class="flex items-baseline gap-2 text-[15px] leading-[18px]">
        {#if e.recurring_id && onopen}
          {@const id = e.recurring_id}
          <button type="button" class="-my-[13px] flex min-h-11 min-w-11 cursor-pointer items-center truncate text-left hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" title="Open it" onclick={() => onopen(id)}><span class="truncate">{e.name}</span></button>
        {:else if e.recurring_id}
          <a class="-my-[13px] flex min-h-11 min-w-11 items-center truncate focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" href={`#recurring?item=${e.recurring_id}`} title="Open in Recurring"><span class="truncate">{e.name}</span></a>
        {:else}<span class="truncate">{e.name}</span>{/if}
        {#if e.paid_so_far}<span class="shrink-0 text-[13px] text-muted-foreground" title={`${fmt(Math.abs(e.paid_so_far))} has ${e.amount > 0 ? "come in" : "gone out"} already; this is the rest`}>rest</span>{/if}
        {#if e.late_from}<span class="shrink-0 text-[13px] text-warning" title={`Was due ${e.late_from} and ${e.paid_so_far ? "the rest " : ""}hasn't shown up yet`}>late</span>{/if}
        {#if e.overridden}<span class="shrink-0 text-[13px] text-muted-foreground" title={`Usually ${fmt(e.original_amount)}`}>{e.recurring_id && Math.abs(e.amount) < 0.005 ? "skipped" : "edited"}</span>{/if}
      </div>
      {#if second}
        <div class="flex items-center gap-x-1.5 text-[13px] leading-[18px] text-muted-foreground">
          {#if fee}
            <span class="truncate" title="Charged to the card: it's paid with the card's statement, so it's in that payment rather than taken out of your balance on its own">
              {#if !e.account}card not linked to an account, so not in the forecast
              {:else if e.paid_on}on {e.account}, paid with its {fmtDate(e.paid_on)} payment
              {:else}on {e.account}; its payment isn’t in the forecast{/if}
            </span>
          {:else}
            {#if isLow}
              <span class="size-1.5 shrink-0 rounded-full" style:background={lowTone === "heads-up" ? "var(--destructive)" : lowTone === "tight" ? "var(--warning)" : "var(--muted-foreground)"} aria-hidden="true"></span><span class="shrink-0">Lowest point</span>
            {/if}
            {#if account}<span class="truncate">{isLow ? "· " : ""}{e.account}</span>{/if}
          {/if}
        </div>
      {/if}
    </div>
    {#if e.overridden && !readonly}
      <Button variant="link" size="sm" class="h-11 min-w-11 shrink-0 px-1 text-[13px]" title="Go back to the usual amount" onclick={() => reset(e)}>reset</Button>
    {/if}
    <div class={["relative flex shrink-0 items-baseline text-[15px] font-medium tabular-nums", e.amount > 0 && "text-good"]}
      title={after ? `Balance after: ${fmt(after.amount)}` : undefined}>
      {#if e.key && !readonly}<AmountEdit amount={e.amount} signed split label="Amount" title="Change this amount for this date only" class="flex h-11 min-w-11 items-center justify-end font-medium" save={(v) => change(e, v)} />
      {:else}<span class="py-3">{@render split(fmtSigned(e.amount), e.amount > 0)}</span>{/if}
      {#if e.estimated && !e.overridden}
        {#if e.estimate}{@const est = e.estimate}<button type="button"
          class="absolute top-1/2 left-full ml-0.5 flex h-11 w-11 -translate-y-1/2 cursor-pointer items-center justify-start pl-0.5 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          aria-label="What this estimate is made of" aria-expanded={open} aria-controls={`${uid}-${rid}`}
          title={estimateTitle(est)} onclick={() => toggle(rid)}>*</button>{:else}<span class="absolute top-1/2 left-full ml-0.5 -translate-y-1/2 cursor-help text-muted-foreground" role="img" aria-label="estimate" title={`Estimate: ${e.kind !== "card" ? "based on recent payments"
            : "the statement hasn't closed yet; what's on the card so far, plus your budgets paid with it and its recurring charges"}`}>*</span>{/if}
      {/if}
    </div>
    {#if open && e.estimate}
      <EstimateBreakdown estimate={e.estimate} id={`${uid}-${rid}`} class="-mt-1 mb-2 basis-full pl-[60px]" />
    {/if}
  </div>
{/snippet}

{#snippet split(text: string, money: boolean)}
  {@const dot = text.lastIndexOf(".")}
  {#if dot > 0}{text.slice(0, dot)}<span class={money ? "" : "text-muted-foreground"}>{text.slice(dot)}</span>{:else}{text}{/if}
{/snippet}

<!-- Rows of a grouped list (the caller puts them in a Group). -->
{#if !events.length}
  <p class="cell text-sm text-muted-foreground">Nothing scheduled. Add paychecks and bills on&nbsp;<a class="font-medium text-primary" href="#recurring">Recurring</a>.</p>
{:else}
  {#each days as d (d.date)}
  <!-- One block a day: the group's hairlines fall between days, not between a day's items. -->
  <div data-day={d.date}>
  {#if !compact && !phone}<div class="px-4 pt-2.5 pb-1 text-[13px] font-medium text-muted-foreground" role="heading" aria-level="3">{fmtDow(d.date)}</div>{/if}
  {#each d.rows as { e, i }, n (e.key ?? `${e.date}-${e.name}-${i}`)}
    {@const bank = e.kind === "card" && e.card_id ? app.state?.brands?.[e.card_id] : undefined}
    {@const rid = e.key ?? `${e.date}-${e.name}-${i}`}
    {@const open = !!(e.estimate && !e.overridden && explained[rid])}
    <!-- A statement estimate's breakdown also opens from the row's text, not only its asterisk (a recurring item's name is a
         link, so that one keeps the asterisk alone). -->
    {@const clickable = !!(e.estimate && !e.overridden && !e.recurring_id)}
    {@const after = compact || phone ? d.balances.find((x) => x.after === e) : undefined}
    <!-- An estimate's breakdown, opened, takes a line of its own under the name (the icon and amount stay with the name). -->
    <!-- On a phone the row is the same height as a Recent transaction's (the .cell default), so the day's projected balance
         isn't shown there; from sm up the rows are tighter and the balance is the day's line below. -->
    {#if phone}{@render phoneRow(e, i === 0, rid, open, clickable, after)}{:else}
    <div class={["cell flex-wrap", compact ? ["py-3", n > 0 && "relative before:pointer-events-none before:absolute before:top-0 before:right-0 before:left-(--inset) before:border-t-[0.5px] before:border-border before:content-['']"] : "sm:min-h-12 sm:py-2", open && "items-start"]} data-projected={marked || undefined}>
      {#if compact}
        <!-- The date where a logo would be: the month over the day. -->
        <time class="flex size-11 shrink-0 flex-col items-center justify-center gap-0.5 rounded-[10px] border border-edge bg-foreground/5 leading-none" datetime={d.date} title={fmtDow(d.date)}>
          <span class="sr-only">{d.date === todayIso ? "Today" : fmtDow(d.date)}</span>
          <span class="text-[10px] font-medium tracking-wide text-muted-foreground uppercase" aria-hidden="true">{fmtDate(d.date, { month: "short" })}</span>
          <span class="text-[17px] font-bold tabular-nums" aria-hidden="true">{fmtDate(d.date, { day: "numeric" })}</span>
        </time>
      {:else}
      <!-- Logos as they are, with nothing behind them, as in Transactions; with several accounts' items together, the
           item's account is its bank on the logo's corner, as there, not a line of its own. -->
      <span class="relative shrink-0">
        {#if e.logo}
          <Logo src={e.logo} />
        {:else if bank?.src}
          <img class="size-8 shrink-0 rounded-lg object-contain" src={bank.src} alt="" title={bank.institution ?? ""} loading="lazy" width="32" height="32" />
        {:else if quiet}
          <span class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted text-sm font-semibold text-muted-foreground" aria-hidden="true">{(e.name.replace(/^[^A-Za-z0-9]+/, "")[0] || "?").toUpperCase()}</span>
        {:else}
          <CatIcon name={e.kind === "card" ? "Credit Card Payment" : e.category} size={32} />
        {/if}
        {#if accounts && !quiet && e.account_id}<BankBadge accountId={e.account_id} name={e.account ?? ""} />{/if}
      </span>
      {/if}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (a button only when `clickable`) -->
      <div class={["min-w-0 flex-1", clickable && "cursor-pointer"]}
        role={clickable ? "button" : undefined} tabindex={clickable ? 0 : undefined}
        aria-expanded={clickable ? open : undefined} aria-controls={clickable ? `${uid}-${rid}` : undefined}
        onclick={clickable ? () => toggle(rid) : undefined} onkeydown={clickable ? (ev) => onKey(ev, rid) : undefined}>
        <div class={["flex flex-wrap items-center gap-1.5 text-[15px]", compact && "font-semibold"]}>
          {#if e.recurring_id}
            <!-- A recurring item's name opens it in Recurring, to change every one. -->
            <a class={["truncate hover:underline", marked && "italic pr-0.5"]} href={`#recurring?item=${e.recurring_id}`} title="Open in Recurring">{e.name}</a>
          {:else}<span class={["truncate", marked && "italic pr-0.5"]}>{e.name}</span>{/if}
          {#if e.paid_so_far}<Badge variant="secondary" title={`${fmt(Math.abs(e.paid_so_far))} has ${e.amount > 0 ? "come in" : "gone out"} already; this is the rest`}>rest</Badge>{/if}
          {#if e.late_from}<Badge variant="secondary" title={`Was due ${e.late_from} and ${e.paid_so_far ? "the rest " : ""}hasn't shown up yet`}>late</Badge>{/if}
          <!-- A recurring date edited to $0 is one you skipped (Recurring's "Skip the next one"); reset puts it back. -->
          {#if e.overridden}<Badge variant="secondary" title={`Usually ${fmt(e.original_amount)}`}>{e.recurring_id && Math.abs(e.amount) < 0.005 ? "skipped" : "edited"}</Badge>{/if}
        </div>
        {#if e.kind === "fee"}
          <!-- An annual fee is a charge on its card: it reaches cash in the card's statement payment, not on its own. -->
          <div class="truncate text-[13px] text-muted-foreground tabular-nums"
            title="Charged to the card: it's paid with the card's statement, so it's in that payment rather than taken out of your balance on its own">
            {#if !e.account}card not linked to an account, so not in the forecast
            {:else if e.paid_on}on {e.account}, paid with its {fmtDate(e.paid_on)} payment
            {:else}on {e.account}; its payment isn’t in the forecast{/if}
          </div>
        {:else if compact}
          {@const about = [e.kind === "card" ? "Card payment" : e.category, e.account].filter(Boolean).join(" · ")}
          {#if about}<div class="truncate text-[13px] text-muted-foreground">{about}</div>{/if}
        {/if}
      </div>
      <div class={["flex shrink-0 flex-col items-end text-[15px] tabular-nums", e.amount > 0 && "text-good", compact && "font-semibold"]}
        title={after ? `Balance after: ${fmt(after.amount)}` : undefined}>
        <!-- An estimate is marked with an asterisk after its amount; what it's based on is in its tooltip. A card statement's
             asterisk is a button: its tooltip lists what the estimate is made of, and a tap shows the same under the row.
             An amount you've changed is yours, not an estimate: no asterisk. -->
        <!-- The asterisk hangs past the amount, so amounts line up on the right with or without one. -->
        <span class="relative flex items-baseline">{#if e.key}<AmountEdit amount={e.amount} signed label="Amount" title="Change this amount for this date only"
            save={(v) => change(e, v)} />{:else}<span class={e.amount > 0 ? "font-semibold" : undefined}>{fmtSigned(e.amount)}</span>{/if}{#if e.estimated && !e.overridden}{#if e.estimate}{@const est = e.estimate}<button type="button"
            class={["absolute top-0 left-full ml-0.5 cursor-pointer text-muted-foreground after:absolute after:-inset-y-3 after:left-0 after:-right-3 hover:text-foreground", quiet && "min-h-6 min-w-6 text-center"]}
            aria-label="What this estimate is made of" aria-expanded={open} aria-controls={`${uid}-${rid}`}
            title={estimateTitle(est)} onclick={() => toggle(rid)}>*</button>{:else}<span class="absolute top-0 left-full ml-0.5 cursor-help text-muted-foreground" role="img" aria-label="estimate" title={`Estimate: ${e.kind !== "card" ? "based on recent payments"
              : "the statement hasn't closed yet; what's on the card so far, plus your budgets paid with it and its recurring charges"}`}>*</span>{/if}{/if}</span>
        {#if e.overridden}
          <Button variant="link" size="sm" class="h-auto p-0 text-xs" title="Go back to the usual amount" onclick={() => reset(e)}>reset</Button>
        {/if}
      </div>
      {#if open && e.estimate}
        <!-- under the name (past the icon), its amounts lined up under the row's -->
        <EstimateBreakdown estimate={e.estimate} id={`${uid}-${rid}`} class={compact ? "-mt-1 basis-full pl-14" : "-mt-2 basis-full pl-11"} />
      {/if}
    </div>
    {/if}
  {/each}
  {#each compact || phone ? [] : d.balances as b, k (k)}
    <div class="flex flex-wrap justify-end gap-x-1.5 px-4 pt-0.5 pb-3 max-sm:hidden text-[13px] text-muted-foreground tabular-nums">
      {#if accounts && b.account}<span class="truncate">{b.account} ·</span>{/if}
      <span class={b.amount < 0 ? "font-medium text-destructive" : ""}>projected balance {fmt(b.amount)}</span>
    </div>
  {/each}
  </div>
  {/each}
  {#if events.length > shown.length && !compact && !phone}
    <button type="button" class="cell justify-between text-[15px] text-primary" onclick={() => (all = true)}>
      Show all {events.length}<ChevronRight class="size-4 text-muted-foreground" aria-hidden="true" />
    </button>
  {/if}
  {#if all && events.length > limit && !phone}
    <button type="button" class="cell justify-between text-[15px] text-primary" onclick={() => (all = false)}>
      Show fewer<ChevronUp class="size-4 text-muted-foreground" aria-hidden="true" />
    </button>
  {/if}
{/if}
