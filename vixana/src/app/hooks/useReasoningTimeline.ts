import { useMemo } from "react";
import { RunStatus, TimelineStage } from "../types/workspace";
import { STAGE_IDS, mapBackendStageToTimeline, detectBlockedTargetGuard } from "../lib/timeline-mapper";
import { linesForTimelineStage } from "../lib/timeline-stages";

const STAGE_TITLES: Record<(typeof STAGE_IDS)[number], string> = {
  "data-reasoning": "Data Reasoning",
  "modeling-lab": "Modeling Lab",
  "advanced-lab": "Advanced Lab",
  evaluation: "Evaluation",
  export: "Export",
};

type ExecutorModel = {
  model_name?: string;
  score?: number;
  source?: string;
  accepted_by_keeper?: boolean;
  elapsed_seconds?: number;
};

type ExecutorStatus = {
  trained_model_count?: number;
  trained_branch_count?: number;
  trained_models?: ExecutorModel[];
  candidate_results?: ExecutorModel[];
  best_model_name?: string;
  best_score?: number;
  stage_3_triggered?: boolean;
  god_supervisor_decision?: Record<string, unknown>;
  stage_1_pass_count?: number;
  stage_1_loop_count?: number;
  stage_2_loop_count?: number;
  stage_2_cycle_reports?: Array<Record<string, unknown>>;
  stage_3_gate_passed?: boolean;
  stage_3_locked_reason?: string;
  tool_count?: number;
  hypothesis_count?: number;
  kb_cards_count?: number;
  skills_used?: string[];
};

function formatScore(value: unknown) {
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) return "n/a";
  return `${(numeric * 100).toFixed(2)}%`;
}

function executorProofLines(runStatus: RunStatus): string[] {
  const executor = runStatus.brain_v2_executor_status as ExecutorStatus | undefined;
  if (!executor) return [];
  const trained = executor.candidate_results?.length ? executor.candidate_results : executor.trained_models || [];
  return trained.slice(0, 12).map((item, index) => {
    const promoted = item.accepted_by_keeper ? "promoted" : "evaluated";
    const elapsed = item.elapsed_seconds ? ` in ${Number(item.elapsed_seconds).toFixed(1)}s` : "";
    return `${index + 1}. ${item.model_name || "model"} ${promoted} at ${formatScore(item.score)} from ${item.source || "executor"}${elapsed}`;
  });
}

function hpoProofLines(runStatus: RunStatus): string[] {
  const hpoStatus = (runStatus.hpo_status || {}) as Record<string, unknown>;
  const hpoHistory = runStatus.hpo_history || [];
  const latest = hpoHistory.length > 0 ? hpoHistory[hpoHistory.length - 1] : {};
  const status = String(hpoStatus.status || latest.status || "");
  if (!status) return [];
  const requested = Number(hpoStatus.requested_trials ?? latest.requested_trials ?? 0);
  const completed = Number(hpoStatus.completed_trials ?? latest.completed_trials ?? 0);
  const backend = String(hpoStatus.search_backend || latest.search_backend || "unknown");
  const stopReason = String(hpoStatus.stop_reason || latest.stop_reason || "");
  const bestCv = hpoStatus.best_cv_score ?? latest.best_cv_score ?? runStatus.hpo_best_cv_score;
  const fallback = Boolean(hpoStatus.fallback_used ?? latest.fallback_used);
  const active = runStatus.hpo_active_trial || {};
  const activeTrial = active.trial_number ?? active.current_trial;
  const progress = requested > 0 ? `${completed}/${requested} trials` : `${completed} trials`;
  const scoreText = bestCv != null ? ` best CV ${formatScore(bestCv)}` : "";
  const activeText = status === "running" && activeTrial != null ? ` active trial ${String(activeTrial)}.` : ".";
  return [
    `HPO ${status.replace(/_/g, " ")} via ${backend.replace(/_/g, " ")}: ${progress}${scoreText}${fallback ? " using fallback" : ""}${activeText}`,
    stopReason ? `HPO stop reason: ${stopReason.replace(/_/g, " ")}.` : "",
  ].filter(Boolean);
}

