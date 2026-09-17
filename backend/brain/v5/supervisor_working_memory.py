"""
Supervisor Working Memory for Vixana V5.

Maintains 3 distinct memory layers:
1. Immutable run facts (dataset fingerprints, fold IDs, budgets).
2. Active working memory (stage reports, accepted/rejected hypotheses, questions, briefs).
3. Redacted long-term lessons (versioned observations, cross-run insights).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, asdict
from typing import Any
from backend.brain.v5.supervisor_contracts import AgentObservation

logger = logging.getLogger(__name__)


@dataclass
class MemoryRecord:
    """Single item stored in Supervisor Working Memory."""
    memory_id: str
    run_id: str
    layer: int  # 1: Run Facts, 2: Working Memory, 3: Long-term Lessons
    source_agent: str
    content: dict[str, Any]
    confidence: float = 1.0
    timestamp: float = 0.0


class SupervisorWorkingMemory:
    """
    3-layer stateful working memory for the Workflow Supervisor.
    Never stores raw data rows or test holdout facts.
    """

    def __init__(self) -> None:
        self.layer1_facts: dict[str, Any] = {}
        self.layer2_working: list[MemoryRecord] = []
        self.layer3_lessons: list[MemoryRecord] = []

    def set_run_facts(self, facts: dict[str, Any]) -> None:
        """Store Layer 1 immutable run facts."""
        self.layer1_facts.update(facts)

    def record_observation(self, obs: AgentObservation) -> MemoryRecord:
        """Store Layer 2 working memory observation."""
        rec = MemoryRecord(
            memory_id=obs.observation_id,
            run_id=obs.run_id,
            layer=2,
            source_agent=obs.agent,
            content=obs.to_dict(),
            confidence=0.95
        )
        self.layer2_working.append(rec)
        return rec

    def add_long_term_lesson(self, lesson_id: str, lesson_dict: dict[str, Any]) -> MemoryRecord:
        """Store Layer 3 redacted long-term lesson."""
        rec = MemoryRecord(
            memory_id=lesson_id,
            run_id=self.layer1_facts.get("run_id", "run_v5"),
            layer=3,
            source_agent="supervisor",
            content=lesson_dict,
            confidence=0.90
        )
        self.layer3_lessons.append(rec)
        return rec

    def get_summary(self) -> dict[str, Any]:
        """Return compact summary of current memory state."""
        return {
            "n_run_facts": len(self.layer1_facts),
            "n_working_observations": len(self.layer2_working),
            "n_long_term_lessons": len(self.layer3_lessons),
            "latest_observation": self.layer2_working[-1].content if self.layer2_working else None
        }
