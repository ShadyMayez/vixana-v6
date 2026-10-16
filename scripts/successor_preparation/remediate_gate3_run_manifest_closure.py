#!/usr/bin/env python3
"""
Vixana V6 — Gate 3 Trusted Run Manifest & Assertion Execution Closure Remediation Script
STEP_ID: VIXANA_V6_DESIGN2_GATE3_TRUSTED_RUN_MANIFEST_AND_ASSERTION_EXECUTION_CLOSURE1
"""

import ast
import hashlib
import re
from pathlib import Path

target_file = Path("tests/v6/test_prospective_protocol_synthetic.py")
content = target_file.read_text(encoding="utf-8")

# 1. Verify Section 1 hash before any edits
code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'

p1 = content.find(code_start_marker)
p2 = content.find(code_end_marker) + len(code_end_marker)
assert p1 != -1 and p2 != -1, "Could not find Section 1 markers"

sec1_code = content[p1:p2]
sec1_hash_before = hashlib.sha256(sec1_code.encode("utf-8")).hexdigest()
assert sec1_hash_before == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df", f"Section 1 code hash mismatch: {sec1_hash_before}"
print("[*] Section 1 code hash confirmed before edits:", sec1_hash_before)

# 2. Fix the 42 unreachable assertions across 37 test functions by unindenting
lines = content.splitlines(keepends=True)
fixed_lines = []
fixed_assertions_count = 0

for line in lines:
    if line.strip().startswith("assert_exact_error_code(") and line.startswith("        "):
        # Unindent from 8 spaces (inside with) to 4 spaces (outside with)
        fixed_lines.append("    " + line.strip() + "\n")
        fixed_assertions_count += 1
    else:
        fixed_lines.append(line)

print(f"[*] Unindented {fixed_assertions_count} unreachable assertions (expected 42)")
assert fixed_assertions_count == 42, f"Expected 42 assertions to unindent, found {fixed_assertions_count}"
content = "".join(fixed_lines)

# Verify Section 1 code hash after unindenting
p1 = content.find(code_start_marker)
p2 = content.find(code_end_marker) + len(code_end_marker)
sec1_hash_mid = hashlib.sha256(content[p1:p2].encode("utf-8")).hexdigest()
assert sec1_hash_mid == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"

# 3. Update header Step ID and metadata
header_target = 'STEP_ID: VIXANA_V6_DESIGN2_GATE3_SIGNED_RUN_CONTEXT_AND_POPULATION_ATOMICITY_CLOSURE1'
header_replacement = 'STEP_ID: VIXANA_V6_DESIGN2_GATE3_TRUSTED_RUN_MANIFEST_AND_ASSERTION_EXECUTION_CLOSURE1'
content = content.replace(header_target, header_replacement)

# 4. Prepare new Section 2 classes and helpers:
#    RUN_CONTRACT_VERSION, CommittedRunContract, make_committed_run_contract, compute_canonical_receipt_digest,
#    PopulationRankingVerifier, CryptographicLedgerVerifier, make_signed_candidate

