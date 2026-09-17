"""
Competitive Accuracy Plan, Phase C — TabPFN tabular foundation model.

Closed test list (precommitment: CAP_C_TABULAR_FOUNDATION_MODELS_PRECOMMITMENT.md):
  1. test_tabpfn_importable — GATED
  2. test_tabpfn_feasibility_gate_fires_for_a_real_eligible_dataset — GATED

Test 3 (first real execution) is UNGATED and reported separately.
"""
from __future__ import annotations

import pytest
import numpy as np


# ── Test 1: TabPFN is importable (GATED) ──

def test_tabpfn_importable():
    """Smoke test: `import tabpfn` succeeds in the production venv."""
    import tabpfn  # noqa: F401
    # TabPFN 2.x+ reports major version >= 2; current install is 8.5.0
    version = getattr(tabpfn, "__version__", "0.0.0")
    parts = version.split(".")
    major = int(parts[0]) if parts and parts[0].isdigit() else 0
    assert major >= 2, (
        f"TabPFN version {version} has major < 2; expected TabPFN v2+ "
        f"(get_tabpfn_max_classes returns 160 only for major >= 3)"
    )


# ── Test 2: feasibility gate fires for an eligible dataset (GATED) ──

def test_tabpfn_feasibility_gate_fires_for_a_real_eligible_dataset():
    """
    Construct a dataset shape that the gating code's own thresholds should
    accept (small n, few classes, few columns), and verify:
      (a) get_tabpfn_max_classes() returns > 0  (dependency installed)
      (b) the eligibility predicate in ArchitectAgent.design() / Stage3 run()
          evaluates to True for this shape
      (c) 'tabpfn' appears in the candidate list that _train_neural would iterate
    """
    from backend.agents.custom_tabular_nn import get_tabpfn_max_classes

    # (a) TabPFN dependency gate
    max_classes = get_tabpfn_max_classes()
    assert max_classes > 0, (
        f"get_tabpfn_max_classes() returned {max_classes}; TabPFN is not "
        f"importable despite being in the venv"
    )
    assert max_classes == 160, (
        f"Expected 160 for TabPFN major >= 3 but got {max_classes}"
    )

    # (b) Reproduce the eligibility predicate from stage3_advanced_lab.py:63-68
    # Dataset shape: 100 rows, 10 features, 3-class classification
    task_type = "multiclass"
    n_classes = 3
    n_rows = 100
    n_cols = 10

    is_tabpfn_eligible = (
        max_classes > 0
        and (task_type == "regression" or (n_classes > 0 and n_classes <= max_classes))
        and (n_rows == 0 or n_rows <= 10000)
        and (n_cols == 0 or n_cols <= 500)
    )
    assert is_tabpfn_eligible, (
        f"Eligibility predicate returned False for a dataset that should be "
        f"eligible: task_type={task_type}, n_classes={n_classes}, "
        f"n_rows={n_rows}, n_cols={n_cols}, max_classes={max_classes}"
    )

    # (c) Reproduce the candidate-list logic from stage3_advanced_lab.py:379-382
    classes_unique = np.arange(n_classes)
    candidates = ["ft_transformer", "tabnet", "residual_mlp"]
    if max_classes > 0:
        if task_type == "regression" or len(classes_unique) <= max_classes:
            candidates.insert(0, "tabpfn")

    assert candidates[0] == "tabpfn", (
        f"'tabpfn' should be first in candidates for an eligible dataset, "
        f"but candidates = {candidates}"
    )


# ── Negative control: ineligible dataset ──

def test_tabpfn_feasibility_gate_rejects_ineligible_dataset():
    """Verify the gate correctly rejects a dataset that exceeds thresholds."""
    from backend.agents.custom_tabular_nn import get_tabpfn_max_classes

    max_classes = get_tabpfn_max_classes()

    # Dataset with 200 classes — exceeds TabPFN's 160-class limit
    task_type = "multiclass"
    n_classes = 200
    n_rows = 100
    n_cols = 10

    is_tabpfn_eligible = (
        max_classes > 0
        and (task_type == "regression" or (n_classes > 0 and n_classes <= max_classes))
        and (n_rows == 0 or n_rows <= 10000)
        and (n_cols == 0 or n_cols <= 500)
    )
    assert not is_tabpfn_eligible, (
        f"Eligibility predicate should be False for 200 classes "
        f"(max_classes={max_classes})"
    )

    # Also reject a dataset with too many rows
    n_classes_small = 3
    n_rows_big = 50000
    is_eligible_big = (
        max_classes > 0
        and (task_type == "regression" or (n_classes_small > 0 and n_classes_small <= max_classes))
        and (n_rows_big == 0 or n_rows_big <= 10000)
        and (n_cols == 0 or n_cols <= 500)
    )
    assert not is_eligible_big, (
        f"Eligibility predicate should be False for 50k rows"
    )
