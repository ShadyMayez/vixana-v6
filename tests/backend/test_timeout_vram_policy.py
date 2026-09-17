from __future__ import annotations

import time
import unittest
from unittest.mock import MagicMock, patch
import pytest
import requests

from backend.llm.timeout_policy import (
    TimeoutPolicy,
    TimeoutMode,
    get_timeout_policy,
)
from backend.brain.v5.model_router import (
    VRAMResourceLock,
    ResourceOwner,
)


class TestTimeoutPolicy(unittest.TestCase):
    def test_benchmark_mode_has_zero_retries_and_short_timeout(self):
        policy = TimeoutPolicy()
        cfg = policy.get_config(TimeoutMode.BENCHMARK)
        assert cfg.max_retries == 0
        assert cfg.timeout_seconds <= 30.0

    def test_research_and_critical_modes(self):
        policy = TimeoutPolicy()
        cfg_res = policy.get_config(TimeoutMode.RESEARCH)
        assert cfg_res.max_retries >= 1
        assert cfg_res.timeout_seconds >= 60.0

        cfg_crit = policy.get_config(TimeoutMode.CRITICAL_REASONING)
        assert cfg_crit.timeout_seconds >= 100.0

    def test_env_var_override(self):
        with patch.dict("os.environ", {"VIXANA_TIMEOUT_BENCHMARK": "15.5", "VIXANA_OLLAMA_RETRIES": "0"}):
            policy = TimeoutPolicy()
            cfg = policy.get_config(TimeoutMode.BENCHMARK)
            assert cfg.timeout_seconds == 15.5
            assert cfg.max_retries == 0


class TestVRAMResourceState(unittest.TestCase):
    def test_resource_state_lifecycle_and_telemetry(self):
        lock = VRAMResourceLock()
        assert lock.current_owner == ResourceOwner.IDLE

        # 1. Simulate transition to LLM_REQUIRED
        lock.transition_to(ResourceOwner.LLM_REQUIRED, reason="SherlockAgent deliberation")
        assert lock.current_owner == ResourceOwner.LLM_REQUIRED

        # 2. Acquire lock for ML training -> transitions to ML_TRAINING_REQUIRED
        with patch.object(lock, "evict_vram", return_value=True):
            with lock.acquire(reason="CatBoost screening"):
                assert lock.current_owner == ResourceOwner.ML_TRAINING_REQUIRED

            # After block exits, returns to IDLE or previous state
            assert lock.current_owner == ResourceOwner.IDLE

        history = lock.get_state_history()
        assert len(history) >= 3
        # Ensure telemetry records required fields
        for entry in history:
            assert "timestamp" in entry
            assert "from_owner" in entry
            assert "to_owner" in entry
            assert "reason" in entry
            assert "transition_latency_ms" in entry
