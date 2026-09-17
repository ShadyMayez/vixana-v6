import unittest
import pandas as pd
import numpy as np
from pathlib import Path
import tempfile
from sklearn.datasets import make_classification
from sklearn.ensemble import RandomForestClassifier

from backend.brain.v5.stage2_hpo import MetricPolicy
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


class TestHoldoutEvaluation(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.ledger = HypothesisLedger(run_dir=self.temp_dir)

    def test_evaluate_holdout_with_control_columns(self):
        # Create synthetic data with control columns _row_id, _exclude_from_oof, _sample_weight
        X, y = make_classification(n_samples=100, n_features=5, random_state=42)
        df = pd.DataFrame(X, columns=[f"feature_{i}" for i in range(5)])
        df["target"] = y
        df["_row_id"] = np.arange(100)
        df["_exclude_from_oof"] = False
        df["_sample_weight"] = np.ones(100)

        # Train a mock model pipeline
        rf = RandomForestClassifier(n_estimators=10, random_state=42)
        X_train = df.drop(columns=["target", "_row_id", "_exclude_from_oof", "_sample_weight"])
        rf.fit(X_train, y, sample_weight=df["_sample_weight"].values)

        pipeline_result = {
            "model": "RandomForest",
            "val_score": 0.85,
            "pipeline": rf,
            "metric_name": MetricPolicy.for_target(df["target"], "binary").primary,
        }

        v5 = V5Pipeline(brain=None, run_dir=self.temp_dir, target_metric=0.90)

        # Carve holdout dataframe with control columns intact
        df_holdout = df.iloc[:20].copy()

        # Evaluate holdout
        holdout_score, err_msg = v5._evaluate_holdout(pipeline_result, df_holdout, "target")

        # Verify holdout score is evaluated non-null float
        self.assertIsNone(err_msg)
        self.assertIsNotNone(holdout_score)
        self.assertIsInstance(holdout_score, float)
        self.assertGreaterEqual(holdout_score, 0.0)
        self.assertLessEqual(holdout_score, 1.0)


if __name__ == "__main__":
    unittest.main()
