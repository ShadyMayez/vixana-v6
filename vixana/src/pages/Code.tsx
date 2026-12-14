import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Check, ChevronDown, CircleAlert, Code2, FolderGit2, FolderOpen, FolderPlus, LoaderCircle, MoreHorizontal, Sparkles } from "lucide-react";
import { api, type Project, type VsCodeStatus } from "../lib/api";
import { readTheme, THEME_EVENT } from "../lib/theme";
import { AssistantPanel } from "../components/AssistantPanel";
import { askConfirm } from "../components/ConfirmDialog";
import { EmbedBar } from "../components/EmbedBar";
import { FolderPicker } from "../components/FolderPicker";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));
const SIDE_KEY = "vixana.code.agent";

/** In the desktop window a new tab goes nowhere: VS Code's links (an agent's sign-in) open in the browser. */
function openOutside(frame: Window | null) {
  if (!frame || !("__TAURI__" in window)) return;
  frame.open = (url) => {
    if (url && /^https?:/.test(String(url))) void api.openUrl(String(url));
    return null;
  };
}

function useOutsideClick(ref: React.RefObject<HTMLElement | null>, on: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const handler = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && on();
    const esc = (e: KeyboardEvent) => e.key === "Escape" && on();
    document.addEventListener("mousedown", handler);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", handler);
      document.removeEventListener("keydown", esc);
    };
  }, [ref, on, active]);
}

/** The project switcher in the bar: the open folder, the recent ones, and a way to add another. */
function ProjectMenu({ folder, onOpen, onPick }: { folder: string; onOpen: (path: string) => void; onPick: () => void }) {
  const [open, setOpen] = useState(false);
  const [recent, setRecent] = useState<Project[]>([]);
  const box = useRef<HTMLDivElement>(null);
  useOutsideClick(box, () => setOpen(false), open);
  useEffect(() => {
    if (open) api.vscodeProjects().then((r) => setRecent(r.projects.filter((p) => p.exists).slice(0, 8))).catch(() => setRecent([]));
  }, [open]);
  const name = folder.split(/[\\/]/).filter(Boolean).pop() ?? folder;
  return (
    <div className="menu-host" ref={box}>
      <button className="btn small project-switch" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-haspopup="menu" title={folder}>
        <FolderGit2 size={14} /> <span>{name}</span> <ChevronDown size={13} />
      </button>
      {open && (
        <div className="popmenu" role="menu">
          <div className="popmenu-label">Recent projects</div>
          {recent.map((p) => (
            <button key={p.path} role="menuitem" className="popmenu-item" onClick={() => { setOpen(false); onOpen(p.path); }}>
              <span className="popmenu-check">{p.path === folder && <Check size={13} />}</span>
              <span className="popmenu-text"><strong>{p.name}</strong><span className="faint mono">{p.path}</span></span>
            </button>
          ))}
          {!recent.length && <div className="popmenu-empty faint">Nothing else yet.</div>}
          <hr />
          <button role="menuitem" className="popmenu-item" onClick={() => { setOpen(false); onPick(); }}>
            <span className="popmenu-check"><FolderPlus size={14} /></span><span className="popmenu-text"><strong>Open another folder…</strong></span>
          </button>
          <Link role="menuitem" className="popmenu-item" to="/data?tab=projects" onClick={() => setOpen(false)}>
            <span className="popmenu-check"><FolderOpen size={14} /></span><span className="popmenu-text"><strong>All projects</strong></span>
          </Link>
        </div>
      )}
    </div>
  );
}

