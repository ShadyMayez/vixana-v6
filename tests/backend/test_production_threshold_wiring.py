"""The cross-fitted threshold must reach production, and must not see the scored rows.

This is the single measured gain of the accuracy program (+0.0381 balanced accuracy).
Before this it existed only in a receipt: production reported
`"threshold_policy": "MODEL_DEFAULT_NOT_TUNED"` and called .predict(), a hardcoded 0.5.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from backend.brain.v5 import v6_confirmation_scorer as scorer


def _data(n: int = 300, seed: int = 3):
    rng = np.random.default_rng(seed)
    signal = rng.normal(size=n)
    x = pd.DataFrame({"a": signal, "b": rng.normal(size=n)})
    y = pd.Series((signal + rng.normal(scale=0.7, size=n) > 0.6).astype(int))
    return x, y


def _factory():
    return Pipeline([("preprocess", StandardScaler()),
                     ("model", LogisticRegression(max_iter=500))])


def test_pt1_a_threshold_is_produced_and_is_a_probability() -> None:
    x, y = _data()
    tau = scorer._cross_fitted_threshold(_factory, x, y)
    assert tau is not None
    assert 0.0 <= tau <= 1.0


def test_pt2_the_threshold_is_chosen_on_the_fit_rows_only() -> None:
    """Only x_fit is ever passed in. The scored partition is not an argument at all,
    so it cannot influence the operating point even by mistake."""
    import inspect

    signature = inspect.signature(scorer._cross_fitted_threshold)
    assert list(signature.parameters)[:3] == ["pipeline_factory", "x_fit", "y_fit"]
    assert "x_score" not in signature.parameters
    assert "confirmation_df" not in signature.parameters


def test_pt3_a_model_without_probabilities_keeps_the_library_default() -> None:
    """No probabilities means no honest threshold, so none is invented."""
    from sklearn.svm import LinearSVC

    def no_proba():
        return Pipeline([("preprocess", StandardScaler()), ("model", LinearSVC())])

    x, y = _data()
    assert scorer._cross_fitted_threshold(no_proba, x, y) is None


def test_pt4_the_threshold_beats_the_default_on_an_imbalanced_problem() -> None:
    """The reason to wire it at all. If this stops holding, the wiring is pointless."""
    from sklearn.metrics import balanced_accuracy_score
    from sklearn.model_selection import train_test_split

    x, y = _data(600, seed=11)
    x_fit, x_score, y_fit, y_score = train_test_split(
        x, y, test_size=0.4, random_state=0, stratify=y
    )
    tau = scorer._cross_fitted_threshold(_factory, x_fit.reset_index(drop=True),
                                         y_fit.reset_index(drop=True))
    fitted = _factory().fit(x_fit, y_fit)
    proba = fitted.predict_proba(x_score)[:, 1]
    at_half = balanced_accuracy_score(y_score, (proba >= 0.5).astype(int))
    at_tau = balanced_accuracy_score(y_score, (proba >= tau).astype(int))
    assert at_tau >= at_half - 1e-9, f"cross-fitted tau {tau:.3f} lost to 0.5"


def test_pt5_each_fold_gets_a_fresh_estimator() -> None:
    """Reusing one fitted estimator across folds would leak between them."""
    built: list[object] = []

    def counting_factory():
        pipe = _factory()
        built.append(pipe)
        return pipe

    x, y = _data()
    scorer._cross_fitted_threshold(counting_factory, x, y)
    assert len(built) >= 6  # one probe + one per fold
    assert len({id(p) for p in built}) == len(built)


def test_pt6_production_no_longer_hardcodes_the_default() -> None:
    """The scorer must consult a threshold rather than calling .predict() blindly."""
    from pathlib import Path

    source = Path(scorer.__file__).read_text(encoding="utf-8")
    assert "_cross_fitted_threshold" in source
    assert "predict_proba(x_score)" in source
