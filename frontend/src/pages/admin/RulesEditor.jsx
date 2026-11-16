import { useEffect, useState } from "react";
import { api } from "../../api.js";
import { Spinner, Toggle, useLoad, useToast } from "../../components/ui.jsx";

const pretty = (key) => key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function Value({ name, value, onChange }) {
  if (typeof value === "boolean") return <Toggle label={pretty(name)} checked={value} onChange={onChange} />;
  if (typeof value === "number") return <label className="field"><span>{pretty(name)}</span><input type="number" step="any" value={value} onChange={(e) => onChange(Number(e.target.value))} /></label>;
  if (typeof value === "string") return <label className="field"><span>{pretty(name)}</span><input value={value} onChange={(e) => onChange(e.target.value)} /></label>;
  if (Array.isArray(value) && value.every((v) => typeof v === "string")) {
    return <label className="field"><span>{pretty(name)}</span><textarea rows={Math.min(5, value.length + 1)} value={value.join("\n")} onChange={(e) => onChange(e.target.value.split("\n"))} /><small>One per line.</small></label>;
  }
  return null;
}

const isSimple = (v) => typeof v !== "object" || (Array.isArray(v) && v.every((x) => typeof x === "string"));

/** Renders simple settings as a form. Nested settings stay in an editable JSON box. */
export default function RulesEditor({ settingKey }) {
  const toast = useToast();
  const [stored] = useLoad(() => api.get(`/admin/settings/${settingKey}`), [settingKey]);
  const [form, setForm] = useState(null);
  const [json, setJson] = useState("");

  useEffect(() => {
    if (!stored) return;
    setForm(stored);
    const nested = Object.fromEntries(Object.entries(stored).filter(([, v]) => !isSimple(v)));
    setJson(Object.keys(nested).length ? JSON.stringify(nested, null, 2) : "");
  }, [stored]);

  if (!form) return <Spinner />;
  const save = async () => {
    try {
      const simple = Object.fromEntries(Object.entries(form).filter(([, v]) => isSimple(v)).map(([k, v]) => [k, Array.isArray(v) ? v.map((s) => s.trim()).filter(Boolean) : v]));
      await api.put(`/admin/settings/${settingKey}`, { ...simple, ...(json ? JSON.parse(json) : {}) });
      toast("Settings saved.");
    } catch (e) {
      toast(e instanceof SyntaxError ? "The advanced settings are not valid JSON." : e.message, "err");
    }
  };
  return (
    <div className="stack pad">
      <div className="grid-2">
        {Object.entries(form).filter(([, v]) => isSimple(v)).map(([k, v]) => <Value key={k} name={k} value={v} onChange={(next) => setForm({ ...form, [k]: next })} />)}
      </div>
      {json && <label className="field"><span>Advanced settings (JSON)</span><textarea className="code" rows="16" spellCheck="false" value={json} onChange={(e) => setJson(e.target.value)} /></label>}
      <div><button className="btn primary" onClick={save}>Save settings</button></div>
    </div>
  );
}
