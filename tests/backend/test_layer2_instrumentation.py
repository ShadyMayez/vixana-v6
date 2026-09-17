"""
Tests for Layer-2 diagnostic instrumentation (docs/handoff/CONTRACT_D_layer2_instrumentation.md).

Hard constraints tested:
1. No behavioural change: enabling instrumentation produces bit-identical candidate
   validation scores, OOF predictions, holdout discrete predictions, and holdout probabilities.
2. Both matrices' (training meta_X and inference holdout meta_X) column-identity lists
   are recorded, non-empty, and have equal length.
3. Diagnostic artifacts exist:
   - train_column_identities.json
   - holdout_inference_column_identities.json
   - train_row_ids.json
   - holdout_inference_row_ids.json
   - train_summary_stats.json
   - holdout_inference_summary_stats.json
   - meta_model_fitted_coefficients.json
   - Layer2 pipeline wrapper & meta_model joblibs under layer2_diagnostics/ and models/
4. Size guard: matrices exceeding threshold omit full .npy files unless config flag enabled.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OrdinalEncoder

from backend.brain.v5.v5_pipeline import Layer2PipelineWrapper, V5Pipeline


def _build_fixed_dataset(n_samples: int = 250, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generates deterministic train and holdout datasets with mixed feature types."""
    rng = np.random.RandomState(seed)
    n_total = n_samples + 50
    cat_vals = ["low", "med", "high"]
    tier_vals = ["tier_A", "tier_B"]

    num1 = rng.randn(n_total)
    num2 = rng.uniform(10.0, 100.0, n_total)
    cat1 = rng.choice(cat_vals, size=n_total)
    cat2 = rng.choice(tier_vals, size=n_total)

    logits = num1 * 0.8 + (cat1 == "high") * 1.2 - 0.5
    probs = 1.0 / (1.0 + np.exp(-logits))
    y = (probs >= 0.5).astype(int)

    df_all = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(n_total)],
        "_exclude_from_oof": [False] * n_total,
        "num1": num1,
        "num2": num2,
        "cat1": cat1,
        "cat2": cat2,
        "target": y,
    })

    df_train = df_all.iloc[:n_samples].copy()
    df_holdout = df_all.iloc[n_samples:].copy()
    return df_train, df_holdout


def _build_base_candidates(df_train: pd.DataFrame, n_folds: int = 5, seed: int = 42) -> list[dict[str, Any]]:
    """Builds reproducible Layer-1 base candidates with OOF predictions."""
    real_rows = df_train["_row_id"].tolist()
    feature_cols = ["num1", "num2", "cat1", "cat2"]
    X = df_train[feature_cols].copy()
    y = df_train["target"].values

    preproc1 = ColumnTransformer([
        ("num", "passthrough", ["num1", "num2"]),
        ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), ["cat1", "cat2"]),
    ])
    m1 = make_pipeline(preproc1, RandomForestClassifier(n_estimators=15, max_depth=4, random_state=seed))
    m1.fit(X, y)

    preproc2 = ColumnTransformer([
        ("num", "passthrough", ["num1", "num2"]),
        ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), ["cat1", "cat2"]),
    ])
    m2 = make_pipeline(preproc2, LogisticRegression(C=1.0, random_state=seed))
    m2.fit(X, y)

    oof_m1 = {}
    oof_m2 = {}
    for idx, r_id in enumerate(real_rows):
        row_feat = X.iloc[[idx]]
        p1 = m1.predict_proba(row_feat)[0]
        p2 = m2.predict_proba(row_feat)[0]
        oof_m1[r_id] = [float(p1[0]), float(p1[1])]
        oof_m2[r_id] = [float(p2[0]), float(p2[1])]

    candidates = [
        {
            "model": "RandomForest",
            "pipeline": m1,
            "val_score": 0.74,
            "oof_predictions": oof_m1,
            "feature_cols": ["num1", "num2", "cat1", "cat2"],
        },
        {
            "model": "LogisticRegression",
            "pipeline": m2,
            "val_score": 0.72,
            "oof_predictions": oof_m2,
            "feature_cols": ["num1", "num2", "cat1", "cat2"],
        },
    ]
    return candidates


