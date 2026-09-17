"""
Unit safety tests for Vixana Hardcore Local Agent Brain Architecture (v5.0)
==========================================================================
Verifies typed claim-evidence contracts, BM25 retrieval, VRAM Resource Lock,
and AspectVerifier fallback execution.
"""
import pytest
from backend.brain.v5.agent_kernel import (
    AgentClaim,
    AgentDecision,
    AgentProfile,
    EvidenceBundle,
    ModelProfile,
    ReasoningBudget,
    UniversalAgentKernel,
)
from backend.brain.v5.hardcore_controller import AspectVerifier, ComputeLevel, HardcoreModeController
from backend.brain.v5.model_router import BM25MemoryRetriever, VRAMResourceLock


def test_agent_kernel_valid_decision():
    profile = AgentProfile(
        agent_name="TestSupervisor",
        role_description="Test role description",
        output_schema={"action": "str", "claims": "list"},
        preferred_model_profile=ModelProfile.DEEP_LOCAL,
    )
    kernel = UniversalAgentKernel(profile)
    evidence = EvidenceBundle(
        bundle_id="eb_kernel_valid", study_digest="sd_kernel", stage="stage1",
        manifest_summary={"n_rows": 1000},
    )

    def mock_llm(briefing, schema):
        return {
            "action": "promote_stage2_winner",
            "claims": [{"statement": "CatBoost reached top score", "evidence_ids": ["ev_1"]}],
            "uncertainty": "low",
        }

    def fallback():
        return AgentDecision(action="continue_local", is_valid=False)

    decision = kernel.execute(mock_llm, "Briefing text", evidence, fallback)
    assert decision.is_valid is True
    assert decision.action == "promote_stage2_winner"
    assert decision.uncertainty == "low"
    assert len(decision.claims) == 1
    assert decision.claims[0].evidence_ids == ["ev_1"]


def test_agent_kernel_invalid_llm_fallback():
    profile = AgentProfile(
        agent_name="TestFailAgent",
        role_description="Test fail",
        preferred_model_profile=ModelProfile.FAST_LOCAL,
    )
    kernel = UniversalAgentKernel(profile)
    evidence = EvidenceBundle(
        bundle_id="eb_kernel_invalid", study_digest="sd_kernel", stage="stage1",
    )

    def mock_llm_fail(briefing, schema):
        raise ValueError("Unparseable JSON syntax")

    def fallback():
        return AgentDecision(action="continue_local", is_valid=False, validation_error="Fallback triggered")

    decision = kernel.execute(mock_llm_fail, "Briefing", evidence, fallback)
    assert decision.is_valid is False
    assert decision.action == "continue_local"
    assert decision.validation_error is not None


def test_bm25_memory_retriever():
    retriever = BM25MemoryRetriever()
    lessons = [
        {"id": 1, "lesson": "CatBoost handles categorical features well without heavy one-hot encoding."},
        {"id": 2, "lesson": "Quantile scaling improves gradient boosting convergence on skewed physical distributions."},
        {"id": 3, "lesson": "Neural tabular networks require lower learning rates on small sample regimes."},
    ]
    retriever.index_documents(lessons, text_key="lesson")
    results = retriever.search("quantile scaling physical", top_k=2)
    assert len(results) > 0
    assert results[0]["id"] == 2


def test_aspect_verifier():
    verifier = AspectVerifier()
    evidence = EvidenceBundle(
        bundle_id="eb_kernel_aspect", study_digest="sd_kernel", stage="stage1",
        manifest_summary={"task_type": "binary"},
    )
    valid_proposal = AgentDecision(
        action="engineer_ratios",
        claims=[AgentClaim(statement="Height div Weight ratio", evidence_ids=["ev_physics"])],
        raw_payload={"col_a": "Height", "col_b": "Weight"},
    )
    res = verifier.verify_proposal(valid_proposal, evidence)
    assert res.approved is True
    assert res.aspect_scores["derivability"] == 1.0


def test_vram_resource_lock_execution():
    lock = VRAMResourceLock()
    with lock.acquire():
        # Inside lock execution
        pass
    assert True
