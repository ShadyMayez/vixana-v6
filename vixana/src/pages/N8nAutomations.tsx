import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { CircleAlert, Download, ExternalLink, LoaderCircle, RefreshCw, Sparkles, Square } from "lucide-react";
import { api, type N8nStatus } from "../lib/api";
import { FlowIcon } from "../components/FlowIcon";
import { AssistantPanel } from "../components/AssistantPanel";

const LICENSE_URL = "https://docs.n8n.io/sustainable-use-license/";
const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** Automations: the real n8n, installed on this computer on demand, shown in the app with Vixana's look. */
export function N8nAutomations() {
  const location = useLocation();
  const [status, setStatus] = useState<N8nStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const asked = useRef(false);
  // /automations/workflow/<id> opens that workflow in n8n
  const inner = location.pathname.replace(/^\/automations\/?/, "");
  const [src] = useState(() => `/n8n/${inner ? inner : "home/workflows"}${location.search}`);

  const refresh = useCallback(async () => {
    try {
      const next = await api.n8nStatus();
      setStatus(next);
      return next;
    } catch (exc) {
      setError(message(exc));
      return null;
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  // while installing or starting, follow it
  useEffect(() => {
    const busy = status?.job?.status === "running" || status?.starting;
    if (!busy) return;
    const id = window.setInterval(() => void refresh(), 1000);
    return () => window.clearInterval(id);
  }, [status?.job?.status, status?.starting, refresh]);

  // installed: start it once, then sign the window in
  useEffect(() => {
    if (!status?.installed || status.job?.status === "running") return;
    if (!status.running && !status.starting && !status.error && !asked.current) {
      asked.current = true;
      void api.n8nStart().then(setStatus).catch((exc) => setError(message(exc)));
    }
    if (status.running && !status.starting && !ready) {
      void api.n8nSession().then(() => setReady(true)).catch((exc) => setError(message(exc)));
    }
  }, [status, ready]);

  if (ready) return <N8nWindow src={src} />;

  const job = status?.job;
  const installing = job?.status === "running";
  return (
    <div className="auto-first">
      <FlowIcon name="workflow" size={34} />
      {!status ? <p className="muted"><LoaderCircle size={15} className="spin" /> Checking…</p>
        : status.installed ? (
          <>
            <h1>{status.error ? "n8n did not start" : "Starting n8n…"}</h1>
            {status.error ? (
              <>
                <p className="bad-text" style={{ maxWidth: 560 }}>{status.error}</p>
                <button className="btn primary" onClick={() => { asked.current = false; setError(null); void api.n8nStart().then(setStatus).catch((exc) => setError(message(exc))); }}>
                  <RefreshCw size={15} /> Try again
                </button>
              </>
            ) : <p><LoaderCircle size={15} className="spin" /> This takes a few seconds; the first start takes longer.</p>}
          </>
        ) : (
          <>
            <h1>Automations run on n8n</h1>
            <p style={{ maxWidth: 560 }}>
              n8n is a workflow tool with hundreds of app and AI nodes. Vixana installs the official n8n on this computer,
              and adds your models and data to it as <strong>Vixana Model</strong> and <strong>Vixana Data</strong> nodes.
            </p>
            {installing ? (
              <button className="btn" onClick={() => void api.n8nInstallCancel().then(setStatus)}><Square size={13} /> Stop installing</button>
            ) : (
              <button className="btn primary auto-first-btn" onClick={() => void api.n8nInstall().then(() => refresh()).catch((exc) => setError(message(exc)))}>
                <Download size={16} /> Install n8n
              </button>
            )}
            <p className="faint" style={{ maxWidth: 560, fontSize: 12.5 }}>
              About 3 GB of disk and a few minutes, once. n8n {status.wanted} comes from npm, n8n's official package, under n8n's
              own licence (the Sustainable Use License): free for your own use and inside your company.{" "}
              <button className="link-btn" onClick={() => void api.openUrl(LICENSE_URL)}>Read it <ExternalLink size={11} /></button>
            </p>
          </>
        )}
      {job && (job.status !== "ok" || !status?.installed) && (
        <div className="ai-job" style={{ width: "min(640px, 100%)", textAlign: "left" }}>
          <div className="ai-job-head">
            <strong>Installing n8n</strong>
            <span className={job.status === "error" ? "bad-text" : "faint"}>
              {job.status === "running" ? "in progress…" : job.status === "error" ? "did not finish" : job.status}
            </span>
          </div>
          <pre className="ai-log">{job.lines.slice(-40).join("\n") || "Starting…"}</pre>
        </div>
      )}
      {error && <div className="notice error"><CircleAlert size={14} /> {error}</div>}
    </div>
  );
}

/** n8n in the app frame, with the assistant beside it for the workflow that is open in n8n. */
function N8nWindow({ src }: { src: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [assistant, setAssistant] = useState(() => {
    try { return localStorage.getItem("vixana.assistant.automation") === "open"; } catch { return false; }
  });
  const [workflow, setWorkflow] = useState("new");
  // which workflow n8n shows (same origin: its address is readable)
  useEffect(() => {
    const id = window.setInterval(() => {
      try {
        const path = frame.current?.contentWindow?.location.pathname ?? "";
        const m = path.match(/\/workflow\/([A-Za-z0-9_-]+)/);
        setWorkflow(m && m[1] !== "new" ? m[1] : "new");
      } catch { /* not loaded yet */ }
    }, 1000);
    return () => window.clearInterval(id);
  }, []);
  const toggle = () => setAssistant((v) => {
    try { localStorage.setItem("vixana.assistant.automation", v ? "closed" : "open"); } catch { /* storage unavailable */ }
    return !v;
  });
  return (
    <div className={`n8n-host${assistant ? " with-assistant" : ""}`}>
      <div className="n8n-main">
        <button className={`btn small n8n-assist${assistant ? " primary" : ""}`} onClick={toggle} title="The assistant builds and fixes this workflow">
          <Sparkles size={13} /> Assistant
        </button>
        <iframe ref={frame} className="n8n-frame" src={src} title="Automations (n8n)" allow="clipboard-read; clipboard-write" />
      </div>
      {assistant && (
        <AssistantPanel kind="automation" target={workflow} onClose={toggle}
          onChanged={() => { try { frame.current?.contentWindow?.location.reload(); } catch { /* reloads next time */ } }} />
      )}
    </div>
  );
}
