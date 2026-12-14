import { useEffect } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { usePoll } from "../lib/usePoll";
import { METRIC_LABELS, fmt } from "../lib/format";
import { PageHead, StatusBadge } from "../components/Shell";
import { PredictPanel } from "../components/PredictPanel";

export function Models() {
  const { data, error, loading } = usePoll(api.models, 10000);
  const models = data?.models ?? [];
  return (
    <>
      <PageHead
        title="Models"
        subtitle="Models from your finished experiments. Open one to see how it did and to predict new rows with it."
      />
      {error && <div className="notice error" style={{ marginBottom: 14 }}>{error}</div>}
      {loading && !data ? <div className="panel empty">Loading models…</div> : !models.length ? (
        <div className="panel empty">
          <strong>No models yet</strong>
          <span>A finished <Link to="/automl">experiment</Link> puts its model here, ready to predict new rows.</span>
        </div>
      ) : (
        <div className="panel flush">
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Model</th><th>Status</th><th>Framework</th><th>Task</th><th>Target</th><th className="num">Headline metric</th><th>Created</th><th /></tr></thead>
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
                      <td style={{ textAlign: "right" }}><Link className="btn small" to={`/models/${encodeURIComponent(m.model_id)}#predict`}>Predict</Link></td>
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
  const { hash } = useLocation();
  useEffect(() => {
    if (model && hash === "#predict") document.getElementById("predict")?.scrollIntoView({ block: "start" });
  }, [model, hash]);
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
      <section id="predict"><PredictPanel modelId={model.model_id} /></section>
    </>
  );
}
