<script lang="ts">
  import { api } from "$lib/api";
  import { app, refreshState } from "$lib/app.svelte";
  import { autosave } from "$lib/autosave";
  import { toast } from "svelte-sonner";
  import AiLogTable from "$lib/components/transactions/AiLogTable.svelte";
  import ProblemNote from "./ProblemNote.svelte";
  import ServiceRow from "./ServiceRow.svelte";
  import { checkCls, fieldCls, helpCls, inputCls, linkCls, rowCls } from "./ui";
  import { errMsg } from "$lib/act";

  // AI categorization on your own Ollama server (its address; the AI is set up while one is saved): its model, and
  // whether new merchants get categorized during syncs. What's sent is said here, since it's your data leaving Runway
  // (categorize.ask_model builds it). The model field is empty while it's the default (its placeholder), and emptying
  // it goes back to the default.
  const st = $derived(app.state!);
  type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

  const shown = (model?: string, fallback?: string) => (model && model !== fallback ? model : "");
  async function saveOllama(f: Field) {
    await api("/api/settings", { method: "POST", body: { ollama_url: f.value.trim() } }); await refreshState();
  }
  async function saveOllamaModel(f: Field) {
    await api("/api/settings", { method: "POST", body: { ollama_model: f.value.trim() } }); await refreshState();
  }
  // A switch that didn't save goes back to how it was.
  async function setAuto(e: Event) {
    const box = e.currentTarget as HTMLInputElement;
    const on = box.checked;
    try {
      await api("/api/settings", { method: "POST", body: { auto_ai_on_sync: on } });
      toast.success("Saved"); refreshState();
    } catch (err) { box.checked = !on; toast.error(errMsg(err)); }
  }
</script>

<ServiceRow name="AI categorization" purpose="Ollama · sorts new transactions into categories" on={!!st.ai_configured}
  warn={!!st.ai_configured && !!st.last_llm_error}>
  <p class={helpCls}>
    Ask a model on your own <a class={linkCls} href="https://ollama.com" target="_blank" rel="noopener">Ollama</a> server. The requests go only to that server,
    and its model has to be pulled there first (<code>ollama pull</code>). Ollama can’t search the web, so card lookups answer from the model’s memory.
    The model gets each new merchant’s name and bank description, with one recent amount, date and account type; never account names or numbers.</p>
  <div class={rowCls}>
    <label class={`${fieldCls} w-full sm:w-64`}>Ollama address
      <input class={inputCls} value={st.ollama_url ?? ""} placeholder="http://localhost:11434" spellcheck="false" autocapitalize="off"
        use:autosave={(f) => saveOllama(f)} /></label>
    <label class={`${fieldCls} w-full sm:w-60`}>Model
      <input class={inputCls} value={shown(st.ollama_model, st.ollama_model_default)} placeholder={st.ollama_model_default} spellcheck="false"
        autocapitalize="off" use:autosave={saveOllamaModel} /></label>
  </div>
  <label class={checkCls}><input type="checkbox" checked={!!st.auto_ai_on_sync} onchange={setAuto} />
    Categorize new merchants during each sync when the AI is confident</label>
  {#if st.last_llm_error}<ProblemNote text="The last AI request failed." detail={st.last_llm_error} />{/if}
  {#if st.ai_configured}<AiLogTable />{/if}
</ServiceRow>
