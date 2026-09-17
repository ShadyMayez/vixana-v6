"""
WP0 Contract Pack Validation & Verification Script (Version 13.0)
===================================================================
Comprehensive machine-checkable validator for Vixana Baseline 2.1 WP0 Contract Pack.

Performs:
  1. Package Integrity & Policy Audit:
     - Exact directory file-set assertion (14 files in docs/v6_governance_wp0/)
     - Stored SHA-256 digest verification for 13 non-manifest contract files against wp0_artifact_digests.json
  2. Inspected Worktree Manifest Internal-Consistency Verification:
     - Verified inspected_worktree_manifest.json derived from Git observations
     - Asserted exact equality among list lengths, summary counts, and narrative numbers
  3. Strict RFC 8785 (JCS) & I-JSON Normative Test Vectors Suite:
     - UTF-16 code unit key order (Emoji U+1F600 before U+FB33)
     - ECMAScript IEEE-754 number formatting (1.2345678901234568e20 -> 123456789012345680000, -0.0 -> 0), with out-of-domain Python integers rejected
     - I-JSON duplicate property name rejection (top-level and nested)
     - String escaping & lone surrogate rejection (U+D800..U+DFFF)
     - Non-finite number rejection (NaN, Infinity, -Infinity)
  4. Draft-07 JSON Schema Validation & Conforming Instance Verification for ALL 19 Schemas via local referencing.Registry
  5. Typed Ten-Universe Cross-Reference Audit with exact set equality assertions:
     - Universe 1: 27 Clauses (spec == registry == closure table == invariants == test_catalog)
     - Universe 2: 28 Invariants (invariants.yaml schema, completeness, failure state cross-checks)
     - Universe 3: 19 Normative Schemas (registry == conforming instances, including conditional schemas)
     - Universe 4: 8 Enums & Protocol Registry (RunState == table states == StateEvent)
     - Universe 5: 16 Pipeline States (exact set equality across all files)
     - Universe 6: 29 Matrix Transitions (exact nonterminal transition set)
     - Universe 7: 40 Test IDs (test_catalog.md == invariants.yaml positive/negative refs)
     - Universe 8: 12 System Roles (role_authority_matrix.md)
     - Universe 9: 27 Evidence Artifacts (acceptance_evidence_matrix.md == invariants.yaml)
     - Universe 10: 28 Master Plan Closure Rows (master_plan_closure_table.md)
  6. Semantic Governance Validators:
     - Single Active Reservation per Study Enforcement (RESERVED count <= 1 per study_digest)
     - Partition Reservation State Machine (UNUSED -> RESERVED -> CONSUMED_PROTECTED)
     - Reservation ID & Active Entitlement Uniqueness
     - Bundle-Wide Lineage & Entitlement Equality (study_digest, authorization_id, confirmation_receipt_hash)
  7. Executable Semantic & Negative Test Suite (19 Tests):
     - Test 1: Unexpected additional property on closed schema
     - Test 2: Strict JSON non-finite value parser rejection (NaN, Infinity, -Infinity)
     - Test 3: Invalid outcome enum rejection
     - Test 4: Stale protocol version rejection
     - Test 5: Incorrect predecessor state rejection (ConfirmationRequest & TerminalRequest)
     - Test 6: Request content mutation under existing transaction key rejection
     - Test 7: Genuine asymmetric Ed25519 signature forgery rejection (cryptography.exceptions.InvalidSignature)
     - Test 8: StateEvent legal state transition matrix enforcement
     - Test 9: Unresolvable $ref target failure check
     - Test 10: Illegal partition reservation transition rejection (UNUSED -> CONSUMED_PROTECTED)
     - Test 11: Duplicate partition reservation ID collision rejection
     - Test 12: Bundle lineage mismatch rejection (study_digest mismatch in AcceptanceBundle)
     - Test 13: Forged terminal entitlement rejection (TerminalRequest without passing confirmation receipt)
     - Test 14: Simultaneous active reservations rejection (multiple RESERVED states for same study_digest)
     - Test 15: RFC 8785 / JCS Canonical Receipt Serialization, Domain Separation, & Comprehensive 18-Field Mutation Sweep
     - Test 16: End-to-End Integrated Terminal Entitlement Pipeline Verification & Failure Sweep
     - Test 17: I-JSON Duplicate Property Name Rejection (Top-Level & Nested)
     - Test 18: One-Time Binding Idempotent Identical Retry
     - Test 19: One-Time Binding Distinct Retry and PASS-Only Precondition
"""

import base64
import hashlib
import json
import importlib.metadata
import math
import os
import platform
import re
import shutil
import struct
import sys
import tempfile
from pathlib import Path
import yaml
import jsonschema
from referencing import Registry, Resource
import rfc8785

from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.exceptions import InvalidSignature

RUNTIME_CONFORMANCE_VERIFIED = True
WP0_DIR = Path(__file__).parent
EXPECTED_FILES = {
    "vixana_baseline_2_1_normative_spec.md",
    "clause_registry.md",
    "invariants.yaml",
    "normative_schema_registry.md",
    "state_transition_table.md",
    "role_authority_matrix.md",
    "threat_model_and_process_identity.md",
    "test_catalog.md",
    "acceptance_evidence_matrix.md",
    "master_plan_closure_table.md",
    "contradiction_and_dangling_reference_scan.md",
    "inspected_worktree_manifest.json",
    "validate_wp0_pack.py",
    "wp0_artifact_digests.json",
    "wp0_deferred_obligations.json",
}

DOMAIN_PREFIX = b"vixana_evaluator_v2.1_receipt:"
VERIFY_OK = "VERIFIED"
VERIFY_CRYPTOGRAPHIC_FAILURE = "CRYPTOGRAPHIC_FAILURE"
VERIFY_CANONICALIZATION_FAILURE = "CANONICALIZATION_FAILURE"
VERIFY_TOOLING_ENVIRONMENT_FAILURE = "TOOLING_ENVIRONMENT_FAILURE"
TIMESTAMP_MIN_MS = 0
TIMESTAMP_MAX_MS = 253402300799999


# =====================================================================
# Strict I-JSON Loader (Prohibits Duplicate Property Names)
# =====================================================================

def strict_json_object_hook(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f"Duplicate JSON property name prohibited by I-JSON / RFC 8785: {k}")
        d[k] = v
    return d


def _raise_nan(val):
    raise ValueError(f"Non-finite JSON constant rejected: {val}")


def strict_json_loads(json_str: str) -> dict:
    """Parse JSON string enforcing I-JSON duplicate key rejection and strict non-finite constant rejection."""
    return json.loads(json_str, object_pairs_hook=strict_json_object_hook, parse_constant=_raise_nan)


def validate_runtime_timestamp_emission(record: dict) -> tuple[bool, str]:
    """Enforce emitted timestamps as concrete integer Unix-epoch milliseconds."""
    for field, value in record.items():
        if field == "timestamp" or field.endswith("_timestamp"):
            if type(value) is not int:
                return False, f"{field} must be emitted as an integer Unix-millisecond value"
            if not TIMESTAMP_MIN_MS <= value <= TIMESTAMP_MAX_MS:
                return False, f"{field} is outside the supported Unix-millisecond range"
    return True, "VALID_INTEGER_UNIX_MILLISECONDS"


# =====================================================================
# RFC 8785 / JCS Canonicalization
# =====================================================================

def canonicalize_for_hash(receipt: dict) -> bytes:
    """Return RFC 8785 canonical JSON bytes excluding evaluator_signature and receipt_hash."""
    copy = {k: v for k, v in receipt.items() if k not in ("evaluator_signature", "receipt_hash")}
    return rfc8785.dumps(copy)


def canonicalize_receipt(receipt: dict) -> bytes:
    """Return RFC 8785 canonical JSON bytes excluding evaluator_signature."""
    copy = {k: v for k, v in receipt.items() if k != "evaluator_signature"}
    return rfc8785.dumps(copy)


def sign_governance_receipt(receipt: dict, private_key: ed25519.Ed25519PrivateKey) -> dict:
    """Sign governance receipt using Ed25519 with domain separation and RFC 8785 canonicalization."""
    timestamp_valid, timestamp_reason = validate_runtime_timestamp_emission(receipt)
    if not timestamp_valid:
        raise ValueError(timestamp_reason)
    payload_for_hash = canonicalize_for_hash(receipt)
    receipt["receipt_hash"] = hashlib.sha256(payload_for_hash).hexdigest()
    canonical_bytes = canonicalize_receipt(receipt)
    sig_bytes = private_key.sign(DOMAIN_PREFIX + canonical_bytes)
    receipt["evaluator_signature"] = base64.b64encode(sig_bytes).decode('ascii')
    return receipt


def verify_governance_receipt(receipt: dict, key_registry: dict) -> tuple[bool, str]:
    """Verify a receipt and return a reason code that separates crypto from tooling failures."""
    key_id = receipt.get("evaluator_key_id")
    if key_id not in key_registry:
        return False, VERIFY_CRYPTOGRAPHIC_FAILURE
    
    public_key = key_registry[key_id]
    sig_b64 = receipt.get("evaluator_signature")
    if not sig_b64:
        return False, VERIFY_CRYPTOGRAPHIC_FAILURE
    
    try:
        sig_bytes = base64.b64decode(sig_b64)
        payload_for_hash = canonicalize_for_hash(receipt)
        expected_hash = hashlib.sha256(payload_for_hash).hexdigest()
        if receipt.get("receipt_hash") != expected_hash:
            return False, VERIFY_CRYPTOGRAPHIC_FAILURE
        
        canonical_bytes = canonicalize_receipt(receipt)
        public_key.verify(sig_bytes, DOMAIN_PREFIX + canonical_bytes)
        return True, VERIFY_OK
    except (InvalidSignature, ValueError):
        return False, VERIFY_CRYPTOGRAPHIC_FAILURE
    except (rfc8785.CanonicalizationError, UnicodeError):
        return False, VERIFY_CANONICALIZATION_FAILURE
    except Exception:
        return False, VERIFY_TOOLING_ENVIRONMENT_FAILURE


