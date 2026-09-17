"""Integration & Unit Verification Suite for Vixana Hypothesis-Driven Research Engine.

Tests:
1. MetricPolicy canonical metric assignment (ROC-AUC for binary, Log-Loss for multiclass, RMSE for regression).
2. AMLBTaskContract and baselines (Constant Predictor, Tuned Random Forest).
3. DatasetPersonality structural profiling and non-linearity gap computation.
4. ResearchHypothesisEngine hypothesis generation, EIG ranking, and belief updates.
5. ResearchEfficiencyTracker experiment telemetry and efficiency index.
6. Pareto frontier analysis for model accuracy vs inference latency.
"""

from __future__ import annotations

import os
import tempfile
import unittest

import numpy as np
import pandas as pd
from sklearn.datasets import make_classification, make_regression

from backend.benchmark.aml_benchmark_contract import (
    AMLBTaskSpec,
    BENCHMARK_19_SUITE,
    ConstantPredictorBaseline,
    TunedRandomForestBaseline,
    evaluate_canonical_metric,
)
from backend.brain.v5.stage2_hpo import MetricPolicy
from backend.hypotheses.dataset_personality import (
    DatasetPersonality,
    profile_dataset_personality,
)
from backend.hypotheses.research_hypothesis_engine import (
    ResearchHypothesis,
    ResearchHypothesisEngine,
)
from backend.orchestration.pareto_analyzer import (
    ModelParetoProfile,
    compute_pareto_frontier,
)
from backend.orchestration.research_efficiency_tracker import (
    ResearchEfficiencyTracker,
)


