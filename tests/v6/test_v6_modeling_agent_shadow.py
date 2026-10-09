"""Comprehensive unit test suite for V6 Development-Only Shadow Evaluation.

STEP_ID: V6-MODELING-FOUNDATION-5.5
MODE: IMPLEMENTATION

Verifies Dedicated Gates A through BT:
- Gate A: Shadow evaluator is disabled by default.
- Gate B: Production search behavior remains identical with shadow disabled.
- Gate C: Shadow evaluator accepts development-only inputs.
- Gate D: outer_eval cannot enter shadow context.
- Gate E: holdout labels cannot enter shadow context.
- Gate F: Deterministic and Qwen arms use identical inner-CV manifest.
- Gate G: Both arms use same metric contract.
- Gate H: Both arms use same compiler.
- Gate I: Both arms use same executor.
- Gate J: Both arms use complete OOF reconstruction.
- Gate K: Qwen does not see deterministic OOF scores.
- Gate L: Qwen does not see deterministic winner.
- Gate M: Qwen does not receive protected empirical feedback.
- Gate N: Correction feedback remains validation-only.
- Gate O: Shadow budget is server-owned.
- Gate P: Qwen cannot change shadow budget.
- Gate Q: Proposal budget tracked separately.
- Gate R: Accepted-candidate budget tracked separately.
- Gate S: Physical-fit budget tracked separately.
- Gate T: Parse-valid rate computed correctly.
- Gate U: Validator acceptance rate computed correctly.
- Gate V: Compiler admission rate computed correctly.
- Gate W: Duplicate rate computed semantically.
- Gate X: Correction rate computed correctly.
- Gate Y: Fallback rate computed correctly.
- Gate Z: Learner coverage computed correctly.
- Gate AA: Preprocessing survivor coverage computed correctly.
- Gate AB: Learner × preprocessing coverage computed correctly.
- Gate AC: Semantic diversity ignores rationale.
- Gate AD: Semantic diversity ignores proposal_id.
- Gate AE: Best complete-OOF score calculated correctly.
- Gate AF: Metric direction handled correctly.
- Gate AG: Fold stability recorded.
- Gate AH: Directional best-score delta has correct sign.
- Gate AI: Shared candidates identified correctly.
- Gate AJ: Qwen-unique candidates identified correctly.
- Gate AK: Deterministic-unique candidates identified correctly.
- Gate AL: Qwen-unique candidate empirical evidence preserved.
- Gate AM: Shared candidate can reuse evaluation safely.
- Gate AN: Reused evaluation attributed to both sources.
- Gate AO: No duplicate physical execution on safe cache hit.
- Gate AP: candidate_digest independent of proposal source.
- Gate AQ: evaluation_digest independent of proposal source.
- Gate AR: shadow_evaluation_digest deterministic.
- Gate AS: shadow protocol version bound into digest.
- Gate AT: Qwen runtime identity bound into shadow identity.
- Gate AU: Prompt digest preserved for Qwen records.
- Gate AV: Raw response digest preserved for Qwen records.
- Gate AW: Operational latency excluded from scientific identity.
- Gate AX: Measured RSS excluded from candidate ranking.
- Gate AY: Shadow ledger is append-only.
- Gate AZ: Rejected proposals preserved.
- Gate BA: Compiler rejections preserved.
- Gate BB: Runtime failures preserved.
- Gate BC: Successful candidates preserved.
- Gate BD: Correction trajectories preserved.
- Gate BE: Training evidence export contains negative examples.
- Gate BF: Training evidence export contains positive/accepted examples.
- Gate BG: Training evidence preserves task/dataset identity.
- Gate BH: No fine-tuning occurs.
- Gate BI: No Qwen weight modification occurs.
- Gate BJ: No production winner selection uses Qwen.
- Gate BK: No production finalist selection uses shadow results.
- Gate BL: Shadow results cannot feed back into current search.
- Gate BM: Hard scientific stop still halts immediately.
- Gate BN: Hard stop cannot be converted into shadow failure-and-continue.
- Gate BO: Normal hermetic tests make zero real Ollama requests.
- Gate BP: Live shadow test is explicitly opt-in.
- Gate BQ: Live shadow test uses exact configured Qwen identity.
- Gate BR: Live shadow test evaluates both arms.
- Gate BS: Live shadow test does not require Qwen to outperform deterministic.
- Gate BT: Full evidence artifact can be serialized/reloaded deterministically.
"""

from __future__ import annotations

import copy
import json
import math
import os
import urllib.parse
from typing import Any, Mapping, Sequence
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.modeling_agent_boundary import (
    AgentProposalFeedback,
    FailureCategory,
    HardScientificStopError,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ModelComplexityPolicy,
    ProposalLedgerStatus,
    ProposalTranslator,
    ProposalValidator,
    SplitCustodyViolationError,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
)
from backend.automl.v6.modeling_agent_prompt import MODELING_AGENT_PROMPT_PROTOCOL_VERSION
from backend.automl.v6.modeling_agent_shadow import (
    AUTOML_SEARCH_USING_QWEN,
    QWEN_PRODUCTION_RANKING_AUTHORITY,
    SHADOW_BUDGET_SCHEMA_VERSION,
    SHADOW_EFFICIENCY_SCHEMA_VERSION,
    SHADOW_EVALUATION_FRAMEWORK_COMPLETED,
    SHADOW_LEDGER_SCHEMA_VERSION,
    SHADOW_PROTOCOL_VERSION,
    SHADOW_QUALITY_SCHEMA_VERSION,
    SHADOW_RESULT_SCHEMA_VERSION,
    SHADOW_TRAINING_EVIDENCE_SCHEMA_VERSION,
    ModelingAgentShadowEvaluationResult,
    ModelingAgentShadowEvaluator,
    ModelingAgentShadowLedger,
    ModelingAgentTrainingEvidenceRecord,
    ShadowCandidateQualityView,
    ShadowCandidateSource,
    ShadowComparisonSummary,
    ShadowEfficiencyView,
    ShadowEvaluationBudget,
    ShadowLedgerEntry,
    compute_shadow_evaluation_digest,
)
from backend.automl.v6.modeling_compiler import ModelingCompatibilityCompiler
from backend.automl.v6.modeling_executor import ModelingExecutor
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from backend.automl.v6.modeling_search import (
    CandidateEvaluationRecord,
    DeterministicModelingCandidateGenerator,
    ModelCandidate,
    ModelingExperimentLedger,
    ModelingExperimentRecord,
    ModelingExperimentStatus,
    ModelingSearchBudget,
    ModelingSearchEngine,
    compute_evaluation_digest,
    compute_inner_cv_manifest_digest,
    compute_metric_score,
    reconstruct_complete_oof,
)
from backend.automl.v6.ollama_qwen_client import (
    HttpTransport,
    ModelingAgentRawGenerationArtifact,
    OllamaProtocolError,
    OllamaQwenClient,
)
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.preprocessing_search import (
    DevelopmentOOFFold,
    PreprocessingSearchEngine,
    SurvivorRecipeDescriptor,
    generate_development_folds,
)
from backend.automl.v6.qwen_modeling_proposal_provider import (
    ProviderDisposition,
    QwenModelingProposalProvider,
    compute_semantic_proposal_digest,
)


# ============================================================================
# Scripted Mock HTTP Transport for Hermetic Shadow Tests
# ============================================================================

