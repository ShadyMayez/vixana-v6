"""
Vixana Brain V2 categorical encoding decision tool.

This module creates a safe categorical encoding plan from privacy-safe aggregate
metadata.

It does not transform data.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.

The output is advisory and must be tested later through Stage 2 validation and
feature ablation.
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


class EncodingDecisionStatus(str, Enum):
    SELECT = "select"
    SKIP = "skip"
    DEFER = "defer"
    BLOCK = "block"


class EncodingStrategy(str, Enum):
    ONE_HOT = "one_hot"
    ORDINAL = "ordinal"
    FREQUENCY = "frequency"
    HASHING = "hashing"
    NATIVE_CATEGORICAL = "native_categorical"
    FOLD_SAFE_TARGET = "fold_safe_target"
    MISSING_TOKEN = "missing_token"
    DROP_OR_ABLATE_ID_LIKE = "drop_or_ablate_id_like"
    LEAVE_UNCHANGED = "leave_unchanged"


class EncodingRisk(str, Enum):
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
    "file_path",
    "filepath",
    "path",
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
    "raw_text",
    "free_text_payload",
}


@dataclass(frozen=True)
class CategoricalColumnProfile:
    column_name: str
    dtype: str = "category"
    unique_count: int = 0
    unique_ratio: float = 0.0
    missing_pct: float = 0.0
    is_high_cardinality: bool = False
    is_id_like: bool = False
    is_target_like: bool = False
    avg_token_length: Optional[float] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ColumnEncodingDecision:
    column_name: str
    status: EncodingDecisionStatus
    primary_strategy: EncodingStrategy
    fallback_strategy: Optional[EncodingStrategy]
    reason: str
    risk: EncodingRisk
    confidence: float
    expected_gain: float = 0.0
    requires_fold_safe_validation: bool = False
    requires_ablation: bool = False
    requires_leakage_review: bool = False
    warnings: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    trace_events_to_write: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class CategoricalEncodingPlan:
    run_id: str
    stage: StageName
    task_type: str
    decision: str
    confidence: float
    reason: str
    column_decisions: List[ColumnEncodingDecision]
    model_family_recommendations: List[str]
    ablation_requirements: List[JsonDict]
    blocked_actions: List[JsonDict]
    warnings: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class CategoricalEncodingConfig:
    low_cardinality_max_unique: int = 20
    medium_cardinality_max_unique: int = 100
    high_cardinality_unique_ratio: float = 0.30
    max_one_hot_total_features: int = 200
    missing_indicator_threshold_pct: float = 5.0
    id_like_unique_ratio_threshold: float = 0.90
    min_rows_for_target_encoding: int = 500
    default_artifact_name: str = "categorical_encoding_decision_report.json"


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


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def validate_privacy_safe_context(context: Mapping[str, Any]) -> None:
    forbidden = find_forbidden_context_keys(context)
    if forbidden:
        raise ValueError(
            "CategoricalEncodingDecisionTool received forbidden privacy-sensitive key(s): "
            + ", ".join(forbidden)
        )


def build_column_profiles(context: Mapping[str, Any]) -> List[CategoricalColumnProfile]:
    """
    Build column profiles from aggregate metadata.

    Supported input shapes:

    1. column_profiles:
       [
         {"column_name": "School", "unique_count": 300, "missing_pct": 0.0}
       ]

    2. categorical_columns + high_cardinality_columns + missing_pct_by_column:
       {
         "categorical_columns": ["School"],
         "high_cardinality_columns": ["School"],
         "missing_pct_by_column": {"School": 0.0},
         "unique_count_by_column": {"School": 300}
       }
    """

    profiles: List[CategoricalColumnProfile] = []

    raw_profiles = context.get("column_profiles")
    if isinstance(raw_profiles, list):
        for item in raw_profiles:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("column_name") or item.get("name") or "").strip()
            if not name:
                continue
            profiles.append(
                CategoricalColumnProfile(
                    column_name=name,
                    dtype=str(item.get("dtype", "category")),
                    unique_count=_safe_int(item.get("unique_count", 0)),
                    unique_ratio=_safe_float(item.get("unique_ratio", 0.0)),
                    missing_pct=_safe_float(item.get("missing_pct", 0.0)),
                    is_high_cardinality=_safe_bool(item.get("is_high_cardinality", False)),
                    is_id_like=_safe_bool(item.get("is_id_like", False)),
                    is_target_like=_safe_bool(item.get("is_target_like", False)),
                    avg_token_length=(
                        _safe_float(item.get("avg_token_length"))
                        if item.get("avg_token_length") is not None
                        else None
                    ),
                    notes=[str(x) for x in item.get("notes", []) or []],
                )
            )
        return profiles

    categorical_columns = [str(x) for x in context.get("categorical_columns", []) or []]
    high_cardinality = set(str(x) for x in context.get("high_cardinality_columns", []) or [])
    id_like_columns = set(str(x) for x in context.get("id_like_columns", []) or [])
    target_like_columns = set(str(x) for x in context.get("target_like_columns", []) or [])

    unique_counts = context.get("unique_count_by_column", {}) or {}
    unique_ratios = context.get("unique_ratio_by_column", {}) or {}
    missing_pct = context.get("missing_pct_by_column", {}) or {}
    dtypes = context.get("dtypes", {}) or {}

    for name in categorical_columns:
        profiles.append(
            CategoricalColumnProfile(
                column_name=name,
                dtype=str(dtypes.get(name, "category")) if isinstance(dtypes, Mapping) else "category",
                unique_count=_safe_int(unique_counts.get(name, 0)) if isinstance(unique_counts, Mapping) else 0,
                unique_ratio=_safe_float(unique_ratios.get(name, 0.0)) if isinstance(unique_ratios, Mapping) else 0.0,
                missing_pct=_safe_float(missing_pct.get(name, 0.0)) if isinstance(missing_pct, Mapping) else 0.0,
                is_high_cardinality=name in high_cardinality,
                is_id_like=name in id_like_columns,
                is_target_like=name in target_like_columns,
            )
        )

    return profiles


class CategoricalEncodingDecisionTool:
    """
    Decide categorical encoding strategy from safe metadata.

    This tool creates a plan only. Actual encoding must happen in a later
    executor and must be validation-safe.
    """

    tool_name = "CategoricalEncodingDecisionTool"

    def __init__(self, config: Optional[CategoricalEncodingConfig] = None) -> None:
        self.config = config or CategoricalEncodingConfig()

    def decide(self, context: Mapping[str, Any]) -> CategoricalEncodingPlan:
        validate_privacy_safe_context(context)

        run_id = str(context.get("run_id", "unknown_run"))
        stage = StageName(str(context.get("stage", StageName.STAGE_1_DATA_REASONING.value)))
        task_type = str(context.get("task_type", "unknown"))
        n_rows = _safe_int(context.get("n_rows", 0))
        target_encoding_fold_safe = _safe_bool(context.get("target_encoding_fold_safe", False))
        available_families = set(str(x) for x in context.get("available_model_families", []) or [])
        profiles = build_column_profiles(context)

        if not profiles:
            return CategoricalEncodingPlan(
                run_id=run_id,
                stage=stage,
                task_type=task_type,
                decision="skip",
                confidence=0.95,
                reason="No categorical columns found in privacy-safe profile.",
                column_decisions=[],
                model_family_recommendations=[],
                ablation_requirements=[],
                blocked_actions=[],
                warnings=[],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "categorical_encoding_decision_started",
                    "categorical_encoding_no_columns",
                    "categorical_encoding_decision_completed",
                ],
                keeper_safety=self._keeper_safety(),
            )

        column_decisions = [
            self._decide_column(
                profile=profile,
                n_rows=n_rows,
                task_type=task_type,
                available_families=available_families,
                target_encoding_fold_safe=target_encoding_fold_safe,
            )
            for profile in profiles
        ]

        blocked_actions = self._blocked_actions(column_decisions, target_encoding_fold_safe)
        ablation_requirements = self._ablation_requirements(column_decisions)
        warnings = self._warnings(column_decisions)
        model_family_recommendations = self._model_family_recommendations(column_decisions, available_families)

        global_decision = "encoding_plan_ready"
        confidence = 0.86
        reason = "Categorical encoding plan created from privacy-safe aggregate metadata."

        if any(dec.status == EncodingDecisionStatus.BLOCK for dec in column_decisions):
            global_decision = "blocked_until_review"
            confidence = 0.92
            reason = "One or more categorical columns require leakage/ID review before modeling."

        return CategoricalEncodingPlan(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            decision=global_decision,
            confidence=confidence,
            reason=reason,
            column_decisions=column_decisions,
            model_family_recommendations=model_family_recommendations,
            ablation_requirements=ablation_requirements,
            blocked_actions=blocked_actions,
            warnings=warnings,
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "categorical_encoding_decision_started",
                "categorical_columns_profiled",
                "categorical_encoding_strategy_selected",
                "categorical_encoding_ablation_requirements_created",
                "categorical_encoding_decision_report_written",
                "categorical_encoding_decision_completed",
            ],
            keeper_safety=self._keeper_safety(),
        )

    def save_plan(self, plan: CategoricalEncodingPlan, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(plan.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> CategoricalEncodingPlan:
        plan = self.decide(context)
        self.save_plan(plan, output_dir)
        return plan

    def _decide_column(
        self,
        *,
        profile: CategoricalColumnProfile,
        n_rows: int,
        task_type: str,
        available_families: set[str],
        target_encoding_fold_safe: bool,
    ) -> ColumnEncodingDecision:
        name = profile.column_name
        unique_count = max(0, profile.unique_count)
        unique_ratio = max(0.0, profile.unique_ratio)
        missing_pct = max(0.0, profile.missing_pct)

        if profile.is_target_like:
            return ColumnEncodingDecision(
                column_name=name,
                status=EncodingDecisionStatus.BLOCK,
                primary_strategy=EncodingStrategy.LEAVE_UNCHANGED,
                fallback_strategy=None,
                reason="Column appears target-like and requires leakage investigation before encoding.",
                risk=EncodingRisk.CRITICAL,
                confidence=0.95,
                requires_leakage_review=True,
                warnings=["Target-like categorical column blocked until leakage review."],
                risk_flags=["target_derived_feature_risk", "must_ablate_not_blind_drop"],
                trace_events_to_write=["categorical_target_like_blocked"],
            )

        if profile.is_id_like or unique_ratio >= self.config.id_like_unique_ratio_threshold:
            return ColumnEncodingDecision(
                column_name=name,
                status=EncodingDecisionStatus.BLOCK,
                primary_strategy=EncodingStrategy.DROP_OR_ABLATE_ID_LIKE,
                fallback_strategy=None,
                reason="Column appears ID-like or almost unique; encoding it may leak identity/split information.",
                risk=EncodingRisk.HIGH,
                confidence=0.9,
                requires_ablation=True,
                requires_leakage_review=True,
                warnings=["ID-like categorical column must be reviewed/ablated, not blindly encoded."],
                risk_flags=["id_column_risk", "must_ablate_not_blind_drop"],
                trace_events_to_write=["categorical_id_like_blocked"],
            )

        if unique_count <= 0:
            return ColumnEncodingDecision(
                column_name=name,
                status=EncodingDecisionStatus.DEFER,
                primary_strategy=EncodingStrategy.MISSING_TOKEN,
                fallback_strategy=EncodingStrategy.LEAVE_UNCHANGED,
                reason="Unique count is unavailable; defer exact encoding choice until more profile evidence exists.",
                risk=EncodingRisk.MEDIUM,
                confidence=0.65,
                warnings=["Missing unique-count metadata."],
                risk_flags=["missing_evidence"],
                trace_events_to_write=["categorical_encoding_deferred_missing_unique_count"],
            )

        if unique_count <= 2:
            strategy = EncodingStrategy.ORDINAL
            reason = "Binary categorical column can use simple ordinal/binary encoding if mapping is stored."
            risk = EncodingRisk.LOW
            requires_ablation = False
        elif unique_count <= self.config.low_cardinality_max_unique:
            strategy = EncodingStrategy.ONE_HOT
            reason = "Low-cardinality categorical column is suitable for one-hot encoding."
            risk = EncodingRisk.LOW
            requires_ablation = False
        elif unique_count <= self.config.medium_cardinality_max_unique:
            strategy = EncodingStrategy.ONE_HOT
            reason = "Medium-cardinality column can use one-hot if total feature budget allows; otherwise frequency encoding."
            risk = EncodingRisk.MEDIUM
            requires_ablation = True
        else:
            if "CatBoost" in available_families or "catboost" in available_families:
                strategy = EncodingStrategy.NATIVE_CATEGORICAL
                reason = "High-cardinality column should prefer native categorical handling for CatBoost when available."
            elif target_encoding_fold_safe and n_rows >= self.config.min_rows_for_target_encoding:
                strategy = EncodingStrategy.FOLD_SAFE_TARGET
                reason = "High-cardinality column may use fold-safe target encoding because safe implementation is declared available."
            else:
                strategy = EncodingStrategy.FREQUENCY
                reason = "High-cardinality column should use frequency encoding by default; unsafe full-data target encoding is blocked."
            risk = EncodingRisk.HIGH
            requires_ablation = True

        warnings: List[str] = []
        risk_flags: List[str] = []

        fallback = None
        if strategy == EncodingStrategy.ONE_HOT and unique_count > self.config.low_cardinality_max_unique:
            fallback = EncodingStrategy.FREQUENCY
            warnings.append("One-hot may create many features; frequency fallback should be considered.")
            risk_flags.append("one_hot_feature_growth")

        if strategy == EncodingStrategy.FOLD_SAFE_TARGET:
            risk_flags.append("target_encoding_must_be_fold_safe")
        elif unique_count > self.config.medium_cardinality_max_unique:
            risk_flags.append("full_data_target_encoding_blocked")

        if missing_pct >= self.config.missing_indicator_threshold_pct:
            warnings.append("Column has missing values; missing token or indicator should be included and ablated.")
            risk_flags.append("missingness_indicator_ablation_required")

        if profile.is_high_cardinality or unique_ratio >= self.config.high_cardinality_unique_ratio:
            risk_flags.append("high_cardinality")

        return ColumnEncodingDecision(
            column_name=name,
            status=EncodingDecisionStatus.SELECT,
            primary_strategy=strategy,
            fallback_strategy=fallback,
            reason=reason,
            risk=risk,
            confidence=0.84,
            expected_gain=0.01 if requires_ablation else 0.0,
            requires_fold_safe_validation=strategy == EncodingStrategy.FOLD_SAFE_TARGET,
            requires_ablation=requires_ablation or bool(risk_flags),
            requires_leakage_review=False,
            warnings=warnings,
            risk_flags=risk_flags,
            trace_events_to_write=["categorical_column_encoding_decided"],
        )

    def _ablation_requirements(self, decisions: List[ColumnEncodingDecision]) -> List[JsonDict]:
        requirements: List[JsonDict] = []
        for decision in decisions:
            if decision.requires_ablation:
                requirements.append(
                    {
                        "column_name": decision.column_name,
                        "primary_strategy": decision.primary_strategy.value,
                        "compare_against": "raw_or_current_baseline",
                        "validation_requirement": "Use the same validation split and fit encoders only on train folds.",
                        "risk_flags": list(decision.risk_flags),
                        "promotion_rule": "BestModelKeeper only",
                    }
                )
        return requirements

    def _blocked_actions(
        self,
        decisions: List[ColumnEncodingDecision],
        target_encoding_fold_safe: bool,
    ) -> List[JsonDict]:
        blocked: List[JsonDict] = [
            {
                "action": "full_data_target_encoding",
                "reason": "Target encoding must be fold-safe and fit only inside training folds.",
                "required_evidence_to_unblock": ["target_encoding_fold_safe=true"],
                "risk_flags": ["target_encoding_must_be_fold_safe"],
            }
        ]

        if not target_encoding_fold_safe:
            blocked.append(
                {
                    "action": "target_encoding",
                    "reason": "Fold-safe target encoding is not declared available.",
                    "required_evidence_to_unblock": ["fold_safe_target_encoding_executor_exists"],
                    "risk_flags": ["full_data_target_encoding_blocked"],
                }
            )

        for decision in decisions:
            if decision.status == EncodingDecisionStatus.BLOCK:
                blocked.append(
                    {
                        "action": f"encode_column:{decision.column_name}",
                        "reason": decision.reason,
                        "required_evidence_to_unblock": [
                            "LeakageInvestigatorTool review",
                            "FeatureAblationSelectionTool plan",
                        ],
                        "risk_flags": list(decision.risk_flags),
                    }
                )

        return blocked

    def _warnings(self, decisions: List[ColumnEncodingDecision]) -> List[str]:
        warnings: List[str] = []
        for decision in decisions:
            warnings.extend(decision.warnings)
        if any(dec.primary_strategy == EncodingStrategy.FOLD_SAFE_TARGET for dec in decisions):
            warnings.append("Fold-safe target encoding must be verified by the executor.")
        if any("high_cardinality" in dec.risk_flags for dec in decisions):
            warnings.append("High-cardinality encoding must be validated by ablation.")
        return sorted(set(warnings))

    def _model_family_recommendations(
        self,
        decisions: List[ColumnEncodingDecision],
        available_families: set[str],
    ) -> List[str]:
        has_high_cardinality = any("high_cardinality" in dec.risk_flags for dec in decisions)
        recommendations: List[str] = []

        if has_high_cardinality:
            if "CatBoost" in available_families or "catboost" in available_families:
                recommendations.append("Prefer CatBoost/native categorical candidate for high-cardinality columns.")
            else:
                recommendations.append("Consider adding CatBoost candidate if available; otherwise use safe frequency/hashing.")

        if any(dec.primary_strategy == EncodingStrategy.ONE_HOT for dec in decisions):
            recommendations.append("One-hot strategy is suitable for linear/tree baselines when feature budget allows.")

        if any(dec.primary_strategy == EncodingStrategy.FREQUENCY for dec in decisions):
            recommendations.append("Frequency encoding should be compared against one-hot/native categorical alternatives.")

        return recommendations

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    """
    Convenience function for future executor integration.

    If output_dir is provided, writes categorical_encoding_decision_report.json.
    """

    tool = CategoricalEncodingDecisionTool()
    plan = tool.decide(context)
    if output_dir is not None:
        tool.save_plan(plan, output_dir)
    return plan.to_dict()


__all__ = [
    "CategoricalColumnProfile",
    "CategoricalEncodingConfig",
    "CategoricalEncodingDecisionTool",
    "CategoricalEncodingPlan",
    "ColumnEncodingDecision",
    "EncodingDecisionStatus",
    "EncodingRisk",
    "EncodingStrategy",
    "build_column_profiles",
    "find_forbidden_context_keys",
    "run_tool",
    "validate_privacy_safe_context",
]
