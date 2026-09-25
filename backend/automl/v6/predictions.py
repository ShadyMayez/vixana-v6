"""Append-only, indexed storage for comparable V6 prediction evidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .canonical import canonical_digest, to_primitive
from .contracts import (
    EvaluationScope,
    FitLineage,
    PredictionBlock,
    PredictionKind,
    ProvenanceOrigin,
)
from .lineage import ExclusionEvidence


PREDICTION_STORE_SCHEMA_VERSION = "vixana.v6.prediction-store/1.0"


@dataclass(frozen=True, slots=True)
class PredictionContext:
    row_ids: tuple[str, ...]
    prediction_kind: PredictionKind
    class_order: tuple[str, ...]
    evaluation_scope: EvaluationScope
    partition_id: str
    fold_id: str | None

    def __post_init__(self) -> None:
        if not self.row_ids or len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("prediction context rows must be non-empty and unique")
        if not self.partition_id.strip():
            raise ValueError("prediction context partition is required")
        if self.prediction_kind is PredictionKind.PROBABILITY and not self.class_order:
            raise ValueError("probability context requires class order")
        if self.prediction_kind is PredictionKind.SCALAR and self.class_order:
            raise ValueError("scalar context cannot declare class order")

    @property
    def comparison_key(self) -> tuple[object, ...]:
        return (
            self.row_ids,
            self.prediction_kind,
            self.class_order,
            self.evaluation_scope,
            self.partition_id,
            self.fold_id,
        )


class PredictionStore:
    """Rejects weakly identified blocks before they become scoring evidence."""

    def __init__(self, context: PredictionContext) -> None:
        self._context = context
        self._blocks: dict[str, PredictionBlock] = {}
        self._digest_index: dict[str, str] = {}

    @property
    def context(self) -> PredictionContext:
        return self._context

    @property
    def block_ids(self) -> tuple[str, ...]:
        return tuple(self._blocks)

    def add(self, block: PredictionBlock) -> str:
        if block.block_id in self._blocks:
            raise ValueError(f"prediction block already exists: {block.block_id}")
        if not block.is_complete:
            raise ValueError("incomplete prediction blocks cannot enter the score store")
        if block.comparison_key != self._context.comparison_key:
            raise ValueError("prediction block is not comparable with the store context")
        required = {
            "prediction_kind": block.prediction_kind,
            "partition_id": block.partition_id,
            "learner_id": block.learner_id,
            "recipe_digest": block.recipe_digest,
            "fitted_state_digest": block.fitted_state_digest,
            "training_partition_digest": block.training_partition_digest,
        }
        missing = [name for name, value in required.items() if value is None]
        if missing:
            raise ValueError(f"prediction block lacks Gate 2 identity fields: {missing}")
        if block.training_partition_digest != block.fit_lineage.training_membership_digest:
            raise ValueError("prediction training partition disagrees with fit lineage")
        if block.fitted_state_digest != block.fit_lineage.preprocessing_state_digest:
            raise ValueError("prediction preprocessing state disagrees with fit lineage")
        if block.learner_id != block.fit_lineage.learner_id:
            raise ValueError("prediction learner identity disagrees with fit lineage")
        digest = block.digest
        if digest in self._digest_index:
            raise ValueError(
                f"prediction evidence already stored as {self._digest_index[digest]}"
            )
        self._blocks[block.block_id] = block
        self._digest_index[digest] = block.block_id
        return digest

    def get(self, block_id: str) -> PredictionBlock:
        try:
            return self._blocks[block_id]
        except KeyError as exc:
            raise KeyError(f"unknown prediction block: {block_id}") from exc

    def require_comparable(self, block_ids: Iterable[str]) -> tuple[PredictionBlock, ...]:
        blocks = tuple(self.get(block_id) for block_id in block_ids)
        if not blocks:
            raise ValueError("at least one prediction block is required")
        if any(block.comparison_key != blocks[0].comparison_key for block in blocks[1:]):
            raise ValueError("prediction blocks are not mutually comparable")
        return blocks

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PREDICTION_STORE_SCHEMA_VERSION,
            "context": to_primitive(self._context),
            "blocks": [to_primitive(block) for block in self._blocks.values()],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PredictionStore":
        if value.get("schema_version") != PREDICTION_STORE_SCHEMA_VERSION:
            raise ValueError("unsupported prediction-store schema")
        raw_context = value["context"]
        context = PredictionContext(
            row_ids=tuple(raw_context["row_ids"]),
            prediction_kind=PredictionKind(raw_context["prediction_kind"]),
            class_order=tuple(raw_context["class_order"]),
            evaluation_scope=EvaluationScope(raw_context["evaluation_scope"]),
            partition_id=raw_context["partition_id"],
            fold_id=raw_context.get("fold_id"),
        )
        store = cls(context)
        for raw_block in value["blocks"]:
            store.add(_prediction_block_from_dict(raw_block))
        return store


def _prediction_block_from_dict(value: Mapping[str, Any]) -> PredictionBlock:
    raw_lineage = value["fit_lineage"]
    lineage = FitLineage(
        training_membership_digest=raw_lineage["training_membership_digest"],
        preprocessing_state_digest=raw_lineage["preprocessing_state_digest"],
        learner_fit_digest=raw_lineage["learner_fit_digest"],
        excluded_row_ids_digest=raw_lineage.get("excluded_row_ids_digest"),
        dataset_digest=raw_lineage.get("dataset_digest"),
        task_digest=raw_lineage.get("task_digest"),
        training_partition_id=raw_lineage.get("training_partition_id"),
        recipe_digest=raw_lineage.get("recipe_digest"),
        learner_id=raw_lineage.get("learner_id"),
        random_seed=raw_lineage.get("random_seed"),
        resource_policy_digest=raw_lineage.get("resource_policy_digest"),
        software_digest=raw_lineage.get("software_digest"),
        configuration_digest=raw_lineage.get("configuration_digest"),
        parent_lineage_digests=tuple(raw_lineage.get("parent_lineage_digests", ())),
        provenance_origin=ProvenanceOrigin(raw_lineage["provenance_origin"]),
        exclusion_evidence=(
            ExclusionEvidence.from_dict(raw_lineage["exclusion_evidence"])
            if raw_lineage.get("exclusion_evidence") is not None
            else None
        ),
        schema_version=raw_lineage.get("schema_version", "vixana.v6.contract/1.0"),
    )
    return PredictionBlock(
        block_id=value["block_id"],
        row_ids=tuple(value["row_ids"]),
        values=tuple(tuple(float(item) for item in row) for row in value["values"]),
        class_order=tuple(value["class_order"]),
        completeness_mask=tuple(bool(item) for item in value["completeness_mask"]),
        evaluation_scope=EvaluationScope(value["evaluation_scope"]),
        fit_lineage=lineage,
        prediction_kind=PredictionKind(value["prediction_kind"]),
        partition_id=value.get("partition_id"),
        fold_id=value.get("fold_id"),
        learner_id=value.get("learner_id"),
        recipe_digest=value.get("recipe_digest"),
        fitted_state_digest=value.get("fitted_state_digest"),
        training_partition_digest=value.get("training_partition_digest"),
        provenance_origin=ProvenanceOrigin(value["provenance_origin"]),
        parent_prediction_digests=tuple(value.get("parent_prediction_digests", ())),
        schema_version=value.get("schema_version", "vixana.v6.contract/1.0"),
    )
