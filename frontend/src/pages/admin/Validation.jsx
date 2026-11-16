import { useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../../api.js";
import { Badge, Field, Modal, PageHead, Spinner, Tabs, Toggle, useLoad, useToast } from "../../components/ui.jsx";
import RulesEditor from "./RulesEditor.jsx";

const NEW = { id: null, doc_type: "GAS", question_key: "", question: "", guidance: "", signals: [], needs_vision: true, triggers_htp: true, sort_order: 100, is_active: true };

function QuestionForm({ value, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ ...NEW, ...value, signalsText: (value?.signals || []).join(", ") });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    const { signalsText, ...body } = form;
    try {
      await api.post("/admin/questions", { ...body, sort_order: Number(form.sort_order), signals: signalsText.split(",").map((s) => s.trim()).filter(Boolean) });
      toast("Question saved. It applies to documents processed from now on.");
      onSaved();
      onClose();
    } catch (err) { toast(err.message, "err"); }
  };
  return (
    <Modal title={value ? "Edit question" : "Add question"} onClose={onClose} wide>
      <form className="stack" onSubmit={save}>
        <div className="grid-2">
          <Field label="Document type"><select value={form.doc_type} onChange={set("doc_type")}><option>GAS</option><option>ELECTRIC</option></select></Field>
          <Field label="Key" hint="Unique, for example gas_new_check."><input required disabled={Boolean(value)} value={form.question_key} onChange={set("question_key")} /></Field>
        </div>
        <Field label="Question"><input required value={form.question} onChange={set("question")} /></Field>
        <Field label="What to look for" hint="This guidance goes to the AI vision agent."><textarea rows="3" value={form.guidance} onChange={set("guidance")} /></Field>
        <div className="grid-2">
          <Field label="Scanner signals" hint="Comma separated. Leave blank for an AI-only question."><input value={form.signalsText} onChange={set("signalsText")} /></Field>
          <Field label="Order"><input type="number" value={form.sort_order} onChange={set("sort_order")} /></Field>
        </div>
        <Toggle label="A Yes makes HTP Team Required" checked={form.triggers_htp} onChange={(v) => setForm({ ...form, triggers_htp: v })} />
        <Toggle label="Needs AI vision for a complete check" hint="Without AI vision, a No from this question is marked for review." checked={form.needs_vision} onChange={(v) => setForm({ ...form, needs_vision: v })} />
        <Toggle label="Active" checked={form.is_active} onChange={(v) => setForm({ ...form, is_active: v })} />
        <button className="btn primary">Save</button>
      </form>
    </Modal>
  );
}

function Questions() {
  const toast = useToast();
  const [items, reload, setItems] = useLoad(() => api.get("/admin/questions"), []);
  const [editing, setEditing] = useState(undefined);
  const [deleting, setDeleting] = useState(null);
  if (!items) return <Spinner />;

  const setActive = async (question, isActive) => {
    setItems(items.map((q) => (q.id === question.id ? { ...q, is_active: isActive } : q)));
    try {
      await api.put(`/admin/questions/${question.id}/active`, { is_active: isActive });
      toast(`${isActive ? "Enabled" : "Disabled"}. Applies to documents processed from now on.`);
    } catch (err) {
      toast(err.message, "err");
      reload();
    }
  };
  const remove = async () => {
    try {
      await api.del(`/admin/questions/${deleting.id}`);
      toast("Question deleted. Documents already processed keep their answers.");
      setDeleting(null);
      reload();
    } catch (err) { toast(err.message, "err"); }
  };
  return (
    <>
      <div className="card-head"><p className="muted">HTP Team Required becomes Yes when any question marked "Sets HTP" is answered Yes.</p><button className="btn primary small" onClick={() => setEditing(null)}><Plus size={15} />Add question</button></div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Type</th><th>Question</th><th>Sets HTP</th><th>Enabled</th><th>Actions</th></tr></thead>
          <tbody>{items.map((q) => (
            <tr key={q.id} className={q.is_active ? "" : "off"}>
              <td><Badge value={q.doc_type} tone="slate" /></td><td className="wrap-text">{q.question}</td>
              <td><Badge value={q.triggers_htp ? "On" : "Off"} tone={q.triggers_htp ? "teal" : "gray"} /></td>
              <td><Toggle label={q.is_active ? "Enabled" : "Disabled"} checked={q.is_active} onChange={(v) => setActive(q, v)} /></td>
              <td>
                <div className="row">
                  <button className="btn icon" title="Edit" aria-label={`Edit ${q.question_key}`} onClick={() => setEditing(q)}><Pencil size={15} /></button>
                  <button className="btn icon" title="Delete" aria-label={`Delete ${q.question_key}`} onClick={() => setDeleting(q)}><Trash2 size={15} /></button>
                </div>
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {editing !== undefined && <QuestionForm value={editing} onClose={() => setEditing(undefined)} onSaved={reload} />}
      {deleting && (
        <Modal title="Delete this question?" onClose={() => setDeleting(null)}>
          <div className="stack">
            <p>{deleting.question}</p>
            <p className="muted">New documents will no longer be asked this. Documents already processed keep their answers. To stop it for now and keep it, use the Enabled switch instead.</p>
            <div className="row">
              <button className="btn danger" onClick={remove}><Trash2 size={15} />Delete</button>
              <button className="btn" onClick={() => setDeleting(null)}>Cancel</button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}

export default function Validation() {
  const [tab, setTab] = useState("questions");
  return (
    <>
      <PageHead title="Validation Settings" subtitle="Questions, rules and map-scan tuning. Changes apply to the next document processed." />
      <section className="card">
        <Tabs active={tab} onChange={setTab} tabs={[{ key: "questions", label: "Questions" }, { key: "rules", label: "Validation rules" }, { key: "classifier", label: "Classifier" }, { key: "scan", label: "Map scan" }]} />
        {tab === "questions" && <Questions />}
        {tab === "rules" && <RulesEditor settingKey="validation_rules" />}
        {tab === "classifier" && <RulesEditor settingKey="classifier_rules" />}
        {tab === "scan" && <RulesEditor settingKey="scan_profile" />}
      </section>
    </>
  );
}
