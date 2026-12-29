<script lang="ts">
  import type { FailingKeys } from "$lib/api-types";
  import { KEYS_DOC } from "$lib/docs";
  import ProblemNote from "./ProblemNote.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import { helpCls, linkCls } from "./ui";

  // The services with nothing to set up here but a key, set outside Runway: home values, live prices and logos. Each has
  // a row only while its key is refused or it keeps failing, saying so and which variable the key is.
  let { failing }: { failing: FailingKeys } = $props();
  const logos = $derived([failing.logodev, failing.logodev_name]);
</script>

{#snippet setAs(keys: string[])}
  <p class={helpCls}>Its {keys.length === 1 ? "key is" : "keys are"} {#each keys as key, i (key)}{i ? " and " : ""}<code class="rounded bg-muted px-1 text-foreground">{key}</code>{/each}.
    <a class={linkCls} href={KEYS_DOC} target="_blank" rel="noopener">Where to get {keys.length === 1 ? "one" : "them"}</a></p>
{/snippet}

{#if failing.realie}
  <ServiceRow name="Home values" purpose="Realie · keeps each home’s value current" on warn>
    <ProblemNote text={failing.realie} />
    {@render setAs(["REALIE_API_KEY"])}
  </ServiceRow>
{/if}
{#if failing.finnhub}
  <ServiceRow name="Live stock prices" purpose="Finnhub · real-time trades on Investments" on warn>
    <ProblemNote text="Finnhub isn’t streaming prices; Yahoo’s are used meanwhile." detail={failing.finnhub} />
    {@render setAs(["FINNHUB_API_KEY"])}
  </ServiceRow>
{/if}
{#if failing.logodev || failing.logodev_name}
  <ServiceRow name="Merchant and bank logos" purpose="Logo.dev · logos for merchants Plaid has none for" on warn>
    <ProblemNote text={`Logo.dev lookups ${failing.logodev && failing.logodev_name ? "are" : `by ${failing.logodev ? "website" : "name"} are`} failing.`}
      detail={[failing.logodev && `By website: ${failing.logodev}`, failing.logodev_name && `By name: ${failing.logodev_name}`].filter(Boolean).join("\n")} />
    {#if logos.some((e) => e && /40[13]/.test(e))}
      <p class={helpCls}>Logo.dev refused the key. Check that it's the publishable one (<code>pk_…</code>), and in
        Logo.dev's dashboard that it isn't limited to particular websites: Runway asks from its server, not from a web page.
        {#if failing.logodev_name && !failing.logodev}Lookups by website work, so your plan may not include lookups by name.{/if}</p>
    {/if}
    {@render setAs(["LOGODEV_TOKEN", "LOGODEV_SECRET"])}
  </ServiceRow>
{/if}