new_section2_code = r'''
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
        if not row_lineage_manifest:
            raise SourceIngestionError("EMPTY_ROW_LINEAGE", "Manifest contains no row lineage records.")

        header_span, header_fields, data_records = strict_parse_rfc4180_csv(raw_bytes)
        hdr_start, hdr_end = header_span
        auth_spans = set()
        for rec in data_records:
            auth_spans.add((rec[0], rec[1]))

        for row in row_lineage_manifest:
            s = row.get("byte_span_start")
            e = row.get("byte_span_end")
            h = row.get("raw_row_sha256")
            
            if s is None or e is None or h is None:
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", "Missing byte span or raw row digest.")

            if not (0 <= s < e <= len(raw_bytes)):
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", f"Span [{s}, {e}) out of bounds (len={len(raw_bytes)}).")

            if s < hdr_end:
                raise SourceIngestionError("HEADER_BYTE_SLICE_REJECTED", f"Row span [{s}, {e}) begins inside header span [{hdr_start}, {hdr_end}).")

            if (s, e) not in auth_spans:
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", f"Span [{s}, {e}) does not match authoritative logical record boundary.")

            actual_slice = raw_bytes[s:e]
            actual_digest = hashlib.sha256(actual_slice).hexdigest()
            if actual_digest != h:
                raise SourceIngestionError("ROW_LINE_HASH_MISMATCH", f"Slice digest {actual_digest} != declared {h}")

        return True

    @staticmethod
    def verify_dataset_rights(rights_metadata: dict):
        if not rights_metadata:
            raise SourceIngestionError("UNVERIFIED_RIGHTS_REJECTED", "Missing dataset rights metadata.")
        license_str = rights_metadata.get("license", "").upper()
        commercial_ok = rights_metadata.get("commercial_use_allowed", False)
        prohibited_tokens = ["CC-BY-NC", "NON-COMMERCIAL", "RESEARCH-ONLY", "GPL"]
        if any(tok in license_str for tok in prohibited_tokens) or not commercial_ok:
            raise SourceIngestionError("UNVERIFIED_RIGHTS_REJECTED", f"License {license_str} violates rights verification contract.")
        return True


class WorkerExecutionError(BaseQualificationError):
    """Raised when worker execution receipts or model checkpoints fail security rules."""
    pass

class WorkerExecutionVerifier:
    @staticmethod
    def verify_fold_set_completeness(inner_fold_receipts: list, expected_k: int = 3):
        if len(inner_fold_receipts) != expected_k:
            raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Fold receipts count {len(inner_fold_receipts)} != expected {expected_k}")
        
        seen_indices = set()
        for r in inner_fold_receipts:
            idx = r.get("fold_index")
            if idx is None or idx in seen_indices:
                raise WorkerExecutionError("DUPLICATE_FOLD_RECEIPT_REJECTED", f"Duplicate or missing fold index: {idx}")
            seen_indices.add(idx)

        expected_indices = set(range(expected_k))
        if seen_indices != expected_indices:
            raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Fold indices {seen_indices} != expected {expected_indices}")
        return True

    @staticmethod
    def verify_checkpoint_digest(checkpoint_bytes: bytes, declared_digest: str):
        actual = hashlib.sha256(checkpoint_bytes).hexdigest()
        if actual != declared_digest:
            raise WorkerExecutionError("CHECKPOINT_DIGEST_MISMATCH", f"Checkpoint digest {actual} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_metric_audit(worker_reported_metric: float, audit_computed_metric: float, tolerance: float = 1e-6):
        if math.isnan(worker_reported_metric) or math.isinf(worker_reported_metric) or \
           math.isnan(audit_computed_metric) or math.isinf(audit_computed_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", "Non-finite metric values prohibited in audit.")

        diff = abs(worker_reported_metric - audit_computed_metric)
        if diff > tolerance:
            raise WorkerExecutionError("METRIC_RECALCULATION_DISCREPANCY", f"Metric discrepancy {diff} > tolerance {tolerance}")
        return True

    @staticmethod
    def verify_supervisor_task_token(receipt: dict, valid_tokens: set):
        token = receipt.get("supervisor_task_token")
        if not token or token not in valid_tokens:
            raise WorkerExecutionError("INVALID_SUPERVISOR_TOKEN", f"Supervisor task token {token} invalid.")
        return True

    @staticmethod
    def safe_inspect_checkpoint(checkpoint_bytes: bytes, expected_candidate_id: str = None):
        if not checkpoint_bytes:
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", "Empty checkpoint bytes.")
        
        first_byte = checkpoint_bytes[:1]
        if first_byte not in (b"{", b"["):
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Dangerous or non-JSON serialization detected (magic: {first_byte!r}).")

        try:
            text = checkpoint_bytes.decode("utf-8")
            data = json.loads(text)
        except Exception as e:
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Checkpoint JSON decode failed: {e}")

        if not isinstance(data, dict):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", "Checkpoint root must be a JSON object.")

        required_keys = {"candidate_id", "alpha", "coef", "intercept"}
        if not required_keys.issubset(data.keys()):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Missing required keys: {required_keys - set(data.keys())}")

        coef = data["coef"]
        if not isinstance(coef, list):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'coef' must be a numeric vector, got {type(coef).__name__}.")
        for idx, val in enumerate(coef):
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'coef[{idx}]' must be numeric.")
            if math.isnan(val) or math.isinf(val):
                raise WorkerExecutionError("NON_FINITE_CHECKPOINT_PARAMETER", f"Non-finite value in coef[{idx}]: {val}")

        intercept = data["intercept"]
        if not isinstance(intercept, (int, float)) or isinstance(intercept, bool):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'intercept' must be numeric, got {type(intercept).__name__}.")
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
RUN_CONTRACT_VERSION = "vixana-run-contract/v1"


class CommittedRunContract:
    """Versioned, independently authenticated pre-execution run contract binding:
    - run_id
    - dataset_id, learner_id, preprocessing_recipe_id
    - metric_name
    - metric_direction ("MAXIMIZE" or "MINIMIZE")
    - candidate_grid: list of exactly 32 candidate entries {"candidate_id": ..., "configuration_sha256": ...}
    - trusted_worker_pubkeys: set of authorized Ed25519 worker public keys (hex)
    - expected_population_size: 32
    - minimum_success_threshold: 16
    - authority_pubkey_hex: optional authorized run authority public key
    - signature_hex: optional Ed25519 signature by authority
    """
    def __init__(self, contract_dict: dict):
        if not isinstance(contract_dict, dict):
            raise PopulationRankingError("INVALID_RUN_CONTRACT_SCHEMA", "Run contract must be a valid dictionary.")

        ver = contract_dict.get("version")
        if ver != RUN_CONTRACT_VERSION:
            raise PopulationRankingError("UNSUPPORTED_RUN_CONTRACT_VERSION", f"Contract version {ver} != expected {RUN_CONTRACT_VERSION}")

        self.run_id = contract_dict.get("run_id")
        if not self.run_id or not isinstance(self.run_id, str):
            raise PopulationRankingError("INVALID_RUN_CONTRACT_SCHEMA", "Missing or invalid contract run_id.")

        self.dataset_id = str(contract_dict.get("dataset_id", "synth_study"))
        self.learner_id = str(contract_dict.get("learner_id", "DeterministicMockLearner"))
        self.preprocessing_recipe_id = str(contract_dict.get("preprocessing_recipe_id", "recipe_std"))
        self.metric_name = str(contract_dict.get("metric_name", "validation_score"))

        direction = contract_dict.get("metric_direction")
        if direction not in ("MAXIMIZE", "MINIMIZE"):
            raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {direction!r}")
        self.metric_direction = direction

        self.expected_population_size = contract_dict.get("expected_population_size", 32)
        if self.expected_population_size != 32:
            raise PopulationRankingError("INVALID_RUN_CONTRACT_GRID", f"Expected population size must be 32, got {self.expected_population_size}")

        self.minimum_success_threshold = contract_dict.get("minimum_success_threshold", 16)
        if self.minimum_success_threshold != 16:
            raise PopulationRankingError("INVALID_RUN_CONTRACT_GRID", f"Minimum success threshold for 32 candidates must be 16, got {self.minimum_success_threshold}")

        grid = contract_dict.get("candidate_grid")
        if not isinstance(grid, list) or len(grid) != 32:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Committed candidate grid must contain exactly 32 entries, got {len(grid) if isinstance(grid, list) else 0}")

        seen_cids = set()
        seen_cfgs = set()
        for entry in grid:
            cid = entry.get("candidate_id")
            cfg = entry.get("configuration_sha256")
            if not cid or cid in seen_cids or not cfg or cfg in seen_cfgs:
                raise PopulationRankingError("DUPLICATE_CANDIDATE_IDENTITY", f"Duplicate or malformed candidate in grid: {cid} / {cfg}")
            seen_cids.add(cid)
            seen_cfgs.add(cfg)

        self.candidate_grid = grid
        self.committed_ids = seen_cids
        self.committed_cfgs = {entry["candidate_id"]: entry["configuration_sha256"] for entry in grid}

        workers = contract_dict.get("trusted_worker_pubkeys")
        if not workers or not isinstance(workers, (set, list, frozenset)):
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Contract trusted_worker_pubkeys must be non-empty set/list.")
        self.trusted_worker_pubkeys = set(workers)
        self.raw_dict = dict(contract_dict)


def make_committed_run_contract(
    run_id: str,
    candidate_grid: list,
    trusted_worker_pubkeys: set,
    dataset_id: str = "synth_study",
    learner_id: str = "DeterministicMockLearner",
    recipe_id: str = "recipe_std",
    metric_name: str = "validation_score",
    metric_direction: str = "MAXIMIZE",
    authority_priv: ed25519.Ed25519PrivateKey = None,
    expected_population_size: int = 32,
    minimum_success_threshold: int = 16
) -> dict:
    if metric_direction not in ("MAXIMIZE", "MINIMIZE"):
        raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {metric_direction!r}")
    contract_payload = {
        "version": RUN_CONTRACT_VERSION,
        "run_id": run_id,
        "dataset_id": dataset_id,
        "learner_id": learner_id,
        "preprocessing_recipe_id": recipe_id,
        "metric_name": metric_name,
        "metric_direction": metric_direction,
        "expected_population_size": expected_population_size,
        "minimum_success_threshold": minimum_success_threshold,
        "candidate_grid": candidate_grid,
        "trusted_worker_pubkeys": sorted(list(trusted_worker_pubkeys))
    }
    if authority_priv is not None:
        body_bytes = canonical_json(contract_payload)
        sig = authority_priv.sign(body_bytes).hex()
        contract_payload["authority_pubkey_hex"] = authority_priv.public_key().public_bytes_raw().hex()
        contract_payload["signature_hex"] = sig
    return contract_payload


def compute_canonical_receipt_digest(candidate: dict) -> str:
    body = PopulationRankingVerifier.build_canonical_receipt_body(candidate)
    return hashlib.sha256(canonical_json(body)).hexdigest()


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
    def verify_minimum_success_gate(candidates: list, population_size: int = 32, min_successful: int = None):
        min_succ = min_successful if min_successful is not None else population_size // 2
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
        run_contract: dict = None,
        trusted_worker_pubkeys: set = None,
        active_run_id: str = None,
        metric_direction: str = None,
        expected_population_size: int = None
    ):
        if run_contract is not None:
            contract_obj = CommittedRunContract(run_contract)
            active_run = contract_obj.run_id
            trusted_keys = contract_obj.trusted_worker_pubkeys
            contract_dir = contract_obj.metric_direction
            exp_size = contract_obj.expected_population_size
            min_succ = contract_obj.minimum_success_threshold

            if metric_direction is not None:
                if metric_direction not in ("MAXIMIZE", "MINIMIZE"):
                    raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {metric_direction!r}")
                if metric_direction != contract_dir:
                    raise PopulationRankingError("METRIC_DIRECTION_MUTATION_PROHIBITED", f"Caller cannot mutate committed metric_direction '{contract_dir}' to '{metric_direction}'.")
            else:
                metric_direction = contract_dir

            if expected_population_size is not None:
                if expected_population_size != exp_size:
                    raise PopulationRankingError("POPULATION_SIZE_OVERRIDE_PROHIBITED", f"Caller cannot override committed population size {exp_size} with {expected_population_size}.")
            else:
                expected_population_size = exp_size

            # Verify every candidate is in committed grid
            for c in candidates:
                cid = c.get("candidate_id")
                cfg = c.get("configuration_sha256")
                if cid not in contract_obj.committed_ids or contract_obj.committed_cfgs.get(cid) != cfg:
                    raise PopulationRankingError("UNREGISTERED_CANDIDATE_GRID_REJECTED", f"Candidate {cid} / {cfg} is not in committed run contract grid.")
        else:
            if trusted_worker_pubkeys is None or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
                raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty. Ranking fails closed.")
            
            if active_run_id is None or not isinstance(active_run_id, str):
                raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Ranking fails closed.")

            if metric_direction is None:
                metric_direction = "MAXIMIZE"
            elif metric_direction not in ("MAXIMIZE", "MINIMIZE"):
                raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {metric_direction!r}")

            active_run = active_run_id
            trusted_keys = trusted_worker_pubkeys
            min_succ = (expected_population_size // 2) if expected_population_size else 16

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
            PopulationRankingVerifier.authenticate_candidate(c, trusted_keys, active_run)

        pop_size = expected_population_size if expected_population_size is not None else len(candidates)
        PopulationRankingVerifier.verify_minimum_success_gate(candidates, pop_size, min_successful=min_succ)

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
        target_receipt: dict,
        population: list = None,
        run_contract: dict = None,
        ranked_population: list = None,
        trusted_worker_pubkeys: set = None,
        active_run_id: str = None,
        population_size: int = None,
        metric_direction: str = None,
        **kwargs
    ):
        if "rank" in kwargs or isinstance(population, int) or isinstance(ranked_population, int):
            raise PopulationRankingError("CALLER_ASSERTED_RANK_PROHIBITED", "Caller-asserted rank prohibited; candidate rank must be authenticated against verified population.")

        if run_contract is None:
            raise PopulationRankingError("MISSING_AUTHENTICATED_RUN_CONTRACT", "Mandatory pre-execution run contract missing. Admission fails closed.")

        contract_obj = CommittedRunContract(run_contract)

        if metric_direction is not None:
            if metric_direction not in ("MAXIMIZE", "MINIMIZE"):
                raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Unrecognized metric direction {metric_direction!r}.")
            if metric_direction != contract_obj.metric_direction:
                raise PopulationRankingError("METRIC_DIRECTION_MUTATION_PROHIBITED", f"Caller-supplied metric_direction='{metric_direction}' cannot override committed '{contract_obj.metric_direction}'.")

        if population_size is not None:
            if population_size != contract_obj.expected_population_size:
                raise PopulationRankingError("POPULATION_SIZE_OVERRIDE_PROHIBITED", f"Caller-supplied population_size={population_size} cannot override committed {contract_obj.expected_population_size}-candidate grid.")

        pool = population if population is not None else ranked_population
        if not isinstance(pool, list):
            raise PopulationRankingError("UNVERIFIED_POPULATION_RANKING", "Candidate population must be a list of candidate receipts.")

        if len(pool) != contract_obj.expected_population_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Population size {len(pool)} != expected {contract_obj.expected_population_size}")

        if target_receipt.get("status") != "SUCCESS":
            raise PopulationRankingError("NON_SUCCESS_ADMISSION_REJECTED", f"Candidate status {target_receipt.get('status')} != SUCCESS")

        # Authenticate target receipt against contract
        PopulationRankingVerifier.authenticate_candidate(target_receipt, contract_obj.trusted_worker_pubkeys, contract_obj.run_id)

        # Target candidate must be registered in committed grid
        t_cid = target_receipt.get("candidate_id")
        t_cfg = target_receipt.get("configuration_sha256")
        if t_cid not in contract_obj.committed_ids or contract_obj.committed_cfgs.get(t_cid) != t_cfg:
            raise PopulationRankingError("UNREGISTERED_CANDIDATE_GRID_REJECTED", f"Target candidate {t_cid} / {t_cfg} is not registered in committed run contract grid.")

        # Find matching entry in pool and verify exact receipt digest
        matching_pool_entries = [c for c in pool if c.get("candidate_id") == t_cid]
        if not matching_pool_entries:
            raise PopulationRankingError("UNVERIFIED_CANDIDATE_MEMBERSHIP", f"Target candidate {t_cid} not found in candidate population.")

        pool_entry = matching_pool_entries[0]
        t_digest = compute_canonical_receipt_digest(target_receipt)
        p_digest = compute_canonical_receipt_digest(pool_entry)
        if t_digest != p_digest:
            raise PopulationRankingError("CONTRADICTORY_CANDIDATE_RECEIPTS", f"Target receipt digest {t_digest} contradicts population entry digest {p_digest} for candidate {t_cid}.")

        # Authoritatively canonicalize and rank population under contract
        authoritative_ranked = PopulationRankingVerifier.canonicalize_and_rank_population(pool, run_contract=run_contract)
        auth_ids = [c["candidate_id"] for c in authoritative_ranked]

        # If caller passed ranked_population, ensure caller did not tamper with order
        if ranked_population is not None:
            caller_ids = [c.get("candidate_id") for c in ranked_population]
            if caller_ids != auth_ids:
                raise PopulationRankingError("RANK_BELOW_MEDIAN_VIOLATION", "Caller-provided ranking order diverges from authoritative deterministic ranking.")

        true_rank = auth_ids.index(t_cid) + 1
        max_admissible_rank = contract_obj.expected_population_size // 2 # 16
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
            hashlib.sha256(b"\x00" + (item if isinstance(item, bytes) else canonical_json(item))).digest()
            for item in leaf_data_items
        ]
        
        while len(current_level) > 1:
            next_level = []
            for i in range(0, len(current_level), 2):
                if i + 1 < len(current_level):
                    h = hashlib.sha256(b"\x01" + current_level[i] + current_level[i+1]).digest()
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
        expected_sequence_number: int = None,
        committed_head_root: str = None
    ):
        if trusted_authority_pubkeys is None or not isinstance(trusted_authority_pubkeys, (set, frozenset)) or len(trusted_authority_pubkeys) == 0:
            raise CryptographicLedgerError("MISSING_TRUSTED_AUTHORITY_KEYS", "Mandatory trusted_authority_pubkeys registry missing or empty. Verification fails closed.")

        if active_run_id is None or not isinstance(active_run_id, str) or len(active_run_id.strip()) == 0:
            raise CryptographicLedgerError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Verification fails closed.")

        if min_sequence_number is None or not isinstance(min_sequence_number, int) or min_sequence_number < 0:
            raise CryptographicLedgerError("MISSING_MONOTONIC_SEQUENCE_ANCHOR", "Mandatory monotonic sequence state (min_sequence_number) missing or negative. Verification fails closed.")

        if isinstance(signed_head_envelope, str):
            raise CryptographicLedgerError("UNSIGNED_LEDGER_ROOT_REJECTED", "Unsigned matching ledger roots are strictly prohibited.")

        if not isinstance(signed_head_envelope, dict):
            raise CryptographicLedgerError("MALFORMED_LEDGER_HEAD_ENVELOPE", "Ledger head envelope must be a dictionary.")

        root = signed_head_envelope.get("merkle_root_sha256")
        if not root or root != expected_head_root:
            raise CryptographicLedgerError("MERKLE_ROOT_ROLLBACK_BLOCKED", f"Substituted root {root} != expected head root {expected_head_root}")

        if committed_head_root is not None and root != committed_head_root:
            raise CryptographicLedgerError("COMMITTED_HEAD_MISMATCH", f"Ledger head root {root} != committed head root {committed_head_root}")
        
        auth_pub_hex = signed_head_envelope.get("authority_pubkey_hex")
        if not auth_pub_hex or auth_pub_hex not in trusted_authority_pubkeys:
            raise CryptographicLedgerError("UNAUTHORIZED_CUSTODY_AUTHORITY", f"Ledger signing authority {auth_pub_hex} not in trusted set.")
        
        sig_hex = signed_head_envelope.get("signature_hex")
        if not sig_hex:
            raise CryptographicLedgerError("UNSIGNED_LEDGER_ROOT_REJECTED", "Ledger head envelope is unsigned or missing signature_hex.")
        
        run_id = signed_head_envelope.get("run_id")
        if not run_id:
            raise CryptographicLedgerError("MISSING_RUN_ID", "Ledger head envelope missing required run_id.")

        if run_id != active_run_id:
            raise CryptographicLedgerError("RUN_ID_MISMATCH_REPLAY", f"Ledger head run_id {run_id} != active run {active_run_id}")

        seq = signed_head_envelope.get("sequence_number")
        if seq is None or not isinstance(seq, int) or seq < 0:
            raise CryptographicLedgerError("INVALID_LEDGER_SEQUENCE", "Ledger sequence_number missing or invalid.")

        if seq < min_sequence_number:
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
    def __init__(self, alpha: float = 1.0, candidate_id: str = "mock_cand"):
        self.alpha = float(alpha)
        self.candidate_id = candidate_id
        self.fitted_ = False
        self.coef_ = None
        self.intercept_ = None

    def fit(self, X_train, y_train, train_idx=None):
        assert len(X_train) > 0 and len(y_train) > 0
        self.fitted_ = True
        param_hash = hashlib.sha256(f"{self.candidate_id}:{self.alpha}".encode()).digest()
        self.coef_ = [round((b - 128) / 128.0, 6) for b in param_hash[:2]]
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

# Replace Section 2 in content
sec2_start_marker = "# SECTION 2: VERIFICATION HARNESS MODULES & FIDELITY CLOSURE HELPERS"
sec3_start_marker = "# SECTION 3: DETERMINISTIC IN-MEMORY FIXTURE BUILDERS"
pos_s2 = content.find(sec2_start_marker)
pos_s3 = content.find(sec3_start_marker)
assert pos_s2 != -1 and pos_s3 != -1, "Could not find Section 2 or Section 3 markers"

# Keep the line before sec2_start_marker
line_before = content[:pos_s2].rstrip("\n") + "\n"
content = line_before + new_section2_code + "\n\n" + content[pos_s3:]

# 5. Update test_2_48 to add the static validation rule prohibiting assertions inside pytest.raises
t248_orig = """    for fn in expected_callables:
        assert fn in ns and callable(ns[fn]), f"Missing core callable: {fn}" """

t248_new = """    for fn in expected_callables:
        assert fn in ns and callable(ns[fn]), f"Missing core callable: {fn}"

    # Static validation rule prohibiting assert / assert_exact_error_code inside pytest.raises blocks
    mod_text = Path(__file__).read_text(encoding="utf-8")
    mod_tree = ast.parse(mod_text)
    nested_assertions = []
    for node in ast.walk(mod_tree):
        if isinstance(node, ast.With):
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and "raises" in getattr(call.func, "attr", getattr(call.func, "id", "")):
                    for stmt in node.body:
                        if (isinstance(stmt, ast.Expr) and "assert" in getattr(stmt.value.func, "id", "")) or isinstance(stmt, ast.Assert):
                            nested_assertions.append(stmt.lineno)
    assert not nested_assertions, f"Static validation failure: Found unreachable assertions inside pytest.raises blocks at lines: {nested_assertions}" """

assert content.find("for fn in expected_callables:") != -1
content = content.replace(
    '    for fn in expected_callables:\n        assert fn in ns and callable(ns[fn]), f"Missing core callable: {fn}"',
    t248_new.strip()
)

# 6. Update Suite 4, Suite 5, and Control 1, Control 3
new_suite4_5_controls = r'''# ==============================================================================
# SECTION 9: SUITE 4 — POPULATION COMPLETENESS & RANKING ADMISSION [7 TESTS]
# ==============================================================================

