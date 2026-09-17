export type BrainGovernanceSummary = {
  governanceMode?: boolean | null;
  governanceModeLabel?: string;
  activeStage?: string;
  activeObjective?: string;
  contextQualityStatus?: string;
  contextQualityScores?: Record<string, number | string | null>;
  contextRotStatus?: string;
  contextRotTypes?: string[];
  loopDecision?: string;
  loopProgressDecision?: string;
  loopTerminationDecision?: string;
  specificationValidationStatus?: string;
  stage3Status?: string;
  stage3GatePassed?: boolean | null;
  bestModelScore?: number | string | null;
  bestModelTargetMet?: boolean | null;
  recommendedNextAction?: string;
  stopReason?: string;
  safetyBlockerReason?: string;
  artifacts?: string[];
  warnings?: string[];
};

type UnknownRecord = Record<string, unknown>;

const MAX_TEXT_LENGTH = 180;

function isRecord(value: unknown): value is UnknownRecord {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function asRecord(value: unknown): UnknownRecord {
  return isRecord(value) ? value : {};
}

function firstValue(...values: unknown[]) {
  return values.find((value) => value !== undefined && value !== null && value !== "");
}

function nested(root: unknown, ...path: string[]) {
  let current: unknown = root;
  for (const key of path) {
    if (!isRecord(current)) return undefined;
    current = current[key];
  }
  return current;
}

function toStatus(value: unknown): string | undefined {
  const sanitized = sanitizeGovernanceText(value);
  return sanitized || undefined;
}

function toBoolean(value: unknown): boolean | null | undefined {
  if (typeof value === "boolean") return value;
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase();
    if (["true", "1", "yes", "on", "passed", "met", "target_met", "unlocked"].includes(normalized)) return true;
    if (["false", "0", "no", "off", "failed", "blocked", "locked", "not_met"].includes(normalized)) return false;
  }
  return undefined;
}

function toStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => sanitizeGovernanceText(item)).filter(Boolean);
}

function toScores(value: unknown): Record<string, number | string | null> | undefined {
  if (!isRecord(value)) return undefined;
  const scores: Record<string, number | string | null> = {};
  for (const [key, rawValue] of Object.entries(value)) {
    if (typeof rawValue === "number" || rawValue === null) {
      scores[sanitizeGovernanceText(key)] = rawValue;
    } else if (typeof rawValue === "string") {
      scores[sanitizeGovernanceText(key)] = sanitizeGovernanceText(rawValue);
    }
  }
  return Object.keys(scores).length ? scores : undefined;
}

function collectArtifacts(record: UnknownRecord): string[] {
  const artifacts = new Set<string>();
  const add = (value: unknown) => {
    if (typeof value === "string") {
      const label = sanitizeArtifactName(value);
      if (label) artifacts.add(label);
    } else if (Array.isArray(value)) {
      value.forEach(add);
    } else if (isRecord(value)) {
      Object.values(value).forEach(add);
    }
  };

  add(record.artifacts);
  for (const [key, value] of Object.entries(record)) {
    if (key.endsWith("_path") || key.endsWith("Path") || key.includes("artifact")) add(value);
  }
  return Array.from(artifacts).slice(0, 12);
}

function collectWarnings(...values: unknown[]): string[] {
  const warnings = new Set<string>();
  for (const value of values) {
    if (Array.isArray(value)) {
      value.forEach((item) => {
        const safe = sanitizeGovernanceText(item);
        if (safe) warnings.add(safe);
      });
    } else {
      const safe = sanitizeGovernanceText(value);
      if (safe) warnings.add(safe);
    }
  }
  return Array.from(warnings).slice(0, 8);
}

export function sanitizeGovernanceText(value: unknown): string {
  if (value === undefined || value === null) return "";
  let text = typeof value === "string" ? value : String(value);
  text = text.replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, "[redacted]");
  text = text.replace(/(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)/g, "[redacted]");
  text = text.replace(/sk-[A-Za-z0-9_-]+/gi, "[redacted]");
  text = text.replace(/(api[_-]?key|token|secret|password)\s*[:=]\s*\S+/gi, "[redacted]");
  text = text.replace(/(?:\/home\/|\/mnt\/|\/Users\/|\/root\/|\/etc\/|\/var\/|\/usr\/|[A-Za-z]:\\)[^\s,;\])}]+/g, "[redacted-path]");
  text = text.replace(/\b(?:train|test|submission)\.csv\b/gi, "[redacted-file]");
  text = text.replace(/[\r\n\t]+/g, " ").replace(/\s{2,}/g, " ").trim();
  if (text.length > MAX_TEXT_LENGTH) return `${text.slice(0, MAX_TEXT_LENGTH - 1)}…`;
  return text;
}

