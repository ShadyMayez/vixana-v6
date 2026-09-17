from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class BrainV2State:
    run_id: str
    run_dir: str
    target_col: str
    target_score: float
    executor_profile: str = "safe"
    mode: str = "executor"
    dataframe_shape: tuple[int, int] | None = None
    profile: dict[str, Any] = field(default_factory=dict)
    runtime_profile: dict[str, Any] = field(default_factory=dict)
    target_guard: dict[str, Any] = field(default_factory=dict)
    data_quality: dict[str, Any] = field(default_factory=dict)
    kb_guidance: dict[str, Any] = field(default_factory=dict)
    kb_usage: dict[str, Any] = field(default_factory=dict)
    skills_used: list[str] = field(default_factory=list)
    tool_decisions: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    hypothesis_board: list[dict[str, Any]] = field(default_factory=list)
    candidate_queue: list[dict[str, Any]] = field(default_factory=list)
    ranked_branches: list[dict[str, Any]] = field(default_factory=list)
    branch_plan: dict[str, Any] = field(default_factory=dict)
    candidate_results: list[dict[str, Any]] = field(default_factory=list)
    keeper: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)
    status: dict[str, Any] = field(default_factory=dict)
    stage_1_pass_count: int = 0
    stage_1_loop_count: int = 0
    stage_2_loop_count: int = 0
    stage_3_triggered: bool = False
    stage_transition_reason: str = ""
    god_supervisor_decision: dict[str, Any] = field(default_factory=dict)
    budget: dict[str, Any] = field(default_factory=dict)
    privacy_policy: dict[str, Any] = field(default_factory=dict)
    trace_context: dict[str, Any] = field(default_factory=dict)

    @property
    def run_path(self) -> Path:
        return Path(self.run_dir)

    def mark_stage(self, stage: str, status: str, **payload: Any) -> None:
        self.status[f"{stage}_status"] = status
        self.status.update(payload)

    def checkpoint(self, label: str) -> Path:
        self.run_path.mkdir(parents=True, exist_ok=True)
        payload = self.to_dict()
        payload["checkpoint_label"] = label
        checkpoint_path = self.run_path / "brain_state.checkpoint.json"
        checkpoint_path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")
        self.artifacts["brain_state_checkpoint_path"] = str(checkpoint_path)
        self.status["last_checkpoint_label"] = label
        return checkpoint_path

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "run_dir": self.run_dir,
            "target_col": self.target_col,
            "target_score": self.target_score,
            "executor_profile": self.executor_profile,
            "mode": self.mode,
            "dataframe_shape": list(self.dataframe_shape) if self.dataframe_shape else None,
            "profile": self.profile,
            "runtime_profile": self.runtime_profile,
            "target_guard": self.target_guard,
            "data_quality": self.data_quality,
            "kb_guidance": self.kb_guidance,
            "kb_usage": self.kb_usage,
            "skills_used": self.skills_used,
            "tool_decisions": self.tool_decisions,
            "tool_results": self.tool_results,
            "hypothesis_board": self.hypothesis_board,
            "candidate_queue": self.candidate_queue,
            "ranked_branches": self.ranked_branches,
            "branch_plan": self.branch_plan,
            "candidate_results": self.candidate_results,
            "keeper": self.keeper,
            "artifacts": self.artifacts,
            "status": self.status,
            "stage_1_pass_count": self.stage_1_pass_count,
            "stage_1_loop_count": self.stage_1_loop_count,
            "stage_2_loop_count": self.stage_2_loop_count,
            "stage_3_triggered": self.stage_3_triggered,
            "stage_transition_reason": self.stage_transition_reason,
            "god_supervisor_decision": self.god_supervisor_decision,
            "budget": self.budget,
            "privacy_policy": self.privacy_policy,
            "trace_context": self.trace_context,
        }


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple):
        return list(value)
    return str(value)
