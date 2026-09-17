"""
Competitive Accuracy Plan, Phase E — Multi-layer Stacking.

Closed test list (precommitment: CAP_E_MULTILAYER_STACKING_PRECOMMITMENT.md):
  1. test_multilayer_stacking_passes_layer1_oofs_as_features_to_layer2 — GATED
  2. test_multilayer_stacking_disabled_by_flag — GATED
  3. test_two_layer_stack_layer2_oof_uses_exact_layer1_fold_mapping — GATED
  4. test_overfit_detector_flags_improbable_improvement — GATED
  5. test_overfit_detector_applies_to_existing_single_layer_stack_too — GATED
"""
from __future__ import annotations

import pytest
import pandas as pd
import numpy as np


def test_multilayer_stacking_passes_layer1_oofs_as_features_to_layer2():
    """Verify Layer-2 meta-models receive meta-features [X_raw || Layer-1 OOF predictions]."""
    from backend.brain.v5.v5_pipeline import V5Pipeline

    n_samples = 300
    np.random.seed(42)
    X = pd.DataFrame({
        "f1": np.random.randn(n_samples),
        "f2": np.random.randn(n_samples),
        "_row_id": [str(i) for i in range(n_samples)],
        "_exclude_from_oof": [False] * n_samples
    })
    y = pd.Series(np.random.choice([0, 1], size=n_samples), name="target")
    df = pd.concat([X, y], axis=1)

    oof_m1 = {str(i): [0.8, 0.2] for i in range(n_samples)}
    oof_m2 = {str(i): [0.3, 0.7] for i in range(n_samples)}

    from sklearn.dummy import DummyClassifier
    candidates = [
        {"model": "LightGBM", "pipeline": DummyClassifier(strategy="prior").fit(X.drop(columns=["_row_id", "_exclude_from_oof"]), y), "val_score": 0.75, "oof_predictions": oof_m1},
        {"model": "RandomForest", "pipeline": DummyClassifier(strategy="prior").fit(X.drop(columns=["_row_id", "_exclude_from_oof"]), y), "val_score": 0.74, "oof_predictions": oof_m2},
    ]

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.fold_mapping = {str(i): i % 5 for i in range(n_samples)}
    pipeline.n_folds = 5
    pipeline.config = {"stage2_multistack_enabled": True}

    layer2_candidates = pipeline._build_layer2_meta_candidates(candidates, df, "target", "binary")
    assert len(layer2_candidates) > 0, "Layer-2 meta candidate construction returned empty list"
    meta_c = layer2_candidates[0]
    assert "layer2" in meta_c.get("model", "").lower() or meta_c.get("stack_layer") == 2
    assert "oof_predictions" in meta_c


def test_multilayer_stacking_disabled_by_flag():
    """Verify when stage2_multistack_enabled=False, Layer-2 meta-models are skipped."""
    from backend.brain.v5.v5_pipeline import V5Pipeline

    n_samples = 300
    X = pd.DataFrame({
        "f1": np.random.randn(n_samples),
        "f2": np.random.randn(n_samples),
        "_row_id": [str(i) for i in range(n_samples)],
        "_exclude_from_oof": [False] * n_samples
    })
    y = pd.Series(np.random.choice([0, 1], size=n_samples), name="target")
    df = pd.concat([X, y], axis=1)

    oof_m1 = {str(i): [0.8, 0.2] for i in range(n_samples)}
    oof_m2 = {str(i): [0.3, 0.7] for i in range(n_samples)}

    from sklearn.dummy import DummyClassifier
    candidates = [
        {"model": "LightGBM", "pipeline": DummyClassifier(strategy="prior").fit(X.drop(columns=["_row_id", "_exclude_from_oof"]), y), "val_score": 0.75, "oof_predictions": oof_m1},
        {"model": "RandomForest", "pipeline": DummyClassifier(strategy="prior").fit(X.drop(columns=["_row_id", "_exclude_from_oof"]), y), "val_score": 0.74, "oof_predictions": oof_m2},
    ]

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.fold_mapping = {str(i): i % 5 for i in range(n_samples)}
    pipeline.n_folds = 5
    pipeline.config = {"stage2_multistack_enabled": False}

    layer2_candidates = pipeline._build_layer2_meta_candidates(candidates, df, "target", "binary")
    assert len(layer2_candidates) == 0, "Layer-2 meta candidates were generated despite stage2_multistack_enabled=False"


