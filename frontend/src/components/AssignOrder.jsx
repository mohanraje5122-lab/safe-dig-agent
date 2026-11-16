import { useState } from "react";
import { api } from "../api.js";
import EmailContent from "./EmailContent.jsx";
import PdfViewer from "./PdfViewer.jsx";
import { Badge, Field, Modal, Spinner, Tabs, useLoad, useToast } from "./ui.jsx";

/** Give an order number and a user to a document that arrived without one. */
export default function AssignOrder({ document, onClose, onSaved }) {
  const toast = useToast();
  const [users] = useLoad(() => api.get("/users/assignable"), []);
  const [orderNo, setOrderNo] = useState("");
  const [chosenUser, setChosenUser] = useState(document.owner_user_id || "");
  const [view, setView] = useState("pdf");
  const [saving, setSaving] = useState(false);
  const fromEmail = document.source_type === "EMAIL";
  const userId = chosenUser || (users?.length === 1 ? users[0].id : "");

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const saved = await api.post(`/documents/${document.id}/assign`, { order_no: orderNo, user_id: userId });
      toast(`Assigned to order ${saved.order_no}. Validation is running again.`);
      onSaved();
      onClose();
    } catch (err) {
      toast(err.message, "err");
      setSaving(false);
    }
  };

  return (
    <Modal title="Assign order number" extraWide onClose={onClose}>
      <div className="assign-layout">
        <form className="stack" onSubmit={save}>
          <div>
            <p className="clip-line"><b>{document.document_name}</b></p>
            <div className="row wrap">{document.doc_type && <Badge value={document.doc_type} tone="slate" />}<span className="muted">From {document.sender || "unknown sender"}</span></div>
          </div>
          <p className="note">Scheme/Reference could not be found in this PDF. Check the document, then enter its order number.</p>
          <Field label="Order number" hint="The file moves to this order's folder and validation runs again.">
            <input required autoFocus value={orderNo} onChange={(e) => setOrderNo(e.target.value)} placeholder="e.g. 5003659058" />
          </Field>
          <Field label="User" hint="This user will see the document under their orders.">
            {users ? (
              <select required value={userId} onChange={(e) => setChosenUser(e.target.value)}>
                <option value="" disabled>Choose a user</option>
                {users.map((u) => <option key={u.id} value={u.id}>{u.full_name} ({u.user_code})</option>)}
              </select>
            ) : <Spinner />}
          </Field>
          <button className="btn primary" disabled={saving || !orderNo.trim() || !userId}>Assign and revalidate</button>
        </form>
        <div className="assign-preview">
          {fromEmail && <Tabs active={view} onChange={setView} tabs={[{ key: "pdf", label: "Document" }, { key: "email", label: "Original email" }]} />}
          {view === "pdf" ? <PdfViewer documentId={document.id} page={1} /> : <div className="mail-pane"><EmailContent documentId={document.id} /></div>}
        </div>
      </div>
    </Modal>
  );
}
