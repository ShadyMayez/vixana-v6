"""Versioned engineering ceilings for Gate 4 bounded feature discovery."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math

from .policies import VersionedPolicy


class FeatureRankingRule(str, Enum):
    POINT_ESTIMATE = "POINT_ESTIMATE"
    ONE_STANDARD_ERROR = "ONE_STANDARD_ERROR"


@dataclass(frozen=True, slots=True)
class FeatureGrammarPolicy(VersionedPolicy):
    POLICY_TYPE = "feature_grammar"

    grammar_version: str = "vixana.feature-program/1.0"
    compiler_version: str = "vixana.feature-compiler/1.0"
    max_nodes: int = 8
    max_depth: int = 3
    max_categorical_cardinality: int = 256
    max_fitted_groups: int = 512
    require_single_output: bool = True
    target_blind: bool = True
    allow_python: bool = False
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if not self.grammar_version.strip() or not self.compiler_version.strip():
            raise ValueError("grammar and compiler versions are required")
        if self.max_nodes <= 0 or self.max_depth <= 0:
            raise ValueError("grammar node and depth ceilings must be positive")
        if self.max_categorical_cardinality <= 0 or self.max_fitted_groups <= 0:
            raise ValueError("grammar cardinality ceilings must be positive")
        if not self.require_single_output:
            raise ValueError("Gate 4 grammar v1.0 requires exactly one output")
        if not self.target_blind:
            raise ValueError("Gate 4 grammar v1.0 is target-blind")
        if self.allow_python:
            raise ValueError("Python feature programs are forbidden in V6.0")


@dataclass(frozen=True, slots=True)
class AgentContextPolicy(VersionedPolicy):
    POLICY_TYPE = "agent_context"

    summary_only: bool = True
    allow_raw_examples: bool = False
    minimum_slice_support: int = 20
    maximum_columns: int = 256
    maximum_category_sketch_size: int = 12
    numeric_clip_absolute: float = 1_000_000_000.0
    prompt_template_version: str = "vixana.gate4.prompt/1.0"
    raw_example_policy_version: str | None = None
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if not self.summary_only:
            raise ValueError("Gate 4 context is summary-only by default")
        if self.minimum_slice_support < 2:
            raise ValueError("aggregate diagnostics require minimum support")
        if self.maximum_columns <= 0 or self.maximum_category_sketch_size <= 0:
            raise ValueError("context limits must be positive")
        if self.numeric_clip_absolute <= 0:
            raise ValueError("numeric context clipping must be positive")
        if not self.prompt_template_version.strip():
            raise ValueError("prompt template version is required")
        if self.allow_raw_examples and not self.raw_example_policy_version:
            raise ValueError("raw examples require a separate versioned policy")
        if not self.allow_raw_examples and self.raw_example_policy_version is not None:
            raise ValueError("disabled raw examples cannot name an active policy")


@dataclass(frozen=True, slots=True)
class AgentGenerationPolicy(VersionedPolicy):
    POLICY_TYPE = "agent_generation"

    semantic_call_limit: int = 1
    proposal_round_limit: int = 3
    proposals_per_round: int = 4
    repair_call_limit: int = 2
    concurrent_request_limit: int = 1
    cumulative_generation_time_ms: int = 300_000
    physical_request_limit: int = 6
    breaker_consecutive_service_failures: int = 2
    structured_output_required: bool = True
    unconstrained_fallback_allowed: bool = False
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        frozen = (1, 3, 4, 2, 1, 300_000, 2)
        actual = (
            self.semantic_call_limit,
            self.proposal_round_limit,
            self.proposals_per_round,
            self.repair_call_limit,
            self.concurrent_request_limit,
            self.cumulative_generation_time_ms,
            self.breaker_consecutive_service_failures,
        )
        if actual != frozen:
            raise ValueError("Gate 4 v1.0 generation ceilings are frozen")
        if self.physical_request_limit <= 0:
            raise ValueError("physical request budget must be positive")
        if not self.structured_output_required or self.unconstrained_fallback_allowed:
            raise ValueError("Gate 4 permits structured generation without text fallback")


@dataclass(frozen=True, slots=True)
class FeatureEvaluationPolicy(VersionedPolicy):
    POLICY_TYPE = "feature_evaluation"

    beam_width: int = 3
    feature_search_cpu_fraction: float = 0.15
    ranking_rule: FeatureRankingRule = FeatureRankingRule.POINT_ESTIMATE
    require_exact_comparability: bool = True
    failure_numeric_penalty: float | None = None
    policy_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if self.beam_width != 3:
            raise ValueError("Gate 4 v1.0 feature beam width is three")
        if not 0.0 < self.feature_search_cpu_fraction <= 0.15:
            raise ValueError("feature evaluation cannot exceed 15% of Search CPU")
        if not self.require_exact_comparability:
            raise ValueError("feature outcomes require exact comparability")
        if self.failure_numeric_penalty is not None:
            raise ValueError("failed feature evaluations are never invented scores")


@dataclass(frozen=True, slots=True)
class StaticFeatureCostPolicy(VersionedPolicy):
    POLICY_TYPE = "static_feature_cost"

    policy_id: str = "static_feature_cost_default"
    policy_version: str = "1.0.0"
    base_node_weight: int = 1
    depth_weight: int = 1
    arity_weight: int = 1
    operator_weights: tuple[tuple[str, int], ...] = (
        ("ADD", 1),
        ("SUBTRACT", 1),
        ("MULTIPLY", 1),
        ("NORMALIZED_DIFFERENCE", 1),
        ("SAFE_DIVIDE", 1),
        ("SIGNED_LOG1P", 1),
        ("IS_MISSING", 1),
        ("GREATER_THAN", 1),
        ("LESS_THAN", 1),
        ("IF_ELSE", 2),
        ("CATEGORICAL_CROSS", 2),
        ("DATETIME_EXTRACT", 2),
        ("FREQUENCY_TIER", 4),
        ("GROUP_MINMAX_POSITION", 4),
        ("PERCENTILE_RANK", 4),
        ("GROUP_ZSCORE", 4),
    )

    def __post_init__(self) -> None:
        if not self.policy_id.strip() or not self.policy_version.strip():
            raise ValueError("policy_id and policy_version are required")
        for weight, name in (
            (self.base_node_weight, "base_node_weight"),
            (self.depth_weight, "depth_weight"),
            (self.arity_weight, "arity_weight"),
        ):
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                raise ValueError(f"{name} must be numeric")
            if not math.isfinite(weight) or weight < 0:
                raise ValueError(f"{name} must be a finite non-negative number")

        seen_ops: set[str] = set()
        for op, weight in self.operator_weights:
            if not op.strip():
                raise ValueError("operator name cannot be empty")
            if op in seen_ops:
                raise ValueError(f"duplicate operator weight: {op}")
            seen_ops.add(op)
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                raise ValueError(f"weight for {op} must be numeric")
            if not math.isfinite(weight) or weight < 0:
                raise ValueError(f"weight for {op} must be a finite non-negative number")

    def weight_for_operator(self, operator_id: str) -> int:
        weights = dict(self.operator_weights)
        if operator_id not in weights:
            raise ValueError(f"operator {operator_id!r} not configured in cost policy")
        return int(weights[operator_id])


@dataclass(frozen=True, slots=True)
class Gate4PolicySet:
    grammar: FeatureGrammarPolicy = FeatureGrammarPolicy()
    context: AgentContextPolicy = AgentContextPolicy()
    generation: AgentGenerationPolicy = AgentGenerationPolicy()
    evaluation: FeatureEvaluationPolicy = FeatureEvaluationPolicy()
    cost: StaticFeatureCostPolicy = StaticFeatureCostPolicy()

    def manifest_entries(self) -> tuple[tuple[str, str], ...]:
        policies: tuple[VersionedPolicy, ...] = (
            self.grammar,
            self.context,
            self.generation,
            self.evaluation,
        )
        return tuple(
            (policy.POLICY_TYPE, policy.identity.value) for policy in policies
        )
