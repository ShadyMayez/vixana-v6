"""Versioned synthetic Weka protocol remediation; no scientific publisher."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from typing import Any

from scripts.successor_preparation.arff_reference_subset_prototype1 import (
    JAVA_SOURCE,
    WEKA_JAR,
    WEKA_SHA256,
    _result,
    check_envelope,
)


MAX_RESPONSE_LINE_BYTES = 65536
MAX_BATCH_ITEMS = 256
MAX_JSON_DEPTH = 8
ATTRIBUTE_TYPES = frozenset({"numeric", "nominal", "string", "date", "relational"})


class ProtocolError(ValueError):
    """Expected malformed external adapter output."""


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ProtocolError(f"non-finite JSON value: {value}")


def _check_depth(value: Any, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise ProtocolError("JSON nesting limit exceeded")
    if isinstance(value, dict):
        for nested in value.values():
            _check_depth(nested, depth + 1)
    elif isinstance(value, list):
        for nested in value:
            _check_depth(nested, depth + 1)


def _require_fields(value: dict[str, Any], required: set[str]) -> None:
    if set(value) != required:
        raise ProtocolError("missing or unknown response fields")


def _validated_response(line: str, expected_id: str) -> dict[str, Any]:
    if not line or "\r" in line or len(line.encode("utf-8")) > MAX_RESPONSE_LINE_BYTES:
        raise ProtocolError("invalid response framing or size")
    value = json.loads(line, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
    _check_depth(value)
    if type(value) is not dict:
        raise ProtocolError("response must be a JSON object")
    fixture_id = value.get("fixture_id")
    if type(fixture_id) is not str or fixture_id != expected_id:
        raise ProtocolError("response fixture identity mismatch")
    status = value.get("status")
    if type(status) is not str or status not in {"PARSED", "REJECTED"}:
        raise ProtocolError("invalid response status")
    if status == "REJECTED":
        _require_fields(value, {"fixture_id", "status", "error_type", "message"})
        if type(value["error_type"]) is not str or not value["error_type"]:
            raise ProtocolError("invalid error type")
        if value["message"] is not None and type(value["message"]) is not str:
            raise ProtocolError("invalid error message")
        return value
    _require_fields(value, {"fixture_id", "status", "relation", "attribute_count", "attributes"})
    if type(value["relation"]) is not str:
        raise ProtocolError("invalid relation type")
    count = value["attribute_count"]
    if type(count) is not int or not 0 <= count <= MAX_BATCH_ITEMS:
        raise ProtocolError("invalid attribute count")
    attributes = value["attributes"]
    if type(attributes) is not list or len(attributes) != count:
        raise ProtocolError("attribute count/list mismatch")
    for attribute in attributes:
        if type(attribute) is not dict:
            raise ProtocolError("attribute must be a JSON object")
        _require_fields(attribute, {"name", "type", "nominal_values"})
        if type(attribute["name"]) is not str or type(attribute["type"]) is not str:
            raise ProtocolError("invalid attribute name or type")
        if attribute["type"] not in ATTRIBUTE_TYPES:
            raise ProtocolError("unknown Weka attribute type")
        domain = attribute["nominal_values"]
        if attribute["type"] == "nominal":
            if type(domain) is not list or any(type(item) is not str for item in domain):
                raise ProtocolError("invalid nominal domain")
        elif domain is not None:
            raise ProtocolError("unexpected nominal domain")
    return value


def _protocol_failure(indices: list[int], reason: str) -> dict[int, dict[str, Any]]:
    return {index: {"status": "PROTOCOL_ERROR", "error_type": "MALFORMED_ADAPTER_RESPONSE", "message": reason}
            for index in indices}


def _run_chunk(approved: list[tuple[int, bytes]]) -> dict[int, dict[str, Any]] | None:
    indices = [index for index, _ in approved]
    if not WEKA_JAR.is_file() or hashlib.sha256(WEKA_JAR.read_bytes()).hexdigest() != WEKA_SHA256:
        return None
    java = shutil.which("java")
    if java is None or not JAVA_SOURCE.is_file():
        return None
    input_text = "".join(f"{index}\t{raw.hex()}\n" for index, raw in approved)
    try:
        run = subprocess.run(
            [java, "--class-path", str(WEKA_JAR), str(JAVA_SOURCE)],
            input=input_text, text=True, encoding="utf-8", errors="strict",
            capture_output=True, timeout=60, check=False,
        )
        if run.returncode != 0:
            return _protocol_failure(indices, "Java process exited nonzero")
        stdout = run.stdout
        if type(stdout) is not str or not stdout.endswith("\n"):
            return _protocol_failure(indices, "empty or unterminated stdout")
        if len(stdout.encode("utf-8")) > MAX_RESPONSE_LINE_BYTES * len(approved):
            return _protocol_failure(indices, "stdout size limit exceeded")
        lines = stdout[:-1].split("\n")
        if len(lines) != len(approved):
            return _protocol_failure(indices, "response count mismatch or trailing content")
        return {index: _validated_response(line, str(index)) for (index, _), line in zip(approved, lines)}
    except (ProtocolError, json.JSONDecodeError, UnicodeError, OSError,
            subprocess.TimeoutExpired, RecursionError) as error:
        return _protocol_failure(indices, type(error).__name__)


def _weka_batch(approved: list[tuple[int, bytes]]) -> dict[int, dict[str, Any]] | None:
    observations: dict[int, dict[str, Any]] = {}
    for start in range(0, len(approved), MAX_BATCH_ITEMS):
        chunk = _run_chunk(approved[start:start + MAX_BATCH_ITEMS])
        if chunk is None:
            return None
        observations.update(chunk)
    return observations


def assess_many(raw_headers: list[bytes]) -> list[dict[str, Any]]:
    envelopes = [check_envelope(raw) for raw in raw_headers]
    approved = [(index, raw) for index, (raw, envelope) in enumerate(zip(raw_headers, envelopes))
                if envelope["status"] == "ENVELOPE_APPROVED"]
    observations = _weka_batch(approved) if approved else {}
    results: list[dict[str, Any]] = []
    for index, (raw, envelope) in enumerate(zip(raw_headers, envelopes)):
        if envelope["status"] != "ENVELOPE_APPROVED":
            results.append(_result(raw, envelope["status"], envelope["reason"], envelope=envelope))
            continue
        if observations is None:
            results.append(_result(raw, "DEPENDENCY_UNAVAILABLE", "pinned Weka runtime or Java unavailable", envelope=envelope))
            continue
        reference = observations.get(index)
        if reference is not None:
            reference = {key: value for key, value in reference.items() if key != "fixture_id"}
        if reference is None or reference["status"] != "PARSED":
            reason = reference.get("message", "Weka header parse failed") if reference else "missing Weka response"
            results.append(_result(raw, "REFERENCE_PARSE_FAILED", reason, envelope=envelope,
                                   reference=reference or {"status": "MISSING"}))
            continue
        expected = envelope["source_columns"]
        actual = reference["attributes"]
        compatible = (
            reference["relation"] == envelope["relation"]
            and reference["attribute_count"] == len(expected)
            and all(attribute["name"] == column["name"] and attribute["type"] == "numeric"
                    and attribute["nominal_values"] is None
                    for attribute, column in zip(actual, expected))
        )
        if not compatible:
            results.append(_result(raw, "REFERENCE_SEMANTIC_MISMATCH", "Weka output differs from original-byte envelope",
                                   envelope=envelope, reference=reference))
            continue
        source_columns = [{"name": column["name"], "type": "numeric", "nominal_values": None, "occurrence": 0}
                          for column in expected]
        canonical_columns = sorted(source_columns, key=lambda column: (column["name"].encode("utf-8"), column["occurrence"]))
        diagnostic = {"relation": envelope["relation"], "source_columns": source_columns,
                      "canonical_columns": canonical_columns, "classification": "SYNTHETIC_DIAGNOSTIC_ONLY"}
        results.append(_result(raw, "PROTOTYPE_SUBSET_VALIDATED", "synthetic subset semantic match",
                               envelope=envelope, reference=reference, diagnostic_schema=diagnostic))
    return results


def assess(raw_header: bytes) -> dict[str, Any]:
    return assess_many([raw_header])[0]
