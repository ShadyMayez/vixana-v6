import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { METRIC_LABELS, fmt } from "../lib/format";
import { PageHead, StatusBadge } from "../components/Shell";
import { PredictPanel } from "../components/PredictPanel";

export function Models({ deployments = false }: { deployments?: boolean }) {
  const { data, error, loading } = usePoll(api.models, 10000);
  const models = data?.models ?? [];
  const [selected, setSelected] = useState<string>("");
  const active = selected || models[0]?.model_id || "";
  return (
    <>
      <PageHead
        title={deployments ? "Deployments" : "Models"}
        subtitle={deployments
          ? "Score new data with a registered model. Predictions run locally and are saved as CSV."
          : "Registered models from finished AutoML jobs, with their versions and metrics."}
      />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      {loading && !data ? <div className="panel empty">Loading models…</div> : !models.length ? (
        <div className="panel empty">No registered models yet. Finished <Link to="/automl">AutoML jobs</Link> register their model here.</div>
      ) : deployments ? (
        <div className="stack">
          <div className="field" style={{ maxWidth: 520 }}>
            <label htmlFor="model-select">Model</label>
            <select id="model-select" className="input" value={active} onChange={(e) => setSelected(e.target.value)}>
              {models.map((m) => <option key={m.model_id} value={m.model_id}>{m.model_id} — {m.model_name} ({m.task_type}, target {m.target_col})</option>)}
            </select>
          </div>
          {active && <PredictPanel key={active} modelId={active} />}
        </div>
      ) : (
        <div className="panel flush">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Model</th><th>Status</th><th>Framework</th><th>Task</th><th>Target</th><th className="num">Headline metric</th><th>Created</th></tr></thead>
              <tbody>
                {models.map((m) => {
                  const headline = m.metrics?.roc_auc != null ? ["roc_auc", m.metrics.roc_auc] : m.metrics?.log_loss != null ? ["log_loss", m.metrics.log_loss] : m.metrics?.mae != null ? ["mae", m.metrics.mae] : [m.metric_name, m.metric_value];
                  return (
                    <tr key={m.model_id}>
                      <td><Link to={`/models/${encodeURIComponent(m.model_id)}`} className="mono">{m.model_id}</Link></td>
                      <td><StatusBadge status={m.status === "experimental" ? "research" : m.status} /></td>
                      <td>{m.model_name}</td>
                      <td>{m.task_type}</td>
                      <td className="mono">{m.target_col}</td>
                      <td className="num">{fmt(headline[1] as number)} <span className="faint">{METRIC_LABELS[headline[0] as string] ?? headline[0]}</span></td>
                      <td>{new Date(m.created_at).toLocaleString()}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

export function ModelDetail() {
  const { modelId = "" } = useParams();
  const { data: model, error } = usePoll(() => api.model(modelId), 60000, false);
  if (error) return <div className="notice error">{error}</div>;
  if (!model) return <div className="panel empty">Loading model…</div>;
  return (
    <>
      <PageHead title={model.model_id} subtitle={<>{model.model_name} · version {model.version} · from job <Link to={`/automl/${encodeURIComponent(model.run_id)}`} className="mono">{model.run_id}</Link></>} />
      <div className="grid-2" style={{ marginBottom: 16 }}>
        <div className="panel">
          <h2>Details</h2>
          <dl className="kv">
            <dt>Task</dt><dd>{model.task_type}</dd>
            <dt>Target</dt><dd className="mono">{model.target_col}</dd>
            <dt>Status</dt><dd>{model.status}</dd>
            <dt>Notes</dt><dd className="mono">{model.notes || "—"}</dd>
          </dl>
        </div>
        <div className="panel">
          <h2>Metrics</h2>
          <table className="table"><tbody>
            {Object.entries(model.metrics ?? {}).map(([k, v]) => <tr key={k}><td>{METRIC_LABELS[k] ?? k}</td><td className="num">{fmt(v)}</td></tr>)}
          </tbody></table>
        </div>
      </div>
      <PredictPanel modelId={model.model_id} />
    </>
  );
}
