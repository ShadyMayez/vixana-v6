from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .common import write_json


class FLAMLStage2Adapter:
    """Status-first FLAML adapter for bounded Stage 2 classical AutoML.

    The adapter is intentionally disabled by default. When enabled later, it
    must return normalized candidate results and let BestModelKeeper decide.
    """

    DEFAULT_ALLOWED_LEARNERS = ["lgbm", "xgboost", "rf", "extra_tree", "histgb"]

    def available(self) -> bool:
        try:
            import flaml  # noqa: F401
        except Exception:
            return False
        return True

    def enabled(self) -> bool:
        return os.getenv("VIXANA_FLAML_STAGE2_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}

    def report(self, *, run_dir: Path, allowed_learners: list[str] | None = None, time_budget_seconds: int = 0) -> dict[str, Any]:
        payload = {
            "adapter": "flaml",
            "available": self.available(),
            "enabled": self.enabled(),
            "stage": "stage_2_modeling",
            "authority": "advisory_candidate_scheduler_only",
            "promotion_authority": "BestModelKeeper",
            "allowed_learners": allowed_learners or self.DEFAULT_ALLOWED_LEARNERS,
            "time_budget_seconds": int(time_budget_seconds),
            "status": "ready" if self.available() and self.enabled() else "not_enabled_or_unavailable",
            "reason": "" if self.available() and self.enabled() else "FLAML is optional and disabled unless VIXANA_FLAML_STAGE2_ENABLED=true.",
        }
        write_json(run_dir / "flaml_stage2_report.json", payload)
        return payload

    def run(self, batch: list[dict[str, Any]], context: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.available() or not self.enabled():
            return []
        # Future implementation point: bounded FLAML fitting must normalize
        # outputs into candidate results and never promote/export directly.
        return []
