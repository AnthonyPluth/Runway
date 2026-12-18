<script lang="ts">
  import { api } from "$lib/api";
  import AcctLabel from "$lib/components/AcctLabel.svelte";
  import AmountEdit from "$lib/components/AmountEdit.svelte";
  import { Badge } from "$lib/components/ui/badge";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmtDate, isoDay, nb, parseDate } from "$lib/format";
  import type { CardSummary } from "$lib/types";
  import { toast } from "svelte-sonner";
  import { act } from "$lib/act";

  // What each card still has due on its latest statement (click it to correct it), when it's due, and, for a card
  // that isn't paid in full, how much of it the forecast pays. The card's balance is under its name when it differs from
  // what's due. The statement itself is only in the amount's tooltip.
  // `onchanged` loads the forecast again after an amount due is corrected, in place.
  // `variant="phone"` (the phone Overview): 58px rows on a surface the caller draws, the card's name over a line that wraps
  // ("Due Jun 22 · pays $X of $Y · min $Z · balance $B", or "Paid"), the amount due at the right with its cents muted. A
  // due date is never amber there.
  let { cards, variant = "", onchanged }: { cards: CardSummary[]; variant?: "" | "phone"; onchanged: () => void } = $props();
  const phone = $derived(variant === "phone");
  // A card that owes nothing (owed_now is never below zero: a credit reads as $0), with nothing left to pay on its
  // statement, has nothing to say here. The rest in the order they're due: the soonest (or overdue) first, then the
  // ones already paid, by name.
  const shown = $derived(cards.filter((c) => c.owed_now >= 0.005 || c.remaining > 0).toSorted((a, b) =>
    (a.remaining > 0 ? 0 : 1) - (b.remaining > 0 ? 0 : 1) || (a.remaining > 0 ? a.due_date.localeCompare(b.due_date) : 0) || a.name.localeCompare(b.name)));
  const today = parseDate(isoDay());

  // What's come off the statement since it closed (payments and posted credits). The amount due is the statement less
  // this, so an amount due you enter is kept as the statement it implies (the override on statement_key): it keeps
  // coming down as more is paid, and reset goes back to exactly the bank's statement.
  const cents = (n: number) => Math.round(n * 100) / 100;
  const offSince = (c: CardSummary) => (c.paid_since_close ?? 0) + (c.credits_since_close ?? 0);
  const bankDue = (c: CardSummary) => Math.max(0, cents((c.statement_reported ?? c.statement_balance) - offSince(c)));
  function dueTitle(c: CardSummary) {
    const paid = c.paid_since_close ?? 0, credits = c.credits_since_close ?? 0;
    const since = [paid > 0 && `paid ${fmt(paid)}`, credits > 0 && `credited ${fmt(credits)}`].filter(Boolean).join(" and ");
    return `Amount due · statement closed ${fmtDate(c.last_close)}: ${fmt(c.statement_balance)}${since ? ` · ${since} since` : ""} · click to correct it`;
  }

  async function setDue(c: CardSummary, value: number) {
    await act(async () => { await api("/api/overrides", { method: "POST", body: { key: c.statement_key, amount: cents(value + offSince(c)) } }); toast.success("Amount due saved"); onchanged(); });
  }
  async function reset(c: CardSummary) {
    await act(async () => { await api("/api/overrides", { method: "DELETE", body: { key: c.statement_key } }); toast.success("Back to the calculated amount"); onchanged(); });
  }
</script>