/** Vixana's editor: VS Code in Vixana's colours, with the project switcher and a coding agent beside it. */
export function Code() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const wanted = params.get("folder") ?? "";
  const [status, setStatus] = useState<VsCodeStatus | null>(null);
  const [opened, setOpened] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [more, setMore] = useState(false);
  const [hook, setHook] = useState<{ repos: string[]; repo: string; address: string } | null>(null);
  const [agent, setAgent] = useState(() => {
    try { return localStorage.getItem(SIDE_KEY) !== "closed"; } catch { return true; }
  });
  const moreBox = useRef<HTMLDivElement>(null);
  useOutsideClick(moreBox, () => setMore(false), more);

  const open = useCallback((path: string) => {
    setBusy(true);
    setError(null);
    api.vscodeOpen(path, readTheme())
      .then((s) => {
        setStatus(s);
        setOpened(s.folder);
        if (path && params.get("folder")) setParams({}, { replace: true });
      })
      .catch((exc) => setError(message(exc)))
      .finally(() => setBusy(false));
  }, [params, setParams]);

  useEffect(() => {
    api.vscodeStatus().then((s) => { setStatus(s); if (s.installed) open(wanted); }).catch((exc) => setError(message(exc)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // another project chosen while Code is open (a link from Data › Projects)
  useEffect(() => {
    if (wanted && opened && wanted !== opened) open(wanted);
  }, [wanted, opened, open]);

  // the editor wears the app's theme: when it changes, tell the editor (it applies the colours without reloading)
  useEffect(() => {
    if (!opened) return;
    const on = () => void api.vscodeOpen(opened, readTheme()).catch(() => undefined);
    window.addEventListener(THEME_EVENT, on);
    return () => window.removeEventListener(THEME_EVENT, on);
  }, [opened]);

  const installing = status?.job?.status === "running";
  useEffect(() => {
    if (!installing) return;
    const id = window.setInterval(() => {
      api.vscodeStatus().then((s) => { setStatus(s); if (s.job?.status === "ok") open(""); }).catch((exc) => setError(message(exc)));
    }, 1500);
    return () => window.clearInterval(id);
  }, [installing, open]);

  const act = (job: () => Promise<string>) => {
    setMore(false);
    setNote("Working…");
    setError(null);
    job().then(setNote).catch((exc) => { setNote(null); setError(message(exc)); });
  };
  const togglePanel = (v: boolean) => {
    setAgent(v);
    try { localStorage.setItem(SIDE_KEY, v ? "open" : "closed"); } catch { /* storage unavailable */ }
  };

  if (!opened) {
    return (
      <div className="embed-host">
        <EmbedBar title="Code" icon={<Code2 size={16} strokeWidth={1.7} />} />
        <div className="auto-first code-welcome">
          <Code2 size={34} strokeWidth={1.4} />
          <h1>{installing ? "Setting up the editor…" : "Code, inside Vixana"}</h1>
          <p style={{ maxWidth: 560 }}>
            {status && !status.supported ? "The editor inside Vixana is available on Linux and macOS."
              : "A full code editor with a coding agent beside it. The agent reads your project, edits files, runs commands you approve and shows every change."}
          </p>
          {status?.supported && !status.installed && !installing && (
            <>
              <button className="btn primary" onClick={() => void api.vscodeInstall().then(() => api.vscodeStatus()).then(setStatus).catch((exc) => setError(message(exc)))}>
                Set up the editor
              </button>
              <p className="faint" style={{ fontSize: 12.5 }}>A one-time download of about 2 GB.</p>
            </>
          )}
          {(busy || !status) && !error && <p className="muted"><LoaderCircle size={15} className="spin" /> Starting…</p>}
          {status?.job && status.job.status !== "ok" && (
            <div className="ai-job" style={{ width: "min(640px, 100%)", textAlign: "left" }}>
              <pre className="ai-log">{status.job.lines.slice(-12).join("\n") || "Starting…"}</pre>
            </div>
          )}
          {error && <div className="notice error"><CircleAlert size={14} /> {error}</div>}
          {error && status?.installed && <button className="btn" onClick={() => open(wanted)}>Try again</button>}
        </div>
      </div>
    );
  }
  return (
    <div className="n8n-host">
      <EmbedBar title="Code" icon={<Code2 size={16} strokeWidth={1.7} />}>
        <ProjectMenu folder={opened} onOpen={open} onPick={() => setPicking(true)} />
        {busy && <LoaderCircle size={14} className="spin faint" />}
        <span className="spacer" />
        <div className="menu-host" ref={moreBox}>
          <button className="icon-btn" aria-label="More" aria-expanded={more} aria-haspopup="menu" title="More" onClick={() => setMore((v) => !v)}><MoreHorizontal size={17} /></button>
          {more && (
            <div className="popmenu right" role="menu">
              <button role="menuitem" className="popmenu-item" onClick={() => act(async () => { const r = await api.vscodePlug(); return r.written.length ? `Added ${r.written.join(", ")}` : "Vixana's tools are already in this project"; })}>
                <span className="popmenu-text"><strong>Add Vixana tools to this project</strong><span className="faint">Let Claude Code and Codex see your models, data and automations</span></span>
              </button>
              <button role="menuitem" className="popmenu-item" onClick={() => act(async () => `${(await api.vscodeExport()).written.length} automation(s) written to automations/`)}>
                <span className="popmenu-text"><strong>Save automations here</strong><span className="faint">Write each automation to automations/*.json</span></span>
              </button>
              <button role="menuitem" className="popmenu-item" onClick={() => {
                setMore(false);
                setHook(hook ? null : { repos: [], repo: "", address: "" });
                void api.deployRepositories().then((r) => setHook((h) => h && { ...h, repos: r.repositories.map((x) => x.name) })).catch((exc) => setError(message(exc)));
              }}>
                <span className="popmenu-text"><strong>Connect GitHub</strong><span className="faint">Call a webhook on every push</span></span>
              </button>
              <hr />
              <button role="menuitem" className="popmenu-item" onClick={() => navigate("/settings/ai")}>
                <span className="popmenu-text"><strong>Agents and accounts</strong><span className="faint">Sign in to Claude Code, Codex or add an API key</span></span>
              </button>
              <button role="menuitem" className="popmenu-item danger" onClick={() => {
                setMore(false);
                void askConfirm({
                  title: "Stop Code server?",
                  message: "Shut down the local VS Code background server? Unsaved edits in open editors may be lost.",
                  confirmLabel: "Stop server",
                  danger: true,
                }).then((ok) => { if (ok) void api.vscodeStop().then((s) => { setStatus(s); setOpened(null); setNote("Code server stopped."); }).catch((exc) => setError(message(exc))); });
              }}>
                <span className="popmenu-text"><strong>Stop Code server</strong><span className="faint">Shut down the background VS Code engine</span></span>
              </button>
            </div>
          )}
        </div>
        <button className={`btn small${agent ? " primary" : ""}`} onClick={() => togglePanel(!agent)} aria-pressed={agent} title={agent ? "Close the agent" : "Open the coding agent"}>
          <Sparkles size={13} /> Agent
        </button>
      </EmbedBar>
      {(note || error || status?.error) && <div className={`code-note${error || status?.error ? " bad-text" : ""}`}>{error || status?.error || note}</div>}
      {hook && (
        <form className="code-note" onSubmit={(e) => { e.preventDefault(); act(async () => { await api.vscodeWebhook(hook.repo, hook.address); setHook(null); return `${hook.repo} now calls that address on every push`; }); }}>
          <select className="input" aria-label="Repository" required value={hook.repo} onChange={(e) => setHook({ ...hook, repo: e.target.value })}>
            <option value="">Repository…</option>
            {hook.repos.map((r) => <option key={r}>{r}</option>)}
          </select>
          <input className="input" aria-label="Webhook address" required placeholder="https://your-server/webhook/…" value={hook.address}
            onChange={(e) => setHook({ ...hook, address: e.target.value })} />
          <button className="btn small primary">Add webhook</button>
          <span className="faint">The address of a Webhook node on a server; GitHub cannot reach this computer.</span>
        </form>
      )}
      <div className="n8n-split">
        <iframe className="n8n-frame" key={opened} src={`/vscode/?folder=${encodeURIComponent(opened)}`} title="Code editor"
          onLoad={(e) => openOutside(e.currentTarget.contentWindow)}
          allow="clipboard-read; clipboard-write" />
        <div className="n8n-side code-agent" hidden={!agent}>
          <AssistantPanel key={opened} kind="code" target={opened} title="Agent" onClose={() => togglePanel(false)} />
        </div>
      </div>
      {picking && <FolderPicker start={opened} onPick={(p) => { setPicking(false); open(p); }} onClose={() => setPicking(false)} />}
    </div>
  );
}
