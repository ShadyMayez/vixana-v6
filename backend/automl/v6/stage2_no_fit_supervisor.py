"""Explicitly simulated Stage 2 supervisor for no-launch integration evidence.

No TrialExecutionToken is imported, minted, consumed or represented here.
The decision proves only deterministic plan admission under a test authority.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .canonical import canonical_digest
from .stage2_execution_contract import Stage2ExecutionPlan, Stage2PlanError, validate_stage2_plan


class Stage2NoFitSupervisor:
    def __init__(self, journal_path: Path):
        self.journal_path = Path(journal_path)
        if self.journal_path.is_symlink():
            raise FileExistsError("Stage 2 no-fit journal cannot be symlinked")
        if self.journal_path.parent.is_symlink():
            raise ValueError("Stage 2 no-fit journal parent cannot be a symlink")
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        self._seen: set[str] = set()
        if self.journal_path.exists():
            if not self.journal_path.is_file():
                raise ValueError("Stage 2 no-fit journal must be regular")
            for line in self.journal_path.read_text().splitlines():
                event = json.loads(line)
                if event.get("event") == "PLAN_ACCEPTED_TEST_ONLY":
                    decision = event.get("decision", {})
                    digest = decision.get("plan_digest")
                    if (not isinstance(digest, str) or digest in self._seen
                            or decision.get("decision_digest") != canonical_digest({
                                key: value for key, value in decision.items() if key != "decision_digest"
                            })):
                        raise Stage2PlanError("No-fit journal has invalid or duplicate decision")
                    self._seen.add(digest)

    def _append(self, record: dict[str, Any]) -> None:
        payload = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
        flags = os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.journal_path, flags, 0o600)
        try:
            data = payload.encode("utf-8")
            while data:
                data = data[os.write(fd, data):]
            os.fsync(fd)
        finally:
            os.close(fd)

    def decide(self, plan: Stage2ExecutionPlan) -> dict[str, Any]:
        validate_stage2_plan(plan)
        if plan.digest in self._seen:
            raise Stage2PlanError("Test-only plan replay rejected")
        decision = {
            "schema_version": "vixana.v6.stage2-test-decision/1",
            "authority_kind": "SIMULATED_NO_FIT_TEST_AUTHORITY",
            "plan_digest": plan.digest,
            "decision": "AUTHORIZE_NON_FITTING_SENTINEL_ONLY",
            "native_launch_authorized": False,
            "genuine_token_issued": False,
            "genuine_token_consumed": False,
            "fit_operations_authorized": {kind: 0 for kind in plan.planned_fit_operations},
        }
        decision["decision_digest"] = canonical_digest(decision)
        self._append({"event": "PLAN_ACCEPTED_TEST_ONLY", "decision": decision})
        self._seen.add(plan.digest)
        return decision

    def run_sentinel(self, plan: Stage2ExecutionPlan, decision: dict[str, Any],
                     prepared_request: dict[str, Any] | None = None) -> tuple[dict[str, Any], bytes]:
        validate_stage2_plan(plan)
        if prepared_request is not None:
            from .stage2_worker_child import verify_stage2_no_fit_request
            checked = verify_stage2_no_fit_request(prepared_request)
            if checked.digest != plan.digest:
                raise Stage2PlanError("Simulated child boundary saw another plan")
        if (decision.get("authority_kind") != "SIMULATED_NO_FIT_TEST_AUTHORITY"
                or decision.get("plan_digest") != plan.digest
                or decision.get("decision") != "AUTHORIZE_NON_FITTING_SENTINEL_ONLY"
                or decision.get("native_launch_authorized") is not False
                or decision.get("decision_digest") != canonical_digest({k: v for k, v in decision.items() if k != "decision_digest"})):
            raise Stage2PlanError("No-fit decision mismatch")
        prediction = {
            "schema_version": "vixana.v6.stage2-sentinel-prediction/1",
            "execution_kind": "NON_FITTING_SENTINEL",
            "plan_digest": plan.digest,
            "val_row_ids": list(plan.val_row_ids),
            "class_order": list(plan.class_order),
            "y_pred": ["0"] * len(plan.val_row_ids),
            "y_proba": [[0.5, 0.5] for _ in plan.val_row_ids],
            "fitted_state_digest": None,
        }
        prediction_bytes = json.dumps(prediction, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        receipt = {
            "schema_version": "vixana.v6.stage2-sentinel-receipt/1",
            "execution_kind": "NON_FITTING_SENTINEL",
            "authority_kind": "SIMULATED_NO_FIT_TEST_AUTHORITY",
            "plan_digest": plan.digest,
            "decision_digest": decision["decision_digest"],
            "prediction_sha256": hashlib.sha256(prediction_bytes).hexdigest(),
            "val_row_ids": list(plan.val_row_ids),
            "class_order": list(plan.class_order),
            "model_constructed": False,
            "model_fitted": False,
            "native_worker_launched": False,
            "genuine_token_issued": False,
            "genuine_token_consumed": False,
            "fit_operations": {kind: 0 for kind in plan.planned_fit_operations},
        }
        receipt["receipt_digest"] = canonical_digest(receipt)
        self._append({"event": "SENTINEL_COMPLETED", "receipt": receipt})
        return receipt, prediction_bytes


def verify_no_fit_sentinel(plan: Stage2ExecutionPlan, decision: dict[str, Any],
                           receipt: dict[str, Any], prediction_bytes: bytes) -> None:
    validate_stage2_plan(plan)
    if (decision.get("authority_kind") != "SIMULATED_NO_FIT_TEST_AUTHORITY"
            or decision.get("native_launch_authorized") is not False
            or decision.get("genuine_token_issued") is not False
            or decision.get("genuine_token_consumed") is not False
            or decision.get("decision_digest") != canonical_digest({k: v for k, v in decision.items() if k != "decision_digest"})):
        raise Stage2PlanError("Sentinel decision is not a verified test-only refusal")
    if (receipt.get("receipt_digest") != canonical_digest({k: v for k, v in receipt.items() if k != "receipt_digest"})
            or receipt.get("plan_digest") != plan.digest
            or receipt.get("decision_digest") != decision.get("decision_digest")
            or receipt.get("prediction_sha256") != hashlib.sha256(prediction_bytes).hexdigest()
            or receipt.get("execution_kind") != "NON_FITTING_SENTINEL"
            or receipt.get("val_row_ids") != list(plan.val_row_ids)
            or receipt.get("class_order") != list(plan.class_order)):
        raise Stage2PlanError("Sentinel receipt or prediction bytes mismatch")
    if any(receipt.get(name) is not False for name in (
        "model_constructed", "model_fitted", "native_worker_launched", "genuine_token_issued", "genuine_token_consumed",
    )) or any(receipt.get("fit_operations", {}).values()):
        raise Stage2PlanError("Sentinel claimed a forbidden physical operation")
    pred = json.loads(prediction_bytes)
    if (pred.get("plan_digest") != plan.digest
            or pred.get("val_row_ids") != list(plan.val_row_ids)
            or pred.get("class_order") != list(plan.class_order)
            or len(pred.get("y_pred", ())) != len(plan.val_row_ids)
            or len(pred.get("y_proba", ())) != len(plan.val_row_ids)):
        raise Stage2PlanError("Sentinel row/class/prediction alignment mismatch")
