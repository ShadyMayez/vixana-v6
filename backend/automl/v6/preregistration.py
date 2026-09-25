"""Immutable preregistration contracts for Gate 3 protected evaluation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .canonical import canonical_digest, to_primitive
from .contracts import EvaluationScope
from .lineage import RowSetIdentity
from .policies import MultiplicityMethod


PREREGISTRATION_SCHEMA_VERSION = "vixana.v6.preregistration/1.0"
PROTECTED_MANIFEST_SCHEMA_VERSION = "vixana.v6.protected-evaluation-manifest/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_POLICY_IDENTITY_RE = re.compile(
    r"^(?P<name>[a-z_]+):(?P<version>[0-9]+\.[0-9]+\.[0-9]+):"
    r"(?P<digest>[a-f0-9]{64})$"
)


class EffectDirection(str, Enum):
    FAVOR_HIGHER = "FAVOR_HIGHER"
    FAVOR_LOWER = "FAVOR_LOWER"


class MdeStatus(str, Enum):
    ESTIMATED = "ESTIMATED"
    UNAVAILABLE = "UNAVAILABLE"


class RefitRecoveryPolicy(str, Enum):
    RETAIN_PREFIT_ARTIFACT = "RETAIN_PREFIT_ARTIFACT"
    FAIL_FINALIZATION = "FAIL_FINALIZATION"


class PromotionSelectionRule(str, Enum):
    BEST_SUPPORTED_EFFECT = "BEST_SUPPORTED_EFFECT"


class SampleUnit(str, Enum):
    ROW_PAIRED = "ROW_PAIRED"
    GROUP_PAIRED = "GROUP_PAIRED"
    INDEPENDENT_UNIT = "INDEPENDENT_UNIT"


class SampleCountSource(str, Enum):
    PROTECTED_ROW_MEMBERSHIP = "PROTECTED_ROW_MEMBERSHIP"
    PREREGISTERED_EXTERNAL = "PREREGISTERED_EXTERNAL"


class EffectiveSampleSizeSource(str, Enum):
    NOT_APPLICABLE = "NOT_APPLICABLE"
    EXTERNAL_EVALUATOR = "EXTERNAL_EVALUATOR"


@dataclass(frozen=True, slots=True)
class OrderedRowIdentity:
    """Order-sensitive row identity paired with canonical set membership."""

    row_ids: tuple[str, ...]
    schema_version: str = PREREGISTRATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.row_ids or any(not row_id.strip() for row_id in self.row_ids):
            raise ValueError("ordered row identity requires non-empty row IDs")
        if len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("ordered row identity cannot contain duplicate rows")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class PartitionCommitment:
    partition_id: str
    scope: EvaluationScope
    dataset_digest: str
    rows: RowSetIdentity
    ordered_rows: OrderedRowIdentity

    def __post_init__(self) -> None:
        if not self.partition_id.strip():
            raise ValueError("partition commitment requires an identity")
        if self.scope not in {
            EvaluationScope.SEARCH,
            EvaluationScope.PROMOTION,
            EvaluationScope.TERMINAL,
        }:
            raise ValueError("protected partitions use Search, Promotion, or Terminal")
        _require_digest(self.dataset_digest, "partition dataset")
        if set(self.ordered_rows.row_ids) != set(self.rows.row_ids):
            raise ValueError("ordered partition rows must exactly match canonical membership")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class CandidateCommitment:
    candidate_id: str
    recipe_digest: str
    search_evidence_digest: str
    promotion_artifact_digest: str
    recovery_artifact_digest: str
    incumbent: bool = False

    def __post_init__(self) -> None:
        if not self.candidate_id.strip():
            raise ValueError("candidate commitment requires an identity")
        for label, value in (
            ("candidate recipe", self.recipe_digest),
            ("candidate Search evidence", self.search_evidence_digest),
            ("candidate Promotion artifact", self.promotion_artifact_digest),
            ("candidate recovery artifact", self.recovery_artifact_digest),
        ):
            _require_digest(value, label)


@dataclass(frozen=True, slots=True)
class HypothesisCommitment:
    comparison_id: str
    challenger_id: str
    incumbent_id: str
    effect_direction: EffectDirection
    null_effect: float = 0.0

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (self.comparison_id, self.challenger_id, self.incumbent_id)
        ):
            raise ValueError("hypothesis identities are required")
        if self.challenger_id == self.incumbent_id:
            raise ValueError("a Promotion hypothesis requires distinct pipelines")
        if not math.isfinite(self.null_effect):
            raise ValueError("hypothesis null effect must be finite")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class MdePlan:
    status: MdeStatus
    estimate: float | None
    variance_source: str | None
    assumptions: tuple[str, ...]
    unavailable_reason: str | None = None

    def __post_init__(self) -> None:
        if any(not assumption.strip() for assumption in self.assumptions):
            raise ValueError("MDE assumptions cannot be blank")
        if len(set(self.assumptions)) != len(self.assumptions):
            raise ValueError("MDE assumptions must be unique")
        if self.status is MdeStatus.ESTIMATED:
            if self.estimate is None or not math.isfinite(self.estimate) or self.estimate <= 0:
                raise ValueError("estimated MDE requires a finite positive estimate")
            if not self.variance_source or not self.variance_source.strip():
                raise ValueError("estimated MDE requires a variance source")
            if not self.assumptions:
                raise ValueError("estimated MDE requires declared assumptions")
            if self.unavailable_reason is not None:
                raise ValueError("estimated MDE cannot carry an unavailable reason")
        else:
            if self.estimate is not None or self.variance_source is not None:
                raise ValueError("unavailable MDE cannot carry an estimate or variance source")
            if not self.unavailable_reason or not self.unavailable_reason.strip():
                raise ValueError("unavailable MDE requires an explicit reason")


@dataclass(frozen=True, slots=True)
class RefitPolicyCommitment:
    release_search_and_promotion: bool
    permit_terminal_training: bool
    recovery_policy: RefitRecoveryPolicy

    def __post_init__(self) -> None:
        if not self.release_search_and_promotion:
            raise ValueError("V6 locked refit requires Search plus Promotion membership")
        if self.permit_terminal_training:
            raise ValueError("Terminal membership can never be released for refit")


@dataclass(frozen=True, slots=True)
class ComparisonDesignCommitment:
    sample_unit: SampleUnit
    observed_sample_count: int
    sample_count_source: SampleCountSource
    require_effective_sample_size: bool
    expected_effective_sample_size: float | None
    effective_sample_size_source: EffectiveSampleSizeSource

    def __post_init__(self) -> None:
        if self.observed_sample_count <= 1:
            raise ValueError("comparison design requires more than one observed unit")
        if self.sample_count_source is SampleCountSource.PROTECTED_ROW_MEMBERSHIP:
            if self.sample_unit is not SampleUnit.ROW_PAIRED:
                raise ValueError("protected row membership requires row-paired semantics")
        if self.require_effective_sample_size:
            if self.effective_sample_size_source is not EffectiveSampleSizeSource.EXTERNAL_EVALUATOR:
                raise ValueError("effective sample size must come from an external evaluator")
            if self.expected_effective_sample_size is not None and (
                not math.isfinite(self.expected_effective_sample_size)
                or self.expected_effective_sample_size <= 0.0
            ):
                raise ValueError("expected effective sample size must be finite and positive")
        elif (
            self.expected_effective_sample_size is not None
            or self.effective_sample_size_source is not EffectiveSampleSizeSource.NOT_APPLICABLE
        ):
            raise ValueError("unused effective sample size cannot carry a value or source")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class EvaluationPreregistration:
    preregistration_id: str
    run_id: str
    task_digest: str
    dataset_digest: str
    policy_identities: tuple[tuple[str, str], ...]
    metric_digest: str
    shortlist_digest: str
    candidates: tuple[CandidateCommitment, ...]
    hypotheses: tuple[HypothesisCommitment, ...]
    comparison_method_id: str
    comparison_config_digest: str
    comparison_assumptions: tuple[str, ...]
    comparison_design: ComparisonDesignCommitment
    multiplicity_method: MultiplicityMethod
    alpha: float
    power_target: float
    confidence_level: float
    selection_rule: PromotionSelectionRule
    mde_plan: MdePlan
    refit_policy: RefitPolicyCommitment
    partitions: tuple[PartitionCommitment, ...]
    schema_version: str = PREREGISTRATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.preregistration_id.startswith("prereg_v6_"):
            raise ValueError("V6 preregistration IDs must start with prereg_v6_")
        if not self.run_id.startswith("run_v6_") or not self.comparison_method_id.strip():
            raise ValueError("preregistration requires run and comparison method identities")
        for label, value in (
            ("task", self.task_digest),
            ("dataset", self.dataset_digest),
            ("metric", self.metric_digest),
            ("shortlist", self.shortlist_digest),
            ("comparison config", self.comparison_config_digest),
        ):
            _require_digest(value, label)
        policy_names = [name for name, _identity in self.policy_identities]
        if policy_names != [
            "split",
            "shortlist",
            "probability",
            "resource",
            "promotion",
            "provenance",
        ]:
            raise ValueError("preregistration requires the ordered six-policy identity set")
        if any(not name.strip() or not identity.strip() for name, identity in self.policy_identities):
            raise ValueError("preregistered policy identities cannot be blank")
        for name, identity in self.policy_identities:
            match = _POLICY_IDENTITY_RE.fullmatch(identity)
            if match is None or match.group("name") != name:
                raise ValueError("preregistered policy identity is malformed or mismatched")
        if not self.comparison_assumptions or any(
            not assumption.strip() for assumption in self.comparison_assumptions
        ):
            raise ValueError("comparison assumptions must be explicit and non-empty")
        if len(set(self.comparison_assumptions)) != len(self.comparison_assumptions):
            raise ValueError("comparison assumptions must be unique")
        if not 0.0 < self.alpha < 1.0:
            raise ValueError("alpha must be in (0, 1)")
        if not 0.0 < self.power_target < 1.0:
            raise ValueError("power target must be in (0, 1)")
        if not 0.0 < self.confidence_level < 1.0:
            raise ValueError("confidence level must be in (0, 1)")
        if not self.candidates or len(self.candidates) > 4:
            raise ValueError("preregistration requires one to four committed pipelines")
        candidate_ids = [candidate.candidate_id for candidate in self.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ValueError("preregistered candidate identities must be unique")
        incumbents = [candidate for candidate in self.candidates if candidate.incumbent]
        if len(incumbents) != 1:
            raise ValueError("preregistration requires exactly one incumbent")
        comparison_ids = [hypothesis.comparison_id for hypothesis in self.hypotheses]
        if len(comparison_ids) != len(set(comparison_ids)):
            raise ValueError("preregistered comparison identities must be unique")
        incumbent_id = incumbents[0].candidate_id
        challenger_ids = set(candidate_ids) - {incumbent_id}
        if {hypothesis.challenger_id for hypothesis in self.hypotheses} != challenger_ids:
            raise ValueError("hypothesis family must exactly cover committed challengers")
        if any(hypothesis.incumbent_id != incumbent_id for hypothesis in self.hypotheses):
            raise ValueError("every Promotion hypothesis must use the committed incumbent")
        if self.multiplicity_method is MultiplicityMethod.NONE_SINGLE_COMPARISON:
            if len(self.hypotheses) > 1:
                raise ValueError("single-comparison multiplicity cannot cover a family")
        scopes = [partition.scope for partition in self.partitions]
        if set(scopes) != {
            EvaluationScope.SEARCH,
            EvaluationScope.PROMOTION,
            EvaluationScope.TERMINAL,
        } or len(scopes) != 3:
            raise ValueError("preregistration requires exactly one partition per scope")
        if any(partition.dataset_digest != self.dataset_digest for partition in self.partitions):
            raise ValueError("partition commitments must bind to the preregistered dataset")
        row_sets = [set(partition.rows.row_ids) for partition in self.partitions]
        if any(row_sets[left] & row_sets[right] for left in range(3) for right in range(left + 1, 3)):
            raise ValueError("Search, Promotion, and Terminal partitions must be disjoint")
        promotion = self.partition(EvaluationScope.PROMOTION)
        if (
            self.comparison_design.sample_count_source
            is SampleCountSource.PROTECTED_ROW_MEMBERSHIP
            and self.comparison_design.observed_sample_count != len(promotion.rows.row_ids)
        ):
            raise ValueError("row-paired sample count must equal Promotion membership")

    @property
    def incumbent_id(self) -> str:
        return next(candidate.candidate_id for candidate in self.candidates if candidate.incumbent)

    @property
    def hypothesis_family_digest(self) -> str:
        promotion = self.partition(EvaluationScope.PROMOTION)
        return canonical_digest(
            {
                "metric_digest": self.metric_digest,
                "method_id": self.comparison_method_id,
                "config_digest": self.comparison_config_digest,
                "design_digest": self.comparison_design.digest,
                "multiplicity": self.multiplicity_method.value,
                "hypotheses": self.hypotheses,
                "promotion_partition_digest": promotion.digest,
                "promotion_row_set_digest": promotion.rows.digest,
                "promotion_ordered_row_digest": promotion.ordered_rows.digest,
                "candidate_artifacts": tuple(
                    (candidate.candidate_id, candidate.promotion_artifact_digest)
                    for candidate in self.candidates
                ),
            }
        )

    def partition(self, scope: EvaluationScope) -> PartitionCommitment:
        return next(partition for partition in self.partitions if partition.scope is scope)

    def candidate(self, candidate_id: str) -> CandidateCommitment:
        try:
            return next(
                candidate for candidate in self.candidates if candidate.candidate_id == candidate_id
            )
        except StopIteration as exc:
            raise KeyError(f"candidate is not preregistered: {candidate_id}") from exc

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ProtectedEvaluationManifest:
    """Versioned identity for one authorized, scripted protected-evaluation run."""

    run_id: str
    preregistration_digest: str
    shortlist_digest: str
    hypothesis_family_digest: str
    policy_identities: tuple[tuple[str, str], ...]
    authorization_decision_id: str
    authorization_digest: str
    code_identity: str
    scientific_evidence: bool = False
    schema_version: str = PROTECTED_MANIFEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_"):
            raise ValueError("protected-evaluation manifest requires a V6 run identity")
        for label, value in (
            ("preregistration", self.preregistration_digest),
            ("shortlist", self.shortlist_digest),
            ("hypothesis family", self.hypothesis_family_digest),
            ("authorization", self.authorization_digest),
        ):
            _require_digest(value, label)
        if not self.authorization_decision_id.startswith("decision_"):
            raise ValueError("protected-evaluation manifest requires an authorization decision")
        if not self.code_identity.strip():
            raise ValueError("protected-evaluation manifest requires a code identity")
        if self.scientific_evidence:
            raise ValueError("scripted Gate 3 manifests cannot claim scientific evidence")
        expected_names = (
            "split",
            "shortlist",
            "probability",
            "resource",
            "promotion",
            "provenance",
        )
        if tuple(name for name, _identity in self.policy_identities) != expected_names:
            raise ValueError("protected-evaluation manifest requires all six policies")
        for name, identity in self.policy_identities:
            match = _POLICY_IDENTITY_RE.fullmatch(identity)
            if match is None or match.group("name") != name:
                raise ValueError("protected-evaluation policy identity is malformed")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["manifest_digest"] = self.digest
        return payload


def _require_digest(value: str, label: str) -> None:
    if _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{label} identity must be a SHA-256 digest")
