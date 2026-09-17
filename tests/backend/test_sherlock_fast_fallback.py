from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import requests

from backend.agents.knowledge_registry import KnowledgeRegistry
from backend.agents.sherlock_agent import SherlockAgent


BASE_DIR = Path(__file__).resolve().parents[2] / "backend"


def test_sherlock_falls_back_quickly_on_timeout(monkeypatch) -> None:
    agent = SherlockAgent(KnowledgeRegistry(BASE_DIR), model_name="qwen3:4b-q4_K_M")
    calls = {"count": 0}

    def fake_generate_text(**kwargs):  # noqa: ARG001
        calls["count"] += 1
        raise requests.Timeout("timed out")

    monkeypatch.setattr(agent.ollama_client, "generate_text", fake_generate_text)

    df = pd.DataFrame(
        {
            "feature": [1, 2, 3, 4],
            "Drafted": [0, 1, 0, 1],
        }
    )

    clues = agent.observe(df, "Drafted")
    deduction = agent.reason(clues)

    assert agent.last_reasoning_backend == "deterministic_fallback"
    assert "timed out" in agent.last_error
    assert calls["count"] == 1
    assert deduction["task_type"] == "classification"


def test_sherlock_uses_bounded_json_profile_without_hidden_thinking(monkeypatch) -> None:
    agent = SherlockAgent(KnowledgeRegistry(BASE_DIR), model_name="qwen3:4b-q4_K_M")
    clues = agent.observe(
        pd.DataFrame({"feature": [1, 2, 3, 4], "Drafted": [0, 1, 0, 1]}),
        "Drafted",
    )
    expected = agent._fallback_reason(clues)
    captured: dict[str, object] = {}

    def fake_generate_text(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            text=json.dumps(expected),
            metadata={"selected_model": "qwen3:4b-q4_K_M", "elapsed_seconds": 0.01},
        )

    monkeypatch.setattr(agent.ollama_client, "generate_text", fake_generate_text)

    deduction = agent.reason(clues)

    assert agent.last_reasoning_backend == "ollama"
    assert deduction["task_type"] == "classification"
    assert captured["thinking_requested"] is False
    assert captured["max_tokens"] == 512
    assert captured["request_timeout"] == (5.0, 25.0)
    assert captured["json_schema"] == agent._ollama_response_schema()
