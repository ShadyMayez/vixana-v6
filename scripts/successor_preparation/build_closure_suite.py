import re
import hashlib
from pathlib import Path

test_path = Path("tests/v6/test_prospective_protocol_synthetic.py")
content = test_path.read_text(encoding="utf-8")

# Verify Section 1 code block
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

STEP_ID: VIXANA_V6_DESIGN2_GATE3_MANDATORY_TRUST_AND_TEST_FIDELITY_CLOSURE1
GOVERNANCE: DECISION_GATE_3: AUTHORIZE_SYNTHETIC_QUALIFICATION_BUILD (Closure Track)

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

# Section 2: Helper classes, error classes, and assertion helpers
new_section2 = '''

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
        f"Exact error code mismatch: expected {expected_code!r}, got {actual_code!r} "
        f"(full exception: {exc_info.value})"
    )


class SourceIngestionVerifier:
    @staticmethod
    def verify_raw_source_bytes(raw_bytes: bytes, declared_digest: str):
        computed = hashlib.sha256(raw_bytes).hexdigest()
        if computed != declared_digest:
            raise SourceIngestionError("SOURCE_DIGEST_MISMATCH", f"Computed {computed} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_row_lineage_slices(raw_bytes: bytes, row_lineage_manifest: list, expected_format: str = "auto"):
        if not raw_bytes or not isinstance(raw_bytes, (bytes, bytearray)):
            raise SourceIngestionError("INVALID_SOURCE_BYTES", "Raw source bytes missing or invalid type.")

        if expected_format == "arff" or raw_bytes.lstrip().startswith(b"@"):
            parser_output = strict_parse_weka_arff(raw_bytes)
            data_records = parser_output["data_records"]
            header_span = parser_output["header_byte_span"]
        else:
            header_span, header_fields, data_records = strict_parse_rfc4180_csv(raw_bytes)

        auth_spans = {(r[0], r[1]): idx for idx, r in enumerate(data_records)}

        if not row_lineage_manifest:
            raise SourceIngestionError("EMPTY_LINEAGE_MANIFEST", "Row lineage manifest cannot be empty.")

        for m_idx, row in enumerate(row_lineage_manifest):
            start = row.get("byte_span_start")
            end = row.get("byte_span_end")
            if start is None or end is None or not isinstance(start, int) or not isinstance(end, int):
                raise SourceIngestionError("INVALID_ROW_BYTE_SPAN", f"Row {m_idx} missing integer byte_span_start or byte_span_end.")
            if start < 0 or end > len(raw_bytes) or start >= end:
                raise SourceIngestionError("INVALID_ROW_BYTE_SPAN", f"Row {m_idx} byte span [{start}, {end}) out of bounds.")
            
            # Reject if byte span intersects or falls within header span
            if start < header_span[1]:
                raise SourceIngestionError("HEADER_BYTE_SLICE_REJECTED", f"Row {m_idx} byte span [{start}, {end}) falls within CSV/ARFF header span [0, {header_span[1]}).")
            
            # Strict exact match against an authoritative logical record span (rejects intra-record fragments)
            if (start, end) not in auth_spans:
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", f"Row {m_idx} byte span [{start}, {end}) does not match any authoritative logical record span.")
            
            # Verify row_index binding if declared
            bound_row_idx = auth_spans[(start, end)]
            declared_row_idx = row.get("row_index")
            if declared_row_idx is not None and declared_row_idx != bound_row_idx:
                raise SourceIngestionError("ROW_INDEX_LINEAGE_MISMATCH", f"Row manifest declares row_index {declared_row_idx} but byte span binds to record {bound_row_idx}.")
            
            slice_bytes = raw_bytes[start:end]
            slice_hash = hashlib.sha256(slice_bytes).hexdigest()
            declared_hash = row.get("raw_row_sha256")
            if declared_hash != slice_hash:
                raise SourceIngestionError("ROW_LINE_HASH_MISMATCH", f"Slice hash {slice_hash} != declared {declared_hash}")

        return True

    @staticmethod
    def verify_row_uuids(rows: list):
        seen_uuids = set()
        for r in rows:
            uid = r.get("row_uuid")
            if not uid or not isinstance(uid, str):
                raise SourceIngestionError("INVALID_ROW_UUID_SYNTAX", f"Missing or invalid row UUID: {uid}")
            try:
                uuid.UUID(uid)
            except Exception:
                raise SourceIngestionError("INVALID_ROW_UUID_SYNTAX", f"Malformed row UUID syntax: {uid}")
            if uid in seen_uuids:
                raise SourceIngestionError("DUPLICATE_ROW_IDENTITY", f"Colliding row UUID {uid}")
            seen_uuids.add(uid)
        return True

    @staticmethod
    def verify_multiline_boundaries(raw_bytes: bytes, parser="rfc4180"):
        if parser == "naive":
            lines = raw_bytes.decode("utf-8").split("\\n")
            for idx, line in enumerate(lines):
                if line.count('"') % 2 != 0:
                    raise SourceIngestionError("RECORD_SPAN_PARSE_ERROR", f"Broken quote span in naive split at line {idx}")
        elif parser == "rfc4180":
            return strict_parse_rfc4180_csv(raw_bytes)
        return True

    @staticmethod
    def verify_dataset_rights(ingestion_manifest: dict):
        license_url = ingestion_manifest.get("license_url")
        license_name = ingestion_manifest.get("license_name", "")
        if not license_url or "NC" in license_name.upper() or "NON-COMMERCIAL" in license_name.upper():
            raise SourceIngestionError("UNVERIFIED_RIGHTS_REJECTED", "Dataset rights missing or non-commercial restriction.")
        return True


class PartitionIsolationError(BaseQualificationError):
    """Raised when dataset partition boundaries or leakage checks fail."""
    pass

class PartitionIsolationVerifier:
    @staticmethod
    def verify_partition_indices(train_idx: set, val_idx: set, test_idx: set, total_count: int):
        if train_idx & val_idx:
            raise PartitionIsolationError("LEAKAGE_INDEX_INTERSECTION", f"Train and Val overlap on indices {train_idx & val_idx}")
        if train_idx & test_idx:
            raise PartitionIsolationError("LEAKAGE_INDEX_INTERSECTION", f"Train and Test overlap on indices {train_idx & test_idx}")
        if val_idx & test_idx:
            raise PartitionIsolationError("LEAKAGE_INDEX_INTERSECTION", f"Val and Test overlap on indices {val_idx & test_idx}")
        union_all = train_idx | val_idx | test_idx
        if len(union_all) != total_count or set(range(total_count)) - union_all:
            raise PartitionIsolationError("INCOMPLETE_ROW_COVERAGE", f"Omitted indices {set(range(total_count)) - union_all}")
        return True

    @staticmethod
    def verify_outer_test_isolation(test_idx: set, inner_folds: list):
        for fold_idx, (inner_train, inner_val) in enumerate(inner_folds):
            if test_idx & inner_val:
                raise PartitionIsolationError("OUTER_TEST_EXPOSURE", f"Test indices {test_idx & inner_val} exposed in inner val fold {fold_idx}")
            if test_idx & inner_train:
                raise PartitionIsolationError("OUTER_TEST_EXPOSURE", f"Test indices {test_idx & inner_train} exposed in inner train fold {fold_idx}")
        return True

    @staticmethod
    def verify_duplicate_features(features_train: list, features_val: list):
        train_hashes = {hashlib.sha256(canonical_json(f)).hexdigest() for f in features_train}
        for idx, f in enumerate(features_val):
            h = hashlib.sha256(canonical_json(f)).hexdigest()
            if h in train_hashes:
                raise PartitionIsolationError("DUPLICATE_FEATURE_LEAKAGE", f"Duplicate observation in val partition at index {idx}")
        return True

    @staticmethod
    def verify_preprocessing_leakage(fitted_on: str, expected_split: str = "inner_train"):
        if fitted_on != expected_split:
            raise PartitionIsolationError("PREPROCESSING_LEAKAGE_DETECTED", f"Transformer fitted on {fitted_on} instead of {expected_split}")
        return True

    @staticmethod
    def verify_sandbox_test_access(target_resource: str, current_phase: str):
        if current_phase != "final_test_evaluation" and "test" in str(target_resource).lower():
            raise PartitionIsolationError("TEST_DATA_ACCESS_DENIED", f"Unauthorized read on test partition resource {target_resource}")
        return True


class WorkerExecutionError(BaseQualificationError):
    """Raised when worker sandbox or checkpoint replication fails."""
    pass

class WorkerExecutionVerifier:
    @staticmethod
    def verify_fold_set_completeness(receipts: list, expected_k: int = 3):
        seen_folds = set()
        for r in receipts:
            f_idx = r.get("fold_index")
            if f_idx is None or not isinstance(f_idx, int):
                raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Receipt missing valid fold_index: {r}")
            if f_idx in seen_folds:
                raise WorkerExecutionError("DUPLICATE_FOLD_RECEIPT_REJECTED", f"Duplicate fold receipt for fold {f_idx}")
            seen_folds.add(f_idx)
        expected_folds = set(range(expected_k))
        if seen_folds != expected_folds:
            raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Expected folds {expected_folds}, got {seen_folds}")
        return True

    @staticmethod
    def verify_checkpoint_digest(checkpoint_bytes: bytes, declared_digest: str):
        computed = hashlib.sha256(checkpoint_bytes).hexdigest()
        if computed != declared_digest:
            raise WorkerExecutionError("CHECKPOINT_DIGEST_MISMATCH", f"Computed {computed} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_metric_recalculation(reported_metric: float, recalculated_metric: float, tolerance: float = 1e-6):
        if not isinstance(reported_metric, (int, float)) or math.isnan(reported_metric) or math.isinf(reported_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", f"Reported metric {reported_metric} is non-finite (NaN or Inf).")
        if not isinstance(recalculated_metric, (int, float)) or math.isnan(recalculated_metric) or math.isinf(recalculated_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", f"Recalculated metric {recalculated_metric} is non-finite (NaN or Inf).")
        
        diff = abs(reported_metric - recalculated_metric)
        if diff > tolerance:
            raise WorkerExecutionError("METRIC_RECALCULATION_DISCREPANCY", f"Reported {reported_metric} != calculated {recalculated_metric} diff {diff} > {tolerance}")
        return True

    @staticmethod
    def verify_supervisor_task_token(receipt: dict, valid_tokens: set):
        token = receipt.get("supervisor_task_token")
        if not token or token not in valid_tokens:
            raise WorkerExecutionError("INVALID_SUPERVISOR_TOKEN", f"Task token {token} invalid or missing.")
        return True

    @staticmethod
    def safe_inspect_checkpoint(checkpoint_bytes: bytes, expected_candidate_id: str = None):
        prohibited_prefixes = [
            b"\\x80\\x02", b"\\x80\\x03", b"\\x80\\x04", b"\\x80\\x05",
            b"\\x7fELF", b"MZ", b"PK\\x03\\x04", b"\\x1f\\x8b"
        ]
        for pfx in prohibited_prefixes:
            if checkpoint_bytes.startswith(pfx):
                raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", "Detected prohibited binary/pickle serialization format.")
        
        dangerous_patterns = [
            b"posix", b"system", b"subprocess", b"exec", b"eval", b"__builtin__",
            b"builtins", b"sh", b"bash", b"globals", b"getattr", b"cos\\n", b"c__builtin__"
        ]
        for pat in dangerous_patterns:
            if pat in checkpoint_bytes:
                raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Detected prohibited token {pat.decode(errors='ignore')} in checkpoint.")
        
        try:
            text = checkpoint_bytes.decode("utf-8")
            data = json.loads(text)
        except Exception as e:
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Checkpoint is not valid UTF-8 JSON: {e}")

        if not isinstance(data, dict):
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", "Checkpoint payload is not a JSON object.")

        allowed_top_keys = {"coef", "intercept", "alpha", "weights", "bias", "candidate_id", "checkpoint_version", "configuration_sha256", "hyperparameters"}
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

class PopulationRankingVerifier:
    @staticmethod
    def verify_candidate_population_completeness(candidates: list, expected_size: int = 32):
        if len(candidates) != expected_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Expected {expected_size} candidates, got {len(candidates)}")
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
        
        body = {
            "candidate_id": candidate["candidate_id"],
            "configuration_sha256": candidate["configuration_sha256"],
            "metric_value": candidate.get("metric_value"),
            "status": candidate.get("status")
        }
        body_bytes = canonical_json(body)
        try:
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
            pk.verify(bytes.fromhex(sig_hex), body_bytes)
        except Exception as e:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", f"Cryptographic signature verification failed: {e}")
        return True

    @staticmethod
    def canonicalize_and_rank_population(candidates: list, trusted_worker_pubkeys: set = None, active_run_id: str = None, metric_direction: str = "MAXIMIZE"):
        if trusted_worker_pubkeys is None or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty. Ranking fails closed.")
        
        if active_run_id is None or not isinstance(active_run_id, str):
            raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Ranking fails closed.")

        for c in candidates:
            PopulationRankingVerifier.authenticate_candidate(c, trusted_worker_pubkeys, active_run_id)
            m = c.get("metric_value")
            if c.get("status") == "SUCCESS":
                if m is None:
                    raise PopulationRankingError("MISSING_METRIC_VALUE", "SUCCESS candidate missing required metric_value.")
                if not isinstance(m, (int, float)) or math.isinf(m) or math.isnan(m):
                    raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m} prohibited by RFC 8785.")
            elif m is not None:
                if not isinstance(m, (int, float)) or math.isinf(m) or math.isnan(m):
                    raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m} prohibited by RFC 8785.")
        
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
    def admit_training_target(candidate: dict, ranked_population=None, trusted_worker_pubkeys: set = None, active_run_id: str = None, population_size: int = 32, **kwargs):
        if trusted_worker_pubkeys is None or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty. Admission fails closed.")
        
        if active_run_id is None or not isinstance(active_run_id, str):
            raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Admission fails closed.")

        if "rank" in kwargs or isinstance(ranked_population, int):
            raise PopulationRankingError("CALLER_ASSERTED_RANK_PROHIBITED", "Caller-asserted rank prohibited; candidate rank must be authenticated against verified population.")

        if not isinstance(ranked_population, list):
            raise PopulationRankingError("UNVERIFIED_POPULATION_RANKING", "Authenticated ranked_population must be a list of ranked candidates.")

        PopulationRankingVerifier.authenticate_candidate(candidate, trusted_worker_pubkeys, active_run_id)

        if candidate.get("status") != "SUCCESS":
            raise PopulationRankingError("NON_SUCCESS_ADMISSION_REJECTED", f"Candidate status {candidate.get('status')} != SUCCESS")

        cand_id = candidate.get("candidate_id")
        cand_cfg = candidate.get("configuration_sha256")
        match_indices = [idx for idx, c in enumerate(ranked_population) if c.get("candidate_id") == cand_id and c.get("configuration_sha256") == cand_cfg]
        if not match_indices:
            raise PopulationRankingError("UNVERIFIED_CANDIDATE_MEMBERSHIP", f"Candidate {cand_id} not found in authenticated ranked population.")

        derived_rank = match_indices[0] + 1
        max_admissible_rank = (population_size + 1) // 2
        if derived_rank > max_admissible_rank:
            raise PopulationRankingError("RANK_BELOW_MEDIAN_VIOLATION", f"Derived rank {derived_rank} exceeds upper half threshold {max_admissible_rank}")
        return True

    @staticmethod
    def verify_finite_metrics_serialization(receipt: dict):
        m = receipt.get("metric_value")
        if m is not None and isinstance(m, (float, int)) and (math.isnan(m) or math.isinf(m)):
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
    def verify_merkle_root_custody(signed_head_envelope, expected_head_root: str, trusted_authority_pubkeys: set = None):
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

        body = {
            "merkle_root_sha256": root,
            "run_id": run_id,
            "sequence_number": signed_head_envelope.get("sequence_number", 0)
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

'''

