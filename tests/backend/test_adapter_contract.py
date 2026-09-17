"""
External AutoML Adapter Contract Verification Tests.

Verifies that all registered adapters satisfy the common `ExternalAutoMLAdapter`
interface and pass capability checks, schema validation, and resource estimation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.external_adapter import (
    AdapterRegistry,
    ExternalAutoMLAdapter,
    FakeAdapter,
    SchemaProfile,
    TaskType,
)
from backend.brain.v5.adapters.flaml_adapter import FLAMLAdapter
from backend.brain.v5.adapters.tabpfn_adapter import TabPFNAdapter


def test_fake_adapter_registration_and_filtering():
    """Verify AdapterRegistry registration and task filtering."""
    registry = AdapterRegistry()
    fake = FakeAdapter()
    registry.register(fake)

    assert "fake" in registry.list_available()
    assert registry.get("fake") == fake

    # Filter by task
    binary_adapters = registry.filter_by_task(TaskType.BINARY)
    assert fake in binary_adapters

    # Filter by schema
    profile = SchemaProfile(n_rows=50, n_features=3, task_type=TaskType.BINARY)
    matching = registry.filter_by_schema(profile)
    assert fake in matching


def test_flaml_adapter_contract():
    """Verify FLAMLAdapter satisfies the contract interface."""
    adapter = FLAMLAdapter()
    assert adapter.name == "flaml"

    caps = adapter.capabilities
    assert TaskType.BINARY in caps.supported_task_types
    assert TaskType.REGRESSION in caps.supported_task_types

    profile = SchemaProfile(n_rows=100, n_features=4, task_type=TaskType.BINARY)
    if adapter.is_available():
        val = adapter.validate_schema(profile)
        assert val.valid
        est = adapter.estimate_resources(profile)
        assert est.memory_mb > 0
        assert est.wall_time_seconds > 0
    else:
        val = adapter.validate_schema(profile)
        assert not val.valid
        assert "not installed" in val.reason.lower()


def test_tabpfn_adapter_cpu_limit_validation():
    """Verify TabPFNAdapter rejects datasets > 5000 rows on CPU and accepts <= 5000 rows."""
    adapter = TabPFNAdapter()
    assert adapter.name == "TabPFN"
    assert adapter.is_available()

    # Small profile (valid)
    small_prof = SchemaProfile(n_rows=1000, n_features=20, task_type=TaskType.BINARY)
    val_small = adapter.validate_schema(small_prof)
    assert val_small.valid

    # Boundary profile (valid)
    bound_prof = SchemaProfile(n_rows=5000, n_features=20, task_type=TaskType.BINARY)
    val_bound = adapter.validate_schema(bound_prof)
    assert val_bound.valid

    # Large profile on CPU (invalid: exceeds CPU 5000 row limit)
    large_prof = SchemaProfile(n_rows=6368, n_features=30, task_type=TaskType.BINARY)
    val_large = adapter.validate_schema(large_prof)
    assert not val_large.valid
    assert "exceed TabPFN CPU limit" in val_large.reason


def test_tabpfn_fallback_on_large_n_classifier():
    """Verify VixanaTabPFNClassifier falls back gracefully without unhandled exceptions on N > 5000."""
    from backend.agents.custom_tabular_nn import VixanaTabPFNClassifier

    clf = VixanaTabPFNClassifier(device="cpu", random_state=42)
    # Synthetic dataset with >5000 samples
    X = np.random.randn(5050, 4).astype(np.float32)
    y = np.random.randint(0, 2, size=5050)

    clf.fit(X, y)
    assert clf.fit_backend_ == "vixana_nn_fallback"
    preds = clf.predict(X[:10])
    assert len(preds) == 10
    probs = clf.predict_proba(X[:10])
    assert probs.shape == (10, 2)

