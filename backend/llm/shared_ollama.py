from __future__ import annotations

import logging
import os
import re
import time
import json
from dataclasses import dataclass, field
from typing import Any

import requests

# ---------------------------------------------------------------------------
# Keep-warm configuration (Fix H1/H2)
# ---------------------------------------------------------------------------
# Set VIXANA_DISABLE_KEEPWARM=1 to skip the pre-call VRAM probe (e.g. tests).
# NOTE: checked at call time (not import time) so monkeypatch.setenv works.
# Minimum VRAM bytes that must be resident to skip warmup (~1 MB sentinel).
_MIN_VRAM_BYTES = 1_000_000
# Timeout for the /api/ps probe — fast, non-blocking.
_PS_PROBE_TIMEOUT = 3.0
# Warmup prompt: minimal 1-token request to force weights into VRAM.
_WARMUP_PROMPT = "1"

from .model_router import (
    AgentModelRequest,
    AgentModelRole,
    get_default_reasoning_model,
    get_local_coder_fallback_model,
    get_local_reasoning_fallback_model,
    get_openrouter_schema_model_candidates,
    match_available_ollama_model,
    resolve_agent_model,
)
from .openrouter_client import OpenRouterClient
from .zenmux_client import ZenmuxClient

logger = logging.getLogger(__name__)

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
_ZENMUX_PREFIXES = ("z-ai/", "glm-", "z-ai")
_OPENROUTER_PREFIXES = (
    "nvidia/",
    "qwen/",
    "google/",
    "cohere/",
    "openai/",
    "nousresearch/",
    "poolside/",
)
STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY = "structured_output_diagnostics"
STRUCTURED_OUTPUT_DIAGNOSTIC_MESSAGE_MAX_CHARS = 500
STRUCTURED_OUTPUT_DIAGNOSTIC_RAW_MAX_CHARS = 1_000
# Per-request context window for local inference.  This deliberately stays
# below the smallest installed model window (32,768) to limit KV-cache VRAM.
# 5120 tokens keeps qwen3:4b (2.6GB weights + 0.5GB KV = 3.1GB) safely within the 4.0GB VRAM ceiling.
OLLAMA_REQUEST_NUM_CTX_TOKENS = int(os.getenv("VIXANA_OLLAMA_NUM_CTX", "5120"))


