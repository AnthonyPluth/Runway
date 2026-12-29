<script lang="ts">
  import { act } from "$lib/act";
  import type { SavedKeys } from "$lib/api-types";
  import { apiCall } from "$lib/contract";
  import ConfirmButton from "$lib/components/ConfirmButton.svelte";
  import { MOVE_KEYS_DOC } from "$lib/docs";
  import { toast } from "svelte-sonner";
  import { linkCls } from "./ui";

  // The service keys Runway still has from when they were typed into Settings, while there are any: the ones a variable
  // also sets can go (only when asked to, here), and the ones saved nowhere else are named, for you to move. `onremoved`
  // reads what's left again.
  let { keys, onremoved }: { keys: SavedKeys; onremoved: () => void } = $props();
  let removing = $state(false);
  const list = new Intl.ListFormat("en-GB");   // "A, B and C"
  const one = $derived(keys.copies === 1);
  const oneHere = $derived(keys.only_here.length === 1);

  const remove = async () => { await act(async () => {
    const { removed } = await apiCall<"POST /api/settings/keys/remove">("/api/settings/keys/remove", { method: "POST" });
    toast.success(`Removed ${removed} ${removed === 1 ? "copy" : "copies"}.`);
    onremoved();
  }, { busy: (on) => (removing = on) }); };
</script>

<section class="flex flex-col gap-3 rounded-xl border bg-card p-4 text-card-foreground shadow-sm" aria-labelledby="saved-keys">
  <h2 id="saved-keys" class="font-medium">Keys still saved in Runway</h2>
  {#if keys.copies}
    <div class="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:justify-between">
      <p class="text-sm text-muted-foreground"><b class="font-medium text-foreground">{keys.copies} {one ? "is" : "are"} also set outside Runway,</b>
        so {one ? "this copy isn’t" : "these copies aren’t"} used.
        {#if keys.different}{keys.different === 1 ? "1 is different from the one" : `${keys.different} are different from the ones`} set outside.{/if}</p>
      <ConfirmButton variant="outline" size="default" class="shrink-0" confirm={`Remove ${keys.copies}?`} disabled={removing} onconfirm={remove}>Remove copies</ConfirmButton>
    </div>
  {/if}
  {#if keys.only_here.length}
    <p class={["text-sm text-muted-foreground", keys.copies > 0 && "border-t pt-3"]}><b class="font-medium text-foreground">{keys.only_here.length} {oneHere ? "is" : "are"} only here:</b>
      {list.format(keys.only_here)}. Runway still uses {oneHere ? "it" : "them"}.
      <a class={linkCls} href={MOVE_KEYS_DOC} target="_blank" rel="noopener">How to move {oneHere ? "it" : "them"}</a></p>
  {/if}
</section>
