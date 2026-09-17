"""Phase 3 — the cross-fitted threshold must never see the rows it is scored against.

TP-4 is the load-bearing one. Every other test can pass while the threshold is quietly
chosen on validation rows: the artifacts look identical and only the number moves. So
the leak is injected deliberately and must be refused by name.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import threshold_policy as TP

REPO = Path(__file__).resolve().parents[2]


def _frame(n: int = 120, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    signal = rng.normal(size=n)
    target = (signal + rng.normal(scale=0.6, size=n) > 0).astype(int)
    return pd.DataFrame({
        "_row_id": [f"r{i}" for i in range(n)],
        "signal": signal,
        "y": target,
    })


def _assignment(frame: pd.DataFrame, folds: int = 3) -> dict:
    ids = list(frame["_row_id"])
    block = len(ids) // (folds + 1)
    payload = {"folds": []}
    for k in range(1, folds + 1):
        train = ids[: block * k]
        validation = ids[block * k : block * (k + 1)]
        payload["folds"].append({
            "fold_index": k,
            "row_roles": (
                [{"row_id": i, "role": "train"} for i in train]
                + [{"row_id": i, "role": "validation"} for i in validation]
            ),
        })
    return payload


def _probabilities(frame: pd.DataFrame) -> dict[str, float]:
    scores = 1.0 / (1.0 + np.exp(-frame["signal"].to_numpy()))
    return dict(zip(frame["_row_id"], scores.astype(float)))


def test_tp1_threshold_is_deterministic_and_reproducible() -> None:
    frame = _frame()
    probs = _probabilities(frame)
    first = TP.cross_fitted_thresholds(_assignment(frame), frame, probs, "y")
    second = TP.cross_fitted_thresholds(_assignment(frame), frame, probs, "y")
    assert [f.threshold for f in first] == [f.threshold for f in second]
    assert [f.selection_row_digest for f in first] == [f.selection_row_digest for f in second]


def test_tp2_threshold_selection_uses_only_training_rows() -> None:
    """The selection digest must cover exactly the fold's train rows -- no more."""
    frame = _frame()
    assignment = _assignment(frame)
    results = TP.cross_fitted_thresholds(assignment, frame, _probabilities(frame), "y")
    from backend.accuracy.phase0_harness import canonical_digest

    for fold, result in zip(assignment["folds"], results):
        train = sorted(r["row_id"] for r in fold["row_roles"] if r["role"] == "train")
        assert result.selection_row_digest == canonical_digest(train)
        assert result.inner_train_rows == len(train)
        assert result.selected_on == "training_rows_only"


def test_tp3_every_fold_threshold_lies_in_the_unit_interval() -> None:
    frame = _frame()
    for result in TP.cross_fitted_thresholds(_assignment(frame), frame,
                                             _probabilities(frame), "y"):
        assert 0.0 <= result.threshold <= 1.0


def test_tp4_a_row_marked_both_train_and_validation_is_refused(  # noqa: D103
) -> None:
    """CONTROLLED LEAK INJECTION -- the test the phase exists for.

    A validation row is relabelled so it also appears in training. Nothing else about
    the assignment changes; without this check the threshold would simply be chosen on
    a set that includes rows it is later scored against.
    """
    frame = _frame()
    assignment = _assignment(frame)
    leaked = assignment["folds"][0]["row_roles"]
    victim = next(r for r in leaked if r["role"] == "validation")
    leaked.append({"row_id": victim["row_id"], "role": "train"})

    with pytest.raises(TP.ValidationLeakage, match="both train and validation"):
        TP.cross_fitted_thresholds(assignment, frame, _probabilities(frame), "y")


def test_tp5_leak_free_assignment_still_passes_after_the_injection_is_reverted() -> None:
    """CONTROL for TP-4: the refusal is caused by the leak, not by the fixture."""
    frame = _frame()
    assignment = _assignment(frame)
    leaked = assignment["folds"][0]["row_roles"]
    victim = next(r for r in leaked if r["role"] == "validation")
    leaked.append({"row_id": victim["row_id"], "role": "train"})
    with pytest.raises(TP.ValidationLeakage):
        TP.cross_fitted_thresholds(assignment, frame, _probabilities(frame), "y")
    leaked.pop()
    results = TP.cross_fitted_thresholds(assignment, frame, _probabilities(frame), "y")
    assert len(results) == len(assignment["folds"])


def test_tp6_missing_training_probabilities_fail_closed() -> None:
    frame = _frame()
    assignment = _assignment(frame)
    probs = _probabilities(frame)
    del probs["r0"]
    with pytest.raises(TP.ThresholdPolicyError, match="missing probabilities"):
        TP.cross_fitted_thresholds(assignment, frame, probs, "y")


def test_tp7_single_class_input_fails_rather_than_scoring_a_degenerate_split() -> None:
    with pytest.raises(TP.ThresholdPolicyError, match="both classes"):
        TP.score_fold(np.zeros(10, dtype=int), np.linspace(0, 1, 10), 0.5)


