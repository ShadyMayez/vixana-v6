"""Phase 13 — agent contribution, measured against three controls.

The proposal space is typed feature expressions and interaction hypotheses, not the choice
among known model families. That is settled: deliberation over a closed model shortlist
produced a thin margin on one study of two, and search breadth carried most of the benefit.

Two things are measured separately and must not be conflated:

  AUTHORSHIP  -- a proposal counts as the agent's only if it was recorded as a typed
                 Proposal, with the agent's identity, BEFORE evaluation, carrying a
                 hypothesis and a falsification test. A proposal reconstructed afterwards
                 is not evidence of authorship, and reconstruction is the easy mistake.

  CONTRIBUTION -- the proposals changed the selection AND produced a stable paired gain.
                 Both required. An agent whose proposals were all rejected contributed
                 nothing even if one of them scored well in isolation.

A null here is a real result. It means agents contribute elsewhere, or the proposal space
is wrong -- not that the measurement failed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, Callable, Mapping, Sequence

import numpy as np


class AgentContributionError(ValueError):
    """The contribution measurement cannot be made safely."""


class UnprovenAuthorship(AgentContributionError):
    """A proposal was credited to an author without pre-registration."""


@dataclass(frozen=True)
class Proposal:
    """A typed proposal, registered before it is evaluated."""

    author: str
    expression: str
    hypothesis: str
    falsification_test: str
    registered_before_evaluation: bool = False

    def __post_init__(self) -> None:
        for field_name in ("expression", "hypothesis", "falsification_test"):
            if not str(getattr(self, field_name)).strip():
                raise AgentContributionError(f"proposal {field_name} cannot be empty")

    @property
    def proposal_id(self) -> str:
        return sha256(
            f"{self.author}|{self.expression}|{self.hypothesis}".encode()
        ).hexdigest()[:16]

    def assert_authorship(self) -> None:
        if not self.registered_before_evaluation:
            raise UnprovenAuthorship(
                f"proposal {self.proposal_id} from {self.author!r} was not registered "
                f"before evaluation; a proposal reconstructed after the fact is not "
                f"evidence of authorship"
            )


@dataclass(frozen=True)
class ArmResult:
    arm: str
    budget: int
    proposals_evaluated: int
    best_delta: float
    best_expression: str
    all_deltas: tuple[float, ...] = field(default_factory=tuple)


def evaluate_arm(
    arm: str,
    proposals: Sequence[Proposal],
    score_delta: Callable[[Proposal], float],
    *,
    budget: int,
    require_authorship: bool = False,
) -> ArmResult:
    """Evaluate one arm under a fixed budget.

    ``budget`` is the number of evaluations, identical across arms. Comparing an agent
    that made 50 proposals against a random arm allowed 5 measures budget, not authorship.
    """
    if budget < 1:
        raise AgentContributionError("budget must be at least 1")
    considered = list(proposals)[:budget]
    if require_authorship:
        for proposal in considered:
            proposal.assert_authorship()
    deltas = [float(score_delta(p)) for p in considered]
    if not deltas:
        return ArmResult(arm, budget, 0, float("-inf"), "", ())
    best = int(np.argmax(deltas))
    return ArmResult(
        arm=arm, budget=budget, proposals_evaluated=len(considered),
        best_delta=deltas[best], best_expression=considered[best].expression,
        all_deltas=tuple(deltas),
    )


def contribution_verdict(
    agent: ArmResult,
    controls: Mapping[str, ArmResult],
    *,
    paired_mde: float,
    directional_consistency: float,
    changed_the_selection: bool,
) -> dict[str, Any]:
    """Both conditions required, and the agent must beat BEST-OF-N random, not average.

    Beating the average random proposal is not a finding: the agent is allowed the same
    number of evaluations, so the honest comparator is the best thing blind search found
    with that budget.
    """
    if any(c.budget != agent.budget for c in controls.values()):
        raise AgentContributionError(
            "arms were given different budgets; the comparison would measure budget"
        )
    beats = {name: bool(agent.best_delta > c.best_delta) for name, c in controls.items()}
    exceeds_mde = bool(agent.best_delta > paired_mde)
    consistent = bool(directional_consistency >= 0.70)
    return {
        "agent_best_delta": agent.best_delta,
        "control_best_deltas": {n: c.best_delta for n, c in controls.items()},
        "beats_every_control": all(beats.values()),
        "beats": beats,
        "exceeds_paired_mde": exceeds_mde,
        "directionally_consistent": consistent,
        "changed_the_selection": bool(changed_the_selection),
        "contributed": bool(
            all(beats.values()) and exceeds_mde and consistent and changed_the_selection
        ),
    }


def random_expressions(
    grammar: Sequence[str], columns: Sequence[str], n: int, *, seed: int = 42
) -> list[Proposal]:
    """Blind draws from the same grammar the agent proposes into."""
    rng = np.random.default_rng(seed)
    out: list[Proposal] = []
    for _ in range(n):
        template = str(rng.choice(list(grammar)))
        picks = rng.choice(list(columns), size=template.count("{}"), replace=False)
        out.append(Proposal(
            author="random",
            expression=template.format(*picks),
            hypothesis="blind draw from the grammar; no reasoning claimed",
            falsification_test="paired delta does not exceed the paired MDE",
            registered_before_evaluation=True,
        ))
    return out