<!-- One row per card, for a grouped list. -->
{#if !cards.length}
  <p class="cell text-sm text-muted-foreground">Enter each card’s latest statement in <a class="font-medium text-foreground underline underline-offset-4" href="#accounts/connections">Accounts › Connections</a> (or link it through Plaid) to see what’s due and when.</p>
{:else if !shown.length}
  <p class="cell text-sm text-muted-foreground">None of your cards owe anything right now.</p>
{:else if phone}
  {#each shown as c, i (c.id)}
    {@const differs = Math.abs(c.owed_now - c.remaining) >= 0.005}
    <div class={["flex min-h-[58px] items-center gap-3 px-3 py-2", i > 0 && "border-t border-border"]}>
      <div class="min-w-0 flex-1">
        <div class="truncate text-[15px] leading-[18px]">{c.name}</div>
        <div class="text-[13px] leading-[18px] text-muted-foreground tabular-nums">
          {#if c.remaining > 0}
            Due {fmtDate(c.due_date)}
            {#if c.pay_mode && c.pay_mode !== "full"}
              · <span title={(c.carried ?? 0) < 0 ? `The extra ${fmt(-(c.carried ?? 0))} comes off the next statement` : `The rest, ${fmt(c.carried ?? 0)}, carries into the next statement`}>{nb(`pays ${fmt(c.payment ?? 0)} of ${fmt(c.remaining)}`)}</span>
            {/if}{#if c.minimum_payment} · {nb(`min ${fmt(c.minimum_payment)}`)}{/if}
          {:else}<span class="text-good">Paid</span>{/if}
          {#if differs} · {nb(`balance ${fmt(c.owed_now)}`)}{/if}
        </div>
      </div>
      {#if c.statement_set}
        <span class="shrink-0 text-[13px] text-muted-foreground" title={`Entered by you · the bank’s statement leaves ${fmt(bankDue(c))} due`}>set</span>
        <Button variant="link" size="sm" class="h-11 min-w-11 shrink-0 px-1 text-[13px]" title={`Go back to the amount due on the bank's statement (${fmt(bankDue(c))})`} onclick={() => reset(c)}>reset</Button>
      {/if}
      <span class="shrink-0 text-[15px] font-medium tabular-nums">
        <AmountEdit amount={c.remaining} split label="Amount due" title={dueTitle(c)} class="flex h-11 min-w-11 items-center justify-end font-medium" save={(v) => setDue(c, v)} />
      </span>
    </div>
  {/each}
{:else}
  {#each shown as c (c.id)}
    {@const soon = (c.payment ?? c.remaining) > 0 && (parseDate(c.due_date).getTime() - today.getTime()) / 864e5 <= 7}
    <div class="cell items-start">
      <div class="min-w-0 flex-1">
        <div class="text-[15px]"><AcctLabel id={c.id} name={c.name} /></div>
        <!-- The balance only when it says something the amount due doesn't. -->
        {#if Math.abs(c.owed_now - c.remaining) >= 0.005}
          <div class="mt-0.5 text-[13px] text-muted-foreground tabular-nums">balance {fmt(c.owed_now)}</div>
        {/if}
      </div>
      <div class="flex shrink-0 flex-col items-end text-right tabular-nums">
        <span class="flex items-center gap-1.5 text-[15px]">
          {#if c.statement_set}<Badge variant="secondary" title={`Entered by you · the bank’s statement leaves ${fmt(bankDue(c))} due`}>set</Badge>{/if}
          <AmountEdit amount={c.remaining} label="Amount due" title={dueTitle(c)} save={(v) => setDue(c, v)} />
        </span>
        <span class="text-[13px] text-muted-foreground">
          {#if c.remaining > 0}
            <span class={soon ? "font-medium text-warning" : ""}>due {fmtDate(c.due_date)}</span>
            {#if c.pay_mode && c.pay_mode !== "full"}
              · <span title={(c.carried ?? 0) < 0 ? `The extra ${fmt(-(c.carried ?? 0))} comes off the next statement` : `The rest, ${fmt(c.carried ?? 0)}, carries into the next statement`}>{nb(`pays ${fmt(c.payment ?? 0)} of ${fmt(c.remaining)}`)}</span>
            {/if}{#if c.minimum_payment} · {nb(`min ${fmt(c.minimum_payment)}`)}{/if}
          {:else}<span class="text-good">Paid ✓</span>{/if}
          {#if c.statement_set} · <Button variant="link" size="sm" class="h-auto p-0 text-xs" title={`Go back to the amount due on the bank's statement (${fmt(bankDue(c))})`} onclick={() => reset(c)}>reset</Button>{/if}
        </span>
      </div>
    </div>
  {/each}
{/if}