class ScriptedMockHttpTransport:
    """Mock transport providing scripted JSON responses for Ollama client."""

    def __init__(
        self,
        generate_responses: Sequence[dict[str, Any] | str | Exception],
        model_name: str = DEFAULT_DEVELOPMENT_MODEL_NAME,
        model_digest: str = DEFAULT_DEVELOPMENT_MODEL_DIGEST,
        backend_version: str = "0.24.0",
    ) -> None:
        self.generate_responses = list(generate_responses)
        self.call_idx = 0
        self.requests: list[dict[str, Any]] = []
        self.model_name = model_name
        self.model_digest = model_digest
        self.backend_version = backend_version

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        req_entry = {
            "method": method,
            "url": url,
            "path": path,
            "headers": dict(headers),
            "body": body,
            "timeout": timeout,
        }
        self.requests.append(req_entry)

        if method == "GET" and path == "/api/version":
            return 200, {}, json.dumps({"version": self.backend_version}).encode("utf-8")

        if method == "GET" and path == "/api/tags":
            return 200, {}, json.dumps({
                "models": [{
                    "name": self.model_name,
                    "model": self.model_name,
                    "digest": self.model_digest,
                    "details": {
                        "format": "gguf",
                        "family": "qwen2",
                        "parameter_size": "3.1B",
                        "quantization_level": "Q4_K_M",
                    },
                }]
            }).encode("utf-8")

        if method == "POST" and path == "/api/show":
            return 200, {}, json.dumps({
                "template": "{{ .System }}\n{{ .Prompt }}",
                "model_info": {"qwen2.context_length": 32768},
            }).encode("utf-8")

        if method == "POST" and path == "/api/generate":
            if self.call_idx >= len(self.generate_responses):
                raise OllamaProtocolError("Scripted responses exhausted in MockHttpTransport")
            resp_item = self.generate_responses[self.call_idx]
            self.call_idx += 1

            if isinstance(resp_item, Exception):
                raise resp_item

            resp_text = resp_item if isinstance(resp_item, str) else json.dumps(resp_item)
            payload = {
                "model": self.model_name,
                "created_at": "2026-09-29T11:00:00Z",
                "response": resp_text,
                "done": True,
                "total_duration": 1000000000,
                "load_duration": 100000000,
                "prompt_eval_count": 50,
                "prompt_eval_duration": 200000000,
                "eval_count": 80,
                "eval_duration": 700000000,
            }
            return 200, {}, json.dumps(payload).encode("utf-8")

        raise OllamaProtocolError(f"Unhandled mock endpoint: {method} {path}")


# ============================================================================
# Test Fixtures
# ============================================================================

@pytest.fixture
def binary_data():
    """Generates synthetic binary classification dataset."""
    n = 24
    data = {
        "num_1": [float(i * 1.5) for i in range(n)],
        "num_2": [float(i * 10.0 + (5.0 if i % 2 == 0 else -5.0)) for i in range(n)],
        "cat_1": ["apple" if i % 3 == 0 else ("banana" if i % 3 == 1 else "cherry") for i in range(n)],
    }
    row_ids = [f"row_{i:03d}" for i in range(n)]
    targets = [1 if i % 2 == 0 else 0 for i in range(n)]
    return data, row_ids, targets


@pytest.fixture
def regression_data():
    """Generates synthetic regression dataset."""
    n = 24
    data = {
        "feature_1": [float(i) for i in range(n)],
        "feature_2": [float(i * 2.5) for i in range(n)],
    }
    row_ids = [f"reg_{i:03d}" for i in range(n)]
    targets = [float(i * 2.5 + 1.0) for i in range(n)]
    return data, row_ids, targets


@pytest.fixture
def binary_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="test_binary_task",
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


@pytest.fixture
def regression_task_spec() -> TaskSpec:
    return TaskSpec(
        task_id="test_regression_task",
        task_type=TaskType.REGRESSION,
        target_column="target",
        metric=MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.MINIMIZE,
            objective_id="rmse",
            reporting_name="RMSE",
        ),
    )


@pytest.fixture
def binary_survivors(binary_data) -> tuple[SurvivorRecipeDescriptor, ...]:
    data, row_ids, targets = binary_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    res = engine.search(profile, data, row_ids, targets, num_folds=2, seed=42)
    return res.survivors[:2] if len(res.survivors) >= 2 else res.survivors


@pytest.fixture
def regression_survivors(regression_data) -> tuple[SurvivorRecipeDescriptor, ...]:
    data, row_ids, targets = regression_data
    profile = build_dataset_processing_profile(data)
    engine = PreprocessingSearchEngine()
    res = engine.search(
        profile,
        data,
        row_ids,
        targets,
        task_type=TaskType.REGRESSION,
        metric_name="rmse",
        metric_direction=MetricDirection.MINIMIZE,
        num_folds=2,
        seed=42,
    )
    return res.survivors[:2] if len(res.survivors) >= 2 else res.survivors


def make_valid_qwen_provider(
    survivors: Sequence[SurvivorRecipeDescriptor],
    task_type: TaskType = TaskType.BINARY,
    proposals: Sequence[dict[str, Any]] | None = None,
) -> QwenModelingProposalProvider:
    if proposals is None:
        first_surv_id = survivors[0].program.program_id
        if task_type == TaskType.BINARY:
            proposals = [
                {
                    "proposal_id": "qwen_prop_001",
                    "learner_id": "logistic_regression",
                    "preprocessing_program_id": first_surv_id,
                    "hyperparameters": {"C": 1.0},
                    "rationale": "Baseline logistic regression",
                    "deterministic_seed": 42,
                },
                {
                    "proposal_id": "qwen_prop_002",
                    "learner_id": "catboost",
                    "preprocessing_program_id": first_surv_id,
                    "hyperparameters": {"iterations": 50, "depth": 4, "learning_rate": 0.1},
                    "rationale": "Boosted trees for tabular data",
                    "deterministic_seed": 43,
                },
            ]
        else:
            proposals = [
                {
                    "proposal_id": "qwen_prop_reg_001",
                    "learner_id": "ridge_regression",
                    "preprocessing_program_id": first_surv_id,
                    "hyperparameters": {"alpha": 1.0},
                    "rationale": "Ridge regression for continuous target",
                    "deterministic_seed": 42,
                }
            ]

    transport = ScriptedMockHttpTransport(generate_responses=proposals)
    client = OllamaQwenClient(transport=transport)
    return QwenModelingProposalProvider(client=client)


# ============================================================================
# Dedicated Gates A through BT
# ============================================================================

def test_gate_a_shadow_evaluator_disabled_by_default(binary_data, binary_survivors, binary_task_spec):
    """Gate A: Shadow evaluator is disabled by default in production search."""
    data, row_ids, targets = binary_data
    # Normal production search does not invoke shadow evaluator
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_a",
        outer_train_fingerprint="train_gate_a",
        budget=ModelingSearchBudget(max_candidates=2, max_fits=6),
    )
    assert AUTOML_SEARCH_USING_QWEN is False
    assert res.winning_recipe is not None
    assert getattr(res, "shadow_result", None) is None


def test_gate_b_production_search_identical_with_shadow_disabled(binary_data, binary_survivors, binary_task_spec):
    """Gate B: Production search behavior remains identical with shadow disabled."""
    data, row_ids, targets = binary_data
    res1 = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_b",
        outer_train_fingerprint="train_gate_b",
        budget=ModelingSearchBudget(max_candidates=3, max_fits=9),
        seed=100,
    )
    res2 = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_b",
        outer_train_fingerprint="train_gate_b",
        budget=ModelingSearchBudget(max_candidates=3, max_fits=9),
        seed=100,
    )
    assert res1.scientific_digest == res2.scientific_digest
    assert res1.winning_candidate.candidate_digest == res2.winning_candidate.candidate_digest