def test_layer2_instrumentation_no_behavioural_change(tmp_path: Path):
    """
    Acceptance Criterion 1:
    Enabling instrumentation does not change the selected finalist or its score on a fixed fixture.
    The no-behavioural-change property must be tested, not assumed.
    """
    df_train, df_holdout = _build_fixed_dataset(n_samples=250, seed=42)
    n_samples = len(df_train)
    fold_mapping = {f"row_{i}": i % 5 for i in range(n_samples)}

    # Pipeline A: NO instrumentation (run_dir is None)
    pipe_uninstrumented = V5Pipeline.__new__(V5Pipeline)
    pipe_uninstrumented.run_dir = None
    pipe_uninstrumented.fold_mapping = fold_mapping
    pipe_uninstrumented.n_folds = 5
    pipe_uninstrumented.config = {"stage2_multistack_enabled": True}

    candidates_a = _build_base_candidates(df_train, n_folds=5, seed=42)
    cands_uninst = pipe_uninstrumented._build_layer2_meta_candidates(
        candidates=candidates_a,
        df_raw=df_train,
        target_col="target",
        task_type="binary",
    )

    # Pipeline B: WITH instrumentation (run_dir is set to tmp_path)
    run_dir_inst = tmp_path / "run_instrumented"
    run_dir_inst.mkdir(parents=True, exist_ok=True)
    pipe_instrumented = V5Pipeline.__new__(V5Pipeline)
    pipe_instrumented.run_dir = str(run_dir_inst)
    pipe_instrumented.fold_mapping = fold_mapping
    pipe_instrumented.n_folds = 5
    pipe_instrumented.config = {"stage2_multistack_enabled": True}

    candidates_b = _build_base_candidates(df_train, n_folds=5, seed=42)
    cands_inst = pipe_instrumented._build_layer2_meta_candidates(
        candidates=candidates_b,
        df_raw=df_train,
        target_col="target",
        task_type="binary",
    )

    assert len(cands_uninst) == len(cands_inst), "Candidate counts must be identical"
    assert len(cands_inst) > 0, "At least one Layer-2 candidate should have been constructed"

    for c_un, c_in in zip(cands_uninst, cands_inst):
        # 1. Exact model name parity
        assert c_un["model"] == c_in["model"], f"Model names diverge: {c_un['model']} vs {c_in['model']}"

        # 2. Exact bit-identical validation scores
        assert c_un["val_score"] == c_in["val_score"], (
            f"Validation score changed with instrumentation: {c_un['val_score']} vs {c_in['val_score']}"
        )

        # 3. Exact OOF prediction parity across all row IDs
        for r_id in fold_mapping:
            pred_un = c_un["oof_predictions"][r_id]
            pred_in = c_in["oof_predictions"][r_id]
            if isinstance(pred_un, list):
                assert np.allclose(pred_un, pred_in, rtol=0, atol=0), f"OOF mismatch for row {r_id}"
            else:
                assert pred_un == pred_in, f"OOF scalar mismatch for row {r_id}"

        # 4. Exact inference prediction and probability parity on test partition
        wrapper_un = c_un["pipeline"]
        wrapper_in = c_in["pipeline"]

        preds_un = wrapper_un.predict(df_holdout)
        preds_in = wrapper_in.predict(df_holdout)
        np.testing.assert_array_equal(preds_un, preds_in, err_msg="Holdout discrete predictions diverged")

        probs_un = wrapper_un.predict_proba(df_holdout)
        probs_in = wrapper_in.predict_proba(df_holdout)
        np.testing.assert_allclose(probs_un, probs_in, rtol=0, atol=0, err_msg="Holdout probabilities diverged")

    # 5. Verify diagnostic artifacts were written ONLY for instrumented pipeline
    diag_dir = run_dir_inst / "layer2_diagnostics"
    assert diag_dir.exists(), "Diagnostic directory must be created when instrumentation is enabled"
    assert (diag_dir / "train_column_identities.json").exists()
    assert (diag_dir / "train_summary_stats.json").exists()
    assert (diag_dir / "train_row_ids.json").exists()
    assert (diag_dir / "Layer2_LogisticRegression_pipeline_wrapper.joblib").exists()
    assert (diag_dir / "Layer2_LogisticRegression_meta_model.joblib").exists()

    # 6. Verify production method signature of _evaluate_holdout is byte-identical and unchanged
    import inspect
    sig = inspect.signature(V5Pipeline._evaluate_holdout)
    assert list(sig.parameters.keys()) == ["self", "result", "df_holdout", "target_col"], (
        f"_evaluate_holdout signature must be byte-identical to original: got {sig}"
    )
    for p_name, param in sig.parameters.items():
        assert param.default is inspect.Parameter.empty, f"Parameter {p_name} must not have a default value"