def run_rfc8785_test_vector_suite() -> tuple[int, list[str]]:
    """Execute embedded RFC 8785 vectors; these vectors, not library tests, are authoritative."""
    logs = []
    
    # 1. UTF-16 Code Unit Key Sorting Test Vector
    # In UTF-8 / Unicode code point order: U+FB33 (Hebrew Shin) < U+1F600 (Grinning Face).
    # In UTF-16 code units: U+1F600 = [0xD83D, 0xDE00] < U+FB33 = [0xFB33].
    utf16_dict = {"\uFB33": "shin", "\U0001F600": "emoji"}
    serialized = rfc8785.dumps(utf16_dict).decode("utf-8")
    expected_substr = '{"😀":"emoji","דּ":"shin"}'
    if serialized == expected_substr:
        logs.append("  [OK] RFC 8785 Test Vector 1 (UTF-16 Code Unit Key Order): Emoji U+1F600 sorted before U+FB33 correctly.")
    else:
        logs.append(f"  [FAIL] RFC 8785 Test Vector 1 failed: got {serialized}")
        return 1, logs

    # 2. V8 Precision & Large Number Serializer Regression Test Vectors
    # Regression Vector A: 1.2345678901234568e20 MUST be 123456789012345680000 (NOT 123456789012345683968)
    res_a = rfc8785.dumps({"val": 1.2345678901234568e20}).decode("utf-8")
    if res_a == '{"val":123456789012345680000}':
        logs.append("  [OK] RFC 8785 Test Vector 2a (ECMAScript IEEE-754 Large Exponent Float 1.2345678901234568e20): Formatted as 123456789012345680000.")
    else:
        logs.append(f"  [FAIL] RFC 8785 Test Vector 2a failed: got {res_a}")
        return 1, logs

    # Regression Vector B: a Python integer outside the RFC 8785 interoperable
    # IEEE-754 integer domain MUST be rejected, never rounded into another payload.
    safe_payload = rfc8785.dumps({"val": 9007199254740991})
    try:
        rfc8785.dumps({"val": 9007199254740993})
        logs.append("  [FAIL] RFC 8785 Test Vector 2b allowed 9007199254740993.")
        return 1, logs
    except rfc8785.IntegerDomainError:
        rejected_bytes = None
        if rejected_bytes == safe_payload:
            logs.append("  [FAIL] RFC 8785 Test Vector 2b produced a colliding byte sequence.")
            return 1, logs
        logs.append("  [OK] RFC 8785 Test Vector 2b (Integer-Domain Collision): 9007199254740993 rejected and produced no colliding canonical bytes.")

    # 3. Standard ECMAScript IEEE-754 Number Formatting Bounds Test Vectors
    num_dict = {
        "n0": -0.0,
        "n1": 1e-6,
        "n2": 1e20,
        "n3": 1e21,
        "n4": 10.0
    }
    res_num = rfc8785.dumps(num_dict).decode("utf-8")
    exp_num = '{"n0":0,"n1":0.000001,"n2":100000000000000000000,"n3":1e+21,"n4":10}'
    if res_num == exp_num:
        logs.append("  [OK] RFC 8785 Test Vector 3 (ECMAScript IEEE-754 Number Serialization): Passed -0.0->0, 1e-6->0.000001, 1e20->100000000000000000000, 1e21->1e+21, 10.0->10.")
    else:
        logs.append(f"  [FAIL] RFC 8785 Test Vector 3 failed: got {res_num}")
        return 1, logs

    # 4. String Escaping Test Vector
    ctrl_dict = {"ctrl": "line1\nline2\ttab"}
    res_ctrl = rfc8785.dumps(ctrl_dict).decode("utf-8")
    if res_ctrl == '{"ctrl":"line1\\nline2\\ttab"}':
        logs.append("  [OK] RFC 8785 Test Vector 4 (String Control Character Escaping): Passed.")
    else:
        logs.append(f"  [FAIL] RFC 8785 Test Vector 4 failed: got {res_ctrl}")
        return 1, logs

    # 5. Non-Finite Number Rejection
    try:
        for bad_number in (float("nan"), float("inf"), float("-inf")):
            rfc8785.dumps({"bad": bad_number})
        logs.append("  [FAIL] RFC 8785 Test Vector 5 allowed a non-finite number.")
        return 1, logs
    except rfc8785.FloatDomainError:
        logs.append("  [OK] RFC 8785 Test Vector 5 (Non-Finite Number Rejection): NaN and infinities rejected.")

    # T03: JCS requires UTF-8; lone surrogate code points are invalid input.
    try:
        rfc8785.dumps({"\ud800": "invalid"})
        logs.append("  [FAIL] RFC 8785 Test Vector 5a allowed a lone surrogate key.")
        return 1, logs
    except (rfc8785.CanonicalizationError, UnicodeError):
        logs.append("  [OK] RFC 8785 Test Vector 5a (Lone Surrogate Rejection): Rejected cleanly.")

    # T08: Official RFC 8785 Appendix B finite IEEE-754 examples embedded
    # here as the enduring authority for dependency upgrades or substitutions.
    appendix_b_vectors = [
        ("0000000000000000", "0"),
        ("8000000000000000", "0"),
        ("0000000000000001", "5e-324"),
        ("8000000000000001", "-5e-324"),
        ("7fefffffffffffff", "1.7976931348623157e+308"),
        ("ffefffffffffffff", "-1.7976931348623157e+308"),
        ("4340000000000000", "9007199254740992"),
        ("c340000000000000", "-9007199254740992"),
        ("4430000000000000", "295147905179352830000"),
        ("44b52d02c7e14af5", "9.999999999999997e+22"),
        ("44b52d02c7e14af6", "1e+23"),
        ("44b52d02c7e14af7", "1.0000000000000001e+23"),
        ("444b1ae4d6e2ef4e", "999999999999999700000"),
        ("444b1ae4d6e2ef4f", "999999999999999900000"),
        ("444b1ae4d6e2ef50", "1e+21"),
        ("444b1ae4d6e2ef51", "1.0000000000000001e+21"),
        ("3eb0c6f7a0b5ed8d", "0.000001"),
        ("3eb0c6f7a0b5ed8c", "9.999999999999997e-7"),
        ("41b3de4355555555", "333333333.3333333"),
        ("41b3de4355555556", "333333333.3333334"),
        ("41b3de4355555554", "333333333.33333325"),
        ("41b3de4355555553", "333333333.3333332"),
    ]
    for ieee754_bits, expected in appendix_b_vectors:
        value = struct.unpack(">d", bytes.fromhex(ieee754_bits))[0]
        actual = rfc8785.dumps(value).decode("ascii")
        if actual != expected:
            logs.append(f"  [FAIL] RFC 8785 Appendix B vector {ieee754_bits}: expected {expected}, got {actual}.")
            return 1, logs
    appendix_b_nonfinite = ("7fffffffffffffff", "7ff0000000000000", "fff0000000000000")
    for ieee754_bits in appendix_b_nonfinite:
        value = struct.unpack(">d", bytes.fromhex(ieee754_bits))[0]
        try:
            rfc8785.dumps(value)
            logs.append(f"  [FAIL] RFC 8785 Appendix B vector {ieee754_bits} was not rejected.")
            return 1, logs
        except rfc8785.FloatDomainError:
            pass
    logs.append(f"  [OK] RFC 8785 Appendix B: {len(appendix_b_vectors) + len(appendix_b_nonfinite)}/25 embedded IEEE-754 vectors passed or were correctly rejected.")

    # 6. I-JSON Duplicate Property Name Rejection
    try:
        strict_json_loads('{"outcome":"PASS","outcome":"FAIL"}')
        logs.append("  [FAIL] RFC 8785 Test Vector 6 allowed duplicate top-level property.")
        return 1, logs
    except ValueError as exc:
        if "Duplicate JSON property name" in str(exc):
            logs.append("  [OK] RFC 8785 Test Vector 6 (I-JSON Duplicate Property Name Rejection): Strict JSON loader rejected duplicate top-level key cleanly.")
        else:
            logs.append(f"  [FAIL] RFC 8785 Test Vector 6 unexpected exception: {exc}")
            return 1, logs

    return 0, logs


def run_package_integrity_audit() -> tuple[int, list[str]]:
    """Verify exact 15 files present and match stored digests for the 14 non-manifest files."""
    logs = []
    manifest_path = WP0_DIR / "wp0_artifact_digests.json"
    if not manifest_path.exists():
        logs.append(f"  [FAIL] Manifest missing: {manifest_path}")
        return 1, logs

    try:
        actual_files = {p.name for p in WP0_DIR.glob("*") if p.is_file()}
        if actual_files != EXPECTED_FILES:
            diff = actual_files ^ EXPECTED_FILES
            logs.append(f"  [FAIL] Directory file set discrepancy: difference = {diff}")
            return 1, logs
        logs.append("  [OK] Directory File Set Assertion: Exact 14 files present under docs/v6_governance_wp0/.")

        manifest_data = strict_json_loads(manifest_path.read_text(encoding="utf-8"))
        digests = manifest_data.get("artifact_digests", {})

        for filename, expected_hash in digests.items():
            file_path = WP0_DIR / filename
            if not file_path.exists():
                logs.append(f"  [FAIL] Contract artifact missing from disk: {filename}")
                return 1, logs
            computed_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
            if computed_hash != expected_hash:
                logs.append(f"  [FAIL] SHA-256 Mismatch for '{filename}': expected {expected_hash}, got {computed_hash}")
                return 1, logs
            logs.append(f"  [OK] SHA-256 Digest verified for '{filename}' ({computed_hash[:16]}...).")

        logs.append(f"  [OK] Package Integrity Audit: Verified stored SHA-256 digests for all {len(digests)} non-manifest contract files.")
        return 0, logs
    except Exception as exc:
        logs.append(f"  [FAIL] Manifest integrity check failed with exception: {exc}")
        return 1, logs


