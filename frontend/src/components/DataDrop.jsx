import { useRef, useState, useEffect } from "react";
import Papa from "papaparse";

export default function DataDrop({ apiBase, onStarted, onResumeRun }) {
  const inputRef = useRef(null);
  const [file, setFile] = useState(null);
  const [columns, setColumns] = useState([]);
  const [previewRows, setPreviewRows] = useState(0);
  const [targetCol, setTargetCol] = useState("");
  const [goalMetric, setGoalMetric] = useState(90);
  const [maxMinutes, setMaxMinutes] = useState(30);
  const [gpuMode, setGpuMode] = useState(true);
  const [archMode, setArchMode] = useState("v5_pipeline");
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);

  const [swarmStatus, setSwarmStatus] = useState(null);
  const [leadingIndicators, setLeadingIndicators] = useState(null);
  const [alerts, setAlerts] = useState([]);

  useEffect(() => {
    const fetchAlerts = async () => {
      try {
        const response = await fetch(`${apiBase}/startup-alerts`);
        if (response.ok) {
          const data = await response.json();
          setSwarmStatus(data.rolling_status);
          setLeadingIndicators(data.leading_indicators);
          setAlerts(data.alerts);
        }
      } catch (err) {
        console.error("Failed to fetch startup alerts:", err);
      }
    };
    fetchAlerts();
    const interval = setInterval(fetchAlerts, 5000);
    return () => clearInterval(interval);
  }, [apiBase]);

  const parseFile = (nextFile) => {
    setFile(nextFile);
    Papa.parse(nextFile, {
      header: true,
      preview: 25,
      complete: (result) => {
        const fields = result.meta.fields || [];
        setColumns(fields);
        setTargetCol(fields[fields.length - 1] || "");
        setPreviewRows(result.data.length);
      },
    });
  };

  const [metadataFile, setMetadataFile] = useState(null);
  const [notebookFile, setNotebookFile] = useState(null);
  const metadataInputRef = useRef(null);
  const notebookInputRef = useRef(null);

  const [costRatio, setCostRatio] = useState(1.0);
  const [splitStrategy, setSplitStrategy] = useState("auto");
  const [encodingChoice, setEncodingChoice] = useState("target");
  const [namedInteractions, setNamedInteractions] = useState([]);
  const [colA, setColA] = useState("");
  const [colB, setColB] = useState("");
  const [opChoice, setOpChoice] = useState("ratio");

  const addInteraction = () => {
    if (colA && colB && colA !== colB) {
      setNamedInteractions([...namedInteractions, { col_a: colA, col_b: colB, op: opChoice }]);
      setColA("");
      setColB("");
    }
  };

  const removeInteraction = (index) => {
    setNamedInteractions(namedInteractions.filter((_, i) => i !== index));
  };

  const submit = async () => {
    if (!file || !targetCol) return;
    setSubmitting(true);
    const body = new FormData();
    body.append("file", file);
    body.append("target_col", targetCol);
    body.append("goal_metric", String(goalMetric));
    body.append("max_minutes", String(maxMinutes));
    body.append("architecture_mode", archMode);
    body.append("cost_ratio", String(costRatio));
    body.append("split_strategy", splitStrategy);
    body.append("encoding", encodingChoice);
    if (namedInteractions.length > 0) {
      body.append("named_interactions", JSON.stringify(namedInteractions));
    }
    if (metadataFile) {
      body.append("metadata_file", metadataFile);
    }
    if (notebookFile) {
      body.append("notebook_file", notebookFile);
    }
    const response = await fetch(`${apiBase}/run`, { method: "POST", body });
    const data = await response.json();
    setSubmitting(false);
    onStarted(data.run_id, goalMetric, gpuMode);
  };

  return (
    <section className="drop-panel">
      {swarmStatus && (
        <div className="swarm-dashboard-header">
          <div className="status-metric active">
            <span className="metric-dot"></span>
            <strong>{swarmStatus.active}</strong> Active Swarms
          </div>
          <div className="status-metric paused">
            <span className="metric-dot"></span>
            <strong>{swarmStatus.paused}</strong> Paused Reviews
          </div>
          <div className="status-metric completed">
            <span className="metric-dot"></span>
            <strong>{swarmStatus.completed}</strong> Completed
          </div>
          <div className="status-metric failed">
            <span className="metric-dot"></span>
            <strong>{swarmStatus.failed}</strong> Failed
          </div>
        </div>
      )}

      {leadingIndicators && leadingIndicators.total_samples > 0 && (
        <div className="leading-indicators-bar">
          <div className="indicator-chip">
            <span className="chip-label">Review Rate:</span>
            <strong>{(leadingIndicators.review_rate * 100).toFixed(1)}%</strong>
          </div>
          <div className="indicator-chip">
            <span className="chip-label">Avg Retries:</span>
            <strong>{leadingIndicators.avg_pydantic_retries.toFixed(2)}</strong>
          </div>
          <div className="indicator-chip">
            <span className="chip-label">Auditor Conflicts:</span>
            <strong>{leadingIndicators.avg_auditor_conflicts.toFixed(2)}</strong>
          </div>
          <div className="indicator-chip">
            <span className="chip-label">Holdout Mismatch:</span>
            <strong>{(leadingIndicators.holdout_mismatch_rate * 100).toFixed(1)}%</strong>
          </div>
        </div>
      )}

      {alerts.length > 0 && (
        <div className="system-alerts-container">
          <h4>Active Swarm Alerts</h4>
          <div className="alerts-list">
            {alerts.map((alert, index) => (
              <div key={`${alert.run_id}-${index}`} className={`alert-item ${alert.type}`}>
                <div className="alert-content">
                  <strong>{alert.title}</strong>
                  <p>{alert.message}</p>
                </div>
                {alert.type === "info" && onResumeRun && (
                  <button
                    className="alert-action-btn"
                    onClick={() => onResumeRun(alert.run_id)}
                  >
                    Review & Resume
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="drop-zone" onClick={() => inputRef.current?.click()}>
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            if (event.dataTransfer.files?.[0]) parseFile(event.dataTransfer.files[0]);
          }}
          className={dragging ? "drop-zone-inner dragging" : "drop-zone-inner"}
        >
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.parquet"
          hidden
          onChange={(event) => event.target.files?.[0] && parseFile(event.target.files[0])}
        />
        <p className="drop-title">Drop Primary Dataset (CSV/Parquet)</p>
        <p className="drop-subtitle">Browse or drag and drop a dataset to start the local Vixana AutoML engine.</p>
        </div>
      </div>

      {file && (
        <div className="dataset-summary">
          <p><strong>File:</strong> {file.name}</p>
          <p><strong>Preview rows:</strong> {previewRows}</p>
          <p><strong>Columns:</strong> {columns.join(", ")}</p>
        </div>
      )}

      <div className="optional-uploads-grid">
        <div className="optional-upload-card" onClick={() => metadataInputRef.current?.click()}>
          <div className="upload-card-header">
            <span className="upload-icon">📄</span>
            <div>
              <strong>Dataset description (optional)</strong>
              <p className="upload-hint">Upload .docx, .pdf, or .txt background context</p>
            </div>
          </div>
          <input
            ref={metadataInputRef}
            type="file"
            accept=".docx,.pdf,.txt"
            hidden
            onChange={(e) => setMetadataFile(e.target.files?.[0] || null)}
          />
          {metadataFile && <span className="attached-badge">Attached: {metadataFile.name}</span>}
        </div>

        <div className="optional-upload-card" onClick={() => notebookInputRef.current?.click()}>
          <div className="upload-card-header">
            <span className="upload-icon">📓</span>
            <div>
              <strong>Prior notebook (optional)</strong>
              <p className="upload-hint">Upload .ipynb static prior attempt claims</p>
            </div>
          </div>
          <input
            ref={notebookInputRef}
            type="file"
            accept=".ipynb"
            hidden
            onChange={(e) => setNotebookFile(e.target.files?.[0] || null)}
          />
          {notebookFile && <span className="attached-badge">Attached: {notebookFile.name}</span>}
        </div>
      </div>

      <div className="form-grid">
        <label>
          Target Column
          <select value={targetCol} onChange={(event) => setTargetCol(event.target.value)}>
            {columns.map((column) => (
              <option key={column} value={column}>
                {column}
              </option>
            ))}
          </select>
        </label>
        <label>
          Accuracy Goal (%)
          <input type="number" min="1" max="100" value={goalMetric} onChange={(event) => setGoalMetric(Number(event.target.value))} />
        </label>
        <label>
          Cost-Asymmetry Ratio (CFP / CFN)
          <input type="number" step="0.1" min="0.1" max="50" value={costRatio} onChange={(e) => setCostRatio(Number(e.target.value))} />
        </label>
        <label>
          Split Strategy
          <select value={splitStrategy} onChange={(e) => setSplitStrategy(e.target.value)}>
            <option value="auto">Auto (Detect Date/Sequence)</option>
            <option value="time_aware">Time-Aware Sequence</option>
            <option value="stratified_random">Stratified Random</option>
          </select>
        </label>
        <label>
          Categorical Encoding
          <select value={encodingChoice} onChange={(e) => setEncodingChoice(e.target.value)}>
            <option value="target">Target Encoding (Smoothed)</option>
            <option value="frequency">Frequency Encoding (Row %)</option>
            <option value="hashing">Hashing Encoding (Mod N)</option>
            <option value="onehot">One-Hot Encoding</option>
          </select>
        </label>
        <label>
          Max Time (minutes)
          <input type="number" min="1" max="240" value={maxMinutes} onChange={(event) => setMaxMinutes(Number(event.target.value))} />
        </label>
      </div>

      {columns.length > 0 && (
        <div className="named-interactions-builder">
          <h4>Stage 1.1 Custom Named Interactions (Target-Safe)</h4>
          <div className="interaction-row">
            <select value={colA} onChange={(e) => setColA(e.target.value)}>
              <option value="">Column A</option>
              {columns.map((col) => (
                <option key={`a-${col}`} value={col}>{col}</option>
              ))}
            </select>
            <select value={opChoice} onChange={(e) => setOpChoice(e.target.value)}>
              <option value="ratio">÷ Ratio</option>
              <option value="product">× Product</option>
              <option value="difference">- Difference</option>
              <option value="sum">+ Sum</option>
            </select>
            <select value={colB} onChange={(e) => setColB(e.target.value)}>
              <option value="">Column B</option>
              {columns.map((col) => (
                <option key={`b-${col}`} value={col}>{col}</option>
              ))}
            </select>
            <button type="button" className="secondary-button" onClick={addInteraction} disabled={!colA || !colB || colA === colB}>
              Add Feature
            </button>
          </div>
          {namedInteractions.length > 0 && (
            <div className="interaction-tags">
              {namedInteractions.map((item, idx) => (
                <span key={idx} className="interaction-tag">
                  {item.col_a} {item.op} {item.col_b}
                  <button type="button" onClick={() => removeInteraction(idx)}>×</button>
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      <label className="toggle-row">
        <span>GPU Mode</span>
        <button className={`toggle ${gpuMode ? "active" : ""}`} type="button" onClick={() => setGpuMode(!gpuMode)}>
          {gpuMode ? "GPU" : "CPU"}
        </button>
      </label>

      <button className="primary-button" type="button" onClick={submit} disabled={!file || !targetCol || submitting}>
        {submitting ? "Starting..." : "Start Vixana"}
      </button>
    </section>
  );
}
