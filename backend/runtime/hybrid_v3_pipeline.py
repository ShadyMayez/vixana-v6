from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from backend.memory.hybrid_v3_memory import HybridV3Memory
from backend.runtime.architecture_mode import ArchitectureModeResolution, refuse_if_ungoverned, resolve_architecture_mode
from backend.runtime.hybrid_v3_capability_pass import run_hybrid_v3_capability_pass, write_capability_pass_report
from backend.runtime.hybrid_v3_hypothesis_seed_merger import merge_hybrid_v3_hypothesis_seeds
from backend.runtime.hybrid_v3_loop_governor import HybridV3LoopGovernor, action_signature
from backend.runtime.hybrid_v3_traffic_gates import HybridV3TrafficGates
from backend.stage3.advanced_lab_runner import run_advanced_lab_metadata_path
from backend.stage3.stage3_gate import write_stage3_gate_report


LegacyRunner = Callable[..., None]
BrainV2Runner = Callable[..., None]
SaveJsonFn = Callable[[Path, dict[str, Any]], None]
TraceFn = Callable[..., None]


def run_hybrid_v3_pipeline(
    *,
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    max_minutes: int,
    output_dir: Path,
    state: dict[str, Any],
    legacy_runner: LegacyRunner,
    brain_v2_executor_runner: BrainV2Runner | None = None,
    forced_hypotheses: list[dict[str, Any]] | None = None,
    improvement_note: str = "",
    final_test_path: Path | None = None,
    task_type_override: str | None = None,
    config: dict[str, Any] | None = None,
    mode_resolution: ArchitectureModeResolution | None = None,
    save_json_fn: SaveJsonFn | None = None,
    append_trace_event_fn: TraceFn | None = None,
) -> None:
    refuse_if_ungoverned("hybrid_v3")
    started_at = time.time()
    run_dir = output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    resolution = mode_resolution or resolve_architecture_mode("hybrid_v3", config=config)
    _apply_architecture_state(state, resolution)
    _trace(append_trace_event_fn, run_id, run_dir, "hybrid_v3_started", architecture_mode=resolution.architecture_mode)

    dataframe = _safe_read_dataframe(csv_path)
    memory = HybridV3Memory(run_id, run_dir)
    capability_report = run_hybrid_v3_capability_pass(
        {
            "run_id": run_id,
            "run_dir": str(run_dir),
            "dataframe": dataframe,
            "target_col": target_col,
            "target_score": _resolve_goal_metric(goal_metric),
            "skills_dir": Path(__file__).resolve().parents[1] / "skills",
            "best_score": state.get("best_score", 0.0),
            "families_tried": state.get("families_tried", []),
            "evaluated_finalists": state.get("evaluated_finalists", 0),
            "memory_context_summary": {"backend": "hybrid_v3_memory", "runtime": memory.runtime_bus.backend},
        }
    )
    capability_path = write_capability_pass_report(run_dir, capability_report)
    state.setdefault("artifacts", {})["hybrid_v3_capability_pass_report_path"] = str(capability_path)
    state["capability_pass_artifact"] = str(capability_path)
    _trace(append_trace_event_fn, run_id, run_dir, "hybrid_v3_capability_pass_written", path=str(capability_path))

    seeded_path = run_dir / "hybrid_v3_seeded_hypotheses.json"
    seed_payload = merge_hybrid_v3_hypothesis_seeds(
        forced_hypotheses or [],
        capability_report.safe_hypothesis_seeds,
        boostables_recommendations=capability_report.boostables_recommendations,
        previous_run_lessons=capability_report.previous_run_lessons,
        artifact_path=seeded_path,
    )
    state["artifacts"]["hybrid_v3_seeded_hypotheses_path"] = str(seeded_path)
    state["hybrid_v3_seeded_hypothesis_count"] = int(seed_payload.get("seed_count", 0) or 0)
    v1_seed_candidates = _v1_seed_candidates(forced_hypotheses, seed_payload)

    before_decision = HybridV3TrafficGates().decide(
        "before_modeling",
        {
            "best_score": state.get("best_score", 0.0),
            "target_score": _resolve_goal_metric(goal_metric),
            "candidate_count": len(v1_seed_candidates),
            "budget_remaining": max_minutes * 60,
        },
    )
    traffic_path = HybridV3TrafficGates().append_decision(run_dir, before_decision)
    state["artifacts"]["hybrid_v3_traffic_decisions_path"] = str(traffic_path)

    memory.runtime_bus.write_state("architecture_mode", resolution.to_dict())
    memory.runtime_bus.write_state("capability_pass_artifact", str(capability_path))
    memory.runtime_bus.write_state("seeded_hypotheses_artifact", str(seeded_path))

    legacy_runner(
        run_id,
        csv_path,
        target_col,
        goal_metric,
        max_minutes,
        forced_hypotheses=v1_seed_candidates or forced_hypotheses,
        improvement_note=improvement_note,
        final_test_path=final_test_path,
        task_type_override=task_type_override,
    )

    post_evidence = _post_v1_evidence(run_id, state, goal_metric, max_minutes, started_at)
    loop_report_path = HybridV3LoopGovernor().write_report(run_dir, post_evidence)
    state["artifacts"]["hybrid_v3_loop_governor_report_path"] = str(loop_report_path)
    state["loop_governor_artifact"] = str(loop_report_path)

    stage3_evidence = {
        **post_evidence,
        "minimum_scientific_cycles": 1,
        "scientific_cycles_completed": state.get("scientific_cycles_completed", state.get("current_scientific_cycle", 0)),
        "traffic_controller_approves": post_evidence.get("plateau_evidence", False),
    }
    stage3_gate_path = write_stage3_gate_report(run_dir, stage3_evidence)
    state["artifacts"]["hybrid_v3_stage3_gate_report_path"] = str(stage3_gate_path)
    state["stage3_gate_artifact"] = str(stage3_gate_path)
    run_advanced_lab_metadata_path(run_dir, stage3_evidence)

    memory_snapshot_path = memory.write_snapshot()
    state["artifacts"]["hybrid_v3_memory_snapshot_path"] = str(memory_snapshot_path)
    state["memory_snapshot_artifact"] = str(memory_snapshot_path)
    summary_path = _write_run_summary(run_dir, state, resolution, started_at, save_json_fn)
    artifact_index_path = _write_artifact_index(run_dir, state, save_json_fn)
    benchmark_path = _write_architecture_benchmark_stub(run_dir, state, save_json_fn)
    state["artifacts"]["hybrid_v3_run_summary_path"] = str(summary_path)
    state["artifacts"]["hybrid_v3_artifact_index_path"] = str(artifact_index_path)
    state["artifacts"]["architecture_benchmark_path"] = str(benchmark_path)
    state["hybrid_v3_status_path"] = str(summary_path)
    state["architecture_benchmark_path"] = str(benchmark_path)
    state["traffic_decisions_artifact"] = str(traffic_path)
    _apply_architecture_state(state, resolution)
    _trace(append_trace_event_fn, run_id, run_dir, "hybrid_v3_completed", summary_path=str(summary_path))


