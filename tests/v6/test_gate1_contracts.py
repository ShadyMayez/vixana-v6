from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    AgentArtifact,
    AgentAvailability,
    AgentExecutionStatus,
    CompletionState,
    EvaluationScope,
    FeatureNode,
    FeatureProgram,
    FeatureValueType,
    FitLineage,
    FittedLearner,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    ProvenanceOrigin,
    TaskSpec,
    TaskType,
    TrialOutcome,
    TrialStatus,
)


def _digest(label: str) -> str:
    return canonical_digest({"label": label})


def test_completion_state_and_agent_availability_are_separate_closed_vocabularies() -> None:
    assert {state.value for state in CompletionState} == {
        "COMPLETED",
        "COMPLETED_DEGRADED",
        "INCOMPLETE_FINALIZATION",
        "CANCELLED",
        "FAILED",
    }
    assert {status.value for status in AgentAvailability} == {
        "DISABLED",
        "AVAILABLE",
        "UNAVAILABLE",
        "FAILED",
    }


def test_task_identity_is_explicit_and_never_inferred_from_target_values() -> None:
    metric = MetricSpec(
        metric_id="log_loss",
        direction=MetricDirection.MINIMIZE,
        objective_id="probabilistic_classification",
        reporting_name="Log loss",
    )
    task = TaskSpec(
        task_id="task_binary",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=metric,
        class_labels=("no", "yes"),
    )

    assert task.task_type is TaskType.BINARY
    assert task.class_labels == ("no", "yes")
    with pytest.raises(ValueError, match="exactly two"):
        TaskSpec(
            task_id="bad",
            task_type=TaskType.BINARY,
            target_column="target",
            metric=metric,
            class_labels=("only",),
        )


def test_prediction_block_preserves_rows_classes_completeness_and_lineage() -> None:
    lineage = FitLineage(_digest("train"), _digest("prep"), _digest("fit"))
    block = PredictionBlock(
        block_id="pred_binary",
        row_ids=("r1", "r2"),
        values=((0.8, 0.2), (0.1, 0.9)),
        class_order=("no", "yes"),
        completeness_mask=(True, False),
        evaluation_scope=EvaluationScope.SEARCH,
        fit_lineage=lineage,
    )

    assert block.is_complete is False
    assert len(block.digest) == 64
    with pytest.raises(ValueError, match="width"):
        PredictionBlock(
            block_id="bad",
            row_ids=("r1",),
            values=((0.5,),),
            class_order=("no", "yes"),
            completeness_mask=(True,),
            evaluation_scope=EvaluationScope.SEARCH,
            fit_lineage=lineage,
        )


def test_non_scored_trial_is_never_coerced_to_a_numeric_score() -> None:
    with pytest.raises(ValueError, match="not numbers"):
        TrialOutcome(
            trial_id="trial_failed",
            learner_id="learner",
            status=TrialStatus.FAILED,
            metric_id="log_loss",
            score=0.0,
            reason_code="FIT_FAILED",
        )


def test_failed_agent_call_cannot_masquerade_as_a_proposal() -> None:
    with pytest.raises(ValueError, match="cannot carry a proposal"):
        AgentArtifact(
            artifact_id="agent_1",
            origin=ProvenanceOrigin.MODEL,
            execution_status=AgentExecutionStatus.FAILED,
            model_id="qwen",
            model_digest=_digest("model"),
            prompt_sha256=_digest("prompt"),
            response_sha256=None,
            attempt_id="attempt_1",
            completion_reason="schema_invalid",
            token_usage=100,
            latency_ms=50,
            proposal_digest=_digest("fake-proposal"),
        )


def test_successful_live_agent_artifact_requires_complete_model_evidence() -> None:
    with pytest.raises(ValueError, match="prompt, response, usage, and latency"):
        AgentArtifact(
            artifact_id="agent_2",
            origin=ProvenanceOrigin.MODEL,
            execution_status=AgentExecutionStatus.SUCCEEDED,
            model_id="qwen",
            model_digest=_digest("model"),
            prompt_sha256=None,
            response_sha256=None,
            attempt_id="attempt_2",
            completion_reason="stop",
            token_usage=None,
            latency_ms=None,
        )


def test_learner_substitution_is_refused_by_the_public_contract() -> None:
    with pytest.raises(ValueError, match="substitution is forbidden"):
        FittedLearner(
            requested_learner_id="tabpfn",
            actual_backend_id="vixana_nn_fallback",
            artifact_digest=_digest("model"),
            execution_scope=EvaluationScope.SEARCH,
        )


def test_feature_program_is_a_typed_forward_only_graph_not_source_code() -> None:
    program = FeatureProgram(
        program_id="feature_program_1",
        grammar_version="vixana-feature-grammar/1.0",
        input_columns=("amount", "duration"),
        nodes=(
            FeatureNode(
                node_id="safe_ratio",
                operator_id="SAFE_RATIO",
                input_refs=("column:amount", "column:duration"),
                output_type=FeatureValueType.NUMERIC,
                parameters=(("zero_division", "missing"),),
            ),
            FeatureNode(
                node_id="ratio_missing",
                operator_id="IS_MISSING",
                input_refs=("node:safe_ratio",),
                output_type=FeatureValueType.BOOLEAN,
            ),
        ),
        output_node_ids=("safe_ratio", "ratio_missing"),
        origin=ProvenanceOrigin.DETERMINISTIC,
    )

    assert len(program.digest) == 64
    assert not hasattr(program, "source_code")

    with pytest.raises(ValueError, match="unknown or forward references"):
        FeatureProgram(
            program_id="bad_forward_ref",
            grammar_version="vixana-feature-grammar/1.0",
            input_columns=("amount",),
            nodes=(
                FeatureNode(
                    node_id="first",
                    operator_id="LOG",
                    input_refs=("node:not_yet_defined",),
                    output_type=FeatureValueType.NUMERIC,
                ),
            ),
            output_node_ids=("first",),
            origin=ProvenanceOrigin.MODEL,
        )


def test_contracts_are_immutable() -> None:
    metric = MetricSpec("rmse", MetricDirection.MINIMIZE, "squared_error", "RMSE")
    with pytest.raises(FrozenInstanceError):
        metric.metric_id = "mae"  # type: ignore[misc]
