import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, CheckCircle2, ChevronRight, Circle, Eye, FileSearch, Inbox, Loader2, MinusCircle, ShieldCheck, Tags, UploadCloud, XCircle } from "lucide-react";
import { api, query } from "../api.js";
import { Badge, PageHead, Pagination, Spinner } from "../components/ui.jsx";

const POLL_MS = 2000;
const DOC_PAGE_SIZE = 10;
const SEARCH_DELAY_MS = 350;
const VISION = "AI Vision Agent";
const AGENTS = [
  { name: "Intake Agent", icon: Inbox, text: "Watches mailboxes and folders, screens spam and duplicates, and files each valid PDF." },
  { name: "Document Classifier", icon: Tags, text: "Decides LSBUD, Gas, Electric, Water or Other. Folder documents use the file name." },
  { name: "PDF Analyst", icon: FileSearch, text: "Reads every page with OCR, finds owner, dates and Scheme/Reference, and scans each map." },
  { name: VISION, icon: Eye, text: "Azure OpenAI looks at each map, zooms in through MCP tools and answers the questions." },
  { name: "Validator", icon: ShieldCheck, text: "Runs the validation rules and decides whether the document can move on." },
  { name: "Publisher", icon: UploadCloud, text: "Builds the client JSON and delivers it as Base64 or by file path." },
];
const STAGE_RANK = { RECEIVED: 1, CLASSIFIED: 2, ANALYZED: 3, DONE: 4, FAILED: 4 };
const STEP_ICON = { done: CheckCircle2, running: Loader2, failed: XCircle, attention: AlertCircle, skipped: MinusCircle, waiting: Circle };

const clock = (value) => new Date(value).toLocaleTimeString("en-GB");

