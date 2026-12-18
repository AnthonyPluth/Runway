<script lang="ts">
  import { app } from "$lib/app.svelte";
  import { comingUp } from "$lib/components/overview/comingUp";
  import EventsList from "$lib/components/overview/EventsList.svelte";
  import { DEFAULT_CUSHION, forecastStatus } from "$lib/components/overview/status";
  import CardHeader from "$lib/components/redesign/CardHeader.svelte";
  import type { Overview } from "$lib/types";
  import { CARD } from "./cards";

  // What's coming up next in the forecast (comingUp: its events and cards' annual fees): the first `limit` (4 on a phone, 5
  // on a computer), each as the phone's one-line row (late, rest, edited, the lowest point; an amount changed for that date
  // only), and a link to Recurring. With nothing scheduled, EventsList says where to add it.
  let { fc, limit, onchange }: { fc: Overview; limit: number; onchange: () => void } = $props();

  const coming = $derived(comingUp(fc));
  const status = $derived(forecastStatus(fc.low, app.state?.forecast_cushion ?? DEFAULT_CUSHION));
  // The biggest payment on the lowest day: the one that takes the balance there.
  const lowEvent = $derived(fc.low ? fc.events.filter((e) => e.date === fc.low!.date && e.amount < 0).sort((a, b) => a.amount - b.amount)[0] ?? null : null);
</script>

<section class={CARD} data-testid="coming-up">
  <CardHeader title="Coming up" link="Recurring" href="#recurring" />
  <div class="-mx-3"><EventsList events={coming} {limit} variant="phone" accounts={fc.accounts.length > 1} {lowEvent} lowTone={status} onchanged={onchange} /></div>
</section>
