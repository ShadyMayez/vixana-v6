from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping

from .awareness_memory import AwarenessMemory
from .awareness_policy import pick_best_action
from .awareness_trace import AwarenessTrace
from .failure_mode_catalog import FailureModeCatalog
from .schemas import (
    AwarenessMemorySnapshot,
    BudgetAwarenessState,
    CurrentAnchorState,
    DatasetPersonality,
    RunWeaknessProfile,
    TaskAwarenessContext,
    TaskAwarenessDecision,
    TaskAwarenessReport,
)
from .skill_hypothesis_registry import SkillHypothesisRegistry


def _bucket_rows(value: int) -> str:
    if value < 500:
        return "small"
    if value < 5000:
        return "medium"
    return "large"


def _bucket_features(value: int) -> str:
    if value < 10:
        return "few"
    if value < 50:
        return "moderate"
    return "many"


def _bucket_ratio(value: float, low: float, high: float, labels: tuple[str, str, str]) -> str:
    if value <= low:
        return labels[0]
    if value <= high:
        return labels[1]
    return labels[2]


class TaskAwarenessGovernor:
    def __init__(self, skill_registry: SkillHypothesisRegistry | None = None, failure_catalog: FailureModeCatalog | None = None) -> None:
        self.skill_registry = skill_registry or SkillHypothesisRegistry()
        self.failure_catalog = failure_catalog or FailureModeCatalog()

    def build_context(self, runtime_context: Mapping[str, Any]) -> TaskAwarenessContext:
        run_id = str(runtime_context.get("run_id", "awareness_run"))
        stage = str(runtime_context.get("stage", "stage_2_modeling"))
        task_type = str(runtime_context.get("task_type", runtime_context.get("profile", {}).get("task_type", "unknown")))
        target_metric = str(runtime_context.get("target_metric", runtime_context.get("metric_name", "accuracy")))
        dataset_profile = dict(runtime_context.get("dataset_profile", runtime_context.get("profile", {})) or {})
        n_rows = int(dataset_profile.get("n_rows", dataset_profile.get("rows", 0)) or 0)
        n_features = int(dataset_profile.get("n_features", dataset_profile.get("n_cols", dataset_profile.get("cols", 0))) or 0)
        missingness_ratio = float(dataset_profile.get("missingness_ratio", dataset_profile.get("missing_ratio", 0.0)) or 0.0)
        imbalance_ratio = float(dataset_profile.get("class_imbalance_ratio", dataset_profile.get("imbalance_ratio", 1.0)) or 1.0)
        categorical_count = int(dataset_profile.get("categorical_feature_count", len(dataset_profile.get("categorical_cols", []))) or 0)
        high_cardinality_count = int(dataset_profile.get("high_cardinality_feature_count", len(dataset_profile.get("high_cardinality_cols", []))) or 0)
        current_anchor_raw = dict(runtime_context.get("current_anchor", {}) or {})
        if not current_anchor_raw and runtime_context.get("baseline_results"):
            baseline_results = runtime_context.get("baseline_results") or []
            best = max(baseline_results, key=lambda item: float(getattr(item, "score", 0.0) or 0.0))
            current_anchor_raw = {
                "model_family": str(getattr(best, "model_name", "")),
                "model_name": str(getattr(best, "model_name", "")),
                "metric_name": str(getattr(best, "metric_name", target_metric)),
                "score": float(getattr(best, "score", 0.0) or 0.0),
                "calibrated": False,
                "threshold": None,
            }
        anchor_score = current_anchor_raw.get("score")
        anchor_family = str(current_anchor_raw.get("model_family", current_anchor_raw.get("model_name", ""))).lower()
        is_classification = task_type.endswith("classification")
        strong_anchor = bool(current_anchor_raw.get("is_strong_anchor", False))
        if anchor_score is not None and not strong_anchor:
            anchor_value = float(anchor_score or 0.0)
            strong_anchor = anchor_value >= (0.8 if is_classification else 0.65)
        anchor = CurrentAnchorState(
            anchor_model_family=anchor_family,
            anchor_model_name=str(current_anchor_raw.get("model_name", "")),
            anchor_metric_name=str(current_anchor_raw.get("metric_name", target_metric)),
            anchor_score=float(anchor_score) if anchor_score is not None else None,
            anchor_threshold=current_anchor_raw.get("threshold"),
            anchor_calibrated=bool(current_anchor_raw.get("calibrated", False)),
            anchor_validation_strategy=str(current_anchor_raw.get("validation_strategy", runtime_context.get("validation_strategy", "unknown"))),
            anchor_artifact_ref=str(current_anchor_raw.get("artifact_ref", "")),
            is_strong_anchor=strong_anchor,
            reasons=list(current_anchor_raw.get("reasons", [])),
        )
        personality = DatasetPersonality(
            task_type=task_type,
            row_count_bucket=_bucket_rows(n_rows),
            feature_count_bucket=_bucket_features(n_features),
            missingness_level=_bucket_ratio(missingness_ratio, 0.05, 0.2, ("low", "medium", "high")),
            categorical_level="high" if categorical_count >= 6 else "medium" if categorical_count >= 2 else "low",
            high_cardinality_level="high" if high_cardinality_count >= 1 else "low",
            imbalance_level=_bucket_ratio(imbalance_ratio, 1.5, 4.0, ("low", "medium", "high")),
            noise_risk="high" if n_rows < 500 and n_features > 20 else "medium" if n_features > max(10, n_rows // 20 or 10) else "low",
            overfit_risk="high" if n_rows < 1000 and n_features > 25 else "medium" if n_features > 12 else "low",
            linear_anchor_suitability="high" if is_classification and categorical_count <= 5 and n_features <= 50 else "medium",
            tree_model_suitability="high" if high_cardinality_count >= 1 or categorical_count >= 3 else "medium",
            neural_suitability="low" if n_rows < 500 else "medium",
            notes=[],
        )
        if personality.high_cardinality_level == "high":
            personality.notes.append("High-cardinality categoricals suggest native categorical or OOF-safe encoding.")
        if personality.missingness_level in {"medium", "high"}:
            personality.notes.append("Missingness may carry predictive signal.")
        threshold_summary = dict(runtime_context.get("threshold_optimization", {}) or {})
        calibration_summary = dict(runtime_context.get("calibration_summary", {}) or {})
        model_history = list(runtime_context.get("model_history", []) or [])
        repeated_paths = [str(item.get("family", item.get("model", ""))) for item in model_history if str(item.get("status", "")).lower() in {"failed", "repeat", "repeated"}]
        failed_paths = [str(item.get("family", item.get("model", ""))) for item in model_history if float(item.get("score", 0.0) or 0.0) < float(anchor.anchor_score or 0.0) - 0.02]
        promising_paths = [str(item.get("family", item.get("model", ""))) for item in model_history if float(item.get("score", 0.0) or 0.0) >= float(anchor.anchor_score or 0.0) - 0.01]
        stage3_evidence = dict(runtime_context.get("stage3_evidence", {}) or {})
        plateau = bool(stage3_evidence.get("plateau_evidence", runtime_context.get("plateau_evidence", False)))
        weakness = RunWeaknessProfile(
            primary_weakness="threshold_tuning_missing" if is_classification and not threshold_summary else "plateau_below_target" if plateau else "anchor_not_clear" if not anchor.is_strong_anchor else "bounded_search_needed",
            secondary_weaknesses=["missingness_signal"] if personality.missingness_level in {"medium", "high"} else [],
            failed_paths=failed_paths,
            repeated_paths=repeated_paths,
            promising_paths=promising_paths,
            calibration_needed=is_classification and not bool(calibration_summary.get("available", calibration_summary.get("calibrated", False))) and anchor.is_strong_anchor,
            threshold_tuning_needed=is_classification and not bool(threshold_summary.get("available", False)),
            data_repair_needed=personality.missingness_level in {"medium", "high"},
            feature_noise_risk=personality.noise_risk == "high" or personality.overfit_risk == "high",
            complexity_overuse_risk=anchor.is_strong_anchor or personality.neural_suitability == "low",
            stage3_candidate_needed=plateau and bool(runtime_context.get("best_score", anchor.anchor_score or 0.0) < runtime_context.get("target_score", 1.0)),
        )
        max_rounds = int(runtime_context.get("max_rounds", 12) or 12)
        current_round = int(runtime_context.get("current_round", 0) or 0)
        budget_remaining_ratio = max(0.0, 1.0 - (current_round / max_rounds if max_rounds else 0.0))
        budget_state = BudgetAwarenessState(
            budget_level="high" if budget_remaining_ratio > 0.6 else "medium" if budget_remaining_ratio > 0.25 else "low",
            max_rounds=max_rounds,
            current_round=current_round,
            runtime_seconds=float(runtime_context.get("runtime_seconds", 0.0) or 0.0),
            budget_remaining_ratio=round(budget_remaining_ratio, 4),
            cost_pressure="high" if budget_remaining_ratio < 0.2 else "medium" if budget_remaining_ratio < 0.45 else "low",
        )
        return TaskAwarenessContext(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            target_metric=target_metric,
            target_score=float(runtime_context.get("target_score", 0.0) or 0.0) if runtime_context.get("target_score") is not None else None,
            current_anchor=anchor,
            dataset_personality=personality,
            weakness_profile=weakness,
            budget_state=budget_state,
            threshold_optimization=threshold_summary,
            calibration_summary=calibration_summary,
            model_history=model_history,
            feature_history=list(runtime_context.get("feature_history", []) or []),
            boostables=list(runtime_context.get("boostables", []) or []),
            memory_hints=list(runtime_context.get("memory_hints", []) or []),
            stage3_evidence=stage3_evidence,
            loop_governor_evidence=dict(runtime_context.get("loop_governor_evidence", {}) or {}),
            supervisor_summary=dict(runtime_context.get("supervisor_summary", {}) or {}),
            recovery_summary=dict(runtime_context.get("recovery_summary", {}) or {}),
            artifacts=dict(runtime_context.get("artifacts", {}) or {}),
            warnings=list(runtime_context.get("warnings", []) or []),
        )

    def evaluate(self, context: TaskAwarenessContext) -> TaskAwarenessDecision:
        ctx = context.to_dict()
        failures = self.failure_catalog.classify(ctx)
        recommendations = self.skill_registry.recommend_for_context(ctx)
        candidate_actions = [
            "exploit_anchor",
            "calibrate_anchor",
            "tune_threshold",
            "limited_feature_repair",
            "bounded_classical_search",
            "reduce_model_breadth",
            "request_stage3_gate",
        ]
        best_action, action_scores = pick_best_action(candidate_actions, ctx)
        decision = best_action
        strategy_mode = "bounded_exploration"
        if best_action == "exploit_anchor":
            strategy_mode = "anchor_first"
        elif best_action in {"calibrate_anchor", "tune_threshold"}:
            strategy_mode = "calibration_first"
        elif best_action == "limited_feature_repair":
            strategy_mode = "data_repair_first"
        elif best_action == "request_stage3_gate":
            strategy_mode = "stage3_appeal"
        blocked_actions = sorted({blocked for item in recommendations[:4] for blocked in item.blocked_actions})
        reasons = [f"{key}={value:.3f}" for key, value in sorted(action_scores.items(), key=lambda item: item[1], reverse=True)[:3]]
        reasons.extend(item.reason for item in failures[:3])
        threshold_required = context.weakness_profile.threshold_tuning_needed
        calibration_required = context.weakness_profile.calibration_needed
        search_allowed = best_action in {"bounded_classical_search", "request_stage3_gate"} and not threshold_required
        feature_expansion_allowed = not context.weakness_profile.feature_noise_risk and best_action not in {"reduce_model_breadth", "exploit_anchor"}
        stage3_gate_recommended = best_action == "request_stage3_gate" and context.weakness_profile.stage3_candidate_needed
        stop_recommended = best_action == "request_stage3_gate" and not stage3_gate_recommended and context.budget_state.budget_level == "low"
        score_gap = (
            float(context.target_score or 0.0) - float(context.current_anchor.anchor_score or 0.0)
            if context.target_score is not None and context.current_anchor.anchor_score is not None
            else 0.0
        )
        late_stage_plateau = (
            context.weakness_profile.stage3_candidate_needed
            and bool(context.stage3_evidence.get("plateau_evidence", False))
            and context.budget_state.current_round >= max(3, context.budget_state.max_rounds // 2)
            and score_gap >= 0.03
        )
        if context.current_anchor.anchor_score is not None and context.target_score is not None and context.current_anchor.anchor_score >= context.target_score:
            decision = "stop_target_met"
            strategy_mode = "stop_or_export"
            stop_recommended = True
            reasons.insert(0, "Current trusted anchor already meets the target.")
        elif late_stage_plateau:
            decision = "request_stage3_gate"
            strategy_mode = "stage3_appeal"
            stage3_gate_recommended = True
            search_allowed = True
            reasons.insert(0, "Plateau evidence is strong enough to justify a Stage 3 gate review.")
        elif context.budget_state.budget_level == "low" and best_action not in {"exploit_anchor", "tune_threshold"}:
            decision = "stop_budget_exhausted" if context.budget_state.budget_remaining_ratio <= 0.05 else decision
            strategy_mode = "stop_or_export" if decision.startswith("stop_") else strategy_mode
            stop_recommended = decision.startswith("stop_")
        return TaskAwarenessDecision(
            run_id=context.run_id,
            stage=context.stage,
            decision=decision,
            strategy_mode=strategy_mode,
            current_anchor_action="exploit_anchor" if context.current_anchor.is_strong_anchor else "establish_anchor",
            next_best_action=best_action,
            complexity_level_allowed="low" if context.weakness_profile.complexity_overuse_risk else "medium",
            model_breadth_allowed="narrow" if context.current_anchor.is_strong_anchor else "bounded",
            threshold_tuning_required=threshold_required,
            calibration_required=calibration_required,
            feature_expansion_allowed=feature_expansion_allowed,
            search_allowed=search_allowed,
            stage3_gate_recommended=stage3_gate_recommended,
            stop_recommended=stop_recommended,
            reasons=reasons,
            blocked_actions=blocked_actions,
            recommended_agents=["Strategist", "Analyst"] if best_action != "request_stage3_gate" else ["Escalation", "GodSupervisor"],
            artifacts_to_write=[
                "task_awareness_report.json",
                "task_awareness_decision.json",
                "skill_hypothesis_registry.json",
                "failure_mode_catalog_snapshot.json",
            ],
            warnings=list(context.warnings),
        )

    def write_report(
        self,
        decision: TaskAwarenessDecision,
        output_dir: str | Path,
    ) -> Path:
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        path = output / "task_awareness_decision.json"
        path.write_text(json.dumps(decision.to_dict(), indent=2), encoding="utf-8")
        return path


def run_task_awareness_governor(
    runtime_context: Mapping[str, Any],
    output_dir: str | Path | None = None,
) -> TaskAwarenessReport:
    governor = TaskAwarenessGovernor()
    context = governor.build_context(runtime_context)
    decision = governor.evaluate(context)
    recommendations = [item.to_dict() for item in governor.skill_registry.recommend_for_context(context.to_dict())]
    failures = [item.to_dict() for item in governor.failure_catalog.classify(context.to_dict())]
    report = TaskAwarenessReport(
        context=context,
        decision=decision,
        skill_recommendations=recommendations,
        failure_mode_summary=failures,
        evidence_summary=list(runtime_context.get("evidence_summary", []) or []),
        warnings=list(context.warnings),
    )
    if output_dir is not None:
        memory = AwarenessMemory(output_dir)
        trace = AwarenessTrace(output_dir)
        memory.write_governor_decision(decision.to_dict())
        memory.write_report(report.to_dict())
        memory.write_registry_snapshot(governor.skill_registry.snapshot())
        memory.write_failure_catalog_snapshot({"catalog": governor.failure_catalog.snapshot()})
        snapshot = AwarenessMemorySnapshot(
            run_id=context.run_id,
            latest_decision=decision.to_dict(),
            evidence_count=len(report.evidence_summary),
            skill_registry_size=len(governor.skill_registry.hypotheses),
            warnings=list(report.warnings),
            artifacts={"task_awareness_decision_path": str(Path(output_dir) / "task_awareness_decision.json")},
        )
        memory.write_awareness_snapshot(snapshot)
        trace.write("awareness_context_built", context.run_id, context.to_dict())
        trace.write("dataset_personality_inferred", context.run_id, context.dataset_personality.to_dict())
        trace.write("anchor_state_detected", context.run_id, context.current_anchor.to_dict())
        trace.write("run_weakness_profile_built", context.run_id, context.weakness_profile.to_dict())
        trace.write("task_awareness_decision_created", context.run_id, decision.to_dict())
        trace.write("awareness_memory_written", context.run_id, report.to_dict())
    return report
