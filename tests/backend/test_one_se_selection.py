"""Tests for dispersion-aware finalist selection."""

from __future__ import annotations

import pytest

from backend.brain.v5.one_se_selection import select_one_se


def test_indefensible_lead_loses_to_the_stabler_model():
    """The exact shape observed on credit-g.

    CatBoost wins the argmax by 0.004 while swinging three times as much across
    folds. That lead is far inside one standard error, so it is not a result.
    """
    candidates = [
        {"model_family": "CatBoost", "val_score": 0.7375, "fold_std": 0.045},
        {"model_family": "RandomForest", "val_score": 0.7335, "fold_std": 0.012},
    ]

    winner = select_one_se(candidates)

    assert winner["model_family"] == "RandomForest"


def test_a_defensible_lead_still_wins():
    """The rule must not simply always prefer the stablest model."""
    candidates = [
        {"model_family": "CatBoost", "val_score": 0.85, "fold_std": 0.010},
        {"model_family": "RandomForest", "val_score": 0.70, "fold_std": 0.005},
    ]

    winner = select_one_se(candidates)

    assert winner["model_family"] == "CatBoost"


def test_falls_back_to_argmax_without_dispersion_and_says_so(caplog):
    """A silent fallback would recreate the defect this module exists to fix."""
    candidates = [
        {"model_family": "CatBoost", "val_score": 0.74},
        {"model_family": "RandomForest", "val_score": 0.73},
    ]

    with caplog.at_level("WARNING"):
        winner = select_one_se(candidates)

    assert winner["model_family"] == "CatBoost"
    assert any("no 'fold_std'" in r.message.lower() or "fold_std" in r.message for r in caplog.records)


def test_ties_prefer_the_simpler_family():
    candidates = [
        {"model_family": "TabPFN", "val_score": 0.80, "fold_std": 0.010},
        {"model_family": "LogisticRegression", "val_score": 0.80, "fold_std": 0.010},
    ]

    assert select_one_se(candidates)["model_family"] == "LogisticRegression"


def test_empty_and_scoreless_inputs_return_none():
    assert select_one_se([]) is None
    assert select_one_se([{"model_family": "X"}]) is None


@pytest.mark.parametrize("bad", [None, {}])
def test_malformed_candidates_are_skipped(bad):
    candidates = [bad, {"model_family": "RandomForest", "val_score": 0.7, "fold_std": 0.01}]

    assert select_one_se(candidates)["model_family"] == "RandomForest"