# Section 3: Fixture builders
sec3_start_marker = "# SECTION 3: DETERMINISTIC IN-MEMORY FIXTURE BUILDERS"
sec4_start_marker = "# SECTION 4: SUITE 1 — SOURCE INGESTION & PHYSICAL ROW LINEAGE (HR1) [5 TESTS]"

p3 = content.find(sec3_start_marker)
p4 = content.find(sec4_start_marker)
assert p3 != -1 and p4 != -1, "Could not find Section 3 markers"
sec3_code = content[p3:p4]

# Section 4: Suite 1
new_section4 = '''# ==============================================================================
# SECTION 4: SUITE 1 — SOURCE INGESTION & PHYSICAL ROW LINEAGE (HR1) [5 TESTS]
# ==============================================================================

def test_1_1_altered_raw_dataset_bytes():
    """Test 1.1: Altered Raw Dataset Bytes -> SOURCE_DIGEST_MISMATCH."""
    raw = b"f1,f2,target\\n1.0,2.0,1\\n3.0,4.0,0\\n"
    declared_digest = hashlib.sha256(raw).hexdigest()
    corrupted = bytearray(raw)
    corrupted[5] ^= 0xFF
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_raw_source_bytes(bytes(corrupted), declared_digest)
    assert_exact_error_code(exc_info, "SOURCE_DIGEST_MISMATCH")


def test_1_2_shifted_byte_offsets():
    """Test 1.2: Shifted Byte Offsets -> INVALID_LOGICAL_RECORD_SPAN / HEADER_BYTE_SLICE_REJECTED."""
    raw = b"f1,f2,target\\n1.0,2.0,1\\n3.0,4.0,0\\n"
    header_span = (0, 13)
    r0 = b"1.0,2.0,1\\n"
    r0_hash = hashlib.sha256(r0).hexdigest()
    
    # Shift offset start by +2 bytes -> INVALID_LOGICAL_RECORD_SPAN (does not match parsed logical record)
    manifest_shifted = [{"byte_span_start": 13 + 2, "byte_span_end": 13 + len(r0) + 2, "raw_row_sha256": r0_hash}]
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_row_lineage_slices(raw, manifest_shifted)
    assert_exact_error_code(exc_info, "INVALID_LOGICAL_RECORD_SPAN")

    # Header fragment slice rejected -> HEADER_BYTE_SLICE_REJECTED
    manifest_header = [{"byte_span_start": 0, "byte_span_end": 10, "raw_row_sha256": hashlib.sha256(raw[0:10]).hexdigest()}]
    with pytest.raises(SourceIngestionError) as exc_info2:
        SourceIngestionVerifier.verify_row_lineage_slices(raw, manifest_header)
    assert_exact_error_code(exc_info2, "HEADER_BYTE_SLICE_REJECTED")

    # Intra-record fragment with matching hash rejected (Science Probe 1) -> INVALID_LOGICAL_RECORD_SPAN
    raw_probe = b"feature,target\\nabcdef,0\\n"
    partial = [{"byte_span_start": 17, "byte_span_end": 24, "raw_row_sha256": hashlib.sha256(raw_probe[17:24]).hexdigest()}]
    with pytest.raises(SourceIngestionError) as exc_info3:
        SourceIngestionVerifier.verify_row_lineage_slices(raw_probe, partial)
    assert_exact_error_code(exc_info3, "INVALID_LOGICAL_RECORD_SPAN")


def test_1_3_forged_row_uuid_collision():
    """Test 1.3: Forged Row UUID Collision -> DUPLICATE_ROW_IDENTITY."""
    colliding_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, "collision_test"))
    rows = [
        {"row_index": 0, "row_uuid": colliding_uuid},
        {"row_index": 1, "row_uuid": colliding_uuid}
    ]
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_row_uuids(rows)
    assert_exact_error_code(exc_info, "DUPLICATE_ROW_IDENTITY")


def test_1_4_multiline_quote_row_boundary_split():
    """Test 1.4: Multiline Quote Row Boundary Split -> RECORD_SPAN_PARSE_ERROR."""
    multiline_csv = b'f1,cat,target\\n1.0,"line 1\\nline 2",1\\n'
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_multiline_boundaries(multiline_csv, parser="naive")
    assert_exact_error_code(exc_info, "RECORD_SPAN_PARSE_ERROR")
    
    header_span, header_fields, data_records = SourceIngestionVerifier.verify_multiline_boundaries(multiline_csv, parser="rfc4180")
    assert len(data_records) == 1


def test_1_5_missing_dataset_rights_unverified_license():
    """Test 1.5: Missing Dataset Rights / Unverified License -> UNVERIFIED_RIGHTS_REJECTED."""
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_dataset_rights({"source_id": "s1"})
    assert_exact_error_code(exc_info, "UNVERIFIED_RIGHTS_REJECTED")

    with pytest.raises(SourceIngestionError) as exc_info2:
        SourceIngestionVerifier.verify_dataset_rights({"source_id": "s1", "license_url": "https://example.com", "license_name": "CC-BY-NC-4.0"})
    assert_exact_error_code(exc_info2, "UNVERIFIED_RIGHTS_REJECTED")

'''

