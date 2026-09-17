from __future__ import annotations

import json
from typing import Any

import requests

from .config import HermesConfig, load_hermes_config


class HermesClient:
    def __init__(self, config: HermesConfig | None = None) -> None:
        self.config = config or load_hermes_config()
        self.last_diagnostics: dict[str, Any] = {
            "enabled": self.config.enabled,
            "available": False,
            "mode": self.config.mode,
            "api_base_url": self.config.api_base_url,
            "last_error": "" if self.config.enabled else "disabled",
        }

    def review(self, agent_name: str, task: str, context: dict[str, Any]) -> dict[str, Any]:
        if not self.config.enabled:
            return self._unavailable(agent_name, "disabled")
        if not self.config.api_key:
            return self._unavailable(agent_name, "missing_api_key")
        try:
            payload = {
                "model": "hermes-agent",
                "stream": False,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a review-only Vixana sidecar. Return strict JSON with keys "
                            "suggestions, warnings, skill_ideas, confidence. Do not request file writes, "
                            "model export, score promotion, or registry changes."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "agent_name": agent_name,
                                "task": task,
                                "scope": self.config.agent_scope,
                                "mode": self.config.mode,
                                "allow_write": False,
                                "context": self._compact(context),
                            },
                            default=str,
                            sort_keys=True,
                        ),
                    },
                ],
            }
            response = requests.post(
                f"{self.config.api_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.config.api_key}",
                    "Content-Type": "application/json",
                    "X-Hermes-Session-Key": f"{self.config.agent_scope}:{agent_name}",
                },
                json=payload,
                timeout=self.config.timeout_seconds,
            )
            if response.status_code >= 400:
                return self._unavailable(agent_name, f"http_{response.status_code}")
            raw_body = response.json()
            raw_text = self._extract_text(raw_body)
            parsed = self._parse_review_text(raw_text)
            result = {
                "available": True,
                "agent_name": agent_name,
                "suggestions": self._as_list(parsed.get("suggestions")),
                "warnings": self._as_list(parsed.get("warnings")),
                "skill_ideas": self._as_list(parsed.get("skill_ideas")),
                "confidence": self._confidence(parsed.get("confidence")),
                "raw_response": raw_text,
            }
            self.last_diagnostics = {
                "enabled": True,
                "available": True,
                "mode": self.config.mode,
                "api_base_url": self.config.api_base_url,
                "last_error": "",
            }
            return result
        except Exception as exc:
            return self._unavailable(agent_name, str(exc))

    def _unavailable(self, agent_name: str, reason: str) -> dict[str, Any]:
        self.last_diagnostics = {
            "enabled": self.config.enabled,
            "available": False,
            "mode": self.config.mode,
            "api_base_url": self.config.api_base_url,
            "last_error": reason,
        }
        return {
            "available": False,
            "agent_name": agent_name,
            "suggestions": [],
            "warnings": [reason] if reason and reason != "disabled" else [],
            "skill_ideas": [],
            "confidence": 0.0,
            "raw_response": "",
        }

    def _extract_text(self, payload: dict[str, Any]) -> str:
        choices = payload.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            content = message.get("content", "")
            if isinstance(content, str):
                return content
        return json.dumps(payload, default=str)

    def _parse_review_text(self, text: str) -> dict[str, Any]:
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def _as_list(self, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item) for item in value[:10]]
        if value:
            return [str(value)]
        return []

    def _confidence(self, value: Any) -> float:
        try:
            return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            return 0.0

    def _compact(self, value: Any, *, depth: int = 0) -> Any:
        if depth > 4:
            return str(value)[:500]
        if isinstance(value, dict):
            return {str(key): self._compact(item, depth=depth + 1) for key, item in list(value.items())[:60]}
        if isinstance(value, list):
            return [self._compact(item, depth=depth + 1) for item in value[:60]]
        if isinstance(value, tuple):
            return [self._compact(item, depth=depth + 1) for item in value[:60]]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value if not isinstance(value, str) else value[:4000]
        return str(value)[:1000]
