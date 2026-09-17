"""Deterministic global-frontier selection for typed feature proposals.

This is selection only.  It neither chooses feature operators nor evaluates
model families.  Operators are supplied as validated vocabulary declarations
and are represented in a derived FeatureProposal's ``formula_or_spec`` field.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
from typing import Iterable

from backend.brain.v5.context_packet import FeatureProposal
from backend.brain.v5.feature_operator_vocabulary import FeatureOperator
from backend.orchestration.raw_score_statistics import normal_lower_confidence_bound


@dataclass(frozen=True)
class SelectionNode:
    """A proposal in the expansion tree with interval-valued fitness."""

    id: str
    parent_id: str | None
    proposal: FeatureProposal
    fitness_mean: float
    fitness_dispersion: float | None
    expandable: bool

    def lower_fitness_bound(self) -> float | None:
        """Return the shared 95% lower fitness bound for this node."""
        return normal_lower_confidence_bound(
            self.fitness_mean,
            self.fitness_dispersion,
        )


def select_next_expansion(
    nodes: Iterable[SelectionNode],
    *,
    expanded_node_ids: Iterable[str],
) -> SelectionNode | None:
    """Select the highest lower-bound node from the entire unexpanded frontier.

    Nodes without a measured interval are deliberately excluded rather than
    treated as zero-dispersion candidates.  If no expandable node has a defined
    lower bound, the explicit result is ``None``.
    """
    expanded = frozenset(expanded_node_ids)
    candidates: list[tuple[float, str, SelectionNode]] = []
    for node in nodes:
        if not node.expandable or node.id in expanded:
            continue
        lower_bound = node.lower_fitness_bound()
        if lower_bound is not None:
            candidates.append((lower_bound, node.id, node))
    if not candidates:
        return None
    # The node id makes equal intervals deterministic without allowing a
    # traversal-order preference to become an accidental selection policy.
    return min(candidates, key=lambda item: (-item[0], item[1]))[2]


# P5-D-PROPOSAL-METADATA-UNPOPULATED-001:
# The selection package owns only the typed formula and its required columns.
# FeatureProposal's provenance, rationale, impact, risk, and lifecycle fields
# remain caller-supplied because an operator declaration cannot determine them.
def build_derived_operator_proposal(
    proposal: FeatureProposal,
    operator: FeatureOperator,
) -> FeatureProposal:
    """Return a derived proposal whose specification is a validated operator JSON."""
    if proposal.kind != "derived_formula":
        raise ValueError("typed feature operators require kind='derived_formula'")
    return replace(
        proposal,
        required_columns=_required_columns(operator),
        formula_or_spec=json.dumps(
            {"kind": operator.kind.value, "parameters": dict(operator.parameters)},
            sort_keys=True,
        ),
    )


def parse_derived_operator(proposal: FeatureProposal) -> FeatureOperator:
    """Parse and validate the vocabulary declaration carried by a derived proposal."""
    if proposal.kind != "derived_formula":
        raise ValueError("typed feature operators require kind='derived_formula'")
    try:
        payload = json.loads(proposal.formula_or_spec)
    except json.JSONDecodeError as error:
        raise ValueError("derived proposal formula_or_spec is not operator JSON") from error
    return FeatureOperator.parse(payload)


def _required_columns(operator: FeatureOperator) -> list[str]:
    """Extract the schema dependencies determined by one validated operator."""
    parameters = operator.parameters
    columns = [
        str(parameters[name])
        for name in ("left_column", "right_column", "column", "value_column", "group_column")
        if name in parameters
    ]
    return list(dict.fromkeys(columns))
