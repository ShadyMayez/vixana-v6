import { useCallback, useEffect, useState } from "react";
import { CircleAlert, Code2, FolderOpen, LoaderCircle } from "lucide-react";
import { api, type VsCodeStatus } from "../lib/api";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** VS Code inside Vixana: set up once, then shown here on the chosen folder. */
export function Code() {
  const [status, setStatus] = useState<VsCodeStatus | null>(null);
  const [folder, setFolder] = useState("");
  const [opened, setOpened] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
        {(error || status?.error) && <span className="bad-text">{error || status?.error}</span>}
        <span className="spacer" />
      </form>
      <iframe className="n8n-frame" key={opened} src={`/vscode/?folder=${encodeURIComponent(opened)}`} title="VS Code"
        allow="clipboard-read; clipboard-write" />
    </div>
  );
}
