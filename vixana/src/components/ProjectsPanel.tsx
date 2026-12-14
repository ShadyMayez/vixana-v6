import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CircleAlert, Code2, FolderGit2, FolderPlus, GitBranch, LoaderCircle, Trash2 } from "lucide-react";
import { api, type CloneJob, type Project } from "../lib/api";
import { askConfirm } from "./ConfirmDialog";
import { when } from "../lib/format";
import { FolderPicker } from "./FolderPicker";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** The user's code projects: folders opened in Code (or added, or cloned from GitHub), remembered like the sessions
 *  of a coding agent. Each opens straight into Code. */
export function ProjectsPanel() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [clone, setClone] = useState<CloneJob | null>(null);
  const [picking, setPicking] = useState(false);
  const [cloning, setCloning] = useState(false);
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.vscodeProjects().then((r) => { setProjects(r.projects); setClone(r.clone); }).catch((exc) => { setProjects([]); setError(message(exc)); });
  }, []);
  useEffect(load, [load]);
  useEffect(() => {
    if (clone?.status !== "running") return;
    const id = window.setInterval(load, 1500);
    return () => window.clearInterval(id);
  }, [clone?.status, load]);

  const add = (path: string) => {
    setPicking(false);
    setError(null);
    api.addProject(path).then(load).catch((exc) => setError(message(exc)));
  };
  const open = (p: Project) => navigate(`/code?folder=${encodeURIComponent(p.path)}`);

  return (
    <div className="stack">
      <div className="data-bar">
        <p className="faint" style={{ margin: 0, fontSize: 12.5, maxWidth: "70ch" }}>
          Code projects you work on: a folder on this computer, or a GitHub repository. Opening one shows it in <strong>Code</strong>, with the
          coding agent beside it. The folder itself is never changed or deleted from here.
        </p>
        <span className="spacer" />
        <button className="btn" onClick={() => setCloning((v) => !v)}><GitBranch size={15} /> From GitHub</button>
        <button className="btn primary" onClick={() => setPicking(true)}><FolderPlus size={15} /> Add a folder</button>
      </div>
      {cloning && (
        <form className="panel row" style={{ gap: 10 }} onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          api.cloneProject(url).then((j) => { setClone(j); setUrl(""); setCloning(false); }).catch((exc) => setError(message(exc)));
        }}>
          <input className="input grow" style={{ flex: 1 }} aria-label="Repository address" required placeholder="https://github.com/owner/repository" value={url} onChange={(e) => setUrl(e.target.value)} />
          <button className="btn primary" disabled={clone?.status === "running"}>Download</button>
        </form>
      )}
      {clone && clone.status !== "ok" && (
        <div className={`notice${clone.status === "error" ? " error" : ""}`}>
          {clone.status === "running" ? <><LoaderCircle size={13} className="spin" /> Downloading {clone.url}…</> : <><CircleAlert size={13} /> Could not download {clone.url}</>}
          <pre className="ai-log" style={{ marginTop: 8 }}>{clone.lines.slice(-6).join("\n")}</pre>
        </div>
      )}
      {error && <div className="notice error"><CircleAlert size={13} /> {error}</div>}
      {!projects ? <p className="muted">Loading…</p> : !projects.length ? (
        <div className="panel empty">
          <FolderGit2 size={26} strokeWidth={1.4} />
          <strong>No projects yet</strong>
          <span>Add a folder, download a repository from GitHub, or open a folder in Code: it is remembered here.</span>
        </div>
      ) : (
        <div className="project-grid">
          {projects.map((p) => (
            <article key={p.path} className={`project${p.exists ? "" : " missing"}`}>
              <div className="project-head">
                <FolderGit2 size={18} strokeWidth={1.5} />
                <h3 title={p.name}>{p.name}</h3>
                {!p.exists && <span className="badge warn"><span className="dot" />Missing</span>}
              </div>
              <code className="project-path" title={p.path}>{p.path}</code>
              <div className="project-meta">
                {p.git ? <span className="tag"><GitBranch size={11} /> {p.branch || "git"}</span> : <span className="faint">Not a git project</span>}
                {p.remote && <span className="faint project-remote" title={p.remote}>{p.remote.replace(/^https?:\/\//, "").replace(/\.git$/, "")}</span>}
              </div>
              <div className="project-foot">
                <span className="faint">{p.opened ? `Opened ${when(p.opened)}` : "Not opened yet"}</span>
                <span className="spacer" />
                <button className="icon-btn" aria-label={`Remove ${p.name} from the list`} title="Remove from the list (the folder stays)"
                  onClick={() => void askConfirm({
                    title: "Remove project?",
                    message: `Remove "${p.name}" from your projects list? The folder and its files stay on disk.`,
                    confirmLabel: "Remove",
                    danger: true,
                  }).then((ok) => { if (ok) void api.removeProject(p.path).then(load).catch((exc) => setError(message(exc))); })}>
                  <Trash2 size={15} />
                </button>
                <button className="btn small primary" disabled={!p.exists} onClick={() => open(p)}><Code2 size={14} /> Open in Code</button>
              </div>
            </article>
          ))}
        </div>
      )}
      {picking && <FolderPicker onPick={add} onClose={() => setPicking(false)} />}
    </div>
  );
}
