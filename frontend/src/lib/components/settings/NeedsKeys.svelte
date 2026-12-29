<script lang="ts">
  import { KEYS_DOC } from "$lib/docs";
  import { helpCls, linkCls } from "./ui";

  // What a service still needs: the environment variables its keys are set as, by name, with where to get each.
  let { service, keys }: { service: string; keys: string[] } = $props();
</script>

<p class={helpCls}>{service} needs {#each keys as key, i (key)}{i === 0 ? "" : i === keys.length - 1 ? " and " : ", "}<code
  class="rounded bg-muted px-1 text-foreground">{key}</code>{/each}. <a class={linkCls} href={KEYS_DOC} target="_blank" rel="noopener">Where to get {keys.length === 1 ? "it" : "them"}</a></p>
