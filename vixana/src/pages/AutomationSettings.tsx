import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Check, LoaderCircle } from "lucide-react";
import { api, type AssistantAgent, type AssistantProvider, type DesktopBackground } from "../lib/api";
import { N8nSetup, useN8n } from "./N8nAutomations";

/** n8n's settings that matter in Vixana, under Vixana's own menu (users, roles and sign-in are Vixana's). */
const SECTIONS: { key: string; label: string; path?: string; text: string }[] = [
  { key: "background", label: "Always running", text: "Keep automations running when Vixana is closed." },
  { key: "agent", label: "Assistant agent", text: "Which of your accounts runs the assistant." },
  { key: "assistant", label: "Assistant permissions", path: "settings/assistant", text: "What the assistant may do without asking." },
  { key: "context", label: "Assistant memory", path: "settings/context", text: "Preferences and skills the assistant keeps." },
  { key: "mcp", label: "MCP access", path: "settings/mcp", text: "Let other AI tools use your workflows." },
  { key: "community", label: "Community nodes", path: "settings/community-nodes", text: "Install extra nodes from npm." },
  { key: "api", label: "API keys", path: "settings/api", text: "Keys for scripts that call your automations." },
];

function AgentChoice() {
  const [agents, setAgents] = useState<AssistantAgent[]>([]);
  const [providers, setProviders] = useState<AssistantProvider[]>([]);
  const [agent, setAgent] = useState("");
  const [model, setModel] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.assistantAgents().then((r) => {
      setAgents(r.agents);
      setProviders(r.providers);
      setAgent(r.automation_agent || "");
      setModel(r.automation_model || "");
    }).catch((exc) => setError(String(exc)));
  }, []);
  const ready = [...agents.filter((a) => a.available).map((a) => ({ id: a.id, label: a.label })),
    ...providers.filter((p) => p.ready).map((p) => ({ id: `api:${p.id}`, label: `${p.label} (API key)` }))];
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.setAutomationAgent(agent, model);
      setSaved(true);
      window.setTimeout(() => setSaved(false), 1600);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="panel" style={{ maxWidth: 720 }}>
      <h2 style={{ marginTop: 0 }}>The assistant in Automations</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Automations have one assistant: n8n's own, with Vixana's knowledge added (your models, your datasets and the
        Vixana nodes). It runs on the account you choose here.
      </p>
      <div className="data-form">
        <label className="field"><span>Runs on</span>
          <select className="input" value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Assistant agent">
            <option value="">{ready[0] ? `Automatic (now ${ready[0].label})` : "Automatic"}</option>
            {ready.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
        </label>
        <label className="field"><span>Model (optional)</span>
          <input className="input mono" value={model} onChange={(e) => setModel(e.target.value)} placeholder="the agent's default" />
        </label>
      </div>
      {!ready.length && <p className="notice">No agent is ready yet. <Link to="/settings/ai">Install and sign in</Link> to Antigravity, Claude Code or Codex, or add an API key.</p>}
      <p className="faint" style={{ fontSize: 12.5 }}>
        An API key answers fastest. An agent program (Antigravity, Claude Code, Codex) uses your plan with that company and
        starts once for each step the assistant takes, so it is slower.
      </p>
      {error && <div className="notice error">{error}</div>}
      <div className="row" style={{ gap: 8 }}>
        <button className="btn primary" onClick={() => void save()} disabled={busy}>
          {busy ? <LoaderCircle size={14} className="spin" /> : saved ? <Check size={14} /> : null} {saved ? "Saved" : "Save"}
        </button>
        <Link className="btn quiet" to="/settings/ai">Manage AI agents</Link>
      </div>
    </div>
  );
}

function Background() {
  const [state, setState] = useState<DesktopBackground | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.desktopBackground().then(setState).catch((exc) => setError(String(exc))); }, []);
  const set = (patch: Partial<Pick<DesktopBackground, "keep_running" | "start_at_login">>) =>
    void api.setDesktopBackground(patch).then(setState).catch((exc) => setError(exc instanceof Error ? exc.message : String(exc)));
  if (!state) return error ? <div className="notice error">{error}</div> : <p className="muted">Loading…</p>;
  return (
    <div className="panel" style={{ maxWidth: 720 }}>
      <h2 style={{ marginTop: 0 }}>Always running</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Active automations (schedules, webhooks, forms, chats) run as long as Vixana's engine runs. Like a chat app, it
        can keep running after you close the window, and open again instantly.
      </p>
      <label className="pf-toggle">
        <input type="checkbox" checked={state.keep_running} onChange={(e) => set({ keep_running: e.target.checked })} />
        <span className="pf-switch" aria-hidden />
        <span>Keep automations running when Vixana is closed
          <span className="hint block">Closing the window leaves the engine and n8n running in the background. Turn this off to stop everything when you close it.</span></span>
      </label>
      <div style={{ height: 14 }} />
      <label className="pf-toggle" style={!state.can_start_at_login ? { opacity: 0.5 } : undefined}>
        <input type="checkbox" checked={state.start_at_login} disabled={!state.can_start_at_login}
          onChange={(e) => set({ start_at_login: e.target.checked })} />
        <span className="pf-switch" aria-hidden />
        <span>Start in the background when I log in
          <span className="hint block">After a restart, automations run again without opening Vixana.{!state.can_start_at_login ? " Available in the desktop app." : ""}</span></span>
      </label>
      {error && <div className="notice error" style={{ marginTop: 12 }}>{error}</div>}
    </div>
  );
}

export function AutomationSettings() {
  const [section, setSection] = useState("background");
  const { status, ready, error, retry } = useN8n();
  const current = SECTIONS.find((s) => s.key === section)!;
  return (
    <div className="aset">
      <nav className="aset-nav" aria-label="Automation settings">
        <Link to="/automations" className="aset-back"><ArrowLeft size={15} /> Automations</Link>
        <h1>Settings</h1>
        {SECTIONS.map((s) => (
          <button key={s.key} className={section === s.key ? "on" : ""} onClick={() => setSection(s.key)}>
            <strong>{s.label}</strong><span>{s.text}</span>
          </button>
        ))}
      </nav>
      <div className="aset-body">
        {current.path ? (ready
          ? <iframe key={current.path} className="n8n-frame" src={`/n8n/${current.path}`} title={current.label} />
          : <N8nSetup status={status} error={error} retry={retry} />)
          : <div style={{ padding: "28px 32px" }}>{section === "background" ? <Background /> : <AgentChoice />}</div>}
      </div>
    </div>
  );
}
