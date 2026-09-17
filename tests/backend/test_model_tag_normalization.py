"""
Unit test for Ollama model tag normalization in model_router.py.
"""

from unittest.mock import patch
from backend.llm.model_router import (
    AgentModelRequest,
    match_available_ollama_model,
    resolve_agent_model,
    resolve_v5_agent_model,
)


def test_match_available_ollama_model_tag_stripping():
    # Target without :latest matches candidate with :latest
    available = ["phi4-mini:latest", "qwen3:4b-q4_K_M"]
    matched = match_available_ollama_model("phi4-mini", available)
    assert matched == "phi4-mini:latest"

    # Target with :latest matches candidate without :latest
    available_untagged = ["phi4-mini", "qwen3:4b-q4_K_M"]
    matched_untagged = match_available_ollama_model("phi4-mini:latest", available_untagged)
    assert matched_untagged == "phi4-mini"

    # Exact match works directly
    exact = match_available_ollama_model("qwen3:4b-q4_K_M", available)
    assert exact == "qwen3:4b-q4_K_M"


def test_resolve_agent_model_tag_normalization():
    available = ["phi4-mini:latest", "qwen3:4b-q4_K_M"]
    
    # SherlockLead requests phi4-mini via resolve_v5_agent_model
    preferred = resolve_v5_agent_model("SherlockLead")
    assert preferred == "phi4-mini"
    
    # resolve_agent_model resolves phi4-mini to phi4-mini:latest against available models
    request = AgentModelRequest(role="sherlock", preferred_model=preferred)
    decision = resolve_agent_model(request, available_models=available)
    
    assert decision.selected_model == "phi4-mini:latest"
    assert len(decision.warnings) == 0
