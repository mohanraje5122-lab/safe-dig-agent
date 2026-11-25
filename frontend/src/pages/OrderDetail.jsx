import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Check, CheckCheck, Edit3, ExternalLink, FileText, Mail, RefreshCw, UploadCloud, X } from "lucide-react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import EmailContent from "../components/EmailContent.jsx";
import PdfViewer from "../components/PdfViewer.jsx";
import { Badge, Field, Modal, PageHead, RefreshButton, Spinner, Tabs, fmtDate, fmtDateTime, useLoad, useToast } from "../components/ui.jsx";

const REFRESH_MS = 8000;
const PDF_TAB_LIFETIME_MS = 5 * 60 * 1000; // the new tab keeps the PDF; the browser copy is released after this

/** Opens the document's PDF in a new browser tab. The tab is opened first, so pop-up blockers allow it. */
async function openPdfInNewTab(documentId, toast) {
  const tab = window.open("", "_blank");
  try {
    const url = await api.blobUrl(`/documents/${documentId}/file`);
    if (tab) tab.location.href = url;
    else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), PDF_TAB_LIFETIME_MS);
  } catch (e) {
    tab?.close();
    toast(e.message, "err");
  }
}

function CorrectAll({ questions, onConfirmAll }) {
  const open = questions.filter((q) => !q.user_decision);
  const confirmable = open.filter((q) => q.scan_answer !== "Unknown");
  if (open.length === 0) return null;
  return (
    <div className="correct-all">
      <span className="muted">
        {confirmable.length > 0 ? `${confirmable.length} question(s) not confirmed yet.` : ""}
        {open.length > confirmable.length ? ` ${open.length - confirmable.length} need a Yes or No answer first.` : ""}
      </span>
      <button className="btn primary" disabled={confirmable.length === 0} onClick={onConfirmAll}><CheckCheck size={16} />Correct All</button>
    </div>
  );
}

function QuestionCard({ question, canConfirm, locked, onDecide, onShowPage }) {
  const [wrong, setWrong] = useState(false);
  const [answer, setAnswer] = useState(question.scan_answer === "Yes" ? "No" : "Yes");
  const [comment, setComment] = useState("");
  const [page, setPage] = useState("");
  const pages = [...new Set((question.evidence || []).map((e) => e.page))].sort((a, b) => a - b);
  const unknown = question.scan_answer === "Unknown";

  const submitWrong = () => onDecide({ is_correct: false, correct_answer: answer, comment, page: page ? Number(page) : null }).then(() => setWrong(false));

  return (
    <article className={`question ${question.user_decision ? "done" : ""}`}>
      <div className="q-top">
        <p>{question.question}</p>
        <Badge value={question.final_answer || question.scan_answer} />
      </div>
      <div className="q-meta">
        <span>Scan: <b>{question.scan_answer}</b></span>
        <span>{Math.round(question.confidence * 100)}% confidence</span>
        <span>{question.source}</span>
        {pages.map((p) => <button key={p} className="link" onClick={() => onShowPage(p)}>Page {p}</button>)}
      </div>
      <p className="q-reason">{question.reason}</p>
      {question.user_decision === "INCORRECT" && <p className="q-reason"><b>Reviewer:</b> {question.user_comment}{question.location_page ? ` (page ${question.location_page})` : ""}</p>}
      {canConfirm && !locked && !wrong && (
        <div className="row">
          {unknown ? (
            <>
              <button className="btn small" onClick={() => onDecide({ is_correct: true, correct_answer: "Yes" })}>Answer Yes</button>
              <button className="btn small" onClick={() => onDecide({ is_correct: true, correct_answer: "No" })}>Answer No</button>
            </>
          ) : (
            <>
              <button className={`btn small ${question.user_decision === "CORRECT" ? "ok" : ""}`} onClick={() => onDecide({ is_correct: true })}><Check size={15} />Correct</button>
              <button className={`btn small ${question.user_decision === "INCORRECT" ? "bad" : ""}`} onClick={() => setWrong(true)}><X size={15} />Incorrect</button>
            </>
          )}
        </div>
      )}
      {wrong && (
        <div className="stack correction">
          <div className="grid-2">
            <Field label="Correct answer"><select value={answer} onChange={(e) => setAnswer(e.target.value)}><option>Yes</option><option>No</option></select></Field>
            <Field label="Page number (optional)"><input type="number" min="1" value={page} onChange={(e) => setPage(e.target.value)} /></Field>
          </div>
          <Field label="Detailed comment (helps future scans)" hint="Say exactly where the pipe, cable or symbol is. This trains future scans.">
            <textarea rows="3" value={comment} onChange={(e) => setComment(e.target.value)} placeholder="e.g. Amber line runs along the north edge of the map, top right of page 2" />
          </Field>
          <div className="row">
            <button className="btn primary small" disabled={!comment.trim()} onClick={submitWrong}>Save correction</button>
            <button className="btn small" onClick={() => setWrong(false)}>Cancel</button>
          </div>
        </div>
      )}
    </article>
  );
}

