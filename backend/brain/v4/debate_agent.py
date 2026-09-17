"""DebateAgent — Pro vs Sceptic vote on the experiment queue.

Called after StrategistAgent plans experiments, before they enter the
experiment loop. Two sub-roles in one LLM call:
  - Advocate: argues for the top-ranked experiment
  - Sceptic: raises the strongest objection (wrong branch? leakage risk?
    SMOTE harmful? imbalance ignored?)

Output:
  - winning_preprocessing: the branch that should run first
  - blocked_experiments: names of experiments the sceptic rejects
  - reason: one-sentence sceptic argument

The verdict is appended to the HPO Ledger as a 'debate_vote' event.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from backend.brain.v4.experiment import Experiment, ExperimentResult
from backend.brain.v4.ollama_brain import OllamaBrain

logger = logging.getLogger(__name__)

DEBATE_REASONING_TIMEOUT = (5.0, 35.0)
DEBATE_MAX_TOKENS = 640

DEBATE_SYSTEM = """You are a debate moderator for an ML pipeline experiment queue.
You run an internal debate between two voices:

ADVOCATE: argues that the top-ranked experiment should run first — cites evidence from baseline results.
SCEPTIC: raises the single strongest objection — leakage risk, wrong preprocessing branch, SMOTE on tiny class, or redundant model choice.

After the debate, you produce a verdict:
  - winning_preprocessing: the branch that should lead Stage 2
  - blocked_experiments: up to 2 experiment names that the sceptic blocks (they will have priority lowered)
  - reason: one sentence — the sceptic's strongest valid argument
  - advocate_point: one sentence — the advocate's strongest counter

Rules:
1. Only block an experiment if the sceptic's concern is a SPECIFIC, CONCRETE risk.
   Vague concerns ("might not work") are not grounds for blocking.
2. If the dataset is balanced, block any experiment that uses SMOTE as primary balancing.
3. If a branch plateaued in a previous round, the sceptic MUST flag it.
4. Return compact JSON only. No markdown, no prose, no code fences."""

DEBATE_SCHEMA = {
    "winning_preprocessing": "str — branch name that should run first",
    "blocked_experiments": "list[str] — experiment names to deprioritize (max 2)",
    "reason": "str — sceptic's strongest valid argument",
    "advocate_point": "str — advocate's strongest counter-argument",
}


@dataclass
class DebateVerdict:
    """Output of the DebateAgent vote."""
    winning_preprocessing: str
    blocked_experiments: list[str] = field(default_factory=list)
    reason: str = ""
    advocate_point: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "winning_preprocessing": self.winning_preprocessing,
            "blocked_experiments": self.blocked_experiments,
            "reason": self.reason,
            "advocate_point": self.advocate_point,
        }

    @classmethod
    def default(cls, experiments: list[Experiment]) -> "DebateVerdict":
        """Fallback when LLM is unavailable — keep the strategist's order."""
        preferred = ""
        if experiments:
            exp = experiments[0]
            preferred = getattr(exp, "preprocessing_branch", "") or getattr(exp, "preprocessing", "")
        return cls(
            winning_preprocessing=preferred,
            blocked_experiments=[],
            reason="No debate — strategist order preserved.",
            advocate_point="Deterministic fallback.",
        )


