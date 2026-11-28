import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, X } from "lucide-react";
import { api, type ExperimentModel, type NodeSpec } from "../lib/api";
import { TEMPLATES, type Specs } from "../lib/flow";
import { usePoll } from "../lib/usePoll";
import { PageHead, StatusBadge } from "../components/Shell";
import { FlowIcon, TRIGGER_ICONS, TRIGGER_LABELS } from "../components/FlowIcon";

function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const seconds = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

function NewAutomation({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function create(key: string) {
    setBusy(key);
    setError(null);
    try {
      const [{ nodes: catalog }, { models }] = await Promise.all([api.automationCatalog(), api.automationModels()]);
      const specs: Specs = Object.fromEntries(catalog.map((s: NodeSpec) => [s.type, s]));
      const template = TEMPLATES.find((t) => t.key === key)!;
      const graph = template.build(specs, models as ExperimentModel[]);
      const name = key === "blank" ? "Untitled automation" : template.title;
      const created = await api.createAutomation({ name, ...graph });
      navigate(`/automations/${created.id}`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setBusy(null);
    }
  }

  return (
    <div className="panel" style={{ marginBottom: 24 }}>
      <div className="section-title">
        <h2>Start from</h2>
        <span className="spacer" />
        <button className="icon-btn" aria-label="Close" onClick={onClose}><X size={16} /></button>
      </div>
      {error && <div className="notice error" style={{ marginBottom: 12 }}>{error}</div>}
      <div className="template-grid">
        {TEMPLATES.map((t) => (
          <button key={t.key} className="template" onClick={() => void create(t.key)} disabled={busy !== null}>
            <strong>{busy === t.key ? "Creating…" : t.title}</strong>
            <span>{t.text}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function Automations() {
  const { data, error, loading } = usePoll(api.automations, 5000);
  const [creating, setCreating] = useState(false);
  const rows = data?.automations ?? [];
  return (
    <>
      <PageHead
        title="Automations"
        subtitle="Workflows that run on this computer: a trigger, your trained models as steps, and what to do with their predictions."
        actions={<button className="btn primary" onClick={() => setCreating(true)}><Plus size={15} /> New automation</button>}
      />
      {creating && <NewAutomation onClose={() => setCreating(false)} />}
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      {loading && !data ? <div className="panel empty">Loading automations…</div> : !rows.length ? (
        !creating && (
          <div className="panel empty">
            No automations yet. Make one to score files or answer other programs with a model from <Link to="/automl">your experiments</Link>.
            <div style={{ marginTop: 16 }}><button className="btn" onClick={() => setCreating(true)}><Plus size={15} /> New automation</button></div>
          </div>
        )
      ) : (
        <div className="panel flush">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Trigger</th><th>State</th><th>Last run</th><th className="num">Steps</th><th>Changed</th></tr></thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id}>
                    <td><Link to={`/automations/${a.id}`}>{a.name}</Link></td>
                    <td>
                      <span className="row" style={{ gap: 7 }}>
                        <FlowIcon name={TRIGGER_ICONS[a.trigger_type ?? ""] ?? "workflow"} size={14} />
                        {TRIGGER_LABELS[a.trigger_type ?? ""] ?? "None"}
                      </span>
                    </td>
                    <td>{a.running ? <StatusBadge status="running" /> : a.active ? <span className="badge ok"><span className="dot" />On</span> : <span className="badge"><span className="dot" />Off</span>}</td>
                    <td>{a.last_run ? <span className="row" style={{ gap: 8 }}><StatusBadge status={a.last_run.status === "success" ? "completed" : a.last_run.status === "error" ? "failed" : a.last_run.status} /><span className="faint">{ago(a.last_run.started_at)}</span></span> : <span className="faint">Never</span>}</td>
                    <td className="num">{a.nodes}</td>
                    <td className="faint">{ago(a.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
