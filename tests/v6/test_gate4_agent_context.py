from __future__ import annotations

import pytest

from backend.automl.v6.agent_context import (
    AgentContextAuthority,
    ColumnSummarySource,
    PriorProposalFeedback,
    SearchDiagnosticSource,
)
from backend.automl.v6.contracts import FeatureValueType
from backend.automl.v6.gate4_policies import AgentContextPolicy
from tests.v6.gate2_fixtures import binary_task
from tests.v6.gate4_fixtures import digest, feature_schema


def sources():
    schema = feature_schema()
    return tuple(
        ColumnSummarySource(
            column_id=column.column_id,
            source_artifact_digest=digest(f"source-{column.column_id}"),
            missing_fraction=0.005,
            numeric_quantiles=(-1e20, 0.0, 1e20)
            if column.value_type is FeatureValueType.NUMERIC
            else (),
            category_sketch=(("rare", 1), ("common", 50))
            if column.value_type is FeatureValueType.CATEGORICAL
            else (),
        )
        for column in schema.columns
    )


def build_context(*, diagnostics=(), prior=(), raw=()):
    schema = feature_schema()
    return AgentContextAuthority(AgentContextPolicy()).build(
        context_id="context_test",
        schema=schema,
        task_type=binary_task().task_type,
        metric_id="log_loss",
        target_name="target",
        class_names=("no", "yes"),
        column_sources=sources(),
        diagnostic_sources=diagnostics,
        prior_feedback=prior,
        raw_examples=raw,
    )


def test_context_is_search_only_summary_reduction_without_target_rows() -> None:
    context = build_context()

    assert context.raw_examples_included is False
    assert {column.column_id for column in context.columns} == {
        "amount",
        "duration",
        "segment",
        "event_time",
    }
    assert "target" not in {column.column_id for column in context.columns}
    assert context.target_name == "target"
    assert context.class_names == ("no", "yes")
    assert all(abs(value) <= 1e9 for column in context.columns for value in column.numeric_quantiles)
    segment = next(column for column in context.columns if column.column_id == "segment")
    assert segment.category_sketch == (("common", 50),)
    assert context.scientific_evidence is False


def test_small_search_slices_are_suppressed_and_values_are_bucketed() -> None:
    context = build_context(
        diagnostics=(
            SearchDiagnosticSource(
                "small",
                digest("small"),
                "one-row-slice",
                1,
                0.99999,
                "ERROR",
            ),
            SearchDiagnosticSource(
                "large",
                digest("large"),
                "supported-slice",
                25,
                0.123456,
                "ERROR",
            ),
        )
    )

    assert [item.diagnostic_id for item in context.diagnostics] == ["large"]
    assert context.diagnostics[0].support_bucket == "20_TO_49"
    assert context.diagnostics[0].value_bucket == 0.123


def test_prior_feedback_is_stable_bounded_summary_not_executor_data() -> None:
    feedback = PriorProposalFeedback(
        proposal_id="proposal_1",
        source_artifact_digest=digest("feedback"),
        outcome_code="TYPE_MISMATCH",
        bounded_summary="numeric input required",
    )
    context = build_context(prior=(feedback,))

    assert context.prior_feedback == (feedback,)
    assert not hasattr(feedback, "feature_values")
    assert not hasattr(feedback, "prediction_vector")


def test_raw_rows_require_a_separate_policy_and_are_not_silently_included() -> None:
    with pytest.raises(PermissionError, match="raw examples are disabled"):
        build_context(raw=({"amount": 1.0},))


def test_context_identity_changes_with_context_policy() -> None:
    schema = feature_schema()
    first = AgentContextAuthority(AgentContextPolicy()).build(
        context_id="policy_identity",
        schema=schema,
        task_type=binary_task().task_type,
        metric_id="log_loss",
        target_name="target",
        class_names=("no", "yes"),
        column_sources=sources(),
    )
    changed = AgentContextAuthority(
        AgentContextPolicy(minimum_slice_support=25)
    ).build(
        context_id="policy_identity",
        schema=schema,
        task_type=binary_task().task_type,
        metric_id="log_loss",
        target_name="target",
        class_names=("no", "yes"),
        column_sources=sources(),
    )
    assert first.digest != changed.digest
