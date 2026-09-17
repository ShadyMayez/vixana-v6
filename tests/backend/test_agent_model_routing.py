"""
Unit tests for Per-Agent LLM Routing & VRAM Model Eviction.
"""

from unittest.mock import MagicMock, patch
import pytest

from backend.brain.v4.ollama_brain import OllamaBrain, UNAVAILABLE_MODELS, evict_ollama_model
from backend.brain.v5.base_agent import BaseStageAgent
from backend.llm.model_router import resolve_v5_agent_model


def test_resolve_v5_agent_model_tiers() -> None:
    """Verify that high-reasoning agents map to phi4-mini and others default to primary."""
    config = {
        "llm_routing": {
            "primary": "qwen3:4b-q4_K_M",
            "high_reasoning": "phi4-mini",
            "agent_model_tier": {
                "SherlockLead": "high_reasoning",
                "S2Debater": "high_reasoning",
                "S2Analyst": "high_reasoning",
                "S2Escalation": "high_reasoning",
            },
        }
    }

    # High-reasoning agents
    assert resolve_v5_agent_model("SherlockLead", config) == "phi4-mini"
    assert resolve_v5_agent_model("S2Debater", config) == "phi4-mini"
    assert resolve_v5_agent_model("S2Analyst", config) == "phi4-mini"
    assert resolve_v5_agent_model("S2Escalation", config) == "phi4-mini"

    # Lower-load/specialist agents (unlisted)
    assert resolve_v5_agent_model("DomainPhysics", config) == "qwen3:4b-q4_K_M"
    assert resolve_v5_agent_model("BalanceSpecialist", config) == "qwen3:4b-q4_K_M"
    assert resolve_v5_agent_model("QualityAgent", config) == "qwen3:4b-q4_K_M"
    assert resolve_v5_agent_model("UnknownAgent", config) == "qwen3:4b-q4_K_M"


def test_base_stage_agent_model_assignment() -> None:
    """Verify BaseStageAgent resolves its agent_model on init based on agent_name."""
    mock_brain = MagicMock(spec=OllamaBrain)
    
    sherlock_agent = BaseStageAgent(brain=mock_brain, agent_name="SherlockLead")
    assert sherlock_agent.agent_model == "phi4-mini"

    balance_agent = BaseStageAgent(brain=mock_brain, agent_name="BalanceSpecialist")
    assert balance_agent.agent_model == "qwen3:4b-q4_K_M"


def test_unavailable_model_caching_fallback() -> None:
    """Verify missing model is cached in UNAVAILABLE_MODELS and falls back to primary pre-flight."""
    UNAVAILABLE_MODELS.clear()
    brain = OllamaBrain(model_name="qwen3:4b-q4_K_M", fallback_model="qwen2.5-coder:7b-instruct-q4_K_M")

    # Mark phi4-mini as unavailable
    UNAVAILABLE_MODELS.add("phi4-mini")

    with patch.object(brain, "_call_ollama", return_value={"status": "ok"}) as mock_call:
        res = brain.reason(
            system="sys",
            prompt="prompt",
            response_schema={"status": "str"},
            model_override="phi4-mini",
        )
        assert res == {"status": "ok"}
        # Should call with primary model qwen3:4b-q4_K_M, NOT phi4-mini
        mock_call.assert_called_once()
        assert mock_call.call_args.kwargs["model"] == "qwen3:4b-q4_K_M"


def test_model_swap_eviction_call() -> None:
    """Verify model swap triggers evict_ollama_model when target model changes."""
    brain = OllamaBrain(model_name="qwen3:4b-q4_K_M")

    with patch("backend.brain.v4.ollama_brain.evict_ollama_model") as mock_evict, \
         patch.object(brain, "_call_ollama", return_value={"status": "ok"}):
        
        UNAVAILABLE_MODELS.clear()
        
        # Call 1: model A
        brain.reason(system="sys", prompt="p1", model_override="qwen3:4b-q4_K_M")
        
        # Call 2: model B (phi4-mini) -> triggers swap eviction of qwen3:4b-q4_K_M
        brain.reason(system="sys", prompt="p2", model_override="phi4-mini")
        
        mock_evict.assert_called_once_with("qwen3:4b-q4_K_M", brain.ollama_url)