export function sanitizeArtifactName(value: unknown): string {
  if (value === undefined || value === null) return "";
  const raw = String(value).split(/[?#]/)[0];
  const basename = raw.split(/[\\/]/).filter(Boolean).pop() || raw;
  return sanitizeGovernanceText(basename);
}

export function normalizeBrainGovernance(input: unknown): BrainGovernanceSummary {
  const root = asRecord(input);
  const governanceSummary = asRecord(root.governance_summary);
  const executor = asRecord(root.brain_v2_executor_status);
  const brainV2 = asRecord(root.brain_v2);
  const governance = asRecord(firstValue(root.context_loop_governance, root.governance, root.brain_v2_governance));
  const finalGovernance = asRecord(firstValue(governance.before_final_export, governance.final, governance));

  const qualityReport = asRecord(firstValue(
    root.context_quality_report,
    root.contextQualityReport,
    root.context_quality,
    finalGovernance.context_quality_report,
    nested(finalGovernance, "reports", "context_quality_report"),
  ));
  const rotReport = asRecord(firstValue(
    root.context_rot_report,
    root.contextRotReport,
    finalGovernance.context_rot_report,
    nested(finalGovernance, "reports", "context_rot_report"),
  ));
  const loopState = asRecord(firstValue(root.loop_state, root.loopState, finalGovernance.loop_state));
  const loopProgress = asRecord(firstValue(root.loop_progress_report, root.loopProgressReport, finalGovernance.loop_progress_report));
  const loopTermination = asRecord(firstValue(root.loop_termination_report, root.loopTerminationReport, finalGovernance.loop_termination_report));
  const specReport = asRecord(firstValue(root.specification_corpus_report, root.specificationCorpusReport, finalGovernance.specification_corpus_report));
  const keeper = asRecord(firstValue(root.best_model_keeper_summary, root.bestModelKeeperSummary, root.keeper_safety, finalGovernance.keeper_safety));
  const stage3Gate = asRecord(firstValue(root.stage_3_gate_report, root.stage3GateReport, executor.stage_3_gate_report));
  const supervisor = asRecord(firstValue(root.god_supervisor_decision, executor.god_supervisor_decision));

  const stage3GatePassed = toBoolean(firstValue(root.stage_3_gate_passed, executor.stage_3_gate_passed, stage3Gate.gate_passed));
  const bestScore = firstValue(root.best_score, root.accuracy_so_far, executor.best_score, keeper.best_score, nested(root, "metrics", "keeper_validation_score"));
  const targetScore = Number(firstValue(root.target_score, keeper.target_score));
  const bestScoreNumber = typeof bestScore === "number" ? bestScore : Number(bestScore);
  const targetMet =
    toBoolean(firstValue(root.target_met, keeper.target_met, executor.target_met)) ??
    (Number.isFinite(bestScoreNumber) && Number.isFinite(targetScore) ? bestScoreNumber >= targetScore : undefined);
  const governanceMode = toBoolean(
    firstValue(
      governanceSummary.governanceMode,
      governanceSummary.governance_mode,
      root.governanceMode,
      root.governance_mode,
    )
  );
  const governanceModeLabel = toStatus(
    firstValue(
      governanceSummary.governanceModeLabel,
      governanceSummary.governance_mode_label,
      root.governanceModeLabel,
      root.governance_mode_label,
      governanceMode === true ? "On" : governanceMode === false ? "Off" : "Not available yet",
    )
  );

  const warnings = collectWarnings(
    root.warnings,
    qualityReport.warnings,
    rotReport.warnings,
    specReport.warnings,
    finalGovernance.warnings,
  );

  return {
    governanceMode: governanceMode ?? null,
    governanceModeLabel: governanceModeLabel || "Not available yet",
    activeStage: toStatus(firstValue(root.brain_v2_stage, root.stage, executor.brain_v2_stage, brainV2.stage)),
    activeObjective: toStatus(firstValue(root.active_objective, root.stage_transition_reason, supervisor.reason)),
    contextQualityStatus: toStatus(firstValue(root.context_quality_status, qualityReport.decision, qualityReport.status, qualityReport.quality_status)),
    contextQualityScores: toScores(firstValue(qualityReport.scores, qualityReport.criteria_scores, qualityReport.quality_scores)),
    contextRotStatus: toStatus(firstValue(root.context_rot_status, rotReport.decision, rotReport.status, rotReport.rot_status)),
    contextRotTypes: toStringArray(firstValue(rotReport.rot_types, rotReport.detected_rot_types, rotReport.findings)),
    loopDecision: toStatus(firstValue(root.loop_decision, loopState.decision, loopState.status, supervisor.decision)),
    loopProgressDecision: toStatus(firstValue(root.loop_progress_decision, loopProgress.decision, loopProgress.status)),
    loopTerminationDecision: toStatus(firstValue(root.loop_termination_decision, loopTermination.decision, loopTermination.status)),
    specificationValidationStatus: toStatus(firstValue(root.specification_validation_status, specReport.decision, specReport.status, specReport.validation_status)),
    stage3Status: toStatus(firstValue(root.stage_3_status, executor.stage_3_status, stage3Gate.locked_reason, stage3Gate.transition_reason, root.stage_transition_reason)),
    stage3GatePassed: stage3GatePassed ?? null,
    bestModelScore: bestScore as number | string | null | undefined,
    bestModelTargetMet: targetMet ?? null,
    recommendedNextAction: toStatus(firstValue(root.recommended_next_action, supervisor.next_action, finalGovernance.recommended_next_action)),
    stopReason: toStatus(firstValue(root.stop_reason, root.run_stop_reason)),
    safetyBlockerReason: toStatus(firstValue(root.safety_blocker_reason, finalGovernance.safety_blocker_reason, loopTermination.blocker_reason)),
    artifacts: collectArtifacts(root),
    warnings,
  };
}
