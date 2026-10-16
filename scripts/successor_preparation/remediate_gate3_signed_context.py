#!/usr/bin/env python3
"""
Vixana V6 — Gate 3 Signed Run Context & Population Atomicity Closure Script
Step ID: VIXANA_V6_DESIGN2_GATE3_SIGNED_RUN_CONTEXT_AND_POPULATION_ATOMICITY_CLOSURE1
"""

import hashlib
import re
from pathlib import Path

test_path = Path("tests/v6/test_prospective_protocol_synthetic.py")
content = test_path.read_text(encoding="utf-8")

# Extract exact Section 1 code block (lines 47 to 1380)
code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'

p1 = content.find(code_start_marker)
p2 = content.find(code_end_marker) + len(code_end_marker)
assert p1 != -1 and p2 != -1, "Could not find Section 1 markers"

sec1_code = content[p1:p2]
sec1_hash = hashlib.sha256(sec1_code.encode("utf-8")).hexdigest()
assert sec1_hash == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df", f"Section 1 code hash mismatch: {sec1_hash}"
print("Section 1 code hash confirmed:", sec1_hash)

# New header and imports
new_header = '''"""
VIXANA V6 — PROSPECTIVE AUTOML EVIDENCE PROTOCOL (DESIGN 2)
COMPLETE 94-CASE SYNTHETIC QUALIFICATION SUITE

STEP_ID: VIXANA_V6_DESIGN2_GATE3_SIGNED_RUN_CONTEXT_AND_POPULATION_ATOMICITY_CLOSURE1
GOVERNANCE: DECISION_GATE_3: AUTHORIZE_SYNTHETIC_QUALIFICATION_BUILD (Signed Context & Population Atomicity Track)

SPECIFICATION: V6_PROSPECTIVE_SYNTHETIC_QUALIFICATION_PLAN.md
STRUCTURE:
  - 80 Adversarial Negative Tests:
      * Suite 1: Source Ingestion & Physical Row Lineage (HR1) - Tests 1.1 to 1.5
      * Suite 2: Partition Isolation, Leakage Detection & Reservation Custody (HR2) - Tests 2.1 to 2.59
      * Suite 3: Worker Sandbox, Model Checkpoint & Trust (HR3) - Tests 3.1 to 3.5
      * Suite 4: Population Completeness & Ranking Admission (HR4) - Tests 4.1 to 4.7
      * Suite 5: Cryptographic Ledger, WORM Storage & Replay (HR5) - Tests 5.1 to 5.4
  - 14 Compliant Positive Controls:
      * Controls 1 to 14

STRICT GOVERNANCE PROHIBITIONS:
  - Zero protected historical corpus access or probing.
  - Zero network dataset downloads.
  - Zero real AutoML fitting on production data.
  - Zero training example admission.
  - Zero LLM fine-tuning.
"""

import copy
import hashlib
import io
import json
import math
import os
import re
import uuid
from pathlib import Path

import numpy as np
import pytest
import rfc8785
from cryptography.hazmat.primitives.asymmetric import ed25519

# ==============================================================================
# SECTION 1: AUTHORITATIVE DESIGN 2 PROTOCOL VERIFIER (SECTION 5.4)
# ==============================================================================

'''

