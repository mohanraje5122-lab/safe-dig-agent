import { useState } from "react";
import { FolderPlus, MailPlus, Pencil, PlugZap, Trash2 } from "lucide-react";
import { api } from "../../api.js";
import { Badge, Field, Modal, PageHead, SecretField, Spinner, Tabs, Toggle, fmtDateTime, useLoad, useToast } from "../../components/ui.jsx";
import RulesEditor from "./RulesEditor.jsx";

const NEW_MAILBOX = { name: "", provider: "GRAPH", email_address: "", host: "", port: 993, use_ssl: true, username: "", tenant_id: "", client_id: "", mail_folder: "INBOX", secret: "", assigned_user_id: "", poll_seconds: 120, is_enabled: true };
const NEW_FOLDER = { name: "", path: "", username: "", secret: "", post_action: "MOVE", poll_seconds: 60, is_enabled: true };

function MailboxForm({ value, users, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ ...NEW_MAILBOX, ...value, secret: "" });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const graph = form.provider === "GRAPH";
  const save = async (e) => {
    e.preventDefault();
    try {
      const body = { ...form, port: form.port ? Number(form.port) : null, poll_seconds: Number(form.poll_seconds), secret: form.secret || null };
      if (value?.id) await api.put(`/admin/mailboxes/${value.id}`, body); else await api.post("/admin/mailboxes", body);
      toast("Mailbox saved.");
      onSaved();
      onClose();
    } catch (err) { toast(err.message, "err"); }
  };
  return (
    <Modal title={value?.id ? "Edit email" : "Add email"} onClose={onClose} wide>
      <form className="stack" onSubmit={save}>
        <div className="grid-2">
          <Field label="Display name"><input required value={form.name} onChange={set("name")} /></Field>
          <Field label="Email address"><input type="email" required value={form.email_address} onChange={set("email_address")} /></Field>
          <Field label="Connection type" hint="Microsoft 365 mailboxes should use Graph."><select value={form.provider} onChange={set("provider")}><option value="GRAPH">Microsoft 365 (Graph)</option><option value="IMAP">IMAP</option></select></Field>
          <Field label="Mail folder"><input value={form.mail_folder} onChange={set("mail_folder")} /></Field>
          {graph ? (
            <>
              <Field label="Tenant ID"><input required value={form.tenant_id || ""} onChange={set("tenant_id")} /></Field>
              <Field label="Client ID"><input required value={form.client_id || ""} onChange={set("client_id")} /></Field>
              <SecretField label="Client secret" value={form.secret} saved={value?.has_secret} onChange={(v) => setForm({ ...form, secret: v })} />
            </>
          ) : (
            <>
              <Field label="IMAP host"><input required value={form.host || ""} onChange={set("host")} /></Field>
              <Field label="Port"><input type="number" value={form.port || ""} onChange={set("port")} /></Field>
              <Field label="Username"><input value={form.username || ""} onChange={set("username")} /></Field>
              <SecretField label="Password" value={form.secret} saved={value?.has_secret} onChange={(v) => setForm({ ...form, secret: v })} />
            </>
          )}
          <Field label="Orders belong to" hint="Used when the mailbox address does not match a user."><select value={form.assigned_user_id || ""} onChange={set("assigned_user_id")}><option value="">Match by email address</option>{users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select></Field>
          <Field label="Check every (seconds)"><input type="number" min="30" value={form.poll_seconds} onChange={set("poll_seconds")} /></Field>
        </div>
        {!graph && <Toggle label="Use SSL" checked={form.use_ssl} onChange={(v) => setForm({ ...form, use_ssl: v })} />}
        <Toggle label="Enabled" checked={form.is_enabled} onChange={(v) => setForm({ ...form, is_enabled: v })} />
        <button className="btn primary">Save</button>
      </form>
    </Modal>
  );
}

function FolderForm({ value, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ ...NEW_FOLDER, ...value, secret: "" });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    try {
      const body = { ...form, poll_seconds: Number(form.poll_seconds), secret: form.secret || null };
      if (value?.id) await api.put(`/admin/folders/${value.id}`, body); else await api.post("/admin/folders", body);
      toast("Folder saved.");
      onSaved();
      onClose();
    } catch (err) { toast(err.message, "err"); }
  };
  return (
    <Modal title={value?.id ? "Edit path" : "Add path"} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <Field label="Display name"><input required value={form.name} onChange={set("name")} /></Field>
        <Field label="Folder path" hint={"Local (D:\\Intake) or network (\\\\server\\share\\intake)."}><input required value={form.path} onChange={set("path")} /></Field>
        <div className="grid-2">
          <Field label="Username (network only)"><input value={form.username || ""} onChange={set("username")} /></Field>
          <SecretField label="Password" value={form.secret} saved={value?.has_secret} onChange={(v) => setForm({ ...form, secret: v })} />
          <Field label="After processing"><select value={form.post_action} onChange={set("post_action")}><option value="MOVE">Move to _processed / _rejected</option><option value="KEEP">Leave in place</option></select></Field>
          <Field label="Check every (seconds)"><input type="number" min="10" value={form.poll_seconds} onChange={set("poll_seconds")} /></Field>
        </div>
        <Toggle label="Enabled" checked={form.is_enabled} onChange={(v) => setForm({ ...form, is_enabled: v })} />
        <button className="btn primary">Save</button>
      </form>
    </Modal>
  );
}

