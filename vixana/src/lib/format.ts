export const ARCHITECTURES: Record<string, { label: string; short: string; description: string }> = {
  core_v5_7: {
    label: "Vixana Core V5.7.1 · CPU",
    short: "Core V5.7.1",
    description:
      "Stacked ensemble of boosted trees, neural nets, k-NN and TabICL with the frozen V5.7.1 settings; runs on the CPU. In the v2 benchmark it was more accurate than FLAML, H2O, LightAutoML and MLJAR but did not beat AutoGluon (research only).",
  },
  g_final: {
    label: "Vixana G-final · GPU",
    short: "G-final",
    description:
      "The V5.7.1 ensemble plus Kumo-Tabular on the GPU, with the frozen G-final settings. In the v2 benchmark (30 unseen tables) it beat AutoGluon 1.6.3, FLAML, H2O, LightAutoML and MLJAR (research only). Needs the GPU to train and to predict.",
  },
  v5_pipeline: {
    label: "V5 persistent loop (fallback)",
    short: "V5",
    description: "The previous agent-driven V5 pipeline with councils and holdout confirmation.",
  },
  v4_pipeline: {
    label: "V4 experiment loop (retired)",
    short: "V4",
    description: "Retired. Runs only when the backend explicitly allows ungoverned modes.",
  },
  v6_pipeline: {
    label: "V6 guarded pipeline",
    short: "V6",
    description: "Not available for real data yet.",
  },
};

export const METRIC_LABELS: Record<string, string> = {
  roc_auc: "ROC AUC",
  roc_auc_ovr: "ROC AUC (one-vs-rest)",
  log_loss: "Log loss",
  mae: "MAE",
  rmse: "RMSE",
  r2: "R²",
  accuracy: "Accuracy",
  balanced_accuracy: "Balanced accuracy",
  f1: "F1",
  f1_macro: "F1 (macro)",
  rows_scored: "Rows scored",
  rows_unseen_class: "Rows with a class unseen in training (not scored)",
};

export const TASK_LABELS: Record<string, string> = {
  BINARY: "Binary classification",
  MULTICLASS: "Multiclass classification",
  REGRESSION: "Regression",
};

export const higherIsBetter = (metric: string) => !["log_loss", "mae", "rmse"].includes(metric);

export function fmt(value: unknown, digits = 4): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  if (Number.isInteger(value) && Math.abs(value) >= 10) return value.toLocaleString();
  if (Math.abs(value) >= 1000) return value.toLocaleString(undefined, { maximumFractionDigits: 1 });
  return value.toFixed(digits);
}

export function duration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
}

export function when(epochSeconds: number | null | undefined): string {
  if (!epochSeconds) return "—";
  return new Date(epochSeconds * 1000).toLocaleString();
}

export type StatusTone = "ok" | "run" | "bad" | "warn" | "";

export function statusTone(status: string): StatusTone {
  const s = status.toLowerCase();
  if (["completed", "inservice"].includes(s)) return "ok";
  if (["running", "queued", "pending"].includes(s)) return "run";
  if (["failed", "blocked", "cancelled"].includes(s)) return "bad";
  if (s.includes("paused")) return "warn";
  return "";
}

export function statusLabel(status: string): string {
  const s = status.toLowerCase();
  if (s === "inservice") return "Running";
  return s ? s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ") : "Unknown";
}

/** Minimal RFC 4180 CSV reader for previews (quoted fields, escaped quotes, CRLF). */
export function parseCsv(text: string, maxRows = 50): { header: string[]; rows: string[][]; rowCount: number } {
  const records: string[][] = [];
  let field = "";
  let record: string[] = [];
  let quoted = false;
  let count = 0;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") {
      record.push(field);
      field = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      record.push(field);
      field = "";
      if (record.length > 1 || record[0] !== "") {
        count++;
        if (records.length <= maxRows) records.push(record);
      }
      record = [];
    } else field += ch;
  }
  if (field !== "" || record.length) {
    record.push(field);
    count++;
    if (records.length <= maxRows) records.push(record);
  }
  const [header = [], ...rows] = records;
  return { header, rows, rowCount: Math.max(0, count - 1) };
}

export function inferColumnType(values: string[]): "Numerical" | "Categorical" | "Datetime" | "Text" {
  const present = values.filter((v) => v.trim() !== "");
  if (!present.length) return "Categorical";
  if (present.every((v) => Number.isFinite(Number(v)))) return "Numerical";
  if (present.every((v) => /^\d{4}-\d{1,2}-\d{1,2}/.test(v) || /^\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}/.test(v))) return "Datetime";
  const words = present.reduce((n, v) => n + v.split(/\s+/).length, 0) / present.length;
  return words >= 3 ? "Text" : "Categorical";
}

/** A file size for people: 2.4 MB. */
export function bytes(n: number | null | undefined): string {
  if (!n) return "";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = n, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  return `${v < 10 && i ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}
