"""Bind the current no-fit Core B0 candidate without qualifying execution."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering import stage3_b0_core_mainline_import_probe as import_probe
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/benchmark/stage3_b0_core_production_candidate.json"
SCOPE = import_probe.SCOPE
SOURCE_CLOSURE = (
    "backend/automl/v6/authorization.py",
    "backend/automl/v6/canonical.py",
    "backend/automl/v6/contracts.py",
    "backend/automl/v6/feature_programs.py",
    "backend/automl/v6/feature_views.py",
    "backend/automl/v6/gate4_policies.py",
    "backend/automl/v6/gate4_types.py",
    "backend/automl/v6/gate6_authority.py",
    "backend/automl/v6/gate6_custody.py",
    "backend/automl/v6/gate6_datasets.py",
    "backend/automl/v6/gate6_os_resources.py",
    "backend/automl/v6/gate6_resources.py",
    "backend/automl/v6/gate6_statistics.py",
    "backend/automl/v6/gate6_tier_c.py",
    "backend/automl/v6/gate6_types.py",
    "backend/automl/v6/gate6_worker.py",
    "backend/automl/v6/gate6_worker_child.py",
    "backend/automl/v6/gate6_real_worker_child.py",
    "backend/automl/v6/learner_adapters.py",
    "backend/automl/v6/lineage.py",
    "backend/automl/v6/manifest.py",
    "backend/automl/v6/metric_registry.py",
    "backend/automl/v6/physical_fit_provenance.py",
    "backend/automl/v6/preregistration.py",
    "backend/automl/v6/sealed_artifact.py",
    "backend/automl/v6/stage3_b0_mainline_handoff.py",
    "backend/automl/v6/v6_deterministic_feature_search.py",
    "backend/automl/v6/v6_mainline.py",
    "backend/automl/v6/v6_mainline_contracts.py",
    "backend/automl/v6/v6_mainline_prediction_export.py",
    "backend/automl/v6/v6_mainline_selection.py",
    "backend/automl/v6/worker_reconstruction.py",
    "tools/release_engineering/stage3_b0_core_adapter.py",
    "tools/release_engineering/stage3_b0_prediction_custody.py",
    "tools/release_engineering/stage3_b0_authenticated_custody.py",
    "tools/release_engineering/stage3_b0_comparator_configs.py",
    "tools/release_engineering/stage3_benchmark_dataset_evidence.py",
    "tools/release_engineering/stage3_benchmark_objectives.py",
    "tools/release_engineering/stage3_benchmark_protocol.py",
    "tools/release_engineering/stage3_benchmark_readiness.py",
    "tools/release_engineering/stage3_benchmark_receipts.py",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_candidate_identity() -> dict[str, object]:
    """Create a repeatable source/environment identity, never an approval."""
    import_evidence = import_probe.inspect_observation()
    if import_evidence.get("status") != "VERIFIED_CORE_ADAPTER_SCORER_NO_FIT":
        raise BenchmarkContractError("fresh no-fit Core adapter/scorer evidence is required")
    manifest_path = SCOPE / "manifest.json"
    lock_path = SCOPE / "pylock.toml"
    requirements_path = SCOPE / "requirements.in"
    if (not manifest_path.is_file() or not lock_path.is_file()
            or not requirements_path.is_file()):
        raise BenchmarkContractError("pinned Core execution environment closure is incomplete")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if canonical_digest(manifest) != import_probe.SCOPE_DIGEST:
        raise BenchmarkContractError("Core execution environment digest differs from import evidence")
    sources = {path: _sha256(ROOT / path) for path in SOURCE_CLOSURE}
    if sources["backend/automl/v6/v6_mainline.py"] != import_evidence["mainline_source_sha256"]:
        raise BenchmarkContractError("candidate Mainline source differs from fresh import evidence")
    payload: dict[str, object] = {
        "schema": "vixana.stage3.b0-core-production-candidate/1",
        "candidate_id": "VIXANA_CORE_STAGE3_B0_MAINLINE_CURRENT",
        "status": "IDENTITY_BOUND_REVIEW_REQUIRED_NOT_QUALIFIED",
        "source_closure_sha256": sources,
        "environment": {
            "scope": "core_execution",
            "scope_digest": import_probe.SCOPE_DIGEST,
            "manifest_sha256": _sha256(manifest_path),
            "lock_sha256": _sha256(lock_path),
            "requirements_sha256": _sha256(requirements_path),
            "package_count": len(manifest["packages"]),
            "target": manifest["target"],
            "qualification": "MAINLINE_IMPORT_ONLY_ADAPTER_OBJECTIVE_UNVERIFIED",
        },
        "adapter_contract": {
            "registry_source": "backend/automl/v6/learner_adapters.py",
            "per_fit_identity_source": "registered WorkloadAuthorization.planned_fits",
            "runtime_objective_flow": "SYNTHETIC_SCORER_KERNEL_VERIFIED_FULL_WORKER_FLOW_UNVERIFIED",
        },
        "resource_policy": {
            "source": "backend/automl/v6/gate6_resources.py",
            "binding": "EXACT_REGISTERED_GATE6_POLICY_DIGEST_REQUIRED",
            "approved_policy_digest": None,
            "approval_status": "PENDING_OWNER_AND_SCIENCE_DECISION",
        },
        "prediction_export": {
            "source": "backend/automl/v6/v6_mainline_prediction_export.py",
            "result_contract_source": "backend/automl/v6/v6_mainline_contracts.py",
            "successful_mainline_state": "PENDING_EXTERNAL_VALIDATION",
            "terminal_benchmark_success": "REQUIRES_CUSTODY_SCORING_AND_COMPLETE_RECEIPT",
        },
        "gate6_registration": {
            "registration_method": "Gate6ExecutionAuthority.register_execution_commitment",
            "mainline_consumption_method": "Gate6ExecutionAuthority.require_registered_real_handoff",
            "durable_ordered_receipts_required": True,
            "implicit_registration": False,
        },
        "evidence": {
            "mainline_import_observation_digest": import_evidence["digest"],
            "dataset_content_access": False,
            "fit_called": False,
            "prediction_generated": False,
            "worker_launched": False,
            "physical_fit_authority": 0,
        },
        "historical_candidate_pin": "PRESERVED_NOT_REWRITTEN",
        "source_review": "REQUIRED_BEFORE_RUNTIME_OR_OBJECTIVE_CLAIMS",
        "execution_qualification": "NOT_ESTABLISHED_BY_IMPORT_ONLY_EVIDENCE",
    }
    return {**payload, "digest": canonical_digest(payload)}


def inspect_candidate_identity() -> dict[str, object]:
    try:
        record = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkContractError("Core production candidate identity record is missing or invalid") from exc
    expected = build_candidate_identity()
    if record != expected:
        raise BenchmarkContractError("Core production candidate identity does not match current source/evidence")
    return record


def main() -> int:
    if Path.cwd().resolve() != ROOT:
        raise SystemExit("candidate identity builder must run from the main repository")
    record = build_candidate_identity()
    OUTPUT.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": record["status"], "digest": record["digest"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
