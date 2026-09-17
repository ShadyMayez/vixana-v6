function badgeClass(goalMetric, accuracy) {
  const score = accuracy * 100;
  if (score >= goalMetric) return "green";
  if (score >= goalMetric - 5) return "orange";
  return "red";
}

export default function Results({ apiBase, runId, results, status, goalMetric, onReset }) {
  const accuracy = results.metrics.accuracy || results.metrics.r2 || 0;
  const recoveryActions = results.brain_v2_recovery_actions || results.brain_v2_executor_status?.recovery_actions || status?.brain_v2_recovery_actions || [];
  const targetSummary = results.target_not_met_summary || status?.target_not_met_summary || null;
  const modelComparisonPath = results.brain_v2_model_comparison_path || status?.brain_v2_model_comparison_path;
  const toolDecisionsPath = results.brain_v2_tool_decisions_path || status?.brain_v2_tool_decisions_path;
  const artifactUrl = (path) => {
    const filename = path.split("/").pop();
    return `${apiBase}/download/${runId}/${filename}`;
  };

  return (
    <section className="results-panel">
      <div className={`accuracy-badge ${badgeClass(goalMetric, accuracy)}`}>
        {(accuracy * 100).toFixed(1)}%
      </div>
      <p className="results-caption">Best model: {status?.best_model_name || "Completed run"}</p>
      {(modelComparisonPath || toolDecisionsPath) && (
        <p className="results-caption">
          Brain V2 evidence: {modelComparisonPath ? "model comparison" : ""}{modelComparisonPath && toolDecisionsPath ? " + " : ""}{toolDecisionsPath ? "tool decisions" : ""}
        </p>
      )}

      {(recoveryActions.length > 0 || targetSummary) && (
        <div className="recovery-panel">
          <h2>Advanced recovery attempted</h2>
          {targetSummary?.state && <p className="results-caption">{String(targetSummary.state).replace(/_/g, " ")}</p>}
          <div className="recovery-list">
            {recoveryActions.map((action, index) => (
              <div key={`${action.action || "recovery"}-${index}`} className="recovery-item">
                <strong>{String(action.action || "recovery").replace(/_/g, " ")}</strong>
                <span>{String(action.status || "recorded").replace(/_/g, " ")}</span>
                {action.model_name && <small>{action.model_name}</small>}
                {typeof action.score === "number" && <small>score {(action.score * 100).toFixed(2)}%</small>}
                {action.accepted_by_keeper === false && <small>trained but not promoted because score was lower</small>}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="results-grid">
        {results.metrics.accuracy !== undefined && (
          <img src={artifactUrl(results.model_path.replace("model.joblib", "confusion_matrix.png"))} alt="Confusion matrix" />
        )}
        <img src={artifactUrl(results.model_path.replace("model.joblib", "shap_summary.png"))} alt="SHAP summary" />
      </div>

      <div className="download-row">
        <a className="secondary-button" href={artifactUrl(results.model_path)} download>Download Model</a>
        <a className="secondary-button" href={artifactUrl(results.notebook_path)} download>Download Notebook</a>
        <a className="secondary-button" href={artifactUrl(results.report_html_path)} download>Download Report</a>
      </div>

      <button className="primary-button" type="button" onClick={onReset}>
        Run Again with New Goal
      </button>
    </section>
  );
}
