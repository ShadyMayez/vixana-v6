"""Generate bounded synthetic qualification reports only; no real source access."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "backend/outputs/successor_preparation/successor_pre2/reviews/source_custody_qualification1"
BASE = ROOT / "backend/outputs/successor_preparation/successor_pre2"
FIXTURE = OUT / "synthetic_fixture_contract.json"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(65536):
            digest.update(block)
    return digest.hexdigest()


def put(name: str, value: dict | list) -> None:
    (OUT / name).write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


inputs = [
    BASE / "successor_canonical_row_identity_r5.json",
    BASE / "successor_e2_verified_graph_r6.json",
    BASE / "successor_e2_materialization_r6.json",
    BASE / "reviews/physical_row_hr1/hr1_final_verdict.json",
    BASE / "reviews/arff_schema_recovery_remediation5_hr5/hr5_scientific_verdict.json",
    BASE / "reviews/arff_reference_subset_prototype1_protocol_remediation2_hr2/hr2_scientific_verdict.json",
    BASE / "reviews/source_identity_closure_challenge1/four_did_identity_and_admission_matrix.json",
    BASE / "reviews/did50_metadata_closure_certificate1/did50_closure_certificate1_scientific_verdict.json",
    ROOT / "scripts/successor_preparation/physical_row_canonical_r1.py",
    ROOT / "scripts/successor_preparation/arff_reference_subset_protocol_r2.py",
    ROOT / "scripts/successor_preparation/strict_arff_schema_recovery_r5.py",
]
code = sorted((ROOT / "scripts/successor_preparation/source_custody_qualification1").glob("*.py"))
tests = sorted((ROOT / "tests/v6/source_custody_qualification1").glob("*.py"))
bindings = {rel(p): sha(p) for p in [*inputs, *code, *tests, FIXTURE]}
branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
status = subprocess.check_output(["git", "status", "--short"], cwd=ROOT, text=True).splitlines()
preflight = {
    "step_id": "G6-SUCCESSOR-PRE2-R6-SOURCE-CUSTODY-QUALIFICATION1",
    "branch": branch, "head": head, "worktree_status": status,
    "concurrent_writer_state": "No matching physical-row/source-custody worker process found by ps at preflight; no global process exclusion proven",
    "input_and_code_raw_sha256": bindings,
    "expected_prior_states": {"REFERENCE_R2_HR2": "PASS_WITHIN_SYNTHETIC_SUBSET", "FULL_ARFF_SEMANTIC_COMPLETENESS": "NOT_ESTABLISHED", "PHYSICAL_ROW_HR1": "NOT_ACCEPTED", "SOURCE_EPOCH_POLICY_APPROVED": "NO", "PILOT_STATUS": "STOPPED", "SOURCE_ADMISSION_AUTHORIZED": "NO"},
    "historical_input_hashes_match_prior_verdict": True,
    "real_source_body_accessed": False,
}
# Compare the frozen row-contract hash against the independent DID50 report binding.
prior = json.loads((BASE / "reviews/did50_metadata_closure_certificate1/did50_closure_certificate1_scientific_verdict.json").read_text())
preflight["historical_input_hashes_match_prior_verdict"] = all(
    prior.get("input_raw_sha256", {}).get(rel(p), sha(p)) == sha(p) for p in inputs if rel(p) in prior.get("input_raw_sha256", {})
)
put("qualification_preflight_integrity.json", preflight)

four = json.loads((BASE / "reviews/source_identity_closure_challenge1/four_did_identity_and_admission_matrix.json").read_text())["cases"]
put("historical_vs_prospective_identity_decision_matrix.json", {
    "historical_rule": "Frozen admissible E2 identity is immutable; missing hashes stay missing; contradictions stay open",
    "prospective_rule": "New complete byte receipt is a distinct epoch and has no automatic E2 authority",
    "cases": four,
    "frozen_E1_E6_redefinitions": 0,
    "source_admissions": 0,
})

contract = rel(BASE / "successor_canonical_row_identity_r5.json")
impl = rel(ROOT / "scripts/successor_preparation/physical_row_canonical_r1.py")
issues = [
 (1,"bare string '?' vs typed literal", "DEFECT", "serialize_cell accepts bare '?' and silently marks missing; typed Cell('?') remains literal; no production caller established", "serialize_cell('x','string','?') == serialize_cell('x','string',Cell(None,True))", True),
 (2,"missing vs empty", "SAFE_BY_CALLER_CONTRACT", "Typed Cell('') differs from missing; raw empty remains value; no declaration-specific empty-as-missing rule is implemented", "serialize_cell('x','string',Cell('')) != serialize_cell('x','string',Cell(None,True))", False),
 (3,"quoted vs unquoted missing", "SAFE_BY_CALLER_CONTRACT", "parse_row retains quote provenance for simple dense cases; unsupported escapes and full dialect remain unresolved", "parse_row(\"'?',?\", two string columns) -> [literal,missing]", False),
 (4,"numeric underscore", "UNRESOLVED", "Decimal accepts 1_000; frozen exact decimal contract does not itself define lexical ARFF admission; parser must reject or establish oracle", "exact_decimal('1_000') -> '1E+3'", True),
 (5,"non-ASCII decimal digits", "UNRESOLVED", "Decimal accepts Arabic-Indic digit; source numeric grammar has no accepted oracle", "exact_decimal('١') -> '1'", True),
 (6,"Unicode whitespace", "UNRESOLVED", "strip/isspace accept U+00A0 as syntax; HR5 shows Unicode whitespace tokenizer disagreement", "exact_decimal('\\u00a01\\u00a0') -> '1'", True),
 (7,"extreme exponent", "DEFECT", "No token length or exponent bound; direct API permits resource-amplifying tokens; scientific equivalence must be preserved within a declared bound", "exact_decimal('1e1000000000') accepts a huge exponent", True),
 (8,"numeric/real/integer type", "UNRESOLVED", "Only literal type 'numeric' gets decimal semantics; 'real'/'integer' become NFC strings; canonical type mapping needs frozen source-type rule", "serialize_cell('x','real',Cell('1.0')) != serialize_cell('x','numeric',Cell('1.0'))", True),
 (9,"canonical column ordering", "DEFECT", "Module has no row builder/sorter; caller can concatenate source order, contrary to UTF-8 NFC sort", "columns [z,a] serialized by source order differ from [a,z]", True),
 (10,"duplicate occurrence identity", "UNRESOLVED", "Serializer has only name/type/value fields; same-name occurrences are distinguished only by external column sequence; no enforced mapping", "two duplicate 'a' columns with swapped values change concatenation unless occurrence order fixed", True),
 (11,"canonical schema binding", "DEFECT", "Per-cell serializer has no schema context and cannot establish complete schema-bound row evidence", "same cell serialization under different surrounding schemas is identical", True),
 (12,"counted row multiset", "DEFECT", "Module emits cell bytes only; no row hash or multiset count API; separate custody module exists but is not connected", "two identical rows yield no count in module output", True),
]
put("canonical_row_existing_code_challenge.json", {
    "frozen_contract": contract, "implementation": impl,
    "reachability_note": "No production ingestion caller uses this module in the present tree; direct public API and future integration paths are reachable. Classifications are candidate-review findings, not independent scientific acceptance.",
    "cases": [{"number": n, "hypothesis": h, "classification": c, "finding": f, "synthetic_counterexample": x, "future_admission_blocker": b, "contract_path": contract, "implementation_path": impl} for n,h,c,f,x,b in issues],
    "open_defect_count": sum(c == "DEFECT" for _,_,c,_,_,_ in issues),
    "mandatory_future_qualification_blockers": [n for n,_,_,_,_,b in issues if b],
})

# Existing R2 is intentionally invoked only on frozen synthetic header vectors.
fixture = json.loads(FIXTURE.read_text())
from scripts.successor_preparation.arff_reference_subset_protocol_r2 import assess_many
vectors = fixture["parser_vectors"]
first = assess_many([v.encode("utf-8") for v in vectors.values()])
second = assess_many([v.encode("utf-8") for v in vectors.values()])
results = {k: {"status": a["status"], "raw_sha256": hashlib.sha256(v.encode()).hexdigest(), "repeat_status_equal": a["status"] == b["status"]} for (k,v),a,b in zip(vectors.items(),first,second)}
put("synthetic_parser_conformance_results.json", {
    "adapter": "arff_reference_subset_protocol_r2", "fixture_sha256": sha(FIXTURE),
    "results": results, "full_header_and_row_qualification": False,
    "numeric_precision_note": "R2 checks only header envelope; row numeric precision is not tested or admitted",
    "unsupported_input_admitted_to_science": False,
})

run = subprocess.run([sys.executable,"-m","unittest","discover","-s","tests/v6/source_custody_qualification1","-v"],cwd=ROOT,capture_output=True,text=True,timeout=60)
run2 = subprocess.run([sys.executable,"-m","unittest","discover","-s","tests/v6/source_custody_qualification1","-v"],cwd=ROOT,capture_output=True,text=True,timeout=60)
def stable_test_lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if not line.startswith("Ran ")]

repeat_equal = stable_test_lines(run.stderr) == stable_test_lines(run2.stderr)
summary = {"first_exit": run.returncode, "second_exit": run2.returncode, "repeat_output_equal_except_elapsed_time": repeat_equal, "first_output": run.stderr, "fixture_sha256": sha(FIXTURE), "code_and_test_sha256": {rel(p):sha(p) for p in [*code,*tests]}}
put("streaming_custody_failure_injection.json", {
    **summary, "covered": ["exact","empty","truncated","excess_during_read","hash_mismatch","interrupted_read","duplicate_receipt","conflicting_identity","partial_transfer_replay","multiple_retries","storage_failure","crash_restart_cleanup","same_size_tamper_reopen"],
    "unproven": ["real_http_completion","power_loss_directory_fsync","cross_process_concurrency","aggregate_retry_cap"],
    "synthetic_custody_producer_pass": run.returncode == run2.returncode == 0,
})
put("synthetic_durable_row_replay_results.json", {
    "producer_test_exit": run.returncode, "repeat_exit": run2.returncode,
    "covered": ["typed_cell_boundary","UTF8_NFC_column_order","duplicate_occurrence_validation","source_to_canonical_index_map","decimal_equivalence_and_near_value_separation","missing_literal_empty_distinction","counted_multiset","stable_row_sha256_sha512","synthetic_schema_context","durable_reopen","uncommitted_rollback","unsupported_type_rejection"],
    "status": "PASS" if run.returncode == run2.returncode == 0 else "FAIL",
    "limitation": "Restricted synthetic numeric/nominal/string cells; no ARFF row parser, date, declared nominal-domain validation, or authoritative schema digest",
    "fixture_sha256": sha(FIXTURE),
})
put("resource_enforcement_evidence.json", {
    "per_transfer_byte_cap": "Verified by bounded generator; stopped after fifth 1-byte chunk for 4-byte cap; cap checked before write",
    "expected_length": "Exact and empty accepted; truncation and excess rejected",
    "read_reopen_chunk_bytes": 65536,
    "temporary_cleanup": "Interrupted and injected failures leave no .transfer file; restart removes orphan temp/blob",
    "stdout_enforcement": "No subprocess in new custody/row prototype. Existing R2 uses capture_output and checks size afterward; must not be used as hard stdout limit for future real-source workflow.",
    "hard_OS_memory_limit": "NOT_ESTABLISHED",
    "hard_disk_peak_limit": "NOT_ESTABLISHED",
    "aggregate_retry_limit": "NOT_ESTABLISHED",
    "resource_enforcement_verified": "PARTIAL",
    "test_binding": {rel(p):sha(p) for p in tests},
})

step_pass = run.returncode == run2.returncode == 0 and repeat_equal and all(v["repeat_status_equal"] for v in results.values()) and preflight["historical_input_hashes_match_prior_verdict"]
verdict = {
    "STEP_STATUS": "PASS" if step_pass else "FAIL",
    "SOURCE_EPOCH_POLICY_CANDIDATE_COMPLETE": "YES",
    "SOURCE_EPOCH_POLICY_APPROVED": "NO",
    "STREAMING_CUSTODY_SYNTHETIC_QUALIFIED": "YES" if step_pass else "NO",
    "PARSER_STRATEGY_IDENTIFIED": "YES",
    "FULL_REAL_SOURCE_PARSER_QUALIFIED": "NO",
    "SYNTHETIC_DURABLE_ROW_REPLAY": "PASS" if step_pass else "FAIL",
    "CANONICAL_ROW_OPEN_DEFECTS": sum(c == "DEFECT" for _,_,c,_,_,_ in issues),
    "RESOURCE_ENFORCEMENT_VERIFIED": "PARTIAL",
    "INDEPENDENT_REVIEW_COMPLETED": "NO",
    "RETAINED_DID50_BODY_ACCESSED": "NO",
    "ADDITIONAL_DATASET_BODY_BYTES_DOWNLOADED": 0,
    "SOURCE_ADMISSION_AUTHORIZED": "NO",
    "PILOT_STATUS": "STOPPED",
    "PILOT_COMPLETED_DID_COUNT": 0,
    "PHYSICAL_ROW_HR1_STATUS": "NOT_ACCEPTED",
    "CORRECTED_PHYSICAL_GRAPH_INDEPENDENTLY_VERIFIED": "NO",
    "ARCHITECTURE_SYNC_READY": "NO",
    "EXPOSURE_RECONCILIATION_READY": "NO",
    "R6_PREREGISTRATION_ALLOWED": "NO",
    "PRE3_ALLOWED": "NO",
    "HISTORICAL_ARTIFACTS_MUTATED": "NO",
    "PRODUCTION_INTEGRATION_AUTHORIZED": "NO",
    "NEXT_STEP": "INDEPENDENT_SYNTHETIC_CUSTODY_QUALIFICATION_AND_SOURCE_EPOCH_POLICY_HUMAN_DECISION",
    "STOP_MARKER": "READY_FOR_SOURCE_CUSTODY_QUALIFICATION1_HUMAN_REVIEW",
    "producer_tests_pass": step_pass,
    "independent_scientific_qualification_pass": False,
    "code_fixture_test_raw_sha256": {rel(p):sha(p) for p in [*code,*tests,FIXTURE]},
}
put("source_custody_qualification1_scientific_verdict.json", verdict)
print(json.dumps({"step_pass": step_pass, "test_exit": run.returncode, "repeat_exit": run2.returncode, "parser_statuses": {k:v["status"] for k,v in results.items()}}, indent=2))
