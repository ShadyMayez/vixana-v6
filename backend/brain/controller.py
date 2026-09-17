from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

try:
    from opik import track
except ImportError:
    def track(func):
        return func

import joblib
import pandas as pd

from backend.agents.data_profiler import DataProfiler
from backend.agents.data_quality_guard import DataQualityGuard
from backend.agents.feature_engineer import FeatureBundle
from backend.agents.hpo_searcher import HPOSearcher
from backend.agents.knowledge_registry import KnowledgeRegistry
from backend.agents.memory_recorder import MemoryRecorder
from backend.agents.report_writer import ReportWriter
from backend.agents.search_engine import SearchEngine
from backend.agents.sherlock_agent import SherlockAgent
from backend.agents.skill_injector import SkillInjector
from backend.agents.target_guard import TargetGuard
from backend.agents.training_engine import TrainingEngine
from backend.brain.branch_executor import BranchExecutor
from backend.brain.branch_planner import BranchPlanner
from backend.brain.complexity_brain import ComplexityBrain
from backend.brain.context_loop_governance import run_context_loop_governance
from backend.brain.data_router import DataRouter, disabled_future_branches
from backend.brain.executor import ComparisonReporter
from backend.brain.graph import BrainV2State, graph_runtime_status
from backend.brain.collaboration import BrainCollaborationSwarm, apply_low_level_data_edits
from backend.brain.governance_mode import governance_mode_label, resolve_governance_mode
from backend.brain.hypotheses import HypothesisFactory
from backend.brain.kb import audit_kb
from backend.brain.pipeline_supervisor import PipelineSupervisor
from backend.brain.skills import audit_skills
from backend.brain.stage1_preparation import Stage1PreparationGate
from backend.brain.stages import Stage1DataReasoner, Stage2ModelingReasoner, Stage3AdvancedLab
from backend.brain.traffic import (
    CandidateScheduler,
    EvidenceStore,
    FLAMLStage2Adapter,
    PreparedDataContractValidator,
    TrafficController,
    TrafficState,
    TransitionLedger,
    TransitionRequest,
)
from backend.brain.tools import ToolRegistry
from backend.brain.universal_profiler import UniversalProfiler
from backend.llm import get_default_reasoning_model
from backend.knowledge_base.kb_runtime import KBRuntime
from backend.obsidian_memory import ObsidianMemory
from backend.orchestration.best_model_keeper import BestModelKeeper


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _safe_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _executor_profile() -> str:
    value = os.getenv("VIXANA_BRAIN_V2_EXECUTOR_PROFILE", "safe").strip().lower()
    return value if value in {"safe", "aggressive", "debug"} else "safe"


@dataclass
class BrainV2ControllerServices:
    get_state: Callable[[str], dict[str, Any]]
    set_stage: Callable[..., None]
    push_message: Callable[[str, str, str], None]
    sync_run_fields: Callable[..., None]
    append_trace_event: Callable[..., None]
    promote_best_result: Callable[..., bool]
    output_dir: Path
    data_dir: Path
    skills_dir: Path
    save_json: Callable[[Path, dict[str, Any]], None] = _safe_json
    create_results_bundle: Callable[[Path], str] | None = None
    write_run_markdown: Callable[..., str] | None = None
    register_run: Callable[..., dict[str, Any]] | None = None
    obsidian_memory: ObsidianMemory | None = None