def test_4_1_silent_candidate_omission():
    """Test 4.1: Silent Candidate Omission -> CANDIDATE_POPULATION_DEFICIT / POPULATION_SIZE_OVERRIDE_PROHIBITED."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_pop_001"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_c_{i:02d}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(active_run, grid, trusted_keys, metric_direction="MAXIMIZE")

    full_pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    omitted = [c for c in full_pop if c["candidate_id"] != "c_12"]
    assert len(omitted) == 31

    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_candidate_population_completeness(omitted, expected_size=32)
    assert_exact_error_code(exc_info, "CANDIDATE_POPULATION_DEFICIT")

    # Admission with omitted candidate fails closed
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            full_pop[0], population=omitted, run_contract=contract
        )
    assert_exact_error_code(exc_info2, "CANDIDATE_POPULATION_DEFICIT")

    # Caller supplied population_size=1 cannot override committed 32-candidate grid
    with pytest.raises(PopulationRankingError) as exc_override:
        PopulationRankingVerifier.admit_training_target(
            full_pop[0], population=full_pop, run_contract=contract, population_size=1
        )
    assert_exact_error_code(exc_override, "POPULATION_SIZE_OVERRIDE_PROHIBITED")


def test_4_2_lower_half_candidate_admission_attempt():
    """Test 4.2: Lower-Half Candidate Admission Attempt -> RANK_BELOW_MEDIAN_VIOLATION / CALLER_ASSERTED_RANK_PROHIBITED / CANDIDATE_POPULATION_DEFICIT / DUPLICATE_CANDIDATE_IDENTITY / UNREGISTERED_CANDIDATE_GRID_REJECTED / CONTRADICTORY_CANDIDATE_RECEIPTS / METRIC_DIRECTION_MUTATION_PROHIBITED / UNRECOGNIZED_METRIC_DIRECTION."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_adm_test"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_c_{i:02d}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(active_run, grid, trusted_keys, metric_direction="MAXIMIZE")

    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    c20 = population[19]

    # 1. Rank below median violation (rank 20 > 16)
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c20, population=population, run_contract=contract
        )
    assert_exact_error_code(exc_info, "RANK_BELOW_MEDIAN_VIOLATION")

    # 2. Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            c20, rank=20, run_contract=contract
        )
    assert_exact_error_code(exc_info2, "CALLER_ASSERTED_RANK_PROHIBITED")

    # 3. Reordering attack (candidate 32 moved to first position in caller list)
    reordered_population = [population[-1]] + population[:-1]
    with pytest.raises(PopulationRankingError) as exc_reorder:
        PopulationRankingVerifier.admit_training_target(
            population[-1], ranked_population=reordered_population, run_contract=contract
        )
    assert_exact_error_code(exc_reorder, "RANK_BELOW_MEDIAN_VIOLATION")

    # 4. Truncated / single candidate passed when declared size is 32
    with pytest.raises(PopulationRankingError) as exc_single:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=[population[0]], run_contract=contract
        )
    assert_exact_error_code(exc_single, "CANDIDATE_POPULATION_DEFICIT")

    # 5. Duplicate candidate identity in population
    dupe_pop = population[:31] + [population[0]]
    with pytest.raises(PopulationRankingError) as exc_dupe:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=dupe_pop, run_contract=contract
        )
    assert_exact_error_code(exc_dupe, "DUPLICATE_CANDIDATE_IDENTITY")

    # 6. Unregistered candidate in grid (valid worker signature, but not in committed grid)
    unregistered_cand = make_signed_candidate(worker_priv, "c_unregistered", active_run, metric_val=0.99)
    with pytest.raises(PopulationRankingError) as exc_unreg:
        PopulationRankingVerifier.admit_training_target(
            unregistered_cand, population=population, run_contract=contract
        )
    assert_exact_error_code(exc_unreg, "UNREGISTERED_CANDIDATE_GRID_REJECTED")

    # 7. Contradictory signed receipts (target receipt differs from population receipt for same candidate ID)
    contradictory_target = make_signed_candidate(worker_priv, "c_00", active_run, metric_val=999.0, cfg_hash=grid[0]["configuration_sha256"])
    with pytest.raises(PopulationRankingError) as exc_contra:
        PopulationRankingVerifier.admit_training_target(
            contradictory_target, population=population, run_contract=contract
        )
    assert_exact_error_code(exc_contra, "CONTRADICTORY_CANDIDATE_RECEIPTS")

    # 8. Caller-supplied metric_direction="MINIMIZE" cannot reverse run committed to "MAXIMIZE"
    with pytest.raises(PopulationRankingError) as exc_mut_dir:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=contract, metric_direction="MINIMIZE"
        )
    assert_exact_error_code(exc_mut_dir, "METRIC_DIRECTION_MUTATION_PROHIBITED")

    # 9. Unrecognized metric direction fails closed
    with pytest.raises(PopulationRankingError) as exc_bad_dir:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=contract, metric_direction="INVALID_DIR"
        )
    assert_exact_error_code(exc_bad_dir, "UNRECOGNIZED_METRIC_DIRECTION")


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

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(active_run, grid, trusted_keys, metric_direction="MAXIMIZE")

    pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    # Replace candidate 0 with TIMEOUT candidate
    c_bad = make_signed_candidate(worker_priv, "c_00", active_run, metric_val=None, status="TIMEOUT", cfg_hash=grid[0]["configuration_sha256"])
    pop[0] = c_bad
    
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c_bad, population=pop, run_contract=contract
        )
    assert_exact_error_code(exc_info, "NON_SUCCESS_ADMISSION_REJECTED")


