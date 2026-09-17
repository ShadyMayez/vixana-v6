import logging
import pytest
import pandas as pd
from unittest.mock import MagicMock

from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.hypothesis.hypothesis import DataHypothesis


def test_avoid_families_empty_when_all_families_score_similarly():
    """Verify that when all families score similarly, avoid_families is EMPTY."""
    # Case 1: with explicit fold_std (val_std=0.02 -> 2*fold_std=0.04, cutoff=0.76)
    all_results_with_std = [
        {"model": "CatBoost", "val_score": 0.80, "val_std": 0.02},
        {"model": "LightGBM", "val_score": 0.79, "val_std": 0.02},
        {"model": "RandomForest", "val_score": 0.78, "val_std": 0.02},
        {"model": "ExtraTrees", "val_score": 0.77, "val_std": 0.02},
    ]
    best_result_with_std = {"model": "CatBoost", "val_score": 0.80, "val_std": 0.02}

    avoid = Stage2ModelCouncil._compute_avoid_families(best_result_with_std, all_results_with_std)
    assert avoid == [], f"Expected empty avoid_families when all families score similarly, got: {avoid}"

    # Case 2: without fold_std (val_std missing or 0.0 -> fallback margin 0.05, cutoff=0.75)
    all_results_no_std = [
        {"model": "CatBoost", "val_score": 0.80},
        {"model": "LightGBM", "val_score": 0.79},
        {"model": "RandomForest", "val_score": 0.78},
    ]
    best_result_no_std = {"model": "CatBoost", "val_score": 0.80}

    avoid_no_std = Stage2ModelCouncil._compute_avoid_families(best_result_no_std, all_results_no_std)
    assert avoid_no_std == [], f"Expected empty avoid_families with default noise floor, got: {avoid_no_std}"


def test_avoid_families_lists_family_scoring_far_below_best():
    """Verify that a family scoring far below the best IS listed in avoid_families."""
    all_results = [
        {"model": "CatBoost", "val_score": 0.80, "val_std": 0.02},
        {"model": "LightGBM", "val_score": 0.79, "val_std": 0.02},
        {"model": "DecisionTree", "val_score": 0.55, "val_std": 0.02},
    ]
    best_result = {"model": "CatBoost", "val_score": 0.80, "val_std": 0.02}

    avoid = Stage2ModelCouncil._compute_avoid_families(best_result, all_results)

    assert "DecisionTree" in avoid, "Family scoring far below best (0.55 vs 0.80) should be avoided"
    assert "CatBoost" not in avoid, "Best family must not be avoided"
    assert "LightGBM" not in avoid, "Family within 2*fold_std must not be avoided"
    assert avoid == ["DecisionTree"]


def test_avoid_families_never_equals_full_set_of_tried_families(caplog):
    """Verify that avoid_families never equals the full set of tried families (empty-portfolio guard)."""
    tried_families = ["CatBoost", "LightGBM", "RandomForest"]

    # Scenario A: All tried models score below cutoff due to high anchor best_result
    all_results_low = [
        {"model": "CatBoost", "val_score": 0.40, "val_std": 0.01},
        {"model": "LightGBM", "val_score": 0.42, "val_std": 0.01},
        {"model": "RandomForest", "val_score": 0.39, "val_std": 0.01},
    ]
    best_anchor = {"model": "ExternalAnchor", "val_score": 0.95, "val_std": 0.01}

    with caplog.at_level(logging.WARNING):
        avoid_a = Stage2ModelCouncil._compute_avoid_families(best_anchor, all_results_low)

    assert avoid_a == [], f"Expected empty list when all tried families would be excluded, got: {avoid_a}"
    assert set(avoid_a) != set(tried_families)
    assert any("Avoid families rule would exclude all tried families" in record.message for record in caplog.records)

    # Scenario B: All tried models failed / have no valid scores
    caplog.clear()
    all_failed = [
        {"model": "CatBoost", "val_score": None, "status": "failed"},
        {"model": "LightGBM", "val_score": None, "status": "failed"},
    ]
    with caplog.at_level(logging.WARNING):
        avoid_b = Stage2ModelCouncil._compute_avoid_families({}, all_failed)

    assert avoid_b == [], f"Expected empty list when all models failed, got: {avoid_b}"
    assert set(avoid_b) != {"CatBoost", "LightGBM"}

    # Scenario C: Single family tried
    single_result = [{"model": "OnlyModel", "val_score": 0.60, "val_std": 0.02}]
    best_single = {"model": "OnlyModel", "val_score": 0.60, "val_std": 0.02}
    avoid_c = Stage2ModelCouncil._compute_avoid_families(best_single, single_result)
    assert avoid_c == []
    assert avoid_c != ["OnlyModel"]


def test_write_h2_preserves_target_metric_and_wires_avoid_families():
    """Verify _write_h2 wires avoid_families conditionally and does NOT clamp target_metric."""
    council = Stage2ModelCouncil.__new__(Stage2ModelCouncil)
    council.ledger = MagicMock()
    council.ledger.all_failures.return_value = []

    mock_analyst = MagicMock()
    mock_analyst.write_failure_analysis.return_value = {
        "confidence": 0.85,
        "summary": "Analyst summary test",
    }
    mock_escalation = MagicMock()
    mock_escalation.propose_data_fix.return_value = {}

    council.agents = {
        "analyst": mock_analyst,
        "escalation": mock_escalation,
    }
    council.research_broker = None

    df = pd.DataFrame({"feat1": [1, 2, 3, 4], "target": [0, 1, 0, 1]})
    prev_hypo = DataHypothesis(data_summary={"n_rows": 4, "n_cols": 2})

    all_results = [
        {"model": "CatBoost", "val_score": 0.80, "val_std": 0.02},
        {"model": "LightGBM", "val_score": 0.79, "val_std": 0.02},
        {"model": "FlawedModel", "val_score": 0.40, "val_std": 0.02},
    ]
    best_result = {"model": "CatBoost", "val_score": 0.80, "val_std": 0.02}

    # Pre-registered unreachable target_metric must NOT be clamped or rewritten
    unreachable_target = 0.999
    h2 = council._write_h2(
        best_result=best_result,
        all_results=all_results,
        prev_hypothesis=prev_hypo,
        iteration=1,
        df=df,
        target_col="target",
        target_metric=unreachable_target,
    )

    # 1. Target metric must stay exactly 0.999
    assert h2.model_instructions["target_value"] == 0.999

    # 2. Avoid families must contain only FlawedModel
    assert h2.model_instructions["avoid_families"] == ["FlawedModel"]
    assert "CatBoost" not in h2.model_instructions["avoid_families"]
    assert "LightGBM" not in h2.model_instructions["avoid_families"]