def test_tp8_probabilities_outside_the_unit_interval_are_refused() -> None:
    with pytest.raises(TP.ThresholdPolicyError, match=r"\[0, 1\]"):
        TP.choose_threshold([0, 1, 0, 1], [0.1, 1.4, 0.2, 0.9])


def test_tp9_scoring_reports_promotion_and_supporting_metrics_distinctly() -> None:
    frame = _frame()
    probs = np.asarray([_probabilities(frame)[i] for i in frame["_row_id"]])
    metrics = TP.score_fold(frame["y"].to_numpy(), probs, 0.5)
    assert metrics[TP.PROMOTION_METRIC] == pytest.approx(metrics["balanced_accuracy"])
    for name in TP.SUPPORTING_METRICS:
        assert name in metrics
    assert 0.0 <= metrics["balanced_accuracy"] <= 1.0


def test_tp10_policy_manifest_pins_the_recipe_and_is_digest_bound() -> None:
    policy = TP.build_metric_policy()
    assert policy["promotion_metric"] == "balanced_accuracy"
    assert policy["threshold"]["selected_on"] == "training_rows_only"
    assert policy["calibration"]["fitted_on"] == "training_rows_only"
    assert policy["calibration"]["fitted_on_full_search_permitted"] is False
    assert policy["supporting_metrics_are_promotion_eligible"] is False
    assert policy["prohibitions"]["threshold_selected_on_validation"] is False
    assert policy["prohibitions"]["v6_entitlement_reuse"] is False
    from backend.accuracy.phase0_harness import canonical_digest

    expected = canonical_digest({k: v for k, v in policy.items() if k != "policy_digest"})
    assert policy["policy_digest"] == expected


def test_tp11_checked_in_policy_regenerates_byte_identically() -> None:
    path = REPO / "docs" / "accuracy" / "phase3_metric_policy.json"
    stored = path.read_bytes()
    rebuilt = (json.dumps(TP.build_metric_policy(), indent=2, sort_keys=True) + "\n").encode()
    assert stored == rebuilt


def test_tp12_a_threshold_chosen_on_validation_scores_higher_than_the_cross_fitted_one() -> None:
    """Quantifies WHY TP-4 matters, rather than asserting it in the abstract.

    Choosing the threshold on the validation rows themselves is optimistically biased.
    If this ever stops holding, the leak has become undetectable by score alone and the
    structural refusal in TP-4 is the only remaining defence.
    """
    frame = _frame(n=200, seed=11)
    assignment = _assignment(frame)
    probs = _probabilities(frame)
    honest = TP.cross_fitted_thresholds(assignment, frame, probs, "y")
    indexed = frame.set_index("_row_id", drop=False)

    honest_scores, leaked_scores = [], []
    for fold, chosen in zip(assignment["folds"], honest):
        val = [r["row_id"] for r in fold["row_roles"] if r["role"] == "validation"]
        truth = indexed.loc[val, "y"].to_numpy(dtype=int)
        scores = np.asarray([probs[i] for i in val])
        honest_scores.append(TP.score_fold(truth, scores, chosen.threshold)["balanced_accuracy"])
        cheating = TP.choose_threshold(truth, scores)
        leaked_scores.append(TP.score_fold(truth, scores, cheating)["balanced_accuracy"])

    assert np.mean(leaked_scores) >= np.mean(honest_scores)


def test_tp13_calibrator_is_fitted_on_training_rows_only() -> None:
    frame = _frame()
    assignment = _assignment(frame)
    probs = _probabilities(frame)
    from backend.accuracy.phase0_harness import canonical_digest

    for fold in assignment["folds"]:
        cal = TP.fit_fold_calibrator(fold, frame, probs, "y")
        train = sorted(r["row_id"] for r in fold["row_roles"] if r["role"] == "train")
        assert cal.fit_row_digest == canonical_digest(train)
        assert cal.fit_rows == len(train)
        adjusted = cal.apply([0.0, 0.25, 0.5, 0.75, 1.0])
        assert adjusted.min() >= 0.0 and adjusted.max() <= 1.0


def test_tp14_calibrator_refuses_a_fold_whose_validation_row_leaked_into_train() -> None:
    frame = _frame()
    assignment = _assignment(frame)
    fold = assignment["folds"][0]
    victim = next(r for r in fold["row_roles"] if r["role"] == "validation")
    fold["row_roles"].append({"row_id": victim["row_id"], "role": "train"})
    with pytest.raises(TP.ValidationLeakage, match="calibrator fitting refused"):
        TP.fit_fold_calibrator(fold, frame, _probabilities(frame), "y")
    fold["row_roles"].pop()
    assert TP.fit_fold_calibrator(fold, frame, _probabilities(frame), "y").fold_index == 1


def test_tp15_unsupported_calibration_method_fails_closed() -> None:
    frame = _frame()
    fold = _assignment(frame)["folds"][0]
    with pytest.raises(TP.ThresholdPolicyError, match="unsupported calibration method"):
        TP.fit_fold_calibrator(fold, frame, _probabilities(frame), "y", method="platt")
