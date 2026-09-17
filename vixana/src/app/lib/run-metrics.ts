import { RunResults, RunStatus } from "../types/workspace";

const METRIC_PRIORITY = ["accuracy", "f1", "roc_auc", "precision", "recall", "r2", "rmse", "mae"];

export function pickPrimaryMetric(metrics: Record<string, number> | undefined): { label: string; value: number } | null {
  if (!metrics || Object.keys(metrics).length === 0) return null;
  for (const key of METRIC_PRIORITY) {
    if (typeof metrics[key] === "number") {
      return { label: key, value: metrics[key] };
    }
  }
  const [label, value] = Object.entries(metrics)[0];
  return { label, value };
}

export function formatMetricValue(label: string, value: number): string {
  const lower = label.toLowerCase();
  if (lower.includes("rmse") || lower.includes("mae") || lower.includes("mse")) {
    return value.toFixed(4);
  }
  if (value <= 1 && value >= 0) {
    return `${(value * 100).toFixed(2)}%`;
  }
  return value.toFixed(4);
}

export function displayRunState(
  workspaceStatus: string,
  runStatus: RunStatus | null | undefined
): { label: string; tone: "idle" | "running" | "complete" | "failed" | "blocked" | "waiting" } {
  if (workspaceStatus === "running") {
    const stage = runStatus?.stage || "queued";
    if (stage === "queued") return { label: "Waiting", tone: "waiting" };
    return { label: "Running", tone: "running" };
  }
  if (workspaceStatus === "completed") {
    const target = runStatus?.target_score;
    const best = runStatus?.raw_best_score ?? runStatus?.best_score ?? runStatus?.accuracy_so_far;
    if (typeof target === "number" && typeof best === "number" && best < target) {
      return { label: "Target Not Met", tone: "blocked" };
    }
    return { label: "Complete", tone: "complete" };
  }
  if (workspaceStatus === "blocked") return { label: "Blocked", tone: "blocked" };
  if (workspaceStatus === "failed") return { label: "Failed", tone: "failed" };
  return { label: "Idle", tone: "idle" };
}

export function modelDisplayName(runStatus: RunStatus | null | undefined, _results: RunResults | null | undefined): string {
  if (runStatus?.best_model_name) return runStatus.best_model_name;
  return "—";
}