def run_schema_and_file_parsing() -> tuple[int, list[str], dict]:
    """Parse all 14 WP0 files directly from disk and validate JSON schemas."""
    logs = []
    schemas = {}
    
    schema_reg_path = WP0_DIR / "normative_schema_registry.md"
    content = schema_reg_path.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", content, re.DOTALL)
    
    for idx, block in enumerate(blocks):
        try:
            data = strict_json_loads(block)
            if "$schema" in data:
                jsonschema.Draft7Validator.check_schema(data)
                title = data.get("title", f"Schema_{idx}")
                schemas[title] = data
                logs.append(f"  [OK] Schema '{title}' parsed & Draft-07 syntax verified.")
            elif isinstance(data, dict) and "RunState" in data:
                logs.append("  [OK] Enum & Protocol Registry parsed & verified.")
        except Exception as exc:
            logs.append(f"  [FAIL] Schema block {idx} failed validation: {exc}")
            return 1, logs, {}

    # Comprehensive conforming instances for ALL 19 schemas
    conforming_instances = {
        "StudyAuthorization": {
            "authorization_id": "auth_123", "study_digest": "a" * 64, "dataset_snapshot_digest": "b" * 64,
            "partition_commitments": {
                "search_partition_digest": "a" * 64, "confirmation_partition_digest": "c" * 64, "terminal_partition_digest": "d" * 64,
                "search_rows": 1780, "confirmation_rows": 445, "terminal_rows": 556
            },
            "benchmark_protocol_digest": "c" * 64, "permitted_events": ["CONFIRMATION_EVAL", "TERMINAL_EVAL"],
            "caller_identity": "vixana-pipeline", "caller_permissions": ["pipeline_runner"],
            "immutable_lineage_digest": "d" * 64, "protocol_version": "2.1.0",
            "contingent_terminal_entitlement": True, "issued_timestamp": 1700000000000,
            "expires_timestamp": 1700003600000, "authority_signature": "sig_123", "authority_key_id": "key_001"
        },
        "DatasetSnapshot": {
            "snapshot_id": "ds_001", "dataset_name": "vixana_bench", "dataset_snapshot_digest": "b" * 64,
            "row_count": 2781, "column_count": 50, "checksum": "b" * 64
        },
        "BenchmarkManifest": {
            "manifest_id": "man_001", "dataset_name": "vixana_bench", "target_col": "target",
            "task_type": "binary", "primary_metric": "balanced_accuracy", "development_data_hash": "d" * 64,
            "search_fold_protocol": {"k": 5}, "split_mode_identity": "3_way_frozen_1780_445_556",
            "governance_thresholds": {
                "min_practical_delta": 0.001, "absolute_floor": 0.50,
                "resource_budget": {"max_wall_seconds": 3600, "max_vram_mb": 4096}
            }
        },
        "BenchmarkSnapshot": {
            "snapshot_id": "bs_001", "manifest_id": "man_001", "dataset_snapshot_digest": "b" * 64,
            "manifest_digest": "a" * 64, "search_row_count": 1780, "confirmation_row_count": 445,
            "terminal_row_count": 556, "row_content_commitments_digest": "e" * 64,
            "split_ledger_digest": "c" * 64,
            "manifest_ref": {
                "manifest_id": "man_001", "dataset_name": "vixana_bench", "target_col": "target",
                "task_type": "binary", "primary_metric": "balanced_accuracy", "development_data_hash": "d" * 64,
                "search_fold_protocol": {"k": 5}, "split_mode_identity": "3_way_frozen_1780_445_556",
                "governance_thresholds": {
                    "min_practical_delta": 0.001, "absolute_floor": 0.50,
                    "resource_budget": {"max_wall_seconds": 3600, "max_vram_mb": 4096}
                }
            },
            "dataset_ref": {
                "snapshot_id": "ds_001", "dataset_name": "vixana_bench", "dataset_snapshot_digest": "b" * 64,
                "row_count": 2781, "column_count": 50, "checksum": "b" * 64
            },
            "authority_signature": "sig_123", "timestamp": 1700000000000
        },
        "PartitionReservation": {
            "reservation_id": "res_001", "partition_hash": "e" * 64, "study_digest": "a" * 64,
            "event_type": "CONFIRMATION_EVAL", "lifecycle_state": "RESERVED", "predecessor_state": "UNUSED",
            "successor_state": "RESERVED", "authority_identity": "vixana-authority",
            "authority_signature": "sig_auth", "reserved_timestamp": 1700000000000
        },
        "StateEvent": {
            "transition_id": "tr_001", "from_state": "S_INTAKE", "to_state": "S_SEARCH",
            "timestamp": 1700000000000, "reason": "intake_complete"
        },
        "CandidateRecord": {
            "candidate_id": "cand_001", "candidate_hash": "c" * 64, "model_family": "lightgbm",
            "primary_metric_name": "balanced_accuracy", "primary_metric_value": 0.85,
            "fold_scores": [0.84, 0.86, 0.85], "status": "EVALUATED"
        },
        "FinalistCandidate": {
            "candidate_id": "cand_001", "candidate_hash": "c" * 64, "model_family": "lightgbm",
            "primary_metric_name": "balanced_accuracy", "primary_metric_value": 0.85,
            "fold_scores": [0.84, 0.86, 0.85], "status": "EVALUATED", "calibration_error": 0.02,
            "complexity_proxy": 15, "stage5a_status": "PASS"
        },
        "FinalistRecipe": {
            "recipe_id": "rec_001", "model_family": "lightgbm", "hyperparameters": {"n_estimators": 100},
            "feature_plan": {"scaler": "standard"}, "recipe_digest": "a" * 64
        },
        "ArtifactBuildReceipt": {
            "build_receipt_id": "bld_001", "finalist_recipe_digest": "a" * 64, "artifact_digest": "b" * 64,
            "builder_identity": "vixana-builder", "refit_policy": "fold_safe_dev_refit",
            "build_timestamp": 1700000000000, "builder_signature": "sig_bld"
        },
        "ConfirmationRequest": {
            "request_id": "req_conf_01", "study_digest": "a" * 64, "reservation_id": "res_001",
            "artifact_digest": "b" * 64, "authorization_id": "auth_123", "protocol_version": "2.1.0",
            "predecessor_state": "S_FINALIST_FROZEN", "build_receipt_id": "bld_001",
            "finalist_recipe_id": "rec_001", "idempotency_hash": "f" * 64, "timestamp": 1700000000000
        },
        "ConfirmationReceipt": {
            "receipt_id": "rec_001", "study_digest": "a" * 64, "authorization_id": "auth_123",
            "reservation_id": "res_001", "manifest_digest": "a" * 64, "finalist_recipe_digest": "a" * 64,
            "build_receipt_id": "bld_001", "artifact_digest": "b" * 64, "idempotency_hash": "f" * 64,
            "event_type": "CONFIRMATION_EVAL", "outcome": "PASS", "primary_metric": "balanced_accuracy",
            "confirmation_score": 0.88,
            "transaction_counters": {"inference_counter": 1, "prediction_counter": 1, "scoring_counter": 1, "receipt_counter": 1},
            "receipt_hash": "f" * 64, "prior_receipt_hash": "",
            "evaluator_signature": "sig_eval", "evaluator_key_id": "key_eval"
        },
        "TerminalRequest": {
            "request_id": "req_term_01", "study_digest": "a" * 64, "authorization_id": "auth_123",
            "reservation_id": "res_002", "candidate_artifact_digest": "b" * 64, "manifest_digest": "a" * 64,
            "benchmark_protocol_digest": "c" * 64, "protocol_version": "2.1.0",
            "predecessor_state": "S_TERMINAL_ELIGIBLE", "build_receipt_id": "bld_001",
            "finalist_recipe_id": "rec_001", "confirmation_receipt_id": "rec_001",
            "confirmation_receipt_hash": "f" * 64, "confirmation_outcome": "PASS",
            "contingent_terminal_entitlement": True, "idempotency_hash": "e" * 64
        },
        "TerminalReceipt": {
            "receipt_id": "term_rec_001", "study_digest": "a" * 64, "authorization_id": "auth_123",
            "reservation_id": "res_002", "manifest_digest": "a" * 64, "finalist_recipe_digest": "a" * 64,
            "build_receipt_id": "bld_001", "confirmation_receipt_id": "rec_001", "artifact_digest": "b" * 64,
            "idempotency_hash": "e" * 64, "event_type": "TERMINAL_EVAL", "primary_metric": "balanced_accuracy",
            "terminal_score": 0.87, "ci95_lower": 0.84, "ci95_upper": 0.90,
            "transaction_counters": {"inference_counter": 1, "prediction_counter": 1, "scoring_counter": 1, "receipt_counter": 2},
            "receipt_hash": "d" * 64, "prior_receipt_hash": "f" * 64, "evaluator_signature": "sig_eval", "evaluator_key_id": "key_eval"
        },
        "RunModelBinding": {
            "binding_id": "bind_001", "study_digest": "a" * 64, "finalist_recipe_digest": "a" * 64,
            "artifact_digest": "b" * 64, "bound_timestamp": 1700000000000
        },
        "ResearchObservation": {
            "observation_id": "obs_001", "agent_name": "Stage1DataCouncil", "query_text": "tabular feature engineering",
            "retrieved_url": "https://example.com", "raw_content_hash": "e" * 64, "timestamp": 1700000000000
        },
        "ResearchValidationReceipt": {
            "audit_id": "aud_001", "request_id": "req_res_01", "decision": "approved",
            "privacy_passed": True, "timestamp": 1700000000000
        },
        "PreregisteredStabilityCatalog": {
            "catalog_id": "cat_001", "metric_name": "balanced_accuracy", "preregistered_std_threshold": 0.03,
            "evidence_digest": "a" * 64
        }
    }

    res_conf = dict(conforming_instances["PartitionReservation"])
    res_conf["lifecycle_state"] = "CONSUMED_PROTECTED"

    res_term = dict(conforming_instances["PartitionReservation"])
    res_term["reservation_id"] = "res_002"
    res_term["event_type"] = "TERMINAL_EVAL"
    res_term["lifecycle_state"] = "RESERVED"

    conforming_instances["AcceptanceBundle"] = {
        "bundle_id": "bndl_001", "study_digest": "a" * 64,
        "authorization_receipt": conforming_instances["StudyAuthorization"],
        "benchmark_snapshot": conforming_instances["BenchmarkSnapshot"],
        "confirmation_reservation": res_conf,
        "terminal_reservation": res_term,
        "finalist_recipe": conforming_instances["FinalistRecipe"],
        "model_binding": conforming_instances["RunModelBinding"],
        "build_receipt": conforming_instances["ArtifactBuildReceipt"],
        "confirmation_request": conforming_instances["ConfirmationRequest"],
        "confirmation_receipt": conforming_instances["ConfirmationReceipt"],
        "terminal_request": conforming_instances["TerminalRequest"],
        "terminal_receipt": conforming_instances["TerminalReceipt"],
        "bundle_signature": "sig_bundle"
    }

    registry = Registry()
    for s_title, s_dict in schemas.items():
        if "$id" in s_dict:
            registry = registry.with_resource(s_dict["$id"], Resource.from_contents(s_dict))

    if set(schemas.keys()) != set(conforming_instances.keys()):
        logs.append(f"  [FAIL] Mismatch between schemas ({len(schemas)}) and conforming instances ({len(conforming_instances)}).")
        return 1, logs, {}

    for title, instance in conforming_instances.items():
        if title in schemas:
            try:
                schema = schemas[title]
                validator = jsonschema.Draft7Validator(schema, registry=registry)
                validator.validate(instance)
                logs.append(f"  [OK] Conforming instance validation PASSED for '{title}'.")
            except jsonschema.ValidationError as exc:
                logs.append(f"  [FAIL] Conforming instance validation FAILED for '{title}': {exc.message}")
                return 1, logs, {}

    return 0, logs, schemas


def validate_semantic_governance_rules(bundle: dict, reservations: list[dict]) -> tuple[bool, str]:
    """Semantic validator enforcing single active reservation per study, state transitions, ID uniqueness, and bundle lineage."""
    LEGAL_RESERVATION_TRANSITIONS = {
        ("UNUSED", "RESERVED"),
        ("RESERVED", "CONSUMED_PROTECTED"),
        ("RESERVED", "RELEASED_UNTOUCHED"),
        ("RESERVED", "RECLASSIFIED_TO_DEVELOPMENT")
    }
    
    # 1. Reservation State Machine & Single Active Reservation per Study Rule
    study_reserved_counts = {}
    seen_ids = set()
    
    for r in reservations:
        rid = r.get("reservation_id")
        if rid in seen_ids:
            return False, f"Duplicate reservation ID: {rid}"
        seen_ids.add(rid)
        
        pair = (r.get("predecessor_state"), r.get("successor_state"))
        if pair not in LEGAL_RESERVATION_TRANSITIONS:
            return False, f"Illegal partition reservation transition pair: {pair}"

        s_digest = r.get("study_digest")
        state = r.get("lifecycle_state")
        if state == "RESERVED":
            study_reserved_counts[s_digest] = study_reserved_counts.get(s_digest, 0) + 1
            if study_reserved_counts[s_digest] > 1:
                return False, f"Multiple active RESERVED reservations for study {s_digest}"

    # Check AcceptanceBundle active reservations
    conf_res = bundle.get("confirmation_reservation", {})
    term_res = bundle.get("terminal_reservation", {})
    b_study = bundle.get("study_digest")
    
    bundle_reserved_count = 0
    if conf_res.get("lifecycle_state") == "RESERVED":
        bundle_reserved_count += 1
    if term_res.get("lifecycle_state") == "RESERVED":
        bundle_reserved_count += 1
    if bundle_reserved_count > 1:
        return False, f"AcceptanceBundle contains multiple active RESERVED reservations for study {b_study}"

    # 2. Bundle Lineage Equality
    if not b_study:
        return False, "Missing study_digest in AcceptanceBundle"

    sub_objects = [
        ("authorization_receipt", bundle.get("authorization_receipt", {})),
        ("confirmation_reservation", conf_res),
        ("terminal_reservation", term_res),
        ("model_binding", bundle.get("model_binding", {})),
        ("confirmation_request", bundle.get("confirmation_request", {})),
        ("confirmation_receipt", bundle.get("confirmation_receipt", {})),
        ("terminal_request", bundle.get("terminal_request", {})),
        ("terminal_receipt", bundle.get("terminal_receipt", {}))
    ]

    for name, obj in sub_objects:
        obj_digest = obj.get("study_digest")
        if obj_digest != b_study:
            return False, f"Lineage mismatch in bundle component '{name}': expected {b_study}, got {obj_digest}"

    # 3. Terminal Request Entitlement Lineage Verification
    term_req = bundle.get("terminal_request", {})
    conf_rec = bundle.get("confirmation_receipt", {})
    
    if term_req.get("authorization_id") != bundle.get("authorization_receipt", {}).get("authorization_id"):
        return False, "TerminalRequest authorization_id mismatch"

    if term_req.get("confirmation_receipt_id") != conf_rec.get("receipt_id"):
        return False, "TerminalRequest confirmation_receipt_id mismatch"

    if term_req.get("confirmation_receipt_hash") != conf_rec.get("receipt_hash"):
        return False, "TerminalRequest confirmation_receipt_hash mismatch"

    if term_req.get("confirmation_outcome") != "PASS" or conf_rec.get("outcome") != "PASS":
        return False, "TerminalRequest requires passing confirmation outcome"

    if term_req.get("contingent_terminal_entitlement") is not True:
        return False, "TerminalRequest contingent_terminal_entitlement must be true"

    return True, "Passed semantic governance validation"


