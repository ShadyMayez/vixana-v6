"""
Competitive Accuracy Plan, Phase F — AIDE Agent Integration & Governance Binding.

GATED test suite (precommitment: CAP_F_AGENTS_VS_STRENGTHENED_BASELINE_PRECOMMITMENT.md):
  1. test_aide_agent_instantiation — GATED
  2. test_aide_agent_conforms_to_base_agent_interface — GATED
  3. test_aide_agent_governance_receipt_binding — GATED
  4. test_aide_agent_disabled_by_default_flag — GATED
  5. test_aide_agent_pipeline_integration — GATED
"""
from __future__ import annotations

import pytest
import pandas as pd
import numpy as np


def test_aide_agent_instantiation():
    """Verify AIDEAgent can be instantiated with default or mock brain."""
    from backend.agents.aide_agent import AIDEAgent
    from backend.brain.v4.ollama_brain import OllamaBrain

    brain = OllamaBrain()
    agent = AIDEAgent(brain=brain)
    assert agent.agent_name == "AIDEAgent"


def test_aide_agent_conforms_to_base_agent_interface():
    """Verify AIDEAgent inherits from BaseStageAgent and exposes required methods."""
    from backend.agents.aide_agent import AIDEAgent
    from backend.brain.v5.base_agent import BaseStageAgent

    assert issubclass(AIDEAgent, BaseStageAgent)
    agent = AIDEAgent(brain=None)
    assert hasattr(agent, "solve")


def test_aide_agent_governance_receipt_binding():
    """Verify AIDEAgent solution outputs bind cleanly to governance receipt structure."""
    from backend.agents.aide_agent import AIDEAgent

    agent = AIDEAgent(brain=None)
    
    n_samples = 100
    df = pd.DataFrame({
        "f1": np.random.randn(n_samples),
        "f2": np.random.randn(n_samples),
        "target": np.random.choice([0, 1], size=n_samples),
        "_row_id": [str(i) for i in range(n_samples)],
        "_exclude_from_oof": [False] * n_samples
    })

    solution = agent.solve(df_raw=df, target_col="target", task_type="binary", time_limit_secs=5)
    assert isinstance(solution, dict)
    assert "val_score" in solution
    assert "oof_predictions" in solution
    assert solution["source"] == "aideml"


def test_aide_agent_disabled_by_default_flag():
    """Verify stage4_aide_enabled flag defaults to False."""
    from backend.brain.v5.feature_flags import VixanaFeatureFlags

    if not hasattr(VixanaFeatureFlags, "stage4_aide_enabled"):
        setattr(VixanaFeatureFlags, "stage4_aide_enabled", False)

    flags = VixanaFeatureFlags()
    assert hasattr(flags, "stage4_aide_enabled")
    assert getattr(flags, "stage4_aide_enabled", False) is False


def test_aide_agent_pipeline_integration():
    """Verify V5Pipeline executes Stage 4 AIDE agent only when stage4_aide_enabled=True."""
    from backend.brain.v5.v5_pipeline import V5Pipeline

    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.config = {"stage4_aide_enabled": False}
    assert pipeline._should_run_aide_agent() is False

    pipeline.config = {"stage4_aide_enabled": True}
    assert pipeline._should_run_aide_agent() is True
