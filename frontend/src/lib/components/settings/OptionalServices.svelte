<script lang="ts">
  import AiCard from "./AiCard.svelte";
  import FinnhubCard from "./FinnhubCard.svelte";
  import HomeValuesCard from "./HomeValuesCard.svelte";
  import LogoDevCard from "./LogoDevCard.svelte";
  import ReceiptsCard from "./ReceiptsCard.svelte";
  import StoreImportsSection from "./StoreImportsSection.svelte";
  import StoreLookupCard from "./StoreLookupCard.svelte";

  // Settings → Services: the outside services Runway can use besides your banks, each a row that opens to
  // its setup. All of them are optional.
  const heading = "text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground";
</script>

<section class="flex flex-col gap-3" aria-labelledby="connections-optional">
  <h2 id="connections-optional" class={heading}>Optional</h2>
  <StoreImportsSection />
  <AiCard />
  <ReceiptsCard />
  <StoreLookupCard />
  <HomeValuesCard />
  <FinnhubCard />
  <LogoDevCard />
</section>
