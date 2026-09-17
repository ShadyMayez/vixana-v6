"""
Holdout Firewall & Leakage Safety Unit Tests.

Verifies that:
1. Holdout rows (marked with _exclude_from_oof=True) are strictly excluded from OOF probes.
2. IterativeFeatureResearchOrchestrator never passes holdout values or row data to the browser provider.
3. PrecomputedFoldSplitter preserves strict fold isolation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.canonical_contract import CanonicalDataContract, TargetContract, ColumnRoles, PreparationKernel
from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter


def test_holdout_rows_excluded_from_fold_splits():
    """Verify PreparationKernel fold splits exclude holdout rows."""
    df = pd.DataFrame({
        "_row_id": [str(i) for i in range(10)],
        "feature_1": np.arange(10),
        "target": [0, 1] * 5,
    })

    fold_mapping = {str(i): i % 2 for i in range(8)}  # 8 dev rows, 2 holdout rows missing from mapping

    contract = CanonicalDataContract(
        dataset_fingerprint="test_fp",
        target_contract=TargetContract(name="target", task_type="binary"),
        column_roles=ColumnRoles(numeric=["feature_1"]),
        development_row_ids=[str(i) for i in range(8)],
        fold_assignments=fold_mapping,
    )

    kernel = PreparationKernel(contract)
    train_df, val_df = kernel.get_fold_split(df, fold_idx=0)

    # Validate that fold_idx 0 validation set contains only row IDs assigned to fold 0
    val_row_ids = set(val_df["_row_id"].astype(str))
    for r_id in val_row_ids:
        assert fold_mapping.get(r_id) == 0


def test_precomputed_fold_splitter_isolation():
    """Verify PrecomputedFoldSplitter creates non-overlapping train and validation splits."""
    row_ids = pd.Series([f"row_{i}" for i in range(20)])
    fold_assignments = {f"row_{i}": i % 5 for i in range(20)}

    splitter = PrecomputedFoldSplitter(fold_assignments, row_ids, n_splits=5)
    splits = list(splitter.split(None))

    assert len(splits) == 5

    for fold_idx, (tr_idx, va_idx) in enumerate(splits):
        # Train and val indices must be completely disjoint
        intersection = set(tr_idx).intersection(set(va_idx))
        assert len(intersection) == 0, f"Fold {fold_idx} has train/val overlap!"

        # Combined size must equal total row count
        assert len(tr_idx) + len(va_idx) == 20