def test_4_5_insufficient_successful_population():
    """Test 4.5: Insufficient Successful Population -> INSUFFICIENT_SUCCESSFUL_POPULATION."""
    # Minimum success threshold is 16 for 32 candidates. 15 successes must be rejected.
    candidates_15 = [{"status": "SUCCESS"} for _ in range(15)] + [{"status": "FAILED"} for _ in range(17)]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_minimum_success_gate(candidates_15, population_size=32)
    assert_exact_error_code(exc_info, "INSUFFICIENT_SUCCESSFUL_POPULATION")

    # 16 successes meets threshold
    candidates_16 = [{"status": "SUCCESS"} for _ in range(16)] + [{"status": "FAILED"} for _ in range(16)]
    assert PopulationRankingVerifier.verify_minimum_success_gate(candidates_16, population_size=32)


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
    """Test 4.7: Non-Finite Metric Serialization Attempt -> NON_FINITE_JSON_REJECTED / MISSING_TRUSTED_WORKER_KEYS / CALLER_ASSERTED_RANK_PROHIBITED / MISSING_AUTHENTICATED_RUN_CONTRACT / UNAUTHENTICATED_CANDIDATE_REJECTED / RUN_ID_MISMATCH_REPLAY."""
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

    # Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info4:
        PopulationRankingVerifier.admit_training_target(forge, rank=1, population_size=32)
    assert_exact_error_code(exc_info4, "CALLER_ASSERTED_RANK_PROHIBITED")

    # Admission without run contract fails closed
    with pytest.raises(PopulationRankingError) as exc_no_contract:
        PopulationRankingVerifier.admit_training_target(forge, population=[forge]*32)
    assert_exact_error_code(exc_no_contract, "MISSING_AUTHENTICATED_RUN_CONTRACT")

    # Unauthenticated candidate with bad signature
    unauth_cand = {
        "candidate_id": "c1", "status": "SUCCESS", "metric_value": 0.8,
        "configuration_sha256": "1111", "worker_pubkey_hex": worker_pub_hex,
        "worker_signature_hex": "00"*64, "run_id": active_run
    }
    with pytest.raises(PopulationRankingError) as exc_info5:
        PopulationRankingVerifier.canonicalize_and_rank_population([unauth_cand], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info5, "UNAUTHENTICATED_CANDIDATE_REJECTED")

    # Cross-run replay across runs (receipt signed for run_A tested against run_B)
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


