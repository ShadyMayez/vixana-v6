import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ExternalLink, LoaderCircle, Rocket, RotateCw, Unplug } from "lucide-react";
import { api, type CoolifyDashboard, type DeployApp, type DeployProgress, type DeployStatus, type DeployTargets, type Repository } from "../lib/api";
import { EmbedBar } from "../components/EmbedBar";
import { PageHead } from "../components/Shell";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));
const DONE = ["finished", "failed", "cancelled-by-user"];

function Connect({ status, onDone }: { status: DeployStatus; onDone: (s: DeployStatus) => void }) {
  const [url, setUrl] = useState(status.url);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    api.connectCoolify(url, token).then(onDone).catch((exc) => setError(message(exc))).finally(() => setBusy(false));
  };
  return (
    <form className="panel" style={{ maxWidth: 640 }} onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>Connect your server</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Once. Vixana deploys through Coolify on your VPS: turn its API on (Settings), then create a token under
        Keys &amp; Tokens › API tokens with read, write and deploy permission.
      </p>
      <label className="field"><span>Coolify address</span>
        <input className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://coolify.example.com" required /></label>
      <label className="field"><span>API token</span>
        <input className="input" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="paste it here" required />
        <span className="hint">Kept on this computer, sent only to that address.</span></label>
      {error && <div className="notice error">{error}</div>}
      <button className="btn primary" disabled={busy}>{busy && <LoaderCircle size={14} className="spin" />} Connect</button>
    </form>
  );
}

/** GitHub calls a webhook on every push (moved here from the Code page: it is about the repository, not the editor). */
function PushWebhook({ repos }: { repos: Repository[] }) {
  const [repo, setRepo] = useState("");
  const [address, setAddress] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  return (
    <form className="panel" onSubmit={(e) => {
      e.preventDefault();
      setError(null);
      setNote(null);
      api.vscodeWebhook(repo, address).then(() => { setNote(`${repo} now calls that address on every push.`); setAddress(""); }).catch((exc) => setError(message(exc)));
    }}>
      <h2 style={{ marginTop: 0 }}>Call a webhook on every push</h2>
      <p className="faint" style={{ marginTop: 0, fontSize: 12.5 }}>The address of a Webhook node on a server; GitHub cannot reach this computer.</p>
      <div className="data-form">
        <label className="field"><span>Repository</span>
          <select className="input" required value={repo} onChange={(e) => setRepo(e.target.value)} aria-label="Repository for the webhook">
            <option value="">Choose…</option>{repos.map((r) => <option key={r.name} value={r.name}>{r.name}</option>)}
          </select></label>
        <label className="field"><span>Webhook address</span>
          <input className="input" required placeholder="https://your-server/webhook/…" value={address} onChange={(e) => setAddress(e.target.value)} aria-label="Webhook address" /></label>
      </div>
      {note && <p className="faint">{note}</p>}
      {error && <div className="notice error">{error}</div>}
      <button className="btn small primary" disabled={!repo || !address}>Add webhook</button>
    </form>
  );
}