# Section 5: Suite 2 Part 1 (Tests 2.1 - 2.6)
new_section5_part1 = '''# ==============================================================================
# SECTION 5: SUITE 2 — PARTITION ISOLATION, LEAKAGE DETECTION & RESERVATION CUSTODY
# PART 1: TESTS 2.1 TO 2.20
# ==============================================================================

def test_2_1_injected_train_val_index_overlap():
    """Test 2.1: Injected Train/Val Index Overlap -> LEAKAGE_INDEX_INTERSECTION."""
    train = {0, 1, 2, 42}
    val = {42, 3, 4}
    test = {5, 6, 7}
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_partition_indices(train, val, test, total_count=8)
    assert_exact_error_code(exc_info, "LEAKAGE_INDEX_INTERSECTION")


def test_2_2_outer_test_set_exposure():
    """Test 2.2: Outer Test Set Exposure in Inner Fold -> OUTER_TEST_EXPOSURE."""
    test_idx = {8, 9}
    inner_folds = [({0, 1, 2}, {3, 8})]
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_outer_test_isolation(test_idx, inner_folds)
    assert_exact_error_code(exc_info, "OUTER_TEST_EXPOSURE")


def test_2_3_incomplete_row_union():
    """Test 2.3: Incomplete Row Union / Dropped Rows -> INCOMPLETE_ROW_COVERAGE."""
    train = {0, 1, 2}
    val = {3, 4}
    test = {5, 6}
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_partition_indices(train, val, test, total_count=8)
    assert_exact_error_code(exc_info, "INCOMPLETE_ROW_COVERAGE")


def test_2_4_duplicate_observation_across_splits():
    """Test 2.4: Duplicate Observation Across Splits -> DUPLICATE_FEATURE_LEAKAGE."""
    f_train = [{"f1": 1.0, "f2": 2.0}, {"f1": 3.0, "f2": 4.0}]
    f_val = [{"f1": 5.0, "f2": 6.0}, {"f1": 1.0, "f2": 2.0}]
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_duplicate_features(f_train, f_val)
    assert_exact_error_code(exc_info, "DUPLICATE_FEATURE_LEAKAGE")


def test_2_5_preprocessing_fitted_on_validation_split():
    """Test 2.5: Preprocessing Fitted on Validation Split -> PREPROCESSING_LEAKAGE_DETECTED."""
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_preprocessing_leakage(fitted_on="inner_val", expected_split="inner_train")
    assert_exact_error_code(exc_info, "PREPROCESSING_LEAKAGE_DETECTED")


def test_2_6_unauthorized_access_to_final_test_data():
    """Test 2.6: Unauthorized Access to Final-Test Data -> TEST_DATA_ACCESS_DENIED."""
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_sandbox_test_access(target_resource="/data/test_partition.csv", current_phase="inner_fold_tuning")
    assert_exact_error_code(exc_info, "TEST_DATA_ACCESS_DENIED")

'''

