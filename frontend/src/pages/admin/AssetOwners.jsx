import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { api } from "../../api.js";
import { Badge, Field, Modal, PageHead, Spinner, Tabs, Toggle, useLoad, useToast } from "../../components/ui.jsx";

const TYPES = [{ key: "LSBUD", label: "LSBUD" }, { key: "GAS", label: "Gas" }, { key: "ELECTRIC", label: "Electric" }, { key: "WATER", label: "Water" }];

function OwnerForm({ docType, value, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ id: value?.id ?? null, name: value?.name || "", aliases: (value?.aliases || []).join("\n"), asset_type: value?.asset_type || "", is_active: value?.is_active ?? true });
  const save = async (e) => {
    e.preventDefault();
    try {
      await api.post(`/admin/asset-owners/${docType}`, { ...form, asset_type: form.asset_type || null, aliases: form.aliases.split("\n").map((a) => a.trim()).filter(Boolean) });
      toast("Asset owner saved.");
      onSaved();
      onClose();
    } catch (err) { toast(err.message, "err"); }
  };
  return (
    <Modal title={value ? "Edit asset owner" : "Add asset owner"} onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <Field label="Name"><input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Other names on plans" hint="One per line. The agent matches these against document text."><textarea rows="4" value={form.aliases} onChange={(e) => setForm({ ...form, aliases: e.target.value })} /></Field>
        <Field label="Asset type"><input value={form.asset_type} onChange={(e) => setForm({ ...form, asset_type: e.target.value })} /></Field>
        <Toggle label="Active" checked={form.is_active} onChange={(v) => setForm({ ...form, is_active: v })} />
        <button className="btn primary">Save</button>
      </form>
    </Modal>
  );
}

export default function AssetOwners() {
  const [type, setType] = useState("GAS");
  const [editing, setEditing] = useState(undefined);
  const [items, reload] = useLoad(() => api.get(`/admin/asset-owners/${type}`), [type]);
  return (
    <>
      <PageHead title="Asset Owners" subtitle="Reference lists for each document type. Agents add new owners automatically.">
        <button className="btn primary" onClick={() => setEditing(null)}><Plus size={16} />Add owner</button>
      </PageHead>
      <section className="card">
        <Tabs active={type} onChange={setType} tabs={TYPES} />
        {!items ? <Spinner /> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Other names</th><th>Added by</th><th>Status</th><th>Edit</th></tr></thead>
              <tbody>
                {items.map((o) => (
                  <tr key={o.id}>
                    <td>{o.name}</td><td className="wrap-text">{o.aliases.join(", ") || "—"}</td>
                    <td><Badge value={o.source} tone={o.source === "AGENT" ? "teal" : "gray"} /></td>
                    <td><Badge value={o.is_active ? "Active" : "Inactive"} tone={o.is_active ? "green" : "gray"} /></td>
                    <td><button className="btn icon" aria-label={`Edit ${o.name}`} onClick={() => setEditing(o)}><Pencil size={15} /></button></td>
                  </tr>
                ))}
                {items.length === 0 && <tr><td colSpan="5" className="empty">No asset owners yet.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {editing !== undefined && <OwnerForm docType={type} value={editing} onClose={() => setEditing(undefined)} onSaved={reload} />}
    </>
  );
}
