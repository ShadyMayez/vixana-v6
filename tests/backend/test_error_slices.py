"""Phases 12 and 14 — slices, specialists, robustness."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import error_slices as ES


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


def _data(n: int = 300, seed: int = 5):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, 2, n)
    p = np.where(rng.random(n) < 0.75, y, 1 - y)
    frame = pd.DataFrame({"grp": rng.choice(["big", "big", "big", "tiny"], n)})
    return frame, y, p


def test_es1_a_small_slice_is_reported_but_not_actionable() -> None:
    """n < 50 has an interval wide enough to hide anything."""
    frame = pd.DataFrame({"g": ["a"] * 200 + ["b"] * 10})
    y = np.array([0, 1] * 105)
    p = y.copy()
    rows = ES.slice_table(frame, y, p, slice_columns=["g"])
    tiny = next(r for r in rows if r.value == "b")
    assert tiny.n == 10
    assert tiny.actionable is False
    assert "too wide to act on" in tiny.note


def test_es2_every_slice_carries_n_and_an_interval() -> None:
    frame, y, p = _data()
    for row in ES.slice_table(frame, y, p, slice_columns=["grp"]):
        assert row.n > 0
        if row.balanced_accuracy is not None:
            assert row.ci_half_width is not None and row.ci_half_width > 0


def test_es3_a_single_class_slice_is_reported_not_scored() -> None:
    frame = pd.DataFrame({"g": ["only"] * 60})
    rows = ES.slice_table(frame, np.ones(60, dtype=int), np.ones(60, dtype=int),
                          slice_columns=["g"])
    assert rows[0].balanced_accuracy is None
    assert "undefined" in rows[0].note


def test_es4_slice_columns_come_from_the_caller_not_the_module() -> None:
    frame, y, p = _data()
    assert ES.slice_table(frame, y, p, slice_columns=["not_a_column"]) == []


def test_es5_a_specialist_that_degrades_overall_is_not_promoted() -> None:
    """Both conditions required. Improving a slice while hurting the whole is not an
    improvement."""
    verdict = ES.specialist_verdict(
        slice_name="g",
        specialist_scores=[0.80, 0.81, 0.82, 0.80],
        pooled_scores_on_slice=[0.60, 0.61, 0.62, 0.60],
        combined_overall=[0.50, 0.51, 0.52, 0.50],
        k_folds=5,
        pooled_overall=[0.70, 0.71, 0.72, 0.70],
    )
    assert verdict["beats_pooled_on_slice"] is True
    assert verdict["does_not_degrade_overall"] is False
    assert verdict["promote"] is False


def test_es6_a_specialist_meeting_both_conditions_is_promoted() -> None:
    verdict = ES.specialist_verdict(
        slice_name="g",
        specialist_scores=[0.80, 0.81, 0.82, 0.80],
        pooled_scores_on_slice=[0.60, 0.61, 0.62, 0.60],
        combined_overall=[0.75, 0.76, 0.77, 0.75],
        k_folds=5,
        pooled_overall=[0.70, 0.71, 0.72, 0.70],
    )
    assert verdict["promote"] is True


def test_es7_missingness_injection_raises_the_missing_rate() -> None:
    frame = pd.DataFrame({"a": np.arange(1000.0)})
    out = ES.inject_missingness(frame, 0.2, seed=1)
    assert 0.15 < out["a"].isna().mean() < 0.25


def test_es8_an_invalid_missingness_rate_is_refused() -> None:
    with pytest.raises(ES.SliceError, match=r"\[0, 1\)"):
        ES.inject_missingness(pd.DataFrame({"a": [1.0]}), 1.5)


def test_es9_unseen_category_injection_introduces_a_new_level() -> None:
    frame = pd.DataFrame({"c": ["x"] * 100})
    out = ES.inject_unseen_categories(frame, ["c"], rate=0.3, seed=2)
    assert "__UNSEEN__" in set(out["c"])


def test_es10_a_brittle_advantage_does_not_survive_the_seed_sweep() -> None:
    """THE VETO. One lucky seed is not a finalist."""
    finalist = {1: 0.90, 2: 0.55, 3: 0.56, 4: 0.54, 5: 0.55}
    runner_up = {1: 0.60, 2: 0.60, 3: 0.60, 4: 0.60, 5: 0.60}
    out = ES.brittleness_verdict(finalist, runner_up, k_folds=5)
    assert out["advantage_survives_seed_sweep"] is False
    assert out["finalist_max"] - out["finalist_min"] > 0.3


def test_es11_a_stable_advantage_survives() -> None:
    finalist = {s: 0.70 + 0.001 * s for s in range(1, 11)}
    runner_up = {s: 0.65 + 0.001 * s for s in range(1, 11)}
    assert ES.brittleness_verdict(finalist, runner_up, k_folds=5)["advantage_survives_seed_sweep"] is True


def test_es12_worst_slice_ignores_slices_too_small_to_act_on() -> None:
    rows = [
        ES.SliceResult("g", "big", 200, 0.70, 0.03, True),
        ES.SliceResult("g", "tiny", 5, 0.10, 0.20, False),
    ]
    assert ES.worst_slice(rows).value == "big"


def test_es13_probability_deciles_report_balanced_accuracy_not_prevalence() -> None:
    truth = np.array([0, 1, 0, 1, 0, 1, 0, 1])
    probabilities = np.array([0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9])
    predictions = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    rows = ES.probability_decile_table(truth, probabilities, predictions, deciles=2)
    assert all(row.name == "probability_decile" for row in rows)
    assert rows[0].balanced_accuracy == 0.5


def test_es14_missingness_count_and_frequency_bands_are_generic_slices() -> None:
    frame = pd.DataFrame({"a": [1.0, np.nan, np.nan, 4.0], "c": ["x", "x", "y", "z"]})
    truth = np.array([0, 1, 0, 1])
    predictions = np.array([0, 0, 1, 1])
    missing = ES.missingness_count_table(frame, truth, predictions, bins=((0, 0), (1, None)))
    bands = ES.category_frequency_band_table(
        frame, truth, predictions, category_column="c", rare_max=1
    )
    assert {row.value for row in missing} == {"0", "1+"}
    assert {row.value for row in bands} == {"singleton", "common"}


def test_es15_temporal_holdout_and_row_subsample_are_deterministic() -> None:
    frame = pd.DataFrame({"t": [3, 1, 4, 2], "x": [30, 10, 40, 20]})
    train, test = ES.temporal_holdout(frame, time_column="t", fraction=0.5)
    assert train["t"].tolist() == [1, 2]
    assert test["t"].tolist() == [3, 4]
    assert ES.row_subsample(frame, 0.5, seed=7).equals(ES.row_subsample(frame, 0.5, seed=7))


def test_es16_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(ES.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
