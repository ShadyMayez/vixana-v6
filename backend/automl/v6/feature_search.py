"""Agent-blind scripted feature evaluation and deterministic Search beam."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .canonical import canonical_digest
from .contracts import MetricDirection
from .feature_programs import FeatureExecutionEvidence
from .gate4_policies import FeatureEvaluationPolicy, FeatureRankingRule
from .gate4_receipts import Gate4ReceiptKind, Gate4ReceiptStore
from .gate4_types import EvaluationOutcome, ExecutionOutcome


FEATURE_EVALUATION_SCHEMA_VERSION = "vixana.v6.feature-evaluation/1.0"


@dataclass(frozen=True, slots=True)
class FeatureEvaluationRequest:
    evaluation_id: str
    proposal_id: str
    execution_evidence_digest: str
    compiled_artifact_digest: str
    search_context_digest: str
    search_membership_digest: str
    dataset_digest: str
    schema_digest: str
    baseline_recipe_digest: str
    metric_id: str
    metric_direction: MetricDirection
    evaluation_method_id: str
    evaluation_config_digest: str
    fidelity_id: str
    resource_regime_digest: str
    exclusion_lineage_digest: str | None
    complexity_units: int
    requested_resource_units: int
    schema_version: str = FEATURE_EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.evaluation_id.strip() or not self.proposal_id.strip():
            raise ValueError("feature evaluation identities are required")
        digests = (
            self.execution_evidence_digest,
            self.compiled_artifact_digest,
            self.search_context_digest,
            self.search_membership_digest,
            self.dataset_digest,
            self.schema_digest,
            self.baseline_recipe_digest,
            self.evaluation_config_digest,
            self.resource_regime_digest,
        )
        if any(len(value) != 64 for value in digests):
            raise ValueError("feature evaluation custody fields must be SHA-256 digests")
        if self.exclusion_lineage_digest is not None and len(self.exclusion_lineage_digest) != 64:
            raise ValueError("feature exclusion lineage must use a SHA-256 identity")
        if not self.metric_id.strip() or not self.evaluation_method_id.strip() or not self.fidelity_id.strip():
            raise ValueError("feature evaluation method fields are required")
        if self.complexity_units < 0 or self.requested_resource_units < 0:
            raise ValueError("feature complexity and resource units cannot be negative")

    @property
    def comparability_key(self) -> tuple[str, ...]:
        return (
            self.search_context_digest,
            self.search_membership_digest,
            self.dataset_digest,
            self.schema_digest,
            self.baseline_recipe_digest,
            self.metric_id,
            self.metric_direction.value,
            self.evaluation_method_id,
            self.evaluation_config_digest,
            self.fidelity_id,
            self.resource_regime_digest,
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FeatureEvaluationEvidence:
    request_digest: str
    proposal_id: str
    execution_evidence_digest: str
    outcome: EvaluationOutcome
    comparability_key_digest: str
    score: float | None
    standard_error: float | None
    consumed_resource_units: int
    reason_code: str
    scientific_evidence: bool = False
    schema_version: str = FEATURE_EVALUATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.outcome is EvaluationOutcome.SCORED:
            if self.score is None or not math.isfinite(self.score):
                raise ValueError("scored feature evidence requires a finite score")
            if self.standard_error is not None and (
                not math.isfinite(self.standard_error) or self.standard_error < 0
            ):
                raise ValueError("feature uncertainty must be finite and non-negative")
        elif self.score is not None or self.standard_error is not None:
            raise ValueError("failed or timed-out features are not invented numbers")
        if self.consumed_resource_units < 0:
            raise ValueError("consumed feature resources cannot be negative")
        if self.scientific_evidence:
            raise ValueError("Gate 4 scripted evaluation is not scientific evidence")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ScriptedEvaluationOutcome:
    proposal_id: str
    outcome: EvaluationOutcome
    score: float | None = None
    standard_error: float | None = None
    consumed_resource_units: int = 0
    reason_code: str = "SCRIPTED"


class ScriptedFeatureEvaluator:
    """Supplies fake outcomes while preserving exact execution custody."""

    def __init__(self, outcomes: tuple[ScriptedEvaluationOutcome, ...]) -> None:
        self._outcomes = {outcome.proposal_id: outcome for outcome in outcomes}
        if len(self._outcomes) != len(outcomes):
            raise ValueError("scripted feature outcomes require unique proposal IDs")

    def evaluate(
        self,
        request: FeatureEvaluationRequest,
        execution: FeatureExecutionEvidence,
    ) -> FeatureEvaluationEvidence:
        if execution.digest != request.execution_evidence_digest:
            raise ValueError("evaluation request belongs to another execution artifact")
        if execution.compiled_artifact_digest != request.compiled_artifact_digest:
            raise ValueError("evaluation compiled-artifact custody mismatch")
        if execution.outcome is not ExecutionOutcome.EXECUTED:
            return FeatureEvaluationEvidence(
                request_digest=request.digest,
                proposal_id=request.proposal_id,
                execution_evidence_digest=execution.digest,
                outcome=EvaluationOutcome.REJECTED,
                comparability_key_digest=canonical_digest(request.comparability_key),
                score=None,
                standard_error=None,
                consumed_resource_units=0,
                reason_code="EXECUTION_NOT_SCOREABLE",
            )
        scripted = self._outcomes.get(request.proposal_id)
        if scripted is None:
            return FeatureEvaluationEvidence(
                request_digest=request.digest,
                proposal_id=request.proposal_id,
                execution_evidence_digest=execution.digest,
                outcome=EvaluationOutcome.REJECTED,
                comparability_key_digest=canonical_digest(request.comparability_key),
                score=None,
                standard_error=None,
                consumed_resource_units=0,
                reason_code="NO_SCRIPTED_EVALUATION_OUTCOME",
            )
        return FeatureEvaluationEvidence(
            request_digest=request.digest,
            proposal_id=request.proposal_id,
            execution_evidence_digest=execution.digest,
            outcome=scripted.outcome,
            comparability_key_digest=canonical_digest(request.comparability_key),
            score=scripted.score,
            standard_error=scripted.standard_error,
            consumed_resource_units=scripted.consumed_resource_units,
            reason_code=scripted.reason_code,
        )


@dataclass(frozen=True, slots=True)
class BeamEntry:
    proposal_id: str
    evaluation_evidence_digest: str
    score: float
    standard_error: float | None
    complexity_units: int
    resource_units: int

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FeatureBeamState:
    beam_id: str
    policy_digest: str
    comparability_key_digest: str | None
    entries: tuple[BeamEntry, ...]
    cpu_incumbent_id: str
    cpu_incumbent_digest: str
    sequence: int

    def __post_init__(self) -> None:
        if len(self.entries) > 3:
            raise ValueError("Gate 4 feature beam cannot exceed width three")
        if any(entry.proposal_id == self.cpu_incumbent_id for entry in self.entries):
            raise ValueError("the no-agent CPU incumbent stays outside the feature beam")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class BeamTransition:
    previous_beam_digest: str
    incoming_evidence_digest: str
    ranking_policy_digest: str
    retained_proposal_ids: tuple[str, ...]
    dropped_proposal_ids: tuple[str, ...]
    resulting_beam: FeatureBeamState

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class FeatureSearchAuthority:
    """Owns feature-beam retention only; it cannot mutate the CPU incumbent."""

    def __init__(
        self,
        *,
        policy: FeatureEvaluationPolicy,
        cpu_incumbent_id: str,
        cpu_incumbent_digest: str,
        receipt_store: Gate4ReceiptStore | None = None,
    ) -> None:
        if len(cpu_incumbent_digest) != 64:
            raise ValueError("CPU incumbent requires an immutable identity")
        self._policy = policy
        self._receipts = receipt_store
        seed = {
            "policy": policy.digest,
            "cpu_incumbent": (cpu_incumbent_id, cpu_incumbent_digest),
        }
        self._state = FeatureBeamState(
            beam_id=f"feature_beam_{canonical_digest(seed)[:20]}",
            policy_digest=policy.digest,
            comparability_key_digest=None,
            entries=(),
            cpu_incumbent_id=cpu_incumbent_id,
            cpu_incumbent_digest=cpu_incumbent_digest,
            sequence=0,
        )
        self._transitions: list[BeamTransition] = []

    @property
    def state(self) -> FeatureBeamState:
        return self._state

    @property
    def transitions(self) -> tuple[BeamTransition, ...]:
        return tuple(self._transitions)

    def consider(
        self,
        request: FeatureEvaluationRequest,
        evidence: FeatureEvaluationEvidence,
    ) -> BeamTransition:
        if evidence.request_digest != request.digest:
            raise ValueError("feature evidence belongs to another evaluation request")
        expected_comparability = canonical_digest(request.comparability_key)
        if evidence.comparability_key_digest != expected_comparability:
            raise ValueError("feature evidence comparability identity is inconsistent")
        previous = self._state
        entries = list(previous.entries)
        incoming_entry: BeamEntry | None = None
        if evidence.outcome is EvaluationOutcome.SCORED:
            if (
                self._policy.ranking_rule is FeatureRankingRule.ONE_STANDARD_ERROR
                and evidence.standard_error is None
            ):
                incoming_entry = None
            else:
                if (
                    previous.comparability_key_digest is not None
                    and previous.comparability_key_digest != expected_comparability
                ):
                    raise ValueError("incomparable feature evidence cannot enter one beam")
                incoming_entry = BeamEntry(
                    proposal_id=request.proposal_id,
                    evaluation_evidence_digest=evidence.digest,
                    score=float(evidence.score),
                    standard_error=evidence.standard_error,
                    complexity_units=request.complexity_units,
                    resource_units=evidence.consumed_resource_units,
                )
                entries = [entry for entry in entries if entry.proposal_id != request.proposal_id]
                entries.append(incoming_entry)
        ranked = sorted(
            entries,
            key=lambda entry: self._rank_key(entry, request.metric_direction),
        )
        retained = tuple(ranked[: self._policy.beam_width])
        dropped = tuple(
            sorted(
                {entry.proposal_id for entry in entries}
                - {entry.proposal_id for entry in retained}
            )
        )
        if incoming_entry is None:
            dropped = tuple(sorted(set(dropped) | {request.proposal_id}))
        new_state = FeatureBeamState(
            beam_id=previous.beam_id,
            policy_digest=previous.policy_digest,
            comparability_key_digest=(
                expected_comparability if retained else previous.comparability_key_digest
            ),
            entries=retained,
            cpu_incumbent_id=previous.cpu_incumbent_id,
            cpu_incumbent_digest=previous.cpu_incumbent_digest,
            sequence=previous.sequence + 1,
        )
        transition = BeamTransition(
            previous_beam_digest=previous.digest,
            incoming_evidence_digest=evidence.digest,
            ranking_policy_digest=self._policy.digest,
            retained_proposal_ids=tuple(entry.proposal_id for entry in retained),
            dropped_proposal_ids=dropped,
            resulting_beam=new_state,
        )
        self._state = new_state
        self._transitions.append(transition)
        if self._receipts is not None:
            self._receipts.append(
                Gate4ReceiptKind.BEAM_TRANSITION,
                payload=transition,
                bindings=(
                    ("previous_beam_digest", previous.digest),
                    ("incoming_evidence_digest", evidence.digest),
                    ("resulting_beam_digest", new_state.digest),
                    ("cpu_incumbent_digest", previous.cpu_incumbent_digest),
                ),
            )
        return transition

    def _rank_key(
        self, entry: BeamEntry, direction: MetricDirection
    ) -> tuple[float, int, int, str]:
        score = entry.score
        if self._policy.ranking_rule is FeatureRankingRule.ONE_STANDARD_ERROR:
            assert entry.standard_error is not None
            score = (
                score - entry.standard_error
                if direction is MetricDirection.MAXIMIZE
                else score + entry.standard_error
            )
        primary = -score if direction is MetricDirection.MAXIMIZE else score
        return (
            primary,
            entry.complexity_units,
            entry.resource_units,
            entry.evaluation_evidence_digest,
        )