function EditFields({ document, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ asset_owner: document.asset_owner || "", date_requested: document.date_requested || "", scheme_ref: document.scheme_ref || "", order_no: document.order_no || "" });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async (e) => {
    e.preventDefault();
    try {
      await api.put(`/documents/${document.id}/fields`, { asset_owner: form.asset_owner || null, date_requested: form.date_requested || null, scheme_ref: form.scheme_ref || null, order_no: form.order_no || null });
      toast("Saved. Validation will run again.");
      onSaved();
      onClose();
    } catch (err) {
      toast(err.message, "err");
    }
  };
  return (
    <Modal title="Correct extracted details" onClose={onClose}>
      <form className="stack" onSubmit={save}>
        <Field label="Asset owner"><input value={form.asset_owner} onChange={set("asset_owner")} /></Field>
        <Field label="Date requested"><input type="date" value={form.date_requested} onChange={set("date_requested")} /></Field>
        <Field label="Scheme / Reference"><input value={form.scheme_ref} onChange={set("scheme_ref")} /></Field>
        <button className="btn primary">Save and revalidate</button>
      </form>
    </Modal>
  );
}

function EmailView({ document, onClose }) {
  return <Modal title="Original email" wide onClose={onClose}><EmailContent documentId={document.id} /></Modal>;
}

function DocumentFacts({ document }) {
  const extracted = document.extracted || {};
  const facts = document.doc_type === "LSBUD"
    ? [["Start date", fmtDate(extracted.start_date)], ["End date", fmtDate(extracted.end_date)], ["Date of enquiry", extracted.date_of_enquiry], ["Scheme/Reference", extracted.scheme_reference]]
    : [["Date requested", fmtDate(document.date_requested)], ["Scheme/Reference", document.scheme_ref], ["Asset owner", document.asset_owner]];
  return <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}</dl>;
}

