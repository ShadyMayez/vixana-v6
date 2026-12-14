import { useCallback, useEffect, useRef, useState } from "react";
import { Download, ExternalLink, LogIn, RefreshCw } from "lucide-react";
import { api, type AgentStatus, type AssistantAgent, type SetupJob } from "../lib/api";

/** One agent program: its state, and Install / Sign in buttons that run the vendor's own installer and sign-in. */
export function AgentRow({ agent, onInstalled }: { agent: AssistantAgent; onInstalled: () => void }) {
  const [status, setStatus] = useState<AgentStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [job, setJob] = useState<SetupJob | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const poll = useRef<number | undefined>(undefined);

  const check = useCallback(async () => {
    setChecking(true);
    try {
      setStatus(await api.agentStatus(agent.id));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setChecking(false);
    }
  }, [agent.id]);

  useEffect(() => {
    void check();
    return () => window.clearInterval(poll.current);
  }, [check]);

  async function start(action: "install" | "login") {
    setError(null);
    try {
      const started = await api.agentSetup(agent.id, action);
      setJob(started);
      window.clearInterval(poll.current);
      poll.current = window.setInterval(async () => {
        const next = await api.setupJob(started.id).catch(() => null);
        if (!next) return;
        setJob(next);
        if (next.status !== "running") {
          window.clearInterval(poll.current);
          if (action === "install") onInstalled();
          void check();
        }
      }, 800);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  const installed = status?.installed ?? agent.available;
  const badge = !installed ? <span className="badge"><span className="dot" />Not installed</span>
    : status?.signed_in ? <span className="badge ok"><span className="dot" />Signed in</span>
    : status?.signed_in === false ? <span className="badge warn"><span className="dot" />Not signed in</span>
    : <span className="badge"><span className="dot" />{checking ? "Checking…" : "Installed"}</span>;

  return (
    <div className="ai-agent-row">
      <div className="ai-row-head">
        <strong>{agent.label}</strong>
        {badge}
        {status?.detail && installed && status.detail !== "Signed in" && <span className="faint" style={{ fontSize: 12.5 }}>{status.detail}</span>}
        <span className="spacer" />
        {!installed && agent.can_install && (
          <button className="btn small primary" onClick={() => void start("install")} disabled={job?.status === "running"}><Download size={14} /> Install</button>
        )}
        {installed && (
          <button className={`btn small${status?.signed_in ? "" : " primary"}`} onClick={() => void start("login")} disabled={job?.status === "running"}>
            <LogIn size={14} /> {status?.signed_in ? "Sign in again" : "Sign in"}
          </button>
        )}
        <button className="icon-btn" title="Check again" aria-label={`Check ${agent.label} again`} onClick={() => void check()} disabled={checking}><RefreshCw size={14} /></button>
        {agent.docs && <button className="icon-btn" title="Its documentation" aria-label={`${agent.label} documentation`} onClick={() => void api.openUrl(agent.docs!)}><ExternalLink size={14} /></button>}
      </div>
      {!installed && agent.install_command && !job && (
        <p className="faint ai-cmd">Installs with the vendor's own installer: <code>{agent.install_command}</code></p>
      )}
      {error && <p className="bad-text">{error}</p>}
      {job && (
        <div className="ai-job">
          <div className="ai-job-head">
            <strong>{job.action === "install" ? "Installing" : "Signing in"}</strong>
            <span className={job.status === "ok" ? "ok-text" : job.status === "error" ? "bad-text" : "faint"}>
              {job.status === "running" ? "in progress…" : job.status === "ok" ? "done" : job.status === "error" ? "did not finish" : "stopped"}
            </span>
            <span className="spacer" />
            {job.status === "running" && <button className="btn small quiet" onClick={() => void api.setupCancel(job.id).then(setJob)}>Stop</button>}
            {job.status !== "running" && <button className="btn small quiet" onClick={() => setJob(null)}>Close</button>}
          </div>
          {job.action === "login" && job.status === "running" && (
            <p style={{ margin: "6px 0" }}>Your browser is opening. Sign in to your account there, then come back. If nothing opened, press the button below.</p>
          )}
          {job.status === "running" && job.urls.length > 0 && (
            <div className="ai-links">
              {job.urls.map((u) => (
                <button key={u} className="btn small" onClick={() => void api.openUrl(u)} title={u}><ExternalLink size={13} /> Open the sign-in page</button>
              ))}
            </div>
          )}
          {job.action === "install" || job.status === "error"
            ? <pre className="ai-log">{job.lines.join("\n")}</pre>
            : <details><summary className="faint">Details</summary><pre className="ai-log">{job.lines.join("\n")}</pre></details>}
          {job.status === "running" && job.action === "login" && (
            <form className="row" style={{ gap: 6 }} onSubmit={(e) => {
              e.preventDefault();
              if (!code.trim()) return;
              void api.setupInput(job.id, code).then(setJob).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
              setCode("");
            }}>
              <input className="input mono" style={{ flex: 1 }} value={code} onChange={(e) => setCode(e.target.value)}
                placeholder="If it asks for a code, paste it here" aria-label="Code from the sign-in page" autoComplete="off" />
              <button className="btn small" type="submit">Send</button>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