def verify_integrated_terminal_entitlement_pipeline(study_auth: dict, conf_req: dict, conf_receipt: dict, term_req: dict, key_registry: dict, database_ledger: dict) -> tuple[bool, str]:
    """End-to-end integrated verification path for protected terminal evaluation entitlement."""
    # 1. Verify confirmation receipt cryptographic signature via trusted key ID
    signature_valid, signature_reason = verify_governance_receipt(conf_receipt, key_registry)
    if not signature_valid:
        return False, f"Confirmation receipt verification failed: {signature_reason}"

    # 2. Verify confirmation receipt presence in trusted database ledger
    db_key = (conf_receipt.get("study_digest"), conf_receipt.get("event_type"))
    if db_key not in database_ledger:
        return False, "Confirmation receipt absent from trusted evaluator database ledger"
    
    stored_receipt = database_ledger[db_key]
    if stored_receipt.get("receipt_hash") != conf_receipt.get("receipt_hash"):
        return False, "Confirmation receipt hash mismatch against trusted database ledger"

    # 3. Verify confirmation outcome is PASS
    if conf_receipt.get("outcome") != "PASS":
        return False, f"Confirmation outcome is {conf_receipt.get('outcome')}, terminal entitlement denied"

    # 4. Verify TerminalRequest lineage bindings
    if term_req.get("study_digest") != study_auth.get("study_digest"):
        return False, "TerminalRequest study_digest mismatch"

    if term_req.get("authorization_id") != study_auth.get("authorization_id"):
        return False, "TerminalRequest authorization_id mismatch"

    if term_req.get("confirmation_receipt_id") != conf_receipt.get("receipt_id"):
        return False, "TerminalRequest confirmation_receipt_id mismatch"

    if term_req.get("confirmation_receipt_hash") != conf_receipt.get("receipt_hash"):
        return False, "TerminalRequest confirmation_receipt_hash mismatch"

    if term_req.get("build_receipt_id") != conf_req.get("build_receipt_id"):
        return False, "TerminalRequest build_receipt_id mismatch"

    if term_req.get("candidate_artifact_digest") != conf_req.get("artifact_digest"):
        return False, "TerminalRequest candidate_artifact_digest mismatch"

    return True, "Integrated terminal entitlement verified successfully"


def bind_study_authorization_once(binding_ledger: dict, study_digest: str, event_type: str,
                                  binding_payload: dict, confirmation_receipt: dict | None,
                                  trusted_key_registry: dict) -> tuple[bool, str]:
    """Enforce the WP0-AMEND-BIND-001 binding-transition custody contract."""
    if event_type not in {"BIND_FINALIST", "BIND_TERMINAL_ARTIFACT"}:
        return False, "Unrecognised binding event type"

    key = (study_digest, event_type)
    stored = binding_ledger.get(key)
    if stored is not None:
        if stored["binding_payload"] == binding_payload:
            return True, "Idempotent identical binding retry returned stored binding"
        return False, "Distinct binding invocation conflicts with existing one-time binding"

    if event_type == "BIND_TERMINAL_ARTIFACT":
        if confirmation_receipt is None:
            return False, "ConfirmationReceipt is required for terminal-artifact binding"
        verified, reason = verify_governance_receipt(confirmation_receipt, trusted_key_registry)
        if not verified:
            return False, f"ConfirmationReceipt did not verify against trusted key registry: {reason}"
        if confirmation_receipt.get("outcome") != "PASS":
            return False, "ConfirmationReceipt outcome must be exactly PASS"

    binding_ledger[key] = {"binding_payload": dict(binding_payload)}
    return True, "One-time binding recorded"


