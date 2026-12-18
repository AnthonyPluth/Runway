<script lang="ts">
  import { api } from "$lib/api";
  import { apiCall } from "$lib/contract";
  import { refreshState } from "$lib/app.svelte";
  import CategorySelect from "$lib/components/CategorySelect.svelte";
  import { Button } from "$lib/components/ui/button";
  import { ConfirmDialog } from "$lib/components/ui/confirm-dialog";
  import { Input } from "$lib/components/ui/input";
  import * as Popover from "$lib/components/ui/popover";
  import { viewport } from "$lib/phone.svelte";
  import ChevronDown from "@lucide/svelte/icons/chevron-down";
  import Trash2 from "@lucide/svelte/icons/trash-2";
  import { toast } from "svelte-sonner";
  import { ruleOffer } from "./remember.svelte";
  import { fmtDate, fmtSigned, isoDay, parseDate, plural } from "$lib/format";
  import { undoable } from "$lib/undo";
  import { cn } from "$lib/utils";
  import type { RecurringItem } from "$lib/components/recurring/types";
  import { restoreTx, type Was } from "./restore";
  import TxRow from "./TxRow.svelte";
  import type { RuleOffer, Tx } from "./types";
  import { act } from "$lib/act";

  // The list, newest first, one card of rows (each row says its date), with checkboxes (shift-click for a range) to change many transactions together: a
  // category, the merchant's name, accepting the categories they have, or deleting them (which always asks). The bar for that sticks to the top while you
  // scroll; on a phone it's just how many, Categorize and More (the rest, in a small popover). Changing
  // CONFIRM_AT or more asks first, saying how many; every change can be undone from its toast.
  // More load as you reach the bottom (`onmore`). On a phone the checkboxes show once you tap Select.
  // `only`: the category the list is filtered by. A split transaction then counts (and shows) only its part in it, and a
  // category set on it changes only that part. `family`: that category and its subcategories, for the receipts.
  // `oneAccount`: filtered to one account, so the rows leave it out.
  // `every`: the list's filters (as GET /api/transactions takes them), so a change can reach every transaction they match,
  // not just the ones loaded ("Select all 212").
  // `focused`: the row the keyboard is on (Review). `onaccept`: keep a row's category and take it out of Review.
  let { items, total, review, recurring, only = "", family, oneAccount = false, every, selecting = $bindable(false), focused = "", open = "", today = "", onsave, onaccept, onchanged, onmore, onopen }: {
    items: Tx[]; total: number; review: boolean; recurring: RecurringItem[]; only?: string; family?: string[]; oneAccount?: boolean;
    every?: Record<string, string>; selecting?: boolean; focused?: string;
    /** The host's day (YYYY-MM-DD), for whether a row's date needs its year; the browser's until it's known. */
    today?: string;
    onsave: (t: Tx, category: string) => Promise<boolean | void>; onaccept?: (t: Tx) => void; onchanged: () => void; onmore?: () => Promise<void>;
    /** Open a transaction's details (their page, or the panel beside the list). `open`: whose are open. */
    onopen?: (t: Tx) => void; open?: string;
  } = $props();

  // The rows by day, newest first, each day under its own heading ("Today", "Yesterday", "Dec 14", with the year when it
  // isn't this year's) in a card of its own; the rows keep their place in `items` (`i`), for shift-click ranges.
  const days = $derived.by(() => {
    const out: { day: string; rows: { t: Tx; i: number }[] }[] = [];
    items.forEach((t, i) => {
      const day = t.posted.slice(0, 10), last = out.at(-1);
      if (last?.day === day) last.rows.push({ t, i }); else out.push({ day, rows: [{ t, i }] });
    });
    return out;
  });
  function dayLabel(day: string): string {
    const now = today || isoDay(new Date());
    const before = parseDate(now);
    before.setDate(before.getDate() - 1);
    if (day === now) return "Today";
    if (day === isoDay(before)) return "Yesterday";
    return fmtDate(day, day.slice(0, 4) === now.slice(0, 4) ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
  }

  // Load more when the end of the list comes into view (the button does the same by hand). One that fails says so, with
  // a Retry, and isn't tried again on its own until you do.
  let more = $state(false);
  let moreFailed = $state(false);
  let end = $state<HTMLElement>();
  async function loadMore(retry = false) {
    if (more || !onmore || items.length >= total || (moreFailed && !retry)) return;
    more = true; moreFailed = false;
    try { await onmore(); } catch { moreFailed = true; } finally { more = false; }
  }
  $effect(() => {
    if (!end || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) loadMore(); }, { rootMargin: "600px" });
    io.observe(end);
    return () => io.disconnect();
  });

  let picked = $state<Record<string, boolean>>({});
  let last: number | null = null;
  // Every one the filters match, beyond those loaded: chosen with "Select all N" once all the loaded ones are ticked.
  let everything = $state(false);
  const ids = $derived(items.filter((t) => picked[t.id]).map((t) => t.id));
  $effect(() => { if (ids.length < items.length) everything = false; });   // unticking one (or a new list) undoes it
  // Unloaded matches may still need review, even when every loaded row is accepted.
  const canAccept = $derived((everything && !!every && total > items.length) || items.some((t) => picked[t.id] && !!t.needs_review));
  const chosen = $derived(everything ? total : ids.length);
  const sum = $derived(items.reduce((n, t) => n + (picked[t.id] ? (t.match?.amount ?? t.amount) : 0), 0));
  let bulkCat = $state("");
  let rename = $state("");

  function select(e: MouseEvent, i: number, checked: boolean) {
    if (e.shiftKey && last !== null) {   // shift-click: everything between the last tick and this one
      for (let k = Math.min(last, i); k <= Math.max(last, i); k++) picked[items[k].id] = checked;
    } else picked[items[i].id] = checked;
    last = i;
  }
  function all(checked: boolean) { for (const t of items) picked[t.id] = checked; if (!checked) everything = false; }

  // A change to many at once asks first from here up; fewer just happens (and can be undone).
  const CONFIRM_AT = 10;
  type Change = { body: Record<string, unknown>; what: string; ids: string[]; filter?: Record<string, string>; title: string; description: string; confirm: string; busy: string };
  let asking = $state(false);
  let pending = $state<Change | null>(null);
  $effect(() => { if (!asking) bulkCat = ""; });   // backing out leaves "Set category…" showing, not the one that was asked about

  async function send(c: Pick<Change, "body" | "what" | "ids" | "filter">): Promise<boolean> {
    return act(async () => {
      const r = await api<{ updated: number; was: Was[]; offer_rule?: RuleOffer | null }>("/api/transactions/bulk", { method: "POST",
        body: c.filter ? { filter: c.filter, ...c.body } : { ids: c.ids, ...c.body } });
      // All one merchant's: "Always for Blue Bottle" too.
      const cat = typeof c.body.category === "string" ? c.body.category : "";
      const first = r.was[0]?.id ?? c.ids[0];
      const offer = cat && r.offer_rule && first ? ruleOffer(first, cat, r.offer_rule, onchanged) : null;
      undoable(`${c.what} · ${plural(r.updated, "transaction")}`, async () => { await restoreTx(r.was); onchanged(); },
        offer ? { description: offer.description || undefined, also: offer.also } : {});
      picked = {}; bulkCat = ""; rename = ""; everything = false;   // done with these; the list below updates where it is
      refreshState(); onchanged();
    });
  }
  function change(c: Omit<Change, "ids" | "description" | "confirm" | "busy">, description: string, confirm: string, busy: string) {
    const all = { ...c, ids: [...ids], filter: everything && every ? every : undefined, description, confirm, busy };
    if (chosen < CONFIRM_AT) send(all);
    else { pending = all; asking = true; }
  }
  const setCategory = (v: string) => change({ body: only ? { category: v, only } : { category: v }, what: `Set to ${v}`, title: `Set ${v} on ${plural(chosen, "transaction")}?` },
    only ? `They leave To review. A split one changes only its ${only} part. You can undo it afterwards.`
      : "They leave To review, and any split ones go back to a single category. You can undo it afterwards.", "Set category", "Setting…");
  function doRename() {
    const v = rename.trim();
    if (v) change({ body: { payee: v }, what: `Renamed to ${v}`, title: `Rename ${plural(chosen, "transaction")} to ${v}?` },
      "Only the name shown here changes, not the bank’s own text. You can undo it afterwards.", "Rename", "Renaming…");
  }
  const markReviewed = () => change({ body: { reviewed: true }, what: "Accepted", title: `Accept ${plural(chosen, "transaction")}?` },
    "They keep their categories and leave To review. You can undo it afterwards.", "Accept", "Accepting…");
  let moreOpen = $state(false);   // the phone bar's More popover

  // Delete the selected: always asks (it can't be undone), with the count. A bank-synced one may come back on a later sync;
  // that is said when any ticked row is, and for "Select all N" with rows not loaded (we can't see their source).
  let deleting = $state(false);
  let gone = $state({ n: 0, mayReturn: false });   // what the dialog says, fixed when it opens (the selection empties as it closes)
  function askDelete() {
    gone = { n: chosen, mayReturn: (everything && total > items.length) || items.some((t) => picked[t.id] && t.source !== "manual") };
    deleting = true;
  }
  async function removeChosen(): Promise<boolean> {
    const filter = everything && every ? every : undefined;
    return act(async () => {
      const r = await apiCall<"POST /api/transactions/bulk-delete">("/api/transactions/bulk-delete", { method: "POST", body: filter ? { filter } : { ids: [...ids] } });
      toast.success(`Deleted ${plural(r.deleted, "transaction")}`);
      picked = {}; everything = false; bulkCat = ""; rename = "";
      refreshState(); onchanged();
    });
  }
