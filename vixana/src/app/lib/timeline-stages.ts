import { StageId } from "./timeline-mapper";
import { RunStatus } from "../types/workspace";

/** Backend node_output keys grouped by timeline stage */
export const STAGE_NODE_KEYS: Record<StageId, string[]> = {
  "data-reasoning": ["sherlock", "profile", "hypothesis", "features", "search", "timeseries"],
  "modeling-lab": ["hpo", "train"],
  "advanced-lab": ["plateau", "train"],
  evaluation: ["evaluate"],
  export: ["report"],
};

const STAGE_AGENT_HINTS: Record<StageId, string[]> = {
  "data-reasoning": ["Vixana", "TargetGuard", "SherlockAgent", "SearchEngine", "TimeSeriesEngine", "DataProfiler", "SkillInjector", "MemoryRecorder", "AdaptiveBranchingBrain"],
  "modeling-lab": ["HPOSearcher", "TrainingEngine", "BrainV2Executor", "AdaptiveBranchingBrain"],
  "advanced-lab": ["PlateauAwareness", "Vixana", "BrainV2Executor", "AdaptiveBranchingBrain", "Hermes", "SearchEngine"],
  evaluation: ["QualityEvaluator", "EnsembleBuilder"],
  export: ["ReportWriter", "Vixana", "MemoryRecorder"],
};

const V4_STAGE_AGENT_HINTS: Record<StageId, string[]> = {
  "data-reasoning": ["Sherlock", "Baseline", "Strategist", "Vixana"],
  "modeling-lab": ["Loop", "Analyst", "Adapt", "Escalation", "Baseline"],
  "advanced-lab": ["Judge", "Vixana"],
  evaluation: ["Judge"],
  export: ["Judge", "Vixana"],
};

export function linesForTimelineStage(stageId: StageId, runStatus: RunStatus): string[] {
  const nodeOutput = runStatus.node_output || {};
  const fromNodes = STAGE_NODE_KEYS[stageId].flatMap((key) => nodeOutput[key] || []);
  
  const isV4 = runStatus.architecture_mode === "v4_pipeline";
  const isV6 = runStatus.architecture_mode === "v6_pipeline";
  const hints = isV4 ? V4_STAGE_AGENT_HINTS[stageId] : isV6 ? [] : STAGE_AGENT_HINTS[stageId];
  
  const fromMessages = runStatus.agent_messages.filter((line) => {
    if (isV4) {
      return hints.some((hint) => line.startsWith(`[${hint}]`));
    } else if (!isV6) {
      return hints.some((hint) => line.startsWith(`${hint}:`));
    }
    return false;
  });
  
  const merged = [...fromNodes, ...fromMessages];
  return [...new Set(merged)];
}