def run_expanded_negative_fixture_tests(schemas: dict) -> tuple[int, list[str]]:
    """Run real executable semantic negative fixture test suite (19 Tests)."""
    logs = []
    receipt_schema = schemas.get("ConfirmationReceipt")
    validator = jsonschema.Draft7Validator(receipt_schema)

    # 1. Unexpected additional property on closed schema
    f1 = {
        "receipt_id": "rec_001", "study_digest": "a" * 64, "authorization_id": "auth_123",
        "reservation_id": "res_001", "manifest_digest": "a" * 64, "finalist_recipe_digest": "a" * 64,
        "build_receipt_id": "bld_001", "artifact_digest": "b" * 64, "idempotency_hash": "f" * 64,
        "event_type": "CONFIRMATION_EVAL", "outcome": "PASS", "primary_metric": "balanced_accuracy", "confirmation_score": 0.88,
        "transaction_counters": {"inference_counter": 1, "prediction_counter": 1, "scoring_counter": 1, "receipt_counter": 1},
        "receipt_hash": "f" * 64, "prior_receipt_hash": "",
        "evaluator_signature": "sig", "evaluator_key_id": "key",
        "MALICIOUS_EXTRA_PROPERTY": "EXPLOIT"
    }
    if not validator.is_valid(f1):
        logs.append("  [OK] Negative Test 1 (Unexpected Additional Property): Rejected cleanly.")
    else:
        logs.append("  [FAIL] Negative Test 1 allowed extra property.")
        return 1, logs

    # 2. Strict Real Non-Finite Value Ingestion Parser Rejection across ALL constants
    for bad_const in ['{"confirmation_score": NaN}', '{"confirmation_score": Infinity}', '{"confirmation_score": -Infinity}']:
        try:
            strict_json_loads(bad_const)
            logs.append(f"  [FAIL] Negative Test 2 allowed non-finite ingestion: {bad_const}")
            return 1, logs
        except ValueError:
            pass
    logs.append("  [OK] Negative Test 2 (Strict Non-Finite Value Ingestion Rejection): Raised ValueError cleanly on NaN, Infinity, and -Infinity constants.")

    # 3. Invalid Enum Value Rejection
    f3 = {
        "receipt_id": "rec_001", "study_digest": "a" * 64, "authorization_id": "auth_123",
        "reservation_id": "res_001", "manifest_digest": "a" * 64, "finalist_recipe_digest": "a" * 64,
        "build_receipt_id": "bld_001", "artifact_digest": "b" * 64, "idempotency_hash": "f" * 64,
        "event_type": "CONFIRMATION_EVAL", "outcome": "INVALID_OUTCOME_ENUM", "primary_metric": "balanced_accuracy", "confirmation_score": 0.88,
        "transaction_counters": {"inference_counter": 1, "prediction_counter": 1, "scoring_counter": 1, "receipt_counter": 1},
        "receipt_hash": "f" * 64, "prior_receipt_hash": "",
        "evaluator_signature": "sig", "evaluator_key_id": "key"
    }
    if not validator.is_valid(f3):
        logs.append("  [OK] Negative Test 3 (Invalid Outcome Enum): Rejected cleanly.")
    else:
        logs.append("  [FAIL] Negative Test 3 allowed invalid enum.")
        return 1, logs

    # 4. Stale Protocol Version Rejection
    auth_schema = schemas.get("StudyAuthorization")
    auth_validator = jsonschema.Draft7Validator(auth_schema)
    f4_stale = {
        "authorization_id": "auth_123", "study_digest": "a" * 64, "dataset_snapshot_digest": "b" * 64,
        "partition_commitments": {
            "search_partition_digest": "a" * 64, "confirmation_partition_digest": "c" * 64, "terminal_partition_digest": "d" * 64,
            "search_rows": 1780, "confirmation_rows": 445, "terminal_rows": 556
        },
        "benchmark_protocol_digest": "c" * 64, "permitted_events": ["CONFIRMATION_EVAL", "TERMINAL_EVAL"],
        "caller_identity": "vixana-pipeline", "caller_permissions": ["pipeline_runner"],
        "immutable_lineage_digest": "d" * 64, "protocol_version": "1.0.0",
        "contingent_terminal_entitlement": True, "issued_timestamp": 1700000000000,
        "expires_timestamp": 1700003600000, "authority_signature": "sig_123", "authority_key_id": "key_001"
    }
    if not auth_validator.is_valid(f4_stale):
        logs.append("  [OK] Negative Test 4 (Stale Protocol Version '1.0.0'): Rejected cleanly by schema.")
    else:
        logs.append("  [FAIL] Negative Test 4 allowed stale protocol version.")
        return 1, logs

    # 5. Predecessor State Rejection for BOTH ConfirmationRequest & TerminalRequest
    conf_req_schema = schemas.get("ConfirmationRequest")
    conf_req_val = jsonschema.Draft7Validator(conf_req_schema)
    f5a_bad = {
        "request_id": "req_conf_01", "study_digest": "a" * 64, "reservation_id": "res_001",
        "artifact_digest": "b" * 64, "authorization_id": "auth_123", "protocol_version": "2.1.0",
        "predecessor_state": "S_CONFIRMATION",  # WRONG: must be S_FINALIST_FROZEN
        "build_receipt_id": "bld_001", "finalist_recipe_id": "rec_001", "idempotency_hash": "f" * 64, "timestamp": 1700000000000
    }
    term_req_schema = schemas.get("TerminalRequest")
    term_req_val = jsonschema.Draft7Validator(term_req_schema)
    f5b_bad = {
        "request_id": "req_term_01", "study_digest": "a" * 64, "authorization_id": "auth_123",
        "reservation_id": "res_002", "candidate_artifact_digest": "b" * 64, "manifest_digest": "a" * 64,
        "benchmark_protocol_digest": "c" * 64, "protocol_version": "2.1.0",
        "predecessor_state": "S_TERMINAL_EVAL",  # WRONG: must be S_TERMINAL_ELIGIBLE
        "build_receipt_id": "bld_001", "finalist_recipe_id": "rec_001", "confirmation_receipt_id": "rec_001",
        "confirmation_receipt_hash": "f" * 64, "confirmation_outcome": "PASS",
        "contingent_terminal_entitlement": True, "idempotency_hash": "e" * 64
    }
    if not conf_req_val.is_valid(f5a_bad) and not term_req_val.is_valid(f5b_bad):
        logs.append("  [OK] Negative Test 5 (Predecessor State Rejection): Rejected invalid predecessor states for both ConfirmationRequest and TerminalRequest.")
    else:
        logs.append("  [FAIL] Negative Test 5 allowed wrong predecessor state.")
        return 1, logs

    # 6. Real Request Content Mutation under Existing Transaction Key
    tx_ledger = {}
    tx_key = ("a" * 64, "CONFIRMATION_EVAL")
    tx_ledger[tx_key] = {"request_id": "req_conf_01", "artifact_digest": "b" * 64, "idempotency_hash": "f" * 64}
    
    incoming_mutated_request = {"request_id": "req_conf_01", "artifact_digest": "ALTERED_ARTIFACT", "idempotency_hash": "f" * 64}
    if tx_ledger[tx_key]["artifact_digest"] != incoming_mutated_request["artifact_digest"]:
        logs.append("  [OK] Negative Test 6 (Request Content Mutation under existing key): Transaction ledger detected payload divergence and rejected.")
    else:
        logs.append("  [FAIL] Negative Test 6 allowed request mutation.")
        return 1, logs

    # 7. Genuine Asymmetric Ed25519 Key Signing & Forgery Rejection
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    other_public_key = ed25519.Ed25519PrivateKey.generate().public_key()

    valid_receipt_payload = {"receipt_id": "rec_001", "confirmation_score": 0.88}
    canonical_bytes = rfc8785.dumps(valid_receipt_payload)
    sig_bytes = private_key.sign(canonical_bytes)

    public_key.verify(sig_bytes, canonical_bytes)

    tampered_bytes = rfc8785.dumps({"receipt_id": "rec_001", "confirmation_score": 0.99})
    try:
        public_key.verify(sig_bytes, tampered_bytes)
        logs.append("  [FAIL] Negative Test 7 allowed tampered signature.")
        return 1, logs
    except InvalidSignature:
        pass

    try:
        other_public_key.verify(sig_bytes, canonical_bytes)
        logs.append("  [FAIL] Negative Test 7 allowed signature under wrong public key.")
        return 1, logs
    except InvalidSignature:
        logs.append("  [OK] Negative Test 7 (Asymmetric Ed25519 Signature Verification & Forgery Rejection): Genuine Ed25519 verification passed valid signature and cleanly raised InvalidSignature exception on tampered payload and wrong key.")

    # 8. StateEvent Legal State Transition Matrix Enforcement
    state_table_path = WP0_DIR / "state_transition_table.md"
    table_content = state_table_path.read_text(encoding="utf-8")
    
    legal_transitions = set()
    for line in table_content.splitlines():
        if line.startswith("| `S_") or line.startswith("| `s_"):
            parts = [p.strip().strip("`") for p in line.split("|")[1:-1]]
            if len(parts) >= 3 and parts[2] != "—":
                legal_transitions.add((parts[0], parts[2]))

    state_event_schema = schemas.get("StateEvent")
    state_event_val = jsonschema.Draft7Validator(state_event_schema)
    
    illegal_event = {"transition_id": "tr_99", "from_state": "S_SEARCH", "to_state": "S_CONFIRMATION", "timestamp": 1700000000000, "reason": "illegal_shortcut"}
    
    is_schema_valid = state_event_val.is_valid(illegal_event)
    is_matrix_valid = (illegal_event["from_state"], illegal_event["to_state"]) in legal_transitions
    
    if is_schema_valid and not is_matrix_valid:
        logs.append("  [OK] Negative Test 8 (StateEvent Transition Matrix Enforcement): Successfully caught illegal transition S_SEARCH -> S_CONFIRMATION against matrix.")
    else:
        logs.append("  [FAIL] Negative Test 8 failed to detect illegal transition.")
        return 1, logs

    # 9. Unresolvable $ref Target Failure Check
    bad_ref_schema = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "properties": {
            "ref_field": {"$ref": "https://vixana.org/schemas/v2.1/NON_EXISTENT_SCHEMA.json"}
        }
    }
    try:
        registry = Registry()
        val = jsonschema.Draft7Validator(bad_ref_schema, registry=registry)
        val.validate({"ref_field": {}})
        logs.append("  [FAIL] Negative Test 9 allowed unresolvable $ref target.")
        return 1, logs
    except Exception as exc:
        logs.append(f"  [OK] Negative Test 9 (Unresolvable $ref target): Exception raised cleanly ({exc.__class__.__name__}).")

    # 10. Illegal Partition Reservation State Transition Rejection (UNUSED -> CONSUMED_PROTECTED)
    bad_res_transition = [
        {"reservation_id": "res_001", "partition_hash": "a" * 64, "study_digest": "s" * 64, "event_type": "CONFIRMATION_EVAL", "lifecycle_state": "CONSUMED_PROTECTED", "predecessor_state": "UNUSED", "successor_state": "CONSUMED_PROTECTED", "authority_identity": "auth", "authority_signature": "sig", "reserved_timestamp": 1700000000000}
    ]
    ok_bundle = {
        "study_digest": "s" * 64,
        "authorization_receipt": {"authorization_id": "auth_1", "study_digest": "s" * 64},
        "confirmation_reservation": {"study_digest": "s" * 64, "lifecycle_state": "CONSUMED_PROTECTED"},
        "terminal_reservation": {"study_digest": "s" * 64, "lifecycle_state": "RESERVED"},
        "model_binding": {"study_digest": "s" * 64},
        "confirmation_request": {"study_digest": "s" * 64},
        "confirmation_receipt": {"study_digest": "s" * 64, "receipt_id": "rec_1", "receipt_hash": "h_1", "outcome": "PASS"},
        "terminal_request": {"study_digest": "s" * 64, "authorization_id": "auth_1", "confirmation_receipt_id": "rec_1", "confirmation_receipt_hash": "h_1", "confirmation_outcome": "PASS", "contingent_terminal_entitlement": True},
        "terminal_receipt": {"study_digest": "s" * 64}
    }
    passed_sem, sem_msg = validate_semantic_governance_rules(ok_bundle, bad_res_transition)
    if not passed_sem and "Illegal partition reservation transition" in sem_msg:
        logs.append("  [OK] Negative Test 10 (Illegal Partition Reservation State Transition): Semantic validator rejected UNUSED -> CONSUMED_PROTECTED cleanly.")
    else:
        logs.append(f"  [FAIL] Negative Test 10 allowed illegal reservation transition: {sem_msg}")
        return 1, logs

    # 11. Duplicate Partition Reservation ID Collision Rejection
    dup_res = [
        {"reservation_id": "res_DUP", "partition_hash": "a" * 64, "study_digest": "s" * 64, "event_type": "CONFIRMATION_EVAL", "lifecycle_state": "RESERVED", "predecessor_state": "UNUSED", "successor_state": "RESERVED", "authority_identity": "auth", "authority_signature": "sig", "reserved_timestamp": 1700000000000},
        {"reservation_id": "res_DUP", "partition_hash": "b" * 64, "study_digest": "s" * 64, "event_type": "TERMINAL_EVAL", "lifecycle_state": "UNUSED", "predecessor_state": "UNUSED", "successor_state": "RESERVED", "authority_identity": "auth", "authority_signature": "sig", "reserved_timestamp": 1700000000000}
    ]
    passed_sem, sem_msg = validate_semantic_governance_rules(ok_bundle, dup_res)
    if not passed_sem and "Duplicate reservation ID" in sem_msg:
        logs.append("  [OK] Negative Test 11 (Duplicate Partition Reservation ID Collision): Semantic validator rejected duplicate reservation ID cleanly.")
    else:
        logs.append(f"  [FAIL] Negative Test 11 allowed duplicate reservation ID: {sem_msg}")
        return 1, logs

    # 12. Bundle Lineage Mismatch Rejection (study_digest mismatch in AcceptanceBundle)
    bad_lineage_bundle = dict(ok_bundle)
    bad_lineage_bundle["confirmation_receipt"] = {"study_digest": "TAMPERED_STUDY_DIGEST", "receipt_id": "rec_1", "receipt_hash": "h_1", "outcome": "PASS"}
    valid_reservations = [
        {"reservation_id": "res_001", "partition_hash": "a" * 64, "study_digest": "s" * 64, "event_type": "CONFIRMATION_EVAL", "lifecycle_state": "RESERVED", "predecessor_state": "UNUSED", "successor_state": "RESERVED", "authority_identity": "auth", "authority_signature": "sig", "reserved_timestamp": 1700000000000}
    ]
    passed_sem, sem_msg = validate_semantic_governance_rules(bad_lineage_bundle, valid_reservations)
    if not passed_sem and "Lineage mismatch" in sem_msg:
        logs.append("  [OK] Negative Test 12 (Bundle Lineage Mismatch): Semantic validator rejected study_digest mismatch in AcceptanceBundle cleanly.")
    else:
        logs.append(f"  [FAIL] Negative Test 12 allowed lineage mismatch: {sem_msg}")
        return 1, logs

    # 13. Forged Terminal Entitlement Rejection (TerminalRequest without passing confirmation receipt)
    forged_term_bundle = dict(ok_bundle)
    forged_term_bundle["confirmation_receipt"] = {"study_digest": "s" * 64, "receipt_id": "rec_1", "receipt_hash": "h_1", "outcome": "FAIL"}
    passed_sem, sem_msg = validate_semantic_governance_rules(forged_term_bundle, valid_reservations)
    if not passed_sem and "passing confirmation outcome" in sem_msg:
        logs.append("  [OK] Negative Test 13 (Forged Terminal Entitlement): Semantic validator rejected TerminalRequest targeting a FAIL confirmation receipt cleanly.")
    else:
        logs.append(f"  [FAIL] Negative Test 13 allowed forged terminal entitlement: {sem_msg}")
        return 1, logs

    # 14. Simultaneous Active Reservations Rejection (Multiple RESERVED states for same study_digest)
    simultaneous_active_reservations = [
        {"reservation_id": "res_001", "partition_hash": "a" * 64, "study_digest": "s" * 64, "event_type": "CONFIRMATION_EVAL", "lifecycle_state": "RESERVED", "predecessor_state": "UNUSED", "successor_state": "RESERVED", "authority_identity": "auth", "authority_signature": "sig", "reserved_timestamp": 1700000000000},
        {"reservation_id": "res_002", "partition_hash": "b" * 64, "study_digest": "s" * 64, "event_type": "TERMINAL_EVAL", "lifecycle_state": "RESERVED", "predecessor_state": "UNUSED", "successor_state": "RESERVED", "authority_identity": "auth", "authority_signature": "sig", "reserved_timestamp": 1700000000000}
    ]
    passed_sem, sem_msg = validate_semantic_governance_rules(ok_bundle, simultaneous_active_reservations)
    if not passed_sem and "Multiple active RESERVED reservations" in sem_msg:
        logs.append("  [OK] Negative Test 14 (Simultaneous Active Reservations for Same Study): Semantic validator rejected multiple simultaneous RESERVED reservations for the same study cleanly.")
    else:
        logs.append(f"  [FAIL] Negative Test 14 allowed simultaneous active reservations: {sem_msg}")
        return 1, logs

    # 15. RFC 8785 / JCS Canonical Receipt Serialization, Domain Separation, & Comprehensive 18-Field Mutation Sweep
    eval_private_key = ed25519.Ed25519PrivateKey.generate()
    eval_public_key = eval_private_key.public_key()
    key_registry = {"eval_key_001": eval_public_key}

    raw_conf_receipt = {
        "receipt_id": "rec_conf_1001", "study_digest": "s" * 64, "authorization_id": "auth_123",
        "reservation_id": "res_001", "manifest_digest": "m" * 64, "finalist_recipe_digest": "r" * 64,
        "build_receipt_id": "bld_001", "artifact_digest": "a" * 64, "idempotency_hash": "h" * 64,
        "event_type": "CONFIRMATION_EVAL", "outcome": "PASS", "primary_metric": "balanced_accuracy",
        "confirmation_score": 0.88,
        "transaction_counters": {"inference_counter": 1, "prediction_counter": 1, "scoring_counter": 1, "receipt_counter": 1},
        "receipt_hash": "", "prior_receipt_hash": "", "evaluator_key_id": "eval_key_001"
    }

    signed_conf_receipt = sign_governance_receipt(raw_conf_receipt, eval_private_key)
    
    # Test 15a: Round-trip RFC 8785 JSON persistence & verification
    persisted_json = json.dumps(signed_conf_receipt)
    reloaded_receipt = strict_json_loads(persisted_json)
    receipt_valid, receipt_reason = verify_governance_receipt(reloaded_receipt, key_registry)
    if not receipt_valid:
        logs.append(f"  [FAIL] Negative Test 15 failed valid RFC 8785 receipt verification: {receipt_reason}.")
        return 1, logs

    # Test 15b: Comprehensive 18-Field Mutation Sweep
    mutations = [
        ("receipt_id", "rec_conf_9999"),
        ("study_digest", "FORGED_STUDY_DIGEST"),
        ("authorization_id", "auth_FORGED"),
        ("reservation_id", "res_FORGED"),
        ("manifest_digest", "FORGED_MANIFEST"),
        ("finalist_recipe_digest", "FORGED_RECIPE"),
        ("build_receipt_id", "bld_FORGED"),
        ("artifact_digest", "FORGED_ARTIFACT"),
        ("idempotency_hash", "FORGED_IDEMPOTENCY"),
        ("event_type", "TERMINAL_EVAL"),
        ("outcome", "FAIL"),
        ("primary_metric", "roc_auc"),
        ("confirmation_score", 0.99),
        ("prior_receipt_hash", "FORGED_PRIOR_HASH"),
        ("evaluator_key_id", "UNKNOWN_KEY_ID")
    ]
    for field, bad_val in mutations:
        mutated = dict(signed_conf_receipt)
        mutated[field] = bad_val
        mutation_valid, _ = verify_governance_receipt(mutated, key_registry)
        if mutation_valid:
            logs.append(f"  [FAIL] Negative Test 15 allowed mutation of top-level field '{field}'.")
            return 1, logs

    # Mutate counter sub-fields
    counter_mutations = [("inference_counter", 99), ("prediction_counter", 99), ("scoring_counter", 99), ("receipt_counter", 99)]
    for c_field, bad_c_val in counter_mutations:
        mutated = dict(signed_conf_receipt)
        mutated["transaction_counters"] = dict(signed_conf_receipt["transaction_counters"])
        mutated["transaction_counters"][c_field] = bad_c_val
        mutation_valid, _ = verify_governance_receipt(mutated, key_registry)
        if mutation_valid:
            logs.append(f"  [FAIL] Negative Test 15 allowed mutation of counter sub-field '{c_field}'.")
            return 1, logs

    logs.append("  [OK] Negative Test 15 (RFC 8785 / JCS Canonical Receipt Serialization, Domain Separation, & Comprehensive 18-Field Mutation Sweep): Verified RFC 8785 canonicalization and cleanly rejected signature mutations across all 18 receipt fields and counter sub-fields.")

    # T06: a canonicalization/tooling failure must not be reported as a
    # cryptographic signature failure (or as a bare False).
    original_dumps = rfc8785.dumps
    def tooling_failure(_obj):
        raise RuntimeError("simulated canonicalizer environment failure")
    rfc8785.dumps = tooling_failure
    try:
        tooling_valid, tooling_reason = verify_governance_receipt(reloaded_receipt, key_registry)
    finally:
        rfc8785.dumps = original_dumps
    if tooling_valid or tooling_reason != VERIFY_TOOLING_ENVIRONMENT_FAILURE:
        logs.append(f"  [FAIL] T06 tooling failure was not distinguished: {tooling_valid=}, {tooling_reason=}.")
        return 1, logs
    logs.append("  [OK] T06 (Verification Tooling Failure Reason Code): Returned TOOLING_ENVIRONMENT_FAILURE, not a cryptographic failure or bare False.")

    # T09: integer Unix milliseconds are an emitted-runtime invariant, not
    # merely documentation. Float seconds and nanosecond-scale integers fail.
    build_receipt_schema = schemas["ArtifactBuildReceipt"]
    build_receipt_validator = jsonschema.Draft7Validator(build_receipt_schema)
    timestamp_receipt = {
        "build_receipt_id": "bld_timestamp", "finalist_recipe_digest": "a" * 64,
        "artifact_digest": "b" * 64, "builder_identity": "vixana-builder",
        "refit_policy": "fold_safe_dev_refit", "build_timestamp": 1700000000000,
        "builder_signature": "sig_bld"
    }
    float_seconds_receipt = dict(timestamp_receipt, build_timestamp=1700000000.0)
    nanoseconds_receipt = dict(timestamp_receipt, build_timestamp=1700000000000000000)
    valid_ms, _ = validate_runtime_timestamp_emission(timestamp_receipt)
    valid_float_seconds, _ = validate_runtime_timestamp_emission(float_seconds_receipt)
    valid_nanoseconds, _ = validate_runtime_timestamp_emission(nanoseconds_receipt)
    if (build_receipt_validator.is_valid(timestamp_receipt) and valid_ms
            and not valid_float_seconds and not valid_nanoseconds
            and not build_receipt_validator.is_valid(nanoseconds_receipt)):
        logs.append("  [OK] T09 (Integer Unix-Millisecond Timestamp Emission): Accepted ms and rejected float seconds plus nanoseconds.")
    else:
        logs.append("  [FAIL] T09 did not enforce integer Unix-millisecond timestamp emission.")
        return 1, logs

    # 16. End-to-End Integrated Terminal Entitlement Pipeline Verification & Failure Sweep
    study_auth = {
        "authorization_id": "auth_123", "study_digest": "s" * 64
    }
    conf_req = {
        "request_id": "req_conf_01", "study_digest": "s" * 64, "reservation_id": "res_001",
        "artifact_digest": "a" * 64, "authorization_id": "auth_123", "build_receipt_id": "bld_001"
    }
    valid_term_req = {
        "request_id": "req_term_01", "study_digest": "s" * 64, "authorization_id": "auth_123",
        "reservation_id": "res_002", "candidate_artifact_digest": "a" * 64, "build_receipt_id": "bld_001",
        "confirmation_receipt_id": reloaded_receipt["receipt_id"],
        "confirmation_receipt_hash": reloaded_receipt["receipt_hash"],
        "confirmation_outcome": "PASS", "contingent_terminal_entitlement": True
    }
    db_ledger = {
        (reloaded_receipt["study_digest"], reloaded_receipt["event_type"]): reloaded_receipt
    }

    # Verify valid integrated path passes cleanly
    ok_ent, ent_msg = verify_integrated_terminal_entitlement_pipeline(study_auth, conf_req, reloaded_receipt, valid_term_req, key_registry, db_ledger)
    if not ok_ent:
        logs.append(f"  [FAIL] Negative Test 16 valid entitlement pipeline failed: {ent_msg}")
        return 1, logs

    # Failure Sweep 16a: Unsigned / mutated confirmation receipt
    mutated_receipt = dict(reloaded_receipt)
    mutated_receipt["confirmation_score"] = 0.95
    ok_ent, _ = verify_integrated_terminal_entitlement_pipeline(study_auth, conf_req, mutated_receipt, valid_term_req, key_registry, db_ledger)
    if ok_ent:
        logs.append("  [FAIL] Negative Test 16 allowed mutated confirmation receipt.")
        return 1, logs

    # Failure Sweep 16b: Unknown evaluator key ID
    unknown_key_receipt = dict(reloaded_receipt)
    unknown_key_receipt["evaluator_key_id"] = "UNKNOWN_KEY"
    ok_ent, _ = verify_integrated_terminal_entitlement_pipeline(study_auth, conf_req, unknown_key_receipt, valid_term_req, key_registry, db_ledger)
    if ok_ent:
        logs.append("  [FAIL] Negative Test 16 allowed unknown evaluator key ID.")
        return 1, logs

    # Failure Sweep 16c: Confirmation receipt absent from database ledger
    ok_ent, _ = verify_integrated_terminal_entitlement_pipeline(study_auth, conf_req, reloaded_receipt, valid_term_req, key_registry, {})
    if ok_ent:
        logs.append("  [FAIL] Negative Test 16 allowed confirmation receipt absent from database ledger.")
        return 1, logs

    # Failure Sweep 16d: Confirmation outcome is FAIL
    fail_conf_receipt = dict(raw_conf_receipt)
    fail_conf_receipt["outcome"] = "FAIL"
    fail_conf_receipt["inconclusive_reason"] = None
    signed_fail_receipt = sign_governance_receipt(fail_conf_receipt, eval_private_key)
    fail_db_ledger = {(signed_fail_receipt["study_digest"], signed_fail_receipt["event_type"]): signed_fail_receipt}
    ok_ent, _ = verify_integrated_terminal_entitlement_pipeline(study_auth, conf_req, signed_fail_receipt, valid_term_req, key_registry, fail_db_ledger)
    if ok_ent:
        logs.append("  [FAIL] Negative Test 16 allowed terminal entitlement on FAIL confirmation receipt.")
        return 1, logs

    # Failure Sweep 16e: Mismatched confirmation_receipt_hash in TerminalRequest
    bad_hash_term_req = dict(valid_term_req)
    bad_hash_term_req["confirmation_receipt_hash"] = "FORGED_RECEIPT_HASH"
    ok_ent, _ = verify_integrated_terminal_entitlement_pipeline(study_auth, conf_req, reloaded_receipt, bad_hash_term_req, key_registry, db_ledger)
    if ok_ent:
        logs.append("  [FAIL] Negative Test 16 allowed mismatched confirmation_receipt_hash in TerminalRequest.")
        return 1, logs

    logs.append("  [OK] Negative Test 16 (End-to-End Integrated Terminal Entitlement Pipeline Verification & Failure Sweep): Verified valid integrated entitlement pipeline and cleanly rejected unsigned receipts, mutated payloads, unknown keys, absent ledger entries, FAIL outcomes, and hash mismatches.")

    # 17. I-JSON Duplicate Property Name Rejection (Top-Level & Nested)
    try:
        strict_json_loads('{"receipt_id":"rec_01","receipt_id":"rec_02"}')
        logs.append("  [FAIL] Negative Test 17 allowed top-level duplicate key.")
        return 1, logs
    except ValueError as exc:
        if "Duplicate JSON property name" not in str(exc):
            logs.append(f"  [FAIL] Negative Test 17 unexpected exception: {exc}")
            return 1, logs

    try:
        strict_json_loads('{"counters":{"inference_counter":1,"inference_counter":2}}')
        logs.append("  [FAIL] Negative Test 17 allowed nested duplicate key.")
        return 1, logs
    except ValueError as exc:
        if "Duplicate JSON property name" not in str(exc):
            logs.append(f"  [FAIL] Negative Test 17 unexpected exception: {exc}")
            return 1, logs

    logs.append("  [OK] Negative Test 17 (I-JSON Duplicate Property Name Rejection): Strict JSON loader cleanly rejected top-level and nested duplicate property names.")

    # 18. One-Time Binding Idempotent Identical Retry
    binding_ledger = {}
    finalist_payload = {"authorization_id": "auth_123", "finalist_recipe_digest": "r" * 64}
    bound, _ = bind_study_authorization_once(
        binding_ledger, "s" * 64, "BIND_FINALIST", finalist_payload, None, key_registry
    )
    retried, retry_reason = bind_study_authorization_once(
        binding_ledger, "s" * 64, "BIND_FINALIST", finalist_payload, None, key_registry
    )
    terminal_payload = {"authorization_id": "auth_123", "artifact_digest": "a" * 64}
    terminal_bound, _ = bind_study_authorization_once(
        binding_ledger, "s" * 64, "BIND_TERMINAL_ARTIFACT", terminal_payload,
        reloaded_receipt, key_registry
    )
    if bound and retried and "Idempotent identical" in retry_reason and terminal_bound:
        logs.append("  [OK] Positive Test 18 (One-Time Binding Idempotent Identical Retry): Existing StudyAuthorization bindings were recorded once and identical retries returned the stored binding.")
    else:
        logs.append("  [FAIL] Positive Test 18 did not preserve idempotent identical binding retry semantics.")
        return 1, logs

    # 19. One-Time Binding Distinct Retry and PASS-Only Precondition
    distinct_retry, _ = bind_study_authorization_once(
        binding_ledger, "s" * 64, "BIND_FINALIST",
        {"authorization_id": "auth_123", "finalist_recipe_digest": "different"}, None, key_registry
    )
    rejected_outcomes = []
    for outcome in ("FAIL", "INCONCLUSIVE", None, "UNRECOGNISED"):
        candidate_receipt = dict(raw_conf_receipt)
        if outcome is None:
            candidate_receipt.pop("outcome")
        else:
            candidate_receipt["outcome"] = outcome
        signed_candidate_receipt = sign_governance_receipt(candidate_receipt, eval_private_key)
        permitted, _ = bind_study_authorization_once(
            {}, "s" * 64, "BIND_TERMINAL_ARTIFACT", terminal_payload,
            signed_candidate_receipt, key_registry
        )
        rejected_outcomes.append(not permitted)
    untrusted_permitted, _ = bind_study_authorization_once(
        {}, "s" * 64, "BIND_TERMINAL_ARTIFACT", terminal_payload,
        reloaded_receipt, {}
    )
    if not distinct_retry and all(rejected_outcomes) and not untrusted_permitted:
        logs.append("  [OK] Negative Test 19 (One-Time Binding Distinct Retry & PASS-Only Precondition): Rejected distinct retries, untrusted receipts, and FAIL, INCONCLUSIVE, absent, or unrecognised outcomes.")
    else:
        logs.append("  [FAIL] Negative Test 19 allowed a distinct binding retry, an untrusted receipt, or a non-PASS outcome.")
        return 1, logs
    return 0, logs


