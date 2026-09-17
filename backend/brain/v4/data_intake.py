from __future__ import annotations

import importlib.util
import json
from dataclasses import asdict, dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

import pandas as pd
from pandas.api.types import is_numeric_dtype

from backend.agents.target_guard import TargetGuard


@dataclass
class DataIntakeResult:
    cleaned_df: pd.DataFrame
    target_status: str
    repair_applied: bool
    repair_message: str
    task_subtype: str
    blocked: bool
    block_reason: str
    artifacts: dict[str, str] = field(default_factory=dict)
    rows_before: int = 0
    rows_after: int = 0
    target_guard: dict[str, Any] = field(default_factory=dict)
    target_repair_report: dict[str, Any] = field(default_factory=dict)
    target_repair_bias_report: dict[str, Any] = field(default_factory=dict)
    duplicate_grouping_audit: dict[str, Any] = field(default_factory=dict)

    def to_contract(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("cleaned_df", None)
        return payload


@dataclass(frozen=True)
class DependencyNeed:
    package_name: str
    import_name: str
    needed_for: str
    stage: str
    evidence: list[str] = field(default_factory=list)
    fallback_available: bool = True
    installed: bool = False
    route: list[str] = field(default_factory=lambda: [
        "LocalEnvironmentAuditTool",
        "DependencyInstallationPlannerTool",
        "DependencyInstallationGatewayTool",
    ])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


COMMON_ML_DEPENDENCIES: tuple[DependencyNeed, ...] = (
    DependencyNeed("imbalanced-learn", "imblearn", "SMOTE and imbalance strategies", "stage_2_modeling"),
    DependencyNeed("catboost", "catboost", "native categorical boosting", "stage_2_modeling"),
    DependencyNeed("category_encoders", "category_encoders", "OOF-safe high-cardinality encoders", "stage_2_modeling"),
    DependencyNeed("feature-engine", "feature_engine", "feature engineering transformers", "stage_2_modeling"),
    DependencyNeed("cleanlab", "cleanlab", "label quality diagnostics", "stage_2_modeling"),
    DependencyNeed("flaml", "flaml", "lightweight AutoML search", "stage_2_modeling"),
    DependencyNeed("pandera", "pandera", "dataframe schema validation", "stage_1_data_reasoning"),
    DependencyNeed("autogluon", "autogluon", "heavy AutoML escalation", "stage_3_advanced_lab", fallback_available=True),
    DependencyNeed("tabpfn", "tabpfn", "small tabular foundation model escalation", "stage_3_advanced_lab", fallback_available=True),
    DependencyNeed("pytorch-tabular", "pytorch_tabular", "tabular neural models", "stage_3_advanced_lab", fallback_available=True),
    DependencyNeed("pytorch-tabnet", "pytorch_tabnet", "TabNet neural escalation", "stage_3_advanced_lab", fallback_available=True),
)


def run_v4_data_intake(
    df: pd.DataFrame,
    target_col: str,
    run_dir: str | Path,
    requested_task_type: str | None = None,
) -> DataIntakeResult:
    run_path = Path(run_dir)
    run_path.mkdir(parents=True, exist_ok=True)
    guard = TargetGuard()
    rows_before = int(len(df))
    target_guard = guard.inspect(df[target_col], target_col, rows_before)
    artifacts: dict[str, str] = {}
    cleaned_df = df.copy()
    repair_applied = False
    repair_message = ""
    blocked = False
    block_reason = ""
    repair_report = guard.repair_diagnostics(df, target_col)
    target_repair_bias_report = _build_target_repair_bias_report(
        original_df=df,
        cleaned_df=cleaned_df,
        target_col=target_col,
        repair_applied=repair_applied,
    )
    duplicate_grouping_audit = _build_duplicate_grouping_audit(df, target_col)

    if target_guard.get("target_status") == "suspicious":
        if _is_high_confidence_binary_repair(target_guard):
            cleaned_df, repair_applied, repair_message = guard.auto_repair_target(df, target_col)
            repair_report = guard.repair_diagnostics(cleaned_df, target_col)
            target_repair_bias_report = _build_target_repair_bias_report(
                original_df=df,
                cleaned_df=cleaned_df,
                target_col=target_col,
                repair_applied=repair_applied,
            )
            post_guard = guard.inspect(cleaned_df[target_col], target_col, len(cleaned_df))
            if post_guard.get("target_status") == "suspicious":
                blocked = True
                block_reason = "Target remained suspicious after automatic repair."
                target_guard = post_guard
            elif not repair_applied:
                blocked = True
                block_reason = "Target looked corrupted but automatic repair was not available."
        else:
            blocked = True
            block_reason = str(
                target_guard.get("recommended_action")
                or target_guard.get("risk")
                or "Target semantics are ambiguous."
            )

    task_subtype = _infer_task_subtype(cleaned_df[target_col], requested_task_type, blocked)
    target_repair_payload = {
        "repair_applied": repair_applied,
        "repair_message": repair_message,
        "rows_before": rows_before,
        "rows_after": int(len(cleaned_df)),
        "diagnostics": repair_report,
        "target_repair_bias_report": target_repair_bias_report,
        "duplicate_grouping_audit": duplicate_grouping_audit,
    }
    contract = {
        "target_status": target_guard.get("target_status", "unknown"),
        "task_subtype": task_subtype,
        "blocked": blocked,
        "block_reason": block_reason,
        "rows_before": rows_before,
        "rows_after": int(len(cleaned_df)),
        "repair_applied": repair_applied,
        "repair_message": repair_message,
        "target_repair_bias_report": target_repair_bias_report,
        "duplicate_grouping_audit": duplicate_grouping_audit,
        "dependency_policy": "approval_gated_gateway_only",
    }

    artifacts["target_guard"] = _write_json(run_path / "target_guard.json", target_guard)
    artifacts["target_repair_report"] = _write_json(run_path / "target_repair_report.json", target_repair_payload)
    artifacts["target_repair_bias_report"] = _write_json(
        run_path / "target_repair_bias_report.json",
        target_repair_bias_report,
    )
    artifacts["duplicate_grouping_audit"] = _write_json(
        run_path / "duplicate_grouping_audit.json",
        duplicate_grouping_audit,
    )
    artifacts["data_intake_contract"] = _write_json(run_path / "data_intake_contract.json", contract)

    return DataIntakeResult(
        cleaned_df=cleaned_df.reset_index(drop=True),
        target_status=str(target_guard.get("target_status", "unknown")),
        repair_applied=repair_applied,
        repair_message=repair_message,
        task_subtype=task_subtype,
        blocked=blocked,
        block_reason=block_reason,
        artifacts=artifacts,
        rows_before=rows_before,
        rows_after=int(len(cleaned_df)),
        target_guard=target_guard,
        target_repair_report=target_repair_payload,
        target_repair_bias_report=target_repair_bias_report,
        duplicate_grouping_audit=duplicate_grouping_audit,
    )


def build_dependency_capability_report(run_dir: str | Path) -> dict[str, Any]:
    run_path = Path(run_dir)
    needs = []
    for item in COMMON_ML_DEPENDENCIES:
        installed = importlib.util.find_spec(item.import_name) is not None
        evidence = list(item.evidence) or [f"{item.import_name} import check"]
        needs.append(
            DependencyNeed(
                package_name=item.package_name,
                import_name=item.import_name,
                needed_for=item.needed_for,
                stage=item.stage,
                evidence=evidence,
                fallback_available=item.fallback_available,
                installed=installed,
            ).to_dict()
        )
    payload = {
        "policy": "Agents may request dependency installation only through the approved gateway chain.",
        "gateway_chain": [
            "LocalEnvironmentAuditTool",
            "DependencyInstallationPlannerTool",
            "DependencyInstallationGatewayTool",
        ],
        "raw_pip_allowed": False,
        "dependency_needs": needs,
    }
    payload["artifact"] = _write_json(run_path / "dependency_capability_report.json", payload)
    return payload


def _is_high_confidence_binary_repair(target_guard: dict[str, Any]) -> bool:
    summary = target_guard.get("summary", {}) if isinstance(target_guard.get("summary"), dict) else {}
    near_binary_share = float(summary.get("near_binary_share", 0.0) or 0.0)
    unique_values = int(summary.get("unique_values", 0) or 0)
    risk = str(target_guard.get("risk", ""))
    return (
        target_guard.get("target_status") == "suspicious"
        and near_binary_share > 0.75
        and unique_values > 10
        and "row_indices" in risk
    )


def _infer_task_subtype(target: pd.Series, requested_task_type: str | None, blocked: bool) -> str:
    if blocked:
        return "unknown_needs_review"
    requested = (requested_task_type or "").strip().lower()
    if "time" in requested or "forecast" in requested:
        return "time_series"
    if requested == "regression":
        return "regression"
    clean = target.dropna()
    unique_values = int(clean.nunique(dropna=True))
    if requested and "classification" not in requested and requested not in {"classification", ""}:
        return "unknown_needs_review"
    if unique_values <= 2:
        return "binary_classification"
    if is_numeric_dtype(clean) and unique_values > max(20, int(len(clean) * 0.05)):
        return "regression"
    return "multiclass_classification"


def _write_json(path: Path, payload: dict[str, Any]) -> str:
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return str(path)


def _build_target_repair_bias_report(
    *,
    original_df: pd.DataFrame,
    cleaned_df: pd.DataFrame,
    target_col: str,
    repair_applied: bool,
) -> dict[str, Any]:
    tracked_columns = [
        col
        for col in ("Position", "Year", "School", "Player_Type", "Position_Type")
        if col in original_df.columns and col != target_col
    ]
    rows_before = int(len(original_df))
    rows_after = int(len(cleaned_df))
    dropped_rows = max(rows_before - rows_after, 0)
    distribution_shift: dict[str, Any] = {}
    max_shift = 0.0

    for col in tracked_columns:
        before = original_df[col].astype("string").fillna("__MISSING__").value_counts(normalize=True)
        after = cleaned_df[col].astype("string").fillna("__MISSING__").value_counts(normalize=True)
        delta = (after - before).fillna(-before).abs().sort_values(ascending=False)
        top_delta = [
            {"value": str(idx), "abs_shift": round(float(value), 4)}
            for idx, value in delta.head(10).items()
        ]
        distribution_shift[col] = {
            "top_abs_shift": top_delta,
            "max_abs_shift": round(float(delta.max() if len(delta) else 0.0), 4),
        }
        max_shift = max(max_shift, float(delta.max() if len(delta) else 0.0))

    confidence = "high"
    if not repair_applied:
        confidence = "not_needed"
    elif dropped_rows / max(rows_before, 1) >= 0.15 or max_shift >= 0.03:
        confidence = "guarded"
    elif dropped_rows / max(rows_before, 1) >= 0.05 or max_shift >= 0.015:
        confidence = "moderate"

    return {
        "repair_applied": bool(repair_applied),
        "rows_before": rows_before,
        "rows_after": rows_after,
        "dropped_rows": dropped_rows,
        "dropped_ratio": round(float(dropped_rows / max(rows_before, 1)), 4),
        "tracked_columns": tracked_columns,
        "distribution_shift": distribution_shift,
        "max_abs_shift": round(float(max_shift), 4),
        "ceiling_confidence_hint": confidence,
    }


def _build_duplicate_grouping_audit(
    df: pd.DataFrame,
    target_col: str,
) -> dict[str, Any]:
    feature_df = df.drop(columns=[target_col], errors="ignore")
    duplicate_rows = int(df.duplicated().sum())
    duplicate_feature_rows = int(feature_df.duplicated().sum()) if len(feature_df.columns) else 0

    candidate_sets: list[tuple[str, ...]] = []
    for candidate in (("Id",), ("Player",), ("Year", "School", "Position"), ("School", "Position"), ("Year", "Position")):
        if all(col in df.columns for col in candidate):
            candidate_sets.append(candidate)
    observed: list[dict[str, Any]] = []
    for subset in candidate_sets:
        dup_count = int(df.duplicated(subset=list(subset)).sum())
        if dup_count <= 0:
            continue
        observed.append(
            {
                "subset": list(subset),
                "duplicate_count": dup_count,
                "duplicate_ratio": round(float(dup_count / max(len(df), 1)), 4),
            }
        )

    cohort_columns = [col for col in ("Position", "Year", "School", "Player_Type", "Position_Type") if col in df.columns]
    grouping_pressure: list[dict[str, Any]] = []
    for subset_size in (1, 2):
        for subset in combinations(cohort_columns, subset_size):
            counts = df.groupby(list(subset), dropna=False).size().sort_values(ascending=False)
            if counts.empty:
                continue
            top_count = int(counts.iloc[0])
            grouping_pressure.append(
                {
                    "subset": list(subset),
                    "largest_group_size": top_count,
                    "largest_group_ratio": round(float(top_count / max(len(df), 1)), 4),
                }
            )
    grouping_pressure.sort(key=lambda item: item["largest_group_ratio"], reverse=True)

    suspicious = bool(
        duplicate_rows > 0
        or duplicate_feature_rows > 0
        or any(item["duplicate_ratio"] >= 0.02 for item in observed)
    )
    return {
        "row_count": int(len(df)),
        "duplicate_rows": duplicate_rows,
        "duplicate_row_ratio": round(float(duplicate_rows / max(len(df), 1)), 4),
        "duplicate_feature_rows": duplicate_feature_rows,
        "duplicate_feature_row_ratio": round(float(duplicate_feature_rows / max(len(df), 1)), 4),
        "observed_duplicate_subsets": observed,
        "grouping_pressure": grouping_pressure[:10],
        "suspicious_grouping": suspicious,
    }
