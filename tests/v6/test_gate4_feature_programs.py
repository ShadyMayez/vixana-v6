from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.contracts import FeatureValueType
from backend.automl.v6.feature_programs import (
    AdmissionReason,
    ColumnBinding,
    DeterministicFeatureExecutor,
    FeatureAdmissionAuthority,
    FeatureExecutionRequest,
    FeatureSchema,
    SyntheticDataset,
    parse_feature_program,
)
from backend.automl.v6.gate4_policies import FeatureGrammarPolicy
from backend.automl.v6.gate4_types import AdmissionStatus, ExecutionOutcome, Origin
from backend.automl.v6.lineage import (
    ExclusionLineageAuthority,
    FitStageKind,
    RowSetIdentity,
)
from tests.v6.gate4_fixtures import (
    digest,
    feature_schema,
    synthetic_dataset,
    valid_program_payload,
)


def admitted_artifact(payload=None, schema=None):
    schema = schema or feature_schema()
    program = parse_feature_program(
        payload or valid_program_payload(), origin=Origin.MODEL_AUTHORED
    )
    authority = FeatureAdmissionAuthority(FeatureGrammarPolicy())
    decision = authority.admit(program, schema)
    assert decision.status is AdmissionStatus.ADMITTED
    return program, decision, authority.compile(program, schema, decision), schema


def test_single_output_typed_program_has_no_python_surface() -> None:
    program, _decision, artifact, _schema = admitted_artifact()

    assert program.output_node_id == "ratio"
    assert not hasattr(program, "source")
    assert not hasattr(program, "source_code")
    assert artifact.fitted_state_requirements == ()
    assert len(artifact.digest) == 64

    invalid = valid_program_payload()
    invalid["output_node_ids"] = ["ratio", "other"]
    with pytest.raises(ValueError, match="unknown feature-program fields"):
        parse_feature_program(invalid, origin=Origin.MODEL_AUTHORED)


def test_target_reference_and_wrong_types_fail_before_compilation() -> None:
    schema = feature_schema()
    authority = FeatureAdmissionAuthority(FeatureGrammarPolicy())
    target_payload = valid_program_payload()
    target_payload["input_columns"] = ["amount", "target"]
    target_payload["nodes"][0]["input_refs"] = ["column:amount", "column:target"]  # type: ignore[index]
    target = parse_feature_program(target_payload, origin=Origin.MODEL_AUTHORED)
    target_decision = authority.admit(target, schema)
    assert target_decision.reason is AdmissionReason.PROTECTED_REFERENCE
    assert target_decision.repairable is False
    with pytest.raises(ValueError, match="only an admitted"):
        authority.compile(target, schema, target_decision)

    wrong_type = valid_program_payload("wrong_type")
    wrong_type["input_columns"] = ["amount", "segment"]
    wrong_type["nodes"][0]["input_refs"] = ["column:amount", "column:segment"]  # type: ignore[index]
    decision = authority.admit(
        parse_feature_program(wrong_type, origin=Origin.MODEL_AUTHORED), schema
    )
    assert decision.reason is AdmissionReason.TYPE_MISMATCH


def test_cardinality_and_capability_validation_precede_compilation() -> None:
    schema = FeatureSchema(
        schema_id="high_cardinality",
        columns=(
            ColumnBinding("left", FeatureValueType.CATEGORICAL, cardinality=20),
            ColumnBinding("right", FeatureValueType.CATEGORICAL, cardinality=20),
        ),
        dataset_digest=digest("high-cardinality"),
    )
    payload = {
        "program_id": "cross",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["left", "right"],
        "nodes": [
            {
                "node_id": "crossed",
                "operator_id": "CATEGORICAL_CROSS",
                "input_refs": ["column:left", "column:right"],
                "output_type": "CATEGORICAL",
                "parameters": {},
            }
        ],
        "output_node_id": "crossed",
        "rationale": "bounded cross",
        "parent_proposal_id": None,
    }
    decision = FeatureAdmissionAuthority(FeatureGrammarPolicy()).admit(
        parse_feature_program(payload, origin=Origin.MODEL_AUTHORED), schema
    )
    assert decision.status is AdmissionStatus.REJECTED
    assert decision.reason is AdmissionReason.CARDINALITY_LIMIT_EXCEEDED