def test_layer2_instrumentation_column_identities_and_diagnostics_recorded(tmp_path: Path):
    """
    Acceptance Criterion 2:
    Both matrices' column-identity lists are recorded and have equal length.
    All required diagnostic artifacts (training & inference matrices, row IDs, summary stats,
    coefficients, and joblib models) are persisted and verifiable.
    """
    df_train, df_holdout = _build_fixed_dataset(n_samples=250, seed=42)
    n_samples = len(df_train)
    fold_mapping = {f"row_{i}": i % 5 for i in range(n_samples)}

    run_dir = tmp_path / "run_diagnostics"
    run_dir.mkdir(parents=True, exist_ok=True)

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.run_dir = str(run_dir)
    pipeline.fold_mapping = fold_mapping
    pipeline.n_folds = 5
    pipeline.config = {"stage2_multistack_enabled": True}

    candidates = _build_base_candidates(df_train, n_folds=5, seed=42)
    l2_candidates = pipeline._build_layer2_meta_candidates(
        candidates=candidates,
        df_raw=df_train,
        target_col="target",
        task_type="binary",
    )

    diag_dir = run_dir / "layer2_diagnostics"
    models_dir = run_dir / "models"

    # 1. Check training diagnostic artifacts
    assert (diag_dir / "train_meta_X.npy").exists(), "train_meta_X.npy must be persisted"
    assert (diag_dir / "train_column_identities.json").exists(), "train_column_identities.json must be persisted"
    assert (diag_dir / "train_row_ids.json").exists(), "train_row_ids.json must be persisted"
    assert (diag_dir / "train_summary_stats.json").exists(), "train_summary_stats.json must be persisted"
    assert (diag_dir / "meta_model_fitted_coefficients.json").exists(), "meta_model_fitted_coefficients.json must be persisted"

    # 2. Check models saved alongside Layer-1 artifacts
    assert (models_dir / "candidate_layer2_Layer2_LogisticRegression.joblib").exists()
    assert (models_dir / "candidate_layer2_Layer2_LogisticRegression_meta_model.joblib").exists()

    # Find the Layer2_LogisticRegression wrapper
    l2_logreg_cand = next(c for c in l2_candidates if c["model"] == "Layer2_LogisticRegression")
    wrapper: Layer2PipelineWrapper = l2_logreg_cand["pipeline"]

    # 3. Trigger holdout inference
    holdout_rids = df_holdout["_row_id"].tolist()
    wrapper.enable_holdout_diagnostics(diagnostics_dir=diag_dir, row_ids=holdout_rids)

    # Perform inference (simulating the pipeline's holdout evaluation)
    preds = wrapper.predict(df_holdout)
    probs = wrapper.predict_proba(df_holdout)
    assert len(preds) == len(df_holdout)
    assert probs.shape == (len(df_holdout), 2)

    # 4. Check inference diagnostic artifacts
    assert (diag_dir / "holdout_inference_meta_X.npy").exists(), "holdout_inference_meta_X.npy must be persisted"
    assert (diag_dir / "holdout_inference_column_identities.json").exists(), "holdout_inference_column_identities.json must be persisted"
    assert (diag_dir / "holdout_inference_row_ids.json").exists(), "holdout_inference_row_ids.json must be persisted"
    assert (diag_dir / "holdout_inference_summary_stats.json").exists(), "holdout_inference_summary_stats.json must be persisted"

    # 5. Verify column-identities lists
    with open(diag_dir / "train_column_identities.json", "r") as f:
        train_cols = json.load(f)
    with open(diag_dir / "holdout_inference_column_identities.json", "r") as f:
        holdout_cols = json.load(f)

    assert isinstance(train_cols, list) and len(train_cols) > 0
    assert isinstance(holdout_cols, list) and len(holdout_cols) > 0
    # Core acceptance: both lists are recorded and have EQUAL length
    assert len(train_cols) == len(holdout_cols), (
        f"Column identity lengths diverge: train={len(train_cols)} vs holdout={len(holdout_cols)}"
    )
    assert train_cols == holdout_cols, "Column identities must match in exact sequence"

    # 6. Verify column breakdown (raw, base_prob, logit)
    raw_cols = [c for c in train_cols if c.startswith("raw:")]
    base_cols = [c for c in train_cols if c.startswith("base_prob:")]
    logit_cols = [c for c in train_cols if c.startswith("logit:")]

    assert len(raw_cols) == 4, f"Expected 4 raw features, got {len(raw_cols)}"
    assert len(base_cols) == 2, f"Expected 2 base candidate probs, got {len(base_cols)}"
    assert len(logit_cols) == 2, f"Expected 2 logit-transformed copies, got {len(logit_cols)}"
    assert len(train_cols) == len(raw_cols) + len(base_cols) + len(logit_cols)

    # 7. Verify matrices match column length and row counts
    train_meta_X = np.load(diag_dir / "train_meta_X.npy")
    holdout_meta_X = np.load(diag_dir / "holdout_inference_meta_X.npy")

    assert train_meta_X.shape[1] == len(train_cols)
    assert holdout_meta_X.shape[1] == len(holdout_cols)
    assert train_meta_X.shape[0] == n_samples
    assert holdout_meta_X.shape[0] == len(df_holdout)

    with open(diag_dir / "train_row_ids.json") as f:
        train_rids = json.load(f)
    assert len(train_rids) == train_meta_X.shape[0]

    with open(diag_dir / "holdout_inference_row_ids.json") as f:
        inf_rids = json.load(f)
    assert inf_rids == holdout_rids

    # 8. Verify summary statistics structure
    with open(diag_dir / "train_summary_stats.json") as f:
        t_stats = json.load(f)
    with open(diag_dir / "holdout_inference_summary_stats.json") as f:
        h_stats = json.load(f)

    assert len(t_stats) == len(train_cols)
    assert len(h_stats) == len(holdout_cols)
    for stat_entry in t_stats + h_stats:
        for metric in ("mean", "sd", "min", "max"):
            assert metric in stat_entry
            assert isinstance(stat_entry[metric], (int, float))

    # 9. Verify fitted coefficients are paired with column identities
    with open(diag_dir / "meta_model_fitted_coefficients.json") as f:
        coef_info = json.load(f)

    assert coef_info["model_name"] == "Layer2_LogisticRegression"
    assert "intercept" in coef_info
    assert len(coef_info["coefficients"]) == len(train_cols)
    for j, c_rec in enumerate(coef_info["coefficients"]):
        assert c_rec["index"] == j
        assert c_rec["column"] == train_cols[j]
        assert "coef" in c_rec

    # 10. Verify persisted joblib models can be loaded and reproduce predictions
    wrapper_loaded = joblib.load(diag_dir / "Layer2_LogisticRegression_pipeline_wrapper.joblib")
    meta_model_loaded = joblib.load(diag_dir / "Layer2_LogisticRegression_meta_model.joblib")

    assert isinstance(wrapper_loaded, Layer2PipelineWrapper)
    preds_loaded = wrapper_loaded.predict(df_holdout)
    probs_loaded = wrapper_loaded.predict_proba(df_holdout)
    np.testing.assert_array_equal(preds_loaded, preds)
    np.testing.assert_allclose(probs_loaded, probs, rtol=0, atol=0)


