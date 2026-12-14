import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { CircleAlert, LoaderCircle, Plus, RefreshCw, Settings2, Sparkles, Square, Workflow, X } from "lucide-react";
import { api, type N8nStatus } from "../lib/api";
import { EmbedBar } from "../components/EmbedBar";
import { askConfirm } from "../components/ConfirmDialog";
import { FlowIcon } from "../components/FlowIcon";
import { RowMenu } from "../components/RowMenu";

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
/** n8n's own pages for its assistant. Vixana shows that chat once, in the panel at the right; the editor never goes there. */
const ASSISTANT_PAGE = /^\/n8n\/assistant(\/|$)/;
/** The buttons in n8n's editor that open its assistant (the sparkle in the canvas toolbar, the menu entry). */
const ASSISTANT_BUTTONS = '[data-test-id="instance-ai-canvas-action-button"], [data-test-id="project-instance-ai-menu-item"]';

/** Automations: n8n inside Vixana, one app: Vixana's bar, n8n's editor, and ONE assistant chat in a panel at the
 *  right (n8n's own assistant, loaded once opened; its duplicate workflow preview is hidden by n8n-theme.css).
 *  The editor's own AI buttons open or focus that panel; they never start a second chat beside it. */
export function N8nAutomations() {
  const location = useLocation();
  const navigate = useNavigate();
  const { status, ready, error, retry } = useN8n();
  const inner = location.pathname.replace(/^\/automations\/?/, "");
  const [src] = useState(() => `/n8n/${inner && !inner.startsWith("assistant") ? inner : "home/workflows"}${location.search}`);
  const [path, setPath] = useState("");
  const [side, setSide] = useState(() => {
    try { return localStorage.getItem(SIDE_KEY) !== "closed"; } catch { return true; }
  });
  const [sideLoaded, setSideLoaded] = useState(side);
  const frame = useRef<HTMLIFrameElement>(null);
  const sideFrame = useRef<HTMLIFrameElement>(null);
  const focused = useRef("");
  const wantFocus = useRef(false);

  const setPanel = useCallback((open: boolean) => {
    try { localStorage.setItem(SIDE_KEY, open ? "open" : "closed"); } catch { /* storage unavailable */ }
    setSide(open);
    if (open) setSideLoaded(true);
  }, []);

  // the one way to the assistant: show the panel and put the cursor in its message box
  const showAssistant = useCallback(() => {
    wantFocus.current = true;
    setPanel(true);
    window.setTimeout(() => focusSide(sideFrame.current, wantFocus), 60);
  }, [setPanel]);

  // which page the editor shows (same origin: its address is readable); tell the assistant the open workflow; and
  // turn any trip of the editor to n8n's assistant page back into "show the panel"
  useEffect(() => {
    if (!ready) return;
    const id = window.setInterval(() => {
      let p = "";
      try { p = frame.current?.contentWindow?.location.pathname ?? ""; } catch { return; }
      if (ASSISTANT_PAGE.test(p)) {
        try { frame.current?.contentWindow?.history.back(); } catch { /* still loading */ }
        showAssistant();
        return;
      }
      setPath((old) => (old === p ? old : p));
      const wf = p.match(/\/workflow\/([A-Za-z0-9_-]+)/)?.[1] ?? "";
      if (wf !== focused.current) {
        focused.current = wf;
        void api.n8nFocus(wf === "new" ? "" : wf).catch(() => undefined);
      }
    }, 400);
    return () => window.clearInterval(id);
  }, [ready, showAssistant]);

  if (!ready) return <N8nSetup status={status} error={error} retry={retry} />;
  const open = (to: string) => {
    try { frame.current?.contentWindow?.location.assign(`/n8n/${to}`); } catch { /* still loading */ }
  };
  const hookEditor = (win: Window | null) => {
    try {
      const doc = win?.document as (Document & { __vixanaHooked?: boolean }) | undefined;
      if (!doc || doc.__vixanaHooked) return;
      doc.__vixanaHooked = true;
      doc.addEventListener("click", (e) => {
        if (!(e.target as Element | null)?.closest?.(ASSISTANT_BUTTONS)) return;
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        showAssistant();
      }, true);
    } catch { /* the page is not ready, or not ours */ }
  };
  return (
    <div className="n8n-host">
      <EmbedBar title="Automations" icon={<Workflow size={16} strokeWidth={1.7} />}>
        <div className="seg embed-tabs" role="tablist" aria-label="Automations">
          {AUTOMATION_TABS.map((t) => (
            <button key={t.label} role="tab" aria-selected={t.match.test(path)} className={t.match.test(path) ? "on" : ""} onClick={() => open(t.path)}>
              {t.label}
            </button>
          ))}
        </div>
        <span className="spacer" />
        <button className="btn small" onClick={() => open("workflow/new")}><Plus size={14} /> New workflow</button>
        <button className={`btn small${side ? " primary" : ""}`} onClick={() => (side ? setPanel(false) : showAssistant())} aria-pressed={side}
          title={side ? "Close the assistant" : "Open the assistant: it builds and fixes workflows for you"}>
          <Sparkles size={13} /> Assistant
        </button>
        <Link className="icon-btn" to="/settings/automations" title="Automation settings" aria-label="Automation settings"><Settings2 size={16} /></Link>
        <RowMenu
          label="Automation engine actions"
          items={[
            { label: "Reload editor", icon: <RefreshCw size={13} />, onSelect: () => { frame.current?.contentWindow?.location.reload(); } },
            { label: "Automation settings", icon: <Settings2 size={13} />, onSelect: () => navigate("/settings/automations") },
            { kind: "divider" },
            {
              label: "Stop automation engine",
              icon: <Square size={13} />,
              danger: true,
              onSelect: async () => {
                const ok = await askConfirm({
                  title: "Stop automation engine?",
                  message: "Shut down the local n8n automation server? Scheduled workflows will pause until started again.",
                  confirmLabel: "Stop engine",
                  danger: true,
                });
                if (!ok) return;
                await api.n8nStop();
                navigate("/");
              },
            },
          ]}
        />
      </EmbedBar>
      <div className="n8n-split">
        <iframe ref={frame} className="n8n-frame" src={src} title="Automations (n8n)" allow="clipboard-read; clipboard-write"
          onLoad={(e) => hookEditor(e.currentTarget.contentWindow)} />
        {sideLoaded && (
          <aside className="n8n-side" hidden={!side} aria-label="Assistant">
            <div className="n8n-side-head">
              <Sparkles size={14} />
              <strong>Assistant</strong>
              <span className="spacer" />
              <button className="icon-btn" onClick={() => setPanel(false)} aria-label="Close the assistant" title="Close the assistant"><X size={15} /></button>
            </div>
            <iframe ref={sideFrame} className="n8n-frame" src="/n8n/assistant" title="Assistant (n8n)"
              onLoad={(e) => {
                try { e.currentTarget.contentDocument?.documentElement.classList.add("vixana-side"); } catch { /* not loaded */ }
                if (wantFocus.current) focusSide(e.currentTarget, wantFocus);
              }} />
          </aside>
        )}
      </div>
    </div>
  );
}

function focusSide(frame: HTMLIFrameElement | null, flag: { current: boolean }) {
  try {
    const box = frame?.contentDocument?.querySelector<HTMLElement>("textarea, [contenteditable='true']");
    if (box) {
      box.focus();
      flag.current = false;
    }
  } catch { /* still loading */ }
}
