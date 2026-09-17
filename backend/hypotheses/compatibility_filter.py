from __future__ import annotations

import dataclasses
import json
import re
import time
from pathlib import Path
from typing import Any, Mapping

from .catalog_registry import get_unified_hypothesis_catalog
from .schemas import (
    DatasetProfileSignals,
    HypothesisTemplate,
    validate_template_safety,
)

COMPATIBILITY_REPORT_ARTIFACT = "hypothesis_compatibility_report.json"
COMPATIBILITY_TRACE_ARTIFACT = "hypothesis_selection_trace.jsonl"
DEFAULT_MAX_RETURNED = 50

TIER_ORDER = {
    "tier_0_fast_baseline": 0,
    "tier_1_strong_classical": 1,
    "tier_2_extended_variations": 2,
    "tier_3_advanced_hpo": 3,
    "tier_4_stage_3_neural_advanced": 4,
}

PRIORITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "avoid": 4,
}

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_REGEX = re.compile(r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b")
PATH_REGEX = re.compile(r"(?:/home/|/usr/|/var/|/tmp/|[A-Za-z]:\\)")


def _safe_text(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _enum_or_str(value: object) -> str:
    if value is None:
        return ""
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _get_profile_value(profile: object, keys: list[str]) -> Any:
    if profile is None:
        return None
    for k in keys:
        if isinstance(profile, dict):
            if k in profile:
                return profile[k]
        else:
            if hasattr(profile, k):
                return getattr(profile, k)
    return None


def contains_private_pattern(value: object) -> bool:
    text = str(value)
    if EMAIL_REGEX.search(text):
        return True
    if PHONE_REGEX.search(text):
        return True
    if PATH_REGEX.search(text):
        return True

    lower_text = text.lower()
    for word in ["api_key", "api-key", "apikey", "password", "secret", "api_token", "auth_token", "access_token"]:
        if word in lower_text:
            return True

    for csv_file in ["train.csv", "test.csv", "submission.csv"]:
        if csv_file in lower_text:
            return True

    for term in [
        "raw_rows",
        "raw_target_values",
        "raw_predictions",
        "row_level_probabilities",
        "submission_predictions",
        "unredacted_stdout",
        "unredacted_stderr",
    ]:
        if term in lower_text:
            return True

    return False


def infer_problem_signals_from_profile(
    dataset_profile: Mapping[str, Any] | DatasetProfileSignals | None
) -> list[str]:
    signals = []
    if not dataset_profile:
        return signals

    n_rows = _get_profile_value(dataset_profile, ["n_rows", "row_count", "num_rows"])
    if n_rows is not None:
        if n_rows < 1000:
            signals.append("small_dataset")
        elif n_rows > 100000:
            signals.append("large_dataset")

    n_features = _get_profile_value(dataset_profile, ["n_features", "feature_count", "num_features"])
    if n_features is not None:
        if n_features > 100:
            signals.append("many_features")

    numeric_count = _get_profile_value(dataset_profile, ["numeric_feature_count"])
    if numeric_count is not None and numeric_count > 0:
        signals.append("numeric_features")

    cat_count = _get_profile_value(dataset_profile, ["categorical_feature_count"])
    if cat_count is not None and cat_count > 0:
        signals.append("categorical_features")

    high_card = _get_profile_value(dataset_profile, ["high_cardinality_feature_count"])
    if high_card is not None and high_card > 0:
        signals.append("high_cardinality")

    missing_ratio = _get_profile_value(dataset_profile, ["missingness_ratio", "missing_value_ratio"])
    max_missing = _get_profile_value(dataset_profile, ["max_missingness_ratio"])
    if missing_ratio is not None and missing_ratio > 0.0:
        signals.append("missing_values")
        if missing_ratio > 0.3:
            signals.append("high_missingness")
    elif max_missing is not None and max_missing > 0.4:
        signals.append("missing_values")
        signals.append("high_missingness")

    imbalance = _get_profile_value(dataset_profile, ["class_imbalance_ratio"])
    minority = _get_profile_value(dataset_profile, ["minority_class_ratio"])
    if imbalance is not None and imbalance > 0.0:
        signals.append("class_imbalance")
    elif minority is not None and minority < 0.3:
        signals.append("class_imbalance")

    outlier = _get_profile_value(dataset_profile, ["outlier_ratio"])
    if outlier is not None and outlier > 0.05:
        signals.append("outliers")

    skewed = _get_profile_value(dataset_profile, ["skewed_numeric_count"])
    if skewed is not None and skewed > 0:
        signals.append("skewed_numeric")

    dt_count = _get_profile_value(dataset_profile, ["datetime_feature_count"])
    if dt_count is not None and dt_count > 0:
        signals.append("datetime_features")

    text_count = _get_profile_value(dataset_profile, ["text_like_feature_count"])
    if text_count is not None and text_count > 0:
        signals.append("text_like_features")

    sparse_ratio = _get_profile_value(dataset_profile, ["sparse_feature_ratio"])
    if sparse_ratio is not None and sparse_ratio > 0.3:
        signals.append("sparse_features")

    return list(set(signals))


@dataclasses.dataclass
class CompatibilityScoreBreakdown:
    task_score: float = 1.0
    stage_score: float = 1.0
    signal_score: float = 1.0
    data_shape_score: float = 1.0
    missingness_score: float = 1.0
    categorical_score: float = 1.0
    imbalance_score: float = 1.0
    budget_score: float = 1.0
    dependency_score: float = 1.0
    gate_score: float = 1.0
    history_score: float = 1.0
    safety_score: float = 1.0
    final_score: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class ScoredHypothesis:
    hypothesis_id: str
    name: str
    stage: str
    tier: str
    kind: str
    decision: str
    priority: str
    score: float
    score_breakdown: CompatibilityScoreBreakdown
    matched_signals: list[str]
    missing_signals: list[str]
    blockers: list[str]
    reasons: list[str]
    warnings: list[str]
    estimated_cost: float
    expected_gain: float
    requires_stage_3_gate: bool
    requires_optional_dependency: bool
    optional_dependencies: list[str]
    keeper_rule: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "name": self.name,
            "stage": self.stage,
            "tier": self.tier,
            "kind": self.kind,
            "decision": self.decision,
            "priority": self.priority,
            "score": self.score,
            "score_breakdown": self.score_breakdown.to_dict(),
            "matched_signals": self.matched_signals,
            "missing_signals": self.missing_signals,
            "blockers": self.blockers,
            "reasons": self.reasons,
            "warnings": self.warnings,
            "estimated_cost": self.estimated_cost,
            "expected_gain": self.expected_gain,
            "requires_stage_3_gate": self.requires_stage_3_gate,
            "requires_optional_dependency": self.requires_optional_dependency,
            "optional_dependencies": self.optional_dependencies,
            "keeper_rule": self.keeper_rule,
        }


@dataclasses.dataclass
class HypothesisCompatibilityReport:
    run_id: str
    stage: str
    task_type: str
    selected_count: int
    blocked_count: int
    weak_match_count: int
    total_catalog_count: int
    top_hypotheses: list[ScoredHypothesis]
    blocked_hypotheses: list[ScoredHypothesis]
    warnings: list[str]
    artifacts_to_write: list[str]
    trace_events_to_write: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "stage": self.stage,
            "task_type": self.task_type,
            "selected_count": self.selected_count,
            "blocked_count": self.blocked_count,
            "weak_match_count": self.weak_match_count,
            "total_catalog_count": self.total_catalog_count,
            "top_hypotheses": [h.to_dict() for h in self.top_hypotheses],
            "blocked_hypotheses": [h.to_dict() for h in self.blocked_hypotheses],
            "warnings": self.warnings,
            "artifacts_to_write": self.artifacts_to_write,
            "trace_events_to_write": self.trace_events_to_write,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class CompatibilityFilterConfig:
    allow_unavailable_optional_dependencies: bool = True
    block_duplicate_hypotheses: bool = True
    max_returned: int = DEFAULT_MAX_RETURNED

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


class HypothesisCompatibilityFilter:
    def __init__(self, config: CompatibilityFilterConfig | None = None) -> None:
        self.config = config or CompatibilityFilterConfig()

    def score_template(
        self,
        template: HypothesisTemplate,
        dataset_profile: Mapping[str, Any] | DatasetProfileSignals | None = None,
        prepared_data_contract: Mapping[str, Any] | None = None,
        stage: str | None = None,
        task_type: str | None = None,
        problem_signals: list[str] | None = None,
        stage_3_gate_passed: bool = False,
        optional_dependencies_available: list[str] | None = None,
        previous_candidate_signatures: list[str] | None = None,
        remaining_budget: Mapping[str, Any] | None = None,
    ) -> ScoredHypothesis:
        blockers = []
        reasons = []
        warnings = []

        # 1. Standard variables preparation
        req_stage_str = _enum_or_str(stage)
        req_task_str = _enum_or_str(task_type)
        t_stage_str = _enum_or_str(template.stage)
        t_kind_str = _enum_or_str(template.kind)
        t_tier_str = _enum_or_str(template.tier)

        # 2. Basic safety validations
        safety_warnings = validate_template_safety(template)
        if safety_warnings:
            blockers.append("safety_validation_failed")
            reasons.append(f"Safety violations found: {safety_warnings}")

        if template.keeper_rule != "BestModelKeeper only":
            blockers.append("invalid_keeper_rule")
            reasons.append("Keeper rule must be 'BestModelKeeper only'")

        if template.execution_authority != "scheduler_only":
            blockers.append("invalid_execution_authority")
            reasons.append("Execution authority must be 'scheduler_only'")

        # Privacy risk scanning
        has_leak = contains_private_pattern(template.description)
        for val in template.recommended_if + template.blocked_if:
            if contains_private_pattern(val):
                has_leak = True
        if has_leak:
            blockers.append("privacy_risk_detected")
            reasons.append("Privacy leak pattern found in template text")

        # 3. Stage 3 gate check
        if template.requires_stage_3_gate and not stage_3_gate_passed:
            blockers.append("stage_3_gate_not_passed")
            reasons.append("Stage 3 gate not passed for Neural/Advanced candidate")

        # 4. Optional dependencies check
        missing_deps = []
        if template.requires_optional_dependency:
            avail = set(optional_dependencies_available or [])
            missing_deps = [d for d in template.optional_dependencies if d not in avail]
            if missing_deps:
                warnings.append(f"Missing optional dependencies: {missing_deps}")
                if not self.config.allow_unavailable_optional_dependencies:
                    blockers.append("missing_optional_dependencies")
                    reasons.append(f"Unavailable required packages: {missing_deps}")

        # 5. Task type compatibility
        if req_task_str and template.task_types:
            t_types = {_enum_or_str(tt) for tt in template.task_types}
            if req_task_str not in t_types:
                blockers.append("incompatible_task_type")
                reasons.append(f"Task type {req_task_str} not supported by template task types {t_types}")

        # 6. Stage-specific rules
        if req_stage_str == "stage_1_data_reasoning":
            non_stage1_kinds = {
                "model_selection", "hpo_space", "calibration", "threshold_tuning",
                "ensemble", "neural_architecture", "neural_training", "stage_3_advanced"
            }
            if t_kind_str in non_stage1_kinds:
                blockers.append("blocked_in_stage_1")
                reasons.append("Model selection and training are blocked in Stage 1")

        # 7. Prepared data contract validation
        is_valid_contract = False
        if prepared_data_contract:
            def get_val(obj, key):
                if isinstance(obj, dict):
                    return obj.get(key)
                return getattr(obj, key, None)
            if get_val(prepared_data_contract, "valid") is True:
                is_valid_contract = True
            elif get_val(prepared_data_contract, "contract") and get_val(get_val(prepared_data_contract, "contract"), "valid") is True:
                is_valid_contract = True
            elif get_val(prepared_data_contract, "minimum_stage_2_contract") and get_val(get_val(prepared_data_contract, "minimum_stage_2_contract"), "valid") is True:
                is_valid_contract = True
            elif get_val(prepared_data_contract, "stage_1_contract") and get_val(get_val(prepared_data_contract, "stage_1_contract"), "valid") is True:
                is_valid_contract = True

        is_model_candidate = t_stage_str in {"stage_2_modeling", "stage_3_advanced_lab"} and t_kind_str not in {
            "preprocessing", "missingness", "categorical_encoding", "scaling", "feature_engineering", "feature_selection"
        }
        if is_model_candidate and not is_valid_contract:
            blockers.append("prepared_data_contract_missing_or_invalid")
            reasons.append("Stage 2/3 model selection requires a valid prepared data contract")

        # 8. Duplicate candidate checking
        is_duplicate = False
        if previous_candidate_signatures and template.hypothesis_id in previous_candidate_signatures:
            is_duplicate = True
            if self.config.block_duplicate_hypotheses:
                blockers.append("duplicate_hypothesis")
                reasons.append("Hypothesis was already evaluated and duplicates are blocked")

        # ======================================
        # SCORING FACTOR CALCULATIONS (0.0 to 1.0)
        # ======================================
        task_score = 0.0 if "incompatible_task_type" in blockers else 1.0
        stage_score = 0.0 if "blocked_in_stage_1" in blockers else (0.9 if t_stage_str == "cross_stage" else 1.0)
        gate_score = 0.0 if "stage_3_gate_not_passed" in blockers else 1.0
        dependency_score = 0.0 if "missing_optional_dependencies" in blockers else (0.5 if missing_deps else 1.0)
        safety_score = 0.0 if "safety_validation_failed" in blockers else (0.5 if safety_warnings else 1.0)

        # 1. Signals matching score
        matched_signals = []
        missing_signals = []
        t_sigs = [_enum_or_str(s) for s in template.problem_signals]
        req_sigs = [_enum_or_str(s) for s in (problem_signals or [])]

        if t_sigs:
            for s in t_sigs:
                if s in req_sigs:
                    matched_signals.append(s)
                else:
                    missing_signals.append(s)
            signal_score = len(matched_signals) / len(t_sigs) if matched_signals else 0.2
        else:
            signal_score = 0.8  # Generic templates are highly useful baselines

        # 2. Data shape compatibility
        data_shape_score = 1.0
        n_rows = _get_profile_value(dataset_profile, ["n_rows", "row_count", "num_rows"])
        if n_rows is not None and n_rows > 0:
            if n_rows < 1000 and "large_dataset" in t_sigs:
                data_shape_score = 0.3
            elif n_rows > 100000 and "small_dataset" in t_sigs:
                data_shape_score = 0.3

        # 3. Missingness check
        missingness_score = 1.0
        if "missing_values" in req_sigs:
            if "missing_values" in t_sigs or t_kind_str == "missingness":
                missingness_score = 1.0
            else:
                missingness_score = 0.7

        # 4. Categorical check
        categorical_score = 1.0
        if "categorical_features" in req_sigs:
            if "categorical_features" in t_sigs or t_kind_str == "categorical_encoding":
                categorical_score = 1.0
            else:
                categorical_score = 0.7

        # 5. Imbalance check
        imbalance_score = 1.0
        if "class_imbalance" in req_sigs:
            if "class_imbalance" in t_sigs or "imbalance" in template.hypothesis_id:
                imbalance_score = 1.0
            else:
                imbalance_score = 0.7

        # 6. Budget score penalty
        budget_score = 1.0
        if remaining_budget:
            time_budget = remaining_budget.get("time_budget_seconds", 9999)
            if time_budget < 300 and template.estimated_cost >= 4.0:
                budget_score = 0.4
            elif time_budget < 100 and template.estimated_cost >= 2.5:
                budget_score = 0.2

        # 7. Previous history check
        history_score = 0.0 if "duplicate_hypothesis" in blockers else (0.3 if is_duplicate else 1.0)

        # Final Score Aggregation
        if blockers:
            final_score = 0.0
        else:
            gating_prod = task_score * stage_score * gate_score * dependency_score * safety_score
            avg_factors = (
                signal_score
                + data_shape_score
                + missingness_score
                + categorical_score
                + imbalance_score
                + budget_score
                + history_score
            ) / 7.0
            final_score = round(gating_prod * avg_factors, 4)

        # Map score to Decision & Priority
        if blockers:
            decision = "blocked"
            priority = "avoid"
        else:
            if final_score >= 0.80:
                decision = "compatible"
                if len(matched_signals) >= 3 or "baseline" in template.hypothesis_id:
                    priority = "critical"
                else:
                    priority = "high"
            elif final_score >= 0.60:
                decision = "compatible"
                priority = "medium"
            elif final_score >= 0.40:
                decision = "weak_match"
                priority = "low"
            else:
                decision = "weak_match"
                priority = "avoid"

        return ScoredHypothesis(
            hypothesis_id=template.hypothesis_id,
            name=template.name,
            stage=t_stage_str,
            tier=t_tier_str,
            kind=t_kind_str,
            decision=decision,
            priority=priority,
            score=final_score,
            score_breakdown=CompatibilityScoreBreakdown(
                task_score=task_score,
                stage_score=stage_score,
                signal_score=signal_score,
                data_shape_score=data_shape_score,
                missingness_score=missingness_score,
                categorical_score=categorical_score,
                imbalance_score=imbalance_score,
                budget_score=budget_score,
                dependency_score=dependency_score,
                gate_score=gate_score,
                history_score=history_score,
                safety_score=safety_score,
                final_score=final_score,
            ),
            matched_signals=matched_signals,
            missing_signals=missing_signals,
            blockers=blockers,
            reasons=reasons,
            warnings=warnings,
            estimated_cost=template.estimated_cost,
            expected_gain=template.expected_gain,
            requires_stage_3_gate=template.requires_stage_3_gate,
            requires_optional_dependency=template.requires_optional_dependency,
            optional_dependencies=template.optional_dependencies,
            keeper_rule=template.keeper_rule,
        )

    def rank(
        self,
        templates: list[HypothesisTemplate] | None = None,
        dataset_profile: Mapping[str, Any] | DatasetProfileSignals | None = None,
        prepared_data_contract: Mapping[str, Any] | None = None,
        stage: str | None = None,
        task_type: str | None = None,
        problem_signals: list[str] | None = None,
        stage_3_gate_passed: bool = False,
        optional_dependencies_available: list[str] | None = None,
        previous_candidate_signatures: list[str] | None = None,
        remaining_budget: Mapping[str, Any] | None = None,
        max_returned: int | None = None,
    ) -> HypothesisCompatibilityReport:
        if templates is None:
            templates = get_unified_hypothesis_catalog()

        # Infer signals if missing
        inferred = []
        if problem_signals is None:
            inferred = infer_problem_signals_from_profile(dataset_profile)
            problem_signals = inferred

        scored_list = []
        for t in templates:
            scored = self.score_template(
                template=t,
                dataset_profile=dataset_profile,
                prepared_data_contract=prepared_data_contract,
                stage=stage,
                task_type=task_type,
                problem_signals=problem_signals,
                stage_3_gate_passed=stage_3_gate_passed,
                optional_dependencies_available=optional_dependencies_available,
                previous_candidate_signatures=previous_candidate_signatures,
                remaining_budget=remaining_budget,
            )
            scored_list.append(scored)

        # Sort ranked hypotheses:
        # 1. blocked last
        # 2. final score descending
        # 3. priority (critical -> high -> medium -> low -> avoid)
        # 4. lower tier first
        # 5. lower estimated cost first
        # 6. hypothesis id
        def sort_key(scored_hyp: ScoredHypothesis):
            is_blocked = (scored_hyp.decision == "blocked")
            score_desc = -scored_hyp.score
            prio_val = PRIORITY_ORDER.get(scored_hyp.priority, 9)
            tier_val = TIER_ORDER.get(scored_hyp.tier, 99)
            cost_val = scored_hyp.estimated_cost
            hyp_id = scored_hyp.hypothesis_id
            return (is_blocked, score_desc, prio_val, tier_val, cost_val, hyp_id)

        sorted_scored = sorted(scored_list, key=sort_key)

        top_list = []
        blocked_list = []
        weak_match_count = 0

        for h in sorted_scored:
            if h.decision == "blocked":
                blocked_list.append(h)
            else:
                top_list.append(h)
                if h.decision == "weak_match":
                    weak_match_count += 1

        # Truncate top list by max_returned
        limit = max_returned if max_returned is not None else self.config.max_returned
        truncated_top = top_list[:limit]

        # Generate trace events
        trace_events = []
        for sh in sorted_scored:
            trace_events.append(json.dumps({
                "run_id": _safe_text(_get_profile_value(dataset_profile, ["run_id"])) or "unknown",
                "hypothesis_id": sh.hypothesis_id,
                "decision": sh.decision,
                "score": sh.score,
                "priority": sh.priority,
                "timestamp": time.time(),
            }))

        warnings_report = []
        for h in top_list:
            for w in h.warnings:
                warnings_report.append(f"[{h.hypothesis_id}] {w}")

        return HypothesisCompatibilityReport(
            run_id=_safe_text(_get_profile_value(dataset_profile, ["run_id"])) or "unknown",
            stage=_enum_or_str(stage),
            task_type=_enum_or_str(task_type),
            selected_count=len(top_list),
            blocked_count=len(blocked_list),
            weak_match_count=weak_match_count,
            total_catalog_count=len(templates),
            top_hypotheses=truncated_top,
            blocked_hypotheses=blocked_list,
            warnings=list(set(warnings_report)),
            artifacts_to_write=[COMPATIBILITY_REPORT_ARTIFACT, COMPATIBILITY_TRACE_ARTIFACT],
            trace_events_to_write=trace_events,
            keeper_safety={
                "promotion_rule": "BestModelKeeper only",
                "validation_authority": "BestModelKeeper",
                "execution_authority": "scheduler_only",
            },
        )

    def save_report(self, report: HypothesisCompatibilityReport, output_dir: str | Path) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        report_path = p_dir / COMPATIBILITY_REPORT_ARTIFACT
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)

        trace_path = p_dir / COMPATIBILITY_TRACE_ARTIFACT
        with open(trace_path, "w", encoding="utf-8") as f:
            for ev in report.trace_events_to_write:
                f.write(ev + "\n")

        return report_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> HypothesisCompatibilityReport:
        dataset_profile = context.get("dataset_profile")
        prepared_data_contract = context.get("prepared_data_contract")
        stage = context.get("stage")
        task_type = context.get("task_type")
        problem_signals = context.get("problem_signals")
        stage_3_gate_passed = context.get("stage_3_gate_passed", False)
        optional_dependencies_available = context.get("optional_dependencies_available")
        previous_candidate_signatures = context.get("previous_candidate_signatures")
        remaining_budget = context.get("remaining_budget")
        max_returned = context.get("max_returned")

        report = self.rank(
            dataset_profile=dataset_profile,
            prepared_data_contract=prepared_data_contract,
            stage=stage,
            task_type=task_type,
            problem_signals=problem_signals,
            stage_3_gate_passed=stage_3_gate_passed,
            optional_dependencies_available=optional_dependencies_available,
            previous_candidate_signatures=previous_candidate_signatures,
            remaining_budget=remaining_budget,
            max_returned=max_returned,
        )
        self.save_report(report, output_dir)
        return report


