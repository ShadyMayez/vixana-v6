import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, ChevronDown, CircleAlert, Code2, FolderGit2, FolderOpen, FolderPlus, LoaderCircle } from "lucide-react";
import { api, type AssistantAgent, type AssistantProvider, type Project, type VsCodeStatus } from "../lib/api";
import { readTheme, THEME_EVENT } from "../lib/theme";
import { hookEditor } from "../lib/vscodeFrame";
import { AgentPicker, OWN_INTERFACE } from "../components/AgentPicker";
import { AssistantPanel } from "../components/AssistantPanel";
import { EmbedBar } from "../components/EmbedBar";
import { FolderPicker } from "../components/FolderPicker";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));
const CHOICE_KEY = "vixana.code.choice";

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

/** Vixana's editor: VS Code in Vixana's colours, with the project switcher, and the agent you choose: Claude Code and
 *  Codex open their own panel inside the editor; the others work in Vixana's panel beside it. */
export function Code() {
  const [params, setParams] = useSearchParams();
  const wanted = params.get("folder") ?? "";
  const wantedAgent = params.get("agent") ?? "";
  const [status, setStatus] = useState<VsCodeStatus | null>(null);
  const [opened, setOpened] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [programs, setPrograms] = useState<AssistantAgent[]>([]);
  const [apis, setApis] = useState<AssistantProvider[]>([]);
  const [choice, setChoice] = useState(() => {
    try { return wantedAgent || localStorage.getItem(CHOICE_KEY) || ""; } catch { return wantedAgent; }
  });
  const [panel, setPanel] = useState(true);
  const frame = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    api.assistantAgents().then((r) => {
      const ready = r.agents.filter((a) => a.available);
      setPrograms(ready);
      setApis(r.providers.filter((p) => p.ready));
      setChoice((c) => (c && (ready.some((a) => a.id === c) || r.providers.some((p) => p.ready && `api:${p.id}` === c)) ? c : ready[0]?.id ?? ""));
    }).catch(() => undefined);
  }, []);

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

  // an agent with its own interface (Claude Code, Codex): that interface opens in the editor
  const showOwn = useCallback(async (id: string, tries = 3) => {
    for (let i = 0; i < tries; i += 1) {
      try {
        if ((await api.vscodeAgent(id)).opened) { setNote(null); return; }
      } catch (exc) { setNote(message(exc)); }
      await new Promise((r) => window.setTimeout(r, 2500)); // the editor's extension is still starting
    }
    setNote(`${programs.find((a) => a.id === id)?.label ?? id} did not open in the editor. Is its extension installed? See Settings › AI agents.`);
  }, [programs]);

  const own = OWN_INTERFACE.has(choice);
  const pickAgent = (id: string) => {
    setChoice(id);
    setNote(null);
    try { localStorage.setItem(CHOICE_KEY, id); } catch { /* storage unavailable */ }
    if (params.get("agent")) setParams({}, { replace: true });
    if (OWN_INTERFACE.has(id)) { setPanel(false); if (opened) void showOwn(id); } else setPanel(true);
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
              : "A full code editor with a coding agent. Claude Code and Codex open their own interface inside it; the other agents work in a panel beside it."}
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
        <AgentPicker up={false} right inCode value={choice} onChange={pickAgent} programs={programs} apis={apis} />
      </EmbedBar>
      {(note || error || status?.error) && <div className={`code-note${error || status?.error ? " bad-text" : ""}`}>{error || status?.error || note}</div>}
      <div className="n8n-split">
        <iframe ref={frame} className="n8n-frame" key={opened} src={`/vscode/?folder=${encodeURIComponent(opened)}`} title="Code editor"
          onLoad={(e) => {
            openOutside(e.currentTarget.contentWindow);
            hookEditor(e.currentTarget.contentWindow);
            if (own) window.setTimeout(() => void showOwn(choice), 2500);
          }}
          allow="clipboard-read; clipboard-write" />
        {!own && choice && (
          <div className="n8n-side code-agent" hidden={!panel}>
            <AssistantPanel key={`${opened}:${choice}`} kind="code" target={opened} title="Agent" fixedAgent={choice} onClose={() => setPanel(false)} />
          </div>
        )}
      </div>
      {picking && <FolderPicker start={opened} onPick={(p) => { setPicking(false); open(p); }} onClose={() => setPicking(false)} />}
    </div>
  );
}
