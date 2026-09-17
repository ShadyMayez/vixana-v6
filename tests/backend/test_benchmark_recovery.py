from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.base_agent import (
    validate_context_budget,
    AGENT_OUTPUT_RESERVE_TOKENS,
    MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS,
)
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.stage2_hpo import CostFrugalAllocator
from backend.orchestration.tau_controller import TauController
from scripts.run_openml_benchmark import derive_preregistered_confirmation_floor


def test_validate_context_budget_fails_on_insufficient_tokens() -> None:
    """num_ctx lower than output reserve + overhead must raise ValueError."""
    with pytest.raises(ValueError) as exc_info:
        validate_context_budget(num_ctx=2048)
    assert "insufficient" in str(exc_info.value).lower()


def test_validate_context_budget_passes_on_positive() -> None:
    """num_ctx=8192 leaves ample input room and returns available tokens."""
    available = validate_context_budget(num_ctx=8192)
    expected = 8192 - AGENT_OUTPUT_RESERVE_TOKENS - MEASURED_SYSTEM_SCHEMA_OVERHEAD_TOKENS - 1
    assert available == expected
    assert available > 0


def test_get_required_families_small_n() -> None:
    """When n_rows <= 2000, TabPFN and ExtraTrees must be prioritized."""
    council = Stage2ModelCouncil.__new__(Stage2ModelCouncil)
    small_families = council.get_required_families(n_rows=1000)
    assert small_families[0] == "TabPFN"
    assert small_families[1] == "ExtraTrees"

    large_families = council.get_required_families(n_rows=50000)
    assert large_families[0] == "LightGBM"
    assert "TabPFN" in large_families


def test_benchmark_mode_disables_tau_target_reached() -> None:
    """When target=None (benchmark mode), TauController does not halt on TARGET_REACHED."""
    from backend.brain.v5.plan_schema import LoopOutcome
    from backend.orchestration.tau_controller import derive_budget, Observation, EvaluationOutcome

    budget = derive_budget(n_rows=100, n_features=5, task_type="binary")
    controller = TauController(
        budget=budget,
        k_folds=5,
        target=None,
    )
    obs = Observation(index=0, outcome=EvaluationOutcome.SCORED, fitness=0.99)
    verdict = controller.record(obs)
    assert verdict.outcome != LoopOutcome.TARGET_REACHED


def test_runner_reads_allocator_trials() -> None:
    """CostFrugalAllocator is the single source of truth for base trials."""
    allocator = CostFrugalAllocator()
    assert allocator.base_trials_per_family == 40


def test_preregistered_floor_derivation_independent() -> None:
    """P9-c floor must compute purely on raw input without requiring pipeline fitting."""
    np.random.seed(42)
    n = 200
    df = pd.DataFrame({
        "num1": np.random.randn(n),
        "num2": np.random.randn(n),
        "cat1": np.random.choice(["A", "B", "C"], size=n),
        "target": np.random.choice(["good", "bad"], size=n),
    })

    floor_auc = derive_preregistered_confirmation_floor(df, "target", "binary", "roc_auc")
    floor_acc = derive_preregistered_confirmation_floor(df, "target", "binary", "accuracy")

    assert isinstance(floor_auc, float)
    assert isinstance(floor_acc, float)
    assert 0.0 < floor_auc < 1.0
    assert 0.0 < floor_acc < 1.0
