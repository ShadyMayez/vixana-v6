"""Phase 4 — data and label audit.

DA-1 is the one that matters: the identifier rule must catch a *numeric* unique-per-row
column. The known defect reached every model because the existing preprocessor drops
high-cardinality object columns only, so a dtype-based rule is exactly the rule that
already failed.

DA-9 is the program's own stop condition: a permuted-label run above chance must raise,
not return an advisory report.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import data_audit as DA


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


def _frame(n: int = 200, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    signal = rng.normal(size=n)
    return pd.DataFrame({
        "row_key": np.arange(n),                      # numeric, unique per row
        "label_ish": rng.choice(list("abcdefgh"), n),  # low-cardinality object
        "measure": signal,
        "sparse": np.where(rng.random(n) < 0.3, np.nan, signal),
        "y": (signal > 0).astype(int),
    })


def test_da1_a_numeric_unique_per_row_column_is_quarantined() -> None:
    """The dtype-based rule is the one that already failed; this is the ratio rule."""
    profiles = DA.profile_columns(_frame(), "y")
    by_name = {p.name: p for p in profiles}
    assert by_name["row_key"].is_identifier_candidate is True
    assert by_name["row_key"].quarantine_reason is not None
    assert "cardinality_ratio" in by_name["row_key"].quarantine_reason
    assert by_name["label_ish"].is_identifier_candidate is False
    # A continuous measurement is naturally unique per row. Cardinality alone would
    # quarantine every real feature -- a worse failure than the one being fixed.
    assert by_name["measure"].cardinality_ratio == pytest.approx(1.0)
    assert by_name["measure"].is_identifier_candidate is False


def test_da2_the_identifier_rule_is_not_a_dtype_rule() -> None:
    """Same column, as a string. It must still be caught."""
    frame = _frame()
    frame["row_key"] = frame["row_key"].astype(str)
    profiles = {p.name: p for p in DA.profile_columns(frame, "y")}
    assert profiles["row_key"].is_identifier_candidate is True


def test_da3_the_identifier_rule_is_not_a_name_rule() -> None:
    frame = _frame().rename(columns={"row_key": "utterly_innocuous"})
    profiles = {p.name: p for p in DA.profile_columns(frame, "y")}
    assert profiles["utterly_innocuous"].is_identifier_candidate is True


def test_da3b_a_unique_string_key_is_caught_but_a_continuous_float_is_not() -> None:
    """Both are unique per row; only one enumerates."""
    n = 150
    rng = np.random.default_rng(5)
    frame = pd.DataFrame({
        "hash_key": [f"k{i:06d}" for i in range(n)],
        "continuous": rng.normal(size=n),
        "y": rng.integers(0, 2, n),
    })
    profiles = {p.name: p for p in DA.profile_columns(frame, "y")}
    assert profiles["hash_key"].is_identifier_candidate is True
    assert profiles["continuous"].cardinality_ratio == pytest.approx(1.0)
    assert profiles["continuous"].is_identifier_candidate is False


def test_da4_target_column_is_never_profiled_or_quarantined() -> None:
    assert all(p.name != "y" for p in DA.profile_columns(_frame(), "y"))


def test_da5_duplicate_structure_counts_exact_and_conflicting_rows() -> None:
    frame = pd.DataFrame({"a": [1, 1, 2, 2, 3], "b": [0, 0, 1, 1, 2], "y": [1, 1, 0, 1, 0]})
    result = DA.duplicate_structure(frame, "y")
    assert result["exact_duplicate_rows"] == 2          # the two identical (1,0,1) rows
    assert result["feature_identical_label_conflicting_rows"] == 2  # (2,1) with y=0 and y=1


def test_da6_knn_consistency_returns_a_band_not_a_point() -> None:
    frame = _frame()
    out = DA.knn_label_consistency(frame[["measure", "sparse"]], frame["y"], neighbours=(3, 5))
    for key, stats in out.items():
        assert stats["ci_low"] <= stats["mean_local_agreement"] <= stats["ci_high"]
        assert stats["implied_error_floor"] == pytest.approx(
            1.0 - stats["mean_local_agreement"]
        )


def test_da7_informative_missingness_is_detected() -> None:
    """A column missing exactly when the label is 1 must surface as a large gap."""
    n = 200
    y = np.repeat([0, 1], n // 2)
    frame = pd.DataFrame({
        "innocent": np.linspace(0, 1, n),
        "telltale": np.where(y == 1, np.nan, 1.0),
        "y": y,
    })
    scores = DA.missingness_is_informative(frame, "y")
    assert scores["telltale"] == pytest.approx(1.0)
    assert "innocent" not in scores  # no missingness, nothing to report


def test_da8_rare_category_profile_reports_singletons_explicitly() -> None:
    frame = pd.DataFrame({"c": ["x"] * 50 + [f"u{i}" for i in range(20)]})
    out = DA.rare_category_profile(frame, categorical_columns=["c"])
    assert out["c"]["n_singletons"] == 20
    assert out["c"]["n_categories"] == 21


def test_da9_permutation_control_raises_when_above_chance() -> None:
    """THE PROGRAM'S STOP CONDITION. Above chance on permuted labels is leakage."""
    with pytest.raises(DA.PermutationControlFailed, match="stops here"):
        DA.permutation_control(lambda permuted: 0.83, pd.Series([0, 1] * 50), repeats=2)


