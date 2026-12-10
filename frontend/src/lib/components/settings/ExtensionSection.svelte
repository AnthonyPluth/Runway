<script lang="ts">
  import { hasStoresBridge } from "$lib/storesBridge";
  import CartaCard from "./CartaCard.svelte";
  import RetailCard from "./RetailCard.svelte";
  import StoresCard from "./StoresCard.svelte";

  // Settings → Connections → Browser extension: installing it once, then what it has imported from each site. Carta's
  // trouble shows on the extension's row too. In the iPhone app the Stores card (the app's own imports) comes first.
  let carta = $state(false);
</script>

{#if hasStoresBridge()}<StoresCard />{/if}
<RetailCard problem={carta}>
  <CartaCard onproblem={(on) => (carta = on)} />
</RetailCard>
