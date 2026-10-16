import re
import hashlib
from pathlib import Path

# Target test file
test_path = Path("tests/v6/test_prospective_protocol_synthetic.py")
content = test_path.read_text(encoding="utf-8")

# Extract exact Section 1 code block (lines 47 to 1380)
# Locate using code_start_marker and code_end_marker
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

# Section 2: Helper classes and assertion functions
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

print("Generated new Section 2")
