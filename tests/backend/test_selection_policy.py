"""P5-d: global, interval-aware proposal expansion selection."""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

from backend.brain.v5 import selection_policy
from backend.brain.v5.context_packet import FeatureProposal
from backend.brain.v5.feature_operator_vocabulary import FeatureOperator, FeatureOperatorKind
from backend.brain.v5.selection_policy import (
    SelectionNode,
    build_derived_operator_proposal,
    parse_derived_operator,
    select_next_expansion,
)
from backend.orchestration.raw_score_statistics import (
    NORMAL_95_CONFIDENCE_Z_SCORE,
    normal_lower_confidence_bound,
    raw_half_difference,
    raw_noise_mde,
)


def _proposal(kind: str = "derived_formula") -> FeatureProposal:
    return FeatureProposal(
        proposal_id="proposal-1",
        decision_id="decision-1",
        packet_id="packet-1",
        requester_stage="stage-1",
        requester_agent="test",
        missing_signal="test signal",
        rationale="test rationale",
        kind=kind,  # type: ignore[arg-type]
        required_columns=[],
        formula_or_spec="",
        source_references=[],
        expected_benefit="",
        estimated_cost="",
        risks=[],
        validation_requirements=[],
    )


def _node(
    node_id: str,
    parent_id: str | None,
    mean: float,
    dispersion: float | None,
    expandable: bool,
) -> SelectionNode:
    return SelectionNode(
        id=node_id,
        parent_id=parent_id,
        proposal=_proposal(),
        fitness_mean=mean,
        fitness_dispersion=dispersion,
        expandable=expandable,
    )


def _greedy_descent_control(
    nodes: list[SelectionNode],
    *,
    children: dict[str, list[str]],
    last_expanded_id: str,
    expanded_node_ids: set[str],
) -> SelectionNode | None:
    """Deliberately non-backtracking control: inspect only the last node's children."""
    by_id = {node.id: node for node in nodes}
    return next(
        (
            by_id[child_id]
            for child_id in children[last_expanded_id]
            if by_id[child_id].expandable and child_id not in expanded_node_ids
        ),
        None,
    )


def test_global_frontier_backtracks_when_the_descended_branch_is_exhausted() -> None:
    nodes = [
        _node("A", None, 0.60, 0.01, True),
        _node("B", "A", 0.74, 0.01, True),
        _node("C", "A", 0.70, 0.01, True),
        _node("D", "B", 0.73, 0.01, False),
    ]
    children = {"A": ["B", "C"], "B": ["D"], "C": [], "D": []}
    expanded = {"A", "B", "D"}

    assert _greedy_descent_control(
        nodes,
        children=children,
        last_expanded_id="D",
        expanded_node_ids=expanded,
    ) is None
    selected = select_next_expansion(nodes, expanded_node_ids=expanded)
    assert selected is not None
    assert selected.id == "C"


def test_interval_comparison_prefers_tighter_node_over_point_estimate_tie() -> None:
    tighter = _node("tighter", None, 0.80, 0.01, True)
    wider = _node("wider", None, 0.80, 0.15, True)

    assert tighter.fitness_mean == wider.fitness_mean  # point estimates tie
    assert tighter.lower_fitness_bound() == pytest.approx(0.7804)  # 0.780 when displayed to 3 dp
    assert wider.lower_fitness_bound() == pytest.approx(0.506)
    assert select_next_expansion([wider, tighter], expanded_node_ids=[]).id == "tighter"  # type: ignore[union-attr]


def test_operator_vocabulary_is_consumed_and_round_trips_through_formula_or_spec() -> None:
    operator = FeatureOperator.create(
        FeatureOperatorKind.RATIO,
        left_column="numerator",
        right_column="denominator",
    )
    proposal = build_derived_operator_proposal(_proposal(), operator)

    restored = parse_derived_operator(proposal)
    assert restored == operator
    assert isinstance(restored.kind, FeatureOperatorKind)
    assert proposal.required_columns == ["numerator", "denominator"]

    source = Path(selection_policy.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imports = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    declared_classes = {
        node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
    }
    assert "backend.brain.v5.feature_operator_vocabulary" in imports
    assert not {"FeatureOperator", "FeatureOperatorKind"} & declared_classes


@pytest.mark.parametrize(
    "kind",
    ("derived_formula", "bounded_synthetic", "external_enrichment"),
)
def test_feature_proposal_kind_remains_the_existing_three_member_literal(kind: str) -> None:
    assert _proposal(kind).kind == kind


def test_empty_or_undefined_frontier_returns_explicit_no_candidate() -> None:
    assert select_next_expansion([], expanded_node_ids=[]) is None
    assert select_next_expansion(
        [_node("unmeasured", None, 0.90, None, True)],
        expanded_node_ids=[],
    ) is None


def test_selection_is_deterministic() -> None:
    nodes = [
        _node("second", None, 0.75, 0.02, True),
        _node("first", None, 0.75, 0.02, True),
    ]
    first = select_next_expansion(nodes, expanded_node_ids=[])
    second = select_next_expansion(nodes, expanded_node_ids=[])

    assert first is not None and second is not None
    assert first.id == second.id == "first"


def test_shared_interval_helper_preserves_existing_raw_statistics_api() -> None:
    assert NORMAL_95_CONFIDENCE_Z_SCORE == 1.96
    assert normal_lower_confidence_bound(0.80, None) is None
    assert normal_lower_confidence_bound(0.80, 0.0) == 0.80
    assert str(inspect.signature(raw_half_difference)) == "(scores: 'Sequence[float]') -> 'float | None'"
    assert str(inspect.signature(raw_noise_mde)) == "(scores: 'Sequence[float]', *, k_folds: 'int') -> 'float | None'"
    assert raw_half_difference([0.1, 0.2, 0.4, 0.6]) == pytest.approx(0.35)
    assert raw_noise_mde([0.1], k_folds=5) is None