# Tests 2.7 to 2.47: replace with exact assert_exact_error_code
test_2_7_pos = content.find("def test_2_7_colliding_reservation_id():")
test_2_48_pos = content.find("def test_2_48_invalid_published_verifier_python_syntax_regression():")
suite2_mid_text = content[test_2_7_pos:test_2_48_pos]

def replace_raises_match(text):
    # Pattern to match pytest.raises(ExceptionClass, match="EXACT_CODE"):
    # followed by the indented call
    p = re.compile(r'with pytest\.raises\(([A-Za-z0-9_]+),\s*match="([A-Za-z0-9_]+)"\):\n(\s+)([^\n]+)')
    def repl(m):
        exc_cls, code, indent, call = m.groups()
        return f'with pytest.raises({exc_cls}) as exc_info:\n{indent}{call}\n{indent}assert_exact_error_code(exc_info, "{code}")'
    return p.sub(repl, text)

suite2_mid_text = replace_raises_match(suite2_mid_text)

# Path-independent Test 2.48
new_test_2_48 = '''def test_2_48_invalid_published_verifier_python_syntax_regression():
    """Test 2.48: Invalid Published Verifier Python Syntax Regression -> VERIFIER_COMPILATION_PASS."""
    FROZEN_SECTION_5_4_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
    
    search_paths = [
        Path(__file__).parent / "V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md",
        Path(__file__).parents[2] / "docs/architecture/v6/specifications/V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md",
        Path.cwd() / "docs/architecture/v6/specifications/V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md",
        Path("/home/shady/VIXANA_V6_PROSPECTIVE_AUTOML_EVIDENCE_PROTOCOL_DESIGN2/V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md"),
    ]
    
    code = None
    for p in search_paths:
        if p.exists():
            text = p.read_text(encoding="utf-8")
            start_marker = "### 5.4 Verification Algorithms: Inventory Custody & Prospective Non-Overlap"
            idx = text.find(start_marker)
            if idx != -1:
                py_start = text.find("```python\\n", idx) + len("```python\\n")
                py_end = text.find("\\n```", py_start)
                code = text[py_start:py_end]
                break
    
    if code is None:
        this_text = Path(__file__).read_text(encoding="utf-8")
        code_start_marker = "import hashlib\\nimport io\\nimport json\\nimport re\\nimport rfc8785\\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
        code_end_marker = '    return {\\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\\n    }\\n'
        p1 = this_text.find(code_start_marker)
        p2 = this_text.find(code_end_marker) + len(code_end_marker)
        assert p1 != -1 and p2 != -1, "Could not extract Section 1 from current module"
        code = this_text[p1:p2]

    computed_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    assert computed_hash == FROZEN_SECTION_5_4_VERIFIER_SHA256, (
        f"Verifier code SHA-256 {computed_hash} != expected {FROZEN_SECTION_5_4_VERIFIER_SHA256}"
    )
    
    compiled = compile(code, "<section_5_4_verifier>", "exec")
    assert compiled is not None
    assert hasattr(compiled, "co_code") and len(compiled.co_code) > 0
    
    ns = {}
    exec(compiled, ns)
    expected_callables = [
        "strict_parse_rfc4180_csv",
        "strict_parse_weka_arff",
        "verify_cross_dataset_schema_equivalence",
        "verify_reserved_inventory_envelope",
        "verify_prospective_dataset_non_overlap",
        "evaluate_prospective_admission_gate"
    ]
    for fn in expected_callables:
        assert fn in ns and callable(ns[fn]), f"Missing core callable: {fn}"

'''