# ==============================================================================
# SECTION 10: SUITE 5 — CRYPTOGRAPHIC LEDGER, WORM STORAGE & REPLAY [4 TESTS]
# ==============================================================================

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
    """Test 5.4: Rolled-Back / Substituted Merkle Root -> MERKLE_ROOT_ROLLBACK_BLOCKED / MISSING_TRUSTED_AUTHORITY_KEYS / MISSING_ACTIVE_RUN_ID / MISSING_MONOTONIC_SEQUENCE_ANCHOR / UNSIGNED_LEDGER_ROOT_REJECTED / RUN_ID_MISMATCH_REPLAY / SEQUENCE_ROLLBACK_BLOCKED / COMMITTED_HEAD_MISMATCH."""
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub = ca_priv.public_key()
    ca_pub_hex = ca_pub.public_bytes_raw().hex()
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

    # 2. Wrong run_id on ledger head rejected (Science Section 3)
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

    # 3. Monotonic sequence rollback rejected (Science Section 3)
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
        CryptographicLedgerVerifier.verify_merkle_root_custody(fake_head, "a"*64, trusted_authority_pubkeys=set(), active_run_id=active_run, min_sequence_number=1)
    assert_exact_error_code(exc_info2, "MISSING_TRUSTED_AUTHORITY_KEYS")

    # 5. Missing active run ID fails closed
    with pytest.raises(CryptographicLedgerError) as exc_no_run:
        CryptographicLedgerVerifier.verify_merkle_root_custody(old_envelope, old_root, trusted_authority_pubkeys=trusted_authorities, active_run_id=None, min_sequence_number=1)
    assert_exact_error_code(exc_no_run, "MISSING_ACTIVE_RUN_ID")

    # 6. Missing monotonic sequence anchor fails closed
    with pytest.raises(CryptographicLedgerError) as exc_no_seq:
        CryptographicLedgerVerifier.verify_merkle_root_custody(old_envelope, old_root, trusted_authority_pubkeys=trusted_authorities, active_run_id=active_run, min_sequence_number=None)
    assert_exact_error_code(exc_no_seq, "MISSING_MONOTONIC_SEQUENCE_ANCHOR")

    # 7. Unsigned matching root rejected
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
            active_run_id=active_run,
            min_sequence_number=1
        )
    assert_exact_error_code(exc_info3, "UNSIGNED_LEDGER_ROOT_REJECTED")

    # 8. Raw string check rejected
    with pytest.raises(CryptographicLedgerError) as exc_info4:
        CryptographicLedgerVerifier.verify_merkle_root_custody(current_root, current_root, trusted_authority_pubkeys=trusted_authorities, active_run_id=active_run, min_sequence_number=1)
    assert_exact_error_code(exc_info4, "UNSIGNED_LEDGER_ROOT_REJECTED")

    # 9. Mismatched committed head root rejected
    with pytest.raises(CryptographicLedgerError) as exc_commit:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run,
            min_sequence_number=1,
            committed_head_root="different_committed_root_hash"
        )
    assert_exact_error_code(exc_commit, "COMMITTED_HEAD_MISMATCH")


