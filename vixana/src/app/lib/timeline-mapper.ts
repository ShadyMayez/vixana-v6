import { TimelineStage, RunStatus } from "../types/workspace";

export const STAGE_IDS = [
  "data-reasoning",
  "modeling-lab",
  "advanced-lab",
  "evaluation",
  "export"
] as const;

export type StageId = typeof STAGE_IDS[number];

export function mapBackendStageToTimeline(backendStage: string): StageId {
	switch (backendStage) {
		case "queued":
		case "target_guard":
		case "stage_1_data_reasoning":
		case "brain_v2_profile":
		case "brain_v2_planning":
		case "sherlock":
		case "search":
		case "timeseries":
    case "profile":
    case "skill_injection":
    case "memory_recall":
    case "hypothesis":
    case "features": return "data-reasoning";
    case "stage_2_modeling":
    case "brain_v2_executor":
    case "hpo":
    case "train":
    case "training": return "modeling-lab";
    case "stage_3_advanced_lab":
    case "plateau":
    case "stuck_sign":
    case "swarm":
    case "custom_model_lab": return "advanced-lab";
    case "ensemble":
    case "evaluate": return "evaluation";
    case "finalizing":
    case "report":
    case "completed":
    case "failed": return "export";
    default: return "data-reasoning";
  }
}

export function detectBlockedTargetGuard(runStatus: RunStatus | null): boolean {
  if (!runStatus) return false;
  if (runStatus.stage === "blocked") return true;
  if (runStatus.agent_messages.some(m => m.includes("Target guard blocked"))) return true;
  if (runStatus.error && runStatus.error.includes("Target guard blocked")) return true;
  return false;
}
