"""Opt-in live integration test for QwenModelingProposalProvider with real localhost Ollama.

STEP_ID: V6-MODELING-FOUNDATION-5.4
MODE: LIVE_INTEGRATION_TEST

POLICY:
- Isolated from normal hermetic unit tests.
- Skipped automatically during normal regression test runs.
- Runs ONLY when explicitly enabled via environment variable:
      VIXANA_RUN_LIVE_OLLAMA_TEST=1
"""

from __future__ import annotations

import os
import pytest

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.modeling_agent_boundary import (
    AgentProposalFeedback,
    AgentProposalLedger,
    ModelingAgentContext,
    ProposalValidator,
    SurvivorRecipeDescriptor,
)
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelSelectionConfiguration,
)
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY
from backend.automl.v6.ollama_qwen_client import (
    DEFAULT_OLLAMA_BASE_URL,
    OllamaQwenClient,
)
from backend.automl.v6.qwen_modeling_proposal_provider import (
    ModelingProposalProviderResult,
    ProviderDisposition,
    QwenModelingProposalProvider,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("VIXANA_RUN_LIVE_OLLAMA_TEST") != "1",
    reason="Opt-in live Ollama integration test. Set VIXANA_RUN_LIVE_OLLAMA_TEST=1 to execute.",
)


@pytest.fixture
def sample_live_context() -> ModelingAgentContext:
    prog = PreprocessingProgram(program_id="prog_preproc_001")
    survivors = (
        SurvivorRecipeDescriptor(
            candidate_id="preproc_001",
            program_digest="a1b2c3d4e5f67890" * 4,
            program=prog,
            champion_for_probe_families=("tree_gbdt",),
            best_probe_id="catboost",
            best_metric_value=0.88,
            selection_reason="Robust baseline",
        ),
    )
    return ModelingAgentContext(
        dataset_profile={
            "row_count": 1000,
            "feature_count": 10,
            "numeric_column_count": 8,
            "categorical_column_count": 2,
            "missing_value_fraction": 0.01,
        },
        survivors=survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(
            {"learner_id": "catboost", "display_name": "CatBoost Classifier"},
            {"learner_id": "hist_gradient_boosting", "display_name": "HistGradientBoosting Classifier"},
        ),
        hyperparameter_spaces={
            "catboost": {
                "iterations": {"min": 50, "max": 500, "default": 100},
                "depth": {"min": 3, "max": 10, "default": 6},
                "learning_rate": {"min": 0.01, "max": 0.5, "default": 0.1},
            },
            "hist_gradient_boosting": {
                "max_iter": {"min": 50, "max": 500, "default": 100},
                "max_depth": {"min": 3, "max": 15, "default": 6},
                "learning_rate": {"min": 0.01, "max": 0.5, "default": 0.1},
            },
        },
        budget_summary={"max_candidates": 10, "per_candidate_time_limit_sec": 30.0},
    )


def test_live_qwen_modeling_proposal_provider_end_to_end(sample_live_context: ModelingAgentContext) -> None:
    """Executes a real bounded proposal cycle connecting Qwen to Foundation-4 ProposalValidator."""
    budget = ModelingAgentGenerationBudget(
        per_request_timeout_sec=30.0,
        max_generated_tokens=256,
    )
    gen_config = ModelingAgentGenerationConfig(
        temperature=0.0,
        top_p=1.0,
        seed=42,
        num_predict=256,
    )
    selection = ModelSelectionConfiguration(
        selected_model_name=DEFAULT_DEVELOPMENT_MODEL_NAME,
        expected_model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    )
    client = OllamaQwenClient(
        base_url=DEFAULT_OLLAMA_BASE_URL,
        selection_config=selection,
        generation_config=gen_config,
        budget=budget,
    )
    provider = QwenModelingProposalProvider(
        client=client,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    )

    ledger = AgentProposalLedger(ledger_id="live_qwen_test_ledger")

    # Execute bounded proposal cycle
    result = provider.run_proposal_cycle(
        context=sample_live_context,
        active_survivor_ids=["preproc_001"],
        ledger=ledger,
        target_name="target",
    )

    # Provenance and disposition assertions
    assert isinstance(result, ModelingProposalProviderResult)
    assert result.disposition in (ProviderDisposition.ACCEPTED, ProviderDisposition.CORRECTION_EXHAUSTED)
    assert result.rounds_attempted >= 1
    assert result.requests_attempted >= 1
    assert len(result.raw_artifacts) >= 1

    # Verify ledger recorded the attempts
    assert result.ledger is not None
    assert len(result.ledger.records) >= 1

    # If accepted, verify proposal passed ProposalValidator
    if result.disposition == ProviderDisposition.ACCEPTED:
        assert result.accepted_proposal is not None
        valid, fb = ProposalValidator.validate(
            proposal=result.accepted_proposal,
            registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
            task_type=TaskType.BINARY,
            active_survivor_ids=["preproc_001"],
        )
        assert valid is True
        assert fb is None