</script>

<div>
  {#if ids.length && viewport.phone}
    <!-- A phone: one short line, so the list stays in view. -->
    <div data-editor class="sticky top-[env(safe-area-inset-top)] z-10 mb-3 flex items-center gap-2 rounded-lg border bg-popover p-2 pl-3 text-sm shadow-md" role="region" aria-label="Change the selected transactions">
      <b class="mr-auto whitespace-nowrap tabular-nums">{chosen} selected</b>
      <CategorySelect bind:value={bulkCat} blank="Categorize" label="Category for the selected transactions" class="h-11 w-auto max-w-40 shrink [&>span]:text-foreground"
        onchange={(v) => v && setCategory(v)} />
      <Popover.Root bind:open={moreOpen}>
        <Popover.Trigger aria-label="More actions" class="inline-flex h-11 cursor-pointer items-center gap-1 rounded-lg px-3 dark:bg-input">More<ChevronDown class="size-4 opacity-60" aria-hidden="true" /></Popover.Trigger>
        <!-- Not straight into the name box: that would bring up the keyboard over the list. -->
        <Popover.Content align="end" class="flex w-72 flex-col gap-3" onOpenAutoFocus={(e) => e.preventDefault()}>
          <span class="text-foreground/70 tabular-nums">{#if everything}All {total.toLocaleString("en-US")} the filters match{:else}{fmtSigned(sum)}{/if}</span>
          {#if every && !everything && ids.length === items.length && total > items.length}
            <Button variant="outline" onclick={() => (everything = true)}>Select all {total.toLocaleString("en-US")}</Button>
          {/if}
          <span class="flex items-center gap-1.5">
            <Input bind:value={rename} placeholder="Rename to…" aria-label="New merchant name" class="min-w-0 flex-1"
              onkeydown={(e) => { if (e.key === "Enter") { moreOpen = false; doRename(); } }} />
            <Button variant="outline" onclick={() => { moreOpen = false; doRename(); }}>Rename</Button>
          </span>
          {#if canAccept}<Button variant="outline" title="Keep their categories and take them out of Review" onclick={() => { moreOpen = false; markReviewed(); }}>Accept</Button>{/if}
          <Button variant="ghost" onclick={() => { moreOpen = false; all(false); }}>Clear selection</Button>
        </Popover.Content>
      </Popover.Root>
      <Button variant="ghost" aria-label="Delete the selected transactions" title="Delete" class="size-11 shrink-0 p-0 text-destructive hover:text-destructive"
        onclick={askDelete}><Trash2 class="size-4" aria-hidden="true" /></Button>
    </div>
  {:else if ids.length}
    <div data-editor class="sticky top-[env(safe-area-inset-top)] z-10 mb-3 flex flex-wrap items-center gap-2.5 rounded-lg border bg-popover p-2.5 text-sm shadow-md" role="region" aria-label="Change the selected transactions">
      <span class="tabular-nums"><b>{chosen} selected</b>{#if !everything} <span class="text-foreground/70">{fmtSigned(sum)}</span>{/if}</span>
      {#if every && !everything && ids.length === items.length && total > items.length}
        <!-- Only the loaded ones are ticked: offer the rest the filters match (the server finds them). -->
        <Button variant="link" size="sm" class="h-auto px-1" onclick={() => (everything = true)}>Select all {total.toLocaleString("en-US")}</Button>
      {/if}
      <CategorySelect bind:value={bulkCat} blank="Set category…" label="Category for the selected transactions" class="w-48"
        onchange={(v) => v && setCategory(v)} />
      <span class="flex items-center gap-1.5">
        <Input bind:value={rename} placeholder="Rename merchant to…" aria-label="New merchant name" class="w-48"
          onkeydown={(e) => { if (e.key === "Enter") doRename(); }} />
        <Button variant="outline" size="sm" onclick={doRename}>Rename</Button>
      </span>
      {#if canAccept}<Button variant="outline" size="sm" title="Keep their categories and take them out of Review"
        onclick={markReviewed}>Accept</Button>{/if}
      <Button variant="outline" size="sm" class="text-destructive hover:text-destructive" onclick={askDelete}>Delete</Button>
      <Button variant="link" size="sm" onclick={() => all(false)}>Clear selection</Button>
    </div>
  {/if}

  <div class="mb-2 flex items-center gap-3 px-4 text-[13px] text-muted-foreground">
    <label class={cn("flex items-center", !selecting && "max-md:hidden")}>
      <input type="checkbox" class="size-4 cursor-pointer accent-primary" aria-label="Select all shown"
        checked={ids.length > 0 && ids.length === items.length} indeterminate={ids.length > 0 && ids.length < items.length}
        onchange={(e) => all(e.currentTarget.checked)} />
    </label>
    <button type="button" class="ml-auto cursor-pointer text-[15px] text-primary md:hidden"
      onclick={() => { selecting = !selecting; if (!selecting) all(false); }}>{selecting ? "Done" : "Select"}</button>
  </div>
  <!-- A card of rows with hairlines between them (.group-list) for each day, under the day's heading. Nothing here is
       sticky or blurred: a sticky blurred bar per day, hundreds on a long list, once made the phone's fixed bars scroll away. -->
  <div data-tx-list class="flex flex-col">
    {#each days as g (g.day)}
      <section aria-labelledby={`tx-day-${g.day}`}>
        <h2 id={`tx-day-${g.day}`} class="px-4 pt-3.5 pb-1.5 text-xs font-medium text-ink-3">{dayLabel(g.day)}</h2>
        <div role="list" aria-labelledby={`tx-day-${g.day}`} class="group-list [--inset:4.5rem] md:[--inset:6.25rem]">
          {#each g.rows as { t, i } (t.id)}
            <TxRow {t} {review} {recurring} {family} {oneAccount} {selecting} {today} dated={false} selected={!!picked[t.id]} onselect={(e, c) => select(e, i, c)}
              focused={focused === t.id} current={open === t.id} onsave={(c) => onsave(t, c)} onaccept={onaccept && (() => onaccept(t))} {onchanged} onopen={onopen && (() => onopen(t))} />
          {/each}
        </div>
      </section>
    {/each}
  </div>
  {#if total > items.length}
    <div bind:this={end} class="mt-3 flex justify-center">
      {#if moreFailed}
        <p role="alert" class="text-sm text-muted-foreground">Couldn’t load more · <Button variant="link" size="sm" class="h-auto p-0" onclick={() => loadMore(true)}>Retry</Button></p>
      {:else}
        <Button variant="outline" size="sm" disabled={more || !onmore} onclick={() => loadMore()}>{more ? "Loading…" : `Show more (${total - items.length} left)`}</Button>
      {/if}
    </div>
  {/if}
</div>

{#if pending}
  <ConfirmDialog bind:open={asking} title={pending.title} description={pending.description} confirmLabel={pending.confirm} busyLabel={pending.busy}
    onconfirm={() => send(pending!)} />
{/if}
<ConfirmDialog bind:open={deleting} title={`Delete ${plural(gone.n, "transaction")}?`} destructive confirmLabel="Delete" busyLabel="Deleting…"
  description={`${gone.n === 1 ? "It leaves" : "They leave"} reports, budgets and the list. This can’t be undone.${gone.mayReturn ? ` A later bank sync may bring ${gone.n === 1 ? "it" : "some"} back.` : ""}`}
  onconfirm={removeChosen} />