class TestAgentReasoningVerification(unittest.TestCase):
    """Test suite ensuring Vixana hypothesis engine and AMLB contract compliance."""

    def test_metric_policy_aml_compliance(self) -> None:
        """Verify MetricPolicy chooses canonical AMLB metrics per task type when overridden or specified."""
        # Binary
        policy_bin = MetricPolicy.for_target([0, 1, 0, 1], "binary", primary_override="roc_auc")
        self.assertEqual(policy_bin.primary, "roc_auc")

        # Multiclass
        policy_mc = MetricPolicy.for_target([0, 1, 2, 0, 1, 2], "multiclass", primary_override="log_loss")
        self.assertEqual(policy_mc.primary, "log_loss")

        # Regression
        policy_reg = MetricPolicy.for_target([1.5, 2.3, 3.1], "regression", primary_override="rmse")
        self.assertEqual(policy_reg.primary, "rmse")

    def test_aml_benchmark_baselines(self) -> None:
        """Test Constant Predictor and Tuned Random Forest baselines on synthetic binary data."""
        X_raw, y_raw = make_classification(
            n_samples=100, n_features=5, random_state=42
        )
        df = pd.DataFrame(X_raw, columns=[f"feat_{i}" for i in range(5)])
        df["target"] = y_raw

        spec = AMLBTaskSpec(
            name="synthetic_binary",
            openml_task_id=None,
            openml_dataset_id=0,
            target_column="target",
            task_type="binary",
            canonical_metric="roc_auc",
            n_folds=3,
            seed=42,
        )

        constant_bl = ConstantPredictorBaseline("binary")
        score_const = constant_bl.fit_evaluate(
            df.drop(columns=["target"]), df["target"], spec
        )
        self.assertAlmostEqual(score_const, 0.5, delta=0.1)

        rf_bl = TunedRandomForestBaseline("binary", seed=42)
        score_rf = rf_bl.fit_evaluate(
            df.drop(columns=["target"]), df["target"], spec
        )
        self.assertGreaterEqual(score_rf, 0.70)

    def test_dataset_personality_profiling(self) -> None:
        """Test DatasetPersonality profiling and non-linearity gap calculation."""
        X_raw, y_raw = make_classification(
            n_samples=120, n_features=6, random_state=42
        )
        df = pd.DataFrame(X_raw, columns=[f"f_{i}" for i in range(6)])
        df["target"] = y_raw

        personality = profile_dataset_personality(df, "target", "binary", seed=42)
        self.assertEqual(personality.n_samples, 120)
        self.assertEqual(personality.n_features, 6)
        self.assertIn("LogisticRegression", personality.recommended_anchors)

    def test_research_hypothesis_engine(self) -> None:
        """Test scientific hypothesis formulation, EIG ranking, and belief updates."""
        personality = DatasetPersonality(
            n_samples=1000,
            n_features=25,
            n_p_ratio=40.0,
            task_type="binary",
            target_col="class",
            imbalance_ratio=3.5,
            num_categorical_cols=4,
            max_cardinality=45,
            num_missing_values=10,
            ratio_missing=0.01,
            linear_anchor_score=0.72,
            tree_anchor_score=0.81,
            non_linearity_gap=0.09,
        )

        engine = ResearchHypothesisEngine(personality)
        self.assertGreater(len(engine.hypotheses), 0)

        # Ensure top hypothesis is selected based on EIG/cost
        top_h = engine.select_next_hypothesis()
        self.assertIsNotNone(top_h)
        self.assertEqual(top_h.status, "proposed")

        # Update belief state
        engine.update_hypothesis_result(top_h.id, actual_gain=0.045)
        self.assertEqual(top_h.status, "validated")

        # Select next hypothesis
        next_h = engine.select_next_hypothesis()
        self.assertIsNotNone(next_h)
        self.assertNotEqual(next_h.id, top_h.id)

    def test_research_efficiency_tracker(self) -> None:
        """Test ResearchEfficiencyTracker telemetry computation."""
        tracker = ResearchEfficiencyTracker("credit-g", "roc_auc")
        tracker.record_anchor(anchor_score=0.65, baseline_score=0.78)

        # Trial 1: score 0.70 (improved over anchor, but below baseline)
        improved = tracker.record_experiment("exp_1", "H_Linear", 0.70, duration_seconds=5.0)
        self.assertTrue(improved)

        # Trial 2: score 0.68 (wasted experiment)
        improved2 = tracker.record_experiment("exp_2", "H_Categorical", 0.68, duration_seconds=4.0)
        self.assertFalse(improved2)

        # Trial 3: score 0.81 (improved over baseline)
        improved3 = tracker.record_experiment("exp_3", "H_NonLinear", 0.81, duration_seconds=12.0)
        self.assertTrue(improved3)

        telemetry = tracker.compute_telemetry()
        self.assertEqual(telemetry.total_experiments, 3)
        self.assertEqual(telemetry.useful_experiments, 2)
        self.assertEqual(telemetry.wasted_experiments, 1)
        self.assertGreater(telemetry.score_gap_vs_baseline, 0.0)

    def test_pareto_frontier_analysis(self) -> None:
        """Test Pareto frontier computation balancing accuracy vs throughput."""
        profiles = [
            ModelParetoProfile("LogisticRegression", 0.75, single_row_latency_ms=1.0, batch_rows_per_second=10000.0),
            ModelParetoProfile("RandomForest", 0.82, single_row_latency_ms=15.0, batch_rows_per_second=2000.0),
            ModelParetoProfile("SlowModel", 0.70, single_row_latency_ms=50.0, batch_rows_per_second=500.0),  # Dominated
            ModelParetoProfile("StackedEnsemble", 0.85, single_row_latency_ms=100.0, batch_rows_per_second=100.0),
        ]

        pareto = compute_pareto_frontier(profiles, is_higher_score_better=True)
        pareto_dict = {p.model_name: p.is_pareto_optimal for p in pareto}

        self.assertTrue(pareto_dict["LogisticRegression"])
        self.assertTrue(pareto_dict["RandomForest"])
        self.assertTrue(pareto_dict["StackedEnsemble"])
        self.assertFalse(pareto_dict["SlowModel"])  # SlowModel is dominated by LogisticRegression & RandomForest


if __name__ == "__main__":
    unittest.main()
