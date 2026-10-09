"""Synthetic-only Weka header prototype. This module has no scientific publisher."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any


WEKA_JAR = Path("/tmp/vixana_weka_runtime_evidence1/weka-stable-3.8.6.jar")
WEKA_SHA256 = "932ea2f342b58fe45736389e9c426d5b5955e610d1f5f6485117f532068915e9"
JAVA_SOURCE = Path(__file__).with_name("WekaSubsetHeaderProbe.java")
NAME = rb"([A-Za-z_][A-Za-z0-9_]*)"
RELATION = re.compile(rb"@relation[ \t]+" + NAME + rb"[ \t]*", re.IGNORECASE)
ATTRIBUTE = re.compile(
    rb"@attribute[ \t]+" + NAME + rb"[ \t]+(numeric|real|integer)[ \t]*",
    re.IGNORECASE,
)
DATA = re.compile(rb"@data[ \t]*", re.IGNORECASE)
MAX_HEADER_BYTES = 65536
MAX_ATTRIBUTES = 256


def _result(raw: bytes, status: str, reason: str, *, envelope: dict[str, Any] | None = None,
            reference: dict[str, Any] | None = None,
            diagnostic_schema: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "status": status,
        "reason": reason,
        "raw_header_sha256": hashlib.sha256(raw).hexdigest(),
        "envelope": envelope,
        "reference_parser_invoked": reference is not None,
        "reference": reference,
        "diagnostic_schema": diagnostic_schema,
        "prototype_semantic_match": status == "PROTOTYPE_SUBSET_VALIDATED",
        "scientific_schema_admitted": False,
        "authoritative_schema_sha256": None,
    }


def check_envelope(raw: bytes) -> dict[str, Any]:
    """Check exact bytes before calling Weka; this is a prototype subset, not ARFF validity."""
    if not isinstance(raw, bytes):
        raise TypeError("raw header must be bytes")
    if not raw or len(raw) > MAX_HEADER_BYTES:
        return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "empty or oversized header"}
    try:
        raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        return {"status": "INVALID_HEADER", "reason": "invalid UTF-8", "byte_offset": error.start}
    if any(byte >= 128 or byte == 127 for byte in raw):
        return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "non-ASCII byte"}
    if not raw.endswith(b"\n"):
        return {"status": "INVALID_HEADER", "reason": "final @data line is not terminated"}
    lines = []
    line_styles: set[str] = set()
    offset = 0
    for physical in raw.split(b"\n")[:-1]:
        content = physical[:-1] if physical.endswith(b"\r") else physical
        line_styles.add("CRLF" if physical.endswith(b"\r") else "LF")
        if b"\r" in content or any(byte < 32 and byte != 9 for byte in content):
            return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "unsupported control or CR", "byte_offset": offset}
        lines.append((content, offset, len(physical) + 1))
        offset += len(physical) + 1
    if len(line_styles) != 1:
        return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "mixed physical line endings"}
    if not lines or RELATION.fullmatch(lines[0][0]) is None:
        return {"status": "INVALID_HEADER" if not lines or not lines[0][0].lower().startswith(b"@relation") else "OUTSIDE_PROTOTYPE_SUBSET", "reason": "missing or unsupported relation"}
    if len(lines) < 3:
        return {"status": "INVALID_HEADER", "reason": "relation, attribute, and data are required"}
    if DATA.fullmatch(lines[-1][0]) is None:
        return {"status": "INVALID_HEADER" if not any(line[0].lower().startswith(b"@data") for line in lines) else "OUTSIDE_PROTOTYPE_SUBSET", "reason": "missing or unsupported final data directive"}
    relation_match = RELATION.fullmatch(lines[0][0])
    assert relation_match is not None
    relation = relation_match.group(1).decode("ascii")
    relation_span = [lines[0][1] + relation_match.start(1), lines[0][1] + relation_match.end(1)]
    columns = []
    seen: set[str] = set()
    for content, start, _ in lines[1:-1]:
        match = ATTRIBUTE.fullmatch(content)
        if match is None:
            return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "unsupported attribute or extra header content", "byte_offset": start}
        name = match.group(1).decode("ascii")
        if name in seen:
            return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "duplicate attribute name", "byte_offset": start + match.start(1)}
        seen.add(name)
        columns.append({"name": name, "type": "numeric", "declared_type": match.group(2).decode("ascii").lower(), "occurrence": 0,
                        "name_byte_range": [start + match.start(1), start + match.end(1)],
                        "type_byte_range": [start + match.start(2), start + match.end(2)]})
        if len(columns) > MAX_ATTRIBUTES:
            return {"status": "OUTSIDE_PROTOTYPE_SUBSET", "reason": "attribute count exceeds prototype limit"}
    if not columns:
        return {"status": "INVALID_HEADER", "reason": "at least one attribute required"}
    return {"status": "ENVELOPE_APPROVED", "reason": "bounded raw-byte grammar", "relation": relation,
            "relation_byte_range": relation_span, "source_columns": columns,
            "physical_line_byte_ranges": [[start, start + length] for _, start, length in lines]}


def _weka_batch(approved: list[tuple[int, bytes]]) -> dict[int, dict[str, Any]] | None:
    if not WEKA_JAR.is_file() or hashlib.sha256(WEKA_JAR.read_bytes()).hexdigest() != WEKA_SHA256:
        return None
    java = shutil.which("java")
    if java is None or not JAVA_SOURCE.is_file():
        return None
    input_text = "".join(f"{index}\t{raw.hex()}\n" for index, raw in approved)
    try:
        run = subprocess.run([java, "--class-path", str(WEKA_JAR), str(JAVA_SOURCE)], input=input_text,
                             text=True, capture_output=True, timeout=60, check=False)
        if run.returncode != 0:
            return {index: {"status": "REJECTED", "error_type": "JAVA_PROCESS_FAILURE", "message": run.stderr[-500:]} for index, _ in approved}
        parsed = [json.loads(line) for line in run.stdout.splitlines()]
        if len(parsed) != len(approved):
            return {index: {"status": "REJECTED", "error_type": "OUTPUT_COUNT_MISMATCH"} for index, _ in approved}
        return {int(item["fixture_id"]): item for item in parsed}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {index: {"status": "REJECTED", "error_type": "ADAPTER_FAILURE"} for index, _ in approved}


def assess_many(raw_headers: list[bytes]) -> list[dict[str, Any]]:
    envelopes = [check_envelope(raw) for raw in raw_headers]
    approved = [(index, raw) for index, (raw, env) in enumerate(zip(raw_headers, envelopes)) if env["status"] == "ENVELOPE_APPROVED"]
    observations = _weka_batch(approved) if approved else {}
    results = []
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
        if reference is None or reference.get("status") != "PARSED":
            results.append(_result(raw, "REFERENCE_PARSE_FAILED", "Weka header parse failed", envelope=envelope, reference=reference or {"status": "MISSING"}))
            continue
        expected = envelope["source_columns"]
        actual = reference.get("attributes")
        compatible = (reference.get("relation") == envelope["relation"]
                      and reference.get("attribute_count") == len(expected)
                      and isinstance(actual, list) and len(actual) == len(expected)
                      and all(a.get("name") == e["name"] and a.get("type", "").lower() == "numeric"
                              and a.get("nominal_values") is None for a, e in zip(actual, expected)))
        if not compatible:
            results.append(_result(raw, "REFERENCE_SEMANTIC_MISMATCH", "Weka output differs from original-byte envelope", envelope=envelope, reference=reference))
            continue
        source_columns = [{"name": c["name"], "type": "numeric", "nominal_values": None, "occurrence": 0} for c in expected]
        canonical_columns = sorted(source_columns, key=lambda c: (c["name"].encode("utf-8"), c["occurrence"]))
        diagnostic = {"relation": envelope["relation"], "source_columns": source_columns, "canonical_columns": canonical_columns,
                      "classification": "SYNTHETIC_DIAGNOSTIC_ONLY"}
        results.append(_result(raw, "PROTOTYPE_SUBSET_VALIDATED", "synthetic subset semantic match", envelope=envelope,
                               reference=reference, diagnostic_schema=diagnostic))
    return results


def assess(raw_header: bytes) -> dict[str, Any]:
    return assess_many([raw_header])[0]
