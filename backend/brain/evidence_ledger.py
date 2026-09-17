from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    return str(value)


class EvidenceLedger:
    """Append-only safe JSONL event ledger used by BrainV2 runtime paths."""

    def __init__(self, run_id: str, run_dir: str | Path) -> None:
        self.run_id = run_id
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "trace.jsonl"

    def record(self, event: str, **payload: Any) -> dict[str, Any]:
        record = {
            "run_id": self.run_id,
            "event": event,
            "timestamp": time.time(),
            **payload,
        }
        safe_record = _json_safe(record)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(safe_record, default=str) + "\n")
        return safe_record


def _events_by_name(trace_events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in trace_events:
        name = str(event.get("event", "") or "")
        if name:
            grouped.setdefault(name, []).append(event)
    return grouped


def audit_v4_evidence_ledger(
    trace_events: list[dict[str, Any]],
    *,
    data_intake: dict[str, Any] | None = None,
    hpo_history: list[dict[str, Any]] | None = None,
    final_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Check that important V4 runtime decisions have trace proof."""
    data_intake = data_intake or {}
    hpo_history = hpo_history or []
    final_summary = final_summary or {}
    grouped = _events_by_name(trace_events)

    requirements: dict[str, list[str]] = {
        "data_intake": ["data_intake_complete", "blocked_before_training"],
        "baseline_selection": ["baselines_complete", "blocked_before_training"],
        "template_selection": ["strategy_complete", "blocked_before_training"],
        "final_keeper_promotion": ["final_keeper_promotion", "blocked_before_training"],
    }
    if data_intake.get("repair_applied"):
        requirements["target_repair"] = ["data_intake_complete"]
    if hpo_history:
        requirements["hpo_execution"] = ["hpo_started", "hpo_completed", "hpo_skipped", "hpo_fallback_used"]
    if any(str(event.get("event", "")).startswith("stage3_") for event in trace_events):
        requirements["stage_3_gate_decision"] = [
            "stage3_gate_recommended",
            "stage3_gate_locked",
            "stage3_gate_approved",
            "stage_3_stronger_hpo_started",
            "stage_3_stronger_hpo_completed",
        ]

    checks: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for action, accepted_events in requirements.items():
        matched = [event for event in accepted_events if grouped.get(event)]
        checks[action] = {
            "status": "passed" if matched else "missing",
            "accepted_events": accepted_events,
            "matched_events": matched,
        }
        if not matched:
            missing.append(action)

    return {
        "status": "passed" if not missing else "failed",
        "missing_actions": missing,
        "checks": checks,
        "event_count": len(trace_events),
        "hpo_event_count": sum(1 for event in trace_events if str(event.get("event", "")).startswith("hpo_")),
        "best_model": final_summary.get("best_model") or final_summary.get("best_model_name") or "",
        "best_score": float(final_summary.get("best_score", 0.0) or 0.0),
    }