def test_layer2_size_guard_omits_large_matrices_unless_flagged(tmp_path: Path):
    """
    Verifies that when meta_X exceeds max_matrix_bytes, summary stats and column
    identities are still saved, but full .npy matrices are omitted unless config flag is True.
    """
    df_train, df_holdout = _build_fixed_dataset(n_samples=250, seed=42)
    n_samples = len(df_train)
    fold_mapping = {f"row_{i}": i % 5 for i in range(n_samples)}

    # Case A: Size guard active (max_matrix_bytes tiny, flag False)
    run_dir_guarded = tmp_path / "run_guarded"
    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.run_dir = str(run_dir_guarded)
    pipeline.fold_mapping = fold_mapping
    pipeline.n_folds = 5
    pipeline.config = {
        "stage2_multistack_enabled": True,
        "layer2_max_matrix_bytes": 100,
        "layer2_save_full_matrices": False,
    }

    candidates = _build_base_candidates(df_train, n_folds=5, seed=42)
    l2_cands = pipeline._build_layer2_meta_candidates(
        candidates=candidates,
        df_raw=df_train,
        target_col="target",
        task_type="binary",
    )

    diag_dir = run_dir_guarded / "layer2_diagnostics"
    # Column identities and summary stats must ALWAYS be persisted
    assert (diag_dir / "train_column_identities.json").exists()
    assert (diag_dir / "train_summary_stats.json").exists()
    # But full matrix is omitted
    assert not (diag_dir / "train_meta_X.npy").exists(), "Full matrix should have been omitted due to size"

    # Also test inference size guard
    wrapper: Layer2PipelineWrapper = l2_cands[0]["pipeline"]
    wrapper.enable_holdout_diagnostics(diagnostics_dir=diag_dir, row_ids=df_holdout["_row_id"].tolist())
    wrapper.predict(df_holdout)

    assert (diag_dir / "holdout_inference_column_identities.json").exists()
    assert (diag_dir / "holdout_inference_summary_stats.json").exists()
    assert not (diag_dir / "holdout_inference_meta_X.npy").exists(), "Inference full matrix should have been omitted due to size"

    # Case B: Flag enabled (layer2_save_full_matrices=True)
    run_dir_forced = tmp_path / "run_forced"
    pipeline.run_dir = str(run_dir_forced)
    pipeline.config["layer2_save_full_matrices"] = True

    l2_cands_forced = pipeline._build_layer2_meta_candidates(
        candidates=candidates,
        df_raw=df_train,
        target_col="target",
        task_type="binary",
    )
    diag_dir_forced = run_dir_forced / "layer2_diagnostics"
    assert (diag_dir_forced / "train_meta_X.npy").exists(), "Full matrix should be saved when layer2_save_full_matrices=True"


