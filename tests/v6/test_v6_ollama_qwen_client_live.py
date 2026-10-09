"""Opt-in live integration test suite for real localhost Ollama daemon.

STEP_ID: V6-MODELING-FOUNDATION-5.3
MODE: LIVE_INTEGRATION_TEST

POLICY:
- Completely isolated from normal hermetic unit tests.
- Skipped automatically during normal regression test runs.
- Runs ONLY when explicitly enabled via environment variable:
      VIXANA_RUN_LIVE_OLLAMA_TEST=1
"""

from __future__ import annotations

import os
import pytest

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.dataset_processing_profile import DatasetProcessingProfile
from backend.automl.v6.modeling_agent_boundary import (
    AgentProposalFeedback,
    ModelingAgentContext,
    SurvivorRecipeDescriptor,
)
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelSelectionConfiguration,
)
from backend.automl.v6.modeling_agent_prompt import compile_modeling_agent_prompt
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY
from backend.automl.v6.ollama_qwen_client import (
    DEFAULT_OLLAMA_BASE_URL,
    ModelingAgentRawGenerationArtifact,
    OllamaQwenClient,
)

pytestmark = pytest.mark.skipif(
    os.environ.get("VIXANA_RUN_LIVE_OLLAMA_TEST") != "1",
    reason="Opt-in live Ollama integration test. Set VIXANA_RUN_LIVE_OLLAMA_TEST=1 to execute.",
)


from backend.automl.v6.preprocessing_programs import PreprocessingProgram


@pytest.fixture
def sample_context_for_live() -> ModelingAgentContext:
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
        available_learners=({"learner_id": "catboost", "display_name": "CatBoost Classifier"},),
        hyperparameter_spaces={"catboost": {"iterations": {"min": 50, "max": 500, "default": 100}}},
        budget_summary={"max_candidates": 10, "per_candidate_time_limit_sec": 30.0},
    )


def test_live_ollama_runtime_discovery_and_model_verification() -> None:
    """Verifies that the local Ollama daemon is reachable and has the exact configured model."""
    selection = ModelSelectionConfiguration(
        selected_model_name=DEFAULT_DEVELOPMENT_MODEL_NAME,
        expected_model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    )
    client = OllamaQwenClient(
        base_url=DEFAULT_OLLAMA_BASE_URL,
        selection_config=selection,
    )

    identity = client.discover_runtime_and_model()

    assert identity.backend_name == "ollama"
    assert identity.backend_version.strip() != ""
    assert identity.model_name == DEFAULT_DEVELOPMENT_MODEL_NAME
    assert identity.model_digest.lower() == DEFAULT_DEVELOPMENT_MODEL_DIGEST.lower()
    assert identity.quantization_level == "Q4_K_M"
    assert identity.model_context_capacity >= 4096
    assert len(identity.identity_digest) == 64


def test_live_ollama_structured_generation_and_response_custody(
    sample_context_for_live: ModelingAgentContext,
) -> None:
    """Performs one real bounded structured generation against local Ollama Qwen."""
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

    # 1. Compile pure deterministic prompt envelope from Foundation-5.2
    envelope = compile_modeling_agent_prompt(
        context=sample_context_for_live,
        round_number=1,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    )

    # 2. Execute structured generation
    artifact = client.generate(envelope)

    # 3. Verify response custody artifact
    assert isinstance(artifact, ModelingAgentRawGenerationArtifact)
    assert artifact.prompt_digest == envelope.prompt_digest
    assert artifact.model_name == DEFAULT_DEVELOPMENT_MODEL_NAME
    assert artifact.model_digest.lower() == DEFAULT_DEVELOPMENT_MODEL_DIGEST.lower()
    assert artifact.runtime_identity_digest == client.verified_identity.identity_digest
    assert len(artifact.raw_response_text) > 0
    assert artifact.response_byte_length == len(artifact.raw_response_text.encode("utf-8"))

    # 4. Parse strict JSON payload
    payload = artifact.parse_json_payload()
    assert isinstance(payload, dict)
    assert "proposal_id" in payload
    assert "learner_id" in payload
    assert "preprocessing_program_id" in payload
    assert "hyperparameters" in payload

    # 5. Verify telemetry is recorded
    assert artifact.telemetry.eval_count is not None
    assert artifact.telemetry.eval_count > 0
    assert artifact.telemetry.total_duration_ns is not None