def _apply_architecture_state(state: dict[str, Any], resolution: ArchitectureModeResolution) -> None:
    payload = resolution.to_dict()
    state.update(payload)
    state["hybrid_v3_primary_trainer"] = "legacy_linear_v1"
    state["legacy_linear_active"] = bool(payload["legacy_linear_active"])
    state["brain_v2_executor_active"] = bool(payload["brain_v2_executor_active"])
    state["brain_v2_uses_legacy_pipeline"] = True
    state["hybrid_v3_active"] = bool(payload["hybrid_v3_active"])


def _safe_read_dataframe(csv_path: Path) -> pd.DataFrame | None:
    try:
        return pd.read_csv(csv_path)
    except Exception:
        return None


def _v1_seed_candidates(forced_hypotheses: list[dict[str, Any]] | None, seed_payload: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = list(forced_hypotheses or [])
    for item in seed_payload.get("v1_runtime_candidates", []) or []:
        if isinstance(item, dict) and item.get("model"):
            candidates.append(item)
    return candidates


def _post_v1_evidence(run_id: str, state: dict[str, Any], goal_metric: float, max_minutes: int, started_at: float) -> dict[str, Any]:
    target_score = _resolve_goal_metric(goal_metric)
    best_score = float(state.get("best_score", state.get("accuracy_so_far", 0.0)) or 0.0)
    candidate_count = int(state.get("evaluated_finalists", 0) or 0)
    families_tried = [str(item) for item in state.get("families_tried", []) or []]
    plateau_streak = int(len(state.get("plateau_events", []) or []))
    elapsed = max(0.0, time.time() - started_at)
    return {
        "run_id": run_id,
        "best_score": best_score,
        "previous_best_score": float(state.get("previous_best_score", 0.0) or 0.0),
        "target_score": target_score,
        "target_met": best_score >= target_score,
        "candidate_count": candidate_count,
        "families_tried": families_tried,
        "prepared_data_contract_exists": bool(state.get("artifacts", {}).get("prepared_data_contract_path") or state.get("profile")),
        "keeper_state_exists": bool(state.get("export_from_keeper") or state.get("best_model_name") or state.get("artifacts", {}).get("model_path")),
        "budget_remaining": max(0.0, (max_minutes * 60) - elapsed),
        "plateau_streak": plateau_streak,
        "plateau_evidence": plateau_streak > 0 or (candidate_count >= 3 and best_score < target_score),
        "action_signature": action_signature({"families_tried": families_tried, "candidate_count": candidate_count}),
        "traffic_decision": "export_keeper" if best_score >= target_score else "continue_v1",
        "team_consensus": dict(state.get("team_consensus", {}) or {}),
        "big_awareness_board": dict(state.get("big_awareness_board", {}) or {}),
        "blocked_model_families": list((state.get("team_consensus", {}) or {}).get("blocked_model_families", []) or []),
        "hpo_exhausted": str((state.get("hpo_status", {}) or {}).get("stop_reason", "") or "") in {"timeout", "fit_failed", "budget_exhausted"},
        "stage3_gate_requested_without_evidence": bool(
            (state.get("team_consensus", {}) or {}).get("recommended_next_action") == "request_stage3_gate"
            and not (plateau_streak > 0 or (candidate_count >= 3 and best_score < target_score))
        ),
    }


def _write_run_summary(
    run_dir: Path,
    state: dict[str, Any],
    resolution: ArchitectureModeResolution,
    started_at: float,
    save_json_fn: SaveJsonFn | None,
) -> Path:
    path = run_dir / "hybrid_v3_run_summary.json"
    payload = {
        **resolution.to_dict(),
        "hybrid_v3_primary_trainer": "legacy_linear_v1",
        "brain_v2_uses_legacy_pipeline": True,
        "elapsed_seconds": round(time.time() - started_at, 3),
        "best_score": state.get("best_score", state.get("accuracy_so_far", 0.0)),
        "best_model_name": state.get("best_model_name"),
        "keeper_authority_status": state.get("keeper_authority_status", "BestModelKeeper only"),
        "artifacts": _hybrid_artifacts(state),
    }
    _write_json(path, payload, save_json_fn)
    return path


def _write_artifact_index(run_dir: Path, state: dict[str, Any], save_json_fn: SaveJsonFn | None) -> Path:
    path = run_dir / "hybrid_v3_artifact_index.json"
    _write_json(path, {"artifacts": _hybrid_artifacts(state)}, save_json_fn)
    return path


def _write_architecture_benchmark_stub(run_dir: Path, state: dict[str, Any], save_json_fn: SaveJsonFn | None) -> Path:
    path = run_dir / "architecture_benchmark.json"
    payload = {
        "normal_run_required": False,
        "comparison": [
            {
                "architecture_mode": "hybrid_v3",
                "validation_metric": state.get("best_score", state.get("accuracy_so_far", 0.0)),
                "best_model_family": state.get("best_model_name"),
                "target_met": bool(state.get("best_score", 0.0) >= state.get("target_score", 0.9)),
                "export_success": bool(state.get("artifacts", {}).get("model_path")),
                "BestModelKeeper_events": state.get("best_model_keeper_events", []),
            }
        ],
        "note": "Use backend.runtime.architecture_benchmark.run_architecture_benchmark for full V1/V2/V3 comparison.",
    }
    _write_json(path, payload, save_json_fn)
    return path


def _hybrid_artifacts(state: dict[str, Any]) -> dict[str, str]:
    artifacts = state.get("artifacts", {})
    return {key: str(value) for key, value in artifacts.items() if str(key).startswith("hybrid_v3") or key in {"architecture_benchmark_path"}}


def _write_json(path: Path, payload: dict[str, Any], save_json_fn: SaveJsonFn | None) -> None:
    if save_json_fn is not None:
        save_json_fn(path, payload)
    else:
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _trace(callback: TraceFn | None, run_id: str, run_dir: Path, event: str, **payload: Any) -> None:
    if callback is None:
        return
    try:
        callback(run_id, run_dir, event, **payload)
    except Exception:
        return


def _resolve_goal_metric(goal_metric: float) -> float:
    return goal_metric / 100.0 if goal_metric > 1 else goal_metric