export default function OrderDetail() {
  const { orderNo } = useParams();
  const [params] = useSearchParams();
  const { can } = useAuth();
  const toast = useToast();
  const [data, reload] = useLoad(() => api.get(`/orders/${orderNo}`), [orderNo]);
  const [config] = useLoad(() => api.get("/config"), []);
  const [selected, setSelected] = useState(params.get("doc"));
  const [viewPage, setViewPage] = useState(1);
  const [logTab, setLogTab] = useState("agents");
  const [editing, setEditing] = useState(null);
  const [viewingEmail, setViewingEmail] = useState(null);

  useEffect(() => {
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderNo]);

  const current = useMemo(() => {
    if (!data) return null;
    return data.documents.find((d) => d.id === selected) || data.documents.find((d) => d.questions.length && d.confirmation_status === "PENDING") || data.documents[0];
  }, [data, selected]);

  if (!data || !config) return <Spinner />;
  const { order, documents, lsbud_owners: owners } = data;
  const manual = config.upload_mode === "MANUAL";
  const ready = documents.filter((d) => d.upload_status === "READY" || d.upload_status === "FAILED").length;
  const canConfirm = can("orders.confirm");
  const locked = ["UPLOADED", "UPLOADING", "QUEUED"].includes(current.upload_status);

  const choose = (id) => { setSelected(id); setViewPage(1); };
  const perform = async (action, message) => {
    try {
      await action();
      if (message) toast(message);
      reload();
    } catch (e) {
      toast(e.message, "err");
    }
  };
  const decide = (question) => (body) => perform(() => api.post(`/documents/${current.id}/questions/${question.question_key}/confirm`, body));
  const confirmAll = async () => {
    try {
      const result = await api.post(`/documents/${current.id}/questions/confirm-all`);
      toast(`${result.confirmed} question(s) marked correct.${result.needs_answer ? ` ${result.needs_answer} still need a Yes or No answer.` : ""}`);
      reload();
    } catch (e) {
      toast(e.message, "err");
    }
  };

  return (
    <>
      <PageHead title={`Order ${orderNo}`} subtitle={`${documents.length} document(s) received`}>
        <Link className="btn" to="/orders"><ArrowLeft size={16} />Orders</Link>
        <RefreshButton onRefresh={reload} />
        {manual && can("orders.upload") && <button className="btn primary" disabled={ready === 0} onClick={() => perform(() => api.post(`/orders/${orderNo}/upload`), "Queued for upload.")}><UploadCloud size={16} />Approve for Upload{ready > 0 ? ` (${ready})` : ""}</button>}
      </PageHead>

      <section className="card">
        <div className="card-head"><h2>Order information</h2></div>
        <dl className="facts wide">
          <div><dt>LSBUD reference</dt><dd>{order?.lsbud_ref || "—"}</dd></div>
          <div><dt>Start date</dt><dd>{fmtDate(order?.start_date)}</dd></div>
          <div><dt>End date</dt><dd>{fmtDate(order?.end_date)}</dd></div>
          <div><dt>Date of enquiry</dt><dd>{fmtDateTime(order?.date_of_enquiry)}</dd></div>
          <div><dt>Site location</dt><dd>{order?.site_location || "—"}</dd></div>
        </dl>
        {owners.length > 0 && (
          <div className="table-wrap tight">
            <table>
              <thead><tr><th>Asset Owner</th><th>Asset Type</th><th>Phone/Email</th><th>Emergency Only</th><th>Status</th></tr></thead>
              <tbody>{owners.map((o) => <tr key={o.id}><td>{o.asset_owner}</td><td>{o.asset_type || "—"}</td><td>{o.phone_email || "—"}</td><td>{o.emergency_only || "—"}</td><td>{o.status || "—"}</td></tr>)}</tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <div className="card-head"><h2>Documents</h2></div>
        <div className="table-wrap tight">
          <table>
            <thead><tr><th>Type</th><th>Name</th><th>Asset Owner</th><th>Pages</th><th>HTP Team</th><th>OCR</th><th>Validation</th><th>Confirmation</th><th>Upload</th><th>Actions</th></tr></thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id} className={`click ${d.id === current.id ? "selected" : ""}`} onClick={() => choose(d.id)}>
                  <td><Badge value={d.doc_type} tone="slate" /></td>
                  <td className="clip" title={d.original_name}>{d.document_name || d.original_name}</td>
                  <td className="clip" title={d.asset_owner || ""}>{d.asset_owner || "—"}</td>
                  <td>{d.page_count ?? "—"}</td>
                  <td>{d.htp_required === null ? <span className="muted">—</span> : <Badge value={d.htp_required ? "Yes" : "No"} />}</td>
                  <td><Badge value={d.ocr_status} /></td><td><Badge value={d.validation_status} /></td><td><Badge value={d.confirmation_status} /></td><td><Badge value={d.upload_status} /></td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row">
                      <button className="btn icon" title="View" aria-label="View document" onClick={() => choose(d.id)}><FileText size={15} /></button>
                      {d.source_type === "EMAIL" && <button className="btn icon" title="View email" aria-label="View original email" onClick={() => setViewingEmail(d)}><Mail size={15} /></button>}
                      {canConfirm && <button className="btn icon" title="Correct details" aria-label="Correct details" onClick={() => setEditing(d)}><Edit3 size={15} /></button>}
                      {can("orders.reprocess") && <button className="btn icon" title="Reprocess" aria-label="Reprocess document" disabled={locked && d.id === current.id} onClick={() => perform(() => api.post(`/documents/${d.id}/reprocess`), "Sent back through the agents.")}><RefreshCw size={15} /></button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <div className="card-head">
          <div><h2>Validation Questionnaire</h2><p className="muted">{current.document_name || current.original_name} · {current.doc_type}</p></div>
          <div className="row wrap">
            {current.htp_required !== null && <div className="htp">HTP Team Required <Badge value={current.htp_required ? "Yes" : "No"} /></div>}
            <button className="btn small" title="Open the PDF in a new tab" onClick={() => openPdfInNewTab(current.id, toast)}><ExternalLink size={15} />Open PDF in new tab</button>
          </div>
        </div>
        <div className="review">
          <div className="review-left">
            <DocumentFacts document={current} />
            {current.last_error && <div className="alert err">{current.last_error}</div>}
            {current.questions.length === 0 && <p className="muted pad">This document type has no questions to confirm.</p>}
            {current.questions.map((q) => <QuestionCard key={q.question_key + q.user_decision} question={q} canConfirm={canConfirm} locked={locked} onDecide={decide(q)} onShowPage={setViewPage} />)}
            {canConfirm && !locked && <CorrectAll questions={current.questions} onConfirmAll={confirmAll} />}
          </div>
          <div className="review-right"><PdfViewer documentId={current.id} page={viewPage} /></div>
        </div>
      </section>

      <section className="card">
        <Tabs active={logTab} onChange={setLogTab} tabs={[{ key: "agents", label: "Agent activity" }, { key: "issues", label: `Validation issues (${data.validation_issues.length})` }, { key: "uploads", label: "Upload history" }]} />
        <div className="table-wrap tight">
          {logTab === "agents" && (
            <table><thead><tr><th>Time</th><th>Document</th><th>Agent</th><th>Status</th><th>Tool calls</th><th>AI tokens</th><th>Summary</th></tr></thead>
              <tbody>{data.agent_runs.map((r) => <tr key={r.id}><td className="nowrap">{fmtDateTime(r.started_at)}</td><td className="clip">{r.document_name}</td><td className="nowrap">{r.agent}</td><td><Badge value={r.status} /></td><td>{r.tool_calls}</td><td>{r.llm_tokens}</td><td className="wrap-text">{r.summary}</td></tr>)}</tbody></table>
          )}
          {logTab === "issues" && (
            <table><thead><tr><th>Document</th><th>Severity</th><th>Message</th></tr></thead>
              <tbody>{data.validation_issues.map((i) => <tr key={i.id}><td className="clip">{i.document_name}</td><td><Badge value={i.severity} /></td><td className="wrap-text">{i.message}</td></tr>)}
                {data.validation_issues.length === 0 && <tr><td colSpan="3" className="empty">No issues.</td></tr>}</tbody></table>
          )}
          {logTab === "uploads" && (
            <table><thead><tr><th>Time</th><th>Format</th><th>Status</th><th>HTTP</th><th>Attempts</th><th>Documents</th><th>By</th><th>Response</th></tr></thead>
              <tbody>{data.upload_logs.map((u) => <tr key={u.id}><td className="nowrap">{fmtDateTime(u.created_at)}</td><td>{u.upload_format}</td><td><Badge value={u.status} /></td><td>{u.http_status ?? "—"}</td><td>{u.attempts}</td><td>{u.documents}</td><td>{u.triggered_by}</td><td className="wrap-text">{u.response}</td></tr>)}
                {data.upload_logs.length === 0 && <tr><td colSpan="8" className="empty">Nothing uploaded yet.</td></tr>}</tbody></table>
          )}
        </div>
      </section>
      {editing && <EditFields document={editing} onClose={() => setEditing(null)} onSaved={reload} />}
      {viewingEmail && <EmailView document={viewingEmail} onClose={() => setViewingEmail(null)} />}
    </>
  );
}