class DebateAgent:
    """Runs a pro vs sceptic vote on the experiment queue."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain

    def vote(
        self,
        experiments: list[Experiment],
        profile: dict[str, Any],
        clues: dict[str, Any],
        all_results: list[ExperimentResult],
        failed_branches: set[str] | None = None,
        ledger_has_events: bool = False,
    ) -> DebateVerdict:
        """Run the debate and return a verdict.

        IMPORTANT: On first run (ledger_has_events=False), always returns
        a no-block verdict to preserve strategist ordering. This guarantees
        the Debate Agent cannot regress accuracy on cold starts.
        """
        if not experiments:
            return DebateVerdict.default([])

        # Cold start: ledger has no history — never block, just pass through
        if not ledger_has_events:
            return DebateVerdict.default(experiments)

        if self.brain is None:
            return self._deterministic_vote(experiments, profile, clues, failed_branches or set())

        try:
            return self._llm_vote(experiments, profile, clues, all_results, failed_branches or set())
        except Exception as exc:
            logger.warning("DebateAgent LLM vote failed: %s — using deterministic.", exc)
            return self._deterministic_vote(experiments, profile, clues, failed_branches or set())

    def _llm_vote(
        self,
        experiments: list[Experiment],
        profile: dict[str, Any],
        clues: dict[str, Any],
        all_results: list[ExperimentResult],
        failed_branches: set[str],
    ) -> DebateVerdict:
        # Summarize top 4 experiments for the debate
        exp_summary = []
        for exp in experiments[:4]:
            exp_summary.append({
                "name": exp.name,
                "model": exp.model_name,
                "branch": getattr(exp, "preprocessing_branch", exp.preprocessing),
                "balancing": exp.balancing,
                "reason": exp.reason,
            })

        # Summarize recent results
        recent_results = []
        for r in sorted(all_results, key=lambda x: x.score, reverse=True)[:3]:
            recent_results.append({
                "model": r.model_name,
                "score": round(r.score, 4),
                "overfit_gap": round(r.overfitting_gap, 4),
                "branch": r.preprocessing_branch,
            })

        prompt = (
            f"## Dataset Profile\n"
            f"- Rows: {profile.get('n_rows', '?')}, Cols: {profile.get('n_cols', '?')}\n"
            f"- Task: {profile.get('task_type', 'classification')}\n"
            f"- Imbalance ratio: {profile.get('imbalance_ratio', 1.0):.1f}:1\n"
            f"\n## Proposed Experiments (in priority order)\n"
            f"{exp_summary}\n"
            f"\n## Known Failed Branches (plateaued in ledger)\n"
            f"{list(failed_branches)}\n"
            f"\n## Recent Results\n"
            f"{recent_results}\n"
            "\nRun the ADVOCATE vs SCEPTIC debate and return your verdict."
        )

        llm_result = self.brain.reason(
            system=DEBATE_SYSTEM,
            prompt=prompt,
            response_schema=DEBATE_SCHEMA,
            temperature=0.4,
            max_tokens=DEBATE_MAX_TOKENS,
            request_timeout=DEBATE_REASONING_TIMEOUT,
        )
        if llm_result.get("fallback"):
            return DebateVerdict.default(experiments)

        winning = str(llm_result.get("winning_preprocessing", ""))
        blocked = [str(b) for b in llm_result.get("blocked_experiments", []) if b]
        reason = str(llm_result.get("reason", ""))
        advocate = str(llm_result.get("advocate_point", ""))
        # Safety: never block all experiments
        valid_names = {exp.name for exp in experiments}
        blocked = [b for b in blocked if b in valid_names]
        if len(blocked) >= len(experiments):
            blocked = []

        return DebateVerdict(
            winning_preprocessing=winning,
            blocked_experiments=blocked,
            reason=reason,
            advocate_point=advocate,
        )

    def _deterministic_vote(
        self,
        experiments: list[Experiment],
        profile: dict[str, Any],
        clues: dict[str, Any],
        failed_branches: set[str],
    ) -> DebateVerdict:
        """Rule-based fallback when LLM is unavailable."""
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        blocked: list[str] = []

        for exp in experiments:
            branch = getattr(exp, "preprocessing_branch", exp.preprocessing)
            # Block experiments using SMOTE on a balanced/near-balanced dataset
            if exp.balancing == "smote" and imbalance < 1.5:
                blocked.append(exp.name)
                continue
            # Block experiments using a known-failed branch
            if branch and branch in failed_branches:
                blocked.append(exp.name)

        # Safety guard
        valid_names = {exp.name for exp in experiments}
        blocked = [b for b in blocked if b in valid_names]
        if len(blocked) >= len(experiments):
            blocked = []

        # Preferred preprocessing: first unblocked experiment
        preferred = ""
        for exp in experiments:
            if exp.name not in blocked:
                preferred = getattr(exp, "preprocessing_branch", exp.preprocessing)
                break

        reason = "Deterministic vote: blocked SMOTE on balanced data or known-failed branches."
        return DebateVerdict(
            winning_preprocessing=preferred,
            blocked_experiments=blocked,
            reason=reason,
            advocate_point="Strategist ordering preserved for non-blocked experiments.",
        )

    @staticmethod
    def apply_verdict(
        experiments: list[Experiment],
        verdict: DebateVerdict,
        penalty: float = 0.15,
    ) -> list[Experiment]:
        """Lower priority of blocked experiments without removing them.

        Penalty reduced to 0.15 (was 0.25) — we deprioritize, not kill.
        They stay in the queue as a safety net, just run later.
        """
        for exp in experiments:
            if exp.name in verdict.blocked_experiments:
                exp.debate_blocked = True
                exp.priority = max(0.05, exp.priority - penalty)
        return experiments
