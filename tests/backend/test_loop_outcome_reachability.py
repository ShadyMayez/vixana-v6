"""LoopOutcome members must be EMITTED, not merely defined.

The predecessor, `test_typed_loop_outcomes_exist`, asserted
`expected_outcomes.issubset(defined_outcomes)` -- that nine strings are present in an enum.
It was green throughout a six-hour hang caused by the fact that nothing emitted any of
them. A test that asserts a vocabulary exists certifies the vocabulary, not the capability.

RUN THIS BEFORE THE IMPLEMENTATION. Its red state is the discrimination proof and is only
available now; a test that goes green in the same commit that makes it satisfiable has
proved nothing.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.brain.v5.plan_schema import LoopOutcome
from backend.orchestration.outcome_reachability import scan_emit_sites

BACKEND = Path(__file__).resolve().parents[2] / "backend"

TERMINAL_OUTCOMES = (
    "TARGET_REACHED",
    "PLATEAU_STOP",
    "RESOURCE_BUDGET_EXHAUSTED",
    "FUTILITY",
    "CEILING_REACHED",
    "STUDY_INCONCLUSIVE_INTRACTABLE",
)


def test_lor1_every_terminal_outcome_is_emitted_by_some_code_path() -> None:
    """THE STRENGTHENED ASSERTION. Definition is not reachability."""
    report = scan_emit_sites([BACKEND])
    unreachable = report.unreachable(TERMINAL_OUTCOMES)
    assert not unreachable, (
        f"{len(unreachable)} terminal outcomes are defined but never emitted: "
        f"{unreachable}. Nine enum members with zero emit sites satisfy an "
        f"existence check trivially, which is how a six-hour hang passed its own test."
    )


def test_lor2_the_scanner_ignores_the_definition_module() -> None:
    """Declaring a member is not emitting it, so plan_schema.py cannot satisfy this."""
    report = scan_emit_sites([BACKEND])
    for sites in report.emitted.values():
        assert not any("plan_schema.py" in s for s in sites)


def test_lor3_the_scanner_ignores_the_test_tree() -> None:
    """A test naming an outcome it expects is not the system producing it. Counting
    tests would let the suite certify itself."""
    assert "/tests/" in scan_emit_sites([BACKEND]).excluded


def test_lor4_a_dynamic_access_is_unresolved_not_absent(tmp_path: Path) -> None:
    """`LoopOutcome[name]` may emit a member; which one is not statically knowable.
    Reporting that as 'no emit site' would be a hardcoded absence."""
    (tmp_path / "dyn.py").write_text(
        "from x import LoopOutcome\n"
        "def pick(name):\n"
        "    return LoopOutcome[name]\n"
        "def pick2(name):\n"
        "    return getattr(LoopOutcome, name)\n",
        encoding="utf-8",
    )
    report = scan_emit_sites([tmp_path])
    assert len(report.unresolved) == 2
    assert all("dynamic" in u for u in report.unresolved)


def test_lor5_a_static_emit_site_is_found(tmp_path: Path) -> None:
    """CONTROL for LOR-1: the scanner detects a real emit when one exists."""
    (tmp_path / "emit.py").write_text(
        "from x import LoopOutcome\n"
        "def stop():\n"
        "    return LoopOutcome.PLATEAU_STOP\n",
        encoding="utf-8",
    )
    report = scan_emit_sites([tmp_path])
    assert report.is_reachable("PLATEAU_STOP")
    assert not report.is_reachable("TARGET_REACHED")


def test_lor6_a_substring_mention_is_not_an_emit_site(tmp_path: Path) -> None:
    """A docstring or a string literal naming an outcome must not count. A substring
    scan would have reported this defect as closed three different ways."""
    (tmp_path / "mentions.py").write_text(
        '"""This module discusses LoopOutcome.PLATEAU_STOP at length."""\n'
        'NOTE = "LoopOutcome.RESOURCE_BUDGET_EXHAUSTED"\n'
        'EXPECTED = {"PLATEAU_STOP", "RESOURCE_BUDGET_EXHAUSTED"}\n',
        encoding="utf-8",
    )
    report = scan_emit_sites([tmp_path])
    assert report.emitted == {}


def test_lor7_the_three_new_members_exist_and_are_terminal() -> None:
    defined = {item.value for item in LoopOutcome}
    for member in ("FUTILITY", "CEILING_REACHED", "STUDY_INCONCLUSIVE_INTRACTABLE"):
        assert member in defined, f"{member} is not defined"
