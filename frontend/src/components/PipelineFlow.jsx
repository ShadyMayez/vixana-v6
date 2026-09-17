import { useRef, useEffect } from "react";

const V5_PIPELINE_NODES = [
  { key: "stage1_data", label: "Stage 1: Data Council" },
  { key: "stage2_models", label: "Stage 2: Anchor & Models" },
  { key: "stage3_neural", label: "Stage 3: Neural Lab" },
  { key: "stage4_code", label: "Stage 4: Code Lab" },
  { key: "stage5_mismatch", label: "Stage 5: Mismatch Audit" },
  { key: "stage6_ceiling", label: "Stage 6: Ceiling Audit" },
];

function getStageState(nodeKey, status) {
  const currentStage = status?.stage || "queued";
  if (currentStage === "failed") return "failed";
  if (currentStage === "paused_for_review") {
    if (nodeKey === "stage5_mismatch") return "running";
    return "done";
  }
  if (currentStage === "completed") return "done";

  const stageOrder = ["queued", "stage1_data", "stage2_models", "stage3_neural", "stage4_code", "stage5_mismatch", "stage6_ceiling", "completed"];
  const currentIdx = stageOrder.indexOf(currentStage);
  const nodeIdx = stageOrder.indexOf(nodeKey);

  if (currentIdx > nodeIdx) return "done";
  if (currentIdx === nodeIdx) return "running";
  return "waiting";
}

function iconForState(state) {
  return state === "done" ? "✅" : state === "running" ? "🔄" : state === "failed" ? "❌" : "⏳";
}

export default function PipelineFlow({ status, goalMetric }) {
  const logConsoleRef = useRef(null);
  const logs = status?.logs || status?.log_lines || [];
  const stage5Mismatch = status?.stage5_mismatch_report || null;
  const stage6Ceiling = status?.stage6_ceiling_report || null;

  useEffect(() => {
    if (logConsoleRef.current) {
      logConsoleRef.current.scrollTop = logConsoleRef.current.scrollHeight;
    }
  }, [logs]);

  return (
    <section className="pipeline-panel">
      {/* V5 Stage Nodes */}
      <div className="pipeline-row">
        {V5_PIPELINE_NODES.map((node) => {
          const state = getStageState(node.key, status);
          return (
            <div key={node.key} className={`pipeline-node ${state}`}>
              <span className="node-icon">{iconForState(state)}</span>
              <span>{node.label}</span>
            </div>
          );
        })}
      </div>

      {/* Stage 5 Mismatch / Data Leakage Warning Banner */}
      {stage5Mismatch && (
        <div className="alert-card stage5-alert">
          <div className="alert-header">
            <span className="alert-badge red">🛑 STAGE 5 BOUNDARY AUDIT — MISMATCH DETECTED</span>
            <span className="alert-time">Halted for Human Review</span>
          </div>
          <p className="alert-msg"><strong>Reason:</strong> {stage5Mismatch.reason || "Validation vs Holdout distribution mismatch detected."}</p>
          {stage5Mismatch.drifted_features && stage5Mismatch.drifted_features.length > 0 && (
            <div className="drift-features-list">
              <span className="stat-label">Drifted Features (KS-Test p &lt; 0.001):</span>
              <div className="feature-tags">
                {stage5Mismatch.drifted_features.map((f, i) => (
                  <span key={i} className="drift-tag">{f}</span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Stage 6 Feasibility Ceiling & Data Enrichment Card */}
      {stage6Ceiling && (
        <div className="alert-card stage6-card">
          <div className="alert-header">
            <span className="alert-badge amber">🎯 STAGE 6 FEASIBILITY CEILING REPORT</span>
            <span className="alert-status">STOP_NEAR_CEILING</span>
          </div>
          <p className="alert-msg">{stage6Ceiling.reason}</p>

          <div className="ceiling-stats-grid">
            <div>
              <span className="stat-label">Empirical Noise Ceiling:</span>
              <strong>{((stage6Ceiling.empirical_noise_ceiling || 0) * 100).toFixed(1)}%</strong>
            </div>
            <div>
              <span className="stat-label">k-NN Label Conflict Rate:</span>
              <strong>{((stage6Ceiling.label_conflict_rate || 0) * 100).toFixed(1)}%</strong>
            </div>
            <div>
              <span className="stat-label">Baseline Probe Ceiling:</span>
              <strong>{((stage6Ceiling.baseline_probe_ceiling || 0) * 100).toFixed(1)}%</strong>
            </div>
          </div>

          {stage6Ceiling.suggested_enrichments && stage6Ceiling.suggested_enrichments.length > 0 && (
            <div className="enrichment-suggestions">
              <h5>DataEnrichmentAgent Recommendations:</h5>
              {stage6Ceiling.suggested_enrichments.map((item, idx) => (
                <div key={idx} className="enrichment-item">
                  <span className="enrichment-cat">{item.category}</span>
                  <p className="enrichment-rat">{item.rationale}</p>
                  <span className="impact-badge">{item.expected_impact} impact</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Live Pipeline Execution Logs Console */}
      <div className="logs-console-card">
        <div className="logs-header">
          <span className="terminal-dot red"></span>
          <span className="terminal-dot yellow"></span>
          <span className="terminal-dot green"></span>
          <span className="logs-title">Live Pipeline Execution Logs</span>
        </div>
        <div className="logs-body" ref={logConsoleRef}>
          {logs.length > 0 ? (
            logs.map((log, i) => (
              <div key={i} className="log-line">
                <span className="log-index">[{i + 1}]</span> {log}
              </div>
            ))
          ) : (
            <div className="log-line dim">System ready. Waiting for backend pipeline log stream...</div>
          )}
        </div>
      </div>

      {/* Pipeline Status Summary Bar */}
      <div className="stats-bar">
        <div>
          <span className="stat-label">Best validation</span>
          <strong>{((status?.accuracy_so_far || 0) * 100).toFixed(1)}%</strong>
        </div>
        <div>
          <span className="stat-label">HPO CV best</span>
          <strong>{((status?.best_cv_score || 0) * 100).toFixed(1)}%</strong>
        </div>
        <div>
          <span className="stat-label">Goal</span>
          <strong>{goalMetric}%</strong>
        </div>
        <div>
          <span className="stat-label">Best model</span>
          <strong>{status?.best_model_name || "Pending"}</strong>
        </div>
        <div>
          <span className="stat-label">Elapsed</span>
          <strong>{status?.elapsed_seconds || 0}s</strong>
        </div>
        <div>
          <span className="stat-label">Active agents</span>
          <strong>{status?.active_agent_count || 0}</strong>
        </div>
      </div>
    </section>
  );
}