def test_compiled_identity_changes_with_schema_or_policy() -> None:
    program, decision, first, schema = admitted_artifact()
    changed_policy = FeatureGrammarPolicy(max_categorical_cardinality=128)
    authority = FeatureAdmissionAuthority(changed_policy)
    changed_decision = authority.admit(program, schema)
    second = authority.compile(program, schema, changed_decision)

    assert first.digest != second.digest
    assert first.grammar_policy_digest != second.grammar_policy_digest


def test_row_local_execution_is_canonical_safe_and_finite() -> None:
    _program, _decision, artifact, schema = admitted_artifact()
    dataset = synthetic_dataset(schema)
    search = RowSetIdentity.from_rows(("f1", "f2", *dataset.row_ids))
    request = FeatureExecutionRequest(
        request_id="execute_ratio",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=dataset.digest,
        schema_digest=schema.digest,
        search_membership=search,
        execution_row_ids=dataset.row_ids,
        fitted_state_digests=(),
        execution_policy_digest=FeatureGrammarPolicy().digest,
    )
    evidence = DeterministicFeatureExecutor().execute(artifact, request, dataset)

    assert evidence.outcome is ExecutionOutcome.EXECUTED
    assert evidence.values == (5.0, None, None)
    assert evidence.scientific_evidence is False


def test_datetime_semantics_are_timezone_canonical_and_invalid_is_missing() -> None:
    payload = {
        "program_id": "utc_hour",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["event_time"],
        "nodes": [
            {
                "node_id": "hour",
                "operator_id": "DATETIME_EXTRACT",
                "input_refs": ["column:event_time"],
                "output_type": "NUMERIC",
                "parameters": {"unit": "hour"},
            }
        ],
        "output_node_id": "hour",
        "rationale": "canonical hour",
        "parent_proposal_id": None,
    }
    _program, _decision, artifact, schema = admitted_artifact(payload)
    dataset = synthetic_dataset(schema)
    request = FeatureExecutionRequest(
        request_id="execute_hour",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=dataset.digest,
        schema_digest=schema.digest,
        search_membership=RowSetIdentity.from_rows(dataset.row_ids),
        execution_row_ids=dataset.row_ids,
        fitted_state_digests=(),
        execution_policy_digest=FeatureGrammarPolicy().digest,
    )
    result = DeterministicFeatureExecutor().execute(artifact, request, dataset)
    assert result.values == (1.0, 1.0, None)