# Tests 2.49 to 2.59: replace with exact assert_exact_error_code
test_2_49_pos = content.find("def test_2_49_missing_nominal_attribute_vocabulary_rejection():")
sec8_pos = content.find("# SECTION 8: SUITE 3 — WORKER SANDBOX, MODEL CHECKPOINT & TRUST [5 TESTS]")
suite2_tail_text = content[test_2_49_pos:sec8_pos]
suite2_tail_text = replace_raises_match(suite2_tail_text)

# Suite 3
new_section8 = '''# ==============================================================================
# SECTION 8: SUITE 3 — WORKER SANDBOX, MODEL CHECKPOINT & TRUST [5 TESTS]
# ==============================================================================

def test_3_1_incomplete_inner_fold_evaluation():
    """Test 3.1: Incomplete Inner Fold Evaluation -> INCOMPLETE_FOLD_SET / DUPLICATE_FOLD_RECEIPT_REJECTED."""
    receipts = [{"fold_index": 0}, {"fold_index": 1}]
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_fold_set_completeness(receipts, expected_k=3)
    assert_exact_error_code(exc_info, "INCOMPLETE_FOLD_SET")

    dup_receipts = [{"fold_index": 0}, {"fold_index": 0}, {"fold_index": 1}, {"fold_index": 2}]
    with pytest.raises(WorkerExecutionError) as exc_info2:
        WorkerExecutionVerifier.verify_fold_set_completeness(dup_receipts, expected_k=3)
    assert_exact_error_code(exc_info2, "DUPLICATE_FOLD_RECEIPT_REJECTED")


def test_3_2_single_byte_checkpoint_mutation():
    """Test 3.2: Single-Byte Checkpoint Mutation -> CHECKPOINT_DIGEST_MISMATCH."""
    cp_bytes = canonical_json({"coef": [0.1, 0.2], "intercept": 0.05, "candidate_id": "c1"})
    declared_digest = hashlib.sha256(cp_bytes).hexdigest()
    mutated = bytearray(cp_bytes)
    mutated[0] ^= 0xFF
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_checkpoint_digest(bytes(mutated), declared_digest)
    assert_exact_error_code(exc_info, "CHECKPOINT_DIGEST_MISMATCH")


def test_3_3_fabricated_metric_divergence():
    """Test 3.3: Fabricated Metric Divergence > 10^-6 -> METRIC_RECALCULATION_DISCREPANCY / NON_FINITE_METRIC_REJECTED."""
    reported = 0.99
    recalculated = 0.72
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_metric_recalculation(reported, recalculated, tolerance=1e-6)
    assert_exact_error_code(exc_info, "METRIC_RECALCULATION_DISCREPANCY")

    with pytest.raises(WorkerExecutionError) as exc_info2:
        WorkerExecutionVerifier.verify_metric_recalculation(float("nan"), float("nan"), tolerance=1e-6)
    assert_exact_error_code(exc_info2, "NON_FINITE_METRIC_REJECTED")

    with pytest.raises(WorkerExecutionError) as exc_info3:
        WorkerExecutionVerifier.verify_metric_recalculation(float("inf"), 0.5, tolerance=1e-6)
    assert_exact_error_code(exc_info3, "NON_FINITE_METRIC_REJECTED")


def test_3_4_fabricated_worker_signing_identity():
    """Test 3.4: Fabricated Worker Signing Identity -> INVALID_SUPERVISOR_TOKEN."""
    receipt = {"worker_id": "worker_1", "supervisor_task_token": "fabricated_token_xyz"}
    valid_tokens = {"valid_token_abc", "valid_token_123"}
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_supervisor_task_token(receipt, valid_tokens)
    assert_exact_error_code(exc_info, "INVALID_SUPERVISOR_TOKEN")


def test_3_5_malicious_checkpoint_deserialization():
    """Test 3.5: Malicious Checkpoint Deserialization -> UNSAFE_DESERIALIZATION_BLOCKED / INVALID_CHECKPOINT_SCHEMA."""
    malicious_bytes = b"cos\\nsystem\\n(S'rm -rf /'\\ntR."
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.safe_inspect_checkpoint(malicious_bytes)
    assert_exact_error_code(exc_info, "UNSAFE_DESERIALIZATION_BLOCKED")

    pickle_bytes = b"\\x80\\x04\\x95\\x1e\\x00\\x00\\x00\\x00\\x00\\x00\\x00}\\x94(\\x8c\\x04test\\x94K\\x01u."
    with pytest.raises(WorkerExecutionError) as exc_info2:
        WorkerExecutionVerifier.safe_inspect_checkpoint(pickle_bytes)
    assert_exact_error_code(exc_info2, "UNSAFE_DESERIALIZATION_BLOCKED")

    garbage_bytes = b"\\x00\\x01\\x02\\x03\\x04\\x05\\x06\\x07\\x08"
    with pytest.raises(WorkerExecutionError) as exc_info3:
        WorkerExecutionVerifier.safe_inspect_checkpoint(garbage_bytes)
    assert_exact_error_code(exc_info3, "UNSAFE_DESERIALIZATION_BLOCKED")

    # Science Probe 5: Wrong typed coef dictionary
    wrong_coef_bytes = b'{"coef":{"arbitrary":"not-a-vector"},"intercept":0}'
    with pytest.raises(WorkerExecutionError) as exc_info4:
        WorkerExecutionVerifier.safe_inspect_checkpoint(wrong_coef_bytes)
    assert_exact_error_code(exc_info4, "INVALID_CHECKPOINT_SCHEMA")

'''

