import { useState } from "react";
import { api, query } from "../../api.js";
import { Badge, PageHead, Pagination, Spinner, Tabs, fmtDateTime, useLoad } from "../../components/ui.jsx";

const VIEWS = {
  intake: { path: "/admin/logs/intake", columns: ["Time", "Source", "File", "Sender", "Outcome", "Reason"],
    row: (r) => [fmtDateTime(r.created_at), r.source_name, r.file_name || r.subject || "—", r.sender || "—", <Badge key="o" value={r.outcome} />, r.reason] },
  uploads: { path: "/admin/logs/uploads", columns: ["Time", "Order", "Format", "Status", "HTTP", "Attempts", "By", "Response"],
    row: (r) => [fmtDateTime(r.created_at), r.order_no, r.upload_format, <Badge key="s" value={r.status} />, r.http_status ?? "—", r.attempts, r.triggered_by, r.response] },
  audit: { path: "/admin/logs/audit", columns: ["Time", "User", "Action", "Target"],
    row: (r) => [fmtDateTime(r.created_at), r.user_name || "—", r.action, r.entity || "—"] },
};

export default function Logs() {
  const [tab, setTab] = useState("intake");
  const [page, setPage] = useState(1);
  const size = 15;
  const view = VIEWS[tab];
  const [data] = useLoad(() => api.get(view.path + query({ page, size })), [tab, page]);
  return (
    <>
      <PageHead title="Logs" subtitle="What arrived, what was sent and who changed what." />
      <section className="card">
        <Tabs active={tab} onChange={(t) => { setTab(t); setPage(1); }} tabs={[{ key: "intake", label: "Intake" }, { key: "uploads", label: "Uploads" }, { key: "audit", label: "Audit" }]} />
        {!data ? <Spinner /> : (
          <>
            <div className="table-wrap">
              <table>
                <thead><tr>{view.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
                <tbody>
                  {data.items.map((r) => <tr key={r.id}>{view.row(r).map((cell, i) => <td key={i} className="wrap-text">{cell}</td>)}</tr>)}
                  {data.items.length === 0 && <tr><td colSpan={view.columns.length} className="empty">Nothing recorded yet.</td></tr>}
                </tbody>
              </table>
            </div>
            <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
          </>
        )}
      </section>
    </>
  );
}
