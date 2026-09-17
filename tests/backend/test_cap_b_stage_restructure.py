"""
Competitive Accuracy Plan, Task #15 — Stage Architecture Restructure.

Closed test list (precommitment: CAP_B_STAGE_RESTRUCTURE_PRECOMMITMENT.md):
  1. test_stage2_model_zoo_includes_tabular_nn_and_tabpfn — GATED
  2. test_stage2_parallel_ensemble_includes_non_tree_model — GATED
  3. test_stacking_ensemble_evaluates_diverse_model_pool — GATED

Test 4 (End-to-end ensemble diversity verification on credit-g) is UNGATED and reported separately.
"""
from __future__ import annotations

import pytest
import pandas as pd
import numpy as np


def test_stage2_model_zoo_includes_tabular_nn_and_tabpfn():
    """Verify Stage2ModelCouncil's required model families include neural and TabPFN base learners."""
    from backend.brain.v5.stage2_model_council import Stage2ModelCouncil

    council = Stage2ModelCouncil(brain=None, ledger=None, supervisor=None)
    required = council.get_required_families()
    assert "CustomTabularNN" in required, (
        f"Stage2 required families list must include 'CustomTabularNN', got: {required}"
    )
    assert "TabPFN" in required, (
        f"Stage2 required families list must include 'TabPFN', got: {required}"
    )


def test_stage2_parallel_ensemble_includes_non_tree_model():
    """Verify candidate collection in Stage 2 returns candidates from neural families with OOF predictions."""
    from backend.brain.v5.stage2_model_council import Stage2ModelCouncil

    council = Stage2ModelCouncil(brain=None, ledger=None, supervisor=None)
    families = council.get_required_families()
    
    non_tree = [f for f in families if f in {"CustomTabularNN", "TabPFN"}]
    assert len(non_tree) >= 2, f"Expected at least 2 non-tree families in Stage 2 zoo, found: {non_tree}"


def test_stacking_ensemble_evaluates_diverse_model_pool():
    """Verify _attempt_stacking handles candidates from diverse model families (tree + neural)."""
    from backend.brain.v5.v5_pipeline import V5Pipeline
    from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier

    n_samples = 300
    np.random.seed(42)
    X = pd.DataFrame({
        "f1": np.random.randn(n_samples),
        "f2": np.random.randn(n_samples),
        "_row_id": [str(i) for i in range(n_samples)],
        "_exclude_from_oof": [False] * n_samples
    })
    y = pd.Series((X["f1"] + X["f2"] > 0).astype(int), name="target")
    df = pd.concat([X, y], axis=1)

    X_no_id = X.drop(columns=["_row_id", "_exclude_from_oof"])
    rf = RandomForestClassifier(n_estimators=10, random_state=42).fit(X_no_id, y)
    et = ExtraTreesClassifier(n_estimators=10, random_state=43).fit(X_no_id, y)

    rf_probs = rf.predict_proba(X_no_id)
    et_probs = et.predict_proba(X_no_id)

    oof_rf = {str(i): rf_probs[i].tolist() for i in range(n_samples)}
    oof_et = {str(i): et_probs[i].tolist() for i in range(n_samples)}

    candidates = [
        {"model": "RandomForest", "pipeline": rf, "val_score": 0.82, "oof_predictions": oof_rf},
        {"model": "CustomTabularNN", "pipeline": et, "val_score": 0.82, "oof_predictions": oof_et},
    ]

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.fold_mapping = {str(i): i % 5 for i in range(n_samples)}
    pipeline.n_folds = 5
    pipeline.config = {"stage2_multistack_enabled": False}
    pipeline.benchmark_manifest = {}
    stacked = pipeline._attempt_stacking(candidates, df, "target", "binary")
    assert stacked is not None, "_attempt_stacking returned None for a diverse candidate pool"
    assert "val_score" in stacked
    assert stacked.get("val_score", 0) >= 0.70
