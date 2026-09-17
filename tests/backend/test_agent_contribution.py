"""Phase 13 — authorship and contribution, measured separately."""
from __future__ import annotations

import pytest

from backend.accuracy import agent_contribution as AC


def _fixture_tokens_in(source: str) -> list[str]:
    """Identifier-boundary match, not substring.

    Substring matching flags "Age" inside "Agent" and would flag a column named "ID"
    almost everywhere. The rule is about identifiers, so the match must be too.
    """
    import re

    tokens = ("Drafted", "School", "Position", "Position_Type", "Player_Type",
              "Sprint_40yd", "Vertical_Jump", "Bench_Press_Reps", "Broad_Jump",
              "Agility_3cone", "Shuttle", "yield_grams", "Age", "Year", "Id")
    return [t for t in tokens if re.search(rf"\b{re.escape(t)}\b", source)]


def _p(author="agent", expr="a/b", registered=True):
    return AC.Proposal(author, expr, "ratio carries exposure", "delta <= paired MDE", registered)


def test_ac1_a_proposal_not_registered_before_evaluation_is_not_the_agents() -> None:
    """Reconstruction after the fact is the easy mistake, so it is refused."""
    with pytest.raises(AC.UnprovenAuthorship, match="not evidence of authorship"):
        AC.evaluate_arm("agent", [_p(registered=False)], lambda p: 0.05,
                        budget=1, require_authorship=True)


def test_ac2_control_a_registered_proposal_is_accepted() -> None:
    out = AC.evaluate_arm("agent", [_p()], lambda p: 0.05, budget=1, require_authorship=True)
    assert out.proposals_evaluated == 1


def test_ac3_empty_proposal_fields_are_refused() -> None:
    with pytest.raises(AC.AgentContributionError, match="cannot be empty"):
        AC.Proposal("agent", "a/b", "  ", "test")


def test_ac4_arms_with_different_budgets_cannot_be_compared() -> None:
    """Otherwise the comparison measures budget, not authorship."""
    agent = AC.ArmResult("agent", 10, 10, 0.03, "x")
    control = AC.ArmResult("random", 5, 5, 0.01, "y")
    with pytest.raises(AC.AgentContributionError, match="measure budget"):
        AC.contribution_verdict(agent, {"random": control}, paired_mde=0.01,
                                directional_consistency=1.0, changed_the_selection=True)


def test_ac5_the_bar_is_best_of_n_random_not_average_random() -> None:
    agent = AC.ArmResult("agent", 10, 10, 0.030, "x")
    best_of_n = AC.ArmResult("best_of_n_random", 10, 10, 0.035, "y")
    out = AC.contribution_verdict(agent, {"best_of_n_random": best_of_n}, paired_mde=0.01,
                                  directional_consistency=1.0, changed_the_selection=True)
    assert out["beats_every_control"] is False
    assert out["contributed"] is False


def test_ac6_all_four_conditions_are_required() -> None:
    agent = AC.ArmResult("agent", 10, 10, 0.05, "x")
    controls = {"random": AC.ArmResult("random", 10, 10, 0.01, "y")}
    full = dict(paired_mde=0.01, directional_consistency=1.0, changed_the_selection=True)
    assert AC.contribution_verdict(agent, controls, **full)["contributed"] is True
    for override in ({"paired_mde": 0.9}, {"directional_consistency": 0.3},
                     {"changed_the_selection": False}):
        assert AC.contribution_verdict(agent, controls, **{**full, **override})["contributed"] is False


def test_ac7_random_expressions_draw_from_the_same_grammar() -> None:
    props = AC.random_expressions(["{}/{}", "{}*{}"], ["a", "b", "c"], 5, seed=1)
    assert len(props) == 5
    assert all(p.author == "random" and p.registered_before_evaluation for p in props)
    assert all(("/" in p.expression or "*" in p.expression) for p in props)


def test_ac8_budget_truncates_the_proposal_list() -> None:
    props = AC.random_expressions(["{}/{}"], ["a", "b", "c"], 20, seed=2)
    assert AC.evaluate_arm("random", props, lambda p: 0.0, budget=7).proposals_evaluated == 7


def test_ac9_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(AC.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
