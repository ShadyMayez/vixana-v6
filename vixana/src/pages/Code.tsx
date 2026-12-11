import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CircleAlert, Code2, FolderOpen, LoaderCircle } from "lucide-react";
import { api, type VsCodeStatus } from "../lib/api";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** In the desktop window a new tab goes nowhere: VS Code's links (an agent's sign-in) open in the browser. */
function openOutside(frame: Window | null) {
  if (!frame || !("__TAURI__" in window)) return;
  frame.open = (url) => {
    if (url && /^https?:/.test(String(url))) void api.openUrl(String(url));
    return null;
  };
}

/** VS Code inside Vixana: set up once, then shown here on the chosen folder. */
export function Code() {
  const [status, setStatus] = useState<VsCodeStatus | null>(null);
  const [folder, setFolder] = useState("");
  const [opened, setOpened] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [hook, setHook] = useState<{ repos: string[]; repo: string; address: string } | null>(null);

  const open = useCallback((path: string) => {
    setBusy(true);
    setError(null);
    api.vscodeOpen(path)
      .then((s) => { setStatus(s); setFolder(s.folder); setOpened(s.folder); })
      .catch((exc) => setError(message(exc)))
      .finally(() => setBusy(false));
  }, []);

  useEffect(() => {
    api.vscodeStatus().then((s) => { setStatus(s); setFolder(s.folder); if (s.installed) open(""); }).catch((exc) => setError(message(exc)));
  }, [open]);

  const installing = status?.job?.status === "running";
  useEffect(() => {
    if (!installing) return;
    const id = window.setInterval(() => {
      api.vscodeStatus().then((s) => { setStatus(s); if (s.job?.status === "ok") open(""); }).catch((exc) => setError(message(exc)));
    }, 1500);
    return () => window.clearInterval(id);
  }, [installing, open]);

  const act = (job: () => Promise<string>) => {
    setNote("Working…");
    setError(null);
    job().then(setNote).catch((exc) => { setNote(null); setError(message(exc)); });
  };

  if (!opened) {
    return (
      <div className="auto-first">
        <Code2 size={34} />
        <h1>{installing ? "Setting up VS Code…" : "VS Code, inside Vixana"}</h1>
        <p style={{ maxWidth: 560 }}>
          {status && !status.supported ? "VS Code inside Vixana is available on Linux and macOS."
            : "With Claude Code and Codex (sign in with your own accounts), and Vixana's models, data and automations within their reach."}
        </p>
        {status?.supported && !status.installed && !installing && (
          <button className="btn primary" onClick={() => void api.vscodeInstall().then(() => api.vscodeStatus()).then(setStatus).catch((exc) => setError(message(exc)))}>
            Set up VS Code (a large download, once: about 2 GB on disk)
          </button>
        )}
        {(busy || !status) && !error && <p className="muted"><LoaderCircle size={15} className="spin" /> Starting…</p>}
        {status?.job && status.job.status !== "ok" && (
          <div className="ai-job" style={{ width: "min(640px, 100%)", textAlign: "left" }}>
            <pre className="ai-log">{status.job.lines.slice(-12).join("\n") || "Starting…"}</pre>
          </div>
        )}
        {error && <div className="notice error"><CircleAlert size={14} /> {error}</div>}
        {error && status?.installed && <button className="btn" onClick={() => open("")}>Try again</button>}
      </div>
    );
  }
  return (
    <div className="n8n-host">
      <form className="n8n-tabs" onSubmit={(e) => { e.preventDefault(); setOpened(null); open(folder); }}>
        <FolderOpen size={15} />
        <input className="input" aria-label="Project folder" value={folder} onChange={(e) => setFolder(e.target.value)} style={{ flex: "0 1 460px" }} />
        <button className="btn small" disabled={busy}>Open folder</button>
        <span className="spacer" />
        <Link className="btn small" to="/settings/ai" title="Sign in to Claude Code and Codex with your accounts">Sign in to agents</Link>
        <button type="button" className="btn small" title="Let Claude Code and Codex in this project see Vixana's models, data and automations"
          onClick={() => act(async () => { const r = await api.vscodePlug(); return r.written.length ? `Added ${r.written.join(", ")}` : "Vixana's tools are already in this project"; })}>
          Add Vixana tools
        </button>
        <button type="button" className="btn small" title="Write each automation to automations/*.json in this project"
          onClick={() => act(async () => `${(await api.vscodeExport()).written.length} automation(s) written to automations/`)}>
          Save automations here
        </button>
        <button type="button" className="btn small" onClick={() => {
          setHook(hook ? null : { repos: [], repo: "", address: "" });
          void api.deployRepositories().then((r) => setHook((h) => h && { ...h, repos: r.repositories.map((x) => x.name) })).catch((exc) => setError(message(exc)));
        }}>Connect GitHub</button>
      </form>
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
      <iframe className="n8n-frame" key={opened} src={`/vscode/?folder=${encodeURIComponent(opened)}`} title="VS Code"
        onLoad={(e) => openOutside(e.currentTarget.contentWindow)}
        allow="clipboard-read; clipboard-write" />
    </div>
  );
}