def test_da10_permutation_control_passes_at_chance() -> None:
    """CONTROL for DA-9: the raise is caused by the score, not by the harness."""
    result = DA.permutation_control(lambda permuted: 0.503, pd.Series([0, 1] * 50), repeats=3)
    assert result["at_chance"] is True
    assert result["mean"] == pytest.approx(0.503)


def test_da11_permutation_control_actually_permutes_the_labels() -> None:
    """A control that silently passed the original labels through would prove nothing."""
    original = pd.Series([0] * 50 + [1] * 50)
    seen: list[pd.Series] = []

    def capture(permuted: pd.Series) -> float:
        seen.append(permuted)
        return 0.5

    DA.permutation_control(capture, original, repeats=3)
    assert len(seen) == 3
    assert all(sorted(s.tolist()) == sorted(original.tolist()) for s in seen)
    assert any(not s.equals(original) for s in seen)


def test_da12_learning_curve_reports_dispersion_and_defers_the_verdict() -> None:
    calls: list[int] = []

    def score(index: np.ndarray) -> float:
        calls.append(len(index))
        return 0.6 + 0.0002 * len(index)

    curve = DA.learning_curve(score, n_rows=1000, repeats=2)
    assert [p["fraction"] for p in curve["points"]] == [0.10, 0.25, 0.50, 0.75, 1.00]
    assert curve["total_gain"] > 0
    # The verdict is a rule against this study's paired MDE, never a hardcoded threshold.
    assert "paired_mde" in curve["verdict_rule"]


def test_da13_paired_mde_uses_the_sd_of_differences_not_of_scores() -> None:
    """The distinction the whole program turns on.

    Two folds can have wildly different absolute scores while their difference is
    near-constant. A paired MDE built from score dispersion would be huge; built from the
    differences it is small, which is what makes a real gain detectable.
    """
    scores_a = np.array([0.60, 0.70, 0.80, 0.90])
    scores_b = scores_a + 0.02  # constant improvement, large score spread
    result = DA.paired_mde(scores_b - scores_a, k_folds=5)
    assert result["mean_delta"] == pytest.approx(0.02)
    assert result["sd_of_differences"] == pytest.approx(0.0, abs=1e-12)
    assert result["paired_mde"] == pytest.approx(0.0, abs=1e-12)
    assert float(np.std(scores_a, ddof=1)) > 0.1  # the unpaired dispersion is large


def test_da14_paired_mde_needs_at_least_two_pairs() -> None:
    with pytest.raises(DA.DataAuditError, match="at least two"):
        DA.paired_mde([0.01], k_folds=5)