function QuickDeploy() {
  const [status, setStatus] = useState<DeployStatus | null>(null);
  const [repos, setRepos] = useState<Repository[]>([]);
  const [targets, setTargets] = useState<DeployTargets | null>(null);
  const [apps, setApps] = useState<DeployApp[]>([]);
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("");
  const [server, setServer] = useState("");
  const [project, setProject] = useState("");
  const [githubApp, setGithubApp] = useState("");
  const [port, setPort] = useState("3000");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [run, setRun] = useState<{ deployment: string; app: string } | null>(null);
  const [progress, setProgress] = useState<DeployProgress | null>(null);
  const log = useRef<HTMLPreElement>(null);

  const load = useCallback(() => {
    api.deployStatus().then((s) => {
      setStatus(s);
      if (!s.connected) return;
      api.deployTargets().then((t) => { setTargets(t); setServer((v) => v || t.servers[0]?.uuid || ""); }).catch((exc) => setError(message(exc)));
      api.deployApplications().then((r) => setApps(r.applications)).catch((exc) => setError(message(exc)));
      api.deployRepositories().then((r) => setRepos(r.repositories)).catch((exc) => setError(message(exc)));
    }).catch((exc) => setError(message(exc)));
  }, []);
  useEffect(load, [load]);

  useEffect(() => {
    if (!run) return;
    let stop = false;
    let timer = 0;
    const tick = () => api.deployment(run.deployment, run.app).then((p) => {
      if (stop) return;
      setProgress(p);
      if (DONE.includes(p.status)) load();
      else timer = window.setTimeout(tick, 3000);
    }).catch((exc) => { if (!stop) setError(message(exc)); });
    void tick();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [run, load]);
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [progress]);

  const chosen = repos.find((r) => r.name === repo);
  const start = (job: () => Promise<{ app: string; deployment: string; message?: string }>) => {
    setBusy(true);
    setError(null);
    setProgress(null);
    job().then((out) => {
      if (out.deployment) setRun({ app: out.app, deployment: out.deployment });
      else setError(out.message || "Coolify did not start a deployment");
      load();
    }).catch((exc) => setError(message(exc))).finally(() => setBusy(false));
  };

  if (!status) return <><PageHead title="Deploy" subtitle="From your GitHub repository to your server." />{error ? <div className="notice error">{error}</div> : <p className="muted">Loading…</p>}</>;
  return (
    <>
      <PageHead title="Deploy" subtitle="From your GitHub repository to your server, through your Coolify. No Dockerfile needed." />
      {!status.connected ? <Connect status={status} onDone={() => load()} /> : (
        <div className="stack">
          <div className="data-bar">
            <p className="faint" style={{ margin: 0 }}>Connected to {status.url}{status.github ? ` · GitHub: ${status.github}` : ""}</p>
            <span className="spacer" />
            <button className="btn small quiet" onClick={() => void api.disconnectCoolify().then(setStatus)}><Unplug size={13} /> Disconnect</button>
          </div>
          {!status.github && <div className="notice">Sign in to GitHub on this computer to list your repositories: run <code>gh auth login</code> in a terminal.</div>}
          <div className="panel">
            <h2 style={{ marginTop: 0 }}>Deploy a repository</h2>
            <div className="data-form">
              <label className="field"><span>Repository</span>
                <select className="input" value={repo} onChange={(e) => { setRepo(e.target.value); setBranch(repos.find((r) => r.name === e.target.value)?.branch ?? "main"); }}>
                  <option value="">Choose…</option>
                  {repos.map((r) => <option key={r.name} value={r.name}>{r.name}{r.private ? " (private)" : ""}</option>)}
                </select></label>
              <label className="field"><span>Branch</span><input className="input" value={branch} onChange={(e) => setBranch(e.target.value)} /></label>
              <label className="field"><span>Server</span>
                <select className="input" value={server} onChange={(e) => setServer(e.target.value)}>{targets?.servers.map((s) => <option key={s.uuid} value={s.uuid}>{s.name}</option>)}</select></label>
              <label className="field"><span>Project</span>
                <select className="input" value={project} onChange={(e) => setProject(e.target.value)}>
                  <option value="">New project</option>
                  {targets?.projects.map((p) => <option key={p.uuid} value={p.uuid}>{p.name}</option>)}
                </select></label>
              <label className="field"><span>Port the app listens on</span><input className="input" inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value)} /></label>
              {chosen?.private && !!targets?.github_apps.length && (
                <label className="field"><span>Access to the private repository</span>
                  <select className="input" value={githubApp} onChange={(e) => setGithubApp(e.target.value)}>
                    <option value="">A read-only deploy key (made now)</option>
                    {targets.github_apps.map((a) => <option key={a.uuid} value={a.uuid}>GitHub App: {a.name}</option>)}
                  </select></label>
              )}
            </div>
            {chosen?.private && !githubApp && <p className="faint" style={{ fontSize: 12.5 }}>Deploying adds a read-only deploy key to {repo} with your GitHub sign-in.</p>}
            <button className="btn primary" disabled={busy || !repo || !server}
              onClick={() => start(() => api.deployRepository({ repo, branch, server, project, port: Number(port) || 3000, private: !!chosen?.private, github_app: chosen?.private ? githubApp : "" }))}>
              {busy ? <LoaderCircle size={15} className="spin" /> : <Rocket size={15} />} Deploy
            </button>
          </div>
          <PushWebhook repos={repos} />
          {error && <div className="notice error">{error}</div>}
          {run && (
            <div className="panel">
              <div className="section-title">
                <h2>Deployment: {progress?.status.replace(/_/g, " ") ?? "starting"}</h2>
                {progress && !DONE.includes(progress.status) && <LoaderCircle size={14} className="spin" />}
                <span className="spacer" />
                {progress?.url && <a className="btn small" href={progress.url} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Open the app</a>}
              </div>
              <pre className="deploy-log" ref={log}>{progress?.log.join("\n") || "Waiting for the build log…"}</pre>
            </div>
          )}
          <div className="panel flush">
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Application</th><th>Repository</th><th>Status</th><th>Address</th><th /></tr></thead>
                <tbody>
                  {apps.map((a) => (
                    <tr key={a.uuid}>
                      <td>{a.name}</td><td className="faint">{a.repository}{a.branch ? ` · ${a.branch}` : ""}</td><td>{a.status}</td>
                      <td>{a.url && <a href={a.url.split(",")[0]} target="_blank" rel="noreferrer">{a.url.split(",")[0]}</a>}</td>
                      <td><button className="btn small" disabled={busy} onClick={() => start(() => api.redeploy(a.uuid))}><RotateCw size={13} /> Redeploy</button></td>
                    </tr>
                  ))}
                  {!apps.length && <tr><td colSpan={5} className="faint">Nothing deployed yet.</td></tr>}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

const INSTALL = "curl -fsSL https://cdn.coollabs.io/coolify/install.sh | sudo bash";

/** The real Coolify (Cloud or the user's server) inside this tab. */
function Coolify() {
  const [dash, setDash] = useState<CoolifyDashboard | null>(null);
  const [local, setLocal] = useState<string | null>(null);
  const [address, setAddress] = useState("");
  const [error, setError] = useState<string | null>(null);

  const open = useCallback((to: string) => {
    setError(null);
    api.openCoolify(to).then((d) => { setDash(d); setLocal(d.local ?? null); }).catch((exc) => setError(message(exc)));
  }, []);
  useEffect(() => {
    api.coolifyDashboard().then((d) => { setDash(d); if (d.address) open(""); }).catch((exc) => setError(message(exc)));
  }, [open]);

  if (local && dash) {
    return (
      <>
        <div className="code-note">
          <span className="faint">{dash.address}</span>
          <span className="spacer" />
          <a className="btn small quiet" href={dash.address} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Open in browser</a>
          <button className="btn small quiet" onClick={() => void api.forgetCoolify().then((d) => { setDash(d); setLocal(null); })}><Unplug size={13} /> Change server</button>
        </div>
        <iframe className="n8n-frame deploy-frame" src={`${local}/`} title="Coolify" allow="clipboard-read; clipboard-write" />
      </>
    );
  }
  return (
    <div className="auto-first">
      <Rocket size={34} />
      <h1>Coolify, inside Vixana</h1>
      <p style={{ maxWidth: 560 }}>Open-source hosting on your own server. Where is yours? You sign in on Coolify's own page.</p>
      {dash && !dash.address && (
        <>
          <button className="btn primary" onClick={() => open(dash.cloud)}>Coolify Cloud</button>
          <form className="row" style={{ gap: 8, width: "min(520px, 100%)" }} onSubmit={(e) => { e.preventDefault(); open(address); }}>
            <input className="input" aria-label="Your server's Coolify address" placeholder="https://coolify.example.com" value={address} onChange={(e) => setAddress(e.target.value)} required />
            <button className="btn">My server</button>
          </form>
          <p className="faint" style={{ fontSize: 12.5, maxWidth: 560 }}>No Coolify yet? On your server, run <code>{INSTALL}</code> and then open port 8000.</p>
        </>
      )}
      {error && <div className="notice error">{error}</div>}
      {error && dash?.address && <button className="btn" onClick={() => void api.forgetCoolify().then(setDash)}>Change server</button>}
    </div>
  );
}

const TAB_KEY = "vixana.deploy.tab";

/** Deploy: Coolify itself, and a one-button deploy from a GitHub repository through its API. */
export function Deploy() {
  const [tab, setTab] = useState(() => { try { return localStorage.getItem(TAB_KEY) || "coolify"; } catch { return "coolify"; } });
  const pick = (t: string) => { setTab(t); try { localStorage.setItem(TAB_KEY, t); } catch { /* storage unavailable */ } };
  return (
    <div className="n8n-host">
      <EmbedBar title="Deploy" icon={<Rocket size={16} strokeWidth={1.7} />}>
        <div className="seg embed-tabs" role="tablist" aria-label="Deploy">
          {[["coolify", "Coolify"], ["quick", "Quick deploy"]].map(([id, label]) => (
            <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "on" : ""} onClick={() => pick(id)}>{label}</button>
          ))}
        </div>
      </EmbedBar>
      {tab === "coolify" ? <Coolify /> : <div className="deploy-quick"><QuickDeploy /></div>}
    </div>
  );
}
