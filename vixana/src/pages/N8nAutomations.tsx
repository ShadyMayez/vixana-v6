import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { CircleAlert, LoaderCircle, RefreshCw, Settings2, Sparkles } from "lucide-react";
import { api, type N8nStatus } from "../lib/api";
import { FlowIcon } from "../components/FlowIcon";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** Vixana's tabs over n8n's pages: n8n's own sidebar and account menu are hidden (n8n-theme.css). */
export const AUTOMATION_TABS: { label: string; path: string; match: RegExp }[] = [
  // n8n's overview has its own Workflows, Credentials, Executions, Variables and Data tables tabs
  { label: "Workflows", path: "home/workflows", match: /^\/n8n\/(home|workflow\/|folders|projects|credentials|executions|datatables|variables)/ },
  { label: "Templates", path: "templates", match: /^\/n8n\/(templates|collections)/ },
];

/** Starts n8n's session in this window once n8n runs; until then shows the first-start setup. */
export function useN8n(): { status: N8nStatus | null; ready: boolean; error: string | null; retry: () => void } {
  const [status, setStatus] = useState<N8nStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const asked = useRef(false);

  const refresh = useCallback(async () => {
    try {
      setStatus(await api.n8nStatus());
    } catch (exc) {
      setError(message(exc));
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (ready) return;
    const id = window.setInterval(() => void refresh(), 1500);
    return () => window.clearInterval(id);
  }, [ready, refresh]);

  useEffect(() => {
    if (!status || ready) return;
    const installing = status.job?.status === "running";
    // Vixana sets n8n up on its own when it starts; this only covers a window opened before that began
    if (!status.installed && !installing && !status.error && !asked.current) {
      asked.current = true;
      void api.n8nInstall().catch(() => undefined);
    }
    if (status.installed && !status.running && !status.starting && !status.error && !asked.current) {
      asked.current = true;
      void api.n8nStart().then(setStatus).catch((exc) => setError(message(exc)));
    }
    if (status.running && !status.starting) {
      void api.n8nSession().then(() => setReady(true)).catch((exc) => setError(message(exc)));
    }
  }, [status, ready]);

  const retry = () => {
    asked.current = false;
    setError(null);
    void (status?.installed ? api.n8nStart() : api.n8nInstall()).then(() => refresh()).catch((exc) => setError(message(exc)));
  };
  return { status, ready, error, retry };
}

export function N8nSetup({ status, error, retry }: { status: N8nStatus | null; error: string | null; retry: () => void }) {
  const job = status?.job;
  const setting = !status?.installed;
  const failed = Boolean(status?.error || job?.status === "error");
  return (
    <div className="auto-first">
      <FlowIcon name="workflow" size={34} />
      <h1>{failed ? "Automations could not start" : setting ? "Setting up automations…" : "Starting automations…"}</h1>
      {failed ? (
        <>
          <p className="bad-text" style={{ maxWidth: 560 }}>{status?.error || job?.lines.at(-1)}</p>
          <button className="btn primary" onClick={retry}><RefreshCw size={15} /> Try again</button>
        </>
      ) : (
        <p style={{ maxWidth: 520 }}>
          <LoaderCircle size={15} className="spin" />{" "}
          {setting ? "The first start of Vixana prepares its automation engine, n8n (a few minutes, once). You can use the rest of Vixana meanwhile."
            : "A few seconds."}
        </p>
      )}
      {setting && job && (
        <div className="ai-job" style={{ width: "min(640px, 100%)", textAlign: "left" }}>
          <pre className="ai-log">{job.lines.slice(-12).join("\n") || "Starting…"}</pre>
        </div>
      )}
      {error && <div className="notice error"><CircleAlert size={14} /> {error}</div>}
    </div>
  );
}

const SIDE_KEY = "vixana.automations.assistant";

/** Automations: n8n inside Vixana, one app: Vixana's tabs and settings, n8n's editor, and n8n's own assistant in a
 *  panel beside it (loaded only once opened; its duplicate workflow preview is hidden by n8n-theme.css). */
export function N8nAutomations() {
  const location = useLocation();
  const { status, ready, error, retry } = useN8n();
  const inner = location.pathname.replace(/^\/automations\/?/, "");
  const [src] = useState(() => `/n8n/${inner && !inner.startsWith("assistant") ? inner : "home/workflows"}${location.search}`);
  const [path, setPath] = useState("");
  const [side, setSide] = useState(() => {
    try { return localStorage.getItem(SIDE_KEY) !== "closed"; } catch { return true; }
  });
  const [sideLoaded, setSideLoaded] = useState(side);
  const frame = useRef<HTMLIFrameElement>(null);
  const focused = useRef("");

  // which page the editor shows (same origin: its address is readable); tell the assistant the open workflow
  useEffect(() => {
    if (!ready) return;
    const id = window.setInterval(() => {
      let p = "";
      try { p = frame.current?.contentWindow?.location.pathname ?? ""; } catch { return; }
      setPath((old) => (old === p ? old : p));
      const wf = p.match(/\/workflow\/([A-Za-z0-9_-]+)/)?.[1] ?? "";
      if (wf !== focused.current) {
        focused.current = wf;
        void api.n8nFocus(wf === "new" ? "" : wf).catch(() => undefined);
      }
    }, 1000);
    return () => window.clearInterval(id);
  }, [ready]);

  if (!ready) return <N8nSetup status={status} error={error} retry={retry} />;
  const open = (to: string) => {
    try { frame.current?.contentWindow?.location.assign(`/n8n/${to}`); } catch { /* still loading */ }
  };
  const toggle = () => {
    setSide((v) => {
      try { localStorage.setItem(SIDE_KEY, v ? "closed" : "open"); } catch { /* storage unavailable */ }
      return !v;
    });
    setSideLoaded(true);
  };
  return (
    <div className="n8n-host">
      <div className="n8n-tabs" role="tablist" aria-label="Automations">
        {AUTOMATION_TABS.map((t) => (
          <button key={t.label} role="tab" aria-selected={t.match.test(path)} className={t.match.test(path) ? "on" : ""} onClick={() => open(t.path)}>
            {t.label}
          </button>
        ))}
        <span className="spacer" />
        <button className={`btn small${side ? " primary" : ""}`} onClick={toggle} aria-pressed={side}
          title="n8n's assistant, on your Antigravity, Claude Code, Codex or API account, beside the workflow">
          <Sparkles size={13} /> Assistant
        </button>
        <Link className="icon-btn" to="/settings/automations" title="Automation settings" aria-label="Automation settings"><Settings2 size={15} /></Link>
      </div>
      <div className="n8n-split">
        <iframe ref={frame} className="n8n-frame" src={src} title="Automations (n8n)" allow="clipboard-read; clipboard-write" />
        {sideLoaded && (
          <iframe className="n8n-frame n8n-side" hidden={!side} src="/n8n/assistant" title="Assistant (n8n)"
            onLoad={(e) => {
              try { e.currentTarget.contentDocument?.documentElement.classList.add("vixana-side"); } catch { /* not loaded */ }
            }} />
        )}
      </div>
    </div>
  );
}
