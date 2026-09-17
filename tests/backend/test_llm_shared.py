from __future__ import annotations

import requests

from backend.llm import (
    AgentModelRequest,
    AgentModelRole,
    OpenRouterClient,
    SharedOllamaClient,
    build_json_schema_from_response_schema,
    get_default_reasoning_model,
    resolve_agent_model,
)
from backend.llm.shared_ollama import OLLAMA_REQUEST_NUM_CTX_TOKENS


class _Response:
    def __init__(self, payload, *, error: Exception | None = None, status_code: int = 200) -> None:
        self._payload = payload
        self._error = error
        self.status_code = status_code
        self.text = str(payload)

    def raise_for_status(self) -> None:
        if self._error is not None:
            raise self._error

    def json(self):
        return self._payload


def test_shared_ollama_request_paths_share_the_configured_context_window(monkeypatch) -> None:
    client = SharedOllamaClient()
    request_payloads: list[dict[str, object]] = []

    def fake_post(url, json=None, timeout=None):  # noqa: ARG001
        request_payloads.append(dict(json or {}))
        if url.endswith("/api/chat"):
            return _Response({"message": {"content": "{}"}})
        return _Response({"response": "{}"})

    monkeypatch.setattr(requests, "post", fake_post)
    client._post_generate(
        model="test-model", prompt="test", temperature=0.0,
        max_tokens=1, think=False, timeout=1.0,
    )
    client._post_chat_structured(
        model="test-model", prompt="test", temperature=0.0,
        max_tokens=1, think=False, timeout=1.0, json_schema={"type": "object"},
    )

    assert [payload["options"]["num_ctx"] for payload in request_payloads] == [  # type: ignore[index]
        OLLAMA_REQUEST_NUM_CTX_TOKENS,
        OLLAMA_REQUEST_NUM_CTX_TOKENS,
    ]


def test_default_reasoning_model_uses_zenmux_when_enabled(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_ENABLE_ZENMUX", "true")
    monkeypatch.setenv("VIXANA_ZENMUX_API_KEY", "test-key")
    monkeypatch.setenv("VIXANA_ZENMUX_MODEL", "z-ai/glm-4.7-flash-free")
    monkeypatch.delenv("VIXANA_AGENT_BRAIN_MODEL", raising=False)

    assert get_default_reasoning_model() == "z-ai/glm-4.7-flash-free"


def test_model_router_selects_coder_model_for_code_roles(monkeypatch) -> None:
    monkeypatch.delenv("VIXANA_FORCE_SINGLE_MODEL", raising=False)
    monkeypatch.setenv("VIXANA_ENABLE_CODER_MODEL", "true")

    decision = resolve_agent_model(
        AgentModelRequest(role=AgentModelRole.CODE_REPAIR, caller_name="unit_test"),
        available_models=["qwen3:4b-q4_K_M", "qwen2.5-coder:7b-instruct-q4_K_M"],
    )

    assert decision.selected_model == "qwen2.5-coder:7b-instruct-q4_K_M"
    assert decision.is_coder_model is True
    assert decision.role == AgentModelRole.CODE_REPAIR.value


def test_model_router_force_single_model_overrides_role(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_FORCE_SINGLE_MODEL", "true")
    monkeypatch.setenv("VIXANA_AGENT_BRAIN_MODEL", "qwen3:4b-q4_K_M")

    decision = resolve_agent_model(
        AgentModelRequest(role=AgentModelRole.CODE_GENERATION, caller_name="unit_test"),
        available_models=["qwen3:4b-q4_K_M", "qwen2.5-coder:7b-instruct-q4_K_M"],
    )

    assert decision.selected_model == "qwen3:4b-q4_K_M"
    assert decision.is_default_model is True
    assert decision.is_coder_model is False


def test_build_json_schema_from_response_schema() -> None:
    schema = build_json_schema_from_response_schema(
        {
            "reasoning": "str — short analysis",
            "ranked_templates": "list[dict] — ranked template choices",
            "approved": "bool",
            "score": "float",
        }
    )

    assert schema["type"] == "object"
    assert schema["properties"]["reasoning"]["type"] == "string"
    assert schema["properties"]["ranked_templates"]["type"] == "array"
    assert schema["properties"]["approved"]["type"] == "boolean"
    assert schema["properties"]["score"]["type"] == "number"


def test_shared_ollama_client_uses_chat_schema_for_local_json(monkeypatch) -> None:
    client = SharedOllamaClient()

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "qwen3:4b-q4_K_M"}]})

    calls: list[str] = []

    def fake_post(url, json=None, timeout=None):  # noqa: ARG001
        calls.append(url)
        if url.endswith("/api/chat"):
            return _Response({"message": {"content": "{\"ok\":true}"}})
        raise AssertionError("generate fallback should not run for valid structured chat output")

    monkeypatch.setenv("VIXANA_DISABLE_KEEPWARM", "1")
    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Return JSON",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="qwen3:4b-q4_K_M",
        expect_json=True,
        json_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
    )

    assert response.text == '{"ok":true}'
    assert calls == ["http://127.0.0.1:11434/api/chat"]


