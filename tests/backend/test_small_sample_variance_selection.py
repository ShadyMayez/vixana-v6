from __future__ import annotations

import unittest
import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.ensemble_selector import (
    VixanaEnsembleSelector,
    compute_variance_penalized_score,
)


class TestSmallSampleVarianceSelection(unittest.TestCase):
    def test_compute_variance_penalized_score(self):
        """Verify scale-adjusted variance penalty calculation for maximization and minimization."""
        # N=250 -> scale = sqrt(1000/250) = 2.0. With lambda_0=0.5 -> lambda=1.0
        score_max = compute_variance_penalized_score(
            val_score=0.75,
            val_std=0.20,
            n_samples=250,
            direction="maximize",
            lambda_0=0.5,
        )
        assert round(score_max, 4) == 0.5500

        # Minimization (e.g. RMSE, log-loss) adds penalty
        score_min = compute_variance_penalized_score(
            val_score=0.50,
            val_std=0.10,
            n_samples=250,
            direction="minimize",
            lambda_0=0.5,
        )
        assert round(score_min, 4) == 0.6000

        # Large sample N=40000 -> scale = sqrt(1000/40000) = 0.1581 -> lambda = 0.0791
        score_large = compute_variance_penalized_score(
            val_score=0.75,
            val_std=0.20,
            n_samples=40000,
            direction="maximize",
            lambda_0=0.5,
        )
        assert score_large > 0.73  # Much smaller penalty on large data

    def test_small_sample_selects_stable_model_over_high_variance_model(self):
        """On small N, a stable model must defeat a volatile model with slightly higher raw mean."""
        n_samples = 200
        df_raw = pd.DataFrame({
            "_row_id": [f"r_{i}" for i in range(n_samples)],
            "target": [i % 2 for i in range(n_samples)],
        })
        fold_assignments = {f"r_{i}": i % 5 for i in range(n_samples)}

        # Candidate A: Volatile (higher raw mean 0.75, large std 0.28)
        cand_a = {
            "model": "VolatileModel",
            "val_score": 0.75,
            "val_std": 0.28,
            "fold_scores": [0.95, 0.50, 0.95, 0.40, 0.95],
            "oof_predictions": {f"r_{i}": [0.5, 0.5] for i in range(n_samples)},
        }

        # Candidate B: Stable (lower raw mean 0.74, tiny std 0.01)
        cand_b = {
            "model": "StableModel",
            "val_score": 0.74,
            "val_std": 0.01,
            "fold_scores": [0.74, 0.73, 0.75, 0.74, 0.74],
            "oof_predictions": {f"r_{i}": [0.5, 0.5] for i in range(n_samples)},
        }

        selector = VixanaEnsembleSelector(task_type="binary", direction="maximize", min_n=250)
        selected = selector.select_ensemble(
            candidates=[cand_a, cand_b],
            df_raw=df_raw,
            target_col="target",
            fold_assignments=fold_assignments,
            n_folds=5,
        )

        # In small N (200 < 250 min_n), selector returns single best candidate
        assert len(selected) == 1
        assert selected[0]["model"] == "StableModel"
