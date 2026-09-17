from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class BestModelKeeper:
    """Keeps the validated best model object aligned with its score and metadata."""

    score: float = float("-inf")
    model_name: str = ""
    model_object: Any = None
    params: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    hypothesis_id: str = ""
    feature_names: list[str] = field(default_factory=list)
    model_path: str = ""
    source: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)

    def promote(
        self,
        *,
        model_object: Any,
        score: float,
        model_name: str,
        params: dict[str, Any] | None = None,
        metrics: dict[str, Any] | None = None,
        hypothesis_id: str | None = None,
        feature_names: list[str] | None = None,
        model_path: str | None = None,
        source: str | None = None,
    ) -> bool:
        candidate_score = float(score)
        accepted = candidate_score >= float(self.score)
        event = {
            "accepted": accepted,
            "candidate_score": candidate_score,
            "previous_score": None if self.score == float("-inf") else float(self.score),
            "model_name": model_name,
            "hypothesis_id": hypothesis_id or "",
            "source": source or "",
        }
        self.history.append(event)
        if not accepted:
            return False
        self.score = candidate_score
        self.model_name = model_name
        self.model_object = model_object
        self.params = dict(params or {})
        self.metrics = dict(metrics or {})
        self.hypothesis_id = hypothesis_id or ""
        self.feature_names = list(feature_names or [])
        self.model_path = model_path or ""
        self.source = source or ""
        return True

    @property
    def has_model(self) -> bool:
        return self.model_object is not None

    def score_or_zero(self) -> float:
        return 0.0 if self.score == float("-inf") else float(self.score)
