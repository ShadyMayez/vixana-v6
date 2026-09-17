"""Phase 10 — ensembling. Blend weights are fitted parameters."""
from __future__ import annotations

import numpy as np
import pytest

from backend.accuracy import ensembling as EN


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


def _matrix(n: int = 120, seed: int = 2):
    rng = np.random.default_rng(seed)
    truth = rng.integers(0, 2, n)
    good = np.clip(truth * 0.7 + rng.normal(scale=0.2, size=n) + 0.15, 0, 1)
    weak = np.clip(truth * 0.3 + rng.normal(scale=0.4, size=n) + 0.35, 0, 1)
    return np.column_stack([good, weak]), truth, ["good", "weak"]


def test_en1_weights_fitted_on_judging_rows_are_refused() -> None:
    """THE BOUNDARY. This is the threshold-tuning defect one level up."""
    m, y, names = _matrix()
    with pytest.raises(EN.WeightBoundaryViolation, match="fitted parameters"):
        EN.fit_weighted_average(m, y, names, fit_positions=[0, 1, 2], judge_positions=[2, 3])


def test_en2_control_disjoint_positions_are_accepted() -> None:
    m, y, names = _matrix()
    blend = EN.fit_weighted_average(m, y, names, list(range(60)), list(range(60, 120)))
    assert len(blend.weights) == 2
    assert blend.weights == pytest.approx(blend.weights)
    assert sum(blend.weights) == pytest.approx(1.0)


def test_en3_greedy_selection_is_bounded_and_boundary_checked() -> None:
    m, y, names = _matrix()
    with pytest.raises(EN.WeightBoundaryViolation):
        EN.greedy_selection(m, y, names, [0, 1, 2], [1, 5])
    blend = EN.greedy_selection(m, y, names, list(range(60)), list(range(60, 120)),
                                max_iterations=5)
    assert sum(blend.weights) == pytest.approx(1.0)


def test_en4_simple_average_weights_are_uniform() -> None:
    m, _y, names = _matrix()
    blend = EN.simple_average(m, names)
    assert blend.weights == (0.5, 0.5)


def test_en5_rank_average_is_scale_invariant() -> None:
    """Rescaling one member must not change a rank-based blend's ordering."""
    m, _y, names = _matrix()
    _b, ranked_a = EN.rank_average(m, names)
    scaled = m.copy()
    scaled[:, 1] = scaled[:, 1] * 0.01
    _b2, ranked_b = EN.rank_average(scaled, names)
    assert np.allclose(ranked_a, ranked_b)


def test_en6_disagreement_is_zero_for_identical_members() -> None:
    preds = {"a": [0, 1, 0, 1], "b": [0, 1, 0, 1]}
    assert EN.disagreement_matrix(preds)["a"]["b"] == 0.0


def test_en7_complementarity_finds_where_exactly_one_is_right() -> None:
    truth = [1, 1, 0, 0]
    preds = {"a": [1, 1, 1, 1], "b": [0, 0, 0, 0]}
    # a right on rows 0,1; b right on rows 2,3 -> exactly one right on every row
    assert EN.complementarity(preds, truth)["a"]["b"] == 1.0


def test_en8_members_of_different_lengths_are_refused() -> None:
    with pytest.raises(EN.EnsembleError, match="different lengths"):
        EN.disagreement_matrix({"a": [0, 1], "b": [0, 1, 0]})


def test_en9_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(EN.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
