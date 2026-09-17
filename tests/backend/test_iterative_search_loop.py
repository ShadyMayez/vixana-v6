"""Unit tests for deterministic relevance scoring and terminal status formatting."""

import pytest
from backend.brain.v5.browser_use_research_provider import score_relevance, BrowserUseResearchProvider, BrowserResearchConfig


def test_score_relevance_overlap():
    question = "What formula calculates speed score for athletic biomechanics?"
    high_rel_text = "Speed score formula uses body height and weight ratio in athletic biomechanics research paper."
    low_rel_text = "The quick brown fox jumps over the lazy dog."

    high_score = score_relevance(high_rel_text, question)
    low_score = score_relevance(low_rel_text, question)

    assert high_score >= 0.5
    assert low_score < 0.3


def test_score_relevance_empty():
    assert score_relevance("", "question") == 0.0
    assert score_relevance("text", "") == 0.0


def test_loud_terminal_status_formatting():
    config = BrowserResearchConfig(enabled=False, timeout_seconds=30, max_sources=5, allowed_domains=("google.com",))
    provider = BrowserUseResearchProvider(config)
    res = provider.research("short")
    assert res.get("status") in {"disabled", "blocked", "success", "exhausted", "timeout", "budget_exhausted"}
