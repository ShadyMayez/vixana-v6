from __future__ import annotations

from typing import Any

from backend.hypotheses import HypothesisEvolutionEngine, MLHypothesis


class MLEvolutionAgent:
    def __init__(self) -> None:
        self.engine = HypothesisEvolutionEngine()

    def evolve(
        self,
        parents: list[MLHypothesis],
        *,
        cycle_index: int,
        meta_feedback: dict[str, Any] | None = None,
        limit: int = 4,
    ) -> list[MLHypothesis]:
        return self.engine.evolve(parents, cycle_index=cycle_index, meta_feedback=meta_feedback, limit=limit)