# ==============================================================================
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
    
    # Pre-execution committed candidate grid
    grid = []
    for i in range(32):
        candidate_id = f"c_{i:02d}"
        alpha = 10.0 ** (-4 + (8 * i / 31.0))
        cfg_hash = hashlib.sha256(f"mock_learner_alpha_{alpha}".encode("utf-8")).hexdigest()
        grid.append({"candidate_id": candidate_id, "configuration_sha256": cfg_hash})

    run_contract = make_committed_run_contract(
        active_run_id, grid, trusted_worker_keys, authority_priv=ca_priv, metric_direction="MAXIMIZE"
    )

    candidates = []
    receipts = []
    
    for i in range(32):
        candidate_id = grid[i]["candidate_id"]
        cfg_hash = grid[i]["configuration_sha256"]
        alpha = 10.0 ** (-4 + (8 * i / 31.0))
        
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
                "supervisor_task_token": "valid_token_001",
                "run_id": active_run_id
            }
            receipts.append(receipt)
            inner_fold_receipts.append(receipt)
            
        assert WorkerExecutionVerifier.verify_fold_set_completeness(inner_fold_receipts, expected_k=3)
        
        mean_score = round(float(np.mean(fold_scores)), 6)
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
        min_sequence_number=len(receipts),
        expected_sequence_number=len(receipts),
        committed_head_root=merkle_root
    )
    
    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates, run_contract=run_contract
    )
    assert len(ranked) == 32
    
    certified = []
    for c in ranked[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            target_receipt=c, population=candidates, run_contract=run_contract
        )
        certified.append(c["candidate_id"])
    assert len(certified) == 16
    assert all(ranked[i]["metric_value"] >= ranked[i+1]["metric_value"] for i in range(15))


