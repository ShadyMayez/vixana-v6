"""Immutable, versioned Vixana V6 policy objects."""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import Enum
import math
from typing import Any, ClassVar

from .canonical import canonical_bytes, canonical_digest, to_primitive


POLICY_SCHEMA_VERSION = "vixana.v6.policy/1.0"


class SplitStrategy(str, Enum):
    IID = "IID"
    GROUP = "GROUP"
    TEMPORAL = "TEMPORAL"
    GROUPED_TEMPORAL = "GROUPED_TEMPORAL"


def coordinator_split_strategy(strategy: SplitStrategy) -> str:
    """Explicit supported policy-to-fold vocabulary; no implicit IID fallback."""
    if not isinstance(strategy, SplitStrategy):
        raise ValueError("split strategy must be SplitStrategy")
    if strategy is SplitStrategy.IID:
        return "IID"
    if strategy is SplitStrategy.GROUP:
        return "GROUPED"
    if strategy is SplitStrategy.TEMPORAL:
        return "TEMPORAL"
    raise ValueError("grouped-temporal splitting is not qualified")


class MultiplicityMethod(str, Enum):
    HOLM = "HOLM"
    NONE_SINGLE_COMPARISON = "NONE_SINGLE_COMPARISON"


@dataclass(frozen=True, slots=True)
class PolicyIdentity:
    policy_type: str
    schema_version: str
    policy_version: str
    digest: str

    @property
    def value(self) -> str:
        return f"{self.policy_type}:{self.policy_version}:{self.digest}"


class VersionedPolicy:
    """Mixin implementing canonical content and identity for frozen dataclasses."""

    POLICY_TYPE: ClassVar[str]
    SCHEMA_VERSION: ClassVar[str] = POLICY_SCHEMA_VERSION

    def canonical_content(self) -> dict[str, Any]:
        content = {
            field.name: to_primitive(getattr(self, field.name))
            for field in fields(self)
        }
        return {
            "policy_type": self.POLICY_TYPE,
            "schema_version": self.SCHEMA_VERSION,
            "content": content,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.canonical_content())

    @property
    def digest(self) -> str:
        return canonical_digest(self.canonical_content())

    @property
    def identity(self) -> PolicyIdentity:
        return PolicyIdentity(
            policy_type=self.POLICY_TYPE,
            schema_version=self.SCHEMA_VERSION,
            policy_version=str(getattr(self, "policy_version")),
            digest=self.digest,
        )


@dataclass(frozen=True, slots=True)
class SplitPolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "split"

    strategy: SplitStrategy = SplitStrategy.IID
    search_fraction: float = 0.64
    promotion_fraction: float = 0.16
    terminal_fraction: float = 0.20
    seed: int = 42
    group_column: str | None = None
    time_column: str | None = None
    embargo_rows: int = 0
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        coordinator_split_strategy(self.strategy)
        fractions = (
            self.search_fraction,
            self.promotion_fraction,
            self.terminal_fraction,
        )
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) for value in fractions):
            raise ValueError("split fractions must be finite numbers")
        if any(value <= 0.0 or value >= 1.0 for value in fractions):
            raise ValueError("split fractions must each be in (0, 1)")
        if abs(sum(fractions) - 1.0) > 1e-12:
            raise ValueError("split fractions must sum to 1.0")
        if (isinstance(self.seed, bool) or not isinstance(self.seed, int)
                or isinstance(self.embargo_rows, bool) or not isinstance(self.embargo_rows, int)
                or self.seed < 0 or self.embargo_rows < 0):
            raise ValueError("split seed and embargo_rows must be non-negative")
        for name, value in (("group_column", self.group_column), ("time_column", self.time_column)):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} must be a non-empty string when supplied")
        if self.strategy is SplitStrategy.GROUP:
            if not self.group_column or self.time_column is not None:
                raise ValueError("group split strategies require group_column")
        elif self.strategy is SplitStrategy.TEMPORAL:
            if not self.time_column or self.group_column is not None:
                raise ValueError("temporal split strategies require time_column")
        elif self.group_column is not None or self.time_column is not None:
            raise ValueError("IID split cannot silently ignore group or time metadata")


@dataclass(frozen=True, slots=True)
class ShortlistPolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "shortlist"

    max_distinct_pipelines: int = 4
    require_complete_predictions: bool = True
    preserve_incumbent: bool = True
    use_one_standard_error_regularization: bool = True
    consider_predictive_diversity: bool = True
    consider_complexity: bool = True
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if not 1 <= self.max_distinct_pipelines <= 4:
            raise ValueError("V6.0 shortlist size must be between 1 and 4")


