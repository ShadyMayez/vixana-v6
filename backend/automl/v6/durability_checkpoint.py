"""Durability checkpoint accounting engine for Gate 6 campaigns.

Derives attempt counts and campaign status strictly from authoritative
immutable receipt ledgers on disk, rather than static or formulaic task summaries.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .gate6_authority import Gate6ReceiptKind, Gate6ReceiptLedger
from .gate6_orchestration import get_current_source_identity
from .tier_c_campaign import get_canonical_driver_digest


@dataclass(frozen=True, slots=True)
class DurabilityCheckpointResult:
    checkpoint_num: int
    timestamp_utc: str
    completed_up_to_ordinal: int
    completed_tasks_count: int
    total_physical_attempts_started: int
    total_physical_attempts_finished: int
    total_physical_attempts_success: int
    total_physical_attempts_failed: int
    total_physical_attempts_unfinished: int
    total_fits_consumed: int
    total_model_sends: int
    next_ordinal: int | None
    source_identity: str
    driver_digest: str
    status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_num": self.checkpoint_num,
            "timestamp_utc": self.timestamp_utc,
            "completed_up_to_ordinal": self.completed_up_to_ordinal,
            "completed_tasks_count": self.completed_tasks_count,
            "total_physical_attempts_started": self.total_physical_attempts_started,
            "total_physical_attempts_finished": self.total_physical_attempts_finished,
            "total_physical_attempts_success": self.total_physical_attempts_success,
            "total_physical_attempts_failed": self.total_physical_attempts_failed,
            "total_physical_attempts_unfinished": self.total_physical_attempts_unfinished,
            "total_fits_consumed": self.total_fits_consumed,
            "total_model_sends": self.total_model_sends,
            "next_ordinal": self.next_ordinal,
            "source_identity": self.source_identity,
            "driver_digest": self.driver_digest,
            "status": self.status,
        }


def validate_and_record_durability_checkpoint(
    confirmatory_dir: Path,
    manifest_path: Path,
    checkpoint_num: int,
    completed_up_to_ordinal: int,
    next_ordinal: int | None,
    checkpoints_log_path: Path | None = None,
    expected_source_identity: str | None = None,
    expected_driver_digest: str | None = None,
) -> DurabilityCheckpointResult:
    """Independently verifies durability state and physical fit accounting from ledgers."""
    root_dir = Path(".").resolve()
    cur_source = get_current_source_identity(root_dir)
    cur_driver = get_canonical_driver_digest()

    if expected_source_identity is not None and cur_source != expected_source_identity:
        raise ValueError(f"Source identity drift: expected {expected_source_identity}, got {cur_source}")
    if expected_driver_digest is not None and cur_driver != expected_driver_digest:
        raise ValueError(f"Driver digest drift: expected {expected_driver_digest}, got {cur_driver}")

    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    ordered_task_ids = manifest_data["ordered_task_ids"]

    completed_tasks: list[str] = []
    total_started = 0
    total_finished = 0
    total_success = 0
    total_failed = 0
    total_model_sends = 0

    for ordinal in range(1, completed_up_to_ordinal + 1):
        task_id = str(ordered_task_ids[ordinal - 1])
        task_dir = confirmatory_dir / f"task_{task_id}"
        if not task_dir.is_dir():
            raise FileNotFoundError(f"Completed task directory missing: {task_dir}")

        summary_file = task_dir / "task_execution_summary.json"
        if summary_file.is_file():
            summary = json.loads(summary_file.read_text(encoding="utf-8"))
            total_model_sends += summary.get("model_sends_count", 0)

        # Inspect immutable ledger directly
        ledger_dir = task_dir / "ledger"
        if not ledger_dir.is_dir():
            raise FileNotFoundError(f"Ledger directory missing for task {task_id}")

        t_started = 0
        t_finished = 0
        t_success = 0
        t_failed = 0

        for p in sorted(ledger_dir.glob("*.json")):
            name = p.name
            if "fit_attempt_started" in name:
                t_started += 1
            elif "fit_attempt_finished" in name:
                t_finished += 1
                rec_data = json.loads(p.read_text(encoding="utf-8"))
                outcome = rec_data.get("payload", {}).get("outcome")
                if outcome == "COMPLETED":
                    t_success += 1
                else:
                    t_failed += 1

        if t_started != t_finished:
            raise RuntimeError(
                f"Task {task_id} has unfinished physical attempts: {t_started} started vs {t_finished} finished"
            )

        total_started += t_started
        total_finished += t_finished
        total_success += t_success
        total_failed += t_failed
        completed_tasks.append(task_id)

    total_unfinished = total_started - total_finished

    # Verify next task boundary has zero commitments
    if next_ordinal is not None and next_ordinal <= len(ordered_task_ids):
        next_task_id = str(ordered_task_ids[next_ordinal - 1])
        next_task_dir = confirmatory_dir / f"task_{next_task_id}"
        if next_task_dir.is_dir():
            next_ledger = next_task_dir / "ledger"
            if next_ledger.is_dir():
                next_receipts = list(next_ledger.glob("*.json"))
                if next_receipts:
                    raise RuntimeError(
                        f"Next task ordinal {next_ordinal} (task {next_task_id}) already has ledger receipts!"
                    )

    result = DurabilityCheckpointResult(
        checkpoint_num=checkpoint_num,
        timestamp_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        completed_up_to_ordinal=completed_up_to_ordinal,
        completed_tasks_count=len(completed_tasks),
        total_physical_attempts_started=total_started,
        total_physical_attempts_finished=total_finished,
        total_physical_attempts_success=total_success,
        total_physical_attempts_failed=total_failed,
        total_physical_attempts_unfinished=total_unfinished,
        total_fits_consumed=total_finished,
        total_model_sends=total_model_sends,
        next_ordinal=next_ordinal,
        source_identity=cur_source,
        driver_digest=cur_driver,
        status="PASSED",
    )

    if checkpoints_log_path is not None:
        with open(checkpoints_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(result.to_dict()) + "\n")

    return result
