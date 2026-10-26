"""Rebuild the current blocked B0 preflight without running a model."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.automl.v6.canonical import canonical_digest

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/benchmark/stage3_b0_direct_gate6_current_preflight.json"
SOURCE = (
    "backend/automl/v6/gate6_resources.py",
    "backend/automl/v6/gate6_os_resources.py",
    "backend/automl/v6/gate6_worker.py",
    "tools/release_engineering/stage3_b0_direct_host_probe.py",
    "tools/release_engineering/build_stage3_b0_direct_probe.py",
)
ARCHIVE = ROOT / "artifacts/stage3_b0_direct_gate6_probe_20261026/vixana_gate6_no_fit_probe.tar"
HISTORICAL = ROOT / "docs/benchmark/stage3_b0_core_first_fit_final_preflight.json"


def build() -> dict[str, object]:
    if not ARCHIVE.is_file():
        raise FileNotFoundError("frozen no-fit probe bundle is absent")
    record: dict[str, object] = {
        "schema": "vixana.stage3.b0-direct-gate6-current-preflight/1",
        "physical_fit_authority": 0,
        "scientific_execution": "NOT_PERFORMED",
        "status": "BLOCKED_FIRST_FIT_AUTHORIZATION",
        "b0_execution_path": "V6MainlineOrchestrator > registered Gate 6 > ScriptedSubprocessCoordinator > CgroupV2Attempt + Gate6SlotReservation > protected worker",
        "stage2_broker_is_b0_entrypoint": False,
        "protected_host_status": "BOUND_MOUNT_RW_DELEGATED_SUBTREE_UNPROVEN_PROBE_FAILED_CLOSED",
        "production_pids_max": None,
        "production_pids_policy_status": "SEPARATE_OWNER_AND_SCIENCE_DECISION_REQUIRED",
        "probe_only_pids_max": 6,
        "probe_bundle_sha256": hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCE},
        "historical_preflight_sha256": hashlib.sha256(HISTORICAL.read_bytes()).hexdigest(),
        "historical_source_pins_reusable": False,
        "legacy_mainline_tests": "PASS_11_TESTS_REGISTERED_TEST_HANDOFF_NO_FIT_DOUBLE",
        "bridge_wheel_fixtures": "EIGHT_SKIPS_IGNORED_WHEELS_ABSENT",
        "remaining_blockers": [
            "delegated_cpu_memory_pids_subtree_control_missing",
            "empirical_bindpaths_boundary_and_delegated_subtree_evidence",
            "owner_security_approval_and_real_protected_no_fit_host_qualification",
            "production_pids_max_policy_approval",
            "formal_dataset_admission",
            "approved_root_seed_and_17_fit_budget",
            "independent_science_review_before_scientific_claims",
            "owner_root_seed_and_registered_resource_policy",
            "genuine_registered_Gate6_workload_authorization",
            "prediction_custody_and_scoring_authority",
        ],
    }
    record["digest"] = canonical_digest(record)
    return record


def main() -> None:
    if Path.cwd().resolve() != ROOT:
        raise SystemExit("build only from the main repository")
    OUTPUT.write_text(json.dumps(build(), sort_keys=True, indent=2) + "\n")
    print(f"{OUTPUT}\nsha256={hashlib.sha256(OUTPUT.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