def test_fitted_program_is_admitted_before_state_exists_then_fails_availability() -> None:
    payload = {
        "program_id": "frequency",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["segment"],
        "nodes": [
            {
                "node_id": "frequency",
                "operator_id": "FREQUENCY_TIER",
                "input_refs": ["column:segment"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "frequency",
        "rationale": "frequency",
        "parent_proposal_id": None,
    }
    _program, decision, artifact, schema = admitted_artifact(payload)
    dataset = synthetic_dataset(schema)
    request = FeatureExecutionRequest(
        request_id="execute_without_state",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=dataset.digest,
        schema_digest=schema.digest,
        search_membership=RowSetIdentity.from_rows(("f1", "f2", *dataset.row_ids)),
        execution_row_ids=dataset.row_ids,
        fitted_state_digests=(),
        execution_policy_digest=FeatureGrammarPolicy().digest,
    )

    assert decision.status is AdmissionStatus.ADMITTED
    assert len(decision.fitted_state_requirements) == 1
    evidence = DeterministicFeatureExecutor().execute(artifact, request, dataset)
    assert evidence.outcome is ExecutionOutcome.STATE_UNAVAILABLE
    assert evidence.reason_code == "FITTED_STATE_UNAVAILABLE"


def test_fitted_state_replay_requires_exact_search_and_exclusion_lineage() -> None:
    payload = {
        "program_id": "frequency_replay",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["segment"],
        "nodes": [
            {
                "node_id": "frequency",
                "operator_id": "FREQUENCY_TIER",
                "input_refs": ["column:segment"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "frequency",
        "rationale": "fit and replay",
        "parent_proposal_id": None,
    }
    _program, _decision, artifact, schema = admitted_artifact(payload)
    fit_data = SyntheticDataset(
        dataset_id="fit_data",
        schema_digest=schema.digest,
        row_ids=("f1", "f2", "f3"),
        rows=(
            (("segment", "a"),),
            (("segment", "a"),),
            (("segment", "b"),),
        ),
    )
    evaluation = synthetic_dataset(schema)
    executor = DeterministicFeatureExecutor()
    training = RowSetIdentity.from_rows(fit_data.row_ids)
    excluded = RowSetIdentity.from_rows(evaluation.row_ids)
    states = executor.fit_states(
        artifact,
        fit_data,
        search_membership=RowSetIdentity.from_rows(
            (*fit_data.row_ids, *evaluation.row_ids)
        ),
        training_membership=training,
        excluded_rows=excluded,
    )
    search = RowSetIdentity.from_rows((*fit_data.row_ids, *evaluation.row_ids))
    request = FeatureExecutionRequest(
        request_id="execute_frequency",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=evaluation.digest,
        schema_digest=schema.digest,
        search_membership=search,
        execution_row_ids=evaluation.row_ids,
        fitted_state_digests=(states[0].digest,),
        execution_policy_digest=FeatureGrammarPolicy().digest,
    )
    evidence = executor.execute(artifact, request, evaluation, states)
    assert evidence.outcome is ExecutionOutcome.EXECUTED
    assert evidence.values == (2 / 3, 1 / 3, None)

    wrong_state = replace(
        states[0], excluded_rows=RowSetIdentity.from_rows(("e1", "e2"))
    )
    wrong_request = replace(
        request, fitted_state_digests=(wrong_state.digest,), request_id="wrong_state"
    )
    rejected = executor.execute(artifact, wrong_request, evaluation, (wrong_state,))
    assert rejected.outcome is ExecutionOutcome.REJECTED
    assert rejected.reason_code == "FITTED_STATE_CUSTODY_MISMATCH"


def fitted_frequency_fixture():
    payload = {
        "program_id": "frequency_semantics",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["segment"],
        "nodes": [
            {
                "node_id": "frequency",
                "operator_id": "FREQUENCY_TIER",
                "input_refs": ["column:segment"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "frequency",
        "rationale": "semantic compatibility",
        "parent_proposal_id": None,
    }
    _program, _decision, artifact, schema = admitted_artifact(payload)
    fit_data = SyntheticDataset(
        dataset_id="fit_semantics",
        schema_digest=schema.digest,
        row_ids=("f1", "f2"),
        rows=((("segment", "a"),), (("segment", "b"),)),
    )
    evaluation = synthetic_dataset(schema)
    search = RowSetIdentity.from_rows((*fit_data.row_ids, *evaluation.row_ids))
    executor = DeterministicFeatureExecutor()
    state = executor.fit_states(
        artifact,
        fit_data,
        search_membership=search,
        training_membership=RowSetIdentity.from_rows(fit_data.row_ids),
        excluded_rows=RowSetIdentity.from_rows(evaluation.row_ids),
    )[0]
    request = FeatureExecutionRequest(
        request_id="semantic_match",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=evaluation.digest,
        schema_digest=schema.digest,
        search_membership=search,
        execution_row_ids=evaluation.row_ids,
        fitted_state_digests=(state.digest,),
        execution_policy_digest=FeatureGrammarPolicy().digest,
    )
    return executor, artifact, evaluation, request, state


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("unseen_value_rule", "RETURN_ZERO"),
        ("missing_value_rule", "MISSING_RETURNS_ZERO"),
        ("operator_id", "GROUP_ZSCORE"),
        ("operator_version", "9.9"),
        ("fitted_state_schema_version", "vixana.v6.feature-execution/9.9"),
        ("dataset_digest", "2" * 64),
        ("schema_digest", "3" * 64),
        ("search_membership_digest", "0" * 64),
        ("grouping_key_semantics", "ENVIRONMENT_LOCAL_KEYS"),
        ("statistic_semantics", "DIFFERENT_NORMALIZATION"),
        ("operator_config_digest", "1" * 64),
    ),
)
def test_fitted_state_semantic_mismatch_is_rejected(field, value) -> None:
    executor, artifact, evaluation, request, state = fitted_frequency_fixture()
    mismatched = replace(state, **{field: value})
    bound = replace(
        request,
        request_id=f"mismatch_{field}",
        fitted_state_digests=(mismatched.digest,),
    )
    result = executor.execute(artifact, bound, evaluation, (mismatched,))
    assert result.outcome is ExecutionOutcome.REJECTED
    assert result.reason_code == "FITTED_STATE_CUSTODY_MISMATCH"


def test_wrong_fitted_state_identity_and_exclusion_lineage_are_rejected() -> None:
    executor, artifact, evaluation, request, state = fitted_frequency_fixture()
    changed = replace(state, unseen_value_rule="RETURN_ZERO")
    identity_result = executor.execute(artifact, request, evaluation, (changed,))
    assert identity_result.outcome is ExecutionOutcome.REJECTED
    assert identity_result.reason_code == "FITTED_STATE_IDENTITY_MISMATCH"

    wrong_training = replace(
        state,
        training_membership=RowSetIdentity.from_rows(("f1",)),
    )
    training_request = replace(
        request,
        request_id="wrong_training_membership",
        fitted_state_digests=(wrong_training.digest,),
    )
    training_result = executor.execute(
        artifact, training_request, evaluation, (wrong_training,)
    )
    assert training_result.outcome is ExecutionOutcome.REJECTED
    assert training_result.reason_code == "FITTED_STATE_CUSTODY_MISMATCH"

    wrong_lineage = ExclusionLineageAuthority().direct(
        subject_id="wrong-exclusion",
        stages=((
            "feature-state:frequency",
            FitStageKind.PREPROCESSING,
            ("other-row",),
            state.training_membership.row_ids,
        ),),
    )
    changed = replace(state, exclusion_evidence=wrong_lineage)
    bound = replace(
        request,
        request_id="wrong_lineage",
        fitted_state_digests=(changed.digest,),
    )
    lineage_result = executor.execute(artifact, bound, evaluation, (changed,))
    assert lineage_result.outcome is ExecutionOutcome.REJECTED
    assert lineage_result.reason_code == "FITTED_STATE_EXCLUSION_UNPROVEN"


def test_exact_fitted_state_semantics_are_accepted() -> None:
    executor, artifact, evaluation, request, state = fitted_frequency_fixture()
    result = executor.execute(artifact, request, evaluation, (state,))
    assert result.outcome is ExecutionOutcome.EXECUTED


def percentile_fixture(values):
    schema = FeatureSchema(
        schema_id="percentile_schema",
        columns=(ColumnBinding("x", FeatureValueType.NUMERIC),),
        dataset_digest=digest("percentile-dataset"),
    )
    payload = {
        "program_id": "percentile",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["x"],
        "nodes": [
            {
                "node_id": "rank",
                "operator_id": "PERCENTILE_RANK",
                "input_refs": ["column:x"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "rank",
        "rationale": "duplicate-safe rank",
        "parent_proposal_id": None,
    }
    _program, _decision, artifact, _schema = admitted_artifact(payload, schema)
    fit_ids = tuple(f"f{index}" for index in range(len(values)))
    fit_data = SyntheticDataset(
        dataset_id="percentile_fit",
        schema_digest=schema.digest,
        row_ids=fit_ids,
        rows=tuple((("x", value),) for value in values),
    )
    evaluation = SyntheticDataset(
        dataset_id="percentile_eval",
        schema_digest=schema.digest,
        row_ids=("e1", "e2", "e3"),
        rows=((("x", 1.0),), (("x", 2.0),), (("x", None),)),
    )
    search = RowSetIdentity.from_rows((*fit_ids, *evaluation.row_ids))
    executor = DeterministicFeatureExecutor()
    state = executor.fit_states(
        artifact,
        fit_data,
        search_membership=search,
        training_membership=RowSetIdentity.from_rows(fit_ids),
        excluded_rows=RowSetIdentity.from_rows(evaluation.row_ids),
    )[0]
    request = FeatureExecutionRequest(
        request_id="percentile_replay",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=evaluation.digest,
        schema_digest=schema.digest,
        search_membership=search,
        execution_row_ids=evaluation.row_ids,
        fitted_state_digests=(state.digest,),
        execution_policy_digest=FeatureGrammarPolicy().digest,
    )
    return executor, artifact, evaluation, state, request


def test_percentile_rank_duplicates_missing_and_unseen_are_deterministic() -> None:
    executor, artifact, evaluation, state, request = percentile_fixture(
        (1.0, 1.0, 3.0, None)
    )
    first = executor.execute(artifact, request, evaluation, (state,))
    second = executor.execute(artifact, request, evaluation, (state,))

    assert first.outcome is ExecutionOutcome.EXECUTED
    assert first.values == (0.25, 0.25, None)
    assert second.digest == first.digest
    assert state.statistic_semantics == "UNIQUE_SORTED_AVERAGE_TIE_RANK_V1"
    assert state.unseen_value_rule == "NEAREST_VALUE_LOWER_TIE"


def test_percentile_rank_all_equal_values_have_canonical_midrank() -> None:
    executor, artifact, evaluation, state, request = percentile_fixture(
        (1.0, 1.0, 1.0)
    )
    result = executor.execute(artifact, request, evaluation, (state,))
    assert result.values == (0.5, 0.5, None)
