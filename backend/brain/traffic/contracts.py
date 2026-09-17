from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class ContractResult:
    valid: bool
    status: str
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "status": self.status,
            "issues": list(self.issues),
            "warnings": list(self.warnings),
            "summary": dict(self.summary),
        }


class PreparedDataContractValidator:
    """Validates the Stage 1 prepared-data contract before Stage 2 can train."""

    def __init__(self) -> None:
        self._pandera_available = self._check_pandera()

    @property
    def pandera_available(self) -> bool:
        return self._pandera_available

    def validate(self, dataframe: pd.DataFrame | None, context: dict[str, Any]) -> ContractResult:
        contract = dict(context.get("prepared_data_contract", {}) or {})
        target_col = str(context.get("target_col") or contract.get("target_col") or "")
        issues: list[str] = []
        warnings: list[str] = []

        if dataframe is None or not isinstance(dataframe, pd.DataFrame):
            issues.append("prepared_dataframe_missing")
        elif dataframe.empty:
            issues.append("prepared_dataframe_empty")

        if not contract:
            issues.append("prepared_data_contract_missing")
        if str(contract.get("status", "")).lower() not in {"ready", "valid", "completed"}:
            issues.append("prepared_data_contract_not_ready")
        if not bool(contract.get("affects_stage_2_training", False)):
            issues.append("contract_does_not_affect_stage_2_training")
        if not target_col:
            issues.append("target_column_missing")
        elif isinstance(dataframe, pd.DataFrame) and target_col not in dataframe.columns:
            issues.append("target_column_not_in_prepared_dataframe")
        if not contract.get("validation_strategy"):
            issues.append("validation_strategy_missing")
        if not bool(contract.get("feature_ablation_completed", False)):
            issues.append("feature_ablation_not_completed")
        if not contract.get("training_frame_path"):
            warnings.append("training_frame_path_missing")
        if not contract.get("selected_feature_families"):
            warnings.append("no_selected_feature_families_reported")

        pandera_status = "available" if self._pandera_available else "unavailable"
        summary = {
            "contract_version": contract.get("version", ""),
            "target_col": target_col,
            "task_type": contract.get("task_type", context.get("task_type", "")),
            "validation_strategy": contract.get("validation_strategy", ""),
            "feature_ablation_completed": bool(contract.get("feature_ablation_completed", False)),
            "feature_engineering_completed": bool(contract.get("feature_engineering_completed", False)),
            "engineered_feature_count": int(contract.get("engineered_feature_count", 0) or 0),
            "selected_feature_family_count": len(contract.get("selected_feature_families", []) or []),
            "pandera": pandera_status,
            "row_count": int(len(dataframe)) if isinstance(dataframe, pd.DataFrame) else 0,
            "column_count": int(len(dataframe.columns)) if isinstance(dataframe, pd.DataFrame) else 0,
        }
        return ContractResult(
            valid=not issues,
            status="valid" if not issues else "invalid",
            issues=issues,
            warnings=warnings,
            summary=summary,
        )

    def _check_pandera(self) -> bool:
        try:
            import pandera  # noqa: F401
        except Exception:
            return False
        return True

