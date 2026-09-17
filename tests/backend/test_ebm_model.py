"""
Tests for Expanded Model Zoo (Section 5) — EBM & Regularized Linear Models.
"""

from unittest.mock import MagicMock
import numpy as np
import pandas as pd
import pytest

from backend.brain.v5.hpo_spaces import HPO_SPACES, WARM_STARTS
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


def test_hpo_spaces_expanded_zoo():
    """Verify EBM and RegularizedLinear are in HPO_SPACES and WARM_STARTS."""
    assert "EBM" in HPO_SPACES
    assert "RegularizedLinear" in HPO_SPACES
    assert "EBM" in WARM_STARTS
    assert "RegularizedLinear" in WARM_STARTS


def test_build_ebm_and_linear_models(tmp_path):
    """Test instantiating EBM and RegularizedLinear models via Stage2ModelCouncil."""
    mock_brain = MagicMock()
    mock_supervisor = MagicMock()
    ledger = HypothesisLedger(str(tmp_path / "ledger.json"))

    council = Stage2ModelCouncil(mock_brain, ledger, mock_supervisor, run_dir=str(tmp_path))

    hypo = DataHypothesis(
        created_by="stage1",
        target_for="stage2",
        iteration=1,
        data_summary={"task_type": "binary", "n_rows": 100, "n_cols": 5},
        data_instructions={"use_class_weight": False},
        model_instructions={},
    )

    ebm_params = WARM_STARTS["EBM"]
    ebm_model = council._build_model("EBM", ebm_params, hypo)
    assert ebm_model.__class__.__name__ in ("ExplainableBoostingClassifier", "HistGradientBoostingClassifier")

    linear_params = WARM_STARTS["RegularizedLinear"]
    linear_model = council._build_model("RegularizedLinear", linear_params, hypo)
    assert linear_model.__class__.__name__ == "LogisticRegressionCV"


def test_ebm_pipeline_training(tmp_path):
    """Verify fitting EBM model on tabular data."""
    pytest.importorskip("interpret.glassbox", reason="EBM is an optional capability")
    from interpret.glassbox import ExplainableBoostingClassifier

    X = pd.DataFrame({
        "feat1": np.random.randn(50),
        "feat2": np.random.randn(50),
    })
    y = np.random.choice([0, 1], size=50)

    ebm = ExplainableBoostingClassifier(max_bins=128, outer_bags=4, random_state=42)
    ebm.fit(X, y)

    preds = ebm.predict(X)
    probs = ebm.predict_proba(X)

    assert len(preds) == 50
    assert probs.shape == (50, 2)