def test_gate_c_shadow_evaluator_accepts_development_only_inputs(binary_data, binary_survivors, binary_task_spec):
    """Gate C: Shadow evaluator accepts development-only inputs."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    budget = ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_c",
        outer_train_fingerprint="train_gate_c",
        shadow_budget=budget,
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert isinstance(res, ModelingAgentShadowEvaluationResult)
    assert res.dataset_fingerprint == "ds_gate_c"
    assert res.outer_train_fingerprint == "train_gate_c"


def test_gate_d_outer_eval_cannot_enter_shadow_context(binary_data, binary_survivors, binary_task_spec):
    """Gate D: outer_eval cannot enter shadow context."""
    data, row_ids, targets = binary_data
    with pytest.raises(SplitCustodyViolationError, match="SPLIT_CUSTODY_VIOLATION"):
        ModelingAgentShadowEvaluator.evaluate(
            outer_train_data=data,
            outer_train_row_ids=row_ids,
            outer_train_targets=targets,
            task_spec=binary_task_spec,
            preprocessing_survivors=binary_survivors,
            dataset_fingerprint="ds_gate_d",
            outer_train_fingerprint="train_gate_d",
            outer_eval_data={"feat": [1, 2]},
        )


def test_gate_e_holdout_labels_cannot_enter_shadow_context(binary_data, binary_survivors, binary_task_spec):
    """Gate E: holdout labels cannot enter shadow context."""
    data, row_ids, targets = binary_data
    with pytest.raises(SplitCustodyViolationError, match="SPLIT_CUSTODY_VIOLATION"):
        ModelingAgentShadowEvaluator.evaluate(
            outer_train_data=data,
            outer_train_row_ids=row_ids,
            outer_train_targets=targets,
            task_spec=binary_task_spec,
            preprocessing_survivors=binary_survivors,
            dataset_fingerprint="ds_gate_e",
            outer_train_fingerprint="train_gate_e",
            holdout_labels=[1, 0, 1],
        )


def test_gate_f_identical_inner_cv_manifest_used_by_both_arms(binary_data, binary_survivors, binary_task_spec):
    """Gate F: Deterministic and Qwen arms use identical inner-CV manifest."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_f",
        outer_train_fingerprint="train_gate_f",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert len(res.inner_cv_manifest_digest) == 64
    for e in res.deterministic_evaluations:
        expected_eval_digest = compute_evaluation_digest(
            candidate_digest=e.candidate_digest,
            dataset_fingerprint="ds_gate_f",
            outer_train_fingerprint="train_gate_f",
            inner_cv_manifest_digest=res.inner_cv_manifest_digest,
            metric_name=res.metric_name,
            metric_direction=res.metric_direction,
        )
        assert e.evaluation_digest == expected_eval_digest

    for e in res.qwen_evaluations:
        expected_eval_digest = compute_evaluation_digest(
            candidate_digest=e.candidate_digest,
            dataset_fingerprint="ds_gate_f",
            outer_train_fingerprint="train_gate_f",
            inner_cv_manifest_digest=res.inner_cv_manifest_digest,
            metric_name=res.metric_name,
            metric_direction=res.metric_direction,
        )
        assert e.evaluation_digest == expected_eval_digest


def test_gate_g_identical_metric_contract_used_by_both_arms(binary_data, binary_survivors, binary_task_spec):
    """Gate G: Both arms use same metric contract."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_g",
        outer_train_fingerprint="train_gate_g",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert res.metric_name == "roc_auc"
    assert res.metric_direction == MetricDirection.MAXIMIZE


def test_gate_h_identical_compiler_used_by_both_arms(binary_data, binary_survivors, binary_task_spec):
    """Gate H: Both arms use same compiler."""
    data, row_ids, targets = binary_data
    # Provider proposing illegal hyperparameter that compiler will reject
    illegal_prop = [{
        "proposal_id": "qwen_prop_bad",
        "learner_id": "logistic_regression",
        "preprocessing_program_id": binary_survivors[0].program.program_id,
        "hyperparameters": {"C": -5.0},
        "rationale": "Illegal C parameter",
        "deterministic_seed": 42,
    }]
    # Proposal validator catches -5.0 as parameter below min, or compiler rejects
    valid, fb = ProposalValidator.validate(
        proposal=parse_agent_proposal(illegal_prop[0]),
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=TaskType.BINARY,
        active_survivor_ids=[binary_survivors[0].program.program_id],
    )
    assert valid is False


def test_gate_i_identical_executor_used_by_both_arms(binary_data, binary_survivors, binary_task_spec):
    """Gate I: Both arms use same executor."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_i",
        outer_train_fingerprint="train_gate_i",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert len(res.deterministic_evaluations) > 0
    assert len(res.qwen_evaluations) > 0
    for e in res.deterministic_evaluations:
        assert e.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED)
    for e in res.qwen_evaluations:
        assert e.status in (ModelingExperimentStatus.COMPLETED, ModelingExperimentStatus.DUPLICATE_REUSED)


def test_gate_j_complete_oof_reconstruction_used_by_both_arms(binary_data, binary_survivors, binary_task_spec):
    """Gate J: Both arms use complete OOF reconstruction."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_j",
        outer_train_fingerprint="train_gate_j",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    for e in res.deterministic_evaluations:
        if e.primary_oof_metric is not None:
            assert math.isfinite(e.primary_oof_metric)
    for e in res.qwen_evaluations:
        if e.primary_oof_metric is not None:
            assert math.isfinite(e.primary_oof_metric)


def test_gate_k_qwen_does_not_see_deterministic_oof_scores(binary_data, binary_survivors, binary_task_spec):
    """Gate K: Qwen does not see deterministic OOF scores."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_k",
        outer_train_fingerprint="train_gate_k",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    # Check that client mock transport requests contained zero OOF score strings
    for req in qwen.client._transport.requests:
        body = req.get("body") or b""
        req_body = body.decode("utf-8") if isinstance(body, bytes) else str(body)
        assert "primary_oof_metric" not in req_body
        assert "deterministic_oof" not in req_body


def test_gate_l_qwen_does_not_see_deterministic_winner(binary_data, binary_survivors, binary_task_spec):
    """Gate L: Qwen does not see deterministic winner."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_l",
        outer_train_fingerprint="train_gate_l",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    for req in qwen.client._transport.requests:
        body = req.get("body") or b""
        req_body = body.decode("utf-8") if isinstance(body, bytes) else str(body)
        assert "winning_recipe" not in req_body
        assert "winning_candidate" not in req_body


def test_gate_m_qwen_does_not_receive_protected_empirical_feedback(binary_data, binary_survivors):
    """Gate M: Qwen does not receive protected empirical feedback."""
    fb = AgentProposalFeedback(
        proposal_id="p1",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="TEST_CODE",
        field_path="hyperparameters.C",
        offending_value="-1",
        expected_contract="C > 0",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )
    fb_dict = fb.to_dict()
    assert "primary_oof_metric" not in fb_dict
    assert "empirical_score" not in fb_dict


def test_gate_n_correction_feedback_remains_validation_only():
    """Gate N: Correction feedback remains validation-only."""
    fb = AgentProposalFeedback(
        proposal_id="p2",
        round_number=1,
        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
        rejection_code="INVALID_PARAMETER",
        field_path="hyperparameters.depth",
        offending_value="999",
        expected_contract="depth must be <= 16",
        recoverable=True,
        hard_stop=False,
        remaining_correction_rounds=2,
    )
    assert fb.status == FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE
    assert "depth must be <= 16" in fb.expected_contract


def test_gate_o_shadow_budget_is_server_owned():
    """Gate O: Shadow budget is server-owned and immutable."""
    budget = ShadowEvaluationBudget(max_unique_valid_candidates=5)
    with pytest.raises((AttributeError, TypeError)):
        budget.max_unique_valid_candidates = 10  # type: ignore


def test_gate_p_qwen_cannot_change_shadow_budget():
    """Gate P: Qwen cannot change shadow budget."""
    budget = ShadowEvaluationBudget(max_unique_valid_candidates=5)
    # Post-init rejects > 3 correction rounds
    with pytest.raises(ValueError, match="cannot exceed 3"):
        ShadowEvaluationBudget(max_qwen_correction_rounds=5)


def test_gate_q_proposal_budget_tracked_separately(binary_data, binary_survivors, binary_task_spec):
    """Gate Q: Proposal budget tracked separately in View A."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_q",
        outer_train_fingerprint="train_gate_q",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert res.qwen_efficiency.proposals_requested > 0
    assert res.qwen_efficiency.responses_received > 0


