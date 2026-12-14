<script lang="ts" module>
  // How a return from Google went: /api/mailboxes/callback comes back to Settings → Accounts with ?gmail=<one of these>.
  const OUTCOMES: Record<string, { ok: boolean; text: string }> = {
    connected: { ok: true, text: "Gmail connected." },
    denied: { ok: false, text: "Google didn’t connect it: access wasn’t allowed." },
    scope: { ok: false, text: "Runway needs permission to read your email, and Google didn’t give it. Connect again and leave the box ticked." },
    refused: { ok: false, text: "That connection didn’t start here, or took too long. Choose Connect again." },
    failed: { ok: false, text: "Google couldn’t connect it. Try again in a moment." },
  };
</script>

<script lang="ts">
  import { api } from "$lib/api";
  import { act, errMsg } from "$lib/act";
  import { app } from "$lib/app.svelte";
  import { autosave } from "$lib/autosave";
  import ConfirmButton from "$lib/components/ConfirmButton.svelte";
  import { Button } from "$lib/components/ui/button";
  import { copyText } from "$lib/copy";
  import { onMount } from "svelte";
  import { toast } from "svelte-sonner";
  import ProblemNote from "./ProblemNote.svelte";
  import SecretInput from "./SecretInput.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import type { Mailbox, MailboxList } from "./types";
  import { fieldCls, helpCls, inputCls, linkCls, rowCls } from "./ui";

  // Email receipts: Gmail mailboxes connected read-only (gmail.readonly), so Runway can find the receipt a shop emailed
  // for an online purchase. It needs a Google OAuth client of your own (its id and secret, and this redirect URI
  // registered on it). Only your own Ollama server reads the receipts, so with another AI provider it's off: then only
  // that is said, and a mailbox still connected can be disconnected but not used. It's On only once Ollama is set up
  // too (its address saved, as AI categorization says). A mailbox Google stopped honouring shows Reconnect, and the
  // row needs attention.
  let list = $state<MailboxList | null>(null);
  let clientId = $state("");
  let secret = $state("");
  let connecting = $state(false);
  let field = $state<HTMLInputElement | null>(null);
  const redirectId = $props.id();
  const returned = OUTCOMES[new URLSearchParams(location.search).get("gmail") ?? ""];
  const ollama = $derived(app.state?.ai_provider === "ollama");
  const ready = $derived(ollama && !!app.state?.ai_configured);
  const boxes = $derived(list?.mailboxes ?? []);
  const trouble = $derived(ollama && boxes.some((m) => m.status !== "connected"));
  const redirect = $derived(list?.redirect_uri || `${location.origin}/api/mailboxes/callback`);

  const refresh = async () => (list = await api<MailboxList>("/api/mailboxes"));
  async function load() {
    const l = await refresh();
    clientId = l.client_id || ""; secret = "";
  }
  onMount(() => {
    if (returned) {
      if (returned.ok) toast.success(returned.text); else toast.error(returned.text);
      history.replaceState(null, "", location.pathname + location.hash);
    }
    load().catch((err) => toast.error(errMsg(err)));
  });

  // Either field saves both; a secret, once saved, is never shown again (its placeholder says it's there).
  async function save() {
    await api("/api/mailboxes/settings", { method: "POST", body: { client_id: clientId, client_secret: secret } });
    secret = "";
    await refresh();
  }
  const connect = () => act(async () => {
    const r = await api<{ url: string }>("/api/mailboxes/connect", { method: "POST", body: { origin: location.origin } });
    location.href = r.url;
  }, { busy: (on) => (connecting = on) });
  const disconnect = async (m: Mailbox) => { await act(async () => {
    const r = await api<{ revoked: boolean }>(`/api/mailboxes/${m.id}`, { method: "DELETE" });
    if (r.revoked) toast.success("Disconnected");
    else toast.warning("Disconnected, but Runway couldn’t tell Google. Remove Runway at myaccount.google.com/permissions.");
    await refresh();
  }); };
</script>

<ServiceRow name="Email receipts" purpose="Gmail, read-only · finds the receipt for an online purchase" on={ready && boxes.length > 0}
  status={!ready && boxes.length ? "Off" : undefined} warn={trouble} open={!!returned}>
  {#if !ollama}
    <p class={helpCls}>Receipts are read only by your own Ollama server. Choose Ollama under AI categorization to turn this on.</p>
  {:else if list}
    <p class={helpCls}>
      Runway asks Google only to read your email (gmail.readonly), never to send, change or delete it. Make an OAuth client
      (a web application) in <a class={linkCls} href="https://console.cloud.google.com/apis/credentials" target="_blank" rel="noopener">Google’s console</a>
      with the Gmail API turned on and this redirect URI, then enter its client id and secret.</p>
    <div class={rowCls}>
      <div class={`${fieldCls} w-full sm:w-96`}>
        <label for={redirectId}>Redirect URI</label>
        <span class="flex items-center gap-2">
          <input id={redirectId} class={`${inputCls} w-full font-mono phone:h-11`} readonly value={redirect} spellcheck="false" bind:this={field} />
          <Button variant="outline" size="sm" onclick={() => copyText(redirect, field)}>Copy</Button>
        </span>
      </div>
      <label class={`${fieldCls} w-full sm:w-56`}>Client id
        <input class={`${inputCls} phone:h-11`} bind:value={clientId} autocomplete="off" autocapitalize="off" spellcheck="false" use:autosave={save} /></label>
      <SecretInput label="Client secret" class="w-full sm:w-56" bind:value={secret} placeholder={list.has_secret ? "Secret saved" : ""} save={save} />
    </div>
  {/if}
  {#if list && boxes.length}
    <div class="flex flex-col">
      {#each boxes as m (m.id)}
        <div class="flex min-h-10 flex-wrap items-center gap-x-3 gap-y-1 border-b py-1.5 last:border-b-0" data-mailbox>
          <span class="min-w-0 flex-1 truncate text-sm font-medium">{m.address}</span>
          {#if ollama && m.status === "reconnect"}
            <Button variant="outline" size="sm" disabled={connecting || !list.configured} onclick={connect}>Reconnect</Button>
          {/if}
          <ConfirmButton confirm="Disconnect?" class="text-destructive" onconfirm={() => disconnect(m)}>Disconnect</ConfirmButton>
        </div>
        {#if ollama && m.status !== "connected"}
          <ProblemNote class="py-1.5" text={m.last_error || (m.status === "reconnect" ? "Google no longer lets Runway read this mailbox." : "Couldn’t reach Google just now.")} />
        {/if}
      {/each}
    </div>
  {/if}
  {#if ollama && list}
    <div><Button variant="outline" disabled={connecting || !list.configured} onclick={connect}>Connect Gmail</Button></div>
  {/if}
</ServiceRow>
