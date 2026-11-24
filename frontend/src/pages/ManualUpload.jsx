import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, ClipboardCheck, Eye, FileText, FileUp, Loader2, RefreshCw, Search, Send, Trash2, UploadCloud, UserRound, X,
} from "lucide-react";
import { api, query } from "../api.js";
import { Badge, Field, Modal, PageHead, Pagination, Spinner, fmtDateTime, useLoad, useToast } from "../components/ui.jsx";

const REFRESH_MS = 10000;
const ORDER_NO = /^[A-Za-z0-9-]{4,30}$/;
const TYPE_LABEL = { LSBUD: "LSBUD", GAS: "Gas", ELECTRIC: "Electric", WATER: "Water", OTHER: "Others" };
const SHOW_AGENT_STEP = false; // "Agent Step" column in Upload history; set to true to show it again
const STAGE = {
  RECEIVED: ["Waiting for agents", "blue"], CLASSIFIED: ["PDF Analyst", "blue"], ANALYZED: ["Validator", "blue"], DONE: ["Completed", "green"], FAILED: ["Failed", "red"],
};
const QUEUE_STATE = {
  waiting: ["Ready to upload", "gray"], uploading: ["Uploading", "blue"], checking: ["Checking document", "blue"], accepted: ["Uploaded", "green"],
  mismatch: ["Order number mismatch", "red"], duplicate: ["Already received", "amber"], error: ["Not uploaded", "red"],
};

const formatSize = (bytes) => (bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
const stem = (name) => name.replace(/\.[^.]+$/, "");
let nextId = 1;

/** Turns a refusal from the API into the queue item's new state. */
function outcomeFor(response) {
  if (response.ok) return { state: "accepted", message: response.data.printed_order_no ? `Order number ${response.data.printed_order_no} found in the document matches.` : "No order number printed in the document, so yours was used.", documentId: response.data.document_id };
  const { code, detail, printed_order_no: printed } = response.data;
  if (code === "ORDER_MISMATCH") return { state: "mismatch", message: detail, printed };
  if (code === "DUPLICATE") return { state: "duplicate", message: detail };
  return { state: "error", message: detail || `Upload failed (${response.status}).` };
}

function Dropzone({ maxMb, disabled, onFiles }) {
  const input = useRef(null);
  const [over, setOver] = useState(false);
  const take = (list) => { if (list?.length) onFiles([...list]); };
  return (
    <div
      className={`dropzone ${over ? "over" : ""} ${disabled ? "disabled" : ""}`}
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled) take(e.dataTransfer.files); }}
    >
      <UploadCloud size={34} />
      <b>Drag and drop PDF files here</b>
      <span className="muted">or</span>
      <button type="button" className="btn" disabled={disabled} onClick={() => input.current?.click()}><FileUp size={16} />Browse files</button>
      <small className="muted">PDF only · up to {maxMb} MB each · several files at once</small>
      <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => { take(e.target.files); e.target.value = ""; }} />
    </div>
  );
}

function QueueRow({ item, busy, onChange, onRemove, onRetryWith }) {
  const [label, tone] = QUEUE_STATE[item.state];
  const editable = (item.state === "waiting" || item.state === "error") && !item.blocked;
  return (
    <tr className={`queue-row ${item.state}`}>
      <td>
        <div className="file-cell"><FileText size={18} /><div><b title={item.file.name}>{item.file.name}</b><small className="muted">{formatSize(item.file.size)}{item.orderNo ? ` · order ${item.orderNo}` : ""}</small></div></div>
      </td>
      <td><input aria-label={`Document name for ${item.file.name}`} value={item.documentName} disabled={!editable || busy} onChange={(e) => onChange({ documentName: e.target.value })} /></td>
      <td className="queue-status">
        <Badge value={label} tone={tone} />
        {item.state === "uploading" && <div className="progress" role="progressbar" aria-valuenow={item.progress} aria-valuemin="0" aria-valuemax="100"><span style={{ width: `${item.progress}%` }} /></div>}
        {item.state === "checking" && <small className="muted"><Loader2 size={12} className="spin" /> Reading the order number…</small>}
        {item.message && <small className={item.state === "accepted" ? "muted" : "queue-msg"}>{item.message}</small>}
        {item.state === "mismatch" && item.printed && (
          <div className="row wrap">
            <button className="btn small" disabled={busy} onClick={() => onRetryWith(item.printed)}><RefreshCw size={14} />Upload under {item.printed}</button>
          </div>
        )}
      </td>
      <td className="queue-actions">
        {item.state === "accepted"
          ? <Link className="btn icon" title="Open in Safe Dig Validation" aria-label="Open in Safe Dig Validation" to={`/orders/${item.orderNo}?doc=${item.documentId}`}><Eye size={15} /></Link>
          : <button className="btn icon" title="Remove" aria-label={`Remove ${item.file.name}`} disabled={busy && item.state !== "mismatch"} onClick={onRemove}><Trash2 size={15} /></button>}
      </td>
    </tr>
  );
}

