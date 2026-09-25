"""Small deterministic metric kernel used by Gate 2 scripted verification."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .contracts import MetricSpec, PredictionBlock, PredictionKind


@dataclass(frozen=True, slots=True)
class TargetBlock:
    row_ids: tuple[str, ...]
    values: tuple[str | float, ...]

    def __post_init__(self) -> None:
        if not self.row_ids or len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("target row identities must be non-empty and unique")
        if len(self.row_ids) != len(self.values):
            raise ValueError("targets must align one-to-one with row identities")


def score_predictions(
    metric: MetricSpec,
    targets: TargetBlock,
    predictions: PredictionBlock,
) -> float:
    if predictions.row_ids != targets.row_ids:
        raise ValueError("targets and predictions are not row-aligned")
    if not predictions.is_complete:
        raise ValueError("incomplete predictions cannot be scored")

    if metric.metric_id == "log_loss":
        if predictions.effective_kind is not PredictionKind.PROBABILITY:
            raise ValueError("log loss requires probability predictions")
        label_index = {label: index for index, label in enumerate(predictions.class_order)}
        losses: list[float] = []
        for target, row in zip(targets.values, predictions.values, strict=True):
            try:
                probability = row[label_index[str(target)]]
            except KeyError as exc:
                raise ValueError(f"unknown target class: {target!r}") from exc
            if probability <= 0.0:
                raise ValueError(
                    "log loss is undefined at zero; use an explicit probability policy"
                )
            losses.append(-math.log(probability))
        return sum(losses) / len(losses)

    if metric.metric_id == "accuracy":
        if predictions.effective_kind is not PredictionKind.PROBABILITY:
            raise ValueError("accuracy requires class probabilities")
        correct = 0
        for target, row in zip(targets.values, predictions.values, strict=True):
            predicted = predictions.class_order[max(range(len(row)), key=row.__getitem__)]
            correct += int(predicted == str(target))
        return correct / len(targets.values)

    if predictions.effective_kind is not PredictionKind.SCALAR:
        raise ValueError(f"{metric.metric_id} requires scalar predictions")
    actual = tuple(float(value) for value in targets.values)
    predicted = tuple(row[0] for row in predictions.values)
    if metric.metric_id == "rmse":
        return math.sqrt(
            sum((truth - estimate) ** 2 for truth, estimate in zip(actual, predicted, strict=True))
            / len(actual)
        )
    if metric.metric_id == "mae":
        return sum(
            abs(truth - estimate) for truth, estimate in zip(actual, predicted, strict=True)
        ) / len(actual)
    raise ValueError(f"unsupported V6 metric kernel: {metric.metric_id}")
