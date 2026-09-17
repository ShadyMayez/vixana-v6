"""Focused tests for the §5.1 contracts and §8.1 mock loop."""

from __future__ import annotations

import re
from dataclasses import fields
from pathlib import Path

from backend.brain.v5.agent_loop import run_agent_loop
from backend.brain.v5.context_packet import AgentDecision, Proposal, TaskEnvelope
from backend.brain.v5.mock_brain import DeterministicMockBrain


def _specified_fields(name: str) -> set[str]:
    plan = Path(
        "docs/legacy/root-material/"
        "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"
    ).read_text()
    section = plan.split("### 5.1 Required kernel contracts")[1].split("### 5.2")[0]
    match = re.search(rf"#### `{name}`\s*\n+\s*```yaml\n(.*?)```", section, re.S)
    assert match is not None
    return {
        line.split(":")[0].strip()
        for line in match.group(1).strip().splitlines()
        if ":" in line and not line.strip().startswith("#")
    }


def test_task_envelope_and_proposal_match_their_full_specified_field_sets() -> None:
    assert {item.name for item in fields(TaskEnvelope)} == _specified_fields("TaskEnvelope")
    assert {item.name for item in fields(Proposal)} == _specified_fields("Proposal")


def test_mock_brain_is_deterministic_across_fresh_instances() -> None:
    kwargs = {"prompt": "same", "agent_name": "test", "max_tokens": 32}
    assert DeterministicMockBrain().reason(**kwargs) == DeterministicMockBrain().reason(**kwargs)


def test_loop_runs_from_task_envelope_to_authoritative_agent_decision() -> None:
    task = TaskEnvelope(
        task_id="task-1",
        study_digest="study-1",
        stage="intake",
        objective="exercise the handoff loop",
    )

    result = run_agent_loop(task, {"bundle_id": "bundle-1"}, DeterministicMockBrain())

    assert isinstance(result, AgentDecision)
    assert result.proposal_id == "proposal:task-1"
    assert result.evidence_refs == ["evidence:proposal:task-1:0"]
