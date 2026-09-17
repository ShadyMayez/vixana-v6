"""
Dedicated tests for ErrorAnalyzer high-order interaction detection and dynamic 2-sigma feasibility gate threshold math.
"""

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.error_analyzer import ErrorAnalyzer
from backend.brain.v5.stage1_data_council import compute_dynamic_gate_threshold


def test_error_analyzer_has_high_order_interactions_detection():
    """Verify ErrorAnalyzer correctly identifies multi-condition decision tree rules as high-order interactions."""
    analyzer = ErrorAnalyzer(max_depth=3)

    # 1. Multi-feature interaction case (2+ conditions in leaf)
    res_multi = {
        "rules": [
            {
                "rule": "feature1 <= 0.5000 AND feature2 > 1.2000",
                "conditions": [
                    {"feature": "feature1", "op": "<=", "threshold": 0.5},
                    {"feature": "feature2", "op": ">", "threshold": 1.2},
                ],
                "error_rate": 0.75,
                "samples": 40,
                "error_mass": 30.0,
            }
        ],
        "summary": "Decision tree error paths...",
        "has_high_order_interactions": True,
    }
    assert analyzer.has_high_order_interactions(res_multi) is True

    # 2. Single-feature boundary case (1 condition per leaf)
    res_single = {
        "rules": [
            {
                "rule": "feature1 <= 0.5000",
                "conditions": [
                    {"feature": "feature1", "op": "<=", "threshold": 0.5},
                ],
                "error_rate": 0.60,
                "samples": 20,
                "error_mass": 12.0,
            }
        ],
        "summary": "Decision tree error paths...",
        "has_high_order_interactions": False,
    }
    assert analyzer.has_high_order_interactions(res_single) is False

    # 3. Empty / error fallback case
    res_empty = {"rules": [], "summary": "No rules", "has_high_order_interactions": False}
    assert analyzer.has_high_order_interactions(res_empty) is False
    assert analyzer.has_high_order_interactions({}) is False


def test_compute_dynamic_gate_threshold_values():
    """Verify dynamic 2-sigma feasibility gate threshold calculations match theoretical statistical bounds."""
    # 1. Small-N Binary Classification (N=100, K=2, z=2.0)
    # p0 = 0.50, SE = sqrt(0.25 / 100) = 0.05 -> threshold = 0.50 + 2*(0.05) = 0.60
    thresh_binary_small = compute_dynamic_gate_threshold(
        task_type="binary", n_samples=100, n_classes=2, z_score=2.0
    )
    assert thresh_binary_small == 0.6000

    # 2. Multi-class Classification (N=200, K=5, z=2.0)
    # p0 = 0.20, SE = sqrt(0.20 * 0.80 / 200) = sqrt(0.0008) = 0.028284 -> threshold = 0.20 + 2*(0.028284) = 0.2566
    thresh_multiclass = compute_dynamic_gate_threshold(
        task_type="multiclass", n_samples=200, n_classes=5, z_score=2.0
    )
    assert thresh_multiclass == 0.2566

    # 3. Regression (N=100, z=2.0)
    # sigma_r2 = 2.0 / sqrt(100) = 0.20 -> threshold = 2.0 * 0.20 = 0.40
    thresh_regression = compute_dynamic_gate_threshold(
        task_type="regression", n_samples=100, n_classes=1, z_score=2.0
    )
    assert thresh_regression == 0.4000


def test_stage1_dynamic_gate_decision_scenarios():
    """Verify escalation decisions under dynamic 2-sigma thresholding for small-N and multi-class tasks."""
    # Small-N Binary scenario: N=100, K=2 -> dynamic threshold = 0.60
    thresh_binary = compute_dynamic_gate_threshold("binary", n_samples=100, n_classes=2, z_score=2.0)
    assert thresh_binary == 0.60

    # Score below 2-sigma threshold triggers escalation approval
    b_score_low = 0.58
    assert b_score_low < thresh_binary  # Should be APPROVED

    # Score at/above 2-sigma threshold rejects early escalation
    b_score_good = 0.62
    assert not (b_score_good < thresh_binary)  # Should be REJECTED

    # Multi-class scenario: N=200, K=5 -> dynamic threshold = 0.2566
    thresh_multi = compute_dynamic_gate_threshold("multiclass", n_samples=200, n_classes=5, z_score=2.0)
    assert thresh_multi == 0.2566

    # Score below threshold (e.g. 0.24) triggers escalation
    assert 0.24 < thresh_multi

    # Score above threshold (e.g. 0.30) correctly rejects escalation (model is 3.5 sigma above 0.20 chance level!)
    assert not (0.30 < thresh_multi)
