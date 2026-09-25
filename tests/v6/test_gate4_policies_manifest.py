from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.automl.v6.gate4_manifest import build_gate4_manifest
from backend.automl.v6.gate4_policies import (
    AgentContextPolicy,
    AgentGenerationPolicy,
    FeatureEvaluationPolicy,
    FeatureGrammarPolicy,
    Gate4PolicySet,
)
from backend.automl.v6.policies import PolicySet
from tests.v6.gate2_fixtures import binary_task
from tests.v6.gate4_fixtures import agent_context, digest, feature_schema


def test_gate4_policy_defaults_freeze_the_confirmed_engineering_ceilings() -> None:
    policies = Gate4PolicySet()

    assert policies.generation.semantic_call_limit == 1
    assert policies.generation.proposal_round_limit == 3
    assert policies.generation.proposals_per_round == 4
    assert policies.generation.repair_call_limit == 2
    assert policies.generation.concurrent_request_limit == 1
    assert policies.generation.cumulative_generation_time_ms == 300_000
    assert policies.generation.breaker_consecutive_service_failures == 2
    assert policies.evaluation.beam_width == 3
    assert policies.evaluation.feature_search_cpu_fraction == 0.15
    assert policies.grammar.require_single_output is True
    assert policies.grammar.target_blind is True
    assert policies.grammar.allow_python is False


def test_gate4_policy_objects_are_immutable_and_invalid_relaxations_fail() -> None:
    with pytest.raises(FrozenInstanceError):
        Gate4PolicySet().grammar.max_nodes = 99  # type: ignore[misc]
    with pytest.raises(ValueError, match="frozen"):
        AgentGenerationPolicy(proposal_round_limit=4)
    with pytest.raises(ValueError, match="Python"):
        FeatureGrammarPolicy(allow_python=True)
    with pytest.raises(ValueError, match="summary-only"):
        AgentContextPolicy(summary_only=False)
    with pytest.raises(ValueError, match="invented scores"):
        FeatureEvaluationPolicy(failure_numeric_penalty=-1.0)


def test_gate4_manifest_binds_base_and_gate4_policy_identities() -> None:
    schema = feature_schema()
    context = agent_context(schema)
    base = PolicySet()
    gate4 = Gate4PolicySet()
    manifest = build_gate4_manifest(
        run_id="run_v6_manifest_gate4",
        base_policies=base,
        gate4_policies=gate4,
        context_digest=context.digest,
        authorization_decision_id="decision_gate4_manifest",
        authorization_digest=digest("authorization"),
        code_identity="test-code",
    )

    assert len(manifest.base_policy_identities) == 6
    assert len(manifest.gate4_policy_identities) == 4
    assert manifest.scientific_evidence is False
    changed = build_gate4_manifest(
        run_id="run_v6_manifest_gate4",
        base_policies=base,
        gate4_policies=Gate4PolicySet(
            grammar=FeatureGrammarPolicy(max_categorical_cardinality=128)
        ),
        context_digest=context.digest,
        authorization_decision_id="decision_gate4_manifest",
        authorization_digest=digest("authorization"),
        code_identity="test-code",
    )
    assert changed.digest != manifest.digest
    assert dict(changed.gate4_policy_identities)["feature_grammar"] != dict(
        manifest.gate4_policy_identities
    )["feature_grammar"]


def test_gate1_policy_set_remains_exactly_six_policies() -> None:
    names = {name for name, _identity in PolicySet().manifest_entries()}
    assert names == {
        "split",
        "shortlist",
        "probability",
        "resource",
        "promotion",
        "provenance",
    }
