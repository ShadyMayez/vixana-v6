"""Phase 9 — nested, budgeted HPO.

HP-1 is the invariant: an inner fold that touches outer-validation rows is refused. A
hyperparameter chosen on the fold that judges it is not a measurement, and the failure is
invisible in every artifact -- only the number moves.
"""
from __future__ import annotations

import numpy as np
import pytest

from backend.accuracy import budgeted_hpo as HP
from backend.accuracy.model_families import FAMILIES


def _fixture_tokens_in(source: str) -> list[str]:
    """Identifier-boundary match, not substring.

    Substring matching flags "Age" inside "Agent" and would flag a column named "ID"
    almost everywhere. The rule is about identifiers, so the match must be too.
    """
    import re

    tokens = ("Drafted", "School", "Position", "Position_Type", "Player_Type",
              "Sprint_40yd", "Vertical_Jump", "Bench_Press_Reps", "Broad_Jump",
              "Agility_3cone", "Shuttle", "yield_grams", "Age", "Year", "Id")
    return [t for t in tokens if re.search(rf"\b{re.escape(t)}\b", source)]


def test_hp1_an_inner_fold_touching_outer_validation_is_refused() -> None:
    outer_validation = [90, 91, 92, 93]
    inner = [([0, 1, 2], [3, 4, 91])]  # 91 is reserved for outer judgment
    with pytest.raises(HP.NestedBoundaryViolation, match="not a measurement"):
        HP.assert_nested(inner, outer_validation)


def test_hp2_control_a_properly_nested_split_passes() -> None:
    """The refusal is caused by the overlap, not by the shape of the input."""
    HP.assert_nested([([0, 1, 2], [3, 4, 5])], [90, 91, 92])


def test_hp3_spaces_are_conditional_per_family() -> None:
    spaces = HP.conditional_spaces()
    assert "num_leaves" in spaces["lightgbm"]
    assert "num_leaves" not in spaces["xgboost"]
    assert "depth" in spaces["catboost"]
    assert "max_depth" in spaces["xgboost"]


def test_hp4_regularisation_parameters_that_matter_at_small_n_are_present() -> None:
    """At ~1,800 rows regularisation moves the score more than tree count."""
    lgbm = HP.conditional_spaces()["lightgbm"]
    for name in ("min_child_samples", "reg_alpha", "reg_lambda", "subsample", "colsample_bytree"):
        assert name in lgbm


def test_hp5_the_budget_is_respected() -> None:
    result = HP.optimise_family(
        FAMILIES["linear"], lambda cfg: 0.5, n_trials=6, plateau_trials=99
    )
    assert result.n_trials_run == 6
    assert result.n_trials_budget == 6


def test_hp6_a_plateau_returns_the_remaining_budget() -> None:
    """A flat surface is not worth confirming with the rest of the budget."""
    result = HP.optimise_family(
        FAMILIES["linear"], lambda cfg: 0.5, n_trials=50, plateau_trials=5
    )
    assert result.stopped_early is True
    assert result.n_trials_run < 50
    assert "plateau" in result.stop_reason


def test_hp7_the_best_config_validates_against_its_family_space() -> None:
    result = HP.optimise_family(
        FAMILIES["lightgbm"],
        lambda cfg: -abs(cfg["num_leaves"] - 40),
        n_trials=8, plateau_trials=99,
    )
    validated = FAMILIES["lightgbm"].validate(result.best_config)
    assert set(validated) == set(result.best_config)


def test_hp8_optimisation_finds_a_better_config_than_a_bad_one() -> None:
    """Sanity: the loop optimises. Without this the budget tests prove nothing."""
    result = HP.optimise_family(
        FAMILIES["linear"], lambda cfg: -abs(np.log10(cfg["C"]) - 1.0),
        n_trials=25, plateau_trials=99, seed=1,
    )
    assert result.best_inner_score > -1.0


def test_hp9_a_zero_budget_is_refused() -> None:
    with pytest.raises(HP.HPOError, match="at least 1"):
        HP.optimise_family(FAMILIES["linear"], lambda cfg: 0.5, n_trials=0)


def test_hp10_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(HP.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
