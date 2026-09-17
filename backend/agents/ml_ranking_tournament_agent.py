from __future__ import annotations

from typing import Any

from backend.hypotheses import HypothesisTournament, MLHypothesis


class MLRankingTournamentAgent:
    def __init__(self) -> None:
        self.tournament = HypothesisTournament()

    def rank(
        self,
        hypotheses: list[MLHypothesis],
        *,
        phase: str,
        score_key: str,
    ) -> dict[str, Any]:
        return self.tournament.rank(hypotheses, phase=phase, score_key=score_key)
