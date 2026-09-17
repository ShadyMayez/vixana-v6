"""
DataHypothesis — Structured inter-stage communication object.

This is how stages communicate in V5. Not strings. Not logs.
A structured dataclass that one stage writes and another reads.

Distinct from backend/hypotheses/hypothesis_schema.py (MLHypothesis),
which is a per-candidate hypothesis for V4's experiment system.
"""

from __future__ import annotations

import json
import uuid
import datetime
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class DataHypothesis:
    """
    A structured object written by one stage and read by another.
    This is how stages communicate. Not strings. Not logs. This object.
    """

    hypothesis_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    schema_version: str = "2.0"   # Schema version for plan structure compatibility
    created_by: str = ""          # "stage1_iter1", "stage2_iter1", "stage3_iter2"
    created_at: str = field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat())
    iteration: int = 1            # which loop iteration this belongs to
    target_for: str = ""          # "stage2", "stage1", "stage3"

    # What the data looks like right now
    data_summary: dict[str, Any] = field(default_factory=dict)
    # e.g. {"n_rows": 800, "n_cols": 14, "imbalance_ratio": 8.5,
    #        "missing_pct": 0.12, "task_type": "binary_classification",
    #        "dominant_issue": "class imbalance + few features"}

    # What Stage 1 should do to the data
    data_instructions: dict[str, Any] = field(default_factory=dict)
    # e.g. {"balancing": "SMOTE", "smote_k": 5,
    #        "feature_engineering": ["polynomial_degree2", "pca_n8"],
    #        "augmentation": "row_synthesis_3x",
    #        "encoding": "target_encoder_high_card",
    #        "scaling": "quantile_normal",
    #        "drop_features": ["col_x", "col_y"],
    #        "add_physics_features": True,
    #        "reason": "Previous run showed overfitting on raw features"}

    # What Stage 2 should do with the processed data
    model_instructions: dict[str, Any] = field(default_factory=dict)
    # e.g. {"model_families": ["CatBoost", "XGBoost", "LightGBM"],
    #        "avoid_families": ["LinearSVC"],  # tried and failed
    #        "hpo_priority": {"learning_rate": "log_scale_0.001_0.3"},
    #        "ensemble": True,
    #        "target_metric": "accuracy",
    #        "target_value": 0.90,
    #        "reason": "Linear models failed. Tree models plateau at 0.80."}

    # What was tried before (for memory)
    previous_attempts: list[dict[str, Any]] = field(default_factory=list)
    # Each entry: {"iteration": 1, "model": "XGBoost", "score": 0.79,
    #              "failure_mode": "overfit", "branch": "standard_scale"}

    # Failure analysis from last iteration
    failure_analysis: dict[str, Any] = field(default_factory=dict)
    # e.g. {"reason": "plateau at 0.80 across all tree models",
    #        "suspected_cause": "insufficient feature diversity",
    #        "recommended_fix": "polynomial features + PCA before retrain"}

    # Candidate auto-features suggested by ErrorAnalyzer
    auto_features: list[dict[str, Any]] = field(default_factory=list)

    # Confidence and urgency
    confidence: float = 0.7       # how confident the creating stage is in this plan
    urgency: str = "normal"       # "normal", "high" (many loops used), "critical" (→ S3)

    # Review auditing
    requires_review: bool = False
    requires_review_reasons: list[str] = field(default_factory=list)
    unexplained_omissions: list[str] = field(default_factory=list)
    pydantic_retry_count: int = 0
    auditor_conflict_count: int = 0

    # Feasibility Warning
    feasibility_warning: bool = False

    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(self.__dict__, indent=2, default=str)

    @classmethod
    def from_json(cls, s: str) -> "DataHypothesis":
        """Deserialize from JSON string."""
        data = json.loads(s)
        fields = cls.__dataclass_fields__
        filtered = {k: v for k, v in data.items() if k in fields}
        return cls(**filtered)

    def to_dict(self) -> dict[str, Any]:
        """Convert to plain dict."""
        return dict(self.__dict__)

    def summarise(self) -> str:
        """Plain English summary — shown to all agents at the start of each stage."""
        return (
            f"[Hypothesis {self.hypothesis_id} | iter={self.iteration} | "
            f"by={self.created_by} for={self.target_for}]\n"
            f"Data: {self.data_summary.get('n_rows', '?')} rows, "
            f"{self.data_summary.get('n_cols', '?')} cols, "
            f"imbalance={self.data_summary.get('imbalance_ratio', '?')}\n"
            f"Issue: {self.data_summary.get('dominant_issue', 'unknown')}\n"
            f"Data plan: {self.data_instructions}\n"
            f"Model plan: {self.model_instructions}\n"
            f"Previous attempts: {len(self.previous_attempts)}\n"
            f"Failure analysis: {self.failure_analysis}\n"
            f"Candidate auto-features: {self.auto_features}"
        )
