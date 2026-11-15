"""Stand-in for the engine's XGBoost wall-cap callback in saved models (``model_io``)."""

import xgboost as xgb


class NoOpCallback(xgb.callback.TrainingCallback):
    """Never stops training; the original callback only mattered while the model was being fitted."""
