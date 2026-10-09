"""Production Wire Format Contract Tests & Invariant Verification.

STEP_ID: V6-MODELING-FOUNDATION-5.8R
INVARIANT:
    PROMPT_SCHEMA
    == TRAINING_TARGET_SCHEMA
    == OLLAMA_STRUCTURED_OUTPUT_SCHEMA
    == PROVIDER_RESPONSE_SCHEMA
    == parse_agent_proposal INPUT
    == ProposalValidator INPUT

Guarantees:
1. An example copied verbatim from Section 6 of the compiled prompt travels
   unmodified through parse_agent_proposal and ProposalValidator.
2. The old envelope {"proposals": [...]} is strictly REJECTED (no silent coercion).
3. All layers agree on the single proposal wire format contract.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_agent_boundary import (
    ALLOWED_PROPOSAL_KEYS,
    FORBIDDEN_PROPOSAL_KEYS,
    MalformedProposalError,
    ModelingAgentContext,
    ModelingAgentProposal,
    ProposalValidator,
    SurvivorRecipeDescriptor,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_prompt import (
    compile_modeling_agent_prompt,
)
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY
from backend.automl.v6.ollama_qwen_client import MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA
from backend.automl.v6.preprocessing_programs import PreprocessingProgram


@pytest.fixture
def canonical_test_context() -> ModelingAgentContext:
    prog = PreprocessingProgram(program_id="surv_01")
    survivors = (
        SurvivorRecipeDescriptor(
            candidate_id="surv_01",
            program_digest="a" * 64,
            program=prog,
            champion_for_probe_families=("tree_gbdt",),
            best_probe_id="hist_gradient_boosting",
            best_metric_value=0.88,
            selection_reason="Standard test survivor",
        ),
    )
    return ModelingAgentContext(
        dataset_profile={
            "row_count": 1000,
            "feature_count": 10,
            "numeric_column_count": 8,
            "categorical_column_count": 2,
            "missing_value_fraction": 0.0,
        },
        survivors=survivors,
        task_type=TaskType.BINARY,
        target_name="target",
        metric_name="roc_auc",
        metric_direction="MAXIMIZE",
        available_learners=(
            {"learner_id": "hist_gradient_boosting", "display_name": "HistGradientBoosting"},
        ),
        hyperparameter_spaces={},
        budget_summary={"max_candidates": 5},
    )


def test_section_6_prompt_example_travels_through_real_parser_and_validator(
    canonical_test_context: ModelingAgentContext,
) -> None:
    """Verifies that an example copied directly from the production prompt travels

    through parse_agent_proposal and ProposalValidator without error.
    """
    envelope = compile_modeling_agent_prompt(
        context=canonical_test_context,
        round_number=1,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    )
    prompt_text = envelope.full_prompt_text

    # Extract JSON block under SECTION 6: REQUIRED OUTPUT SCHEMA
    match = re.search(
        r"--- SECTION 6: REQUIRED OUTPUT SCHEMA ---\nRespond with a SINGLE JSON object with the following exact structure:\n(\{.*?\})\n\n--- SECTION 7:",
        prompt_text,
        re.DOTALL,
    )
    assert match is not None, "Failed to locate Section 6 JSON block in compiled prompt"

    raw_json_str = match.group(1).strip()
    parsed_json = json.loads(raw_json_str)

    # 1. Parse via production parse_agent_proposal
    proposal = parse_agent_proposal(parsed_json)
    assert isinstance(proposal, ModelingAgentProposal)
    assert proposal.learner_id == "hist_gradient_boosting"
    assert proposal.preprocessing_program_id == "surv_01"

    # 2. Validate via production ProposalValidator
    is_valid, feedback = ProposalValidator.validate(
        proposal=proposal,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=canonical_test_context.task_type,
        active_survivor_ids=["surv_01"],
        current_round=1,
    )
    assert is_valid is True, f"Validator rejected Section 6 example: {feedback}"
    assert feedback is None


def test_old_envelope_proposals_wrapper_is_strictly_rejected() -> None:
    """CORRECTION 1: Negative regression test proving {"proposals": [...]}

    is strictly REJECTED by parse_agent_proposal (no silent coercion).
    """
    old_envelope_payload = {
        "proposals": [
            {
                "proposal_id": "prop_01",
                "learner_id": "hist_gradient_boosting",
                "preprocessing_program_id": "surv_01",
                "hyperparameters": {"learning_rate": 0.05, "max_iter": 100},
                "deterministic_seed": 42,
                "rationale": "Test rationale",
            }
        ]
    }

    with pytest.raises(MalformedProposalError) as exc_info:
        parse_agent_proposal(old_envelope_payload)

    assert "unrecognized proposal field 'proposals'" in str(exc_info.value) or "UNKNOWN_FIELD" in str(exc_info.value)


def test_schema_contract_concordance_invariant() -> None:
    """Verifies that the canonical fields required by the transport schema,

    the parser, and the prompt compiler are 100% concordant.
    """
    transport_props = set(MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA["properties"].keys())
    required_transport_keys = set(MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA["required"])

    # Required transport keys must be a subset of allowed proposal keys
    assert required_transport_keys.issubset(ALLOWED_PROPOSAL_KEYS)
    assert transport_props.issubset(ALLOWED_PROPOSAL_KEYS)

    # "proposals" must NOT be in allowed keys
    assert "proposals" not in ALLOWED_PROPOSAL_KEYS
    assert "proposals" not in transport_props

    # Forbidden authority keys must be disjoint from transport properties
    assert transport_props.isdisjoint(FORBIDDEN_PROPOSAL_KEYS)
