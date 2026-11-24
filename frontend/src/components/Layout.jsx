import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { Activity, Bot, Cable, ClipboardList, FileCheck2, FileUp, Inbox, KeyRound, LayoutDashboard, LogOut, Menu, Network, ScrollText, Users } from "lucide-react";
import { api } from "../api.js";
import { useAuth } from "../auth.jsx";
import { Field, Modal, useToast } from "./ui.jsx";

const MAIN = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/upload", label: "Prints - Manual Feed", icon: FileUp, permission: "orders.manual_upload" },
  { to: "/orders", label: "Safe Dig Validation", icon: ClipboardList },
  { to: "/monitor", label: "Live Monitor", icon: Activity },
];
const ADMIN = [
  { to: "/admin/users", label: "Users & Roles", icon: Users, permission: "admin.users" },
  { to: "/admin/intake", label: "Email & Paths", icon: Inbox, permission: "admin.intake" },
  { to: "/admin/validation", label: "Validation", icon: FileCheck2, permission: "admin.validation" },
  { to: "/admin/integration", label: "Integration", icon: Cable, permission: "admin.integration" },
  { to: "/admin/ai", label: "AI Settings", icon: Bot, permission: "admin.ai" },
  { to: "/admin/asset-owners", label: "Asset Owners", icon: Network, permission: "admin.meta" },
  { to: "/admin/logs", label: "Logs", icon: ScrollText, permission: "admin.logs" },
];

function ChangePassword({ forced, onClose }) {
  const { refresh } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const save = async (e) => {
    e.preventDefault();
    try {
      await api.post("/auth/change-password", form);
      await refresh();
      toast("Password changed.");
      onClose();
    } catch (err) {
      toast(err.message, "err");
    }
  };
  return (
    <Modal title={forced ? "Set a new password to continue" : "Change password"} onClose={forced ? () => { } : onClose}>
      <form onSubmit={save} className="stack">
        <Field label="Current password"><input type="password" required value={form.current_password} onChange={(e) => setForm({ ...form, current_password: e.target.value })} /></Field>
        <Field label="New password" hint="At least 10 characters with upper case, lower case and a number."><input type="password" required value={form.new_password} onChange={(e) => setForm({ ...form, new_password: e.target.value })} /></Field>
        <button className="btn primary">Save password</button>
      </form>
    </Modal>
  );
}

export default function Layout({ children }) {
  const { user, logout, can } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [changing, setChanging] = useState(false);
  const adminItems = ADMIN.filter((item) => can(item.permission));
  const link = (item) => (
    <NavLink key={item.to} to={item.to} end={item.end} onClick={() => setOpen(false)}><item.icon size={18} />{item.label}</NavLink>
  );
  return (
    <div className="shell">
      <aside className={open ? "open" : ""}>
        <div className="brand"><span className="logo">▲</span><div><b>SafeDig Agent</b><small>Document intelligence</small></div></div>
        <nav>
          {MAIN.filter((item) => !item.permission || can(item.permission)).map(link)}
          {adminItems.length > 0 && <div className="nav-label">Admin panel</div>}
          {adminItems.map(link)}
        </nav>
      </aside>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}
      <div className="main">
        <header className="topbar">
          <button className="btn icon ghost menu" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={20} /></button>
          <div className="spacer" />
          <div className="who"><b>{user.full_name}</b><small>{user.role}</small></div>
          <button className="btn icon ghost" title="Change password" aria-label="Change password" onClick={() => setChanging(true)}><KeyRound size={18} /></button>
          <button className="btn icon ghost" title="Sign out" aria-label="Sign out" onClick={() => { logout(); navigate("/login"); }}><LogOut size={18} /></button>
        </header>
        <main className="content">{children}</main>
      </div>
      {(changing || user.must_change_password) && <ChangePassword forced={user.must_change_password} onClose={() => setChanging(false)} />}
    </div>
  );
}
