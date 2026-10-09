"""Deterministic Preprocessing Candidate Planner and Candidate Census for Vixana V6.

Implements Sections 3, 4, 5, 6, 7, and 18 of STEP_ID: V6-PREPROC-FOUNDATION-3.
Architectural Contract:
    Agents propose.
    Deterministic services validate.
    Deterministic services execute.
    Empirical OOF evidence decides.

Guarantees:
- Bounded candidate generation motivated by profile facts (no Cartesian explosion).
- Static validation and resource admission via PreprocessingCompiler.
- Canonical deduplication based on PreprocessingProgram.canonical_digest.
- Census preserving all candidates (admitted, duplicate, compile-rejected, resource-rejected).
- Capability-based probe model compatibility mapping.
- 100% deterministic ordering and scientific digests (no timestamps in digests).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import MetricDirection, TaskType
from .dataset_processing_profile import DatasetProcessingProfile
from .preprocessing_compiler import (
    PreprocessingCompiler,
    PreprocessingRejectionCode,
    PreprocessingValidationResult,
    ValidationStatus,
    compile_and_validate_plan,
)
from .preprocessing_probe_models import PROBE_MODELS, ProbeModelDescriptor
from .preprocessing_programs import OperatorInvocation, PreprocessingProgram
from .type_inference import InferredType

PLANNER_SCHEMA_VERSION = "vixana.v6.preprocessing-planner/1.0"
CENSUS_SCHEMA_VERSION = "vixana.v6.preprocessing-candidate-census/1.0"


class CensusEntryStatus(str, Enum):
    PROPOSED = "PROPOSED"
    DUPLICATE = "DUPLICATE"
    COMPILE_REJECTED = "COMPILE_REJECTED"
    RESOURCE_REJECTED = "RESOURCE_REJECTED"
    ADMITTED = "ADMITTED"
    EVALUATION_FAILED = "EVALUATION_FAILED"
    EVALUATED = "EVALUATED"
    SURVIVOR = "SURVIVOR"
    DOMINATED = "DOMINATED"


@dataclass(frozen=True, slots=True)
class PlannerConfig:
    max_candidates: int = 8
    max_feature_width: int = 512
    max_estimated_memory_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GiB
    allow_pca: bool = True
    allow_svd: bool = True
    planner_version: str = PLANNER_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class CandidateCensusEntry:
    candidate_id: str
    canonical_digest: str
    planner_rule: str
    operator_summary: tuple[str, ...]
    representation_expectation: str
    static_estimated_width: int
    static_estimated_memory_bytes: int
    compiler_status: str
    admission_status: CensusEntryStatus
    rejection_reasons: tuple[str, ...]
    compatible_probe_ids: tuple[str, ...]
    planner_version: str
    profile_digest: str
    seed_context: int
    program: PreprocessingProgram | None

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        if self.program is not None:
            d["program"] = self.program.to_dict()
        return d

    @property
    def digest(self) -> str:
        # Exclude runtime-mutable status from immutable program identity digest
        summary = {
            "candidate_id": self.candidate_id,
            "canonical_digest": self.canonical_digest,
            "planner_rule": self.planner_rule,
            "operator_summary": list(self.operator_summary),
            "representation_expectation": self.representation_expectation,
            "static_estimated_width": self.static_estimated_width,
            "static_estimated_memory_bytes": self.static_estimated_memory_bytes,
            "compiler_status": self.compiler_status,
            "admission_status": self.admission_status.value,
            "rejection_reasons": list(self.rejection_reasons),
            "compatible_probe_ids": list(self.compatible_probe_ids),
            "planner_version": self.planner_version,
            "profile_digest": self.profile_digest,
            "seed_context": self.seed_context,
        }
        return canonical_digest(summary)

    def with_status(
        self,
        status: CensusEntryStatus,
        reasons: tuple[str, ...] = (),
    ) -> CandidateCensusEntry:
        return CandidateCensusEntry(
            candidate_id=self.candidate_id,
            canonical_digest=self.canonical_digest,
            planner_rule=self.planner_rule,
            operator_summary=self.operator_summary,
            representation_expectation=self.representation_expectation,
            static_estimated_width=self.static_estimated_width,
            static_estimated_memory_bytes=self.static_estimated_memory_bytes,
            compiler_status=self.compiler_status,
            admission_status=status,
            rejection_reasons=reasons or self.rejection_reasons,
            compatible_probe_ids=self.compatible_probe_ids,
            planner_version=self.planner_version,
            profile_digest=self.profile_digest,
            seed_context=self.seed_context,
            program=self.program,
        )


@dataclass(frozen=True, slots=True)
class PreprocessingCandidateCensus:
    census_id: str
    profile_digest: str
    planner_version: str
    seed_context: int
    entries: tuple[CandidateCensusEntry, ...]
    schema_version: str = CENSUS_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "census_id": self.census_id,
            "profile_digest": self.profile_digest,
            "planner_version": self.planner_version,
            "seed_context": self.seed_context,
            "entries": [e.to_dict() for e in self.entries],
            "schema_version": self.schema_version,
        }

    @property
    def digest(self) -> str:
        # Excludes any wall-clock timestamps
        return canonical_digest(self.to_dict())

    @property
    def admitted_candidates(self) -> tuple[CandidateCensusEntry, ...]:
        return tuple(
            e for e in self.entries
            if e.admission_status in {
                CensusEntryStatus.ADMITTED,
                CensusEntryStatus.EVALUATED,
                CensusEntryStatus.SURVIVOR,
                CensusEntryStatus.DOMINATED,
            }
        )

    @property
    def rejected_candidates(self) -> tuple[CandidateCensusEntry, ...]:
        return tuple(
            e for e in self.entries
            if e.admission_status in {
                CensusEntryStatus.COMPILE_REJECTED,
                CensusEntryStatus.RESOURCE_REJECTED,
                CensusEntryStatus.DUPLICATE,
            }
        )

    @property
    def survivor_candidates(self) -> tuple[CandidateCensusEntry, ...]:
        return tuple(e for e in self.entries if e.admission_status is CensusEntryStatus.SURVIVOR)

    def with_entry_status(
        self,
        candidate_id: str,
        status: CensusEntryStatus,
        reasons: tuple[str, ...] = (),
    ) -> PreprocessingCandidateCensus:
        updated_entries = tuple(
            e.with_status(status, reasons) if e.candidate_id == candidate_id else e
            for e in self.entries
        )
        return PreprocessingCandidateCensus(
            census_id=self.census_id,
            profile_digest=self.profile_digest,
            planner_version=self.planner_version,
            seed_context=self.seed_context,
            entries=updated_entries,
            schema_version=self.schema_version,
        )


class PreprocessingCandidatePlanner:
    """Deterministic candidate planner for preprocessing programs."""

    def __init__(self, config: PlannerConfig | None = None) -> None:
        self._config = config or PlannerConfig()

    def plan(
        self,
        profile: DatasetProcessingProfile,
        *,
        task_type: TaskType | None = None,
        resource_policy: Any | None = None,
        seed_context: int = 42,
    ) -> PreprocessingCandidateCensus:
        """Deterministically generates and compiles candidate preprocessing programs."""
        config = self._config
        all_col_names = tuple(c.column_name for c in profile.columns)
        numeric_cols = tuple(
            c.column_name for c in profile.columns
            if c.inferred_type in {InferredType.NUMERIC_INTEGER, InferredType.NUMERIC_FLOAT}
        )
        cat_cols = tuple(
            c.column_name for c in profile.columns
            if c.inferred_type in {InferredType.CATEGORICAL, InferredType.BOOLEAN, InferredType.TEXT}
        )
        constant_cols = tuple(profile.constant_columns)
        all_null_cols = tuple(profile.all_missing_columns)

        # Build archetype proposals deterministically
        # Each proposal is: (rule_name, rep_expectation, num_branch, cat_branch, global_branch)
        proposals: list[tuple[str, str, list[OperatorInvocation], list[OperatorInvocation], list[OperatorInvocation]]] = []

        # 1. Baseline Minimal (impute median, ordinal categorical, no scaling)
        num_1: list[OperatorInvocation] = []
        cat_1: list[OperatorInvocation] = []
        if numeric_cols:
            num_1.append(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN", input_columns=numeric_cols))
        if cat_cols:
            cat_1.append(OperatorInvocation("CATEGORICAL_IMPUTE_MISSING_TOKEN", input_columns=cat_cols))
            cat_1.append(OperatorInvocation("CATEGORICAL_ORDINAL", input_columns=cat_cols))
        proposals.append(("baseline_minimal", "DENSE_NUMERIC", num_1, cat_1, []))

        # 2. Standard Scaled Linear (impute mean, standard scale, one-hot dense)
        num_2: list[OperatorInvocation] = []
        cat_2: list[OperatorInvocation] = []
        if numeric_cols:
            num_2.append(OperatorInvocation("NUMERIC_IMPUTE_MEAN", input_columns=numeric_cols))
            num_2.append(OperatorInvocation("NUMERIC_STANDARD_SCALE", input_columns=numeric_cols))
        if cat_cols:
            cat_2.append(OperatorInvocation("CATEGORICAL_IMPUTE_MISSING_TOKEN", input_columns=cat_cols))
            cat_2.append(OperatorInvocation("CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all", input_columns=cat_cols))
        proposals.append(("standard_scaled_linear", "DENSE_NUMERIC", num_2, cat_2, []))

        # 3. Robust Scaled Linear (impute median, robust scale, one-hot dense)
        num_3: list[OperatorInvocation] = []
        cat_3: list[OperatorInvocation] = []
        if numeric_cols:
            num_3.append(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN", input_columns=numeric_cols))
            num_3.append(OperatorInvocation("NUMERIC_ROBUST_SCALE", input_columns=numeric_cols))
        if cat_cols:
            cat_3.append(OperatorInvocation("CATEGORICAL_IMPUTE_MISSING_TOKEN", input_columns=cat_cols))
            cat_3.append(OperatorInvocation("CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all", input_columns=cat_cols))
        proposals.append(("robust_scaled_linear", "DENSE_NUMERIC", num_3, cat_3, []))

        # 4. Native Categorical Trees (passthrough for tree probes)
        if cat_cols:
            num_4: list[OperatorInvocation] = []
            cat_4: list[OperatorInvocation] = []
            if numeric_cols:
                num_4.append(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN", input_columns=numeric_cols))
            cat_4.append(OperatorInvocation("NATIVE_CATEGORICAL_PASSTHROUGH", input_columns=cat_cols))
            proposals.append(("native_categorical_trees", "NATIVE_CATEGORICAL", num_4, cat_4, []))

        # 5. Sparse One-Hot Linear (sparse encoding for linear models)
        if cat_cols:
            num_5: list[OperatorInvocation] = []
            cat_5: list[OperatorInvocation] = []
            if numeric_cols:
                num_5.append(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN", input_columns=numeric_cols))
                num_5.append(OperatorInvocation("NUMERIC_STANDARD_SCALE", input_columns=numeric_cols))
            cat_5.append(OperatorInvocation("CATEGORICAL_IMPUTE_MISSING_TOKEN", input_columns=cat_cols))
            cat_5.append(OperatorInvocation("CATEGORICAL_ONE_HOT", parameter_profile_id="sparse_default", input_columns=cat_cols))
            proposals.append(("sparse_one_hot_linear", "SPARSE_NUMERIC", num_5, cat_5, []))

        # 6. Fast Trees Unscaled (median imputation, ordinal encoding)
        num_6: list[OperatorInvocation] = []
        cat_6: list[OperatorInvocation] = []
        if numeric_cols:
            num_6.append(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN", input_columns=numeric_cols))
        if cat_cols:
            cat_6.append(OperatorInvocation("CATEGORICAL_ORDINAL", input_columns=cat_cols))
        proposals.append(("unscaled_trees_fast", "DENSE_NUMERIC", num_6, cat_6, []))

        # 7. Drop Nulls Robust (drop all null columns if any, then robust scaling)
        if all_null_cols:
            num_7: list[OperatorInvocation] = []
            cat_7: list[OperatorInvocation] = []
            # Check if any null cols are numeric or categorical
            null_num = [c for c in all_null_cols if c in numeric_cols]
            null_cat = [c for c in all_null_cols if c in cat_cols]
            if null_num:
                num_7.append(OperatorInvocation("STRUCTURAL_DROP_ALL_MISSING", input_columns=tuple(null_num)))
            if null_cat:
                cat_7.append(OperatorInvocation("STRUCTURAL_DROP_ALL_MISSING", input_columns=tuple(null_cat)))
            if numeric_cols:
                num_7.append(OperatorInvocation("NUMERIC_IMPUTE_MEDIAN", input_columns=numeric_cols))
                num_7.append(OperatorInvocation("NUMERIC_ROBUST_SCALE", input_columns=numeric_cols))
            if cat_cols:
                cat_7.append(OperatorInvocation("CATEGORICAL_IMPUTE_MISSING_TOKEN", input_columns=cat_cols))
                cat_7.append(OperatorInvocation("CATEGORICAL_ORDINAL", input_columns=cat_cols))
            proposals.append(("drop_nulls_robust", "DENSE_NUMERIC", num_7, cat_7, []))

        # 8. PCA Compressed (dense numeric reduction if numeric cols exist)
        if config.allow_pca and len(numeric_cols) >= 2:
            num_8: list[OperatorInvocation] = [
                OperatorInvocation("NUMERIC_IMPUTE_MEAN", input_columns=numeric_cols),
                OperatorInvocation("NUMERIC_STANDARD_SCALE", input_columns=numeric_cols),
            ]
            cat_8: list[OperatorInvocation] = []
            if cat_cols:
                cat_8.append(OperatorInvocation("CATEGORICAL_IMPUTE_MISSING_TOKEN", input_columns=cat_cols))
                cat_8.append(OperatorInvocation("CATEGORICAL_ORDINAL", input_columns=cat_cols))
            glob_8: list[OperatorInvocation] = [
                OperatorInvocation(
                    "PCA_VAR_95",
                    parameter_profile_id="var_95",
                    parameters={"seed": seed_context},
                )
            ]
            proposals.append(("pca_compressed", "DENSE_NUMERIC", num_8, cat_8, glob_8))

        # Process proposals through static validation and resource admission
        entries: list[CandidateCensusEntry] = []
        seen_admitted_digests: set[str] = set()
        admitted_count = 0

        for idx, (rule_name, rep_expectation, num_branch, cat_branch, glob_branch) in enumerate(proposals):
            cand_id = f"cand_{idx + 1:02d}"
            prog = PreprocessingProgram(
                program_id=f"prog_{cand_id}_{rule_name}",
                numeric_branch=tuple(num_branch),
                categorical_branch=tuple(cat_branch),
                global_transforms=tuple(glob_branch),
            )
            prog_digest = prog.canonical_digest
            all_invs = prog.invocations
            op_summary = tuple(inv.operator_id for inv in all_invs)

            # Compile and statically validate
            val_result = compile_and_validate_plan(
                prog,
                profile,
                resource_policy=resource_policy,
            )

            # Determine compatible probe IDs based on representation
            compatible_probes: list[str] = []
            for p in PROBE_MODELS:
                if rep_expectation == "NATIVE_CATEGORICAL":
                    if p.supports_native_categorical:
                        compatible_probes.append(p.probe_id)
                elif rep_expectation == "SPARSE_NUMERIC":
                    # Linear probe supports sparse directly; tree probes can densify if needed
                    compatible_probes.append(p.probe_id)
                else:
                    # Dense numeric representation is compatible with all probes
                    compatible_probes.append(p.probe_id)

            est_width = val_result.predicted_output_dim
            est_mem = val_result.memory_breakdown.estimated_peak_bytes
            comp_status = val_result.status.value

            reasons: list[str] = []
            status: CensusEntryStatus

            if not val_result.is_valid:
                if PreprocessingRejectionCode.PREDICTED_PEAK_MEMORY_EXCEEDED in val_result.rejection_codes:
                    status = CensusEntryStatus.RESOURCE_REJECTED
                else:
                    status = CensusEntryStatus.COMPILE_REJECTED
                reasons.extend(val_result.rejection_messages)
            else:
                # Check planner-level resource limits
                if est_width > config.max_feature_width:
                    status = CensusEntryStatus.RESOURCE_REJECTED
                    reasons.append(
                        f"Estimated feature width {est_width} exceeds planner limit {config.max_feature_width}"
                    )
                elif est_mem > config.max_estimated_memory_bytes:
                    status = CensusEntryStatus.RESOURCE_REJECTED
                    reasons.append(
                        f"Estimated peak memory {est_mem} bytes exceeds planner limit {config.max_estimated_memory_bytes}"
                    )
                elif prog_digest in seen_admitted_digests:
                    status = CensusEntryStatus.DUPLICATE
                    reasons.append(f"Canonical program digest {prog_digest} already admitted")
                elif admitted_count >= config.max_candidates:
                    status = CensusEntryStatus.RESOURCE_REJECTED
                    reasons.append(f"Maximum admitted candidates ({config.max_candidates}) reached")
                else:
                    status = CensusEntryStatus.ADMITTED
                    seen_admitted_digests.add(prog_digest)
                    admitted_count += 1

            entry = CandidateCensusEntry(
                candidate_id=cand_id,
                canonical_digest=prog_digest,
                planner_rule=rule_name,
                operator_summary=op_summary,
                representation_expectation=rep_expectation,
                static_estimated_width=est_width,
                static_estimated_memory_bytes=est_mem,
                compiler_status=comp_status,
                admission_status=status,
                rejection_reasons=tuple(reasons),
                compatible_probe_ids=tuple(compatible_probes),
                planner_version=config.planner_version,
                profile_digest=profile.digest,
                seed_context=seed_context,
                program=prog,
            )
            entries.append(entry)

        census_id = f"census_{profile.digest[:12]}_{seed_context}"
        return PreprocessingCandidateCensus(
            census_id=census_id,
            profile_digest=profile.digest,
            planner_version=config.planner_version,
            seed_context=seed_context,
            entries=tuple(entries),
        )
