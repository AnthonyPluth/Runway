<script lang="ts">
  import { currentPage, pageTitle } from "$lib/nav.svelte";
  import { closeDetail, detailId } from "$lib/components/transactions/detail.svelte";
  import { cn } from "$lib/utils";
  import CreditCard from "@lucide/svelte/icons/credit-card";
  import Plus from "@lucide/svelte/icons/plus";
  import Search from "@lucide/svelte/icons/search";
  import AttentionButton from "./AttentionButton.svelte";
  import { openSheet } from "./shell.svelte";

  // The top bar on a computer (the phone has PhoneHeader): the page's title, Search, what needs you, Which card? and Add.
  // There's no search across the app yet, so Search is Transactions' own: it goes there and puts you in its search field.
  const title = $derived(pageTitle());
  const ring = "outline-none focus-visible:ring-2 focus-visible:ring-link";
  const button = cn("inline-flex h-10 shrink-0 cursor-pointer items-center gap-1.5 rounded-[10px] px-3.5 text-sm font-medium", ring);

  // Under 1200 px a transaction's details are a page in the list's place, hiding its search field: Search closes them first.
  const narrow = typeof matchMedia === "function" ? matchMedia("(max-width: 1199px)") : null;

  /** Focus Transactions' search field, once its page has drawn it (and, `closing`, once the details have closed). */
  function focusSearch(closing: boolean, tries = 60): void {
    const field = closing && detailId() ? null : document.querySelector<HTMLInputElement>("main input[type=search][aria-label='Search transactions']");
    if (field) field.focus();
    else if (tries) setTimeout(() => focusSearch(closing, tries - 1), 50);
  }
  function search() {
    const closing = currentPage() === "transactions" && !!detailId() && !!narrow?.matches;
    if (currentPage() !== "transactions") location.hash = "#transactions";
    else if (closing) closeDetail();
    focusSearch(closing);
  }
</script>

<header class="sticky top-0 z-30 hidden h-[60px] shrink-0 items-center gap-2.5 border-b border-border bg-background px-6 desktop:flex">
  <p class="mr-auto min-w-0 truncate text-[20px] font-semibold tracking-[-0.01em] text-ink" data-testid="page-title">{title}</p>
  <button type="button" onclick={search} aria-label="Search transactions"
    class={cn("flex h-[38px] w-[260px] shrink cursor-text items-center gap-2 rounded-[10px] bg-card px-3 text-sm text-ink-3 rail:w-40", ring)}>
    <Search class="size-4 shrink-0" aria-hidden="true" />Search
  </button>
  <AttentionButton />
  <button type="button" aria-haspopup="dialog" onclick={(e) => openSheet("which", e.currentTarget)} class={cn(button, "bg-link/16 text-link")}>
    <CreditCard class="size-4" aria-hidden="true" />Which card?
  </button>
  <button type="button" aria-haspopup="dialog" onclick={(e) => openSheet("add", e.currentTarget)} class={cn(button, "bg-primary text-primary-foreground")}>
    <Plus class="size-4" aria-hidden="true" />Add
  </button>
</header>
