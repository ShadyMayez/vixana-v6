"""Resource-efficiency Item 6 — GPU residency enforcement.

Closed test list per docs/aip/P9H_GPU_RESIDENCY_PRECOMMITMENT.md. Call-count alone is not
sufficient (P9-e wiring-test lesson) — test 2 asserts ordering (evict before .to(device)),
not just that acquire() was called.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.model_router import VRAMResourceLock


def _classification_data(n=60, seed=0):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame({"f1": rng.normal(size=n), "f2": rng.normal(size=n)})
    y = (X["f1"] + X["f2"] > 0).astype(int).to_numpy()
    return X, y


def test_nn_training_acquires_vram_lock(monkeypatch):
    from backend.agents.custom_tabular_nn import VixanaTabularNNClassifier

    calls = []
    monkeypatch.setattr(VRAMResourceLock, "evict_vram", lambda self: calls.append("evict") or True)

    X, y = _classification_data()
    model = VixanaTabularNNClassifier(max_epochs=3, patience=1, random_state=42)
    model.fit(X, y)

    assert model.fit_backend_ == "torch"
    assert calls.count("evict") == 1


def test_nn_training_evicts_before_claiming_gpu(monkeypatch):
    from backend.agents.custom_tabular_nn import VixanaTabularNNClassifier
    import backend.agents.custom_tabular_nn as m

    order = []
    monkeypatch.setattr(VRAMResourceLock, "evict_vram", lambda self: order.append("evict") or True)

    real_ensure_nn_classes = m._ensure_nn_classes
    assert real_ensure_nn_classes(), "torch must be available to test ordering against a real .to()"

    real_to = m._TabularNet.to

    def spy_to(self, device):
        order.append("to_device")
        return real_to(self, device)

    monkeypatch.setattr(m._TabularNet, "to", spy_to, raising=True)

    X, y = _classification_data()
    model = VixanaTabularNNClassifier(max_epochs=3, patience=1, random_state=42)
    model.fit(X, y)

    assert model.fit_backend_ == "torch"
    assert order == ["evict", "to_device"], order


def test_transformer_training_evicts_before_claiming_gpu(monkeypatch):
    from backend.agents.custom_tabular_nn import VixanaTabularTransformerClassifier
    import backend.agents.custom_tabular_nn as m

    order = []
    monkeypatch.setattr(VRAMResourceLock, "evict_vram", lambda self: order.append("evict") or True)

    assert m._ensure_nn_classes()
    real_to = m._TabularTransformerNet.to

    def spy_to(self, device):
        order.append("to_device")
        return real_to(self, device)

    monkeypatch.setattr(m._TabularTransformerNet, "to", spy_to, raising=True)

    X, y = _classification_data()
    model = VixanaTabularTransformerClassifier(max_epochs=3, patience=1, random_state=42)
    model.fit(X, y)

    assert model.fit_backend_ == "torch_transformer"
    assert order == ["evict", "to_device"], order
