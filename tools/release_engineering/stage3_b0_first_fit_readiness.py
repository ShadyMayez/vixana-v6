"""Stage 3 B0 scientific protocol and first-fit readiness contracts.

This module is deliberately a read-only preflight.  It binds the existing
source, loader, split, comparator, custody, and authority evidence, reports
the exact missing gates, and never imports a framework or launches a worker.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
import re
from typing import Mapping

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError


SCHEMA = "vixana.stage3.b0-first-fit-readiness/1"
FEATURE_SCHEMA = "vixana.stage3.b0-feature-metadata-evidence/1"
ROOT = Path(__file__).resolve().parents[2]
FEATURE_EVIDENCE = ROOT / "docs/benchmark/stage3_b0_feature_metadata.json"
CONTENT_EVIDENCE = ROOT / "docs/benchmark/stage3_b0_official_content_correspondence.json"
LOADER_EVIDENCE = ROOT / "docs/benchmark/stage3_b0_loader_attestation.json"
RUNTIME_QUALIFICATION_EVIDENCE = ROOT / "docs/benchmark/stage3_b0_runtime_qualification.json"
LOADER_DIGEST = "43c147b5c1211771d3c84294ec52949e5f5a78e7c28057bc8913e4859c04a825"
CONTENT_DIGEST = "58207315157aecd7a29bec4c41773180d39ec5a115cac6ab9188e437f11c0f75"
CANDIDATE_MANIFEST_DIGEST = "42f5cb7d180f1a9698427d369d9f88160cbdfc0595fa54361cf37f2baba74e23"
RUNTIME_QUALIFICATION_DIGEST = "484ecd8798ff8be6aafca6f9b4111e5442d479604c46fd56b26ad1f106da37a0"
OWNER_ENGINEERING_SMOKE_DECISION = {
    "decision": "APPROVE_OPTION_B_CORE_ONLY_ENGINEERING_SMOKE",
    "decision_source": "OWNER_DECISION_IN_CODEX_USER_MESSAGE",
    "decision_date": "2026-10-26",
    "status": "OWNER_APPROVED_SCOPE_ONLY",
    "comparator": "VIXANA_CORE",
    "fit_coordinates_per_slot": 17,
    "fit_coordinates_include": ["internal_search", "locked_refit"],
    "execution": "serial_one_attempt_no_automatic_retry_no_post_hoc_extension",
    "interpretation": "ENGINEERING_ONLY_NO_SCIENTIFIC_OR_COMPARATIVE_CLAIM",
    "root_seed": 42,
    "root_seed_status": "OWNER_SELECTED",
    "root_seed_decision_source": "OWNER_DECISION_IN_CODEX_USER_MESSAGE",
    "resource_ceiling_status": "PROPOSED_PENDING_REGISTERED_GATE6_POLICY",
    "fit_authority_granted": False,
}
TASKS = {
    168757: {"dataset_id": 31, "name": "credit-g", "metric": "roc_auc", "direction": "MAXIMIZE"},
    7593: {"dataset_id": 1596, "name": "covertype", "metric": "log_loss", "direction": "MINIMIZE"},
    362423: {"dataset_id": 43939, "name": "california_housing", "metric": "mean_absolute_error", "direction": "MINIMIZE"},
}
COMPARATORS = ("VIXANA_CORE", "VIXANA_SEMANTIC", "TUNED_RF", "AUTOGLUON", "FLAML", "H2O_AUTOML", "GAMA")
COMPARATOR_RECOMMENDATION = {
    "A": {
        "VIXANA_CORE": "source and no-fit adapter prepared; verify protected runtime capability",
        "TUNED_RF": "scoped dependency closure and mapping prepared; verify selected runtime",
        "FLAML": "scoped dependency closure and mapping prepared; verify native/runtime behavior",
        "AUTOGLUON": "scoped dependency closure and mapping prepared; verify selected build/prediction order",
    },
    "B": {
        "H2O_AUTOML": "source-only Java/native and family-level objective evidence remain unresolved",
        "GAMA": "source-only dependency closure is blocked; isolated build/runtime evidence remains unresolved",
    },
    "C": {
        "VIXANA_SEMANTIC": "active primary B0 adapter is not implemented; preserve as shadow work",
    },
}
COMPARATOR_VERSIONS = {
    "VIXANA_CORE": "V6_MAINLINE_CORE_V1", "TUNED_RF": "1.8.0",
    "FLAML": "2.7.0", "AUTOGLUON": "1.6.3", "H2O_AUTOML": "3.46.0.12",
    "GAMA": "23.0.0.post1", "VIXANA_SEMANTIC": None,
}


def _load(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError(f"evidence unreadable: {path}") from exc
    if type(value) is not dict:
        raise BenchmarkContractError(f"evidence must be an object: {path}")
    return value


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _without_digest(value: Mapping[str, object]) -> dict:
    return {key: item for key, item in value.items() if key != "digest"}


def _fail(message: str) -> None:
    raise BenchmarkContractError(message)


def verify_feature_metadata_evidence(path: Path = FEATURE_EVIDENCE) -> dict:
    """Verify the compact metadata record and its local, ignored raw bytes."""
    evidence = _load(path)
    if evidence.get("schema") != FEATURE_SCHEMA or evidence.get("digest") != canonical_digest(_without_digest(evidence)):
        _fail("feature metadata evidence digest or schema mismatch")
    if evidence.get("formal_admission_status") != "FORMAL_DATASET_ADMISSION_PENDING" or evidence.get("physical_fit_authority") != 0:
        _fail("feature metadata evidence cannot grant admission or fit authority")
    content = _load(CONTENT_EVIDENCE)
    if content.get("digest") != CONTENT_DIGEST:
        _fail("official content correspondence digest mismatch")
    expected = {entry["correspondence"]["task"]["task_id"]: entry for entry in content.get("tasks", [])}
    observed_ids = {row.get("task_id") for row in evidence.get("tasks", [])}
    if observed_ids != set(TASKS) or len(evidence.get("tasks", [])) != len(TASKS):
        _fail("feature metadata task set is incomplete or substituted")
    for row in evidence["tasks"]:
        task_id = row.get("task_id")
        if task_id not in TASKS or task_id not in expected:
            _fail("feature metadata task identity mismatch")
        task = expected[task_id]["correspondence"]["task"]
        source = expected[task_id]["source"]
        raw_path = ROOT / "artifacts/stage3_b0_feature_metadata" / f"{row['dataset_id']}-features.json"
        if (row.get("dataset_id") != task["dataset_id"] or row.get("dataset_name") != task["dataset_name"]
                or row.get("target") != task["target"] or row.get("source_sha256") != source["content_sha256"]
                or row.get("endpoint") != f"https://www.openml.org/api/v1/json/data/features/{task['dataset_id']}"
                or row.get("http_status") != 200 or not raw_path.is_file()
                or row.get("response_sha256") != _file_sha256(raw_path)
                or row.get("response_bytes") != raw_path.stat().st_size):
            _fail(f"feature metadata endpoint or source binding mismatch for task {task_id}")
        attrs = source["attributes"]
        features = row.get("features")
        if type(features) is not list or len(features) != len(attrs):
            _fail(f"feature metadata count mismatch for task {task_id}")
        target_indices = [i for i, attr in enumerate(attrs) if attr["name"] == task["target"]]
        if len(target_indices) != 1 or row.get("target_indices") != target_indices:
            _fail(f"target index mismatch for task {task_id}")
        for index, (actual, source_attr) in enumerate(zip(features, attrs, strict=True)):
            expected_type = "numeric" if source_attr["type"] in ("real", "numeric", "integer") else "nominal"
            if (actual.get("index") != index or actual.get("name") != source_attr["name"]
                    or actual.get("data_type") != expected_type
                    or actual.get("number_of_missing_values") != source["missing_counts"][index]
                    or actual.get("is_target") != (index == target_indices[0])
                    or actual.get("is_ignore") is not False or actual.get("is_row_identifier") is not False):
                _fail(f"feature identity/type/target/exclusion mismatch for task {task_id} index {index}")
            expected_domain = source_attr["nominal_domain"]
            observed_domain = actual.get("nominal_values")
            if expected_domain is None and observed_domain is not None:
                _fail(f"unexpected categorical domain for numeric feature {actual['name']}")
            if expected_domain is not None and set(observed_domain or ()) != set(expected_domain):
                _fail(f"categorical domain mismatch for feature {actual['name']}")
        if row.get("ignored_features") != [] or row.get("row_identifier_features") != []:
            _fail(f"unexpected ignore or row-id feature for task {task_id}")
    return evidence


def verify_loader_attestation_reference() -> dict:
    """Check the committed loader authority record without re-running its probe."""
    loader = _load(LOADER_EVIDENCE)
    if (loader.get("schema") != "vixana.stage3.b0-loader-attestation/1"
            or loader.get("digest") != LOADER_DIGEST
            or canonical_digest(_without_digest(loader)) != LOADER_DIGEST
            or loader.get("source_content_manifest_digest") != CONTENT_DIGEST
            or loader.get("formal_admission_status") != "FORMAL_DATASET_ADMISSION_PENDING"
            or loader.get("protected_execution_status") != "PROTECTED_EXECUTION_NOT_AUTHORIZED"
            or loader.get("physical_fit_authority") != 0
            or loader.get("scientific_execution") != "NOT_PERFORMED"):
        _fail("loader attestation reference is stale or overclaims authority")
    return loader


def verify_runtime_qualification_reference() -> dict:
    """Bind the import-only record without treating it as fit capability."""
    evidence = _load(RUNTIME_QUALIFICATION_EVIDENCE)
    if (evidence.get("schema") != "vixana.stage3.b0-runtime-qualification/1"
            or evidence.get("digest") != RUNTIME_QUALIFICATION_DIGEST
            or canonical_digest(_without_digest(evidence)) != RUNTIME_QUALIFICATION_DIGEST
            or evidence.get("qualification_status") not in {
                "BLOCKED_RUNTIME_CAPABILITY",
                "BLOCKED_RUNTIME_EVIDENCE_MISSING",
            }
            or evidence.get("evidence_classification") != "LOCKED_ADAPTER_CONSTRUCTION_AND_SYNTHETIC_SCORER_NO_FIT"
            or evidence.get("physical_fit_authority") != 0
            or evidence.get("worker_launch_allowed") is not False):
        _fail("runtime qualification reference is stale or overclaims capability")
    return evidence


def comparator_recommendation() -> dict[str, dict[str, str]]:
    return {key: dict(value) for key, value in COMPARATOR_RECOMMENDATION.items()}


def protocol_recommendation() -> dict:
    return {
        "status": "RECOMMENDATION_UNAPPROVED",
        "tasks": [
            {"task_id": 168757, "metric": "roc_auc", "direction": "MAXIMIZE", "positive_class": "bad", "class_order": ["good", "bad"], "reason": "adverse credit outcome is the positive event; source class order remains good,bad and bad probability is column 1"},
            {"task_id": 7593, "metric": "log_loss", "direction": "MINIMIZE", "class_order": ["1", "2", "3", "4", "5", "6", "7"], "reason": "multiclass log loss uses all seven probabilities in source order"},
            {"task_id": 362423, "metric": "mean_absolute_error", "direction": "MINIMIZE", "reason": "continuous target scored on held-out predictions"},
        ],
        "optimization_vs_reported_score": "comparator search objective must be metric-aligned; every reported score is independently recomputed from held-out custody predictions",
        "class_probability_contract": "adapters must emit source-order class labels and probability columns; custody and scorer reject reversal, omission, or unnormalized columns",
        "core_policy": "raw source-ordered DataFrame is primary; one declared inner validation split for selection; optional preprocessing OOF mode must be selected before B0 and cannot be chosen from outcomes",
    }


def resource_policy_recommendation() -> dict:
    return {
        "status": "RECOMMENDATION_UNAPPROVED",
        "engineering_smoke": {"status": "OWNER_APPROVED_SCOPE_AND_SEED_PENDING_GATES", "tasks": 1, "folds": 1, "comparators": ["VIXANA_CORE"], "fit_coordinates_per_slot": 17, "fit_coordinates_include": ["internal_search", "locked_refit"], "time_limit_seconds_per_slot": 300, "memory_limit_mb": 4096, "cpu_cores": 2, "attempts_per_slot": 1, "automatic_retry": False, "parallelism": "serial", "root_seed": 42, "root_seed_status": "OWNER_SELECTED", "resource_policy_status": "PROPOSED_PENDING_REGISTERED_GATE6_POLICY", "purpose": "engineering capability only; no scientific comparison"},
        "scientific_b0_option": {"tasks": 3, "folds_per_task": 10, "comparators": ["VIXANA_CORE", "TUNED_RF", "FLAML", "AUTOGLUON"], "time_limit_seconds_per_fold": 1800, "memory_limit_mb": 16384, "cpu_cores": 4, "parallelism": "serial slots or explicitly budgeted non-overlap", "maximum_slots": 120, "worst_case_cpu_hours": 240.0, "accounting": "wall time, CPU seconds, peak RSS, retries, failures, and complete-slot status per slot", "hardware": "same pinned Linux x86_64 host class and isolated environment per comparator"},
        "seed_policy": "SHA-256 of compact ASCII JSON [vixana-b0/credit-g-slot-seed/1, task_id, comparator, repeat, fold, root_seed]; first four digest bytes interpreted big-endian",
        "stopping": "framework-specific stopping is allowed only when objective, time, memory, and worker limits are recorded; no post-hoc budget extension",
        "failure_policy": "one attempt, no silent retry; retry only with separately recorded infrastructure authorization; failed/timeout slots remain failures and are never imputed",
        "pins": "source content, official split artifact, Python/platform, comparator build, adapter revision, configuration, and lock digests are required",
    }


def statistical_policy_recommendation() -> dict:
    return {
        "status": "RECOMMENDATION_UNAPPROVED",
        "primary": "independent ROC-AUC, log-loss, and MAE recomputation from exact held-out prediction custody",
        "completeness": "report every task/comparator/repeat/fold slot, including timeout, failure, invalid output, and missing prediction receipts",
        "pairing": "compare only paired results on identical official outer folds; ten folds are repeated partitions, not ten independent datasets",
        "aggregation": "summarize fold scores within task first; retain per-fold values and aggregate task-level estimates",
        "uncertainty": "predeclare paired uncertainty intervals and a practical-effect threshold; retain descriptive diagnostics separately from inferential claims",
        "multiple_comparisons": "predeclare a limited primary family and correction or clearly label all exploratory contrasts",
        "limits": "three tasks cannot establish general superiority, LLM value, or broad AutoML conclusions",
        "open_science_choices": ["paired bootstrap versus corrected repeated-CV interval", "practical-effect thresholds", "multiplicity correction", "failure sensitivity analysis"],
    }


def verify_metric_policy(policy: Mapping[str, object]) -> None:
    """Validate the exact proposed metric/class contract without approving it."""
    if type(policy) is not dict or policy.get("status") not in ("RECOMMENDATION_UNAPPROVED", "APPROVED"):
        _fail("metric policy status is not explicit")
    rows = policy.get("tasks")
    if type(rows) is not list or [row.get("task_id") for row in rows] != [168757, 7593, 362423]:
        _fail("metric policy task order or identity mismatch")
    expected = [("roc_auc", "MAXIMIZE"), ("log_loss", "MINIMIZE"), ("mean_absolute_error", "MINIMIZE")]
    for row, (metric, direction) in zip(rows, expected, strict=True):
        if row.get("metric") != metric or row.get("direction") != direction:
            _fail("metric or direction mismatch")
    credit = rows[0]
    if credit.get("positive_class") != "bad" or credit.get("class_order") != ["good", "bad"]:
        _fail("credit-g positive class or source class order mismatch")
    if rows[1].get("class_order") != ["1", "2", "3", "4", "5", "6", "7"]:
        _fail("covertype class order mismatch")


def verify_comparator_capability(evidence: Mapping[str, object]) -> None:
    """Check the shape of a future selected-build capability receipt."""
    if type(evidence) is not dict or evidence.get("comparator") not in COMPARATORS:
        _fail("unknown comparator capability receipt")
    if evidence.get("candidate_manifest_digest") != CANDIDATE_MANIFEST_DIGEST:
        _fail("comparator candidate build identity mismatch")
    if evidence.get("framework_version") != COMPARATOR_VERSIONS[evidence["comparator"]]:
        _fail("comparator framework version/build identity mismatch")
    if evidence.get("framework_runtime_status") != "VERIFIED_RUNTIME_CAPABILITY" or evidence.get("objective_status") != "VERIFIED_OBJECTIVE_FLOW":
        _fail("runtime capability or objective-flow evidence is not verified")
    if not isinstance(evidence.get("build_digest"), str) or re.fullmatch(r"[0-9a-f]{64}", evidence["build_digest"]) is None:
        _fail("selected comparator build digest is missing")


def verify_budget_seed_policy(policy: Mapping[str, object]) -> None:
    if type(policy) is not dict or policy.get("cpu_cores", 0) <= 0 or policy.get("memory_limit_mb", 0) <= 0 or policy.get("time_limit_seconds", 0) <= 0:
        _fail("budget fields are missing or non-positive")
    if type(policy.get("root_seed")) is not int or policy["root_seed"] < 0:
        _fail("approved root seed is missing")
    if policy.get("parallelism") not in ("serial", "explicit_nonoverlap"):
        _fail("parallelism policy is not bounded")


def _requirement(code: str, status: str, message: str, evidence: object = None) -> dict:
    return {"code": code, "status": status, "message": message, "evidence": evidence}


def build_first_fit_preflight(*, feature_metadata: dict | None = None, approvals: Mapping[str, object] | None = None) -> dict:
    """Return a deterministic blocker report; this function cannot execute work."""
    verified_metadata = verify_feature_metadata_evidence()
    verify_loader_attestation_reference()
    runtime = verify_runtime_qualification_reference()
    if feature_metadata is not None and canonical_digest(feature_metadata) != canonical_digest(verified_metadata):
        _fail("preflight feature metadata is not the verified pinned record")
    metadata = verified_metadata
    approvals = dict(approvals or {})
    candidate_imports = runtime.get("candidate_library_import_evidence", {})
    adapter_sources = runtime.get("candidate_adapter_source_evidence", {})
    runner_imports = runtime.get("fresh_runner_import_evidence", {})
    if (runtime["qualification_status"] == "BLOCKED_RUNTIME_CAPABILITY"
            and isinstance(runner_imports, dict)
            and runner_imports.get("status") == "VERIFIED"):
        runtime_message = (
            "the current Mainline and four Core adapter constructors run without data or fit under the separately locked "
            "25-package Core execution scope, and its roc_auc scoring kernel matches an independent sklearn reference on a "
            "synthetic good,bad class-order fixture. The 44-package comparator runner remains a narrower closure and misses "
            "rfc8785. Full worker objective flow and genuine prediction export are still unverified, and current Mainline "
            "source differs from the frozen candidate pin. OpenML loader compatibility is separate: its scoped NumPy shim "
            "succeeds and restores state while direct import fails on np.sctypes. Tuned RF shim probes stop at eager AMLB "
            "pip import, absent from its exact 32-package closure."
        )
    elif runtime["qualification_status"] == "BLOCKED_RUNTIME_EVIDENCE_MISSING":
        runtime_message = (
            "runtime qualification is blocked because import-only log custody artifacts are missing; "
            "production runner initialization and objective-flow evidence are not verified"
        )
    else:
        runtime_message = (
            "no-fit adapter construction and synthetic scorer evidence exist, but the production worker objective flow is not verified"
        )
    requirements = [
        _requirement("TASK_SOURCE_SPLIT", "PASS", "exact B0 task registry, source content, and official ten-fold correspondence are pinned", {"content_digest": CONTENT_DIGEST, "loader_digest": LOADER_DIGEST}),
        _requirement("FEATURE_METADATA", "PASS", "official feature metadata is bound to pinned ARFF names/order/types/domains/missing counts", metadata["digest"]),
        _requirement("METRIC_POSITIVE_CLASS", "PASS_ENGINEERING_SCOPE_ONLY", "owner approved ROC-AUC maximize with source order good,bad and bad positive for engineering diagnostics; Science approval remains required for scientific B0 claims", deepcopy(OWNER_ENGINEERING_SMOKE_DECISION)),
        _requirement("COMPARATOR_OBJECTIVE_CAPABILITY", "BLOCKED", runtime_message, {"candidate_manifest_digest": CANDIDATE_MANIFEST_DIGEST, "runtime_qualification_digest": runtime["digest"], "runtime_status": runtime["qualification_status"], "candidate_library_import_evidence": candidate_imports, "fresh_runner_import_evidence": runner_imports, "candidate_adapter_source_evidence": adapter_sources}),
        _requirement("RESOURCE_SEED_POLICY", "BLOCKED", "owner selected root seed 42 and proposed the 2 CPU / 4096 MiB / 300 second ceiling; the exact registered Gate 6 resource-policy digest remains unset", {"approved_proposal": {"cpu_cores": 2, "memory_limit_mb": 4096, "time_limit_seconds": 300, "attempts_per_slot": 1, "automatic_retry": False}, "root_seed": 42, "registered_gate6_policy": None}),
        _requirement("RIGHTS_FORMAL_ADMISSION", "BLOCKED", "OpenML public labels are source evidence only; formal dataset admission is pending", "FORMAL_DATASET_ADMISSION_PENDING"),
        _requirement("PROTECTED_EXECUTION_AUTHORITY", "BLOCKED", "protected execution authorization is absent", "PROTECTED_EXECUTION_NOT_AUTHORIZED"),
        _requirement("WORKER_BOUNDARY", "PASS", "physical fit authority remains zero and this preflight has no worker launch path", 0),
        _requirement("PREDICTION_CUSTODY_SCORING", "BLOCKED", "the authenticated export-to-independent-score receipt path is implemented, but no real custodian artifact or runtime execution evidence exists; synthetic rehearsal remains non-promotable", "REAL_CUSTODY_AND_RUNTIME_EVIDENCE_PENDING"),
        _requirement("FAILURE_RECEIPTS", "PASS", "failure receipt schema is available for future runtime slots; no runtime receipts exist", "NO_RUNTIME_RECEIPTS"),
        _requirement("OWNER_ENGINEERING_SCOPE", "PASS", "owner approved Option B Core-only engineering scope and selected root seed 42; dataset admission, host qualification, and Gate 6 authority remain separate", deepcopy(OWNER_ENGINEERING_SMOKE_DECISION)),
        _requirement("SCIENCE_PROTOCOL_APPROVAL", "NOT_REQUIRED_FOR_ENGINEERING_SMOKE", "independent Science review is not a prerequisite for this owner-approved engineering-only smoke; it remains required before scientific interpretation or the full B0 protocol", {"science": approvals.get("science"), "scope_decision_does_not_grant_science_approval": True}),
    ]
    blockers = [item for item in requirements if item["status"] == "BLOCKED"]
    report = {
        "schema": SCHEMA,
        "readiness_status": "BLOCKED_FIRST_FIT_AUTHORIZATION",
        "protocol_status": "PROTOCOL_BLOCKED_BY_EXACT_UNRESOLVED_DECISIONS",
        "physical_fit_authority": 0,
        "worker_launch_allowed": False,
        "scientific_execution": "NOT_PERFORMED",
        "requirements": requirements,
        "blockers": [{"code": item["code"], "message": item["message"], "evidence": item["evidence"]} for item in blockers],
        "recommendations": {"protocol": protocol_recommendation(), "comparators": comparator_recommendation(), "resources": resource_policy_recommendation(), "statistics": statistical_policy_recommendation()},
        "approval_fields": {"owner_engineering_scope": deepcopy(OWNER_ENGINEERING_SMOKE_DECISION), "owner_protocol_decision": None, "science_decision": None, "dataset_admission": None, "protected_execution_authority": None},
        "execution_boundary": "NO_WORKER_NO_FIT_NO_PREDICTION_NO_DATASET_CONTENT_DOWNLOAD",
    }
    report["digest"] = canonical_digest(report)
    return report


def write_preflight_report(path: Path) -> dict:
    report = build_first_fit_preflight()
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