def test_shared_ollama_client_falls_back_from_structured_chat_to_generate(monkeypatch) -> None:
    client = SharedOllamaClient()

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "qwen3:4b-q4_K_M"}]})

    calls: list[str] = []

    def fake_post(url, json=None, timeout=None):  # noqa: ARG001
        calls.append(url)
        if url.endswith("/api/chat"):
            return _Response({"message": {"content": "plain text answer"}})
        return _Response({"response": "{\"ok\":true}"})

    monkeypatch.setenv("VIXANA_DISABLE_KEEPWARM", "1")
    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Return JSON",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="qwen3:4b-q4_K_M",
        expect_json=True,
        json_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
    )

    assert response.text == '{"ok":true}'
    assert calls == [
        "http://127.0.0.1:11434/api/chat",
        "http://127.0.0.1:11434/api/generate",
    ]


def test_shared_ollama_client_falls_back_when_thinking_fails(monkeypatch) -> None:
    client = SharedOllamaClient()
    monkeypatch.setenv("VIXANA_ENABLE_THINKING", "true")

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "qwen3:4b-q4_K_M"}]})

    calls: list[dict[str, object]] = []

    def fake_post(url, json=None, timeout=None):  # noqa: ARG001
        calls.append(dict(json or {}))
        if json and json.get("think") is True:
            return _Response({}, error=requests.HTTPError("unsupported think"))
        return _Response({"response": "<think>hidden</think>{\"summary\":\"safe output\"}"})

    monkeypatch.setenv("VIXANA_DISABLE_KEEPWARM", "1")
    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Return JSON",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="qwen3:4b-q4_K_M",
        max_tokens=64,
    )

    assert len(calls) == 2
    assert calls[0]["think"] is True
    assert calls[1]["think"] is False
    assert response.text == "{\"summary\":\"safe output\"}"
    assert response.metadata["thinking_requested"] is True
    assert response.metadata["thinking_enabled"] is False
    assert response.metadata["thinking_supported"] is False
    assert response.metadata["thinking_trace_stored"] is False
    assert response.metadata["fallback_used"] is True


def test_shared_ollama_client_uses_available_local_model_when_selected_model_missing(monkeypatch) -> None:
    client = SharedOllamaClient()

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "phi4-mini"}]})

    def fake_post(url, json=None, timeout=None):  # noqa: ARG001
        assert json["model"] == "phi4-mini"
        return _Response({"response": "{\"status\":\"ok\"}"})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Return JSON",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="qwen3:4b-q4_K_M",
        fallback_model="phi4-mini",
        expect_json=True,
        json_schema={"type": "object", "properties": {"status": {"type": "string"}}},
    )

    assert response.text == '{"status":"ok"}'
    assert response.metadata["selected_model"] == "phi4-mini"
    assert any("not currently reported by Ollama" in warning for warning in response.metadata["warnings"])


def test_shared_ollama_client_uses_local_fallback_for_remote_preference_when_remote_disabled(monkeypatch) -> None:
    monkeypatch.delenv("VIXANA_ENABLE_OPENROUTER", raising=False)
    monkeypatch.delenv("VIXANA_OPENROUTER_API_KEY", raising=False)

    client = SharedOllamaClient()

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "phi4-mini"}]})

    def fake_post(url, json=None, timeout=None):  # noqa: ARG001
        assert json["model"] == "phi4-mini"
        return _Response({"response": "local fallback response"})

    monkeypatch.setenv("VIXANA_DISABLE_KEEPWARM", "1")
    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Hello",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="nvidia/nemotron-3-ultra-550b-a55b:free",
        fallback_model="phi4-mini",
    )

    assert response.text == "local fallback response"
    assert response.metadata["provider"] == "ollama"
    assert response.metadata["selected_model"] == "phi4-mini"


def test_shared_ollama_client_uses_zenmux_for_remote_reasoning(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_ENABLE_ZENMUX", "true")
    monkeypatch.setenv("VIXANA_ZENMUX_API_KEY", "test-key")
    monkeypatch.setenv("VIXANA_ZENMUX_MODEL", "z-ai/glm-4.7-flash-free")
    client = SharedOllamaClient()

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "qwen3:4b-q4_K_M"}]})

    def fake_post(url, json=None, headers=None, timeout=None):  # noqa: ARG001
        assert url.endswith("/chat/completions")
        return _Response({"choices": [{"message": {"content": "remote output"}}], "usage": {"total_tokens": 10}})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Hello",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="z-ai/glm-4.7-flash-free",
        max_tokens=16,
    )

    assert response.text == "remote output"
    assert response.metadata["provider"] == "zenmux"
    assert response.metadata["selected_model"] == "z-ai/glm-4.7-flash-free"
    assert response.metadata["thinking_trace_stored"] is False


