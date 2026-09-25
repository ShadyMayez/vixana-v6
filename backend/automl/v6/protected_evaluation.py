"""Gate 3 protected-evaluation authority and reporting-only outcomes."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from .canonical import canonical_digest
from .contracts import CompletionState, EvaluationScope
from .lineage import RowSetIdentity
from .policies import MultiplicityMethod
from .preregistration import (
    EffectiveSampleSizeSource,
    EffectDirection,
    EvaluationPreregistration,
    RefitRecoveryPolicy,
    SampleUnit,
)
from .receipts import ProtectedReceipt, ProtectedReceiptStore, ReceiptKind
from .selection import FrozenShortlist


PROTECTED_EVALUATION_SCHEMA_VERSION = "vixana.v6.protected-evaluation/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


class ProtectedEvaluationState(str, Enum):
    UNREGISTERED = "UNREGISTERED"
    PREREGISTERED = "PREREGISTERED"
    PROMOTION_CONSUMED = "PROMOTION_CONSUMED"
    PROMOTION_DECIDED = "PROMOTION_DECIDED"
    REFIT_LOCKED = "REFIT_LOCKED"
    REFIT_RECORDED = "REFIT_RECORDED"
    ARTIFACT_FROZEN = "ARTIFACT_FROZEN"
    TERMINAL_CONSUMED = "TERMINAL_CONSUMED"
    TERMINAL_REPORTED = "TERMINAL_REPORTED"
    FINALIZED = "FINALIZED"


class PromotionSupportStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    UNRESOLVED = "UNRESOLVED"


class ScriptedRefitStatus(str, Enum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class RefitRecordStatus(str, Enum):
    COMPLETED = "COMPLETED"
    RECOVERED_PREFIT = "RECOVERED_PREFIT"
    FAILED = "FAILED"


class ProtectedEvaluationError(RuntimeError):
    def __init__(self, reason_code: str, detail: str) -> None:
        super().__init__(f"{reason_code}: {detail}")
        self.reason_code = reason_code
        self.detail = detail


@dataclass(frozen=True, slots=True)
class ComparisonEvidence:
    comparison_id: str
    challenger_id: str
    incumbent_id: str
    promotion_partition_digest: str
    promotion_row_set_digest: str
    promotion_ordered_row_digest: str
    incumbent_artifact_digest: str
    challenger_artifact_digest: str
    metric_digest: str
    effect_direction: EffectDirection
    effect_estimate: float
    uncertainty_kind: str
    uncertainty_value: float
    ci_lower: float
    ci_upper: float
    confidence_level: float
    raw_p_value: float
    comparison_design_digest: str
    sample_unit: SampleUnit
    observed_sample_count: int
    effective_sample_size: float | None
    effective_sample_size_source: EffectiveSampleSizeSource
    method_id: str
    method_config_digest: str
    assumptions: tuple[str, ...]
    source_evidence_digests: tuple[str, ...]
    schema_version: str = PROTECTED_EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.comparison_id,
                self.challenger_id,
                self.incumbent_id,
                self.uncertainty_kind,
                self.method_id,
            )
        ):
            raise ValueError("comparison evidence identities are required")
        for label, value in (
            ("Promotion partition", self.promotion_partition_digest),
            ("Promotion rows", self.promotion_row_set_digest),
            ("Promotion ordered rows", self.promotion_ordered_row_digest),
            ("incumbent artifact", self.incumbent_artifact_digest),
            ("challenger artifact", self.challenger_artifact_digest),
            ("comparison metric", self.metric_digest),
            ("comparison design", self.comparison_design_digest),
            ("comparison method config", self.method_config_digest),
            *(
                ("comparison source evidence", digest)
                for digest in self.source_evidence_digests
            ),
        ):
            _require_digest(value, label)
        numeric = (
            self.effect_estimate,
            self.uncertainty_value,
            self.ci_lower,
            self.ci_upper,
            self.confidence_level,
            self.raw_p_value,
        )
        if any(not math.isfinite(value) for value in numeric):
            raise ValueError("comparison numerical evidence must be finite")
        if self.uncertainty_value < 0.0:
            raise ValueError("comparison uncertainty cannot be negative")
        if self.ci_lower > self.effect_estimate or self.effect_estimate > self.ci_upper:
            raise ValueError("comparison confidence interval must contain the estimate")
        if not 0.0 < self.confidence_level < 1.0:
            raise ValueError("comparison confidence level must be in (0, 1)")
        if not 0.0 <= self.raw_p_value <= 1.0:
            raise ValueError("comparison raw p-value must be in [0, 1]")
        if self.observed_sample_count <= 1:
            raise ValueError("comparison evidence requires more than one observed unit")
        if self.effective_sample_size is None:
            if self.effective_sample_size_source is not EffectiveSampleSizeSource.NOT_APPLICABLE:
                raise ValueError("missing effective sample size cannot claim an external source")
        elif (
            not math.isfinite(self.effective_sample_size)
            or self.effective_sample_size <= 0.0
            or self.effective_sample_size_source
            is not EffectiveSampleSizeSource.EXTERNAL_EVALUATOR
        ):
            raise ValueError(
                "effective sample size must be positive and externally supplied"
            )
        if not self.assumptions or any(not value.strip() for value in self.assumptions):
            raise ValueError("comparison assumptions must be explicit")
        if len(set(self.assumptions)) != len(self.assumptions):
            raise ValueError("comparison assumptions must be unique")
        if not self.source_evidence_digests:
            raise ValueError("comparison evidence requires source identities")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AdjustedComparison:
    comparison_id: str
    challenger_id: str
    raw_p_value: float
    adjusted_p_value: float
    effect_estimate: float
    ci_lower: float
    ci_upper: float
    status: PromotionSupportStatus
    evidence_digest: str


@dataclass(frozen=True, slots=True)
class PromotionDecision:
    decision_id: str
    hypothesis_family_digest: str
    promotion_partition_digest: str
    promotion_row_set_digest: str
    promotion_ordered_row_digest: str
    incumbent_artifact_digest: str
    challenger_artifact_digests: tuple[tuple[str, str], ...]
    comparison_evidence_digests: tuple[tuple[str, str], ...]
    comparisons: tuple[AdjustedComparison, ...]
    selected_candidate_id: str
    retained_incumbent: bool
    schema_version: str = PROTECTED_EVALUATION_SCHEMA_VERSION

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class LockedRefit:
    lock_id: str
    selected_candidate_id: str
    recipe_digest: str
    permitted_training_rows: RowSetIdentity
    forbidden_terminal_rows_digest: str
    promotion_decision_digest: str
    recovery_policy: RefitRecoveryPolicy
    schema_version: str = PROTECTED_EVALUATION_SCHEMA_VERSION

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FrozenArtifactDescriptor:
    artifact_id: str
    candidate_id: str
    recipe_digest: str
    learner_artifact_digests: tuple[str, ...]
    preprocessing_state_digests: tuple[str, ...]
    ensemble_weights: tuple[tuple[str, float], ...]
    calibration_state_digest: str | None
    feature_schema_digest: str
    class_order: tuple[str, ...]
    permitted_training_rows: RowSetIdentity
    fit_lineage_digests: tuple[str, ...]
    configuration_digest: str
    schema_version: str = PROTECTED_EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.artifact_id.strip() or not self.candidate_id.strip():
            raise ValueError("frozen artifact and candidate identities are required")
        required_digests = (
            self.recipe_digest,
            self.feature_schema_digest,
            self.configuration_digest,
            *self.learner_artifact_digests,
            *self.preprocessing_state_digests,
            *self.fit_lineage_digests,
        )
        if not self.learner_artifact_digests or not self.preprocessing_state_digests:
            raise ValueError("frozen artifact requires learner and preprocessing state")
        if not self.fit_lineage_digests:
            raise ValueError("frozen artifact requires fit lineage identities")
        if any(_SHA256_RE.fullmatch(value) is None for value in required_digests):
            raise ValueError("frozen artifact identities must be SHA-256 digests")
        if self.calibration_state_digest is not None:
            _require_digest(self.calibration_state_digest, "calibration state")
        if not self.ensemble_weights:
            raise ValueError("frozen artifact requires explicit ensemble weights")
        member_ids = [member_id for member_id, _weight in self.ensemble_weights]
        if any(not member_id.strip() for member_id in member_ids):
            raise ValueError("ensemble member identities cannot be blank")
        if len(member_ids) != len(set(member_ids)):
            raise ValueError("ensemble member identities must be unique")
        if any(weight < 0.0 or not math.isfinite(weight) for _member, weight in self.ensemble_weights):
            raise ValueError("ensemble weights must be finite and non-negative")
        if abs(sum(weight for _member, weight in self.ensemble_weights) - 1.0) > 1e-12:
            raise ValueError("ensemble weights must sum to one")
        if len(set(self.class_order)) != len(self.class_order):
            raise ValueError("artifact class order must be unique")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ScriptedRefitOutcome:
    status: ScriptedRefitStatus
    candidate_id: str
    recipe_digest: str
    training_rows: RowSetIdentity
    artifact: FrozenArtifactDescriptor | None
    reason_code: str

    def __post_init__(self) -> None:
        if not self.candidate_id.strip() or not self.reason_code.strip():
            raise ValueError("scripted refit outcome requires identities and reason")
        _require_digest(self.recipe_digest, "scripted refit recipe")
        if self.status is ScriptedRefitStatus.COMPLETED and self.artifact is None:
            raise ValueError("completed scripted refit requires an artifact")
        if self.status is ScriptedRefitStatus.FAILED and self.artifact is not None:
            raise ValueError("failed scripted refit cannot carry a new artifact")


@dataclass(frozen=True, slots=True)
class RefitRecord:
    status: RefitRecordStatus
    lock_digest: str
    artifact_digest: str | None
    completion_state: CompletionState
    reason_code: str

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ArtifactFreezeReceipt:
    frozen_artifact_digest: str
    refit_record_digest: str
    receipt_digest: str


@dataclass(frozen=True, slots=True)
class TerminalEvidence:
    artifact_digest: str
    terminal_partition_digest: str
    terminal_row_set_digest: str
    terminal_ordered_row_digest: str
    metric_digest: str
    prediction_block_digest: str
    reported_score: float
    schema_version: str = PROTECTED_EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for label, value in (
            ("Terminal artifact", self.artifact_digest),
            ("Terminal partition", self.terminal_partition_digest),
            ("Terminal rows", self.terminal_row_set_digest),
            ("Terminal ordered rows", self.terminal_ordered_row_digest),
            ("Terminal metric", self.metric_digest),
            ("Terminal predictions", self.prediction_block_digest),
        ):
            _require_digest(value, label)
        if not math.isfinite(self.reported_score):
            raise ValueError("Terminal reported score must be finite")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class TerminalReport:
    report_id: str
    frozen_artifact_digest: str
    terminal_partition_digest: str
    terminal_row_set_digest: str
    terminal_ordered_row_digest: str
    metric_digest: str
    prediction_block_digest: str
    reported_score: float
    access_receipt_digest: str
    completion_state: CompletionState
    evidence_scope: EvaluationScope = EvaluationScope.TERMINAL
    scientific_evidence: bool = False
    schema_version: str = PROTECTED_EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.report_id.startswith("terminal_report_"):
            raise ValueError("Terminal report requires a reporting-only identity")
        if self.scientific_evidence:
            raise ValueError("scripted Gate 3 reports cannot claim scientific evidence")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class ProtectedEvaluationAuthority:
    """Single legal transition authority for Search -> Promotion -> Terminal."""

    def __init__(
        self,
        *,
        run_id: str,
        receipt_store: ProtectedReceiptStore,
        authorization_decision_id: str,
    ) -> None:
        self._run_id = run_id
        self._store = receipt_store
        self._authorization_decision_id = authorization_decision_id
        self._state = ProtectedEvaluationState.UNREGISTERED
        self._preregistration: EvaluationPreregistration | None = None
        self._shortlist: FrozenShortlist | None = None
        self._promotion_decision: PromotionDecision | None = None
        self._locked_refit: LockedRefit | None = None
        self._refit_record: RefitRecord | None = None
        self._pending_artifact: FrozenArtifactDescriptor | None = None
        self._frozen_artifact: FrozenArtifactDescriptor | None = None

    @property
    def state(self) -> ProtectedEvaluationState:
        return self._state

    @property
    def receipts(self) -> tuple[ProtectedReceipt, ...]:
        return self._store.receipts

    def preregister(
        self,
        preregistration: EvaluationPreregistration,
        shortlist: FrozenShortlist,
    ) -> ProtectedReceipt:
        self._require_state(ProtectedEvaluationState.UNREGISTERED)
        if preregistration.run_id != self._run_id:
            raise ProtectedEvaluationError("RUN_MISMATCH", "preregistration belongs to another run")
        self._validate_shortlist_commitment(preregistration, shortlist)
        receipt = self._append(
            ReceiptKind.PREREGISTRATION,
            {"preregistration": preregistration.digest, "shortlist": shortlist.digest},
            bindings=(
                ("preregistration_digest", preregistration.digest),
                ("shortlist_digest", shortlist.digest),
            ),
        )
        self._preregistration = preregistration
        self._shortlist = shortlist
        self._state = ProtectedEvaluationState.PREREGISTERED
        return receipt

    def consume_promotion(
        self,
        evidence: tuple[ComparisonEvidence, ...],
    ) -> PromotionDecision:
        self._require_state(ProtectedEvaluationState.PREREGISTERED)
        preregistration = self._required_preregistration()

        # Receipt-first is deliberate: access remains consumed if validation fails.
        self._append(
            ReceiptKind.PROMOTION_ACCESS,
            {
                "preregistration": preregistration.digest,
                "shortlist": self._required_shortlist().digest,
                "hypothesis_family": preregistration.hypothesis_family_digest,
                "promotion_partition": preregistration.partition(
                    EvaluationScope.PROMOTION
                ).digest,
            },
            bindings=_promotion_custody_bindings(preregistration),
        )
        self._state = ProtectedEvaluationState.PROMOTION_CONSUMED
        try:
            decision = _promotion_decision(preregistration, evidence)
        except Exception as exc:
            self._append(
                ReceiptKind.PROMOTION_EVIDENCE_REJECTED,
                {
                    "submitted_evidence": canonical_digest(evidence),
                    "reason": type(exc).__name__,
                },
                bindings=(
                    ("submitted_evidence_digest", canonical_digest(evidence)),
                    (
                        "reason_code",
                        exc.reason_code
                        if isinstance(exc, ProtectedEvaluationError)
                        else type(exc).__name__,
                    ),
                ),
            )
            raise
        self._append(
            ReceiptKind.PROMOTION_DECISION,
            decision,
            bindings=(
                *_promotion_custody_bindings(preregistration),
                *(
                    (f"comparison_evidence:{comparison_id}", evidence_digest)
                    for comparison_id, evidence_digest
                    in decision.comparison_evidence_digests
                ),
                ("promotion_decision_digest", decision.digest),
            ),
        )
        self._promotion_decision = decision
        self._state = ProtectedEvaluationState.PROMOTION_DECIDED
        return decision

    def lock_refit(self) -> LockedRefit:
        self._require_state(ProtectedEvaluationState.PROMOTION_DECIDED)
        preregistration = self._required_preregistration()
        decision = self._required_promotion_decision()
        candidate = preregistration.candidate(decision.selected_candidate_id)
        search = preregistration.partition(EvaluationScope.SEARCH)
        promotion = preregistration.partition(EvaluationScope.PROMOTION)
        terminal = preregistration.partition(EvaluationScope.TERMINAL)
        permitted_rows = RowSetIdentity.from_rows(
            (*search.rows.row_ids, *promotion.rows.row_ids)
        )
        payload = {
            "candidate": candidate.candidate_id,
            "recipe": candidate.recipe_digest,
            "training_rows": permitted_rows.digest,
            "terminal_rows": terminal.rows.digest,
            "decision": decision.digest,
            "recovery": preregistration.refit_policy.recovery_policy.value,
        }
        locked = LockedRefit(
            lock_id=f"refit_lock_{canonical_digest(payload)[:20]}",
            selected_candidate_id=candidate.candidate_id,
            recipe_digest=candidate.recipe_digest,
            permitted_training_rows=permitted_rows,
            forbidden_terminal_rows_digest=terminal.rows.digest,
            promotion_decision_digest=decision.digest,
            recovery_policy=preregistration.refit_policy.recovery_policy,
        )
        self._append(
            ReceiptKind.REFIT_LOCK,
            locked,
            bindings=(
                ("promotion_decision_digest", decision.digest),
                ("selected_candidate_id", candidate.candidate_id),
                ("recipe_digest", candidate.recipe_digest),
                ("permitted_training_rows_digest", permitted_rows.digest),
                ("forbidden_terminal_rows_digest", terminal.rows.digest),
            ),
        )
        self._locked_refit = locked
        self._state = ProtectedEvaluationState.REFIT_LOCKED
        return locked

    def record_refit(
        self,
        outcome: ScriptedRefitOutcome,
        *,
        recovery_artifact: FrozenArtifactDescriptor | None = None,
    ) -> RefitRecord:
        self._require_state(ProtectedEvaluationState.REFIT_LOCKED)
        locked = self._required_locked_refit()
        preregistration = self._required_preregistration()
        if outcome.candidate_id != locked.selected_candidate_id:
            raise ProtectedEvaluationError("REFIT_CANDIDATE_MUTATED", "refit changed candidate")
        if outcome.recipe_digest != locked.recipe_digest:
            raise ProtectedEvaluationError("REFIT_RECIPE_MUTATED", "refit changed recipe")
        if outcome.training_rows != locked.permitted_training_rows:
            raise ProtectedEvaluationError(
                "REFIT_MEMBERSHIP_MISMATCH",
                "refit membership must be exactly Search plus Promotion",
            )

        artifact: FrozenArtifactDescriptor | None = None
        if outcome.status is ScriptedRefitStatus.COMPLETED:
            assert outcome.artifact is not None
            self._validate_artifact_against_lock(outcome.artifact, locked)
            artifact = outcome.artifact
            record_status = RefitRecordStatus.COMPLETED
            completion = CompletionState.COMPLETED
            reason = "SCRIPTED_REFIT_COMPLETED"
        elif locked.recovery_policy is RefitRecoveryPolicy.RETAIN_PREFIT_ARTIFACT:
            if recovery_artifact is None:
                raise ProtectedEvaluationError(
                    "RECOVERY_ARTIFACT_REQUIRED",
                    "declared prefit recovery requires the committed artifact",
                )
            candidate = preregistration.candidate(locked.selected_candidate_id)
            if recovery_artifact.digest != candidate.recovery_artifact_digest:
                raise ProtectedEvaluationError(
                    "RECOVERY_ARTIFACT_MISMATCH",
                    "recovery artifact differs from the preregistered prefit artifact",
                )
            search_rows = preregistration.partition(EvaluationScope.SEARCH).rows
            if recovery_artifact.permitted_training_rows != search_rows:
                raise ProtectedEvaluationError(
                    "RECOVERY_MEMBERSHIP_MISMATCH",
                    "prefit recovery artifact must remain Search-only",
                )
            artifact = recovery_artifact
            record_status = RefitRecordStatus.RECOVERED_PREFIT
            completion = CompletionState.COMPLETED_DEGRADED
            reason = outcome.reason_code
        else:
            if recovery_artifact is not None:
                raise ProtectedEvaluationError(
                    "UNDECLARED_RECOVERY",
                    "recovery artifact is forbidden by preregistration",
                )
            record_status = RefitRecordStatus.FAILED
            completion = CompletionState.INCOMPLETE_FINALIZATION
            reason = outcome.reason_code

        record = RefitRecord(
            status=record_status,
            lock_digest=locked.digest,
            artifact_digest=artifact.digest if artifact is not None else None,
            completion_state=completion,
            reason_code=reason,
        )
        refit_bindings = [
            ("refit_lock_digest", locked.digest),
            ("completion_state", completion.value),
            ("reason_code", reason),
        ]
        if artifact is not None:
            refit_bindings.append(("artifact_digest", artifact.digest))
        self._append(
            ReceiptKind.REFIT_OUTCOME,
            record,
            bindings=tuple(refit_bindings),
        )
        self._refit_record = record
        self._pending_artifact = artifact
        self._state = ProtectedEvaluationState.REFIT_RECORDED
        return record

    def freeze_artifact(
        self, artifact: FrozenArtifactDescriptor
    ) -> ArtifactFreezeReceipt:
        self._require_state(ProtectedEvaluationState.REFIT_RECORDED)
        if self._pending_artifact is None or self._refit_record is None:
            raise ProtectedEvaluationError(
                "NO_FREEZABLE_ARTIFACT", "refit did not produce a recoverable artifact"
            )
        if artifact.digest != self._pending_artifact.digest:
            raise ProtectedEvaluationError(
                "ARTIFACT_MUTATED_BEFORE_FREEZE",
                "freeze identity differs from the recorded refit outcome",
            )
        receipt = self._append(
            ReceiptKind.ARTIFACT_FREEZE,
            {
                "artifact": artifact.digest,
                "refit_record": self._refit_record.digest,
            },
            bindings=(
                ("frozen_artifact_digest", artifact.digest),
                ("refit_record_digest", self._refit_record.digest),
                ("recipe_digest", artifact.recipe_digest),
                ("training_rows_digest", artifact.permitted_training_rows.digest),
                ("configuration_digest", artifact.configuration_digest),
            ),
        )
        self._frozen_artifact = artifact
        self._state = ProtectedEvaluationState.ARTIFACT_FROZEN
        return ArtifactFreezeReceipt(
            frozen_artifact_digest=artifact.digest,
            refit_record_digest=self._refit_record.digest,
            receipt_digest=receipt.digest,
        )

    def consume_terminal(self, evidence: TerminalEvidence) -> TerminalReport:
        self._require_state(ProtectedEvaluationState.ARTIFACT_FROZEN)
        preregistration = self._required_preregistration()
        artifact = self._required_frozen_artifact()
        access_receipt = self._append(
            ReceiptKind.TERMINAL_ACCESS,
            {
                "artifact": artifact.digest,
                "partition": preregistration.partition(EvaluationScope.TERMINAL).digest,
            },
            bindings=_terminal_custody_bindings(preregistration, artifact),
        )
        self._state = ProtectedEvaluationState.TERMINAL_CONSUMED
        try:
            self._validate_terminal_evidence(evidence, artifact, preregistration)
        except Exception as exc:
            self._append(
                ReceiptKind.TERMINAL_EVIDENCE_REJECTED,
                {"submitted_evidence": evidence.digest, "reason": type(exc).__name__},
                bindings=(
                    ("submitted_evidence_digest", evidence.digest),
                    (
                        "reason_code",
                        exc.reason_code
                        if isinstance(exc, ProtectedEvaluationError)
                        else type(exc).__name__,
                    ),
                ),
            )
            raise
        completion = (
            self._refit_record.completion_state
            if self._refit_record is not None
            else CompletionState.FAILED
        )
        report = TerminalReport(
            report_id=f"terminal_report_{evidence.digest[:20]}",
            frozen_artifact_digest=artifact.digest,
            terminal_partition_digest=evidence.terminal_partition_digest,
            terminal_row_set_digest=evidence.terminal_row_set_digest,
            terminal_ordered_row_digest=evidence.terminal_ordered_row_digest,
            metric_digest=evidence.metric_digest,
            prediction_block_digest=evidence.prediction_block_digest,
            reported_score=evidence.reported_score,
            access_receipt_digest=access_receipt.digest,
            completion_state=completion,
        )
        self._append(
            ReceiptKind.TERMINAL_REPORT,
            report,
            bindings=(
                *_terminal_custody_bindings(preregistration, artifact),
                ("terminal_evidence_digest", evidence.digest),
                ("terminal_prediction_block_digest", evidence.prediction_block_digest),
                ("terminal_access_receipt_digest", access_receipt.digest),
                ("terminal_report_digest", report.digest),
            ),
        )
        self._state = ProtectedEvaluationState.TERMINAL_REPORTED
        self._append(
            ReceiptKind.FINALIZED,
            {"terminal_report": report.digest},
            bindings=(("terminal_report_digest", report.digest),),
        )
        self._state = ProtectedEvaluationState.FINALIZED
        return report

    @classmethod
    def replay(
        cls,
        *,
        preregistration: EvaluationPreregistration,
        shortlist: FrozenShortlist,
        receipt_store: ProtectedReceiptStore,
        authorization_decision_id: str,
    ) -> "ProtectedEvaluationAuthority":
        authority = cls(
            run_id=preregistration.run_id,
            receipt_store=receipt_store,
            authorization_decision_id=authorization_decision_id,
        )
        authority._validate_shortlist_commitment(preregistration, shortlist)
        receipts = receipt_store.receipts
        if not receipts:
            return authority
        expected_first = canonical_digest(
            {"preregistration": preregistration.digest, "shortlist": shortlist.digest}
        )
        if receipts[0].kind is not ReceiptKind.PREREGISTRATION:
            raise ValueError("protected receipt chain does not begin with preregistration")
        if receipts[0].payload_digest != expected_first:
            raise ValueError("receipt chain belongs to another preregistration")
        for receipt in receipts:
            if receipt.authorization_decision_id != authorization_decision_id:
                raise ValueError("receipt chain uses another authorization decision")
        _validate_replayed_custody(preregistration, receipts)
        authority._state = _replay_state(receipts)
        authority._preregistration = preregistration
        authority._shortlist = shortlist
        return authority

    def _validate_shortlist_commitment(
        self,
        preregistration: EvaluationPreregistration,
        shortlist: FrozenShortlist,
    ) -> None:
        if shortlist.evaluation_scope is not EvaluationScope.SEARCH:
            raise ProtectedEvaluationError("SHORTLIST_SCOPE", "shortlist is not Search evidence")
        if shortlist.digest != preregistration.shortlist_digest:
            raise ProtectedEvaluationError("SHORTLIST_MUTATED", "shortlist digest changed")
        if shortlist.metric_digest != preregistration.metric_digest:
            raise ProtectedEvaluationError("METRIC_MUTATED", "shortlist metric changed")
        committed_ids = tuple(candidate.candidate_id for candidate in preregistration.candidates)
        if set(committed_ids) != set(shortlist.candidate_ids):
            raise ProtectedEvaluationError("CANDIDATE_FAMILY_MUTATED", "candidate set changed")
        evidence = dict(zip(shortlist.candidate_ids, shortlist.evidence_digests, strict=True))
        if any(
            evidence[candidate.candidate_id] != candidate.search_evidence_digest
            for candidate in preregistration.candidates
        ):
            raise ProtectedEvaluationError("SEARCH_EVIDENCE_MUTATED", "Search evidence changed")
        shortlist_policy_identity = dict(preregistration.policy_identities)["shortlist"]
        if not shortlist_policy_identity.endswith(f":{shortlist.policy_digest}"):
            raise ProtectedEvaluationError("SHORTLIST_POLICY_MUTATED", "shortlist policy changed")

    def _validate_artifact_against_lock(
        self,
        artifact: FrozenArtifactDescriptor,
        locked: LockedRefit,
    ) -> None:
        if artifact.candidate_id != locked.selected_candidate_id:
            raise ProtectedEvaluationError("ARTIFACT_CANDIDATE_MISMATCH", "artifact changed candidate")
        if artifact.recipe_digest != locked.recipe_digest:
            raise ProtectedEvaluationError("ARTIFACT_RECIPE_MISMATCH", "artifact changed recipe")
        if artifact.permitted_training_rows != locked.permitted_training_rows:
            raise ProtectedEvaluationError(
                "ARTIFACT_TRAINING_MISMATCH", "artifact training membership changed"
            )
        if artifact.permitted_training_rows.digest == locked.forbidden_terminal_rows_digest:
            raise ProtectedEvaluationError("TERMINAL_LEAKAGE", "artifact trained on Terminal")

    @staticmethod
    def _validate_terminal_evidence(
        evidence: TerminalEvidence,
        artifact: FrozenArtifactDescriptor,
        preregistration: EvaluationPreregistration,
    ) -> None:
        terminal = preregistration.partition(EvaluationScope.TERMINAL)
        if evidence.artifact_digest != artifact.digest:
            raise ProtectedEvaluationError("TERMINAL_ARTIFACT_MISMATCH", "Terminal used another artifact")
        if evidence.terminal_partition_digest != terminal.digest:
            raise ProtectedEvaluationError("TERMINAL_PARTITION_MISMATCH", "Terminal partition changed")
        if evidence.terminal_row_set_digest != terminal.rows.digest:
            raise ProtectedEvaluationError("TERMINAL_ROWS_MISMATCH", "Terminal rows changed")
        if evidence.terminal_ordered_row_digest != terminal.ordered_rows.digest:
            raise ProtectedEvaluationError(
                "TERMINAL_ROW_ORDER_MISMATCH", "Terminal row ordering changed"
            )
        if evidence.metric_digest != preregistration.metric_digest:
            raise ProtectedEvaluationError("TERMINAL_METRIC_MISMATCH", "Terminal metric changed")

    def _append(
        self,
        kind: ReceiptKind,
        payload: object,
        *,
        bindings: tuple[tuple[str, str], ...] = (),
    ) -> ProtectedReceipt:
        return self._store.append(
            kind,
            payload=payload,
            bindings=bindings,
            authorization_decision_id=self._authorization_decision_id,
        )

    def _require_state(self, expected: ProtectedEvaluationState) -> None:
        if self._state is not expected:
            raise ProtectedEvaluationError(
                "INVALID_PROTECTED_TRANSITION",
                f"expected {expected.value}, found {self._state.value}",
            )

    def _required_preregistration(self) -> EvaluationPreregistration:
        if self._preregistration is None:
            raise AssertionError("preregistration state is missing")
        return self._preregistration

    def _required_promotion_decision(self) -> PromotionDecision:
        if self._promotion_decision is None:
            raise AssertionError("Promotion decision state is missing")
        return self._promotion_decision

    def _required_shortlist(self) -> FrozenShortlist:
        if self._shortlist is None:
            raise AssertionError("shortlist state is missing")
        return self._shortlist

    def _required_locked_refit(self) -> LockedRefit:
        if self._locked_refit is None:
            raise AssertionError("locked refit state is missing")
        return self._locked_refit

    def _required_frozen_artifact(self) -> FrozenArtifactDescriptor:
        if self._frozen_artifact is None:
            raise AssertionError("frozen artifact state is missing")
        return self._frozen_artifact


def _promotion_decision(
    preregistration: EvaluationPreregistration,
    evidence: tuple[ComparisonEvidence, ...],
) -> PromotionDecision:
    expected_ids = tuple(hypothesis.comparison_id for hypothesis in preregistration.hypotheses)
    supplied_ids = tuple(item.comparison_id for item in evidence)
    if len(supplied_ids) != len(set(supplied_ids)):
        raise ProtectedEvaluationError("DUPLICATE_COMPARISON", "comparison evidence is duplicated")
    if set(supplied_ids) != set(expected_ids):
        raise ProtectedEvaluationError(
            "HYPOTHESIS_FAMILY_MISMATCH",
            "Promotion evidence must exactly match the preregistered family",
        )
    evidence_by_id = {item.comparison_id: item for item in evidence}
    promotion = preregistration.partition(EvaluationScope.PROMOTION)
    design = preregistration.comparison_design
    for hypothesis in preregistration.hypotheses:
        item = evidence_by_id[hypothesis.comparison_id]
        if item.challenger_id != hypothesis.challenger_id or item.incumbent_id != hypothesis.incumbent_id:
            raise ProtectedEvaluationError("HYPOTHESIS_IDENTITY_MISMATCH", "comparison pipeline changed")
        if item.metric_digest != preregistration.metric_digest:
            raise ProtectedEvaluationError("COMPARISON_METRIC_MISMATCH", "comparison metric changed")
        if item.effect_direction is not hypothesis.effect_direction:
            raise ProtectedEvaluationError(
                "EFFECT_DIRECTION_MISMATCH", "comparison effect orientation changed"
            )
        if item.promotion_partition_digest != promotion.digest:
            raise ProtectedEvaluationError(
                "PROMOTION_PARTITION_MISMATCH", "comparison used another partition"
            )
        if item.promotion_row_set_digest != promotion.rows.digest:
            raise ProtectedEvaluationError(
                "PROMOTION_ROWS_MISMATCH", "comparison used another row membership"
            )
        if item.promotion_ordered_row_digest != promotion.ordered_rows.digest:
            raise ProtectedEvaluationError(
                "PROMOTION_ROW_ORDER_MISMATCH", "comparison used another row ordering"
            )
        incumbent = preregistration.candidate(hypothesis.incumbent_id)
        challenger = preregistration.candidate(hypothesis.challenger_id)
        if item.incumbent_artifact_digest != incumbent.promotion_artifact_digest:
            raise ProtectedEvaluationError(
                "INCUMBENT_ARTIFACT_MISMATCH",
                "comparison used another incumbent artifact",
            )
        if item.challenger_artifact_digest != challenger.promotion_artifact_digest:
            raise ProtectedEvaluationError(
                "CHALLENGER_ARTIFACT_MISMATCH",
                "comparison used another challenger artifact",
            )
        if item.method_id != preregistration.comparison_method_id:
            raise ProtectedEvaluationError("COMPARISON_METHOD_MISMATCH", "comparison method changed")
        if item.method_config_digest != preregistration.comparison_config_digest:
            raise ProtectedEvaluationError("COMPARISON_CONFIG_MISMATCH", "comparison config changed")
        if item.assumptions != preregistration.comparison_assumptions:
            raise ProtectedEvaluationError("COMPARISON_ASSUMPTIONS_MISMATCH", "assumptions changed")
        if item.confidence_level != preregistration.confidence_level:
            raise ProtectedEvaluationError("CONFIDENCE_LEVEL_MISMATCH", "confidence level changed")
        if item.comparison_design_digest != design.digest:
            raise ProtectedEvaluationError(
                "COMPARISON_DESIGN_MISMATCH", "comparison design changed"
            )
        if item.sample_unit is not design.sample_unit:
            raise ProtectedEvaluationError(
                "SAMPLE_UNIT_MISMATCH", "comparison sample-unit semantics changed"
            )
        if item.observed_sample_count != design.observed_sample_count:
            raise ProtectedEvaluationError(
                "SAMPLE_COUNT_MISMATCH", "comparison sample count changed"
            )
        if design.require_effective_sample_size:
            if item.effective_sample_size is None:
                raise ProtectedEvaluationError(
                    "EFFECTIVE_SAMPLE_SIZE_REQUIRED",
                    "preregistered design requires an external effective sample size",
                )
            if (
                item.effective_sample_size_source
                is not design.effective_sample_size_source
            ):
                raise ProtectedEvaluationError(
                    "EFFECTIVE_SAMPLE_SOURCE_MISMATCH",
                    "effective sample size source changed",
                )
            if (
                design.expected_effective_sample_size is not None
                and item.effective_sample_size != design.expected_effective_sample_size
            ):
                raise ProtectedEvaluationError(
                    "EFFECTIVE_SAMPLE_SIZE_MISMATCH",
                    "effective sample size differs from its commitment",
                )
        elif item.effective_sample_size is not None:
            raise ProtectedEvaluationError(
                "UNEXPECTED_EFFECTIVE_SAMPLE_SIZE",
                "design did not preregister an effective sample size",
            )

    adjusted = _adjust_p_values(
        preregistration.multiplicity_method,
        tuple(evidence_by_id[comparison_id] for comparison_id in expected_ids),
    )
    comparisons: list[AdjustedComparison] = []
    supported: list[tuple[float, str]] = []
    hypothesis_by_id = {
        hypothesis.comparison_id: hypothesis for hypothesis in preregistration.hypotheses
    }
    for comparison_id in expected_ids:
        item = evidence_by_id[comparison_id]
        hypothesis = hypothesis_by_id[comparison_id]
        adjusted_p = adjusted[comparison_id]
        favorable = _is_favorable(item, hypothesis.effect_direction, hypothesis.null_effect)
        status = (
            PromotionSupportStatus.SUPPORTED
            if adjusted_p <= preregistration.alpha and favorable
            else PromotionSupportStatus.UNRESOLVED
        )
        comparisons.append(
            AdjustedComparison(
                comparison_id=comparison_id,
                challenger_id=item.challenger_id,
                raw_p_value=item.raw_p_value,
                adjusted_p_value=adjusted_p,
                effect_estimate=item.effect_estimate,
                ci_lower=item.ci_lower,
                ci_upper=item.ci_upper,
                status=status,
                evidence_digest=item.digest,
            )
        )
        if status is PromotionSupportStatus.SUPPORTED:
            directional_effect = (
                -item.effect_estimate
                if hypothesis.effect_direction is EffectDirection.FAVOR_LOWER
                else item.effect_estimate
            )
            supported.append((-directional_effect, item.challenger_id))

    if supported:
        supported.sort()
        selected = supported[0][1]
        retained = False
    else:
        selected = preregistration.incumbent_id
        retained = True
    payload = {
        "family": preregistration.hypothesis_family_digest,
        "comparisons": tuple(comparisons),
        "selected": selected,
        "retained_incumbent": retained,
    }
    return PromotionDecision(
        decision_id=f"promotion_decision_{canonical_digest(payload)[:20]}",
        hypothesis_family_digest=preregistration.hypothesis_family_digest,
        promotion_partition_digest=promotion.digest,
        promotion_row_set_digest=promotion.rows.digest,
        promotion_ordered_row_digest=promotion.ordered_rows.digest,
        incumbent_artifact_digest=preregistration.candidate(
            preregistration.incumbent_id
        ).promotion_artifact_digest,
        challenger_artifact_digests=tuple(
            (
                hypothesis.challenger_id,
                preregistration.candidate(
                    hypothesis.challenger_id
                ).promotion_artifact_digest,
            )
            for hypothesis in preregistration.hypotheses
        ),
        comparison_evidence_digests=tuple(
            (comparison_id, evidence_by_id[comparison_id].digest)
            for comparison_id in expected_ids
        ),
        comparisons=tuple(comparisons),
        selected_candidate_id=selected,
        retained_incumbent=retained,
    )


def _adjust_p_values(
    method: MultiplicityMethod,
    evidence: tuple[ComparisonEvidence, ...],
) -> dict[str, float]:
    if method is MultiplicityMethod.NONE_SINGLE_COMPARISON:
        if len(evidence) > 1:
            raise ProtectedEvaluationError(
                "MULTIPLICITY_FAMILY_MISMATCH", "single comparison received a family"
            )
        return {item.comparison_id: item.raw_p_value for item in evidence}
    ordered = sorted(evidence, key=lambda item: (item.raw_p_value, item.comparison_id))
    total = len(ordered)
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for index, item in enumerate(ordered):
        candidate = min(1.0, (total - index) * item.raw_p_value)
        running_max = max(running_max, candidate)
        adjusted[item.comparison_id] = running_max
    return adjusted


def _is_favorable(
    evidence: ComparisonEvidence,
    direction: EffectDirection,
    null_effect: float,
) -> bool:
    if direction is EffectDirection.FAVOR_HIGHER:
        return evidence.effect_estimate > null_effect and evidence.ci_lower > null_effect
    return evidence.effect_estimate < null_effect and evidence.ci_upper < null_effect


def _promotion_custody_bindings(
    preregistration: EvaluationPreregistration,
) -> tuple[tuple[str, str], ...]:
    promotion = preregistration.partition(EvaluationScope.PROMOTION)
    incumbent = preregistration.candidate(preregistration.incumbent_id)
    challengers = tuple(
        (f"challenger_artifact:{hypothesis.challenger_id}", preregistration.candidate(
            hypothesis.challenger_id
        ).promotion_artifact_digest)
        for hypothesis in preregistration.hypotheses
    )
    return (
        ("preregistration_digest", preregistration.digest),
        ("shortlist_digest", preregistration.shortlist_digest),
        ("hypothesis_family_digest", preregistration.hypothesis_family_digest),
        ("promotion_partition_digest", promotion.digest),
        ("promotion_row_set_digest", promotion.rows.digest),
        ("promotion_ordered_row_digest", promotion.ordered_rows.digest),
        ("incumbent_artifact_digest", incumbent.promotion_artifact_digest),
        *challengers,
    )


def _terminal_custody_bindings(
    preregistration: EvaluationPreregistration,
    artifact: FrozenArtifactDescriptor,
) -> tuple[tuple[str, str], ...]:
    terminal = preregistration.partition(EvaluationScope.TERMINAL)
    return (
        ("preregistration_digest", preregistration.digest),
        ("frozen_artifact_digest", artifact.digest),
        ("terminal_partition_digest", terminal.digest),
        ("terminal_row_set_digest", terminal.rows.digest),
        ("terminal_ordered_row_digest", terminal.ordered_rows.digest),
        ("terminal_metric_digest", preregistration.metric_digest),
    )


def _validate_replayed_custody(
    preregistration: EvaluationPreregistration,
    receipts: tuple[ProtectedReceipt, ...],
) -> None:
    expected_promotion = dict(_promotion_custody_bindings(preregistration))
    terminal = preregistration.partition(EvaluationScope.TERMINAL)
    frozen_artifact_digest: str | None = None
    for receipt in receipts:
        bindings = dict(receipt.bindings)
        if receipt.kind in {
            ReceiptKind.PROMOTION_ACCESS,
            ReceiptKind.PROMOTION_DECISION,
        }:
            if any(bindings.get(name) != value for name, value in expected_promotion.items()):
                raise ValueError("Promotion receipt custody differs from preregistration")
            if receipt.kind is ReceiptKind.PROMOTION_DECISION:
                comparison_keys = {
                    f"comparison_evidence:{hypothesis.comparison_id}"
                    for hypothesis in preregistration.hypotheses
                }
                if not comparison_keys.issubset(bindings):
                    raise ValueError("Promotion decision receipt lacks comparison evidence")
        elif receipt.kind is ReceiptKind.ARTIFACT_FREEZE:
            frozen_artifact_digest = bindings.get("frozen_artifact_digest")
            if frozen_artifact_digest is None:
                raise ValueError("artifact-freeze receipt lacks the frozen artifact")
        elif receipt.kind in {ReceiptKind.TERMINAL_ACCESS, ReceiptKind.TERMINAL_REPORT}:
            expected_terminal = {
                "preregistration_digest": preregistration.digest,
                "terminal_partition_digest": terminal.digest,
                "terminal_row_set_digest": terminal.rows.digest,
                "terminal_ordered_row_digest": terminal.ordered_rows.digest,
                "terminal_metric_digest": preregistration.metric_digest,
                "frozen_artifact_digest": frozen_artifact_digest,
            }
            if frozen_artifact_digest is None or any(
                bindings.get(name) != value
                for name, value in expected_terminal.items()
            ):
                raise ValueError("Terminal receipt custody differs from frozen commitments")


def _replay_state(receipts: Iterable[ProtectedReceipt]) -> ProtectedEvaluationState:
    state = ProtectedEvaluationState.UNREGISTERED
    transitions = {
        (ProtectedEvaluationState.UNREGISTERED, ReceiptKind.PREREGISTRATION): ProtectedEvaluationState.PREREGISTERED,
        (ProtectedEvaluationState.PREREGISTERED, ReceiptKind.PROMOTION_ACCESS): ProtectedEvaluationState.PROMOTION_CONSUMED,
        (ProtectedEvaluationState.PROMOTION_CONSUMED, ReceiptKind.PROMOTION_EVIDENCE_REJECTED): ProtectedEvaluationState.PROMOTION_CONSUMED,
        (ProtectedEvaluationState.PROMOTION_CONSUMED, ReceiptKind.PROMOTION_DECISION): ProtectedEvaluationState.PROMOTION_DECIDED,
        (ProtectedEvaluationState.PROMOTION_DECIDED, ReceiptKind.REFIT_LOCK): ProtectedEvaluationState.REFIT_LOCKED,
        (ProtectedEvaluationState.REFIT_LOCKED, ReceiptKind.REFIT_OUTCOME): ProtectedEvaluationState.REFIT_RECORDED,
        (ProtectedEvaluationState.REFIT_RECORDED, ReceiptKind.ARTIFACT_FREEZE): ProtectedEvaluationState.ARTIFACT_FROZEN,
        (ProtectedEvaluationState.ARTIFACT_FROZEN, ReceiptKind.TERMINAL_ACCESS): ProtectedEvaluationState.TERMINAL_CONSUMED,
        (ProtectedEvaluationState.TERMINAL_CONSUMED, ReceiptKind.TERMINAL_EVIDENCE_REJECTED): ProtectedEvaluationState.TERMINAL_CONSUMED,
        (ProtectedEvaluationState.TERMINAL_CONSUMED, ReceiptKind.TERMINAL_REPORT): ProtectedEvaluationState.TERMINAL_REPORTED,
        (ProtectedEvaluationState.TERMINAL_REPORTED, ReceiptKind.FINALIZED): ProtectedEvaluationState.FINALIZED,
    }
    for receipt in receipts:
        try:
            state = transitions[(state, receipt.kind)]
        except KeyError as exc:
            raise ValueError(
                f"illegal protected receipt transition: {state.value} -> {receipt.kind.value}"
            ) from exc
    return state


def _require_digest(value: str, label: str) -> None:
    if _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{label} identity must be a SHA-256 digest")
