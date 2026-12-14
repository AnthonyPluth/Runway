<script lang="ts">
  import { cn } from "$lib/utils";
  import { fmt, fmtSigned } from "$lib/format";

  // An amount you can click to change. `save` gets the new (positive) number; the caller decides the sign. A dotted
  // underline says it can be changed, since a phone has no hover to show it.
  // `split` (the phone Overview's rows) writes the cents muted, or in the amount's own green for money in.
  let { amount, label, title, signed = false, split = false, class: className, save }: {
    amount: number; label: string; title: string; signed?: boolean; split?: boolean; class?: string; save: (value: number) => Promise<void>;
  } = $props();
  const text = $derived(signed ? fmtSigned(amount) : fmt(amount));
  const dot = $derived(text.lastIndexOf("."));

  let editing = $state(false);
  // A number input bound to `value` reads as null (not "") once it has been emptied.
  let value = $state<string | number | null>("");
  let done = false;

  function start() { value = Math.abs(amount).toFixed(2); done = false; editing = true; }
  async function finish(keep: boolean) {
    if (done) return;
    done = true;
    if (keep && value != null && value !== "" && Number(value) !== Math.abs(amount)) await save(Math.abs(Number(value)));
    editing = false;
  }
  function focus(el: HTMLInputElement) { el.focus(); el.select(); }
</script>

{#if editing}
  <input type="number" step="0.01" min="0" aria-label={label} bind:value use:focus data-editor
    class="h-8 w-28 rounded-md border border-input bg-transparent px-2 text-right text-sm tabular-nums shadow-xs outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
    onkeydown={(e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); }}
    onblur={() => finish(true)} />
{:else}
  <button type="button" {title} onclick={start}
    class={cn("cursor-pointer rounded-md px-1 py-0.5 tabular-nums underline decoration-muted-foreground/60 decoration-dotted underline-offset-4 hover:bg-muted", signed && amount > 0 && "font-semibold text-good", className)}>
    {#if split && dot > 0}{text.slice(0, dot)}<span class={amount > 0 && signed ? "" : "text-muted-foreground"}>{text.slice(dot)}</span>{:else}{text}{/if}
  </button>
{/if}
