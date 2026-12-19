<script lang="ts">
  import { Button } from "$lib/components/ui/button";
  import { barWidth, fmt0, fmtDate } from "$lib/format";
  import { cn } from "$lib/utils";
  import Chip from "./Chip.svelte";
  import { BANK_STATUS_LABEL, BANK_STATE_TONE, BANK_TYPE_LABEL, bankLeft, eligibilityText, fullDate, spendProgress, urgency } from "./churning";
  import type { BankBonus, Churning } from "./types";

  // Bank account bonuses, one row each: the bank, the bonus and where its requirements stand, and its key dates.
  let { bonuses, d, showOwner, onedit }: { bonuses: BankBonus[]; d: Churning; showOwner: boolean; onedit: (b: BankBonus) => void } = $props();
  const cols = "lg:grid lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1.8fr)_minmax(0,1.3fr)_auto] lg:items-center lg:gap-4";
</script>

<div class={cn("hidden border-b border-border pb-2 text-xs text-ink-3", cols)} aria-hidden="true">
  <span>Account</span><span>Requirements</span><span>Dates</span><span></span>
</div>
<ul class="divide-y divide-border">
  {#each bonuses as b (b.id)}
    {@const left = bankLeft(b)}
    {@const p = b.progress}
    {@const dd = spendProgress(p.dd_total, b.dd_total)}
    {@const done = b.state === "received" || b.state === "closed"}
    {@const due = b.state === "active" ? urgency(b.due, d.today) : null}
    <li class={cn("relative flex flex-col gap-2 py-3", cols, done && "opacity-80")}>
      <div class="min-w-0 max-lg:pr-12">
        <div class="flex flex-wrap items-center gap-1.5 text-[15px] leading-5 text-ink">
          <span>{b.bank} {BANK_TYPE_LABEL[b.account_type].toLowerCase()}</span>
          <span class="tabular-nums">{fmt0(b.received_amount ?? b.bonus)}</span>
          {#if b.state === "received"}<Chip tone={BANK_STATE_TONE.received}>Received {fmtDate(b.received_on!, { month: "short", year: "numeric" })}</Chip>
          {:else if b.state === "met"}<Chip tone={BANK_STATE_TONE.met}>{BANK_STATUS_LABEL.pending}</Chip>
          {:else if b.state === "missed"}<Chip tone={BANK_STATE_TONE.missed}>Missed</Chip>
          {:else if b.state === "closed"}<Chip tone={BANK_STATE_TONE.closed}>Closed</Chip>{/if}
        </div>
        <div class="text-xs text-ink-2">{showOwner ? `${b.owner} · ` : ""}opened {fullDate(b.opened_on, d.today)}{b.monthly_fee ? ` · ${fmt0(b.monthly_fee)}/month fee${b.fee_waiver ? `, waived by ${b.fee_waiver}` : ""}` : ""}</div>
      </div>
      <div class={cn("min-w-0 text-sm", done && "max-lg:hidden")}>
        {#if b.state === "active" || b.state === "missed"}
          {#if b.dd_total}
            <div class="flex items-baseline justify-between gap-2 text-xs">
              <span class="text-ink">Direct deposits</span>
              <span class="text-ink-2 tabular-nums">{fmt0(p.dd_total)} of {fmt0(b.dd_total)}{b.dd_count && p.dd_count != null ? ` · ${p.dd_count} of ${b.dd_count}` : ""}</span>
            </div>
            <div class="mt-1 h-1.5 overflow-hidden rounded-full bg-card-2" role="progressbar" aria-label={`Direct deposits toward the ${b.bank} bonus`}
              aria-valuemin={0} aria-valuemax={b.dd_total} aria-valuenow={p.dd_total}>
              <div class={cn("h-full rounded-full", due?.tone === "bad" || due?.tone === "warn" ? "bg-warning" : "bg-primary")} style:width={barWidth(dd.share)}></div>
            </div>
          {/if}
          <div class="mt-1 text-xs text-ink-2">
            {left.length ? left.join(" · ") : "Tracked requirements met"}{b.other_reqs ? ` · ${b.other_reqs}` : ""}
            {#if b.min_balance && p.balance != null && p.balance_ok} · balance {fmt0(p.balance)} ✓{/if}
            {#if p.source === "manual"} · progress you entered{/if}
          </div>
        {:else if b.state === "met"}<span class="text-xs">Waiting for {fmt0(b.bonus)} to post{b.expected_on ? `, by ${fullDate(b.expected_on, d.today)}` : ""}</span>
        {:else}<span class="text-xs">—</span>{/if}
      </div>
      <div class="text-xs leading-relaxed">
        {#if due}<div title={due.label}>Due <span class={cn(due.tone === "muted" ? "text-ink" : [due.cls, "font-medium"])}>{fullDate(b.due, d.today)}</span></div>{/if}
        {#if b.safe_close_on}<div>Safe to close <span class="text-ink">{fullDate(b.safe_close_on, d.today)}</span></div>{/if}
        {#if b.state !== "active" && b.state !== "met"}<div title={b.eligibility.why}>Bonus again: <span class={cn("text-ink")}>{eligibilityText(b.eligibility, d.today)}</span></div>{/if}
      </div>
      <div class="max-lg:absolute max-lg:top-2 max-lg:right-0 lg:text-right"><Button variant="link" size="sm" class="h-auto px-0" onclick={() => onedit(b)} aria-label={`Edit ${b.bank}`}>Edit</Button></div>
    </li>
  {/each}
</ul>
