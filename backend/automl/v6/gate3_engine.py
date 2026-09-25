"""Scripted Gate 3 caller-to-consumer path; no estimator or statistic is fitted."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from .canonical import canonical_digest, to_primitive
from .manifest import write_json_exclusive
from .preregistration import (
    EvaluationPreregistration,
    ProtectedEvaluationManifest,
)
from .protected_evaluation import (
    ArtifactFreezeReceipt,
    ComparisonEvidence,
    FrozenArtifactDescriptor,
    LockedRefit,
    PromotionDecision,
    ProtectedEvaluationAuthority,
    RefitRecord,
    ScriptedRefitOutcome,
    TerminalEvidence,
    TerminalReport,
)
from .receipts import ProtectedReceiptStore
from .selection import FrozenShortlist


@dataclass(frozen=True, slots=True)
class Gate3ScriptedRequest:
    run_id: str
    preregistration: EvaluationPreregistration
    shortlist: FrozenShortlist
    promotion_evidence: tuple[ComparisonEvidence, ...]
    refit_outcome: ScriptedRefitOutcome
    recovery_artifact: FrozenArtifactDescriptor | None
    terminal_evidence: TerminalEvidence
    output_root: str
    code_identity: str

    def __post_init__(self) -> None:
        if self.run_id != self.preregistration.run_id:
            raise ValueError("Gate 3 request and preregistration run IDs must match")
        if not self.output_root.strip() or not self.code_identity.strip():
            raise ValueError("Gate 3 scripted output root and code identity are required")

    @property
    def scope_digest(self) -> str:
        return canonical_digest(
            {
                "run_id": self.run_id,
                "preregistration": self.preregistration.digest,
                "shortlist": self.shortlist.digest,
                "promotion_evidence": self.promotion_evidence,
                "refit_outcome": self.refit_outcome,
                "recovery_artifact": self.recovery_artifact,
                "terminal_evidence": self.terminal_evidence,
                "code_identity": self.code_identity,
                "workload": WorkloadKind.SCRIPTED_TEST.value,
            }
        )


@dataclass(frozen=True, slots=True)
class Gate3RuntimeEvidence:
    capability: str
    producer: str
    consumer: str
    evidence_digest: str


@dataclass(frozen=True, slots=True)
class Gate3ScriptedResult:
    manifest_digest: str
    manifest_path: str
    promotion_decision: PromotionDecision
    locked_refit: LockedRefit
    refit_record: RefitRecord
    artifact_freeze: ArtifactFreezeReceipt
    terminal_report: TerminalReport
    receipt_store_digest: str
    receipt_paths: tuple[str, ...]
    trace: tuple[Gate3RuntimeEvidence, ...]
    scientific_evidence: bool = False

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


class Gate3ScriptedEngine:
    def __init__(self, guard: ExecutionGuard | None = None) -> None:
        self._guard = guard or ExecutionGuard()

    def execute(
        self,
        request: Gate3ScriptedRequest,
        *,
        authorization: ExecutionAuthorization | None,
    ) -> Gate3ScriptedResult:
        decision = self._guard.require(
            WorkloadKind.SCRIPTED_TEST,
            authorization,
            run_id=request.run_id,
            scope_digest=request.scope_digest,
        )
        run_directory = Path(request.output_root) / request.run_id
        manifest = ProtectedEvaluationManifest(
            run_id=request.run_id,
            preregistration_digest=request.preregistration.digest,
            shortlist_digest=request.shortlist.digest,
            hypothesis_family_digest=request.preregistration.hypothesis_family_digest,
            policy_identities=request.preregistration.policy_identities,
            authorization_decision_id=decision.decision_id,
            authorization_digest=decision.authorization_digest,
            code_identity=request.code_identity,
        )
        manifest_path = run_directory / "protected_evaluation_manifest.json"
        write_json_exclusive(manifest_path, manifest.to_dict())
        store = ProtectedReceiptStore(run_directory, run_id=request.run_id)
        authority = ProtectedEvaluationAuthority(
            run_id=request.run_id,
            receipt_store=store,
            authorization_decision_id=decision.decision_id,
        )
        preregistration_receipt = authority.preregister(
            request.preregistration, request.shortlist
        )
        promotion = authority.consume_promotion(request.promotion_evidence)
        locked = authority.lock_refit()
        refit = authority.record_refit(
            request.refit_outcome,
            recovery_artifact=request.recovery_artifact,
        )
        artifact = request.refit_outcome.artifact or request.recovery_artifact
        if artifact is None:
            raise RuntimeError("scripted refit did not produce a freezable artifact")
        freeze = authority.freeze_artifact(artifact)
        terminal = authority.consume_terminal(request.terminal_evidence)
        receipt_paths = tuple(
            str(
                run_directory
                / "protected_receipts"
                / f"{receipt.sequence:04d}_{receipt.kind.value.lower()}.json"
            )
            for receipt in store.receipts
        )
        trace = (
            Gate3RuntimeEvidence(
                "preregistration",
                "Gate3ScriptedEngine",
                "ProtectedEvaluationAuthority",
                preregistration_receipt.digest,
            ),
            Gate3RuntimeEvidence(
                "one_shot_promotion",
                "ProtectedEvaluationAuthority",
                "LockedRefit",
                promotion.digest,
            ),
            Gate3RuntimeEvidence(
                "locked_refit",
                "ProtectedEvaluationAuthority",
                "ArtifactFreezeReceipt",
                locked.digest,
            ),
            Gate3RuntimeEvidence(
                "artifact_freeze",
                "ProtectedEvaluationAuthority",
                "TerminalReport",
                freeze.frozen_artifact_digest,
            ),
            Gate3RuntimeEvidence(
                "one_shot_terminal",
                "ProtectedEvaluationAuthority",
                "Gate3ScriptedResult",
                terminal.digest,
            ),
        )
        return Gate3ScriptedResult(
            manifest_digest=manifest.digest,
            manifest_path=str(manifest_path),
            promotion_decision=promotion,
            locked_refit=locked,
            refit_record=refit,
            artifact_freeze=freeze,
            terminal_report=terminal,
            receipt_store_digest=store.digest,
            receipt_paths=receipt_paths,
            trace=trace,
        )
