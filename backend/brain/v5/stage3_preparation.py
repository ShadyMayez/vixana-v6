"""
Lazy Neural Preparation Factory for Stage 3.

Executes fold-safe numerical embeddings, robust normalization, and categorical ID tokenization
ONLY after a valid Stage2Outcome.escalate_stage3 decision has been emitted.
Zero PyTorch or GPU resources are allocated during normal Stage 1 -> Stage 2 runs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any
import pandas as pd
import numpy as np

from backend.brain.v5.canonical_contract import CanonicalDataContract, PreparationKernel

logger = logging.getLogger(__name__)


@dataclass
class PreparedFoldArtifact:
    """Artifact bundle prepared for a single training/validation fold."""
    fold_idx: int
    X_train: pd.DataFrame
    y_train: pd.Series
    X_val: pd.DataFrame
    y_val: pd.Series
    numerical_cols: list[str]
    categorical_cols: list[str]
    cardinality_map: dict[str, int]


class NeuralPreparationRecipe:
    """
    Lazy preparation recipe for Stage 3 neural & tabular transformer models.
    Operates starting from CanonicalDataContract and locked fold split.
    All transformations are strictly fitted on training-fold rows only.
    """

    def __init__(self, contract: CanonicalDataContract) -> None:
        self.contract = contract
        self.kernel = PreparationKernel(contract)

    def prepare_fold(
        self, df: pd.DataFrame, target_col: str, fold_idx: int
    ) -> PreparedFoldArtifact:
        """
        Prepare a single fold for neural model consumption.
        Fits scalers & categorical encoders on train split only.
        """
        train_df, val_df = self.kernel.get_fold_split(df, fold_idx)

        # Separate features and target
        drop_cols = [c for c in ["_row_id", "_exclude_from_oof", "_sample_weight", "Id", "id", "ID"] if c in df.columns]
        
        y_train = train_df[target_col]
        y_val = val_df[target_col]

        X_train = train_df.drop(columns=[target_col] + drop_cols, errors="ignore").copy()
        X_val = val_df.drop(columns=[target_col] + drop_cols, errors="ignore").copy()

        num_cols = list(X_train.select_dtypes(include="number").columns)
        cat_cols = list(X_train.select_dtypes(exclude="number").columns)

        # Step 1: Fold-local numerical scaling (StandardScaler fitted on train_df only)
        for col in num_cols:
            mean = X_train[col].mean()
            std = X_train[col].std()
            if pd.isna(std) or std == 0:
                std = 1.0
            
            X_train[col] = (X_train[col].fillna(mean) - mean) / std
            X_val[col] = (X_val[col].fillna(mean) - mean) / std

        # Step 2: Fold-local categorical ID tokenization
        cardinality_map = {}
        for col in cat_cols:
            categories = list(X_train[col].astype(str).unique())
            cat_to_id = {cat: idx + 1 for idx, cat in enumerate(categories)}  # 0 reserved for MISSING/UNKNOWN
            
            X_train[col] = X_train[col].astype(str).map(cat_to_id).fillna(0).astype(int)
            X_val[col] = X_val[col].astype(str).map(cat_to_id).fillna(0).astype(int)
            cardinality_map[col] = len(categories) + 1

        return PreparedFoldArtifact(
            fold_idx=fold_idx,
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            numerical_cols=num_cols,
            categorical_cols=cat_cols,
            cardinality_map=cardinality_map
        )


class Stage3Preparation:
    """
    Component owning lazy preparation for Stage 3 Neural Lab.
    Activated ONLY when Stage 2 emits escalate_stage3.
    """

    def __init__(self, contract: CanonicalDataContract) -> None:
        self.contract = contract
        self.recipe = NeuralPreparationRecipe(contract)

    def prepare_all_folds(
        self, df: pd.DataFrame, target_col: str, n_folds: int = 5
    ) -> list[PreparedFoldArtifact]:
        """Prepare all fold artifacts for Stage 3 neural training."""
        logger.info("[Stage3Preparation] Lazily preparing %d folds for neural training...", n_folds)
        artifacts = []
        for f_idx in range(n_folds):
            art = self.recipe.prepare_fold(df, target_col, f_idx)
            artifacts.append(art)
        return artifacts