def score_hypothesis_compatibility(
    template: HypothesisTemplate,
    dataset_profile: Mapping[str, Any] | DatasetProfileSignals | None = None,
    prepared_data_contract: Mapping[str, Any] | None = None,
    stage: str | None = None,
    task_type: str | None = None,
    problem_signals: list[str] | None = None,
    stage_3_gate_passed: bool = False,
    optional_dependencies_available: list[str] | None = None,
    previous_candidate_signatures: list[str] | None = None,
    remaining_budget: Mapping[str, Any] | None = None,
) -> ScoredHypothesis:
    f = HypothesisCompatibilityFilter()
    return f.score_template(
        template=template,
        dataset_profile=dataset_profile,
        prepared_data_contract=prepared_data_contract,
        stage=stage,
        task_type=task_type,
        problem_signals=problem_signals,
        stage_3_gate_passed=stage_3_gate_passed,
        optional_dependencies_available=optional_dependencies_available,
        previous_candidate_signatures=previous_candidate_signatures,
        remaining_budget=remaining_budget,
    )


def rank_hypotheses_for_context(context: Mapping[str, Any]) -> HypothesisCompatibilityReport:
    f = HypothesisCompatibilityFilter()
    dataset_profile = context.get("dataset_profile")
    prepared_data_contract = context.get("prepared_data_contract")
    stage = context.get("stage")
    task_type = context.get("task_type")
    problem_signals = context.get("problem_signals")
    stage_3_gate_passed = context.get("stage_3_gate_passed", False)
    optional_dependencies_available = context.get("optional_dependencies_available")
    previous_candidate_signatures = context.get("previous_candidate_signatures")
    remaining_budget = context.get("remaining_budget")
    max_returned = context.get("max_returned")

    return f.rank(
        dataset_profile=dataset_profile,
        prepared_data_contract=prepared_data_contract,
        stage=stage,
        task_type=task_type,
        problem_signals=problem_signals,
        stage_3_gate_passed=stage_3_gate_passed,
        optional_dependencies_available=optional_dependencies_available,
        previous_candidate_signatures=previous_candidate_signatures,
        remaining_budget=remaining_budget,
        max_returned=max_returned,
    )


