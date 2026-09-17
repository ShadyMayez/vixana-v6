"""BalancingLayer — Stage 1 global balancing strategy decider.

Sits between Sherlock + Physics analysis and the Preprocessing Council.
Decides the default balancing strategy for the entire Stage 1 baseline run.

Stage 2 can still override per-experiment; this is the S1 default.

Five strategies (per the V5 architecture diagram):
  - class_weight  : no data mutation, fastest, best default for mild imbalance
  - smote         : minority synthesis — good for moderate imbalance
  - adasyn        : adaptive oversample — better for heterogeneous minority class
  - upsample      : random repeat minority — fastest synthetic approach
  - downsample    : majority reduction — use when majority class >> minority
  - none          : no balancing — for balanced datasets
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from backend.brain.v4.experience_agent import BranchConfig

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────
# Strategy metadata
# ─────────────────────────────────────────────────────────────────────
_STRATEGY_META: dict[str, dict[str, str]] = {
    "none": {
        "description": "No balancing — use for balanced datasets",
        "suitable_for": "imbalance_ratio < 1.5",
        "risk": "minority class ignored if imbalanced",
    },
    "class_weight": {
        "description": "No data mutation, loss weighting only",
        "suitable_for": "imbalance_ratio 1.5–5",
        "risk": "least aggressive; may not fix extreme imbalance",
    },
    "smote": {
        "description": "Minority synthesis via k-NN interpolation",
        "suitable_for": "imbalance_ratio 3–20",
        "risk": "can create noise if minority class is very small",
    },
    "adasyn": {
        "description": "Adaptive oversample focusing on hard minority samples",
        "suitable_for": "imbalance_ratio 3–20, heterogeneous minority",
        "risk": "slower than SMOTE; requires >= 5 minority samples",
    },
    "upsample": {
        "description": "Random repeat minority samples",
        "suitable_for": "imbalance_ratio 2–10, small datasets",
        "risk": "exact duplicate rows; mild overfitting",
    },
    "downsample": {
        "description": "Random majority class reduction",
        "suitable_for": "very large datasets where dropping rows is affordable",
        "risk": "loses real data; avoid if dataset < 5000 rows",
    },
}


@dataclass
class BalancingDecision:
    """Output of the BalancingLayerDecider."""
    strategy: str                  # chosen strategy name
    fallback_strategy: str         # what to use if chosen fails
    reason: str                    # short rationale
    blocked_strategies: list[str]  # from BranchConfig experience

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "fallback_strategy": self.fallback_strategy,
            "reason": self.reason,
            "blocked_strategies": self.blocked_strategies,
        }


class BalancingLayerDecider:
    """Decides the default balancing strategy for Stage 1 baselines.

    Uses deterministic rules informed by the BranchConfig from the
    ExperienceAgent. No LLM call needed here — rule engine is fast and
    reliable for this decision.
    """

    def decide(
        self,
        profile: dict[str, Any],
        clues: dict[str, Any],
        branch_config: BranchConfig | None = None,
    ) -> BalancingDecision:
        """Choose the best balancing strategy for this dataset + experience."""
        task_type = str(profile.get("task_type", "classification"))
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        n_rows = int(profile.get("n_rows", 0) or 0)
        blocked = set(branch_config.blocked_balancing if branch_config else [])
        preferred = str(branch_config.preferred_balancing if branch_config else "none")

        # Regression tasks: no balancing
        if task_type == "regression":
            return BalancingDecision(
                strategy="none",
                fallback_strategy="none",
                reason="Regression task: balancing not applicable.",
                blocked_strategies=list(blocked),
            )

        # If experience agent already found a good preferred strategy, use it
        if preferred and preferred not in blocked and preferred != "none":
            return BalancingDecision(
                strategy=preferred,
                fallback_strategy="class_weight" if preferred != "class_weight" else "none",
                reason=f"ExperienceAgent preferred '{preferred}' based on ledger history.",
                blocked_strategies=list(blocked),
            )

        # Deterministic rules based on imbalance ratio
        strategy, fallback, reason = self._rule_based(imbalance, n_rows, blocked)

        return BalancingDecision(
            strategy=strategy,
            fallback_strategy=fallback,
            reason=reason,
            blocked_strategies=list(blocked),
        )

    def _rule_based(
        self,
        imbalance: float,
        n_rows: int,
        blocked: set[str],
    ) -> tuple[str, str, str]:
        """Rule engine: returns (strategy, fallback, reason)."""

        # Near-balanced
        if imbalance < 1.5:
            return "none", "none", f"Balanced dataset (imbalance={imbalance:.2f}): no balancing needed."

        # Mild imbalance: class_weight is safest (no data mutation)
        if imbalance < 3.0:
            primary = "class_weight"
            if primary not in blocked:
                return primary, "none", f"Mild imbalance ({imbalance:.1f}:1): class_weight is safest."
            return "none", "none", f"class_weight blocked by ledger; no balancing for mild imbalance."

        # Moderate imbalance (3–10): SMOTE preferred if not blocked and enough data
        if imbalance < 10.0:
            for candidate in ["smote", "adasyn", "upsample", "class_weight"]:
                if candidate not in blocked:
                    fallback = "class_weight" if candidate != "class_weight" else "none"
                    reason = (
                        f"Moderate imbalance ({imbalance:.1f}:1): '{candidate}' selected "
                        f"(previous strategies in blocked list: {list(blocked)})."
                    )
                    return candidate, fallback, reason
            return "none", "none", "All balancing strategies blocked by ledger."

        # Severe imbalance (≥10): ADASYN or downsample depending on data size
        if n_rows > 5000:
            for candidate in ["adasyn", "smote", "downsample", "class_weight"]:
                if candidate not in blocked:
                    return (
                        candidate,
                        "class_weight",
                        f"Severe imbalance ({imbalance:.1f}:1), large dataset: '{candidate}'.",
                    )
        else:
            for candidate in ["adasyn", "smote", "upsample", "class_weight"]:
                if candidate not in blocked:
                    return (
                        candidate,
                        "class_weight",
                        f"Severe imbalance ({imbalance:.1f}:1), small dataset: '{candidate}'.",
                    )

        return "class_weight", "none", f"Severe imbalance ({imbalance:.1f}:1): falling back to class_weight."
