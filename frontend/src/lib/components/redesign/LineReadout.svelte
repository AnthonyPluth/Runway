<script lang="ts">
  import { nearestIndex, sideways } from "$lib/chart";
  import { fmt0 } from "$lib/format";
  import { cn } from "$lib/utils";

  // A line chart with a hover readout: a hairline and a small tag with the value under the pointer (a finger dragged sideways
  // does the same; dragging up or down still scrolls). The chart is one image to a screen reader, which hears where the line
  // starts and ends. `values` are evenly spaced; `format` turns one into text.
  let { values, label, format = fmt0, height = 130, class: className }: {
    values: number[]; label: string; format?: (v: number) => string; height?: number; class?: string;
  } = $props();
  const W = 1000;
  let box = $state<HTMLDivElement>();
  let at = $state<number | null>(null);
  const lo = $derived(Math.min(...values)), hi = $derived(Math.max(...values));
  const pad = $derived((hi - lo) * 0.12 || 1);
  const x = (i: number) => (i / Math.max(1, values.length - 1)) * W;
  const y = (v: number) => height - ((v - (lo - pad)) / (hi - lo + 2 * pad)) * height;
  const line = $derived(values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(""));
  const summary = $derived(values.length ? `${label}: from ${format(values[0])} to ${format(values[values.length - 1])}` : label);
  function move(clientX: number) {
    if (!box || !values.length) return;
    const r = box.getBoundingClientRect();
    at = nearestIndex(clientX, r.left, r.width, values.length);
  }
  // `at` can outlive a shorter series: only a live index reads out.
  const idx = $derived(at !== null && at < values.length ? at : null);
  const leftPct = $derived(idx === null ? 0 : (idx / Math.max(1, values.length - 1)) * 100);
  const gid = `lr-${Math.random().toString(36).slice(2, 8)}`;
</script>

<div bind:this={box} class={cn("relative", className)} role="presentation" use:sideways={move}
  onpointermove={(e) => move(e.clientX)} onpointerleave={() => (at = null)}>
  <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" class="block w-full overflow-visible" style:height={`${height}px`} role="img" aria-label={summary}>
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
      style:left={`clamp(2.5rem, ${leftPct}%, calc(100% - 2.5rem))`} data-readout>{format(values[idx])}</span>
  {/if}
</div>
