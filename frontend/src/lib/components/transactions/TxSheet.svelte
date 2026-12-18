<script lang="ts">
  import * as Sheet from "$lib/components/ui/sheet";
  import type { Account } from "$lib/types";
  import TxAdd from "./TxAdd.svelte";

  // A new transaction to add: a bottom sheet on a phone, a panel on the right on a wider screen. (An existing one's
  // details are TxPanel, which has an address of its own.)
  let { open = $bindable(false), accounts, account = "", onchanged }: {
    open?: boolean; accounts: Account[]; account?: string; onchanged: () => void;
  } = $props();
</script>

<Sheet.Root bind:open>
  <Sheet.Content>
    {#if open}
      <TxAdd {accounts} {account} {onchanged} onclose={() => (open = false)} />
    {/if}
  </Sheet.Content>
</Sheet.Root>