class BrainV2Controller:
    def __init__(
        self,
        services: BrainV2ControllerServices,
        *,
        executor: BranchExecutor | None = None,
        profiler: UniversalProfiler | None = None,
        data_router: DataRouter | None = None,
        complexity_brain: ComplexityBrain | None = None,
        branch_planner: BranchPlanner | None = None,
        pipeline_supervisor: PipelineSupervisor | None = None,
    ) -> None:
        self.services = services
        self.executor = executor or BranchExecutor()
        self.profiler = profiler or UniversalProfiler()
        self.data_router = data_router or DataRouter()
        self.complexity_brain = complexity_brain or ComplexityBrain()
        self.branch_planner = branch_planner or BranchPlanner()
        self.pipeline_supervisor = pipeline_supervisor or PipelineSupervisor()

    def run(
        self,
        run_id: str,
        csv_path: Path,
        target_col: str,
        goal_metric: float,
        max_minutes: int,
        final_test_path: Path | None = None,
        forced_hypotheses: list[dict[str, Any]] | None = None,
        task_type_override: str | None = None,
        brain_model: str | None = None,
    ) -> None:
        from backend.orchestration.family_budget import FamilyBudgetPolicy
        family_budget = FamilyBudgetPolicy()
        state = self.services.get_state(run_id)
        run_dir = self.services.output_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        target_score = goal_metric / 100.0 if goal_metric > 1 else float(goal_metric)
        state["brain_v2_enabled"] = True
        state["brain_v2_mode"] = "executor"
        state["brain_v2_executor_active"] = True
        state["brain_v2_uses_legacy_pipeline"] = False
        governance_enabled = resolve_governance_mode(state, default=True)
        state["governance_mode"] = governance_enabled
        state["governance_mode_label"] = governance_mode_label(governance_enabled)
        executor_profile = _executor_profile()
        graph_status = graph_runtime_status(_env_bool("VIXANA_LANGGRAPH_ENABLED", False))
        state.update(graph_status)
        state["brain_v2_executor_profile"] = executor_profile
        state["source_csv_path"] = str(csv_path)
        state["final_test_csv_path"] = str(final_test_path) if final_test_path else state.get("final_test_csv_path", "")
        state["target_col"] = target_col
        state["goal_metric"] = goal_metric
        state["max_minutes"] = max_minutes
        state["target_score"] = target_score
        state["brain_model"] = brain_model or ""
        state["agent_brain_model"] = brain_model or ""
        state["stage_1_agent_model"] = brain_model or ""
        state["stage_1_agent_model_active"] = bool(brain_model)
        state["brain_v2_stage"] = "stage_1_data_reasoning"
        state["stage_1_pass_count"] = int(state.get("stage_1_pass_count", 0) or 0) + 1
        state["stage_1_loop_count"] = int(state.get("stage_1_loop_count", 0) or 0)
        state["stage_2_loop_count"] = int(state.get("stage_2_loop_count", 0) or 0)
        state["stage_3_triggered"] = False
        state["stage_transition_reason"] = "fresh_brain_v2_executor_run"
        state["god_supervisor_decisions"] = []
        if task_type_override:
            state["task_type_override"] = task_type_override
        self.services.set_stage(run_id, "stage_1_data_reasoning", active_agents=1)
        self.services.push_message(run_id, "AdaptiveBranchingBrain", "Brain V2 executor mode is active. Legacy linear pipeline is bypassed.")
        self.services.append_trace_event(run_id, run_dir, "legacy_pipeline_bypassed", mode="executor")
        self.services.append_trace_event(
            run_id,
            run_dir,
            "brain_v2_governance_mode_resolved",
            governance_mode=governance_enabled,
            governance_mode_label=state["governance_mode_label"],
        )
        self.services.append_trace_event(run_id, run_dir, "brain_runner_selected", **graph_status)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "stage_1_agent_model_selected",
            agent="SherlockAgent",
            model_name=brain_model or "",
            local_ollama=bool(brain_model),
        )
        if graph_status.get("langgraph_fallback_used"):
            self.services.append_trace_event(run_id, run_dir, "graph_runner_unavailable", reason=graph_status.get("graph_runner_unavailable_reason", "langgraph_unavailable"))

        traffic_controller = TrafficController()
        transition_ledger = TransitionLedger(run_dir)
        contract_validator = PreparedDataContractValidator()
        candidate_scheduler = CandidateScheduler()
        flaml_adapter = FLAMLStage2Adapter()
        evidence_store = EvidenceStore(run_id, run_dir)
        state.setdefault("artifacts", {}).update(
            {
                "traffic_state_path": str(transition_ledger.state_path),
                "transition_ledger_path": str(transition_ledger.ledger_path),
                "transition_decisions_path": str(transition_ledger.decisions_path),
                "stage_gate_report_path": str(transition_ledger.gate_report_path),
                "runtime_discipline_report_path": str(transition_ledger.runtime_report_path),
                "traffic_evidence_path": str(evidence_store.jsonl_path),
                "traffic_evidence_summary_path": str(evidence_store.summary_path),
            }
        )

        def traffic_snapshot(
            *,
            evidence: dict[str, Any] | None = None,
            keeper_obj: BestModelKeeper | None = None,
        ) -> TrafficState:
            evidence = evidence or {}
            contract_status = state.get("prepared_data_contract_status", {})
            contract_valid = bool(contract_status.get("valid", False)) if isinstance(contract_status, dict) else False
            best = keeper_obj.score_or_zero() if keeper_obj is not None else float(state.get("best_score", state.get("accuracy_so_far", 0.0)) or 0.0)
            return TrafficState(
                current_stage=str(state.get("brain_v2_stage", "")),
                stage_1_loop_count=int(state.get("stage_1_loop_count", 0) or 0),
                stage_2_cycle_number=int(state.get("stage_2_loop_count", 0) or 0),
                evaluated_candidates=int(evidence.get("evaluated_candidates", state.get("evaluated_finalists", 0)) or 0),
                best_score=float(evidence.get("best_score", best) or 0.0),
                target_score=float(target_score),
                prepared_data_contract_valid=contract_valid,
                stage_3_gate_passed=bool(evidence.get("stage_3_gate_passed", state.get("stage_3_gate_passed", False))),
                keeper_has_model=bool(evidence.get("keeper_has_model", keeper_obj.has_model if keeper_obj is not None else False)),
            )

        def record_transition(
            transition: str,
            *,
            from_stage: str,
            to_stage: str,
            evidence: dict[str, Any] | None = None,
            keeper_obj: BestModelKeeper | None = None,
        ):
            evidence = evidence or {}
            snapshot = traffic_snapshot(evidence=evidence, keeper_obj=keeper_obj)
            decision = traffic_controller.request_transition(
                snapshot,
                TransitionRequest(
                    transition=transition,
                    from_stage=from_stage,
                    to_stage=to_stage,
                    evidence=evidence,
                ),
            )
            transition_ledger.record(decision, snapshot)
            decision_payload = decision.to_dict()
            state["traffic_state"] = snapshot.to_dict()
            state["current_transition"] = transition
            state["last_transition_decision"] = decision_payload
            state["transition_decision_count"] = len(transition_ledger.decisions)
            state["keeper_authority_status"] = "BestModelKeeper only"
            self.services.append_trace_event(
                run_id,
                run_dir,
                "traffic_transition_decision",
                **decision_payload,
            )
            evidence_store.record_event("transition_decision", decision=decision_payload)
            return decision

        evidence_store.record_event(
            "traffic_runtime_started",
            brain_v2_mode="executor",
            executor_profile=executor_profile,
            target_score=target_score,
            graph_status=graph_status,
        )

        raw_df = pd.read_csv(csv_path)
        quality_result = DataQualityGuard().inspect_and_clean(raw_df, target_col)
        self.services.save_json(run_dir / "data_quality_guard.json", quality_result.to_dict())
        state.setdefault("artifacts", {})["data_quality_guard_path"] = str(run_dir / "data_quality_guard.json")
        if quality_result.dropped_row_indices:
            raw_df = quality_result.cleaned_df
            self.services.push_message(run_id, "AdaptiveBranchingBrain", quality_result.warnings[0])

        target_guard = TargetGuard()
        target_guard_result = target_guard.inspect(raw_df[target_col], target_col, len(raw_df))
        if task_type_override in {"classification", "regression"}:
            target_guard_result["inferred_task"] = task_type_override
            target_guard_result["user_task_type_override"] = task_type_override
            target_guard_result.setdefault("warnings", []).append(f"User selected task type override: {task_type_override}.")
            self.services.append_trace_event(
                run_id,
                run_dir,
                "task_type_override_applied",
                task_type=task_type_override,
                target_col=target_col,
            )
        if target_guard_result["target_status"] == "suspicious" and target_guard_result["risk"] == "target_may_contain_row_indices_or_mixed_binary_and_index_values":
            repair_report = {
                "before": target_guard_result,
                "diagnostics": target_guard.repair_diagnostics(raw_df, target_col),
                "repaired": False,
                "message": "",
            }
            raw_df, repaired, repair_msg = target_guard.auto_repair_target(raw_df, target_col)
            if repaired:
                self.services.push_message(run_id, "TargetGuard", f"Auto-repairing target: {repair_msg}")
                repair_report["repaired"] = True
                repair_report["message"] = repair_msg
                target_guard_result = target_guard.inspect(raw_df[target_col], target_col, len(raw_df))
                if task_type_override in {"classification", "regression"}:
                    target_guard_result["inferred_task"] = task_type_override
                    target_guard_result["user_task_type_override"] = task_type_override
                repair_report["after"] = target_guard_result
                repair_path = run_dir / "target_repair_report.json"
                self.services.save_json(repair_path, repair_report)
                state["artifacts"]["target_repair_report_path"] = str(repair_path)
                self.services.append_trace_event(run_id, run_dir, "target_repair_applied", **repair_report["diagnostics"], message=repair_msg)
        self.services.save_json(run_dir / "target_guard.json", target_guard_result)
        state["artifacts"]["target_guard_path"] = str(run_dir / "target_guard.json")
        if target_guard_result["target_status"] == "suspicious":
            self.services.set_stage(run_id, "blocked", active_agents=0)
            raise RuntimeError(f"Suspicious target distribution detected: {target_guard_result.get('risk', '')}")

        state["brain_v2_stage"] = "stage_1_data_reasoning"
        self.services.set_stage(run_id, "stage_1_data_reasoning", active_agents=1)
        self.services.push_message(run_id, "AdaptiveBranchingBrain", "Stage 1 Data Reasoning started: target guard, Sherlock-style profiling, KB, skills, and tool routing will run before modeling.")
        sherlock = SherlockAgent(KnowledgeRegistry(self.services.skills_dir.parent), model_name=brain_model or "")
        self.services.push_message(
            run_id,
            "SherlockAgent",
            f"Stage 1 Sherlock is observing raw dataset clues before modeling using local brain model: {brain_model or 'deterministic fallback'}.",
        )
        sherlock_clues = sherlock.observe(raw_df, target_col)
        if task_type_override in {"classification", "regression"}:
            previous_task_guess = sherlock_clues.get("task_type_guess", "")
            sherlock_clues["task_type_guess"] = task_type_override
            sherlock_clues["user_task_type_override"] = task_type_override
            if isinstance(sherlock_clues.get("target_guard"), dict):
                sherlock_clues["target_guard"]["inferred_task"] = task_type_override
                sherlock_clues["target_guard"]["user_task_type_override"] = task_type_override
            self.services.append_trace_event(
                run_id,
                run_dir,
                "task_type_override_applied_to_sherlock",
                previous_task_guess=previous_task_guess,
                task_type=task_type_override,
                target_col=target_col,
            )
        self.services.append_trace_event(
            run_id,
            run_dir,
            "sherlock_clues_created",
            task_type_guess=sherlock_clues.get("task_type_guess", ""),
            high_cardinality_cols=sherlock_clues.get("high_cardinality_cols", []),
            text_like_cols=sherlock_clues.get("text_like_cols", []),
            leakage_suspects=sherlock_clues.get("leakage_suspects", []),
        )
        self.services.push_message(run_id, "SherlockAgent", "Stage 1 Sherlock is reasoning over clues and target behavior.")
        sherlock_deduction = sherlock.reason(sherlock_clues)
        state["stage_1_agent_reasoning_backend"] = getattr(sherlock, "last_reasoning_backend", "")
        state["stage_1_agent_model_used"] = getattr(sherlock, "last_model_used", "")
        if task_type_override in {"classification", "regression"}:
            sherlock_deduction["task_type"] = task_type_override
            sherlock_deduction["problem_framing"] = task_type_override
            sherlock_deduction["user_task_type_override"] = task_type_override
            sherlock_deduction.setdefault("target_guard", target_guard_result)
        state["sherlock_deduction"] = sherlock_deduction
        state["sherlock_summary"] = sherlock_deduction.get("sherlock_summary", "")
        sherlock_path = run_dir / "sherlock_deduction.json"
        self.services.save_json(
            sherlock_path,
            {
                "clues": sherlock_clues,
                "deduction": sherlock_deduction,
                "agent_model": brain_model or "",
                "reasoning_backend": state["stage_1_agent_reasoning_backend"],
                "model_used": state["stage_1_agent_model_used"],
            },
        )
        state["artifacts"]["sherlock_deduction_path"] = str(sherlock_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "sherlock_deduction_created",
            task_type=sherlock_deduction.get("task_type", ""),
            search_needed=bool(sherlock_deduction.get("search_needed", False)),
            confidence=sherlock_deduction.get("confidence", 0.0),
            reasoning_backend=state["stage_1_agent_reasoning_backend"],
            model_used=state["stage_1_agent_model_used"],
        )
        self.services.push_message(run_id, "SherlockAgent", sherlock_deduction.get("sherlock_summary", "Stage 1 Sherlock deduction completed."))
        universal_profile = self.profiler.profile(raw_df, target_col, metadata={"task_type": target_guard_result.get("inferred_task")})
        _, runtime_profile = DataProfiler().profile(
            csv_path,
            target_col,
            sherlock_hints={
                **sherlock_deduction,
                "target_guard": target_guard_result,
                "data_quality": quality_result.to_dict(),
                "task_type": target_guard_result.get("inferred_task") or sherlock_deduction.get("task_type"),
            },
            preloaded_df=raw_df,
        )
        runtime_profile.update(
            {
                "modalities": universal_profile.get("modalities", []),
                "text_columns": universal_profile.get("text_columns", []),
                "image_path_columns": universal_profile.get("image_path_columns", []),
                "risk_flags": universal_profile.get("risk_flags", []),
                "complexity_score": universal_profile.get("complexity_score", 0.0),
                "numeric_columns": universal_profile.get("numeric_columns", []),
                "categorical_columns": universal_profile.get("categorical_columns", []),
            }
        )
        if task_type_override in {"classification", "regression"}:
            runtime_profile["task_type"] = task_type_override
            universal_profile["task_type"] = task_type_override
            if task_type_override == "regression":
                runtime_profile["imbalance_ratio"] = 1.0
                universal_profile["imbalance_ratio"] = 1.0
                runtime_profile["risk_flags"] = [flag for flag in runtime_profile.get("risk_flags", []) if "imbalance" not in str(flag)]
                universal_profile["risk_flags"] = [flag for flag in universal_profile.get("risk_flags", []) if "imbalance" not in str(flag)]
        state["profile"] = runtime_profile
        profile_path = run_dir / "brain_v2_profile.json"
        self.services.save_json(profile_path, {"universal_profile": universal_profile, "runtime_profile": runtime_profile})
        state["artifacts"]["brain_v2_profile_path"] = str(profile_path)
        self.services.append_trace_event(run_id, run_dir, "profile_created", profile=universal_profile)
        self.services.push_message(
            run_id,
            "DataProfiler",
            (
                "Stage 1 profile complete: "
                f"{runtime_profile.get('task_type', universal_profile.get('task_type', 'unknown'))} task, "
                f"{universal_profile.get('n_rows', len(raw_df))} rows, "
                f"{universal_profile.get('n_cols', len(raw_df.columns))} columns, "
                f"modalities={', '.join(universal_profile.get('modalities', []) or ['tabular'])}."
            ),
        )

        disabled_branches = disabled_future_branches(universal_profile)
        unsupported_modalities = list(disabled_branches)
        for disabled in disabled_branches:
            self.services.append_trace_event(run_id, run_dir, "branch_disabled", **disabled)
            self.services.append_trace_event(run_id, run_dir, "unsupported_modality_detected", **disabled)
        state["disabled_branches"] = disabled_branches
        state["unsupported_modalities_detected"] = unsupported_modalities

        ranked_branches = self.data_router.rank(universal_profile)
        self.services.append_trace_event(run_id, run_dir, "branches_ranked", ranked_branches=ranked_branches)
        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            f"Stage 1 data router ranked branches: {', '.join(str(item.get('branch', 'branch')) for item in ranked_branches[:4])}.",
        )
        arc_decision = self.complexity_brain.select_arc(
            universal_profile,
            current_best=0.0,
            target_score=target_score,
            recent_scores=state.get("validation_score_history", []),
            families_tried=state.get("families_tried", []),
            risk_flags=universal_profile.get("risk_flags", []),
            evaluated_finalists=int(state.get("evaluated_finalists", 0) or 0),
        )
        self.services.append_trace_event(run_id, run_dir, "arc_selected", arc_decision=arc_decision)
        skills_matched = SkillInjector(self.services.skills_dir).match_skills(runtime_profile)
        used_skill_names = {str(item.get("name", "")) for item in skills_matched}
        skill_audit_report = audit_skills(self.services.skills_dir, self.services.output_dir / "skill_audit_report.json", used_skill_names=used_skill_names)
        skill_usage_report = {
            "matched_count": len(skills_matched),
            "matched_skills": [{"name": item.get("name", ""), "model": item.get("model", ""), "confidence_boost": item.get("confidence_boost", 0.0)} for item in skills_matched],
            "audit_summary": {
                "skill_count": skill_audit_report.get("skill_count", 0),
                "loaded_count": skill_audit_report.get("loaded_count", 0),
                "used_count": skill_audit_report.get("used_count", 0),
            },
        }
        skill_usage_path = run_dir / "skill_usage_report.json"
        self.services.save_json(skill_usage_path, skill_usage_report)
        state["artifacts"]["skill_usage_report_path"] = str(skill_usage_path)
        self.services.append_trace_event(run_id, run_dir, "skill_usage_report_written", matched_count=len(skills_matched), audit_path=str(self.services.output_dir / "skill_audit_report.json"))
        self.services.push_message(run_id, "SkillInjector", f"Stage 1 matched {len(skills_matched)} skill(s) for advisory routing.")
        kb_runtime = KBRuntime(self.services.skills_dir.parent / "knowledge_base")
        kb_audit_report = audit_kb(self.services.skills_dir.parent / "knowledge_base", self.services.output_dir / "kb_audit_report.json")
        kb_guidance = kb_runtime.query(
            {
                "task_type": runtime_profile.get("task_type", "classification"),
                "metric": "accuracy" if runtime_profile.get("task_type") == "classification" else "r2",
                "dataset_profile": runtime_profile,
                "n_rows": runtime_profile.get("n_rows", 0),
                "n_cols": runtime_profile.get("n_cols", 0),
                "modalities": universal_profile.get("modalities", []),
                "risk_flags": universal_profile.get("risk_flags", []),
                "target_score": target_score,
                "best_score": 0.0,
                "score_gap": target_score,
                "target_not_met": {"target_score": target_score, "best_score": 0.0, "score_gap": target_score},
                "branch_context": {"ranked_branches": ranked_branches, "disabled_branches": disabled_branches},
                "available_libraries": kb_runtime.available_libraries(),
            },
            "after_profile_before_planning",
        )
        kb_usage_report = self._kb_usage_report(kb_guidance, checkpoint="after_profile_before_planning", audit_report=kb_audit_report)
        kb_usage_path = run_dir / "kb_usage_report.json"
        self.services.save_json(kb_usage_path, kb_usage_report)
        state["artifacts"]["kb_usage_report_path"] = str(kb_usage_path)
        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            f"Stage 1 knowledge base matched {kb_usage_report.get('matched_count', 0)} card(s) before planning.",
        )
        stage1_debug = _env_bool("VIXANA_STAGE1_DEBUG", False)
        stage1_source_df = raw_df.copy()
        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            "Stage 1 preparation gate is running baselines, feature hypotheses, encoding checks, and feature ablation before modeling.",
        )
        preparation = Stage1PreparationGate().run(
            dataframe=raw_df,
            target_col=target_col,
            profile=runtime_profile,
            sherlock_deduction=sherlock_deduction,
            run_dir=run_dir,
            save_json=self.services.save_json,
            append_trace_event=self.services.append_trace_event,
            run_id=run_id,
            debug=stage1_debug,
            brain_model=brain_model or "",
        )
        raw_df = preparation.dataframe
        runtime_profile = preparation.profile
        state["profile"] = runtime_profile
        state["prepared_data_contract"] = preparation.contract
        state["stage_1_preparation_status"] = "completed"
        state["stage_1_baseline_count"] = int(preparation.report.get("baseline_count", 0) or 0)
        state["stage_1_feature_family_count"] = int(preparation.report.get("feature_family_count", 0) or 0)
        state["stage_1_feature_ablation_count"] = int(preparation.report.get("feature_ablation_count", 0) or 0)
        state["stage_1_feature_engineering_status"] = str(preparation.report.get("feature_engineering_status", ""))
        state["stage_1_engineered_feature_count"] = int(preparation.report.get("engineered_feature_count", 0) or 0)
        state["stage_1_selected_feature_families"] = list(preparation.report.get("selected_feature_families", []) or [])
        state["stage_1_validation_strategy"] = str(preparation.report.get("validation_strategy", ""))
        state["stage_1_debug"] = bool(stage1_debug)
        state["artifacts"].update(preparation.artifact_paths)
        contract_result = contract_validator.validate(
            raw_df,
            {
                "prepared_data_contract": preparation.contract,
                "target_col": target_col,
                "task_type": runtime_profile.get("task_type", ""),
            },
        )
        contract_validation_path = run_dir / "prepared_data_contract_validation.json"
        self.services.save_json(contract_validation_path, contract_result.to_dict())
        state["prepared_data_contract_status"] = contract_result.to_dict()
        state["artifacts"]["prepared_data_contract_validation_path"] = str(contract_validation_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "prepared_data_contract_validated",
            **contract_result.to_dict(),
        )
        evidence_store.record_event(
            "prepared_data_contract_validated",
            valid=contract_result.valid,
            status=contract_result.status,
            issues=contract_result.issues,
            warnings=contract_result.warnings,
            contract_version=preparation.contract.get("version", 1),
        )
        self.services.save_json(
            profile_path,
            {
                "universal_profile": universal_profile,
                "runtime_profile": runtime_profile,
                "stage_1_preparation": preparation.report,
            },
        )
        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            (
                "Stage 1 preparation complete: "
                f"{state['stage_1_baseline_count']} baseline(s), "
                f"{state['stage_1_feature_family_count']} feature hypothesis/hypotheses, "
                f"{state['stage_1_feature_ablation_count']} ablation result(s), "
                f"validation={state['stage_1_validation_strategy']}."
            ),
        )
        tool_context = {
            "profile": runtime_profile,
            "dataframe": raw_df,
            "skills_matched": skills_matched,
            "kb_usage": kb_usage_report,
            "executor_profile": executor_profile,
        }
        tool_registry = ToolRegistry()
        registry_tool_decisions = tool_registry.as_records(tool_context)
        registry_tool_results = tool_registry.result_records(tool_context)
        tool_decision_records = [
            {"tool": "SkillInjector", "status": "matched", "matched_count": len(skills_matched), "decision": "selected" if skills_matched else "skipped"},
            {"tool": "KBRuntime", "status": "queried", "matched_card_count": len(kb_usage_report.get("matched_cards", [])), "decision": "selected"},
            *registry_tool_decisions,
        ]
        tool_decisions_path = run_dir / "tool_decisions.json"
        self.services.save_json(tool_decisions_path, {"tool_decisions": tool_decision_records})
        state["artifacts"]["tool_decisions_path"] = str(tool_decisions_path)
        tool_results_path = run_dir / "tool_results.json"
        self.services.save_json(tool_results_path, {"tool_results": registry_tool_results})
        state["artifacts"]["tool_results_path"] = str(tool_results_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "tool_results_created",
            tool_result_count=len(registry_tool_results),
            new_hypothesis_count=sum(len(item.get("new_hypotheses", []) or []) for item in registry_tool_results),
        )
        selected_tool_names = [str(decision.get("tool", "")) for decision in registry_tool_decisions if decision.get("use")]
        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            f"Stage 1 tool routing selected {len(selected_tool_names)} tool(s): {', '.join(selected_tool_names[:5])}.",
        )
        for decision in registry_tool_decisions:
            event = "tool_selected" if decision.get("use") else "tool_skipped"
            self.services.append_trace_event(run_id, run_dir, event, tool=decision.get("tool", ""), reason=decision.get("reason", ""), confidence=decision.get("confidence", 0.0))
        kb_guidance_path = run_dir / "brain_v2_kb_guidance.json"
        self.services.save_json(kb_guidance_path, kb_guidance)
        state["artifacts"]["brain_v2_kb_guidance_path"] = str(kb_guidance_path)
        executor_policy = self._executor_policy(runtime_profile, universal_profile, skills_matched, kb_guidance, target_score=target_score, max_minutes=max_minutes)
        policy_path = run_dir / "brain_v2_executor_policy.json"
        self.services.save_json(policy_path, executor_policy)
        state["artifacts"]["brain_v2_executor_policy_path"] = str(policy_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "brain_v2_executor_policy_created",
            hpo_trials=executor_policy["hpo_trials"],
            min_model_families=executor_policy["min_model_families"],
            skill_candidate_count=len(executor_policy["skill_candidates"]),
            kb_card_count=len(kb_usage_report.get("matched_cards", [])),
            executor_profile=executor_profile,
        )
        executable_hypotheses = HypothesisFactory().create(
            profile=runtime_profile,
            tool_decisions=registry_tool_decisions,
            kb_usage=kb_usage_report,
            skills_matched=skills_matched,
            limit=max(4, executor_policy["min_model_families"] + 2),
        )
        executable_hypotheses_payload = [hypothesis.to_dict() for hypothesis in executable_hypotheses]
        executable_hypotheses_path = run_dir / "executable_hypotheses.json"
        self.services.save_json(
            executable_hypotheses_path,
            {
                "checkpoint": "after_profile_before_planning",
                "hypothesis_count": len(executable_hypotheses_payload),
                "hypotheses": executable_hypotheses_payload,
            },
        )
        state["artifacts"]["executable_hypotheses_path"] = str(executable_hypotheses_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "executable_hypotheses_created",
            checkpoint="after_profile_before_planning",
            hypothesis_count=len(executable_hypotheses_payload),
            sources=[item.get("source", "") for item in executable_hypotheses_payload],
        )
        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            f"Stage 1 hypothesis board created {len(executable_hypotheses_payload)} executable hypothesis/hypotheses.",
        )
        memory = MemoryRecorder(self.services.data_dir / "memory.db")
        try:
            memory_matches = memory.recall_similar(runtime_profile)
        except Exception:
            memory_matches = []
        obsidian = self.services.obsidian_memory or ObsidianMemory()
        try:
            obsidian_matches = obsidian.recall(runtime_profile, limit=6)
        except Exception:
            obsidian_matches = []
        state["obsidian_diagnostics"] = dict(getattr(obsidian, "last_diagnostics", {}))
        context_payload = {
            "skills_matched": [{"name": item.get("name", ""), "model": item.get("model", "")} for item in skills_matched],
            "kb_guidance_path": str(kb_guidance_path),
            "executor_policy_path": str(policy_path),
            "executor_policy": executor_policy,
            "executor_profile": executor_profile,
            "memory_match_count": len(memory_matches),
            "obsidian_diagnostics": state["obsidian_diagnostics"],
            "obsidian_match_count": len(obsidian_matches),
            "forced_hypotheses_count": len(forced_hypotheses or []),
        }
        context_path = run_dir / "brain_v2_context.json"
        self.services.save_json(context_path, context_payload)
        state["artifacts"]["brain_v2_context_path"] = str(context_path)

        plan = self.branch_planner.create_plan(ranked_branches, arc_decision, universal_profile, memory_matches=memory_matches, skills_matched=skills_matched)
        branch_plan = {
            "profile": universal_profile,
            "ranked_branches": ranked_branches,
            "arc_decision": arc_decision,
            "branch_plan": plan,
            "executable_hypotheses": executable_hypotheses_payload,
            "mode": "executor",
        }
        plan["executable_hypotheses"] = executable_hypotheses_payload
        branch_plan_path = run_dir / "brain_v2_branch_plan.json"
        self.services.save_json(branch_plan_path, branch_plan)
        canonical_branch_plan_path = run_dir / "branch_plan.json"
        self.services.save_json(canonical_branch_plan_path, branch_plan)
        state["artifacts"]["brain_v2_branch_plan_path"] = str(branch_plan_path)
        state["artifacts"]["branch_plan_path"] = str(canonical_branch_plan_path)
        state["brain_v2"] = branch_plan
        state["brain_v2_artifacts"] = {
            "profile_path": str(profile_path),
            "branch_plan_path": str(branch_plan_path),
            "canonical_branch_plan_path": str(canonical_branch_plan_path),
            "trace_path": str(run_dir / "trace.jsonl"),
            "executor_result_path": str(run_dir / "brain_v2_executor_result.json"),
            "branch_results_path": str(run_dir / "brain_v2_branch_results.json"),
            "model_comparison_path": str(run_dir / "brain_v2_model_comparison.json"),
            "tool_decisions_path": str(run_dir / "brain_v2_tool_decisions.json"),
            "tool_results_path": str(tool_results_path),
            "canonical_tool_decisions_path": str(tool_decisions_path),
            "skill_usage_report_path": str(run_dir / "skill_usage_report.json"),
            "kb_usage_report_path": str(run_dir / "kb_usage_report.json"),
            "executable_hypotheses_path": str(executable_hypotheses_path),
            "stage_1_preparation_report_path": str(run_dir / "stage_1_preparation_report.json"),
            "stage_1_feature_engineering_report_path": str(run_dir / "stage_1_feature_engineering_report.json"),
            "stage_1_engineered_train_features_path": str(run_dir / "stage_1_engineered_train_features.csv"),
            "stage_1_engineered_val_features_path": str(run_dir / "stage_1_engineered_val_features.csv"),
            "prepared_data_contract_path": str(run_dir / "prepared_data_contract.json"),
            "prepared_data_contract_validation_path": str(run_dir / "prepared_data_contract_validation.json"),
            "baseline_suite_path": str(run_dir / "baseline_suite.json"),
            "feature_hypotheses_path": str(run_dir / "feature_hypotheses.json"),
            "encoding_experiment_results_path": str(run_dir / "encoding_experiment_results.json"),
            "feature_ablation_path": str(run_dir / "feature_ablation.json"),
            "hypothesis_board_path": str(run_dir / "hypothesis_board.json"),
            "candidate_queue_path": str(run_dir / "candidate_queue.json"),
            "stage_2_candidate_queue_report_path": str(run_dir / "stage_2_candidate_queue_report.json"),
            "stage_3_advanced_lab_path": str(run_dir / "stage_3_advanced_lab.json"),
            "stage_3_advanced_lab_plan_path": str(run_dir / "stage_3_advanced_lab_plan.json"),
            "stage_3_advanced_lab_result_path": str(run_dir / "stage_3_advanced_lab_result.json"),
            "stage_3_neural_portfolio_path": str(run_dir / "stage_3_neural_portfolio.json"),
            "stage_3_adapter_status_path": str(run_dir / "stage_3_adapter_status.json"),
            "stage_3_search_audit_path": str(run_dir / "stage_3_search_audit.json"),
            "traffic_state_path": str(transition_ledger.state_path),
            "transition_ledger_path": str(transition_ledger.ledger_path),
            "transition_decisions_path": str(transition_ledger.decisions_path),
            "stage_gate_report_path": str(transition_ledger.gate_report_path),
            "runtime_discipline_report_path": str(transition_ledger.runtime_report_path),
            "traffic_evidence_path": str(evidence_store.jsonl_path),
            "traffic_evidence_summary_path": str(evidence_store.summary_path),
            "candidate_signature_registry_path": str(run_dir / "candidate_signature_registry.json"),
            "flaml_stage2_report_path": str(run_dir / "flaml_stage2_report.json"),
        }
        self.services.append_trace_event(run_id, run_dir, "branch_plan_created", plan=plan, mode="executor")

        # Stage 1 Multi-Agent Peer Review & Consensus Swarm
        peer_review_report = {}
        try:
            swarm = BrainCollaborationSwarm(model_name=brain_model or get_default_reasoning_model())
            peer_review_report = swarm.run_stage_1_peer_review(
                clues=sherlock_clues,
                sherlock_deduction=sherlock_deduction,
                branch_plan=branch_plan
            )
            peer_review_path = run_dir / "stage_1_peer_review.json"
            self.services.save_json(peer_review_path, peer_review_report)
            state["artifacts"]["stage_1_peer_review_path"] = str(peer_review_path)
            self.services.append_trace_event(
                run_id,
                run_dir,
                "stage_1_peer_review_completed",
                peer_review_path=str(peer_review_path),
                adjustments=peer_review_report.get("adjustments", []),
                consensus_reached=peer_review_report.get("status") == "completed"
            )
            
            # Apply adjustments to executable hypotheses payload based on consensus
            adjustments = peer_review_report.get("adjustments", [])
            if adjustments:
                for adj in adjustments:
                    adj_type = adj.get("type")
                    target = adj.get("target")
                    if adj_type == "skip_model":
                        executable_hypotheses_payload = [
                            h for h in executable_hypotheses_payload if h.get("model") != target
                        ]
                        self.services.push_message(run_id, "AriaMLAgent", f"Peer review consensus: skipped model '{target}'")
                    elif adj_type == "prioritize_model":
                        matched = [h for h in executable_hypotheses_payload if h.get("model") == target]
                        others = [h for h in executable_hypotheses_payload if h.get("model") != target]
                        executable_hypotheses_payload = matched + others
                        self.services.push_message(run_id, "NewtonDeepAgent", f"Peer review consensus: prioritized model '{target}'")
        except Exception as e:
            logger.error("Failed to run Stage 1 Multi-Agent Peer Review: %s", e)

        self.services.push_message(
            run_id,
            "AdaptiveBranchingBrain",
            "Stage 1 branch plan complete and peer-reviewed. Handing classical/tabular candidates to Stage 2 Modeling Lab.",
        )
        brain_state = BrainV2State(
            run_id=run_id,
            run_dir=str(run_dir),
            target_col=target_col,
            target_score=target_score,
            executor_profile=executor_profile,
            dataframe_shape=tuple(raw_df.shape),
            profile=universal_profile,
            runtime_profile=runtime_profile,
            target_guard=target_guard_result,
            data_quality=quality_result.to_dict(),
            kb_guidance=kb_guidance,
            kb_usage=kb_usage_report,
            skills_used=sorted(used_skill_names),
            tool_decisions=tool_decision_records,
            tool_results=registry_tool_results,
            ranked_branches=ranked_branches,
            branch_plan=branch_plan,
            artifacts=dict(state["artifacts"]),
            status=dict(graph_status),
            stage_1_pass_count=int(state.get("stage_1_pass_count", 1) or 1),
            stage_1_loop_count=int(state.get("stage_1_loop_count", 0) or 0),
            stage_2_loop_count=int(state.get("stage_2_loop_count", 0) or 0),
            stage_3_triggered=bool(state.get("stage_3_triggered", False)),
            stage_transition_reason=str(state.get("stage_transition_reason", "")),
            god_supervisor_decision=dict(state.get("god_supervisor_decision", {}) or {}),
            budget={"max_minutes": max_minutes, "hpo_trials": executor_policy["hpo_trials"], "hpo_timeout_seconds": executor_policy["hpo_timeout_seconds"]},
            privacy_policy={"external_search_sends_raw_rows": False, "external_search_scope": "redacted_profile_metadata_only"},
            trace_context={"trace_path": str(run_dir / "trace.jsonl")},
        )
        stage_a = Stage1DataReasoner()
        brain_state = stage_a.run(brain_state)
        brain_state.checkpoint("stage_1_data_reasoning")
        stage_a_path = run_dir / "stage_a_data_reasoning.json"
        self.services.save_json(stage_a_path, stage_a.artifact(brain_state))
        hypothesis_board_path = run_dir / "hypothesis_board.json"
        self.services.save_json(hypothesis_board_path, {"hypotheses": brain_state.hypothesis_board})
        state["artifacts"]["stage_a_data_reasoning_path"] = str(stage_a_path)
        state["artifacts"]["hypothesis_board_path"] = str(hypothesis_board_path)
        state["stage_a_status"] = brain_state.status.get("stage_a_status", "completed")
        state["stage_1_data_reasoning_status"] = brain_state.status.get("stage_1_data_reasoning_status", "completed")
        state["tool_count"] = brain_state.status.get("tool_count", len(tool_decision_records))
        state["tool_result_count"] = brain_state.status.get("tool_result_count", len(registry_tool_results))
        state["hypothesis_count"] = brain_state.status.get("hypothesis_count", len(brain_state.hypothesis_board))
        state["skills_used"] = brain_state.status.get("skills_used", sorted(used_skill_names))
        state["kb_cards_count"] = brain_state.status.get("kb_cards_count", kb_usage_report.get("matched_count", 0))
        state["artifacts"]["brain_state_checkpoint_path"] = brain_state.artifacts.get("brain_state_checkpoint_path", "")
        self.services.append_trace_event(
            run_id,
            run_dir,
            "stage_1_data_reasoning_completed",
            tool_count=state["tool_count"],
            tool_result_count=state["tool_result_count"],
            hypothesis_count=state["hypothesis_count"],
            kb_cards_count=state["kb_cards_count"],
        )
        self._record_context_loop_governance(
            run_id,
            run_dir,
            state,
            checkpoint="before_stage_2_modeling",
            context={
                "run_id": run_id,
                "stage": "stage_1_data_reasoning",
                "role": "tool_router",
                "requested_action": "continue_stage_2",
                "objective": "Review Stage 1 context before Stage 2 modeling.",
                "fragments": [
                    {
                        "fragment_id": "stage_1_profile",
                        "fragment_type": "artifact",
                        "content_summary": "Stage 1 profile, KB, skills, tool decisions, and branch plan are available.",
                        "source_artifact": str(profile_path),
                        "source_tool": "BrainV2Controller",
                        "source_stage": "stage_1_data_reasoning",
                        "trust_level": "tool_artifact",
                        "visibility_scope": "stage_1_to_stage_2",
                        "privacy_level": "safe_artifact_reference",
                        "freshness_status": "recent",
                    }
                ],
                "best_model_keeper_summary": {"target_met": False, "candidate_count": 0, "artifact_name": ""},
                "remaining_action_summary": {"safe_high_value_actions": ["continue_stage_2"]},
                "include_capability_catalog": True,
            },
        )
        if _env_bool("VIXANA_STOP_AFTER_STAGE1", False):
            stage1_only_result = {
                "mode": "executor",
                "status": "stage_1_completed",
                "stop_reason": "VIXANA_STOP_AFTER_STAGE1",
                "trained_model_count": 0,
                "candidate_results": [],
                "stage_1_preparation_status": state.get("stage_1_preparation_status", ""),
                "stage_1_baseline_count": state.get("stage_1_baseline_count", 0),
                "stage_1_feature_family_count": state.get("stage_1_feature_family_count", 0),
                "stage_1_feature_ablation_count": state.get("stage_1_feature_ablation_count", 0),
                "stage_1_feature_engineering_status": state.get("stage_1_feature_engineering_status", ""),
                "stage_1_engineered_feature_count": state.get("stage_1_engineered_feature_count", 0),
                "stage_1_selected_feature_families": state.get("stage_1_selected_feature_families", []),
                "stage_1_validation_strategy": state.get("stage_1_validation_strategy", ""),
                "stage_1_agent_model": state.get("stage_1_agent_model", ""),
                "stage_1_agent_model_active": state.get("stage_1_agent_model_active", False),
                "stage_1_agent_reasoning_backend": state.get("stage_1_agent_reasoning_backend", ""),
                "stage_1_agent_model_used": state.get("stage_1_agent_model_used", ""),
                "artifact_paths": {
                    "stage_1_preparation_report_path": state["artifacts"].get("stage_1_preparation_report_path", ""),
                    "stage_1_feature_engineering_report_path": state["artifacts"].get("stage_1_feature_engineering_report_path", ""),
                    "stage_1_engineered_train_features_path": state["artifacts"].get("stage_1_engineered_train_features_path", ""),
                    "stage_1_engineered_val_features_path": state["artifacts"].get("stage_1_engineered_val_features_path", ""),
                    "prepared_data_contract_path": state["artifacts"].get("prepared_data_contract_path", ""),
                    "baseline_suite_path": state["artifacts"].get("baseline_suite_path", ""),
                    "feature_hypotheses_path": state["artifacts"].get("feature_hypotheses_path", ""),
                    "encoding_experiment_results_path": state["artifacts"].get("encoding_experiment_results_path", ""),
                    "feature_ablation_path": state["artifacts"].get("feature_ablation_path", ""),
                },
            }
            result_path = run_dir / "brain_v2_executor_result.json"
            self.services.save_json(result_path, stage1_only_result)
            state["artifacts"]["brain_v2_executor_result_path"] = str(result_path)
            state["brain_v2_executor_status"] = stage1_only_result
            state["brain_v2_stage"] = "stage_1_data_reasoning"
            state["stop_reason"] = "stage_1_debug_stop"
            state["status"] = "completed"
            self.services.sync_run_fields(
                run_id,
                brain_v2_executor_status=stage1_only_result,
                stop_reason="stage_1_debug_stop",
                evaluated_finalists=0,
                accuracy_so_far=0.0,
                best_score=0.0,
            )
            self.services.append_trace_event(run_id, run_dir, "stage_1_only_stop", reason="VIXANA_STOP_AFTER_STAGE1")
            self.services.set_stage(run_id, "completed", active_agents=0)
            return
        stage_2_start_decision = record_transition(
            "stage1_to_stage2",
            from_stage="stage_1_data_reasoning",
            to_stage="stage_2_modeling",
            evidence={
                "prepared_data_contract_valid": bool(state.get("prepared_data_contract_status", {}).get("valid", False)),
                "contract_status": state.get("prepared_data_contract_status", {}),
                "stage_1_baseline_count": state.get("stage_1_baseline_count", 0),
                "stage_1_feature_ablation_count": state.get("stage_1_feature_ablation_count", 0),
                "stage_1_validation_strategy": state.get("stage_1_validation_strategy", ""),
            },
        )
        if not stage_2_start_decision.allowed:
            state["brain_v2_stage"] = "stage_1_data_reasoning"
            state["stop_reason"] = "stage_2_blocked_by_invalid_stage_1_contract"
            self.services.set_stage(run_id, "failed", active_agents=0)
            raise RuntimeError(stage_2_start_decision.reason)
        initial_supervisor_decision = self._record_supervisor_decision(
            run_id,
            run_dir,
            state,
            {
                "target_score": target_score,
                "best_score": 0.0,
                "candidate_results": [],
                "trained_count": 0,
                "stage_1_loop_count": state["stage_1_loop_count"],
                "stage_2_loop_count": state["stage_2_loop_count"],
            },
            checkpoint="after_stage_1",
        )
        state["stage_transition_reason"] = initial_supervisor_decision.get("reason", "stage_1_completed")

        keeper = BestModelKeeper()
        search_enabled = _env_bool("VIXANA_BRAIN_V2_SEARCH_ENABLED", False)
        hpo = HPOSearcher()
        trainer = TrainingEngine()
        trained_signatures: set[str] = set()
        stage_2_cycle_reports: list[dict[str, Any]] = []
        max_stage_2_cycles = 4 if executor_profile in {"aggressive", "debug"} else 3
        result: dict[str, Any] = {
            "mode": "executor",
            "candidate_results": [],
            "trained_models": [],
            "validation_metrics": [],
            "branch_artifacts": {},
            "advanced_recovery_ran": False,
            "advanced_recovery_skipped": {},
            "stage_3_recommended": False,
            "stage_3_plan": {"should_run": False, "reason": "stage_3_controlled_by_gate", "evidence": {}, "actions": []},
            "target_met_after_recovery": False,
            "recovery_actions": [],
            "skipped_branches": [],
            "disabled_branches": disabled_branches,
            "unsupported_modalities_detected": unsupported_modalities,
            "tool_decisions": list(tool_decision_records),
            "model_comparison": {},
            "trained_branch_count": 0,
            "executable_hypothesis_count": len(executable_hypotheses_payload),
            "executable_hypotheses_trained": 0,
            "executable_hypotheses_skipped": 0,
            "ensemble_attempt_status": {},
            "best_model_name": "",
            "best_score": 0.0,
            "_stage3_payload": {"ensemble_pool": [], "physics_applied": False, "physics_features": [], "working_profile": runtime_profile, "stage_2_candidate_count": 0},
            "keeper": keeper,
        }
        post_stage_2_decision = initial_supervisor_decision
        executor_context: dict[str, Any] = {
            "mode": "executor",
            "run_id": run_id,
            "run_dir": run_dir,
            "dataframe": raw_df,
            "target_col": target_col,
            "profile": runtime_profile,
            "target_score": target_score,
            "keeper": keeper,
            "hpo": hpo,
            "trainer": trainer,
            "hpo_trials": executor_policy["hpo_trials"],
            "hpo_timeout_seconds": executor_policy["hpo_timeout_seconds"],
            "min_model_families": executor_policy["min_model_families"],
            "skill_candidates": executor_policy["skill_candidates"],
            "enable_ensemble_promotion": executor_policy["enable_ensemble_promotion"],
            "search_enabled": search_enabled,
            "executor_profile": executor_profile,
            "disabled_branches": disabled_branches,
            "unsupported_modalities_detected": unsupported_modalities,
            "skill_usage": skill_usage_report,
            "kb_usage": kb_usage_report,
            "tool_decisions": tool_decision_records,
            "prepared_dataframe": raw_df,
            "prepared_data_contract": preparation.contract,
            "stage_1_contract_version": preparation.contract.get("version", 1),
            "allow_stage_3_advanced": False,
            "candidate_limit": 5,
            "evaluated_offset": 0,
            "already_trained_signatures": [],
            "supervisor_controls_stage_transitions": True,
            "disable_advanced_recovery": True,
            "callbacks": {
                "append_trace_event": self.services.append_trace_event,
                "promote_best_result": self.services.promote_best_result,
                "push_message": self.services.push_message,
                "sync_run_fields": self.services.sync_run_fields,
            },
        }

        def merge_cycle_result(cycle_result: dict[str, Any]) -> None:
            for key in ("candidate_results", "trained_models", "validation_metrics", "recovery_actions", "skipped_branches", "tool_decisions"):
                result.setdefault(key, [])
                result[key].extend(cycle_result.get(key, []) or [])
            result.setdefault("branch_artifacts", {})
            result["branch_artifacts"].update(cycle_result.get("branch_artifacts", {}) or {})
            result["keeper"] = cycle_result.get("keeper", result.get("keeper"))
            result["best_model_name"] = cycle_result.get("best_model_name", result.get("best_model_name", ""))
            result["best_score"] = cycle_result.get("best_score", result.get("best_score", 0.0))
            result["advanced_recovery_skipped"] = cycle_result.get("advanced_recovery_skipped", result.get("advanced_recovery_skipped", {}))
            result["stage_3_plan"] = cycle_result.get("stage_3_plan", result.get("stage_3_plan", {}))
            result["ensemble_attempt_status"] = cycle_result.get("ensemble_attempt_status", result.get("ensemble_attempt_status", {}))
            result["trained_branch_count"] = len({item.get("source", "") for item in result.get("trained_models", []) if item.get("source")})
            result["executable_hypotheses_trained"] = len([item for item in result.get("candidate_results", []) if item.get("executable_hypothesis_id")])
            result["executable_hypotheses_skipped"] = len([item for item in result.get("skipped_branches", []) if item.get("executable_hypothesis_id")])
            stage3_payload = result.setdefault("_stage3_payload", {"ensemble_pool": []})
            latest_payload = cycle_result.get("_stage3_payload", {}) or {}
            stage3_payload.setdefault("ensemble_pool", [])
            stage3_payload["ensemble_pool"].extend(latest_payload.get("ensemble_pool", []) or [])
            for payload_key in ("physics_applied", "physics_features", "working_profile"):
                if payload_key in latest_payload:
                    stage3_payload[payload_key] = latest_payload[payload_key]
            stage3_payload["stage_2_candidate_count"] = len(result.get("candidate_results", []))

        def build_stage_1_loop_context(decision: dict[str, Any], cycle_evidence: dict[str, Any]) -> dict[str, Any]:
            candidates = list(result.get("candidate_results", []) or [])
            ranked = sorted(candidates, key=lambda item: float(item.get("score", 0.0) or 0.0), reverse=True)
            return {
                "reason": decision.get("reason", "stage_2_plateaued"),
                "task_type": runtime_profile.get("task_type", ""),
                "best_candidate": ranked[0] if ranked else {},
                "worst_candidate": ranked[-1] if ranked else {},
                "best_score": keeper.score_or_zero(),
                "target_score": target_score,
                "score_gap": max(0.0, target_score - keeper.score_or_zero()),
                "repeated_non_improving_families": cycle_evidence.get("repeated_families", []),
                "feature_strategies_already_tried": cycle_evidence.get("feature_sources_trained", []),
                "stuck_signals": cycle_evidence.get("stuck_signals", []),
                "physics_math_result": result.get("branch_artifacts", {}).get("physics_math", {}),
                "candidate_results": candidates[-12:],
                "validation_concerns": [
                    signal
                    for signal in cycle_evidence.get("stuck_signals", [])
                    if signal in {
                        "candidate_scores_clustered_below_target",
                        "recent_best_improvement<0.005",
                        "zero_improvement_this_cycle",
                        "single_candidate_no_lift",
                        "all_candidates_below_60pct",
                    }
                ],
            }

        best_df = raw_df.copy()
        for cycle_index in range(max_stage_2_cycles):
            state["brain_v2_stage"] = "stage_2_modeling"
            state["stage_2_loop_count"] = int(state.get("stage_2_loop_count", 0) or 0) + 1
            cycle_number = int(state["stage_2_loop_count"])
            self.services.set_stage(run_id, "stage_2_modeling", active_agents=1)
            self.services.append_trace_event(run_id, run_dir, "stage_2_modeling_started", loop_count=cycle_number)
            candidate_limit = 8 if cycle_number == 1 else 6
            stage_2_batch = candidate_scheduler.next_batch(
                plan,
                history={
                    "already_trained_signatures": sorted(trained_signatures),
                    "contract_version": preparation.contract.get("version", 1),
                },
                budget={"candidate_limit": candidate_limit},
            )
            candidate_queue_payload = {
                "cycle": cycle_number,
                "contract_version": preparation.contract.get("version", 1),
                "queue": stage_2_batch.to_dict(),
                "traffic_policy": {
                    "micro_cycle_candidate_limit": candidate_limit,
                    "dedupe_key": "model_family + feature_source + hpo_space + contract_version",
                    "stage_3_candidates_locked_in_stage_2": True,
                },
            }
            candidate_queue_path = run_dir / "candidate_queue.json"
            stage_2_candidate_queue_report_path = run_dir / "stage_2_candidate_queue_report.json"
            candidate_signature_registry_path = run_dir / "candidate_signature_registry.json"
            self.services.save_json(candidate_queue_path, candidate_queue_payload)
            state.setdefault("stage_2_candidate_queue_reports", []).append(candidate_queue_payload)
            self.services.save_json(
                stage_2_candidate_queue_report_path,
                {"cycles": state.get("stage_2_candidate_queue_reports", [])},
            )
            self.services.save_json(candidate_signature_registry_path, candidate_scheduler.signature_registry(stage_2_batch))
            state["artifacts"]["candidate_queue_path"] = str(candidate_queue_path)
            state["artifacts"]["stage_2_candidate_queue_report_path"] = str(stage_2_candidate_queue_report_path)
            state["artifacts"]["candidate_signature_registry_path"] = str(candidate_signature_registry_path)
            state["candidate_queue_count"] = len(stage_2_batch.candidates)
            state["candidate_queue_remaining_estimate"] = stage_2_batch.remaining_estimate
            state["stage_2_cycle_number"] = cycle_number
            state["stage_2_cycle_status"] = "queued"
            flaml_report = flaml_adapter.report(
                run_dir=run_dir,
                time_budget_seconds=int(executor_policy.get("hpo_timeout_seconds", 0) or 0),
            )
            state["artifacts"]["flaml_stage2_report_path"] = str(run_dir / "flaml_stage2_report.json")
            evidence_store.record_event(
                "stage_2_candidate_queue_built",
                cycle=cycle_number,
                candidate_count=len(stage_2_batch.candidates),
                duplicate_count=len(stage_2_batch.skipped_duplicates),
                contract_version=preparation.contract.get("version", 1),
                flaml_report=flaml_report,
            )
            continue_decision = record_transition(
                "stage2_continue",
                from_stage="stage_2_modeling",
                to_stage="stage_2_modeling",
                evidence={
                    "evaluated_candidates": len(result.get("candidate_results", [])),
                    "remaining_candidate_estimate": len(stage_2_batch.candidates),
                    "best_score": keeper.score_or_zero(),
                    "target_score": target_score,
                },
                keeper_obj=keeper,
            )
            if not continue_decision.allowed and len(result.get("candidate_results", [])) >= 3:
                state["stage_2_cycle_status"] = "stopped_by_traffic_controller"
                state["stage_transition_reason"] = continue_decision.reason
                break
            executor_context = {
                "mode": "executor",
                "run_id": run_id,
                "run_dir": run_dir,
                "dataframe": raw_df,
                "target_col": target_col,
                "profile": runtime_profile,
                "target_score": target_score,
                "family_budget": family_budget,
                "cycle_index": cycle_number,
                "keeper": keeper,
                "hpo": hpo,
                "trainer": trainer,
                "hpo_trials": executor_policy["hpo_trials"],
                "hpo_timeout_seconds": executor_policy["hpo_timeout_seconds"],
                "min_model_families": executor_policy["min_model_families"],
                "skill_candidates": executor_policy["skill_candidates"],
                "enable_ensemble_promotion": executor_policy["enable_ensemble_promotion"],
                "search_enabled": search_enabled,
                "executor_profile": executor_profile,
                "disabled_branches": disabled_branches,
                "unsupported_modalities_detected": unsupported_modalities,
                "skill_usage": skill_usage_report,
                "kb_usage": kb_usage_report,
                "tool_decisions": tool_decision_records,
                "prepared_dataframe": raw_df,
                "prepared_data_contract": preparation.contract,
                "stage_1_contract_version": preparation.contract.get("version", 1),
                "allow_stage_3_advanced": False,
                "candidate_limit": candidate_limit,
                "evaluated_offset": len(result.get("candidate_results", [])),
                "already_trained_signatures": sorted(trained_signatures),
                "supervisor_controls_stage_transitions": True,
                "disable_advanced_recovery": True,
                "callbacks": {
                    "append_trace_event": self.services.append_trace_event,
                    "promote_best_result": self.services.promote_best_result,
                    "push_message": self.services.push_message,
                    "sync_run_fields": self.services.sync_run_fields,
                },
            }
            cycle_result = self.executor.execute_plan(plan, executor_context)
            any_promoted = any(c.get("accepted_by_keeper") for c in cycle_result.get("candidate_results", []) if isinstance(c, dict))
            if any_promoted:
                best_df = raw_df.copy()
            else:
                raw_df = best_df.copy()
            keeper = cycle_result["keeper"]
            state["stage_2_cycle_status"] = "collaborating"
            merge_cycle_result(cycle_result)
            trained_signatures = {str(item) for item in cycle_result.get("already_trained_signatures", sorted(trained_signatures)) or []}
            cycle_evidence = dict(cycle_result.get("cycle_evidence", {}) or {})
            for candidate in cycle_result.get("candidate_results", []) or []:
                evidence_store.record_event(
                    "candidate_evaluated",
                    cycle=cycle_number,
                    model_name=candidate.get("model_name", ""),
                    score=candidate.get("score", 0.0),
                    source=candidate.get("source", ""),
                    accepted_by_keeper=candidate.get("accepted_by_keeper", False),
                    candidate_signature=candidate.get("candidate_signature", ""),
                    stage_1_contract_version=preparation.contract.get("version", 1),
                )
            cycle_report = {
                "cycle": cycle_number,
                "decision_checkpoint": f"after_stage_2_cycle_{cycle_number}",
                "candidates_trained_this_cycle": cycle_evidence.get("candidates_trained_this_cycle", 0),
                "best_score_before": cycle_evidence.get("best_score_before", 0.0),
                "best_score_after": cycle_evidence.get("best_score_after", keeper.score_or_zero()),
                "score_delta": cycle_evidence.get("score_delta", 0.0),
                "repeated_families": cycle_evidence.get("repeated_families", []),
                "repeated_feature_sources": cycle_evidence.get("repeated_feature_sources", []),
                "plateau_stuck_signals": cycle_evidence.get("stuck_signals", []),
                "remaining_candidate_estimate": cycle_result.get("remaining_candidate_estimate", 0),
                "recommended_next_action": cycle_evidence.get("recommended_next_action", "ask_supervisor"),
            }
            stage_2_cycle_reports.append(cycle_report)
            evidence_store.record_event(
                "stage_2_cycle_completed",
                cycle=cycle_number,
                candidates_trained_this_cycle=cycle_report["candidates_trained_this_cycle"],
                best_score_before=cycle_report["best_score_before"],
                best_score_after=cycle_report["best_score_after"],
                score_delta=cycle_report["score_delta"],
                stuck_signals=cycle_report["plateau_stuck_signals"],
                recommended_next_action=cycle_report["recommended_next_action"],
            )
            cycle_report_path = run_dir / f"stage_2_cycle_{cycle_number}_report.json"
            self.services.save_json(cycle_report_path, cycle_report)
            state["artifacts"][f"stage_2_cycle_{cycle_number}_report_path"] = str(cycle_report_path)
            stage_2_cycle_report_path = run_dir / "stage_2_cycle_report.json"
            self.services.save_json(stage_2_cycle_report_path, {"cycles": stage_2_cycle_reports})
            state["artifacts"]["stage_2_cycle_report_path"] = str(stage_2_cycle_report_path)
            state["stage_2_cycle_reports"] = stage_2_cycle_reports

            # Mid-cycle multi-agent collaboration to make low-level data edits if we are below target
            if keeper.score_or_zero() < target_score:
                state["stage_2_cycle_status"] = "collaborating"
                self.services.push_message(run_id, "AdaptiveBranchingBrain", "Below target; initiating mid-cycle multi-agent data/modeling debate...")
                try:
                    best_model_info = {}
                    if keeper.has_model:
                        try:
                            from backend.brain.branch_executor import BranchExecutor
                            executor = BranchExecutor()
                            train_df, val_df = executor._split(raw_df, target_col, runtime_profile["task_type"], preparation.contract)
                            val_X = val_df.drop(columns=[target_col])
                            val_y = val_df[target_col]
                            
                            import numpy as np
                            if runtime_profile["task_type"] == "classification":
                                from sklearn.preprocessing import LabelEncoder
                                encoder = LabelEncoder()
                                encoder.fit(train_df[target_col].astype(str))
                                val_y = pd.Series(encoder.transform(val_y.astype(str)))
                            
                            y_pred = keeper.model_object.predict(val_X)
                            
                            if runtime_profile["task_type"] == "classification":
                                from sklearn.metrics import confusion_matrix, classification_report
                                cm = confusion_matrix(val_y, y_pred)
                                best_model_info["confusion_matrix"] = cm.tolist()
                                best_model_info["classification_report"] = classification_report(val_y, y_pred, output_dict=True)
                            else:
                                from sklearn.metrics import mean_squared_error, mean_absolute_error
                                mse = mean_squared_error(val_y, y_pred)
                                mae = mean_absolute_error(val_y, y_pred)
                                best_model_info["validation_metrics"] = {
                                    "mse": float(mse),
                                    "mae": float(mae),
                                }
                            
                            if hasattr(keeper.model_object, "named_steps") and "model" in keeper.model_object.named_steps:
                                model_estimator = keeper.model_object.named_steps["model"]
                            else:
                                model_estimator = keeper.model_object
                            importances = None
                            if hasattr(model_estimator, "feature_importances_"):
                                importances = model_estimator.feature_importances_
                            elif hasattr(model_estimator, "coef_"):
                                importances = np.abs(model_estimator.coef_).mean(axis=0) if model_estimator.coef_.ndim > 1 else np.abs(model_estimator.coef_)
                            
                            if importances is not None and len(importances) == len(keeper.feature_names):
                                best_model_info["top_feature_importances"] = sorted(
                                    zip(keeper.feature_names, [float(x) for x in importances]),
                                    key=lambda x: x[1],
                                    reverse=True
                                )[:15]
                        except Exception as ex_best:
                            logger.error("Failed to extract best model info for swarm: %s", ex_best)

                    swarm = BrainCollaborationSwarm(model_name=brain_model or get_default_reasoning_model())
                    collab_report = swarm.run_stage_2_collaboration(
                        cycle_report=cycle_report,
                        trained_models=result.get("candidate_results", []),
                        df=raw_df,
                        target_col=target_col,
                        best_model_info=best_model_info if best_model_info else None
                    )
                    collab_path = run_dir / f"stage_2_cycle_{cycle_number}_swarm_collaboration.json"
                    self.services.save_json(collab_path, collab_report)
                    state["artifacts"][f"stage_2_cycle_{cycle_number}_swarm_collaboration_path"] = str(collab_path)
                    
                    evidence_store.record_event(
                        "collaboration_swarm_completed",
                        cycle=cycle_number,
                        collab_report_path=str(collab_path)
                    )
                    
                    edits = collab_report.get("low_level_data_edits", [])
                    # Only allow non-destructive edits. scale_column is excluded
                    # because the preprocessor pipeline already handles all numeric
                    # scaling (StandardScaler/RobustScaler) — allowing the swarm to
                    # pre-scale creates double-scaled features that destroy signal.
                    safe_edits = [
                        e for e in edits
                        if e.get("action") in {"drop_column", "fill_missing"}
                    ]
                    skipped_edits = [e for e in edits if e not in safe_edits]
                    if skipped_edits:
                        logger.info(
                            "Collaboration Swarm: skipped %d scaling/encoding edits (preprocessor handles them): %s",
                            len(skipped_edits),
                            [e.get("action") for e in skipped_edits],
                        )
                    if safe_edits:
                        raw_df, applied_logs = apply_low_level_data_edits(raw_df, safe_edits, target_col)
                        for log_msg in applied_logs:
                            self.services.push_message(run_id, "SherlockAgent", f"[Collaboration Swarm] {log_msg}")
                        self.services.append_trace_event(
                            run_id,
                            run_dir,
                            "collaboration_data_edits_applied",
                            cycle=cycle_number,
                            applied_edits=applied_logs,
                            skipped_edits=[e.get("action") for e in skipped_edits],
                        )
                except Exception as e:
                    logger.error("Failed to run Stage 2 Swarm Collaboration: %s", e)

            state["stage_2_cycle_status"] = "completed"

            recovery_actions = list(result.get("recovery_actions", []))
            post_stage_2_decision = self._record_supervisor_decision(
                run_id,
                run_dir,
                state,
                {
                    "target_score": target_score,
                    "best_score": keeper.score_or_zero(),
                    "candidate_results": result.get("candidate_results", []),
                    "recovery_actions": recovery_actions,
                    "trained_count": len(result.get("candidate_results", [])),
                    "advanced_recovery_ran": bool(result.get("advanced_recovery_ran", False)),
                    "stage_1_loop_count": state["stage_1_loop_count"],
                    "stage_2_loop_count": state["stage_2_loop_count"],
                    "cycle_evidence": cycle_evidence,
                    "remaining_candidate_estimate": cycle_result.get("remaining_candidate_estimate", 0),
                },
                checkpoint=f"after_stage_2_cycle_{cycle_number}",
            )
            decision = str(post_stage_2_decision.get("decision", "continue_stage_2"))
            cycle_report["supervisor_decision"] = post_stage_2_decision
            self.services.save_json(stage_2_cycle_report_path, {"cycles": stage_2_cycle_reports})
            if decision == "stop_target_met":
                state["stage_transition_reason"] = str(post_stage_2_decision.get("reason", "target_met"))
                break
            if decision == "continue_stage_2" and int(cycle_result.get("remaining_candidate_estimate", 0) or 0) > 0:
                state["stage_transition_reason"] = str(post_stage_2_decision.get("reason", "continue_stage_2"))
                continue
            max_loops = int(os.environ.get("VIXANA_MAX_STAGE1_LOOPS", "3"))
            if decision == "loop_to_stage_1" and int(state.get("stage_1_loop_count", 0) or 0) < max_loops:
                loop_transition_decision = record_transition(
                    "stage2_to_stage1_loop",
                    from_stage="stage_2_modeling",
                    to_stage="stage_1_data_reasoning",
                    evidence={
                        "evaluated_candidates": len(result.get("candidate_results", [])),
                        "below_target": keeper.score_or_zero() < target_score,
                        "best_score": keeper.score_or_zero(),
                        "target_score": target_score,
                        "stage_2_stuck_evidence": bool(cycle_evidence.get("stuck_signals")),
                        "stuck_signals": cycle_evidence.get("stuck_signals", []),
                        "supervisor_decision": post_stage_2_decision,
                    },
                    keeper_obj=keeper,
                )
                if not loop_transition_decision.allowed:
                    state["stage_transition_reason"] = loop_transition_decision.reason
                    if int(cycle_result.get("remaining_candidate_estimate", 0) or 0) > 0:
                        continue
                    break
                state["stage_1_loop_count"] = int(state.get("stage_1_loop_count", 0) or 0) + 1
                state["brain_v2_stage"] = "stage_1_data_reasoning"
                state["stage_transition_reason"] = str(post_stage_2_decision.get("reason", "loop_to_stage_1"))
                loop_context = build_stage_1_loop_context(post_stage_2_decision, cycle_evidence)
                loop_context_path = run_dir / "stage_1_loop_context.json"
                self.services.save_json(loop_context_path, loop_context)
                state["artifacts"]["stage_1_loop_context_path"] = str(loop_context_path)
                self.services.set_stage(run_id, "stage_1_data_reasoning", active_agents=1)
                self.services.push_message(run_id, "GodSupervisor", "Returned to Stage 1 because modeling plateaued; enriching feature strategy with candidate evidence.")
                self.services.append_trace_event(
                    run_id,
                    run_dir,
                    "stage_loopback",
                    from_stage="stage_2_modeling",
                    to_stage="stage_1_data_reasoning",
                    reason=state["stage_transition_reason"],
                    stage_1_loop_count=state["stage_1_loop_count"],
                    loop_context_path=str(loop_context_path),
                )
                preparation = Stage1PreparationGate().run(
                    dataframe=stage1_source_df,
                    target_col=target_col,
                    profile=runtime_profile,
                    sherlock_deduction=sherlock_deduction,
                    run_dir=run_dir,
                    save_json=self.services.save_json,
                    append_trace_event=self.services.append_trace_event,
                    run_id=run_id,
                    debug=stage1_debug,
                    brain_model=brain_model or "",
                    loop_context=loop_context,
                    contract_version=int(state["stage_1_loop_count"]) + 1,
                )
                raw_df = preparation.dataframe
                runtime_profile = preparation.profile
                state["profile"] = runtime_profile
                state["prepared_data_contract"] = preparation.contract
                state["stage_1_preparation_status"] = "completed"
                state["stage_1_baseline_count"] = int(preparation.report.get("baseline_count", 0) or 0)
                state["stage_1_feature_family_count"] = int(preparation.report.get("feature_family_count", 0) or 0)
                state["stage_1_feature_ablation_count"] = int(preparation.report.get("feature_ablation_count", 0) or 0)
                state["stage_1_feature_engineering_status"] = str(preparation.report.get("feature_engineering_status", ""))
                state["stage_1_engineered_feature_count"] = int(preparation.report.get("engineered_feature_count", 0) or 0)
                state["stage_1_selected_feature_families"] = list(preparation.report.get("selected_feature_families", []) or [])
                state["stage_1_validation_strategy"] = str(preparation.report.get("validation_strategy", ""))
                state["artifacts"].update(preparation.artifact_paths)
                contract_result = contract_validator.validate(
                    raw_df,
                    {
                        "prepared_data_contract": preparation.contract,
                        "target_col": target_col,
                        "task_type": runtime_profile.get("task_type", ""),
                    },
                )
                contract_validation_path = run_dir / "prepared_data_contract_validation.json"
                self.services.save_json(contract_validation_path, contract_result.to_dict())
                state["prepared_data_contract_status"] = contract_result.to_dict()
                state["artifacts"]["prepared_data_contract_validation_path"] = str(contract_validation_path)
                self.services.append_trace_event(
                    run_id,
                    run_dir,
                    "prepared_data_contract_validated",
                    loopback=True,
                    **contract_result.to_dict(),
                )
                evidence_store.record_event(
                    "prepared_data_contract_validated",
                    loopback=True,
                    valid=contract_result.valid,
                    status=contract_result.status,
                    issues=contract_result.issues,
                    warnings=contract_result.warnings,
                    contract_version=preparation.contract.get("version", 1),
                )
                loop_prep_path = run_dir / "stage_1_loop_preparation_report.json"
                self.services.save_json(loop_prep_path, preparation.report)
                state["artifacts"]["stage_1_loop_preparation_report_path"] = str(loop_prep_path)
                universal_profile = self.profiler.profile(raw_df, target_col, metadata={"task_type": runtime_profile.get("task_type")})
                ranked_branches = self.data_router.rank(universal_profile)
                arc_decision = self.complexity_brain.select_arc(
                    universal_profile,
                    current_best=keeper.score_or_zero(),
                    target_score=target_score,
                    recent_scores=state.get("validation_score_history", []),
                    families_tried=state.get("families_tried", []),
                    risk_flags=universal_profile.get("risk_flags", []),
                    evaluated_finalists=int(state.get("evaluated_finalists", 0) or 0),
                )
                plan = self.branch_planner.create_plan(ranked_branches, arc_decision, universal_profile, memory_matches=memory_matches, skills_matched=skills_matched)
                plan["executable_hypotheses"] = executable_hypotheses_payload
                loop_branch_plan = {
                    "profile": universal_profile,
                    "runtime_profile": runtime_profile,
                    "ranked_branches": ranked_branches,
                    "arc_decision": arc_decision,
                    "branch_plan": plan,
                    "executable_hypotheses": executable_hypotheses_payload,
                    "stage_1_loop_context_path": str(loop_context_path),
                    "mode": "executor",
                }
                loop_branch_plan_path = run_dir / "stage_1_loop_branch_plan.json"
                self.services.save_json(loop_branch_plan_path, loop_branch_plan)
                state["artifacts"]["stage_1_loop_branch_plan_path"] = str(loop_branch_plan_path)
                self.services.append_trace_event(
                    run_id,
                    run_dir,
                    "stage_1_loop_preparation_completed",
                    contract_version=preparation.contract.get("version", 1),
                    loop_features_added=preparation.contract.get("loop_features_added", []),
                    branch_plan_path=str(loop_branch_plan_path),
                )
                loop_stage_2_start_decision = record_transition(
                    "stage1_to_stage2",
                    from_stage="stage_1_data_reasoning",
                    to_stage="stage_2_modeling",
                    evidence={
                        "prepared_data_contract_valid": bool(state.get("prepared_data_contract_status", {}).get("valid", False)),
                        "contract_status": state.get("prepared_data_contract_status", {}),
                        "stage_1_loop_count": state.get("stage_1_loop_count", 0),
                        "contract_version": preparation.contract.get("version", 1),
                        "loop_features_added": preparation.contract.get("loop_features_added", []),
                    },
                    keeper_obj=keeper,
                )
                if not loop_stage_2_start_decision.allowed:
                    state["stage_transition_reason"] = loop_stage_2_start_decision.reason
                    break
                continue
            break

        if not keeper.has_model:
            self.services.set_stage(run_id, "failed", active_agents=0)
            raise RuntimeError("Brain V2 executor did not produce a trained model.")

        recovery_actions = list(result.get("recovery_actions", []))
        kb_post_miss_usage_report: dict[str, Any] = {}
        if keeper.score_or_zero() < target_score:
            families_tried = sorted({str(item.get("model_name", "")) for item in result.get("trained_models", []) if item.get("model_name")})
            kb_post_miss_guidance = kb_runtime.query(
                {
                    "task_type": runtime_profile.get("task_type", "classification"),
                    "metric": "accuracy" if runtime_profile.get("task_type") == "classification" else "r2",
                    "dataset_profile": runtime_profile,
                    "n_rows": runtime_profile.get("n_rows", 0),
                    "n_cols": runtime_profile.get("n_cols", 0),
                    "modalities": universal_profile.get("modalities", []),
                    "risk_flags": universal_profile.get("risk_flags", []),
                    "target_score": target_score,
                    "best_score": keeper.score_or_zero(),
                    "score_gap": max(0.0, target_score - keeper.score_or_zero()),
                    "families_tried": families_tried,
                    "candidate_results": result.get("candidate_results", []),
                    "recovery_actions": recovery_actions,
                    "target_not_met": {
                        "target_score": target_score,
                        "best_score": keeper.score_or_zero(),
                        "score_gap": max(0.0, target_score - keeper.score_or_zero()),
                    },
                    "branch_context": {"ranked_branches": ranked_branches, "disabled_branches": disabled_branches},
                    "available_libraries": kb_runtime.available_libraries(),
                },
                "after_target_miss",
            )
            kb_post_miss_usage_report = self._kb_usage_report(kb_post_miss_guidance, checkpoint="after_target_miss", audit_report=kb_audit_report)
            kb_post_miss_path = run_dir / "kb_post_miss_guidance.json"
            kb_post_miss_usage_path = run_dir / "kb_post_miss_usage_report.json"
            self.services.save_json(kb_post_miss_path, kb_post_miss_guidance)
            self.services.save_json(kb_post_miss_usage_path, kb_post_miss_usage_report)
            state["artifacts"]["kb_post_miss_guidance_path"] = str(kb_post_miss_path)
            state["artifacts"]["kb_post_miss_usage_report_path"] = str(kb_post_miss_usage_path)
            self.services.append_trace_event(
                run_id,
                run_dir,
                "kb_post_miss_query",
                best_score=keeper.score_or_zero(),
                target_score=target_score,
                score_gap=max(0.0, target_score - keeper.score_or_zero()),
                families_tried=families_tried,
                matched_count=kb_post_miss_usage_report.get("matched_count", 0),
            )
            if state.get("brain_v2_stage") == "stage_1_data_reasoning":
                self._record_supervisor_decision(
                    run_id,
                    run_dir,
                    state,
                    {
                        "target_score": target_score,
                        "best_score": keeper.score_or_zero(),
                        "candidate_results": result.get("candidate_results", []),
                        "recovery_actions": recovery_actions,
                        "trained_count": len(result.get("candidate_results", [])),
                        "stage_1_loop_count": state["stage_1_loop_count"],
                        "stage_2_loop_count": state["stage_2_loop_count"],
                    },
                    checkpoint="after_stage_1_loop",
                )
        search_query_plan: dict[str, Any] = {}
        search_synthesis: dict[str, Any] = {}
        search_hypotheses_payload: list[dict[str, Any]] = []
        research_status = {
            "enabled": _env_bool("VIXANA_STAGE3_SEARCH_ENABLED", search_enabled),
            "status": "not_needed",
            "reason": "target_met_or_stage_3_not_triggered",
        }
        stage3_enabled = _env_bool("VIXANA_STAGE3_ENABLED", True)
        stage_3_evaluated_candidates = len(result.get("candidate_results", []))
        stage_3_family_count = int(post_stage_2_decision.get("family_count", 0) or len({item.get("model_name", "") for item in result.get("candidate_results", []) if item.get("model_name")}))
        raw_stage_3_stuck_signals = list(post_stage_2_decision.get("cycle_stuck_signals", []) or [])
        strong_stage_3_signal_names = {
            "recent_best_improvement<0.005",
            "candidate_scores_clustered_below_target",
            "duplicate_candidates_skipped",
            "no_remaining_candidate_lift",
            "zero_improvement_this_cycle",
            "single_candidate_no_lift",
            "all_candidates_below_60pct",
        }
        stage_3_stuck_signals = [
            signal
            for signal in raw_stage_3_stuck_signals
            if str(signal) in strong_stage_3_signal_names
        ]
        if post_stage_2_decision.get("plateau"):
            stage_3_stuck_signals.append("plateau")
        if post_stage_2_decision.get("clustered_below_target"):
            stage_3_stuck_signals.append("clustered_below_target")
        if int(post_stage_2_decision.get("remaining_candidate_estimate", 0) or 0) <= 0 and post_stage_2_decision.get("best_score", 0.0) < target_score:
            stage_3_stuck_signals.append("no_remaining_candidate_lift")
        # Ablation is evidence, not a hard gate — datasets may skip it
        ablation_completed = bool(state.get("prepared_data_contract", {}).get("feature_ablation_completed"))
        # Lowered diversity threshold: 2 families or any loopback qualifies
        stage_3_loop_or_diversity_ready = bool(
            int(state.get("stage_1_loop_count", 0) or 0) >= 1
            or stage_3_family_count >= 2
        )
        # Strong stuck signals can bypass loopback/diversity requirements
        strong_stuck_count = len(stage_3_stuck_signals)
        strong_stuck_override = strong_stuck_count >= 2
        supervisor_recommends = post_stage_2_decision.get("decision") == "enter_stage_3"
        stage_3_gate_passed = bool(
            stage3_enabled
            and stage_3_evaluated_candidates >= 3
            and keeper.score_or_zero() < target_score
            and bool(stage_3_stuck_signals)
            and (stage_3_loop_or_diversity_ready or strong_stuck_override)
            and (supervisor_recommends or strong_stuck_override)
        )
        stage_3_locked_reason = ""
        if not stage_3_gate_passed:
            if not stage3_enabled:
                stage_3_locked_reason = "VIXANA_STAGE3_ENABLED is false"
            elif stage_3_evaluated_candidates < 3:
                stage_3_locked_reason = "fewer_than_three_evaluated_candidates"
            elif keeper.score_or_zero() >= target_score:
                stage_3_locked_reason = "target_met"
            elif not stage_3_stuck_signals:
                stage_3_locked_reason = "no_plateau_or_stuck_evidence"
            elif not stage_3_loop_or_diversity_ready and not strong_stuck_override:
                stage_3_locked_reason = "stage_1_loop_or_diversity_required_before_stage_3"
            elif not supervisor_recommends and not strong_stuck_override:
                stage_3_locked_reason = f"supervisor_decision_{post_stage_2_decision.get('decision', 'unknown')}"
            else:
                stage_3_locked_reason = "gate_not_passed"
        stage_3_gate_report = {
            "gate_checked": True,
            "gate_passed": stage_3_gate_passed,
            "locked_reason": stage_3_locked_reason,
            "transition_reason": post_stage_2_decision.get("reason", ""),
            "evidence": {
                "evaluated_candidates": stage_3_evaluated_candidates,
                "best_score": keeper.score_or_zero(),
                "target_score": target_score,
                "below_target": keeper.score_or_zero() < target_score,
                "stage_1_feature_ablation_completed": bool(state.get("prepared_data_contract", {}).get("feature_ablation_completed")),
                "stage_1_loop_count": state.get("stage_1_loop_count", 0),
                "stage_2_loop_count": state.get("stage_2_loop_count", 0),
                "family_count": stage_3_family_count,
                "family_diversity_ready": stage_3_family_count >= 3,
                "raw_stuck_signals": raw_stage_3_stuck_signals,
                "stuck_signals": stage_3_stuck_signals,
                "supervisor_decision": post_stage_2_decision,
            },
        }
        stage_3_transition_decision = record_transition(
            "stage2_to_stage3",
            from_stage="stage_2_modeling",
            to_stage="stage_3_advanced_lab",
            evidence={
                "evaluated_candidates": stage_3_evaluated_candidates,
                "below_target": keeper.score_or_zero() < target_score,
                "best_score": keeper.score_or_zero(),
                "target_score": target_score,
                "stage_1_feature_ablation_completed": bool(state.get("prepared_data_contract", {}).get("feature_ablation_completed")),
                "stage_2_stuck_evidence": bool(stage_3_stuck_signals),
                "strong_stage_2_stuck_evidence": bool(stage_3_stuck_signals),
                "family_diversity_ready": stage_3_family_count >= 3,
                "stuck_signals": stage_3_stuck_signals,
                "loopback_or_family_diversity": stage_3_loop_or_diversity_ready,
                "supervisor_recommends_stage3": post_stage_2_decision.get("decision") == "enter_stage_3",
                "supervisor_decision": post_stage_2_decision,
            },
            keeper_obj=keeper,
        )
        if not stage_3_transition_decision.allowed:
            stage_3_gate_passed = False
            stage_3_locked_reason = (
                stage_3_locked_reason
                or f"traffic_controller_blocked: {stage_3_transition_decision.reason}"
            )
            stage_3_gate_report["gate_passed"] = False
            stage_3_gate_report["locked_reason"] = stage_3_locked_reason
        stage_3_gate_report["traffic_decision"] = stage_3_transition_decision.to_dict()
        stage_3_gate_report_path = run_dir / "stage_3_gate_report.json"
        self.services.save_json(stage_3_gate_report_path, stage_3_gate_report)
        state["artifacts"]["stage_3_gate_report_path"] = str(stage_3_gate_report_path)
        state["stage_3_gate_passed"] = stage_3_gate_passed
        state["stage_3_locked_reason"] = stage_3_locked_reason
        self.services.append_trace_event(run_id, run_dir, "stage_3_gate_checked", **stage_3_gate_report)
        self._record_context_loop_governance(
            run_id,
            run_dir,
            state,
            checkpoint="before_stage_3_decision",
            context={
                "run_id": run_id,
                "stage": "stage_2_modeling",
                "role": "god_supervisor",
                "requested_action": "enter_stage_3" if stage_3_gate_passed else "continue_stage_2",
                "run_specification_validation": bool(stage_3_gate_passed),
                "objective": "Review Stage 3 gate and loop evidence before advanced lab decision.",
                "fragments": [
                    {
                        "fragment_id": "stage_3_gate_report",
                        "fragment_type": "artifact",
                        "content_summary": "Stage 3 gate report contains candidate count, stuck evidence, feature ablation status, and supervisor decision.",
                        "source_artifact": str(stage_3_gate_report_path),
                        "source_tool": "PipelineSupervisor",
                        "source_stage": "stage_2_modeling",
                        "trust_level": "tool_artifact",
                        "visibility_scope": "cross_stage",
                        "privacy_level": "safe_artifact_reference",
                        "freshness_status": "recent",
                    }
                ],
                "best_model_keeper_summary": {
                    "target_met": keeper.score_or_zero() >= target_score,
                    "candidate_count": len(result.get("candidate_results", [])),
                    "best_model_name": keeper.model_name,
                    "best_score": keeper.score_or_zero(),
                },
                "stage_3_gate_passed": stage_3_gate_passed,
                "remaining_action_summary": {"safe_high_value_actions": ["enter_stage_3" if stage_3_gate_passed else "continue_stage_2"]},
                "include_capability_catalog": False,
            },
        )
        stage3_should_run = stage_3_gate_passed
        if stage3_should_run:
            state["brain_v2_stage"] = "stage_3_advanced_lab"
            state["stage_3_triggered"] = True
            state["stage_transition_reason"] = str(result.get("stage_3_plan", {}).get("reason") or post_stage_2_decision.get("reason") or "stage_3_triggered_after_stage_2_evidence")
            self.services.set_stage(run_id, "stage_3_advanced_lab", active_agents=1)
            self.services.append_trace_event(
                run_id,
                run_dir,
                "stage_3_advanced_lab_handoff",
                reason=state["stage_transition_reason"],
                best_score=keeper.score_or_zero(),
                target_score=target_score,
            )

            def stage3_search_fn():
                return self._run_executor_search(
                    run_id=run_id,
                    run_dir=run_dir,
                    profile=runtime_profile,
                    universal_profile=universal_profile,
                    target_col=target_col,
                )

            stage3_context = {
                "execute": True,
                "plan": result.get("stage_3_plan", {}),
                "executor": self.executor,
                "supervisor": self.pipeline_supervisor,
                "run_id": run_id,
                "run_dir": run_dir,
                "dataframe": raw_df,
                "target_col": target_col,
                "profile": runtime_profile,
                "target_score": target_score,
                "keeper": keeper,
                "executor_context": {**executor_context, "keeper": keeper},
                "stage2_payload": result.get("_stage3_payload", {}),
                "stage2_results": result.get("candidate_results", []),
                "stage2_trained_models": result.get("trained_models", []),
                "callbacks": executor_context["callbacks"],
                "enable_ensemble_promotion": executor_policy["enable_ensemble_promotion"],
                "search_fn": stage3_search_fn,
                "executor_profile": executor_profile,
                "stage_1_loop_count": state["stage_1_loop_count"],
                "stage_2_loop_count": state["stage_2_loop_count"],
                "skills_dir": self.services.skills_dir,
                "kb_base_dir": self.services.skills_dir.parent / "knowledge_base",
                "skills_matched": skills_matched,
                "kb_guidance": kb_guidance,
                "kb_usage": kb_usage_report,
                "disabled_branches": disabled_branches,
            }
            stage3 = Stage3AdvancedLab()
            brain_state = stage3.run(brain_state, stage3_context)
            stage3_result = dict(brain_state.status.get("stage_3_result", {}) or {})
            for key in ("candidate_results", "trained_models", "validation_metrics", "skipped_branches", "recovery_actions"):
                result.setdefault(key, [])
                result[key].extend(stage3_result.get(key, []))
            result.setdefault("tool_decisions", [])
            result["tool_decisions"].extend(stage3_result.get("tool_decisions", []))
            result.setdefault("branch_artifacts", {})
            result["branch_artifacts"].update(stage3_result.get("branch_artifacts", {}) or {})
            result["keeper"] = stage3_result.get("keeper", keeper)
            keeper = result["keeper"]
            result["best_model_name"] = keeper.model_name
            result["best_score"] = keeper.score_or_zero()
            result["advanced_recovery_ran"] = True
            result["target_met_after_recovery"] = keeper.score_or_zero() >= target_score
            result["search_retry_result"] = stage3_result.get("search_retry_result", {})
            result["stage_3_result"] = stage3_result
            result["stage_3_adapter_status"] = stage3_result.get("adapter_status", {})
            result["stage_3_advanced_candidate_count"] = stage3_result.get("advanced_candidate_count", 0)
            result["stage_3_promoted_count"] = stage3_result.get("advanced_promoted_count", 0)
            result["stage_3_rejected_count"] = stage3_result.get("advanced_rejected_count", 0)
            research_status = stage3_result.get("research_status", research_status)
            search_query_plan = stage3_result.get("search_query_plan", {})
            search_synthesis = stage3_result.get("search_synthesis", {})
            recovery_actions = list(result.get("recovery_actions", []))
            state["artifacts"]["stage_3_advanced_lab_plan_path"] = stage3_result.get("stage_3_plan_path", "")
            state["artifacts"]["stage_3_advanced_lab_result_path"] = stage3_result.get("stage_3_result_path", "")
            state["artifacts"]["stage_3_neural_portfolio_path"] = stage3_result.get("stage_3_neural_portfolio_path", "")
            state["artifacts"]["stage_3_adapter_status_path"] = stage3_result.get("stage_3_adapter_status_path", "")
            state["artifacts"]["stage_3_search_audit_path"] = stage3_result.get("stage_3_search_audit_path", "")
            state["artifacts"]["stage_3_prompt_package_path"] = stage3_result.get("stage_3_prompt_package_path", "")
            state["artifacts"]["stage_3_kb_guidance_path"] = stage3_result.get("stage_3_kb_guidance_path", "")
            state["artifacts"]["stage_3_tool_decisions_path"] = stage3_result.get("stage_3_tool_decisions_path", "")
            state["artifacts"]["stage_3_model_family_board_path"] = stage3_result.get("stage_3_model_family_board_path", "")
            state["artifacts"]["stage_3_executable_hypotheses_path"] = stage3_result.get("stage_3_executable_hypotheses_path", "")
            if stage3_result.get("search_executable_hypotheses_path"):
                state["artifacts"]["search_executable_hypotheses_path"] = stage3_result.get("search_executable_hypotheses_path", "")
            result["recovery_actions"] = recovery_actions
        elif keeper.score_or_zero() < target_score and search_enabled:
            research_status, search_query_plan, search_synthesis = self._run_executor_search(
                run_id=run_id,
                run_dir=run_dir,
                profile=runtime_profile,
                universal_profile=universal_profile,
                target_col=target_col,
            )
            research_status = {
                **research_status,
                "advisory_only": True,
                "reason": research_status.get("reason", "Search completed while Stage 3 remained gated."),
                "stage_3_gate_passed": bool(state.get("stage_3_gate_passed", False)),
            }
            recovery_actions = self._replace_research_action(recovery_actions, research_status)
            result["recovery_actions"] = recovery_actions
            search_limit = 4 if executor_profile in {"aggressive", "debug"} else 2
            search_hypotheses = HypothesisFactory().from_search(search_synthesis, profile=runtime_profile, limit=search_limit)
            search_hypotheses_payload = [hypothesis.to_dict() for hypothesis in search_hypotheses]
            search_hypotheses_path = run_dir / "search_executable_hypotheses.json"
            self.services.save_json(
                search_hypotheses_path,
                {
                    "checkpoint": "after_search_target_miss",
                    "hypothesis_count": len(search_hypotheses_payload),
                    "hypotheses": search_hypotheses_payload,
                    "stage_3_gate_passed": bool(state.get("stage_3_gate_passed", False)),
                    "keeper_authority": "BestModelKeeper",
                },
            )
            state["artifacts"]["search_executable_hypotheses_path"] = str(search_hypotheses_path)
            if search_hypotheses_payload:
                retry_context = {
                    **executor_context,
                    "keeper": keeper,
                    "prepared_dataframe": raw_df,
                    "profile": runtime_profile,
                    "prepared_data_contract": preparation.contract,
                    "stage_1_contract_version": preparation.contract.get("version", 1),
                    "candidate_limit": len(search_hypotheses_payload),
                    "evaluated_offset": len(result.get("candidate_results", [])),
                    "already_trained_signatures": sorted(trained_signatures),
                    "supervisor_controls_stage_transitions": True,
                    "disable_advanced_recovery": True,
                }
                retry_result = self.executor.execute_plan({"steps": [], "executable_hypotheses": search_hypotheses_payload}, retry_context)
                keeper = retry_result.get("keeper", keeper)
                merge_cycle_result(retry_result)
                trained_signatures = {str(item) for item in retry_result.get("already_trained_signatures", sorted(trained_signatures)) or []}
                result["search_retry_result"] = {
                    "trained_count": len(retry_result.get("candidate_results", [])),
                    "candidate_results": retry_result.get("candidate_results", []),
                    "best_score_after": keeper.score_or_zero(),
                }
                self.services.append_trace_event(
                    run_id,
                    run_dir,
                    "search_retry_hypotheses_trained",
                    trained_count=len(retry_result.get("candidate_results", [])),
                    hypothesis_count=len(search_hypotheses_payload),
                    best_score=keeper.score_or_zero(),
                )
            self.services.append_trace_event(
                run_id,
                run_dir,
                "stage_3_locked_search_advisory_recorded",
                status=research_status.get("status", ""),
                gate_passed=bool(state.get("stage_3_gate_passed", False)),
            )
        elif keeper.score_or_zero() < target_score and not stage3_enabled:
            research_status = {"enabled": False, "status": "disabled", "reason": "VIXANA_STAGE3_ENABLED is false"}

        final_supervisor_decision = self._record_supervisor_decision(
            run_id,
            run_dir,
            state,
            {
                "target_score": target_score,
                "best_score": keeper.score_or_zero(),
                "candidate_results": result.get("candidate_results", []),
                "recovery_actions": recovery_actions,
                "trained_count": len(result.get("candidate_results", [])),
                "advanced_recovery_ran": bool(result.get("advanced_recovery_ran", False)),
                "stage_1_loop_count": state["stage_1_loop_count"],
                "stage_2_loop_count": state["stage_2_loop_count"],
            },
            checkpoint="final",
        )
        if final_supervisor_decision.get("decision") == "enter_stage_3" and bool(state.get("stage_3_gate_passed", False)):
            state["stage_3_triggered"] = True
        self._record_context_loop_governance(
            run_id,
            run_dir,
            state,
            checkpoint="before_final_export",
            context={
                "run_id": run_id,
                "stage": "evaluation",
                "role": "evaluator",
                "requested_action": "final_export",
                "run_specification_validation": True,
                "objective": "Review final keeper/export context before report and packaging.",
                "fragments": [
                    {
                        "fragment_id": "keeper_final_summary",
                        "fragment_type": "keeper_state",
                        "content_summary": "BestModelKeeper selected final model for export path.",
                        "source_artifact": "best_model_keeper_state",
                        "source_tool": "BestModelKeeper",
                        "source_stage": "evaluation",
                        "trust_level": "best_model_keeper",
                        "visibility_scope": "evaluation_to_export",
                        "privacy_level": "safe_aggregate",
                        "freshness_status": "recent",
                    }
                ],
                "best_model_keeper_summary": {
                    "target_met": keeper.score_or_zero() >= target_score,
                    "candidate_count": len(result.get("candidate_results", [])),
                    "best_model_name": keeper.model_name,
                    "best_score": keeper.score_or_zero(),
                },
                "remaining_action_summary": {"safe_high_value_actions": ["export_keeper_model"]},
                "include_capability_catalog": False,
            },
        )

        result["executable_hypothesis_count"] = len(executable_hypotheses_payload) + len(search_hypotheses_payload)
        result["executable_hypotheses_trained"] = len([item for item in result.get("candidate_results", []) if item.get("executable_hypothesis_id")])
        result["executable_hypotheses_skipped"] = len([item for item in result.get("skipped_branches", []) if item.get("executable_hypothesis_id")])
        brain_state.stage_1_loop_count = int(state.get("stage_1_loop_count", 0) or 0)
        brain_state.stage_2_loop_count = int(state.get("stage_2_loop_count", 0) or 0)
        brain_state.stage_3_triggered = bool(state.get("stage_3_triggered", False))
        brain_state.stage_transition_reason = str(state.get("stage_transition_reason", ""))
        brain_state.god_supervisor_decision = dict(state.get("god_supervisor_decision", {}) or {})
        brain_state.candidate_results = list(result.get("candidate_results", []))
        brain_state.keeper = {
            "has_model": keeper.has_model,
            "model_name": keeper.model_name,
            "score": keeper.score_or_zero(),
            "model_path": "",
            "source": keeper.source,
            "hypothesis_id": keeper.hypothesis_id,
            "feature_names": keeper.feature_names,
        }
        stage_b_pre_export = Stage2ModelingReasoner()
        brain_state = stage_b_pre_export.run(brain_state)
        candidate_queue_path = run_dir / "candidate_queue.json"
        self.services.save_json(candidate_queue_path, {"candidates": brain_state.candidate_queue})
        state["artifacts"]["candidate_queue_path"] = str(candidate_queue_path)
        brain_state.artifacts = dict(state["artifacts"])
        brain_state.checkpoint("stage_2_modeling")
        state["artifacts"]["brain_state_checkpoint_path"] = brain_state.artifacts.get("brain_state_checkpoint_path", "")
        state["candidate_queue_count"] = brain_state.status.get("candidate_queue_count", len(brain_state.candidate_queue))
        self.services.append_trace_event(
            run_id,
            run_dir,
            "stage_2_modeling_completed",
            candidate_count=len(brain_state.candidate_results),
            candidate_queue_count=state["candidate_queue_count"],
            best_model_name=keeper.model_name,
            best_score=keeper.score_or_zero(),
        )
        stage_3 = Stage3AdvancedLab()
        brain_state.status["recovery_actions"] = list(recovery_actions)
        brain_state = stage_3.run(brain_state)
        brain_state.checkpoint("stage_3_advanced_lab")
        stage_3_path = run_dir / "stage_3_advanced_lab.json"
        self.services.save_json(stage_3_path, stage_3.artifact(brain_state))
        state["artifacts"]["stage_3_advanced_lab_path"] = str(stage_3_path)
        state["stage_3_status"] = brain_state.status.get("stage_3_status", "locked")
        state["stage_3_advanced_lab_status"] = brain_state.status.get("stage_3_advanced_lab_status", "locked")
        self.services.append_trace_event(
            run_id,
            run_dir,
            "stage_3_advanced_lab_recorded",
            status=state["stage_3_advanced_lab_status"],
            triggered=brain_state.stage_3_triggered,
            reason=brain_state.stage_transition_reason,
        )
        reporter = ComparisonReporter()
        model_comparison = reporter.build_model_comparison(
            result.get("candidate_results", []),
            keeper.model_name or "",
            keeper.score_or_zero(),
        )
        result["model_comparison"] = model_comparison
        tool_decisions_report = reporter.build_tool_decisions(
            executor_profile=executor_profile,
            tool_decisions=list(result.get("tool_decisions", [])),
            recovery_actions=recovery_actions,
            disabled_branches=disabled_branches,
            skill_usage=skill_usage_report,
            kb_usage=kb_usage_report,
        )
        model_comparison_path = run_dir / "brain_v2_model_comparison.json"
        canonical_model_comparison_path = run_dir / "model_comparison.json"
        brain_v2_tool_decisions_path = run_dir / "brain_v2_tool_decisions.json"
        self.services.save_json(model_comparison_path, model_comparison)
        self.services.save_json(canonical_model_comparison_path, model_comparison)
        self.services.save_json(brain_v2_tool_decisions_path, tool_decisions_report)
        state["artifacts"]["brain_v2_model_comparison_path"] = str(model_comparison_path)
        state["artifacts"]["model_comparison_path"] = str(canonical_model_comparison_path)
        state["artifacts"]["brain_v2_tool_decisions_path"] = str(brain_v2_tool_decisions_path)

        json_result = {key: value for key, value in result.items() if key not in {"keeper", "_stage3_payload"}}
        branch_results_path = run_dir / "brain_v2_branch_results.json"
        executor_result_path = run_dir / "brain_v2_executor_result.json"
        self.services.save_json(branch_results_path, json_result)
        self.services.save_json(executor_result_path, json_result)
        state["artifacts"]["brain_v2_branch_results_path"] = str(branch_results_path)
        state["artifacts"]["brain_v2_executor_result_path"] = str(executor_result_path)
        optional_adapter_status = self._optional_adapter_status()
        optional_adapter_status_path = run_dir / "optional_adapter_status.json"
        self.services.save_json(optional_adapter_status_path, optional_adapter_status)
        state["artifacts"]["optional_adapter_status_path"] = str(optional_adapter_status_path)
        if search_query_plan:
            state["search_query_plan"] = search_query_plan
            state["search_recommendations"] = search_synthesis.get("best_external_leads", [])
            self.services.save_json(run_dir / "search_query_plan.json", search_query_plan)
            self.services.save_json(run_dir / "search_recommendations.json", search_synthesis)
            state["artifacts"]["search_query_plan_path"] = str(run_dir / "search_query_plan.json")
            state["artifacts"]["search_recommendations_path"] = str(run_dir / "search_recommendations.json")
        target_summary: dict[str, Any] = {}
        if result.get("advanced_recovery_ran") or keeper.score_or_zero() < target_score:
            target_met = keeper.score_or_zero() >= target_score
            diagnosis = self._recovery_diagnosis(recovery_actions, target_met=target_met, search_status=research_status)
            target_summary = {
                "state": "target_met_after_recovery" if target_met else "target_not_met",
                "target_score": target_score,
                "best_score": keeper.score_or_zero(),
                "best_model_name": keeper.model_name,
                "diagnosis": diagnosis,
                "recovery_actions": recovery_actions,
                "research_status": research_status,
                "artifact_paths": {
                    "executor_result_path": str(executor_result_path),
                    "branch_results_path": str(branch_results_path),
                    "search_query_plan_path": state["artifacts"].get("search_query_plan_path", ""),
                    "search_recommendations_path": state["artifacts"].get("search_recommendations_path", ""),
                    "kb_post_miss_guidance_path": state["artifacts"].get("kb_post_miss_guidance_path", ""),
                    "search_executable_hypotheses_path": state["artifacts"].get("search_executable_hypotheses_path", ""),
                },
            }
            recovery_report = {
                **target_summary,
                "target_score": target_score,
                "best_score": keeper.score_or_zero(),
                "best_model_name": keeper.model_name,
                "target_met": target_met,
                "advanced_recovery_actions": recovery_actions,
                "summary": (
                    f"Target {target_score:.1%} {'was met after recovery' if target_met else 'was not met'}. "
                    "Brain V2 recorded physics/math, protected neural fallback, ensemble, and research decisions. "
                    f"Best validated model is {keeper.model_name} at {keeper.score_or_zero():.4f}."
                ),
            }
            recovery_report_path = run_dir / "brain_v2_recovery_report.json"
            self.services.save_json(recovery_report_path, recovery_report)
            state["artifacts"]["brain_v2_recovery_report_path"] = str(recovery_report_path)
            target_summary["artifact_paths"]["recovery_report_path"] = str(recovery_report_path)
            state["target_not_met_summary"] = target_summary

        export_transition = "stage3_to_export" if bool(state.get("stage_3_triggered", False)) else "stage2_to_export"
        export_decision = record_transition(
            export_transition,
            from_stage=str(state.get("brain_v2_stage", "evaluation")),
            to_stage="export",
            evidence={
                "keeper_has_model": keeper.has_model,
                "best_model_name": keeper.model_name,
                "best_score": keeper.score_or_zero(),
                "target_score": target_score,
                "stage_3_triggered": bool(state.get("stage_3_triggered", False)),
            },
            keeper_obj=keeper,
        )
        if not export_decision.allowed:
            state["stop_reason"] = "export_blocked_by_traffic_controller"
            self.services.set_stage(run_id, "failed", active_agents=0)
            raise RuntimeError(export_decision.reason)

        metrics = self._evaluate_best(keeper, runtime_profile, raw_df, target_col, run_dir)
        state["metrics"] = metrics
        self.services.save_json(run_dir / "validation_metrics.json", metrics)
        pipeline_config = {
            "preprocessor": "auto_pipeline",
            "model": keeper.model_name,
            "best_params": keeper.params,
            "score": keeper.score_or_zero(),
            "reason": "Brain V2 executor selected the all-time best validated candidate.",
            "source": keeper.source,
            "hypothesis_id": keeper.hypothesis_id,
        }
        self.services.save_json(run_dir / "pipeline_config.json", pipeline_config)

        model_path = run_dir / "model.joblib"
        joblib.dump(keeper.model_object, model_path)
        keeper.model_path = str(model_path)
        state["artifacts"]["model_path"] = str(model_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "final_export_from_keeper",
            model_name=keeper.model_name,
            score=keeper.score_or_zero(),
            model_path=str(model_path),
            keeper_has_model=True,
        )
        evidence_store.record_event(
            "final_export_from_keeper",
            model_name=keeper.model_name,
            score=keeper.score_or_zero(),
            source=keeper.source,
            keeper_has_model=True,
            model_path=str(model_path),
        )
        brain_state.candidate_results = list(result.get("candidate_results", []))
        brain_state.keeper = {
            "has_model": keeper.has_model,
            "model_name": keeper.model_name,
            "score": keeper.score_or_zero(),
            "model_path": str(model_path),
            "source": keeper.source,
            "hypothesis_id": keeper.hypothesis_id,
            "feature_names": keeper.feature_names,
        }
        brain_state.artifacts = dict(state["artifacts"])
        stage_b = Stage2ModelingReasoner()
        brain_state = stage_b.run(brain_state)
        brain_state.checkpoint("stage_2_modeling_final_export")
        stage_b_path = run_dir / "stage_b_modeling_reasoning.json"
        self.services.save_json(stage_b_path, stage_b.artifact(brain_state))
        state["artifacts"]["stage_b_modeling_reasoning_path"] = str(stage_b_path)
        state.setdefault("brain_v2_artifacts", {}).update(
            {
                "stage_a_data_reasoning_path": str(stage_a_path),
                "stage_b_modeling_reasoning_path": str(stage_b_path),
                "stage_3_advanced_lab_path": str(stage_3_path),
                "stage_1_feature_engineering_report_path": state["artifacts"].get("stage_1_feature_engineering_report_path", ""),
                "stage_1_engineered_train_features_path": state["artifacts"].get("stage_1_engineered_train_features_path", ""),
                "stage_1_engineered_val_features_path": state["artifacts"].get("stage_1_engineered_val_features_path", ""),
                "stage_1_loop_context_path": state["artifacts"].get("stage_1_loop_context_path", ""),
                "stage_1_loop_preparation_report_path": state["artifacts"].get("stage_1_loop_preparation_report_path", ""),
                "stage_1_loop_branch_plan_path": state["artifacts"].get("stage_1_loop_branch_plan_path", ""),
                "stage_2_cycle_report_path": state["artifacts"].get("stage_2_cycle_report_path", ""),
                "prepared_data_contract_validation_path": state["artifacts"].get("prepared_data_contract_validation_path", ""),
                "stage_3_gate_report_path": state["artifacts"].get("stage_3_gate_report_path", ""),
                "stage_3_advanced_lab_plan_path": state["artifacts"].get("stage_3_advanced_lab_plan_path", ""),
                "stage_3_advanced_lab_result_path": state["artifacts"].get("stage_3_advanced_lab_result_path", ""),
                "stage_3_neural_portfolio_path": state["artifacts"].get("stage_3_neural_portfolio_path", ""),
                "stage_3_adapter_status_path": state["artifacts"].get("stage_3_adapter_status_path", ""),
                "stage_3_search_audit_path": state["artifacts"].get("stage_3_search_audit_path", ""),
                "stage_3_prompt_package_path": state["artifacts"].get("stage_3_prompt_package_path", ""),
                "stage_3_kb_guidance_path": state["artifacts"].get("stage_3_kb_guidance_path", ""),
                "stage_3_tool_decisions_path": state["artifacts"].get("stage_3_tool_decisions_path", ""),
                "stage_3_model_family_board_path": state["artifacts"].get("stage_3_model_family_board_path", ""),
                "stage_3_executable_hypotheses_path": state["artifacts"].get("stage_3_executable_hypotheses_path", ""),
                "canonical_model_comparison_path": str(canonical_model_comparison_path),
                "canonical_tool_decisions_path": str(tool_decisions_path),
                "tool_results_path": str(tool_results_path),
                "executable_hypotheses_path": str(executable_hypotheses_path),
                "hypothesis_board_path": str(hypothesis_board_path),
                "candidate_queue_path": str(candidate_queue_path),
                "stage_2_candidate_queue_report_path": state["artifacts"].get("stage_2_candidate_queue_report_path", ""),
                "candidate_signature_registry_path": state["artifacts"].get("candidate_signature_registry_path", ""),
                "traffic_state_path": state["artifacts"].get("traffic_state_path", ""),
                "transition_ledger_path": state["artifacts"].get("transition_ledger_path", ""),
                "transition_decisions_path": state["artifacts"].get("transition_decisions_path", ""),
                "stage_gate_report_path": state["artifacts"].get("stage_gate_report_path", ""),
                "runtime_discipline_report_path": state["artifacts"].get("runtime_discipline_report_path", ""),
                "traffic_evidence_path": state["artifacts"].get("traffic_evidence_path", ""),
                "traffic_evidence_summary_path": state["artifacts"].get("traffic_evidence_summary_path", ""),
                "flaml_stage2_report_path": state["artifacts"].get("flaml_stage2_report_path", ""),
                "kb_post_miss_guidance_path": state["artifacts"].get("kb_post_miss_guidance_path", ""),
                "kb_post_miss_usage_report_path": state["artifacts"].get("kb_post_miss_usage_report_path", ""),
                "search_executable_hypotheses_path": state["artifacts"].get("search_executable_hypotheses_path", ""),
                "optional_adapter_status_path": str(optional_adapter_status_path),
                "god_supervisor_decisions_path": state["artifacts"].get("god_supervisor_decisions_path", ""),
                "brain_state_checkpoint_path": brain_state.artifacts.get("brain_state_checkpoint_path", ""),
            }
        )
        state["stage_b_status"] = brain_state.status.get("stage_b_status", "completed")
        state["stage_2_modeling_status"] = brain_state.status.get("stage_2_modeling_status", "completed")
        state["export_from_keeper"] = bool(brain_state.status.get("export_from_keeper", False))
        self.services.append_trace_event(
            run_id,
            run_dir,
            "stage_b_modeling_reasoning_completed",
            candidate_count=len(brain_state.candidate_results),
            best_model_name=keeper.model_name,
            best_score=keeper.score_or_zero(),
            export_from_keeper=state["export_from_keeper"],
        )

        run_status = {
            "enabled": True,
            "mode": "executor",
            "affects_training": True,
            "executor_trains_models": True,
            "profile_written": profile_path.exists(),
            "plan_written": branch_plan_path.exists(),
            "old_pipeline_continues": False,
            "executor_active": True,
            "uses_legacy_pipeline": False,
            "executor_profile": executor_profile,
            "agent_brain_model": state.get("agent_brain_model", ""),
            "brain_model": state.get("brain_model", ""),
            "trained_model_count": len(result.get("trained_models", [])),
            "skipped_branch_count": len(result.get("skipped_branches", [])),
            "disabled_branch_count": len(disabled_branches),
            "unsupported_modality_count": len(unsupported_modalities),
            "target_score": target_score,
            "best_score": keeper.score_or_zero(),
            "target_met": keeper.score_or_zero() >= target_score,
            "advanced_recovery_ran": bool(result.get("advanced_recovery_ran", False)),
            "target_met_after_recovery": bool(result.get("target_met_after_recovery", False)),
            "recovery_action_count": len(recovery_actions),
            "research_status": research_status,
            "model_comparison_path": str(model_comparison_path),
            "tool_decisions_path": str(brain_v2_tool_decisions_path),
            "stage_a_status": state.get("stage_a_status", ""),
            "stage_b_status": state.get("stage_b_status", ""),
            "stage_1_data_reasoning_status": state.get("stage_1_data_reasoning_status", ""),
            "stage_2_modeling_status": state.get("stage_2_modeling_status", ""),
            "stage_3_advanced_lab_status": state.get("stage_3_advanced_lab_status", ""),
            "stage_3_status": state.get("stage_3_status", ""),
            "langgraph_enabled": graph_status.get("langgraph_enabled", False),
            "langgraph_available": graph_status.get("langgraph_available", False),
            "langgraph_fallback_used": graph_status.get("langgraph_fallback_used", False),
            "brain_runner": graph_status.get("brain_runner", "deterministic"),
            "tool_count": state.get("tool_count", 0),
            "tool_result_count": state.get("tool_result_count", 0),
            "hypothesis_count": state.get("hypothesis_count", 0),
            "candidate_queue_count": state.get("candidate_queue_count", 0),
            "candidate_queue_remaining_estimate": state.get("candidate_queue_remaining_estimate", 0),
            "stage_2_cycle_number": state.get("stage_2_cycle_number", 0),
            "stage_2_cycle_status": state.get("stage_2_cycle_status", ""),
            "traffic_state": state.get("traffic_state", {}),
            "current_transition": state.get("current_transition", ""),
            "last_transition_decision": state.get("last_transition_decision", {}),
            "transition_decision_count": state.get("transition_decision_count", 0),
            "prepared_data_contract_status": state.get("prepared_data_contract_status", {}),
            "keeper_authority_status": state.get("keeper_authority_status", "BestModelKeeper only"),
            "skills_used": state.get("skills_used", []),
            "kb_cards_count": state.get("kb_cards_count", 0),
            "export_from_keeper": state.get("export_from_keeper", False),
            "brain_v2_stage": state.get("brain_v2_stage", ""),
            "stage_1_pass_count": state.get("stage_1_pass_count", 0),
            "stage_1_loop_count": state.get("stage_1_loop_count", 0),
            "stage_1_preparation_status": state.get("stage_1_preparation_status", ""),
            "stage_1_baseline_count": state.get("stage_1_baseline_count", 0),
            "stage_1_feature_family_count": state.get("stage_1_feature_family_count", 0),
            "stage_1_feature_ablation_count": state.get("stage_1_feature_ablation_count", 0),
            "stage_1_feature_engineering_status": state.get("stage_1_feature_engineering_status", ""),
            "stage_1_engineered_feature_count": state.get("stage_1_engineered_feature_count", 0),
            "stage_1_selected_feature_families": state.get("stage_1_selected_feature_families", []),
            "stage_1_validation_strategy": state.get("stage_1_validation_strategy", ""),
            "stage_1_agent_model": state.get("stage_1_agent_model", ""),
            "stage_1_agent_model_active": state.get("stage_1_agent_model_active", False),
            "stage_1_agent_reasoning_backend": state.get("stage_1_agent_reasoning_backend", ""),
            "stage_1_agent_model_used": state.get("stage_1_agent_model_used", ""),
            "stage_1_debug": state.get("stage_1_debug", False),
            "stage_1_preparation_report_path": state["artifacts"].get("stage_1_preparation_report_path", ""),
            "stage_1_feature_engineering_report_path": state["artifacts"].get("stage_1_feature_engineering_report_path", ""),
            "stage_1_engineered_train_features_path": state["artifacts"].get("stage_1_engineered_train_features_path", ""),
            "stage_1_engineered_val_features_path": state["artifacts"].get("stage_1_engineered_val_features_path", ""),
            "stage_1_loop_context_path": state["artifacts"].get("stage_1_loop_context_path", ""),
            "stage_1_loop_preparation_report_path": state["artifacts"].get("stage_1_loop_preparation_report_path", ""),
            "stage_1_loop_branch_plan_path": state["artifacts"].get("stage_1_loop_branch_plan_path", ""),
            "prepared_data_contract_path": state["artifacts"].get("prepared_data_contract_path", ""),
            "stage_2_loop_count": state.get("stage_2_loop_count", 0),
            "stage_2_cycle_reports": state.get("stage_2_cycle_reports", []),
            "stage_2_cycle_report_path": state["artifacts"].get("stage_2_cycle_report_path", ""),
            "stage_3_gate_passed": state.get("stage_3_gate_passed", False),
            "stage_3_locked_reason": state.get("stage_3_locked_reason", ""),
            "stage_3_gate_report_path": state["artifacts"].get("stage_3_gate_report_path", ""),
            "stage_3_triggered": state.get("stage_3_triggered", False),
            "stage_transition_reason": state.get("stage_transition_reason", ""),
            "god_supervisor_decision": state.get("god_supervisor_decision", {}),
            "god_supervisor_decisions_path": state["artifacts"].get("god_supervisor_decisions_path", ""),
            "awareness_status": result.get("awareness_status", state.get("awareness_status", {})),
            "big_awareness_board": result.get("big_awareness_board", state.get("big_awareness_board", {})),
            "agent_proposals": result.get("agent_proposals", state.get("agent_proposals", [])),
            "team_consensus": result.get("team_consensus", state.get("team_consensus", {})),
            "stage3_action_plan": result.get("stage3_action_plan", state.get("stage3_action_plan", [])),
            "coding_agent_status": result.get("coding_agent_status", state.get("coding_agent_status", {})),
            "coding_agent_patch_report_path": result.get("coding_agent_patch_report_path", state.get("coding_agent_patch_report_path", "")),
            "awareness_artifacts": result.get("awareness_artifacts", state.get("awareness_artifacts", {})),
            "stage_3_advanced_candidate_count": result.get("stage_3_advanced_candidate_count", 0),
            "stage_3_promoted_count": result.get("stage_3_promoted_count", 0),
            "stage_3_rejected_count": result.get("stage_3_rejected_count", 0),
            "stage_3_adapter_status": result.get("stage_3_adapter_status", {}),
            "executable_hypothesis_count": result.get("executable_hypothesis_count", 0),
            "executable_hypotheses_trained": result.get("executable_hypotheses_trained", 0),
            "executable_hypotheses_skipped": result.get("executable_hypotheses_skipped", 0),
            "search_retry_trained_count": result.get("search_retry_result", {}).get("trained_count", 0),
            "ensemble_attempt_status": result.get("ensemble_attempt_status", {}),
            "optional_adapter_status": optional_adapter_status,
            "kb_post_miss_guidance_path": state["artifacts"].get("kb_post_miss_guidance_path", ""),
            "search_executable_hypotheses_path": state["artifacts"].get("search_executable_hypotheses_path", ""),
            "tool_results_path": state["artifacts"].get("tool_results_path", ""),
            "hypothesis_board_path": state["artifacts"].get("hypothesis_board_path", ""),
            "candidate_queue_path": state["artifacts"].get("candidate_queue_path", ""),
            "stage_2_candidate_queue_report_path": state["artifacts"].get("stage_2_candidate_queue_report_path", ""),
            "candidate_signature_registry_path": state["artifacts"].get("candidate_signature_registry_path", ""),
            "traffic_state_path": state["artifacts"].get("traffic_state_path", ""),
            "transition_ledger_path": state["artifacts"].get("transition_ledger_path", ""),
            "transition_decisions_path": state["artifacts"].get("transition_decisions_path", ""),
            "stage_gate_report_path": state["artifacts"].get("stage_gate_report_path", ""),
            "runtime_discipline_report_path": state["artifacts"].get("runtime_discipline_report_path", ""),
            "traffic_evidence_path": state["artifacts"].get("traffic_evidence_path", ""),
            "traffic_evidence_summary_path": state["artifacts"].get("traffic_evidence_summary_path", ""),
            "flaml_stage2_report_path": state["artifacts"].get("flaml_stage2_report_path", ""),
            "stage_3_advanced_lab_path": state["artifacts"].get("stage_3_advanced_lab_path", ""),
            "stage_3_advanced_lab_plan_path": state["artifacts"].get("stage_3_advanced_lab_plan_path", ""),
            "stage_3_advanced_lab_result_path": state["artifacts"].get("stage_3_advanced_lab_result_path", ""),
            "stage_3_neural_portfolio_path": state["artifacts"].get("stage_3_neural_portfolio_path", ""),
            "stage_3_adapter_status_path": state["artifacts"].get("stage_3_adapter_status_path", ""),
            "stage_3_search_audit_path": state["artifacts"].get("stage_3_search_audit_path", ""),
            "stage_3_prompt_package_path": state["artifacts"].get("stage_3_prompt_package_path", ""),
            "stage_3_kb_guidance_path": state["artifacts"].get("stage_3_kb_guidance_path", ""),
            "stage_3_tool_decisions_path": state["artifacts"].get("stage_3_tool_decisions_path", ""),
            "stage_3_model_family_board_path": state["artifacts"].get("stage_3_model_family_board_path", ""),
            "stage_3_executable_hypotheses_path": state["artifacts"].get("stage_3_executable_hypotheses_path", ""),
            "stage_3_kb_usage": result.get("stage_3_result", {}).get("stage_3_kb_usage", {}),
            "stage_3_tool_result_count": result.get("stage_3_result", {}).get("stage_3_tool_result_count", 0),
            "stage_3_skill_count": result.get("stage_3_result", {}).get("stage_3_skill_count", 0),
            "brain_state_checkpoint_path": state["artifacts"].get("brain_state_checkpoint_path", ""),
        }
        self.services.save_json(run_dir / "brain_v2_status.json", run_status)
        state["artifacts"]["brain_v2_status_path"] = str(run_dir / "brain_v2_status.json")
        state["brain_v2_status"] = run_status
        state["brain_v2_executor_status"] = {
            "mode": "executor",
            "executor_profile": executor_profile,
            "agent_brain_model": state.get("agent_brain_model", ""),
            "brain_model": state.get("brain_model", ""),
            "executor_active": True,
            "uses_legacy_pipeline": False,
            "trained_model_count": len(result.get("trained_models", [])),
            "trained_branch_count": result.get("trained_branch_count", 0),
            "trained_models": result.get("trained_models", []),
            "candidate_results": [
                {
                    "model_name": item.get("model_name", ""),
                    "score": item.get("score", 0.0),
                    "source": item.get("source", ""),
                    "accepted_by_keeper": item.get("accepted_by_keeper", False),
                    "elapsed_seconds": item.get("elapsed_seconds", 0.0),
                }
                for item in result.get("candidate_results", [])
            ],
            "skipped_branches": result.get("skipped_branches", []),
            "disabled_branches": disabled_branches,
            "unsupported_modalities_detected": unsupported_modalities,
            "model_comparison": model_comparison,
            "model_comparison_path": str(model_comparison_path),
            "tool_decisions_path": str(brain_v2_tool_decisions_path),
            "stage_a_data_reasoning_path": str(stage_a_path),
            "stage_b_modeling_reasoning_path": str(stage_b_path),
            "stage_a_status": state.get("stage_a_status", ""),
            "stage_b_status": state.get("stage_b_status", ""),
            "stage_1_data_reasoning_status": state.get("stage_1_data_reasoning_status", ""),
            "stage_2_modeling_status": state.get("stage_2_modeling_status", ""),
            "stage_3_advanced_lab_status": state.get("stage_3_advanced_lab_status", ""),
            "stage_3_status": state.get("stage_3_status", ""),
            "langgraph_enabled": graph_status.get("langgraph_enabled", False),
            "langgraph_available": graph_status.get("langgraph_available", False),
            "langgraph_fallback_used": graph_status.get("langgraph_fallback_used", False),
            "brain_runner": graph_status.get("brain_runner", "deterministic"),
            "tool_count": state.get("tool_count", 0),
            "tool_result_count": state.get("tool_result_count", 0),
            "hypothesis_count": state.get("hypothesis_count", 0),
            "candidate_queue_count": state.get("candidate_queue_count", 0),
            "candidate_queue_remaining_estimate": state.get("candidate_queue_remaining_estimate", 0),
            "stage_2_cycle_number": state.get("stage_2_cycle_number", 0),
            "stage_2_cycle_status": state.get("stage_2_cycle_status", ""),
            "traffic_state": state.get("traffic_state", {}),
            "current_transition": state.get("current_transition", ""),
            "last_transition_decision": state.get("last_transition_decision", {}),
            "transition_decision_count": state.get("transition_decision_count", 0),
            "prepared_data_contract_status": state.get("prepared_data_contract_status", {}),
            "keeper_authority_status": state.get("keeper_authority_status", "BestModelKeeper only"),
            "skills_used": state.get("skills_used", []),
            "kb_cards_count": state.get("kb_cards_count", 0),
            "export_from_keeper": state.get("export_from_keeper", False),
            "skill_usage_report_path": str(skill_usage_path),
            "kb_usage_report_path": str(kb_usage_path),
            "skill_usage": skill_usage_report,
            "kb_usage": kb_usage_report,
            "advanced_recovery_ran": bool(result.get("advanced_recovery_ran", False)),
            "advanced_recovery_skipped": result.get("advanced_recovery_skipped", {}),
            "target_met_after_recovery": bool(result.get("target_met_after_recovery", False)),
            "recovery_actions": recovery_actions,
            "research_status": research_status,
            "best_model_name": keeper.model_name,
            "best_score": keeper.score_or_zero(),
            "exported_model_path": str(model_path),
            "brain_v2_stage": state.get("brain_v2_stage", ""),
            "stage_1_pass_count": state.get("stage_1_pass_count", 0),
            "stage_1_loop_count": state.get("stage_1_loop_count", 0),
            "stage_1_preparation_status": state.get("stage_1_preparation_status", ""),
            "stage_1_baseline_count": state.get("stage_1_baseline_count", 0),
            "stage_1_feature_family_count": state.get("stage_1_feature_family_count", 0),
            "stage_1_feature_ablation_count": state.get("stage_1_feature_ablation_count", 0),
            "stage_1_feature_engineering_status": state.get("stage_1_feature_engineering_status", ""),
            "stage_1_engineered_feature_count": state.get("stage_1_engineered_feature_count", 0),
            "stage_1_selected_feature_families": state.get("stage_1_selected_feature_families", []),
            "stage_1_validation_strategy": state.get("stage_1_validation_strategy", ""),
            "stage_1_agent_model": state.get("stage_1_agent_model", ""),
            "stage_1_agent_model_active": state.get("stage_1_agent_model_active", False),
            "stage_1_agent_reasoning_backend": state.get("stage_1_agent_reasoning_backend", ""),
            "stage_1_agent_model_used": state.get("stage_1_agent_model_used", ""),
            "stage_1_debug": state.get("stage_1_debug", False),
            "stage_1_preparation_report_path": state["artifacts"].get("stage_1_preparation_report_path", ""),
            "stage_1_feature_engineering_report_path": state["artifacts"].get("stage_1_feature_engineering_report_path", ""),
            "stage_1_engineered_train_features_path": state["artifacts"].get("stage_1_engineered_train_features_path", ""),
            "stage_1_engineered_val_features_path": state["artifacts"].get("stage_1_engineered_val_features_path", ""),
            "stage_1_loop_context_path": state["artifacts"].get("stage_1_loop_context_path", ""),
            "stage_1_loop_preparation_report_path": state["artifacts"].get("stage_1_loop_preparation_report_path", ""),
            "stage_1_loop_branch_plan_path": state["artifacts"].get("stage_1_loop_branch_plan_path", ""),
            "prepared_data_contract_path": state["artifacts"].get("prepared_data_contract_path", ""),
            "stage_2_loop_count": state.get("stage_2_loop_count", 0),
            "stage_2_cycle_reports": state.get("stage_2_cycle_reports", []),
            "stage_2_cycle_report_path": state["artifacts"].get("stage_2_cycle_report_path", ""),
            "stage_3_gate_passed": state.get("stage_3_gate_passed", False),
            "stage_3_locked_reason": state.get("stage_3_locked_reason", ""),
            "stage_3_gate_report_path": state["artifacts"].get("stage_3_gate_report_path", ""),
            "stage_3_triggered": state.get("stage_3_triggered", False),
            "stage_transition_reason": state.get("stage_transition_reason", ""),
            "god_supervisor_decision": state.get("god_supervisor_decision", {}),
            "god_supervisor_decisions": state.get("god_supervisor_decisions", []),
            "god_supervisor_decisions_path": state["artifacts"].get("god_supervisor_decisions_path", ""),
            "awareness_status": result.get("awareness_status", state.get("awareness_status", {})),
            "big_awareness_board": result.get("big_awareness_board", state.get("big_awareness_board", {})),
            "agent_proposals": result.get("agent_proposals", state.get("agent_proposals", [])),
            "team_consensus": result.get("team_consensus", state.get("team_consensus", {})),
            "stage3_action_plan": result.get("stage3_action_plan", state.get("stage3_action_plan", [])),
            "coding_agent_status": result.get("coding_agent_status", state.get("coding_agent_status", {})),
            "coding_agent_patch_report_path": result.get("coding_agent_patch_report_path", state.get("coding_agent_patch_report_path", "")),
            "awareness_artifacts": result.get("awareness_artifacts", state.get("awareness_artifacts", {})),
            "stage_3_advanced_candidate_count": result.get("stage_3_advanced_candidate_count", 0),
            "stage_3_promoted_count": result.get("stage_3_promoted_count", 0),
            "stage_3_rejected_count": result.get("stage_3_rejected_count", 0),
            "stage_3_adapter_status": result.get("stage_3_adapter_status", {}),
            "executable_hypothesis_count": result.get("executable_hypothesis_count", 0),
            "executable_hypotheses_trained": result.get("executable_hypotheses_trained", 0),
            "executable_hypotheses_skipped": result.get("executable_hypotheses_skipped", 0),
            "search_retry_result": result.get("search_retry_result", {}),
            "search_retry_trained_count": result.get("search_retry_result", {}).get("trained_count", 0),
            "kb_post_miss_guidance_path": state["artifacts"].get("kb_post_miss_guidance_path", ""),
            "kb_post_miss_usage_report_path": state["artifacts"].get("kb_post_miss_usage_report_path", ""),
            "search_executable_hypotheses_path": state["artifacts"].get("search_executable_hypotheses_path", ""),
            "ensemble_attempt_status": result.get("ensemble_attempt_status", {}),
            "optional_adapter_status": optional_adapter_status,
            "tool_results_path": state["artifacts"].get("tool_results_path", ""),
            "hypothesis_board_path": state["artifacts"].get("hypothesis_board_path", ""),
            "candidate_queue_path": state["artifacts"].get("candidate_queue_path", ""),
            "stage_2_candidate_queue_report_path": state["artifacts"].get("stage_2_candidate_queue_report_path", ""),
            "candidate_signature_registry_path": state["artifacts"].get("candidate_signature_registry_path", ""),
            "traffic_state_path": state["artifacts"].get("traffic_state_path", ""),
            "transition_ledger_path": state["artifacts"].get("transition_ledger_path", ""),
            "transition_decisions_path": state["artifacts"].get("transition_decisions_path", ""),
            "stage_gate_report_path": state["artifacts"].get("stage_gate_report_path", ""),
            "runtime_discipline_report_path": state["artifacts"].get("runtime_discipline_report_path", ""),
            "traffic_evidence_path": state["artifacts"].get("traffic_evidence_path", ""),
            "traffic_evidence_summary_path": state["artifacts"].get("traffic_evidence_summary_path", ""),
            "flaml_stage2_report_path": state["artifacts"].get("flaml_stage2_report_path", ""),
            "stage_3_advanced_lab_path": state["artifacts"].get("stage_3_advanced_lab_path", ""),
            "stage_3_advanced_lab_plan_path": state["artifacts"].get("stage_3_advanced_lab_plan_path", ""),
            "stage_3_advanced_lab_result_path": state["artifacts"].get("stage_3_advanced_lab_result_path", ""),
            "stage_3_neural_portfolio_path": state["artifacts"].get("stage_3_neural_portfolio_path", ""),
            "stage_3_adapter_status_path": state["artifacts"].get("stage_3_adapter_status_path", ""),
            "stage_3_search_audit_path": state["artifacts"].get("stage_3_search_audit_path", ""),
            "stage_3_prompt_package_path": state["artifacts"].get("stage_3_prompt_package_path", ""),
            "stage_3_kb_guidance_path": state["artifacts"].get("stage_3_kb_guidance_path", ""),
            "stage_3_tool_decisions_path": state["artifacts"].get("stage_3_tool_decisions_path", ""),
            "stage_3_model_family_board_path": state["artifacts"].get("stage_3_model_family_board_path", ""),
            "stage_3_executable_hypotheses_path": state["artifacts"].get("stage_3_executable_hypotheses_path", ""),
            "stage_3_kb_usage": result.get("stage_3_result", {}).get("stage_3_kb_usage", {}),
            "stage_3_tool_decisions": result.get("stage_3_result", {}).get("stage_3_tool_decisions", []),
            "stage_3_tool_result_count": result.get("stage_3_result", {}).get("stage_3_tool_result_count", 0),
            "stage_3_skill_count": result.get("stage_3_result", {}).get("stage_3_skill_count", 0),
            "stage_3_model_family_board": result.get("stage_3_result", {}).get("stage_3_model_family_board", {}),
            "brain_state_checkpoint_path": state["artifacts"].get("brain_state_checkpoint_path", ""),
        }
        state["best_model_name"] = keeper.model_name
        state["accuracy_so_far"] = keeper.score_or_zero()
        state["best_score"] = keeper.score_or_zero()
        state["evaluated_finalists"] = len(result.get("candidate_results", []))
        state["awareness_status"] = result.get("awareness_status", {})
        state["big_awareness_board"] = result.get("big_awareness_board", {})
        state["agent_proposals"] = result.get("agent_proposals", [])
        state["team_consensus"] = result.get("team_consensus", {})
        state["stage3_action_plan"] = result.get("stage3_action_plan", [])
        state["coding_agent_status"] = result.get("coding_agent_status", {})
        state["coding_agent_patch_report_path"] = result.get("coding_agent_patch_report_path", "")
        state["awareness_artifacts"] = result.get("awareness_artifacts", {})
        self.services.sync_run_fields(
            run_id,
            best_score=keeper.score_or_zero(),
            best_family=keeper.model_name,
            evaluated_finalists=state["evaluated_finalists"],
            stop_reason="brain_v2_executor_completed",
            awareness_status=state.get("awareness_status", {}),
            big_awareness_board=state.get("big_awareness_board", {}),
            agent_proposals=state.get("agent_proposals", []),
            team_consensus=state.get("team_consensus", {}),
            god_supervisor_decision=state.get("god_supervisor_decision", {}),
            stage3_action_plan=state.get("stage3_action_plan", []),
            coding_agent_status=state.get("coding_agent_status", {}),
            coding_agent_patch_report_path=state.get("coding_agent_patch_report_path", ""),
            awareness_artifacts=state.get("awareness_artifacts", {}),
        )

        if self.services.register_run is not None:
            registry_record = self.services.register_run(
                run_id=run_id,
                run_dir=run_dir,
                target_col=target_col,
                profile=runtime_profile,
                pipeline_config=pipeline_config,
                metrics=metrics,
                trust_status={"trusted": True, "production_ready": keeper.score_or_zero() >= target_score, "blocking_issues": [], "warnings": []},
                artifacts=dict(state["artifacts"]),
                notes="brain_v2_executor",
            )
            state["model_registry"] = registry_record
            state["artifacts"]["model_registry_id"] = registry_record["model_id"]
            self.services.save_json(run_dir / "model_registry_record.json", registry_record)
            state["artifacts"]["model_registry_record_path"] = str(run_dir / "model_registry_record.json")

        history = self._best_history(result, keeper)
        try:
            notebook_path, html_path = ReportWriter(model_name=brain_model or get_default_reasoning_model()).write(
                run_dir,
                runtime_profile,
                pipeline_config,
                metrics,
                history,
                {},
                keeper.feature_names,
                sherlock_summary="Brain V2 executor run.",
                plateau_escapes=[],
                time_series_profile={},
                trust_status={"trusted": True, "production_ready": keeper.score_or_zero() >= target_score, "blocking_issues": [], "warnings": []},
                outcome_status={"final_status": "SUCCESS_TARGET_MET" if keeper.score_or_zero() >= target_score else "TARGET_NOT_MET"},
                target_not_met_summary=target_summary,
                search_recommendations=search_synthesis,
            )
            state["artifacts"]["notebook_path"] = notebook_path
            state["artifacts"]["report_html_path"] = html_path
        except Exception as exc:
            self.services.append_trace_event(run_id, run_dir, "brain_v2_report_skipped", error=str(exc))

        if self.services.write_run_markdown is not None:
            state["artifacts"]["markdown_path"] = self.services.write_run_markdown(run_dir, state, runtime_profile, pipeline_config, metrics)
        if self.services.create_results_bundle is not None:
            state["artifacts"]["bundle_path"] = self.services.create_results_bundle(run_dir)

        # Connect Obsidian memory to log lessons learned
        obsidian = self.services.obsidian_memory or ObsidianMemory()
        try:
            obsidian.append_run_lesson(
                run_id=run_id,
                profile=runtime_profile or {},
                pipeline_config=pipeline_config or {},
                metrics=metrics or {},
                outcome={"final_status": "SUCCESS_TARGET_MET" if keeper.score_or_zero() >= target_score else "TARGET_NOT_MET", "stop_reason": state.get("stage_transition_reason", "")},
                plateau_events=state.get("plateau_events", [])
            )
            self.services.append_trace_event(run_id, run_dir, "obsidian_lesson_saved", vixana_notes=str(obsidian.vixana_notes))
        except Exception as e:
            logger.error("Failed to append run lesson to Obsidian: %s", e)

        self.services.set_stage(run_id, "completed", active_agents=0)
        self.services.push_message(run_id, "AdaptiveBranchingBrain", f"Brain V2 executor completed with {keeper.model_name} at {keeper.score_or_zero():.4f}.")
        self.services.append_trace_event(
            run_id,
            run_dir,
            "brain_v2_executor_completed",
            best_model_name=keeper.model_name,
            best_score=keeper.score_or_zero(),
            elapsed_seconds=int(time.time() - state["started_at"]),
        )

    @track
    def _record_supervisor_decision(
        self,
        run_id: str,
        run_dir: Path,
        state: dict[str, Any],
        evidence: dict[str, Any],
        *,
        checkpoint: str,
    ) -> dict[str, Any]:
        decision = self.pipeline_supervisor.decide(evidence)
        decision["checkpoint"] = checkpoint
        decision["stage"] = state.get("brain_v2_stage", "")
        state.setdefault("god_supervisor_decisions", []).append(decision)
        state["god_supervisor_decision"] = decision
        decisions_path = run_dir / "god_supervisor_decisions.json"
        self.services.save_json(decisions_path, {"decisions": state["god_supervisor_decisions"]})
        state.setdefault("artifacts", {})["god_supervisor_decisions_path"] = str(decisions_path)
        self.services.append_trace_event(
            run_id,
            run_dir,
            "god_supervisor_decision",
            checkpoint=checkpoint,
            decision=decision.get("decision", ""),
            reason=decision.get("reason", ""),
            next_action=decision.get("next_action", ""),
            best_score=decision.get("best_score", 0.0),
            target_score=decision.get("target_score", 0.0),
        )
        return decision

    def _record_context_loop_governance(
        self,
        run_id: str,
        run_dir: Path,
        state: dict[str, Any],
        *,
        checkpoint: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Run advisory governance and record artifacts without mutating model authority."""

        governance_enabled = resolve_governance_mode({**state, **context}, default=True)
        state["governance_mode"] = governance_enabled
        state["governance_mode_label"] = governance_mode_label(governance_enabled)
        if not governance_enabled:
            summary = {
                "decision": "governance_mode_off",
                "recommended_next_action": "continue_without_governance_artifacts",
                "should_stop": False,
                "stop_reason": "",
                "warnings": ["Governance artifacts are not generated while Governance Mode is off."],
                "artifacts": {},
                "keeper_safety": {"promotion_rule": "BestModelKeeper only"},
                "governance_mode": False,
                "governance_mode_label": governance_mode_label(False),
            }
            state.setdefault("context_loop_governance", {})[checkpoint] = summary
            self.services.append_trace_event(
                run_id,
                run_dir,
                "context_loop_governance_skipped",
                checkpoint=checkpoint,
                governance_mode=False,
                reason="governance_mode_off",
                advisory_only=True,
                promotion_rule="BestModelKeeper only",
            )
            return summary

        governance_dir = run_dir / "context_loop_governance" / checkpoint
        try:
            summary = run_context_loop_governance(context, governance_dir, strict=False)
        except Exception as exc:
            summary = {
                "decision": "governance_unavailable",
                "recommended_next_action": "continue_with_warning",
                "should_stop": False,
                "stop_reason": "",
                "warnings": [str(exc)],
                "artifacts": {},
                "keeper_safety": {"promotion_rule": "BestModelKeeper only"},
            }
        summary["governance_mode"] = True
        summary["governance_mode_label"] = governance_mode_label(True)

        state.setdefault("context_loop_governance", {})[checkpoint] = summary
        state.setdefault("artifacts", {})[f"context_loop_governance_{checkpoint}_path"] = str(
            governance_dir / "context_loop_governance_summary.json"
        )
        self.services.append_trace_event(
            run_id,
            run_dir,
            "context_loop_governance_completed",
            checkpoint=checkpoint,
            decision=summary.get("decision", ""),
            recommended_next_action=summary.get("recommended_next_action", ""),
            should_stop=bool(summary.get("should_stop", False)),
            advisory_only=True,
            promotion_rule=summary.get("keeper_safety", {}).get("promotion_rule", "BestModelKeeper only"),
        )
        return summary

    def _optional_adapter_status(self) -> dict[str, Any]:
        adapters = {
            "pytorch_tabular": "pytorch_tabular",
            "tabpfn": "tabpfn",
            "autogluon_tabular": "autogluon.tabular",
        }
        status: dict[str, Any] = {}
        for name, module_name in adapters.items():
            try:
                __import__(module_name)
                status[name] = {"available": True, "mode": "optional_adapter_available"}
            except Exception as exc:
                status[name] = {
                    "available": False,
                    "mode": "optional_adapter_unavailable",
                    "reason": str(exc),
                }
        return status

    def _run_executor_search(
        self,
        *,
        run_id: str,
        run_dir: Path,
        profile: dict[str, Any],
        universal_profile: dict[str, Any],
        target_col: str,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        try:
            self.services.append_trace_event(run_id, run_dir, "research_triggered", mode="brain_v2_executor_search_engine")
            registry = KnowledgeRegistry(self.services.skills_dir.parent)
            search_engine = SearchEngine(registry)
            sherlock_deduction = {
                "task_type": profile.get("task_type", universal_profile.get("task_type", "unknown")),
                "novelty_score": int(float(universal_profile.get("complexity_score", profile.get("complexity_score", 0.0)) or 0.0) * 100),
                "time_series_profile": {"is_time_series": bool(profile.get("datetime_cols") or profile.get("datetime_columns"))},
            }
            clues = {
                "task_type_guess": profile.get("task_type", "unknown"),
                "feature_type_summary": {
                    "text_like": len(profile.get("text_columns", [])),
                    "numeric": len(profile.get("numeric_columns", [])),
                    "categorical": len(profile.get("categorical_columns", [])),
                },
                "time_series_profile": {"is_time_series": bool(profile.get("datetime_cols") or profile.get("datetime_columns"))},
                "high_cardinality_cols": profile.get("high_cardinality_cols", []),
                "text_like_cols": profile.get("text_columns", []),
                "numeric_cols": profile.get("numeric_columns", []),
                "categorical_cols": profile.get("categorical_columns", []),
                "imbalance_ratio": profile.get("imbalance_ratio", 1.0),
                "target_col": target_col,
            }
            query_plan, synthesis = search_engine.plan_and_search(sherlock_deduction, clues)
            if not query_plan.get("privacy_check", {}).get("safe_to_search", True):
                status = {
                    "enabled": True,
                    "status": "blocked_by_privacy_guard",
                    "reason": "search_plan_privacy_check_failed",
                    "lead_count": 0,
                }
                self.services.append_trace_event(run_id, run_dir, "research_unavailable", **status)
                return status, query_plan, synthesis
            status = {
                "enabled": True,
                "status": "completed",
                "reason": synthesis.get("summary", "Search completed."),
                "lead_count": len(synthesis.get("best_external_leads", [])),
                "recommended_action": synthesis.get("recommended_action", "use_builtin"),
            }
            self.services.append_trace_event(run_id, run_dir, "research_completed", **status)
            return status, query_plan, synthesis
        except Exception as exc:
            status = {
                "enabled": True,
                "status": "unavailable",
                "reason": str(exc),
                "lead_count": 0,
            }
            self.services.append_trace_event(run_id, run_dir, "research_unavailable", error=str(exc))
            return status, {}, {}

    def _replace_research_action(self, actions: list[dict[str, Any]], research_status: dict[str, Any]) -> list[dict[str, Any]]:
        replacement = {
            "action": "research",
            "status": research_status.get("status", "unknown"),
            "reason": research_status.get("reason", ""),
            "lead_count": research_status.get("lead_count", 0),
            "recommended_action": research_status.get("recommended_action", ""),
        }
        updated: list[dict[str, Any]] = []
        replaced = False
        for action in actions:
            if action.get("action") == "research" and not replaced:
                updated.append(replacement)
                replaced = True
            elif action.get("action") != "research":
                updated.append(action)
        if not replaced:
            updated.append(replacement)
        return updated

    def _kb_usage_report(self, kb_guidance: dict[str, Any], *, checkpoint: str, audit_report: dict[str, Any]) -> dict[str, Any]:
        retrieval = kb_guidance.get("retrieval", {}) if isinstance(kb_guidance, dict) else {}
        matched_cards = retrieval.get("matched_cards", []) if isinstance(retrieval, dict) else []
        blocked_cards = retrieval.get("blocked_cards", []) if isinstance(retrieval, dict) else []
        synthesis = kb_guidance.get("synthesis", {}) if isinstance(kb_guidance, dict) else {}
        return {
            "checkpoint": checkpoint,
            "matched_count": len(matched_cards or []),
            "blocked_count": len(blocked_cards or []),
            "matched_cards": matched_cards or [],
            "blocked_cards": blocked_cards or [],
            "recommended_next_actions": retrieval.get("recommended_next_actions", []) if isinstance(retrieval, dict) else [],
            "experiment_candidates": retrieval.get("experiment_candidates", []) if isinstance(retrieval, dict) else [],
            "risk_warnings": retrieval.get("risk_warnings", []) if isinstance(retrieval, dict) else [],
            "synthesis": synthesis,
            "audit_summary": {
                "card_count": audit_report.get("card_count", 0),
                "method_card_count": audit_report.get("method_card_count", 0),
                "source_card_count": audit_report.get("source_card_count", 0),
                "problems": audit_report.get("problems", []),
            },
        }

    def _executor_policy(
        self,
        runtime_profile: dict[str, Any],
        universal_profile: dict[str, Any],
        skills_matched: list[dict[str, Any]],
        kb_guidance: dict[str, Any],
        *,
        target_score: float,
        max_minutes: int,
    ) -> dict[str, Any]:
        skill_candidates: list[dict[str, Any]] = []
        for skill in skills_matched:
            model_name = str(skill.get("model", "")).strip()
            if not model_name:
                continue
            skill_candidates.append(
                {
                    "name": skill.get("name", "skill_candidate"),
                    "model": model_name,
                    "hyperparams": dict(skill.get("hyperparams", {}) or {}),
                    "confidence_boost": float(skill.get("confidence_boost", 0.0) or 0.0),
                    "notes": skill.get("notes", ""),
                }
            )

        retrieved_ids: list[str] = []
        retrieval = kb_guidance.get("retrieval", {})
        if isinstance(retrieval, dict):
            for key in ("matched_cards", "method_cards", "source_cards"):
                for card in retrieval.get(key, []) or []:
                    if isinstance(card, dict):
                        retrieved_ids.append(str(card.get("id") or card.get("title") or ""))

        high_target = target_score >= 0.9
        has_physics = "physics_math" in {str(item) for item in universal_profile.get("modalities", [])}
        hpo_trials = _env_int("VIXANA_BRAIN_V2_HPO_TRIALS", 25 if high_target else 15)
        if any(card_id in {"hpo_and_pruning", "tabular_model_selection"} for card_id in retrieved_ids):
            hpo_trials = max(hpo_trials, 30)
        if any(skill.get("name") in {"imbalanced_classification", "high_cardinality_categoricals"} for skill in skills_matched):
            hpo_trials = max(hpo_trials, 35)
        hpo_trials = max(3, min(40, hpo_trials))

        min_model_families = _env_int("VIXANA_BRAIN_V2_MIN_MODEL_FAMILIES", 6 if high_target else 4)
        if skill_candidates:
            min_model_families = max(min_model_families, 6)
        if has_physics:
            min_model_families = max(min_model_families, 5)
        min_model_families = max(3, min(8, min_model_families))

        timeout_default = max(120, min(600, int(max_minutes) * 60))
        hpo_timeout_seconds = max(10, min(600, _env_int("VIXANA_BRAIN_V2_HPO_TIMEOUT_SECONDS", timeout_default)))
        return {
            "hpo_trials": hpo_trials,
            "hpo_timeout_seconds": hpo_timeout_seconds,
            "min_model_families": min_model_families,
            "skill_candidates": skill_candidates,
            "kb_cards_used": retrieved_ids,
            "enable_ensemble_promotion": _env_bool("VIXANA_BRAIN_V2_ENSEMBLE_ENABLED", True),
            "policy_reason": "skills_and_knowledge_base_guided_executor_policy",
            "profile_signals": {
                "task_type": runtime_profile.get("task_type", "unknown"),
                "modalities": universal_profile.get("modalities", []),
                "risk_flags": universal_profile.get("risk_flags", []),
                "target_score": target_score,
            },
        }

    def _recovery_diagnosis(self, actions: list[dict[str, Any]], *, target_met: bool, search_status: dict[str, Any]) -> list[str]:
        diagnosis: list[str] = []
        if target_met:
            diagnosis.append("Target was met after Brain V2 advanced recovery.")
        else:
            diagnosis.append("Target remained unmet after Brain V2 advanced recovery.")
        for action in actions:
            name = str(action.get("action", "recovery"))
            status = str(action.get("status", "unknown"))
            if name == "forced_neural" and status == "trained" and not action.get("accepted_by_keeper", False):
                diagnosis.append("Forced neural network was trained but not promoted because its validation score was lower than the keeper best.")
            elif name == "forced_neural" and status == "trained":
                diagnosis.append("Forced neural network was trained and evaluated by BestModelKeeper.")
            elif name == "physics_math" and status in {"trained", "features_added", "already_applied"}:
                diagnosis.append(f"Physics/math recovery was {status} with {int(action.get('feature_count', 0) or 0)} feature(s).")
            elif name == "ensemble":
                diagnosis.append(f"Ensemble recovery was {status}: {action.get('reason', '')}")
        if search_status.get("status") == "disabled":
            diagnosis.append("Research search was disabled by VIXANA_BRAIN_V2_SEARCH_ENABLED=false.")
        elif search_status.get("status") == "completed":
            diagnosis.append(f"Research search completed with {int(search_status.get('lead_count', 0) or 0)} lead(s).")
        elif search_status.get("status") in {"unavailable", "blocked_by_privacy_guard"}:
            diagnosis.append(f"Research search was {search_status.get('status')}: {search_status.get('reason', '')}")
        return diagnosis

    def _evaluate_best(self, keeper: BestModelKeeper, profile: dict[str, Any], df: pd.DataFrame, target_col: str, run_dir: Path) -> dict[str, float]:
        # BestModelKeeper is the validation source of truth. Re-evaluating on a
        # different split can create a second, misleading "best accuracy".
        key = "accuracy" if profile.get("task_type") == "classification" else "r2"
        metrics = dict(keeper.metrics or {})
        metrics[key] = keeper.score_or_zero()
        metrics["keeper_validation_score"] = keeper.score_or_zero()
        keeper.metrics = dict(metrics)
        return metrics

    def _best_history(self, result: dict[str, Any], keeper: BestModelKeeper) -> list[dict[str, Any]]:
        for candidate in result.get("candidate_results", []):
            if candidate.get("model_name") == keeper.model_name and candidate.get("accepted_by_keeper"):
                return list(candidate.get("history", []))
        return [{"epoch": 0, "val_score": keeper.score_or_zero()}]