function awarenessProofLines(runStatus: RunStatus): string[] {
  const awarenessStatus = (runStatus.awareness_status || {}) as Record<string, unknown>;
  const teamConsensus = (runStatus.team_consensus || {}) as Record<string, unknown>;
  const codingStatus = (runStatus.coding_agent_status || {}) as Record<string, unknown>;
  const status = String(awarenessStatus.status || "");
  const nextAction = String(teamConsensus.recommended_next_action || "");
  if (!status && !nextAction && !codingStatus.status) return [];
  const proposalCount = Number(awarenessStatus.proposal_count ?? 0);
  const confidence = Number(awarenessStatus.confidence ?? teamConsensus.confidence ?? 0);
  const coding = String(codingStatus.status || "not_requested").replace(/_/g, " ");
  const blocked = Array.isArray(teamConsensus.blocked_actions) ? teamConsensus.blocked_actions.slice(0, 3) : [];
  return [
    `Awareness ${String(status || "ready").replace(/_/g, " ")} with ${proposalCount} proposal${proposalCount === 1 ? "" : "s"}${confidence ? ` at ${(confidence * 100).toFixed(0)}% confidence` : ""}.`,
    nextAction ? `Consensus next action: ${nextAction.replace(/_/g, " ")}.` : "",
    blocked.length > 0 ? `Blocked ideas: ${blocked.map((item) => String(item).replace(/_/g, " ")).join(", ")}.` : "",
    `Coding agent: ${coding}.`,
  ].filter(Boolean);
}

function dataReasoningProofLines(runStatus: RunStatus): string[] {
  if (runStatus.brain_v2_mode !== "executor") return [];
  const executor = runStatus.brain_v2_executor_status as ExecutorStatus | undefined;
  const passes = runStatus.stage_1_pass_count ?? executor?.stage_1_pass_count ?? 1;
  const loops = runStatus.stage_1_loop_count ?? executor?.stage_1_loop_count ?? 0;
  const tools = runStatus.tool_count ?? executor?.tool_count ?? 0;
  const kbCards = runStatus.kb_cards_count ?? executor?.kb_cards_count ?? 0;
  const skills = runStatus.skills_used?.length ?? executor?.skills_used?.length ?? 0;
  const hypotheses = runStatus.hypothesis_count ?? executor?.hypothesis_count ?? 0;
  const lines = [
    `Stage 1 Data Reasoning ran ${passes} pass${passes === 1 ? "" : "es"} before modeling.`,
    loops > 0 ? `Stage 1 loopback ran ${loops} time${loops === 1 ? "" : "s"} with Stage 2 failure context.` : "Stage 1 loopback has not been needed yet.",
    `Stage 1 evidence: ${tools} tools, ${kbCards} KB card${kbCards === 1 ? "" : "s"}, ${skills} skill${skills === 1 ? "" : "s"}, ${hypotheses} executable hypothes${hypotheses === 1 ? "is" : "es"}.`,
  ];
  if (runStatus.stage_a_data_reasoning_path) {
    lines.push(`Stage 1 artifact: ${runStatus.stage_a_data_reasoning_path.split("/").pop()}`);
  }
  return lines;
}

