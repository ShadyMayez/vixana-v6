import os
import sys
import unittest
import pandas as pd
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


class MockBrain:
    def reset_circuit_breaker(self):
        pass

    def reason(self, system: str = "", prompt: str = "", **kwargs) -> str:
        return '{"analysis": "clean"}'


class TestAccuracyUpgrades(unittest.TestCase):
    """Test suite for 90%+ Accuracy Upgrades."""

    def test_kinetic_momentum_and_pos_zscore(self):
        """Verify Stage 1 generates Kinetic_Momentum and Position-Group Z-Scores."""
        df = pd.DataFrame({
            "Position": ["QB", "QB", "WR", "WR", "OL", "OL"],
            "Weight": [220, 215, 190, 195, 310, 315],
            "Sprint_40yd": [4.65, 4.60, 4.40, 4.42, 5.10, 5.15],
            "Height": [75, 74, 72, 73, 77, 78],
            "Vertical_Jump": [32, 33, 38, 37, 26, 27],
            "Broad_Jump": [115, 118, 125, 122, 100, 102],
            "Bench_Press_Reps": [18, 20, 14, 16, 30, 32],
            "target": [1, 0, 1, 1, 0, 1]
        })
        ledger = HypothesisLedger("/tmp/test_acc_ledger")
        council = Stage1DataCouncil(brain=MockBrain(), ledger=ledger, run_dir="/tmp/test_acc_s1")
        council.target_metric = 0.90

        df_proc, h1 = council.run(df, target_col="target")

        # Verify dynamic interaction & position z-score features exist
        self.assertIn("Sprint_40yd_z_by_Position", df_proc.columns)
        self.assertIn("Vertical_Jump_z_by_Position", df_proc.columns)
        self.assertTrue(any("_div_" in c or "_mult_" in c or "ndi_" in c for c in df_proc.columns))

    def test_optimal_threshold_calibration(self):
        """Verify optimal decision threshold tau* maximizes classification accuracy."""
        y_true = np.array([1]*70 + [0]*30)
        # Probabilities skewed toward 0.42 cutoff
        y_prob = np.array([0.45]*70 + [0.20]*30)

        # Default tau=0.50 accuracy
        default_acc = (y_prob >= 0.50) == y_true
        
        # Optimize threshold
        best_tau, best_acc = VixanaEnsembleSelector.optimize_threshold_oof(y_true, y_prob)

        self.assertLess(best_tau, 0.50)
        self.assertEqual(best_acc, 1.00)  # At tau=0.40, accuracy is 100%!

    def test_rank_averaged_probability_blending(self):
        """Verify rank-averaged probability blending combines model probabilities."""
        p_cat = np.array([0.9, 0.8, 0.4, 0.1])
        p_lgb = np.array([0.85, 0.75, 0.45, 0.15])
        p_xgb = np.array([0.88, 0.82, 0.38, 0.12])

        prob_matrix = np.column_stack([p_cat, p_lgb, p_xgb])
        blended_ranks = VixanaEnsembleSelector.rank_average_probabilities(prob_matrix)

        self.assertEqual(len(blended_ranks), 4)
        self.assertGreater(blended_ranks[0], blended_ranks[1])
        self.assertGreater(blended_ranks[1], blended_ranks[2])


if __name__ == "__main__":
    unittest.main()