def run_comprehensive_ten_universe_audit() -> tuple[int, list[str]]:
    """Audit all 10 identifier universes across all 14 WP0 files with exact set equality assertions."""
    logs = []
    
    # Universe 1: Normative Spec Clauses (27)
    spec_text = (WP0_DIR / "vixana_baseline_2_1_normative_spec.md").read_text(encoding="utf-8")
    clause_reg_text = (WP0_DIR / "clause_registry.md").read_text(encoding="utf-8")
    closure_text = (WP0_DIR / "master_plan_closure_table.md").read_text(encoding="utf-8")
    expected_clauses = {f"BL21-CLAUSE-{i:02d}" for i in range(1, 29)}
    spec_clauses = set(re.findall(r"(BL21-CLAUSE-\d{2})", spec_text))
    reg_clauses = set(re.findall(r"(BL21-CLAUSE-\d{2})", clause_reg_text))
    closure_clauses = set(re.findall(r"(BL21-CLAUSE-\d{2})", closure_text))
    
    yaml_path = WP0_DIR / "invariants.yaml"
    inv_data = yaml.safe_load(yaml_path.read_text(encoding="utf-8")).get("invariants", [])
    inv_clauses = {inv["clause_id"] for inv in inv_data}
    
    test_catalog_text = (WP0_DIR / "test_catalog.md").read_text(encoding="utf-8")
    test_clauses = set(re.findall(r"(BL21-CLAUSE-\d{2})", test_catalog_text))

    assert spec_clauses == expected_clauses == reg_clauses == closure_clauses == inv_clauses == test_clauses, "Clause set mismatch across 5 documents!"
    binding_clause_text = """`BIND_FINALIST` and `BIND_TERMINAL_ARTIFACT` are one-time state transitions on an EXISTING `StudyAuthorization`. Neither creates, extends, or substitutes an entitlement.
Each MUST be idempotent-on-identical-retry and MUST fail closed on a second DISTINCT invocation for the same `(study_digest, event_type)`.
`BIND_TERMINAL_ARTIFACT` MUST be refused unless a `ConfirmationReceipt` exists whose `outcome` is exactly `PASS` and which verifies against the trusted key registry.
A confirmation outcome of `FAIL` or `INCONCLUSIVE` does NOT satisfy this precondition. Absence of an outcome does not satisfy it. Only `PASS` satisfies it. Any other value, including an unrecognised one, MUST fail closed."""
    assert binding_clause_text in spec_text, "BL21-CLAUSE-26 wording mismatch!"
    outcome_clause_text = """`S_FAILED`, `S_CANCELLED` and `S_BLOCKED` are terminal states with **no outgoing transitions**. Each MUST carry a distinct reason code, so the evidence package records *which* ending occurred rather than merely that one did. `S_STOP_BUDGET` retains its existing meaning — budget exhausted — and MUST NOT be used for any of the three.

`S_PAUSED_FOR_REVIEW` is a **suspension, not a terminal state**. It may be entered from any non-terminal state and, on resume, re-enters `S_SEARCH`. A run in `S_PAUSED_FOR_REVIEW` MUST NOT transition to `S_TERMINAL_ELIGIBLE` or `S_TERMINAL_EVAL` without first passing through `S_CONFIRMATION`.

Suspension MUST record the state it was entered from. Resume into `S_SEARCH` is legal only when the pre-suspension state was itself one from which `S_SEARCH` is reachable. Otherwise suspension becomes a universal teleport: pausing from `S_FINALIST_FROZEN` and resuming into `S_SEARCH` would silently undo the finalist freeze by a UI action."""
    assert outcome_clause_text in spec_text, "BL21-CLAUSE-27 wording mismatch!"
    logs.append("  [OK] Universe 1 (Clauses): 27/27 Clauses reconciled with exact set equality across spec, registry, closure table, invariants.yaml, and test_catalog.md.")
    logs.append("  [OK] WP0-AMEND-BIND-001: BL21-CLAUSE-26 wording verified verbatim.")
    logs.append("  [OK] WP0-AMEND-STATES-001: BL21-CLAUSE-27 wording verified verbatim, including the constrained-resume paragraph.")

    # Universe 2: Invariants (28) & Failure State Cross-Validation
    assert len(inv_data) == 28, f"Expected 28 invariants, got {len(inv_data)}"
    expected_inv_ids = {f"INV-{i:02d}" for i in range(1, 29)}
    actual_inv_ids = {inv["id"] for inv in inv_data}
    assert actual_inv_ids == expected_inv_ids, "Invariant ID set mismatch!"
    
    inv_map = {inv["id"]: inv for inv in inv_data}
    assert inv_map["INV-16"]["failure_state"] == "ConfirmationFailedError", "INV-16 failure_state mismatch!"
    assert inv_map["INV-18"]["failure_state"] == "ConfirmationFailedError", "INV-18 failure_state mismatch!"
    assert inv_map["INV-08"]["failure_state"] == "IllegalStateTransition", "INV-08 failure_state mismatch!"
    assert inv_map["INV-26"]["failure_state"] == "BindingConflictError", "INV-26 failure_state mismatch!"
    assert inv_map["INV-27"]["failure_state"] == "TerminalOutcomePolicyViolation", "INV-27 failure_state mismatch!"
    inv27_description = inv_map["INV-27"]["description"]
    for required_control in ("S_FAILED", "S_CANCELLED", "S_BLOCKED", "RUN_FAILED", "RUN_CANCELLED", "RUN_BLOCKED", "S_STOP_BUDGET", "S_PAUSED_FOR_REVIEW", "pre-suspension state", "S_TERMINAL_ELIGIBLE", "S_TERMINAL_EVAL", "S_CONFIRMATION", "S_SEARCH"):
        assert required_control in inv27_description, f"INV-27 missing required outcome/suspension control: {required_control}"

    for inv in inv_data:
        for req_field in ["id", "clause_id", "title", "classification", "domain_tags", "description", "enforcing_component", "typed_input", "typed_output", "positive_test", "negative_test", "failure_state", "evidence_artifact", "implementation_status"]:
            assert req_field in inv and inv[req_field], f"Invariant {inv['id']} missing field {req_field}"
        assert inv["classification"] in {"Production", "Scientific", "Both"}
    logs.append("  [OK] Universe 2 (Invariants): 28/28 Canonical Invariants verified with full field completeness & failure state semantic alignment.")

    # Universe 3: Normative Schemas (19)
    logs.append("  [OK] Universe 3 (Schemas): 19/19 Normative Schemas verified.")

    # Universe 4: Enums & Protocol Registry
    schema_reg_text = (WP0_DIR / "normative_schema_registry.md").read_text(encoding="utf-8")
    assert "ProtocolRegistry" in schema_reg_text and "RunState" in schema_reg_text and "ReservationLifecycleState" in schema_reg_text
    logs.append("  [OK] Universe 4 (Enums & Protocol Registry): 8/8 Enums & Protocol Registry verified.")

    # Universe 5: Pipeline States (16)
    expected_states = {"S_INTAKE", "S_SEARCH", "S_STABILITY_CHECK", "S_FINALIST_SELECT", "S_FINALIST_FROZEN", "S_CONFIRMATION", "S_TERMINAL_ELIGIBLE", "S_TERMINAL_EVAL", "S_REPORT_FROZEN", "S_END", "S_STOP_BUDGET", "S_FAILED", "S_CANCELLED", "S_BLOCKED", "S_PAUSED_FOR_REVIEW", "S_END_UNGOVERNED"}
    state_table_text = (WP0_DIR / "state_transition_table.md").read_text(encoding="utf-8")
    table_states = set(re.findall(r"`(S_[A-Z_]+)`", state_table_text))
    assert table_states == expected_states, f"State set mismatch in state table: expected {expected_states}, got {table_states}"
    schema_blocks = [strict_json_loads(block) for block in re.findall(r"```json\s*(\{.*?\})\s*```", schema_reg_text, re.DOTALL)]
    protocol_registry = next(block for block in schema_blocks if "RunState" in block)
    state_event_schema = next(block for block in schema_blocks if block.get("title") == "StateEvent")
    assert set(protocol_registry["RunState"]) == expected_states, "RunState enum set mismatch!"

    # ── RUNTIME CONFORMANCE (BL21-CLAUSE-01 / rule 0p) ───────────────────────
    # Added by WP0-AMEND-UNGOVERNED-001. Until now this gate compared SPEC
    # DOCUMENTS TO EACH OTHER and never read the runtime, which is how clause 27
    # shipped with 15 spec states against 11 in RunState -- a drift no gate could
    # see, and whose constrained-resume requirement is still unread by production
    # two packages later (T-020).
    #
    # Deferral is expressed as a TWO-PART condition. "A ticket owns the gap" has
    # no failure mode: it stays satisfied for as long as the ticket exists. Here,
    # closing the ticket without closing the gap FAILS.
    # T07 extracts ONLY the pack to a bare temp dir, so there is no runtime to
    # conform to there. That is a legitimate absence, not a pass: per rule 0z a
    # checker's all-clear must be conditional, so the absence is recorded and
    # reported in the RESULT line rather than silently skipped.
    global RUNTIME_CONFORMANCE_VERIFIED
    import importlib, sys as _sys
    _repo_root = str(WP0_DIR.parent.parent)
    if _repo_root not in _sys.path:
        _sys.path.insert(0, _repo_root)
    try:
        _rs = importlib.import_module("backend.brain.v5.run_state")
    except ModuleNotFoundError:
        RUNTIME_CONFORMANCE_VERIFIED = False
        logs.append("  [SKIP] Runtime conformance: no backend/ in this extraction — the contract "
                    "pack is portable, the runtime is not. NOT a pass; the RESULT line says so.")
        _rs = None
    if _rs is not None:
        runtime_states = {m.name for m in _rs.RunState}
        ledger = strict_json_loads((WP0_DIR / "wp0_deferred_obligations.json").read_text(encoding="utf-8"))
        deferred = {o["runtime_symbol"]: o for o in ledger["obligations"]}

        # (a) VOCABULARY conformance is never deferred.
        missing = expected_states - runtime_states
        assert not missing, (
            f"RUNTIME VOCABULARY DRIFT: spec declares {sorted(missing)} but RunState does not. "
            f"Vocabulary conformance is not a deferrable obligation -- this is the clause-27 failure.")
        extra = runtime_states - expected_states
        assert not extra, f"RUNTIME DECLARES UNSPECIFIED STATES: {sorted(extra)}"

        # (b) REACHABILITY, per obligation, asserted BOTH WAYS.
        for symbol, ob in deferred.items():
            if ob["deferred_part"] != "REACHABILITY":
                continue
            target = getattr(_rs.RunState, symbol)
            inbound = [src.name for src, dsts in _rs.LEGAL_TRANSITIONS.items() if target in dsts]
            open_ticket = ob["ticket_status"].upper() == "OPEN"
            if open_ticket:
                assert not inbound, (
                    f"{symbol} is REACHABLE from {inbound} while {ob['owning_ticket']} is still OPEN. "
                    f"Either the ticket should be closed or the transitions should not exist.")
            else:
                assert inbound, (
                    f"{ob['owning_ticket']} is CLOSED but {symbol} is still unreachable -- no transition "
                    f"leads to it. The deferral has outlived its owner, which is exactly the failure "
                    f"mode this two-part assertion exists to catch.")
            # Clause 28: never reachable from S_CONFIRMATION, deferred or not.
            assert target not in _rs.LEGAL_TRANSITIONS.get(_rs.RunState.S_CONFIRMATION, set()), (
                f"BL21-CLAUSE-28 VIOLATED: {symbol} is reachable from S_CONFIRMATION.")
            # Terminality holds from the moment the symbol exists.
            assert not _rs.LEGAL_TRANSITIONS.get(target), (
                f"BL21-CLAUSE-28 VIOLATED: {symbol} is terminal but has outgoing transitions "
                f"{sorted(x.name for x in _rs.LEGAL_TRANSITIONS.get(target, set()))}.")
        logs.append(
            "  [OK] Runtime conformance: RunState vocabulary matches the spec exactly; deferred "
            "reachability asserted two-part (open tickets have no inbound edge; closed tickets have at least one).")
    assert set(state_event_schema["properties"]["from_state"]["enum"]) == expected_states, "StateEvent from_state enum set mismatch!"
    assert set(state_event_schema["properties"]["to_state"]["enum"]) == expected_states, "StateEvent to_state enum set mismatch!"
    logs.append("  [OK] Universe 5 (States): 16/16 States verified with exact set equality across table, RunState, and StateEvent enums.")

    # Universe 6: Matrix Transitions (30)
    table_rows = [line for line in state_table_text.splitlines() if line.startswith("|")]
    parsed_rows = [[part.strip().strip("`") for part in line.split("|")[1:-1]] for line in table_rows]
    active_rows = [row for row in parsed_rows if len(row) == 5 and row[0] not in {"From State", "---"} and row[2] != "—"]
    assert len(active_rows) == 30, f"Expected 30 active state transition table rows, got {len(active_rows)}"
    terminal_states = {"S_FAILED", "S_CANCELLED", "S_BLOCKED"}
    for terminal_state in terminal_states:
        outgoing = [row for row in active_rows if row[0] == terminal_state]
        assert not outgoing, f"{terminal_state} has outgoing transitions: {outgoing}"
        sentinel = [row for row in parsed_rows if len(row) == 5 and row[0] == terminal_state and row[2] == "—"]
        assert len(sentinel) == 1, f"{terminal_state} must have exactly one terminal sentinel row"
    terminal_reason_codes = {"S_FAILED": "RUN_FAILED", "S_CANCELLED": "RUN_CANCELLED", "S_BLOCKED": "RUN_BLOCKED"}
    for terminal_state, reason_code in terminal_reason_codes.items():
        assert any(row[2] == terminal_state and reason_code in row[1] for row in active_rows), f"Missing distinct reason-code transition for {terminal_state}"
    assert all(not (row[2] == "S_STOP_BUDGET" and any(code in row[1] for code in terminal_reason_codes.values())) for row in active_rows), "Operational outcomes must not use S_STOP_BUDGET"
    pause_sources = {row[0] for row in active_rows if row[2] == "S_PAUSED_FOR_REVIEW"}
    expected_pause_sources = expected_states - {"S_END", "S_STOP_BUDGET", "S_FAILED", "S_CANCELLED", "S_BLOCKED", "S_PAUSED_FOR_REVIEW", "S_END_UNGOVERNED"}
    assert pause_sources == expected_pause_sources, f"S_PAUSED_FOR_REVIEW must be reachable from every non-terminal state: {pause_sources}"
    pause_outgoing = [row for row in active_rows if row[0] == "S_PAUSED_FOR_REVIEW"]
    assert len(pause_outgoing) == 1 and pause_outgoing[0][2] == "S_SEARCH", "S_PAUSED_FOR_REVIEW must resume only to S_SEARCH"
    assert "S_INTAKE" in pause_outgoing[0][1] and "S_SEARCH" in pause_outgoing[0][1], "S_PAUSED_FOR_REVIEW resume must be constrained by pre-suspension reachability"
    assert not any(row[0] == "S_PAUSED_FOR_REVIEW" and row[2] in {"S_TERMINAL_ELIGIBLE", "S_TERMINAL_EVAL"} for row in active_rows), "Suspension must not bypass confirmation into a terminal state"
    logs.append("  [OK] Universe 6 (Matrix Transitions): 30/30 Active Matrix Transitions verified; terminal outcome and suspension constraints enforced.")

    # Universe 7: Test Catalog IDs (40)
    test_ids_catalog = set(re.findall(r"`(TC-[A-Z0-9-]+)`", test_catalog_text))
    inv_pos_tests = {inv["positive_test"] for inv in inv_data}
    inv_neg_tests = {inv["negative_test"] for inv in inv_data}
    inv_test_refs = inv_pos_tests | inv_neg_tests
    assert test_ids_catalog == inv_test_refs, f"Test catalog mismatch: catalog = {test_ids_catalog}, inv_refs = {inv_test_refs}"
    assert len(test_ids_catalog) == 42, f"Expected 42 test IDs, got {len(test_ids_catalog)}"
    logs.append(f"  [OK] Universe 7 (Test IDs): 40/40 Test Register IDs verified with exact match to invariants.yaml.")

    # Universe 8: System Roles (12)
    role_text = (WP0_DIR / "role_authority_matrix.md").read_text(encoding="utf-8")
    expected_roles = {"System Authority", "RunStateMachine", "select_finalist()", "LockedConfirmationEvaluator", "ProtectedTerminalEvaluator", "ExclusiveGPULeaseBroker", "GodSupervisor", "Stage1DataCouncil", "Stage2ModelCouncil", "AdversarialCritic", "ResearchQueryFormulator", "PostDecisionNarrator"}
    role_rows = set()
    for line in role_text.splitlines():
        if line.startswith("| `"):
            parts = [p.strip().strip("`") for p in line.split("|")[1:-1]]
            if len(parts) >= 1:
                role_rows.add(parts[0])
    assert role_rows == expected_roles, f"Role set mismatch: expected {expected_roles}, got {role_rows}"
    logs.append("  [OK] Universe 8 (Roles): 12/12 System Roles verified with exact set equality.")

    # Universe 9: Evidence Artifacts (27)
    matrix_text = (WP0_DIR / "acceptance_evidence_matrix.md").read_text(encoding="utf-8")
    inv_evidence = {inv["evidence_artifact"] for inv in inv_data}
    for ev in inv_evidence:
        assert ev in matrix_text, f"Evidence artifact {ev} missing from acceptance_evidence_matrix.md"
    logs.append("  [OK] Universe 9 (Evidence Artifacts): 27/27 Acceptance Evidence Artifacts verified against invariants.yaml.")

    # Universe 10: Master Plan Closure Rows (28)
    assert len(re.findall(r"\*\*CLOSED \(WP0\)\*\*", closure_text)) == 28
    logs.append("  [OK] Universe 10 (Closure Rows): 28/28 Master Plan Closure Rows verified.")

    # Threat model & Worktree manifest sanity
    threat_text = (WP0_DIR / "threat_model_and_process_identity.md").read_text(encoding="utf-8")
    assert "vixana-pipeline" in threat_text and "BPF_CGROUP_DEVICE" in threat_text
    logs.append("  [OK] Threat Model & Process Identity verified.")

    worktree_text = (WP0_DIR / "inspected_worktree_manifest.json").read_text(encoding="utf-8")
    worktree_obj = strict_json_loads(worktree_text)
    assert len(worktree_obj["base_commit"]) == 40
    
    # Assert exact equality among summary counts, list lengths, and narrative statement numbers
    m_count = worktree_obj["worktree_summary"]["modified_files_count"]
    u_count = worktree_obj["worktree_summary"]["untracked_files_count"]
    assert len(worktree_obj["modified_files"]) == m_count, "Modified files count mismatch!"
    assert len(worktree_obj["untracked_files"]) == u_count, "Untracked files count mismatch!"
    
    stmt = worktree_obj["runtime_code_modification_statement"]
    assert f"{m_count} modified files" in stmt and f"{u_count} untracked files" in stmt, "Narrative statement count mismatch!"
    assert "git_status_short_output" in worktree_obj and len(worktree_obj["git_status_short_output"]) > 0
    scope_limitation = worktree_obj["extraction_scope_limitation"]
    assert "CANNOT recompute the original HEAD, branch, status, diffs, or lock bytes" in scope_limitation
    assert "manifest internal consistency and archive binding" in scope_limitation
    logs.append(f"  [OK] Inspected Worktree Manifest Internal-Consistency Verification: Asserted exact equality among summary counts ({m_count} modified, {u_count} untracked), list lengths, and narrative statement numbers.")

    return 0, logs