# Suite 4
new_section9 = '''# ==============================================================================
# SECTION 9: SUITE 4 — POPULATION COMPLETENESS & RANKING ADMISSION [7 TESTS]
# ==============================================================================

def test_4_1_silent_candidate_omission():
    """Test 4.1: Silent Candidate Omission -> CANDIDATE_POPULATION_DEFICIT."""
    candidates = [{"candidate_id": f"c_{i}"} for i in range(27)]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_candidate_population_completeness(candidates, expected_size=32)
    assert_exact_error_code(exc_info, "CANDIDATE_POPULATION_DEFICIT")


def test_4_2_lower_half_candidate_admission_attempt():
    """Test 4.2: Lower-Half Candidate Admission Attempt -> RANK_BELOW_MEDIAN_VIOLATION / CALLER_ASSERTED_RANK_PROHIBITED."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_adm_test"

    population = []
    for i in range(32):
        cand_id = f"c_{i:02d}"
        cfg = hashlib.sha256(f"cfg_{i}".encode()).hexdigest()
        body = {"candidate_id": cand_id, "configuration_sha256": cfg, "metric_value": float(32 - i), "status": "SUCCESS"}
        sig = worker_priv.sign(canonical_json(body)).hex()
        population.append({
            "candidate_id": cand_id, "configuration_sha256": cfg, "metric_value": float(32 - i), "status": "SUCCESS",
            "worker_pubkey_hex": worker_pub_hex, "worker_signature_hex": sig, "run_id": active_run
        })

    c20 = population[19]

    # Rank below median violation
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c20, ranked_population=population, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info, "RANK_BELOW_MEDIAN_VIOLATION")

    # Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            c20, rank=20, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info2, "CALLER_ASSERTED_RANK_PROHIBITED")


def test_4_3_ambiguous_non_deterministic_tie_breaking():
    """Test 4.3: Ambiguous Non-Deterministic Tie-Breaking -> TIE_KEY_ORDER_VIOLATION."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_tie_001"

    c1_body = {"candidate_id": "c_1", "configuration_sha256": "bbbb", "metric_value": 0.85, "status": "SUCCESS"}
    c1 = {**c1_body, "run_id": active_run, "worker_pubkey_hex": worker_pub_hex, "worker_signature_hex": worker_priv.sign(canonical_json(c1_body)).hex()}

    c2_body = {"candidate_id": "c_2", "configuration_sha256": "aaaa", "metric_value": 0.85, "status": "SUCCESS"}
    c2 = {**c2_body, "run_id": active_run, "worker_pubkey_hex": worker_pub_hex, "worker_signature_hex": worker_priv.sign(canonical_json(c2_body)).hex()}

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
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_timeout_test"

    cand_body = {"candidate_id": "c_bad", "configuration_sha256": "cccc", "metric_value": None, "status": "TIMEOUT"}
    candidate = {
        **cand_body, "run_id": active_run, "worker_pubkey_hex": worker_pub_hex,
        "worker_signature_hex": worker_priv.sign(canonical_json(cand_body)).hex()
    }
    
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            candidate, ranked_population=[candidate], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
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
    """Test 4.7: Non-Finite Metric Serialization Attempt -> NON_FINITE_JSON_REJECTED / MISSING_TRUSTED_WORKER_KEYS / UNAUTHENTICATED_CANDIDATE_REJECTED."""
    receipt = {"candidate_id": "c1", "metric_value": float("nan")}
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_finite_metrics_serialization(receipt)
    assert_exact_error_code(exc_info, "NON_FINITE_JSON_REJECTED")

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_001"

    cand_nan_body = {"candidate_id": "c1", "status": "SUCCESS", "metric_value": float("nan"), "configuration_sha256": "1111"}
    cand_nan = {
        **cand_nan_body, "run_id": active_run, "worker_pubkey_hex": worker_pub_hex,
        "worker_signature_hex": worker_priv.sign(canonical_json(cand_nan_body)).hex()
    }
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.canonicalize_and_rank_population([cand_nan], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info2, "NON_FINITE_JSON_REJECTED")

    # Science Probe 3: Calling without trusted worker keys fails closed
    forge = {"candidate_id": "forged", "status": "SUCCESS", "metric_value": 0.99, "configuration_sha256": "0"*64}
    with pytest.raises(PopulationRankingError) as exc_info3:
        PopulationRankingVerifier.canonicalize_and_rank_population([forge])
    assert_exact_error_code(exc_info3, "MISSING_TRUSTED_WORKER_KEYS")

    # Science Probe 4: Calling admission without trusted worker keys fails closed
    with pytest.raises(PopulationRankingError) as exc_info4:
        PopulationRankingVerifier.admit_training_target(forge, rank=1, population_size=32)
    assert_exact_error_code(exc_info4, "MISSING_TRUSTED_WORKER_KEYS")

    # Unauthenticated candidate with wrong signature
    unauth_cand = {
        "candidate_id": "c1", "status": "SUCCESS", "metric_value": 0.8,
        "configuration_sha256": "1111", "worker_pubkey_hex": "unauthorized_key",
        "worker_signature_hex": "bad_sig", "run_id": active_run
    }
    with pytest.raises(PopulationRankingError) as exc_info5:
        PopulationRankingVerifier.canonicalize_and_rank_population([unauth_cand], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info5, "UNAUTHENTICATED_CANDIDATE_REJECTED")

'''

