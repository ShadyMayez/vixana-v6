"""Unit tests for Multi-Agent Search Allowlist & ResearchGate validation."""

import pytest
import pandas as pd
from backend.brain.v5.context_packet import ELIGIBLE_RESEARCH_AGENTS, AgentDecision
from backend.brain.v5.research_contract import ResearchGate, ResearchBroker


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"c1": [1, 2, 3, 4], "target": [0, 1, 0, 1]})


def test_eligible_research_agents_allowlist():
    assert "Sherlock" in ELIGIBLE_RESEARCH_AGENTS
    assert "DataEnrichmentAgent" in ELIGIBLE_RESEARCH_AGENTS
    assert "S2Debater" in ELIGIBLE_RESEARCH_AGENTS
    assert "HPOAgent" in ELIGIBLE_RESEARCH_AGENTS
    assert "AdvancedLabAgent" in ELIGIBLE_RESEARCH_AGENTS
    assert "CodeLabAgent" in ELIGIBLE_RESEARCH_AGENTS
    assert "JudgeAgent" not in ELIGIBLE_RESEARCH_AGENTS


def test_research_gate_enforces_agent_allowlist(tmp_path):
    broker = ResearchBroker(str(tmp_path), "run_1", "manifest_1", enabled=True, max_requests=25)
    
    # Valid allowed agent
    valid_req = broker.create_request(
        requester_stage="stage1",
        requester_agent="Sherlock",
        reason_code="missing_representation",
        question="Which physics transformations suit this athletic dataset?",
        decision_to_change="data_plan",
        evidence_refs=["c1"],
        df=_frame(),
        target_col="target",
        task_type="binary",
    )
    ok, reason = broker.gate.validate(valid_req, 0)
    assert ok is True
    assert reason == "approved"

    # Non-allowed agent (e.g. JudgeAgent)
    invalid_req = broker.create_request(
        requester_stage="stage5",
        requester_agent="JudgeAgent",
        reason_code="missing_representation",
        question="Which physics transformations suit this athletic dataset?",
        decision_to_change="data_plan",
        evidence_refs=["c1"],
        df=_frame(),
        target_col="target",
        task_type="binary",
    )
    ok, reason = broker.gate.validate(invalid_req, 0)
    assert ok is False
    assert "agent_not_in_research_allowlist" in reason


def test_agent_decision_research_fields():
    decision = AgentDecision(
        decision_id="d1",
        packet_id="cp1",
        agent_name="HPOAgent",
        stage="stage2",
        decision="research_needed",
        evidence_refs=["val_score"],
        observed_gap="hpo plateau",
        hypothesis="missing representation",
        alternatives_considered=[],
        confidence=0.9,
        uncertainty="none",
        expected_generalization_benefit="high",
        leakage_assessment="none",
        fold_safety_confirmed=True,
        requests_research=True,
        research_reason_code="plateau",
        research_question="What hyperparameter search space resolves LightGBM plateau?",
    )
    assert decision.requests_research is True
    assert decision.research_reason_code == "plateau"
    assert "LightGBM" in decision.research_question
