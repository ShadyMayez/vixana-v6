import { useState } from "react";
import { Download, Play } from "lucide-react";
import { api, predictionUrl, type BatchPrediction } from "../lib/api";
import { downloadFile } from "../lib/download";
import { DatasetPicker } from "./DatasetPicker";

/** Probabilities read better rounded: [0.994, 0.004, 0.002]. */
function cellText(value: unknown): string {
  let v = value;
  if (typeof v === "string" && v.startsWith("[")) {
    try {
      v = JSON.parse(v);
    } catch {
      return v as string;
    }
  }
  if (Array.isArray(v)) return `[${v.map((x) => (typeof x === "number" ? x.toFixed(3) : String(x))).join(", ")}]`;
  return String(v ?? "");
}

/** Batch prediction with a registered model: upload a CSV with the training columns, preview and download. */
export function PredictPanel({ modelId }: { modelId: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<BatchPrediction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.batchPredict(modelId, file));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  };

  const columns = result?.preview.length ? Object.keys(result.preview[0]) : [];
  const ordered = [...columns.filter((c) => c.startsWith("prediction")), ...columns.filter((c) => !c.startsWith("prediction"))];

  return (
    <div className="stack">
      <div className="panel">
        <h2>Batch prediction</h2>
        <p className="muted" style={{ marginTop: -4 }}>
          Model <span className="mono">{modelId}</span>. Upload a CSV with the same feature columns as the training data (the target column may be missing).
        </p>
        <DatasetPicker file={file} onFile={(f) => { setFile(f); setResult(null); }} label="Choose the CSV to score" />
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn primary" onClick={run} disabled={!file || busy}><Play size={14} /> {busy ? "Predicting…" : "Run predictions"}</button>
          {result && <button className="btn" onClick={() => void downloadFile(predictionUrl(result.prediction_output_path), "predictions.csv")}><Download size={14} /> Download predictions CSV</button>}
        </div>
        {error && <div className="notice error" role="alert" style={{ marginTop: 12 }}>{error}</div>}
      </div>
      {result && (
        <div className="panel flush">
          <div className="row" style={{ padding: "12px 14px" }}>
            <strong>{result.row_count.toLocaleString()} rows scored</strong>
            <span className={`badge ${result.drift_report.status === "ok" ? "ok" : "warn"}`}>Schema {result.drift_report.status === "ok" ? "OK" : "warning"}</span>
            {result.drift_report.missing_columns.length > 0 && <span className="muted">Missing: {result.drift_report.missing_columns.join(", ")}</span>}
            <span className="spacer" />
            <span className="faint">Preview: first {result.preview.length} rows</span>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead><tr>{ordered.map((c) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>
                {result.preview.map((row, i) => (
                  <tr key={i}>{ordered.map((c) => <td key={c} className={c.startsWith("prediction") ? "mono" : ""}>{cellText(row[c])}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
