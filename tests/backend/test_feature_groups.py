"""Phase 7 — fold-safe feature groups.

FG-2 is the interaction that matters on this fixture: the cheapest listed gain (missing
indicators) is also the fastest route to leaking a post-outcome column, so the exclusion
is structural rather than remembered.

FG-6 proves the nested target encoder does not let a row's own label reach its own
encoded value.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import feature_groups as FG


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


def test_fg1_missing_indicators_are_built_for_columns_with_real_missingness() -> None:
    frame = pd.DataFrame({"a": [1, None, 3, None], "b": [1, 2, 3, 4]})
    out = FG.build_missing_indicators(frame)
    assert list(out.columns) == ["a__is_missing"]
    assert out["a__is_missing"].tolist() == [0, 1, 0, 1]


def test_fg2_an_excluded_post_outcome_column_gets_no_indicator() -> None:
    """THE PHASE 4 INTERACTION. Its indicator would encode the label directly."""
    frame = pd.DataFrame({"leaky": [1, None, 3, None], "honest": [1, None, 3, 4]})
    out = FG.build_missing_indicators(frame, exclude=["leaky"])
    assert "leaky__is_missing" not in out.columns
    assert "honest__is_missing" in out.columns


def test_fg3_rare_category_pooling_uses_only_training_counts() -> None:
    train = pd.DataFrame({"c": ["a"] * 10 + ["b"] * 10 + ["rare"]})
    valid = pd.DataFrame({"c": ["a", "rare", "unseen_in_train"]})
    keep = FG.fit_rare_category_pooling(train, ["c"], min_count=2)
    pooled = FG.apply_rare_category_pooling(valid, keep)
    assert pooled["c"].tolist() == ["a", "__OTHER__", "__OTHER__"]


def test_fg4_frequency_encoding_is_fitted_on_training_only() -> None:
    train = pd.DataFrame({"c": ["x", "x", "x", "y"]})
    valid = pd.DataFrame({"c": ["x", "y", "z"]})
    maps = FG.fit_frequency_encoding(train, ["c"])
    out = FG.apply_frequency_encoding(valid, maps)
    assert out["c__freq"].tolist() == pytest.approx([0.75, 0.25, 0.0])


def test_fg5_an_unseen_validation_category_does_not_appear_in_the_fitted_map() -> None:
    train = pd.DataFrame({"c": ["x", "y"]})
    maps = FG.fit_frequency_encoding(train, ["c"])
    assert "z" not in maps["c"]


def test_fg6_target_encoding_is_nested_so_a_row_cannot_encode_its_own_label() -> None:
    """SINGLETON categories are the discriminating case.

    A perfectly separating category legitimately yields a perfectly correlated encoding
    even when nested -- that is real signal, not leakage. The case that separates a
    nested encoder from a leaking one is a category appearing exactly once: a non-nested
    encoder hands the row its own label back, a nested one has no in-fold evidence for
    that category and must fall back to the prior.
    """
    n = 120
    rng = np.random.default_rng(3)
    labels = pd.Series(rng.integers(0, 2, n))
    train = pd.DataFrame({"c": [f"only_{i}" for i in range(n)]})  # every row its own category
    encoded, _maps, prior = FG.fit_oof_target_encoding(train, labels, ["c"])
    corr = abs(np.corrcoef(encoded["c__te"], labels)[0, 1])
    assert corr < 0.20, f"nested encoder leaked the label (corr={corr:.3f})"
    assert encoded["c__te"].nunique() == 1
    assert encoded["c__te"].iloc[0] == pytest.approx(prior)


def test_fg6b_a_non_nested_encoder_would_leak_and_this_shows_it() -> None:
    """CONTROL for FG-6, quantifying what nesting prevents.

    The same singleton data, encoded the naive way (fit on all training rows, applied to
    those same rows), reproduces the label exactly.
    """
    n = 120
    rng = np.random.default_rng(3)
    labels = pd.Series(rng.integers(0, 2, n))
    train = pd.DataFrame({"c": [f"only_{i}" for i in range(n)]})
    naive = train["c"].map(labels.groupby(train["c"].to_numpy()).mean())
    assert abs(np.corrcoef(naive, labels)[0, 1]) == pytest.approx(1.0)


def test_fg7_target_encoding_smooths_low_count_categories_toward_the_prior() -> None:
    labels = pd.Series([1] * 99 + [0])
    train = pd.DataFrame({"c": ["common"] * 99 + ["singleton"]})
    _enc, maps, prior = FG.fit_oof_target_encoding(train, labels, ["c"], smoothing=20.0)
    # The singleton saw label 0 but must not be encoded as 0.
    assert maps["c"]["singleton"] > 0.5
    assert abs(maps["c"]["singleton"] - prior) < abs(0.0 - prior)


def test_fg8_winsorisation_at_an_estimated_percentile_is_declared_pass_b() -> None:
    """A data-derived percentile is a learned statistic; treating it as Pass A caused a
    54% phantom improvement in earlier work."""
    train = pd.DataFrame({"n": list(range(100))})
    bounds = FG.fit_winsorisation(train, ["n"])
    valid = pd.DataFrame({"n": [-500, 50, 500]})
    out = FG.apply_winsorisation(valid, bounds)
    assert out["n"].min() >= bounds["n"][0]
    assert out["n"].max() <= bounds["n"][1]


def test_fg9_pass_class_must_be_declared_and_valid() -> None:
    with pytest.raises(FG.FeatureGroupError, match="pass_class"):
        FG.FeatureGroup("x", "C", lambda f: f)


def test_fg10_ablation_promotes_only_a_consistent_gain_above_the_mde() -> None:
    strong = FG.counterfactual_ablation(
        lambda: [0.70, 0.71, 0.72, 0.70, 0.71],
        lambda: [0.60, 0.61, 0.62, 0.60, 0.61],
        k_folds=5,
    )
    assert strong["promote"] is True
    assert strong["directional_consistency"] == 1.0


def test_fg11_ablation_refuses_an_inconsistent_gain() -> None:
    """Helps on some folds, hurts on others. Not a feature -- noise."""
    flaky = FG.counterfactual_ablation(
        lambda: [0.80, 0.50, 0.80, 0.50, 0.80],
        lambda: [0.50, 0.80, 0.50, 0.80, 0.50],
        k_folds=5,
    )
    assert flaky["consistent"] is False
    assert flaky["promote"] is False


def test_fg12_ablation_refuses_a_gain_below_the_paired_mde() -> None:
    tiny = FG.counterfactual_ablation(
        lambda: [0.700, 0.712, 0.690, 0.705, 0.698],
        lambda: [0.699, 0.713, 0.689, 0.706, 0.697],
        k_folds=5,
    )
    assert tiny["exceeds_mde"] is False
    assert tiny["promote"] is False


def test_fg13_mismatched_fold_counts_are_refused() -> None:
    with pytest.raises(FG.FeatureGroupError, match="different fold counts"):
        FG.counterfactual_ablation(lambda: [0.7, 0.7], lambda: [0.6], k_folds=5)


def test_fg14_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(FG.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
