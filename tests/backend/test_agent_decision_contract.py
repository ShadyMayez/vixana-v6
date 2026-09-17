"""Tests for BaseStageAgent._validate_decision_contract and reason_with_context_packet."""
from __future__ import annotations

import pytest
from unittest.mock import MagicMock, patch

from backend.brain.v5.context_packet import (
    AgentDecision,
    build_context_packet,
    build_evidence_bundle,
)
from backend.brain.v5.base_agent import (
    BaseStageAgent,
    ESTIMATED_CHARS_PER_TOKEN,
    MAX_AGENT_INPUT_TOKENS,
    _estimate_prompt_tokens,
)


def _make_brain():
    brain = MagicMock()
    brain.model = "mock_model"
    brain.chat = MagicMock(return_value={"content": "{}"})
    return brain


def _make_agent():
    brain = _make_brain()
    agent = BaseStageAgent(brain, agent_name="test_agent")
    return agent


def _make_packet():
    import pandas as pd
    import numpy as np
    df = pd.DataFrame({
        "num_0": np.ones(50),
        "cat_0": ["a"] * 50,
        "target": [0, 1] * 25,
    })
    return build_context_packet(
        df_columns=list(df.columns),
        df_dtypes={c: str(df[c].dtype) for c in df.columns},
        n_rows=50,
        target_col="target",
        task_type="binary",
        profile={"missing_ratio": 0.0},
    )


def _make_bundle(packet):
    return build_evidence_bundle(
        packet=packet,
        stage="stage1",
        study_digest="sd_agent_decision_test",
    )


def _prompt_at_least_estimated_tokens(target: int) -> str:
    """Construct a prompt using the production estimator, not duplicate math."""
    char_count = int(target * ESTIMATED_CHARS_PER_TOKEN)
    while _estimate_prompt_tokens("x" * char_count) < target:
        char_count += 1
    return "x" * char_count


class TestValidateDecisionContract:
    def setup_method(self):
        self.agent = _make_agent()
        self.packet_id = "cp_test000"

    def test_valid_continue_local(self):
        raw = {
            "decision": "continue_local",
            "evidence_refs": ["c1_missingness"],
            "identified_gap": "some imputation needed",
            "inferred_hypotheses": ["median imputation sufficient"],
            "alternatives_considered": ["no_change_needed"],
            "leakage_check": "none",
            "confidence": 0.8,
            "uncertainty": "",
            "expected_generalization_benefit": "minor",
            "fold_safety_confirmed": True,
            "experiment_plan": "",
            "stop_condition": "",
        }
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert d.decision == "continue_local"
        assert d.confidence == pytest.approx(0.8)
        assert d.fold_safety_confirmed is True

    def test_valid_no_change_needed(self):
        raw = {
            "decision": "no_change_needed",
            "evidence_refs": ["class_support_sufficient"],
            "identified_gap": "none",
            "inferred_hypotheses": [],
            "alternatives_considered": [],
            "leakage_check": "none",
            "confidence": 0.9,
            "uncertainty": "",
            "expected_generalization_benefit": "none",
            "fold_safety_confirmed": True,
            "experiment_plan": "",
            "stop_condition": "",
        }
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert d.decision == "no_change_needed"

    def test_unknown_decision_falls_back(self):
        raw = {"decision": "hallucinated_decision", "evidence_refs": []}
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert d.decision == "continue_local"
        assert d.fallback_reason is not None
        assert "unknown_decision_kind" in d.fallback_reason

    def test_non_dict_falls_back(self):
        d = self.agent._validate_decision_contract("bad output", self.packet_id)
        assert d.decision == "continue_local"
        assert d.fallback_reason == "non_dict_output"

    def test_research_without_evidence_falls_back(self):
        raw = {
            "decision": "research_needed",
            "evidence_refs": [],  # empty — must be rejected
            "identified_gap": "none",
            "inferred_hypotheses": [],
            "alternatives_considered": [],
            "leakage_check": "none",
            "confidence": 0.5,
            "uncertainty": "",
            "expected_generalization_benefit": "",
            "fold_safety_confirmed": True,
            "experiment_plan": "",
            "stop_condition": "",
        }
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert d.decision == "continue_local"
        assert "research_without_evidence" in (d.fallback_reason or "")

    def test_research_with_evidence_accepted(self):
        raw = {
            "decision": "research_needed",
            "evidence_refs": ["c1_high_missingness", "class_imbalance_lt50"],
            "identified_gap": "unknown missingness process for c1 could bias imputation",
            "inferred_hypotheses": ["MCAR vs MNAR distinction needed"],
            "alternatives_considered": ["median imputation", "no_change_needed"],
            "leakage_check": "none",
            "confidence": 0.7,
            "uncertainty": "process unknown",
            "expected_generalization_benefit": "moderate",
            "fold_safety_confirmed": True,
            "experiment_plan": "look up MCAR test docs",
            "stop_condition": "if answer is MCAR, no change needed",
        }
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert d.decision == "research_needed"
        assert len(d.evidence_refs) == 2

    def test_confidence_clamped_to_01(self):
        raw = {
            "decision": "continue_local",
            "evidence_refs": ["x"],
            "identified_gap": "g",
            "inferred_hypotheses": [],
            "alternatives_considered": [],
            "leakage_check": "none",
            "confidence": 5.0,  # out of range
            "uncertainty": "",
            "expected_generalization_benefit": "",
            "fold_safety_confirmed": True,
            "experiment_plan": "",
            "stop_condition": "",
        }
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert 0.0 <= d.confidence <= 1.0

    def test_feature_proposal_kind_accepted(self):
        raw = {
            "decision": "feature_proposal",
            "evidence_refs": ["c2_high_cardinality"],
            "identified_gap": "interaction between c1 and c2 not captured",
            "inferred_hypotheses": ["multiplicative relation"],
            "alternatives_considered": ["no_change_needed"],
            "leakage_check": "none",
            "confidence": 0.75,
            "uncertainty": "may not generalise to unseen categories",
            "expected_generalization_benefit": "small lift",
            "fold_safety_confirmed": True,
            "experiment_plan": "derive c1*c2 and compare OOF",
            "stop_condition": "if no balanced accuracy gain, reject",
        }
        d = self.agent._validate_decision_contract(raw, self.packet_id)
        assert d.decision == "feature_proposal"


