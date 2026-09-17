"""Phase 8 — point-in-time enrichment.

EN8-1 is the invariant: a row may never see its own period. A global historical average
contains the future of every row that is not last, and it looks exactly like a feature.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import enrichment as E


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


def _frame():
    # group g1: period 1 all positive, period 2 all negative.
    return pd.DataFrame({
        "g": ["g1"] * 4 + ["g1"] * 4 + ["g2"] * 4,
        "p": [1, 1, 1, 1, 2, 2, 2, 2, 1, 1, 1, 1],
        "v": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0],
    }), pd.Series([1, 1, 1, 1, 0, 0, 0, 0, 1, 0, 1, 0])


def test_en8_1_a_row_never_sees_its_own_period() -> None:
    """THE CUT. Earliest-period rows have NO prior evidence, so they must get NaN.

    Any number there could only have come from the row's own period or a later one.
    """
    frame, y = _frame()
    out = E.prior_period_group_rate(frame, y, group_column="g", time_column="p", smoothing=0.0)
    first_period = out[frame["p"] == 1]
    assert first_period.isna().all()
    # g1 period-2 rows see ONLY g1 period-1, which was all positive.
    assert out[(frame["g"] == "g1") & (frame["p"] == 2)].iloc[0] == pytest.approx(1.0)


def test_en8_2_a_later_period_cannot_influence_an_earlier_one() -> None:
    """Change only the LAST period's labels; earlier rows must not move."""
    frame, y = _frame()
    before = E.prior_period_group_rate(frame, y, group_column="g", time_column="p")
    flipped = y.copy()
    flipped[frame["p"] == 2] = 1  # rewrite the future
    after = E.prior_period_group_rate(frame, flipped, group_column="g", time_column="p")
    early = frame["p"] == 1
    assert np.allclose(before[early], after[early], equal_nan=True)


def test_en8_3_only_permitted_rows_contribute_their_labels() -> None:
    """Passing a fold's training positions makes the statistic fold-safe as well."""
    frame, y = _frame()
    everything = E.prior_period_group_rate(frame, y, group_column="g", time_column="p")
    restricted = E.prior_period_group_rate(
        frame, y, group_column="g", time_column="p", permitted_positions=[0, 1]
    )
    assert not np.allclose(everything, restricted, equal_nan=True)


def test_en8_4_the_temporal_probe_passes_for_a_label_free_feature() -> None:
    frame, y = _frame()
    out = E.temporal_probe(
        lambda f, labels: E.rank_within_period(f, "v", time_column="p"), frame, y
    )
    assert out["label_free"] is True
    assert out["rows_changed_under_label_permutation"] == 0


def test_en8_5_the_temporal_probe_fires_for_a_label_dependent_feature() -> None:
    """CONTROL for EN8-4. A feature built from labels must be detected as such."""
    frame, y = _frame()
    out = E.temporal_probe(
        lambda f, labels: E.prior_period_group_rate(
            f, labels, group_column="g", time_column="p"
        ),
        frame, y,
    )
    assert out["label_free"] is False


def test_en8_6_rank_within_period_uses_only_its_own_period() -> None:
    frame, _y = _frame()
    ranks = E.rank_within_period(frame, "v", time_column="p")
    p2 = ranks[frame["p"] == 2]
    assert p2.min() == pytest.approx(0.25) and p2.max() == pytest.approx(1.0)


def test_en8_7_group_normalisation_centres_within_the_group() -> None:
    frame, _y = _frame()
    z = E.normalise_within_group(frame, "v", group_column="g")
    assert abs(float(z[frame["g"] == "g2"].mean())) < 1e-9


def test_en8_8_a_missing_declared_column_fails_closed() -> None:
    frame, y = _frame()
    with pytest.raises(E.EnrichmentError, match="missing declared column"):
        E.prior_period_group_rate(frame, y, group_column="nope", time_column="p")


def test_en8_9_the_future_cut_probe_reports_whether_the_cut_matters() -> None:
    out = E.future_cut_probe(lambda: 0.62, lambda: 0.71)
    assert out["cut_is_load_bearing"] is True
    inert = E.future_cut_probe(lambda: 0.62, lambda: 0.62)
    assert inert["cut_is_load_bearing"] is False


def test_en8_10_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(E.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
