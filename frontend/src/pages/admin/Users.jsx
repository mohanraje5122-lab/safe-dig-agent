import { useMemo, useState } from "react";
import { Check, KeyRound, Lock, Pencil, Plus, Search, ShieldCheck, Users as UsersIcon, Wand2 } from "lucide-react";
import { api, query } from "../../api.js";
import { Badge, Field, Modal, PageHead, Pagination, Spinner, Tabs, Toggle, fmtDateTime, useLoad, useToast } from "../../components/ui.jsx";

function PasswordNotice({ info, onClose }) {
  return (
    <Modal title="Temporary password" onClose={onClose}>
      <div className="stack">
        <p>Give this password to <b>{info.email}</b>. It is shown only once, and they must change it at first sign-in.</p>
        <code className="secret">{info.password}</code>
        <button className="btn" onClick={() => navigator.clipboard.writeText(info.password)}>Copy</button>
      </div>
    </Modal>
  );
}

function UserForm({ user, roles, onClose, onDone }) {
  const toast = useToast();
  const [form, setForm] = useState(user || { user_code: "", full_name: "", email: "", role_id: roles[0]?.id, password: "", is_active: true });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const generate = async () => setForm({ ...form, password: (await api.get("/admin/users/generate-password")).password });

  const save = async (e) => {
    e.preventDefault();
    try {
      if (user) {
        await api.put(`/admin/users/${user.id}`, { user_code: form.user_code, full_name: form.full_name, email: form.email, role_id: Number(form.role_id), is_active: form.is_active });
        toast("User updated.");
        onDone();
      } else {
        const result = await api.post("/admin/users", { ...form, role_id: Number(form.role_id), password: form.password || null });
        onDone({ email: form.email, password: result.password });
      }
      onClose();
    } catch (err) {
      toast(err.message, "err");
    }
  };

  return (
    <Modal title={user ? "Edit user" : "Add user"} onClose={onClose} wide>
      <form className="stack" onSubmit={save}>
        <div className="grid-2">
          <Field label="Full name"><input required value={form.full_name} onChange={set("full_name")} /></Field>
          <Field label="Email"><input type="email" required value={form.email} onChange={set("email")} /></Field>
          <Field label="User ID" hint="Used in folder file names: OrderNo_DocumentName_UserId. No spaces or underscores."><input required value={form.user_code} onChange={set("user_code")} /></Field>
          <Field label="Role"><select value={form.role_id} onChange={set("role_id")}>{roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
          {!user && (
            <Field label="Password" hint="Leave blank to generate one automatically.">
              <div className="row"><input value={form.password} onChange={set("password")} /><button type="button" className="btn" onClick={generate}><Wand2 size={15} />Generate</button></div>
            </Field>
          )}
          {user && <Toggle label="Active" hint="Inactive users cannot sign in." checked={form.is_active} onChange={(v) => setForm({ ...form, is_active: v })} />}
        </div>
        <div className="row"><button className="btn primary">Save</button><button type="button" className="btn" onClick={onClose}>Cancel</button></div>
      </form>
    </Modal>
  );
}

/** Users: one toolbar row with search and filters, then a compact paged table. */
function UsersTab({ roles, onEdit, onReset, reloadKey }) {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [roleId, setRoleId] = useState("");
  const [status, setStatus] = useState("");
  const size = 10;
  const [users] = useLoad(() => api.get(`/admin/users${query({ page, size, search, role_id: roleId, active: status })}`), [page, search, roleId, status, reloadKey]);
  const filter = (setter) => (e) => { setter(e.target.value); setPage(1); };
  const filtered = search || roleId || status;

  return (
    <>
      <div className="toolbar">
        <label className="search-box"><Search size={15} aria-hidden="true" /><input aria-label="Search users" placeholder="Search name, email or user ID" value={search} onChange={filter(setSearch)} /></label>
        <select aria-label="Filter by role" value={roleId} onChange={filter(setRoleId)}>
          <option value="">All roles</option>
          {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
        <div className="segmented" role="group" aria-label="Filter by status">
          {[["", "All"], ["true", "Active"], ["false", "Inactive"]].map(([value, label]) => (
            <button key={label} type="button" className={status === value ? "on" : ""} aria-pressed={status === value} onClick={() => { setStatus(value); setPage(1); }}>{label}</button>
          ))}
        </div>
        {filtered && <button type="button" className="link" onClick={() => { setSearch(""); setRoleId(""); setStatus(""); setPage(1); }}>Clear filters</button>}
        <span className="spacer" />
        {users && <span className="muted">{users.total} user{users.total === 1 ? "" : "s"}</span>}
      </div>
      {!users ? <Spinner /> : (
        <>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Email</th><th>User ID</th><th>Role</th><th>Status</th><th>Last sign-in</th><th>Actions</th></tr></thead>
              <tbody>
                {users.items.map((u) => (
                  <tr key={u.id}>
                    <td><b>{u.full_name}</b></td><td>{u.email}</td><td className="mono">{u.user_code}</td><td><Badge value={u.role_name} tone="slate" /></td>
                    <td><Badge value={u.is_active ? "Active" : "Inactive"} tone={u.is_active ? "green" : "gray"} />{u.must_change_password && <small className="tag-note">Password change due</small>}</td>
                    <td className="nowrap">{fmtDateTime(u.last_login_at)}</td>
                    <td><div className="row">
                      <button className="btn icon" title="Edit" aria-label={`Edit ${u.full_name}`} onClick={() => onEdit(u)}><Pencil size={15} /></button>
                      <button className="btn icon" title="Reset password" aria-label={`Reset password for ${u.full_name}`} onClick={() => onReset(u)}><KeyRound size={15} /></button>
                    </div></td>
                  </tr>
                ))}
                {users.items.length === 0 && <tr><td colSpan={7} className="empty">No users match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
          <Pagination page={users.page} size={users.size} total={users.total} onChange={setPage} />
        </>
      )}
    </>
  );
}

const SHOW = [["all", "All"], ["on", "Granted"], ["off", "Not granted"]];

/** Roles: pick a role on the left; its permissions sit beside it, one column per category. */
function RolesTab({ data, reload }) {
  const toast = useToast();
  const [selectedId, setSelectedId] = useState(data.roles[0]?.id);
  const [view, setView] = useState("edit");
  const [text, setText] = useState("");
  const [show, setShow] = useState("all");
  const [saving, setSaving] = useState(false);
  const role = data.roles.find((r) => r.id === selectedId) || data.roles[0];
  const total = data.permissions.length;
  const locked = role.code === "ADMIN";

  const groups = useMemo(() => {
    const needle = text.trim().toLowerCase();
    const all = data.permissions.reduce((acc, p) => ({ ...acc, [p.category]: [...(acc[p.category] || []), p] }), {});
    return Object.entries(all).map(([category, list]) => ({
      category,
      list,
      visible: list.filter((p) => {
        const granted = role.permissions.includes(p.code);
        const matches = !needle || p.description.toLowerCase().includes(needle) || p.code.toLowerCase().includes(needle);
        return matches && (show === "all" || (show === "on") === granted);
      }),
    }));
  }, [data.permissions, role, text, show]);

  const save = async (target, permissions) => {
    setSaving(true);
    try {
      await api.put(`/admin/roles/${target.id}/permissions`, { permissions });
      reload();
    } catch (e) {
      toast(e.message, "err");
    } finally {
      setSaving(false);
    }
  };
  const toggle = (target, code, on) => save(target, on ? [...target.permissions, code] : target.permissions.filter((c) => c !== code));
  const setGroup = (list, on) => {
    const codes = list.map((p) => p.code);
    save(role, on ? [...new Set([...role.permissions, ...codes])] : role.permissions.filter((c) => !codes.includes(c)));
  };
  const visibleCount = groups.reduce((n, g) => n + g.visible.length, 0);

  return (
    <>
      <div className="toolbar">
        <div className="segmented" role="group" aria-label="View">
          <button type="button" className={view === "edit" ? "on" : ""} aria-pressed={view === "edit"} onClick={() => setView("edit")}>Edit by role</button>
          <button type="button" className={view === "compare" ? "on" : ""} aria-pressed={view === "compare"} onClick={() => setView("compare")}>Compare roles</button>
        </div>
        <label className="search-box"><Search size={15} aria-hidden="true" /><input aria-label="Search permissions" placeholder="Search permissions" value={text} onChange={(e) => setText(e.target.value)} /></label>
        {view === "edit" && (
          <div className="segmented" role="group" aria-label="Show permissions">
            {SHOW.map(([value, label]) => <button key={value} type="button" className={show === value ? "on" : ""} aria-pressed={show === value} onClick={() => setShow(value)}>{label}</button>)}
          </div>
        )}
        <span className="spacer" />
        {saving && <span className="muted">Saving…</span>}
      </div>

      {view === "compare" ? <CompareRoles data={data} text={text} onToggle={toggle} /> : (
        <div className="role-layout">
          <nav className="role-list" aria-label="Roles">
            {data.roles.map((r) => (
              <button key={r.id} type="button" className={`role-item ${r.id === role.id ? "selected" : ""}`} aria-current={r.id === role.id} onClick={() => setSelectedId(r.id)}>
                <span className="role-name">{r.code === "ADMIN" ? <Lock size={14} aria-hidden="true" /> : <ShieldCheck size={14} aria-hidden="true" />}{r.name}</span>
                <span className="role-meta"><UsersIcon size={12} aria-hidden="true" />{r.user_count} user{r.user_count === 1 ? "" : "s"} · {r.permissions.length}/{total} permissions</span>
                <span className="meter" aria-hidden="true"><i style={{ width: `${(r.permissions.length / total) * 100}%` }} /></span>
              </button>
            ))}
          </nav>

          <section className="role-detail" aria-label={`${role.name} permissions`}>
            <div className="role-head">
              <div><h2>{role.name}</h2><p className="muted">{role.description}</p></div>
              <Badge value={`${role.permissions.length} of ${total} granted`} tone="teal" />
            </div>
            {locked && <p className="note">The Administrator role always has every permission, so it cannot be edited.</p>}
            {visibleCount === 0 ? <div className="empty-pane">No permissions match.</div> : (
              <div className="perm-groups">
                {groups.filter((g) => g.visible.length > 0).map((g) => {
                  const granted = g.list.filter((p) => role.permissions.includes(p.code)).length;
                  return (
                    <div key={g.category} className="perm-group">
                      <div className="perm-group-head">
                        <b>{g.category}</b><small>{granted}/{g.list.length}</small>
                        <span className="spacer" />
                        {!locked && <>
                          <button type="button" className="link" disabled={saving || granted === g.list.length} onClick={() => setGroup(g.list, true)}>Select all</button>
                          <button type="button" className="link" disabled={saving || granted === 0} onClick={() => setGroup(g.list, false)}>Clear</button>
                        </>}
                      </div>
                      {g.visible.map((p) => {
                        const on = role.permissions.includes(p.code);
                        return (
                          <label key={p.code} className={`perm ${on ? "on" : ""} ${locked ? "locked" : ""}`}>
                            <input type="checkbox" checked={on} disabled={locked || saving} onChange={(e) => toggle(role, p.code, e.target.checked)} />
                            <span><b>{p.description}</b><small className="mono-code">{p.code}</small></span>
                            {on && <Check size={14} className="perm-tick" aria-hidden="true" />}
                          </label>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}

/** Every role side by side, for checking differences at a glance. */
function CompareRoles({ data, text, onToggle }) {
  const needle = text.trim().toLowerCase();
  const rows = data.permissions.filter((p) => !needle || p.description.toLowerCase().includes(needle) || p.code.toLowerCase().includes(needle));
  const grouped = rows.reduce((acc, p) => ({ ...acc, [p.category]: [...(acc[p.category] || []), p] }), {});
  return (
    <div className="table-wrap">
      <table className="matrix">
        <thead><tr><th>Permission</th>{data.roles.map((r) => <th key={r.id} className="center">{r.name}</th>)}</tr></thead>
        <tbody>
          {Object.entries(grouped).flatMap(([category, list]) => [
            <tr key={category} className="group"><td colSpan={data.roles.length + 1}>{category}</td></tr>,
            ...list.map((p) => (
              <tr key={p.code}>
                <td>{p.description}</td>
                {data.roles.map((r) => (
                  <td key={r.id} className="center">
                    <input type="checkbox" aria-label={`${r.name}: ${p.description}`} checked={r.permissions.includes(p.code)} disabled={r.code === "ADMIN"} onChange={(e) => onToggle(r, p.code, e.target.checked)} />
                  </td>
                ))}
              </tr>
            )),
          ])}
          {rows.length === 0 && <tr><td colSpan={data.roles.length + 1} className="empty">No permissions match.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export default function Users() {
  const toast = useToast();
  const [tab, setTab] = useState("users");
  const [editing, setEditing] = useState(undefined);
  const [notice, setNotice] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [roles, reloadRoles] = useLoad(() => api.get("/admin/roles"), []);
  if (!roles) return <Spinner />;

  const reset = async (user) => {
    try {
      const result = await api.post(`/admin/users/${user.id}/reset-password`);
      setNotice({ email: user.email, password: result.password });
    } catch (e) {
      toast(e.message, "err");
    }
  };
  const userCount = roles.roles.reduce((n, r) => n + Number(r.user_count || 0), 0);

  return (
    <>
      <PageHead title="Users & Roles" subtitle="Who can sign in and what they are allowed to do.">
        {tab === "users" && <button className="btn primary" onClick={() => setEditing(null)}><Plus size={16} />Add user</button>}
      </PageHead>
      <section className="card">
        <Tabs active={tab} onChange={setTab} tabs={[{ key: "users", label: `Users (${userCount})` }, { key: "roles", label: `Roles & permissions (${roles.roles.length})` }]} />
        {tab === "users"
          ? <UsersTab roles={roles.roles} onEdit={setEditing} onReset={reset} reloadKey={reloadKey} />
          : <RolesTab data={roles} reload={reloadRoles} />}
      </section>
      {editing !== undefined && <UserForm user={editing} roles={roles.roles} onClose={() => setEditing(undefined)} onDone={(info) => { setReloadKey((k) => k + 1); reloadRoles(); if (info) setNotice(info); }} />}
      {notice && <PasswordNotice info={notice} onClose={() => setNotice(null)} />}
    </>
  );
}
