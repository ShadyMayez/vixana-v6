"""T-079 — NN/Transformer training path was dead code (module-import-order defect).

Closed test list per docs/aip/T079_NN_DEAD_CODE_PRECOMMITMENT.md. Behavioural: assert the
fitted estimator's model_ is the real torch class, not merely that no exception was raised
and not merely a string field — a string could be wrong independent of what actually ran.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.agents import custom_tabular_nn as m
from backend.agents.custom_tabular_nn import (
    VixanaTabularNNClassifier,
    VixanaTabularNNRegressor,
    VixanaTabularTransformerClassifier,
    VixanaTabularTransformerRegressor,
)


def _classification_data(n=120, seed=0):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame(
        {
            "f1": rng.normal(size=n),
            "f2": rng.normal(size=n),
        }
    )
    y = (X["f1"] + X["f2"] > 0).astype(int).to_numpy()
    return X, y


def _regression_data(n=120, seed=1):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame(
        {
            "f1": rng.normal(size=n),
            "f2": rng.normal(size=n),
        }
    )
    y = (X["f1"] * 2.0 - X["f2"]).to_numpy()
    return X, y


def test_nn_classifier_trains_via_real_torch_class():
    X, y = _classification_data()
    model = VixanaTabularNNClassifier(max_epochs=5, patience=2, random_state=42)
    model.fit(X, y)
    assert model.fit_backend_ == "torch"
    assert type(model.model_) is m._TabularNet


def test_nn_regressor_trains_via_real_torch_class():
    X, y = _regression_data()
    model = VixanaTabularNNRegressor(max_epochs=5, patience=2, random_state=42)
    model.fit(X, y)
    assert model.fit_backend_ == "torch"
    assert type(model.model_) is m._TabularNet


def test_transformer_classifier_trains_via_real_torch_class():
    X, y = _classification_data()
    model = VixanaTabularTransformerClassifier(max_epochs=5, patience=2, random_state=42)
    model.fit(X, y)
    assert model.fit_backend_ == "torch_transformer"
    assert type(model.model_) is m._TabularTransformerNet


def test_transformer_regressor_trains_via_real_torch_class():
    X, y = _regression_data()
    model = VixanaTabularTransformerRegressor(max_epochs=5, patience=2, random_state=42)
    model.fit(X, y)
    assert model.fit_backend_ == "torch_transformer"
    assert type(model.model_) is m._TabularTransformerNet


def test_fit_does_not_swallow_class_construction_typeerror(monkeypatch):
    X, y = _classification_data()

    class _BrokenTabularNet:
        pass  # no-arg stub, reproduces the exact historical bug shape

    monkeypatch.setattr(m, "_TabularNet", _BrokenTabularNet)
    model = VixanaTabularNNClassifier(max_epochs=5, patience=2, random_state=42)
    with pytest.raises(TypeError):
        model.fit(X, y)


def test_fit_still_falls_back_on_runtime_error(monkeypatch):
    X, y = _classification_data()

    def boom(self, X_fit, y_fit, classifier, *args, **kwargs):
        raise RuntimeError("simulated cuda failure")

    monkeypatch.setattr(VixanaTabularNNClassifier, "_fit_neural", boom, raising=True)
    model = VixanaTabularNNClassifier(max_epochs=5, patience=2, random_state=42)
    fitted = model.fit(X, y)
    assert fitted.fit_backend_ == "sklearn_fallback_after_torch_failure"
    assert fitted.last_fit_error_ == "simulated cuda failure"
