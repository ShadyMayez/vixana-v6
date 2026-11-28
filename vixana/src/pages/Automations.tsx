import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { LoaderCircle, Play, Plus, Trash2 } from "lucide-react";
import { api, type AutomationRow } from "../lib/api";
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

/** Make an empty automation and open it: the editor asks for the first step. */
function useCreate() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await api.createAutomation({ name: "My workflow", nodes: [], edges: [] });
      navigate(`/automations/${created.id}`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
      setBusy(false);
    }
  };
  return { create, busy, error };
}

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** One automation in the list: open it, run it now, switch it on or off, delete it. */
function Row({ a, onChanged, onError }: { a: AutomationRow; onChanged: () => void; onError: (text: string | null) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  async function act(kind: string, job: () => Promise<unknown>) {
    setBusy(kind);
    onError(null);
    try {
      await job();
      onChanged();
    } catch (exc) {
      onError(`${a.name}: ${message(exc)}`);
    } finally {
      setBusy(null);
    }
  }
  const manual = a.trigger_type === "trigger.manual";
  const toggle = () => act("toggle", async () => {
    const full = await api.automation(a.id);
    await api.saveAutomation(a.id, { ...full, active: !a.active });
  });
  return (
    <tr>
      <td><Link to={`/automations/${a.id}`}>{a.name}</Link></td>
      <td>
        <span className="row" style={{ gap: 7 }}>
          <FlowIcon name={TRIGGER_ICONS[a.trigger_type ?? ""] ?? "workflow"} size={14} />
          {TRIGGER_LABELS[a.trigger_type ?? ""] ?? "None"}
        </span>
      </td>
      <td>{a.last_run ? <span className="row" style={{ gap: 8 }}><StatusBadge status={a.running ? "running" : a.last_run.status === "success" ? "completed" : a.last_run.status === "error" ? "failed" : a.last_run.status} /><span className="faint">{ago(a.last_run.started_at)}</span></span> : <span className="faint">Never</span>}</td>
      <td className="num">{a.nodes}</td>
      <td className="faint">{ago(a.updated_at)}</td>
      <td>
        <span className="auto-actions">
          <button className={`switch small${a.active ? " on" : ""}`} role="switch" aria-checked={a.active} aria-label={`${a.name} active`}
            title={manual ? "A manual trigger runs only when you press Run" : a.active ? "On: runs by its trigger while Vixana is open. Click to stop." : "Off. Click to start it on its trigger."}
            onClick={() => void toggle()} disabled={busy !== null || !a.trigger_type || (manual && !a.active)}>
            <span className="knob" />{a.active ? "Active" : "Inactive"}
          </button>
          <button className="icon-btn" title="Run now" aria-label={`Run ${a.name} now`} disabled={busy !== null || a.running || !a.trigger_type}
            onClick={() => void act("run", () => api.runAutomation(a.id))}>
            {busy === "run" || a.running ? <LoaderCircle size={15} className="spin" /> : <Play size={15} />}
          </button>
          {confirm ? (
            <>
              <button className="btn small danger" onClick={() => void act("delete", () => api.deleteAutomation(a.id))} disabled={busy !== null}>Delete</button>
              <button className="btn small quiet" onClick={() => setConfirm(false)}>Keep</button>
            </>
          ) : (
            <button className="icon-btn" title="Delete" aria-label={`Delete ${a.name}`} onClick={() => setConfirm(true)} disabled={busy !== null}><Trash2 size={15} /></button>
          )}
        </span>
      </td>
    </tr>
  );
}

export function Automations() {
  const { data, error, loading, refresh } = usePoll(api.automations, 5000);
  const { create, busy, error: createError } = useCreate();
  const [actionError, setActionError] = useState<string | null>(null);
  const rows = data?.automations ?? [];
  if (!loading && data && !rows.length) {
    return (
      <div className="auto-first">
        <FlowIcon name="workflow" size={34} />
        <h1>Automate with your models</h1>
        <p>Workflows that run on this computer: a trigger, your steps, and your trained models.</p>
        <button className="btn primary auto-first-btn" onClick={() => void create()} disabled={busy}>
          <Plus size={16} /> {busy ? "Creating…" : "Create workflow"}
        </button>
        {(createError || error) && <div className="notice error">{createError || error}</div>}
      </div>
    );
  }
  return (
    <>
      <PageHead
        title="Automations"
        subtitle="Workflows that run on this computer: a trigger, your steps, and your trained models."
        actions={<button className="btn primary" onClick={() => void create()} disabled={busy}><Plus size={15} /> {busy ? "Creating…" : "Create workflow"}</button>}
      />
      {(error || createError || actionError) && <div className="notice error" style={{ marginBottom: 14 }}>{actionError || createError || error}</div>}
      {loading && !data ? <div className="panel empty">Loading automations…</div> : (
        <div className="panel flush">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Name</th><th>Trigger</th><th>Last run</th><th className="num">Steps</th><th>Changed</th><th /></tr></thead>
              <tbody>
                {rows.map((a) => <Row key={a.id} a={a} onChanged={() => void refresh()} onError={setActionError} />)}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
