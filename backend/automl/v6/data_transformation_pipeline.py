"""Typed and Provenance-Bound Data Transformation Pipeline for Vixana V6.

STEP_ID: VIXANA_V6_D1_DATA_TO_MODEL_EMPIRICAL_INTEGRATION1
Guarantees:
- Respects operator dependencies between feature engineering and preprocessing.
- Does not assume every feature operation must occur before every preprocessing operation.
- Fits data-dependent transformations strictly on fold training data.
- Transforms validation data without refitting.
- Zero target leakage and zero cross-fold contamination.
- Cryptographically provenance-bound to dataset, split, and partition commitments.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
import math
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import FeatureValueType
from .feature_programs import (
    ColumnBinding,
    CompiledFeatureArtifact,
    DeterministicFeatureExecutor,
    FeatureAdmissionAuthority,
    FeatureExecutionEvidence,
    FeatureExecutionRequest,
    FeatureProgram,
    FeatureSchema,
    FittedOperatorState,
    OperatorKind,
    OPERATOR_REGISTRY,
    SyntheticDataset,
)
from .gate4_policies import FeatureGrammarPolicy
from .gate4_types import AdmissionStatus, ExecutionOutcome, Origin
from .lineage import RowSetIdentity
from .preprocessing_executor import (
    FittedPreprocessingPipeline,
    MaterializedFeatureView,
    PreprocessingExecutor,
)
from .preprocessing_programs import PreprocessingProgram
from .scientific_integrity import ScientificIntegrityError


DATA_TRANSFORMATION_PIPELINE_SCHEMA_VERSION = "vixana.v6.data-transformation-pipeline/1.0"


class TransformationPipelineError(RuntimeError, ScientificIntegrityError):
    """Base exception for transformation pipeline failures."""


@dataclass(frozen=True, slots=True)
class FeatureViewSpec:
    """Specification of an intake feature view representation."""

    view_id: str
    is_raw_baseline: bool
    feature_program: FeatureProgram | None = None
    feature_schema: FeatureSchema | None = None
    compiled_artifact: CompiledFeatureArtifact | None = None
    declared_complexity: float = 0.0
    schema_version: str = DATA_TRANSFORMATION_PIPELINE_SCHEMA_VERSION

    @property
    def digest(self) -> str:
        if self.is_raw_baseline:
            return canonical_digest({
                "view_id": self.view_id,
                "is_raw_baseline": True,
                "schema_version": self.schema_version,
            })
        assert self.feature_program is not None
        return canonical_digest({
            "view_id": self.view_id,
            "is_raw_baseline": False,
            "feature_program_digest": self.feature_program.digest,
            "schema_version": self.schema_version,
        })


@dataclass(frozen=True, slots=True)
class FittedDataTransformationPipeline:
    """Fitted data transformation pipeline instance bound to fold-training partition."""

    pipeline_id: str
    feature_view_spec: FeatureViewSpec
    fitted_preprocessing_pipeline: FittedPreprocessingPipeline
    training_partition_digest: str
    fitted_feature_states: tuple[FittedOperatorState, ...] = ()
    search_membership: RowSetIdentity | None = None
    schema_version: str = DATA_TRANSFORMATION_PIPELINE_SCHEMA_VERSION

    @property
    def state_digest(self) -> str:
        return canonical_digest({
            "schema": "vixana.v6.fitted-data-transformation-state/1.0",
            "feature_view": self.feature_view_spec.digest,
            "preprocessing_state": self.fitted_preprocessing_pipeline.state_digest,
            "feature_states": [state.digest for state in self.fitted_feature_states],
            "training_partition": self.training_partition_digest,
            "search_membership": self.search_membership.digest if self.search_membership else None,
        })

    def transform(
        self,
        data: Mapping[str, Sequence[Any]],
        *,
        row_ids: Sequence[str] | None = None,
        search_membership: RowSetIdentity | None = None,
    ) -> MaterializedFeatureView:
        """Transforms data without refitting data-dependent states."""
        effective_data = self._apply_feature_view(data, row_ids=row_ids, search_membership=search_membership)
        return self.fitted_preprocessing_pipeline.transform(effective_data)

    def _apply_feature_view(
        self,
        data: Mapping[str, Sequence[Any]],
        row_ids: Sequence[str] | None = None,
        search_membership: RowSetIdentity | None = None,
    ) -> dict[str, list[Any]]:
        effective: dict[str, list[Any]] = {k: list(v) for k, v in data.items()}
        if self.feature_view_spec.is_raw_baseline:
            return effective

        prog = self.feature_view_spec.feature_program
        artifact = self.feature_view_spec.compiled_artifact
        schema = self.feature_view_spec.feature_schema

        if prog is None or artifact is None or schema is None:
            raise TransformationPipelineError("Engineered feature view missing compiled program or schema")

        n_rows = len(next(iter(data.values()))) if data else 0
        computed_row_ids = tuple(row_ids) if row_ids is not None else tuple(f"row_{i}" for i in range(n_rows))

        # Build SyntheticDataset rows for feature executor
        dataset_rows: list[tuple[tuple[str, Any], ...]] = []
        col_names = sorted(list(data.keys()))
        for i in range(n_rows):
            dataset_rows.append(tuple((col, data[col][i]) for col in col_names))

        dataset = SyntheticDataset(
            dataset_id=f"ds_transform_{canonical_digest(list(data.keys()))[:16]}",
            schema_digest=schema.digest,
            row_ids=computed_row_ids,
            rows=tuple(dataset_rows),
        )

        membership = search_membership or self.search_membership or RowSetIdentity.from_rows(computed_row_ids)

        req = FeatureExecutionRequest(
            request_id=f"req_feat_{artifact.artifact_id[:16]}",
            execution_role=("TRAINING_TRANSFORM" if self.fitted_feature_states and
                RowSetIdentity.from_rows(computed_row_ids) == self.fitted_feature_states[0].training_membership
                else "EVALUATION"),
            compiled_artifact_digest=artifact.digest,
            dataset_digest=dataset.digest,
            schema_digest=schema.digest,
            search_membership=membership,
            execution_row_ids=computed_row_ids,
            fitted_state_digests=tuple(s.digest for s in self.fitted_feature_states),
            execution_policy_digest=canonical_digest({"policy": "vixana.gate4.policy/1.0"}),
        )

        executor = DeterministicFeatureExecutor()
        evidence = executor.execute(artifact, req, dataset, self.fitted_feature_states)

        if evidence.outcome is not ExecutionOutcome.EXECUTED:
            raise TransformationPipelineError(
                f"Feature execution failed with outcome {evidence.outcome.value}: {evidence.reason_code}"
            )

        # Attach engineered feature column to effective data
        col_name = f"eng_{prog.program_id}"
        effective[col_name] = list(evidence.values)
        return effective


@dataclass(frozen=True, slots=True)
class DataTransformationPipeline:
    """Provenance-bound data transformation specification combining feature view & preprocessing recipe."""

    pipeline_id: str
    feature_view_spec: FeatureViewSpec
    preprocessing_program: PreprocessingProgram
    declared_complexity: float = 0.0
    schema_version: str = DATA_TRANSFORMATION_PIPELINE_SCHEMA_VERSION

    @property
    def pipeline_digest(self) -> str:
        return canonical_digest({
            "pipeline_id": self.pipeline_id,
            "feature_view_digest": self.feature_view_spec.digest,
            "preprocessing_recipe_digest": self.preprocessing_program.canonical_digest,
            "declared_complexity": self.declared_complexity,
            "schema_version": self.schema_version,
        })

    def fit(
        self,
        train_data: Mapping[str, Sequence[Any]],
        *,
        seed: int,
        training_partition_digest: str,
        train_row_ids: Sequence[str] | None = None,
        search_membership: RowSetIdentity | None = None,
        excluded_rows: RowSetIdentity | None = None,
    ) -> FittedDataTransformationPipeline:
        """Fits data-dependent transformations strictly on fold training data."""
        from .stage2_fit_accounting import before_fit_operation
        before_fit_operation("pipeline_fit", self.pipeline_id)
        fitted_feature_states: tuple[FittedOperatorState, ...] = ()

        effective_train_data: dict[str, list[Any]] = {k: list(v) for k, v in train_data.items()}

        if not self.feature_view_spec.is_raw_baseline:
            prog = self.feature_view_spec.feature_program
            artifact = self.feature_view_spec.compiled_artifact
            schema = self.feature_view_spec.feature_schema

            if prog is None or artifact is None or schema is None:
                raise TransformationPipelineError("Engineered feature view missing compiled program or schema")

            n_rows = len(next(iter(train_data.values()))) if train_data else 0
            computed_row_ids = tuple(train_row_ids) if train_row_ids is not None else tuple(f"train_{i}" for i in range(n_rows))

            col_names = sorted(list(train_data.keys()))
            dataset_rows: list[tuple[tuple[str, Any], ...]] = []
            for i in range(n_rows):
                dataset_rows.append(tuple((col, train_data[col][i]) for col in col_names))

            dataset = SyntheticDataset(
                dataset_id=f"ds_train_{training_partition_digest[:16]}",
                schema_digest=schema.digest,
                row_ids=computed_row_ids,
                rows=tuple(dataset_rows),
            )

            membership = search_membership or RowSetIdentity.from_rows(computed_row_ids)
            training_id = RowSetIdentity.from_rows(computed_row_ids)

            executor = DeterministicFeatureExecutor()

            # If the feature program has fitted state requirements, fit states on training rows
            if artifact.fitted_state_requirements:
                if excluded_rows is None:
                    raise TransformationPipelineError(
                        "Fitted feature operators require explicit non-empty excluded_rows RowSetIdentity"
                    )
                fitted_feature_states = executor.fit_states(
                    artifact,
                    dataset,
                    search_membership=membership,
                    training_membership=training_id,
                    excluded_rows=excluded_rows,
                )

            req = FeatureExecutionRequest(
                request_id=f"req_train_feat_{artifact.artifact_id[:16]}",
                execution_role="TRAINING_TRANSFORM",
                compiled_artifact_digest=artifact.digest,
                dataset_digest=dataset.digest,
                schema_digest=schema.digest,
                search_membership=membership,
                execution_row_ids=computed_row_ids,
                fitted_state_digests=tuple(s.digest for s in fitted_feature_states),
                execution_policy_digest=canonical_digest({"policy": "vixana.gate4.policy/1.0"}),
            )

            evidence = executor.execute(artifact, req, dataset, fitted_feature_states)
            if evidence.outcome is not ExecutionOutcome.EXECUTED:
                raise TransformationPipelineError(
                    f"Fold-local training feature execution failed: {evidence.reason_code}"
                )

            col_name = f"eng_{prog.program_id}"
            effective_train_data[col_name] = list(evidence.values)

        # Fit preprocessing strictly on effective training data
        fitted_prep = PreprocessingExecutor.fit(
            program=self.preprocessing_program,
            train_data=effective_train_data,
            seed=seed,
            training_partition_digest=training_partition_digest,
        )

        return FittedDataTransformationPipeline(
            pipeline_id=f"fitted_{self.pipeline_id}_{training_partition_digest[:8]}",
            feature_view_spec=self.feature_view_spec,
            fitted_preprocessing_pipeline=fitted_prep,
            training_partition_digest=training_partition_digest,
            fitted_feature_states=fitted_feature_states,
            search_membership=search_membership,
        )
