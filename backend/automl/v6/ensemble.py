"""Vixana-owned greedy weighted ensemble selection over stored predictions."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .canonical import canonical_digest
from .contracts import FitLineage, MetricDirection, MetricSpec, PredictionBlock
from .metrics import TargetBlock, score_predictions
from .lineage import (
    ExclusionEvidence,
    ExclusionLineageAuthority,
    ExclusionProofStatus,
    FitStageKind,
    LineageProofError,
)


@dataclass(frozen=True, slots=True)
class EnsembleResult:
    prediction_block: PredictionBlock
    weights: tuple[tuple[str, float], ...]
    score: float
    best_individual_id: str
    best_individual_score: float
    selection_sequence: tuple[str, ...]
    exclusion_status: ExclusionProofStatus

    def __post_init__(self) -> None:
        if not self.weights or abs(sum(weight for _name, weight in self.weights) - 1.0) > 1e-12:
            raise ValueError("ensemble weights must be non-empty and normalized")
        if any(weight < 0.0 for _name, weight in self.weights):
            raise ValueError("ensemble weights must be non-negative")


class GreedyWeightedEnsemble:
    def __init__(self, *, max_members: int = 8, improvement_tolerance: float = 1e-12) -> None:
        if max_members <= 0 or improvement_tolerance < 0.0:
            raise ValueError("ensemble bounds must be valid")
        self._max_members = max_members
        self._tolerance = improvement_tolerance

    def build(
        self,
        *,
        blocks: tuple[PredictionBlock, ...],
        targets: TargetBlock,
        metric: MetricSpec,
        weight_exclusion_evidence: ExclusionEvidence | None = None,
        require_cross_fitted: bool = False,
    ) -> EnsembleResult:
        if not blocks:
            raise ValueError("ensemble selection requires prediction blocks")
        if len({block.block_id for block in blocks}) != len(blocks):
            raise ValueError("ensemble candidate block IDs must be unique")
        if any(not block.is_complete for block in blocks):
            raise ValueError("ensemble candidates require complete predictions")
        if any(block.comparison_key != blocks[0].comparison_key for block in blocks[1:]):
            raise ValueError("ensemble candidates must be exactly aligned and comparable")

        individual_scores = {
            block.block_id: score_predictions(metric, targets, block) for block in blocks
        }
        ranked = sorted(
            blocks,
            key=lambda block: (
                individual_scores[block.block_id]
                if metric.direction is MetricDirection.MINIMIZE
                else -individual_scores[block.block_id],
                block.block_id,
            ),
        )
        best = ranked[0]
        best_score = individual_scores[best.block_id]
        sequence = [best.block_id]
        running_values = [list(row) for row in best.values]
        current_score = best_score

        while len(sequence) < self._max_members:
            proposals: list[tuple[float, str, PredictionBlock, tuple[tuple[float, ...], ...]]] = []
            for candidate in blocks:
                averaged = _average_with_candidate(
                    running_values,
                    candidate.values,
                    current_count=len(sequence),
                )
                proposal = _derived_block(
                    block_id="__ensemble_proposal__",
                    values=averaged,
                    parents=blocks,
                    exclusion_evidence=None,
                )
                proposal_score = score_predictions(metric, targets, proposal)
                directional = (
                    proposal_score
                    if metric.direction is MetricDirection.MINIMIZE
                    else -proposal_score
                )
                proposals.append((directional, candidate.block_id, candidate, averaged))
            proposals.sort(key=lambda item: (item[0], item[1]))
            _directional, _candidate_id, candidate, averaged = proposals[0]
            proposed_block = _derived_block(
                block_id="__ensemble_proposal__",
                values=averaged,
                parents=blocks,
                exclusion_evidence=None,
            )
            proposed_score = score_predictions(metric, targets, proposed_block)
            if not _strictly_better(
                proposed_score,
                current_score,
                metric.direction,
                self._tolerance,
            ):
                break
            sequence.append(candidate.block_id)
            running_values = [list(row) for row in averaged]
            current_score = proposed_score

        counts = Counter(sequence)
        weights = tuple(
            (block_id, counts[block_id] / len(sequence)) for block_id in sorted(counts)
        )
        block_by_id = {block.block_id: block for block in blocks}
        contributors = tuple(block_by_id[block_id] for block_id in sorted(counts))
        authority = ExclusionLineageAuthority()
        try:
            if weight_exclusion_evidence is not None:
                authority.require_stage_kinds(
                    weight_exclusion_evidence, (FitStageKind.ENSEMBLE_WEIGHT,)
                )
            if require_cross_fitted:
                for contributor in contributors:
                    authority.require_stage_kinds(
                        contributor.fit_lineage.exclusion_evidence,
                        (FitStageKind.PREPROCESSING, FitStageKind.LEARNER),
                    )
            ensemble_evidence = authority.reduce(
                subject_id="weighted-ensemble",
                parents=(
                    *(block.fit_lineage.exclusion_evidence for block in contributors),
                    weight_exclusion_evidence,
                ),
            )
            exclusion_decision = authority.evaluate(ensemble_evidence, targets.row_ids)
            if exclusion_decision.status is ExclusionProofStatus.LINEAGE_CONFLICT:
                raise LineageProofError(
                    exclusion_decision.status, exclusion_decision.reason_code
                )
        except LineageProofError as exc:
            if require_cross_fitted:
                raise
            ensemble_evidence = None
            exclusion_status = exc.status
        else:
            exclusion_status = exclusion_decision.status
            if require_cross_fitted:
                authority.require(ensemble_evidence, targets.row_ids)
        final_block = _derived_block(
            block_id=f"ensemble_{canonical_digest({'sequence': sequence})[:20]}",
            values=tuple(tuple(row) for row in running_values),
            parents=contributors,
            exclusion_evidence=ensemble_evidence,
        )
        return EnsembleResult(
            prediction_block=final_block,
            weights=weights,
            score=current_score,
            best_individual_id=best.block_id,
            best_individual_score=best_score,
            selection_sequence=tuple(sequence),
            exclusion_status=exclusion_status,
        )


def _average_with_candidate(
    running_values: list[list[float]],
    candidate_values: tuple[tuple[float, ...], ...],
    *,
    current_count: int,
) -> tuple[tuple[float, ...], ...]:
    return tuple(
        tuple(
            (running + candidate) / (current_count + 1)
            for running, candidate in zip(running_row, candidate_row, strict=True)
        )
        for running_row, candidate_row in zip(
            running_values, candidate_values, strict=True
        )
    )


def _derived_block(
    *,
    block_id: str,
    values: tuple[tuple[float, ...], ...],
    parents: tuple[PredictionBlock, ...],
    exclusion_evidence: ExclusionEvidence | None,
) -> PredictionBlock:
    first = parents[0]
    parent_prediction_digests = tuple(block.digest for block in parents)
    parent_lineage_digests = tuple(block.fit_lineage.digest for block in parents)
    training_digest = canonical_digest(
        {"training_memberships": tuple(block.fit_lineage.training_membership_digest for block in parents)}
    )
    preprocessing_digest = canonical_digest(
        {"preprocessing_states": tuple(block.fit_lineage.preprocessing_state_digest for block in parents)}
    )
    recipe_digest = canonical_digest(
        {"ensemble_parent_recipes": tuple(block.recipe_digest for block in parents)}
    )
    fit_digest = canonical_digest(
        {"kind": "greedy-weighted-ensemble", "parents": parent_prediction_digests}
    )
    lineage = FitLineage(
        training_membership_digest=training_digest,
        preprocessing_state_digest=preprocessing_digest,
        learner_fit_digest=fit_digest,
        excluded_row_ids_digest=(
            exclusion_evidence.excluded_row_set_digests[0]
            if exclusion_evidence is not None
            and len(exclusion_evidence.excluded_row_set_digests) == 1
            else None
        ),
        dataset_digest=first.fit_lineage.dataset_digest,
        task_digest=first.fit_lineage.task_digest,
        training_partition_id="ensemble-parent-partitions",
        recipe_digest=recipe_digest,
        learner_id="vixana_weighted_ensemble",
        random_seed=first.fit_lineage.random_seed,
        resource_policy_digest=first.fit_lineage.resource_policy_digest,
        software_digest=first.fit_lineage.software_digest,
        configuration_digest=canonical_digest({"parent_count": len(parents)}),
        parent_lineage_digests=parent_lineage_digests,
        exclusion_evidence=exclusion_evidence,
    )
    return PredictionBlock(
        block_id=block_id,
        row_ids=first.row_ids,
        values=values,
        class_order=first.class_order,
        completeness_mask=tuple(True for _row_id in first.row_ids),
        evaluation_scope=first.evaluation_scope,
        fit_lineage=lineage,
        prediction_kind=first.effective_kind,
        partition_id=first.partition_id,
        fold_id=first.fold_id,
        learner_id="vixana_weighted_ensemble",
        recipe_digest=recipe_digest,
        fitted_state_digest=preprocessing_digest,
        training_partition_digest=training_digest,
        parent_prediction_digests=parent_prediction_digests,
    )


def _strictly_better(
    proposal: float,
    incumbent: float,
    direction: MetricDirection,
    tolerance: float,
) -> bool:
    if direction is MetricDirection.MINIMIZE:
        return proposal < incumbent - tolerance
    return proposal > incumbent + tolerance