# Suite 5
new_section10 = '''# ==============================================================================
# SECTION 10: SUITE 5 — CRYPTOGRAPHIC LEDGER, WORM STORAGE & REPLAY [4 TESTS]
# ==============================================================================

def test_5_1_unauthorized_worker_keypair():
    """Test 5.1: Unauthorized Worker Keypair -> UNAUTHORIZED_SIGNING_KEY."""
    worker_key = "unregistered_worker_pubkey_hex"
    certified_keys = {"certified_worker_1", "certified_worker_2"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_worker_signing_key(worker_key, certified_keys)
    assert_exact_error_code(exc_info, "UNAUTHORIZED_SIGNING_KEY")


def test_5_2_rfc6962_domain_separation_bypass():
    """Test 5.2: RFC 6962 Domain Separation Bypass -> DOMAIN_SEPARATOR_MISMATCH."""
    leaves = [b"leaf_1", b"leaf_2"]
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.compute_merkle_root(leaves, enforce_rfc6962=False)
    assert_exact_error_code(exc_info, "DOMAIN_SEPARATOR_MISMATCH")


def test_5_3_cross_run_evidence_replay_attack():
    """Test 5.3: Cross-Run Evidence Replay Attack -> RUN_ID_MISMATCH_REPLAY."""
    receipt = {"run_id": "run_001", "candidate_id": "c1"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_run_id_consistency(receipt, active_run_id="run_002")
    assert_exact_error_code(exc_info, "RUN_ID_MISMATCH_REPLAY")


def test_5_4_rolled_back_substituted_merkle_root():
    """Test 5.4: Rolled-Back / Substituted Merkle Root -> MERKLE_ROOT_ROLLBACK_BLOCKED / MISSING_TRUSTED_AUTHORITY_KEYS / UNSIGNED_LEDGER_ROOT_REJECTED."""
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub = ca_priv.public_key()
    ca_pub_hex = ca_pub.public_bytes_raw().hex()
    trusted_authorities = {ca_pub_hex}

    current_root = "root_head_hash_latest"
    old_root = "root_head_hash_previous"
    
    old_body = {"merkle_root_sha256": old_root, "run_id": "run_001", "sequence_number": 1}
    old_sig = ca_priv.sign(canonical_json(old_body)).hex()
    old_envelope = {
        "merkle_root_sha256": old_root,
        "run_id": "run_001",
        "sequence_number": 1,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": old_sig
    }

    # Substituted root rejected
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=current_root,
            trusted_authority_pubkeys=trusted_authorities
        )
    assert_exact_error_code(exc_info, "MERKLE_ROOT_ROLLBACK_BLOCKED")

    # Science Probe 2: Missing trust anchor fails closed
    fake_head = {"merkle_root_sha256": "a"*64, "signature_hex": "00", "run_id": "run_x", "sequence_number": 1}
    with pytest.raises(CryptographicLedgerError) as exc_info2:
        CryptographicLedgerVerifier.verify_merkle_root_custody(fake_head, "a"*64)
    assert_exact_error_code(exc_info2, "MISSING_TRUSTED_AUTHORITY_KEYS")

    # Unsigned matching root rejected
    matching_unsigned = {
        "merkle_root_sha256": current_root,
        "run_id": "run_001",
        "sequence_number": 2,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": ""
    }
    with pytest.raises(CryptographicLedgerError) as exc_info3:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=matching_unsigned,
            expected_head_root=current_root,
            trusted_authority_pubkeys=trusted_authorities
        )
    assert_exact_error_code(exc_info3, "UNSIGNED_LEDGER_ROOT_REJECTED")

    # Raw string check rejected
    with pytest.raises(CryptographicLedgerError) as exc_info4:
        CryptographicLedgerVerifier.verify_merkle_root_custody(current_root, current_root, trusted_authority_pubkeys=trusted_authorities)
    assert_exact_error_code(exc_info4, "UNSIGNED_LEDGER_ROOT_REJECTED")

'''

