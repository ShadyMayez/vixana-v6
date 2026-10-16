"""Target-blind Gate 4 feature grammar, admission, compilation, and execution.

The module is deliberately agent-blind.  It accepts immutable programs and
deterministic data identities; prompts, model handles, and raw model responses
are not part of any executable contract.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable, Mapping

from .canonical import canonical_digest
from .contracts import FeatureValueType
from .gate4_policies import FeatureGrammarPolicy, StaticFeatureCostPolicy
from .gate4_types import AdmissionStatus, ExecutionOutcome, Origin
from .lineage import (
    ExclusionEvidence,
    ExclusionLineageAuthority,
    ExclusionProofStatus,
    FitStageKind,
    RowSetIdentity,
)


FEATURE_PROGRAM_SCHEMA_VERSION = "vixana.v6.feature-program/1.0"
FEATURE_EXECUTION_SCHEMA_VERSION = "vixana.v6.feature-execution/1.0"
_IDENTITY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")


class OperatorKind(str, Enum):
    ROW_LOCAL = "ROW_LOCAL"
    FITTED = "FITTED"


class AdmissionReason(str, Enum):
    ADMITTED = "ADMITTED"
    GRAMMAR_VERSION_MISMATCH = "GRAMMAR_VERSION_MISMATCH"
    SCHEMA_BINDING_FAILED = "SCHEMA_BINDING_FAILED"
    PROTECTED_REFERENCE = "PROTECTED_REFERENCE"
    UNKNOWN_OPERATOR = "UNKNOWN_OPERATOR"
    ARITY_MISMATCH = "ARITY_MISMATCH"
    TYPE_MISMATCH = "TYPE_MISMATCH"
    OUTPUT_TYPE_MISMATCH = "OUTPUT_TYPE_MISMATCH"
    NODE_LIMIT_EXCEEDED = "NODE_LIMIT_EXCEEDED"
    DEPTH_LIMIT_EXCEEDED = "DEPTH_LIMIT_EXCEEDED"
    CARDINALITY_LIMIT_EXCEEDED = "CARDINALITY_LIMIT_EXCEEDED"
    CAPABILITY_UNAVAILABLE = "CAPABILITY_UNAVAILABLE"
    PARAMETER_INVALID = "PARAMETER_INVALID"
    FITTED_COMPOSITION_UNSUPPORTED = "FITTED_COMPOSITION_UNSUPPORTED"


@dataclass(frozen=True, slots=True)
class ColumnBinding:
    column_id: str
    value_type: FeatureValueType
    cardinality: int | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        if _IDENTITY_RE.fullmatch(self.column_id) is None:
            raise ValueError("column identities must be canonical identifiers")
        if self.cardinality is not None and self.cardinality < 0:
            raise ValueError("column cardinality cannot be negative")


@dataclass(frozen=True, slots=True)
class FeatureSchema:
    schema_id: str
    columns: tuple[ColumnBinding, ...]
    dataset_digest: str
    protected_columns: tuple[str, ...] = ()
    schema_version: str = FEATURE_PROGRAM_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.schema_id.strip() or len(self.dataset_digest) != 64:
            raise ValueError("feature schema and dataset identities are required")
        names = [column.column_id for column in self.columns]
        if not names or len(names) != len(set(names)):
            raise ValueError("feature schema columns must be non-empty and unique")
        if len(set(self.protected_columns)) != len(self.protected_columns):
            raise ValueError("protected columns must be unique")
        if not set(self.protected_columns).issubset(set(names)):
            raise ValueError("protected columns must belong to the schema")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def binding(self, column_id: str) -> ColumnBinding:
        for column in self.columns:
            if column.column_id == column_id:
                return column
        raise KeyError(column_id)


@dataclass(frozen=True, slots=True)
class ProgramNode:
    node_id: str
    operator_id: str
    input_refs: tuple[str, ...]
    output_type: FeatureValueType
    parameters: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if _IDENTITY_RE.fullmatch(self.node_id) is None:
            raise ValueError("feature node requires a canonical identity")
        if not self.operator_id.strip() or not self.input_refs:
            raise ValueError("feature node operator and inputs are required")
        names = [name for name, _value in self.parameters]
        if len(names) != len(set(names)) or any(not name.strip() for name in names):
            raise ValueError("feature parameters require unique non-empty names")


@dataclass(frozen=True, slots=True)
class FeatureProgram:
    program_id: str
    grammar_version: str
    input_columns: tuple[str, ...]
    nodes: tuple[ProgramNode, ...]
    output_node_id: str
    origin: Origin
    rationale: str = ""
    parent_proposal_id: str | None = None
    schema_version: str = FEATURE_PROGRAM_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if _IDENTITY_RE.fullmatch(self.program_id) is None:
            raise ValueError("feature program requires a canonical identity")
        if not self.grammar_version.strip():
            raise ValueError("feature grammar version is required")
        if not self.input_columns or len(set(self.input_columns)) != len(
            self.input_columns
        ):
            raise ValueError("feature inputs must be non-empty and unique")
        node_ids = [node.node_id for node in self.nodes]
        if not node_ids or len(node_ids) != len(set(node_ids)):
            raise ValueError("feature nodes must be non-empty and unique")
        available = {f"column:{column}" for column in self.input_columns}
        for node in self.nodes:
            unknown = set(node.input_refs) - available
            if unknown:
                raise ValueError(
                    f"node {node.node_id!r} has unknown or forward references: {sorted(unknown)}"
                )
            available.add(f"node:{node.node_id}")
        if self.output_node_id not in set(node_ids):
            raise ValueError("feature output must reference exactly one declared node")
        if self.parent_proposal_id is not None and not self.parent_proposal_id.strip():
            raise ValueError("repair parent identity cannot be blank")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class OperatorSpec:
    operator_id: str
    version: str
    kind: OperatorKind
    input_types: tuple[tuple[FeatureValueType, ...], ...]
    output_type: FeatureValueType | None
    allowed_parameters: tuple[str, ...] = ()


_NUMERIC = (FeatureValueType.NUMERIC,)
_ANY = tuple(FeatureValueType)
OPERATOR_REGISTRY: dict[str, OperatorSpec] = {
    "ADD": OperatorSpec("ADD", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.NUMERIC),
    "SUBTRACT": OperatorSpec("SUBTRACT", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.NUMERIC),
    "MULTIPLY": OperatorSpec("MULTIPLY", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.NUMERIC),
    "NORMALIZED_DIFFERENCE": OperatorSpec("NORMALIZED_DIFFERENCE", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.NUMERIC),
    "SAFE_DIVIDE": OperatorSpec("SAFE_DIVIDE", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.NUMERIC),
    "SIGNED_LOG1P": OperatorSpec("SIGNED_LOG1P", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC,), FeatureValueType.NUMERIC),
    "IS_MISSING": OperatorSpec("IS_MISSING", "1.0", OperatorKind.ROW_LOCAL, (_ANY,), FeatureValueType.BOOLEAN),
    "GREATER_THAN": OperatorSpec("GREATER_THAN", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.BOOLEAN),
    "LESS_THAN": OperatorSpec("LESS_THAN", "1.0", OperatorKind.ROW_LOCAL, (_NUMERIC, _NUMERIC), FeatureValueType.BOOLEAN),
    "IF_ELSE": OperatorSpec("IF_ELSE", "1.0", OperatorKind.ROW_LOCAL, ((FeatureValueType.BOOLEAN,), _ANY, _ANY), None),
    "CATEGORICAL_CROSS": OperatorSpec("CATEGORICAL_CROSS", "1.0", OperatorKind.ROW_LOCAL, ((FeatureValueType.CATEGORICAL,), (FeatureValueType.CATEGORICAL,)), FeatureValueType.CATEGORICAL),
    "DATETIME_EXTRACT": OperatorSpec("DATETIME_EXTRACT", "1.0", OperatorKind.ROW_LOCAL, ((FeatureValueType.DATETIME,),), FeatureValueType.NUMERIC, ("unit",)),
    "FREQUENCY_TIER": OperatorSpec("FREQUENCY_TIER", "1.0", OperatorKind.FITTED, ((FeatureValueType.CATEGORICAL,),), FeatureValueType.NUMERIC),
    "GROUP_MINMAX_POSITION": OperatorSpec("GROUP_MINMAX_POSITION", "1.0", OperatorKind.FITTED, ((FeatureValueType.CATEGORICAL,), _NUMERIC), FeatureValueType.NUMERIC),
    "PERCENTILE_RANK": OperatorSpec("PERCENTILE_RANK", "1.0", OperatorKind.FITTED, (_NUMERIC,), FeatureValueType.NUMERIC),
    "GROUP_ZSCORE": OperatorSpec("GROUP_ZSCORE", "1.0", OperatorKind.FITTED, ((FeatureValueType.CATEGORICAL,), _NUMERIC), FeatureValueType.NUMERIC),
}


@dataclass(frozen=True, slots=True)
class FittedStateRequirement:
    node_id: str
    operator_id: str
    operator_version: str
    fitted_state_schema_version: str
    dataset_digest: str
    schema_digest: str
    grouping_key_semantics: str
    unseen_value_rule: str
    missing_value_rule: str
    statistic_semantics: str
    operator_config_digest: str

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    program_digest: str
    status: AdmissionStatus
    reason: AdmissionReason
    detail: str
    repairable: bool
    grammar_policy_digest: str
    schema_digest: str
    fitted_state_requirements: tuple[FittedStateRequirement, ...] = ()

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class CompiledFeatureArtifact:
    artifact_id: str
    program: FeatureProgram
    schema_digest: str
    grammar_policy_digest: str
    compiler_version: str
    operator_semantics: tuple[tuple[str, str], ...]
    fitted_state_requirements: tuple[FittedStateRequirement, ...]
    node_depths: tuple[tuple[str, int], ...]
    schema_version: str = FEATURE_PROGRAM_SCHEMA_VERSION

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class FeatureAdmissionAuthority:
    """The only authority that may admit and compile a feature program."""

    def __init__(self, policy: FeatureGrammarPolicy) -> None:
        self._policy = policy

    def admit(self, program: FeatureProgram, schema: FeatureSchema) -> AdmissionDecision:
        def reject(reason: AdmissionReason, detail: str, repairable: bool = True) -> AdmissionDecision:
            return AdmissionDecision(
                program_digest=program.digest,
                status=AdmissionStatus.REJECTED,
                reason=reason,
                detail=detail,
                repairable=repairable,
                grammar_policy_digest=self._policy.digest,
                schema_digest=schema.digest,
            )

        if program.grammar_version != self._policy.grammar_version:
            return reject(AdmissionReason.GRAMMAR_VERSION_MISMATCH, "program grammar version does not match policy")
        if len(program.nodes) > self._policy.max_nodes:
            return reject(AdmissionReason.NODE_LIMIT_EXCEEDED, "program exceeds node ceiling")
        schema_names = {column.column_id for column in schema.columns}
        if not set(program.input_columns).issubset(schema_names):
            return reject(AdmissionReason.SCHEMA_BINDING_FAILED, "program references an unknown column")
        if set(program.input_columns) & set(schema.protected_columns):
            return reject(AdmissionReason.PROTECTED_REFERENCE, "program references target or protected data", False)

        ref_types: dict[str, FeatureValueType] = {
            f"column:{column.column_id}": column.value_type for column in schema.columns
        }
        ref_depths: dict[str, int] = {f"column:{column.column_id}": 0 for column in schema.columns}
        fitted_nodes: set[str] = set()
        requirements: list[FittedStateRequirement] = []
        for node in program.nodes:
            spec = OPERATOR_REGISTRY.get(node.operator_id)
            if spec is None:
                return reject(AdmissionReason.UNKNOWN_OPERATOR, f"operator {node.operator_id!r} is not in grammar v1.0")
            if len(node.input_refs) != len(spec.input_types):
                return reject(AdmissionReason.ARITY_MISMATCH, f"operator {node.operator_id} received the wrong number of inputs")
            actual_types = tuple(ref_types[ref] for ref in node.input_refs)
            if any(actual not in allowed for actual, allowed in zip(actual_types, spec.input_types)):
                return reject(AdmissionReason.TYPE_MISMATCH, f"operator {node.operator_id} received incompatible inputs")
            expected_output = spec.output_type
            if node.operator_id == "IF_ELSE":
                if actual_types[1] is not actual_types[2]:
                    return reject(AdmissionReason.TYPE_MISMATCH, "IF_ELSE branch types must match")
                expected_output = actual_types[1]
            if node.output_type is not expected_output:
                return reject(AdmissionReason.OUTPUT_TYPE_MISMATCH, f"operator {node.operator_id} declared the wrong output type")
            parameter_names = {name for name, _value in node.parameters}
            if not parameter_names.issubset(set(spec.allowed_parameters)):
                return reject(AdmissionReason.PARAMETER_INVALID, f"operator {node.operator_id} has undeclared parameters")
            if node.operator_id == "DATETIME_EXTRACT":
                parameters = dict(node.parameters)
                if parameters.get("unit") not in {"year", "month", "day", "weekday", "hour"}:
                    return reject(AdmissionReason.PARAMETER_INVALID, "datetime extraction unit is invalid")
            depth = 1 + max(ref_depths[ref] for ref in node.input_refs)
            if depth > self._policy.max_depth:
                return reject(AdmissionReason.DEPTH_LIMIT_EXCEEDED, "program exceeds DAG depth ceiling")
            if spec.kind is OperatorKind.FITTED and any(
                ref.startswith("node:") and ref.split(":", 1)[1] in fitted_nodes
                for ref in node.input_refs
            ):
                return reject(AdmissionReason.FITTED_COMPOSITION_UNSUPPORTED, "fitted nodes cannot consume fitted nodes in grammar v1.0")
            resource_rejection = self._validate_resources(node, spec, schema)
            if resource_rejection is not None:
                return reject(*resource_rejection)
            if spec.kind is OperatorKind.FITTED:
                fitted_nodes.add(node.node_id)
                requirements.append(
                    self._fitted_requirement(node, spec, schema)
                )
            ref_types[f"node:{node.node_id}"] = node.output_type
            ref_depths[f"node:{node.node_id}"] = depth
        return AdmissionDecision(
            program_digest=program.digest,
            status=AdmissionStatus.ADMITTED,
            reason=AdmissionReason.ADMITTED,
            detail="program passed deterministic binding, type, capability, and resource validation",
            repairable=False,
            grammar_policy_digest=self._policy.digest,
            schema_digest=schema.digest,
            fitted_state_requirements=tuple(requirements),
        )

    def _validate_resources(
        self, node: ProgramNode, spec: OperatorSpec, schema: FeatureSchema
    ) -> tuple[AdmissionReason, str, bool] | None:
        if node.operator_id == "CATEGORICAL_CROSS":
            cardinality = 1
            for ref in node.input_refs:
                if not ref.startswith("column:"):
                    return (AdmissionReason.CAPABILITY_UNAVAILABLE, "cross cardinality cannot be proven for derived categorical inputs", True)
                bound = schema.binding(ref.split(":", 1)[1]).cardinality
                if bound is None:
                    return (AdmissionReason.CAPABILITY_UNAVAILABLE, "cross cardinality is unknown", True)
                cardinality *= max(1, bound)
            if cardinality > self._policy.max_categorical_cardinality:
                return (AdmissionReason.CARDINALITY_LIMIT_EXCEEDED, "categorical cross exceeds the declared cardinality ceiling", True)
        if spec.kind is OperatorKind.FITTED and node.input_refs[0].startswith("column:"):
            first = schema.binding(node.input_refs[0].split(":", 1)[1])
            if first.value_type is FeatureValueType.CATEGORICAL:
                if first.cardinality is None:
                    return (AdmissionReason.CAPABILITY_UNAVAILABLE, "fitted group cardinality is unknown", True)
                if first.cardinality > self._policy.max_fitted_groups:
                    return (AdmissionReason.CARDINALITY_LIMIT_EXCEEDED, "fitted group count exceeds policy", True)
        return None

    @staticmethod
    def _fitted_requirement(
        node: ProgramNode,
        spec: OperatorSpec,
        schema: FeatureSchema,
    ) -> FittedStateRequirement:
        semantics = {
            "FREQUENCY_TIER": (
                "CANONICAL_CATEGORY_KEY_V1",
                "RETURN_MISSING",
                "MISSING_IS_CANONICAL_CATEGORY",
                "COUNT_DIVIDED_BY_TRAINING_ROW_COUNT_V1",
            ),
            "GROUP_MINMAX_POSITION": (
                "CANONICAL_CATEGORY_KEY_V1",
                "RETURN_MISSING",
                "MISSING_GROUP_CANONICAL_NUMERIC_MISSING_EXCLUDED",
                "GROUP_MINMAX_ZERO_RANGE_RETURNS_ZERO_V1",
            ),
            "PERCENTILE_RANK": (
                "CANONICAL_NUMERIC_KEY_V1",
                "NEAREST_VALUE_LOWER_TIE",
                "MISSING_EXCLUDED_AND_RETURNS_MISSING",
                "UNIQUE_SORTED_AVERAGE_TIE_RANK_V1",
            ),
            "GROUP_ZSCORE": (
                "CANONICAL_CATEGORY_KEY_V1",
                "RETURN_MISSING",
                "MISSING_GROUP_CANONICAL_NUMERIC_MISSING_EXCLUDED",
                "POPULATION_STD_ZERO_VARIANCE_RETURNS_ZERO_V1",
            ),
        }
        grouping, unseen, missing, statistic = semantics[node.operator_id]
        return FittedStateRequirement(
            node_id=node.node_id,
            operator_id=spec.operator_id,
            operator_version=spec.version,
            fitted_state_schema_version=FEATURE_EXECUTION_SCHEMA_VERSION,
            dataset_digest=schema.dataset_digest,
            schema_digest=schema.digest,
            grouping_key_semantics=grouping,
            unseen_value_rule=unseen,
            missing_value_rule=missing,
            statistic_semantics=statistic,
            operator_config_digest=canonical_digest(
                {
                    "operator_id": node.operator_id,
                    "operator_version": spec.version,
                    "input_refs": node.input_refs,
                    "parameters": node.parameters,
                    "output_type": node.output_type,
                }
            ),
        )

    def compile(
        self,
        program: FeatureProgram,
        schema: FeatureSchema,
        decision: AdmissionDecision,
    ) -> CompiledFeatureArtifact:
        if decision.status is not AdmissionStatus.ADMITTED:
            raise ValueError("only an admitted program can be compiled")
        if decision.program_digest != program.digest or decision.schema_digest != schema.digest:
            raise ValueError("admission decision belongs to another program or schema")
        if decision.grammar_policy_digest != self._policy.digest:
            raise ValueError("admission decision belongs to another grammar policy")
        depths: dict[str, int] = {}
        for node in program.nodes:
            depths[node.node_id] = 1 + max(
                0 if ref.startswith("column:") else depths[ref.split(":", 1)[1]]
                for ref in node.input_refs
            )
        semantics = tuple(
            sorted(
                {
                    (node.operator_id, OPERATOR_REGISTRY[node.operator_id].version)
                    for node in program.nodes
                }
            )
        )
        identity_seed = {
            "program": program.digest,
            "grammar": self._policy.grammar_version,
            "schema": schema.digest,
            "operator_semantics": semantics,
            "compiler": self._policy.compiler_version,
            "capability_resource_policy": self._policy.digest,
            "requirements": decision.fitted_state_requirements,
        }
        return CompiledFeatureArtifact(
            artifact_id=f"compiled_{canonical_digest(identity_seed)[:24]}",
            program=program,
            schema_digest=schema.digest,
            grammar_policy_digest=self._policy.digest,
            compiler_version=self._policy.compiler_version,
            operator_semantics=semantics,
            fitted_state_requirements=decision.fitted_state_requirements,
            node_depths=tuple(sorted(depths.items())),
        )


def canonicalize_tabular_value(value: Any) -> Any:
    """Deterministic tabular-value canonicalization layer for dataset views and hashing.

    Maps legitimate missing values (None, NaN) to explicit typed canonical missing (None / null in JCS).
    Explicitly rejects non-finite infinity (Inf, -Inf) with ValueError.
    Preserves finite numbers, strings, and booleans without converting missing to zero.
    """
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if math.isinf(value):
            raise ValueError(f"Tabular value cannot be infinite: {value!r}")
        return value
    if isinstance(value, (int, str, bool)):
        return value
    try:
        import numpy as np
        if isinstance(value, (np.floating, float)):
            if np.isnan(value):
                return None
            if np.isneginf(value) or np.isposinf(value):
                raise ValueError(f"Tabular value cannot be infinite: {value!r}")
            return float(value)
        if isinstance(value, np.integer):
            return int(value)
        if isinstance(value, np.bool_):
            return bool(value)
    except (ImportError, AttributeError):
        pass
    return value


@dataclass(frozen=True, slots=True)
class SyntheticDataset:
    dataset_id: str
    schema_digest: str
    row_ids: tuple[str, ...]
    rows: tuple[tuple[tuple[str, Any], ...], ...]
    schema_version: str = FEATURE_EXECUTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.dataset_id.strip() or len(self.schema_digest) != 64:
            raise ValueError("synthetic dataset identities are required")
        if not self.row_ids or len(self.row_ids) != len(self.rows):
            raise ValueError("synthetic rows must align with row identities")
        if len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("synthetic row identities must be unique")
        for row in self.rows:
            names = [name for name, _value in row]
            if len(names) != len(set(names)):
                raise ValueError("synthetic row fields must be unique")

    @property
    def digest(self) -> str:
        canonical_rows = tuple(
            tuple((name, canonicalize_tabular_value(val)) for name, val in row)
            for row in self.rows
        )
        data = {
            "dataset_id": self.dataset_id,
            "schema_digest": self.schema_digest,
            "row_ids": list(self.row_ids),
            "rows": [list(row) for row in canonical_rows],
            "schema_version": self.schema_version,
        }
        return canonical_digest(data)

    def mappings(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(row) for row in self.rows)


@dataclass(frozen=True, slots=True)
class FittedOperatorState:
    state_id: str
    requirement_digest: str
    node_id: str
    operator_id: str
    operator_version: str
    fitted_state_schema_version: str
    dataset_digest: str
    schema_digest: str
    search_membership_digest: str
    training_membership: RowSetIdentity
    excluded_rows: RowSetIdentity
    exclusion_evidence: ExclusionEvidence
    state_entries: tuple[tuple[str, tuple[float, ...]], ...]
    grouping_key_semantics: str
    unseen_value_rule: str
    missing_value_rule: str
    statistic_semantics: str
    operator_config_digest: str
    schema_version: str = FEATURE_EXECUTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.state_id.strip() or len(self.requirement_digest) != 64:
            raise ValueError("fitted state identities are required")
        identity_digests = (
            self.dataset_digest,
            self.schema_digest,
            self.search_membership_digest,
            self.operator_config_digest,
        )
        if any(len(value) != 64 for value in identity_digests):
            raise ValueError("fitted state semantic identities must be SHA-256 digests")
        keys = [key for key, _values in self.state_entries]
        if keys != sorted(keys) or len(keys) != len(set(keys)):
            raise ValueError("fitted state entries must be canonical and unique")
        if any(not math.isfinite(value) for _key, values in self.state_entries for value in values):
            raise ValueError("fitted state values must be finite")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FeatureExecutionRequest:
    request_id: str
    compiled_artifact_digest: str
    dataset_digest: str
    schema_digest: str
    search_membership: RowSetIdentity
    execution_row_ids: tuple[str, ...]
    fitted_state_digests: tuple[str, ...]
    execution_policy_digest: str
    execution_role: str = "EVALUATION"
    schema_version: str = "vixana.v6.feature-execution-request/1.1"

    def __post_init__(self) -> None:
        if self.execution_role not in {"TRAINING_TRANSFORM", "EVALUATION"}:
            raise ValueError("Unknown feature execution role")
        if not self.request_id.strip():
            raise ValueError("execution request identity is required")
        digests = (
            self.compiled_artifact_digest,
            self.dataset_digest,
            self.schema_digest,
            self.execution_policy_digest,
            *self.fitted_state_digests,
        )
        if any(len(value) != 64 for value in digests):
            raise ValueError("execution request custody fields must be SHA-256 digests")
        if not self.execution_row_ids or len(set(self.execution_row_ids)) != len(self.execution_row_ids):
            raise ValueError("execution row identities must be non-empty and unique")
        if not set(self.execution_row_ids).issubset(set(self.search_membership.row_ids)):
            raise ValueError("execution rows must belong to Search membership")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FeatureExecutionEvidence:
    request_digest: str
    compiled_artifact_digest: str
    outcome: ExecutionOutcome
    row_ids: tuple[str, ...]
    values: tuple[Any, ...]
    fitted_state_digests: tuple[str, ...]
    reason_code: str
    scientific_evidence: bool = False
    schema_version: str = FEATURE_EXECUTION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.outcome is ExecutionOutcome.EXECUTED:
            if len(self.row_ids) != len(self.values) or not self.row_ids:
                raise ValueError("executed evidence must align values with rows")
            if any(isinstance(value, float) and not math.isfinite(value) for value in self.values):
                raise ValueError("executed numeric feature values must be finite or missing")
        elif self.values:
            raise ValueError("non-executed evidence cannot carry feature values")
        if self.scientific_evidence:
            raise ValueError("Gate 4 execution is engineering evidence only")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class DeterministicFeatureExecutor:
    """Compiles no code and executes only the closed operator registry."""

    def fit_states(
        self,
        artifact: CompiledFeatureArtifact,
        dataset: SyntheticDataset,
        *,
        search_membership: RowSetIdentity,
        training_membership: RowSetIdentity,
        excluded_rows: RowSetIdentity,
    ) -> tuple[FittedOperatorState, ...]:
        from .stage2_fit_accounting import require_active_fit_authority
        require_active_fit_authority()
        if artifact.schema_digest != dataset.schema_digest:
            raise ValueError("fitted-state dataset uses another schema")
        if RowSetIdentity.from_rows(dataset.row_ids) != training_membership:
            raise ValueError("fitted-state data must exactly match training membership")
        if not set(training_membership.row_ids).issubset(
            set(search_membership.row_ids)
        ) or not set(excluded_rows.row_ids).issubset(set(search_membership.row_ids)):
            raise ValueError("fitted training and excluded rows must belong to Search")
        if (set(training_membership.row_ids) & set(excluded_rows.row_ids)
                or set(training_membership.row_ids) | set(excluded_rows.row_ids) != set(search_membership.row_ids)):
            raise ValueError("Training and excluded rows must partition fold Search membership")
        rows = dataset.mappings()
        states: list[FittedOperatorState] = []
        for requirement in artifact.fitted_state_requirements:
            from .stage2_fit_accounting import before_fit_operation
            before_fit_operation("feature_state_stage", requirement.node_id)
            node = next(node for node in artifact.program.nodes if node.node_id == requirement.node_id)
            inputs = self._prefix_inputs(artifact.program, rows, node.node_id, {})
            entries = self._fit_entries(node.operator_id, inputs)
            evidence = ExclusionLineageAuthority().direct(
                subject_id=f"feature-state:{artifact.artifact_id}:{node.node_id}",
                stages=((
                    f"feature-state:{node.node_id}",
                    FitStageKind.PREPROCESSING,
                    excluded_rows.row_ids,
                    training_membership.row_ids,
                ),),
            )
            seed = {
                "requirement": requirement.digest,
                "search_membership": search_membership.digest,
                "training": training_membership.digest,
                "excluded": excluded_rows.digest,
                "entries": entries,
                "lineage": evidence.digest,
            }
            states.append(
                FittedOperatorState(
                    state_id=f"fitted_feature_{canonical_digest(seed)[:24]}",
                    requirement_digest=requirement.digest,
                    node_id=node.node_id,
                    operator_id=node.operator_id,
                    operator_version=OPERATOR_REGISTRY[node.operator_id].version,
                    fitted_state_schema_version=requirement.fitted_state_schema_version,
                    dataset_digest=requirement.dataset_digest,
                    schema_digest=artifact.schema_digest,
                    search_membership_digest=search_membership.digest,
                    training_membership=training_membership,
                    excluded_rows=excluded_rows,
                    exclusion_evidence=evidence,
                    state_entries=entries,
                    grouping_key_semantics=requirement.grouping_key_semantics,
                    unseen_value_rule=requirement.unseen_value_rule,
                    missing_value_rule=requirement.missing_value_rule,
                    statistic_semantics=requirement.statistic_semantics,
                    operator_config_digest=requirement.operator_config_digest,
                )
            )
        return tuple(states)

    def execute(
        self,
        artifact: CompiledFeatureArtifact,
        request: FeatureExecutionRequest,
        dataset: SyntheticDataset,
        fitted_states: tuple[FittedOperatorState, ...] = (),
    ) -> FeatureExecutionEvidence:
        if request.compiled_artifact_digest != artifact.digest:
            raise ValueError("execution request belongs to another compiled artifact")
        if request.dataset_digest != dataset.digest or request.schema_digest != dataset.schema_digest:
            raise ValueError("execution request belongs to another dataset or schema")
        if request.execution_row_ids != dataset.row_ids:
            raise ValueError("execution dataset order does not match request custody")
        supplied = {state.requirement_digest: state for state in fitted_states}
        if tuple(sorted(state.digest for state in fitted_states)) != tuple(sorted(request.fitted_state_digests)):
            return self._failure(
                artifact,
                request,
                ExecutionOutcome.REJECTED,
                "FITTED_STATE_IDENTITY_MISMATCH",
            )
        if artifact.fitted_state_requirements and set(supplied) != {
            requirement.digest for requirement in artifact.fitted_state_requirements
        }:
            return self._failure(artifact, request, ExecutionOutcome.STATE_UNAVAILABLE, "FITTED_STATE_UNAVAILABLE")
        execution_rows = RowSetIdentity.from_rows(request.execution_row_ids)
        complement_rows = RowSetIdentity.from_rows(tuple(sorted(
            set(request.search_membership.row_ids) - set(request.execution_row_ids)
        ))) if artifact.fitted_state_requirements else execution_rows
        training_transform = request.execution_role == "TRAINING_TRANSFORM"
        expected_training = execution_rows if training_transform else complement_rows
        expected_excluded = complement_rows if training_transform else execution_rows
        for requirement in artifact.fitted_state_requirements:
            state = supplied[requirement.digest]
            if (
                state.node_id != requirement.node_id
                or state.operator_id != requirement.operator_id
                or state.operator_version != requirement.operator_version
                or state.fitted_state_schema_version
                != requirement.fitted_state_schema_version
                or state.dataset_digest != requirement.dataset_digest
                or state.schema_digest != requirement.schema_digest
                or state.search_membership_digest != request.search_membership.digest
                or state.training_membership != expected_training
                or state.excluded_rows != expected_excluded
                or state.grouping_key_semantics
                != requirement.grouping_key_semantics
                or state.unseen_value_rule != requirement.unseen_value_rule
                or state.missing_value_rule != requirement.missing_value_rule
                or state.statistic_semantics != requirement.statistic_semantics
                or state.operator_config_digest
                != requirement.operator_config_digest
            ):
                return self._failure(artifact, request, ExecutionOutcome.REJECTED, "FITTED_STATE_CUSTODY_MISMATCH")
            proof = ExclusionLineageAuthority().evaluate(state.exclusion_evidence, expected_excluded.row_ids)
            if proof.status is not ExclusionProofStatus.PROVEN_CROSS_FITTED:
                return self._failure(artifact, request, ExecutionOutcome.REJECTED, "FITTED_STATE_EXCLUSION_UNPROVEN")

        rows = dataset.mappings()
        values_by_ref: dict[str, list[Any]] = {
            f"column:{column}": [row.get(column) for row in rows]
            for column in artifact.program.input_columns
        }
        state_by_node = {state.node_id: state for state in fitted_states}
        for node in artifact.program.nodes:
            inputs = [values_by_ref[ref] for ref in node.input_refs]
            state = state_by_node.get(node.node_id)
            output = [
                self._apply(node, tuple(column[index] for column in inputs), state)
                for index in range(len(rows))
            ]
            if any(isinstance(value, float) and not math.isfinite(value) for value in output):
                return self._failure(artifact, request, ExecutionOutcome.FAILED, "NON_FINITE_OUTPUT")
            values_by_ref[f"node:{node.node_id}"] = output
        output = tuple(values_by_ref[f"node:{artifact.program.output_node_id}"])
        return FeatureExecutionEvidence(
            request_digest=request.digest,
            compiled_artifact_digest=artifact.digest,
            outcome=ExecutionOutcome.EXECUTED,
            row_ids=request.execution_row_ids,
            values=output,
            fitted_state_digests=request.fitted_state_digests,
            reason_code="EXECUTED_DETERMINISTICALLY",
        )

    @staticmethod
    def _failure(
        artifact: CompiledFeatureArtifact,
        request: FeatureExecutionRequest,
        outcome: ExecutionOutcome,
        reason: str,
    ) -> FeatureExecutionEvidence:
        return FeatureExecutionEvidence(
            request_digest=request.digest,
            compiled_artifact_digest=artifact.digest,
            outcome=outcome,
            row_ids=request.execution_row_ids,
            values=(),
            fitted_state_digests=request.fitted_state_digests,
            reason_code=reason,
        )

    def _prefix_inputs(
        self,
        program: FeatureProgram,
        rows: tuple[dict[str, Any], ...],
        stop_node_id: str,
        states: Mapping[str, FittedOperatorState],
    ) -> tuple[tuple[Any, ...], ...]:
        values_by_ref: dict[str, list[Any]] = {
            f"column:{column}": [row.get(column) for row in rows]
            for column in program.input_columns
        }
        for node in program.nodes:
            inputs = tuple(tuple(values_by_ref[ref]) for ref in node.input_refs)
            if node.node_id == stop_node_id:
                return inputs
            if OPERATOR_REGISTRY[node.operator_id].kind is OperatorKind.FITTED:
                raise ValueError("grammar v1.0 fitted-state fitting cannot cross another fitted node")
            values_by_ref[f"node:{node.node_id}"] = [
                self._apply(node, tuple(column[index] for column in inputs), states.get(node.node_id))
                for index in range(len(rows))
            ]
        raise ValueError("fitted node is absent from program")

    @staticmethod
    def _fit_entries(
        operator_id: str, inputs: tuple[tuple[Any, ...], ...]
    ) -> tuple[tuple[str, tuple[float, ...]], ...]:
        if operator_id == "FREQUENCY_TIER":
            counts: dict[str, int] = {}
            for value in inputs[0]:
                key = _state_key(value)
                counts[key] = counts.get(key, 0) + 1
            total = max(1, len(inputs[0]))
            return tuple(sorted((key, (count / total,)) for key, count in counts.items()))
        if operator_id in {"GROUP_MINMAX_POSITION", "GROUP_ZSCORE"}:
            grouped: dict[str, list[float]] = {}
            for group, value in zip(inputs[0], inputs[1]):
                number = _number(value)
                if number is not None:
                    grouped.setdefault(_state_key(group), []).append(number)
            if operator_id == "GROUP_MINMAX_POSITION":
                return tuple(sorted((key, (min(values), max(values))) for key, values in grouped.items()))
            return tuple(
                sorted(
                    (
                        key,
                        (
                            sum(values) / len(values),
                            math.sqrt(sum((value - sum(values) / len(values)) ** 2 for value in values) / len(values)),
                        ),
                    )
                    for key, values in grouped.items()
                )
            )
        if operator_id == "PERCENTILE_RANK":
            values = sorted(number for value in inputs[0] if (number := _number(value)) is not None)
            if not values:
                return ()
            denominator = max(1, len(values) - 1)
            positions: dict[float, list[int]] = {}
            for index, value in enumerate(values):
                positions.setdefault(value, []).append(index)
            return tuple(
                sorted(
                    (
                        format(value, ".17g"),
                        ((sum(indices) / len(indices)) / denominator,),
                    )
                    for value, indices in positions.items()
                )
            )
        raise ValueError(f"operator {operator_id} does not define fitted state")

    @staticmethod
    def _apply(
        node: ProgramNode,
        values: tuple[Any, ...],
        state: FittedOperatorState | None,
    ) -> Any:
        op = node.operator_id
        numbers = tuple(_number(value) for value in values)
        if op == "IS_MISSING":
            return values[0] is None or (isinstance(values[0], float) and not math.isfinite(values[0]))
        if op in {"ADD", "SUBTRACT", "MULTIPLY", "NORMALIZED_DIFFERENCE", "SAFE_DIVIDE", "GREATER_THAN", "LESS_THAN"}:
            left, right = numbers
            if left is None or right is None:
                return None
            if op == "ADD": return left + right
            if op == "SUBTRACT": return left - right
            if op == "MULTIPLY": return left * right
            if op == "SAFE_DIVIDE": return None if right == 0.0 else left / right
            if op == "NORMALIZED_DIFFERENCE":
                denominator = abs(left) + abs(right)
                return None if denominator == 0.0 else (left - right) / denominator
            if op == "GREATER_THAN": return left > right
            return left < right
        if op == "SIGNED_LOG1P":
            value = numbers[0]
            return None if value is None else math.copysign(math.log1p(abs(value)), value)
        if op == "IF_ELSE":
            return values[1] if values[0] is True else values[2]
        if op == "CATEGORICAL_CROSS":
            return None if any(value is None for value in values) else "|".join(_state_key(value) for value in values)
        if op == "DATETIME_EXTRACT":
            parsed = _parse_datetime(values[0])
            if parsed is None:
                return None
            unit = dict(node.parameters)["unit"]
            return float({"year": parsed.year, "month": parsed.month, "day": parsed.day, "weekday": parsed.weekday(), "hour": parsed.hour}[unit])
        if state is None:
            return None
        entries = dict(state.state_entries)
        if op == "FREQUENCY_TIER":
            found = entries.get(_state_key(values[0]))
            return found[0] if found is not None else None
        if op == "GROUP_MINMAX_POSITION":
            number = numbers[1]
            found = entries.get(_state_key(values[0]))
            if number is None or found is None:
                return None
            low, high = found
            return 0.0 if high == low else (number - low) / (high - low)
        if op == "GROUP_ZSCORE":
            number = numbers[1]
            found = entries.get(_state_key(values[0]))
            if number is None or found is None:
                return None
            mean, deviation = found
            return 0.0 if deviation == 0.0 else (number - mean) / deviation
        if op == "PERCENTILE_RANK":
            number = numbers[0]
            if number is None or not entries:
                return None
            points = sorted((float(key), rank[0]) for key, rank in entries.items())
            nearest = min(points, key=lambda item: (abs(item[0] - number), item[0]))
            return nearest[1]
        raise ValueError(f"executor does not support operator {op}")


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        return result if math.isfinite(result) else None
    return None


def _state_key(value: Any) -> str:
    if value is None:
        return "<MISSING>"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return format(value, ".17g")
    return str(value)


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_feature_program(value: Mapping[str, Any], *, origin: Origin) -> FeatureProgram:
    """Strictly parse one schema-constrained proposal; unknown fields fail."""

    expected = {
        "program_id",
        "grammar_version",
        "input_columns",
        "nodes",
        "output_node_id",
        "rationale",
        "parent_proposal_id",
    }
    unknown = set(value) - expected
    if unknown:
        raise ValueError(f"unknown feature-program fields: {sorted(unknown)}")
    nodes: list[ProgramNode] = []
    for raw_node in value["nodes"]:
        node_expected = {"node_id", "operator_id", "input_refs", "output_type", "parameters"}
        unknown_node = set(raw_node) - node_expected
        if unknown_node:
            raise ValueError(f"unknown feature-node fields: {sorted(unknown_node)}")
        raw_parameters = raw_node.get("parameters", {})
        if not isinstance(raw_parameters, Mapping):
            raise ValueError("feature parameters must be an object")
        nodes.append(
            ProgramNode(
                node_id=str(raw_node["node_id"]),
                operator_id=str(raw_node["operator_id"]),
                input_refs=tuple(str(ref) for ref in raw_node["input_refs"]),
                output_type=FeatureValueType(str(raw_node["output_type"])),
                parameters=tuple(sorted((str(key), str(parameter)) for key, parameter in raw_parameters.items())),
            )
        )
    return FeatureProgram(
        program_id=str(value["program_id"]),
        grammar_version=str(value["grammar_version"]),
        input_columns=tuple(str(column) for column in value["input_columns"]),
        nodes=tuple(nodes),
        output_node_id=str(value["output_node_id"]),
        origin=origin,
        rationale=str(value.get("rationale", "")),
        parent_proposal_id=(
            str(value["parent_proposal_id"])
            if value.get("parent_proposal_id") is not None
            else None
        ),
    )


STATIC_FEATURE_COST_SCHEMA_VERSION = "vixana.v6.static-feature-cost/1.0"
_SHA256_HEX_RE = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True, slots=True)
class StaticFeatureCost:
    cost_policy_id: str
    cost_policy_version: str
    grammar_policy_digest: str
    program_id: str
    program_digest: str
    total_cost: int
    component_breakdown: tuple[tuple[str, int], ...]
    schema_version: str = STATIC_FEATURE_COST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.cost_policy_id.strip() or not self.cost_policy_version.strip():
            raise ValueError("cost policy identity and version are required")
        if _SHA256_HEX_RE.fullmatch(self.grammar_policy_digest) is None:
            raise ValueError("grammar_policy_digest must be a lowercase SHA-256 digest")
        if not self.program_id.strip():
            raise ValueError("program_id is required")
        if _SHA256_HEX_RE.fullmatch(self.program_digest) is None:
            raise ValueError("program_digest must be a lowercase SHA-256 digest")
        if isinstance(self.total_cost, bool) or not isinstance(self.total_cost, int) or self.total_cost < 0:
            raise ValueError("total_cost must be a non-negative integer")
        for node_id, node_cost in self.component_breakdown:
            if not str(node_id).strip():
                raise ValueError("node identity in breakdown cannot be empty")
            if isinstance(node_cost, bool) or not isinstance(node_cost, int) or node_cost < 0:
                raise ValueError(f"component cost for node {node_id!r} must be a non-negative integer")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def compute_program_static_cost(
    program: FeatureProgram,
    grammar_policy: FeatureGrammarPolicy,
    cost_policy: StaticFeatureCostPolicy | None = None,
) -> StaticFeatureCost:
    """Computes a deterministic, pure static cost for a typed FeatureProgram.

    Consumes only the program structure and grammar policy.  Consumes zero
    dataset rows, zero targets, and zero runtime performance measurements.
    """
    if not isinstance(program, FeatureProgram):
        raise TypeError(f"expected FeatureProgram, got {type(program).__name__}")
    if not isinstance(grammar_policy, FeatureGrammarPolicy):
        raise TypeError(f"expected FeatureGrammarPolicy, got {type(grammar_policy).__name__}")
    if program.grammar_version != grammar_policy.grammar_version:
        raise ValueError(
            f"program grammar version {program.grammar_version!r} does not match grammar policy {grammar_policy.grammar_version!r}"
        )
    if cost_policy is None:
        cost_policy = StaticFeatureCostPolicy()
    elif not isinstance(cost_policy, StaticFeatureCostPolicy):
        raise TypeError(f"expected StaticFeatureCostPolicy, got {type(cost_policy).__name__}")

    if len(program.nodes) > grammar_policy.max_nodes:
        raise ValueError(
            f"program node count {len(program.nodes)} exceeds grammar policy max_nodes {grammar_policy.max_nodes}"
        )

    ref_depths: dict[str, int] = {f"column:{col}": 0 for col in program.input_columns}
    breakdown: list[tuple[str, int]] = []

    for node in program.nodes:
        if node.operator_id not in OPERATOR_REGISTRY:
            raise ValueError(f"unknown operator {node.operator_id!r} is not in grammar v1.0")
        op_weight = cost_policy.weight_for_operator(node.operator_id)

        for ref in node.input_refs:
            if ref not in ref_depths:
                raise ValueError(f"node {node.node_id!r} has unknown or forward reference: {ref!r}")

        depth = 1 + max(ref_depths[ref] for ref in node.input_refs)
        if depth > grammar_policy.max_depth:
            raise ValueError(
                f"program depth {depth} exceeds grammar policy max_depth {grammar_policy.max_depth}"
            )
        ref_depths[f"node:{node.node_id}"] = depth

        node_cost = (
            int(cost_policy.base_node_weight)
            + int(op_weight)
            + int(cost_policy.depth_weight * depth)
            + int(cost_policy.arity_weight * len(node.input_refs))
        )
        breakdown.append((node.node_id, node_cost))

    total_cost = sum(cost for _, cost in breakdown)
    return StaticFeatureCost(
        cost_policy_id=cost_policy.policy_id,
        cost_policy_version=cost_policy.policy_version,
        grammar_policy_digest=grammar_policy.digest,
        program_id=program.program_id,
        program_digest=program.digest,
        total_cost=total_cost,
        component_breakdown=tuple(breakdown),
    )
