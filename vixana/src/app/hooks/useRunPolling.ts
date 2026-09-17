import { useEffect } from "react";
import { API_BASE, basename } from "../lib/utils";
import { RunStatus, RunResults, WorkspaceStatus } from "../types/workspace";

function mapRunStageToWorkspaceStatus(stage: string): WorkspaceStatus {
  if (stage === "completed") return "completed";
  if (stage === "failed") return "failed";
  if (stage === "blocked") return "blocked";
  return "running";
}

export function useRunPolling(
  runId: string,
  workspaceStatus: WorkspaceStatus,
  onStatusUpdate: (status: RunStatus, stage: WorkspaceStatus) => void,
  onResults: (results: RunResults, summary: string, finalStatus: WorkspaceStatus) => void,
  onError: (err: string) => void
) {
  useEffect(() => {
    if (!runId) return;
    if (workspaceStatus !== "running") return;

    let cancelled = false;
    const poll = window.setInterval(async () => {
      try {
        const response = await fetch(`${API_BASE}/status/${runId}`);
        if (response.status === 404) {
          if (!cancelled) {
            window.clearInterval(poll);
            onError("The backend was restarted and this run is no longer in memory. Start a new run.");
          }
          return;
        }
        if (!response.ok) throw new Error(`Status request failed: ${response.status}`);
        const payload = (await response.json()) as RunStatus;
        if (cancelled) return;

        const nextStage = mapRunStageToWorkspaceStatus(payload.stage);
        onStatusUpdate(payload, nextStage);

        if (payload.stage === "completed" || payload.stage === "failed" || payload.stage === "blocked") {
          window.clearInterval(poll);

          const resultsResponse = await fetch(`${API_BASE}/results/${runId}`);
          if (resultsResponse.ok) {
            const results = (await resultsResponse.json()) as RunResults;
            if (!cancelled) {
              let summary = "";
              if (results.markdown_path) {
                const markdownFile = basename(results.markdown_path);
                const markdownResponse = await fetch(`${API_BASE}/download/${runId}/${markdownFile}`);
                if (markdownResponse.ok) {
                  summary = await markdownResponse.text();
                }
              }
              onResults(results, summary, nextStage);
            }
          }
        }
      } catch (error) {
        if (!cancelled) {
          onError(error instanceof Error ? error.message : "Status polling failed");
        }
      }
    }, 2000);

    return () => {
      cancelled = true;
      window.clearInterval(poll);
    };
  }, [runId, workspaceStatus]);
}
