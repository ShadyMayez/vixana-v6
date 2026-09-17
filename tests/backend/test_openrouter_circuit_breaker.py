from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch
import pytest

from backend.llm.openrouter_client import (
    OpenRouterClient,
    OpenRouterCircuitOpenError,
)


class TestOpenRouterCircuitBreaker(unittest.TestCase):
    def setUp(self):
        # Reset circuit breaker on client before each test
        OpenRouterClient.reset_circuit()

    def test_single_429_opens_circuit_and_stops_cascading(self):
        """A single 429 response must open the circuit immediately and not probe remaining models."""
        client = OpenRouterClient()
        models = ["model-1", "model-2", "model-3"]
        attempts = []

        def fake_post(*args, **kwargs):
            model = kwargs.get("model") or kwargs.get("json", {}).get("model")
            attempts.append(model)
            mock_resp = MagicMock()
            mock_resp.status_code = 429
            mock_resp.json.return_value = {
                "error": {
                    "message": "Rate limit exceeded: free-models-per-day",
                    "code": 429,
                }
            }
            mock_resp.text = "Rate limit exceeded"
            return mock_resp

        with patch("backend.llm.openrouter_client._openrouter_enabled", return_value=True), \
             patch("backend.llm.openrouter_client.get_openrouter_api_keys", return_value=["key1"]), \
             patch("requests.post", side_effect=fake_post):

            with pytest.raises(OpenRouterCircuitOpenError):
                client.generate_text(
                    prompt="test prompt",
                    role="default_reasoning",
                    caller_name="test_caller",
                    model_candidates=models,
                )

        # Must have probed exactly once on model-1, not probed model-2 or model-3
        assert len(attempts) == 1
        assert attempts == ["model-1"]
        assert client.circuit_state == "OPEN"

        # Subsequent call must immediately fail without any network calls
        with patch("backend.llm.openrouter_client._openrouter_enabled", return_value=True), \
             patch("backend.llm.openrouter_client.get_openrouter_api_keys", return_value=["key1"]), \
             patch("requests.post", side_effect=fake_post) as post_mock:

            with pytest.raises(OpenRouterCircuitOpenError):
                client.generate_text(
                    prompt="test prompt 2",
                    role="default_reasoning",
                    caller_name="test_caller",
                    model_candidates=models,
                )

            # No new network attempts while circuit is open
            assert post_mock.call_count == 0

    def test_safe_telemetry_recorded_without_secrets(self):
        """Telemetry must record provider, status, latency_ms and omit private keys/prompts."""
        client = OpenRouterClient()
        mock_resp = MagicMock()
        mock_resp.status_code = 429
        mock_resp.json.return_value = {"error": {"message": "Rate limit exceeded", "code": 429}}

        with patch("backend.llm.openrouter_client._openrouter_enabled", return_value=True), \
             patch("backend.llm.openrouter_client.get_openrouter_api_keys", return_value=["sk-secret-key-12345"]), \
             patch("requests.post", return_value=mock_resp):

            with pytest.raises(OpenRouterCircuitOpenError):
                client.generate_text(
                    prompt="super secret private data",
                    role="default_reasoning",
                    caller_name="test_caller",
                    model_candidates=["model-a"],
                )

        telemetry = client.get_circuit_telemetry()
        assert telemetry["circuit_state"] == "OPEN"
        assert telemetry["last_status_code"] == 429
        assert "sk-secret-key-12345" not in str(telemetry)
        assert "super secret private data" not in str(telemetry)
