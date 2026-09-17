from __future__ import annotations

import unittest
import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.data_transforms import safe_divide, DataTransformExecutor
from backend.brain.v5.v5_pipeline import clamp_regression_predictions


class TestRegressionNumericalSafety(unittest.TestCase):
    def test_safe_divide_prevents_explosion(self):
        """safe_divide must never return Inf, NaN, or unbounded values for near-zero denominators."""
        s1 = np.array([1.0, 100.0, -50.0, 0.0])
        s2 = np.array([0.0, 1e-12, -1e-12, 0.0])

        res = safe_divide(s1, s2, clip_min=-1e6, clip_max=1e6)
        assert np.all(np.isfinite(res))
        assert np.all(res <= 1e6)
        assert np.all(res >= -1e6)

    def test_safe_divide_scale_awareness(self):
        """Epsilon should scale with denominator variance."""
        s1 = np.array([10.0, 20.0])
        # Large scale denominator
        s2 = np.array([1000.0, 2000.0])
        res = safe_divide(s1, s2)
        assert np.all(np.isfinite(res))
        assert round(float(res[0]), 4) == 0.01

    def test_data_transforms_dynamic_pairs_finite(self):
        """DataTransformExecutor must not produce Infs or NaNs when generating ratio features."""
        df = pd.DataFrame({
            "a": [1.0, 2.0, 3.0, 4.0, 5.0] * 5,
            "b": [0.0, 1e-9, -1e-9, 0.0, 1.0] * 5,
            "target": [10.0, 20.0, 30.0, 40.0, 50.0] * 5,
        })
        executor = DataTransformExecutor(df, target_col="target")
        out_df = executor.engineer_features_global()

        # Check all numeric columns are strictly finite
        for col in out_df.columns:
            if col != "target" and pd.api.types.is_numeric_dtype(out_df[col]):
                vals = out_df[col].values
                assert np.all(np.isfinite(vals)), f"Column {col} contains non-finite values!"
                assert np.all(np.abs(vals) <= 1e7), f"Column {col} contains exploded values > 1e7!"

    def test_clamp_regression_predictions_bounds(self):
        """Predictions must be clamped within [y_min - 3*IQR, y_max + 3*IQR]."""
        y_train = np.array([10.0, 12.0, 15.0, 14.0, 11.0, 13.0])
        q25, q75 = np.percentile(y_train, [25, 75])
        iqr = q75 - q25
        expected_lower = np.min(y_train) - 3 * iqr
        expected_upper = np.max(y_train) + 3 * iqr

        # Wildly exploded predictions
        y_pred = np.array([-1e15, 12.5, 1e15, np.nan, np.inf])
        clamped = clamp_regression_predictions(y_pred, y_train)

        assert np.all(np.isfinite(clamped))
        assert clamped[0] == expected_lower
        assert clamped[1] == 12.5
        assert clamped[2] == expected_upper
        assert clamped[3] == np.mean(y_train)  # NaN fallback
        assert clamped[4] == expected_upper    # Inf fallback

    def test_clamp_regression_predictions_telemetry(self):
        """Telemetry must correctly record clamped count, percentage, nan/inf count, and bounds."""
        y_train = np.array([10.0, 12.0, 15.0, 14.0, 11.0, 13.0])
        # 5 items: -1e15 (out), 12.5 (in), 1e15 (out), nan (out/nan), inf (out/inf) -> 4 clamped
        y_pred = np.array([-1e15, 12.5, 1e15, np.nan, np.inf])
        clamped, tele = clamp_regression_predictions(y_pred, y_train, return_telemetry=True)

        assert tele["clamped_count"] == 4
        assert tele["clamped_pct"] == 80.0
        assert tele["nan_inf_count"] == 2
        assert tele["lower_bound"] is not None
        assert tele["upper_bound"] is not None
        assert tele["lower_bound"] < tele["upper_bound"]
        assert np.all(clamped >= tele["lower_bound"])
        assert np.all(clamped <= tele["upper_bound"])

    def test_evaluate_holdout_regression_dual_reporting(self, tmp_path=None):
        """_evaluate_holdout must compute both raw and clamped metrics and populate telemetry."""
        import tempfile
        from backend.brain.v5.v5_pipeline import V5Pipeline

        temp_dir = tempfile.mkdtemp()
        y_train = np.array([10.0, 11.0, 12.0, 13.0, 14.0])
        df_holdout = pd.DataFrame({
            "feat": [1.0, 2.0, 3.0],
            "target": [11.0, 12.0, 13.0],
        })

        class ExplodingModel:
            def predict(self, X):
                # Returns an exploded prediction on the last item
                return np.array([11.5, 12.2, 1e6])

        pipeline_result = {
            "model": "ExplodingModel",
            "pipeline": ExplodingModel(),
            "metric_name": "rmse",
            "y_train": y_train,
            "feature_cols": ["feat"],
        }

        v5 = V5Pipeline(brain=None, run_dir=temp_dir, target_metric=0.90, config={"task_type": "regression"})
        score, err_msg = v5._evaluate_holdout(pipeline_result, df_holdout, "target")

        assert err_msg is None
        assert score is not None
        # Clamped score must be sane
        assert score < 100.0

        metrics = v5._terminal_holdout_metrics
        assert "raw_metric" in metrics
        assert "clamped_metric" in metrics
        assert "envelope_telemetry" in metrics
        assert metrics["envelope_applied"] is True

        # Raw score must be massive due to 1e6 prediction
        assert metrics["raw_metric"] > 500000.0
        assert metrics["clamped_metric"] == score
        assert metrics["envelope_telemetry"]["clamped_count"] == 1
        assert metrics["envelope_telemetry"]["clamped_pct"] == round(1 / 3 * 100.0, 2)

    def test_evaluate_holdout_regression_envelope_disabled(self):
        """When disable_regression_envelope is True, the raw predictions must be evaluated."""
        import tempfile
        from backend.brain.v5.v5_pipeline import V5Pipeline

        temp_dir = tempfile.mkdtemp()
        y_train = np.array([10.0, 11.0, 12.0, 13.0, 14.0])
        df_holdout = pd.DataFrame({
            "feat": [1.0, 2.0, 3.0],
            "target": [11.0, 12.0, 13.0],
        })

        class ExplodingModel:
            def predict(self, X):
                return np.array([11.5, 12.2, 1e6])

        pipeline_result = {
            "model": "ExplodingModel",
            "pipeline": ExplodingModel(),
            "metric_name": "rmse",
            "y_train": y_train,
            "feature_cols": ["feat"],
        }

        v5 = V5Pipeline(
            brain=None,
            run_dir=temp_dir,
            target_metric=0.90,
            config={"task_type": "regression", "disable_regression_envelope": True},
        )
        score, err_msg = v5._evaluate_holdout(pipeline_result, df_holdout, "target")

        assert err_msg is None
        assert score is not None
        # Because envelope is disabled, score should be the massive unconstrained RMSE
        assert score > 500000.0

        metrics = v5._terminal_holdout_metrics
        assert metrics["envelope_applied"] is False
        assert metrics["raw_metric"] == score


