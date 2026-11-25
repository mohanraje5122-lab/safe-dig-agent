import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Eye, UploadCloud } from "lucide-react";
import { api, query } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Badge, PageHead, Pagination, RefreshButton, Spinner, fmtDateTime, useLoad, useToast } from "../components/ui.jsx";

export default function Orders() {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const size = 10;
  const { can } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [data, reload] = useLoad(() => api.get(`/orders${query({ page, size, search })}`), [page, search]);
  const [config] = useLoad(() => api.get("/config"), []);
  if (!data || !config) return <Spinner />;
  const count = (n) => (n > 0 ? <b>{n}</b> : <span className="muted">0</span>);

  const upload = async (orderNo) => {
    try {
      const result = await api.post(`/orders/${orderNo}/upload`);
      toast(`${result.queued} document(s) queued for upload.`);
      reload();
    } catch (e) {
      toast(e.message, "err");
    }
  };

  return (
    <>
      <PageHead title="Safe Dig Validation" subtitle="Every order, with what has arrived and how far it has got."><RefreshButton onRefresh={reload} /></PageHead>
      <section className="card">
        <div className="card-head">
          <h2>Orders</h2>
          <input className="search" placeholder="Search order number…" aria-label="Search orders" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Order No</th><th>Received</th><th>LSBUD</th><th>Gas</th><th>Electric</th><th>Water</th><th>Other Documents</th><th>Documents</th><th>Overall Status</th><th>Action</th></tr></thead>
            <tbody>
              {data.items.map((o) => (
                <tr key={o.order_no} className="click" onClick={() => navigate(`/orders/${o.order_no}`)}>
                  <td className="mono"><Link to={`/orders/${o.order_no}`} onClick={(e) => e.stopPropagation()}>{o.order_no}</Link></td>
                  <td>{fmtDateTime(o.received_at)}</td>
                  <td>{count(o.lsbud)}</td><td>{count(o.gas)}</td><td>{count(o.electric)}</td><td>{count(o.water)}</td><td>{count(o.other)}</td><td><b>{o.documents}</b></td>
                  <td><Badge value={o.overall_status} /></td>
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="row">
                      <Link className="btn icon" aria-label={`View order ${o.order_no}`} to={`/orders/${o.order_no}`}><Eye size={16} /></Link>
                      {config.upload_mode === "MANUAL" && can("orders.upload") && <button className="btn primary small" disabled={o.ready === 0} onClick={() => upload(o.order_no)}><UploadCloud size={15} />Approve for Upload</button>}
                    </div>
                  </td>
                </tr>
              ))}
              {data.items.length === 0 && <tr><td colSpan="10" className="empty">No orders found.</td></tr>}
            </tbody>
          </table>
        </div>
        <Pagination page={data.page} size={data.size} total={data.total} onChange={setPage} />
      </section>
    </>
  );
}
