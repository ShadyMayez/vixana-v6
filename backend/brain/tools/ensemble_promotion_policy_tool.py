"""
Vixana Brain V2 Ensemble Promotion Policy Tool.

This module decides whether ensemble/blending experiments are safe to try.

It does not train ensembles.
It does not blend predictions.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.

It only creates an advisory ensemble_promotion_policy_report.json.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

try:
    from backend.brain.messages import StageName, to_json_safe, utc_now_iso
except Exception:  # pragma: no cover
    from datetime import datetime, timezone

    class StageName(str, Enum):
        STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
        STAGE_2_MODELING = "stage_2_modeling"
        STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
        CROSS_STAGE = "cross_stage"

    def utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def to_json_safe(value: Any) -> Any:
        if isinstance(value, Enum):
            return value.value
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if is_dataclass(value):
            return to_json_safe(asdict(value))
        if isinstance(value, Mapping):
            return {str(k): to_json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [to_json_safe(v) for v in value]
        return str(value)


JsonDict = Dict[str, Any]


class EnsembleDecision(str, Enum):
    PLAN_READY = "plan_ready"
    SKIP = "skip"
    DEFER = "defer"
    BLOCKED = "blocked"


class EnsembleStrategy(str, Enum):
    SOFT_VOTING = "soft_voting"
    HARD_VOTING = "hard_voting"
    SIMPLE_AVERAGE = "simple_average"
    WEIGHTED_AVERAGE = "weighted_average"
    RANK_AVERAGE = "rank_average"
    STACKING = "stacking"
    CALIBRATED_BLEND = "calibrated_blend"


class EnsembleRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


FORBIDDEN_CONTEXT_KEYS = {
    "raw_rows",
    "rows",
    "sample_rows",
    "samples",
    "raw_target_values",
    "target_values",
    "raw_predictions",
    "predictions",
    "test_predictions",
    "test_preds",
    "submission_predictions",
    "leaderboard_feedback",
    "public_lb",
    "private_lb",
    "file_path",
    "filepath",
    "path",
    "absolute_path",
    "local_path",
    "secret",
    "secrets",
    "token",
    "api_key",
    "apikey",
    "password",
    "email",
    "phone",
    "address",
    "unique_ids",
    "identifiers",
    "uuid",
    "guid",
    "raw_text",
    "free_text_payload",
}


@dataclass(frozen=True)
class CandidateSummary:
    candidate_id: str
    family: str
    score: Optional[float]
    metric: str
    rank: Optional[int] = None
    status: str = "trained"
    has_oof_predictions: bool = False
    has_validation_predictions: bool = False
    has_probabilities: bool = False
    same_validation_strategy: bool = True
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class EnsembleExperimentPlan:
    experiment_id: str
    strategy: EnsembleStrategy
    name: str
    description: str
    candidate_ids: List[str]
    validation_requirement: str
    risk: EnsembleRisk
    priority: str
    expected_gain: float = 0.0
    can_be_promotion_candidate: bool = True
    requires_oof_predictions: bool = False
    requires_probabilities: bool = False
    blocked_if: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    trace_events_to_write: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class EnsemblePromotionPolicyReport:
    run_id: str
    stage: StageName
    decision: EnsembleDecision
    reason: str
    confidence: float
    metric: str
    greater_is_better: bool
    validation_strategy: str
    current_best_score: Optional[float]
    current_best_candidate_id: Optional[str]
    valid_candidate_count: int
    candidate_summaries: List[CandidateSummary]
    ensemble_experiments: List[EnsembleExperimentPlan]
    blocked_actions: List[JsonDict]
    warnings: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class EnsemblePromotionPolicyConfig:
    default_artifact_name: str = "ensemble_promotion_policy_report.json"
    min_candidates: int = 2
    max_candidates_per_ensemble: int = 5
    close_score_tolerance: float = 0.03


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.STAGE_2_MODELING


def _safe_float_or_none(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _safe_int_or_none(value: Any) -> Optional[int]:
    try:
        if value is None:
            return None
        return int(value)
    except Exception:
        return None


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def find_forbidden_context_keys(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, prefix: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                key_str = str(key)
                key_norm = key_str.lower().strip()
                full_path = f"{prefix}.{key_str}" if prefix else key_str
                if key_norm in FORBIDDEN_CONTEXT_KEYS:
                    found.append(full_path)
                walk(value, full_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{prefix}[{idx}]")

    walk(payload)
    return found


def validate_privacy_safe_context(context: Mapping[str, Any]) -> None:
    forbidden = find_forbidden_context_keys(context)
    if forbidden:
        raise ValueError(
            "EnsemblePromotionPolicyTool received forbidden privacy-sensitive key(s): "
            + ", ".join(forbidden)
        )


def metric_greater_is_better(metric: str) -> bool:
    text = metric.lower().strip()
    lower_is_better_markers = [
        "loss",
        "logloss",
        "log_loss",
        "rmse",
        "mse",
        "mae",
        "error",
        "rmsle",
        "mape",
    ]
    return not any(marker in text for marker in lower_is_better_markers)


def parse_candidate_summaries(context: Mapping[str, Any]) -> List[CandidateSummary]:
    raw = context.get("candidate_summaries", context.get("candidates", [])) or []
    if not isinstance(raw, list):
        return []

    candidates: List[CandidateSummary] = []

    for item in raw:
        if not isinstance(item, Mapping):
            continue

        candidate_id = str(item.get("candidate_id", item.get("id", ""))).strip()
        if not candidate_id:
            continue

        candidates.append(
            CandidateSummary(
                candidate_id=candidate_id,
                family=str(item.get("family", item.get("model_family", "unknown"))),
                score=_safe_float_or_none(item.get("score", item.get("validation_score"))),
                metric=str(item.get("metric", context.get("metric", "unknown"))),
                rank=_safe_int_or_none(item.get("rank")),
                status=str(item.get("status", "trained")),
                has_oof_predictions=_safe_bool(item.get("has_oof_predictions", False)),
                has_validation_predictions=_safe_bool(item.get("has_validation_predictions", False)),
                has_probabilities=_safe_bool(item.get("has_probabilities", False)),
                same_validation_strategy=_safe_bool(item.get("same_validation_strategy", True), True),
                warnings=[str(x) for x in item.get("warnings", []) or []],
            )
        )

    return candidates


def sort_candidates(
    candidates: List[CandidateSummary],
    *,
    greater_is_better: bool,
) -> List[CandidateSummary]:
    valid = [c for c in candidates if c.score is not None]

    def score_key(candidate: CandidateSummary) -> float:
        assert candidate.score is not None
        return candidate.score

    return sorted(valid, key=score_key, reverse=greater_is_better)


class EnsemblePromotionPolicyTool:
    """Create safe ensemble experiment policy."""

    tool_name = "EnsemblePromotionPolicyTool"

    def __init__(self, config: Optional[EnsemblePromotionPolicyConfig] = None) -> None:
        self.config = config or EnsemblePromotionPolicyConfig()

    def decide(self, context: Mapping[str, Any]) -> EnsemblePromotionPolicyReport:
        validate_privacy_safe_context(context)

        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", StageName.STAGE_2_MODELING.value))
        metric = str(context.get("metric", "unknown"))
        greater_is_better = _safe_bool(
            context.get("greater_is_better", metric_greater_is_better(metric)),
            metric_greater_is_better(metric),
        )
        validation_strategy = str(context.get("validation_strategy", "unknown"))
        validation_strategy_selected = _safe_bool(context.get("validation_strategy_selected", False))
        validation_reliable = _safe_bool(context.get("validation_reliable", True), True)
        target_valid = _safe_bool(context.get("target_valid", True), True)
        task_type = str(context.get("task_type", "unknown")).lower()
        current_best_score = _safe_float_or_none(context.get("current_best_score"))
        current_best_candidate_id = (
            str(context.get("current_best_candidate_id"))
            if context.get("current_best_candidate_id") is not None
            else None
        )

        candidates = parse_candidate_summaries(context)
        valid_candidates = [
            c
            for c in candidates
            if c.status in {"trained", "promotion_candidate", "best", "trained_not_promoted"}
            and c.score is not None
        ]

        warnings: List[str] = []
        blocked_actions = self._default_blocked_actions()

        if not target_valid:
            return self._blocked(
                run_id=run_id,
                stage=stage,
                metric=metric,
                greater_is_better=greater_is_better,
                validation_strategy=validation_strategy,
                current_best_score=current_best_score,
                current_best_candidate_id=current_best_candidate_id,
                candidates=candidates,
                reason="Target is invalid; ensemble policy cannot be planned safely.",
                blocked_actions=blocked_actions,
            )

        if not validation_strategy_selected:
            return self._defer(
                run_id=run_id,
                stage=stage,
                metric=metric,
                greater_is_better=greater_is_better,
                validation_strategy=validation_strategy,
                current_best_score=current_best_score,
                current_best_candidate_id=current_best_candidate_id,
                candidates=candidates,
                reason="Validation strategy is missing. Ensemble comparison requires reliable validation.",
                warning="Run ValidationStrategyTool first.",
                blocked_actions=blocked_actions,
            )

        if len(valid_candidates) < self.config.min_candidates:
            return EnsemblePromotionPolicyReport(
                run_id=run_id,
                stage=stage,
                decision=EnsembleDecision.SKIP,
                reason="Fewer than two valid trained candidates are available for ensemble planning.",
                confidence=0.9,
                metric=metric,
                greater_is_better=greater_is_better,
                validation_strategy=validation_strategy,
                current_best_score=current_best_score,
                current_best_candidate_id=current_best_candidate_id,
                valid_candidate_count=len(valid_candidates),
                candidate_summaries=candidates,
                ensemble_experiments=[],
                blocked_actions=blocked_actions,
                warnings=[],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "ensemble_policy_started",
                    "ensemble_policy_skipped_not_enough_candidates",
                    "ensemble_policy_report_written",
                    "ensemble_policy_completed",
                ],
                keeper_safety=self._keeper_safety(),
            )

        if not validation_reliable:
            warnings.append("Validation is marked unreliable; ensemble scores may be unstable.")

        if any(not c.same_validation_strategy for c in valid_candidates):
            warnings.append("Some candidates used different validation strategies; fair ensemble comparison may be blocked.")
            blocked_actions.append(
                {
                    "action": "ensemble_candidates_from_incompatible_validation",
                    "reason": "Candidates must use comparable validation strategy or OOF predictions.",
                    "risk": "high",
                }
            )

        top_candidates = sort_candidates(valid_candidates, greater_is_better=greater_is_better)[
            : self.config.max_candidates_per_ensemble
        ]

        experiments = self._build_experiments(
            task_type=task_type,
            candidates=top_candidates,
            validation_reliable=validation_reliable,
        )

        if not experiments:
            return self._defer(
                run_id=run_id,
                stage=stage,
                metric=metric,
                greater_is_better=greater_is_better,
                validation_strategy=validation_strategy,
                current_best_score=current_best_score,
                current_best_candidate_id=current_best_candidate_id,
                candidates=candidates,
                reason="Candidates exist, but no safe ensemble experiment could be planned.",
                warning="Need validation predictions, OOF predictions, or probability outputs depending on strategy.",
                blocked_actions=blocked_actions,
            )

        return EnsemblePromotionPolicyReport(
            run_id=run_id,
            stage=stage,
            decision=EnsembleDecision.PLAN_READY,
            reason="Safe ensemble experiment policy created from aggregate candidate metadata.",
            confidence=0.84,
            metric=metric,
            greater_is_better=greater_is_better,
            validation_strategy=validation_strategy,
            current_best_score=current_best_score,
            current_best_candidate_id=current_best_candidate_id,
            valid_candidate_count=len(valid_candidates),
            candidate_summaries=candidates,
            ensemble_experiments=experiments,
            blocked_actions=blocked_actions,
            warnings=sorted(set(warnings)),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "ensemble_policy_started",
                "candidate_summaries_checked",
                "ensemble_safety_rules_checked",
                "ensemble_experiments_planned",
                "ensemble_policy_report_written",
                "ensemble_policy_completed",
            ],
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: EnsemblePromotionPolicyReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> EnsemblePromotionPolicyReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _build_experiments(
        self,
        *,
        task_type: str,
        candidates: List[CandidateSummary],
        validation_reliable: bool,
    ) -> List[EnsembleExperimentPlan]:
        experiments: List[EnsembleExperimentPlan] = []
        candidate_ids = [c.candidate_id for c in candidates]

        has_validation_predictions = all(c.has_validation_predictions for c in candidates)
        has_oof_predictions = all(c.has_oof_predictions for c in candidates)
        has_probabilities = all(c.has_probabilities for c in candidates)

        if has_validation_predictions:
            experiments.append(
                EnsembleExperimentPlan(
                    experiment_id="ens_simple_average_001",
                    strategy=EnsembleStrategy.SIMPLE_AVERAGE,
                    name="Simple average blend",
                    description="Average validation predictions from top diverse candidates.",
                    candidate_ids=candidate_ids,
                    validation_requirement="Compare against current BestModelKeeper model using the same validation strategy.",
                    risk=EnsembleRisk.MEDIUM if validation_reliable else EnsembleRisk.HIGH,
                    priority="medium",
                    expected_gain=0.01,
                    can_be_promotion_candidate=validation_reliable,
                    risk_flags=["ensemble_must_compare_to_keeper", "same_validation_required"],
                    trace_events_to_write=["ensemble_simple_average_planned"],
                )
            )

            experiments.append(
                EnsembleExperimentPlan(
                    experiment_id="ens_weighted_average_001",
                    strategy=EnsembleStrategy.WEIGHTED_AVERAGE,
                    name="Weighted average blend",
                    description="Use validation-safe weights based on candidate rank/score, not test feedback.",
                    candidate_ids=candidate_ids,
                    validation_requirement="Weights must be selected using validation-safe evidence only.",
                    risk=EnsembleRisk.HIGH,
                    priority="low",
                    expected_gain=0.01,
                    can_be_promotion_candidate=validation_reliable,
                    risk_flags=[
                        "no_test_set_blending",
                        "weights_must_be_validation_safe",
                        "ensemble_must_compare_to_keeper",
                    ],
                    trace_events_to_write=["ensemble_weighted_average_planned"],
                )
            )

        if "classification" in task_type and has_probabilities:
            experiments.append(
                EnsembleExperimentPlan(
                    experiment_id="ens_soft_voting_001",
                    strategy=EnsembleStrategy.SOFT_VOTING,
                    name="Soft voting ensemble",
                    description="Average class probabilities from probability-capable classification candidates.",
                    candidate_ids=candidate_ids,
                    validation_requirement="Probability outputs must come from validation-safe predictions.",
                    risk=EnsembleRisk.MEDIUM,
                    priority="medium",
                    expected_gain=0.01,
                    can_be_promotion_candidate=validation_reliable,
                    requires_probabilities=True,
                    risk_flags=["probability_outputs_required", "ensemble_must_compare_to_keeper"],
                    trace_events_to_write=["ensemble_soft_voting_planned"],
                )
            )

        if has_oof_predictions:
            experiments.append(
                EnsembleExperimentPlan(
                    experiment_id="ens_stacking_001",
                    strategy=EnsembleStrategy.STACKING,
                    name="OOF stacking candidate",
                    description="Use out-of-fold predictions to train a simple meta-model in a validation-safe way.",
                    candidate_ids=candidate_ids,
                    validation_requirement="Stacking must use OOF predictions only and must never train meta-model on test predictions.",
                    risk=EnsembleRisk.HIGH,
                    priority="low",
                    expected_gain=0.02,
                    can_be_promotion_candidate=validation_reliable,
                    requires_oof_predictions=True,
                    blocked_if=["oof_predictions_missing", "validation_unreliable"],
                    risk_flags=[
                        "stacking_requires_oof_predictions",
                        "no_test_set_blending",
                        "meta_model_must_be_validation_safe",
                    ],
                    trace_events_to_write=["ensemble_stacking_planned"],
                )
            )

        return experiments

    def _default_blocked_actions(self) -> List[JsonDict]:
        return [
            {
                "action": "promote_ensemble_directly",
                "reason": "Ensemble can only become a promotion candidate; BestModelKeeper decides.",
                "risk": "critical",
            },
            {
                "action": "blend_test_predictions_for_selection",
                "reason": "Test predictions or leaderboard feedback must not be used to select ensemble weights.",
                "risk": "critical",
            },
            {
                "action": "overwrite_keeper_with_ensemble",
                "reason": "BestModelKeeper is the only promotion authority.",
                "risk": "critical",
            },
            {
                "action": "hide_individual_candidate_scores",
                "reason": "Individual model scores must remain visible beside ensemble results.",
                "risk": "high",
            },
        ]

    def _blocked(
        self,
        *,
        run_id: str,
        stage: StageName,
        metric: str,
        greater_is_better: bool,
        validation_strategy: str,
        current_best_score: Optional[float],
        current_best_candidate_id: Optional[str],
        candidates: List[CandidateSummary],
        reason: str,
        blocked_actions: List[JsonDict],
    ) -> EnsemblePromotionPolicyReport:
        return EnsemblePromotionPolicyReport(
            run_id=run_id,
            stage=stage,
            decision=EnsembleDecision.BLOCKED,
            reason=reason,
            confidence=0.95,
            metric=metric,
            greater_is_better=greater_is_better,
            validation_strategy=validation_strategy,
            current_best_score=current_best_score,
            current_best_candidate_id=current_best_candidate_id,
            valid_candidate_count=0,
            candidate_summaries=candidates,
            ensemble_experiments=[],
            blocked_actions=blocked_actions,
            warnings=[reason],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "ensemble_policy_started",
                "ensemble_policy_blocked",
                "ensemble_policy_report_written",
            ],
            keeper_safety=self._keeper_safety(),
        )

    def _defer(
        self,
        *,
        run_id: str,
        stage: StageName,
        metric: str,
        greater_is_better: bool,
        validation_strategy: str,
        current_best_score: Optional[float],
        current_best_candidate_id: Optional[str],
        candidates: List[CandidateSummary],
        reason: str,
        warning: str,
        blocked_actions: List[JsonDict],
    ) -> EnsemblePromotionPolicyReport:
        return EnsemblePromotionPolicyReport(
            run_id=run_id,
            stage=stage,
            decision=EnsembleDecision.DEFER,
            reason=reason,
            confidence=0.82,
            metric=metric,
            greater_is_better=greater_is_better,
            validation_strategy=validation_strategy,
            current_best_score=current_best_score,
            current_best_candidate_id=current_best_candidate_id,
            valid_candidate_count=len(candidates),
            candidate_summaries=candidates,
            ensemble_experiments=[],
            blocked_actions=blocked_actions,
            warnings=[warning],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "ensemble_policy_started",
                "ensemble_policy_deferred",
                "ensemble_policy_report_written",
            ],
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = EnsemblePromotionPolicyTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "CandidateSummary",
    "EnsembleDecision",
    "EnsembleExperimentPlan",
    "EnsemblePromotionPolicyConfig",
    "EnsemblePromotionPolicyReport",
    "EnsemblePromotionPolicyTool",
    "EnsembleRisk",
    "EnsembleStrategy",
    "find_forbidden_context_keys",
    "metric_greater_is_better",
    "parse_candidate_summaries",
    "run_tool",
    "sort_candidates",
    "validate_privacy_safe_context",
]
