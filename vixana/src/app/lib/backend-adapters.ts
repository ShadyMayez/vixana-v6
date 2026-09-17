import { API_BASE, basename } from "./utils";
import { RunTrustStatus, RunResults } from "../types/workspace";

export async function fetchTrustStatus(runId: string, runResults: RunResults): Promise<RunTrustStatus | null> {
  if (!runResults.run_trust_status_path) return null;
  try {
    const filename = basename(runResults.run_trust_status_path);
    const response = await fetch(`${API_BASE}/download/${runId}/${filename}`);
    if (!response.ok) return null;
    return (await response.json()) as RunTrustStatus;
  } catch (error) {
    console.error("Failed to fetch trust status", error);
    return null;
  }
}
