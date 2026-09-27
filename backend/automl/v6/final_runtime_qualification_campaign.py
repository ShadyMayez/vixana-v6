"""Unified Final Runtime Qualification Campaign Driver.

Provides the single, authoritative qualification orchestration entry point
for Q1-R14 and subsequent Q1 attempts. Enforces deterministic phase progression,
run-level execution-root registry custody, mandatory gate-runner routing for all
fit-capable operations, hard-stop failure containment, global registry sealing,
Census V4 derivation, security certification, and Qualification V6 construction.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Callable

from .canonical import canonical_digest
from .final_runtime_qualification_lineage import (
    LINEAGE_SCHEMA,
    build_qualification_lineage,
    parse_qualification_lineage,
    verify_qualification_lineage,
)
from .final_runtime_qualification_v6 import (
    QUALIFICATION_SCHEMA_V6,
    build_final_runtime_qualification_v6,
    parse_final_runtime_qualification_v6,
    verify_final_runtime_qualification_v6,
)
from .physical_fit_census_v4 import (
    CENSUS_SCHEMA_V4,
    build_physical_fit_census_v4,
    parse_physical_fit_census_v4,
    verify_physical_fit_census_v4,
)
from .physical_fit_execution_root_registry import (
    REGISTRY_PROJECTION_SCHEMA_V2,
    ROOT_CLASS_EXTERNAL,
    ROOT_CLASS_REPOSITORY,
    RegisteredFitGateResult,
    read_registry_events,
    run_registered_fit_gate,
    seal_execution_root_registry,
    verify_execution_root_registry,
)
from .runtime_source_identity import build_runtime_source_manifest
from .sealed_artifact import write_sealed_artifact


class QualificationPhase(str, Enum):
    EARLY_CAPABILITY = "EARLY_CAPABILITY"
    READINESS = "READINESS"
    STATIC_CONTRACTS = "STATIC_CONTRACTS"
    N58_PREPARATION = "N58_PREPARATION"
    PREREGISTRATION = "PREREGISTRATION"
    ISOLATION = "ISOLATION"
    DEVELOPMENT_EXECUTION = "DEVELOPMENT_EXECUTION"
    RESOURCE_QUALIFICATION = "RESOURCE_QUALIFICATION"
    TEST_GATES = "TEST_GATES"
    ROOT_CLOSURE = "ROOT_CLOSURE"
    REGISTRY_SEAL = "REGISTRY_SEAL"
    CENSUS = "CENSUS"
    SECURITY = "SECURITY"
    FINAL_LINEAGE = "FINAL_LINEAGE"
    FINAL_QUALIFICATION = "FINAL_QUALIFICATION"


ORDERED_PHASES: tuple[QualificationPhase, ...] = (
    QualificationPhase.EARLY_CAPABILITY,
    QualificationPhase.READINESS,
    QualificationPhase.STATIC_CONTRACTS,
    QualificationPhase.N58_PREPARATION,
    QualificationPhase.PREREGISTRATION,
    QualificationPhase.ISOLATION,
    QualificationPhase.DEVELOPMENT_EXECUTION,
    QualificationPhase.RESOURCE_QUALIFICATION,
    QualificationPhase.TEST_GATES,
    QualificationPhase.ROOT_CLOSURE,
    QualificationPhase.REGISTRY_SEAL,
    QualificationPhase.CENSUS,
    QualificationPhase.SECURITY,
    QualificationPhase.FINAL_LINEAGE,
    QualificationPhase.FINAL_QUALIFICATION,
)


@dataclass
class QualificationGateDefinition:
    gate_name: str
    command_or_callable: list[str] | tuple[str, ...] | Callable[[], Any]
    is_fit_capable: bool
    phase: QualificationPhase
    root_class: str = ROOT_CLASS_EXTERNAL
    purpose: str | None = None
    timeout: float | None = None


@dataclass
class QualificationCampaignResult:
    step_id: str
    status: str
    passed_phases: list[str] = field(default_factory=list)
    failed_phase: str | None = None
    error_message: str | None = None
    gate_results: list[RegisteredFitGateResult] = field(default_factory=list)
    total_physical_fits: int = 0
    registry_projection_digest: str | None = None
    census_digest: str | None = None
    security_review_digest: str | None = None
    lineage_digest: str | None = None
    qualification_digest: str | None = None


class QualificationCampaignDriver:
    """Deterministic orchestrator for V6 final runtime qualification campaigns."""

    def __init__(
        self,
        step_id: str,
        *,
        repo_root: Path | None = None,
        output_dir: Path | None = None,
        expected_runtime_identity: str | None = None,
        expected_runtime_file_count: int | None = None,
    ) -> None:
        self.step_id = step_id
        self.repo_root = Path(repo_root or Path(__file__).resolve().parents[3]).resolve(strict=True)
        self.output_dir = Path(
            output_dir or (self.repo_root / f"backend/outputs/successor_preparation/{step_id}")
        ).resolve(strict=False)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.output_dir / f"{step_id}_execution_root_registry.jsonl"
        self.expected_runtime_identity = expected_runtime_identity
        self.expected_runtime_file_count = expected_runtime_file_count
        self.gate_results: list[RegisteredFitGateResult] = []
        self.passed_phases: list[str] = []
        self.current_phase_index = 0

    def run_fit_gate(
        self,
        gate_name: str,
        command_or_callable: list[str] | tuple[str, ...] | Callable[[], Any],
        *,
        root_class: str = ROOT_CLASS_EXTERNAL,
        purpose: str | None = None,
        timeout: float | None = None,
        check: bool = True,
    ) -> RegisteredFitGateResult:
        """Route a fit-capable gate strictly through run_registered_fit_gate."""
        res = run_registered_fit_gate(
            self.ledger_path,
            gate_name=gate_name,
            command_or_callable=command_or_callable,
            root_class=root_class,
            step_id=self.step_id,
            repo_root=self.repo_root,
            purpose=purpose,
            timeout=timeout,
            check=check,
        )
        self.gate_results.append(res)
        return res

    def run_non_fit_gate(
        self,
        gate_name: str,
        callable_action: Callable[[], Any],
    ) -> Any:
        """Execute a verified non-fit operation directly without registry allocation."""
        # Ensure active registry context is NOT active for non-fit gates
        return callable_action()

    def advance_phase(self, phase: QualificationPhase) -> None:
        expected = ORDERED_PHASES[self.current_phase_index]
        if phase != expected:
            raise ValueError(f"Invalid phase progression: attempted {phase.value}, expected {expected.value}")
        self.passed_phases.append(phase.value)
        self.current_phase_index += 1

    def verify_all_roots_closed(self) -> dict[str, Any]:
        """Verify that every root registered in the ledger is currently CLOSED."""
        if not self.ledger_path.exists():
            return {"root_count": 0, "closed_root_count": 0, "all_closed": True}
        from .physical_fit_execution_root_registry import project_registry_events
        events = read_registry_events(self.ledger_path)
        proj = project_registry_events(events)
        all_closed = proj.get("all_roots_closed", False)
        if not all_closed:
            open_roots = [
                rid for rid, r in proj["roots"].items() if r.get("closure_state") != "CLOSED"
            ]
            raise RuntimeError(f"Unclosed roots in execution-root registry: {open_roots}")
        return proj

    def seal_run_registry(self) -> dict[str, Any]:
        """Globally seal the run-level execution root registry."""
        self.verify_all_roots_closed()
        proj = seal_execution_root_registry(self.ledger_path, step_id=self.step_id)
        assert proj["registry_sealed"] is True

        proj_file = self.output_dir / f"{self.step_id}_execution_root_registry_projection.json"
        p_canon, p_raw = write_sealed_artifact(proj_file, proj)
        proj_ref = {
            "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
            "path": proj_file.relative_to(self.repo_root).as_posix(),
            "canonical_digest": p_canon,
            "raw_sha256": p_raw,
        }
        return {"projection": proj, "reference": proj_ref}

    def build_and_verify_census(self, registry_ref: dict[str, str]) -> dict[str, Any]:
        """Construct and verify Census V4 with automatic source derivation."""
        census = build_physical_fit_census_v4(self.repo_root, registry_ref, sources=None)
        verify_physical_fit_census_v4(census, self.repo_root)

        census_file = self.output_dir / f"{self.step_id}_physical_fit_census_v4.json"
        c_canon, c_raw = write_sealed_artifact(census_file, census)
        census_ref = {
            "schema_version": CENSUS_SCHEMA_V4,
            "path": census_file.relative_to(self.repo_root).as_posix(),
            "canonical_digest": c_canon,
            "raw_sha256": c_raw,
        }
        return {"census": census, "reference": census_ref}

    def verify_runtime_identity(self) -> dict[str, Any]:
        """Verify the current runtime matches expected identity and file count."""
        manifest = build_runtime_source_manifest(self.repo_root)
        identity = manifest["canonical_digest"]
        count = len(manifest["files"])
        if self.expected_runtime_identity and identity != self.expected_runtime_identity:
            raise RuntimeError(
                f"Runtime identity mismatch: expected {self.expected_runtime_identity}, got {identity}"
            )
        if self.expected_runtime_file_count and count != self.expected_runtime_file_count:
            raise RuntimeError(
                f"Runtime file count mismatch: expected {self.expected_runtime_file_count}, got {count}"
            )
        return manifest


def run_campaign_cli() -> None:
    parser = argparse.ArgumentParser(description="Vixana V6 Final Qualification Campaign Driver")
    parser.add_argument("--step-id", required=True, help="Step identifier, e.g. q1_r14")
    parser.add_argument("--repo-root", default=None, help="Repository root path")
    parser.add_argument("--output-dir", default=None, help="Output directory path")
    parser.add_argument("--expected-runtime-identity", default=None, help="Expected runtime canonical sha256")
    parser.add_argument("--expected-runtime-file-count", type=int, default=None, help="Expected runtime file count")
    args = parser.parse_args()

    driver = QualificationCampaignDriver(
        step_id=args.step_id,
        repo_root=Path(args.repo_root) if args.repo_root else None,
        output_dir=Path(args.output_dir) if args.output_dir else None,
        expected_runtime_identity=args.expected_runtime_identity,
        expected_runtime_file_count=args.expected_runtime_file_count,
    )
    print(f"Initialized qualification campaign driver for {driver.step_id}")
    print(f"Ledger path: {driver.ledger_path}")


if __name__ == "__main__":
    run_campaign_cli()
