"""Replay-only calibration candidates with explicit exclusion lineage."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .contracts import FitLineage, PredictionBlock, PredictionKind
from .lineage import (
    ExclusionEvidence,
    ExclusionLineageAuthority,
    ExclusionProofStatus,
    FitStageKind,
    LineageProofError,
    RowSetIdentity,
)


class CalibratorKind(str, Enum):
    IDENTITY = "IDENTITY"
    TEMPERATURE = "TEMPERATURE"
    BINARY_SIGMOID = "BINARY_SIGMOID"


@dataclass(frozen=True, slots=True)
class CalibrationLineage:
    training_membership_digest: str
    evaluated_rows: RowSetIdentity
    calibrator_exclusion_evidence: ExclusionEvidence | None
    cross_fitted: bool

    def __post_init__(self) -> None:
        if len(self.training_membership_digest) != 64 or any(
            ch not in "0123456789abcdef"
            for ch in self.training_membership_digest
        ):
            raise ValueError("calibration training membership must be a SHA-256 digest")
        if self.calibrator_exclusion_evidence is not None and any(
            stage.training_membership_digest != self.training_membership_digest
            for stage in self.calibrator_exclusion_evidence.stages
        ):
            raise ValueError(
                "calibrator exclusion evidence belongs to another training membership"
            )
        if self.calibrator_exclusion_evidence is not None:
            ExclusionLineageAuthority().require_stage_kinds(
                self.calibrator_exclusion_evidence, (FitStageKind.CALIBRATOR,)
            )

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "CalibrationLineage":
        raw_rows = value["evaluated_rows"]
        return cls(
            training_membership_digest=str(value["training_membership_digest"]),
            evaluated_rows=RowSetIdentity(
                row_ids=tuple(str(row_id) for row_id in raw_rows["row_ids"]),
                schema_version=str(raw_rows.get("schema_version", "vixana.v6.exclusion-lineage/1.0")),
            ),
            calibrator_exclusion_evidence=(
                ExclusionEvidence.from_dict(value["calibrator_exclusion_evidence"])
                if value.get("calibrator_exclusion_evidence") is not None
                else None
            ),
            cross_fitted=bool(value["cross_fitted"]),
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class CalibrationState:
    calibration_id: str
    kind: CalibratorKind
    parameters: tuple[tuple[str, float], ...]
    lineage: CalibrationLineage
    source_prediction_digest: str

    def __post_init__(self) -> None:
        if not self.calibration_id.strip():
            raise ValueError("calibration identity is required")
        names = [name for name, _value in self.parameters]
        if len(names) != len(set(names)) or any(
            not math.isfinite(value) for _name, value in self.parameters
        ):
            raise ValueError("calibration parameters must be unique and finite")
        expected = {
            CalibratorKind.IDENTITY: set(),
            CalibratorKind.TEMPERATURE: {"temperature"},
            CalibratorKind.BINARY_SIGMOID: {"slope", "intercept"},
        }[self.kind]
        if set(names) != expected:
            raise ValueError(f"{self.kind.value} requires parameters {sorted(expected)}")
        parameter_map = dict(self.parameters)
        if self.kind is CalibratorKind.TEMPERATURE and parameter_map["temperature"] <= 0.0:
            raise ValueError("calibration temperature must be positive")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "CalibrationState":
        return cls(
            calibration_id=str(value["calibration_id"]),
            kind=CalibratorKind(str(value["kind"])),
            parameters=tuple(
                (str(name), float(parameter)) for name, parameter in value["parameters"]
            ),
            lineage=CalibrationLineage.from_dict(value["lineage"]),
            source_prediction_digest=str(value["source_prediction_digest"]),
        )


class ScriptedCalibrator:
    """Applies committed parameters; it has no parameter-fitting method."""

    def apply(self, block: PredictionBlock, state: CalibrationState) -> PredictionBlock:
        if not block.is_complete:
            raise ValueError("calibration requires complete prediction evidence")
        if block.effective_kind is not PredictionKind.PROBABILITY:
            if state.kind is not CalibratorKind.IDENTITY:
                raise ValueError("non-identity calibration requires probability predictions")
        if state.source_prediction_digest != block.digest:
            raise ValueError("calibration state belongs to different source predictions")
        evaluation_rows = RowSetIdentity.from_rows(block.row_ids)
        if state.lineage.evaluated_rows != evaluation_rows:
            raise ValueError("calibration lineage does not identify evaluated rows")
        authority = ExclusionLineageAuthority()
        derived_evidence: ExclusionEvidence | None
        if state.kind is CalibratorKind.IDENTITY:
            derived_evidence = block.fit_lineage.exclusion_evidence
            if state.lineage.cross_fitted:
                authority.require_stage_kinds(
                    derived_evidence,
                    (FitStageKind.PREPROCESSING, FitStageKind.LEARNER),
                )
                authority.require(derived_evidence, block.row_ids)
        else:
            if state.lineage.cross_fitted:
                authority.require_stage_kinds(
                    block.fit_lineage.exclusion_evidence,
                    (FitStageKind.PREPROCESSING, FitStageKind.LEARNER),
                )
            try:
                derived_evidence = authority.reduce(
                    subject_id=f"calibration:{state.calibration_id}",
                    parents=(
                        block.fit_lineage.exclusion_evidence,
                        state.lineage.calibrator_exclusion_evidence,
                    ),
                )
            except LineageProofError:
                if state.lineage.cross_fitted:
                    raise
                derived_evidence = None
            if derived_evidence is not None:
                decision = authority.evaluate(derived_evidence, block.row_ids)
                if decision.status is ExclusionProofStatus.LINEAGE_CONFLICT:
                    raise LineageProofError(decision.status, decision.reason_code)
                if state.lineage.cross_fitted:
                    authority.require(derived_evidence, block.row_ids)
        if state.kind is CalibratorKind.IDENTITY:
            calibrated_values = block.values
        elif state.kind is CalibratorKind.TEMPERATURE:
            temperature = dict(state.parameters)["temperature"]
            calibrated_values = tuple(
                _temperature_row(row, temperature) for row in block.values
            )
        else:
            if len(block.class_order) != 2:
                raise ValueError("binary sigmoid calibration requires exactly two classes")
            parameters = dict(state.parameters)
            calibrated_values = tuple(
                _sigmoid_row(row, parameters["slope"], parameters["intercept"])
                for row in block.values
            )

        preprocessing_digest = canonical_digest(
            {
                "source": block.fitted_state_digest,
                "calibration_state": state.digest,
            }
        )
        fit_digest = canonical_digest(
            {"calibration": state.digest, "source_prediction": block.digest}
        )
        recipe_digest = canonical_digest(
            {"source_recipe": block.recipe_digest, "calibrator": state.kind.value}
        )
        lineage = FitLineage(
            training_membership_digest=state.lineage.training_membership_digest,
            preprocessing_state_digest=preprocessing_digest,
            learner_fit_digest=fit_digest,
            excluded_row_ids_digest=(
                evaluation_rows.digest
                if state.lineage.cross_fitted
                else None
            ),
            dataset_digest=block.fit_lineage.dataset_digest,
            task_digest=block.fit_lineage.task_digest,
            training_partition_id="calibration-partition",
            recipe_digest=recipe_digest,
            learner_id=f"calibrator:{state.kind.value.lower()}",
            random_seed=block.fit_lineage.random_seed,
            resource_policy_digest=block.fit_lineage.resource_policy_digest,
            software_digest=block.fit_lineage.software_digest,
            configuration_digest=state.digest,
            parent_lineage_digests=(block.fit_lineage.digest,),
            exclusion_evidence=derived_evidence,
        )
        return PredictionBlock(
            block_id=f"{block.block_id}__{state.kind.value.lower()}",
            row_ids=block.row_ids,
            values=calibrated_values,
            class_order=block.class_order,
            completeness_mask=block.completeness_mask,
            evaluation_scope=block.evaluation_scope,
            fit_lineage=lineage,
            prediction_kind=block.effective_kind,
            partition_id=block.partition_id,
            fold_id=block.fold_id,
            learner_id=lineage.learner_id,
            recipe_digest=recipe_digest,
            fitted_state_digest=preprocessing_digest,
            training_partition_digest=lineage.training_membership_digest,
            parent_prediction_digests=(block.digest,),
        )


def _temperature_row(row: tuple[float, ...], temperature: float) -> tuple[float, ...]:
    powered = tuple(value ** (1.0 / temperature) for value in row)
    denominator = sum(powered)
    if denominator <= 0.0:
        raise ValueError("temperature calibration received an all-zero probability row")
    return tuple(value / denominator for value in powered)


def _sigmoid_row(
    row: tuple[float, ...], slope: float, intercept: float
) -> tuple[float, float]:
    positive = row[1]
    if positive <= 0.0 or positive >= 1.0:
        raise ValueError(
            "binary sigmoid requires open-interval probabilities; use explicit protection first"
        )
    logit = math.log(positive / (1.0 - positive))
    calibrated = 1.0 / (1.0 + math.exp(-(slope * logit + intercept)))
    return (1.0 - calibrated, calibrated)
