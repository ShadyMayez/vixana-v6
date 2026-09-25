import { useState } from "react";
import { Box, Gauge, CircleDot, FolderOutput, LoaderCircle, CheckCircle2, LockKeyhole, Route, ShieldCheck } from "lucide-react";
import { RunResults, RunStatus, WorkspaceStatus } from "../../types/workspace";
import { displayRunState, formatMetricValue, modelDisplayName, pickPrimaryMetric } from "../../lib/run-metrics";
import { exportRunToFolder } from "../../lib/export-run-folder";
import { BrainV2GovernancePanel } from "./BrainV2GovernancePanel";

function toneClasses(tone: ReturnType<typeof displayRunState>["tone"]) {
  switch (tone) {
    case "running":
      return "border-white/20 bg-white/[0.06] text-white";
    case "complete":
      return "border-emerald-500/25 bg-emerald-500/10 text-emerald-200";
    case "failed":
      return "border-red-500/25 bg-red-500/10 text-red-300";
    case "blocked":
      return "border-amber-500/25 bg-amber-500/10 text-amber-200";
    case "waiting":
      return "border-white/12 bg-white/[0.04] text-white/70";
    default:
      return "border-white/10 bg-white/[0.03] text-white/50";
  }
}

type ExecutorModel = {
  model_name?: string;
  score?: number;
  source?: string;
  accepted_by_keeper?: boolean;
  elapsed_seconds?: number;
};

type ExecutorStatus = {
  executor_profile?: string;
  trained_model_count?: number;
  trained_branch_count?: number;
  trained_models?: ExecutorModel[];
  candidate_results?: ExecutorModel[];
  best_model_name?: string;
  best_score?: number;
  disabled_branches?: Array<Record<string, unknown>>;
  unsupported_modalities_detected?: Array<Record<string, unknown>>;
  advanced_recovery_skipped?: Record<string, unknown>;
  brain_v2_stage?: string;
  stage_1_loop_count?: number;
  stage_2_loop_count?: number;
  stage_2_cycle_number?: number;
  stage_2_cycle_status?: string;
  traffic_state?: Record<string, unknown>;
  current_transition?: string;
  last_transition_decision?: Record<string, unknown>;
  transition_decision_count?: number;
  prepared_data_contract_status?: Record<string, unknown>;
  keeper_authority_status?: string;
  candidate_queue_count?: number;
  candidate_queue_remaining_estimate?: number;
  stage_2_cycle_reports?: Array<Record<string, unknown>>;
  stage_2_cycle_report_path?: string;
  stage_3_triggered?: boolean;
  stage_transition_reason?: string;
  god_supervisor_decision?: Record<string, unknown>;
  stage_3_status?: string;
  stage_3_gate_passed?: boolean;
  stage_3_locked_reason?: string;
  stage_3_gate_report_path?: string;
  stage_3_plan_path?: string;
  stage_3_result_path?: string;
  executable_hypothesis_count?: number;
  tool_decision_count?: number;
  stage_1_pass_count?: number;
  stage_1_loop_count?: number;
  tool_count?: number;
  tool_result_count?: number;
  hypothesis_count?: number;
  kb_cards_count?: number;
  skills_used?: string[];
};

function formatExecutorScore(value: unknown) {
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) return "n/a";
  return `${(numeric * 100).toFixed(2)}%`;
}

function formatRuntimeLabel(value: unknown, fallback = "not reported") {
  const text = String(value || fallback);
  return text.replace(/_/g, " ");
}

function artifactLabel(path: string) {
  return path.split("/").pop() || path;
}