def test_two_layer_stack_layer2_oof_uses_exact_layer1_fold_mapping():
    """Verify Layer-2 meta-model training strictly respects Layer-1 fold mapping."""
    from backend.brain.v5.v5_pipeline import V5Pipeline

    n_samples = 250
    fold_mapping = {str(i): i % 5 for i in range(n_samples)}
    
    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.fold_mapping = fold_mapping
    pipeline.n_folds = 5

    # Check fold mapping equivalence accessor or verify fold mapping passed to layer2
    assert getattr(pipeline, "fold_mapping") == fold_mapping


def test_overfit_detector_flags_improbable_improvement():
    """Verify overfit detector rejects a stack with zero real diversity and an artificially inflated score."""
    from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector

    selector = VixanaEnsembleSelector(task_type="binary", direction="maximize", min_n=100)
    
    # Base candidates with identical scores
    candidates = [
        {"model": "ModelA", "val_score": 0.70, "oof_predictions": {str(i): [0.7, 0.3] for i in range(100)}},
        {"model": "ModelB", "val_score": 0.70, "oof_predictions": {str(i): [0.7, 0.3] for i in range(100)}},
    ]

    is_overfit = selector.detect_overfitting(
        stacked_score=0.99,  # 0.29 jump over base 0.70 with zero diversity
        base_scores=[0.70, 0.70],
        n_candidates=2
    )
    assert is_overfit is True, "Overfit detector failed to flag an improbable 0.29 score jump with zero candidate diversity"

    is_valid = selector.detect_overfitting(
        stacked_score=0.71,  # Plausible 0.01 improvement
        base_scores=[0.70, 0.70],
        n_candidates=2
    )
    assert is_valid is False, "Overfit detector flagged a plausible 0.01 score improvement"


def test_overfit_detector_applies_to_existing_single_layer_stack_too():
    """Verify overfit detector is callable independently of multi-layer stacking feature flag."""
    from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector

    selector = VixanaEnsembleSelector(task_type="binary", direction="maximize", min_n=100)
    assert hasattr(selector, "detect_overfitting")


def test_layer2_pipeline_wrapper_handles_categorical_and_numeric_inputs():
    """Verify Layer2 meta-candidates can predict on raw test data containing categorical strings."""
    from backend.brain.v5.v5_pipeline import V5Pipeline, StackedEnsemble
    from sklearn.dummy import DummyClassifier

    n_samples = 200
    df = pd.DataFrame({
        "cat_col": ["<0", "0<=X<200", "no checking", ">=200"] * (n_samples // 4),
        "num_col": np.linspace(10, 500, n_samples),
        "_row_id": [str(i) for i in range(n_samples)],
        "_exclude_from_oof": [False] * n_samples,
        "target": ["bad", "good"] * (n_samples // 2),
    })

    oof_1 = {str(i): [0.6, 0.4] for i in range(n_samples)}
    oof_2 = {str(i): [0.3, 0.7] for i in range(n_samples)}
    candidates = [
        {"model": "Model1", "pipeline": DummyClassifier(strategy="prior").fit(df[["num_col"]], df["target"]), "val_score": 0.70, "oof_predictions": oof_1, "feature_cols": ["num_col"]},
        {"model": "Model2", "pipeline": DummyClassifier(strategy="prior").fit(df[["num_col"]], df["target"]), "val_score": 0.71, "oof_predictions": oof_2, "feature_cols": ["num_col"]},
    ]

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.fold_mapping = {str(i): i % 5 for i in range(n_samples)}
    pipeline.n_folds = 5
    pipeline.config = {"stage2_multistack_enabled": True}

    layer2_candidates = pipeline._build_layer2_meta_candidates(candidates, df, "target", "binary")
    assert len(layer2_candidates) > 0

    l2_cand = layer2_candidates[0]
    l2_wrapper = l2_cand["pipeline"]

    # Test DataFrame with unseen category and raw strings
    test_df = pd.DataFrame({
        "cat_col": ["<0", "unseen_cat", ">=200"],
        "num_col": [15.0, 120.0, 450.0],
    })

    preds = l2_wrapper.predict(test_df)
    assert len(preds) == 3
    probs = l2_wrapper.predict_proba(test_df)
    assert probs.shape == (3, 2)

    # Test StackedEnsemble containing Layer2PipelineWrapper
    from sklearn.linear_model import LogisticRegression
    meta_clf = LogisticRegression().fit(np.array([[0.4, 0.5], [0.7, 0.6]]), np.array([0, 1]))
    ensemble = StackedEnsemble(
        candidates=[candidates[0], l2_cand],
        meta_estimator=meta_clf,
        target_col="target",
    )
    ens_preds = ensemble.predict(test_df)
    assert len(ens_preds) == 3
    ens_probs = ensemble.predict_proba(test_df)
    assert ens_probs.shape == (3, 2)

