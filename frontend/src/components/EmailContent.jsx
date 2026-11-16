import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Spinner, fmtDateTime } from "./ui.jsx";

/** The saved email behind a document. */
export default function EmailContent({ documentId }) {
  const [email, setEmail] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.get(`/documents/${documentId}/email`).then(setEmail).catch((e) => setError(e.message));
  }, [documentId]);
  if (error) return <div className="alert err">{error}</div>;
  if (!email) return <Spinner />;
  return (
    <div className="stack">
      <dl className="mail-head">
        <dt>Subject</dt><dd>{email.subject || "(no subject)"}</dd>
        <dt>From</dt><dd>{email.sender || "—"}</dd>
        <dt>To</dt><dd>{email.recipients.join(", ") || "—"}</dd>
        <dt>Date</dt><dd>{fmtDateTime(email.sent_at || email.saved_at)}</dd>
        <dt>Attachments</dt><dd>{email.attachment_names.join(", ") || "—"}</dd>
      </dl>
      <pre className="mail-body">{email.body || "(This email has no text.)"}</pre>
    </div>
  );
}