def test_da15_no_fixture_column_name_appears_in_the_audit_module() -> None:
    """Generality rule: a column name from one study in backend/ fails the package."""
    from pathlib import Path

    source = Path(DA.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []


def test_da16_a_post_outcome_column_is_flagged_by_its_missingness_signature() -> None:
    """A column recorded only for rows that experienced the outcome.

    Presence is a consequence of the label, not an input available at prediction time.
    Detected by property, never by name.
    """
    n = 400
    rng = np.random.default_rng(9)
    y = rng.integers(0, 2, n)
    # Recorded for ~99% of positives, ~40% of negatives -- the real signature.
    recorded = np.where(y == 1, rng.random(n) < 0.99, rng.random(n) < 0.40)
    frame = pd.DataFrame({
        "after_the_fact": np.where(recorded, rng.normal(size=n), np.nan),
        "honest": rng.normal(size=n),
        "y": y,
    })
    flagged = DA.post_outcome_candidates(frame, "y")
    assert "after_the_fact" in flagged
    assert "honest" not in flagged
    stats = flagged["after_the_fact"]
    assert stats["presence_rate_among_positives"] > stats["presence_rate_among_negatives"]
    assert stats["indicator_only_balanced_accuracy"] > stats["majority_class_accuracy"]


def test_da17_a_column_missing_at_random_is_not_flagged() -> None:
    """CONTROL for DA-16: missingness unrelated to the label must pass."""
    n = 400
    rng = np.random.default_rng(11)
    y = rng.integers(0, 2, n)
    frame = pd.DataFrame({
        "mcar": np.where(rng.random(n) < 0.3, np.nan, rng.normal(size=n)),
        "y": y,
    })
    assert DA.post_outcome_candidates(frame, "y") == {}


def test_da18_the_correction_the_policy_claims_is_actually_applied() -> None:
    """A governance artifact claimed a correction the code did not apply.

    docs/accuracy/phase3_metric_policy.json declared "Nadeau-Bengio corrected resampled
    t-test" while paired_mde computed a plain z*sd/sqrt(n). The error ran in the dangerous
    direction: an uncorrected MDE is too SMALL, so noise reads as a gain. Two promotions
    in this program do not survive the correction.
    """
    import json
    from pathlib import Path

    deltas = [0.01, 0.02, 0.015, 0.012, 0.018]
    result = DA.paired_mde(deltas, k_folds=5)
    assert result["correction"] == "Nadeau-Bengio corrected resampled t-test"
    # The corrected figure must be strictly larger than the naive one, or nothing was applied.
    assert result["paired_mde"] > result["paired_mde_uncorrected"]

    policy = json.loads(
        (Path(__file__).resolve().parents[2] / "docs/accuracy/phase3_metric_policy.json")
        .read_text(encoding="utf-8")
    )
    assert policy["variance"]["correction"] == result["correction"], (
        "the policy manifest and the code must name the same correction"
    )


def test_da19_the_correction_matches_nadeau_bengio_by_hand() -> None:
    """Recomputed independently rather than trusting the implementation."""
    import numpy as np
    from scipy.stats import norm

    deltas = [0.01, 0.02, 0.015, 0.012, 0.018]
    k = 5
    got = DA.paired_mde(deltas, k_folds=k)
    sd = float(np.std(deltas, ddof=1))
    n = len(deltas)
    z = float(norm.ppf(0.975) + norm.ppf(0.80))
    expected = z * float(np.sqrt(((1.0 / n) + (1.0 / (k - 1.0))) * sd ** 2))
    assert got["paired_mde"] == pytest.approx(expected)


def test_da20_k_folds_is_required_so_the_correction_cannot_be_skipped() -> None:
    """A default would let a caller silently get the uncorrected number back."""
    with pytest.raises(TypeError):
        DA.paired_mde([0.01, 0.02])  # type: ignore[call-arg]
    with pytest.raises(DA.DataAuditError, match="at least two folds"):
        DA.paired_mde([0.01, 0.02], k_folds=1)
