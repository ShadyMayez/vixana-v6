"""Unified Ollama LLM interface for all V4 agents.

Every V4 agent calls the LLM through this module. It handles:
- Structured JSON prompt formatting
- Response extraction (stripping <thought> tags, finding JSON)
- Retries with exponential backoff
- Model fallback (Qwen3 → Phi4-mini)
- Timeout protection
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections import Counter, deque
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

import jsonschema
import requests

from backend.llm import (
    AgentModelRole,
    SharedOllamaClient,
    STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY,
    StructuredOutputUnparseableError,
    build_json_schema_from_response_schema,
    get_default_reasoning_model,
    get_local_reasoning_fallback_model,
    get_timeout_policy,
)

logger = logging.getLogger(__name__)

DEFAULT_MODEL = get_default_reasoning_model()
FALLBACK_MODEL = get_local_reasoning_fallback_model()
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_TIMEOUT = get_timeout_policy().get_config().timeout_seconds
MAX_RETRIES = get_timeout_policy().get_config().max_retries
STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT = 5
STRUCTURED_RAW_RESPONSE_MAX_CHARS = 1_000
STRUCTURED_FAILURE_MESSAGE_MAX_CHARS = 500

UNAVAILABLE_MODELS: set[str] = set()
LAST_ACTIVE_MODEL: str = ""


class StructuredFailureCategory(str, Enum):
    """Closed vocabulary for failures this stack can actually observe."""

    TRANSPORT_UNREACHABLE = "transport_unreachable"
    MODEL_NOT_FOUND = "model_not_found"
    TIMEOUT = "timeout"
    FORMAT_UNSUPPORTED = "format_unsupported"
    RESPONSE_UNPARSEABLE = "response_unparseable"
    SCHEMA_INVALID = "schema_invalid"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class StructuredFailureRecord:
    model: str
    attempt_index: int
    category: StructuredFailureCategory
    exception_type: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "attempt_index": self.attempt_index,
            "category": self.category.value,
            "exception_type": self.exception_type,
            "message": self.message,
        }


def _truncate_diagnostic_text(value: str, limit: int) -> str:
    """Bound diagnostics without concealing that a value was truncated."""
    if len(value) <= limit:
        return value
    return f"{value[: max(0, limit - 3)]}..."


def _http_status(exc: requests.HTTPError) -> int | None:
    response = exc.response
    return response.status_code if response is not None else None


def _is_format_or_schema_rejection(exc: requests.HTTPError) -> bool:
    """Require a received 4xx response that identifies the rejected parameter."""
    response = exc.response
    if response is None:
        return False
    status_code = _http_status(exc)
    if status_code is None or not 400 <= status_code < 500:
        return False
    body = str(getattr(response, "text", "") or "").lower()
    return "format" in body or "schema" in body


def _classify_structured_failure(exc: Exception) -> StructuredFailureCategory:
    """Classify only exception properties available at this request boundary."""
    if isinstance(exc, StructuredOutputUnparseableError):
        return StructuredFailureCategory.RESPONSE_UNPARSEABLE
    if isinstance(exc, json.JSONDecodeError):
        return StructuredFailureCategory.RESPONSE_UNPARSEABLE
    if isinstance(exc, requests.Timeout):
        return StructuredFailureCategory.TIMEOUT
    if isinstance(exc, requests.ConnectionError):
        return StructuredFailureCategory.TRANSPORT_UNREACHABLE
    if isinstance(exc, requests.HTTPError):
        status_code = _http_status(exc)
        if status_code == 404:
            return StructuredFailureCategory.MODEL_NOT_FOUND
        if _is_format_or_schema_rejection(exc):
            return StructuredFailureCategory.FORMAT_UNSUPPORTED
    return StructuredFailureCategory.UNKNOWN


def _raw_response_from_exception(exc: Exception) -> str:
    if isinstance(exc, StructuredOutputUnparseableError):
        return exc.raw_response
    if isinstance(exc, json.JSONDecodeError):
        return exc.doc
    return ""


def evict_ollama_model(model_name: str, ollama_url: str = OLLAMA_URL, timeout: float = 3.0) -> bool:
    """Send keep_alive='0s' to unload a model from VRAM and poll /api/ps until cleared."""
    if not model_name:
        return True
    try:
        requests.post(
            ollama_url,
            json={"model": model_name, "keep_alive": "0s"},
            timeout=timeout,
        )
    except Exception as exc:
        logger.debug("Failed to send unload request for model %s: %s", model_name, exc)

    # Poll /api/ps up to 3 seconds
    ps_url = ollama_url.replace("/api/generate", "/api/ps")
    start_t = time.time()
    while time.time() - start_t < 3.0:
        try:
            res = requests.get(ps_url, timeout=1.0)
            if res.status_code == 200:
                data = res.json()
                models = [m.get("name", "") for m in data.get("models", [])]
                if not any(model_name in m for m in models):
                    logger.info("[ModelSwap] Successfully evicted model '%s' from VRAM.", model_name)
                    return True
        except Exception:
            break
        time.sleep(0.3)
    return False


def _validate_parsed_response(
    parsed: dict[str, Any],
    *,
    json_schema: dict[str, Any] | None,
    on_schema_invalid: Callable[[jsonschema.ValidationError], None] | None,
) -> dict[str, Any]:
    """Record schema mismatches while preserving the parser's existing return value."""
    if json_schema is None:
        return parsed
    try:
        jsonschema.validate(instance=parsed, schema=json_schema)
    except jsonschema.ValidationError as exc:
        if on_schema_invalid is not None:
            on_schema_invalid(exc)
    return parsed


