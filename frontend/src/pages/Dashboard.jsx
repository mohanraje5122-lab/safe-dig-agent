import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, CheckCircle2, ClipboardCheck, Eye, FileStack, Hash, ListPlus, UploadCloud } from "lucide-react";
import { api, query } from "../api.js";
import { useAuth } from "../auth.jsx";
import AssignOrder from "../components/AssignOrder.jsx";
import { Badge, PageHead, Pagination, RefreshButton, Spinner, fmtDate, useLoad } from "../components/ui.jsx";

const REFRESH_MS = 15000;

export default function Dashboard() {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [docType, setDocType] = useState("");
  const [missingOrder, setMissingOrder] = useState(false);
  const [assigning, setAssigning] = useState(null);
  const { can } = useAuth();
  const size = 10;
  const [summary, reloadSummary] = useLoad(() => api.get("/dashboard/summary"), []);
  const [config] = useLoad(() => api.get("/config"), []);
  const [grid, reloadGrid] = useLoad(() => api.get(`/dashboard/documents${query({ page, size, search, doc_type: docType, missing_order: missingOrder || "" })}`), [page, search, docType, missingOrder]);

  useEffect(() => {
    const timer = setInterval(() => { reloadSummary(); reloadGrid(); }, REFRESH_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const reload = () => { reloadSummary(); reloadGrid(); };
  const toggleMissingOrder = () => { setMissingOrder(!missingOrder); setPage(1); };

  if (!summary || !grid || !config) return <Spinner />;
  const manual = config.upload_mode === "MANUAL";
  const cards = [
    { label: "Total Orders", value: summary.total_orders, icon: Hash, tone: "slate" },
    { label: "Documents Received", value: summary.documents_received, icon: FileStack, tone: "blue" },
    ...(manual ? [
      { label: "Awaiting Validation", value: summary.awaiting_validation, icon: ClipboardCheck, tone: "amber" },
      { label: "Ready for Upload", value: summary.ready_for_upload, icon: UploadCloud, tone: "teal" },
    ] : []),
    { label: "Successfully Uploaded", value: summary.successfully_uploaded, icon: CheckCircle2, tone: "green" },
    { label: "Failed / Exceptions", value: summary.failed_exceptions, icon: AlertTriangle, tone: "red" },
    { label: "Needs Order Number", value: summary.needs_order_number, icon: ListPlus, tone: "amber", onClick: toggleMissingOrder, active: missingOrder },
  ];
  return (
    <>
      <PageHead title="Dashboard" subtitle="Live view of the documents received for your orders."><RefreshButton onRefresh={reload} /></PageHead>
      <div className="stats">
        {cards.map((c) => (
          c.onClick
            ? <button key={c.label} type="button" className={`stat ${c.tone} clickable ${c.active ? "active" : ""}`} aria-pressed={c.active} title={c.active ? "Show all documents" : "Show only documents without an order number"} onClick={c.onClick}><c.icon size={20} /><div><strong>{c.value}</strong><span>{c.label}</span></div></button>
            : <div key={c.label} className={`stat ${c.tone}`}><c.icon size={20} /><div><strong>{c.value}</strong><span>{c.label}</span></div></div>
        ))}
      </div>
      <section className="card">
        <div className="card-head">
          <h2>{missingOrder ? "Documents without an order number" : "Documents"}</h2>
          <div className="row wrap">
            <input className="search" placeholder="Search order, owner, sender…" aria-label="Search documents" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
            <select aria-label="Filter by document type" value={docType} onChange={(e) => { setDocType(e.target.value); setPage(1); }}>
              <option value="">All types</option>{["LSBUD", "GAS", "ELECTRIC", "WATER", "OTHER"].map((t) => <option key={t}>{t}</option>)}
            </select>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Order No</th><th>Document Type</th><th>Asset Owner</th><th>Date Requested</th><th>Sender</th><th>Receiver</th><th>OCR Status</th><th>Validation</th><th>User Confirmation</th><th>Upload Status</th><th>View</th></tr></thead>
            <tbody>
              {grid.items.map((d) => (
                <tr key={d.id}>
                  <td className="mono">
                    {d.order_no || (can("orders.confirm") && ["DONE", "FAILED"].includes(d.pipeline_stage)
                      ? <button className="btn small assign" onClick={() => setAssigning(d)}><ListPlus size={14} />Assign</button>
                      : "—")}
                  </td>
                  <td>{d.doc_type ? <Badge value={d.doc_type} tone="slate" /> : <span className="muted">Classifying…</span>}</td>
                  <td className="clip" title={d.asset_owner || ""}>{d.asset_owner || "—"}</td>
                  <td>{fmtDate(d.date_requested)}</td>
                  <td className="clip" title={d.sender || ""}>{d.sender || "—"}</td>
                  <td className="clip" title={d.receiver || ""}>{d.receiver || "—"}</td>
                  <td><Badge value={d.ocr_status} /></td>
                  <td><Badge value={d.validation_status} /></td>
                  <td><Badge value={d.confirmation_status} /></td>
                  <td><Badge value={d.upload_status} /></td>
                  <td>{d.order_no && <Link className="btn icon" aria-label={`View order ${d.order_no}`} to={`/orders/${d.order_no}?doc=${d.id}`}><Eye size={16} /></Link>}</td>
                </tr>
              ))}
              {grid.items.length === 0 && <tr><td colSpan="11" className="empty">{missingOrder ? "Every document has an order number." : "No documents yet. They appear here as soon as mail or folder files arrive."}</td></tr>}
            </tbody>
          </table>
        </div>
        <Pagination page={grid.page} size={grid.size} total={grid.total} onChange={setPage} />
      </section>
      {assigning && <AssignOrder document={assigning} onClose={() => setAssigning(null)} onSaved={reload} />}
    </>
  );
}
