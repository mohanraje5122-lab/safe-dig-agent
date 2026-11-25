import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Loader2, RefreshCw, X } from "lucide-react";

const ToastContext = createContext(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const push = useCallback((message, kind = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all, { id, message, kind }]);
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), 5000);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.message}</div>)}
      </div>
    </ToastContext.Provider>
  );
}

const TONE = {
  COMPLETED: "green", PASSED: "green", CONFIRMED: "green", UPLOADED: "green", Uploaded: "green", READY: "teal", "Ready for Upload": "teal", ACCEPTED: "green", SUCCESS: "green",
  PENDING: "amber", WARNING: "amber", PROCESSING: "blue", Processing: "blue", UPLOADING: "blue", QUEUED: "blue", "Awaiting Validation": "amber", RUNNING: "blue", DUPLICATE: "amber",
  FAILED: "red", Exception: "red", REJECTED: "red", ERROR: "red", Yes: "red", No: "green", Unknown: "amber", INFO: "gray",
};
const LABEL = { NOT_READY: "Not ready", NOT_REQUIRED: "Not required" };

export function Badge({ value, tone }) {
  if (value === null || value === undefined || value === "") return <span className="muted">—</span>;
  return <span className={`badge ${tone || TONE[value] || "gray"}`}>{LABEL[value] || value}</span>;
}

export function Pagination({ page, size, total, onChange }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="pagination">
      <span className="muted">{total === 0 ? "No records" : `${(page - 1) * size + 1}–${Math.min(page * size, total)} of ${total}`}</span>
      <div className="row">
        <button className="btn icon" aria-label="Previous page" disabled={page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft size={16} /></button>
        <span>Page {page} of {pages}</span>
        <button className="btn icon" aria-label="Next page" disabled={page >= pages} onClick={() => onChange(page + 1)}><ChevronRight size={16} /></button>
      </div>
    </div>
  );
}

export function Modal({ title, onClose, children, wide, extraWide }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? "wide" : ""} ${extraWide ? "extra-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h3>{title}</h3><button className="btn icon ghost" aria-label="Close" onClick={onClose}><X size={18} /></button></div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}

export function Field({ label, hint, children }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

export function SecretField({ label, value, onChange, saved, hint }) {
  return (
    <Field label={label} hint={saved ? "Saved securely. Leave blank to keep it." : hint}>
      <input type="password" autoComplete="new-password" value={value || ""} placeholder={saved ? "••••••••" : ""} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

export function Toggle({ label, checked, onChange, hint }) {
  return (
    <label className="toggle">
      <input type="checkbox" checked={Boolean(checked)} onChange={(e) => onChange(e.target.checked)} />
      <span className="track" aria-hidden="true" />
      <span><b>{label}</b>{hint && <small>{hint}</small>}</span>
    </label>
  );
}

export const Spinner = () => <div className="spinner"><Loader2 className="spin" size={22} /></div>;

export function PageHead({ title, subtitle, children }) {
  return <div className="page-head"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div><div className="row">{children}</div></div>;
}

/** Reloads the page's data now, instead of waiting for the automatic refresh. */
export function RefreshButton({ onRefresh }) {
  const [spinning, setSpinning] = useState(false);
  const refresh = () => {
    onRefresh();
    setSpinning(true);
    setTimeout(() => setSpinning(false), 700);
  };
  return <button type="button" className="btn" title="Refresh now" onClick={refresh} disabled={spinning}><RefreshCw size={16} className={spinning ? "spin" : ""} />Refresh</button>;
}

export function Tabs({ tabs, active, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => <button key={t.key} role="tab" aria-selected={active === t.key} className={active === t.key ? "active" : ""} onClick={() => onChange(t.key)}>{t.label}</button>)}
    </div>
  );
}

export const fmtDate = (v) => (v ? new Date(v.length === 10 ? `${v}T00:00:00` : v).toLocaleDateString("en-GB") : "—");
export const fmtDateTime = (v) => (v ? new Date(v).toLocaleString("en-GB", { dateStyle: "short", timeStyle: "short" }) : "—");

/** Loads data, exposes a reload, and reports failures through a toast. */
export function useLoad(loader, deps) {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    loader().then((d) => live && setData(d)).catch((e) => live && toast(e.message, "err"));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return [data, () => setTick((t) => t + 1), setData];
}