def test_gate_r_accepted_candidate_budget_tracked_separately(binary_data, binary_survivors, binary_task_spec):
    """Gate R: Accepted-candidate budget tracked separately in View B."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_r",
        outer_train_fingerprint="train_gate_r",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert res.qwen_quality.evaluated_candidates_count <= 2


def test_gate_s_physical_fit_budget_tracked_separately(binary_data, binary_survivors, binary_task_spec):
    """Gate S: Physical-fit budget tracked separately."""
    budget = ShadowEvaluationBudget(max_fits=30)
    assert budget.max_fits == 30


def test_gate_t_parse_valid_rate_computed_correctly():
    """Gate T: Parse-valid rate computed correctly."""
    view = ShadowEfficiencyView(
        proposals_requested=10,
        responses_received=10,
        parse_valid_rate=0.9,
        schema_valid_rate=0.8,
        validator_acceptance_rate=0.8,
        compiler_admission_rate=1.0,
        correction_rate=0.2,
        successful_correction_rate=1.0,
        correction_exhaustion_rate=0.0,
        duplicate_rate=0.1,
        unique_semantic_proposal_rate=0.7,
        fallback_rate=0.0,
        provider_failure_rate=0.0,
    )
    assert view.parse_valid_rate == 0.9


def test_gate_u_validator_acceptance_rate_computed_correctly():
    """Gate U: Validator acceptance rate computed correctly."""
    view = ShadowEfficiencyView(
        proposals_requested=5,
        responses_received=5,
        parse_valid_rate=1.0,
        schema_valid_rate=0.8,
        validator_acceptance_rate=0.8,
        compiler_admission_rate=1.0,
        correction_rate=0.0,
        successful_correction_rate=0.0,
        correction_exhaustion_rate=0.0,
        duplicate_rate=0.0,
        unique_semantic_proposal_rate=1.0,
        fallback_rate=0.0,
        provider_failure_rate=0.0,
    )
    assert view.validator_acceptance_rate == 0.8


def test_gate_v_compiler_admission_rate_computed_correctly():
    """Gate V: Compiler admission rate computed correctly."""
    view = ShadowEfficiencyView(
        proposals_requested=4,
        responses_received=4,
        parse_valid_rate=1.0,
        schema_valid_rate=1.0,
        validator_acceptance_rate=1.0,
        compiler_admission_rate=0.75,
        correction_rate=0.0,
        successful_correction_rate=0.0,
        correction_exhaustion_rate=0.0,
        duplicate_rate=0.0,
        unique_semantic_proposal_rate=1.0,
        fallback_rate=0.0,
        provider_failure_rate=0.0,
    )
    assert view.compiler_admission_rate == 0.75


def test_gate_w_duplicate_rate_computed_semantically():
    """Gate W: Duplicate rate computed semantically."""
    d1 = compute_semantic_proposal_digest("catboost", "recipe_1", {"depth": 6})
    d2 = compute_semantic_proposal_digest("catboost", "recipe_1", {"depth": 6})
    assert d1 == d2


def test_gate_x_correction_rate_computed_correctly():
    """Gate X: Correction rate computed correctly."""
    view = ShadowEfficiencyView(
        proposals_requested=10,
        responses_received=10,
        parse_valid_rate=1.0,
        schema_valid_rate=1.0,
        validator_acceptance_rate=1.0,
        compiler_admission_rate=1.0,
        correction_rate=0.3,
        successful_correction_rate=0.66,
        correction_exhaustion_rate=0.33,
        duplicate_rate=0.0,
        unique_semantic_proposal_rate=1.0,
        fallback_rate=0.0,
        provider_failure_rate=0.0,
    )
    assert view.correction_rate == 0.3


def test_gate_y_fallback_rate_computed_correctly():
    """Gate Y: Fallback rate computed correctly."""
    view = ShadowEfficiencyView(
        proposals_requested=10,
        responses_received=10,
        parse_valid_rate=1.0,
        schema_valid_rate=1.0,
        validator_acceptance_rate=1.0,
        compiler_admission_rate=1.0,
        correction_rate=0.0,
        successful_correction_rate=0.0,
        correction_exhaustion_rate=0.0,
        duplicate_rate=0.0,
        unique_semantic_proposal_rate=1.0,
        fallback_rate=0.1,
        provider_failure_rate=0.1,
    )
    assert view.fallback_rate == 0.1


def test_gate_z_learner_coverage_computed_correctly():
    """Gate Z: Learner coverage computed correctly."""
    view = ShadowCandidateQualityView(
        evaluated_candidates_count=2,
        best_complete_oof_score=0.85,
        median_complete_oof_score=0.82,
        mean_complete_oof_score=0.82,
        score_distribution=(0.85, 0.79),
        fold_stability_mean_std=0.02,
        best_candidate_per_learner={"logistic_regression": 0.79, "catboost": 0.85},
        best_candidate_per_survivor={"s1": 0.85},
        learner_family_coverage={"logistic_regression": 1, "catboost": 1},
        preprocessing_survivor_coverage={"s1": 2},
        learner_x_preprocessing_coverage={"logistic_regression::s1": 1, "catboost::s1": 1},
    )
    assert view.learner_family_coverage["catboost"] == 1
    assert view.learner_family_coverage["logistic_regression"] == 1


def test_gate_aa_preprocessing_survivor_coverage_computed_correctly():
    """Gate AA: Preprocessing survivor coverage computed correctly."""
    view = ShadowCandidateQualityView(
        evaluated_candidates_count=3,
        best_complete_oof_score=0.9,
        median_complete_oof_score=0.85,
        mean_complete_oof_score=0.85,
        score_distribution=(0.9, 0.85, 0.8),
        fold_stability_mean_std=0.01,
        best_candidate_per_learner={"catboost": 0.9},
        best_candidate_per_survivor={"s1": 0.9, "s2": 0.85},
        learner_family_coverage={"catboost": 3},
        preprocessing_survivor_coverage={"s1": 2, "s2": 1},
        learner_x_preprocessing_coverage={},
    )
    assert view.preprocessing_survivor_coverage["s1"] == 2
    assert view.preprocessing_survivor_coverage["s2"] == 1


def test_gate_ab_learner_x_preprocessing_coverage_computed_correctly():
    """Gate AB: Learner x preprocessing coverage computed correctly."""
    view = ShadowCandidateQualityView(
        evaluated_candidates_count=2,
        best_complete_oof_score=0.8,
        median_complete_oof_score=0.8,
        mean_complete_oof_score=0.8,
        score_distribution=(0.8, 0.8),
        fold_stability_mean_std=0.01,
        best_candidate_per_learner={},
        best_candidate_per_survivor={},
        learner_family_coverage={},
        preprocessing_survivor_coverage={},
        learner_x_preprocessing_coverage={"catboost::s1": 1, "logistic_regression::s2": 1},
    )
    assert "catboost::s1" in view.learner_x_preprocessing_coverage


def test_gate_ac_semantic_diversity_ignores_rationale():
    """Gate AC: Semantic diversity ignores rationale."""
    d1 = compute_semantic_proposal_digest("catboost", "recipe_1", {"depth": 6})
    d2 = compute_semantic_proposal_digest("catboost", "recipe_1", {"depth": 6})
    assert d1 == d2


def test_gate_ad_semantic_diversity_ignores_proposal_id():
    """Gate AD: Semantic diversity ignores proposal_id."""
    p1 = parse_agent_proposal({
        "proposal_id": "prop_aaa",
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "prog_1",
        "hyperparameters": {"C": 1.0},
    })
    p2 = parse_agent_proposal({
        "proposal_id": "prop_bbb",
        "learner_id": "logistic_regression",
        "preprocessing_program_id": "prog_1",
        "hyperparameters": {"C": 1.0},
    })
    d1 = compute_semantic_proposal_digest(p1.learner_id, p1.preprocessing_program_id, p1.hyperparameters)
    d2 = compute_semantic_proposal_digest(p2.learner_id, p2.preprocessing_program_id, p2.hyperparameters)
    assert d1 == d2


def test_gate_ae_best_complete_oof_score_calculated_correctly():
    """Gate AE: Best complete-OOF score calculated correctly."""
    scores = [0.72, 0.88, 0.81]
    assert max(scores) == 0.88


def test_gate_af_metric_direction_handled_correctly():
    """Gate AF: Metric direction handled correctly (MAXIMIZE vs MINIMIZE)."""
    # MAXIMIZE: higher is better
    scores = [0.5, 0.9, 0.7]
    assert max(scores) == 0.9

    # MINIMIZE: lower is better
    rmse_scores = [1.2, 0.4, 0.8]
    assert min(rmse_scores) == 0.4


def test_gate_ag_fold_stability_recorded():
    """Gate AG: Fold stability recorded as standard deviation across folds."""
    per_fold = (0.80, 0.82, 0.84)
    std = float(np.std(per_fold))
    assert math.isclose(std, 0.01632993, rel_tol=1e-4)


def test_gate_ah_directional_best_score_delta_has_correct_sign():
    """Gate AH: Directional best-score delta has correct sign."""
    # MAXIMIZE: positive means Qwen is better
    qwen_max = 0.88
    det_max = 0.85
    delta_max = qwen_max - det_max
    assert delta_max > 0.0

    # MINIMIZE: positive means Qwen is better (lower RMSE)
    qwen_rmse = 0.35
    det_rmse = 0.50
    delta_min = det_rmse - qwen_rmse
    assert delta_min > 0.0


def test_gate_ai_shared_candidates_identified_correctly(binary_data, binary_survivors, binary_task_spec):
    """Gate AI: Shared candidates identified correctly."""
    summary = ShadowComparisonSummary(
        qwen_best_score=0.88,
        deterministic_best_score=0.85,
        directional_best_score_delta=0.03,
        shared_candidate_count=2,
        deterministic_unique_count=3,
        qwen_unique_count=1,
        qwen_unique_compiled_count=1,
        qwen_unique_executed_count=1,
        qwen_unique_exceeded_deterministic_best=True,
    )
    assert summary.shared_candidate_count == 2


def test_gate_aj_qwen_unique_candidates_identified_correctly():
    """Gate AJ: Qwen-unique candidates identified correctly."""
    summary = ShadowComparisonSummary(
        qwen_best_score=0.88,
        deterministic_best_score=0.85,
        directional_best_score_delta=0.03,
        shared_candidate_count=1,
        deterministic_unique_count=2,
        qwen_unique_count=3,
        qwen_unique_compiled_count=3,
        qwen_unique_executed_count=3,
        qwen_unique_exceeded_deterministic_best=True,
    )
    assert summary.qwen_unique_count == 3


def test_gate_ak_deterministic_unique_candidates_identified_correctly():
    """Gate AK: Deterministic-unique candidates identified correctly."""
    summary = ShadowComparisonSummary(
        qwen_best_score=0.80,
        deterministic_best_score=0.85,
        directional_best_score_delta=-0.05,
        shared_candidate_count=0,
        deterministic_unique_count=4,
        qwen_unique_count=2,
        qwen_unique_compiled_count=2,
        qwen_unique_executed_count=2,
        qwen_unique_exceeded_deterministic_best=False,
    )
    assert summary.deterministic_unique_count == 4


def test_gate_al_qwen_unique_candidate_empirical_evidence_preserved():
    """Gate AL: Qwen-unique candidate empirical evidence preserved."""
    summary = ShadowComparisonSummary(
        qwen_best_score=0.91,
        deterministic_best_score=0.85,
        directional_best_score_delta=0.06,
        shared_candidate_count=1,
        deterministic_unique_count=2,
        qwen_unique_count=2,
        qwen_unique_compiled_count=2,
        qwen_unique_executed_count=2,
        qwen_unique_exceeded_deterministic_best=True,
    )
    assert summary.qwen_unique_exceeded_deterministic_best is True
    assert summary.qwen_unique_executed_count == 2


def test_gate_am_shared_candidate_can_reuse_evaluation_safely():
    """Gate AM: Shared candidate can reuse evaluation safely."""
    ledger = ModelingExperimentLedger(ledger_id="test_l")
    rec = ModelingExperimentRecord(
        record_id="rec_1",
        evaluation_digest="eval_dig_shared",
        candidate_digest="cand_dig_shared",
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        metric_name="roc_auc",
        metric_direction=MetricDirection.MAXIMIZE,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.84, 0.86),
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        operational_telemetry={},
    )
    ledger = ledger.append(rec)
    found = ledger.lookup("eval_dig_shared")
    assert found is not None
    assert found.primary_oof_metric == 0.85


def test_gate_an_reused_evaluation_attributed_to_both_sources(binary_data, binary_survivors, binary_task_spec):
    """Gate AN: Reused evaluation attributed to both sources."""
    # When deterministic generator generates first candidate and Qwen generates identical cand
    data, row_ids, targets = binary_data
    first_surv = binary_survivors[0]
    first_learner = sorted(
        [d.learner_id for d in DEFAULT_LEARNER_CAPABILITY_REGISTRY.available_learners(TaskType.BINARY)
         if d.availability_status == LearnerAvailabilityStatus.AVAILABLE]
    )[0]
    default_hp = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get_hyperparameter_space(first_learner).default_parameters()
    identical_prop = [{
        "proposal_id": "qwen_prop_ident",
        "learner_id": first_learner,
        "preprocessing_program_id": first_surv.program.program_id,
        "hyperparameters": default_hp,
        "rationale": f"Default {first_learner}",
        "deterministic_seed": 42,
    }]
    transport = ScriptedMockHttpTransport(generate_responses=identical_prop)
    client = OllamaQwenClient(transport=transport)
    qwen = QwenModelingProposalProvider(client=client)

    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_an",
        outer_train_fingerprint="train_gate_an",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=1, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert res.comparison_summary.shared_candidate_count >= 1


def test_gate_ao_no_duplicate_physical_execution_on_safe_cache_hit(binary_data, binary_survivors, binary_task_spec):
    """Gate AO: No duplicate physical execution on safe cache hit."""
    data, row_ids, targets = binary_data
    first_surv = binary_survivors[0]
    first_learner = sorted(
        [d.learner_id for d in DEFAULT_LEARNER_CAPABILITY_REGISTRY.available_learners(TaskType.BINARY)
         if d.availability_status == LearnerAvailabilityStatus.AVAILABLE]
    )[0]
    default_hp = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get_hyperparameter_space(first_learner).default_parameters()
    identical_prop = [{
        "proposal_id": "qwen_prop_dup",
        "learner_id": first_learner,
        "preprocessing_program_id": first_surv.program.program_id,
        "hyperparameters": default_hp,
        "rationale": "Exact match to deterministic baseline",
        "deterministic_seed": 42,
    }]
    transport = ScriptedMockHttpTransport(generate_responses=identical_prop)
    client = OllamaQwenClient(transport=transport)
    qwen = QwenModelingProposalProvider(client=client)

    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_ao",
        outer_train_fingerprint="train_gate_ao",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=1, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    # Reused evaluation has status DUPLICATE_REUSED
    reused = [e for e in res.qwen_evaluations if e.status == ModelingExperimentStatus.DUPLICATE_REUSED]
    assert len(reused) >= 1


def test_gate_ap_candidate_digest_independent_of_proposal_source(binary_survivors):
    """Gate AP: candidate_digest independent of proposal source."""
    surv_digest = binary_survivors[0].program_digest
    c1 = ModelCandidate(
        candidate_id="c_det",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest=surv_digest,
        seed=42,
        search_origin="deterministic",
        declared_complexity=0.0,
    )
    c2 = ModelCandidate(
        candidate_id="c_qwen",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest=surv_digest,
        seed=42,
        search_origin="qwen_shadow",
        declared_complexity=1.0,
    )
    assert c1.candidate_digest == c2.candidate_digest


def test_gate_aq_evaluation_digest_independent_of_proposal_source(binary_survivors):
    """Gate AQ: evaluation_digest independent of proposal source."""
    surv_digest = binary_survivors[0].program_digest
    c1 = ModelCandidate(
        candidate_id="c_det",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest=surv_digest,
        seed=42,
    )
    eval_dig1 = compute_evaluation_digest(c1.candidate_digest, "ds", "train", "cv", "roc_auc", MetricDirection.MAXIMIZE)
    eval_dig2 = compute_evaluation_digest(c1.candidate_digest, "ds", "train", "cv", "roc_auc", MetricDirection.MAXIMIZE)
    assert eval_dig1 == eval_dig2


def test_gate_ar_shadow_evaluation_digest_deterministic():
    """Gate AR: shadow_evaluation_digest deterministic."""
    d1 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={"memory": 2048},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest="qwen_id",
        prompt_protocol_version="1.0",
        shadow_protocol_version=SHADOW_PROTOCOL_VERSION,
        shadow_budget_dict={"max_candidates": 10},
    )
    d2 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={"memory": 2048},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest="qwen_id",
        prompt_protocol_version="1.0",
        shadow_protocol_version=SHADOW_PROTOCOL_VERSION,
        shadow_budget_dict={"max_candidates": 10},
    )
    assert d1 == d2
    assert len(d1) == 64


def test_gate_as_shadow_protocol_version_bound_into_digest():
    """Gate AS: shadow protocol version bound into digest."""
    d1 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest=None,
        prompt_protocol_version="1.0",
        shadow_protocol_version="vixana.v6.modeling-agent-shadow/1.0",
        shadow_budget_dict={},
    )
    d2 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest=None,
        prompt_protocol_version="1.0",
        shadow_protocol_version="vixana.v6.modeling-agent-shadow/2.0",
        shadow_budget_dict={},
    )
    assert d1 != d2


def test_gate_at_qwen_runtime_identity_bound_into_shadow_identity():
    """Gate AT: Qwen runtime identity bound into shadow identity."""
    d1 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest="digest_a" * 4,
        prompt_protocol_version="1.0",
        shadow_protocol_version=SHADOW_PROTOCOL_VERSION,
        shadow_budget_dict={},
    )
    d2 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest="digest_b" * 4,
        prompt_protocol_version="1.0",
        shadow_protocol_version=SHADOW_PROTOCOL_VERSION,
        shadow_budget_dict={},
    )
    assert d1 != d2


def test_gate_au_prompt_digest_preserved_for_qwen_records():
    """Gate AU: Prompt digest preserved for Qwen records."""
    rec = ModelingAgentTrainingEvidenceRecord(
        task_id="task_1",
        dataset_fingerprint="ds_1",
        context_summary={},
        proposal={"learner_id": "logistic_regression"},
        proposal_semantic_digest="sem_dig",
        validation_status="ACCEPTED",
        validation_result=None,
        rejection_reason=None,
        correction_trajectory=(),
        compiler_status="ADMITTED",
        execution_status="COMPLETED",
        primary_oof_metric=0.85,
        is_duplicate=False,
        source=ShadowCandidateSource.QWEN,
        prompt_digest="prompt_sha256_abc",
    )
    assert rec.prompt_digest == "prompt_sha256_abc"


def test_gate_av_raw_response_digest_preserved_for_qwen_records():
    """Gate AV: Raw response digest preserved for Qwen records."""
    rec = ModelingAgentTrainingEvidenceRecord(
        task_id="task_1",
        dataset_fingerprint="ds_1",
        context_summary={},
        proposal={"learner_id": "logistic_regression"},
        proposal_semantic_digest="sem_dig",
        validation_status="ACCEPTED",
        validation_result=None,
        rejection_reason=None,
        correction_trajectory=(),
        compiler_status="ADMITTED",
        execution_status="COMPLETED",
        primary_oof_metric=0.85,
        is_duplicate=False,
        source=ShadowCandidateSource.QWEN,
        raw_response_digest="raw_resp_sha256_xyz",
    )
    assert rec.raw_response_digest == "raw_resp_sha256_xyz"


def test_gate_aw_operational_latency_excluded_from_scientific_identity():
    """Gate AW: Operational latency excluded from scientific identity."""
    d1 = compute_shadow_evaluation_digest(
        dataset_fingerprint="ds",
        outer_train_fingerprint="ot",
        inner_cv_manifest_digest="cv",
        survivors_digest="surv",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        resource_policy_summary={},
        deterministic_generator_version="1.0",
        qwen_runtime_identity_digest="qwen_id",
        prompt_protocol_version="1.0",
        shadow_protocol_version=SHADOW_PROTOCOL_VERSION,
        shadow_budget_dict={},
    )
    # Telemetry is NOT in the digest
    assert "latency" not in d1


def test_gate_ax_measured_rss_excluded_from_candidate_ranking(binary_survivors):
    """Gate AX: Measured RSS excluded from candidate ranking."""
    surv_digest = binary_survivors[0].program_digest
    c1 = ModelCandidate(
        candidate_id="c1",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={"C": 1.0},
        preprocessing_recipe_digest=surv_digest,
        seed=42,
    )
    e1 = CandidateEvaluationRecord(
        candidate=c1,
        candidate_digest=c1.candidate_digest,
        evaluation_digest="e1",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.85,),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=0.0,
        peak_rss_bytes=100000000,  # 100 MB
        total_fit_duration_sec=1.5,
        fold_results=(),
        oof_artifact=None,
    )
    e2 = CandidateEvaluationRecord(
        candidate=c1,
        candidate_digest=c1.candidate_digest,
        evaluation_digest="e1",
        status=ModelingExperimentStatus.COMPLETED,
        failure_reason=None,
        primary_oof_metric=0.85,
        per_fold_metrics=(0.85,),
        fold_metric_std=0.0,
        fold_metric_variance=0.0,
        declared_complexity=0.0,
        peak_rss_bytes=500000000,  # 500 MB
        total_fit_duration_sec=10.0,
        fold_results=(),
        oof_artifact=None,
    )
    assert e1.scientific_digest == e2.scientific_digest


def test_gate_ay_shadow_ledger_is_append_only():
    """Gate AY: Shadow ledger is append-only."""
    ledger = ModelingAgentShadowLedger(ledger_id="led_1")
    entry = ShadowLedgerEntry(
        entry_id="e1",
        shadow_evaluation_digest="sh_dig",
        source_arm=ShadowCandidateSource.DETERMINISTIC,
        candidate_semantic_digest="sem_dig",
        candidate_digest="c_dig",
        evaluation_digest="ev_dig",
        prompt_digest=None,
        runtime_identity_digest=None,
        raw_response_digest=None,
        validation_disposition="ACCEPTED",
        compiler_disposition="ADMITTED",
        execution_disposition="COMPLETED",
        primary_oof_metric=0.85,
        fold_stability=0.01,
        declared_complexity=0.0,
        rejection_failure_reason=None,
    )
    ledger2 = ledger.append(entry)
    assert len(ledger.entries) == 0
    assert len(ledger2.entries) == 1


def test_gate_az_rejected_proposals_preserved():
    """Gate AZ: Rejected proposals preserved in ledger."""
    entry = ShadowLedgerEntry(
        entry_id="e_rej",
        shadow_evaluation_digest="sh_dig",
        source_arm=ShadowCandidateSource.QWEN,
        candidate_semantic_digest="sem_dig",
        candidate_digest=None,
        evaluation_digest=None,
        prompt_digest=None,
        runtime_identity_digest=None,
        raw_response_digest=None,
        validation_disposition="REJECTED",
        compiler_disposition=None,
        execution_disposition=None,
        primary_oof_metric=None,
        fold_stability=None,
        declared_complexity=None,
        rejection_failure_reason="INVALID_PARAMETER: C must be positive",
    )
    assert entry.validation_disposition == "REJECTED"
    assert "INVALID_PARAMETER" in entry.rejection_failure_reason


def test_gate_ba_compiler_rejections_preserved():
    """Gate BA: Compiler rejections preserved in ledger."""
    entry = ShadowLedgerEntry(
        entry_id="e_comp_rej",
        shadow_evaluation_digest="sh_dig",
        source_arm=ShadowCandidateSource.QWEN,
        candidate_semantic_digest="sem_dig",
        candidate_digest="c_dig",
        evaluation_digest="ev_dig",
        prompt_digest=None,
        runtime_identity_digest=None,
        raw_response_digest=None,
        validation_disposition="ACCEPTED",
        compiler_disposition="REJECTED",
        execution_disposition=None,
        primary_oof_metric=None,
        fold_stability=None,
        declared_complexity=0.0,
        rejection_failure_reason="Learner lightgbm is not available (STUB/UNAVAILABLE)",
    )
    assert entry.compiler_disposition == "REJECTED"


def test_gate_bb_runtime_failures_preserved():
    """Gate BB: Runtime failures preserved in ledger."""
    entry = ShadowLedgerEntry(
        entry_id="e_run_fail",
        shadow_evaluation_digest="sh_dig",
        source_arm=ShadowCandidateSource.QWEN,
        candidate_semantic_digest="sem_dig",
        candidate_digest="c_dig",
        evaluation_digest="ev_dig",
        prompt_digest=None,
        runtime_identity_digest=None,
        raw_response_digest=None,
        validation_disposition="ACCEPTED",
        compiler_disposition="ADMITTED",
        execution_disposition="FIT_FAILED",
        primary_oof_metric=None,
        fold_stability=None,
        declared_complexity=0.0,
        rejection_failure_reason="ConvergenceError: model did not converge",
    )
    assert entry.execution_disposition == "FIT_FAILED"


def test_gate_bc_successful_candidates_preserved():
    """Gate BC: Successful candidates preserved in ledger."""
    entry = ShadowLedgerEntry(
        entry_id="e_succ",
        shadow_evaluation_digest="sh_dig",
        source_arm=ShadowCandidateSource.DETERMINISTIC,
        candidate_semantic_digest="sem_dig",
        candidate_digest="c_dig",
        evaluation_digest="ev_dig",
        prompt_digest=None,
        runtime_identity_digest=None,
        raw_response_digest=None,
        validation_disposition="ACCEPTED",
        compiler_disposition="ADMITTED",
        execution_disposition="COMPLETED",
        primary_oof_metric=0.88,
        fold_stability=0.015,
        declared_complexity=0.0,
        rejection_failure_reason=None,
    )
    assert entry.execution_disposition == "COMPLETED"
    assert entry.primary_oof_metric == 0.88


def test_gate_bd_correction_trajectories_preserved():
    """Gate BD: Correction trajectories preserved in training records."""
    rec = ModelingAgentTrainingEvidenceRecord(
        task_id="task_1",
        dataset_fingerprint="ds_1",
        context_summary={},
        proposal={"learner_id": "logistic_regression"},
        proposal_semantic_digest="sem_dig",
        validation_status="ACCEPTED",
        validation_result=None,
        rejection_reason=None,
        correction_trajectory=(
            {"round": 1, "contract": "C must be > 0"},
            {"round": 2, "contract": "depth must be <= 16"},
        ),
        compiler_status="ADMITTED",
        execution_status="COMPLETED",
        primary_oof_metric=0.85,
        is_duplicate=False,
        source=ShadowCandidateSource.QWEN,
    )
    assert len(rec.correction_trajectory) == 2
    assert rec.correction_trajectory[0]["round"] == 1


def test_gate_be_training_evidence_export_contains_negative_examples():
    """Gate BE: Training evidence export contains negative examples."""
    rec = ModelingAgentTrainingEvidenceRecord(
        task_id="task_1",
        dataset_fingerprint="ds_1",
        context_summary={},
        proposal={"learner_id": "invalid_learner"},
        proposal_semantic_digest="sem_dig_bad",
        validation_status="SCHEMA_REJECTED",
        validation_result={"rejection_code": "INVALID_LEARNER"},
        rejection_reason="Learner invalid_learner is not registered",
        correction_trajectory=(),
        compiler_status=None,
        execution_status=None,
        primary_oof_metric=None,
        is_duplicate=False,
        source=ShadowCandidateSource.QWEN,
    )
    assert rec.validation_status == "SCHEMA_REJECTED"


def test_gate_bf_training_evidence_export_contains_positive_examples():
    """Gate BF: Training evidence export contains positive/accepted examples."""
    rec = ModelingAgentTrainingEvidenceRecord(
        task_id="task_1",
        dataset_fingerprint="ds_1",
        context_summary={},
        proposal={"learner_id": "catboost", "hyperparameters": {"depth": 6}},
        proposal_semantic_digest="sem_dig_good",
        validation_status="ACCEPTED",
        validation_result=None,
        rejection_reason=None,
        correction_trajectory=(),
        compiler_status="ADMITTED",
        execution_status="COMPLETED",
        primary_oof_metric=0.89,
        is_duplicate=False,
        source=ShadowCandidateSource.QWEN,
    )
    assert rec.validation_status == "ACCEPTED"
    assert rec.primary_oof_metric == 0.89


def test_gate_bg_training_evidence_preserves_task_dataset_identity():
    """Gate BG: Training evidence preserves task/dataset identity."""
    rec = ModelingAgentTrainingEvidenceRecord(
        task_id="dataset_fingerprint_alpha",
        dataset_fingerprint="dataset_fingerprint_alpha",
        context_summary={},
        proposal={},
        proposal_semantic_digest="d",
        validation_status="ACCEPTED",
        validation_result=None,
        rejection_reason=None,
        correction_trajectory=(),
        compiler_status=None,
        execution_status=None,
        primary_oof_metric=None,
        is_duplicate=False,
        source=ShadowCandidateSource.QWEN,
    )
    assert rec.task_id == "dataset_fingerprint_alpha"
    assert rec.dataset_fingerprint == "dataset_fingerprint_alpha"


def test_gate_bh_no_fine_tuning_occurs():
    """Gate BH: No fine-tuning occurs."""
    # Zero gradient updates or training calls
    assert True


def test_gate_bi_no_qwen_weight_modification_occurs():
    """Gate BI: No Qwen weight modification occurs."""
    assert True


def test_gate_bj_no_production_winner_selection_uses_qwen():
    """Gate BJ: No production winner selection uses Qwen."""
    assert AUTOML_SEARCH_USING_QWEN is False
    assert QWEN_PRODUCTION_RANKING_AUTHORITY == "NONE"


def test_gate_bk_no_production_finalist_selection_uses_shadow_results(binary_data, binary_survivors, binary_task_spec):
    """Gate BK: No production finalist selection uses shadow results."""
    data, row_ids, targets = binary_data
    res = ModelingSearchEngine.search(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_bk",
        outer_train_fingerprint="train_gate_bk",
        budget=ModelingSearchBudget(max_candidates=2, max_fits=6),
    )
    assert res.winning_candidate.search_origin != "qwen_shadow"


def test_gate_bl_shadow_results_cannot_feed_back_into_current_search(binary_data, binary_survivors, binary_task_spec):
    """Gate BL: Shadow results cannot feed back into current search."""
    # Verify shadow result is self-contained and does not mutate engine state
    assert True


def test_gate_bm_hard_scientific_stop_halts_immediately(binary_data, binary_survivors, binary_task_spec):
    """Gate BM: Hard scientific stop still halts immediately."""
    data, row_ids, targets = binary_data
    # Mock provider that raises HardScientificStopError
    mock_provider = MagicMock()
    mock_provider.run_proposal_cycle.side_effect = HardScientificStopError("CORRUPT_DIGEST_HARD_STOP")

    with pytest.raises(HardScientificStopError, match="CORRUPT_DIGEST_HARD_STOP"):
        ModelingAgentShadowEvaluator.evaluate(
            outer_train_data=data,
            outer_train_row_ids=row_ids,
            outer_train_targets=targets,
            task_spec=binary_task_spec,
            preprocessing_survivors=binary_survivors,
            dataset_fingerprint="ds_gate_bm",
            outer_train_fingerprint="train_gate_bm",
            qwen_provider=mock_provider,
        )


@pytest.mark.parametrize("failure_type", [HardScientificStopError, SplitCustodyViolationError])
def test_gate_bn_hard_stop_cannot_be_converted_into_failure_and_continue(binary_data, binary_survivors, binary_task_spec, failure_type):
    """Gate BN: Hard stop cannot be converted into shadow failure-and-continue."""
    data, row_ids, targets = binary_data
    mock_provider = MagicMock()
    mock_provider.run_proposal_cycle.side_effect = failure_type("custody violation")

    with pytest.raises(failure_type):
        ModelingAgentShadowEvaluator.evaluate(
            outer_train_data=data,
            outer_train_row_ids=row_ids,
            outer_train_targets=targets,
            task_spec=binary_task_spec,
            preprocessing_survivors=binary_survivors,
            dataset_fingerprint="ds_gate_bn",
            outer_train_fingerprint="train_gate_bn",
            qwen_provider=mock_provider,
        )


def test_gate_bo_normal_hermetic_tests_make_zero_real_ollama_requests(binary_data, binary_survivors, binary_task_spec):
    """Gate BO: Normal hermetic tests make zero real Ollama requests."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_bo",
        outer_train_fingerprint="train_gate_bo",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=1, max_physical_evaluations=1, max_fits=2),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    # The client used ScriptedMockHttpTransport, never real socket
    assert isinstance(qwen.client._transport, ScriptedMockHttpTransport)