function UploadHistory({ refreshKey, onChanged }) {
  const toast = useToast();
  const [deleting, setDeleting] = useState(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const size = 10;
  const [data, reload] = useLoad(() => api.get(`/manual-uploads${query({ page, size, search })}`), [page, search, refreshKey]);
  useEffect(() => {
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, search]);
  const remove = async () => {
    try {
      await api.del(`/manual-uploads/${deleting.id}`);
      toast(`Deleted ${deleting.document_name}. You can upload the right document now.`);
      setDeleting(null);
      reload();
      onChanged();
    } catch (e) {
      toast(e.message, "err");
    }
  };
  return (
    <section className="card">
      <div className="card-head"><h2>Upload history</h2><span className="muted">Updates every 10 seconds while the agents work.</span></div>
      <div className="toolbar">
        <label className="search-box"><Search size={15} /><input placeholder="Search order or file name…" aria-label="Search uploads" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} /></label>
      </div>
      {!data ? <Spinner /> : (
        <>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Uploaded</th><th>Order No</th><th>Document</th><th>Type</th><th>Pages</th><th>Uploaded By</th>{SHOW_AGENT_STEP && <th>Agent Step</th>}<th>Validation</th><th>User Review & Confirmation</th><th>Upload Status</th><th>Actions</th></tr></thead>
              <tbody>
                {data.items.map((d) => {
                  const [stage, tone] = STAGE[d.pipeline_stage] || [d.pipeline_stage, "gray"];
                  const failure = d.pipeline_stage === "FAILED" && d.last_error && <small className="queue-msg" title={d.last_error}>{d.last_error}</small>;
                  return (
                    <tr key={d.id}>
                      <td>{fmtDateTime(d.received_at)}</td>
                      <td className="mono">{d.order_no}</td>
                      <td className="clip" title={d.original_name}>{d.document_name}</td>
                      <td>{d.doc_type ? <Badge value={TYPE_LABEL[d.doc_type] || d.doc_type} tone="slate" /> : <span className="muted">Classifying…</span>}</td>
                      <td>{d.page_count ?? "—"}</td>
                      <td className="clip" title={d.uploaded_by || ""}>{(d.uploaded_by || "").replace(/^Manual upload: /, "") || "—"}</td>
                      {SHOW_AGENT_STEP && <td><Badge value={stage} tone={tone} />{failure}</td>}
                      <td><Badge value={d.validation_status} />{!SHOW_AGENT_STEP && failure}</td>
                      <td><Badge value={d.confirmation_status} /></td>
                      <td><Badge value={d.upload_status} /></td>
                      <td>
                        <div className="row">
                          <Link className="btn icon" title="View in Safe Dig Validation" aria-label={`View order ${d.order_no}`} to={`/orders/${d.order_no}?doc=${d.id}`}><Eye size={16} /></Link>
                          <button className="btn icon delete" title={d.can_delete ? "Delete this upload" : "Can be deleted once the agents finish, and not after it is queued or sent to the client"}
                            aria-label={`Delete ${d.document_name}`} disabled={!d.can_delete} onClick={() => setDeleting(d)}><Trash2 size={16} /></button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {data.items.length === 0 && <tr><td colSpan={SHOW_AGENT_STEP ? 11 : 10} className="empty">{search ? "No uploads match your search." : "No manual uploads yet. Documents you upload above appear here and follow the same agents as mail."}</td></tr>}
              </tbody>
            </table>
          </div>
          <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
        </>
      )}
      {deleting && (
        <Modal title="Delete this upload?" onClose={() => setDeleting(null)}>
          <div className="stack">
            <p>Delete <b>{deleting.document_name}</b> from order <b className="mono">{deleting.order_no}</b>? The file, its answers and validation results are removed. The deletion is kept in the audit log.</p>
            {deleting.validation_status === "FAILED" && <p className="muted">Use this when the wrong document was uploaded, then upload the right one.</p>}
            <div className="row wrap">
              <button className="btn danger" onClick={remove}><Trash2 size={15} />Delete upload</button>
              <button className="btn" onClick={() => setDeleting(null)}>Cancel</button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}

export default function ManualUpload() {
  const toast = useToast();
  const [summary, reloadSummary] = useLoad(() => api.get("/manual-uploads/summary"), []);
  const [orderNo, setOrderNo] = useState("");
  const [ownerId, setOwnerId] = useState("");
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const timer = setInterval(reloadSummary, REFRESH_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!summary) return <Spinner />;
  const { counts, max_upload_mb: maxMb, uploader, can_choose_owner: canChooseOwner, owners } = summary;
  const owner = ownerId || uploader.id;
  const orderValid = ORDER_NO.test(orderNo.trim());
  const pending = items.filter((i) => (i.state === "waiting" || i.state === "error") && !i.blocked);
  const update = (id, patch) => setItems((all) => all.map((i) => (i.id === id ? { ...i, ...patch } : i)));

  const addFiles = (files) => {
    const added = [];
    for (const file of files) {
      if (items.some((i) => i.file.name === file.name && i.file.size === file.size && i.state !== "accepted")) continue;
      const base = { id: nextId++, file, documentName: stem(file.name), state: "waiting", progress: 0, message: "" };
      if (!/\.pdf$/i.test(file.name)) added.push({ ...base, state: "error", blocked: true, message: "Only PDF files can be uploaded." });
      else if (file.size > maxMb * 1024 * 1024) added.push({ ...base, state: "error", blocked: true, message: `File is larger than ${maxMb} MB.` });
      else added.push(base);
    }
    setItems((all) => [...all, ...added]);
  };

  const send = async (item, order) => {
    const form = new FormData();
    form.append("file", item.file);
    form.append("order_no", order);
    form.append("owner_user_id", owner);
    form.append("document_name", item.documentName.trim());
    update(item.id, { state: "uploading", progress: 0, message: "", orderNo: order });
    try {
      const response = await api.upload("/manual-uploads", form, (progress) => update(item.id, progress >= 100 ? { state: "checking", progress } : { progress }));
      const outcome = outcomeFor(response);
      update(item.id, outcome);
      return outcome.state === "accepted";
    } catch (e) {
      update(item.id, { state: "error", message: e.message });
      return false;
    }
  };

  const uploadAll = async () => {
    const order = orderNo.trim();
    if (!orderValid) { toast("Enter a valid order number first.", "err"); return; }
    const sendable = pending;
    if (sendable.length === 0) return;
    setBusy(true);
    let accepted = 0;
    for (const item of sendable) accepted += (await send(item, order)) ? 1 : 0;
    setBusy(false);
    reloadSummary();
    setRefreshKey((k) => k + 1);
    toast(accepted === sendable.length ? `${accepted} document(s) uploaded. The agents are processing them now.` : `${accepted} of ${sendable.length} document(s) uploaded. Check the files marked in red.`, accepted === sendable.length ? "ok" : "err");
  };

  const retryWith = async (item, printed) => {
    setBusy(true);
    const ok = await send(item, printed);
    setBusy(false);
    if (ok) { reloadSummary(); setRefreshKey((k) => k + 1); toast(`Uploaded under order ${printed}.`); }
  };

  const cards = [
    { label: "Uploaded Today", value: counts.uploaded_today, icon: FileUp, tone: "blue" },
    { label: "With the Agents", value: counts.in_progress, icon: Loader2, tone: "slate" },
    { label: "Awaiting Confirmation", value: counts.awaiting_confirmation, icon: ClipboardCheck, tone: "amber" },
    { label: "Ready for Upload", value: counts.ready_for_upload, icon: UploadCloud, tone: "teal" },
    { label: "Sent to Client", value: counts.sent_to_client, icon: CheckCircle2, tone: "green" },
    { label: "Needs Attention", value: counts.needs_attention, icon: AlertTriangle, tone: "red" },
  ];

  return (
    <>
      <PageHead title="Manually Downloaded Prints" subtitle="Safe Dig documents downloaded manually from other sites, such as DigDat. They go through the same agents and checks." />
      <div className="stats">
        {cards.map((c) => <div key={c.label} className={`stat ${c.tone}`}><c.icon size={20} /><div><strong>{c.value}</strong><span>{c.label}</span></div></div>)}
      </div>

      <section className="card">
        <div className="card-head"><h2>New upload</h2><span className="muted">Each document is checked against the order number you enter. The Classifier agent decides its type.</span></div>
        <div className="upload-form">
          <Field label="Order number" hint={orderNo && !orderValid ? "Use 4 to 30 letters, digits or hyphens." : "The order these documents belong to."}>
            <input value={orderNo} onChange={(e) => setOrderNo(e.target.value)} placeholder="e.g. 5003659058" className={orderNo && !orderValid ? "invalid" : ""} disabled={busy} required />
          </Field>
          {canChooseOwner ? (
            <Field label="Uploaded by" hint="Whose documents these are. They appear in that user's orders.">
              <select value={owner} onChange={(e) => setOwnerId(e.target.value)} disabled={busy}>
                {owners.map((u) => <option key={u.id} value={u.id}>{u.user_code} · {u.full_name}{u.id === uploader.id ? " (you)" : ""}</option>)}
              </select>
            </Field>
          ) : (
            <Field label="Uploaded by" hint="Your sign-in. You own these documents.">
              <div className="readonly-field"><UserRound size={16} /><span className="mono">{uploader.user_code}</span><span className="muted">{uploader.full_name}</span></div>
            </Field>
          )}
        </div>

        <div className="upload-drop"><Dropzone maxMb={maxMb} disabled={busy} onFiles={addFiles} /></div>

        {items.length > 0 && (
          <>
            <div className="table-wrap">
              <table className="queue">
                <thead><tr><th>File</th><th>Document name</th><th>Status</th><th aria-label="Actions" /></tr></thead>
                <tbody>
                  {items.map((item) => (
                    <QueueRow key={item.id} item={item} busy={busy}
                      onChange={(patch) => update(item.id, patch)}
                      onRemove={() => setItems((all) => all.filter((i) => i.id !== item.id))}
                      onRetryWith={(printed) => retryWith(item, printed)} />
                  ))}
                </tbody>
              </table>
            </div>
            <div className="upload-actions">
              <span className="muted">{pending.length} file(s) ready · {items.filter((i) => i.state === "accepted").length} uploaded</span>
              <div className="row wrap">
                <button className="btn" disabled={busy} onClick={() => setItems((all) => all.filter((i) => i.state !== "accepted"))}><X size={15} />Clear uploaded</button>
                <button className="btn" disabled={busy} onClick={() => setItems([])}><Trash2 size={15} />Clear all</button>
                <button className="btn primary" disabled={busy || !orderValid || pending.length === 0} onClick={uploadAll}>
                  {busy ? <Loader2 size={16} className="spin" /> : <Send size={16} />}{busy ? "Submitting…" : `Submit for Validation${pending.length ? ` (${pending.length})` : ""}`}
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      <UploadHistory refreshKey={refreshKey} onChanged={reloadSummary} />
    </>
  );
}
