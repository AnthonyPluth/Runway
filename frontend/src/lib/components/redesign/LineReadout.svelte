<script lang="ts">
  import { nearestIndex, sideways } from "$lib/chart";
  import { fmt0 } from "$lib/format";
  import { cn } from "$lib/utils";

  // A line chart with a hover readout: a hairline and a small tag with the value under the pointer (a finger dragged sideways
  // does the same; dragging up or down still scrolls). To the keyboard and a screen reader it is a slider: it is named by
  // where the line starts and ends, the arrow keys step a point (a tenth of the line with Shift), Home and End go to the
  // ends, Escape puts the readout away, and each step is read out. `values` are evenly spaced; `format` turns one into
  // text; `points`, when given, names each value's point (a date) in full for what's read out; `tags` is the same in a shorter
  // form for the tag beside the value (it falls back to `points`).
  let { values, label, format = fmt0, points, tags, height = 130, class: className }: {
    values: number[]; label: string; format?: (v: number) => string; points?: string[]; tags?: string[]; height?: number; class?: string;
  } = $props();
  const W = 1000;
  let box = $state<HTMLDivElement>();
  let at = $state<number | null>(null);
  const lo = $derived(Math.min(...values)), hi = $derived(Math.max(...values));
  const pad = $derived((hi - lo) * 0.12 || 1);
  const x = (i: number) => (i / Math.max(1, values.length - 1)) * W;
  const y = (v: number) => height - ((v - (lo - pad)) / (hi - lo + 2 * pad)) * height;
  const line = $derived(values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(""));
  const n = $derived(values.length);
  const tagAt = (i: number) => tags?.[i] ?? points?.[i];
  const on = (i: number) => (points?.[i] ? ` on ${points[i]}` : "");
  const summary = $derived(n ? `${label}: from ${format(values[0])}${on(0)} to ${format(values[n - 1])}${on(n - 1)}` : label);
  const spoken = (i: number) => (points?.[i] ? `${points[i]}: ${format(values[i])}` : format(values[i]));
  function move(clientX: number) {
    if (!box || !values.length) return;
    const r = box.getBoundingClientRect();
    at = nearestIndex(clientX, r.left, r.width, values.length);
  }
  // `at` can outlive a shorter series: only a live index reads out.
  const idx = $derived(at !== null && at < values.length ? at : null);
  function key(e: KeyboardEvent) {
    if (e.key === "Escape") { at = null; return; }
    if (!n) return;
    const from = idx ?? n - 1, big = Math.max(1, Math.round(n / 10));
    const to = e.key === "ArrowLeft" || e.key === "ArrowDown" ? from - (e.shiftKey ? big : 1)
      : e.key === "ArrowRight" || e.key === "ArrowUp" ? from + (e.shiftKey ? big : 1)
      : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : null;
    if (to === null) return;
    e.preventDefault();
    at = Math.max(0, Math.min(n - 1, to));
  }
  const leftPct = $derived(idx === null ? 0 : (idx / Math.max(1, values.length - 1)) * 100);
  const gid = `lr-${Math.random().toString(36).slice(2, 8)}`;
</script>

<div bind:this={box} class={cn("relative", className)} role="presentation" use:sideways={move}
  onpointermove={(e) => move(e.clientX)} onpointerleave={() => (at = null)}>
  <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" class="block w-full overflow-visible rounded-md outline-none focus-visible:ring-2 focus-visible:ring-link" style:height={`${height}px`}
    role={n ? "slider" : "img"} tabindex={n ? 0 : undefined} aria-label={summary} aria-valuemin={n ? 0 : undefined} aria-valuemax={n ? n - 1 : undefined}
    aria-valuenow={n ? (idx ?? n - 1) : undefined} aria-valuetext={n ? spoken(idx ?? n - 1) : undefined} onkeydown={key} onblur={() => (at = null)}>
    <defs><linearGradient id={gid} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--primary)" stop-opacity=".22" /><stop offset="1" stop-color="var(--primary)" stop-opacity="0" /></linearGradient></defs>
    <path d={`M0 ${height * 0.33}H${W}M0 ${height * 0.66}H${W}`} stroke="rgb(255 255 255 / 6%)" vector-effect="non-scaling-stroke" />
    {#if values.length}
      <path d={`${line}V${height}H0Z`} fill={`url(#${gid})`} />
      <path d={line} fill="none" stroke="var(--primary)" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
    {/if}
    {#if idx !== null}<line x1={x(idx)} x2={x(idx)} y1="0" y2={height} stroke="rgb(255 255 255 / 35%)" vector-effect="non-scaling-stroke" data-crosshair />{/if}
  </svg>
  {#if idx !== null}
    <span class="pointer-events-none absolute -top-1.5 z-10 -translate-x-1/2 rounded-lg bg-popover px-2 py-1 text-xs leading-4 whitespace-nowrap text-ink"
      style:left={`clamp(${tagAt(idx) ? 4 : 2.5}rem, ${leftPct}%, calc(100% - ${tagAt(idx) ? 4 : 2.5}rem))`} data-readout>{#if tagAt(idx)}<span class="text-ink-3" data-readout-date>{tagAt(idx)}</span>{" "}{/if}{format(values[idx])}</span>
  {/if}
</div>
