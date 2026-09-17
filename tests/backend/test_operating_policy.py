"""Phase 11 — the frozen operating point.

OP-3 is the interaction the plan singles out: calibration moves the probability scale, so
a threshold chosen before calibration is an operating point nobody measured.

OP-5 is the boundary: only training rows may contribute to the frozen pair.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import operating_policy as OP
from backend.accuracy.threshold_policy import ValidationLeakage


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


def _frame(n: int = 300, seed: int = 8) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    s = rng.normal(size=n)
    return pd.DataFrame({
        "_row_id": [f"r{i}" for i in range(n)],
        "s": s,
        "y": (s + rng.normal(scale=0.6, size=n) > 0).astype(int),
    })


def _assignment(frame: pd.DataFrame, folds: int = 3) -> dict:
    ids = list(frame["_row_id"]); block = len(ids) // (folds + 1)
    return {"folds": [{
        "fold_index": k,
        "row_roles": [{"row_id": i, "role": "train"} for i in ids[: block * k]]
                     + [{"row_id": i, "role": "validation"} for i in ids[block * k: block * (k + 1)]],
    } for k in range(1, folds + 1)]}


def _probs(frame: pd.DataFrame) -> dict[str, float]:
    # Deliberately mis-scaled so calibration has something to correct.
    raw = 1.0 / (1.0 + np.exp(-frame["s"].to_numpy()))
    return dict(zip(frame["_row_id"], (raw * 0.5 + 0.25).astype(float)))


def test_op1_a_single_frozen_point_is_produced_not_one_per_fold() -> None:
    f = _frame()
    point = OP.freeze_operating_point(_probs(f), f, "y", _assignment(f))
    assert isinstance(point.threshold, float)
    assert 0.0 <= point.threshold <= 1.0
    assert point.fit_rows > 0


def test_op2_the_frozen_point_can_decide_at_inference_without_a_fold() -> None:
    f = _frame()
    point = OP.freeze_operating_point(_probs(f), f, "y", _assignment(f))
    decisions = point.decide([0.1, 0.5, 0.9])
    assert set(np.unique(decisions)) <= {0, 1}
    assert len(decisions) == 3


def test_op3_calibration_moves_the_optimal_threshold() -> None:
    """THE INTERACTION. Freezing the two independently gives a mismatched point."""
    f = _frame()
    a = _assignment(f)
    identity = OP.freeze_operating_point(_probs(f), f, "y", a, method="identity")
    isotonic = OP.freeze_operating_point(_probs(f), f, "y", a, method="isotonic")
    assert identity.threshold != isotonic.threshold


def test_op4_each_method_reports_accuracy_and_probability_quality_together() -> None:
    f = _frame()
    out = OP.compare_operating_points(_probs(f), f, "y", _assignment(f))
    for method in OP.CALIBRATION_METHODS:
        assert method in out
        for key in ("balanced_accuracy_mean", "brier_mean", "log_loss_mean"):
            assert key in out[method]


def test_op5_a_leaked_fold_is_refused() -> None:
    f = _frame()
    a = _assignment(f)
    victim = next(r for r in a["folds"][0]["row_roles"] if r["role"] == "validation")
    a["folds"][0]["row_roles"].append({"row_id": victim["row_id"], "role": "train"})
    with pytest.raises(ValidationLeakage, match="operating-point fitting refused"):
        OP.freeze_operating_point(_probs(f), f, "y", a)


def test_op6_control_the_same_fixture_passes_once_the_leak_is_reverted() -> None:
    f = _frame(); a = _assignment(f)
    victim = next(r for r in a["folds"][0]["row_roles"] if r["role"] == "validation")
    a["folds"][0]["row_roles"].append({"row_id": victim["row_id"], "role": "train"})
    with pytest.raises(ValidationLeakage):
        OP.freeze_operating_point(_probs(f), f, "y", a)
    a["folds"][0]["row_roles"].pop()
    assert OP.freeze_operating_point(_probs(f), f, "y", a).fit_rows > 0


def test_op7_unknown_calibration_method_fails_closed() -> None:
    f = _frame()
    with pytest.raises(OP.OperatingPolicyError, match="unknown calibration method"):
        OP.freeze_operating_point(_probs(f), f, "y", _assignment(f), method="magic")


def test_op8_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(OP.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