class TestReasonWithContextPacket:
    """Integration-style tests using a mocked LLM."""

    def test_malformed_llm_response_falls_back(self):
        agent = _make_agent()
        packet = _make_packet()
        bundle = _make_bundle(packet)

        # Mock _reason to return a string (not a dict)
        agent._reason = MagicMock(return_value="not a dict")
        d = agent.reason_with_context_packet(
            bundle, "test role", "is data sufficient?"
        )
        assert d.decision == "continue_local"

    def test_llm_exception_falls_back(self):
        agent = _make_agent()
        packet = _make_packet()
        bundle = _make_bundle(packet)

        agent._reason = MagicMock(side_effect=RuntimeError("llm unreachable"))
        d = agent.reason_with_context_packet(
            bundle, "test role", "is data sufficient?"
        )
        assert d.decision == "continue_local"
        assert "llm_error" in (d.fallback_reason or "")

    def test_valid_llm_response_parsed(self):
        agent = _make_agent()
        packet = _make_packet()
        bundle = _make_bundle(packet)

        agent._reason = MagicMock(return_value={
            "decision": "no_change_needed",
            "evidence_refs": ["class_support_gte50"],
            "identified_gap": "none",
            "inferred_hypotheses": ["data is clean"],
            "alternatives_considered": ["continue_local"],
            "leakage_check": "none",
            "confidence": 0.85,
            "uncertainty": "",
            "expected_generalization_benefit": "none",
            "fold_safety_confirmed": True,
            "experiment_plan": "",
            "stop_condition": "",
        })
        d = agent.reason_with_context_packet(
            bundle, "team lead", "is data sufficient?"
        )
        assert d.decision == "no_change_needed"
        assert d.packet_id == packet.packet_id
        record = d.to_dict()
        assert record["context_truncated"] is False
        assert record["context_budget_tokens"] == MAX_AGENT_INPUT_TOKENS
        assert record["context_estimated_tokens"] > 0


class TestContextLengthGuard:
    def test_largest_observed_prompt_is_not_truncated_but_a_real_overflow_is(self):
        agent = _make_agent()
        largest_observed_prompt = _prompt_at_least_estimated_tokens(2774)
        overflow_prompt = _prompt_at_least_estimated_tokens(MAX_AGENT_INPUT_TOKENS + 1)

        assert agent._check_and_guard_context_length(largest_observed_prompt) == largest_observed_prompt
        assert agent._last_context_guard == {
            "context_truncated": False,
            "context_estimated_tokens": 2774,
            "context_budget_tokens": MAX_AGENT_INPUT_TOKENS,
        }

        compacted = agent._check_and_guard_context_length(overflow_prompt)
        assert compacted != overflow_prompt
        assert agent._last_context_guard["context_truncated"] is True
        assert agent._last_context_guard["context_estimated_tokens"] > MAX_AGENT_INPUT_TOKENS

    def test_truncation_metadata_is_emitted_with_the_decision_record(self, monkeypatch):
        agent = _make_agent()
        packet = _make_packet()
        bundle = _make_bundle(packet)
        monkeypatch.setattr(
            "backend.brain.v5.base_agent.render_evidence_prompt",
            lambda _bundle: _prompt_at_least_estimated_tokens(MAX_AGENT_INPUT_TOKENS + 1),
        )
        agent._reason = MagicMock(return_value={
            "decision": "continue_local", "evidence_refs": [], "identified_gap": "none",
            "inferred_hypotheses": [], "alternatives_considered": [],
            "leakage_check": "none", "confidence": 0.5, "uncertainty": "",
            "expected_generalization_benefit": "none", "fold_safety_confirmed": True,
            "experiment_plan": "", "stop_condition": "",
        })

        record = agent.reason_with_context_packet(bundle, "test role", "test question").to_dict()

        assert record["context_truncated"] is True
        assert record["context_estimated_tokens"] > MAX_AGENT_INPUT_TOKENS
        assert record["context_budget_tokens"] == MAX_AGENT_INPUT_TOKENS
