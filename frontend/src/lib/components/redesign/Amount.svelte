<script lang="ts">
  import { fmt, fmt0, fmtSigned, fmtSigned0 } from "$lib/format";
  import { cn } from "$lib/utils";

  // An amount as the redesign shows it: the dollars at full strength and the cents lighter ("−$86" then ".42"). Money out
  // starts with a real minus; money in starts with "+" and, with `inTone`, takes the positive green. `signed` off shows the
  // plain figure for a balance or total, and `cents` off whole dollars.
  let { value, signed = true, cents = true, inTone = true, class: className }: {
    value: number; signed?: boolean; cents?: boolean; inTone?: boolean; class?: string;
  } = $props();
  const text = $derived(signed ? (cents ? fmtSigned(value) : fmtSigned0(value)) : (cents ? (value < 0 ? `−${fmt(-value)}` : fmt(value)) : (value < 0 ? `−${fmt0(-value)}` : fmt0(value))));
  const dot = $derived(text.lastIndexOf("."));
  const whole = $derived(dot < 0 ? text : text.slice(0, dot));
  const frac = $derived(dot < 0 ? "" : text.slice(dot));
  const money = $derived(inTone && signed && Math.round(value * 100) > 0);
</script>

<span class={cn("whitespace-nowrap tabular-nums", money && "text-positive", className)} data-money-in={money || undefined}>{whole}{#if frac}<span class="text-ink-3" data-cents>{frac}</span>{/if}</span>
