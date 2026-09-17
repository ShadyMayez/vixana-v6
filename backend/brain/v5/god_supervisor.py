"""
God Supervisor — The only agent that controls loop iteration.

Reads the full ledger and decides: loop again, escalate to S3, or accept best.
Also triggers external search when agents encounter unknown territory.

The evaluate() method is purely deterministic — no LLM calls.
Only request_search() uses external services.

New: evaluate_feature_gain() controls the Iterative Browser Feature Discovery
Loop — the only place that decides whether to run another browser research
round or accept the current feature set and move on.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class GodSupervisor:
    """
    The only agent that controls loop iteration.
    Reads the full ledger and decides: loop again, escalate to S3, or accept best.
    Also triggers external search when agents encounter unknown territory.
    """

    def __init__(
        self,
        llm_client: Any | None = None,
        max_s1_s2_loops: int = 3,
    ) -> None:
        self.llm_client = llm_client
        self.max_loops = max_s1_s2_loops

    def evaluate(
        self,
        iteration: int,
        best_score: float,
        target: float,
        ledger: Any,  # HypothesisLedger
        feasibility_warning: bool = False,
        feasibility_ceiling: float | None = None,
    ) -> dict[str, Any]:
        """
        Intelligent Supervisor Decision Logic — Fully Autonomous Stopping Awareness.

        Returns:
            {"action": "loop_s1"|"escalate_s3"|"accept_best", "reason": str}
        """
        # ── 1. Target met — stop immediately ──
        if best_score >= target:
            return {
                "action": "accept_best",
                "reason": f"Target met: {best_score:.4f} >= target ({target:.4f}).",
            }

        # ── 2. Feasibility ceiling reached — escalate to Stage 3/4 to break ceiling ──
        if feasibility_warning and feasibility_ceiling is not None and feasibility_ceiling > 0:
            if best_score < target:
                return {
                    "action": "escalate_s3",
                    "reason": (
                        f"Best score ({best_score:.4f}) reached baseline ceiling ({feasibility_ceiling:.4f}). "
                        f"Escalating to Stage 3 Deep Lab & Stage 4 Code Lab to attempt breaking the ceiling towards target ({target:.4f})."
                    ),
                }

        # ── 3. Max S1-S2 loops reached — escalate to Stage 3 Deep Lab ──
        if iteration >= self.max_loops:
            return {
                "action": "escalate_s3",
                "reason": (
                    f"Max S1↔S2 loops ({self.max_loops}) reached, "
                    f"best={best_score:.4f}, target={target:.4f}. Escalating to Stage 3 Deep Lab."
                ),
            }


        # ── 4. Score plateau across attempts — escalate early ──
        scores = [a.get("score", 0) for a in ledger.all_failures()]
        if len(scores) >= 4:
            recent_best = max(scores[-2:]) if scores[-2:] else 0
            older_best = max(scores[-4:-2]) if scores[-4:-2] else 0
            recent_gain = recent_best - older_best
            if recent_gain < 0.003:
                return {
                    "action": "escalate_s3",
                    "reason": (
                        f"Score plateaued: Less than 0.3% improvement over last 2 iterations "
                        f"(gain={recent_gain:.4f}). Escalating to Stage 3 Deep Lab."
                    ),
                }

        # ── 5. Default: loop back to Stage 1 ──
        return {
            "action": "loop_s1",
            "reason": (
                f"Iteration {iteration}/{self.max_loops}, "
                f"best={best_score:.4f}, target={target:.4f}. "
                f"Looping back to Stage 1 for data re-processing."
            ),
        }

    def evaluate_feature_gain(
        self,
        baseline_score: float,
        new_score: float,
        round_number: int,
        max_rounds: int,
        gain_threshold: float = 0.015,
    ) -> dict[str, Any]:
        """
        Purely deterministic gate for the Iterative Browser Feature Discovery Loop.

        Called after each browser research batch is evaluated via OOF probe.
        Decides whether to:
          - "accept"         — gain is good enough, stop searching
          - "research_deeper"— gain is insufficient AND rounds remain
          - "accept_best"    — gain is insufficient AND no rounds remain

        Args:
            baseline_score:  OOF balanced accuracy BEFORE this feature batch.
            new_score:       OOF balanced accuracy AFTER applying this feature batch.
            round_number:    Current round index (1-indexed).
            max_rounds:      Maximum number of browser research rounds allowed.
            gain_threshold:  Minimum OOF gain (default: +1.5%) to accept the batch.

        Returns:
            dict with keys:
              "action"      — one of "accept", "research_deeper", "accept_best"
              "gain"        — float delta (new_score - baseline_score)
              "reason"      — human-readable explanation
              "next_round"  — int, the round to run next (or None if stopping)
        """
        gain = new_score - baseline_score
        rounds_remaining = max_rounds - round_number

        if gain >= gain_threshold:
            logger.info(
                "[GodSupervisor.evaluate_feature_gain] ACCEPT: gain=%.4f >= threshold=%.4f "
                "(round %d/%d).",
                gain, gain_threshold, round_number, max_rounds,
            )
            return {
                "action": "accept",
                "gain": gain,
                "reason": (
                    f"Feature batch accepted: OOF gain {gain:+.4f} "
                    f"meets threshold {gain_threshold:.4f} (round {round_number}/{max_rounds})."
                ),
                "next_round": None,
            }

        if rounds_remaining > 0:
            next_round = round_number + 1
            logger.info(
                "[GodSupervisor.evaluate_feature_gain] RESEARCH_DEEPER: gain=%.4f < threshold=%.4f, "
                "%d rounds remaining → dispatching round %d.",
                gain, gain_threshold, rounds_remaining, next_round,
            )
            return {
                "action": "research_deeper",
                "gain": gain,
                "reason": (
                    f"Insufficient gain {gain:+.4f} < threshold {gain_threshold:.4f}. "
                    f"{rounds_remaining} research round(s) remaining. "
                    f"Dispatching deeper browser query (round {next_round}/{max_rounds})."
                ),
                "next_round": next_round,
            }

        # All rounds exhausted — take best regardless
        logger.info(
            "[GodSupervisor.evaluate_feature_gain] ACCEPT_BEST: all %d rounds exhausted, "
            "best gain=%.4f.",
            max_rounds, gain,
        )
        return {
            "action": "accept_best",
            "gain": gain,
            "reason": (
                f"All {max_rounds} browser research rounds exhausted. "
                f"Best gain was {gain:+.4f}. Accepting best available feature set."
            ),
            "next_round": None,
        }

    def request_search(self, query: str, context: str) -> dict[str, Any]:
        """
        Called when any agent in any stage encounters something it doesn't know.
        Supervisor triggers external search and returns results.
        """
        try:
            from backend.search.search_engine import SearchEngine

            engine = SearchEngine()
            results = engine.search(query=query)
            status = results.get("status", "ok")
            cards = results.get("search_summary_cards", [])
            warnings = results.get("warnings", [])
            
            if status != "ok" and status != "success":
                logger.info(
                    "[GodSupervisor] Search for '%s': provider status='%s' (%s)",
                    query[:60],
                    status,
                    ", ".join(warnings) if warnings else "offline or missing credentials",
                )
            else:
                logger.info(
                    "[GodSupervisor] Search for '%s': %d results found",
                    query[:60],
                    len(cards),
                )
            return results
        except Exception as exc:
            logger.warning("[GodSupervisor] Search failed: %s", exc)
            return {
                "status": "search_failed",
                "error": str(exc),
                "search_summary_cards": [],
            }
