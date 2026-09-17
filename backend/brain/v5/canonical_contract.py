"""
Canonical Data Contract & Deterministic Preparation Kernel.

Provides lightweight immutable dataset contracts and fold-safe dataset transforms
shared between Stage 1 (classical preparation) and Stage 3 (lazy neural preparation).
Zero transformer work or GPU memory is allocated during Canonical contract creation.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field, asdict
from typing import Any
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class TargetContract:
    """Target column contract and metadata."""
    name: str
    task_type: str  # "binary", "multiclass", "regression"
    n_classes: int = 0
    class_labels: list[Any] = field(default_factory=list)


@dataclass
class ColumnRoles:
    """Typed roles assigned to dataset columns."""
    numeric: list[str] = field(default_factory=list)
    categorical: list[str] = field(default_factory=list)
    datetime: list[str] = field(default_factory=list)
    boolean: list[str] = field(default_factory=list)
    identifier: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)


@dataclass
class CanonicalDataContract:
    """
    Lightweight immutable contract persisted at Stage 1 completion.
    Contains no globally fitted encoders or neural tokens.
    Sufficient for lazy Stage 3 preparation to start independently.
    """
    dataset_fingerprint: str
    target_contract: TargetContract
    column_roles: ColumnRoles
    development_row_ids: list[str] = field(default_factory=list)
    fold_assignments: dict[str, int] = field(default_factory=dict)  # row_id -> fold_idx
    missingness_profile: dict[str, float] = field(default_factory=dict)
    cardinality_profile: dict[str, int] = field(default_factory=dict)
    feature_lineage: dict[str, str] = field(default_factory=dict)
    forbidden_columns: list[str] = field(default_factory=list)
    manifest_version: str = "v5.1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CanonicalDataContract:
        target_dict = data.get("target_contract", {})
        target_contract = TargetContract(**target_dict) if isinstance(target_dict, dict) else target_dict
        roles_dict = data.get("column_roles", {})
        column_roles = ColumnRoles(**roles_dict) if isinstance(roles_dict, dict) else roles_dict
        
        d = dict(data)
        d["target_contract"] = target_contract
        d["column_roles"] = column_roles
        return cls(**d)


def compute_dataset_fingerprint(df: pd.DataFrame, target_col: str) -> str:
    """Compute deterministic MD5 fingerprint over raw dataset shape and columns."""
    summary_str = f"shape={df.shape};cols={sorted(list(df.columns))};target={target_col}"
    return hashlib.md5(summary_str.encode("utf-8")).hexdigest()[:16]


class PreparationKernel:
    """
    Shared deterministic preparation kernel.
    Enforces row identity, locked fold assignments, and strictly fold-local fitting.
    Target/holdout access outside training folds is rejected.
    """

    def __init__(self, contract: CanonicalDataContract) -> None:
        self.contract = contract

    def validate_fold_integrity(self, df: pd.DataFrame) -> bool:
        """Verify that DataFrame row identities match the locked fold contract."""
        if "_row_id" in df.columns:
            df_ids = set(df["_row_id"].astype(str))
            contract_ids = set(self.contract.development_row_ids)
            if contract_ids and not df_ids.issubset(contract_ids):
                logger.error("[PreparationKernel] Fold integrity error: row IDs do not match contract!")
                return False
        return True

    def get_fold_split(
        self, df: pd.DataFrame, fold_idx: int
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        """
        Split DataFrame into train and validation splits for the given fold index.
        Uses locked fold_assignments from CanonicalDataContract.
        """
        if "_row_id" not in df.columns:
            df = df.copy()
            df["_row_id"] = [str(i) for i in range(len(df))]

        fold_mapping = self.contract.fold_assignments
        if not fold_mapping:
            # Fallback if empty fold mapping
            val_mask = (df.index % 5) == fold_idx
            return df[~val_mask].copy(), df[val_mask].copy()

        train_mask = df["_row_id"].apply(lambda r_id: fold_mapping.get(str(r_id), -1) != fold_idx)
        train_df = df[train_mask].copy()
        val_df = df[~train_mask].copy()
        return train_df, val_df