def run_tool(context: Mapping[str, Any] | None = None, output_dir: str | Path | None = None) -> dict[str, Any]:
    ctx = context or {}
    f = HypothesisCompatibilityFilter()

    dataset_profile = ctx.get("dataset_profile")
    prepared_data_contract = ctx.get("prepared_data_contract")
    stage = ctx.get("stage")
    task_type = ctx.get("task_type")
    problem_signals = ctx.get("problem_signals")
    stage_3_gate_passed = ctx.get("stage_3_gate_passed", False)
    optional_dependencies_available = ctx.get("optional_dependencies_available")
    previous_candidate_signatures = ctx.get("previous_candidate_signatures")
    remaining_budget = ctx.get("remaining_budget")
    max_returned = ctx.get("max_returned")

    report = f.rank(
        dataset_profile=dataset_profile,
        prepared_data_contract=prepared_data_contract,
        stage=stage,
        task_type=task_type,
        problem_signals=problem_signals,
        stage_3_gate_passed=stage_3_gate_passed,
        optional_dependencies_available=optional_dependencies_available,
        previous_candidate_signatures=previous_candidate_signatures,
        remaining_budget=remaining_budget,
        max_returned=max_returned,
    )

    if output_dir:
        f.save_report(report, output_dir)

    return report.to_dict()
