"""Authoritative exclusion-lineage proofs for Vixana V6.

An exclusion claim is evidence only when every score-affecting fitted stage in
its reduced ancestry proves exclusion of the exact same canonical row set.
Labels, fold names, provenance modes, and booleans are never proof.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Mapping

from .canonical import canonical_digest, to_primitive


LINEAGE_SCHEMA_VERSION = "vixana.v6.exclusion-lineage/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


class ExclusionProofStatus(str, Enum):
    PROVEN_CROSS_FITTED = "PROVEN_CROSS_FITTED"
    NOT_CROSS_FITTED = "NOT_CROSS_FITTED"
    INSUFFICIENT_LINEAGE = "INSUFFICIENT_LINEAGE"
    LINEAGE_CONFLICT = "LINEAGE_CONFLICT"


class FitStageKind(str, Enum):
    PREPROCESSING = "PREPROCESSING"
    TARGET_ENCODING = "TARGET_ENCODING"
    LEARNER = "LEARNER"
    ENSEMBLE_WEIGHT = "ENSEMBLE_WEIGHT"
    CALIBRATOR = "CALIBRATOR"


class LineageProofError(ValueError):
    def __init__(self, status: ExclusionProofStatus, detail: str) -> None:
        super().__init__(f"{status.value}: {detail}")
        self.status = status
        self.detail = detail


@dataclass(frozen=True, slots=True)
class RowSetIdentity:
    """Canonical set identity; row ordering cannot alter the proof."""

    row_ids: tuple[str, ...]
    schema_version: str = LINEAGE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.row_ids or any(not row_id.strip() for row_id in self.row_ids):
            raise ValueError("row-set identity requires non-empty row IDs")
        if tuple(sorted(self.row_ids)) != self.row_ids:
            raise ValueError("row-set identities must be canonicalized in sorted order")
        if len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("row-set identities cannot contain duplicate rows")

    @classmethod
    def from_rows(cls, row_ids: Iterable[str]) -> "RowSetIdentity":
        materialized = tuple(row_ids)
        if len(set(materialized)) != len(materialized):
            raise ValueError("row-set identities cannot contain duplicate rows")
        return cls(tuple(sorted(materialized)))

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class FitStageExclusion:
    stage_id: str
    stage_kind: FitStageKind
    excluded_rows: RowSetIdentity
    training_rows: RowSetIdentity

    def __post_init__(self) -> None:
        if not self.stage_id.strip():
            raise ValueError("fit-stage exclusion requires a stage identity")
        overlap = set(self.excluded_rows.row_ids) & set(self.training_rows.row_ids)
        if overlap:
            raise ValueError(
                f"fit stage cannot both train on and exclude rows: {sorted(overlap)}"
            )

    @property
    def training_membership_digest(self) -> str:
        return self.training_rows.digest

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ExclusionEvidence:
    """Reduced proof containing every score-affecting fitted ancestor stage."""

    subject_id: str
    stages: tuple[FitStageExclusion, ...]
    parent_evidence_digests: tuple[str, ...] = ()
    schema_version: str = LINEAGE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.subject_id.strip() or not self.stages:
            raise ValueError("exclusion evidence requires a subject and fitted stages")
        stage_ids = [stage.stage_id for stage in self.stages]
        if len(stage_ids) != len(set(stage_ids)):
            raise ValueError("reduced exclusion stage identities must be unique")
        if tuple(sorted(stage_ids)) != tuple(stage_ids):
            raise ValueError("reduced exclusion stages must use canonical ordering")
        if len(set(self.parent_evidence_digests)) != len(self.parent_evidence_digests):
            raise ValueError("parent exclusion evidence identities must be unique")
        if any(
            _SHA256_RE.fullmatch(value) is None
            for value in self.parent_evidence_digests
        ):
            raise ValueError("parent exclusion evidence must use SHA-256 identities")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def excluded_row_set_digests(self) -> tuple[str, ...]:
        return tuple(sorted({stage.excluded_rows.digest for stage in self.stages}))

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ExclusionEvidence":
        return cls(
            subject_id=str(value["subject_id"]),
            stages=tuple(
                FitStageExclusion(
                    stage_id=str(stage["stage_id"]),
                    stage_kind=FitStageKind(str(stage["stage_kind"])),
                    excluded_rows=RowSetIdentity(
                        row_ids=tuple(str(row_id) for row_id in stage["excluded_rows"]["row_ids"]),
                        schema_version=str(
                            stage["excluded_rows"].get(
                                "schema_version", LINEAGE_SCHEMA_VERSION
                            )
                        ),
                    ),
                    training_rows=RowSetIdentity(
                        row_ids=tuple(
                            str(row_id)
                            for row_id in stage["training_rows"]["row_ids"]
                        ),
                        schema_version=str(
                            stage["training_rows"].get(
                                "schema_version", LINEAGE_SCHEMA_VERSION
                            )
                        ),
                    ),
                )
                for stage in value["stages"]
            ),
            parent_evidence_digests=tuple(
                str(digest) for digest in value.get("parent_evidence_digests", ())
            ),
            schema_version=str(value.get("schema_version", LINEAGE_SCHEMA_VERSION)),
        )


@dataclass(frozen=True, slots=True)
class ExclusionDecision:
    status: ExclusionProofStatus
    evaluation_rows: RowSetIdentity
    evidence_digest: str | None
    reason_code: str


class ExclusionLineageAuthority:
    """The only component allowed to establish V6 cross-fit proof status."""

    def direct(
        self,
        *,
        subject_id: str,
        stages: Iterable[
            tuple[str, FitStageKind, Iterable[str], Iterable[str]]
        ],
    ) -> ExclusionEvidence:
        reduced = tuple(
            sorted(
                (
                    FitStageExclusion(
                        stage_id=stage_id,
                        stage_kind=stage_kind,
                        excluded_rows=RowSetIdentity.from_rows(row_ids),
                        training_rows=RowSetIdentity.from_rows(training_row_ids),
                    )
                    for stage_id, stage_kind, row_ids, training_row_ids in stages
                ),
                key=lambda stage: stage.stage_id,
            )
        )
        return ExclusionEvidence(subject_id=subject_id, stages=reduced)

    def reduce(
        self,
        *,
        subject_id: str,
        parents: Iterable[ExclusionEvidence | None],
        direct_stages: Iterable[
            tuple[str, FitStageKind, Iterable[str], Iterable[str]]
        ] = (),
    ) -> ExclusionEvidence:
        parent_values = tuple(parents)
        if any(parent is None for parent in parent_values):
            raise LineageProofError(
                ExclusionProofStatus.INSUFFICIENT_LINEAGE,
                "a score-affecting parent has no exclusion evidence",
            )
        concrete_parents = tuple(
            parent for parent in parent_values if parent is not None
        )
        stages = [stage for parent in concrete_parents for stage in parent.stages]
        stages.extend(
            FitStageExclusion(
                stage_id=stage_id,
                stage_kind=stage_kind,
                excluded_rows=RowSetIdentity.from_rows(row_ids),
                training_rows=RowSetIdentity.from_rows(training_row_ids),
            )
            for stage_id, stage_kind, row_ids, training_row_ids in direct_stages
        )
        if not stages:
            raise LineageProofError(
                ExclusionProofStatus.INSUFFICIENT_LINEAGE,
                "no fitted-stage exclusion evidence was supplied",
            )
        by_id: dict[str, FitStageExclusion] = {}
        for stage in stages:
            existing = by_id.get(stage.stage_id)
            if existing is not None and existing != stage:
                raise LineageProofError(
                    ExclusionProofStatus.LINEAGE_CONFLICT,
                    f"conflicting exclusion evidence for stage {stage.stage_id!r}",
                )
            by_id[stage.stage_id] = stage
        return ExclusionEvidence(
            subject_id=subject_id,
            stages=tuple(by_id[stage_id] for stage_id in sorted(by_id)),
            parent_evidence_digests=tuple(
                sorted({parent.digest for parent in concrete_parents})
            ),
        )

    def evaluate(
        self,
        evidence: ExclusionEvidence | None,
        evaluation_row_ids: Iterable[str],
    ) -> ExclusionDecision:
        evaluation_rows = RowSetIdentity.from_rows(evaluation_row_ids)
        if evidence is None:
            return ExclusionDecision(
                ExclusionProofStatus.INSUFFICIENT_LINEAGE,
                evaluation_rows,
                None,
                "MISSING_EXCLUSION_EVIDENCE",
            )
        proven_sets = evidence.excluded_row_set_digests
        if len(proven_sets) != 1:
            return ExclusionDecision(
                ExclusionProofStatus.LINEAGE_CONFLICT,
                evaluation_rows,
                evidence.digest,
                "ANCESTORS_PROVE_DIFFERENT_EXCLUSION_SETS",
            )
        if proven_sets[0] != evaluation_rows.digest:
            return ExclusionDecision(
                ExclusionProofStatus.NOT_CROSS_FITTED,
                evaluation_rows,
                evidence.digest,
                "EVALUATION_ROWS_NOT_EXACTLY_EXCLUDED",
            )
        return ExclusionDecision(
            ExclusionProofStatus.PROVEN_CROSS_FITTED,
            evaluation_rows,
            evidence.digest,
            "ALL_FITTED_ANCESTORS_EXCLUDE_EVALUATION_ROWS",
        )

    def require(
        self,
        evidence: ExclusionEvidence | None,
        evaluation_row_ids: Iterable[str],
    ) -> ExclusionDecision:
        decision = self.evaluate(evidence, evaluation_row_ids)
        if decision.status is not ExclusionProofStatus.PROVEN_CROSS_FITTED:
            raise LineageProofError(decision.status, decision.reason_code)
        return decision

    def require_stage_kinds(
        self,
        evidence: ExclusionEvidence | None,
        required: Iterable[FitStageKind],
    ) -> None:
        if evidence is None:
            raise LineageProofError(
                ExclusionProofStatus.INSUFFICIENT_LINEAGE,
                "exclusion evidence is missing",
            )
        present = {stage.stage_kind for stage in evidence.stages}
        missing = set(required) - present
        if missing:
            raise LineageProofError(
                ExclusionProofStatus.INSUFFICIENT_LINEAGE,
                f"missing fitted-stage proof kinds: {sorted(kind.value for kind in missing)}",
            )
