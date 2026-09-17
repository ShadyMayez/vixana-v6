"""T-081 fix — holdout evaluation must not crash when the finalist is a StackedEnsemble.

Found 2026-09-02 during Competitive Accuracy Plan Phase D (see docs/aip/
CAP_D_POSTHOC_ENSEMBLE_VERIFICATION.md): `_evaluate_holdout`'s `is_stacked` branch never
binds `X_holdout`, but downstream code (`pipeline.predict_proba(X_holdout)`) references it
unconditionally, so any run where post-hoc stacking is accepted crashes holdout evaluation
with UnboundLocalError, cascading into ConfirmationFailedError. Reproduced here directly,
pre-fix, then fixed by binding X_holdout in both branches.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from backend.brain.v5.v5_pipeline import StackedEnsemble, V5Pipeline


def _make_stacked_result_and_holdout():
    rng = np.random.RandomState(0)
    n = 60
    df = pd.DataFrame(
        {
            "f0": rng.normal(size=n),
            "f1": rng.normal(size=n),
            "target": rng.randint(0, 2, size=n),
        }
    )

    def _fit_member(seed: int) -> Pipeline:
        pipe = Pipeline(
            [("scaler", StandardScaler()), ("clf", LogisticRegression(random_state=seed))]
        )
        pipe.fit(df[["f0", "f1"]], df["target"])
        return pipe

    candidates = [
        {"model": "A", "pipeline": _fit_member(1), "feature_cols": ["f0", "f1"]},
        {"model": "B", "pipeline": _fit_member(2), "feature_cols": ["f0", "f1"]},
    ]
    meta_est = LogisticRegression()
    meta_X = np.column_stack(
        [c["pipeline"].predict_proba(df[["f0", "f1"]])[:, 1] for c in candidates]
    )
    meta_est.fit(meta_X, df["target"])
    stacked = StackedEnsemble(candidates=candidates, meta_estimator=meta_est, target_col="target")

    result = {
        "pipeline": stacked,
        "model": "StackedEnsemble(A+B)",
        "metric_name": "accuracy",
        "task_type": "binary",
        "evaluation_recipe": {
            "feature_plan": {},
            "feature_transformer": None,
            "target_policy": {"kind": "identity", "classes": [0, 1]},
            "task_type": "binary",
            "decision_threshold": 0.5,
        },
    }

    df_holdout = pd.DataFrame(
        {
            "f0": rng.normal(size=20),
            "f1": rng.normal(size=20),
            "target": rng.randint(0, 2, size=20),
        }
    )
    return result, df_holdout


def test_evaluate_holdout_stacked_ensemble_does_not_crash():
    pipeline = V5Pipeline.__new__(V5Pipeline)
    result, df_holdout = _make_stacked_result_and_holdout()

    holdout_score, error = pipeline._evaluate_holdout(result, df_holdout, "target")

    assert error is None, f"holdout evaluation raised/returned an error: {error}"
    assert isinstance(holdout_score, float)


def test_evaluate_holdout_stacked_uses_same_frame_for_predict_and_predict_proba(monkeypatch):
    pipeline = V5Pipeline.__new__(V5Pipeline)
    result, df_holdout = _make_stacked_result_and_holdout()
    stacked = result["pipeline"]

    seen_predict_frames = []
    seen_proba_frames = []
    original_predict = stacked.predict
    original_predict_proba = stacked.predict_proba

    def spy_predict(X):
        seen_predict_frames.append(X)
        return original_predict(X)

    def spy_predict_proba(X):
        seen_proba_frames.append(X)
        return original_predict_proba(X)

    monkeypatch.setattr(stacked, "predict", spy_predict)
    monkeypatch.setattr(stacked, "predict_proba", spy_predict_proba)

    holdout_score, error = pipeline._evaluate_holdout(result, df_holdout, "target")

    assert error is None
    assert len(seen_predict_frames) == 1
    assert len(seen_proba_frames) == 1
    pd.testing.assert_frame_equal(
        seen_predict_frames[0].reset_index(drop=True),
        seen_proba_frames[0].reset_index(drop=True),
    )