def extract_json(
    raw: str,
    *,
    json_schema: dict[str, Any] | None = None,
    on_schema_invalid: Callable[[jsonschema.ValidationError], None] | None = None,
) -> dict[str, Any] | None:
    """Extract JSON from LLM output, stripping thought tags and markdown fences.

    Uses bracket-balanced extraction instead of greedy regex to correctly
    handle multi-JSON outputs and nested structures.
    """
    # Strip hidden reasoning blocks
    cleaned = re.sub(r"<thought>.*?</thought>", "", raw, flags=re.DOTALL).strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
    # Strip markdown code fences
    cleaned = re.sub(r"```json\s*", "", cleaned)
    cleaned = re.sub(r"```\s*", "", cleaned)

    # Try full cleaned string first
    try:
        return _validate_parsed_response(
            json.loads(cleaned),
            json_schema=json_schema,
            on_schema_invalid=on_schema_invalid,
        )
    except (json.JSONDecodeError, ValueError):
        pass

    # Bracket-balanced extraction: find the first complete JSON object
    for text in [cleaned, raw]:
        result = _extract_balanced_json(
            text,
            json_schema=json_schema,
            on_schema_invalid=on_schema_invalid,
        )
        if result is not None:
            return result

    return None


def _extract_balanced_json(
    text: str,
    *,
    json_schema: dict[str, Any] | None = None,
    on_schema_invalid: Callable[[jsonschema.ValidationError], None] | None = None,
) -> dict[str, Any] | None:
    """Find the first balanced {…} in text and parse it."""
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape = False

    for i in range(start, len(text)):
        ch = text[i]
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return _validate_parsed_response(
                        json.loads(text[start : i + 1]),
                        json_schema=json_schema,
                        on_schema_invalid=on_schema_invalid,
                    )
                except json.JSONDecodeError:
                    # This bracket pair wasn't valid JSON, try next
                    next_start = text.find("{", start + 1)
                    if next_start != -1:
                        return _extract_balanced_json(
                            text[next_start:],
                            json_schema=json_schema,
                            on_schema_invalid=on_schema_invalid,
                        )
                    return None
    return None


