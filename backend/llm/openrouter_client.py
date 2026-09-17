from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
import json
from typing import Any, Iterable

import requests

from .model_router import (
    AgentModelRole,
    _openrouter_enabled,
    get_openrouter_api_keys,
    get_openrouter_model_candidates,
)

logger = logging.getLogger(__name__)

DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _normalize_error_message(payload: dict[str, Any] | None) -> str:
    if not payload:
        return ""
    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or error.get("code") or "")
    if error is not None:
        return str(error)
    return str(payload.get("message") or "")


@dataclass
class OpenRouterTextResponse:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class OpenRouterError(RuntimeError):
    pass


class OpenRouterRetryableError(OpenRouterError):
    pass


class OpenRouterModelError(OpenRouterError):
    pass


class OpenRouterCircuitOpenError(OpenRouterError):
    """Raised when the OpenRouter circuit is open due to rate limit exhaustion."""
    pass


class OpenRouterRateLimitError(OpenRouterRetryableError):
    """Raised when an API key receives HTTP 429 or rate limit message."""
    pass


class OpenRouterClient:
    _circuit_state: str = "CLOSED"
    _circuit_opened_at: float = 0.0
    _circuit_cooldown_seconds: float = float(os.getenv("VIXANA_OPENROUTER_CIRCUIT_COOLDOWN", "300.0"))
    _circuit_telemetry: dict[str, Any] = {}

    def __init__(self, base_url: str = DEFAULT_OPENROUTER_BASE_URL, timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_keys_per_model = max(1, int(os.getenv("VIXANA_OPENROUTER_MAX_KEYS_PER_MODEL", "3")))

    @classmethod
    def reset_circuit(cls) -> None:
        cls._circuit_state = "CLOSED"
        cls._circuit_opened_at = 0.0
        cls._circuit_telemetry = {}

    @classmethod
    def open_circuit(cls, status_code: int, message: str, latency_ms: float = 0.0) -> None:
        cls._circuit_state = "OPEN"
        cls._circuit_opened_at = time.time()
        cls._circuit_telemetry = {
            "provider": "openrouter",
            "circuit_state": "OPEN",
            "last_status_code": status_code,
            "message": message[:200],
            "circuit_opened_at": cls._circuit_opened_at,
            "latency_ms": latency_ms,
        }
        logger.warning(
            "[OpenRouterCircuitBreaker] Circuit OPENED due to HTTP %d: %s. Blocking further cloud attempts.",
            status_code,
            message[:200],
        )

    @classmethod
    def get_circuit_telemetry(cls) -> dict[str, Any]:
        return dict(cls._circuit_telemetry)

    @property
    def circuit_state(self) -> str:
        if self._circuit_state == "OPEN":
            if time.time() - self._circuit_opened_at > self._circuit_cooldown_seconds:
                self._circuit_state = "HALF_OPEN"
                logger.info("[OpenRouterCircuitBreaker] Circuit transitioned from OPEN -> HALF_OPEN after cooldown.")
        return self._circuit_state

    @property
    def enabled(self) -> bool:
        return _openrouter_enabled()

    def generate_text(
        self,
        *,
        prompt: str,
        role: AgentModelRole | str,
        caller_name: str,
        preferred_model: str = "",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        request_timeout: float | tuple[float, float] | None = None,
        system: str | None = None,
        model_candidates: Iterable[str] | None = None,
        response_format: dict[str, Any] | None = None,
        expect_json: bool = False,
    ) -> OpenRouterTextResponse:
        if not self.enabled:
            raise RuntimeError("OpenRouter is not enabled or API keys are missing")

        if self.circuit_state == "OPEN":
            raise OpenRouterCircuitOpenError("OpenRouter circuit is OPEN due to rate limits (429)")

        models = list(model_candidates or get_openrouter_model_candidates(role, preferred_model=preferred_model))
        if not models:
            raise RuntimeError("No OpenRouter model candidates available")

        api_keys = get_openrouter_api_keys()
        if not api_keys:
            raise RuntimeError("No OpenRouter API keys available")

        last_exc: Exception | None = None
        for model in models:
            for key_index, api_key in enumerate(api_keys[: self.max_keys_per_model]):
                try:
                    response = self._post_chat_completion(
                        api_key=api_key,
                        model=model,
                        prompt=prompt,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        request_timeout=request_timeout,
                        system=system,
                        response_format=response_format,
                    )
                    text = str(response.get("text", "") or "")
                    if expect_json:
                        cleaned = _clean_json_text(text)
                        if cleaned is None:
                            raise OpenRouterModelError("non_json_response")
                        text = cleaned
                    metadata = dict(response.get("metadata", {}))
                    metadata.update(
                        {
                            "provider": "openrouter",
                            "selected_model": model,
                            "caller_name": caller_name,
                            "role": str(role),
                        }
                    )
                    if self._circuit_state == "HALF_OPEN":
                        self.reset_circuit()
                        logger.info("[OpenRouterCircuitBreaker] Half-open request succeeded; circuit reset to CLOSED.")
                    return OpenRouterTextResponse(text=text, metadata=metadata)
                except OpenRouterCircuitOpenError:
                    raise
                except OpenRouterRateLimitError as exc:
                    last_exc = exc
                    logger.warning("OpenRouter rate limit for %s with key slot %d: %s", model, key_index, exc)
                    if key_index + 1 >= len(api_keys[: self.max_keys_per_model]):
                        self.open_circuit(status_code=429, message=str(exc))
                        raise OpenRouterCircuitOpenError(f"status=429 {exc}") from exc
                    continue
                except OpenRouterRetryableError as exc:
                    last_exc = exc
                    logger.warning("OpenRouter retryable failure for %s with key slot %d: %s", model, key_index, exc)
                    continue
                except OpenRouterModelError as exc:
                    last_exc = exc
                    logger.warning("OpenRouter model error for %s: %s", model, exc)
                    break
                except Exception as exc:
                    last_exc = exc
                    logger.warning("OpenRouter call failed for %s with key slot %d: %s", model, key_index, exc)
                    continue

        if last_exc is not None:
            raise last_exc
        raise RuntimeError("OpenRouter request failed without a specific exception")

    def generate_chat(
        self,
        *,
        messages: list[dict[str, Any]],
        role: AgentModelRole | str = AgentModelRole.DEFAULT_REASONING,
        caller_name: str = "openrouter_chat",
        preferred_model: str = "",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        request_timeout: float | tuple[float, float] | None = None,
        model_candidates: Iterable[str] | None = None,
        response_format: dict[str, Any] | None = None,
        reasoning_enabled: bool = True,
    ) -> OpenRouterTextResponse:
        """Execute a multi-turn chat completion preserving reasoning_details across turns."""
        if not self.enabled:
            raise RuntimeError("OpenRouter is not enabled or API keys are missing")

        models = list(model_candidates or get_openrouter_model_candidates(role, preferred_model=preferred_model))
        if not models:
            raise RuntimeError("No OpenRouter model candidates available")

        api_keys = get_openrouter_api_keys()
        if not api_keys:
            raise RuntimeError("No OpenRouter API keys available")

        last_exc: Exception | None = None
        for model in models:
            for key_index, api_key in enumerate(api_keys[: self.max_keys_per_model]):
                try:
                    response = self._post_chat_completion(
                        api_key=api_key,
                        model=model,
                        messages=messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        request_timeout=request_timeout,
                        response_format=response_format,
                        reasoning_enabled=reasoning_enabled,
                    )
                    text = str(response.get("text", "") or "")
                    metadata = dict(response.get("metadata", {}))
                    metadata.update(
                        {
                            "provider": "openrouter",
                            "selected_model": model,
                            "caller_name": caller_name,
                            "role": str(role),
                        }
                    )
                    return OpenRouterTextResponse(text=text, metadata=metadata)
                except OpenRouterCircuitOpenError:
                    raise
                except OpenRouterRateLimitError as exc:
                    last_exc = exc
                    logger.warning("OpenRouter rate limit for %s with key slot %d: %s", model, key_index, exc)
                    if key_index + 1 >= len(api_keys[: self.max_keys_per_model]):
                        self.open_circuit(status_code=429, message=str(exc))
                        raise OpenRouterCircuitOpenError(f"status=429 {exc}") from exc
                    continue
                except OpenRouterRetryableError as exc:
                    last_exc = exc
                    logger.warning("OpenRouter retryable failure for %s with key slot %d: %s", model, key_index, exc)
                    continue
                except OpenRouterModelError as exc:
                    last_exc = exc
                    logger.warning("OpenRouter model error for %s: %s", model, exc)
                    break
                except Exception as exc:
                    last_exc = exc
                    logger.warning("OpenRouter call failed for %s with key slot %d: %s", model, key_index, exc)
                    continue

        if last_exc is not None:
            raise last_exc
        raise RuntimeError("OpenRouter request failed without a specific exception")

    def _post_chat_completion(
        self,
        *,
        api_key: str,
        model: str,
        prompt: str = "",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        request_timeout: float | tuple[float, float] | None = None,
        system: str | None = None,
        response_format: dict[str, Any] | None = None,
        messages: list[dict[str, Any]] | None = None,
        reasoning_enabled: bool = True,
        stream: bool = False,
    ) -> dict[str, Any]:
        if messages is None:
            msgs: list[dict[str, Any]] = []
            if system:
                msgs.append({"role": "system", "content": system})
            msgs.append({"role": "user", "content": prompt})
        else:
            msgs = list(messages)

        payload: dict[str, Any] = {
            "model": model,
            "messages": msgs,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        if reasoning_enabled:
            payload["reasoning"] = {"enabled": True}
        if response_format is not None:
            payload["response_format"] = response_format
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        url = f"{self.base_url}/chat/completions"
        start = time.time()
        effective_timeout = float(request_timeout if request_timeout is not None else self.timeout)
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=effective_timeout,
        )
        elapsed = round(time.time() - start, 3)
        if response.status_code >= 400:
            payload_data = _safe_json(response)
            message = _normalize_error_message(payload_data) or response.text[:500]
            if response.status_code in {400, 404} and _looks_like_model_error(message):
                raise OpenRouterModelError(message)
            if response.status_code == 429 or "rate limit" in message.lower() or "free-models-per-day" in message.lower():
                raise OpenRouterRateLimitError(f"status=429 {message}")
            if response.status_code in {401, 403, 402}:
                raise OpenRouterRetryableError(f"status={response.status_code} {message}")
            raise RuntimeError(f"OpenRouter request failed with status {response.status_code}: {message}")

        data = response.json()
        if not isinstance(data, dict):
            raise OpenRouterRetryableError("Invalid response JSON from OpenRouter")

        if "error" in data:
            error_data = data["error"]
            err_msg = _normalize_error_message(data) or str(error_data)
            err_code = error_data.get("code") if isinstance(error_data, dict) else None
            logger.warning("OpenRouter payload error for %s (code=%s): %s", model, err_code, err_msg)
            if err_code == 429 or any(
                h in err_msg.lower()
                for h in ("rate limit", "rate-limit", "free-models-per-day")
            ):
                raise OpenRouterRateLimitError(f"code={err_code} {err_msg}")
            if err_code in {500, 502, 503, 504} or any(
                h in err_msg.lower()
                for h in ("overloaded", "resourceexhausted", "capacity", "timeout")
            ):
                raise OpenRouterRetryableError(f"code={err_code} {err_msg}")
            if _looks_like_model_error(err_msg):
                raise OpenRouterModelError(err_msg)
            raise OpenRouterRetryableError(f"code={err_code} {err_msg}")

        text = ""
        choices = data.get("choices") or []
        msg_obj: dict[str, Any] = {}
        if choices:
            msg_obj = choices[0].get("message") or {}
            text = str(msg_obj.get("content", "") or "")
        usage = data.get("usage", {}) if isinstance(data.get("usage"), dict) else {}
        return {
            "text": text,
            "metadata": {
                "elapsed_seconds": elapsed,
                "raw_usage": usage,
                "reasoning_tokens": usage.get("completion_tokens_details", {}).get("reasoning_tokens"),
                "reasoning_details": msg_obj.get("reasoning_details"),
                "reasoning": msg_obj.get("reasoning"),
            },
        }


def _safe_json(response: requests.Response) -> dict[str, Any] | None:
    try:
        payload = response.json()
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _looks_like_model_error(message: str) -> bool:
    lowered = message.lower()
    return any(
        hint in lowered
        for hint in (
            "model",
            "not found",
            "unsupported",
            "invalid",
            "does not exist",
            "unavailable",
        )
    )


def _clean_json_text(raw: str) -> str | None:
    text = raw.strip()
    if not text:
        return None
    # Strip thinking blocks
    text = re.sub(r"<thought>.*?</thought>", "", text, flags=re.DOTALL).strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    # Strip markdown code fences (```json ... ``` or ``` ... ```)
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s*```$", "", text).strip()
    try:
        json.loads(text)
        return text
    except Exception:
        pass

    # Find first balanced { ... }
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        try:
            json.loads(candidate)
            return candidate
        except Exception:
            pass
    return None


def _is_json_text(raw: str) -> bool:
    return _clean_json_text(raw) is not None
