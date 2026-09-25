"""Persisted, restart-safe Gate 5 run custody."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .gate5_types import (
    ArchitectureDispatchPlan,
    MigrationReceipt,
    dispatch_plan_from_dict,
    migration_receipt_from_dict,
)
from .manifest import write_json_exclusive


GATE5_CUSTODY_SCHEMA_VERSION = "vixana.v6.persisted-run-custody/1.0"
GATE5_CUSTODY_FILENAME = "gate5_custody.json"


def _custody_path(value: str | None) -> str | None:
    if value is None:
        return None
    path = Path(value)
    if ".." in path.parts or not path.parts:
        raise ValueError("Gate 5 custody paths must be canonical and traversal-free")
    return path.as_posix()


@dataclass(frozen=True, slots=True)
class PersistedGate5Custody:
    run_id: str
    receipt: MigrationReceipt
    dispatch_plan: ArchitectureDispatchPlan
    dataset_relative_path: str
    final_test_relative_path: str | None
    context_relative_paths: tuple[str, ...]
    forced_hypotheses: tuple[dict[str, Any], ...] | None
    improvement_note: str
    governance_enabled: bool
    schema_version: str = GATE5_CUSTODY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != GATE5_CUSTODY_SCHEMA_VERSION:
            raise ValueError("unsupported Gate 5 custody schema")
        if self.run_id != self.receipt.run_id or self.run_id != self.dispatch_plan.run_id:
            raise ValueError("persisted custody run identity differs")
        if self.dispatch_plan.admission_receipt_digest != self.receipt.digest:
            raise ValueError("persisted custody receipt and plan are detached")
        _custody_path(self.dataset_relative_path)
        _custody_path(self.final_test_relative_path)
        normalized_context = tuple(_custody_path(path) for path in self.context_relative_paths)
        if normalized_context != self.context_relative_paths:
            raise ValueError("persisted context paths are not canonical")
        if not isinstance(self.governance_enabled, bool):
            raise ValueError("persisted governance mode is not canonical")
        if self.governance_enabled is not self.dispatch_plan.input_contract.governance_enabled:
            raise ValueError("persisted governance mode differs from admission")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["custody_digest"] = self.digest
        return payload

    def execution_payload(self, run_dir: Path) -> dict[str, Any]:
        contract = self.dispatch_plan.input_contract
        def materialized_path(value: str) -> Path:
            path = Path(value)
            return path if path.is_absolute() else run_dir / path

        return {
            "run_id": self.run_id,
            "csv_path": materialized_path(self.dataset_relative_path),
            "target_col": contract.target_column,
            "task_type_override": None if contract.task_type == "auto" else contract.task_type,
            "goal_metric": contract.goal_metric,
            "requested_max_minutes": contract.requested_max_minutes,
            "max_minutes": contract.execution_max_minutes,
            "forced_hypotheses": (
                None
                if self.forced_hypotheses is None
                else [dict(item) for item in self.forced_hypotheses]
            ),
            "improvement_note": self.improvement_note,
            "final_test_path": (
                None
                if self.final_test_relative_path is None
                else materialized_path(self.final_test_relative_path)
            ),
            "context_input_paths": tuple(
                materialized_path(path) for path in self.context_relative_paths
            ),
            "resource_policy_identity": contract.resource_policy_identity,
            "split_input_policy_identity": contract.split_input_policy_identity,
            "governance_enabled": self.governance_enabled,
        }


def write_gate5_custody(run_dir: Path, custody: PersistedGate5Custody) -> Path:
    path = run_dir / GATE5_CUSTODY_FILENAME
    write_json_exclusive(path, custody.to_dict())
    return path


def load_gate5_custody(run_dir: Path, *, run_id: str) -> PersistedGate5Custody:
    path = run_dir / GATE5_CUSTODY_FILENAME
    if not path.is_file():
        raise ValueError("persisted Gate 5 custody is missing")
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError("persisted Gate 5 custody is malformed")
    receipt_raw = raw.get("receipt")
    plan_raw = raw.get("dispatch_plan")
    if not isinstance(receipt_raw, Mapping) or not isinstance(plan_raw, Mapping):
        raise ValueError("persisted Gate 5 receipt or dispatch plan is missing")
    hypotheses_raw = raw.get("forced_hypotheses")
    if hypotheses_raw is not None and not isinstance(hypotheses_raw, list):
        raise ValueError("persisted Gate 5 hypotheses are malformed")
    governance_enabled = raw.get("governance_enabled")
    if not isinstance(governance_enabled, bool):
        raise ValueError("persisted Gate 5 governance mode is malformed")
    custody = PersistedGate5Custody(
        run_id=str(raw["run_id"]),
        receipt=migration_receipt_from_dict(receipt_raw),
        dispatch_plan=dispatch_plan_from_dict(plan_raw),
        dataset_relative_path=str(raw["dataset_relative_path"]),
        final_test_relative_path=(
            None
            if raw.get("final_test_relative_path") is None
            else str(raw["final_test_relative_path"])
        ),
        context_relative_paths=tuple(str(path) for path in raw.get("context_relative_paths", ())),
        forced_hypotheses=(
            None
            if hypotheses_raw is None
            else tuple(dict(item) for item in hypotheses_raw)
        ),
        improvement_note=str(raw.get("improvement_note", "")),
        governance_enabled=governance_enabled,
        schema_version=str(raw.get("schema_version", "")),
    )
    if custody.run_id != run_id:
        raise ValueError("persisted Gate 5 custody belongs to another run")
    if raw.get("custody_digest") != custody.digest:
        raise ValueError("persisted Gate 5 custody digest differs")
    return custody