@dataclass(frozen=True, slots=True)
class ProbabilityPolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "probability"

    require_finite: bool = True
    require_unit_interval: bool = True
    require_normalized_rows: bool = True
    normalization_tolerance: float = 1e-9
    numerical_floor: float | None = None
    record_floor_activation: bool = True
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if self.normalization_tolerance <= 0.0:
            raise ValueError("normalization_tolerance must be positive")
        if self.numerical_floor is not None:
            if not 0.0 < self.numerical_floor < 0.5:
                raise ValueError("numerical_floor must be in (0, 0.5)")
            if not self.record_floor_activation:
                raise ValueError("an enabled numerical floor must record activation")


@dataclass(frozen=True, slots=True)
class ResourcePolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "resource"

    deadline_seconds: int = 3600
    finalization_reserve_fraction: float = 0.20
    ml_worker_count: int = 1
    cpu_threads_per_worker: int = 4
    worker_memory_mib: int = 6144
    max_concurrent_ollama_requests: int = 1
    feature_search_cpu_fraction: float = 0.15
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if self.deadline_seconds <= 0:
            raise ValueError("deadline_seconds must be positive")
        if not 0.0 < self.finalization_reserve_fraction < 1.0:
            raise ValueError("finalization reserve must be in (0, 1)")
        if self.ml_worker_count != 1:
            raise ValueError("V6.0 supports exactly one ML fitting worker")
        if self.cpu_threads_per_worker <= 0 or self.worker_memory_mib <= 0:
            raise ValueError("worker CPU and memory limits must be positive")
        if self.max_concurrent_ollama_requests not in {0, 1}:
            raise ValueError("V6.0 allows at most one concurrent Ollama request")
        if not 0.0 <= self.feature_search_cpu_fraction <= 0.15:
            raise ValueError("feature search cannot exceed 15% of Search CPU budget")


@dataclass(frozen=True, slots=True)
class PromotionPolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "promotion"

    max_candidates: int = 4
    promotion_access_limit: int = 1
    terminal_access_limit: int = 1
    retain_incumbent_when_unresolved: bool = True
    multiplicity_method: MultiplicityMethod = MultiplicityMethod.HOLM
    allow_promotion_feedback_to_search: bool = False
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if not 1 <= self.max_candidates <= 4:
            raise ValueError("promotion candidate count must be between 1 and 4")
        if self.promotion_access_limit != 1 or self.terminal_access_limit != 1:
            raise ValueError("Promotion and Terminal are one-shot in V6.0")
        if self.allow_promotion_feedback_to_search:
            raise ValueError("Promotion results cannot feed adaptive Search")


@dataclass(frozen=True, slots=True)
class ProvenancePolicy(VersionedPolicy):
    POLICY_TYPE: ClassVar[str] = "provenance"

    admitted_success_origins: tuple[str, ...] = (
        "DETERMINISTIC",
        "MODEL",
        "CACHE",
        "REPLAY",
    )
    failed_agent_call_is_proposal: bool = False
    replay_must_be_disclosed: bool = True
    cache_must_be_disclosed: bool = True
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        allowed = {"DETERMINISTIC", "MODEL", "CACHE", "REPLAY"}
        origins = set(self.admitted_success_origins)
        if not origins or not origins.issubset(allowed):
            raise ValueError("provenance origins must use the closed V6 vocabulary")
        if len(origins) != len(self.admitted_success_origins):
            raise ValueError("provenance origins must be unique")
        if self.failed_agent_call_is_proposal:
            raise ValueError("failed agent calls can never be successful proposals")


@dataclass(frozen=True, slots=True)
class PolicySet:
    split: SplitPolicy = SplitPolicy()
    shortlist: ShortlistPolicy = ShortlistPolicy()
    probability: ProbabilityPolicy = ProbabilityPolicy()
    resource: ResourcePolicy = ResourcePolicy()
    promotion: PromotionPolicy = PromotionPolicy()
    provenance: ProvenancePolicy = ProvenancePolicy()

    def manifest_entries(self) -> tuple[tuple[str, str], ...]:
        policies: tuple[VersionedPolicy, ...] = (
            self.split,
            self.shortlist,
            self.probability,
            self.resource,
            self.promotion,
            self.provenance,
        )
        return tuple(
            (policy.POLICY_TYPE, policy.identity.value) for policy in policies
        )

