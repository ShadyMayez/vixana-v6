from __future__ import annotations

import numpy as np
import pandas as pd

from backend.agents.custom_tabular_nn import VixanaTabularNNClassifier


def test_tabular_nn_classifier_falls_back_to_sklearn_when_torch_path_fails(monkeypatch) -> None:
    X = pd.DataFrame(
        {
            "speed": [4.4, 4.5, 4.6, 4.7, 4.3, 4.8],
            "jump": [38.0, 36.0, 35.0, 34.0, 39.0, 33.0],
        }
    )
    y = np.array([1, 1, 0, 0, 1, 0])

    class DummyModule:
        pass

    import types
    fake_nn = types.SimpleNamespace(Module=DummyModule)
    monkeypatch.setattr("backend.agents.custom_tabular_nn.torch", object())
    monkeypatch.setattr("backend.agents.custom_tabular_nn.nn", fake_nn)
    monkeypatch.setattr("backend.agents.custom_tabular_nn.DataLoader", object())
    monkeypatch.setattr("backend.agents.custom_tabular_nn.TensorDataset", object())

    def boom(self, X_fit, y_fit, classifier, *args, **kwargs):  # noqa: ANN001
        raise RuntimeError("torch path failed")

    monkeypatch.setattr(VixanaTabularNNClassifier, "_fit_neural", boom, raising=True)
    model = VixanaTabularNNClassifier(max_epochs=5, batch_size=2, random_state=7)

    fitted = model.fit(X, y)
    preds = fitted.predict(X)
    proba = fitted.predict_proba(X)

    assert fitted.fit_backend_ == "sklearn_fallback_after_torch_failure"
    assert fitted.last_fit_error_ == "torch path failed"
    assert hasattr(fitted, "model_")
    assert len(preds) == len(X)
    assert proba.shape == (len(X), 2)


def test_tabpfn_classifier_fallback() -> None:
    from backend.agents.custom_tabular_nn import VixanaTabPFNClassifier
    X = pd.DataFrame({
        "a": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        "b": [2.0, 3.0, 4.5, 6.0, 7.5, 9.0],
    })
    y = np.array([0, 0, 1, 1, 0, 1])

    # Since tabpfn is not installed in the test environment, this should trigger fallback to VixanaTabularNNClassifier
    model = VixanaTabPFNClassifier(random_state=42)
    model.fit(X, y)

    assert model.fit_backend_ == "vixana_nn_fallback"
    preds = model.predict(X)
    proba = model.predict_proba(X)
    assert len(preds) == len(X)
    assert proba.shape == (len(X), 2)


def test_tabpfn_regressor_fallback() -> None:
    from backend.agents.custom_tabular_nn import VixanaTabPFNRegressor
    X = pd.DataFrame({
        "a": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        "b": [2.0, 3.0, 4.5, 6.0, 7.5, 9.0],
    })
    y = np.array([1.5, 2.5, 3.5, 4.5, 5.5, 6.5])

    model = VixanaTabPFNRegressor(random_state=42)
    model.fit(X, y)

    assert model.fit_backend_ == "vixana_nn_fallback"
    preds = model.predict(X)
    assert len(preds) == len(X)


def test_pytorch_estimators_serialization_consistency() -> None:
    import pickle
    from backend.agents.custom_tabular_nn import (
        VixanaTabularNNClassifier,
        VixanaTabularNNRegressor,
        VixanaTabularTransformerClassifier,
        VixanaTabularTransformerRegressor
    )
    
    # 1. Classification Data
    X_cls = pd.DataFrame({
        "feature1": np.random.randn(100),
        "feature2": np.random.randn(100),
    })
    y_cls = (X_cls["feature1"] + X_cls["feature2"] > 0).astype(int).to_numpy()

    # 2. Regression Data
    X_reg = pd.DataFrame({
        "feature1": np.random.randn(100),
        "feature2": np.random.randn(100),
    })
    y_reg = (X_reg["feature1"] * 2.0 - X_reg["feature2"]).to_numpy()

    # Test TabularNNClassifier
    clf = VixanaTabularNNClassifier(max_epochs=5, patience=2, random_state=42)
    clf.fit(X_cls, y_cls)
    assert clf.fit_backend_ == "torch"
    orig_proba = clf.predict_proba(X_cls)
    
    serialized_clf = pickle.dumps(clf)
    clf_reloaded = pickle.loads(serialized_clf)
    reloaded_proba = clf_reloaded.predict_proba(X_cls)
    assert np.allclose(orig_proba, reloaded_proba, atol=1e-6)

    # Test TabularTransformerClassifier
    trans_clf = VixanaTabularTransformerClassifier(max_epochs=5, patience=2, random_state=42)
    trans_clf.fit(X_cls, y_cls)
    assert trans_clf.fit_backend_ == "torch_transformer"
    orig_trans_proba = trans_clf.predict_proba(X_cls)
    
    serialized_trans_clf = pickle.dumps(trans_clf)
    trans_clf_reloaded = pickle.loads(serialized_trans_clf)
    reloaded_trans_proba = trans_clf_reloaded.predict_proba(X_cls)
    assert np.allclose(orig_trans_proba, reloaded_trans_proba, atol=1e-6)

    # Test TabularNNRegressor
    reg = VixanaTabularNNRegressor(max_epochs=5, patience=2, random_state=42)
    reg.fit(X_reg, y_reg)
    assert reg.fit_backend_ == "torch"
    orig_preds = reg.predict(X_reg)
    
    serialized_reg = pickle.dumps(reg)
    reg_reloaded = pickle.loads(serialized_reg)
    reloaded_preds = reg_reloaded.predict(X_reg)
    assert np.allclose(orig_preds, reloaded_preds, atol=1e-6)

    # Test TabularTransformerRegressor
    trans_reg = VixanaTabularTransformerRegressor(max_epochs=5, patience=2, random_state=42)
    trans_reg.fit(X_reg, y_reg)
    assert trans_reg.fit_backend_ == "torch_transformer"
    orig_trans_preds = trans_reg.predict(X_reg)
    
    serialized_trans_reg = pickle.dumps(trans_reg)
    trans_reg_reloaded = pickle.loads(serialized_trans_reg)
    reloaded_trans_preds = trans_reg_reloaded.predict(X_reg)
    assert np.allclose(orig_trans_preds, reloaded_trans_preds, atol=1e-6)
