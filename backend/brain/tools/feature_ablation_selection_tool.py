"""
Vixana Brain V2 Feature Ablation Selection Tool.

This module creates an advisory feature ablation plan from privacy-safe
aggregate metadata.

It does not transform data.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate scores.
It does not mutate BestModelKeeper.

It only creates feature_ablation_selection_report.json.
"""

from __future__ import annotations

import json
import re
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


class FeatureAblationDecision(str, Enum):
    PLAN_READY = "plan_ready"
    SKIP = "skip"
    DEFER = "defer"
    BLOCKED = "blocked"


class AblationExperimentType(str, Enum):
    BASELINE_CONFIRMATION = "baseline_confirmation"
    DROP_LEAKAGE_RISK = "drop_leakage_risk"
    DROP_ID_LIKE = "drop_id_like"
    MISSINGNESS_INDICATORS = "missingness_indicators"
    CATEGORICAL_STRATEGY = "categorical_strategy"
    FEATURE_SELECTION = "feature_selection"
    GENERATED_FEATURES = "generated_features"
    PHYSICS_MATH_FEATURES = "physics_math_features"
    TEXT_LIKE_DROP_OR_HASH = "text_like_drop_or_hash"


class AblationRisk(str, Enum):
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
    "validation_predictions",
    "test_predictions",
    "test_preds",
    "submission_predictions",
    "row_level_probabilities",
    "probabilities",
    "leaderboard_feedback",
    "public_lb",
    "private_lb",
    "file_path",
    "filepath",
    "path",
    "absolute_path",
    "local_path",
    "dataset_filename",
    "filename",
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


SUSPICIOUS_VALUE_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\\\|D:\\\\|\\\\)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
}


@dataclass(frozen=True)
class FeatureAblationExperiment:
    experiment_id: str
    experiment_type: AblationExperimentType
    name: str
    reason: str
    priority: int
    risk: AblationRisk
    expected_gain: float = 0.0
    required_evidence: List[str] = field(default_factory=list)
    candidate_strategy: str = ""
    blocked_if: List[str] = field(default_factory=list)
    trace_events_to_write: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class FeatureAblationSelectionReport:
    run_id: str
    stage: StageName
    decision: FeatureAblationDecision
    reason: str
    confidence: float
    selected_experiments: List[FeatureAblationExperiment]
    skipped_experiments: List[JsonDict]
    required_evidence_missing: List[str]
    warnings: List[str]
    blocked_actions: List[JsonDict]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class FeatureAblationSelectionConfig:
    default_artifact_name: str = "feature_ablation_selection_report.json"
    many_features_threshold: int = 80
    high_missingness_pct: float = 10.0
    high_cardinality_count: int = 3


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.STAGE_2_MODELING


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _as_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value]
    return [str(value)]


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


