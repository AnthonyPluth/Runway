<script lang="ts">
  import { errMsg } from "$lib/act";
  import type { SavedKeys } from "$lib/api-types";
  import { apiCall } from "$lib/contract";
  import { Button } from "$lib/components/ui/button";
  import AiCard from "./AiCard.svelte";
  import FailingServices from "./FailingServices.svelte";
  import ReceiptsCard from "./ReceiptsCard.svelte";
  import SavedKeysCard from "./SavedKeysCard.svelte";
  import StoreImportsSection from "./StoreImportsSection.svelte";
  import StoreLookupCard from "./StoreLookupCard.svelte";

  // Settings → Services: the outside services Runway can use besides your banks, each a row that opens to its setup. All
  // of them are optional. Their keys are environment variables, set outside Runway, so one that isn't set up has no row;
  // above them are the keys still saved in Runway, while there are any.
  const heading = "text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground";
  let keys = $state<SavedKeys | null>(null);
  // When they can't be read, what was read before doesn't stay up as if it were current: this says so, with Retry.
  let keysError = $state("");
  const loadKeys = () => apiCall<"GET /api/settings/keys">("/api/settings/keys")
    .then((r) => { keys = r; keysError = ""; }, (err) => { keys = null; keysError = errMsg(err); });
  loadKeys();
</script>

{#if keysError}
  <p class="text-sm text-muted-foreground">Couldn’t check the services’ keys: {keysError}
    <Button variant="link" class="h-auto p-0" onclick={loadKeys}>Retry</Button></p>
{:else if keys && (keys.copies || keys.only_here.length)}
  <SavedKeysCard {keys} onremoved={loadKeys} />
{/if}
<section class="flex flex-col gap-3" aria-labelledby="connections-optional">
  <h2 id="connections-optional" class={heading}>Optional</h2>
  <StoreImportsSection />
  <AiCard />
  <ReceiptsCard />
  <StoreLookupCard />
  {#if keys}<FailingServices failing={keys.failing} />{/if}
</section>