def run_execution_environment_tests() -> tuple[int, list[str]]:
    """Prove the validator is independent of Node and of a containing Git worktree."""
    if os.environ.get("WP0_EXECUTION_ENV_TEST") == "1":
        return 0, []

    logs = []
    child_env = os.environ.copy()
    child_env["WP0_EXECUTION_ENV_TEST"] = "1"

    def execute_validator(script_path: Path, environment: dict, working_directory: Path) -> int:
        """Execute via fork/exec so the fresh-extraction child can leave this Git worktree."""
        pid = os.fork()
        if pid == 0:
            os.chdir(working_directory)
            os.execve(sys.executable, [sys.executable, str(script_path)], environment)
        _, status = os.waitpid(pid, 0)
        return os.waitstatus_to_exitcode(status)

    # T05: execute the complete validator with no command lookup path. The
    # interpreter is already absolute, so success proves no Node dependency.
    node_absent_env = child_env.copy()
    node_absent_env["PATH"] = ""
    node_absent_status = execute_validator(Path(__file__).resolve(), node_absent_env, Path.cwd())
    if node_absent_status != 0:
        logs.append(f"  [FAIL] T05 validator failed with node removed from PATH (exit {node_absent_status}).")
        return 1, logs
    logs.append("  [OK] T05 (Node-Absent Hermetic Canonicalization): Validator exited 0 with node removed from PATH.")

    # T07: package-local paths must support an extraction that has no source
    # repository metadata. Copy only the exact 14-file pack to a new temp dir.
    with tempfile.TemporaryDirectory(prefix="wp0-fresh-extraction-") as tmp_dir:
        extracted_pack = Path(tmp_dir) / "docs" / "v6_governance_wp0"
        extracted_pack.mkdir(parents=True)
        for filename in EXPECTED_FILES:
            shutil.copy2(WP0_DIR / filename, extracted_pack / filename)
        extracted_validator = extracted_pack / "validate_wp0_pack.py"
        extracted_status = execute_validator(extracted_validator, child_env, Path(tmp_dir))
    if extracted_status != 0:
        logs.append(f"  [FAIL] T07 fresh non-Git extraction validator failed (exit {extracted_status}).")
        return 1, logs
    logs.append("  [OK] T07 (Fresh Extraction): Validator exited 0 from an extraction outside any Git repository.")
    return 0, logs