def test_layer2_pipeline_evaluate_holdout_persists_inference_diagnostics(tmp_path: Path):
    """
    Verifies that calling V5Pipeline._evaluate_holdout with _l2_capture_context='holdout'
    automatically records the inference meta-features, column identities, row IDs,
    and summary stats without triggering any redundant evaluations.
    Also verifies that confirmation evaluation (no holdout context) does NOT trigger it.
    """
    df_train, df_holdout = _build_fixed_dataset(n_samples=250, seed=42)
    n_samples = len(df_train)
    fold_mapping = {f"row_{i}": i % 5 for i in range(n_samples)}

    run_dir = tmp_path / "run_eval_holdout"
    run_dir.mkdir(parents=True, exist_ok=True)

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.run_dir = str(run_dir)
    pipeline.fold_mapping = fold_mapping
    pipeline.n_folds = 5
    pipeline.config = {"stage2_multistack_enabled": True}
    pipeline.latest_h1_plan = {}
    pipeline.benchmark_manifest = {"primary_metric": "accuracy"}

    candidates = _build_base_candidates(df_train, n_folds=5, seed=42)
    l2_candidates = pipeline._build_layer2_meta_candidates(
        candidates=candidates,
        df_raw=df_train,
        target_col="target",
        task_type="binary",
    )

    diag_dir = run_dir / "layer2_diagnostics"
    finalist = l2_candidates[0]

    # 1. Test confirmation evaluation (no holdout context) - must NOT create holdout diagnostics
    pipeline._l2_capture_context = None
    score_conf, err_conf = pipeline._evaluate_holdout(
        result=finalist,
        df_holdout=df_holdout,
        target_col="target",
    )
    assert score_conf is not None and err_conf is None
    assert not (diag_dir / "holdout_inference_meta_X.npy").exists()
    assert not (diag_dir / "holdout_inference_column_identities.json").exists()

    # 2. Test terminal holdout evaluation (_l2_capture_context='holdout') - MUST create holdout diagnostics
    pipeline._l2_capture_context = "holdout"
    try:
        score_holdout, err_holdout = pipeline._evaluate_holdout(
            result=finalist,
            df_holdout=df_holdout,
            target_col="target",
        )
    finally:
        pipeline._l2_capture_context = None
    assert score_holdout is not None and err_holdout is None
    assert (diag_dir / "holdout_inference_meta_X.npy").exists()
    assert (diag_dir / "holdout_inference_column_identities.json").exists()
    assert (diag_dir / "holdout_inference_row_ids.json").exists()
    assert (diag_dir / "holdout_inference_summary_stats.json").exists()

    with open(diag_dir / "holdout_inference_row_ids.json") as f:
        rids = json.load(f)
    assert rids == df_holdout["_row_id"].tolist()