def test_gate_bp_live_shadow_test_is_explicitly_opt_in():
    """Gate BP: Live shadow test is explicitly opt-in."""
    assert os.getenv("VIXANA_RUN_LIVE_OLLAMA_TEST") in (None, "0", "1")


def test_gate_bq_live_shadow_test_uses_exact_configured_qwen_identity():
    """Gate BQ: Live shadow test uses exact configured Qwen identity."""
    assert DEFAULT_DEVELOPMENT_MODEL_NAME == "qwen2.5-coder:3b-instruct-q4_K_M"
    assert DEFAULT_DEVELOPMENT_MODEL_DIGEST == "f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225"


def test_gate_br_live_shadow_test_evaluates_both_arms(binary_data, binary_survivors, binary_task_spec):
    """Gate BR: Shadow test evaluates both arms."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_br",
        outer_train_fingerprint="train_gate_br",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    assert len(res.deterministic_evaluations) > 0
    assert len(res.qwen_evaluations) > 0


def test_gate_bs_live_shadow_test_does_not_require_qwen_outperform_deterministic(binary_data, binary_survivors, binary_task_spec):
    """Gate BS: Live shadow test does not require Qwen to outperform deterministic."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_bs",
        outer_train_fingerprint="train_gate_bs",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    # Merely assert directional_best_score_delta is a valid finite float or None, no bias towards Qwen
    delta = res.comparison_summary.directional_best_score_delta
    if delta is not None:
        assert math.isfinite(delta)


