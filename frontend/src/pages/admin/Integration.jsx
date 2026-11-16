import { useEffect, useState } from "react";
import { PlugZap } from "lucide-react";
import { api } from "../../api.js";
import { Field, PageHead, SecretField, Spinner, Toggle, useLoad, useToast } from "../../components/ui.jsx";

const SHOW_CLIENT_DATABASE = false;

export default function Integration() {
  const toast = useToast();
  const [stored, reload] = useLoad(() => api.get("/admin/integration"), []);
  const [upload, , setUpload] = useLoad(() => api.get("/admin/settings/upload_settings"), []);
  const [form, setForm] = useState(null);
  useEffect(() => { if (stored) setForm({ ...stored, auth_secret: "", receiver_secret: "", db_secret: "" }); }, [stored]);
  if (!form || !upload) return <Spinner />;

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const value = (k) => form[k] ?? "";
  const save = async () => {
    try {
      const { id, updated_at, has_auth_secret, has_receiver_secret, has_db_secret, ...body } = form;
      for (const key of ["auth_secret", "receiver_secret", "db_secret"]) body[key] = body[key] || null;
      await api.put("/admin/integration", { ...body, timeout_seconds: Number(body.timeout_seconds), max_retries: Number(body.max_retries), db_port: body.db_port ? Number(body.db_port) : null });
      await api.put("/admin/settings/upload_settings", upload);
      toast("Integration saved.");
      reload();
    } catch (e) { toast(e.message, "err"); }
  };
  const test = async (path) => {
    const result = await api.post(path).catch((e) => ({ ok: false, message: e.message }));
    toast(result.message, result.ok ? "ok" : "err");
  };
  const usesPath = form.upload_format === "PATH";

  return (
    <>
      <PageHead title="Document Integration" subtitle="How finished documents reach the client's system.">
        <button className="btn primary" onClick={save}>Save changes</button>
      </PageHead>

      <section className="card pad-card">
        <h2>Upload behaviour</h2>
        <div className="stack">
          <Toggle label="Show the Upload button" hint="Turn off for automatic upload as soon as a document is ready." checked={upload.mode === "MANUAL"} onChange={(on) => setUpload({ ...upload, mode: on ? "MANUAL" : "AUTO" })} />
          <Toggle label="Require user confirmation of scanned answers" hint="Turn off only once scan results have proved reliable." checked={upload.require_confirmation} onChange={(on) => setUpload({ ...upload, require_confirmation: on })} />
        </div>
      </section>

      <section className="card pad-card">
        <h2>Client endpoint</h2>
        <div className="grid-2">
          <Field label="Upload format"><select value={form.upload_format} onChange={set("upload_format")}><option value="BASE64">Option 1: JSON with PDF as Base64</option><option value="PATH">Option 2: JSON with file path</option></select></Field>
          <Field label="Endpoint URL"><input value={value("endpoint_url")} onChange={set("endpoint_url")} placeholder="https://client.example.com/api/upload" /></Field>
          <Field label="Authentication"><select value={form.auth_type} onChange={set("auth_type")}><option value="NONE">None</option><option value="API_KEY">API key header</option><option value="BEARER">Bearer token</option><option value="BASIC">Basic (username and password)</option></select></Field>
          {form.auth_type === "API_KEY" && <Field label="Header name"><input value={value("auth_header")} onChange={set("auth_header")} /></Field>}
          {form.auth_type === "BASIC" && <Field label="Username"><input value={value("auth_username")} onChange={set("auth_username")} /></Field>}
          {form.auth_type !== "NONE" && <SecretField label="Key, token or password" value={form.auth_secret} saved={form.has_auth_secret} onChange={(v) => setForm({ ...form, auth_secret: v })} />}
          <Field label="Timeout (seconds)"><input type="number" value={form.timeout_seconds} onChange={set("timeout_seconds")} /></Field>
          <Field label="Attempts before failing"><input type="number" value={form.max_retries} onChange={set("max_retries")} /></Field>
        </div>
        <div className="row"><button className="btn small" onClick={() => test("/admin/integration/test-endpoint")}><PlugZap size={15} />Test saved endpoint</button></div>
      </section>

      {usesPath && (
        <section className="card pad-card">
          <h2>Receiver path</h2>
          <div className="grid-2">
            <Field label="Path" hint="PDFs are copied here, in a folder per order."><input value={value("receiver_path")} onChange={set("receiver_path")} /></Field>
            <Field label="Username (network only)"><input value={value("receiver_username")} onChange={set("receiver_username")} /></Field>
            <SecretField label="Password" value={form.receiver_secret} saved={form.has_receiver_secret} onChange={(v) => setForm({ ...form, receiver_secret: v })} />
          </div>
          <div className="row"><button className="btn small" onClick={() => test("/admin/integration/test-receiver")}><PlugZap size={15} />Test saved path</button></div>
        </section>
      )}

      {/* Hidden: nothing uses these details yet. Saved values are kept; set to true to show again. */}
      {SHOW_CLIENT_DATABASE && <section className="card pad-card">
        <h2>Client database details</h2>
        <p className="muted">Stored encrypted for reference. Uploads go through the client endpoint above.</p>
        <div className="grid-2">
          <Field label="Database type"><input value={value("db_type")} onChange={set("db_type")} placeholder="PostgreSQL, SQL Server…" /></Field>
          <Field label="Host"><input value={value("db_host")} onChange={set("db_host")} /></Field>
          <Field label="Port"><input type="number" value={value("db_port")} onChange={set("db_port")} /></Field>
          <Field label="Database name"><input value={value("db_name")} onChange={set("db_name")} /></Field>
          <Field label="Username"><input value={value("db_username")} onChange={set("db_username")} /></Field>
          <SecretField label="Password" value={form.db_secret} saved={form.has_db_secret} onChange={(v) => setForm({ ...form, db_secret: v })} />
        </div>
      </section>}
    </>
  );
}
