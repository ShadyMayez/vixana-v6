from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    try:
        return value.item()
    except Exception:
        return str(value)


@dataclass
class HPOEvidence:
    status: str
    model_name: str = ""
    template_id: str = ""
    requested_trials: int = 0
    completed_trials: int = 0
    best_cv_score: float = 0.0
    best_params: dict[str, Any] = field(default_factory=dict)
    search_backend: str = ""
    elapsed_seconds: float = 0.0
    timeout_seconds: int = 0
    fallback_used: bool = False
    stop_reason: str = ""
    active_trial: dict[str, Any] = field(default_factory=dict)
    stage: str = ""
    experiment_id: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "model_name": self.model_name,
            "template_id": self.template_id,
            "requested_trials": int(self.requested_trials or 0),
            "completed_trials": int(self.completed_trials or 0),
            "best_cv_score": float(self.best_cv_score or 0.0),
            "best_params": _json_safe(self.best_params or {}),
            "search_backend": self.search_backend,
            "elapsed_seconds": round(float(self.elapsed_seconds or 0.0), 3),
            "timeout_seconds": int(self.timeout_seconds or 0),
            "fallback_used": bool(self.fallback_used),
            "stop_reason": self.stop_reason,
            "active_trial": _json_safe(self.active_trial or {}),
            "stage": self.stage,
            "experiment_id": self.experiment_id,
            "error": self.error,
        }


def make_hpo_evidence(**kwargs: Any) -> dict[str, Any]:
    return HPOEvidence(**kwargs).to_dict()


def summarize_hpo_history(history: list[dict[str, Any]] | None) -> dict[str, Any]:
    items = list(history or [])
    if not items:
        return make_hpo_evidence(status="not_started", stop_reason="no_hpo_evidence")
    latest = dict(items[-1])
    latest["history_count"] = len(items)
    return latest