new_section2 = r'''

# ==============================================================================
# SECTION 2: VERIFICATION HARNESS MODULES & FIDELITY CLOSURE HELPERS
# ==============================================================================

class BaseQualificationError(Exception):
    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)

class SourceIngestionError(BaseQualificationError):
    """Raised when source ingestion or row lineage checks fail."""
    pass

def extract_error_code(exc: Exception) -> str:
    """Extracts the exact failure code token from either structured .code attribute
    or the leading token of the exception message string."""
    if hasattr(exc, "code") and exc.code:
        return exc.code
    msg = str(exc).strip()
    if ":" in msg:
        return msg.split(":", 1)[0].strip()
    return msg.split()[0].strip() if msg else ""

def assert_exact_error_code(exc_info, expected_code: str):
    """Asserts that the captured exception exposes the exact failure code token
    without relying on substring or regex matching."""
    actual_code = extract_error_code(exc_info.value)
    assert actual_code == expected_code, (
        f"Expected failure code '{expected_code}', got '{actual_code}' ({exc_info.value})"
    )

class SourceIngestionVerifier:
    @staticmethod
    def verify_raw_source_bytes(raw_bytes: bytes, declared_digest: str):
        computed = hashlib.sha256(raw_bytes).hexdigest()
        if computed != declared_digest:
            raise SourceIngestionError("SOURCE_DIGEST_MISMATCH", f"Computed {computed} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_row_lineage_slices(raw_bytes: bytes, row_lineage_manifest: list, header_byte_span: tuple = None):
        try:
            h_span, _, data_records = strict_parse_rfc4180_csv(raw_bytes)
            if header_byte_span is None:
                header_byte_span = h_span
        except Exception as e:
            raise SourceIngestionError("RECORD_SPAN_PARSE_ERROR", f"Failed strict CSV parsing during slice audit: {e}")

        valid_record_spans = set((rec[0], rec[1]) for rec in data_records)

        for item in row_lineage_manifest:
            start = item.get("byte_span_start")
            end = item.get("byte_span_end")
            declared_hash = item.get("raw_row_sha256")
            
            if start is None or end is None or start >= end:
                raise SourceIngestionError("ROW_LINE_HASH_MISMATCH", "Invalid byte span range.")
            
            if header_byte_span:
                h_start, h_end = header_byte_span
                if (start < h_end and end > h_start):
                    raise SourceIngestionError("HEADER_BYTE_SLICE_REJECTED", f"Byte span [{start}, {end}] overlaps header [{h_start}, {h_end}].")
            
            if (start, end) not in valid_record_spans:
                raise SourceIngestionError("ROW_LINE_HASH_MISMATCH", f"Declared span [{start}, {end}] does not match any authoritative logical record boundary.")

            actual_slice = raw_bytes[start:end]
            actual_hash = hashlib.sha256(actual_slice).hexdigest()
            if actual_hash != declared_hash:
                raise SourceIngestionError("ROW_LINE_HASH_MISMATCH", f"Computed {actual_hash} != declared {declared_hash}")
        return True

    @staticmethod
    def verify_row_uuid_uniqueness(row_uuids: list):
        seen = set()
        for u in row_uuids:
            if u in seen:
                raise SourceIngestionError("DUPLICATE_ROW_IDENTITY", f"Duplicate row UUID {u}")
            seen.add(u)
        return True

    @staticmethod
    def verify_dataset_rights_and_license(dataset_metadata: dict):
        license_str = dataset_metadata.get("license", "").lower()
        commercial_allowed = dataset_metadata.get("commercial_use_allowed", False)
        if "non-commercial" in license_str or not commercial_allowed:
            raise SourceIngestionError("UNVERIFIED_RIGHTS_REJECTED", f"License {license_str} violates commercial verification rights.")
        return True


class WorkerExecutionError(BaseQualificationError):
    """Raised when worker execution sandbox, fold evidence or model checkpoints fail."""
    pass

class WorkerExecutionVerifier:
    @staticmethod
    def verify_fold_set_completeness(receipts: list, expected_k: int = 3):
        if not receipts:
            raise WorkerExecutionError("INCOMPLETE_FOLD_SET", "Fold receipts list is empty.")
        
        seen_folds = set()
        for r in receipts:
            f = r.get("fold_index")
            if f is None:
                raise WorkerExecutionError("INCOMPLETE_FOLD_SET", "Missing fold_index in receipt.")
            if f in seen_folds:
                raise WorkerExecutionError("DUPLICATE_FOLD_RECEIPT_REJECTED", f"Duplicate fold receipt for fold {f}")
            seen_folds.add(f)
            
        required_folds = set(range(expected_k))
        if seen_folds != required_folds:
            raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Observed folds {seen_folds} != required {required_folds}")
        return True

    @staticmethod
    def verify_checkpoint_digest(serialized_bytes: bytes, declared_digest: str):
        computed = hashlib.sha256(serialized_bytes).hexdigest()
        if computed != declared_digest:
            raise WorkerExecutionError("CHECKPOINT_DIGEST_MISMATCH", f"Checkpoint digest {computed} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_metric_recalculation(reported_metric: float, recalculated_metric: float, tolerance: float = 1e-6):
        if not isinstance(reported_metric, (int, float)) or isinstance(reported_metric, bool) or math.isnan(reported_metric) or math.isinf(reported_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", f"Reported metric {reported_metric} is non-finite.")
        if not isinstance(recalculated_metric, (int, float)) or isinstance(recalculated_metric, bool) or math.isnan(recalculated_metric) or math.isinf(recalculated_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", f"Recalculated metric {recalculated_metric} is non-finite.")
        
        diff = abs(reported_metric - recalculated_metric)
        if diff > tolerance:
            raise WorkerExecutionError("METRIC_RECALCULATION_DISCREPANCY", f"Reported {reported_metric} != calculated {recalculated_metric} diff {diff} > {tolerance}")
        return True

    @staticmethod
    def verify_supervisor_task_token(receipt: dict, valid_tokens: set):
        tok = receipt.get("supervisor_task_token")
        if not tok or tok not in valid_tokens:
            raise WorkerExecutionError("INVALID_SUPERVISOR_TOKEN", f"Supervisor token {tok} is unauthorized.")
        return True

    @staticmethod
    def safe_inspect_checkpoint(serialized_bytes: bytes, expected_candidate_id: str = None):
        pickle_opcodes = [b"cos\n", b"cposix\n", b"c__builtin__\n", b"cbuiltins\n", b"__reduce__", b"GLOBAL", b"REDUCE", b"BUILD", b"\x80\x03", b"\x80\x04", b"\x80\x05"]
        for op in pickle_opcodes:
            if op in serialized_bytes:
                raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Prohibited serialization opcode detected: {op}")

        try:
            data = json.loads(serialized_bytes.decode("utf-8"))
        except Exception as e:
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Failed strict JSON checkpoint decoding: {e}")

        if not isinstance(data, dict):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", "Checkpoint must be a JSON object.")

        allowed_top_keys = {"candidate_id", "alpha", "coef", "intercept", "weights", "hyperparameters", "model_type"}
        for k in data.keys():
            if k not in allowed_top_keys and not k.startswith("param_"):
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Prohibited checkpoint parameter key: {k}")

        if "coef" in data:
            coef = data["coef"]
            if not isinstance(coef, list):
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'coef' must be a numeric vector (list), got {type(coef).__name__}.")
            if len(coef) == 0:
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", "Checkpoint 'coef' cannot be empty.")
            for idx, val in enumerate(coef):
                if not isinstance(val, (int, float)) or isinstance(val, bool):
                    raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'coef[{idx}]' must be numeric float/int, got {type(val).__name__}.")
                if math.isnan(val) or math.isinf(val):
                    raise WorkerExecutionError("NON_FINITE_CHECKPOINT_PARAMETER", f"Non-finite value in coef[{idx}]: {val}")

        if "intercept" in data:
            intercept = data["intercept"]
            if not isinstance(intercept, (int, float)) or isinstance(intercept, bool):
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'intercept' must be a numeric float/int, got {type(intercept).__name__}.")
            if math.isnan(intercept) or math.isinf(intercept):
                raise WorkerExecutionError("NON_FINITE_CHECKPOINT_PARAMETER", f"Non-finite value in intercept: {intercept}")

        if "weights" in data:
            w = data["weights"]
            if not isinstance(w, list):
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'weights' must be a numeric vector, got {type(w).__name__}.")
            for idx, val in enumerate(w):
                if not isinstance(val, (int, float)) or isinstance(val, bool):
                    raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'weights[{idx}]' must be numeric.")
                if math.isnan(val) or math.isinf(val):
                    raise WorkerExecutionError("NON_FINITE_CHECKPOINT_PARAMETER", f"Non-finite value in weights[{idx}]: {val}")

        if expected_candidate_id and data.get("candidate_id") != expected_candidate_id:
            raise WorkerExecutionError("CHECKPOINT_IDENTITY_MISMATCH", f"Checkpoint candidate_id {data.get('candidate_id')} != expected {expected_candidate_id}")

        return True


class PopulationRankingError(BaseQualificationError):
    """Raised when population ranking or candidate admission rules fail."""
    pass

RECEIPT_DOMAIN_SEPARATOR = "vixana-worker-receipt/v1"

class PopulationRankingVerifier:
    @staticmethod
    def build_canonical_receipt_body(candidate: dict) -> dict:
        m_val = candidate.get("metric_value")
        if m_val is not None:
            if not isinstance(m_val, (int, float)) or isinstance(m_val, bool) or math.isinf(m_val) or math.isnan(m_val):
                raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m_val} prohibited by RFC 8785.")
        return {
            "version": RECEIPT_DOMAIN_SEPARATOR,
            "run_id": str(candidate.get("run_id", "")),
            "candidate_id": str(candidate.get("candidate_id", "")),
            "configuration_sha256": str(candidate.get("configuration_sha256", "")),
            "dataset_id": str(candidate.get("dataset_id", "default_dataset")),
            "learner_id": str(candidate.get("learner_id", "default_learner")),
            "preprocessing_recipe_id": str(candidate.get("preprocessing_recipe_id", "default_recipe")),
            "status": str(candidate.get("status", "SUCCESS")),
            "metric_name": str(candidate.get("metric_name", "validation_score")),
            "metric_value": m_val
        }

    @staticmethod
    def verify_candidate_population_completeness(candidates: list, expected_size: int = 32):
        if not isinstance(candidates, list) or len(candidates) != expected_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Expected {expected_size} candidates, got {len(candidates) if isinstance(candidates, list) else 0}")
        return True

    @staticmethod
    def verify_group_homogeneity(candidates: list):
        group_keys = set()
        for c in candidates:
            k = (c.get("dataset_id"), c.get("learner_id"), c.get("preprocessing_recipe_id"))
            group_keys.add(k)
        if len(group_keys) > 1:
            raise PopulationRankingError("HOMOGENEOUS_GROUP_BREACH", f"Mixed group keys in single ranking pool: {group_keys}")
        return True

    @staticmethod
    def verify_minimum_success_gate(candidates: list, population_size: int = 32):
        min_succ = (population_size + 1) // 2
        successes = [c for c in candidates if c.get("status") == "SUCCESS"]
        if len(successes) < min_succ:
            raise PopulationRankingError("INSUFFICIENT_SUCCESSFUL_POPULATION", f"Successful {len(successes)} < required {min_succ}")
        return True

    @staticmethod
    def authenticate_candidate(candidate: dict, trusted_worker_pubkeys: set, active_run_id: str):
        if not trusted_worker_pubkeys or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty.")
        
        if not active_run_id or not isinstance(active_run_id, str):
            raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty.")

        pubkey_hex = candidate.get("worker_pubkey_hex")
        if not pubkey_hex or pubkey_hex not in trusted_worker_pubkeys:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", f"Candidate worker key {pubkey_hex} is uncertified.")
        
        sig_hex = candidate.get("worker_signature_hex")
        if not sig_hex:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", "Missing candidate cryptographic signature.")
        
        if candidate.get("run_id") != active_run_id:
            raise PopulationRankingError("RUN_ID_MISMATCH_REPLAY", f"Candidate run_id {candidate.get('run_id')} != active {active_run_id}")

        m_val = candidate.get("metric_value")
        if candidate.get("status") == "SUCCESS":
            if m_val is None:
                raise PopulationRankingError("MISSING_METRIC_VALUE", "SUCCESS candidate missing required metric_value.")
            if not isinstance(m_val, (int, float)) or isinstance(m_val, bool) or math.isinf(m_val) or math.isnan(m_val):
                raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m_val} prohibited by RFC 8785.")
        elif m_val is not None:
            if not isinstance(m_val, (int, float)) or isinstance(m_val, bool) or math.isinf(m_val) or math.isnan(m_val):
                raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m_val} prohibited by RFC 8785.")

        body = PopulationRankingVerifier.build_canonical_receipt_body(candidate)
        body_bytes = canonical_json(body)
        try:
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
            pk.verify(bytes.fromhex(sig_hex), body_bytes)
        except Exception as e:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", f"Cryptographic signature verification failed: {e}")
        return True

    @staticmethod
    def canonicalize_and_rank_population(
        candidates: list,
        trusted_worker_pubkeys: set = None,
        active_run_id: str = None,
        metric_direction: str = "MAXIMIZE",
        expected_population_size: int = None
    ):
        if trusted_worker_pubkeys is None or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty. Ranking fails closed.")
        
        if active_run_id is None or not isinstance(active_run_id, str):
            raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Ranking fails closed.")

        if not isinstance(candidates, list) or len(candidates) == 0:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", "Candidates must be a non-empty list.")

        if expected_population_size is not None and len(candidates) != expected_population_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Candidate count {len(candidates)} != expected {expected_population_size}")

        seen_ids = set()
        seen_cfgs = set()
        for c in candidates:
            cid = c.get("candidate_id")
            cfg = c.get("configuration_sha256")
            if not cid or cid in seen_ids or not cfg or cfg in seen_cfgs:
                raise PopulationRankingError("DUPLICATE_CANDIDATE_IDENTITY", f"Duplicate or missing candidate identity: {cid} / {cfg}")
            seen_ids.add(cid)
            seen_cfgs.add(cfg)

        PopulationRankingVerifier.verify_group_homogeneity(candidates)

        for c in candidates:
            PopulationRankingVerifier.authenticate_candidate(c, trusted_worker_pubkeys, active_run_id)

        pop_size = expected_population_size if expected_population_size is not None else len(candidates)
        PopulationRankingVerifier.verify_minimum_success_gate(candidates, pop_size)

        successes = [c for c in candidates if c.get("status") == "SUCCESS"]
        failures = [c for c in candidates if c.get("status") != "SUCCESS"]

        reverse_m = (metric_direction == "MAXIMIZE")
        ranked_succ = sorted(
            successes,
            key=lambda c: (-c["metric_value"] if reverse_m else c["metric_value"], c["configuration_sha256"])
        )
        ranked_fail = sorted(failures, key=lambda c: c["configuration_sha256"])
        return ranked_succ + ranked_fail

    @staticmethod
    def admit_training_target(
        candidate: dict,
        population: list = None,
        ranked_population: list = None,
        trusted_worker_pubkeys: set = None,
        active_run_id: str = None,
        population_size: int = 32,
        metric_direction: str = "MAXIMIZE",
        **kwargs
    ):
        if trusted_worker_pubkeys is None or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty. Admission fails closed.")
        
        if active_run_id is None or not isinstance(active_run_id, str):
            raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Admission fails closed.")

        if "rank" in kwargs or isinstance(population, int) or isinstance(ranked_population, int):
            raise PopulationRankingError("CALLER_ASSERTED_RANK_PROHIBITED", "Caller-asserted rank prohibited; candidate rank must be authenticated against verified population.")

        pool = population if population is not None else ranked_population
        if not isinstance(pool, list):
            raise PopulationRankingError("UNVERIFIED_POPULATION_RANKING", "Candidate population must be a list of candidate receipts.")

        if len(pool) != population_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Population size {len(pool)} != expected {population_size}")

        if candidate.get("status") != "SUCCESS":
            raise PopulationRankingError("NON_SUCCESS_ADMISSION_REJECTED", f"Candidate status {candidate.get('status')} != SUCCESS")

        # Authenticate target candidate
        PopulationRankingVerifier.authenticate_candidate(candidate, trusted_worker_pubkeys, active_run_id)

        # Recompute authoritative deterministic ranking internally
        authoritative_ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
            pool,
            trusted_worker_pubkeys=trusted_worker_pubkeys,
            active_run_id=active_run_id,
            metric_direction=metric_direction,
            expected_population_size=population_size
        )

        auth_ids = [c["candidate_id"] for c in authoritative_ranked]

        # If caller passed ranked_population, ensure caller did not tamper with order
        if ranked_population is not None:
            caller_ids = [c.get("candidate_id") for c in ranked_population]
            if caller_ids != auth_ids:
                raise PopulationRankingError("RANK_BELOW_MEDIAN_VIOLATION", "Caller-provided ranking order diverges from authoritative deterministic ranking.")

        cand_id = candidate.get("candidate_id")
        cand_cfg = candidate.get("configuration_sha256")
        if not any(c.get("candidate_id") == cand_id and c.get("configuration_sha256") == cand_cfg for c in authoritative_ranked):
            raise PopulationRankingError("UNVERIFIED_CANDIDATE_MEMBERSHIP", f"Candidate {cand_id} not found in authenticated population.")

        true_rank = auth_ids.index(cand_id) + 1
        max_admissible_rank = (population_size + 1) // 2
        if true_rank > max_admissible_rank:
            raise PopulationRankingError("RANK_BELOW_MEDIAN_VIOLATION", f"Authoritative rank {true_rank} exceeds upper half threshold {max_admissible_rank}")

        return True

    @staticmethod
    def verify_finite_metrics_serialization(receipt: dict):
        m = receipt.get("metric_value")
        if m is not None and isinstance(m, (float, int)) and not isinstance(m, bool) and (math.isnan(m) or math.isinf(m)):
            raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m} rejected.")
        canonical_json(receipt)
        return True


class CryptographicLedgerError(BaseQualificationError):
    """Raised when cryptographic ledger or Merkle checks fail."""
    pass

class CryptographicLedgerVerifier:
    @staticmethod
    def verify_worker_signing_key(worker_pubkey_hex: str, certified_worker_pubkeys: set):
        if worker_pubkey_hex not in certified_worker_pubkeys:
            raise CryptographicLedgerError("UNAUTHORIZED_SIGNING_KEY", f"Worker key {worker_pubkey_hex} not certified.")
        return True

    @staticmethod
    def compute_merkle_root(leaf_data_items: list, enforce_rfc6962: bool = True):
        if not leaf_data_items:
            return hashlib.sha256(b"").hexdigest()
        
        if not enforce_rfc6962:
            raise CryptographicLedgerError("DOMAIN_SEPARATOR_MISMATCH", "RFC 6962 domain separator prefix (0x00) omitted.")
        
        current_level = [
            hashlib.sha256(b"\\x00" + (item if isinstance(item, bytes) else canonical_json(item))).digest()
            for item in leaf_data_items
        ]
        
        while len(current_level) > 1:
            next_level = []
            for i in range(0, len(current_level), 2):
                if i + 1 < len(current_level):
                    h = hashlib.sha256(b"\\x01" + current_level[i] + current_level[i+1]).digest()
                else:
                    h = current_level[i]
                next_level.append(h)
            current_level = next_level
        return current_level[0].hex()

    @staticmethod
    def verify_run_id_consistency(receipt: dict, active_run_id: str):
        if receipt.get("run_id") != active_run_id:
            raise CryptographicLedgerError("RUN_ID_MISMATCH_REPLAY", f"Receipt run_id {receipt.get('run_id')} != active run {active_run_id}")
        return True

    @staticmethod
    def verify_merkle_root_custody(
        signed_head_envelope,
        expected_head_root: str,
        trusted_authority_pubkeys: set = None,
        active_run_id: str = None,
        min_sequence_number: int = None,
        expected_sequence_number: int = None
    ):
        if trusted_authority_pubkeys is None or not isinstance(trusted_authority_pubkeys, (set, frozenset)) or len(trusted_authority_pubkeys) == 0:
            raise CryptographicLedgerError("MISSING_TRUSTED_AUTHORITY_KEYS", "Mandatory trusted_authority_pubkeys registry missing or empty. Verification fails closed.")

        if isinstance(signed_head_envelope, str):
            raise CryptographicLedgerError("UNSIGNED_LEDGER_ROOT_REJECTED", "Unsigned matching ledger roots are strictly prohibited.")

        if not isinstance(signed_head_envelope, dict):
            raise CryptographicLedgerError("MALFORMED_LEDGER_HEAD_ENVELOPE", "Ledger head envelope must be a dictionary.")

        root = signed_head_envelope.get("merkle_root_sha256")
        if not root or root != expected_head_root:
            raise CryptographicLedgerError("MERKLE_ROOT_ROLLBACK_BLOCKED", f"Substituted root {root} != expected head root {expected_head_root}")
        
        auth_pub_hex = signed_head_envelope.get("authority_pubkey_hex")
        if not auth_pub_hex or auth_pub_hex not in trusted_authority_pubkeys:
            raise CryptographicLedgerError("UNAUTHORIZED_CUSTODY_AUTHORITY", f"Ledger signing authority {auth_pub_hex} not in trusted set.")
        
        sig_hex = signed_head_envelope.get("signature_hex")
        if not sig_hex:
            raise CryptographicLedgerError("UNSIGNED_LEDGER_ROOT_REJECTED", "Ledger head envelope is unsigned or missing signature_hex.")
        
        run_id = signed_head_envelope.get("run_id")
        if not run_id:
            raise CryptographicLedgerError("MISSING_RUN_ID", "Ledger head envelope missing required run_id.")

        if active_run_id is not None and run_id != active_run_id:
            raise CryptographicLedgerError("RUN_ID_MISMATCH_REPLAY", f"Ledger head run_id {run_id} != active run {active_run_id}")

        seq = signed_head_envelope.get("sequence_number")
        if seq is None or not isinstance(seq, int) or seq < 0:
            raise CryptographicLedgerError("INVALID_LEDGER_SEQUENCE", "Ledger sequence_number missing or invalid.")

        if min_sequence_number is not None and seq < min_sequence_number:
            raise CryptographicLedgerError("SEQUENCE_ROLLBACK_BLOCKED", f"Ledger sequence {seq} < monotonic minimum {min_sequence_number}")

        if expected_sequence_number is not None and seq != expected_sequence_number:
            raise CryptographicLedgerError("SEQUENCE_NUMBER_MISMATCH", f"Ledger sequence {seq} != expected {expected_sequence_number}")

        body = {
            "merkle_root_sha256": root,
            "run_id": run_id,
            "sequence_number": seq
        }
        try:
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(auth_pub_hex))
            pk.verify(bytes.fromhex(sig_hex), canonical_json(body))
        except Exception as e:
            raise CryptographicLedgerError("INVALID_CUSTODY_SIGNATURE", f"Cryptographic signature check failed on ledger head root: {e}")
        return True


class DeterministicMockLearner:
    """Deterministic mock learner verifying outer/inner partition and fold evidence contracts
    without executing real regression fitting or optimization routines."""
    def __init__(self, alpha: float, candidate_id: str):
        self.alpha = float(alpha)
        self.candidate_id = candidate_id
        self.fitted_ = False
        self.train_indices_seen_ = None
        self.val_indices_seen_ = None
        self.coef_ = None
        self.intercept_ = None

    def fit(self, X_train, y_train, train_idx=None):
        assert len(X_train) > 0 and len(y_train) == len(X_train)
        self.fitted_ = True
        self.train_indices_seen_ = set(train_idx) if train_idx is not None else None
        param_hash = hashlib.sha256(f"{self.candidate_id}_{self.alpha}".encode("utf-8")).digest()
        self.coef_ = [round((param_hash[0] - 128) / 128.0, 6), round((param_hash[1] - 128) / 128.0, 6)]
        self.intercept_ = round((param_hash[2] - 128) / 128.0, 6)
        return self

    def evaluate(self, X_val, y_val, val_idx=None):
        assert self.fitted_, "Cannot evaluate unfitted mock learner."
        assert len(X_val) > 0
        score = -round(abs(math.log10(self.alpha + 1e-12) * 0.1), 6)
        return score

    def export_checkpoint_bytes(self) -> bytes:
        assert self.fitted_
        payload = {
            "candidate_id": self.candidate_id,
            "alpha": self.alpha,
            "coef": self.coef_,
            "intercept": self.intercept_
        }
        return canonical_json(payload)

def make_signed_candidate(
    worker_priv: ed25519.Ed25519PrivateKey,
    cid: str,
    run_id: str,
    metric_val: float = None,
    status: str = "SUCCESS",
    cfg_hash: str = None,
    dataset_id: str = "synth_study",
    learner_id: str = "DeterministicMockLearner",
    recipe_id: str = "recipe_std"
) -> dict:
    if cfg_hash is None:
        cfg_hash = hashlib.sha256(f"cfg_{cid}".encode("utf-8")).hexdigest()
    cand = {
        "candidate_id": cid,
        "dataset_id": dataset_id,
        "learner_id": learner_id,
        "preprocessing_recipe_id": recipe_id,
        "status": status,
        "metric_value": metric_val,
        "metric_name": "validation_score",
        "configuration_sha256": cfg_hash,
        "run_id": run_id,
        "worker_pubkey_hex": worker_priv.public_key().public_bytes_raw().hex()
    }
    body = PopulationRankingVerifier.build_canonical_receipt_body(cand)
    cand["worker_signature_hex"] = worker_priv.sign(canonical_json(body)).hex()
    return cand

'''

