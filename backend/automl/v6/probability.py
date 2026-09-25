"""Central probability validation and disclosed numerical protection."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .contracts import PredictionBlock, PredictionKind
from .policies import ProbabilityPolicy


@dataclass(frozen=True, slots=True)
class ProbabilitySafetyResult:
    block: PredictionBlock
    floor_activation_count: int
    total_probability_count: int

    @property
    def floor_activation_fraction(self) -> float:
        if self.total_probability_count == 0:
            return 0.0
        return self.floor_activation_count / self.total_probability_count


class ProbabilitySafety:
    def __init__(self, policy: ProbabilityPolicy) -> None:
        self._policy = policy

    def apply(self, block: PredictionBlock) -> ProbabilitySafetyResult:
        if block.effective_kind is PredictionKind.SCALAR:
            if block.class_order:
                raise ValueError("scalar predictions cannot declare class order")
            return ProbabilitySafetyResult(block, 0, 0)
        if not block.class_order:
            raise ValueError("probability predictions require class order")

        for row in block.values:
            if self._policy.require_finite and any(not math.isfinite(value) for value in row):
                raise ValueError("classification probabilities must be finite")
            if self._policy.require_unit_interval and any(
                value < 0.0 or value > 1.0 for value in row
            ):
                raise ValueError("classification probabilities must be in [0, 1]")
            if self._policy.require_normalized_rows and abs(sum(row) - 1.0) > (
                self._policy.normalization_tolerance
            ):
                raise ValueError("classification probability rows must sum to one")

        floor = self._policy.numerical_floor
        total = sum(len(row) for row in block.values)
        if floor is None:
            return ProbabilitySafetyResult(block, 0, total)

        activations = 0
        protected_rows: list[tuple[float, ...]] = []
        for row in block.values:
            clipped: list[float] = []
            for value in row:
                bounded = min(1.0 - floor, max(floor, value))
                activations += int(bounded != value)
                clipped.append(bounded)
            denominator = sum(clipped)
            protected_rows.append(tuple(value / denominator for value in clipped))

        if activations == 0:
            return ProbabilitySafetyResult(block, 0, total)
        protected = replace(
            block,
            block_id=f"{block.block_id}__probability_policy",
            values=tuple(protected_rows),
            parent_prediction_digests=tuple(
                dict.fromkeys((*block.parent_prediction_digests, block.digest))
            ),
        )
        return ProbabilitySafetyResult(protected, activations, total)