class OllamaBrain:
    """Unified LLM interface for V4 agents.

    Usage::

        brain = OllamaBrain(model_name=get_default_reasoning_model())
        result = brain.reason(
            system="You are an ML expert analyzing experiment results.",
            prompt="The model scored 72% accuracy. Here is the confusion matrix: ...",
            response_schema={"diagnosis": "str", "next_steps": "list[str]"},
        )
        # result = {"diagnosis": "Class imbalance...", "next_steps": [...]}
    """

    def __init__(
        self,
        model_name: str = "",
        ollama_url: str = OLLAMA_URL,
        timeout: float | None = None,
        fallback_model: str = FALLBACK_MODEL,
        max_retries: int | None = None,
    ) -> None:
        cfg = get_timeout_policy().get_config()
        self.model_name = model_name or DEFAULT_MODEL
        self.fallback_model = fallback_model
        self.ollama_url = ollama_url
        self.timeout = timeout if timeout is not None else cfg.timeout_seconds
        self.max_retries = max_retries if max_retries is not None else cfg.max_retries
        self.client = SharedOllamaClient(ollama_url=ollama_url, timeout=self.timeout)
        self.last_model_used: str = ""
        self.last_elapsed: float = 0.0
        self.total_calls: int = 0
        self.total_elapsed: float = 0.0
        self.structured_circuit_open: bool = False
        self.last_circuit_open_time: float = 0.0
        self.structured_failure_count: int = 0
        self.last_structured_failure_reason: dict[str, Any] | None = None
        self.structured_failure_attempts: list[dict[str, Any]] = []
        self.structured_failure_category_counts: Counter[str] = Counter()
        self.structured_raw_response_samples: deque[str] = deque(
            maxlen=STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT
        )
        self.structured_format_rejection_samples: deque[str] = deque(
            maxlen=STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT
        )
        self.structured_schema_invalid_samples: deque[str] = deque(
            maxlen=STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT
        )

    def reset_circuit_breaker(self) -> None:
        """Reset circuit breaker state and clear UNAVAILABLE_MODELS cache for a fresh stage."""
        self.structured_circuit_open = False
        self.last_circuit_open_time = 0.0
        self.structured_failure_count = 0
        self.last_structured_failure_reason = None
        self.structured_failure_attempts.clear()
        self.structured_failure_category_counts.clear()
        self.structured_raw_response_samples.clear()
        self.structured_format_rejection_samples.clear()
        self.structured_schema_invalid_samples.clear()
        UNAVAILABLE_MODELS.clear()
        logger.info("[OllamaBrain] Circuit breaker and UNAVAILABLE_MODELS cache reset for fresh stage execution.")

    def reason(
        self,
        *,
        system: str,
        prompt: str,
        response_schema: dict[str, str] | None = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        request_timeout: float | tuple[float, float] | None = None,
        model_override: str | None = None,
    ) -> dict[str, Any]:
        """Send a structured prompt to the LLM and extract JSON response."""
        global LAST_ACTIVE_MODEL

        if os.getenv("VIXANA_DETERMINISTIC_AGENTS") == "1":
            return self._deterministic_fallback(
                response_schema,
                error="deterministic_agents_mode",
                circuit_open=False,
            )

        if response_schema is not None and self.structured_circuit_open:
            if time.time() - self.last_circuit_open_time > 120.0:
                logger.info("OllamaBrain structured circuit cooldown expired; retrying LLM call.")
                self.structured_circuit_open = False
            else:
                logger.warning("OllamaBrain structured circuit is open; using deterministic fallback.")
                return self._deterministic_fallback(
                    response_schema,
                    error="structured_llm_circuit_open",
                    circuit_open=True,
                )

        full_prompt = self._build_prompt(system, prompt, response_schema)

        # Resolve primary target model
        target_model = model_override or self.model_name
        if target_model in UNAVAILABLE_MODELS:
            logger.warning(
                "[ModelRouting] Model '%s' is cached in UNAVAILABLE_MODELS; bypassing pre-flight to primary '%s'.",
                target_model,
                self.model_name,
            )
            target_model = self.model_name

        candidate_models = [target_model]
        if self.model_name not in candidate_models:
            candidate_models.append(self.model_name)
        if self.fallback_model not in candidate_models:
            candidate_models.append(self.fallback_model)

        for model in candidate_models:
            if model in UNAVAILABLE_MODELS:
                # Cached models suppress later attempts, so diagnostics observe only the
                # first failure per model until routing state is deliberately reset.
                continue

            # Model swap check: evict previous active model from VRAM if model changed
            if LAST_ACTIVE_MODEL and model != LAST_ACTIVE_MODEL:
                if not ("/" in model or "/" in LAST_ACTIVE_MODEL):
                    logger.info("[ModelSwap] Swapping active LLM from %s -> %s", LAST_ACTIVE_MODEL, model)
                    evict_ollama_model(LAST_ACTIVE_MODEL, self.ollama_url)
            LAST_ACTIVE_MODEL = model

            effective_timeout = request_timeout if request_timeout is not None else self.timeout
            for attempt in range(self.max_retries + 1):
                try:
                    result = self._call_ollama(
                        model=model,
                        prompt=full_prompt,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        expect_json=response_schema is not None,
                        response_schema=response_schema,
                        request_timeout=effective_timeout,
                        attempt_index=attempt,
                    )
                    if result is not None:
                        return result
                except requests.Timeout as exc:
                    self._record_structured_failure(
                        model=model,
                        attempt_index=attempt,
                        exc=exc,
                    )
                    logger.warning(
                        "OllamaBrain timeout (model=%s, attempt=%d/%d)",
                        model, attempt + 1, self.max_retries + 1,
                    )
                except requests.ConnectionError as exc:
                    self._record_structured_failure(
                        model=model,
                        attempt_index=attempt,
                        exc=exc,
                    )
                    logger.warning(
                        "OllamaBrain connection error (model=%s). Is Ollama running?",
                        model,
                    )
                    break
                except Exception as exc:
                    self._record_structured_failure(
                        model=model,
                        attempt_index=attempt,
                        exc=exc,
                    )
                    exc_str = str(exc).lower()
                    if "404" in exc_str or "not found" in exc_str or "failed to try" in exc_str:
                        logger.warning(
                            "[ModelRouting] Model '%s' unavailable on Ollama (%s); adding to UNAVAILABLE_MODELS cache.",
                            model, exc,
                        )
                        UNAVAILABLE_MODELS.add(model)
                        break  # Immediately move to next candidate model in loop
                    
                    if exc_str == "non_json_response":
                        logger.warning(
                            "OllamaBrain received non-JSON output from model=%s; moving to fallback model.",
                            model,
                        )
                        break
                    logger.warning(
                        "OllamaBrain error (model=%s, attempt=%d): %s",
                        model, attempt + 1, exc,
                    )

                if attempt < self.max_retries:
                    time.sleep(1.0 * (attempt + 1))

        # All attempts failed — return deterministic fallback
        logger.error("OllamaBrain: all models failed. Returning fallback response.")
        if response_schema is not None:
            self.structured_circuit_open = True
            self.last_circuit_open_time = time.time()
            self.structured_failure_count += 1
            self.last_structured_failure_reason = (
                self.structured_failure_attempts[-1].copy()
                if self.structured_failure_attempts
                else None
            )
        return self._deterministic_fallback(
            response_schema,
            error="llm_unavailable",
            circuit_open=response_schema is not None and self.structured_circuit_open,
        )

    def reason_text(
        self,
        *,
        system: str,
        prompt: str,
        temperature: float = 0.2,
        model_override: str | None = None,
    ) -> str:
        """Get a plain text response (no JSON extraction)."""
        global LAST_ACTIVE_MODEL
        target_model = model_override or self.model_name
        if target_model in UNAVAILABLE_MODELS:
            target_model = self.model_name

        if LAST_ACTIVE_MODEL and target_model != LAST_ACTIVE_MODEL:
            if not ("/" in target_model or "/" in LAST_ACTIVE_MODEL):
                logger.info("[ModelSwap] Swapping active LLM from %s -> %s", LAST_ACTIVE_MODEL, target_model)
                evict_ollama_model(LAST_ACTIVE_MODEL, self.ollama_url)
        LAST_ACTIVE_MODEL = target_model

        full_prompt = f"{system}\n\n{prompt}"
        try:
            response = self.client.generate_text(
                prompt=full_prompt,
                role=AgentModelRole.DEFAULT_REASONING,
                caller_name="V4OllamaBrain.reason_text",
                preferred_model=target_model,
                fallback_model=self.fallback_model,
                temperature=temperature,
                max_tokens=1024,
                expect_json=False,
            )
            self.last_model_used = str(response.metadata.get("selected_model", target_model))
            if response.metadata.get("fallback_used") and target_model != self.model_name:
                UNAVAILABLE_MODELS.add(target_model)
                logger.warning("[ModelRouting] Preferred model '%s' triggered fallback; adding to UNAVAILABLE_MODELS.", target_model)
            self.last_elapsed = float(response.metadata.get("elapsed_seconds", 0.0) or 0.0)
            self.total_calls += 1
            self.total_elapsed += self.last_elapsed
            return response.text
        except Exception as exc:
            exc_str = str(exc).lower()
            if target_model != self.model_name and ("404" in exc_str or "not found" in exc_str):
                UNAVAILABLE_MODELS.add(target_model)
                logger.warning("[ModelRouting] Model '%s' missing on Ollama; falling back to primary '%s'.", target_model, self.model_name)
            logger.warning("OllamaBrain text call failed (model=%s): %s", target_model, exc)

        return "Analysis unavailable — LLM connection failed."

    def _call_ollama(
        self,
        model: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        expect_json: bool,
        response_schema: dict[str, str] | None,
        request_timeout: float | tuple[float, float] | None = None,
        attempt_index: int = 0,
    ) -> dict[str, Any] | None:
        """Make a single Ollama API call and extract JSON."""
        json_schema = (
            build_json_schema_from_response_schema(response_schema)
            if expect_json and response_schema is not None
            else None
        )
        response = self.client.generate_text(
            prompt=prompt,
            role=AgentModelRole.DEFAULT_REASONING,
            caller_name="V4OllamaBrain.reason_json",
            preferred_model=model,
            fallback_model=self.fallback_model,
            temperature=temperature,
            max_tokens=max_tokens,
            request_timeout=request_timeout,
            expect_json=expect_json,
            json_schema=json_schema,
        )
        self._record_propagated_structured_failures(
            model=model,
            attempt_index=attempt_index,
            diagnostics=response.metadata.get(STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY),
        )

        self.last_model_used = str(response.metadata.get("selected_model", model))
        if response.metadata.get("fallback_used") and model != self.model_name:
            UNAVAILABLE_MODELS.add(model)
            logger.warning("[ModelRouting] Preferred model '%s' triggered fallback; adding to UNAVAILABLE_MODELS.", model)
        self.last_elapsed = float(response.metadata.get("elapsed_seconds", 0.0) or 0.0)
        self.total_calls += 1
        self.total_elapsed += self.last_elapsed

        raw = response.text.strip()
        if not raw:
            logger.warning("OllamaBrain: empty response from %s", self.last_model_used)
            return None

        result = extract_json(
            raw,
            json_schema=json_schema,
            on_schema_invalid=lambda exc: self._record_schema_invalid_response(
                model=model,
                attempt_index=attempt_index,
                validation_error=exc,
                raw_response=raw,
            ),
        )
        if result is None:
            logger.warning(
                "OllamaBrain: failed to extract JSON from %s response (%.0f chars)",
                self.last_model_used, len(raw),
            )
            if expect_json:
                raise StructuredOutputUnparseableError(raw)
            return None

        logger.info(
            "OllamaBrain: %s responded in %.1fs (%d chars → %d keys)",
            self.last_model_used, self.last_elapsed, len(raw), len(result),
        )
        return result

    def _record_schema_invalid_response(
        self,
        *,
        model: str,
        attempt_index: int,
        validation_error: jsonschema.ValidationError,
        raw_response: str,
    ) -> None:
        """Observe a parsed schema mismatch without changing request control flow."""
        self._append_structured_failure_record(
            model=model,
            attempt_index=attempt_index,
            category=StructuredFailureCategory.SCHEMA_INVALID,
            exception_type=type(validation_error).__name__,
            message=f"{validation_error.json_path}: {validation_error.message}",
            raw_response=raw_response,
        )

    def _record_structured_failure(
        self,
        *,
        model: str,
        attempt_index: int,
        exc: Exception,
    ) -> None:
        """Preserve one failed structured attempt without affecting routing."""
        self._record_propagated_structured_failures(
            model=model,
            attempt_index=attempt_index,
            diagnostics=getattr(exc, STRUCTURED_OUTPUT_DIAGNOSTICS_METADATA_KEY, None),
        )
        category = _classify_structured_failure(exc)
        self._append_structured_failure_record(
            model=model,
            attempt_index=attempt_index,
            category=category,
            exception_type=type(exc).__name__,
            message=str(exc),
            raw_response=_raw_response_from_exception(exc),
        )

    def _record_propagated_structured_failures(
        self,
        *,
        model: str,
        attempt_index: int,
        diagnostics: object,
    ) -> None:
        if not isinstance(diagnostics, list):
            return
        for diagnostic in diagnostics:
            if not isinstance(diagnostic, dict):
                continue
            try:
                category = StructuredFailureCategory(str(diagnostic.get("category", "")))
            except ValueError:
                category = StructuredFailureCategory.UNKNOWN
            self._append_structured_failure_record(
                model=model,
                attempt_index=attempt_index,
                category=category,
                exception_type=str(diagnostic.get("exception_type", "UnknownError")),
                message=str(diagnostic.get("message", "")),
                raw_response=str(diagnostic.get("raw_response", "")),
            )

    def _append_structured_failure_record(
        self,
        *,
        model: str,
        attempt_index: int,
        category: StructuredFailureCategory,
        exception_type: str,
        message: str,
        raw_response: str,
    ) -> None:
        record = StructuredFailureRecord(
            model=model,
            attempt_index=attempt_index,
            category=category,
            exception_type=exception_type,
            message=_truncate_diagnostic_text(
                message, STRUCTURED_FAILURE_MESSAGE_MAX_CHARS
            ),
        ).as_dict()
        self.structured_failure_attempts.append(record)
        self.structured_failure_category_counts[category.value] += 1

        if raw_response:
            samples = (
                self.structured_format_rejection_samples
                if category is StructuredFailureCategory.FORMAT_UNSUPPORTED
                else (
                    self.structured_schema_invalid_samples
                    if category is StructuredFailureCategory.SCHEMA_INVALID
                    else self.structured_raw_response_samples
                )
            )
            samples.append(
                _truncate_diagnostic_text(
                    raw_response, STRUCTURED_RAW_RESPONSE_MAX_CHARS
                )
            )

    def _build_prompt(
        self,
        system: str,
        prompt: str,
        response_schema: dict[str, str] | None,
    ) -> str:
        """Build a structured prompt that encourages JSON output."""
        parts = [system, "", prompt]

        if response_schema:
            schema_example = json.dumps(
                {k: f"<{v}>" for k, v in response_schema.items()},
                separators=(",", ":"),
            )
            parts.extend([
                "",
                "Return one compact JSON object only.",
                "No markdown, no prose, no code fences.",
                "Return a valid JSON object matching this schema:",
                f"```json\n{schema_example}\n```",
                "",
                "Return ONLY the JSON object. Keep it compact.",
            ])


        return "\n".join(parts)

    def _deterministic_fallback(
        self,
        response_schema: dict[str, str] | None,
        *,
        error: str = "llm_unavailable",
        circuit_open: bool = False,
    ) -> dict[str, Any]:
        """Generate a safe fallback when LLM is unavailable."""
        if response_schema is None:
            return {"error": error, "fallback": True, "structured_circuit_open": circuit_open}

        import time
        unique_exp_id = f"fallback_exp_{int(time.time() * 1000)}"
        result: dict[str, Any] = {
            "error": error,
            "fallback": True,
            "structured_circuit_open": circuit_open,
            "experiment_id": unique_exp_id,
            "hypothesis": "Default baseline hypothesis (structured LLM fallback)",
            "expected_effect": "Maintain baseline performance with safe defaults",
            "resource_estimate": "low_cpu",
            "next_route": "stage2_hpo",
        }
        for key, type_hint in response_schema.items():
            if key not in result:
                if "list" in type_hint:
                    result[key] = []
                elif "bool" in type_hint:
                    result[key] = False
                elif "float" in type_hint or "int" in type_hint:
                    result[key] = 0
                else:
                    result[key] = ""
        return result


    def stats(self) -> dict[str, Any]:
        """Return usage statistics."""
        return {
            "total_calls": self.total_calls,
            "total_elapsed_seconds": round(self.total_elapsed, 1),
            "avg_elapsed_seconds": round(
                self.total_elapsed / max(1, self.total_calls), 1
            ),
            "last_model_used": self.last_model_used,
            "structured_circuit_open": self.structured_circuit_open,
            "structured_failure_count": self.structured_failure_count,
            "last_structured_failure_reason": self.last_structured_failure_reason,
            "structured_failure_attempts": list(self.structured_failure_attempts),
            "structured_failure_category_counts": dict(self.structured_failure_category_counts),
            "structured_raw_response_samples": list(self.structured_raw_response_samples),
            "structured_format_rejection_samples": list(self.structured_format_rejection_samples),
            "structured_schema_invalid_samples": list(self.structured_schema_invalid_samples),
        }
