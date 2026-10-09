"""Opt-in live integration test for ModelingAgentShadowEvaluator with real localhost Ollama.

STEP_ID: V6-MODELING-FOUNDATION-5.5
MODE: LIVE_INTEGRATION_TEST

POLICY:
- Isolated from normal hermetic unit tests.
- Skipped automatically during normal regression test runs.
- Runs ONLY when explicitly enabled via environment variable:
      VIXANA_RUN_LIVE_OLLAMA_TEST=1
- Verifies real Qwen vs Deterministic matched shadow evaluation on inner-CV folds.
- Does NOT require Qwen to beat Deterministic (reports empirical reality descriptively).
"""

from __future__ import annotations

import math
import os
import pytest

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelSelectionConfiguration,
)
from backend.automl.v6.modeling_agent_shadow import (
    ModelingAgentShadowEvaluationResult,
    ModelingAgentShadowEvaluator,
    ShadowCandidateSource,
    ShadowEvaluationBudget,
)
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY
from backend.automl.v6.ollama_qwen_client import (
    DEFAULT_OLLAMA_BASE_URL,
    OllamaQwenClient,
)
from backend.automl.v6.preprocessing_search import PreprocessingSearchEngine
from backend.automl.v6.qwen_modeling_proposal_provider import QwenModelingProposalProvider

pytestmark = pytest.mark.skipif(
    os.environ.get("VIXANA_RUN_LIVE_OLLAMA_TEST") != "1",
    reason="Opt-in live Ollama integration test. Set VIXANA_RUN_LIVE_OLLAMA_TEST=1 to execute.",
)


@pytest.fixture
def live_binary_dataset():
    """Generates synthetic binary dataset for live shadow evaluation."""
    n = 24
    data = {
        "x1": [float(i * 1.5) for i in range(n)],
        "x2": [float(i * 10.0 + (5.0 if i % 2 == 0 else -5.0)) for i in range(n)],
        "cat1": ["A" if i % 2 == 0 else "B" for i in range(n)],
    }
    row_ids = [f"live_row_{i:03d}" for i in range(n)]
    targets = [1 if i % 2 == 0 else 0 for i in range(n)]
    return data, row_ids, targets


def test_live_modeling_agent_shadow_evaluation_end_to_end(live_binary_dataset) -> None:
    """Executes a real live matched shadow evaluation between Deterministic and Qwen arms."""
    data, row_ids, targets = live_binary_dataset

    # 1. Preprocessing survivors
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    preproc_res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    survivors = preproc_res.survivors[:2] if len(preproc_res.survivors) >= 2 else preproc_res.survivors

    task_spec = TaskSpec(
        task_id="live_shadow_binary_task",
        task_type=TaskType.BINARY,
        target_column="target",
        class_labels=("0", "1"),
        metric=MetricSpec(
            metric_id="roc_auc",
            direction=MetricDirection.MAXIMIZE,
            objective_id="roc_auc",
            reporting_name="ROC AUC",
        ),
    )

    # 2. Connect verified real localhost Ollama Qwen client
    budget = ModelingAgentGenerationBudget(
        per_request_timeout_sec=60.0,
        max_generated_tokens=256,
    )
    gen_config = ModelingAgentGenerationConfig(
        temperature=0.0,
        top_p=1.0,
        seed=42,
        num_predict=256,
        stream=False,
    )
    sel_config = ModelSelectionConfiguration(
        selected_model_name=DEFAULT_DEVELOPMENT_MODEL_NAME,
        expected_model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    )
    client = OllamaQwenClient(
        base_url=DEFAULT_OLLAMA_BASE_URL,
        selection_config=sel_config,
        generation_config=gen_config,
        budget=budget,
    )
    provider = QwenModelingProposalProvider(client=client)

    # 3. Server-owned shadow budget
    shadow_budget = ShadowEvaluationBudget(
        max_proposals_requested=2,
        max_unique_valid_candidates=2,
        max_physical_evaluations=2,
        max_fits=6,
        max_qwen_requests=3,
        max_qwen_correction_rounds=3,
        per_fit_timeout_sec=30.0,
    )

    # 4. Execute matched shadow evaluation
    result = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=task_spec,
        preprocessing_survivors=survivors,
        dataset_fingerprint="ds_live_shadow_001",
        outer_train_fingerprint="train_live_shadow_001",
        shadow_budget=shadow_budget,
        qwen_provider=provider,
        num_inner_folds=2,
    )

    # 5. Assertions on the live result
    assert isinstance(result, ModelingAgentShadowEvaluationResult)
    assert len(result.shadow_evaluation_digest) == 64
    assert len(result.deterministic_evaluations) > 0
    assert len(result.qwen_evaluations) > 0

    # View A asserts
    assert result.deterministic_efficiency.validator_acceptance_rate == 1.0
    assert result.qwen_efficiency.responses_received > 0

    # View B asserts
    det_best = result.deterministic_quality.best_complete_oof_score
    qwen_best = result.qwen_quality.best_complete_oof_score
    if det_best is not None:
        assert math.isfinite(det_best)
    if qwen_best is not None:
        assert math.isfinite(qwen_best)

    # Comparison summary asserts
    delta = result.comparison_summary.directional_best_score_delta
    if delta is not None:
        assert math.isfinite(delta)

    # Ledger asserts
    assert len(result.shadow_ledger.entries) > 0

    # Serialization roundtrip asserts
    json_repr = result.to_json()
    reloaded = ModelingAgentShadowEvaluationResult.from_json(json_repr)
    assert reloaded.shadow_evaluation_digest == result.shadow_evaluation_digest
    assert reloaded.comparison_summary.directional_best_score_delta == result.comparison_summary.directional_best_score_delta
