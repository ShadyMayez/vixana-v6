"""V4 Experiment data contracts.

Clean data classes for communication between V4 agents.
Every agent reads and writes these — no raw dicts flying around.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional

import numpy as np


class ExperimentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class ExperimentSource(str, Enum):
    BASELINE = "baseline"
    STRATEGIST = "strategist"
    ANALYST = "analyst"
    ADAPT = "adapt"
    ESCALATION = "escalation"
    MEMORY = "memory"
    DEBATE = "debate"


@dataclass
class Experiment:
    """A single ML experiment — a hypothesis to test."""

    name: str
    model_name: str
    reason: str
    source: ExperimentSource = ExperimentSource.STRATEGIST
    experiment_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    priority: float = 0.5

    # Feature engineering instructions
    feature_strategy: str = "pass_through"  # pass_through | boruta | dfs | physics | custom
    feature_instructions: dict[str, Any] = field(default_factory=dict)

    # Preprocessing
    preprocessing: str = "auto"  # auto | robust | quantile | none
    preprocessing_branch: str = ""
    balancing: str = "none"  # none | smote | class_weight | adasyn

    # HPO
    hpo_trials: int = 20
    hpo_timeout_seconds: int = 120
    hpo_space: dict[str, Any] = field(default_factory=dict)
    template_id: str = ""
    retry_kind: str = ""

    # Debate Agent flag — True if DebateAgent deprioritized this experiment
    debate_blocked: bool = False

    # Metadata
    parent_experiment_id: str | None = None
    status: ExperimentStatus = ExperimentStatus.PENDING
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source"] = self.source.value
        data["status"] = self.status.value
        return data

    def signature(self) -> str:
        """Stable runtime-equivalence signature for queue dedupe."""
        payload = {
            "model_name": self.model_name,
            "template_id": self.template_id,
            "feature_strategy": self.feature_strategy,
            "feature_instructions": self.feature_instructions,
            "preprocessing": self.preprocessing,
            "preprocessing_branch": self.preprocessing_branch,
            "balancing": self.balancing,
            "hpo_space": self.hpo_space,
            "retry_kind": self.retry_kind,
        }
        return json.dumps(payload, sort_keys=True, default=str)


@dataclass
class ExperimentResult:
    """The outcome of running an experiment."""

    experiment_id: str
    experiment_name: str
    model_name: str
    score: float
    selection_score: float = 0.0
    metric_name: str = "accuracy"

    # Diagnostics — this is what makes V4 different
    confusion_matrix: list[list[int]] | None = None
    feature_importances: dict[str, float] = field(default_factory=dict)
    top_error_features: list[str] = field(default_factory=list)
    class_scores: dict[str, float] = field(default_factory=dict)  # per-class precision/recall
    overfitting_gap: float = 0.0  # train_score - val_score
    training_time_seconds: float = 0.0
    cv_scores: list[float] = field(default_factory=list)
    cv_std: float = 0.0
    validation_backend: str = ""
    validation_fold_scores: list[float] = field(default_factory=list)
    validation_refit_per_fold: bool = False
    validation_leakage_safe: bool = False
    feature_strategy: str = ""
    preprocessing: str = ""
    preprocessing_branch: str = ""
    balancing: str = "none"
    template_id: str = ""
    hpo_evidence: dict[str, Any] = field(default_factory=dict)

    # Model artifact
    model_path: str | None = None
    preprocessor_path: str | None = None
    model_object: Any = None  # in-memory reference, not serialized

    # Metadata
    status: ExperimentStatus = ExperimentStatus.COMPLETED
    error_message: str | None = None
    completed_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        # Remove non-serializable model object
        data.pop("model_object", None)
        # Convert numpy arrays in confusion_matrix
        if self.confusion_matrix is not None:
            data["confusion_matrix"] = [
                [int(v) for v in row] for row in self.confusion_matrix
            ]
        return data

    @property
    def is_successful(self) -> bool:
        return self.status == ExperimentStatus.COMPLETED and self.score > 0


@dataclass
class ExperimentAnalysis:
    """LLM-produced analysis of an experiment result."""

    experiment_id: str
    diagnosis: str  # Human-readable explanation of what happened
    improvement_source: str  # What drove the improvement/regression
    remaining_gap: str  # What's still causing errors
    key_insights: list[str] = field(default_factory=list)

    # Structured findings
    overfitting: bool = False
    underfitting: bool = False
    class_imbalance_issue: bool = False
    feature_noise_issue: bool = False
    missing_data_issue: bool = False
    encoding_issue: bool = False

    # What to try next (populated by AnalystAgent)
    suggested_experiments: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ExperimentQueue:
    """Priority queue of experiments to run."""

    experiments: list[Experiment] = field(default_factory=list)

    def add(self, experiment: Experiment | list[Experiment]) -> None:
        if isinstance(experiment, list):
            for item in experiment:
                self.add(item)
            return

        signature = experiment.signature()
        if any(existing.signature() == signature for existing in self.experiments):
            return
        self.experiments.append(experiment)

    def pop_highest_priority(self) -> Experiment | None:
        pending = [e for e in self.experiments if e.status == ExperimentStatus.PENDING]
        if not pending:
            return None
        pending.sort(key=lambda e: e.priority, reverse=True)
        chosen = pending[0]
        chosen.status = ExperimentStatus.RUNNING
        return chosen

    @property
    def pending_count(self) -> int:
        return sum(1 for e in self.experiments if e.status == ExperimentStatus.PENDING)

    @property
    def completed_count(self) -> int:
        return sum(1 for e in self.experiments if e.status == ExperimentStatus.COMPLETED)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self.experiments),
            "pending": self.pending_count,
            "completed": self.completed_count,
            "experiments": [e.to_dict() for e in self.experiments],
        }


@dataclass
class V4RunState:
    """Complete state of a V4 pipeline run."""

    run_id: str
    target_col: str
    target_score: float
    task_type: str = "classification"
    task_subtype: str = ""
    metric_name: str = "accuracy"

    # Scores
    best_score: float = 0.0
    best_selection_score: float = 0.0
    best_model_name: str = ""
    best_experiment_id: str = ""
    raw_best_score: float = 0.0
    raw_best_model_name: str = ""
    raw_best_experiment_id: str = ""
    baseline_score: float = 0.0

    # Loop state
    current_round: int = 0
    max_rounds: int = 12
    rounds_without_improvement: int = 0
    target_met: bool = False
    escalation_count: int = 0
    processing_pivot_count: int = 0
    goal_recovery_count: int = 0
    goal_loop_enabled: bool = True
    goal_round_extension_budget: int = 0
    max_goal_round_extensions: int = 15

    # History
    all_results: list[ExperimentResult] = field(default_factory=list)
    all_analyses: list[ExperimentAnalysis] = field(default_factory=list)
    experiment_queue: ExperimentQueue = field(default_factory=ExperimentQueue)
    seen_experiment_signatures: list[str] = field(default_factory=list)

    # Profile / context
    profile: dict[str, Any] = field(default_factory=dict)
    sherlock_clues: dict[str, Any] = field(default_factory=dict)
    sherlock_deduction: dict[str, Any] = field(default_factory=dict)
    data_intake: dict[str, Any] = field(default_factory=dict)

    # Artifacts
    run_dir: str = ""
    trace_events: list[dict[str, Any]] = field(default_factory=list)
    agent_messages: list[str] = field(default_factory=list)

    # Best model object (in-memory, not serialized)
    best_model_object: Any = None
    best_preprocessor_object: Any = None
    best_threshold: float | None = None
    threshold_optimization_path: str = ""
    threshold_optimized_score: float = 0.0
    threshold_tuned_experiment_id: str = ""
    judge_retry_count: int = 0
    hpo_history: list[dict[str, Any]] = field(default_factory=list)
    hpo_status: dict[str, Any] = field(default_factory=dict)
    hpo_active_trial: dict[str, Any] = field(default_factory=dict)
    trusted_validation_summary: dict[str, Any] = field(default_factory=dict)
    ceiling_confidence: str = "unknown"
    protected_retry_status: dict[str, dict[str, Any]] = field(default_factory=dict)
    protected_retry_anchor: dict[str, Any] = field(default_factory=dict)
    protected_retry_digest: dict[str, Any] = field(default_factory=dict)
    protected_retry_digest_path: str = ""
    protected_goal_round_extension_budget: int = 0
    max_protected_goal_round_extensions: int = 4
    awareness_status: dict[str, Any] = field(default_factory=dict)
    big_awareness_board: dict[str, Any] = field(default_factory=dict)
    agent_proposals: list[dict[str, Any]] = field(default_factory=list)
    team_consensus: dict[str, Any] = field(default_factory=dict)
    god_supervisor_decision: dict[str, Any] = field(default_factory=dict)
    stage3_action_plan: list[dict[str, Any]] = field(default_factory=list)
    coding_agent_status: dict[str, Any] = field(default_factory=dict)

    def update_raw_best(self, result: ExperimentResult) -> bool:
        """Track the highest validation score independently of keeper promotion."""
        if not result.is_successful:
            return False
        if float(result.score or 0.0) > self.raw_best_score:
            self.raw_best_score = float(result.score)
            self.raw_best_model_name = result.model_name
            self.raw_best_experiment_id = result.experiment_id
            return True
        return False

    def update_best(self, result: ExperimentResult) -> bool:
        """Update best score if result is better. Returns True if improved."""
        self.update_raw_best(result)
        candidate_selection_score = float(result.selection_score or result.score)
        if result.is_successful and not result.selection_score:
            result.selection_score = candidate_selection_score
        self.target_met = self.target_met or result.score >= self.target_score
        if candidate_selection_score > self.best_selection_score:
            self.best_score = result.score
            self.best_selection_score = candidate_selection_score
            self.best_model_name = result.model_name
            self.best_experiment_id = result.experiment_id
            self.best_model_object = result.model_object
            return True
        return False

    def push_message(self, agent: str, message: str) -> None:
        self.agent_messages.append(f"[{agent}] {message}")

    def append_trace(self, event: str, **payload: Any) -> None:
        self.trace_events.append({
            "event": event,
            "round": self.current_round,
            "timestamp": time.time(),
            **payload,
        })

    def summary(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "best_score": self.best_score,
            "best_model": self.best_model_name,
            "best_selection_score": self.best_selection_score,
            "raw_best_score": self.raw_best_score,
            "raw_best_model": self.raw_best_model_name,
            "raw_best_experiment_id": self.raw_best_experiment_id,
            "rounds_completed": self.current_round,
            "experiments_run": len(self.all_results),
            "target_met": self.target_met,
            "target_score": self.target_score,
            "escalation_count": self.escalation_count,
            "goal_round_extension_budget": self.goal_round_extension_budget,
            "max_goal_round_extensions": self.max_goal_round_extensions,
            "task_type": self.task_type,
            "task_subtype": self.task_subtype,
            "data_intake_status": self.data_intake.get("target_status", ""),
            "target_repair_applied": bool(self.data_intake.get("repair_applied", False)),
            "rows_before_intake": self.data_intake.get("rows_before"),
            "rows_after_intake": self.data_intake.get("rows_after"),
            "blocked_before_training": bool(self.data_intake.get("blocked", False)),
            "trusted_validation_summary": self.trusted_validation_summary,
            "ceiling_confidence": self.ceiling_confidence,
            "protected_retry_status": self.protected_retry_status,
            "protected_retry_anchor": self.protected_retry_anchor,
            "protected_retry_digest": self.protected_retry_digest,
            "protected_retry_digest_path": self.protected_retry_digest_path,
            "protected_goal_round_extension_budget": self.protected_goal_round_extension_budget,
            "max_protected_goal_round_extensions": self.max_protected_goal_round_extensions,
            "awareness_status": self.awareness_status,
            "big_awareness_board": self.big_awareness_board,
            "agent_proposals": self.agent_proposals,
            "team_consensus": self.team_consensus,
            "god_supervisor_decision": self.god_supervisor_decision,
            "stage3_action_plan": self.stage3_action_plan,
            "coding_agent_status": self.coding_agent_status,
        }