'''

new_control_3 = r'''def test_control_3_deterministic_tie_breaking_verification():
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

# Replace Suite 4 through Control 1 and Control 3 in content
p_s9 = content.find("# SECTION 9: SUITE 4 — POPULATION COMPLETENESS & RANKING ADMISSION")
p_c2 = content.find("def test_control_2_compliant_multiline_quoting():")
p_c3 = content.find("def test_control_3_deterministic_tie_breaking_verification():")
p_c4 = content.find("def test_control_4_compliant_detached_envelope_custody_verification():")
assert p_s9 != -1 and p_c2 != -1 and p_c3 != -1 and p_c4 != -1

content = (
    content[:p_s9] +
    new_suite4_5_controls +
    content[p_c2:p_c3] +
    new_control_3 +
    content[p_c4:]
)

# Verify Section 1 code hash after all modifications
p1_final = content.find(code_start_marker)
p2_final = content.find(code_end_marker) + len(code_end_marker)
sec1_hash_final = hashlib.sha256(content[p1_final:p2_final].encode("utf-8")).hexdigest()
assert sec1_hash_final == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df", f"Section 1 hash mismatch: {sec1_hash_final}"
print("[*] Section 1 verifier hash strictly preserved:", sec1_hash_final)

target_file.write_text(content, encoding="utf-8")
print(f"[SUCCESS] Successfully updated {target_file}")
