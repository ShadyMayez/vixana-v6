from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.contracts import MetricDirection
from backend.automl.v6.feature_programs import (
    DeterministicFeatureExecutor,
    FeatureExecutionRequest,
)
from backend.automl.v6.feature_search import (
    FeatureEvaluationRequest,
    FeatureSearchAuthority,
    ScriptedEvaluationOutcome,
    ScriptedFeatureEvaluator,
)
from backend.automl.v6.gate4_policies import (
    FeatureEvaluationPolicy,
    FeatureRankingRule,
)
from backend.automl.v6.gate4_types import EvaluationOutcome
from backend.automl.v6.lineage import RowSetIdentity
from tests.v6.gate4_fixtures import digest, synthetic_dataset
from tests.v6.test_gate4_feature_programs import admitted_artifact


def execution_evidence():
    _program, _decision, artifact, schema = admitted_artifact()
    dataset = synthetic_dataset(schema)
    request = FeatureExecutionRequest(
        request_id="feature_search_execution",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=dataset.digest,
        schema_digest=schema.digest,
        search_membership=RowSetIdentity.from_rows(("f1", *dataset.row_ids)),
        execution_row_ids=dataset.row_ids,
        fitted_state_digests=(),
        execution_policy_digest=digest("execution-policy"),
    )
    evidence = DeterministicFeatureExecutor().execute(artifact, request, dataset)
    return artifact, schema, dataset, request, evidence


def evaluation_request(proposal_id: str, execution, artifact, schema, dataset, **changes):
    values = dict(
        evaluation_id=f"evaluation_{proposal_id}",
        proposal_id=proposal_id,
        execution_evidence_digest=execution.digest,
        compiled_artifact_digest=artifact.digest,
        search_context_digest=digest("context"),
        search_membership_digest=digest("search-membership"),
        dataset_digest=dataset.digest,
        schema_digest=schema.digest,
        baseline_recipe_digest=digest("baseline"),
        metric_id="accuracy",
        metric_direction=MetricDirection.MAXIMIZE,
        evaluation_method_id="scripted_method",
        evaluation_config_digest=digest("evaluation-config"),
        fidelity_id="SCRIPTED",
        resource_regime_digest=digest("resources"),
        exclusion_lineage_digest=None,
        complexity_units=1,
        requested_resource_units=3,
    )
    values.update(changes)
    return FeatureEvaluationRequest(**values)


def test_evaluator_consumes_exact_execution_evidence_not_program_identity() -> None:
    artifact, schema, dataset, _execution_request, execution = execution_evidence()
    request = evaluation_request("p1", execution, artifact, schema, dataset)
    evaluator = ScriptedFeatureEvaluator(
        (
            ScriptedEvaluationOutcome(
                "p1", EvaluationOutcome.SCORED, score=0.8, standard_error=0.1
            ),
        )
    )
    evidence = evaluator.evaluate(request, execution)
    assert evidence.outcome is EvaluationOutcome.SCORED
    assert evidence.execution_evidence_digest == execution.digest
    assert evidence.scientific_evidence is False

    mismatched = replace(request, execution_evidence_digest=digest("other-execution"))
    with pytest.raises(ValueError, match="another execution"):
        evaluator.evaluate(mismatched, execution)


def test_failure_and_timeout_remain_typed_not_numeric_penalties() -> None:
    artifact, schema, dataset, _execution_request, execution = execution_evidence()
    request = evaluation_request("timeout", execution, artifact, schema, dataset)
    evidence = ScriptedFeatureEvaluator(
        (
            ScriptedEvaluationOutcome(
                "timeout",
                EvaluationOutcome.TIMED_OUT,
                score=None,
                reason_code="SCRIPTED_TIMEOUT",
            ),
        )
    ).evaluate(request, execution)
    assert evidence.outcome is EvaluationOutcome.TIMED_OUT
    assert evidence.score is None


def test_beam_is_append_only_width_three_and_cpu_incumbent_is_outside() -> None:
    artifact, schema, dataset, _execution_request, execution = execution_evidence()
    authority = FeatureSearchAuthority(
        policy=FeatureEvaluationPolicy(),
        cpu_incumbent_id="cpu_incumbent",
        cpu_incumbent_digest=digest("cpu-incumbent"),
    )
    previous = authority.state.digest
    for index, score in enumerate((0.6, 0.9, 0.7, 0.8), start=1):
        proposal_id = f"p{index}"
        request = evaluation_request(
            proposal_id, execution, artifact, schema, dataset
        )
        evidence = ScriptedFeatureEvaluator(
            (
                ScriptedEvaluationOutcome(
                    proposal_id,
                    EvaluationOutcome.SCORED,
                    score=score,
                    standard_error=0.01,
                    consumed_resource_units=index,
                ),
            )
        ).evaluate(request, execution)
        transition = authority.consider(request, evidence)
        assert transition.previous_beam_digest == previous
        previous = transition.resulting_beam.digest

    assert [entry.proposal_id for entry in authority.state.entries] == [
        "p2",
        "p4",
        "p3",
    ]
    assert authority.state.cpu_incumbent_id == "cpu_incumbent"
    assert "cpu_incumbent" not in {
        entry.proposal_id for entry in authority.state.entries
    }
    assert len(authority.transitions) == 4


def test_incomparable_fidelity_or_context_cannot_enter_existing_beam() -> None:
    artifact, schema, dataset, _execution_request, execution = execution_evidence()
    authority = FeatureSearchAuthority(
        policy=FeatureEvaluationPolicy(),
        cpu_incumbent_id="cpu",
        cpu_incumbent_digest=digest("cpu"),
    )
    first_request = evaluation_request("p1", execution, artifact, schema, dataset)
    evaluator = ScriptedFeatureEvaluator(
        (
            ScriptedEvaluationOutcome(
                "p1", EvaluationOutcome.SCORED, score=0.8
            ),
            ScriptedEvaluationOutcome(
                "p2", EvaluationOutcome.SCORED, score=0.9
            ),
        )
    )
    authority.consider(first_request, evaluator.evaluate(first_request, execution))
    proxy = evaluation_request(
        "p2",
        execution,
        artifact,
        schema,
        dataset,
        fidelity_id="CHEAP_PROXY",
    )
    with pytest.raises(ValueError, match="incomparable"):
        authority.consider(proxy, evaluator.evaluate(proxy, execution))


def test_one_standard_error_rule_requires_uncertainty_without_fallback() -> None:
    artifact, schema, dataset, _execution_request, execution = execution_evidence()
    policy = FeatureEvaluationPolicy(
        ranking_rule=FeatureRankingRule.ONE_STANDARD_ERROR
    )
    authority = FeatureSearchAuthority(
        policy=policy,
        cpu_incumbent_id="cpu",
        cpu_incumbent_digest=digest("cpu"),
    )
    request = evaluation_request("missing_se", execution, artifact, schema, dataset)
    evidence = ScriptedFeatureEvaluator(
        (
            ScriptedEvaluationOutcome(
                "missing_se", EvaluationOutcome.SCORED, score=0.99
            ),
        )
    ).evaluate(request, execution)
    transition = authority.consider(request, evidence)

    assert transition.retained_proposal_ids == ()
    assert transition.dropped_proposal_ids == ("missing_se",)
    assert authority.state.entries == ()