function SourceCard({ title, sub, item, onEdit, onTest, onDelete }) {
  return (
    <div className="source">
      <div className="q-top"><div><b>{title}</b><p className="muted break">{sub}</p></div><Badge value={item.is_enabled ? "Enabled" : "Disabled"} tone={item.is_enabled ? "green" : "gray"} /></div>
      <p className="muted">Last checked {fmtDateTime(item.last_polled_at)}{item.last_status ? ` · ${item.last_status}` : ""}</p>
      {item.last_error && <div className="alert err">{item.last_error}</div>}
      <div className="row">
        <button className="btn small" onClick={onTest}><PlugZap size={15} />Test</button>
        <button className="btn small" onClick={onEdit}><Pencil size={15} />Edit</button>
        <button className="btn small" onClick={onDelete}><Trash2 size={15} />Remove</button>
      </div>
    </div>
  );
}

export default function Intake() {
  const toast = useToast();
  const [tab, setTab] = useState("email");
  const [mailbox, setMailbox] = useState(undefined);
  const [folder, setFolder] = useState(undefined);
  const [mailboxes, reloadMail] = useLoad(() => api.get("/admin/mailboxes"), []);
  const [folders, reloadFolders] = useLoad(() => api.get("/admin/folders"), []);
  const [users] = useLoad(() => api.get("/admin/users?size=100"), []);
  if (!mailboxes || !folders || !users) return <Spinner />;

  const test = async (path) => {
    const result = await api.post(path).catch((e) => ({ ok: false, message: e.message }));
    toast(result.message, result.ok ? "ok" : "err");
  };
  const remove = async (path, reload) => {
    if (!window.confirm("Stop monitoring and remove this source?")) return;
    await api.del(path).catch((e) => toast(e.message, "err"));
    reload();
  };

  return (
    <>
      <PageHead title="Email & Paths" subtitle="Where the Intake Agent looks for new documents.">
        {tab === "email" && <button className="btn primary" onClick={() => setMailbox(null)}><MailPlus size={16} />Add email</button>}
        {tab === "folder" && <button className="btn primary" onClick={() => setFolder(null)}><FolderPlus size={16} />Add path</button>}
      </PageHead>
      <section className="card">
        <Tabs active={tab} onChange={setTab} tabs={[{ key: "email", label: `Email (${mailboxes.length})` }, { key: "folder", label: `Folders (${folders.length})` }, { key: "rules", label: "Intake rules" }]} />
        {tab === "email" && <div className="sources">
          {mailboxes.map((m) => <SourceCard key={m.id} title={m.name} sub={`${m.email_address} · ${m.provider}`} item={m} onEdit={() => setMailbox(m)} onTest={() => test(`/admin/mailboxes/${m.id}/test`)} onDelete={() => remove(`/admin/mailboxes/${m.id}`, reloadMail)} />)}
          {mailboxes.length === 0 && <p className="muted pad">No email accounts yet. Add one to start monitoring.</p>}
        </div>}
        {tab === "folder" && <div className="sources">
          {folders.map((f) => <SourceCard key={f.id} title={f.name} sub={f.path} item={f} onEdit={() => setFolder(f)} onTest={() => test(`/admin/folders/${f.id}/test`)} onDelete={() => remove(`/admin/folders/${f.id}`, reloadFolders)} />)}
          {folders.length === 0 && <p className="muted pad">No folders yet. Files must be named OrderNo_DocumentName_UserId.pdf.</p>}
        </div>}
        {tab === "rules" && <RulesEditor settingKey="intake_rules" />}
      </section>
      {mailbox !== undefined && <MailboxForm value={mailbox} users={users.items} onClose={() => setMailbox(undefined)} onSaved={reloadMail} />}
      {folder !== undefined && <FolderForm value={folder} onClose={() => setFolder(undefined)} onSaved={reloadFolders} />}
    </>
  );
}