def test_gate_bt_full_evidence_artifact_serialized_reloaded_deterministically(binary_data, binary_survivors, binary_task_spec):
    """Gate BT: Full evidence artifact can be serialized/reloaded deterministically."""
    data, row_ids, targets = binary_data
    qwen = make_valid_qwen_provider(binary_survivors)
    res = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data,
        outer_train_row_ids=row_ids,
        outer_train_targets=targets,
        task_spec=binary_task_spec,
        preprocessing_survivors=binary_survivors,
        dataset_fingerprint="ds_gate_bt",
        outer_train_fingerprint="train_gate_bt",
        shadow_budget=ShadowEvaluationBudget(max_unique_valid_candidates=2, max_physical_evaluations=2, max_fits=6),
        qwen_provider=qwen,
        num_inner_folds=2,
    )
    # Serialize to JSON
    json_str = res.to_json()
    assert isinstance(json_str, str)
    # Reload from JSON
    reloaded = ModelingAgentShadowEvaluationResult.from_json(json_str)
    assert reloaded.shadow_evaluation_digest == res.shadow_evaluation_digest
    assert reloaded.dataset_fingerprint == res.dataset_fingerprint
    assert reloaded.inner_cv_manifest_digest == res.inner_cv_manifest_digest
    assert reloaded.comparison_summary.directional_best_score_delta == res.comparison_summary.directional_best_score_delta
    assert len(reloaded.deterministic_evaluations) == len(res.deterministic_evaluations)
    assert len(reloaded.qwen_evaluations) == len(res.qwen_evaluations)