function span(from, to) {
  const seconds = Math.max(0, (new Date(to) - new Date(from)) / 1000);
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`;
  return `${Math.floor(seconds / 60)} m ${Math.round(seconds % 60)} s`;
}

function ago(value, now) {
  const seconds = Math.max(0, (new Date(now) - new Date(value)) / 1000);
  if (seconds < 60) return `${Math.round(seconds)} s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} d ago`;
}

/** Polls one after another, so a slow response can never pile up requests. A new page or filter polls at once. */
function useMonitor(docPage, docSearch) {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    let timer;
    const tick = async () => {
      try {
        const next = await api.get(`/monitor${query({ doc_page: docPage, doc_size: DOC_PAGE_SIZE, doc_search: docSearch })}`);
        if (live) { setData(next); setFailed(false); }
      } catch {
        if (live) setFailed(true);
      }
      if (live) timer = setTimeout(tick, POLL_MS);
    };
    tick();
    return () => { live = false; clearTimeout(timer); };
  }, [docPage, docSearch]);
  return [data, failed];
}

/** The search box value, applied after typing pauses. */
function useSettled(value) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value.trim()), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [value]);
  return settled;
}

function agentState(agent, stats, data) {
  if (!data.worker_online) return { label: "Stopped", tone: "gray" };
  if (stats?.running > 0) return { label: stats.running > 1 ? `Running ×${stats.running}` : "Running", tone: "blue", live: true };
  if (agent.name === VISION && !data.ai_enabled) return { label: "Off", tone: "gray" };
  return { label: "Waiting", tone: "gray" };
}

/** Works out each step from the document's current stage, so a reprocessed document does not show its old runs. */
function buildSteps(doc) {
  const rank = STAGE_RANK[doc.pipeline_stage] || 1;
  const runOf = (name) => doc.runs.find((r) => r.agent === name);
  const fromRun = (run) => (run.status === "RUNNING" ? "running" : run.status === "FAILED" ? "failed" : "done");
  const agentStep = (label, name, turn) => {
    const run = runOf(name);
    if (rank < turn || !run) return { label, state: "waiting" };
    if (rank === turn && run.status === "SUCCESS") return { label, state: "waiting" };
    return { label, state: fromRun(run), run };
  };

  const steps = [{ label: "Intake", state: "done", run: runOf("Intake Agent") }, agentStep("Classifier", "Document Classifier", 1), agentStep("PDF Analyst", "PDF Analyst", 2)];
  const vision = runOf(VISION);
  const analyst = runOf("PDF Analyst");
  if (vision && analyst && rank >= 2 && vision.started_at >= analyst.started_at) steps.push({ label: "AI Vision", state: fromRun(vision), run: vision });
  steps.push(agentStep("Validator", "Validator", 3));

  const finished = doc.pipeline_stage === "DONE";
  const review = { label: "Human Review", state: "waiting" };
  if (finished && doc.confirmation_status === "CONFIRMED") Object.assign(review, { state: "done", say: "A reviewer confirmed the answers." });
  else if (finished && doc.confirmation_status === "NOT_REQUIRED") Object.assign(review, { state: "skipped", say: "No reviewer confirmation needed." });
  else if (finished && doc.validation_status !== "PENDING") Object.assign(review, { state: "attention", say: "Waiting for a reviewer." });
  steps.push(review);

  const publish = { label: "Publisher", state: "waiting", run: runOf("Publisher") };
  if (doc.upload_status === "UPLOADED") publish.state = "done";
  else if (doc.upload_status === "QUEUED" || doc.upload_status === "UPLOADING") publish.state = "running";
  else if (doc.upload_status === "FAILED") publish.state = "failed";
  else if (doc.upload_status === "READY") Object.assign(publish, { state: "attention", say: "Ready for upload.", run: undefined });
  else publish.run = undefined;
  steps.push(publish);
  return steps;
}

function StepIcon({ state }) {
  const Icon = STEP_ICON[state];
  return <Icon className={`step-icon ${state} ${state === "running" ? "spin" : ""}`} aria-label={state} />;
}

function currentAction(doc, steps) {
  const running = steps.find((s) => s.state === "running");
  if (running) return `${running.label}: ${running.run?.action || "starting"}`;
  if (!doc.order_no && ["DONE", "FAILED"].includes(doc.pipeline_stage)) return "Needs an order number. Assign it on the Dashboard.";
  const attention = steps.find((s) => s.state === "attention");
  if (attention) return attention.say;
  if (doc.pipeline_stage === "FAILED" || steps.some((s) => s.state === "failed")) return "Stopped with an error or a failed check.";
  if (doc.upload_status === "UPLOADED") return "Delivered to the client.";
  return doc.pipeline_stage === "DONE" ? "Finished." : "In the queue.";
}

function DocumentRow({ doc, selected, onSelect }) {
  const steps = buildSteps(doc);
  return (
    <button type="button" className={`doc-item ${selected ? "selected" : ""}`} aria-pressed={selected} onClick={onSelect}>
      <span className="doc-top"><b title={doc.document_name}>{doc.document_name}</b>{doc.doc_type ? <Badge value={doc.doc_type} tone="slate" /> : <span className="muted">Classifying…</span>}</span>
      <span className="mini-steps" title={steps.map((s) => `${s.label}: ${s.state}`).join(" · ")}>
        {steps.map((s, i) => <FragmentStep key={s.label} step={s} first={i === 0} previous={steps[i - 1]} />)}
      </span>
      <span className="doc-sub">{doc.order_no || "No order number"} · {currentAction(doc, steps)}</span>
    </button>
  );
}

function FragmentStep({ step, first, previous }) {
  return (
    <>
      {!first && <i className={previous.state === "done" || previous.state === "skipped" ? "done" : ""} />}
      <StepIcon state={step.state} />
    </>
  );
}

function Trace({ doc, now }) {
  const steps = buildSteps(doc);
  return (
    <>
      <div className="card-head">
        <div>
          <h2>Execution trace</h2>
          <p className="muted">{doc.document_name}{doc.order_no ? ` · order ${doc.order_no}` : ""}</p>
        </div>
        {doc.order_no && <Link className="btn small" to={`/orders/${doc.order_no}?doc=${doc.id}`}>Open order</Link>}
      </div>
      <ol className="trace">
        {steps.map((s) => {
          const running = s.state === "running" && s.run;
          const text = running ? s.run.action || "Starting" : s.say || s.run?.summary;
          return (
            <li key={s.label} className={s.state}>
              <StepIcon state={s.state} />
              <b>{s.label}</b>
              <span className="when">
                {s.run ? span(s.run.started_at, s.run.finished_at || now) : ""}
                {s.run?.tool_calls > 0 ? ` · ${s.run.tool_calls} tool${s.run.tool_calls > 1 ? "s" : ""}` : ""}
                {s.run?.llm_tokens > 0 ? ` · ${s.run.llm_tokens} tokens` : ""}
              </span>
              {text && <span className="say">{text} {running && s.run.tool && <code className="tool">{s.run.tool}</code>}</span>}
            </li>
          );
        })}
      </ol>
      {doc.last_error && <div className="pad"><div className="alert err">{doc.last_error}</div></div>}
    </>
  );
}

function Strip({ data, statsOf }) {
  const c = data.counts;
  const items = [
    { label: "Intake", count: c.received_today, unit: "received today", agent: "Intake Agent" },
    { label: "Classifier", count: c.at_classifier, unit: "in queue", agent: "Document Classifier" },
    { label: "PDF Analyst", count: c.at_analyst, unit: "in queue", agent: "PDF Analyst" },
    { label: "Validator", count: c.at_validator, unit: "in queue", agent: "Validator" },
    { label: "Human Review", count: c.in_review, unit: "to review", attention: c.in_review > 0 },
    { label: "Publisher", count: c.at_publisher, unit: `in queue · ${c.uploaded_today} sent today`, agent: "Publisher" },
  ];
  return (
    <div className="strip">
      {items.map((item, i) => (
        <FragmentStrip key={item.label} first={i === 0}>
          <div className={`strip-step ${data.worker_online && statsOf(item.agent)?.running > 0 ? "active" : item.attention ? "attention" : ""}`}>
            <b>{item.label}</b><strong>{item.count}</strong><small>{item.unit}</small>
          </div>
        </FragmentStrip>
      ))}
    </div>
  );
}

function FragmentStrip({ first, children }) {
  return <>{!first && <ChevronRight className="strip-arrow" size={18} aria-hidden="true" />}{children}</>;
}

function AgentRow({ agent, stats, latest, data }) {
  const state = agentState(agent, stats, data);
  const running = state.live && latest && !latest.finished_at;
  const off = state.label === "Off";
  return (
    <tr className={state.live ? "live" : ""}>
      <td><div className="agent-name"><agent.icon />{agent.name}</div></td>
      <td className="describe">{agent.text}</td>
      <td><span className={`state-pill ${state.tone}`}>{state.live && <span className="dot run" />}{state.label}</span></td>
      <td className="detail">
        {off && !latest && <span className="muted">Switched off in AI Settings. The map scan still answers the questions.</span>}
        {!off && !latest && <span className="muted">No activity yet.</span>}
        {latest && (
          <>
            {running ? <span>{latest.action || "Starting"} {latest.tool && <code className="tool">{latest.tool}</code>}</span> : <span>{latest.summary || latest.action || "—"}</span>}
            <small>{latest.document_name || "Checking sources"}{running ? "" : ` · ${ago(latest.finished_at || latest.started_at, data.server_time)}`}</small>
          </>
        )}
      </td>
      <td className="today"><span className="good">{stats?.done_today ?? 0} done</span>{stats?.failed_today > 0 && <>, <span className="bad">{stats.failed_today} failed</span></>}{stats?.tokens_today > 0 && <small>{stats.tokens_today} AI tokens</small>}</td>
    </tr>
  );
}

export default function Monitor() {
  const [docPage, setDocPage] = useState(1);
  const [docSearch, setDocSearch] = useState("");
  const settledSearch = useSettled(docSearch);
  const [data, failed] = useMonitor(docPage, settledSearch);
  const [pinned, setPinned] = useState(null);
  if (!data) return failed ? <div className="alert err">Could not load the monitor. Check that the API is running.</div> : <Spinner />;

  const statsOf = (name) => data.agents.find((a) => a.agent === name);
  const latestOf = (name) => data.latest.find((a) => a.agent === name);
  const current = data.documents.find((d) => d.id === pinned) || data.documents[0];
  const following = !pinned || current?.id !== pinned;

  return (
    <>
      <PageHead title="Live Monitor" subtitle="What every agent is doing right now, document by document.">
        <span className="live-state">
          <span className={`dot ${data.worker_online && !failed ? "on" : "off"}`} />
          {failed ? "Connection lost, retrying" : data.worker_online ? "Agents online" : "Worker stopped"}
          <small>{clock(data.server_time)}</small>
        </span>
      </PageHead>
      {!data.worker_online && <div className="alert err monitor-alert">The worker process is not running, so documents are not being processed. Start it to see live activity.</div>}
      {data.counts.needs_order_number > 0 && <div className="note monitor-alert">{data.counts.needs_order_number} document(s) need an order number. <Link to="/">Assign them on the Dashboard.</Link></div>}

      <Strip data={data} statsOf={statsOf} />

      <section className="card">
        <div className="card-head"><h2>AI Agents: Live Execution</h2></div>
        <div className="table-wrap">
          <table className="agent-table">
            <thead><tr><th>Agent</th><th>Description</th><th>Status</th><th>Action detail</th><th>Today</th></tr></thead>
            <tbody>{AGENTS.map((a) => <AgentRow key={a.name} agent={a} stats={statsOf(a.name)} latest={latestOf(a.name)} data={data} />)}</tbody>
          </table>
        </div>
      </section>

      <div className="mon-grid">
        <section className="card">
          <div className="card-head">
            <h2>Documents</h2>
            <div className="row wrap">
              <input className="search" placeholder="Filter by order no or name…" aria-label="Filter documents by order number" value={docSearch}
                onChange={(e) => { setDocSearch(e.target.value); setDocPage(1); setPinned(null); }} />
              {!following && <button className="btn small" onClick={() => setPinned(null)}>Follow live</button>}
            </div>
          </div>
          {data.documents.length === 0
            ? <div className="empty-pane">{settledSearch ? `No documents match "${settledSearch}".` : "No documents yet. They appear as soon as mail or folder files arrive."}</div>
            : <div className="doc-list">{data.documents.map((d) => <DocumentRow key={d.id} doc={d} selected={d.id === current.id} onSelect={() => setPinned(d.id)} />)}</div>}
          {data.documents_page && <Pagination page={data.documents_page.page} size={data.documents_page.size} total={data.documents_page.total} onChange={(p) => { setDocPage(p); setPinned(null); }} />}
        </section>
        <section className="card">
          {current ? <Trace doc={current} now={data.server_time} /> : <><div className="card-head"><h2>Execution trace</h2></div><div className="empty-pane">Nothing to trace yet.</div></>}
        </section>
      </div>

      <section className="card">
        <div className="card-head"><h2>Activity log</h2></div>
        {data.feed.length === 0
          ? <div className="empty-pane">No agent activity yet.</div>
          : <ul className="feed">{data.feed.map((f) => (
              <li key={f.id}>
                <time>{clock(f.started_at)}</time>
                <span className="who">{f.agent}</span>
                <span className="say" title={f.summary}>{f.document_name ? <b>{f.document_name}: </b> : null}{f.summary || f.action || "Working…"}</span>
                <Badge value={f.status} />
              </li>
            ))}</ul>}
      </section>
    </>
  );
}