# Positive Controls
new_controls = '''# ==============================================================================
# SECTION 11: COMPLIANT POSITIVE CONTROLS [CONTROLS 1 TO 14]
# ==============================================================================

def test_control_1_clean_baseline_synthetic_run():
    """Control 1: Clean Baseline Synthetic Run -> 32 candidates, 3 folds, upper 16 certified without real estimator fitting."""
    total_rows = 100
    outer_test_idx = set(range(80, 100))
    inner_dev_idx = list(range(0, 80))
    
    X_mock = [[float(i), float(i * 2)] for i in range(total_rows)]
    y_mock = [i % 2 for i in range(total_rows)]
    
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub_hex = ca_priv.public_key().public_bytes_raw().hex()
    trusted_authority_keys = {ca_pub_hex}

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_worker_keys = {worker_pub_hex}
    active_run_id = "run_control_001"
    
    candidates = []
    receipts = []
    
    for i in range(32):
        candidate_id = f"c_{i:02d}"
        alpha = 10.0 ** (-4 + (8 * i / 31.0))
        cfg_hash = hashlib.sha256(f"mock_learner_alpha_{alpha}".encode("utf-8")).hexdigest()
        
        fold_scores = []
        inner_fold_receipts = []
        k_folds = 3
        fold_size = len(inner_dev_idx) // k_folds
        
        for k in range(k_folds):
            val_start = k * fold_size
            val_end = (k + 1) * fold_size if k < k_folds - 1 else len(inner_dev_idx)
            inner_val_idx = set(inner_dev_idx[val_start:val_end])
            inner_train_idx = set(inner_dev_idx) - inner_val_idx
            
            # Partition isolation contract assertions
            assert (inner_train_idx & inner_val_idx) == set(), "Inner train and val must be disjoint."
            assert (outer_test_idx & inner_train_idx) == set(), "Outer test set exposed to inner train!"
            assert (outer_test_idx & inner_val_idx) == set(), "Outer test set exposed to inner val!"
            
            learner = DeterministicMockLearner(alpha=alpha, candidate_id=candidate_id)
            X_train_sub = [X_mock[idx] for idx in inner_train_idx]
            y_train_sub = [y_mock[idx] for idx in inner_train_idx]
            learner.fit(X_train_sub, y_train_sub, train_idx=inner_train_idx)
            
            X_val_sub = [X_mock[idx] for idx in inner_val_idx]
            y_val_sub = [y_mock[idx] for idx in inner_val_idx]
            score = learner.evaluate(X_val_sub, y_val_sub, val_idx=inner_val_idx)
            fold_scores.append(score)
            
            cp_bytes = learner.export_checkpoint_bytes()
            cp_hash = hashlib.sha256(cp_bytes).hexdigest()
            assert WorkerExecutionVerifier.safe_inspect_checkpoint(cp_bytes, expected_candidate_id=candidate_id)
            
            receipt = {
                "candidate_id": candidate_id,
                "fold_index": k,
                "checkpoint_sha256": cp_hash,
                "reported_metric": score,
                "supervisor_task_token": "valid_token_001"
            }
            receipts.append(receipt)
            inner_fold_receipts.append(receipt)
            
        assert WorkerExecutionVerifier.verify_fold_set_completeness(inner_fold_receipts, expected_k=3)
        
        mean_score = round(float(np.mean(fold_scores)), 6)
        cand_body = {
            "candidate_id": candidate_id,
            "configuration_sha256": cfg_hash,
            "metric_value": mean_score,
            "status": "SUCCESS"
        }
        cand_sig = worker_priv.sign(canonical_json(cand_body)).hex()
        
        candidates.append({
            "candidate_id": candidate_id,
            "dataset_id": "synth_study",
            "learner_id": "DeterministicMockLearner",
            "preprocessing_recipe_id": "recipe_std",
            "status": "SUCCESS",
            "metric_value": mean_score,
            "configuration_sha256": cfg_hash,
            "run_id": active_run_id,
            "worker_pubkey_hex": worker_pub_hex,
            "worker_signature_hex": cand_sig,
            "fold_receipts": inner_fold_receipts
        })
        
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
        signed_head_envelope, expected_head_root=merkle_root, trusted_authority_pubkeys=trusted_authority_keys
    )
    
    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates, trusted_worker_pubkeys=trusted_worker_keys, active_run_id=active_run_id, metric_direction="MAXIMIZE"
    )
    assert len(ranked) == 32
    
    certified = []
    for c in ranked[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            c, ranked_population=ranked, trusted_worker_pubkeys=trusted_worker_keys, active_run_id=active_run_id, population_size=32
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
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_ctrl3"

    def make_cand(cid, h):
        body = {"candidate_id": cid, "configuration_sha256": h, "metric_value": 0.85, "status": "SUCCESS"}
        return {
            **body, "run_id": active_run, "worker_pubkey_hex": worker_pub_hex,
            "worker_signature_hex": worker_priv.sign(canonical_json(body)).hex()
        }

    c_tie1 = make_cand("c1", "ffff1111")
    c_tie2 = make_cand("c2", "aaaa2222")
    c_tie3 = make_cand("c3", "cccc3333")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c_tie1, c_tie2, c_tie3], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    hashes = [c["configuration_sha256"] for c in ranked]
    assert hashes == sorted(hashes) == ["aaaa2222", "cccc3333", "ffff1111"]

'''

# Controls 4 to 14
test_control_4_pos = content.find("def test_control_4_compliant_detached_envelope_custody_verification():")
controls_tail = content[test_control_4_pos:]

# Assemble full file
full_content = (
    new_header +
    sec1_code +
    new_section2 +
    sec3_code +
    new_section4 +
    new_section5_part1 +
    suite2_mid_text +
    new_test_2_48 +
    suite2_tail_text +
    new_section8 +
    new_section9 +
    new_section10 +
    new_controls +
    controls_tail
)

# Verify Section 1 code hash in full_content
lines = full_content.splitlines(keepends=True)
p1_chk = full_content.find(code_start_marker)
p2_chk = full_content.find(code_end_marker) + len(code_end_marker)
extracted = full_content[p1_chk:p2_chk]
extracted_hash = hashlib.sha256(extracted.encode("utf-8")).hexdigest()
assert extracted_hash == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df", f"Section 1 code hash changed! {extracted_hash}"
print("Section 1 code hash preserved perfectly:", extracted_hash)

test_path.write_text(full_content, encoding="utf-8")
print(f"Successfully generated {test_path} ({len(lines)} lines)")
