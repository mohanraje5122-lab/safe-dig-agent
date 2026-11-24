import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import Layout from "./components/Layout.jsx";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import ManualUpload from "./pages/ManualUpload.jsx";
import Orders from "./pages/Orders.jsx";
import Monitor from "./pages/Monitor.jsx";
import OrderDetail from "./pages/OrderDetail.jsx";
import Users from "./pages/admin/Users.jsx";
import Intake from "./pages/admin/Intake.jsx";
import Validation from "./pages/admin/Validation.jsx";
import Integration from "./pages/admin/Integration.jsx";
import AiSettings from "./pages/admin/AiSettings.jsx";
import AssetOwners from "./pages/admin/AssetOwners.jsx";
import Logs from "./pages/admin/Logs.jsx";

function Guard({ permission, children }) {
  const { can } = useAuth();
  return can(permission) ? children : <Navigate to="/" replace />;
}

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <div className="center-screen">Loading…</div>;
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/upload" element={<Guard permission="orders.manual_upload"><ManualUpload /></Guard>} />
        <Route path="/monitor" element={<Monitor />} />
        <Route path="/orders" element={<Orders />} />
        <Route path="/orders/:orderNo" element={<OrderDetail />} />
        <Route path="/admin/users" element={<Guard permission="admin.users"><Users /></Guard>} />
        <Route path="/admin/intake" element={<Guard permission="admin.intake"><Intake /></Guard>} />
        <Route path="/admin/validation" element={<Guard permission="admin.validation"><Validation /></Guard>} />
        <Route path="/admin/integration" element={<Guard permission="admin.integration"><Integration /></Guard>} />
        <Route path="/admin/ai" element={<Guard permission="admin.ai"><AiSettings /></Guard>} />
        <Route path="/admin/asset-owners" element={<Guard permission="admin.meta"><AssetOwners /></Guard>} />
        <Route path="/admin/logs" element={<Guard permission="admin.logs"><Logs /></Guard>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
