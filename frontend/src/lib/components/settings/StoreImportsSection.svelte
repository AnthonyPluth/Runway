<script lang="ts">
  import { hasStoresBridge } from "$lib/storesBridge";
  import CartaCard from "./CartaCard.svelte";
  import RetailCard from "./RetailCard.svelte";
  import StoresCard from "./StoresCard.svelte";

  // Settings → Accounts → Store imports: what Runway for iPhone has imported from each site. Carta's trouble shows on
  // that row too. In the iPhone app the Stores card (the app's own sign-ins and imports on this phone) comes first.
  let carta = $state(false);
  let cartaRead = $state(false);
</script>

{#if hasStoresBridge()}<StoresCard />{/if}
<RetailCard problem={carta} carta={cartaRead}>
  <CartaCard onproblem={(on) => (carta = on)} onread={(on) => (cartaRead = on)} />
</RetailCard>
