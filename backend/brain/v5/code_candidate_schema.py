"""
code_candidate_schema.py — Pydantic schema for Stage 4 CodeFeatureCandidate nodes.
Kept separate from PlanSchemaV2 to maintain distinct trust/provenance boundaries.
"""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class CodeFeatureCandidate(BaseModel):
    """Represents a single node in Stage 4's candidate tree (AIDE-style)."""

    node_id: str
    parent_node_id: str | None = None
    feature_name: str
    code_body: str  # Body of: def custom_feature(df: pd.DataFrame) -> pd.Series
    rationale: str = ""

    ast_verified: bool = False
    ast_rejection_reason: str | None = None

    sandbox_executed: bool = False
    sandbox_error: str | None = None
    sandbox_execution_score: float | None = None
    baseline_delta: float | None = None

    status: Literal["proposed", "ast_rejected", "execution_failed", "verified", "selected"] = "proposed"
    source: Literal["code_escalation_lab"] = "code_escalation_lab"
    metadata: dict[str, Any] = Field(default_factory=dict)
