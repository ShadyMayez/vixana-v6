from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable


def run_architecture_benchmark(
    *,
    run_id: str,
    output_dir: Path,
    runners: dict[str, Callable[[], dict[str, Any] | None]],
) -> dict[str, Any]:
    """Run provided architecture callbacks and write a compact comparison artifact."""

    output_dir.mkdir(parents=True, exist_ok=True)
    comparisons: list[dict[str, Any]] = []
    for mode in ("legacy_linear", "brain_v2_executor", "hybrid_v3"):
        runner = runners.get(mode)
        if runner is None:
            comparisons.append({"architecture_mode": mode, "status": "not_configured"})
            continue
        start = time.time()
        try:
            result = runner() or {}
            comparisons.append(
                {
                    "architecture_mode": mode,
                    "status": "ok",
                    "validation_metric": result.get("best_score") or result.get("validation_metric"),
                    "best_model_family": result.get("best_model_name") or result.get("best_model_family"),
                    "time_taken": round(time.time() - start, 3),
                    "candidate_count": result.get("evaluated_finalists") or result.get("candidate_count", 0),
                    "stage_count": result.get("stage_count", 0),
                    "artifact_count": len(result.get("artifacts", {}) or {}),
                    "target_met": bool(result.get("target_met", False)),
                    "export_success": bool(result.get("export_success", result.get("model_path"))),
                    "BestModelKeeper_events": result.get("BestModelKeeper_events", result.get("best_model_keeper_events", [])),
                }
            )
        except Exception as exc:
            comparisons.append({"architecture_mode": mode, "status": "failed", "error": str(exc)[:300]})
    payload = {"run_id": run_id, "comparison": comparisons}
    path = output_dir / "architecture_benchmark.json"
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return {**payload, "path": str(path)}

