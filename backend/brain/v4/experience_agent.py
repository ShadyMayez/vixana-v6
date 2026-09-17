"""ExperienceAgent — Reads the HPO Ledger and produces BranchConfig.

Called at the start of every Stage 1 (re-)entry. It reads what failed,
what was harmful, and what the Debate agent voted for, then outputs a
BranchConfig that Stage 1 uses to:
  - Block known-bad preprocessing branches.
  - Block known-harmful balancing strategies.
  - Prefer branches that worked well for the current model family.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from backend.brain.hpo_ledger import HPOLedger
from backend.brain.v4.ollama_brain import OllamaBrain

logger = logging.getLogger(__name__)

EXPERIENCE_REASONING_TIMEOUT = (5.0, 30.0)
EXPERIENCE_MAX_TOKENS = 512

EXPERIENCE_SYSTEM = """You are an experience agent for a tabular ML pipeline.
You are given a summary of what happened in previous pipeline stages:
which branches failed (plateaued), which balancing strategies harmed scores,
and what the debate agent voted for.

Your job: produce a short, actionable BranchConfig for the next Stage 1 re-entry.

Rules:
1. Block any branch that plateaued ≥ 2 times.
2. Block any balancing strategy that consistently harmed scores.
3. Prefer branches that the debate agent voted for.
4. If a branch gave the best HPO score for the leading model family, prefer it.
5. Return compact JSON only. No prose, no markdown, no code fences."""

EXPERIENCE_SCHEMA = {
    "blocked_branches": "list[str] — branch names to skip",
    "preferred_branches": "list[str] — branch names to try first",
    "blocked_balancing": "list[str] — balancing strategies to skip",
    "preferred_balancing": "str — single best balancing strategy to use",
    "reasoning": "str — one-sentence rationale",
}


@dataclass
class BranchConfig:
    """Stage 1 configuration produced by the Experience Agent."""
    blocked_branches: list[str] = field(default_factory=list)
    preferred_branches: list[str] = field(default_factory=list)
    blocked_balancing: list[str] = field(default_factory=list)
    preferred_balancing: str = "none"
    reasoning: str = ""

    @classmethod
    def default(cls) -> "BranchConfig":
        return cls()

    def to_dict(self) -> dict[str, Any]:
        return {
            "blocked_branches": self.blocked_branches,
            "preferred_branches": self.preferred_branches,
            "blocked_balancing": self.blocked_balancing,
            "preferred_balancing": self.preferred_balancing,
            "reasoning": self.reasoning,
        }

    def is_branch_blocked(self, branch: str) -> bool:
        return branch in self.blocked_branches

    def is_balancing_blocked(self, balancing: str) -> bool:
        return balancing in self.blocked_balancing


class ExperienceAgent:
    """Reads the HPO Ledger and produces a BranchConfig for Stage 1 re-entry."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain

    def read_ledger(
        self,
        ledger: HPOLedger,
        run_id: str,
        profile: dict[str, Any] | None = None,
    ) -> BranchConfig:
        """Produce a BranchConfig from ledger history.

        Falls back to deterministic rules if LLM is unavailable.
        """
        ledger_summary = ledger.summary()

        # Fast path: nothing to read yet
        if ledger_summary["total_events"] == 0:
            return BranchConfig.default()

        failed_branches = ledger.failed_branches()
        harmful_balancing = ledger.harmful_balancing()
        debate_preferred = ledger.debate_preferred_preprocessing()

        # Always build a deterministic config first
        config = self._deterministic_config(
            failed_branches=failed_branches,
            harmful_balancing=harmful_balancing,
            debate_preferred=debate_preferred,
            profile=profile or {},
        )

        # Optionally augment with LLM reasoning
        if self.brain is not None:
            config = self._llm_augment(config, ledger_summary, profile or {})

        logger.info(
            "ExperienceAgent BranchConfig: blocked=%s, preferred_balancing=%s",
            config.blocked_branches,
            config.preferred_balancing,
        )
        return config

    # ─────────────────────────────────────────────────
    # Internal helpers
    # ─────────────────────────────────────────────────

    def _deterministic_config(
        self,
        failed_branches: set[str],
        harmful_balancing: set[str],
        debate_preferred: str | None,
        profile: dict[str, Any],
    ) -> BranchConfig:
        blocked_balancing = list(harmful_balancing)

        # If smote is harmful, prefer class_weight as safe default
        preferred_balancing = "none"
        all_bal = {"smote", "adasyn", "upsample", "downsample", "class_weight", "none"}
        remaining = all_bal - harmful_balancing
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        if imbalance > 3.0:
            # For imbalanced data, pick the least-harmful strategy
            for candidate in ["class_weight", "upsample", "adasyn", "smote"]:
                if candidate not in harmful_balancing:
                    preferred_balancing = candidate
                    break
        elif imbalance > 1.5:
            if "class_weight" not in harmful_balancing:
                preferred_balancing = "class_weight"

        preferred_branches: list[str] = []
        if debate_preferred and debate_preferred not in failed_branches:
            preferred_branches.append(debate_preferred)

        return BranchConfig(
            blocked_branches=list(failed_branches),
            preferred_branches=preferred_branches,
            blocked_balancing=blocked_balancing,
            preferred_balancing=preferred_balancing,
            reasoning="Deterministic rules from ledger history.",
        )

    def _llm_augment(
        self,
        config: BranchConfig,
        ledger_summary: dict[str, Any],
        profile: dict[str, Any],
    ) -> BranchConfig:
        """Ask LLM to refine the deterministic config."""
        try:
            prompt = (
                f"## Ledger Summary\n{ledger_summary}\n\n"
                f"## Dataset Profile\n"
                f"- Rows: {profile.get('n_rows', '?')}\n"
                f"- Imbalance: {profile.get('imbalance_ratio', 1.0):.1f}:1\n"
                f"- Task: {profile.get('task_type', 'classification')}\n\n"
                f"## Deterministic Config (baseline)\n{config.to_dict()}\n\n"
                "Review and improve. Return compact JSON only."
            )
            llm_result = self.brain.reason(
                system=EXPERIENCE_SYSTEM,
                prompt=prompt,
                response_schema=EXPERIENCE_SCHEMA,
                temperature=0.1,
                max_tokens=EXPERIENCE_MAX_TOKENS,
                request_timeout=EXPERIENCE_REASONING_TIMEOUT,
            )
            if llm_result.get("fallback"):
                return config
            blocked_b = [str(b) for b in llm_result.get("blocked_branches", config.blocked_branches)]
            preferred_b = [str(b) for b in llm_result.get("preferred_branches", config.preferred_branches)]
            blocked_bal = [str(b) for b in llm_result.get("blocked_balancing", config.blocked_balancing)]
            preferred_bal = str(llm_result.get("preferred_balancing", config.preferred_balancing))
            reasoning = str(llm_result.get("reasoning", config.reasoning))
            return BranchConfig(
                blocked_branches=blocked_b,
                preferred_branches=preferred_b,
                blocked_balancing=blocked_bal,
                preferred_balancing=preferred_bal,
                reasoning=reasoning,
            )
        except Exception as exc:
            logger.warning("ExperienceAgent LLM augment failed: %s", exc)
            return config
