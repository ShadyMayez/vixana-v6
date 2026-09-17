from __future__ import annotations

import requests

from backend.brain.v4.ollama_brain import OllamaBrain


def test_structured_reasoning_opens_circuit_after_failures(monkeypatch) -> None:
    brain = OllamaBrain(model_name="qwen3:4b-q4_K_M")
    calls = {"count": 0}

    def fake_call(*args, **kwargs):  # noqa: ARG001
        calls["count"] += 1
        raise requests.Timeout("timed out")

    monkeypatch.setattr(brain, "_call_ollama", fake_call)

    first = brain.reason(
        system="You are a planner.",
        prompt="Return JSON.",
        response_schema={"ranked_templates": "list[dict]"},
        request_timeout=(0.01, 0.01),
    )

    assert first["fallback"] is True
    assert first["structured_circuit_open"] is True
    assert brain.structured_circuit_open is True
    assert brain.structured_failure_count == 1
    assert calls["count"] > 0

    calls_before = calls["count"]
    second = brain.reason(
        system="You are a planner.",
        prompt="Return JSON again.",
        response_schema={"ranked_templates": "list[dict]"},
    )

    assert second["fallback"] is True
    assert second["error"] == "structured_llm_circuit_open"
    assert second["structured_circuit_open"] is True
    assert calls["count"] == calls_before


def test_plain_text_reasoning_is_not_blocked_by_structured_circuit(monkeypatch) -> None:
    brain = OllamaBrain(model_name="qwen3:4b-q4_K_M")
    brain.structured_circuit_open = True

    class _Response:
        text = "safe text"
        metadata = {"selected_model": "qwen3:4b-q4_K_M", "elapsed_seconds": 0.1}

    monkeypatch.setattr(brain.client, "generate_text", lambda **kwargs: _Response())

    result = brain.reason_text(
        system="You are a summarizer.",
        prompt="Say hi.",
    )

    assert result == "safe text"


def test_structured_reasoning_returns_fallback_after_repeated_non_json(monkeypatch) -> None:
    brain = OllamaBrain(model_name="qwen3:4b-q4_K_M", fallback_model="phi4-mini")
    calls: list[str] = []

    class _Response:
        def __init__(self, model_name: str) -> None:
            self.text = f"plain text from {model_name}"
            self.metadata = {"selected_model": model_name, "elapsed_seconds": 0.1}

    def fake_generate_text(**kwargs):
        model_name = str(kwargs.get("preferred_model"))
        calls.append(model_name)
        return _Response(model_name)

    monkeypatch.setattr(brain.client, "generate_text", fake_generate_text)

    result = brain.reason(
        system="You are a planner.",
        prompt="Return JSON.",
        response_schema={"ranked_templates": "list[dict]"},
    )

    assert result["fallback"] is True
    assert result["error"] == "llm_unavailable"
    assert result["structured_circuit_open"] is True
    assert brain.structured_circuit_open is True
    assert calls == ["qwen3:4b-q4_K_M", "phi4-mini"]