def test_evaluate_holdout_signature_and_monkeypatch_contract(tmp_path: Path):
    """
    Contract regression test:
    Verify that _evaluate_holdout signature is unchanged (self, result, df_holdout, target_col),
    accepts positional arguments without kwargs, and can be monkeypatched with 3-argument callables
    (as done by test_confirmation_pass_runs_once_and_permits_terminal_audit and confirmation-gate tests)
    without TypeError or signature divergence.
    """
    import inspect
    from unittest.mock import MagicMock
    from backend.brain.v5.v5_pipeline import RunState

    sig = inspect.signature(V5Pipeline._evaluate_holdout)
    assert list(sig.parameters.keys()) == ["self", "result", "df_holdout", "target_col"], (
        f"Production signature changed: {sig}"
    )
    for p_name, param in sig.parameters.items():
        assert param.default is inspect.Parameter.empty, f"Parameter {p_name} must not have a default value"

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.run_dir = str(tmp_path)
    pipeline._run_state_machine = MagicMock()
    pipeline._run_state_machine.state = RunState.S_TERMINAL_ELIGIBLE
    pipeline.terminal_eval_ledger = MagicMock()
    pipeline.confirmation_outcome = "PASS"
    pipeline._verify_persisted_confirmation_pass_receipt = MagicMock()
    pipeline._terminal_eval_request = MagicMock()
    pipeline._export = MagicMock(return_value={"status": "ok"})

    # Case A: 3-argument function
    calls_3arg = []
    def custom_eval_3arg(_result, partition, _target):
        calls_3arg.append(partition)
        return 0.92, None

    pipeline._evaluate_holdout = custom_eval_3arg
    result = {"model": "candidate", "val_score": 0.90}
    df_holdout = pd.DataFrame({"feat": [1, 2], "target": [0, 1]})

    out_3arg = pipeline._terminal_audit_and_export(result, "test", 1, df_holdout, "target")
    assert len(calls_3arg) == 1
    assert out_3arg["status"] == "ok"
    assert pipeline._l2_capture_context is None

    # Case B: lambda with varargs positional only (lambda *_: ...)
    calls_lambda = []
    def lambda_eval(*args):
        calls_lambda.append(args)
        return 0.90, None

    pipeline._evaluate_holdout = lambda_eval
    out_lambda = pipeline._terminal_audit_and_export(result, "test", 1, df_holdout, "target")
    assert len(calls_lambda) == 1
    assert len(calls_lambda[0]) == 3
    assert out_lambda["status"] == "ok"
    assert pipeline._l2_capture_context is None

