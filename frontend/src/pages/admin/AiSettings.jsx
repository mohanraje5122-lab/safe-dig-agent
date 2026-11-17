import { useEffect, useState } from "react";
import { PlugZap } from "lucide-react";
import { api } from "../../api.js";
import { Field, PageHead, SecretField, Spinner, Toggle, useLoad, useToast } from "../../components/ui.jsx";

export default function AiSettings() {
  const toast = useToast();
  const [stored, reload] = useLoad(() => api.get("/admin/ai"), []);
  const [form, setForm] = useState(null);
  useEffect(() => {
    if (stored) setForm({ ...stored, provider: stored.provider || "AZURE", supports_images: stored.supports_images ?? true, api_key: "" });
  }, [stored]);
  if (!form) return <Spinner />;
  const azure = form.provider === "AZURE";
  const set = (k, number) => (e) => setForm({ ...form, [k]: number ? Number(e.target.value) : e.target.value });

  const save = async () => {
    const { has_api_key, ...body } = form;
    await api.put("/admin/ai", { ...body, api_key: body.api_key || null });
    toast("AI settings saved.");
    reload();
  };
  const test = async () => {
    try {
      await save();
      const result = await api.post("/admin/ai/test");
      toast(result.message, result.ok ? "ok" : "err");
    } catch (e) { toast(e.message, "err"); }
  };

  return (
    <>
      <PageHead title="AI Settings" subtitle="The language model the agents use: Azure OpenAI or any OpenAI-compatible endpoint.">
        <button className="btn" onClick={test}><PlugZap size={16} />Save and test</button>
        <button className="btn primary" onClick={() => save().catch((e) => toast(e.message, "err"))}>Save</button>
      </PageHead>
      <section className="card pad-card">
        <div className="stack">
          <Toggle label="Use AI vision and AI fallbacks" hint="When off, the agents run on rules, OCR and colour scanning only." checked={form.enabled} onChange={(v) => setForm({ ...form, enabled: v })} />
          <div className="grid-2">
            <Field label="Provider"><select value={form.provider} onChange={set("provider")}><option value="OPENAI_COMPATIBLE">OpenAI-compatible (Groq, OpenRouter, OpenAI, Ollama…)</option><option value="AZURE">Azure OpenAI</option></select></Field>
            <Field label={azure ? "Azure OpenAI endpoint" : "Base URL"} hint={azure ? null : "For example https://api.groq.com/openai/v1 or https://openrouter.ai/api/v1"}>
              <input value={form.endpoint} onChange={set("endpoint")} placeholder={azure ? "https://your-resource.openai.azure.com/" : "https://api.groq.com/openai/v1"} />
            </Field>
            <SecretField label="API key" hint="Encrypted before it is stored. Enter it again when you change provider." value={form.api_key} saved={form.has_api_key} onChange={(v) => setForm({ ...form, api_key: v })} />
            <Field label={azure ? "Deployment" : "Model"} hint={azure ? null : "The provider's model name, for example openai/gpt-oss-120b"}><input value={form.deployment} onChange={set("deployment")} /></Field>
            {azure && <Field label="API version"><input value={form.api_version} onChange={set("api_version")} /></Field>}
            <Toggle label="Model can read images" hint="Turn off for text-only models such as gpt-oss. AI vision on map pages is then skipped, and the colour scan answers alone." checked={form.supports_images} onChange={(v) => setForm({ ...form, supports_images: v })} />
            <Field label="Tool calls per page" hint="Limits zooming and OCR by the vision agent."><input type="number" min="0" max="20" value={form.max_tool_calls} onChange={set("max_tool_calls", true)} /></Field>
            <Field label="Map pages per document"><input type="number" min="1" value={form.max_vision_pages} onChange={set("max_vision_pages", true)} /></Field>
            <Field label="Minimum AI confidence for Yes"><input type="number" step="0.05" min="0" max="1" value={form.min_vision_confidence} onChange={set("min_vision_confidence", true)} /></Field>
            <Field label="Reviewer corrections per question" hint="How many past corrections the agent reads."><input type="number" min="0" max="30" value={form.feedback_examples} onChange={set("feedback_examples", true)} /></Field>
          </div>
        </div>
      </section>
    </>
  );
}
