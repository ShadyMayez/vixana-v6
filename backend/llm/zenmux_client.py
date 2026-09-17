from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

import requests

logger = logging.getLogger(__name__)

DEFAULT_ZENMUX_BASE_URL = "https://zenmux.ai/api/v1"
DEFAULT_ZENMUX_MODEL = "z-ai/glm-4.7-flash-free"


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


@dataclass
class ZenmuxTextResponse:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ZenmuxClient:
    def __init__(self, base_url: str = DEFAULT_ZENMUX_BASE_URL, api_key: str = "", timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip() or os.getenv("VIXANA_ZENMUX_API_KEY", "").strip()
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return _env_flag("VIXANA_ENABLE_ZENMUX", False) and bool(self.api_key or os.getenv("VIXANA_ZENMUX_API_KEY", "").strip())

    def generate_text(
        self,
        *,
        prompt: str,
        model: str = DEFAULT_ZENMUX_MODEL,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        system: str | None = None,
        request_timeout: float | tuple[float, float] | None = None,
    ) -> ZenmuxTextResponse:
        if not self.enabled:
            raise RuntimeError("ZenMux is not enabled or API key is missing")

        api_key = self.api_key or os.getenv("VIXANA_ZENMUX_API_KEY", "").strip()

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"
        start = time.time()
        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=request_timeout if request_timeout is not None else self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        elapsed = round(time.time() - start, 3)
        text = ""
        choices = data.get("choices") or []
        if choices:
            message = choices[0].get("message") or {}
            text = str(message.get("content", "") or "")
        return ZenmuxTextResponse(
            text=text,
            metadata={
                "provider": "zenmux",
                "selected_model": model,
                "elapsed_seconds": elapsed,
                "raw_usage": data.get("usage", {}),
            },
        )