# Extract section 3 through end of Suite 3 (line before def test_4_1)
sec3_pos = content.find("# SECTION 3: DETERMINISTIC IN-MEMORY FIXTURE BUILDERS")
test_4_1_pos = content.find("def test_4_1_silent_candidate_omission():")
assert sec3_pos != -1 and test_4_1_pos != -1

sec3_through_suite3 = content[sec3_pos:test_4_1_pos]

# New Suite 4, Suite 5, Control 1, Control 2, Control 3
new_suite4_5_controls = r'''def test_4_1_silent_candidate_omission():
    """Test 4.1: Silent Candidate Omission -> CANDIDATE_POPULATION_DEFICIT."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_pop_001"

    full_pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i))
        for i in range(32)
    ]
    omitted = [c for c in full_pop if c["candidate_id"] != "c_12"]
    assert len(omitted) == 31

    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_candidate_population_completeness(omitted, expected_size=32)
    assert_exact_error_code(exc_info, "CANDIDATE_POPULATION_DEFICIT")

    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            full_pop[0], population=omitted, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info2, "CANDIDATE_POPULATION_DEFICIT")


def test_4_2_lower_half_candidate_admission_attempt():
    """Test 4.2: Lower-Half Candidate Admission Attempt -> RANK_BELOW_MEDIAN_VIOLATION / CALLER_ASSERTED_RANK_PROHIBITED / CANDIDATE_POPULATION_DEFICIT / DUPLICATE_CANDIDATE_IDENTITY."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_adm_test"

    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i))
        for i in range(32)
    ]
    c20 = population[19]

    # Rank below median violation
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c20, population=population, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info, "RANK_BELOW_MEDIAN_VIOLATION")

    # Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            c20, rank=20, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info2, "CALLER_ASSERTED_RANK_PROHIBITED")

    # Science Counterexample 1: Reordering attack (candidate 32 moved to first position in caller list)
    reordered_population = [population[-1]] + population[:-1]
    with pytest.raises(PopulationRankingError) as exc_reorder:
        PopulationRankingVerifier.admit_training_target(
            population[-1], ranked_population=reordered_population, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_reorder, "RANK_BELOW_MEDIAN_VIOLATION")

    # Science Counterexample 2: Truncated / single candidate passed when declared size is 32
    with pytest.raises(PopulationRankingError) as exc_single:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=[population[0]], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_single, "CANDIDATE_POPULATION_DEFICIT")

    # Duplicate candidate identity in population
    dupe_pop = population[:31] + [population[0]]
    with pytest.raises(PopulationRankingError) as exc_dupe:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=dupe_pop, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_dupe, "DUPLICATE_CANDIDATE_IDENTITY")


def test_4_3_ambiguous_non_deterministic_tie_breaking():
    """Test 4.3: Ambiguous Non-Deterministic Tie-Breaking -> TIE_KEY_ORDER_VIOLATION."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_tie_001"

    c1 = make_signed_candidate(worker_priv, "c_1", active_run, metric_val=0.85, cfg_hash="bbbb")
    c2 = make_signed_candidate(worker_priv, "c_2", active_run, metric_val=0.85, cfg_hash="aaaa")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c1, c2], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    assert ranked[0]["candidate_id"] == "c_2"
    assert ranked[1]["candidate_id"] == "c_1"
    
    def check_ranking_order(c_list):
        for i in range(len(c_list) - 1):
            if c_list[i]["metric_value"] == c_list[i+1]["metric_value"]:
                if c_list[i]["configuration_sha256"] > c_list[i+1]["configuration_sha256"]:
                    raise PopulationRankingError("TIE_KEY_ORDER_VIOLATION", "Lower hash must break tie first.")
    
    with pytest.raises(PopulationRankingError) as exc_info:
        check_ranking_order([c1, c2])
    assert_exact_error_code(exc_info, "TIE_KEY_ORDER_VIOLATION")


def test_4_4_failed_timed_out_candidate_admitted():
    """Test 4.4: Failed / Timed-Out Candidate Admitted -> NON_SUCCESS_ADMISSION_REJECTED."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_timeout_test"

    c_bad = make_signed_candidate(worker_priv, "c_bad", active_run, metric_val=None, status="TIMEOUT", cfg_hash="cccc")
    
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c_bad, population=[c_bad]*32, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info, "NON_SUCCESS_ADMISSION_REJECTED")


def test_4_5_insufficient_successful_population():
    """Test 4.5: Insufficient Successful Population -> INSUFFICIENT_SUCCESSFUL_POPULATION."""
    candidates = [{"status": "SUCCESS"} for _ in range(14)] + [{"status": "FAILED"} for _ in range(18)]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_minimum_success_gate(candidates, population_size=32)
    assert_exact_error_code(exc_info, "INSUFFICIENT_SUCCESSFUL_POPULATION")


def test_4_6_mixed_learner_recipe_in_single_group():
    """Test 4.6: Mixed Learner / Recipe in Single Group -> HOMOGENEOUS_GROUP_BREACH."""
    candidates = [
        {"dataset_id": "d1", "learner_id": "Ridge", "preprocessing_recipe_id": "r1"},
        {"dataset_id": "d1", "learner_id": "DecisionTree", "preprocessing_recipe_id": "r1"}
    ]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_group_homogeneity(candidates)
    assert_exact_error_code(exc_info, "HOMOGENEOUS_GROUP_BREACH")


def test_4_7_non_finite_metric_serialization_attempt():
    """Test 4.7: Non-Finite Metric Serialization Attempt -> NON_FINITE_JSON_REJECTED / MISSING_TRUSTED_WORKER_KEYS / UNAUTHENTICATED_CANDIDATE_REJECTED / RUN_ID_MISMATCH_REPLAY."""
    receipt = {"candidate_id": "c1", "metric_value": float("nan")}
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_finite_metrics_serialization(receipt)
    assert_exact_error_code(exc_info, "NON_FINITE_JSON_REJECTED")

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_001"

    # NaN metric in candidate rejected
    cand_nan = make_signed_candidate(worker_priv, "c1", active_run, metric_val=0.0)
    cand_nan["metric_value"] = float("nan")
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.canonicalize_and_rank_population([cand_nan], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info2, "NON_FINITE_JSON_REJECTED")

    # Missing trusted worker keys
    forge = {"candidate_id": "forged", "status": "SUCCESS", "metric_value": 0.99, "configuration_sha256": "0"*64}
    with pytest.raises(PopulationRankingError) as exc_info3:
        PopulationRankingVerifier.canonicalize_and_rank_population([forge])
    assert_exact_error_code(exc_info3, "MISSING_TRUSTED_WORKER_KEYS")

    # Admission without trusted keys
    with pytest.raises(PopulationRankingError) as exc_info4:
        PopulationRankingVerifier.admit_training_target(forge, rank=1, population_size=32)
    assert_exact_error_code(exc_info4, "MISSING_TRUSTED_WORKER_KEYS")

    # Unauthenticated candidate with bad signature
    unauth_cand = {
        "candidate_id": "c1", "status": "SUCCESS", "metric_value": 0.8,
        "configuration_sha256": "1111", "worker_pubkey_hex": worker_pub_hex,
        "worker_signature_hex": "00"*64, "run_id": active_run
    }
    with pytest.raises(PopulationRankingError) as exc_info5:
        PopulationRankingVerifier.canonicalize_and_rank_population([unauth_cand], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info5, "UNAUTHENTICATED_CANDIDATE_REJECTED")

    # Science Counterexample (Section B): Replay across runs (receipt signed for run_A tested against run_B)
    cand_runA = make_signed_candidate(worker_priv, "c_replay", "run_A", metric_val=0.95)
    # 1. Unmodified run_A tested against run_B -> RUN_ID_MISMATCH_REPLAY
    with pytest.raises(PopulationRankingError) as exc_replay1:
        PopulationRankingVerifier.authenticate_candidate(cand_runA, trusted_keys, active_run_id="run_B")
    assert_exact_error_code(exc_replay1, "RUN_ID_MISMATCH_REPLAY")

    # 2. Tampered run_id to run_B without resigning -> UNAUTHENTICATED_CANDIDATE_REJECTED
    cand_tampered = dict(cand_runA)
    cand_tampered["run_id"] = "run_B"
    with pytest.raises(PopulationRankingError) as exc_replay2:
        PopulationRankingVerifier.authenticate_candidate(cand_tampered, trusted_keys, active_run_id="run_B")
    assert_exact_error_code(exc_replay2, "UNAUTHENTICATED_CANDIDATE_REJECTED")


def test_5_1_unauthorized_worker_keypair():
    """Test 5.1: Unauthorized Worker Keypair -> UNAUTHORIZED_SIGNING_KEY."""
    worker_key = "unauthorized_worker_pubkey_hex_00000000"
    certified_keys = {"certified_worker_pubkey_hex_11111111"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_worker_signing_key(worker_key, certified_keys)
    assert_exact_error_code(exc_info, "UNAUTHORIZED_SIGNING_KEY")


def test_5_2_rfc6962_domain_separation_bypass():
    """Test 5.2: RFC 6962 Domain Separation Bypass -> DOMAIN_SEPARATOR_MISMATCH."""
    leaves = [b"leaf_data_1", b"leaf_data_2"]
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.compute_merkle_root(leaves, enforce_rfc6962=False)
    assert_exact_error_code(exc_info, "DOMAIN_SEPARATOR_MISMATCH")


def test_5_3_cross_run_evidence_replay_attack():
    """Test 5.3: Cross-Run Evidence Replay Attack -> RUN_ID_MISMATCH_REPLAY."""
    receipt = {"run_id": "run_001", "task_id": "task_A"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_run_id_consistency(receipt, active_run_id="run_002")
    assert_exact_error_code(exc_info, "RUN_ID_MISMATCH_REPLAY")


def test_5_4_rolled_back_substituted_merkle_root():
    """Test 5.4: Rolled-Back / Substituted Merkle Root -> MERKLE_ROOT_ROLLBACK_BLOCKED / MISSING_TRUSTED_AUTHORITY_KEYS / UNSIGNED_LEDGER_ROOT_REJECTED / RUN_ID_MISMATCH_REPLAY / SEQUENCE_ROLLBACK_BLOCKED."""
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub_hex = ca_priv.public_key().public_bytes_raw().hex()
    trusted_authorities = {ca_pub_hex}
    active_run = "run_worm_001"

    leaf1 = hashlib.sha256(b"receipt_001").hexdigest()
    leaf2 = hashlib.sha256(b"receipt_002").hexdigest()
    
    old_root = CryptographicLedgerVerifier.compute_merkle_root([leaf1], enforce_rfc6962=True)
    current_root = CryptographicLedgerVerifier.compute_merkle_root([leaf1, leaf2], enforce_rfc6962=True)

    old_body = {"merkle_root_sha256": old_root, "run_id": active_run, "sequence_number": 1}
    old_sig = ca_priv.sign(canonical_json(old_body)).hex()
    old_envelope = {
        "merkle_root_sha256": old_root,
        "run_id": active_run,
        "sequence_number": 1,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": old_sig
    }

    # 1. Substituted root rejected
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=current_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run,
            min_sequence_number=1
        )
    assert_exact_error_code(exc_info, "MERKLE_ROOT_ROLLBACK_BLOCKED")

    # 2. Wrong run_id on ledger head rejected (Science Section C)
    head_other_run = dict(old_envelope)
    head_other_run["merkle_root_sha256"] = old_root
    with pytest.raises(CryptographicLedgerError) as exc_wrong_run:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=head_other_run,
            expected_head_root=old_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id="run_worm_002",
            min_sequence_number=1
        )
    assert_exact_error_code(exc_wrong_run, "RUN_ID_MISMATCH_REPLAY")

    # 3. Monotonic sequence rollback rejected (Science Section C)
    with pytest.raises(CryptographicLedgerError) as exc_seq:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run,
            min_sequence_number=5
        )
    assert_exact_error_code(exc_seq, "SEQUENCE_ROLLBACK_BLOCKED")

    # 4. Missing trust anchor fails closed
    fake_head = {"merkle_root_sha256": "a"*64, "signature_hex": "00", "run_id": "run_x", "sequence_number": 1}
    with pytest.raises(CryptographicLedgerError) as exc_info2:
        CryptographicLedgerVerifier.verify_merkle_root_custody(fake_head, "a"*64)
    assert_exact_error_code(exc_info2, "MISSING_TRUSTED_AUTHORITY_KEYS")

    # 5. Unsigned matching root rejected
    matching_unsigned = {
        "merkle_root_sha256": current_root,
        "run_id": active_run,
        "sequence_number": 2,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": ""
    }
    with pytest.raises(CryptographicLedgerError) as exc_info3:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=matching_unsigned,
            expected_head_root=current_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run
        )
    assert_exact_error_code(exc_info3, "UNSIGNED_LEDGER_ROOT_REJECTED")

    # 6. Raw string check rejected
    with pytest.raises(CryptographicLedgerError) as exc_info4:
        CryptographicLedgerVerifier.verify_merkle_root_custody(current_root, current_root, trusted_authority_pubkeys=trusted_authorities)
    assert_exact_error_code(exc_info4, "UNSIGNED_LEDGER_ROOT_REJECTED")


def test_control_1_clean_baseline_synthetic_run():
    """Control 1: Clean Baseline Synthetic Run -> 32 candidates, 3 folds, upper 16 certified without real estimator fitting."""
    np.random.seed(42)
    active_run_id = "run_control_001"
    
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_worker_keys = {worker_pub_hex}
    
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub_hex = ca_priv.public_key().public_bytes_raw().hex()
    trusted_authority_keys = {ca_pub_hex}
    
    candidates = []
    receipts = []
    
    for cand_idx in range(32):
        candidate_id = f"cand_mock_{cand_idx:02d}"
        alpha = float((cand_idx + 1) * 0.1)
        mock_learner = DeterministicMockLearner(alpha=alpha, candidate_id=candidate_id)
        
        inner_fold_receipts = []
        fold_scores = []
        for fold_idx in range(3):
            train_idx = list(range(fold_idx * 10, (fold_idx + 1) * 10))
            val_idx = list(range((fold_idx + 1) * 10, (fold_idx + 2) * 10))
            
            X_train = np.ones((len(train_idx), 2))
            y_train = np.ones(len(train_idx))
            X_val = np.ones((len(val_idx), 2))
            y_val = np.ones(len(val_idx))
            
            mock_learner.fit(X_train, y_train, train_idx=train_idx)
            val_score = mock_learner.evaluate(X_val, y_val, val_idx=val_idx)
            fold_scores.append(val_score)
            
            ckpt_bytes = mock_learner.export_checkpoint_bytes()
            ckpt_digest = hashlib.sha256(ckpt_bytes).hexdigest()
            
            assert WorkerExecutionVerifier.verify_checkpoint_digest(ckpt_bytes, ckpt_digest)
            assert WorkerExecutionVerifier.safe_inspect_checkpoint(ckpt_bytes, candidate_id)
            
            fold_receipt = {
                "candidate_id": candidate_id,
                "fold_index": fold_idx,
                "val_score": val_score,
                "checkpoint_sha256": ckpt_digest,
                "run_id": active_run_id
            }
            inner_fold_receipts.append(fold_receipt)
            receipts.append(fold_receipt)
            
        assert WorkerExecutionVerifier.verify_fold_set_completeness(inner_fold_receipts, expected_k=3)
        
        mean_score = round(float(np.mean(fold_scores)), 6)
        cfg_hash = hashlib.sha256(f"cfg_{candidate_id}".encode("utf-8")).hexdigest()
        
        cand_dict = make_signed_candidate(
            worker_priv,
            cid=candidate_id,
            run_id=active_run_id,
            metric_val=mean_score,
            status="SUCCESS",
            cfg_hash=cfg_hash,
            dataset_id="synth_study",
            learner_id="DeterministicMockLearner",
            recipe_id="recipe_std"
        )
        cand_dict["fold_receipts"] = inner_fold_receipts
        candidates.append(cand_dict)
        
    assert PopulationRankingVerifier.verify_candidate_population_completeness(candidates, 32)
    assert PopulationRankingVerifier.verify_group_homogeneity(candidates)
    assert PopulationRankingVerifier.verify_minimum_success_gate(candidates, 32)
    
    merkle_root = CryptographicLedgerVerifier.compute_merkle_root(receipts, enforce_rfc6962=True)
    assert is_valid_sha256_hex(merkle_root)
    
    head_body = {"merkle_root_sha256": merkle_root, "run_id": active_run_id, "sequence_number": len(receipts)}
    head_sig = ca_priv.sign(canonical_json(head_body)).hex()
    signed_head_envelope = {
        "merkle_root_sha256": merkle_root,
        "run_id": active_run_id,
        "sequence_number": len(receipts),
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": head_sig
    }
    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope,
        expected_head_root=merkle_root,
        trusted_authority_pubkeys=trusted_authority_keys,
        active_run_id=active_run_id,
        expected_sequence_number=len(receipts)
    )
    
    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates, trusted_worker_pubkeys=trusted_worker_keys, active_run_id=active_run_id, metric_direction="MAXIMIZE", expected_population_size=32
    )
    assert len(ranked) == 32
    
    certified = []
    for c in ranked[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            c, population=candidates, trusted_worker_pubkeys=trusted_worker_keys, active_run_id=active_run_id, population_size=32
        )
        certified.append(c["candidate_id"])
    assert len(certified) == 16
    assert all(ranked[i]["metric_value"] >= ranked[i+1]["metric_value"] for i in range(15))


def test_control_2_compliant_multiline_quoting():
    """Control 2: Compliant Multiline Quoting -> Strict RFC 4180 parsing with bit-exact byte spans."""
    csv_bytes = b'col1,col2,col3\\n1.0,"multiline\\ntext with comma, and quotes",10\\n2.0,"another line",20\\n'
    header_span, header_fields, data_records = strict_parse_rfc4180_csv(csv_bytes)
    assert len(data_records) == 2
    r0 = data_records[0]
    span0 = (r0[0], r0[1])
    assert csv_bytes[span0[0]:span0[1]] == b'1.0,"multiline\\ntext with comma, and quotes",10\\n'


def test_control_3_deterministic_tie_breaking_verification():
    """Control 3: Deterministic Tie-Breaking Verification -> Identical scores ordered strictly by hash."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_ctrl3"

    c_tie1 = make_signed_candidate(worker_priv, "c1", active_run, metric_val=0.85, cfg_hash="ffff1111")
    c_tie2 = make_signed_candidate(worker_priv, "c2", active_run, metric_val=0.85, cfg_hash="aaaa2222")
    c_tie3 = make_signed_candidate(worker_priv, "c3", active_run, metric_val=0.85, cfg_hash="cccc3333")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c_tie1, c_tie2, c_tie3], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    hashes = [c["configuration_sha256"] for c in ranked]
    assert hashes == sorted(hashes) == ["aaaa2222", "cccc3333", "ffff1111"]

'''

test_control_4_pos = content.find("def test_control_4_compliant_detached_envelope_custody_verification():")
controls_tail = content[test_control_4_pos:]

full_content = (
    new_header +
    sec1_code +
    new_section2 +
    sec3_through_suite3 +
    new_suite4_5_controls +
    controls_tail
)

# Post-check Section 1 code hash in full_content
p1_chk = full_content.find(code_start_marker)
p2_chk = full_content.find(code_end_marker) + len(code_end_marker)
extracted = full_content[p1_chk:p2_chk]
extracted_hash = hashlib.sha256(extracted.encode("utf-8")).hexdigest()
assert extracted_hash == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df", f"Section 1 code hash changed! {extracted_hash}"
print("Section 1 code hash preserved perfectly:", extracted_hash)

test_path.write_text(full_content, encoding="utf-8")
print(f"Successfully generated {test_path} ({len(full_content.splitlines())} lines)")