def find_suspicious_values(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                next_path = f"{path}.{key}" if path else str(key)
                walk(value, next_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{path}[{idx}]")
        elif isinstance(obj, str):
            for pattern_name, pattern in SUSPICIOUS_VALUE_PATTERNS.items():
                if pattern.search(obj):
                    found.append(f"{path}:{pattern_name}")

    walk(payload)
    return found


def validate_privacy_safe_context(context: Mapping[str, Any]) -> JsonDict:
    forbidden = find_forbidden_context_keys(context)
    suspicious = find_suspicious_values(context)
    return {
        "passed": not forbidden and not suspicious,
        "forbidden_keys": forbidden,
        "suspicious_values": suspicious,
    }


class FeatureAblationSelectionTool:
    """Create a read-only plan for validation-safe feature ablation."""

    tool_name = "FeatureAblationSelectionTool"

    def __init__(self, config: Optional[FeatureAblationSelectionConfig] = None) -> None:
        self.config = config or FeatureAblationSelectionConfig()

    def decide(self, context: Mapping[str, Any]) -> FeatureAblationSelectionReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", context.get("current_stage", StageName.STAGE_2_MODELING.value)))
        privacy_check = validate_privacy_safe_context(context)

        if not privacy_check["passed"]:
            return FeatureAblationSelectionReport(
                run_id=run_id,
                stage=stage,
                decision=FeatureAblationDecision.BLOCKED,
                reason="Feature ablation selection blocked because privacy check failed.",
                confidence=0.99,
                selected_experiments=[],
                skipped_experiments=[],
                required_evidence_missing=[],
                warnings=["Context contains forbidden raw/private data."],
                blocked_actions=self._blocked_actions(),
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "feature_ablation_selection_started",
                    "feature_ablation_privacy_check_failed",
                    "feature_ablation_selection_blocked",
                ],
                privacy_check=privacy_check,
                keeper_safety=self._keeper_safety(),
            )

        selected: List[FeatureAblationExperiment] = []
        skipped: List[JsonDict] = []
        missing: List[str] = []
        warnings: List[str] = []

        validation_reliable = _safe_bool(context.get("validation_reliable", True), True)
        target_valid = _safe_bool(context.get("target_valid", True), True)
        leakage_unresolved = _safe_bool(context.get("critical_leakage_unresolved", False))
        n_features = _safe_int(context.get("n_features", context.get("n_cols", 0)))
        missingness_pct = _safe_float(context.get("missingness_pct", context.get("missingness_level_pct", 0.0)))
        high_cardinality_count = _safe_int(context.get("high_cardinality_count", 0))
        leakage_risk_features = _as_str_list(context.get("leakage_risk_features"))
        id_like_features = _as_str_list(context.get("id_like_features"))
        generated_features_available = _safe_bool(context.get("generated_features_available", False))
        physics_math_features_available = _safe_bool(context.get("physics_math_features_available", False))
        text_like_feature_count = _safe_int(context.get("text_like_feature_count", 0))

        if not target_valid:
            missing.append("target_valid")
            warnings.append("Target is not confirmed valid; ablation should wait for target repair.")
        if not validation_reliable:
            missing.append("validation_reliable")
            warnings.append("Validation is not reliable; ablation results would not be trustworthy.")
        if leakage_unresolved:
            warnings.append("Critical leakage is unresolved; leakage ablation should run before score trust.")

        selected.append(
            FeatureAblationExperiment(
                experiment_id="ablation_baseline_confirmation",
                experiment_type=AblationExperimentType.BASELINE_CONFIRMATION,
                name="Confirm raw baseline feature set",
                reason="Every ablation needs a comparable raw baseline on the same validation strategy.",
                priority=10,
                risk=AblationRisk.LOW,
                expected_gain=0.0,
                required_evidence=["validation_strategy", "baseline_candidate"],
                candidate_strategy="train_same_family_on_current_features",
                trace_events_to_write=["feature_ablation_baseline_selected"],
            )
        )

        if leakage_risk_features or leakage_unresolved:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_drop_leakage_risk",
                    experiment_type=AblationExperimentType.DROP_LEAKAGE_RISK,
                    name="Drop leakage-risk features",
                    reason="Leakage-like features can inflate validation and break real generalization.",
                    priority=20,
                    risk=AblationRisk.CRITICAL if leakage_unresolved else AblationRisk.HIGH,
                    expected_gain=0.0,
                    required_evidence=["leakage_report"],
                    candidate_strategy="drop_or_quarantine_leakage_risk_features",
                    blocked_if=["leakage_report_missing"],
                    trace_events_to_write=["feature_ablation_leakage_selected"],
                )
            )
        else:
            skipped.append({"experiment": "drop_leakage_risk", "reason": "No leakage-risk aggregate signal provided."})

        if id_like_features:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_drop_id_like",
                    experiment_type=AblationExperimentType.DROP_ID_LIKE,
                    name="Drop ID-like features",
                    reason="ID-like features often memorize rows instead of learning reusable signal.",
                    priority=30,
                    risk=AblationRisk.HIGH,
                    expected_gain=0.01,
                    required_evidence=["id_like_feature_summary"],
                    candidate_strategy="drop_id_like_features_and_compare",
                    trace_events_to_write=["feature_ablation_id_like_selected"],
                )
            )
        else:
            skipped.append({"experiment": "drop_id_like", "reason": "No ID-like aggregate signal provided."})

        if missingness_pct >= self.config.high_missingness_pct:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_missingness_indicators",
                    experiment_type=AblationExperimentType.MISSINGNESS_INDICATORS,
                    name="Test missingness indicators",
                    reason="Missingness level is high enough that null indicators may carry signal.",
                    priority=40,
                    risk=AblationRisk.MEDIUM,
                    expected_gain=0.01,
                    required_evidence=["missingness_report"],
                    candidate_strategy="compare_imputation_with_and_without_null_indicators",
                    trace_events_to_write=["feature_ablation_missingness_selected"],
                )
            )
        else:
            skipped.append({"experiment": "missingness_indicators", "reason": "Missingness aggregate signal is low."})

        if high_cardinality_count >= self.config.high_cardinality_count:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_categorical_strategy",
                    experiment_type=AblationExperimentType.CATEGORICAL_STRATEGY,
                    name="Compare categorical encoding strategies",
                    reason="High-cardinality categorical features need validation-safe encoding comparison.",
                    priority=50,
                    risk=AblationRisk.HIGH,
                    expected_gain=0.015,
                    required_evidence=["categorical_encoding_decision_report"],
                    candidate_strategy="compare_native_ordinal_hashing_or_fold_safe_encoding",
                    trace_events_to_write=["feature_ablation_categorical_selected"],
                )
            )
        else:
            skipped.append({"experiment": "categorical_strategy", "reason": "High-cardinality categorical signal is not strong."})

        if n_features >= self.config.many_features_threshold:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_feature_selection",
                    experiment_type=AblationExperimentType.FEATURE_SELECTION,
                    name="Feature selection ablation",
                    reason="Many features can dilute signal or increase overfit risk.",
                    priority=60,
                    risk=AblationRisk.MEDIUM,
                    expected_gain=0.01,
                    required_evidence=["feature_count_summary"],
                    candidate_strategy="compare_full_features_vs_safe_feature_selection",
                    trace_events_to_write=["feature_ablation_selection_selected"],
                )
            )
        else:
            skipped.append({"experiment": "feature_selection", "reason": "Feature count does not require broad selection ablation."})

        if generated_features_available:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_generated_features",
                    experiment_type=AblationExperimentType.GENERATED_FEATURES,
                    name="Generated feature ablation",
                    reason="Generated features must prove they improve validation before promotion.",
                    priority=70,
                    risk=AblationRisk.MEDIUM,
                    expected_gain=0.01,
                    required_evidence=["generated_feature_report"],
                    candidate_strategy="compare_raw_vs_generated_features_same_family",
                    trace_events_to_write=["feature_ablation_generated_selected"],
                )
            )
        else:
            skipped.append({"experiment": "generated_features", "reason": "No generated-feature summary provided."})

        if physics_math_features_available:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_physics_math_features",
                    experiment_type=AblationExperimentType.PHYSICS_MATH_FEATURES,
                    name="Physics/math feature ablation",
                    reason="Physics/math features must beat the raw feature baseline before promotion.",
                    priority=80,
                    risk=AblationRisk.MEDIUM,
                    expected_gain=0.01,
                    required_evidence=["physics_math_report"],
                    candidate_strategy="compare_raw_vs_physics_augmented_same_family",
                    trace_events_to_write=["feature_ablation_physics_math_selected"],
                )
            )
        else:
            skipped.append({"experiment": "physics_math_features", "reason": "No strong physics/math feature signal provided."})

        if text_like_feature_count > 0:
            selected.append(
                FeatureAblationExperiment(
                    experiment_id="ablation_text_like_drop_or_hash",
                    experiment_type=AblationExperimentType.TEXT_LIKE_DROP_OR_HASH,
                    name="Text-like feature handling ablation",
                    reason="Text-like columns should not leak private payloads and need safe aggregate handling.",
                    priority=90,
                    risk=AblationRisk.HIGH,
                    expected_gain=0.0,
                    required_evidence=["text_like_feature_summary"],
                    candidate_strategy="compare_drop_text_like_vs_safe_hashing_if_enabled",
                    blocked_if=["raw_text_detected"],
                    trace_events_to_write=["feature_ablation_text_like_selected"],
                )
            )

        decision = FeatureAblationDecision.PLAN_READY
        reason = "Feature ablation plan is ready."
        confidence = 0.88
        if missing:
            decision = FeatureAblationDecision.DEFER
            reason = "Feature ablation should wait for required validation/target evidence."
            confidence = 0.74
        elif not selected:
            decision = FeatureAblationDecision.SKIP
            reason = "No feature ablation candidates were selected from aggregate metadata."
            confidence = 0.72

        return FeatureAblationSelectionReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            confidence=confidence,
            selected_experiments=selected,
            skipped_experiments=skipped,
            required_evidence_missing=sorted(set(missing)),
            warnings=sorted(set(warnings)),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "feature_ablation_selection_started",
                "feature_ablation_privacy_checked",
                "feature_ablation_candidates_ranked",
                "feature_ablation_selection_report_written",
                "feature_ablation_selection_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: FeatureAblationSelectionReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> FeatureAblationSelectionReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_from_feature_ablation_tool",
                "reason": "FeatureAblationSelectionTool only selects experiments; training happens in Stage 2/3 executors.",
                "risk": "critical",
            },
            {
                "action": "promote_from_feature_ablation_tool",
                "reason": "Promotion must go through BestModelKeeper only.",
                "risk": "critical",
            },
            {
                "action": "export_from_feature_ablation_tool",
                "reason": "FeatureAblationSelectionTool cannot export models.",
                "risk": "critical",
            },
            {
                "action": "mutate_keeper_from_feature_ablation_tool",
                "reason": "FeatureAblationSelectionTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "use_raw_or_private_data",
                "reason": "Feature ablation planning must use aggregate metadata only.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "can_mutate_scores": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = FeatureAblationSelectionTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "AblationExperimentType",
    "AblationRisk",
    "FeatureAblationDecision",
    "FeatureAblationExperiment",
    "FeatureAblationSelectionConfig",
    "FeatureAblationSelectionReport",
    "FeatureAblationSelectionTool",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "run_tool",
    "validate_privacy_safe_context",
]
