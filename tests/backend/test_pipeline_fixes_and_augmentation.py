import numpy as np
import pandas as pd
import pytest
from backend.brain.v5.v5_pipeline import V5Pipeline, Layer2PipelineWrapper
from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.plan_schema import SMALL_DATASET_LIMIT
from backend.llm.timeout_policy import TimeoutPolicy, TimeoutMode


def test_small_dataset_limit_updated_to_2000():
    assert SMALL_DATASET_LIMIT == 2000


def test_timeout_policy_benchmark_defaults():
    policy = TimeoutPolicy()
    cfg = policy.get_config(TimeoutMode.BENCHMARK)
    assert cfg.timeout_seconds == 45.0
    assert cfg.max_retries == 1


def test_target_policy_with_string_labels():
    y_test = pd.Series(["bad", "good", "bad", "good", "good"])
    policy = {
        "kind": "mapping",
        "mapping": {"bad": 0, "good": 1, 0: 0, 1: 1},
        "classes": ["bad", "good"],
    }
    encoded, err = V5Pipeline._apply_committed_target_policy(y_test, policy)
    assert err is None
    np.testing.assert_array_equal(encoded, np.array([0, 1, 0, 1, 1]))


def test_target_policy_with_numeric_labels():
    y_test = pd.Series([0, 1, 0, 1, 1])
    policy = {
        "kind": "mapping",
        "mapping": {"bad": 0, "good": 1, 0: 0, 1: 1},
        "classes": ["bad", "good"],
    }
    encoded, err = V5Pipeline._apply_committed_target_policy(y_test, policy)
    assert err is None
    np.testing.assert_array_equal(encoded, np.array([0, 1, 0, 1, 1]))


def test_control_columns_excluded_from_fitted_features():
    df = pd.DataFrame({
        "num1": [1.0, 2.0, 3.0, 4.0],
        "num2": [10.0, 20.0, 30.0, 40.0],
        "_row_id": ["r0", "r1", "r2", "r3"],
        "_exclude_from_oof": [False, False, False, False],
        "_sample_weight": [1.0, 1.0, 1.0, 1.0],
        "target": [0, 1, 0, 1],
    })
    executor = DataTransformExecutor(df.copy(), target_col="target", plan={})
    executor.fit(df.copy())

    # Control cols must not be in fitted_feature_names_
    assert "_row_id" not in executor.fitted_feature_names_
    assert "_exclude_from_oof" not in executor.fitted_feature_names_
    assert "_sample_weight" not in executor.fitted_feature_names_

    # Transform on test data lacking control columns must succeed without error
    test_df = pd.DataFrame({
        "num1": [5.0, 6.0],
        "num2": [50.0, 60.0],
    })
    transformed = executor.transform(test_df)
    assert "_row_id" not in transformed.columns
    assert "_exclude_from_oof" not in transformed.columns


def test_compute_artifact_digest_mixed_keys():
    from backend.brain.v5.terminal_eval_contracts import compute_artifact_digest, compute_receipt_hash

    # Mixed int and str keys at root and nested levels
    nested_payload = {
        "model": "CatBoostClassifier",
        "target_policy": {
            0: "bad",
            1: "good",
            "name": "binary_target",
        },
        "oof_predictions": {
            0: [0.1, 0.9],
            1: [0.8, 0.2],
            "calibrated": True,
        },
    }

    # Must succeed deterministically without TypeError: '<' not supported between instances of 'int' and 'str'
    digest1 = compute_artifact_digest(nested_payload)
    digest2 = compute_artifact_digest(nested_payload)
    assert isinstance(digest1, str) and len(digest1) == 64
    assert digest1 == digest2

    # compute_receipt_hash must also succeed
    receipt_hash = compute_receipt_hash(nested_payload, prior_receipt_hash="abc")
    assert isinstance(receipt_hash, str) and len(receipt_hash) == 64


def test_tabpfn_serialization_and_unpickling():
    import pickle
    from backend.agents.custom_tabular_nn import VixanaTabPFNClassifier

    rng = np.random.default_rng(42)
    X = rng.normal(size=(50, 4))
    y = rng.integers(0, 2, size=50)

    clf = VixanaTabPFNClassifier(device="cpu", random_state=42)
    clf.fit(X, y)
    preds_before = clf.predict_proba(X)

    # Serialize and deserialize
    dumped = pickle.dumps(clf)
    clf_loaded = pickle.loads(dumped)

    # Must be fitted and produce identical probabilities
    assert hasattr(clf_loaded, "X_train_")
    assert hasattr(clf_loaded, "y_train_")
    preds_after = clf_loaded.predict_proba(X)
    np.testing.assert_allclose(preds_before, preds_after, atol=1e-5)


def test_metric_values_fallback_roc_auc_when_probs_missing():
    from backend.brain.v5.stage2_hpo import metric_values, MetricPolicy

    y_true = np.array([0, 1, 0, 1, 1, 0])
    y_pred = np.array([0, 1, 0, 1, 0, 0])
    # When probabilities are None, roc_auc should fall back to y_pred instead of returning None
    metrics = metric_values(y_true, y_pred, None, MetricPolicy(task_type="binary", primary="roc_auc"))
    assert metrics.get("roc_auc") is not None
    assert 0.0 <= metrics["roc_auc"] <= 1.0


def test_calibrated_confirmation_floor_small_n():
    from backend.accuracy.p9_confirmation_floor import derive_metric_aware_confirmation_floor

    # Blood-transfusion like dimensions: 748 rows, ~24% positive
    rng = np.random.default_rng(42)
    n_total = 748
    n_pos = int(n_total * 0.24)
    labels = np.array([1] * n_pos + [0] * (n_total - n_pos))
    rng.shuffle(labels)
    df = pd.DataFrame({"feat": rng.normal(size=n_total), "Class": labels})

    res = derive_metric_aware_confirmation_floor(df, "Class", metric_id="roc_auc", task_type="binary")
    floor = res["threshold_value"]
    # With z=1.96 calibrated for n_conf < 500, floor must be in reasonable range ~0.60-0.64, not >0.67
    assert 0.58 <= floor <= 0.65

