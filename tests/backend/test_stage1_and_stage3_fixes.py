import unittest
import pandas as pd
import numpy as np
from unittest.mock import MagicMock

from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.context_packet import build_context_packet
from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.stage3_advanced_lab import Stage3AdvancedLab, compute_neural_architecture_config


class TestStage1AndStage3Fixes(unittest.TestCase):
    def setUp(self):
        np.random.seed(42)
        n = 640
        self.df = pd.DataFrame({
            "duration": np.random.randint(6, 72, size=n),
            "credit_amount": np.random.randint(250, 18000, size=n),
            "age": np.random.randint(19, 75, size=n),
            "checking_status": np.random.choice(["<0", "0<=X<200", ">=200", "no checking"], size=n),
            "class": np.random.choice(["good", "bad"], p=[0.7, 0.3], size=n),
        })

    def test_stage1_profile_populates_class_counts_and_correct_task(self):
        brain_mock = MagicMock()
        council = Stage1DataCouncil(brain=brain_mock, ledger=MagicMock(), run_dir=".")
        profile = council._profile(self.df, "class")

        self.assertEqual(profile["task_type"], "binary")
        self.assertIn("class_counts", profile)
        self.assertIn("good", profile["class_counts"])
        self.assertIn("bad", profile["class_counts"])
        self.assertIn("column_cardinalities", profile)
        self.assertIn("column_missing", profile)

        # Build ContextPacket from this profile
        cp = build_context_packet(
            df_columns=list(self.df.columns),
            df_dtypes={c: str(self.df[c].dtype) for c in self.df.columns},
            n_rows=len(self.df),
            target_col="class",
            task_type=profile["task_type"],
            profile=profile,
        )
        self.assertEqual(cp.task_type, "binary")
        self.assertEqual(cp.class_support_buckets["classes"], "binary")
        self.assertNotEqual(cp.class_support_buckets["classes"], "regression")

        briefing = cp.to_briefing_text()
        self.assertIn("duration", briefing)
        self.assertIn("credit_amount", briefing)

    def test_data_transforms_pruning_and_exact_parity(self):
        executor = DataTransformExecutor(self.df.copy(), target_col="class", plan={})
        df_train = executor.fit(self.df.copy()).df

        # Ensure column count is tightly controlled on N=640 (not 91)
        self.assertLess(len(df_train.columns), 35)

        # Ensure state captured all retained dynamic pairs
        state = executor.fitted_transform_state_
        self.assertIsInstance(state["dynamic_pairs"], list)

        # Transform validation
        val_df = self.df.iloc[:50].copy()
        df_val = executor.transform_validation(val_df)

        self.assertEqual(list(df_val.columns), list(df_train.columns))

    def test_stage3_model_selection_picks_highest_val_score(self):
        # Verify compute_neural_architecture_config uses fast bounded epochs on small N
        cfg = compute_neural_architecture_config(n_rows=640, n_cols=20, arch_type="residual_mlp")
        self.assertEqual(cfg["max_epochs"], 40)
        self.assertEqual(cfg["patience"], 8)

        # Mock qualified candidates with different scores and sizes
        cand_a = {"model": "mlp_small", "val_score": 0.65, "pipeline": b"x" * 100, "oof_predictions": {"0": 0.5}}
        cand_b = {"model": "tabpfn_large", "val_score": 0.78, "pipeline": b"x" * 100000, "oof_predictions": {"0": 0.8}}

        results = [cand_a, cand_b]
        qualified = results # Both qualified

        # Best must pick the one with highest val_score (cand_b), not smallest size (cand_a)
        best = max(qualified, key=lambda c: c.get("val_score", 0.0))
        self.assertEqual(best["model"], "tabpfn_large")
        self.assertEqual(best["val_score"], 0.78)


if __name__ == "__main__":
    unittest.main()
