from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class Boostable:
    boostable_id: str
    name: str
    problem_signal: str
    condition: str
    recommended_action: str
    boost_target: str
    boost_amount: float
    risk_level: str = "low"
    evidence_count: int = 0
    last_seen: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source_run_ids: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BoostablesMemory:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._boostables: list[Boostable] = []
        if path and path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            for item in payload.get("boostables", []):
                self._boostables.append(Boostable(**item))

    def add(self, boostable: Boostable) -> None:
        self._boostables.append(boostable)
        self._persist()

    def list(self) -> list[Boostable]:
        return list(self._boostables)

    def recommendations_for_profile(self, profile: dict[str, Any]) -> list[dict[str, Any]]:
        text = json.dumps(profile, default=str).lower()
        recommendations: list[dict[str, Any]] = []
        for boostable in self._boostables:
            signal = boostable.problem_signal.lower()
            if signal and signal not in text:
                continue
            recommendations.append(
                {
                    **boostable.to_dict(),
                    "source": "boostables",
                    "hypothesis_type": boostable.boost_target,
                    "priority": min(1.0, 0.5 + float(boostable.boost_amount)),
                    "reason": boostable.recommended_action,
                    "score_mutation_allowed": False,
                    "promotion_allowed": False,
                }
            )
        return recommendations

    def apply_priority_boosts(self, seeds: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for seed in seeds:
            item = dict(seed)
            original_priority = float(item.get("priority", 0.5) or 0.5)
            for boostable in self._boostables:
                target = str(boostable.boost_target).lower()
                seed_text = json.dumps(item, default=str).lower()
                if target and target in seed_text:
                    item["priority"] = min(1.0, float(item.get("priority", original_priority)) + float(boostable.boost_amount))
                    item.setdefault("boostable_refs", []).append(boostable.boostable_id)
            item["score_mutation_allowed"] = False
            item["promotion_allowed"] = False
            output.append(item)
        return output

    def _persist(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"boostables": [item.to_dict() for item in self._boostables]}, indent=2), encoding="utf-8")