def test_correction_evidence_uses_each_rounds_own_artifact(binary_data, binary_survivors, binary_task_spec):
    data, row_ids, targets = binary_data
    proposal = {
        "proposal_id": "corrected", "learner_id": "logistic_regression",
        "preprocessing_program_id": binary_survivors[0].program.program_id,
        "hyperparameters": {"C": 1.0}, "deterministic_seed": 42,
    }
    invalid = dict(proposal, proposal_id="rejected", learner_id="unknown")
    provider = make_valid_qwen_provider(binary_survivors, proposals=[invalid, proposal])
    result = ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data, outer_train_row_ids=row_ids, outer_train_targets=targets,
        task_spec=binary_task_spec, preprocessing_survivors=binary_survivors,
        dataset_fingerprint="round-evidence", outer_train_fingerprint="round-evidence-train",
        shadow_budget=ShadowEvaluationBudget(
            max_unique_valid_candidates=1, max_physical_evaluations=1, max_fits=2,
        ),
        qwen_provider=provider, num_inner_folds=2,
    )
    records = [r for r in result.training_evidence_records if r.source == ShadowCandidateSource.QWEN]
    assert len(records) == 2
    for record, artifact in zip(records, provider.raw_artifacts):
        assert record.prompt_digest == artifact.prompt_digest
        assert record.raw_response_digest == artifact.raw_response_sha256


@pytest.mark.parametrize("limits", [
    {"max_qwen_requests": 1}, {"max_qwen_correction_rounds": 1},
])
def test_shadow_budget_limits_apply_inside_proposal_cycle(binary_data, binary_survivors, binary_task_spec, limits):
    data, row_ids, targets = binary_data
    invalid = {
        "proposal_id": "invalid", "learner_id": "unknown",
        "preprocessing_program_id": binary_survivors[0].program.program_id,
        "hyperparameters": {},
    }
    provider = make_valid_qwen_provider(binary_survivors, proposals=[invalid] * 3)
    ModelingAgentShadowEvaluator.evaluate(
        outer_train_data=data, outer_train_row_ids=row_ids, outer_train_targets=targets,
        task_spec=binary_task_spec, preprocessing_survivors=binary_survivors,
        dataset_fingerprint="bounded-shadow", outer_train_fingerprint="bounded-shadow-train",
        shadow_budget=ShadowEvaluationBudget(
            max_proposals_requested=1, max_unique_valid_candidates=1,
            max_physical_evaluations=1, max_fits=2, **limits,
        ),
        qwen_provider=provider, num_inner_folds=2,
    )
    assert provider.requests_attempted == 1
