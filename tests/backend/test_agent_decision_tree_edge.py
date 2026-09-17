"""P4: AgentDecision lineage and experiment-ledger reference contracts."""
from __future__ import annotations

import ast
from dataclasses import fields
from pathlib import Path

import pytest

from backend.accuracy.experiment_ledger import ExperimentLedger, LedgerEntry
from backend.brain.v5.base_agent import BaseStageAgent
from backend.brain.v5.agent_loop import run_agent_loop, run_deterministic_loop
from backend.brain.v5.context_packet import AgentDecision
from backend.brain.v5.context_packet import TaskEnvelope
from backend.brain.v5.mock_brain import DeterministicMockBrain


def _decision(**overrides: object) -> AgentDecision:
    values: dict[str, object] = {
        "decision_id": "decision-root",
        "packet_id": "packet-1",
        "agent_name": "tree-test-agent",
        "stage": "stage1",
        "decision": "continue_local",
    }
    values.update(overrides)
    return AgentDecision(**values)  # type: ignore[arg-type]


def _raw_decision(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "decision": "continue_local",
        "evidence_refs": ["evidence-1"],
        "identified_gap": "none",
        "inferred_hypotheses": [],
        "alternatives_considered": [],
        "leakage_check": "none",
        "confidence": 0.5,
        "uncertainty": "",
        "expected_generalization_benefit": "none",
        "fold_safety_confirmed": True,
        "experiment_plan": "",
        "stop_condition": "",
    }
    values.update(overrides)
    return values


def _base_agent() -> BaseStageAgent:
    """Avoid model-routing setup; only the pure response parser is under test."""
    agent = object.__new__(BaseStageAgent)
    agent.agent_name = "tree-test-agent"
    return agent


def _parent_assignment_sites(root: Path) -> tuple[list[str], list[str]]:
    """AST counterpart to outcome_reachability: static sites and unresolved writes."""
    static_sites: list[str] = []
    unresolved_sites: list[str] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(
                    isinstance(target, ast.Attribute)
                    and target.attr == "parent_decision_id"
                    for target in targets
                ):
                    static_sites.append(f"{path}:{node.lineno}")
            if not isinstance(node, ast.Call) or not node.args:
                continue
            is_setattr = (
                isinstance(node.func, ast.Name) and node.func.id == "setattr"
            ) or (
                isinstance(node.func, ast.Attribute) and node.func.attr == "__setattr__"
            )
            if not is_setattr or len(node.args) < 2:
                continue
            attribute_name = node.args[1]
            if isinstance(attribute_name, ast.Constant) and isinstance(attribute_name.value, str):
                if attribute_name.value == "parent_decision_id":
                    static_sites.append(f"{path}:{node.lineno}")
            else:
                unresolved_sites.append(f"{path}:{node.lineno}")
    return static_sites, unresolved_sites


def test_root_parent_is_none_at_construction() -> None:
    assert _decision().parent_decision_id is None


def test_child_parent_is_threaded_into_base_agent_construction() -> None:
    parent_id = "decision-parent-42"
    decision = _base_agent()._validate_decision_contract(
        _raw_decision(memory_candidates=["retain this fact"]),
        "packet-1",
        parent_decision_id=parent_id,
    )

    assert decision.parent_decision_id == parent_id
    assert decision.memory_candidates == ["retain this fact"]


def test_parent_validation_allows_root_and_child_and_rejects_illegal_value() -> None:
    assert _decision(parent_decision_id=None).parent_decision_id is None
    assert _decision(parent_decision_id="decision-parent-42").parent_decision_id == "decision-parent-42"

    # A blank id is a representable third runtime state, so validation must reject it.
    with pytest.raises(ValueError, match="parent_decision_id"):
        _decision(parent_decision_id="")


def test_no_post_construction_parent_linker_exists() -> None:
    root = Path(__file__).resolve().parents[2] / "backend" / "brain" / "v5"
    static_sites, unresolved_sites = _parent_assignment_sites(root)

    assert not unresolved_sites, (
        "unresolved dynamic attribute assignment could backfill parent_decision_id: "
        f"{unresolved_sites}"
    )
    assert not static_sites, f"post-construction parent assignment site(s): {static_sites}"


def test_agent_loop_construction_sites_remain_root_compatible() -> None:
    task = TaskEnvelope(
        task_id="task-p4", study_digest="study-p4", stage="stage-p4", objective="P4 smoke",
    )
    legacy_decision = run_agent_loop(task, {"bundle_id": "bundle-p4"}, DeterministicMockBrain())
    deterministic_result = run_deterministic_loop(
        scenario="p4-root-smoke", task_id="task-p4", stage="stage-p4", study_digest="study-p4",
    )

    assert legacy_decision.parent_decision_id is None
    assert deterministic_result.decision.parent_decision_id is None


def test_ledger_entry_carries_and_round_trips_originating_decision_id(tmp_path: Path) -> None:
    entry = LedgerEntry(
        experiment_id="experiment-1",
        phase="6",
        hypothesis="a bounded feature improves the comparator",
        specification={"feature": "ratio"},
        fold_digest="folds-1",
        result={"mean": 0.62},
        paired_delta={"comparator": "baseline", "mean_delta": 0.02},
        verdict="promoted",
        reason="exceeds paired MDE",
        originating_decision_id="decision-parent-42",
    )
    path = tmp_path / "ledger.json"
    ExperimentLedger([entry]).write(path)
    reloaded = ExperimentLedger.load(path).find("experiment-1")

    assert reloaded is not None
    assert reloaded.originating_decision_id == "decision-parent-42"

    decision_fields = {item.name for item in fields(AgentDecision)}
    ledger_fields = {item.name for item in fields(LedgerEntry)}
    # P4 adds a reference, not a second shared payload field.  ``hypothesis``
    # predates this package and is recorded rather than migrated here.
    assert decision_fields & ledger_fields == {"hypothesis"}
