<script lang="ts">
  import * as Sheet from "$lib/components/ui/sheet";
  import { fmt, fmt0, fmtDate, fmtSigned, plural } from "$lib/format";
  import type { Overview } from "$lib/types";
  import Info from "@lucide/svelte/icons/info";
  import Settings2 from "@lucide/svelte/icons/settings-2";

  // "What the forecast counts": how the forecast's last balance is reached from today's, as a sum that adds up (the
  // balance now, the money in, the payments out by kind, what the budgets take out of the account), with every scheduled
  // item behind a disclosure and what the forecast leaves out said plainly. Display only: every figure is the forecast's
  // own. `skipped` is the sentence about the budgets left out, with why (BalanceCard writes it).
  // `trigger="icon"` (the phone's Overview) is an info button at the end of the status line; the desktop keeps its text.
  let { fc, skipped = "", trigger = "text" }: { fc: Overview; skipped?: string; trigger?: "text" | "icon" } = $props();

  let open = $state(false);
  const sum = (xs: { amount: number }[]) => xs.reduce((t, e) => t + e.amount, 0);
  const start = $derived(sum(fc.accounts.map((a) => ({ amount: a.balance }))));
  const end = $derived(fc.total.at(-1) ?? start);
  const money = $derived(fc.events.filter((e) => e.amount > 0));
  const cards = $derived(fc.events.filter((e) => e.amount < 0 && e.kind === "card"));
  const bills = $derived(fc.events.filter((e) => e.amount < 0 && e.kind !== "card"));
  const spend = $derived(Object.values(fc.spend ?? {}).reduce((t, v) => t + v, 0));
  // Anything the parts above don't explain, so the lines always add up to the last balance.
  const other = $derived(Math.round((end - start - sum(money) - sum(bills) - sum(cards) + spend) * 100) / 100);
  const lines = $derived([
    { label: `Money in · ${plural(money.length, "item")}`, amount: sum(money), show: money.length > 0 },
    { label: `Bills and other payments · ${plural(bills.length, "item")}`, amount: sum(bills), show: bills.length > 0 },
    { label: `Card payments · ${plural(cards.length, "payment")}`, amount: sum(cards), show: cards.length > 0 },
    { label: "Budgeted spending from the account", amount: -spend, show: spend > 0 },
    { label: "Other adjustments", amount: other, show: other !== 0 },
  ].filter((l) => l.show));
  // What the forecast leaves out: the cards with no statement (one card's link opens its Statement section) and the
  // cards with a statement and no paying account.
  const unlinked = $derived(fc.unlinked_cards ?? []);
  const statementHref = $derived(unlinked.length === 1 ? `#accounts/connections?account=${encodeURIComponent(unlinked[0].id)}` : "#accounts/connections");
  const unpaid = $derived(fc.cards_without_payer ?? []);
</script>

<Sheet.Root bind:open>
  {#if trigger === "icon"}
    <Sheet.Trigger aria-label="What the forecast counts"
      class="-my-2.5 -mr-3.5 ml-auto grid size-11 shrink-0 cursor-pointer place-items-center rounded-full text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
      <Info class="size-[18px]" aria-hidden="true" />
    </Sheet.Trigger>
  {:else}
  <Sheet.Trigger class="ml-auto inline-flex cursor-pointer items-center gap-1.5 rounded-md hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none phone:min-h-11">
    <Settings2 class="size-4" aria-hidden="true" />What the forecast counts
  </Sheet.Trigger>
  {/if}
  <Sheet.Content>
    <Sheet.Header>
      <Sheet.Title>What the forecast counts</Sheet.Title>
      <Sheet.Description>{fmtDate(fc.dates[0] ?? fc.today)} – {fmtDate(fc.dates.at(-1) ?? fc.today)} · {fc.accounts.map((a) => a.name).join(" + ")}</Sheet.Description>
    </Sheet.Header>
    <div class="flex flex-col gap-4 overflow-y-auto px-4 pb-4 text-[15px]">
      <dl class="tabular-nums">
        <div class="flex items-baseline justify-between gap-3 py-2.5">
          <dt class="text-muted-foreground">Balance today</dt><dd>{fmt(start)}</dd>
        </div>
        {#each lines as l (l.label)}
          <div class="flex items-baseline justify-between gap-3 border-t border-border py-2.5">
            <dt class="text-muted-foreground">{l.label}</dt><dd class={l.amount > 0 ? "text-good" : undefined}>{fmtSigned(l.amount)}</dd>
          </div>
        {/each}
        <div class="flex items-baseline justify-between gap-3 border-t border-border py-2.5 font-semibold">
          <dt>Balance on {fmtDate(fc.dates.at(-1) ?? fc.today)}</dt><dd>{fmt(end)}</dd>
        </div>
        <!-- No account in the forecast: the server sends no low. -->
        {#if fc.low}
        <div class="flex items-baseline justify-between gap-3 border-t border-border py-2.5">
          <dt class="text-muted-foreground">Lowest on the way · {fmtDate(fc.low.date)}</dt>
          <dd class={fc.low.balance < 0 ? "font-medium text-destructive" : undefined}>{fmt(fc.low.balance)}</dd>
        </div>
        {/if}
      </dl>

      {#if fc.events.length}
        <details class="group">
          <summary class="flex min-h-11 cursor-pointer list-none items-center gap-1.5 font-medium text-primary">
            <span class="transition-transform group-open:rotate-90" aria-hidden="true">▸</span>See each scheduled item
          </summary>
          <ul class="tabular-nums">
            {#each fc.events as e, i (e.key ?? `${e.date}-${e.name}-${i}`)}
              <li class="flex items-baseline gap-3 border-t border-border py-2 text-sm">
                <span class="w-14 shrink-0 text-muted-foreground">{fmtDate(e.date)}</span>
                <span class="min-w-0 flex-1 truncate">{e.name}{#if e.estimated && !e.overridden}<span class="text-muted-foreground">{" · "}estimate</span>{/if}</span>
                <span class={e.amount > 0 ? "text-good" : undefined}>{fmtSigned(e.amount)}</span>
              </li>
            {/each}
          </ul>
        </details>
      {/if}

      <div class="flex gap-2.5 rounded-xl border border-edge p-3 text-sm leading-relaxed text-muted-foreground">
        <Info class="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
        <div class="flex min-w-0 flex-col gap-1.5">
          <p>
            {#if fc.budget?.used.length}Recurring bills and income, plus {fmt0(fc.budget.monthly)} a month of budgeted spending.
            {:else}Recurring bills and income only: <a class="font-medium text-foreground underline underline-offset-4" href="#budget">set budgets</a> to include everyday spending.{/if}
          </p>
          {#if skipped}<p>{skipped}</p>{/if}
          {#if unlinked.length}
            <p>{unlinked.map((c) => c.name).join(", ")}: not in the forecast until {unlinked.length > 1 ? "each has" : "it has"} a statement. <a class="font-medium text-foreground underline underline-offset-4" href={statementHref}>Enter one</a>.</p>
          {/if}
          {#if unpaid.length}
            <p>{unpaid.map((c) => c.name).join(", ")}: not in the forecast until {unpaid.length > 1 ? "each has" : "it has"} a paying account. <a class="font-medium text-foreground underline underline-offset-4" href="#accounts/connections">Choose one</a>.</p>
          {/if}
          {#if fc.budget?.used.length}<p>Everyday purchases outside your budgets aren’t in the forecast.</p>{/if}
        </div>
      </div>
    </div>
  </Sheet.Content>
</Sheet.Root>
