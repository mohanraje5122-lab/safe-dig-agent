import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Spinner } from "./ui.jsx";

export default function PdfViewer({ documentId, page }) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let live = true;
    let created = null;
    setUrl(null);
    setError(null);
    api.blobUrl(`/documents/${documentId}/file`)
      .then((u) => { created = u; if (live) setUrl(u); else URL.revokeObjectURL(u); })
      .catch((e) => live && setError(e.message));
    return () => { live = false; if (created) URL.revokeObjectURL(created); };
  }, [documentId]);

  if (error) return <div className="pdf-empty">{error}</div>;
  if (!url) return <div className="pdf-empty"><Spinner /></div>;
  // The key forces a reload, because browsers ignore a changed #page on a loaded PDF.
  return <iframe key={`${url}-${page || 1}`} title="Document viewer" className="pdf" src={`${url}#page=${page || 1}&navpanes=0&view=FitH`} />;
}