export function useReasoningTimeline(runStatus: RunStatus | null, workspaceStatus?: string) {
  return useMemo(() => {
    if (!runStatus) {
      return [];
    }

    const isBlocked = detectBlockedTargetGuard(runStatus);
    const terminal =
      workspaceStatus === "completed" ||
      workspaceStatus === "failed" ||
      workspaceStatus === "blocked" ||
      runStatus.stage === "completed" ||
      runStatus.stage === "failed" ||
      runStatus.stage === "blocked";

    const currentTimelineStage = mapBackendStageToTimeline(runStatus.stage);
    let activeIndex = STAGE_IDS.indexOf(currentTimelineStage);
    if (activeIndex === -1) activeIndex = 0;

    const stages: TimelineStage[] = STAGE_IDS.map((id, idx) => {
      let rawOutput = linesForTimelineStage(id, runStatus);
      const executorLines = id === "modeling-lab" || id === "advanced-lab" ? executorProofLines(runStatus) : [];
      const hpoLines = id === "modeling-lab" || id === "advanced-lab" ? hpoProofLines(runStatus) : [];
      const awarenessLines = id === "modeling-lab" || id === "advanced-lab" ? awarenessProofLines(runStatus) : [];
      const dataReasoningLines = id === "data-reasoning" ? dataReasoningProofLines(runStatus) : [];
      if (executorLines.length > 0) {
        rawOutput = [...new Set([...rawOutput, "Brain V2 executor trained/evaluated:", ...executorLines])];
      }
      if (hpoLines.length > 0) {
        rawOutput = [...new Set([...rawOutput, "HPO evidence:", ...hpoLines])];
      }
      if (awarenessLines.length > 0) {
        rawOutput = [...new Set([...rawOutput, "Big awareness:", ...awarenessLines])];
      }
      if (dataReasoningLines.length > 0) {
        rawOutput = [...new Set([...rawOutput, "Brain V2 Stage 1 evidence:", ...dataReasoningLines])];
      }
      let status: TimelineStage["status"] = "idle";

      if (terminal && runStatus.stage === "completed") {
        status = "complete";
      } else if (terminal && (runStatus.stage === "failed" || runStatus.stage === "blocked")) {
        if (idx < activeIndex) status = "complete";
        else if (idx === activeIndex) status = isBlocked ? "blocked" : "failed";
        else status = "idle";
      } else if (idx < activeIndex) {
        status = "complete";
      } else if (idx === activeIndex) {
        if (isBlocked) status = "blocked";
        else if (runStatus.stage === "failed") status = "failed";
        else if (runStatus.stage === "completed") status = "complete";
        else status = "running";
      }

      const lastLine = rawOutput[rawOutput.length - 1] || "";
      let summary = "";
      if (status === "complete") {
        summary = lastLine || "Stage completed.";
      } else if (status === "running") {
        if (id === "modeling-lab" && runStatus.brain_v2_mode === "executor" && runStatus.current_family) {
          summary = `Modeling Lab training ${runStatus.current_family}. Best so far: ${formatScore(runStatus.best_score ?? runStatus.accuracy_so_far)}.`;
        } else if (id === "advanced-lab" && runStatus.active_swarm_stage && runStatus.active_swarm_stage !== "normal") {
          const swarmLabel = runStatus.active_swarm_stage.replace(/_/g, " ");
          summary = `Escalation active: ${swarmLabel}. ${runStatus.escalation_reason || lastLine || "Processing…"}`;
        } else {
          summary = lastLine || "Processing…";
        }
      } else if (status === "failed") {
        summary = runStatus.error || lastLine || "Stage failed.";
      } else if (status === "blocked") {
        summary = "Run blocked — review target column.";
      }

      const stage: TimelineStage = {
        id,
        title: STAGE_TITLES[id],
        status,
        summary,
        body: "",
        warnings: [],
        rawOutput,
      };

      if (isBlocked && id === "data-reasoning") {
        stage.warnings.push(runStatus.error || "Target guard blocked execution.");
        stage.actions = [
          { label: "Review target", kind: "primary", enabled: true, action: "review-target" },
          { label: "Choose another target", kind: "secondary", enabled: true, action: "choose-target" },
          { label: "Cancel run", kind: "ghost", enabled: true, action: "cancel-run" },
        ];
      } else if (status === "failed" && idx === activeIndex && runStatus.error) {
        stage.warnings.push(runStatus.error);
      }

      if (id === "modeling-lab" && runStatus.current_clue) {
        const clueName = String(runStatus.current_clue.change_name || "current clue");
        const deltaLevel = String(runStatus.current_clue.delta_level || "");
        stage.body = `Current clue: ${clueName}${deltaLevel ? ` (${deltaLevel})` : ""}.`;
      }

      if (id === "modeling-lab" && runStatus.brain_v2_mode === "executor") {
        const executor = runStatus.brain_v2_executor_status as ExecutorStatus | undefined;
        const trainedCount = executor?.trained_model_count || executor?.trained_models?.length || executor?.candidate_results?.length || runStatus.evaluated_finalists || 0;
        const bestName = executor?.best_model_name || runStatus.best_model_name || "pending";
        const bestScore = executor?.best_score ?? runStatus.best_score ?? runStatus.accuracy_so_far;
        const cycleCount = runStatus.stage_2_loop_count ?? executor?.stage_2_loop_count ?? 0;
        const cycleReports = executor?.stage_2_cycle_reports || runStatus.stage_2_cycle_reports || [];
        const latestCycle = cycleReports.length > 0 ? cycleReports[cycleReports.length - 1] : undefined;
        const latestCycleDelta = latestCycle?.score_delta;
        stage.summary =
          status === "running" && runStatus.current_family
            ? `Modeling Lab cycle ${cycleCount || 1} is training ${runStatus.current_family}. ${trainedCount} candidate${trainedCount === 1 ? "" : "s"} evaluated so far.`
            : `Modeling Lab ran ${cycleCount || 1} cycle${(cycleCount || 1) === 1 ? "" : "s"} and trained ${trainedCount} candidate${trainedCount === 1 ? "" : "s"}. Best: ${bestName} at ${formatScore(bestScore)}.`;
        stage.body = `Executor proof: ${trainedCount} trained/evaluated candidate${trainedCount === 1 ? "" : "s"} across ${executor?.trained_branch_count || 0} branch source${executor?.trained_branch_count === 1 ? "" : "s"}.${latestCycleDelta != null ? ` Latest cycle delta: ${formatScore(latestCycleDelta)}.` : ""}`;
      }

      if (id === "data-reasoning" && runStatus.stage_transition_reason?.includes("loop")) {
        stage.summary = `Returned to Data Reasoning because ${runStatus.stage_transition_reason.replace(/_/g, " ")}.`;
        stage.body = `Loop count: ${runStatus.stage_1_loop_count || 0}. Supervisor is refreshing KB, skills, and tool strategy.`;
      }

      if (id === "advanced-lab" && runStatus.brain_v2_mode === "executor") {
        const triggered = Boolean(runStatus.stage_3_triggered || (runStatus.brain_v2_executor_status as ExecutorStatus | undefined)?.stage_3_triggered);
        const gatePassed = Boolean(runStatus.stage_3_gate_passed || (runStatus.brain_v2_executor_status as ExecutorStatus | undefined)?.stage_3_gate_passed || triggered);
        const lockedReason = String(runStatus.stage_3_locked_reason || (runStatus.brain_v2_executor_status as ExecutorStatus | undefined)?.stage_3_locked_reason || "stage_2_needs_loopback_or_stuck_evidence").replace(/_/g, " ");
        const supervisorDecision = runStatus.god_supervisor_decision || (runStatus.brain_v2_executor_status as ExecutorStatus | undefined)?.god_supervisor_decision || {};
        if (!gatePassed) {
          stage.status = "warning";
          stage.summary = `Stage 3 locked: ${lockedReason}.`;
          stage.body = `NN, LLM review, search, and advanced adapters wait here. Current supervisor decision: ${String(supervisorDecision.decision || "continue_stage_2").replace(/_/g, " ")}.`;
        } else {
          stage.summary = triggered
            ? "Advanced Lab activated: NN/search/ensemble options were compared against the best Stage 2 model."
            : "Advanced Lab gate passed and is ready for the advanced branch.";
          stage.body = `Supervisor reason: ${String(supervisorDecision.reason || runStatus.stage_transition_reason || "advanced evidence reached").replace(/_/g, " ")}.`;
        }
      }

      if (runStatus.architecture_mode === "v4_pipeline") {
        if (id === "data-reasoning") {
          stage.summary = `Data profile compiled. ${runStatus.v4_queue?.total || 0} initial experiments planned.`;
          stage.body = `Sherlock completed target column assessment and deduction.`;
        } else if (id === "modeling-lab") {
          const round = runStatus.v4_round || 0;
          const bestScore = runStatus.best_score ?? runStatus.accuracy_so_far ?? 0;
          const bestModel = runStatus.best_model_name || "None";
          const activeExp = runStatus.v4_active_experiment || "";
          const hpoStatus = String(runStatus.hpo_status?.status || "not_available").replace(/_/g, " ");
          const hpoBestCv = runStatus.hpo_best_cv_score;

          if (status === "running") {
            stage.summary = `V4 Experiment Loop: Round ${round}. Active: ${activeExp}. Best: ${formatScore(bestScore)}.`;
          } else {
            stage.summary = `V4 Experiment Loop complete. Ran ${round} rounds. Best: ${bestModel} at ${formatScore(bestScore)}.`;
          }
          const completedCount = runStatus.v4_queue?.completed || 0;
          const totalCount = runStatus.v4_queue?.total || 0;
          stage.body = `Queue: ${completedCount}/${totalCount} experiments finished. HPO: ${hpoStatus}${hpoBestCv ? `, best CV ${formatScore(hpoBestCv)}` : ""}.`;
        } else if (id === "advanced-lab") {
          const approved = runStatus.v4_result?.judge_verdict?.approved;
          const judgeScore = runStatus.v4_result?.judge_verdict?.score;
          if (approved !== undefined) {
            stage.summary = `Judge verification complete. Verdict: ${approved ? "Approved" : "Rejected"} (Score: ${formatScore(judgeScore)}).`;
            stage.body = `LLM Judge analyzed final model validation metrics and overfitting risk.`;
          } else {
            stage.summary = `Pending V4 Judge validation of the final model.`;
            stage.body = `Awaiting validation scores and overfitting checks.`;
          }
        } else if (id === "evaluation") {
          const gap = runStatus.v4_result?.judge_verdict?.overfitting_gap;
          stage.summary = `Final model evaluated on holdout validation.`;
          stage.body = gap !== undefined ? `Overfitting gap: ${(gap * 100).toFixed(2)}%.` : `Overfitting gap checked by LLM Judge.`;
        } else if (id === "export") {
          stage.summary = `Artifacts saved to run outputs.`;
          stage.body = `Best model: ${runStatus.best_model_name || "n/a"}`;
        }
      }

      return stage;
    });

    return stages.filter((stage) => stage.status !== "idle");
  }, [runStatus, workspaceStatus]);
}
