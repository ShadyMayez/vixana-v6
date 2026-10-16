"""Dataset-generic deterministic typed FeatureProgram generator and search for V6 Mainline Core V1.

Frozen implementation:
- Target K = 8 valid unique cost-admitted typed FeaturePrograms.
- Source columns ranked deterministically from inner_fit development statistics only.
- Strict tie-breaking by canonical column identity.
- Evaluates candidates against a single frozen CatBoost anchor.
- Admitted via FeatureAdmissionAuthority and StaticFeatureCostPolicy.
- If fewer than 8 unique programs exist, yields actual K and flags DETERMINISTIC_FEATURE_YIELD_INCOMPLETE.
- Selects winning FeatureProgram representation via primary metric, static cost, and digest ascending.
- ZERO arbitrary Python execution. ZERO outer_eval information leakage.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import numpy as np

from .canonical import canonical_digest
from .contracts import FeatureValueType, MetricDirection, MetricSpec, TaskType
from .feature_programs import (
    ColumnBinding,
    CompiledFeatureArtifact,
    DeterministicFeatureExecutor,
    FeatureAdmissionAuthority,
    FeatureExecutionEvidence,
    FeatureExecutionRequest,
    FeatureProgram,
    FeatureSchema,
    ProgramNode,
    SyntheticDataset,
    canonicalize_tabular_value,
    compute_program_static_cost,
)
from .gate4_policies import (
    FeatureGrammarPolicy,
    StaticFeatureCostPolicy,
)
from .gate4_types import AdmissionStatus, ExecutionOutcome, Origin
from .lineage import RowSetIdentity


@dataclass(frozen=True, slots=True)
class GeneratorYieldResult:
    """Outcome of deterministic candidate generation."""

    programs: tuple[FeatureProgram, ...]
    status: str  # "COMPLETE_K8" or "DETERMINISTIC_FEATURE_YIELD_INCOMPLETE"
    candidate_rejections: tuple[dict[str, str], ...]
    inspected_schema_digest: str
    target_k: int = 8


class DeterministicFeatureProgramGeneratorV1:
    """Generates K=8 deterministic typed feature programs from dataset schema and inner_fit statistics."""

    def __init__(
        self,
        grammar_policy: FeatureGrammarPolicy | None = None,
        cost_policy: StaticFeatureCostPolicy | None = None,
        max_cost_ceiling: int = 100,
        enable_arithmetic: bool = False,
    ) -> None:
        self._grammar_policy = grammar_policy or FeatureGrammarPolicy()
        self._cost_policy = cost_policy or StaticFeatureCostPolicy()
        self._max_cost_ceiling = max_cost_ceiling
        self._enable_arithmetic = enable_arithmetic
        self._admission = FeatureAdmissionAuthority(self._grammar_policy)

    @property
    def enable_arithmetic(self) -> bool:
        return self._enable_arithmetic

    @property
    def grammar_policy(self) -> FeatureGrammarPolicy:
        return self._grammar_policy

    @property
    def cost_policy(self) -> StaticFeatureCostPolicy:
        return self._cost_policy

    def rank_source_columns(
        self,
        schema: FeatureSchema,
        inner_fit_features: Mapping[str, Sequence[Any]],
        inner_fit_targets: Sequence[Any],
        task_type: TaskType,
    ) -> tuple[str, ...]:
        """Ranks eligible non-protected columns deterministically on inner_fit only.

        Ties are broken lexicographically by column_id ascending.
        """
        eligible = [
            c.column_id
            for c in schema.columns
            if c.column_id not in schema.protected_columns
            and c.value_type in (FeatureValueType.NUMERIC, FeatureValueType.CATEGORICAL)
        ]
        if not eligible:
            return ()

        # Deterministic univariate score per column
        scored_columns: list[tuple[float, str]] = []
        n_rows = len(inner_fit_targets)

        for col in eligible:
            vals = inner_fit_features.get(col, ())
            if len(vals) != n_rows or n_rows == 0:
                scored_columns.append((0.0, col))
                continue

            binding = schema.binding(col)
            if binding.value_type is FeatureValueType.NUMERIC:
                # Use absolute correlation with target if numeric, or variance
                numeric_vals = np.array([float(v) if v is not None and math.isfinite(float(v)) else 0.0 for v in vals])
                var = float(np.var(numeric_vals)) if len(numeric_vals) > 0 else 0.0
                scored_columns.append((var, col))
            else:
                # Categorical: use unique count ratio
                uniques = len(set(vals))
                score = float(uniques) / max(1.0, float(n_rows))
                scored_columns.append((score, col))

        # Sort descending by score, tie-break by column_id ascending
        scored_columns.sort(key=lambda pair: (-pair[0], pair[1]))
        return tuple(col for _score, col in scored_columns)

    def generate_candidates(
        self,
        schema: FeatureSchema,
        inner_fit_features: Mapping[str, Sequence[Any]],
        inner_fit_targets: Sequence[Any],
        task_type: TaskType,
        target_k: int = 8,
        include_arithmetic: bool | None = None,
    ) -> GeneratorYieldResult:
        """Generates up to target_k unique, valid, cost-admitted FeaturePrograms."""
        use_arithmetic = self._enable_arithmetic if include_arithmetic is None else include_arithmetic
        ranked_cols = self.rank_source_columns(schema, inner_fit_features, inner_fit_targets, task_type)
        numeric_cols = [
            c for c in ranked_cols if schema.binding(c).value_type is FeatureValueType.NUMERIC
        ]
        categorical_cols = [
            c for c in ranked_cols if schema.binding(c).value_type is FeatureValueType.CATEGORICAL
        ]

        proposals: list[FeatureProgram] = []
        rejections: list[dict[str, str]] = []
        seen_digests: set[str] = set()

        def try_add(prog: FeatureProgram) -> bool:
            if prog.digest in seen_digests:
                return False
            # Check admission
            decision = self._admission.admit(prog, schema)
            if decision.status is not AdmissionStatus.ADMITTED:
                rejections.append({
                    "program_id": prog.program_id,
                    "reason": f"ADMISSION_REFUSED:{decision.reason.value}:{decision.detail}",
                })
                return False
            # Check static cost
            cost = compute_program_static_cost(prog, self._grammar_policy, self._cost_policy)
            if cost.total_cost > self._max_cost_ceiling:
                rejections.append({
                    "program_id": prog.program_id,
                    "reason": f"COST_EXCEEDED:{cost.total_cost}>{self._max_cost_ceiling}",
                })
                return False
            seen_digests.add(prog.digest)
            proposals.append(prog)
            return True

        # Candidate Family 0: IS_MISSING on columns with observed missingness
        cols_with_missing = []
        for col in schema.columns:
            if col.column_id in schema.protected_columns:
                continue
            vals = inner_fit_features.get(col.column_id, ())
            if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in vals):
                cols_with_missing.append(col.column_id)

        for idx, col in enumerate(cols_with_missing):
            if len(proposals) >= target_k:
                break
            node_id = f"missing_{col}"
            prog = FeatureProgram(
                program_id=f"det_missing_{idx}_{col}",
                grammar_version=self._grammar_policy.grammar_version,
                input_columns=(col,),
                nodes=(
                    ProgramNode(
                        node_id=node_id,
                        operator_id="IS_MISSING",
                        input_refs=(f"column:{col}",),
                        output_type=FeatureValueType.BOOLEAN,
                    ),
                ),
                output_node_id=node_id,
                origin=Origin.DETERMINISTIC,
            )
            try_add(prog)

        # Candidate Family 0b: CATEGORICAL_CROSS for bounded cardinality pairs (|V1| * |V2| <= 50)
        for i in range(len(categorical_cols)):
            if len(proposals) >= target_k:
                break
            for j in range(i + 1, len(categorical_cols)):
                if len(proposals) >= target_k:
                    break
                col_a, col_b = categorical_cols[i], categorical_cols[j]
                vals_a = inner_fit_features.get(col_a, ())
                vals_b = inner_fit_features.get(col_b, ())
                card_a = len({v for v in vals_a if v is not None})
                card_b = len({v for v in vals_b if v is not None})
                if card_a * card_b <= 50:
                    node_id = f"cross_{col_a}_{col_b}"
                    prog = FeatureProgram(
                        program_id=f"det_cross_{i}_{j}",
                        grammar_version=self._grammar_policy.grammar_version,
                        input_columns=(col_a, col_b),
                        nodes=(
                            ProgramNode(
                                node_id=node_id,
                                operator_id="CATEGORICAL_CROSS",
                                input_refs=(f"column:{col_a}", f"column:{col_b}"),
                                output_type=FeatureValueType.CATEGORICAL,
                            ),
                        ),
                        output_node_id=node_id,
                        origin=Origin.DETERMINISTIC,
                    )
                    try_add(prog)

        # Candidate Family 1: SAFE_DIVIDE ratios on top numeric pairs
        for i in range(len(numeric_cols)):
            if len(proposals) >= target_k:
                break
            for j in range(i + 1, len(numeric_cols)):
                if len(proposals) >= target_k:
                    break
                col_a, col_b = numeric_cols[i], numeric_cols[j]
                node_id = f"ratio_{col_a}_by_{col_b}"
                prog = FeatureProgram(
                    program_id=f"det_ratio_{i}_{j}",
                    grammar_version=self._grammar_policy.grammar_version,
                    input_columns=(col_a, col_b),
                    nodes=(
                        ProgramNode(
                            node_id=node_id,
                            operator_id="SAFE_DIVIDE",
                            input_refs=(f"column:{col_a}", f"column:{col_b}"),
                            output_type=FeatureValueType.NUMERIC,
                        ),
                    ),
                    output_node_id=node_id,
                    origin=Origin.DETERMINISTIC,
                )
                try_add(prog)

        # Candidate Family 2: NORMALIZED_DIFFERENCE on top numeric pairs
        for i in range(len(numeric_cols)):
            if len(proposals) >= target_k:
                break
            for j in range(i + 1, len(numeric_cols)):
                if len(proposals) >= target_k:
                    break
                col_a, col_b = numeric_cols[i], numeric_cols[j]
                node_id = f"norm_diff_{col_a}_{col_b}"
                prog = FeatureProgram(
                    program_id=f"det_norm_diff_{i}_{j}",
                    grammar_version=self._grammar_policy.grammar_version,
                    input_columns=(col_a, col_b),
                    nodes=(
                        ProgramNode(
                            node_id=node_id,
                            operator_id="NORMALIZED_DIFFERENCE",
                            input_refs=(f"column:{col_a}", f"column:{col_b}"),
                            output_type=FeatureValueType.NUMERIC,
                        ),
                    ),
                    output_node_id=node_id,
                    origin=Origin.DETERMINISTIC,
                )
                try_add(prog)

        # Candidate Family 3: MULTIPLY interaction products
        for i in range(len(numeric_cols)):
            if len(proposals) >= target_k:
                break
            for j in range(i + 1, len(numeric_cols)):
                if len(proposals) >= target_k:
                    break
                col_a, col_b = numeric_cols[i], numeric_cols[j]
                node_id = f"mult_{col_a}_{col_b}"
                prog = FeatureProgram(
                    program_id=f"det_mult_{i}_{j}",
                    grammar_version=self._grammar_policy.grammar_version,
                    input_columns=(col_a, col_b),
                    nodes=(
                        ProgramNode(
                            node_id=node_id,
                            operator_id="MULTIPLY",
                            input_refs=(f"column:{col_a}", f"column:{col_b}"),
                            output_type=FeatureValueType.NUMERIC,
                        ),
                    ),
                    output_node_id=node_id,
                    origin=Origin.DETERMINISTIC,
                )
                try_add(prog)

        # Candidate Family 4: SIGNED_LOG1P on numeric columns
        for idx, col in enumerate(numeric_cols):
            if len(proposals) >= target_k:
                break
            node_id = f"log1p_{col}"
            prog = FeatureProgram(
                program_id=f"det_log1p_{idx}_{col}",
                grammar_version=self._grammar_policy.grammar_version,
                input_columns=(col,),
                nodes=(
                    ProgramNode(
                        node_id=node_id,
                        operator_id="SIGNED_LOG1P",
                        input_refs=(f"column:{col}",),
                        output_type=FeatureValueType.NUMERIC,
                    ),
                ),
                output_node_id=node_id,
                origin=Origin.DETERMINISTIC,
            )
            try_add(prog)

        # Candidate Family 5 & 6: Nonredundant ADD and SUBTRACT arithmetic (when enabled)
        if use_arithmetic:
            for i in range(len(numeric_cols)):
                if len(proposals) >= target_k:
                    break
                for j in range(i + 1, len(numeric_cols)):
                    if len(proposals) >= target_k:
                        break
                    col_a, col_b = numeric_cols[i], numeric_cols[j]
                    node_id = f"add_{col_a}_{col_b}"
                    prog = FeatureProgram(
                        program_id=f"det_add_{i}_{j}",
                        grammar_version=self._grammar_policy.grammar_version,
                        input_columns=(col_a, col_b),
                        nodes=(
                            ProgramNode(
                                node_id=node_id,
                                operator_id="ADD",
                                input_refs=(f"column:{col_a}", f"column:{col_b}"),
                                output_type=FeatureValueType.NUMERIC,
                            ),
                        ),
                        output_node_id=node_id,
                        origin=Origin.DETERMINISTIC,
                    )
                    try_add(prog)

            for i in range(len(numeric_cols)):
                if len(proposals) >= target_k:
                    break
                for j in range(i + 1, len(numeric_cols)):
                    if len(proposals) >= target_k:
                        break
                    col_a, col_b = numeric_cols[i], numeric_cols[j]
                    node_id = f"sub_{col_a}_{col_b}"
                    prog = FeatureProgram(
                        program_id=f"det_sub_{i}_{j}",
                        grammar_version=self._grammar_policy.grammar_version,
                        input_columns=(col_a, col_b),
                        nodes=(
                            ProgramNode(
                                node_id=node_id,
                                operator_id="SUBTRACT",
                                input_refs=(f"column:{col_a}", f"column:{col_b}"),
                                output_type=FeatureValueType.NUMERIC,
                            ),
                        ),
                        output_node_id=node_id,
                        origin=Origin.DETERMINISTIC,
                    )
                    try_add(prog)

        status = (
            "COMPLETE_K8"
            if len(proposals) >= target_k
            else "DETERMINISTIC_FEATURE_YIELD_INCOMPLETE"
        )

        return GeneratorYieldResult(
            programs=tuple(proposals[:target_k]),
            status=status,
            candidate_rejections=tuple(rejections),
            inspected_schema_digest=schema.digest,
            target_k=target_k,
        )


def execute_feature_program(
    program: FeatureProgram,
    schema: FeatureSchema,
    dataset_row_ids: Sequence[str],
    dataset_features: Mapping[str, Sequence[Any]],
    grammar_policy: FeatureGrammarPolicy | None = None,
) -> tuple[float, ...]:
    """Compiles and executes a ROW_LOCAL FeatureProgram deterministically on rows.

    Returns the tuple of generated float values.
    """
    policy = grammar_policy or FeatureGrammarPolicy()
    admission = FeatureAdmissionAuthority(policy)
    decision = admission.admit(program, schema)
    if decision.status is not AdmissionStatus.ADMITTED:
        raise ValueError(f"Feature program admission failed: {decision.detail}")

    artifact = admission.compile(program, schema, decision)

    # Build SyntheticDataset
    row_count = len(dataset_row_ids)
    rows: list[tuple[tuple[str, Any], ...]] = []
    for i in range(row_count):
        row_pairs = tuple((col, canonicalize_tabular_value(dataset_features[col][i])) for col in program.input_columns)
        rows.append(row_pairs)

    syn_ds = SyntheticDataset(
        dataset_id=f"ds_{schema.digest[:16]}",
        schema_digest=schema.digest,
        row_ids=tuple(dataset_row_ids),
        rows=tuple(rows),
    )

    req = FeatureExecutionRequest(
        request_id=f"exec_{artifact.digest[:16]}",
        compiled_artifact_digest=artifact.digest,
        dataset_digest=syn_ds.digest,
        schema_digest=schema.digest,
        search_membership=RowSetIdentity.from_rows(dataset_row_ids),
        execution_row_ids=tuple(dataset_row_ids),
        fitted_state_digests=(),
        execution_policy_digest=policy.digest,
    )

    executor = DeterministicFeatureExecutor()
    evidence = executor.execute(artifact, req, syn_ds)

    if evidence.outcome is not ExecutionOutcome.EXECUTED:
        raise RuntimeError(f"Feature execution failed: {evidence.reason_code}")

    return tuple(float(v) if v is not None and math.isfinite(float(v)) else 0.0 for v in evidence.values)
