from __future__ import annotations

import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class HermesConfig:
    enabled: bool = False
    mode: str = "review_only"
    api_base_url: str = "http://127.0.0.1:8642/v1"
    api_key: str = ""
    timeout_seconds: float = 120.0
    allow_write: bool = False
    agent_scope: str = "vixana"

    @property
    def review_only(self) -> bool:
        return self.mode.strip().lower() == "review_only"


def load_hermes_config() -> HermesConfig:
    return HermesConfig(
        enabled=_env_bool("HERMES_ENABLED", False),
        mode=os.getenv("HERMES_MODE", "review_only").strip() or "review_only",
        api_base_url=os.getenv("HERMES_API_BASE_URL", "http://127.0.0.1:8642/v1").rstrip("/"),
        api_key=os.getenv("HERMES_API_KEY", ""),
        timeout_seconds=_env_float("HERMES_TIMEOUT_SECONDS", 120.0),
        allow_write=_env_bool("HERMES_ALLOW_WRITE", False),
        agent_scope=os.getenv("HERMES_AGENT_SCOPE", "vixana").strip() or "vixana",
    )
