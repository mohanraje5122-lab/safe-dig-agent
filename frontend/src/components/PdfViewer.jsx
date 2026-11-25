import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Spinner } from "./ui.jsx";

/**
 * Shows a document's pages as images, each scaled to the panel's width.
 * The browser's own PDF viewer chooses its own zoom inside a frame and often scrolls sideways;
 * images always fit. Pages load as they scroll into view. "Open PDF in new tab" gives the full viewer.
 */
export default function PdfViewer({ documentId, page }) {
  const [pages, setPages] = useState(null);
  const [error, setError] = useState(null);
  const scroller = useRef(null);

  useEffect(() => {
    let live = true;
    setPages(null);
    setError(null);
    api.get(`/documents/${documentId}/pages`)
      .then((r) => live && setPages(r.pages))
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [documentId]);

  // Jump to the page a question points at.
  useEffect(() => {
    const box = scroller.current;
    const target = box?.querySelector(`[data-page="${page || 1}"]`);
    if (box && target) box.scrollTo({ top: target.offsetTop - box.offsetTop - 8, behavior: "smooth" });
  }, [page, pages]);

  if (error) return <div className="pdf-empty">{error}</div>;
  if (!pages) return <div className="pdf-empty"><Spinner /></div>;
  if (pages.length === 0) return <div className="pdf-empty">This document has no pages.</div>;
  return (
    <div className="pdf-pages" ref={scroller}>
      {pages.map((size, i) => <PageImage key={`${documentId}-${i + 1}`} documentId={documentId} number={i + 1} total={pages.length} size={size} root={scroller} />)}
    </div>
  );
}

function PageImage({ documentId, number, total, size, root }) {
  const holder = useRef(null);
  const [visible, setVisible] = useState(false);
  const [url, setUrl] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && setVisible(true), { root: root.current, rootMargin: "600px 0px" });
    if (holder.current) observer.observe(holder.current);
    return () => observer.disconnect();
  }, [root]);

  useEffect(() => {
    if (!visible) return undefined;
    let live = true;
    let created = null;
    api.blobUrl(`/documents/${documentId}/pages/${number}`)
      .then((u) => { created = u; if (live) setUrl(u); else URL.revokeObjectURL(u); })
      .catch(() => live && setFailed(true));
    return () => { live = false; if (created) URL.revokeObjectURL(created); };
  }, [visible, documentId, number]);

  return (
    <figure className="pdf-page" data-page={number} ref={holder}>
      <div className="pdf-sheet" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
        {url ? <img src={url} alt={`Page ${number} of ${total}`} /> : <span className="muted">{failed ? "Could not load this page." : "Loading…"}</span>}
      </div>
      <figcaption>Page {number} of {total}</figcaption>
    </figure>
  );
}
