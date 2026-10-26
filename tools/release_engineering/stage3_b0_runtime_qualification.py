"""No-fit runtime qualification and first engineering-smoke contracts.

The records in this module describe the selected Core and Tuned RF candidate
environments after isolated import-only checks.  They deliberately separate
package import capability from AMLB adapter initialization, objective flow,
prediction custody, and protected execution authority.  Nothing here launches
a worker, loads a benchmark dataset, or grants fit authority.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
import re
from typing import Mapping

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.stage3_b0_mainline_handoff import B0_SEED_RULE, derive_b0_slot_seed
from tools.release_engineering.stage3_b0_first_fit_readiness import (
    CONTENT_DIGEST,
    LOADER_DIGEST,
    OWNER_ENGINEERING_SMOKE_DECISION,
    build_first_fit_preflight,
)
from tools.release_engineering.stage3_b0_candidate_import_probe import (
    inspect_candidate_import_observations,
)
from tools.release_engineering.stage3_b0_runner_import_probe import (
    inspect_runner_import_observations,
)
from tools.release_engineering.stage3_b0_core_mainline_import_probe import (
    inspect_observation as inspect_core_mainline_import_observation,
)
from tools.release_engineering.stage3_b0_core_candidate_identity import (
    inspect_candidate_identity as inspect_core_candidate_identity,
)
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "vixana.stage3.b0-runtime-qualification/1"
SMOKE_SCHEMA = "vixana.stage3.b0-credit-g-engineering-smoke/1"
PROTECTED_SCHEMA = "vixana.stage3.b0-protected-execution-preflight/1"
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
PHYSICAL_FIT_AUTHORITY = 0

RUNNER_CLOSURES = {
    "VIXANA_CORE": {
        "path": "docs/benchmark/stage3_b0_environments/core/runner_closure.json",
        "sha256": "3029fe7f0b6a56ab92ed39e3fdfb4e38a04b4977173ddd4f3e969ea2de7f83f5",
        "environment_manifest": "docs/benchmark/stage3_b0_environments/core/manifest.json",
        "environment_manifest_sha256": "cfc25b8566ea795c908ecf4e171dd0d9e804c3f48af47d724642cab86d73d74d",
    },
    "TUNED_RF": {
        "path": "docs/benchmark/stage3_b0_environments/tuned_rf/runner_closure.json",
        "sha256": "1986a2e290858ed135cfda29eec3f4eec0ce5cc540b990123785fdb0bcbdfb27",
        "environment_manifest": "docs/benchmark/stage3_b0_environments/tuned_rf/manifest.json",
        "environment_manifest_sha256": "d6a00b052ff284d289f94f04cafded39817747b9dc3d914b375a81cf58c39ea0",
    },
}

HISTORICAL_LOG_DIGESTS = {
    "core_direct": "96bc00db9e4399e34d5606f5af12f4b9c758f1217a8de1e7a6b1eec98454334e",
    "core_shim": "c86aafbcfadff3d6f802d2c52c017b93c1643e4f40a220b5e84fcefa5764f8d7",
    "tuned_direct": "806fe295add24f778d6fc73da54e7eba68e6bbbc4ed8fcdeb7d1eb3c7f7a5c6c",
    "tuned_sctypes": "27eb88542a219f38d64af6daf9e907bb7891fc4637b93e84d9085d00dd797711",
    "tuned_both": "f7ba07fe0bef03cf1aa14aeefe945cac1990de8061bb9acf999b45585fc50a06",
}
HISTORICAL_LOG_PATHS = {
    "core_direct": "artifacts/stage3_b0_runtime_qualification_20261025c/logs/core_direct.log",
    "core_shim": "artifacts/stage3_b0_runtime_qualification_20261025c/logs/core_shim.log",
    "tuned_direct": "artifacts/stage3_b0_runtime_qualification_20261025d/logs/tuned_direct.log",
    "tuned_sctypes": "artifacts/stage3_b0_runtime_qualification_20261025d/logs/tuned_sctypes.log",
    "tuned_both": "artifacts/stage3_b0_runtime_qualification_20261025d/logs/tuned_both.log",
}
LOG_DIGESTS = {
    "core_production": "af6e95f56494e0219e366ed23229d667c321f769f18de581dc4591c172fb8a3f",
    "core_direct": "5e750a54ead00b633b9b442ae99c8a4c1b7a1eccb60e59ccac4d029c854d43f1",
    "core_shim": "15858a45b4fcbbfaacbbff832756d66f5d5281d9000721c994be4b3816eadc67",
    "tuned_direct": "425b05d16dc674af97f92af3afa1ed7c5bbacdeb975f427370f0868c8ba72bcf",
    "tuned_sctypes": "1cebdf829cb61ad06f257e01d34a71d5f7dfb2de5964b262d6e3e88490d6c13d",
    "tuned_both": "0cada8b6b65e7b1872434b344073b8a9c91d80de12f6fb3a1801cd29a88c0664",
}
LOG_PATHS = {
    key: f"artifacts/stage3_b0_runtime_qualification_20261026/logs/{key}.log"
    for key in LOG_DIGESTS
}

_CREDIT_G_FOLD = {
    "repeat": 0,
    "fold": 0,
    "train_count": 900,
    "test_count": 100,
    "train_rows_digest": "86b1265e6055dfa2ff35cd4faa9073776215e1876e6d767155d76f4c3f8177b0",
    "test_rows_digest": "756638e72ccda978d323e0bfe8a3d32bec92871b9ac42147133b92fff2ae6982",
    "dataset_to_fold_digest": "3edf822ac5779b0c38d042fc5635925ce168bc16d25b38490b7292024d6b1d07",
}


def _fail(message: str) -> None:
    raise BenchmarkContractError(message)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_record_digest(record: Mapping[str, object], *, label: str) -> None:
    if type(record) is not dict or not isinstance(record.get("digest"), str):
        _fail(f"{label} requires a digest")
    if not HEX64.fullmatch(record["digest"]):
        _fail(f"{label} digest is not SHA-256")
    without = {key: value for key, value in record.items() if key != "digest"}
    if canonical_digest(without) != record["digest"]:
        _fail(f"{label} digest mismatch")


def _verify_file_identity(relative_path: str, expected: str) -> None:
    path = ROOT / relative_path
    if not path.is_file() or _sha256(path) != expected:
        _fail(f"qualification source identity changed: {relative_path}")


def inspect_candidate_adapter_sources() -> dict[str, object]:
    """Compare candidate adapter pins with the source files in this checkout."""
    result: dict[str, object] = {}
    for comparator, directory in (("VIXANA_CORE", "core"), ("TUNED_RF", "tuned_rf")):
        manifest = json.loads((ROOT / f"docs/benchmark/stage3_b0_environments/{directory}/manifest.json").read_text())
        relative_path = manifest["adapter_source_path"]
        path = ROOT / relative_path
        observed = _sha256(path) if path.is_file() else None
        expected = manifest["adapter_source_sha256"]
        result[comparator] = {
            "path": relative_path,
            "expected_sha256": expected,
            "observed_sha256": observed,
            "status": "MATCH" if observed == expected else ("MISSING" if observed is None else "SOURCE_CHANGED"),
        }
    return result


def build_credit_g_smoke_plan() -> dict[str, object]:
    """Return the exact proposed one-task, one-fold engineering smoke plan."""
    payload: dict[str, object] = {
        "schema": SMOKE_SCHEMA,
        "status": "OWNER_APPROVED_SCOPE_AND_SEED_PENDING_GATES",
        "purpose": "ENGINEERING_CAPABILITY_ONLY_NO_SCIENTIFIC_COMPARISON",
        "owner_scope_decision": deepcopy(OWNER_ENGINEERING_SMOKE_DECISION),
        "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        "fit_allowed": False,
        "dataset_content_access_allowed": False,
        "task": {
            "task_id": 168757,
            "dataset_id": 31,
            "dataset_name": "credit-g",
            "source": "OpenML",
            "repeat": 0,
            "fold": 0,
            "metric": "roc_auc",
            "direction": "MAXIMIZE",
            "positive_class": "bad",
            "class_order": ["good", "bad"],
        },
        "official_fold": {
            **_CREDIT_G_FOLD,
            "official_split_digest": "e31270ec6aeeea1f7f0d29aeb3d9f446d2afd93648e3294fb714faf8659b2f83",
            "official_split_artifact_sha256": "71a9403433b9461501ecddd9388889c519d423fbaf33a4f5832484ed8dece7b5",
            "source_content_sha256": "768be84ef749110d5fcac109a6541f2df190e8c6987e1dc432c0a4f29d0642f5",
            "content_correspondence_digest": CONTENT_DIGEST,
            "loader_attestation_digest": LOADER_DIGEST,
        },
        "comparators": [
            {
                "comparator": "VIXANA_CORE",
                "framework_version": "V6_MAINLINE_CORE_V1",
                "adapter_source": "backend/automl/v6/v6_mainline.py",
                "objective": "roc_auc",
                "preprocessing": "RAW_SOURCE_ORDERED_DATAFRAME",
                "selection": "SINGLE_INNER_SEARCH_VALIDATION_METRIC_RANKING",
                "fit_coordinates_per_slot": 17,
                "fit_coordinates_include": ["internal_search", "locked_refit"],
            },
        ],
        "resource_policy": {
            "cpu_cores": 2,
            "memory_limit_mb": 4096,
            "time_limit_seconds": 300,
            "parallelism": "serial",
            "attempts_per_slot": 1,
            "automatic_retry": False,
        },
        "seed_policy": {
            "root_seed": 42,
            "status": "OWNER_SELECTED",
            "rule": B0_SEED_RULE,
            "encoding": "compact ASCII JSON array [rule, task_id, comparator, repeat, fold, root_seed]",
            "derivation": "SHA-256 first four digest bytes as unsigned big-endian integer",
            "derived_slot_seed": derive_b0_slot_seed(42, task_id=168757, comparator="VIXANA_CORE", repeat=0, fold=0),
        },
        "execution_boundary": "NO_WORKER_NO_FIT_NO_PREDICTION_NO_DATASET_CONTENT_DOWNLOAD",
    }
    payload["digest"] = canonical_digest(payload)
    return payload


def verify_credit_g_smoke_plan(plan: Mapping[str, object]) -> dict[str, object]:
    if type(plan) is not dict:
        _fail("smoke plan must be an object")
    expected = build_credit_g_smoke_plan()
    verify_record_digest(plan, label="credit-g smoke plan")
    if canonical_digest({key: value for key, value in plan.items() if key != "digest"}) != expected["digest"]:
        _fail("credit-g smoke plan differs from the exact proposed identity")
    if (plan.get("physical_fit_authority") != 0 or plan.get("fit_allowed") is not False
            or plan.get("status") != "OWNER_APPROVED_SCOPE_AND_SEED_PENDING_GATES"):
        _fail("smoke plan cannot authorize fitting")
    decision = plan.get("owner_scope_decision")
    if (type(decision) is not dict
            or decision.get("decision") != "APPROVE_OPTION_B_CORE_ONLY_ENGINEERING_SMOKE"
            or decision.get("status") != "OWNER_APPROVED_SCOPE_ONLY"
            or decision.get("fit_authority_granted") is not False
            or decision.get("root_seed") != 42
            or decision.get("root_seed_status") != "OWNER_SELECTED"
            or decision.get("resource_ceiling_status") != "PROPOSED_PENDING_REGISTERED_GATE6_POLICY"):
        _fail("owner scope decision is stale or overclaims fit approval")
    task = plan.get("task")
    fold = plan.get("official_fold")
    if not isinstance(task, dict) or task.get("task_id") != 168757 or task.get("dataset_id") != 31 or task.get("positive_class") != "bad" or task.get("class_order") != ["good", "bad"]:
        _fail("smoke plan task or positive-class identity mismatch")
    if not isinstance(fold, dict) or fold.get("repeat") != 0 or fold.get("fold") != 0 or fold.get("test_count") != 100 or fold.get("train_count") != 900:
        _fail("smoke plan official fold mismatch")
    if (plan.get("comparators") != [{
            "comparator": "VIXANA_CORE",
            "framework_version": "V6_MAINLINE_CORE_V1",
            "adapter_source": "backend/automl/v6/v6_mainline.py",
            "objective": "roc_auc",
            "preprocessing": "RAW_SOURCE_ORDERED_DATAFRAME",
            "selection": "SINGLE_INNER_SEARCH_VALIDATION_METRIC_RANKING",
            "fit_coordinates_per_slot": 17,
            "fit_coordinates_include": ["internal_search", "locked_refit"],
        }]
            or plan["resource_policy"] != {
                "cpu_cores": 2, "memory_limit_mb": 4096, "time_limit_seconds": 300,
                "parallelism": "serial", "attempts_per_slot": 1, "automatic_retry": False,
            }
            or plan["seed_policy"].get("root_seed") != 42
            or plan["seed_policy"].get("derived_slot_seed") != derive_b0_slot_seed(42, task_id=168757, comparator="VIXANA_CORE", repeat=0, fold=0)):
        _fail("owner-approved Core-only scope, proposed limits, or selected seed changed")
    return json.loads(json.dumps(plan, sort_keys=True))


def build_runtime_qualification_manifest() -> dict[str, object]:
    """Build the selected-build capability record from observed no-fit logs."""
    tuned_bootstrap_patch = ROOT / "docs/benchmark/stage3_b0_tuned_rf_no_pip_bootstrap.patch"
    if (not tuned_bootstrap_patch.is_file()
            or _sha256(tuned_bootstrap_patch) != "88ae2f0e032886553813eea9d23ff99c23fcb83bf3d93eec1845d07429383b37"):
        _fail("Tuned RF no-pip review patch is missing or changed")
    log_evidence = inspect_runtime_log_artifacts()
    historical_log_evidence = inspect_historical_runtime_log_artifacts()
    runner_import_evidence = inspect_runner_import_observations()
    core_mainline_import_evidence = inspect_core_mainline_import_observation()
    core_candidate_identity = inspect_core_candidate_identity()
    candidate_import_evidence = inspect_candidate_import_observations()
    adapter_source_evidence = inspect_candidate_adapter_sources()
    observed_log_digests = (
        dict(LOG_DIGESTS)
        if log_evidence["status"] == "VERIFIED"
        else {}
    )
    qualification_status = (
        "BLOCKED_RUNTIME_EVIDENCE_MISSING"
        if log_evidence["status"] == "MISSING_CUSTODY_ARTIFACTS"
        else "BLOCKED_RUNTIME_CAPABILITY"
    )
    payload: dict[str, object] = {
        "schema": SCHEMA,
        "qualification_status": qualification_status,
        "evidence_classification": "LOCKED_ADAPTER_CONSTRUCTION_AND_SYNTHETIC_SCORER_NO_FIT",
        "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        "worker_launch_allowed": False,
        "network_access": False,
        "dataset_access": False,
        "resource_boundary": {
            "sandbox": "bubblewrap-unprivileged-no-network-disposable-filesystem",
            "uid": 1000,
            "readonly_verified_binds": True,
            "host_home_bound": False,
            "cpu_seconds": 60,
            "address_space_bytes": 4294967296,
            "process_limit": 64,
            "open_file_limit": 128,
            "disposable_tmpfs": True,
        },
        "source_identity": {
            "runner_readiness_sha256": "86d2c4c47c63819e6a2de607c0a82543d783759fec2767f7056aa570b5691c00",
            "compatibility_patch_sha256": "6afc0acf0042c02cddb5740c9dbc09d130aa5db0514c7b4bb6b2ef8741eff9c9",
            "tuned_rf_no_pip_bootstrap_review_patch_sha256": "88ae2f0e032886553813eea9d23ff99c23fcb83bf3d93eec1845d07429383b37",
            "tuned_rf_no_pip_bootstrap_patch_status": "REVIEW_PROPOSAL_NOT_APPLIED",
            "amlb_source_revision": "73823c55d8674761aab25520a75cbeea065ca124",
        },
        "runtime_log_evidence": log_evidence,
        "historical_runtime_log_evidence": historical_log_evidence,
        "fresh_runner_import_evidence": runner_import_evidence,
        "core_mainline_import_evidence": core_mainline_import_evidence,
        "core_production_candidate_identity": {
            "status": core_candidate_identity["status"],
            "digest": core_candidate_identity["digest"],
            "source_closure_count": len(core_candidate_identity["source_closure_sha256"]),
            "environment_scope_digest": core_candidate_identity["environment"]["scope_digest"],
            "execution_qualification": core_candidate_identity["execution_qualification"],
        },
        "candidate_library_import_evidence": candidate_import_evidence,
        "candidate_adapter_source_evidence": adapter_source_evidence,
        "environments": [
            {
                "comparator": "VIXANA_CORE",
                "runner_closure": RUNNER_CLOSURES["VIXANA_CORE"],
                "target": {"python": "CPython 3.11.15", "platform": "manylinux_2_28 x86_64"},
                "framework_versions": {"numpy": "2.3.5", "scikit_learn": "1.8.0", "catboost": "1.2.10"},
                "direct_import_status": "OPENML_LOADER_BLOCKED_NUMPY_SCTYPES_REMOVED",
                "shim_import_status": "OPENML_LOADER_PASS_IMPORT_ONLY_SCOPED_STATE_RESTORED",
                "native_package_status": "PASS_MODELING_LIBRARY_IMPORT_ONLY",
                "adapter_initialization_status": "MAINLINE_IMPORT_PASS_CORE_EXECUTION_SCOPE_ADAPTER_OBJECTIVE_UNVERIFIED",
                "objective_interface_status": "PASS_SYNTHETIC_ROC_AUC_ONLY",
                "production_runner_status": "MAINLINE_IMPORT_PASS_CORE_EXECUTION_SCOPE_SOURCE_PIN_DRIFT",
                "observed_log_digests": (
                    {"direct": observed_log_digests["core_direct"],
                     "shim": observed_log_digests["core_shim"],
                     "production_mainline": observed_log_digests["core_production"]}
                    if observed_log_digests else {}
                ),
                "fit_or_prediction_evidence": "NONE",
            },
            {
                "comparator": "TUNED_RF",
                "runner_closure": RUNNER_CLOSURES["TUNED_RF"],
                "target": {"python": "CPython 3.11.15", "platform": "manylinux_2_28 x86_64"},
                "framework_versions": {"numpy": "2.4.6", "scikit_learn": "1.8.0", "openml": "0.13.1", "liac_arff": "2.5.0"},
                "direct_import_status": "BLOCKED_NUMPY_SCTYPES_REMOVED",
                "compatibility_shim_status": "BLOCKED_RUNNER_BOOTSTRAP_PIP_MISSING_FROM_PINNED_CLOSURE",
                "native_package_status": "PASS_BASE_PACKAGES_WITH_SHIMS",
                "adapter_initialization_status": "BLOCKED_RUNNER_BOOTSTRAP_PIP_MISSING_FROM_PINNED_CLOSURE",
                "objective_interface_status": "NOT_REACHED_ADAPTER_IMPORT_BLOCKED",
                "production_runner_status": "BLOCKED_RUNNER_BOOTSTRAP_PIP_MISSING_AND_COMPATIBILITY_PATCH_NOT_APPLIED",
                "observed_log_digests": (
                    {"direct": observed_log_digests["tuned_direct"],
                     "sctypes": observed_log_digests["tuned_sctypes"],
                     "both": observed_log_digests["tuned_both"]}
                    if observed_log_digests else {}
                ),
                "fit_or_prediction_evidence": "NONE",
            },
        ],
        "no_fit_attestation": {
            "framework_fit_called": False,
            "dataset_loaded": False,
            "worker_launched": False,
            "predictions_generated": False,
            "benchmark_dispatched": False,
            "synthetic_stub_only": True,
        },
        "remaining_blockers": [
            "CORE_SOURCE_PIN_REVIEW_AND_OBJECTIVE_FLOW_REQUALIFICATION",
            "TUNED_RF_EAGER_PIP_BOOTSTRAP_PATCH_REQUIRES_REVIEW_AND_IMPORT_REQUALIFICATION",
            "CORE_ADAPTER_SOURCE_PIN_RECONCILIATION",
            "PROTECTED_GATE6_AUTHORIZATION_RESOURCE_POLICY_AND_HOST_QUALIFICATION",
            "FORMAL_DATASET_ADMISSION",
        ],
    }
    payload["digest"] = canonical_digest(payload)
    return payload


def inspect_runtime_log_artifacts() -> dict[str, object]:
    """Report custody for the freshly regenerated no-data import observations."""
    missing: list[str] = []
    changed: list[str] = []
    for key, relative_path in LOG_PATHS.items():
        path = ROOT / relative_path
        if not path.is_file():
            missing.append(key)
        elif _sha256(path) != LOG_DIGESTS[key]:
            changed.append(key)
    if changed:
        status = "INVALID_CUSTODY_ARTIFACTS"
    elif missing:
        status = "MISSING_CUSTODY_ARTIFACTS"
    else:
        status = "VERIFIED"
    return {
        "status": status,
        "missing": sorted(missing),
        "changed": sorted(changed),
    }


def inspect_historical_runtime_log_artifacts() -> dict[str, object]:
    """Keep the unavailable earlier-session logs distinct from fresh evidence."""
    missing: list[str] = []
    changed: list[str] = []
    for key, relative_path in HISTORICAL_LOG_PATHS.items():
        path = ROOT / relative_path
        if not path.is_file():
            missing.append(key)
        elif _sha256(path) != HISTORICAL_LOG_DIGESTS[key]:
            changed.append(key)
    status = "INVALID_CUSTODY_ARTIFACTS" if changed else (
        "MISSING_HISTORICAL_ARTIFACTS" if missing else "VERIFIED_HISTORICAL_ARTIFACTS"
    )
    return {"status": status, "missing": sorted(missing), "changed": sorted(changed)}


def verify_runtime_log_artifacts() -> dict[str, object]:
    """Verify runtime log custody and return an explicit evidence status.

    Missing ignored logs are an evidence blocker and are represented in the
    manifest.  Changed logs still fail closed because their historical claims
    cannot be trusted.
    """
    status = inspect_runtime_log_artifacts()
    if status["changed"]:
        _fail("runtime qualification logs changed: " + ", ".join(status["changed"]))
    return status


def verify_runtime_qualification_manifest(manifest: Mapping[str, object]) -> dict[str, object]:
    if type(manifest) is not dict:
        _fail("runtime qualification manifest must be an object")
    expected = build_runtime_qualification_manifest()
    verify_record_digest(manifest, label="runtime qualification manifest")
    if canonical_digest({key: value for key, value in manifest.items() if key != "digest"}) != expected["digest"]:
        _fail("runtime qualification manifest differs from observed evidence")
    if manifest.get("physical_fit_authority") != 0 or manifest.get("worker_launch_allowed") is not False:
        _fail("runtime capability evidence cannot grant fit authority")
    if manifest.get("evidence_classification") != "LOCKED_ADAPTER_CONSTRUCTION_AND_SYNTHETIC_SCORER_NO_FIT":
        _fail("runtime evidence is not explicitly capability-only")
    no_fit = manifest.get("no_fit_attestation")
    if not isinstance(no_fit, dict) or any(no_fit.get(key) is not False for key in ("framework_fit_called", "dataset_loaded", "worker_launched", "predictions_generated", "benchmark_dispatched")) or no_fit.get("synthetic_stub_only") is not True:
        _fail("runtime evidence contains fit, dataset, worker, or prediction claims")
    for comparator, identity in RUNNER_CLOSURES.items():
        _verify_file_identity(identity["path"], identity["sha256"])
        _verify_file_identity(identity["environment_manifest"], identity["environment_manifest_sha256"])
        row = next((item for item in manifest.get("environments", []) if isinstance(item, dict) and item.get("comparator") == comparator), None)
        if row is None or row.get("runner_closure") != identity or row.get("fit_or_prediction_evidence") != "NONE":
            _fail(f"runtime environment identity mismatch: {comparator}")
    log_evidence = verify_runtime_log_artifacts()
    if manifest.get("runtime_log_evidence") != log_evidence:
        _fail("runtime log custody status differs from observed evidence")
    if manifest.get("historical_runtime_log_evidence") != inspect_historical_runtime_log_artifacts():
        _fail("historical runtime log custody status differs from observed evidence")
    runner_import_evidence = inspect_runner_import_observations()
    core_mainline_import_evidence = inspect_core_mainline_import_observation()
    if manifest.get("fresh_runner_import_evidence") != runner_import_evidence:
        _fail("fresh runner import evidence differs from current custody")
    if runner_import_evidence["status"] == "INVALID_CUSTODY_ARTIFACTS":
        _fail("fresh runner import evidence has invalid custody")
    if (manifest.get("core_mainline_import_evidence") != core_mainline_import_evidence
            or core_mainline_import_evidence.get("status") != "VERIFIED_CORE_ADAPTER_SCORER_NO_FIT"):
        _fail("Core no-fit adapter/scorer evidence differs from current custody")
    core_candidate_identity = inspect_core_candidate_identity()
    expected_candidate_evidence = {
        "status": core_candidate_identity["status"],
        "digest": core_candidate_identity["digest"],
        "source_closure_count": len(core_candidate_identity["source_closure_sha256"]),
        "environment_scope_digest": core_candidate_identity["environment"]["scope_digest"],
        "execution_qualification": core_candidate_identity["execution_qualification"],
    }
    if manifest.get("core_production_candidate_identity") != expected_candidate_evidence:
        _fail("Core candidate identity differs from its source and environment closure")
    candidate_import_evidence = inspect_candidate_import_observations()
    if manifest.get("candidate_library_import_evidence") != candidate_import_evidence:
        _fail("candidate library import evidence differs from current custody")
    adapter_source_evidence = inspect_candidate_adapter_sources()
    if manifest.get("candidate_adapter_source_evidence") != adapter_source_evidence:
        _fail("candidate adapter source evidence differs from current checkout")
    expected_status = (
        "BLOCKED_RUNTIME_EVIDENCE_MISSING"
        if log_evidence["status"] == "MISSING_CUSTODY_ARTIFACTS"
        else "BLOCKED_RUNTIME_CAPABILITY"
    )
    if manifest.get("qualification_status") != expected_status:
        _fail("runtime qualification status does not reflect log custody")
    if log_evidence["status"] != "VERIFIED":
        for environment in manifest.get("environments", []):
            if isinstance(environment, dict) and environment.get("observed_log_digests"):
                _fail("missing runtime logs cannot retain observed log digests")
    return json.loads(json.dumps(manifest, sort_keys=True))


def build_protected_execution_preflight() -> dict[str, object]:
    """Trace existing Gate 6 custody contracts without constructing or launching them."""
    plan = verify_credit_g_smoke_plan(build_credit_g_smoke_plan())
    runtime = verify_runtime_qualification_manifest(build_runtime_qualification_manifest())
    base = build_first_fit_preflight()
    paths = {
        "approved_b0_plan": "tools/release_engineering/stage3_b0_first_fit_readiness.py",
        "dataset_admission_and_custody": "backend/automl/v6/gate6_custody.py",
        "protected_execution_authority": "backend/automl/v6/gate6_authority.py",
        "authorized_worker": "backend/automl/v6/gate6_worker.py",
        "core_adapter": "tools/release_engineering/stage3_b0_core_adapter.py",
        "independent_scoring_and_custody": "tools/release_engineering/stage3_b0_authenticated_custody.py",
        "protected_resource_boundary": "backend/automl/v6/gate6_os_resources.py",
    }
    path_status = {name: (ROOT / relative).is_file() for name, relative in paths.items()}
    resource_source = ROOT / paths["protected_resource_boundary"]
    resource_tests = ROOT / "tests/v6/test_stage3_b0_os_resources.py"
    payload: dict[str, object] = {
        "schema": PROTECTED_SCHEMA,
        "status": "BLOCKED_PROTECTED_EXECUTION_NOT_AUTHORIZED",
        "physical_fit_authority": PHYSICAL_FIT_AUTHORITY,
        "worker_launch_allowed": False,
        "scientific_execution": "NOT_PERFORMED",
        "smoke_plan_digest": plan["digest"],
        "runtime_qualification_digest": runtime["digest"],
        "base_preflight_digest": base["digest"],
        "path_presence": path_status,
        "delegated_controller_contract": {
            "source_sha256": _sha256(resource_source),
            "test_source_sha256": _sha256(resource_tests),
            "protected_enablement": ["cpu", "memory", "pids"],
            "unprotected_behavior": "FAIL_CLOSED_WITHOUT_PARENT_MUTATION",
            "evidence_status": "SYNTHETIC_CONTRACT_TESTED_HOST_UNQUALIFIED",
            "host_qualified": False,
            "physical_fit_authority": 0,
        },
        "future_path": [
            {"stage": "approved_b0_plan", "status": "OWNER_APPROVED_SCOPE_AND_SEED_PENDING_GATES"},
            {"stage": "admitted_dataset", "status": "FORMAL_DATASET_ADMISSION_PENDING"},
            {"stage": "protected_execution_authority", "status": "PROTECTED_EXECUTION_NOT_AUTHORIZED"},
            {"stage": "authorized_worker", "status": "NOT_LAUNCHED"},
            {"stage": "adapter", "status": "CORE_NO_FIT_BOUNDARY_VERIFIED_TUNED_RF_BLOCKED"},
            {"stage": "held_out_predictions", "status": "NOT_GENERATED"},
            {"stage": "independent_scoring", "status": "AUTHENTICATED_INTERFACE_RUNTIME_EVIDENCE_PENDING"},
            {"stage": "verified_receipt", "status": "NO_RUNTIME_RECEIPT"},
        ],
        "checks": [
            {"code": "GATE6_AUTHORIZATION", "status": "BLOCKED", "detail": "no real workload authorization, commitment, or protected-access scope is attached"},
            {"code": "RESOURCE_ENFORCEMENT", "status": "BLOCKED", "detail": "protected controller enablement is implemented and synthetically tested; no host delegation/readback qualification, registered Gate 6 policy, or worker observation exists"},
            {"code": "ROW_CUSTODY_AND_LEAKAGE", "status": "BLOCKED", "detail": "official row references are pinned, but formal admission and worker custody are pending"},
            {"code": "PREDICTION_PROVENANCE", "status": "BLOCKED", "detail": "no genuine held-out predictions or provenance receipt exists"},
            {"code": "FAILURE_RECEIPTS", "status": "PASS_CONTRACT_ONLY", "detail": "future failure receipt schema exists; no runtime receipt exists"},
            {"code": "NATIVE_HOST_QUALIFICATION", "status": "DEFERRED", "detail": "Fedora/SELinux qualification remains a separate Stage 2 authorization boundary"},
        ],
        "execution_boundary": "NO_WORKER_NO_FIT_NO_PREDICTION_NO_DATASET_CONTENT_DOWNLOAD",
    }
    payload["digest"] = canonical_digest(payload)
    return payload


def verify_protected_execution_preflight(preflight: Mapping[str, object]) -> dict[str, object]:
    if type(preflight) is not dict:
        _fail("protected execution preflight must be an object")
    expected = build_protected_execution_preflight()
    verify_record_digest(preflight, label="protected execution preflight")
    if canonical_digest({key: value for key, value in preflight.items() if key != "digest"}) != expected["digest"]:
        _fail("protected execution preflight differs from the no-fit path")
    if preflight.get("worker_launch_allowed") is not False or preflight.get("physical_fit_authority") != 0:
        _fail("protected preflight cannot authorize a worker")
    return json.loads(json.dumps(preflight, sort_keys=True))


__all__ = [
    "LOG_DIGESTS", "LOG_PATHS", "PROTECTED_SCHEMA", "RUNNER_CLOSURES", "SCHEMA", "SMOKE_SCHEMA",
    "build_credit_g_smoke_plan", "build_protected_execution_preflight", "build_runtime_qualification_manifest",
    "verify_credit_g_smoke_plan", "verify_protected_execution_preflight", "verify_record_digest",
    "inspect_runtime_log_artifacts", "verify_runtime_log_artifacts",
    "verify_runtime_qualification_manifest",
]