def strip_hidden_reasoning(raw: str) -> str:
    cleaned = re.sub(r"<thought>.*?</thought>", "", raw, flags=re.DOTALL).strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
    return cleaned


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def get_available_ollama_models(ollama_url: str = DEFAULT_OLLAMA_URL, timeout: float = 5.0) -> list[str]:
    tags_url = ollama_url.replace("/api/generate", "/api/tags")
    try:
        response = requests.get(tags_url, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        return [model.get("name", "") for model in payload.get("models", []) if model.get("name")]
    except Exception:
        return []


def _is_model_warm_in_vram(model_name: str, ollama_url: str = DEFAULT_OLLAMA_URL) -> bool:
    """Check /api/ps — return True only if the model has size_vram > _MIN_VRAM_BYTES."""
    ps_url = ollama_url.replace("/api/generate", "/api/ps")
    try:
        resp = requests.get(ps_url, timeout=_PS_PROBE_TIMEOUT)
        resp.raise_for_status()
        models = resp.json().get("models", [])
        for m in models:
            name = (m.get("name") or "").strip()
            # Match by base name (strip :latest / :tag variants)
            if name.split(":")[0] == model_name.split(":")[0] or name == model_name:
                vram = int(m.get("size_vram") or 0)
                return vram >= _MIN_VRAM_BYTES
    except Exception:
        pass
    return False


def _ensure_model_warm(
    model_name: str,
    ollama_url: str = DEFAULT_OLLAMA_URL,
    timeout: float | tuple[float, float] | None = None,
) -> None:
    """
    Pre-call VRAM probe (Fix H1/H2).

    If the model is not currently resident in VRAM (size_vram < 1 MB), fire a
    minimal 1-token warmup request so the real agent call doesn't pay a silent
    cold-load penalty of ~100 seconds.

    The warmup itself takes ~9-10 seconds on a 4GB card; that cost is logged
    explicitly so it's visible in timing traces, not buried inside agent calls.

    Disabled by setting VIXANA_DISABLE_KEEPWARM=1 (e.g. for unit tests).
    """
    if os.getenv("VIXANA_DISABLE_KEEPWARM", "0").strip() in {"1", "true", "yes"}:
        return
    if _is_model_warm_in_vram(model_name, ollama_url):
        return
    logger.info(
        "[KeepWarm] Model '%s' is not resident in VRAM — issuing warmup request before agent call.",
        model_name,
    )
    warmup_start = time.time()
    try:
        requests.post(
            ollama_url,
            json={
                "model": model_name,
                "prompt": _WARMUP_PROMPT,
                "stream": False,
                "think": False,
                "keep_alive": "60m",
                "options": {"num_predict": 1, "num_ctx": 128},
            },
            # Warmup is part of the caller's request budget.  A 120-second
            # cold-load here used to make an otherwise bounded agent call
            # appear frozen before the actual request even started.
            timeout=_bounded_warmup_timeout(timeout),
        )
    except Exception as exc:
        logger.warning("[KeepWarm] Warmup request for '%s' failed: %s", model_name, exc)
    finally:
        logger.info(
            "[KeepWarm] Model '%s' warmup complete in %.1fs.",
            model_name,
            time.time() - warmup_start,
        )


def _bounded_warmup_timeout(timeout: float | tuple[float, float] | None) -> float:
    """Return a finite warmup budget compatible with requests' timeout API."""
    if isinstance(timeout, tuple):
        requested = timeout[-1]
    elif timeout is None:
        requested = 20.0
    else:
        requested = timeout
    try:
        return max(1.0, min(float(requested), 20.0))
    except (TypeError, ValueError):
        return 20.0


def _is_zenmux_model(model_name: str) -> bool:
    normalized = (model_name or "").strip().lower()
    return normalized.startswith(_ZENMUX_PREFIXES)


def _is_openrouter_model(model_name: str) -> bool:
    normalized = (model_name or "").strip().lower()
    return normalized.startswith(_OPENROUTER_PREFIXES)


def _normalize_type_hint(type_hint: str) -> str:
    return str(type_hint or "").split("—", 1)[0].split("-", 1)[0].strip().lower()


def _schema_for_type_hint(type_hint: str) -> dict[str, Any]:
    normalized = _normalize_type_hint(type_hint)
    if normalized.startswith("list["):
        inner = normalized[5:-1].strip() if normalized.endswith("]") else "string"
        if inner in {"dict", "object"}:
            return {"type": "array", "items": {"type": "object"}}
        if inner in {"str", "string"}:
            return {"type": "array", "items": {"type": "string"}}
        if inner in {"int", "integer"}:
            return {"type": "array", "items": {"type": "integer"}}
        if inner in {"float", "number"}:
            return {"type": "array", "items": {"type": "number"}}
        if inner in {"bool", "boolean"}:
            return {"type": "array", "items": {"type": "boolean"}}
        return {"type": "array", "items": {"type": "object"}}
    if normalized in {"dict", "object"}:
        return {"type": "object"}
    if normalized in {"bool", "boolean"}:
        return {"type": "boolean"}
    if normalized in {"int", "integer"}:
        return {"type": "integer"}
    if normalized in {"float", "number"}:
        return {"type": "number"}
    return {"type": "string"}


def build_json_schema_from_response_schema(response_schema: dict[str, str]) -> dict[str, Any]:
    properties = {
        str(key): _schema_for_type_hint(value)
        for key, value in (response_schema or {}).items()
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties.keys()),
        "additionalProperties": True,
    }


