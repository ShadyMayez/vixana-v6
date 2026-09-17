"""Family-budget cuts must use raw-score trend and raw-score noise together."""
from __future__ import annotations

import ast
import inspect
import textwrap

import numpy as np

import backend.orchestration.family_budget as family_budget_module
from backend.orchestration.family_budget import FamilyBudgetPolicy


def _series(kind: str, n: int = 40, seed: int = 7) -> list[float]:
    rng = np.random.default_rng(seed)
    trend = 0.004 if kind.endswith("improving") else 0.0
    noise = 0.0008 if kind.startswith("stable") else 0.02
    return [0.60 + trend * index + rng.normal(0.0, noise) for index in range(n)]


def _run(kind: str, policy: FamilyBudgetPolicy | None = None) -> tuple[int, str]:
    policy = policy or FamilyBudgetPolicy()
    decision = "continue"
    for score in _series(kind):
        decision, stats = policy.record_trial(kind, score, cycle_index=0)
        if decision != "continue":
            return stats.trials, decision
    return policy.snapshot(kind)["trials"], decision


def test_noise_derived_policy_discriminates_stable_and_volatile_series() -> None:
    """LOAD-BEARING: volatile improvement and volatile flatness must no longer tie."""
    outcomes = {kind: _run(kind) for kind in (
        "stable_improving", "stable_flat", "volatile_improving", "volatile_flat",
    )}

    assert outcomes["stable_improving"] == (40, "continue")
    assert outcomes["stable_flat"] == (13, "plateau_stop")
    assert outcomes["volatile_improving"] == (40, "continue")
    assert outcomes["volatile_flat"] == (13, "plateau_stop")
    assert outcomes["volatile_improving"] != outcomes["volatile_flat"]


def test_early_cut_uses_the_same_raw_trend_and_noise_rule() -> None:
    """Plateau's earlier default deadline must not hide a stale early-cut predicate."""
    policy = FamilyBudgetPolicy(plateau_trials=40)
    assert _run("volatile_improving", policy) == (40, "continue")

    policy = FamilyBudgetPolicy(plateau_trials=40)
    assert _run("volatile_flat", policy) == (15, "early_cut")


def test_short_series_never_falls_back_to_the_legacy_fixed_threshold() -> None:
    """Two and three scores do not authorize an early or plateau cut."""
    policy = FamilyBudgetPolicy(early_cut_trials=2, plateau_trials=1, base_trial_cap=40)
    decisions = []
    for score in (0.80, 0.80, 0.80):
        decision, _stats = policy.record_trial("short", score, cycle_index=0)
        decisions.append(decision)

    snapshot = policy.snapshot("short")
    assert decisions == ["continue", "continue", "continue"]
    assert snapshot["noise_mde"] is None
    assert snapshot["noise_mde"] != 0.002


def test_static_family_blocklist_is_deleted_and_remaining_api_is_intact() -> None:
    """Static score/name skips must not return to the general family-budget policy."""
    assert not hasattr(FamilyBudgetPolicy, "should_skip_family")

    public_methods = {name for name, value in inspect.getmembers(FamilyBudgetPolicy, inspect.isfunction)}
    assert {"start_family", "record_trial", "snapshot", "cycle_snapshots"} <= public_methods


def test_main_has_no_static_family_skip_reference() -> None:
    """The final-phase evaluator must not invoke or import the deleted policy hook."""
    main_path = family_budget_module.__file__.replace(
        "orchestration/family_budget.py", "main.py"
    )
    main_tree = ast.parse(open(main_path, encoding="utf-8").read(), filename=main_path)

    references = [
        node
        for node in ast.walk(main_tree)
        if (
            isinstance(node, ast.Attribute) and node.attr == "should_skip_family"
        )
        or (
            isinstance(node, ast.Name) and node.id == "should_skip_family"
        )
        or (
            isinstance(node, (ast.Import, ast.ImportFrom))
            and any(alias.name == "should_skip_family" for alias in node.names)
        )
    ]
    assert references == []


def test_family_budget_imports_shared_raw_statistics_without_a_local_copy() -> None:
    """Structural guard against a second, drifting implementation of the computation."""
    module_tree = ast.parse(inspect.getsource(family_budget_module))
    imports = {
        alias.name
        for node in ast.walk(module_tree)
        if isinstance(node, ast.ImportFrom)
        and node.module == "backend.orchestration.raw_score_statistics"
        for alias in node.names
    }
    assert imports == {"raw_half_difference", "raw_noise_mde"}

    function_names = {
        node.name for node in ast.walk(module_tree) if isinstance(node, ast.FunctionDef)
    }
    assert "raw_half_difference" not in function_names
    assert "raw_noise_mde" not in function_names

    record_tree = ast.parse(textwrap.dedent(inspect.getsource(FamilyBudgetPolicy.record_trial)))
    calls = {
        node.func.id
        for node in ast.walk(record_tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert {"raw_half_difference", "raw_noise_mde"} <= calls