def test_shared_ollama_client_uses_openrouter_for_reasoning(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_ENABLE_OPENROUTER", "true")
    monkeypatch.setenv("VIXANA_OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("VIXANA_OPENROUTER_REASONING_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
    client = SharedOllamaClient()

    def fake_get(url, timeout=5.0):  # noqa: ARG001
        return _Response({"models": [{"name": "qwen3:4b-q4_K_M"}]})

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: ARG001
        assert url.endswith("/chat/completions")
        return _Response({"choices": [{"message": {"content": "openrouter shared-ok"}}], "usage": {"completion_tokens_details": {"reasoning_tokens": 9}}})

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    response = client.generate_text(
        prompt="Hello",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        max_tokens=16,
    )

    assert response.text == "openrouter shared-ok"
    assert response.metadata["provider"] == "openrouter"
    assert response.metadata["selected_model"] == "nvidia/nemotron-3-ultra-550b-a55b:free"
    assert response.metadata["reasoning_tokens"] == 9


def test_openrouter_client_rotates_keys_on_rate_limit(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_ENABLE_OPENROUTER", "true")
    monkeypatch.setenv("VIXANA_OPENROUTER_API_KEYS", "key-1,key-2")
    monkeypatch.setenv("VIXANA_OPENROUTER_REASONING_MODELS", "nvidia/nemotron-3-ultra-550b-a55b:free")

    calls: list[dict[str, object]] = []

    class Resp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: ARG001
        calls.append({"auth": headers.get("Authorization"), "model": json.get("model")})
        if headers.get("Authorization") == "Bearer key-1":
            return Resp(429, {"error": {"message": "rate limit"}})
        return Resp(200, {"choices": [{"message": {"content": "openrouter-ok"}}], "usage": {"completion_tokens_details": {"reasoning_tokens": 12}}})

    monkeypatch.setattr(requests, "post", fake_post)

    client = OpenRouterClient(timeout=10.0)
    response = client.generate_text(
        prompt="hi",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        preferred_model="nvidia/nemotron-3-ultra-550b-a55b:free",
        max_tokens=8,
    )

    assert response.text == "openrouter-ok"
    assert len(calls) == 2
    assert calls[0]["auth"] == "Bearer key-1"
    assert calls[1]["auth"] == "Bearer key-2"
    assert response.metadata["provider"] == "openrouter"
    assert response.metadata["reasoning_tokens"] == 12


def test_openrouter_client_rotates_models_on_model_error(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_ENABLE_OPENROUTER", "true")
    monkeypatch.setenv("VIXANA_OPENROUTER_API_KEY", "single-key")
    monkeypatch.setenv(
        "VIXANA_OPENROUTER_REASONING_MODELS",
        "nvidia/nemotron-3-ultra-550b-a55b:free,qwen/qwen3-next-80b-a3b-instruct:free",
    )

    calls: list[str] = []

    class Resp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: ARG001
        calls.append(str(json.get("model")))
        if json.get("model") == "nvidia/nemotron-3-ultra-550b-a55b:free":
            return Resp(404, {"error": {"message": "model not found"}})
        return Resp(200, {"choices": [{"message": {"content": "model-fallback-ok"}}], "usage": {}})

    monkeypatch.setattr(requests, "post", fake_post)

    client = OpenRouterClient(timeout=10.0)
    response = client.generate_text(
        prompt="hi",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        max_tokens=8,
    )

    assert response.text == "model-fallback-ok"
    assert calls == [
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "qwen/qwen3-next-80b-a3b-instruct:free",
    ]
    assert response.metadata["selected_model"] == "qwen/qwen3-next-80b-a3b-instruct:free"


def test_openrouter_client_skips_non_json_on_structured_request(monkeypatch) -> None:
    monkeypatch.setenv("VIXANA_ENABLE_OPENROUTER", "true")
    monkeypatch.setenv("VIXANA_OPENROUTER_API_KEY", "single-key")
    monkeypatch.setenv(
        "VIXANA_OPENROUTER_REASONING_MODELS",
        "google/gemma-4-26b-a4-it:free,nvidia/nemotron-3-ultra-550b-a55b:free",
    )

    calls: list[str] = []

    class Resp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: ARG001
        calls.append(str(json.get("model")))
        if json.get("model") == "google/gemma-4-26b-a4-it:free":
            return Resp(200, {"choices": [{"message": {"content": "plain text answer"}}], "usage": {}})
        return Resp(200, {"choices": [{"message": {"content": "{\"ok\":true}"}}], "usage": {}})

    monkeypatch.setattr(requests, "post", fake_post)

    client = OpenRouterClient(timeout=10.0)
    response = client.generate_text(
        prompt="hi",
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="unit_test",
        max_tokens=8,
        expect_json=True,
    )

    assert response.text == '{"ok":true}'
    assert calls == [
        "google/gemma-4-26b-a4-it:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ]
