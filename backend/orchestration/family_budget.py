from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from backend.orchestration.raw_score_statistics import raw_half_difference, raw_noise_mde


_MINIMUM_NOISE_SCORES = 4


@dataclass
class FamilyRuntimeStats:
    family: str
    cycle_index: int
    started_at: float
    trials: int = 0
    best_score: float = float("-inf")
    stop_reason: str = ""
    scores: list[float] = field(default_factory=list)
    raw_trend: float | None = None
    noise_mde: float | None = None

    @property
    def elapsed_seconds(self) -> float:
        return max(0.0, time.time() - self.started_at)


@dataclass
class FamilyBudgetPolicy:
    base_trial_cap: int = 40
    base_seconds_cap: float = 600.0
    early_cut_trials: int = 15
    first_window_trials: int = 10
    plateau_trials: int = 12
    extend_delta: float = 0.005
    extension_trials: int = 10
    extension_window: int = 5
    noise_k_folds: int = 5
    stats: dict[str, FamilyRuntimeStats] = field(default_factory=dict)

    def start_family(self, family: str, cycle_index: int) -> FamilyRuntimeStats:
        current = self.stats.get(family)
        if current is None or current.cycle_index != cycle_index:
            current = FamilyRuntimeStats(family=family, cycle_index=cycle_index, started_at=time.time())
            self.stats[family] = current
        return current

    def record_trial(self, family: str, score: float, cycle_index: int) -> tuple[str, FamilyRuntimeStats]:
        current = self.start_family(family, cycle_index)
        current.trials += 1
        current.scores.append(float(score))
        current.best_score = max(current.best_score, float(score))
        current.raw_trend = None
        current.noise_mde = None
        # Two or three scores are insufficient for a cut: no fixed fallback threshold is
        # permitted while the raw series has too little information to estimate noise.
        if len(current.scores) >= _MINIMUM_NOISE_SCORES:
            current.raw_trend = raw_half_difference(current.scores)
            current.noise_mde = raw_noise_mde(
                current.scores, k_folds=self.noise_k_folds
            )

        statistically_flat = (
            current.raw_trend is not None
            and current.noise_mde is not None
            and current.raw_trend <= current.noise_mde
        )

        decision = "continue"
        if current.elapsed_seconds >= self.base_seconds_cap:
            decision = "time_cap"
        elif (
            current.trials >= self.early_cut_trials
            and current.trials >= self.first_window_trials
            and statistically_flat
        ):
            decision = "early_cut"
        elif current.trials >= self.plateau_trials + 1 and statistically_flat:
            decision = "plateau_stop"
        elif current.trials >= self._allowed_trials(current):
            decision = "trial_cap"

        if decision != "continue":
            current.stop_reason = decision
        return decision, current

    def snapshot(self, family: str) -> dict[str, Any]:
        current = self.stats.get(family)
        if current is None:
            return {
                "family": family,
                "trials": 0,
                "best_score": 0.0,
                "elapsed_seconds": 0.0,
                "stop_reason": "",
                "cycle_index": -1,
            }
        return {
            "family": family,
            "trials": current.trials,
            "best_score": 0.0 if current.best_score == float("-inf") else float(current.best_score),
            "elapsed_seconds": float(current.elapsed_seconds),
            "stop_reason": current.stop_reason,
            "cycle_index": current.cycle_index,
            "scores": list(current.scores),
            "raw_trend": current.raw_trend,
            "noise_mde": current.noise_mde,
        }

    def cycle_snapshots(self, cycle_index: int) -> dict[str, dict[str, Any]]:
        return {
            family: self.snapshot(family)
            for family, stats in self.stats.items()
            if stats.cycle_index == cycle_index
        }

    def _allowed_trials(self, current: FamilyRuntimeStats) -> int:
        allowed = self.base_trial_cap
        if len(current.scores) >= self.extension_window:
            window = current.scores[-self.extension_window :]
            if max(window) - min(window) > self.extend_delta and current.elapsed_seconds < self.base_seconds_cap:
                allowed += self.extension_trials
        return allowed