@dataclass
class OllamaTextResponse:
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


class StructuredOutputUnparseableError(ValueError):
    """A structured response arrived but could not be parsed as JSON.

    The raw response is deliberately attached so the caller that owns the
    diagnostics buffer can retain bounded evidence without changing the
    request/fallback behavior in this client.
    """

    def __init__(self, raw_response: str) -> None:
        self.raw_response = raw_response
        super().__init__("non_json_response")


def _truncate_structured_diagnostic(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return f"{value[: max(0, limit - 3)]}..."


def _structured_output_failure_category(exc: Exception) -> str:
    """Classify a swallowed schema-attempt failure from its actual evidence."""
    if isinstance(exc, requests.Timeout):
        return "timeout"
    if isinstance(exc, requests.ConnectionError):
        return "transport_unreachable"

    response = getattr(exc, "response", None)
    if response is None:
        return "unknown"

    status_code = getattr(response, "status_code", None)
    if status_code == 404:
        return "model_not_found"

    # The request URL is not evidence that the server rejected the schema.
    # A format rejection requires a response body that identifies the rejected
    # parameter; all other received-but-ambiguous responses remain unknown.
    raw_response = str(getattr(response, "text", "") or "").lower()
    if isinstance(status_code, int) and 400 <= status_code < 500 and any(
        parameter in raw_response for parameter in ("format", "schema")
    ):
        return "format_unsupported"
    return "unknown"


def _structured_output_failure_diagnostic(exc: Exception) -> dict[str, str]:
    """Serialize a schema-attempt failure swallowed by the generate fallback."""
    response = getattr(exc, "response", None)
    raw_response = str(getattr(response, "text", "") or "")
    return {
        "category": _structured_output_failure_category(exc),
        "exception_type": type(exc).__name__,
        "message": _truncate_structured_diagnostic(
            str(exc), STRUCTURED_OUTPUT_DIAGNOSTIC_MESSAGE_MAX_CHARS
        ),
        "raw_response": _truncate_structured_diagnostic(
            raw_response, STRUCTURED_OUTPUT_DIAGNOSTIC_RAW_MAX_CHARS
        ),
    }


class SharedOllamaClient:
    def __init__(self, ollama_url: str = DEFAULT_OLLAMA_URL, timeout: float | None = None) -> None:
        if timeout is None:
            from .timeout_policy import get_timeout_policy
            timeout = get_timeout_policy().get_config().timeout_seconds
        self.ollama_url = ollama_url
        self.timeout = timeout
        self.openrouter_client = OpenRouterClient(timeout=timeout)
        self.zenmux_client = ZenmuxClient(timeout=timeout)

    def generate_text(
        self,
        *,
        prompt: str,
        role: AgentModelRole | str,
        caller_name: str,
        preferred_model: str = "",
        fallback_model: str = "",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        thinking_requested: bool | None = None,
        request_timeout: float | tuple[float, float] | None = None,
        expect_json: bool = False,
        json_schema: dict[str, Any] | None = None,
    ) -> OllamaTextResponse:
        available_models = get_available_ollama_models(self.ollama_url)
        decision = resolve_agent_model(
            AgentModelRequest(
                role=role,
                caller_name=caller_name,
                preferred_model=preferred_model,
            ),
            available_models=available_models,
        )
        # Default OFF.  Thinking is not free: it is generated, re-fed as prompt and
        # then answered, so it costs the output budget twice over and dominates
        # latency.  Measured over 48 calls on the real Stage 4 schema
        # (docs/aip/P8_JSON_PARSE_FAILURE_PRECOMMITMENT.md): identical 12/12 parse
        # success with thinking off, at 4.8s median against 112.6s with it on --
        # 23.5x cheaper for the same result.  Set VIXANA_ENABLE_THINKING=1 to
        # restore it; AGENT_OUTPUT_RESERVE_TOKENS is sized to cover that case.
        think_requested = _env_flag("VIXANA_ENABLE_THINKING", False) if thinking_requested is None else bool(thinking_requested)
        warnings = list(decision.warnings)
        selected_is_openrouter = _is_openrouter_model(decision.selected_model)
        selected_is_zenmux = _is_zenmux_model(decision.selected_model)
        selected_is_remote = selected_is_openrouter or selected_is_zenmux

        if self.openrouter_client.enabled and selected_is_openrouter:
            try:
                model_candidates = None
                if expect_json:
                    model_candidates = get_openrouter_schema_model_candidates()
                    if decision.selected_model:
                        if decision.selected_model in model_candidates:
                            model_candidates.remove(decision.selected_model)
                        model_candidates.insert(0, decision.selected_model)
                openrouter_response = self.openrouter_client.generate_text(
                    prompt=prompt,
                    role=decision.role,
                    caller_name=caller_name,
                    preferred_model=decision.selected_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    request_timeout=request_timeout,
                    response_format={"type": "json_object"} if expect_json else None,
                    expect_json=expect_json,
                    model_candidates=model_candidates,
                )
                return OllamaTextResponse(
                    text=strip_hidden_reasoning(str(openrouter_response.text or "")),
                    metadata={
                        "thinking_enabled": think_requested,
                        "thinking_requested": think_requested,
                        "thinking_supported": None,
                        "thinking_trace_stored": False,
                        "fallback_used": False,
                        "selected_model": openrouter_response.metadata.get("selected_model", decision.selected_model),
                        "elapsed_seconds": float(openrouter_response.metadata.get("elapsed_seconds", 0.0) or 0.0),
                        "caller_name": caller_name,
                        "role": decision.role,
                        "warnings": warnings,
                        "provider": openrouter_response.metadata.get("provider", "openrouter"),
                        "reasoning_tokens": openrouter_response.metadata.get("reasoning_tokens"),
                        "reasoning_details": openrouter_response.metadata.get("reasoning_details"),
                        "reasoning": openrouter_response.metadata.get("reasoning"),
                    },
                )
            except Exception as exc:
                warnings.append(f"OpenRouter call failed for model '{decision.selected_model}': {exc}")
                logger.warning("OpenRouter call failed for %s: %s", decision.selected_model, exc)

        remote_model_enabled = selected_is_remote

        if selected_is_zenmux and self.zenmux_client.enabled:
            try:
                zenmux_response = self.zenmux_client.generate_text(
                    prompt=prompt,
                    model=decision.selected_model or get_default_reasoning_model(),
                    temperature=temperature,
                    max_tokens=max_tokens,
                    request_timeout=request_timeout,
                )
                return OllamaTextResponse(
                    text=strip_hidden_reasoning(str(zenmux_response.text or "")),
                    metadata={
                        "thinking_enabled": think_requested,
                        "thinking_requested": think_requested,
                        "thinking_supported": None,
                        "thinking_trace_stored": False,
                        "fallback_used": False,
                        "selected_model": zenmux_response.metadata.get("selected_model", decision.selected_model),
                        "elapsed_seconds": float(zenmux_response.metadata.get("elapsed_seconds", 0.0) or 0.0),
                        "caller_name": caller_name,
                        "role": decision.role,
                        "warnings": warnings,
                        "provider": zenmux_response.metadata.get("provider", "zenmux"),
                    },
                )
            except Exception as exc:
                warnings.append(f"ZenMux call failed for model '{decision.selected_model}': {exc}")
                logger.warning("ZenMux call failed for %s: %s", decision.selected_model, exc)

        matched_selected = match_available_ollama_model(decision.selected_model, available_models)
        candidates: list[str] = []
        if remote_model_enabled:
            fallback_local = (
                fallback_model
                or (get_local_coder_fallback_model() if decision.role in {"code_generation", "code_repair", "test_generation", "refactor_planning", "integration_debugging"} else get_local_reasoning_fallback_model())
            ).strip()
            if fallback_local and fallback_local not in candidates:
                candidates.append(fallback_local)
        for model in [matched_selected, fallback_model]:
            model = (model or "").strip()
            if remote_model_enabled and (_is_zenmux_model(model) or _is_openrouter_model(model)):
                continue
            if model and model not in candidates:
                candidates.append(model)

        if available_models and matched_selected not in available_models and not remote_model_enabled:
            warnings.append(
                f"Selected model '{matched_selected}' is not currently reported by Ollama; attempting fallback behavior."
            )
            for model in available_models:
                model = model.strip()
                if model and model not in candidates:
                    candidates.append(model)

        last_exc: Exception | None = None
        structured_output_diagnostics: list[dict[str, str]] = []
        for index, model in enumerate(candidates):
            if not model:
                continue
            try:
                payload, text, supported = self._request_local_text(
                    model=model,
                    prompt=prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    think=think_requested,
                    timeout=request_timeout,
                    expect_json=expect_json,
                    json_schema=json_schema,
                    warnings=warnings,
                    structured_output_diagnostics=structured_output_diagnostics,
                )
                if expect_json and not _is_json_text(text):
                    warnings.append(f"Model '{model}' returned non-JSON output for a structured request.")
                    last_exc = StructuredOutputUnparseableError(text)
                    continue
                if think_requested and supported is None:
                    warnings.append(
                        f"Model '{model}' accepted thinking mode but did not return an explicit thinking field."
                    )
                metadata = self._metadata(
                        caller_name=caller_name,
                        role=decision.role,
                        selected_model=model,
                        elapsed_seconds=float(payload.get("_elapsed_seconds", 0.0) or 0.0),
                        warnings=warnings,
                        thinking_requested=think_requested,
                        thinking_enabled=bool(think_requested),
                        thinking_supported=supported,
                        fallback_used=bool(decision.fallback_used or index > 0),
                )
                metadata[STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY] = list(structured_output_diagnostics)
                return OllamaTextResponse(
                    text=text,
                    metadata=metadata,
                )
            except Exception as exc:
                last_exc = exc
                if think_requested:
                    warnings.append(
                        f"Thinking mode failed for model '{model}'; retrying without thinking mode."
                    )
                    try:
                        payload, text, _ = self._request_local_text(
                            model=model,
                            prompt=prompt,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            think=False,
                            timeout=request_timeout,
                            expect_json=expect_json,
                            json_schema=json_schema,
                            warnings=warnings,
                            structured_output_diagnostics=structured_output_diagnostics,
                        )
                        metadata = self._metadata(
                                caller_name=caller_name,
                                role=decision.role,
                                selected_model=model,
                                elapsed_seconds=float(payload.get("_elapsed_seconds", 0.0) or 0.0),
                                warnings=warnings + [f"Thinking mode unsupported or unavailable for model '{model}'."],
                                thinking_requested=True,
                                thinking_enabled=False,
                                thinking_supported=False,
                                # Retrying without thinking IS a fallback even on first candidate,
                                # because the request's thinking requirement was not satisfied.
                                fallback_used=True,
                        )
                        metadata[STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY] = list(structured_output_diagnostics)
                        return OllamaTextResponse(
                            text=text,
                            metadata=metadata,
                        )
                    except Exception as fallback_exc:
                        last_exc = fallback_exc
                continue

        if last_exc is not None:
            if structured_output_diagnostics:
                setattr(
                    last_exc,
                    STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY,
                    list(structured_output_diagnostics),
                )
            raise last_exc
        raise RuntimeError("No Ollama model candidate was available for this request.")

    def _request_local_text(
        self,
        *,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        think: bool,
        timeout: float | tuple[float, float] | None,
        expect_json: bool,
        json_schema: dict[str, Any] | None,
        warnings: list[str],
        structured_output_diagnostics: list[dict[str, str]] | None = None,
    ) -> tuple[dict[str, Any], str, bool | None]:
        # Fix H1/H2: ensure the target model is VRAM-resident before the real
        # inference request. If it was evicted (size_vram == 0), a warmup call
        # is issued first so cold-load cost is explicit in logs, not hidden.
        _ensure_model_warm(model, self.ollama_url, timeout=timeout)
        if expect_json and json_schema:
            try:
                payload = self._post_chat_structured(
                    model=model,
                    prompt=prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    think=think,
                    timeout=timeout,
                    json_schema=json_schema,
                )
                text = strip_hidden_reasoning(str(payload.get("response", "") or ""))
                if text and (not expect_json or _is_json_text(text)):
                    supported = True if "thinking" in payload else None
                    return payload, text, supported
                if text:
                    warnings.append(f"Structured Ollama response for model '{model}' was malformed; using generate fallback.")
                else:
                    warnings.append(f"Structured Ollama response for model '{model}' was empty; using generate fallback.")
            except Exception as exc:
                # The existing generate fallback intentionally continues, but this
                # schema-attempt failure must survive it with its evidence-based
                # category so callers do not report a false zero.
                if structured_output_diagnostics is not None:
                    structured_output_diagnostics.append(
                        _structured_output_failure_diagnostic(exc)
                    )
                if _structured_output_failure_category(exc) == "format_unsupported":
                    warnings.append(f"Structured Ollama output unsupported for model '{model}'; using generate fallback.")
                else:
                    warnings.append(f"Structured Ollama output failed for model '{model}': {exc}. Falling back to generate.")

        payload = self._post_generate(
            model=model,
            prompt=prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            think=think,
            timeout=timeout,
        )
        text = strip_hidden_reasoning(str(payload.get("response", "") or ""))
        supported = True if "thinking" in payload else None
        return payload, text, supported

    def _post_generate(
        self,
        *,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        think: bool,
        timeout: float | tuple[float, float] | None,
    ) -> dict[str, Any]:
        request_payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": think,
            "keep_alive": "60m",
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": OLLAMA_REQUEST_NUM_CTX_TOKENS,
            },
        }
        start = time.time()
        response = requests.post(
            self.ollama_url,
            json=request_payload,
            timeout=timeout if timeout is not None else self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        payload["_elapsed_seconds"] = round(time.time() - start, 3)
        return payload

    def _post_chat_structured(
        self,
        *,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        think: bool,
        timeout: float | tuple[float, float] | None,
        json_schema: dict[str, Any],
    ) -> dict[str, Any]:
        request_payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": think,
            "keep_alive": "60m",
            "format": json_schema,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": OLLAMA_REQUEST_NUM_CTX_TOKENS,
            },
        }
        start = time.time()
        response = requests.post(
            self.ollama_url.replace("/api/generate", "/api/chat"),
            json=request_payload,
            timeout=timeout if timeout is not None else self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
        text = str(message.get("content", "") or "")
        payload["response"] = text
        payload["_elapsed_seconds"] = round(time.time() - start, 3)
        return payload

    def _metadata(
        self,
        *,
        caller_name: str,
        role: str,
        selected_model: str,
        elapsed_seconds: float,
        warnings: list[str],
        thinking_requested: bool,
        thinking_enabled: bool,
        thinking_supported: bool | None,
        fallback_used: bool,
    ) -> dict[str, Any]:
        return {
            "thinking_enabled": thinking_enabled,
            "thinking_requested": thinking_requested,
            "thinking_supported": thinking_supported,
            "thinking_trace_stored": False,
            "fallback_used": fallback_used,
            "selected_model": selected_model,
            "elapsed_seconds": elapsed_seconds,
            "caller_name": caller_name,
            "role": role,
            "warnings": warnings,
            "provider": "ollama",
        }


def _is_json_text(raw: str) -> bool:
    text = raw.strip()
    if not text:
        return False
    if text.startswith("```"):
        text = text.strip("`")
    try:
        json.loads(text)
        return True
    except Exception:
        return False