export function RunSummaryPanel({
  runId,
  workspaceStatus,
  runStatus,
  runResults,
}: {
  runId?: string;
  workspaceStatus: WorkspaceStatus;
  runStatus: RunStatus | null;
  runResults: RunResults | null;
}) {
  const [exporting, setExporting] = useState(false);
  const [exportPath, setExportPath] = useState<string | null>(null);
  const [exportError, setExportError] = useState("");

  const showPanel =
    workspaceStatus === "idle" ||
    workspaceStatus === "running" ||
    workspaceStatus === "completed" ||
    workspaceStatus === "failed" ||
    workspaceStatus === "blocked";

  if (!showPanel) return null;

  const state = displayRunState(workspaceStatus, runStatus);
  const metric = pickPrimaryMetric(runResults?.metrics || (runStatus?.accuracy_so_far != null ? { accuracy: runStatus.accuracy_so_far } : undefined));
  const modelName = modelDisplayName(runStatus, runResults) || "Selecting…";
  const trustedBestScore =
    runStatus?.trusted_best_score ??
    runResults?.trusted_best_score ??
    runStatus?.best_score ??
    runStatus?.accuracy_so_far ??
    metric?.value ??
    0;
  const trustedBestModel =
    runStatus?.trusted_best_model_name ||
    runStatus?.trusted_best_model ||
    runResults?.trusted_best_model_name ||
    runResults?.trusted_best_model ||
    runStatus?.best_model_name ||
    modelName;
  const rawBestScore =
    runStatus?.raw_best_score ??
    runResults?.raw_best_score ??
    metric?.value ??
    trustedBestScore;
  const rawBestModel =
    runStatus?.raw_best_model_name ||
    runStatus?.raw_best_model ||
    runResults?.raw_best_model_name ||
    runResults?.raw_best_model ||
    trustedBestModel;
  const canExport = Boolean(runId) && (workspaceStatus === "completed" || workspaceStatus === "failed");
  const statusExecutor = runStatus?.brain_v2_executor_status as (ExecutorStatus & { recovery_actions?: Array<Record<string, unknown>> }) | undefined;
  const resultsExecutor = runResults?.brain_v2_executor_status as (ExecutorStatus & { recovery_actions?: Array<Record<string, unknown>> }) | undefined;
  const executor = statusExecutor || resultsExecutor;
  const trainedModels = executor?.candidate_results?.length ? executor.candidate_results : executor?.trained_models || [];
  const trainedModelCount = executor?.trained_model_count || trainedModels.length || runStatus?.evaluated_finalists || 0;
  const isRunning = workspaceStatus === "running";
  const scoreHeading = isRunning ? "Early keeper score" : "Accuracy";
  const scoreCaption = isRunning
    ? trainedModelCount > 0
      ? `Not final yet · ${trainedModelCount} candidate${trainedModelCount === 1 ? "" : "s"} evaluated`
      : "Waiting for the first validated candidate"
    : metric
      ? metric.label.replace(/_/g, " ")
      : "Final validation metric";
  const recoveryActions = runStatus?.brain_v2_recovery_actions || runResults?.brain_v2_recovery_actions || statusExecutor?.recovery_actions || resultsExecutor?.recovery_actions || [];
  const executorProfile = runStatus?.brain_v2_executor_profile || executor?.executor_profile || "safe";
  const disabledBranches = runStatus?.brain_v2_disabled_branches || runResults?.brain_v2_disabled_branches || executor?.disabled_branches || [];
  const recoverySkipped = executor?.advanced_recovery_skipped;
  const supervisorDecision = runStatus?.god_supervisor_decision || runResults?.god_supervisor_decision || executor?.god_supervisor_decision || {};
  const brainStage = runStatus?.brain_v2_stage || runResults?.brain_v2_stage || executor?.brain_v2_stage || "stage_1_data_reasoning";
  const stage3Triggered = Boolean(runStatus?.stage_3_triggered || runResults?.stage_3_triggered || executor?.stage_3_triggered);
  const stage1Passes = runStatus?.stage_1_pass_count ?? runResults?.stage_1_pass_count ?? executor?.stage_1_pass_count ?? (runStatus?.brain_v2_mode === "executor" ? 1 : 0);
  const stage1Loops = runStatus?.stage_1_loop_count ?? runResults?.stage_1_loop_count ?? executor?.stage_1_loop_count ?? 0;
  const stage2Loops = runStatus?.stage_2_loop_count ?? runResults?.stage_2_loop_count ?? executor?.stage_2_loop_count ?? 0;
  const stage2CycleNumber = runStatus?.stage_2_cycle_number ?? runResults?.stage_2_cycle_number ?? executor?.stage_2_cycle_number ?? stage2Loops;
  const stage2CycleStatus = runStatus?.stage_2_cycle_status || runResults?.stage_2_cycle_status || executor?.stage_2_cycle_status || "waiting";
  const candidateQueueCount = runStatus?.candidate_queue_count ?? runResults?.candidate_queue_count ?? executor?.candidate_queue_count ?? 0;
  const candidateQueueRemaining = runStatus?.candidate_queue_remaining_estimate ?? runResults?.candidate_queue_remaining_estimate ?? executor?.candidate_queue_remaining_estimate ?? 0;
  const stage2CycleReports = runStatus?.stage_2_cycle_reports || runResults?.stage_2_cycle_reports || executor?.stage_2_cycle_reports || [];
  const latestCycleReport = stage2CycleReports[stage2CycleReports.length - 1] || {};
  const preparedContractStatus = (runStatus?.prepared_data_contract_status || runResults?.prepared_data_contract_status || executor?.prepared_data_contract_status || {}) as Record<string, unknown>;
  const lastTransitionDecision = (runStatus?.last_transition_decision || runResults?.last_transition_decision || executor?.last_transition_decision || {}) as Record<string, unknown>;
  const transitionDecisionCount = runStatus?.transition_decision_count ?? runResults?.transition_decision_count ?? executor?.transition_decision_count ?? 0;
  const currentTransition = runStatus?.current_transition || runResults?.current_transition || executor?.current_transition || "waiting_for_transition";
  const keeperAuthorityStatus = runStatus?.keeper_authority_status || runResults?.keeper_authority_status || executor?.keeper_authority_status || "BestModelKeeper only";
  const trafficDecisionAllowed = lastTransitionDecision.allowed === false ? false : lastTransitionDecision.allowed === true ? true : null;
  const stage1ToolCount = runStatus?.tool_count ?? runResults?.tool_count ?? executor?.tool_count ?? executor?.tool_decision_count ?? 0;
  const stage1KbCount = runStatus?.kb_cards_count ?? runResults?.kb_cards_count ?? executor?.kb_cards_count ?? 0;
  const stage1SkillCount = runStatus?.skills_used?.length ?? runResults?.skills_used?.length ?? executor?.skills_used?.length ?? 0;
  const stage1HypothesisCount = runStatus?.hypothesis_count ?? runResults?.hypothesis_count ?? executor?.hypothesis_count ?? executor?.executable_hypothesis_count ?? 0;
  const stageTransitionReason = runStatus?.stage_transition_reason || runResults?.stage_transition_reason || executor?.stage_transition_reason || "";
  const missingCapabilities = runStatus?.missing_capabilities || runResults?.missing_capabilities || [];
  const targetSummary = runStatus?.target_not_met_summary || runResults?.target_not_met_summary || null;
  const stage3GatePassed = Boolean(executor?.stage_3_gate_passed || stage3Triggered);
  const stage3LockedReason = runStatus?.stage_3_locked_reason || runResults?.stage_3_locked_reason || executor?.stage_3_locked_reason || "stage_1_loop_required_before_safe_stage_3";
  const capabilityArtifactPaths = [
    runStatus?.brain_v2_tool_decisions_path || runResults?.brain_v2_tool_decisions_path,
    runStatus?.brain_v2_model_comparison_path || runResults?.brain_v2_model_comparison_path,
    runStatus?.god_supervisor_decisions_path || runResults?.god_supervisor_decisions_path,
    runStatus?.stage_2_cycle_report_path || runResults?.stage_2_cycle_report_path || executor?.stage_2_cycle_report_path,
    runStatus?.runtime_discipline_report_path || runResults?.runtime_discipline_report_path,
    runStatus?.transition_ledger_path || runResults?.transition_ledger_path,
    runStatus?.stage_2_candidate_queue_report_path || runResults?.stage_2_candidate_queue_report_path,
    runStatus?.stage_3_gate_report_path || runResults?.stage_3_gate_report_path || executor?.stage_3_gate_report_path,
    runStatus?.brain_v2_recovery_report_path || runResults?.brain_v2_recovery_report_path,
    runResults?.run_trust_status_path,
  ].filter(Boolean) as string[];

  const handleExport = async () => {
    if (!runId) return;
    setExporting(true);
    setExportError("");
    try {
      const dest = await exportRunToFolder(runId);
      setExportPath(dest);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setExporting(false);
    }
  };

  const isV6 = runStatus?.architecture_mode === "v6_pipeline" || Boolean(runStatus?.v6);
  const isV4 = runStatus?.architecture_mode === "v4_pipeline" || Boolean(runStatus?.v4_result);
  const v6Status = runStatus?.v6;
  const architectureContract = runStatus?.architecture_contract;
  const v4Result = (runStatus?.v4_result || {}) as Record<string, any>;
  const judgeVerdict = (v4Result.judge_verdict || {}) as Record<string, any>;
  const weakBranches = ((v4Result.weak_preprocessing_branches || []) as string[]).slice(0, 4);
  const promisingBranches = ((v4Result.promising_preprocessing_branches || []) as string[]).slice(0, 4);
  const branchSummary = (v4Result.preprocessing_branch_summary || {}) as Record<string, Record<string, unknown>>;
  const branchSummaryEntries = Object.entries(branchSummary).slice(0, 3);
  const bestBranch = String(v4Result.best_preprocessing_branch || "");
  const branchReportPath = String(v4Result.preprocessing_branch_report_path || "");
  const intakeStatus = ((runStatus || {}) as RunStatus & {
    data_intake_status?: string;
    target_repair_applied?: boolean;
    task_subtype?: string;
    rows_before_intake?: number;
    rows_after_intake?: number;
  });
  const v4Intake = {
    data_intake_status: v4Result.data_intake_status ?? intakeStatus.data_intake_status,
    target_repair_applied: v4Result.target_repair_applied ?? intakeStatus.target_repair_applied,
    task_subtype: v4Result.task_subtype ?? intakeStatus.task_subtype,
    rows_after_intake: v4Result.rows_after_intake ?? intakeStatus.rows_after_intake,
  };
  const hpoStatus = ((runStatus?.hpo_status || v4Result.hpo_status || {}) as Record<string, unknown>);
  const hpoHistory = ((runStatus?.hpo_history || v4Result.hpo_history || []) as Array<Record<string, unknown>>);
  const latestHpo = hpoHistory.length > 0 ? hpoHistory[hpoHistory.length - 1] : {};
  const hpoState = String(hpoStatus.status || latestHpo.status || "not_available");
  const hpoCompletedTrials = Number(hpoStatus.completed_trials ?? latestHpo.completed_trials ?? 0);
  const hpoRequestedTrials = Number(hpoStatus.requested_trials ?? latestHpo.requested_trials ?? 0);
  const hpoBestCv = Number(hpoStatus.best_cv_score ?? latestHpo.best_cv_score ?? runStatus?.hpo_best_cv_score ?? v4Result.hpo_best_cv_score ?? 0);
  const hpoStopReason = String(hpoStatus.stop_reason || latestHpo.stop_reason || runStatus?.hpo_stop_reason || v4Result.hpo_stop_reason || "");
  const hpoFallbackUsed = Boolean(hpoStatus.fallback_used ?? latestHpo.fallback_used);
  const hpoActiveTrial = ((runStatus?.hpo_active_trial || v4Result.hpo_active_trial || {}) as Record<string, unknown>);
  const hpoActiveTrialNumber = hpoActiveTrial.trial_number ?? hpoActiveTrial.current_trial;
  const awarenessStatus = ((runStatus?.awareness_status || v4Result.awareness_status || {}) as Record<string, unknown>);
  const awarenessBoard = ((runStatus?.big_awareness_board || v4Result.big_awareness_board || {}) as Record<string, unknown>);
  const teamConsensus = ((runStatus?.team_consensus || v4Result.team_consensus || {}) as Record<string, unknown>);
  const codingAgentStatus = ((runStatus?.coding_agent_status || v4Result.coding_agent_status || {}) as Record<string, unknown>);
  const stage3ActionPlan = ((runStatus?.stage3_action_plan || v4Result.stage3_action_plan || []) as Array<Record<string, unknown>>);
  const awarenessBlocked = ((teamConsensus.blocked_actions || []) as string[]).slice(0, 3);
  const awarenessRecommended = String(teamConsensus.recommended_next_action || awarenessStatus.status || "not_available");
  const awarenessConfidence = Number(awarenessStatus.confidence ?? teamConsensus.confidence ?? 0);
  const awarenessProposalCount = Number(awarenessStatus.proposal_count ?? (runStatus?.agent_proposals?.length || v4Result.agent_proposals?.length || 0));
  const codingStatusLabel = String(codingAgentStatus.status || "not_requested");
  const stage3PlanPreview = stage3ActionPlan.filter((item) => item.selected).slice(0, 3);

  if (isV6) {
    const identityAgreement =
      architectureContract?.requested === "v6_pipeline" &&
      architectureContract.admitted === "v6_pipeline" &&
      architectureContract.executed === "v6_pipeline" &&
      architectureContract.reported === "v6_pipeline";
    const evidenceLabel = v6Status?.scientific_evidence ? "Scientific evidence" : "Engineering evidence only";

    return (
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-[1.35rem] border border-white/10 bg-black/28 p-4">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] text-white/35">
              <Route className="h-3.5 w-3.5" />
              Architecture
            </div>
            <div className="mt-3 text-lg font-semibold text-white">V6 pipeline</div>
            <p className="mt-1 text-xs text-white/45">
              {identityAgreement ? "Requested, admitted, executed, and reported identities agree" : "Architecture identity proof pending"}
            </p>
          </div>

          <div className="rounded-[1.35rem] border border-white/10 bg-black/28 p-4">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] text-white/35">
              <ShieldCheck className="h-3.5 w-3.5" />
              Evidence scope
            </div>
            <div className="mt-3 text-lg font-semibold text-white">{evidenceLabel}</div>
            <p className="mt-1 text-xs text-white/45">
              {v6Status?.deployable ? "Deployable artifact reported" : "Scripted result · not deployable"}
            </p>
          </div>

          <div className={`rounded-[1.35rem] border p-4 ${toneClasses(state.tone)}`}>
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] opacity-80">
              <CircleDot className="h-3.5 w-3.5" />
              State
            </div>
            <div className="mt-3 text-2xl font-semibold">{state.label}</div>
            <p className="mt-1 text-xs opacity-70">{v6Status?.completion_state || runStatus?.stage || "Awaiting V6 status"}</p>
          </div>
        </div>

        <div className="rounded-[1.6rem] border border-white/10 bg-white/[0.04] p-5">
          <p className="text-[11px] uppercase tracking-[0.32em] text-white/35">V6 production route</p>
          <h3 className="mt-1 text-lg font-semibold text-white">Migration and dispatch evidence</h3>
          <p className="mt-2 max-w-[44rem] text-sm leading-6 text-white/56">
            This surface proves the versioned admission and exact adapter route. It does not claim real learner fitting,
            deployment readiness, feature value, or model quality.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
              <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Admission</div>
              <div className="mt-2 text-sm font-semibold text-white">{architectureContract?.admission_decision || "not reported"}</div>
            </div>
            <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
              <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Adapter</div>
              <div className="mt-2 truncate text-sm font-semibold text-white" title={architectureContract?.adapter_identity || ""}>
                {architectureContract?.adapter_identity || "not reported"}
              </div>
            </div>
            <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
              <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Evaluation</div>
              <div className="mt-2 text-sm font-semibold text-white">{v6Status?.evaluation_scope || "not reported"}</div>
            </div>
            <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
              <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Agent path</div>
              <div className="mt-2 text-sm font-semibold text-white">{v6Status?.agent_status || "not reported"}</div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (isV4) {
    return (
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-[1.35rem] border border-white/10 bg-black/28 p-4">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] text-white/35">
              <Box className="h-3.5 w-3.5" />
              Trusted Keeper
            </div>
            <div className="mt-3 truncate text-lg font-semibold text-white" title={modelName}>
              {trustedBestModel || modelName}
            </div>
            <p className="mt-1 text-xs text-white/45">
              Keeper {formatExecutorScore(trustedBestScore)} · selection {formatExecutorScore(runStatus?.best_selection_score)}
            </p>
          </div>

          <div className="rounded-[1.35rem] border border-white/10 bg-black/28 p-4">
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] text-white/35">
              <Gauge className="h-3.5 w-3.5" />
              Best Seen
            </div>
            <div className="mt-3 text-2xl font-semibold text-white">
              {formatExecutorScore(rawBestScore)}
            </div>
            <p className="mt-1 text-xs text-white/45">
              {rawBestModel || "Waiting for validation metric"}
            </p>
          </div>

          <div className={`rounded-[1.35rem] border p-4 ${toneClasses(state.tone)}`}>
            <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] opacity-80">
              <CircleDot className="h-3.5 w-3.5" />
              State
            </div>
            <div className="mt-3 text-2xl font-semibold">{state.label}</div>
            <p className="mt-1 text-xs opacity-70">
              {runStatus?.stage ? `Pipeline: ${runStatus.stage.replace(/_/g, " ")}` : "Awaiting pipeline"}
            </p>
          </div>
        </div>

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(320px,0.9fr)]">
          <div className="rounded-[1.6rem] border border-white/10 bg-white/[0.04] p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-[11px] uppercase tracking-[0.32em] text-white/35">V4 Summary</p>
                <h3 className="mt-1 text-lg font-semibold text-white">Deterministic intake, template loop, and judge verdict</h3>
                <p className="mt-2 max-w-[40rem] text-sm leading-6 text-white/56">
                  This panel stays focused on the V4 path instead of mixing in the older Brain V2 runtime proof stack.
                </p>
              </div>
              <span className="rounded-full border border-white/10 bg-white/[0.05] px-3 py-1 text-xs text-white/70">
                Round {runStatus?.v4_round || 0}
              </span>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Data intake</div>
                <div className="mt-2 text-base font-semibold text-white">
                  {v4Intake.data_intake_status || "waiting"}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {v4Intake.target_repair_applied ? "Target repair applied before training" : "No target repair reported"}
                </p>
              </div>
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Queue progress</div>
                <div className="mt-2 text-base font-semibold text-white">
                  {(runStatus?.v4_queue?.completed || 0)}/{runStatus?.v4_queue?.total || 0}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {runStatus?.v4_queue?.pending || 0} pending · {runStatus?.v4_active_experiment || "idle"}
                </p>
              </div>
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Judge verdict</div>
                <div className="mt-2 text-base font-semibold text-white">
                  {judgeVerdict.approved === true ? "Approved" : judgeVerdict.approved === false ? "Rejected" : "Waiting"}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {judgeVerdict.overfitting_gap != null
                    ? `Gap ${(Number(judgeVerdict.overfitting_gap) * 100).toFixed(2)}%`
                  : "No overfit gap yet"}
                </p>
              </div>
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">HPO evidence</div>
                <div className="mt-2 text-base font-semibold capitalize text-white">
                  {formatRuntimeLabel(hpoState)}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {hpoState === "running" && hpoActiveTrialNumber != null
                    ? `Trial ${String(hpoActiveTrialNumber)} active`
                    : hpoBestCv > 0
                      ? `Best CV ${formatExecutorScore(hpoBestCv)}`
                      : hpoStopReason
                        ? formatRuntimeLabel(hpoStopReason)
                        : "Waiting for HPO signal"}
                </p>
                <p className="mt-1 text-[11px] text-white/34">
                  {hpoCompletedTrials}/{hpoRequestedTrials} trials{hpoFallbackUsed ? " · fallback" : ""}
                </p>
              </div>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Task subtype</div>
                <div className="mt-2 text-sm font-semibold capitalize text-white">
                  {String(v4Intake.task_subtype || "not set").replace(/_/g, " ")}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {v4Intake.rows_after_intake != null
                    ? `${Number(v4Intake.rows_after_intake).toLocaleString()} rows after intake`
                    : "Row counts not reported yet"}
                </p>
              </div>
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Judge score</div>
                <div className="mt-2 text-sm font-semibold text-white">
                  {judgeVerdict.score != null ? formatExecutorScore(Number(judgeVerdict.score)) : "Waiting"}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {runStatus?.best_model_name || "No promoted model yet"}
                </p>
              </div>
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Goal loop</div>
                <div className="mt-2 text-sm font-semibold text-white">
                  {v4Result.goal_loop_enabled ? "Enabled" : "Not reported"}
                </div>
                <p className="mt-1 text-xs text-white/46">
                  {Number(v4Result.processing_pivot_count || 0)} pivots · {Number(v4Result.goal_recovery_count || 0)} recoveries
                </p>
              </div>
              <div className="rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Best branch</div>
                <div className="mt-2 text-sm font-semibold text-white">
                  {bestBranch ? bestBranch.replace(/_/g, " ") : "Waiting"}
                </div>
                <p className="mt-1 truncate text-xs text-white/46">
                  {branchReportPath ? branchReportPath.split("/").pop() : "No branch artifact yet"}
                </p>
              </div>
            </div>

            {(weakBranches.length > 0 || promisingBranches.length > 0) && (
              <div className="mt-4 rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Preprocessing branch signals</div>
                    <div className="mt-2 text-sm font-semibold text-white">The goal loop now remembers which data-processing families helped or stalled.</div>
                  </div>
                  <div className="text-xs text-white/46">
                    {branchSummaryEntries.length} branch summaries
                  </div>
                </div>
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  <div>
                    <div className="text-[10px] uppercase tracking-[0.22em] text-emerald-100/70">Promising</div>
                    <div className="mt-2 flex flex-wrap gap-2">
                      {promisingBranches.length ? (
                        promisingBranches.map((branch) => (
                          <span key={branch} className="rounded-full border border-emerald-300/22 bg-emerald-300/10 px-3 py-1 text-xs text-emerald-100">
                            {branch.replace(/_/g, " ")}
                          </span>
                        ))
                      ) : (
                        <span className="text-xs text-white/40">No promising branches reported yet.</span>
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase tracking-[0.22em] text-amber-100/70">Weak</div>
                    <div className="mt-2 flex flex-wrap gap-2">
                      {weakBranches.length ? (
                        weakBranches.map((branch) => (
                          <span key={branch} className="rounded-full border border-amber-300/22 bg-amber-300/10 px-3 py-1 text-xs text-amber-100">
                            {branch.replace(/_/g, " ")}
                          </span>
                        ))
                      ) : (
                        <span className="text-xs text-white/40">No weak branches reported yet.</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}

            {branchSummaryEntries.length > 0 && (
              <div className="mt-4 rounded-[1.2rem] border border-white/10 bg-black/22 p-4">
                <div className="text-[10px] uppercase tracking-[0.24em] text-white/34">Branch evidence</div>
                <div className="mt-3 space-y-2">
                  {branchSummaryEntries.map(([branchName, branchData]) => (
                    <div key={branchName} className="rounded-[1rem] border border-white/10 bg-white/[0.03] px-3 py-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-sm font-medium text-white/88">{branchName.replace(/_/g, " ")}</div>
                        <div className="text-xs text-white/48">
                          {Number(branchData.run_count || 0)} run{Number(branchData.run_count || 0) === 1 ? "" : "s"} · best {formatExecutorScore(Number(branchData.best_score || 0))}
                        </div>
                      </div>
                      <div className="mt-1 text-xs text-white/46">
                        {Number(branchData.improvement_count || 0)} improvements · avg {formatExecutorScore(Number(branchData.avg_score || 0))} · selection {formatExecutorScore(Number(branchData.selection_score_avg || 0))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="mt-4 rounded-[1.2rem] border border-sky-300/16 bg-sky-300/[0.05] p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="text-[10px] uppercase tracking-[0.24em] text-sky-100/60">Big awareness</div>
                  <div className="mt-2 text-sm font-semibold text-sky-50">
                    {awarenessRecommended.replace(/_/g, " ")}
                  </div>
                </div>
                <div className="text-xs text-sky-100/55">
                  {awarenessConfidence ? `${(awarenessConfidence * 100).toFixed(0)}% confidence` : "deterministic fallback"}
                </div>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <div className="rounded-[1rem] border border-white/10 bg-black/20 px-3 py-3">
                  <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">Proposals</div>
                  <div className="mt-2 text-sm font-semibold text-white">{awarenessProposalCount}</div>
                  <div className="mt-1 text-xs text-white/46">{String(awarenessStatus.status || "ready").replace(/_/g, " ")}</div>
                </div>
                <div className="rounded-[1rem] border border-white/10 bg-black/20 px-3 py-3">
                  <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">Stage 3 queue</div>
                  <div className="mt-2 text-sm font-semibold text-white">{stage3PlanPreview.length}</div>
                  <div className="mt-1 text-xs text-white/46">
                    {stage3PlanPreview.length > 0 ? stage3PlanPreview.map((item) => String(item.action || "").replace(/_/g, " ")).join(" -> ") : "No advanced actions selected"}
                  </div>
                </div>
                <div className="rounded-[1rem] border border-white/10 bg-black/20 px-3 py-3">
                  <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">Coding agent</div>
                  <div className="mt-2 text-sm font-semibold text-white">{codingStatusLabel.replace(/_/g, " ")}</div>
                  <div className="mt-1 text-xs text-white/46">Dev mode isolated worktree only</div>
                </div>
                <div className="rounded-[1rem] border border-white/10 bg-black/20 px-3 py-3">
                  <div className="text-[10px] uppercase tracking-[0.22em] text-white/34">Trusted anchor</div>
                  <div className="mt-2 text-sm font-semibold text-white">{String(awarenessBoard.trusted_best_model || runStatus?.best_model_name || "waiting")}</div>
                  <div className="mt-1 text-xs text-white/46">
                    {typeof awarenessBoard.trusted_best_score === "number" ? `${(Number(awarenessBoard.trusted_best_score) * 100).toFixed(2)}% trusted` : "Awaiting trusted score"}
                  </div>
                </div>
              </div>
              {awarenessBlocked.length > 0 && (
                <p className="mt-3 text-xs text-sky-100/70">
                  Blocked ideas: {awarenessBlocked.map((item) => item.replace(/_/g, " ")).join(", ")}
                </p>
              )}
            </div>

            {missingCapabilities.length > 0 && (
              <p className="mt-4 rounded-[1.1rem] border border-amber-300/20 bg-amber-300/10 px-4 py-3 text-sm text-amber-100/75">
                Missing capabilities: {missingCapabilities.slice(0, 6).join(", ")}
              </p>
            )}

            {targetSummary && (
              <p className="mt-3 rounded-[1.1rem] border border-white/10 bg-black/22 px-4 py-3 text-sm text-white/58">
                Target diagnosis: {formatRuntimeLabel(targetSummary.state || targetSummary.diagnosis || "no diagnosis")}
              </p>
            )}
          </div>

          <div className="space-y-4">
            <div className="rounded-[1.6rem] border border-white/10 bg-white/[0.04] p-5">
              <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.32em] text-white/35">
                <ShieldCheck className="h-3.5 w-3.5" />
                Export
              </div>
              <div className="mt-3 text-lg font-semibold text-white">Bundle the run artifacts when you are ready.</div>
              <p className="mt-2 text-sm leading-6 text-white/56">
                Export stays wired to the same backend flow. The UI just makes it easier to find.
              </p>
              <button
                type="button"
                disabled={!canExport || exporting}
                onClick={handleExport}
                className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-[1.2rem] border border-white/12 bg-white/[0.06] px-4 py-3 text-sm text-white transition hover:bg-white/[0.1] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {exporting ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <FolderOutput className="h-4 w-4" />}
                Export run folder
              </button>
              {exportPath && <p className="mt-3 text-xs text-emerald-200/80">Saved to {exportPath}</p>}
              {exportError && <p className="mt-3 text-xs text-rose-200/85">{exportError}</p>}
            </div>

            {runStatus?.v4_queue?.experiments?.length ? (
              <div className="rounded-[1.6rem] border border-white/10 bg-white/[0.04] p-5">
                <div className="text-[11px] uppercase tracking-[0.32em] text-white/35">Recent templates</div>
                <div className="mt-4 space-y-2">
                  {runStatus.v4_queue.experiments.slice(0, 5).map((experiment) => (
                    <div key={`${experiment.name}-${experiment.created_at}`} className="rounded-[1rem] border border-white/10 bg-black/22 px-3 py-3">
                      <div className="text-sm font-medium text-white/88">{experiment.name}</div>
                      <div className="mt-1 text-xs text-white/46">
                        {experiment.model_name} · {experiment.source} · {experiment.status}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-[1.35rem] border border-white/10 bg-black/30 p-4">
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] text-white/35">
            <Box className="h-3.5 w-3.5" />
            Model
          </div>
          <div className="mt-3 truncate text-lg font-semibold text-white" title={modelName}>
            {modelName}
          </div>
          <p className="mt-1 text-xs text-white/45">
            {runResults?.primary_export_format
              ? `Keeper export: ${runResults.primary_export_format.replace(/_/g, " ")}`
              : "Best candidate selected through BestModelKeeper"}
          </p>
        </div>

        <div className="rounded-[1.35rem] border border-white/10 bg-black/30 p-4">
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] text-white/35">
            <Gauge className="h-3.5 w-3.5" />
            {scoreHeading}
          </div>
          <div className="mt-3 text-2xl font-semibold text-white">
            {metric ? formatMetricValue(metric.label, metric.value) : workspaceStatus === "running" ? "—" : "N/A"}
          </div>
          <p className="mt-1 text-xs text-white/45">
            {scoreCaption}
          </p>
        </div>

        <div className={`rounded-[1.35rem] border p-4 ${toneClasses(state.tone)}`}>
          <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.28em] opacity-80">
            <CircleDot className="h-3.5 w-3.5" />
            State
          </div>
          <div className="mt-3 text-2xl font-semibold">{state.label}</div>
          <p className="mt-1 text-xs opacity-70">
            {runStatus?.target_score && runStatus?.best_score != null
              ? `Best ${((runStatus.best_score || 0) * 100).toFixed(2)}% vs target ${(runStatus.target_score * 100).toFixed(0)}%`
              : runStatus?.stage
                ? `Pipeline: ${runStatus.stage.replace(/_/g, " ")}`
                : "Awaiting pipeline"}
          </p>
        </div>
      </div>

      {executor && (
        <div className="rounded-[1.6rem] border border-cyan-300/20 bg-cyan-300/[0.06] p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[11px] uppercase tracking-[0.32em] text-cyan-100/55">Stage 2 Modeling Lab proof</p>
              <h3 className="mt-1 text-lg font-semibold text-cyan-50">
                Trained/evaluated {trainedModelCount} candidate{trainedModelCount === 1 ? "" : "s"}
              </h3>
              <p className="mt-1 text-xs capitalize text-cyan-100/60">Brain V2 profile: {String(executorProfile).replace(/_/g, " ")} · classical/tabular first</p>
            </div>
            <span className="rounded-full border border-cyan-200/20 bg-cyan-200/10 px-3 py-1 text-xs text-cyan-100">
              Keeper best {executor.best_model_name || modelName} · {formatExecutorScore(executor.best_score ?? runStatus?.best_score)}
            </span>
          </div>
          {trainedModels.length > 0 && (
            <div className="mt-4 grid gap-2 sm:grid-cols-2">
              {trainedModels.slice(0, 8).map((model, index) => (
                <div key={`${model.model_name || "model"}-${index}`} className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="truncate text-sm font-medium text-white/90" title={model.model_name || "model"}>
                      {index + 1}. {model.model_name || "model"}
                    </div>
                    <div className="text-xs text-cyan-100/80">{formatExecutorScore(model.score)}</div>
                  </div>
                  <div className="mt-1 text-xs capitalize text-white/45">
                    {String(model.source || "executor").replace(/_/g, " ")}
                    {model.accepted_by_keeper ? " · promoted" : " · evaluated"}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {executor && (
        <div className="rounded-[1.6rem] border border-fuchsia-200/18 bg-[radial-gradient(circle_at_top_left,rgba(217,70,239,0.12),transparent_32%),rgba(217,70,239,0.045)] p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[11px] uppercase tracking-[0.32em] text-fuchsia-100/55">Traffic control</p>
              <h3 className="mt-1 text-lg font-semibold text-fuchsia-50">Runtime gates, queue, and transition proof</h3>
              <p className="mt-2 max-w-[42rem] text-sm leading-6 text-fuchsia-100/62">
                Stage 2 can only start after a valid Stage 1 contract. Stage 3 and export stay behind TrafficController gates, while BestModelKeeper remains the only winner.
              </p>
            </div>
            <span className={`rounded-full border px-3 py-1 text-xs ${
              trafficDecisionAllowed === false
                ? "border-amber-300/24 bg-amber-300/10 text-amber-100"
                : "border-emerald-300/24 bg-emerald-300/10 text-emerald-100"
            }`}>
              {trafficDecisionAllowed === false ? "Transition blocked" : "Traffic enforced"}
            </span>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-4">
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-3">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Stage 1 contract</div>
              <div className={`mt-1 text-base font-semibold ${preparedContractStatus.valid === false ? "text-amber-100" : "text-emerald-100"}`}>
                {preparedContractStatus.valid === false ? "Blocked" : formatRuntimeLabel(preparedContractStatus.status || "valid")}
              </div>
              <div className="mt-1 text-xs text-white/45">
                {formatRuntimeLabel((preparedContractStatus.summary as Record<string, unknown> | undefined)?.validation_strategy || "prep gate")}
              </div>
            </div>
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-3">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Transition</div>
              <div className="mt-1 text-base font-semibold text-white">{formatRuntimeLabel(currentTransition)}</div>
              <div className="mt-1 text-xs text-white/45">
                {transitionDecisionCount} decision{transitionDecisionCount === 1 ? "" : "s"} recorded
              </div>
            </div>
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-3">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Candidate queue</div>
              <div className="mt-1 text-base font-semibold text-white">Cycle {stage2CycleNumber || 0}</div>
              <div className="mt-1 text-xs text-white/45">
                {formatRuntimeLabel(stage2CycleStatus)} · {candidateQueueCount} queued · {candidateQueueRemaining} remaining
              </div>
            </div>
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-3">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Keeper authority</div>
              <div className="mt-1 text-base font-semibold text-emerald-100">{formatRuntimeLabel(keeperAuthorityStatus)}</div>
              <div className="mt-1 text-xs text-white/45">Export requires keeper model</div>
            </div>
          </div>
          {lastTransitionDecision.reason && (
            <p className="mt-3 rounded-2xl border border-white/10 bg-black/20 px-4 py-3 text-sm text-white/58">
              Latest traffic decision: {formatRuntimeLabel(lastTransitionDecision.reason)}
            </p>
          )}
        </div>
      )}

      {executor && (
        <div className="rounded-[1.6rem] border border-white/10 bg-[radial-gradient(circle_at_top_right,rgba(255,255,255,0.1),transparent_34%),rgba(255,255,255,0.035)] p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[11px] uppercase tracking-[0.32em] text-white/35">Three-stage runtime</p>
              <h3 className="mt-1 text-lg font-semibold text-white">Data Reasoning → Modeling Lab → Advanced Lab</h3>
              <p className="mt-2 max-w-[42rem] text-sm leading-6 text-white/55">
                Stage 1 builds safe evidence and tool decisions. Stage 2 trains classical candidates. Stage 3 keeps NN, LLM review, search, stronger HPO, and advanced adapters locked until the gate has real below-target/stuck evidence.
              </p>
            </div>
            <span className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs ${
              stage3Triggered
                ? "border-emerald-300/25 bg-emerald-300/10 text-emerald-100"
                : "border-amber-300/25 bg-amber-300/10 text-amber-100"
            }`}>
              <LockKeyhole className="h-3.5 w-3.5" />
              Stage 3 {stage3Triggered ? "unlocked" : "locked"}
            </span>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <div className="rounded-2xl border border-cyan-300/20 bg-cyan-300/[0.06] px-3 py-3">
              <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-cyan-100/45">
                <Route className="h-3.5 w-3.5" />
                Stage 1
              </div>
              <div className="mt-2 text-base font-semibold text-cyan-50">Data Reasoning</div>
              <div className="mt-1 text-xs text-cyan-100/55">
                {stage1Passes} pass{stage1Passes === 1 ? "" : "es"} · {stage1ToolCount} tools · {stage1KbCount} KB · {stage1SkillCount} skills
              </div>
              <div className="mt-1 text-[11px] text-cyan-100/42">
                {stage1HypothesisCount} hypotheses · {stage1Loops} loopback{stage1Loops === 1 ? "" : "s"}
              </div>
            </div>
            <div className="rounded-2xl border border-cyan-300/20 bg-cyan-300/[0.06] px-3 py-3">
              <div className="flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] text-cyan-100/45">
                <Gauge className="h-3.5 w-3.5" />
                Stage 2
              </div>
              <div className="mt-2 text-base font-semibold text-cyan-50">Modeling Lab</div>
              <div className="mt-1 text-xs text-cyan-100/55">{stage2Loops} cycle{stage2Loops === 1 ? "" : "s"} · {trainedModelCount} candidates</div>
              <div className="mt-1 text-[11px] text-cyan-100/42">
                Latest: {formatRuntimeLabel(latestCycleReport.recommended_next_action || "waiting for supervisor")}
              </div>
            </div>
            <div className={`rounded-2xl border px-3 py-3 ${
              stage3Triggered
                ? "border-emerald-300/20 bg-emerald-300/[0.06]"
                : "border-amber-300/20 bg-amber-300/[0.06]"
            }`}>
              <div className={`flex items-center gap-2 text-[11px] uppercase tracking-[0.24em] ${
                stage3Triggered ? "text-emerald-100/50" : "text-amber-100/50"
              }`}>
                <LockKeyhole className="h-3.5 w-3.5" />
                Stage 3
              </div>
              <div className={`mt-2 text-base font-semibold ${stage3Triggered ? "text-emerald-50" : "text-amber-50"}`}>Advanced Lab</div>
              <div className={`mt-1 text-xs ${stage3Triggered ? "text-emerald-100/55" : "text-amber-100/55"}`}>
                {stage3GatePassed ? "gate passed" : "locked"} · NN/search/LLM
              </div>
              <div className={`mt-1 text-[11px] ${stage3Triggered ? "text-emerald-100/42" : "text-amber-100/42"}`}>
                {stage3GatePassed ? "advanced branch allowed" : formatRuntimeLabel(stage3LockedReason)}
              </div>
            </div>
          </div>
          {stageTransitionReason && (
            <p className="mt-3 rounded-2xl border border-white/10 bg-black/20 px-4 py-3 text-sm text-white/58">
              Transition reason: {formatRuntimeLabel(stageTransitionReason)}
            </p>
          )}
        </div>
      )}

      {executor && (
        <div className="rounded-[1.6rem] border border-sky-300/20 bg-[radial-gradient(circle_at_top_left,rgba(125,211,252,0.14),transparent_34%),rgba(14,165,233,0.06)] p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[11px] uppercase tracking-[0.32em] text-sky-100/55">God supervisor</p>
              <h3 className="mt-1 text-lg font-semibold text-sky-50">
                {String(supervisorDecision.decision || "watching_pipeline").replace(/_/g, " ")}
              </h3>
              <p className="mt-2 max-w-[42rem] text-sm leading-6 text-sky-100/68">
                {String(supervisorDecision.reason || "Watching Stage 1 and Stage 2 evidence before unlocking advanced tools.")}
              </p>
            </div>
            <span className="rounded-full border border-sky-200/20 bg-sky-200/10 px-3 py-1 text-xs capitalize text-sky-100">
              {String(brainStage).replace(/_/g, " ")}
            </span>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Stage 1 evidence</div>
              <div className="mt-1 text-lg font-semibold text-white">{stage1Passes} pass{stage1Passes === 1 ? "" : "es"}</div>
              <div className="mt-1 text-xs text-white/45">
                {stage1ToolCount} tools · {stage1KbCount} KB · {stage1SkillCount} skills
              </div>
            </div>
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Stage 2 cycles</div>
              <div className="mt-1 text-lg font-semibold text-white">{stage2Loops}</div>
              <div className="mt-1 text-xs text-white/45">
                {formatRuntimeLabel(latestCycleReport.recommended_next_action || "waiting")}
              </div>
            </div>
            <div className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
              <div className="text-[11px] uppercase tracking-[0.24em] text-white/35">Stage 3</div>
              <div className={`mt-1 text-lg font-semibold ${stage3Triggered ? "text-emerald-200" : "text-amber-100"}`}>
                {stage3GatePassed ? "Gate passed" : "Locked"}
              </div>
              {!stage3GatePassed && <div className="mt-1 text-xs text-white/45">{formatRuntimeLabel(stage3LockedReason)}</div>}
            </div>
          </div>
          {!stage3Triggered && (
            <p className="mt-3 text-xs leading-6 text-sky-100/52">
              Neural networks, LLM review, search retries, and advanced adapters stay locked until Stage 2 proves plateau/stuck evidence.
            </p>
          )}
        </div>
      )}

      {(runStatus || runResults) && (
        <BrainV2GovernancePanel
          data={
            runResults?.governance_summary ||
            runStatus?.governance_summary || {
              ...(runResults || {}),
              ...(runStatus || {}),
              best_score: runStatus?.best_score ?? runResults?.metrics?.keeper_validation_score ?? runResults?.metrics?.accuracy,
              target_score: runStatus?.target_score,
              stage_3_gate_passed: runStatus?.stage_3_gate_passed ?? runResults?.stage_3_gate_passed,
              stage_3_status: runStatus?.stage_3_locked_reason ?? runResults?.stage_3_locked_reason ?? runStatus?.stage_transition_reason ?? runResults?.stage_transition_reason,
              stop_reason: runStatus?.stop_reason ?? runResults?.run_stop_reason,
              artifacts: {
                context_quality: "context_quality_report.json",
                context_rot: "context_rot_report.json",
                loop_state: "loop_state.json",
                loop_progress: "loop_progress_report.json",
                loop_termination: "loop_termination_report.json",
                specification: "specification_corpus_report.json",
                stage_3_gate: runStatus?.stage_3_gate_report_path ?? runResults?.stage_3_gate_report_path,
                model_comparison: runStatus?.brain_v2_model_comparison_path ?? runResults?.brain_v2_model_comparison_path,
                tool_decisions: runStatus?.brain_v2_tool_decisions_path ?? runResults?.brain_v2_tool_decisions_path,
              },
            }
          }
        />
      )}

      {(capabilityArtifactPaths.length > 0 || missingCapabilities.length > 0 || targetSummary) && (
        <div className="rounded-[1.6rem] border border-emerald-300/20 bg-emerald-300/[0.055] p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[11px] uppercase tracking-[0.32em] text-emerald-100/55">Capability evidence</p>
              <h3 className="mt-1 text-lg font-semibold text-emerald-50">Skills, KB, tools, reports, and keeper audit</h3>
              <p className="mt-2 max-w-[42rem] text-sm leading-6 text-emerald-100/62">
                These files prove the advisory layer is visible. They do not promote models directly; they guide Stage 1/2/3 and keep export tied to BestModelKeeper.
              </p>
            </div>
            <span className="inline-flex items-center gap-2 rounded-full border border-emerald-200/20 bg-emerald-200/10 px-3 py-1 text-xs text-emerald-100">
              <ShieldCheck className="h-3.5 w-3.5" />
              Keeper-safe
            </span>
          </div>
          {capabilityArtifactPaths.length > 0 && (
            <div className="mt-4 grid gap-2 sm:grid-cols-2">
              {capabilityArtifactPaths.slice(0, 6).map((path) => (
                <div key={path} className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
                  <div className="text-sm font-medium text-white/88">{artifactLabel(path)}</div>
                  <div className="mt-1 text-xs text-white/42">Evidence artifact</div>
                </div>
              ))}
            </div>
          )}
          {missingCapabilities.length > 0 && (
            <p className="mt-3 rounded-2xl border border-amber-300/20 bg-amber-300/10 px-4 py-3 text-sm text-amber-100/75">
              Missing capability signals: {missingCapabilities.slice(0, 6).join(", ")}
            </p>
          )}
          {targetSummary && (
            <p className="mt-3 rounded-2xl border border-white/10 bg-black/20 px-4 py-3 text-sm text-white/58">
              Target status: {formatRuntimeLabel(targetSummary.state || targetSummary.diagnosis || "best keeper model reported")}
            </p>
          )}
        </div>
      )}

      {disabledBranches.length > 0 && (
        <div className="rounded-[1.6rem] border border-white/10 bg-white/[0.04] p-5">
          <p className="text-[11px] uppercase tracking-[0.32em] text-white/35">Disabled branches</p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            {disabledBranches.slice(0, 6).map((branch, index) => (
              <div key={`${String(branch.branch || "branch")}-${index}`} className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
                <div className="text-sm font-medium capitalize text-white/85">{String(branch.branch || "branch").replace(/_/g, " ")}</div>
                <div className="mt-1 text-xs text-white/45">{String(branch.reason || "Not enabled for Brain V2 executor yet.")}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {recoverySkipped?.reason && recoveryActions.length === 0 && (
        <div className="rounded-[1.6rem] border border-amber-400/20 bg-amber-400/[0.06] p-5">
          <p className="text-[11px] uppercase tracking-[0.32em] text-amber-100/55">Advanced recovery</p>
          <h3 className="mt-1 text-lg font-semibold text-amber-50">Skipped until there is stronger stuck evidence</h3>
          <p className="mt-2 text-sm text-amber-100/70">{String(recoverySkipped.reason).replace(/_/g, " ")}</p>
        </div>
      )}

      {recoveryActions.length > 0 && (
        <div className="rounded-[1.6rem] border border-amber-400/20 bg-amber-400/[0.08] p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-[11px] uppercase tracking-[0.32em] text-amber-100/55">Advanced recovery</p>
              <h3 className="mt-1 text-lg font-semibold text-amber-50">Attempted after target miss</h3>
            </div>
            <span className="rounded-full border border-amber-300/20 bg-amber-300/10 px-3 py-1 text-xs text-amber-100">
              {recoveryActions.length} action{recoveryActions.length === 1 ? "" : "s"}
            </span>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {recoveryActions.slice(0, 6).map((action, index) => (
              <div key={`${String(action.action || "recovery")}-${index}`} className="rounded-2xl border border-white/10 bg-black/20 px-3 py-2">
                <div className="text-sm font-medium capitalize text-white/90">{String(action.action || "recovery").replace(/_/g, " ")}</div>
                <div className="mt-1 text-xs capitalize text-white/50">{String(action.status || "recorded").replace(/_/g, " ")}</div>
                {action.accepted_by_keeper === false && (
                  <div className="mt-1 text-xs text-amber-100/70">Trained but not promoted because score was lower.</div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {canExport && (
        <button
          type="button"
          onClick={handleExport}
          disabled={exporting}
          className="group flex w-full flex-col items-start gap-3 rounded-[1.6rem] border border-dashed border-white/16 bg-gradient-to-br from-white/[0.06] to-white/[0.02] p-6 text-left transition hover:border-white/28 hover:bg-white/[0.07] disabled:opacity-50"
        >
          <div className="flex w-full items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <span className="rounded-2xl border border-white/12 bg-white/[0.06] p-3 text-white/85">
                {exporting ? <LoaderCircle className="h-5 w-5 animate-spin" /> : <FolderOutput className="h-5 w-5" />}
              </span>
              <div>
                <p className="text-[11px] uppercase tracking-[0.32em] text-white/35">Deliverables</p>
                <h3 className="mt-1 text-xl font-semibold text-white">Save run results to your machine</h3>
              </div>
            </div>
            {exportPath && <CheckCircle2 className="h-6 w-6 shrink-0 text-emerald-400" />}
          </div>
          <p className="max-w-[40rem] text-sm leading-7 text-white/55">
            Copies the full run folder (model bundle, reports, metrics, logs) from Vixana outputs into a folder you choose.
            Includes native format (<span className="text-white/80">.cbm</span>, <span className="text-white/80">.onnx</span>,{" "}
            <span className="text-white/80">.json</span>, etc.) plus <span className="text-white/80">predict_standalone.py</span>.
          </p>
          {exportPath && (
            <p className="rounded-xl border border-emerald-500/20 bg-emerald-500/10 px-4 py-2 text-sm text-emerald-200">
              Saved to: {exportPath}
            </p>
          )}
          {exportError && (
            <p className="rounded-xl border border-red-500/20 bg-red-500/10 px-4 py-2 text-sm text-red-300">{exportError}</p>
          )}
        </button>
      )}
    </div>
  );
}
