<script lang="ts">
  import { app } from "$lib/app.svelte";
  import CategorySelect from "$lib/components/CategorySelect.svelte";
  import OrderDetail from "$lib/components/orders/OrderDetail.svelte";
  import { receiptLabel, receiptTitle } from "$lib/components/orders/retail";
  import { Button } from "$lib/components/ui/button";
  import { fmt, fmtDate, fmtSigned } from "$lib/format";
  import { categories } from "$lib/categories.svelte";
  import { cn } from "$lib/utils";
  import { viewport } from "$lib/phone.svelte";
  import ArrowLeftRight from "@lucide/svelte/icons/arrow-left-right";
  import SplitIcon from "@lucide/svelte/icons/split";
  import type { RecurringItem } from "$lib/components/recurring/types";
  import RecurringPicker from "./RecurringPicker.svelte";
  import LogoPicker from "./LogoPicker.svelte";
  import { txLogo } from "./logo";
  import Logo from "$lib/components/Logo.svelte";
  import SplitEditor from "./SplitEditor.svelte";
  import type { Tx } from "./types";
  import { openOrders } from "./expanded.svelte";
  import Receipt from "@lucide/svelte/icons/receipt";
  import Repeat from "@lucide/svelte/icons/repeat";
  import Check from "@lucide/svelte/icons/check";
  import TxDelete from "./TxDelete.svelte";
  import { setByLabel } from "./sources";

  // One transaction, in one quiet style at every width: a rounded tile with the merchant's logo (or its letter), the
  // merchant's name over one muted line of plain text, "Dec 8 · Checking · Household" (date · account · category), and
  // the amount, with "Needs review" under it when it's waiting. No emoji, no bank badge, no chevron. The whole row opens
  // the details (`onopen`: their page on a phone, the panel beside the list on a computer, where it can be edited; `current`
  // while they're this row's, which is then lit) from the merchant's name; the category in the muted line is
  // a button that opens the picker and saves as soon as you pick, the repeat icon after it links it to a recurring item, and
  // under the row open the split editor and (from its receipt icon, after the category) the store order or emailed receipt
  // it was matched to.
  // Pending reads "Pending" first in the muted line (and its amount is dimmed); a transfer between your own accounts has a
  // small ⇄ before its category; a split one says "Split · 3 parts" where the category would be.
  // `family`: under a category filter, that category and its subcategories. A split transaction then shows only its part
  // in them (`t.match`): that amount, a picker that changes only that part, and a receipt of just those items.
  // `oneAccount`: the list is filtered to one account, so the row leaves it out (the details still name it).
  // `onaccept`: keep the category it has and take it out of Review (a row waiting for review that has one gets a ✓ for
  // it). `focused`: the row the keyboard is on in Review (j/k), ringed. `today`: the host's day, for whether the date needs
  // its year. `dated` off: the list says the day above the row (TxTable's day headings), so the row leaves it out.
  // In Select mode (`selecting`, phones) a tap anywhere on the row ticks it.
  let { t, review, selected, selecting, recurring, family, oneAccount = false, focused = false, current = false, today = "", dated = true, onselect, onsave, onaccept, onchanged, onopen }: {
    t: Tx; review: boolean; selected: boolean; selecting: boolean; recurring: RecurringItem[]; family?: string[]; oneAccount?: boolean;
    focused?: boolean; current?: boolean; dated?: boolean;
    today?: string;
    onselect: (e: MouseEvent, checked: boolean) => void;
    /** Saves the category; false when it couldn't be (the picker then shows the saved one again). */
    onsave: (category: string) => Promise<boolean | void>;
    onaccept?: () => void;
    onchanged: () => void;
    onopen?: () => void;
  } = $props();

  let saving = $state(false);
  let picking = $state(false);
  let splitting = $state(false);
  let splitFrom = $state<HTMLElement | null>(null);   // what opened the split editor: focus goes back there when it closes
  function openSplit(e: MouseEvent) { splitFrom = e.currentTarget as HTMLElement; splitting = true; }
  const showOrder = $derived(openOrders.has(t.id));
  function toggleOrder() { if (showOrder) openOrders.delete(t.id); else openOrders.add(t.id); }

  const suggestion = $derived(!!t.needs_review && !!t.category && t.category_source === "ai");
  // Waiting for review with a category already (the AI's, a rule's, or what it was last time): one click keeps it.
  const acceptable = $derived(!!t.needs_review && !!t.category && !t.is_split && !t.match && !!onaccept);
  const acceptTitle = $derived(`Accept ${t.category}${t.category_source && t.category_source !== "manual" ? ` · set ${setByLabel(t.category_source, t.retail?.retailer)}` : ""}${suggestion && t.confidence != null ? ` (${Math.round(t.confidence * 100)}%)` : ""}`);
  const linked = $derived((t.recurring_id ?? 0) > 0);
  const split = $derived(!!t.is_split && !!t.splits?.length);
  const part = $derived(split && t.match ? t.match : null);
  // A transfer between your own accounts (a card payment, say), not what's marked Ignore: a small ⇄ before the category.
  const transfer = $derived(!!t.category && t.category !== "Ignore" &&
    !!categories.list.find((c) => c.name === t.category && c.is_transfer && c.top !== "Ignore"));
  const name = $derived(t.payee || t.description || "");
  // What the category pickers show: the saved category, or the one just picked while it saves (and the saved one again
  // if that fails).
  let picked = $derived(t.category ?? "");
  let pickedPart = $derived(part?.categories.length === 1 ? part.categories[0] : "");
  // "Dec 8", with the year when it isn't this year's.
  const when = $derived.by(() => {
    const day = t.posted.slice(0, 10), year = (today || new Date().toISOString()).slice(0, 4);
    return fmtDate(day, day.startsWith(year) ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
  });
  const amount = $derived(part?.amount ?? t.amount);
  // A card's payment has no merchant: it wears its card's bank's logo, or that bank's letter (txLogo).
  const shown = $derived(txLogo(t, app.state?.brands));
  const logo = $derived(shown.src);
  const initial = $derived(shown.bank?.initial || ((t.payee || t.description || "?").replace(/^[^A-Za-z0-9]+/, "")[0] || "?").toUpperCase());
  // Shown on hover (and always on touch screens, which can't hover, and while the row has focus).
  const onHover = "hoverable:opacity-0 hoverable:group-hover:opacity-100 hoverable:group-focus-within:opacity-100";
  // Shown on hover only: a touch screen leaves them out (fewer icons on a phone), and has them in the details instead.
  const hoverOnly = "hoverable:opacity-0 hoverable:group-hover:opacity-100 hoverable:group-focus-within:opacity-100 [@media(hover:none)]:hidden";

  // Select mode: a tap anywhere on the row ticks it (the checkbox handles its own), and does nothing else.
  function tapToSelect(e: MouseEvent) {
    if (!selecting || (e.target as Element).closest("[data-select]")) return;
    e.preventDefault(); e.stopPropagation();
    onselect(e, !selected);
  }

  async function save(category: string) {
    if (!category) return;
    saving = true;
    try {
      if ((await onsave(category)) === false) { picked = t.category ?? ""; pickedPart = part?.categories.length === 1 ? part.categories[0] : ""; }
    } finally { saving = false; }
  }
</script>


<!-- The merchant's name is a button stretched over the whole row (its ::after), so the row opens the details; everything else
     that can be pressed sits above it (z-[1]). -->
{#snippet sep()}<span aria-hidden="true" class="shrink-0 px-1">·</span>{/snippet}
{#snippet catText(text: string)}{#if !text}<span class="truncate text-warning">Choose category</span>{:else}<span class="truncate" title={categories.list.find((c) => c.name === text)?.path?.join(" > ") || undefined}>{text}</span>{/if}{/snippet}
<div role="listitem" data-tx={t.id} data-focused={focused || undefined} onclickcapture={tapToSelect} class={cn("group",
  selected ? "bg-primary/15" : current ? "bg-white/[0.05]" : "hover:bg-white/[0.03]", selecting && "cursor-pointer select-none", focused && "relative z-[1] rounded-md ring-2 ring-ring ring-inset")}>
  <!-- `relative`: the name's stretched overlay covers this line only, never an editor or receipt open below it. -->
  <div class="relative flex min-h-[4.5rem] items-center gap-3 py-2.5 pr-4 pl-4">
    <!-- On a phone (Select mode) a 20px box with padding round it; the whole row ticks it too. -->
    <label data-select class={cn("relative z-[1] flex shrink-0 items-center self-center", !selecting && "max-md:hidden",
      selecting && "max-md:-my-3 max-md:-ml-3 max-md:-mr-3 max-md:p-3",
      !selecting && !selected && "hoverable:md:opacity-0 hoverable:md:group-hover:opacity-100 hoverable:md:group-focus-within:opacity-100")}>
      <input type="checkbox" class="size-4 cursor-pointer accent-primary max-md:size-5" aria-label={`Select ${name}`} checked={selected}
        onclick={(e) => onselect(e, e.currentTarget.checked)} />
    </label>

    <!-- The tile: the merchant's logo as its brand draws it (Runway asks Logo.dev for its dark-background version, so a dark
         mark doesn't vanish on the dark page), or its letter. Click it to choose another logo. -->
    <div class="relative z-[1] shrink-0">
      <LogoPicker name={t.payee || t.description || ""} {onchanged}>
        {#if logo}
          <Logo src={logo} size={44} class="rounded-xl" />
        {:else}
          <span class="flex size-11 items-center justify-center rounded-xl bg-muted text-base font-semibold text-muted-foreground" aria-hidden="true">{initial}</span>
        {/if}
      </LogoPicker>
    </div>

    <div class="min-w-0 flex-1">
      <div class="flex min-w-0 items-center gap-1.5">
        <button type="button" class="-my-3 min-w-[6ch] cursor-pointer truncate py-3 text-left font-semibold after:absolute after:inset-0 after:content-[''] hover:underline hover:underline-offset-4 focus-visible:rounded-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          title={name} data-open aria-current={current || undefined} onclick={() => onopen?.()}>{name}</button>
      </div>
      <!-- One muted line of plain text: date · account · category (and Pending first when it is). The category is the one
           button in it. -->
      <div class="flex min-w-0 items-center text-sm text-muted-foreground">
        {#if t.pending}<span>Pending</span>{#if dated || (!oneAccount && t.account_name)}{@render sep()}{/if}{/if}
        {#if dated}<span class="shrink-0">{when}</span>{/if}
        {#if !oneAccount && t.account_name}{#if dated}{@render sep()}{/if}<span class="min-w-0 shrink-[4] truncate" title={t.account_name}><span class="sr-only">Account: </span>{t.account_name}</span>{/if}
        {#if dated || t.pending || (!oneAccount && t.account_name)}{@render sep()}{/if}
        {#if part}
          <!-- Only the part in the filter's category: picking another changes just that part. -->
          <CategorySelect bind:value={pickedPart} disabled={saving} label={`Category for the ${part.categories.join(", ")} part of ${name}`} onchange={save}
            class={cn("relative z-[1] inline-flex min-w-0 shrink cursor-pointer rounded text-left hover:text-foreground hover:underline hover:underline-offset-4 focus-visible:ring-2 focus-visible:ring-ring h-6 phone:h-11 phone:min-w-11 -my-2 phone:-my-3.5", saving && "opacity-60")}>
            {@render catText(pickedPart || part.categories.join(", "))}
          </CategorySelect>
          <Button variant="link" size="sm" class="relative z-[1] ml-1 h-auto shrink-0 px-1 text-sm text-muted-foreground" title="Edit the whole split" data-split onclick={(e) => openSplit(e)}>split</Button>
        {:else if split}
          <button type="button" class="relative z-[1] inline-flex min-w-0 cursor-pointer items-center gap-1 rounded text-left hover:text-foreground h-6 phone:h-11 phone:min-w-11 -my-2 phone:-my-3.5" data-split
            title={(t.splits ?? []).map((s) => `${s.category} ${fmt(Math.abs(s.amount))}`).join(", ")} onclick={(e) => openSplit(e)}>
            <SplitIcon class="size-3.5 shrink-0" aria-hidden="true" /><span class="truncate">Split · {(t.splits ?? []).length} parts</span></button>
        {:else}
          <!-- The category's name, as text, opens the picker. Picking the one it has keeps it (and takes it out of Review). -->
          <CategorySelect bind:value={picked} disabled={saving} label={`Category for ${name}${transfer ? ", a transfer" : ""}`} repick={!!t.needs_review} onchange={save}
            class={cn("relative z-[1] inline-flex min-w-0 shrink cursor-pointer items-center gap-1 rounded text-left hover:text-foreground hover:underline hover:underline-offset-4 focus-visible:ring-2 focus-visible:ring-ring h-6 phone:h-11 phone:min-w-11 -my-2 phone:-my-3.5", saving && "opacity-60")}>
            {#if transfer}<ArrowLeftRight class="size-3.5 shrink-0" aria-label="Transfer" />{/if}{@render catText(picked)}
          </CategorySelect>
        {/if}
        {#if suggestion}{@render sep()}<span class="shrink-0" title="AI confidence">{Math.round((t.confidence || 0) * 100)}%</span>{/if}
        <!-- The receipt glyph, after the category: it opens the store order or emailed receipt the charge was matched to. -->
        {#if t.retail}
          <button type="button" aria-expanded={showOrder} aria-controls={`order-${t.id}`} aria-label={receiptLabel(t.retail, name)} onclick={toggleOrder}
            title={receiptTitle(t.retail, showOrder)}
            class={cn("relative z-[2] ml-1 -my-2 inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-md transition-colors phone:-my-3.5 phone:-mr-2.5 phone:ml-0 phone:size-11",
              showOrder ? "bg-primary/18 text-primary" : "text-ink-3 hover:text-foreground")}>
            <Receipt class="size-3.5 shrink-0" aria-hidden="true" /></button>
        {/if}
        <!-- The repeat icon links it to a recurring item (lit when it is); beside the receipt's, not above the category, so
             their phone-sized targets don't overlap. On a phone only a linked one shows it (the details link one). -->
        {#if picking}
          <span class="relative z-[1] ml-1 inline-flex min-w-0"><RecurringPicker {t} items={recurring} onclose={() => (picking = false)} {onchanged} /></span>
        {:else}
          <button type="button" onclick={() => (picking = true)}
            title={linked ? `Recurring: ${t.recurring_name} (click to change)` : "Link to a recurring item"}
            aria-label={linked ? `Recurring: ${t.recurring_name} (click to change)` : "Link to a recurring item"}
            class={cn("relative z-[1] ml-1 -my-2 inline-flex size-6 shrink-0 cursor-pointer items-center justify-center rounded text-muted-foreground hover:text-foreground phone:-my-3.5 phone:size-11",
              linked ? "text-primary" : cn(hoverOnly, "phone:hidden"))}>
            <Repeat class="size-3.5" aria-hidden="true" />
          </button>
        {/if}
      </div>
    </div>

    <div class="flex shrink-0 items-center gap-1 lg:gap-2">
      {#if !split}
        <Button variant="link" size="sm" class={cn("relative z-[1] h-auto shrink-0 px-1 text-xs text-muted-foreground max-lg:hidden", onHover)}
          title="Spread this across several categories" data-split onclick={(e) => openSplit(e)}>Split</Button>
      {/if}
      <!-- Not on a phone: Delete transaction is in the details sheet there. -->
      {#if !viewport.phone}<span class={cn("relative z-[1]", onHover)}><TxDelete {t} compact {onchanged} /></span>{/if}
      <div class="text-right whitespace-nowrap tabular-nums">
        <span class="sr-only">Amount:</span>
        <div class={cn("font-semibold", amount > 0 && "text-good", t.pending && "opacity-70")}>{fmtSigned(amount)}</div>
        {#if part}<span class="block text-[11px] leading-tight font-normal text-muted-foreground" title="The whole transaction">of {fmt(Math.abs(t.amount))}</span>{/if}
        {#if !review && t.needs_review}<span class="block text-xs leading-tight text-muted-foreground">Needs review</span>{/if}
      </div>
      {#if acceptable}
        <button type="button" data-accept class="relative z-[1] -mr-2 flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full text-primary hover:bg-primary/15 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-50 phone:size-11"
          aria-label={`Accept ${t.category} for ${name}`} title={acceptTitle} disabled={saving} onclick={() => onaccept?.()}><Check class="size-5" aria-hidden="true" /></button>
      {/if}
    </div>
  </div>

  {#if splitting}
    <div class="px-4 pb-3"><SplitEditor {t} returnFocus={splitFrom} onclose={() => (splitting = false)} onsaved={() => { splitting = false; onchanged(); }} /></div>
  {/if}
  {#if showOrder && t.retail}
    <div id={`order-${t.id}`} class="px-4 pb-3 md:pl-[6.25rem]"><OrderDetail orderId={t.retail.order_id} family={part ? family : undefined} onchange={onchanged} /></div>
  {/if}
</div>
