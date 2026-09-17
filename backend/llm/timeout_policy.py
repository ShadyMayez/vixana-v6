"""Centralized Timeout and Retry Policy for Vixana LLM & Agent Operations.

Eliminates scattered hard-coded timeouts and enforces bounded execution
profiles tailored to the execution context (benchmark, research, critical, interactive).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Any


class TimeoutMode(str, Enum):
    BENCHMARK = "benchmark"
    RESEARCH = "research"
    CRITICAL_REASONING = "critical_reasoning"
    INTERACTIVE = "interactive"


@dataclass(frozen=True)
class TimeoutConfig:
    timeout_seconds: float
    max_retries: int
    retry_backoff: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "retry_backoff": self.retry_backoff,
        }


class TimeoutPolicy:
    """Central configuration source for LLM call timeouts and retry bounds."""

    _active_mode: TimeoutMode = TimeoutMode.RESEARCH

    @classmethod
    def set_active_mode(cls, mode: TimeoutMode | str) -> None:
        if isinstance(mode, str):
            mode = TimeoutMode(mode.lower())
        cls._active_mode = mode

    @classmethod
    def get_active_mode(cls) -> TimeoutMode:
        return cls._active_mode

    def get_config(self, mode: TimeoutMode | str | None = None) -> TimeoutConfig:
        target_mode = (
            TimeoutMode(mode.lower())
            if isinstance(mode, str)
            else (mode if mode is not None else self._active_mode)
        )

        global_timeout = os.getenv("VIXANA_OLLAMA_TIMEOUT")
        global_retries = os.getenv("VIXANA_OLLAMA_RETRIES")

        if target_mode == TimeoutMode.BENCHMARK:
            base_timeout = float(os.getenv("VIXANA_TIMEOUT_BENCHMARK", "45.0"))
            base_retries = int(os.getenv("VIXANA_BENCHMARK_RETRIES", "1"))
        elif target_mode == TimeoutMode.CRITICAL_REASONING:
            base_timeout = float(os.getenv("VIXANA_TIMEOUT_CRITICAL", "120.0"))
            base_retries = int(os.getenv("VIXANA_CRITICAL_RETRIES", "1"))
        elif target_mode == TimeoutMode.INTERACTIVE:
            base_timeout = float(os.getenv("VIXANA_TIMEOUT_INTERACTIVE", "45.0"))
            base_retries = int(os.getenv("VIXANA_INTERACTIVE_RETRIES", "1"))
        else:  # RESEARCH
            base_timeout = float(os.getenv("VIXANA_TIMEOUT_RESEARCH", "75.0"))
            base_retries = int(os.getenv("VIXANA_RESEARCH_RETRIES", "1"))

        timeout = float(global_timeout) if global_timeout is not None else base_timeout
        retries = int(global_retries) if global_retries is not None else base_retries

        return TimeoutConfig(
            timeout_seconds=max(1.0, timeout),
            max_retries=max(0, retries),
            retry_backoff=1.0,
        )


_DEFAULT_POLICY = TimeoutPolicy()


def get_timeout_policy() -> TimeoutPolicy:
    return _DEFAULT_POLICY