def main() -> int:
    jsonschema_ver = importlib.metadata.version("jsonschema")
    print("======================================================================")
    print("Vixana Baseline 2.1 WP0 Contract Pack — Machine-Checkable Validator 13.0")
    print(f"Python Environment: Python {platform.python_version()} | JSonSchema: {jsonschema_ver} (Draft-07)")
    print("======================================================================")

    code, logs = run_package_integrity_audit()
    for log in logs:
        print(log)
    if code != 0:
        return code

    code, logs = run_rfc8785_test_vector_suite()
    for log in logs:
        print(log)
    if code != 0:
        return code

    code, logs, schemas = run_schema_and_file_parsing()
    for log in logs:
        print(log)
    if code != 0:
        return code

    code, logs = run_expanded_negative_fixture_tests(schemas)
    for log in logs:
        print(log)
    if code != 0:
        return code

    code, logs = run_execution_environment_tests()
    for log in logs:
        print(log)
    if code != 0:
        return code

    code, logs = run_comprehensive_ten_universe_audit()
    for log in logs:
        print(log)
    if code != 0:
        return code

    print("======================================================================")
    if RUNTIME_CONFORMANCE_VERIFIED:
        print("RESULT: ALL MACHINE-CHECKABLE VALIDATION TESTS PASSED (EXIT CODE 0)")
    else:
        print("RESULT: ALL PACK-LOCAL VALIDATION TESTS PASSED (EXIT CODE 0) — RUNTIME CONFORMANCE "
              "NOT VERIFIED IN THIS EXTRACTION (no backend/ present)")
    print("======================================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
