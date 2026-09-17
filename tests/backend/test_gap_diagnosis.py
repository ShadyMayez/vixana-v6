"""Phase 5 — gap diagnosis.

GD-1 is the constraint that governs the phase: a confirmation frame carrying its outcome
column is refused structurally, so labels cannot arrive by accident.

GD-10 preserves ``unresolved``. A diagnosis that always finds an explanation is a
narrative generator, and the failure mode this phase exists to prevent is a plausible
story absorbing a real defect.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import gap_diagnosis as GD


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


def _features(n: int, *, shift: float = 0.0, seed: int = 4) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "num": rng.normal(loc=shift, size=n),
        "cat": rng.choice(list("abc"), n),
    })


def test_gd1_a_confirmation_frame_carrying_its_target_is_refused() -> None:
    frame = _features(50)
    frame["y"] = 1
    with pytest.raises(GD.ConfirmationLabelAccess, match="distributional properties only"):
        GD.assert_no_target_column(frame, "y")


def test_gd2_adversarial_validation_refuses_a_frame_with_labels() -> None:
    search = _features(80)
    confirmation = _features(40)
    confirmation["y"] = 0
    with pytest.raises(GD.ConfirmationLabelAccess):
        GD.adversarial_validation(search, confirmation, target_column="y")


def test_gd3_exchangeable_partitions_score_near_chance() -> None:
    """Same generator both sides: AUC should sit near 0.5 and be called exchangeable."""
    result = GD.adversarial_validation(
        _features(400, seed=1), _features(200, seed=2), target_column="y"
    )
    assert result["mean_auc"] == pytest.approx(0.5, abs=0.12)
    assert result["partitions_exchangeable"] is True


def test_gd4_a_shifted_partition_is_detected_and_the_column_is_named() -> None:
    """CONTROL PAIR for GD-3: the same machinery must fire when shift is real."""
    result = GD.adversarial_validation(
        _features(400, shift=0.0, seed=1),
        _features(200, shift=2.5, seed=2),
        target_column="y",
    )
    assert result["mean_auc"] > GD.ADVERSARIAL_AUC_THRESHOLD
    assert result["partitions_exchangeable"] is False
    assert result["top_discriminating_columns"][0]["column"] == "num"


def test_gd5_covariate_shift_applies_fdr_correction() -> None:
    out = GD.covariate_shift(
        _features(300, seed=1), _features(300, shift=2.0, seed=2), target_column="y"
    )
    assert out["n_significant_after_fdr"] >= 1
    numeric = next(f for f in out["features"] if f["column"] == "num")
    assert numeric["significant_after_fdr"] is True
    assert numeric["test"] == "ks_2samp"


def test_gd6_covariate_shift_finds_nothing_when_there_is_nothing() -> None:
    out = GD.covariate_shift(
        _features(300, seed=1), _features(300, seed=2), target_column="y"
    )
    assert out["n_significant_after_fdr"] == 0


def test_gd7_winners_curse_optimism_grows_with_the_number_of_candidates() -> None:
    scores = [0.80, 0.81, 0.79, 0.82, 0.78]
    few = GD.winners_curse(scores, n_candidates=2)
    many = GD.winners_curse(scores, n_candidates=50)
    assert many["expected_optimism"] > few["expected_optimism"] > 0


def test_gd8_confirmation_interval_widths_shrink_with_n() -> None:
    small = GD.confirmation_interval(0.83, 100)
    large = GD.confirmation_interval(0.83, 1000)
    assert small["half_width"] > large["half_width"]
    assert small["ci_low"] < 0.83 < small["ci_high"]


def test_gd9_a_gap_inside_the_binomial_interval_is_sampling_variance() -> None:
    attribution = GD.attribute_gap(
        0.01,
        adversarial={"partitions_exchangeable": True, "mean_auc": 0.51, "threshold": 0.6,
                     "top_discriminating_columns": []},
        interval=GD.confirmation_interval(0.83, 534),
        curse=GD.winners_curse([0.80, 0.81, 0.79, 0.82], n_candidates=8),
    )
    assert attribution.label == "sampling_variance"
    assert attribution.evidence["n"] == 534


def test_gd10_a_gap_no_mechanism_explains_is_recorded_as_unresolved() -> None:
    """The label that must remain reachable.

    Large gap, exchangeable partitions, tiny selection space. Nothing accounts for it, and
    the correct output is to say so rather than to reach for the nearest story.
    """
    attribution = GD.attribute_gap(
        0.40,
        adversarial={"partitions_exchangeable": True, "mean_auc": 0.50, "threshold": 0.6,
                     "top_discriminating_columns": []},
        interval=GD.confirmation_interval(0.83, 534),
        curse=GD.winners_curse([0.800, 0.801, 0.799, 0.802], n_candidates=2),
    )
    assert attribution.label == "unresolved"
    assert "recorded rather than explained" in attribution.evidence["note"]


def test_gd11_shift_is_only_claimed_when_the_adversarial_test_supports_it() -> None:
    attribution = GD.attribute_gap(
        0.40,
        adversarial={"partitions_exchangeable": False, "mean_auc": 0.88, "threshold": 0.6,
                     "top_discriminating_columns": [{"column": "num", "importance": 0.9}]},
        interval=GD.confirmation_interval(0.83, 534),
        curse=GD.winners_curse([0.800, 0.801, 0.799, 0.802], n_candidates=2),
    )
    assert attribution.label == "covariate_shift"
    assert attribution.evidence["named_columns"] == ["num"]


def test_gd12_an_unknown_attribution_label_is_rejected() -> None:
    with pytest.raises(GD.GapDiagnosisError, match="unknown attribution label"):
        GD.Attribution("because_the_model_is_bad", {})


def test_gd13_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path

    source = Path(GD.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
