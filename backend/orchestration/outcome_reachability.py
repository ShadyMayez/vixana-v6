"""Which LoopOutcome members are actually emitted by some code path.

`test_typed_loop_outcomes_exist` asserted `expected.issubset(defined)` -- that nine strings
are present in an enum. It was green throughout a six-hour hang caused by the fact that
nothing emitted any of them. **A test that asserts a vocabulary exists certifies the
vocabulary, not the capability.**

So reachability is derived by AST, not by substring. A substring scan would count the
enum's own definition, a docstring mentioning `PLATEAU_STOP`, and a test's expected-set
literal as emit sites -- three ways to report a defect as closed.

An emit site is an `ast.Attribute` access on the enum name (``LoopOutcome.PLATEAU_STOP``)
appearing outside the module that defines it and outside the test tree. A dynamic
construction the parser cannot resolve is reported UNRESOLVED by name, never counted as
absent and never counted as present -- an enumeration is only as complete as its filter.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

ENUM_NAME = "LoopOutcome"


@dataclass(frozen=True)
class ReachabilityReport:
    """Per-member emit sites, plus what could not be resolved."""

    emitted: dict[str, tuple[str, ...]]
    unresolved: tuple[str, ...] = ()
    scanned_files: int = 0
    excluded: tuple[str, ...] = field(default_factory=tuple)

    def unreachable(self, members: Iterable[str]) -> tuple[str, ...]:
        return tuple(sorted(m for m in members if not self.emitted.get(m)))

    def is_reachable(self, member: str) -> bool:
        return bool(self.emitted.get(member))


def _dynamic_enum_access(node: ast.AST) -> bool:
    """A construction this scanner cannot resolve statically.

    ``LoopOutcome[name]`` or ``getattr(LoopOutcome, name)`` may well emit a member, but
    which one is not knowable from the source. Reporting that as "no emit site" would be
    a hardcoded absence -- the failure mode this module exists to avoid.
    """
    if isinstance(node, ast.Subscript):
        value = node.value
        return isinstance(value, ast.Name) and value.id == ENUM_NAME
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id == "getattr" and node.args:
            first = node.args[0]
            return isinstance(first, ast.Name) and first.id == ENUM_NAME
    return False


def scan_emit_sites(
    roots: Sequence[str | Path],
    *,
    enum_name: str = ENUM_NAME,
    exclude_substrings: Sequence[str] = (
        "plan_schema.py",
        "/tests/",
        "outcome_reachability.py",
        # Third-party code cannot emit our enum, and scanning it drowns the UNRESOLVED
        # channel: the first run reported two unresolved files, both site-packages test
        # fixtures with non-utf8 bytes. A real unresolved emit in our own code would have
        # been one line among that noise, and the whole point of the channel is that it
        # is small enough to read.
        "site-packages",
        ".venv",
        "/build/",
    ),
) -> ReachabilityReport:
    """Find every static ``EnumName.MEMBER`` access outside the definition and the tests.

    The definition module is excluded because the enum members are *declared* there; a
    declaration is not an emit site. The test tree is excluded because a test naming an
    outcome it expects is not the system producing it -- counting tests would let the
    suite certify itself.
    """
    emitted: dict[str, list[str]] = {}
    unresolved: list[str] = []
    scanned = 0
    for root in roots:
        for path in sorted(Path(root).rglob("*.py")):
            text = str(path)
            if any(fragment in text for fragment in exclude_substrings):
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, ValueError):
                # UnicodeDecodeError is a ValueError, not an OSError. An undecodable file
                # under backend/ crashed the scan on the first run of this module; a
                # crashing scanner reports nothing, which is worse than reporting absence.
                unresolved.append(f"{path}: unreadable or unparseable")
                continue
            scanned += 1
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    value = node.value
                    if isinstance(value, ast.Name) and value.id == enum_name:
                        emitted.setdefault(node.attr, []).append(
                            f"{path}:{getattr(node, 'lineno', '?')}"
                        )
                elif _dynamic_enum_access(node):
                    unresolved.append(
                        f"{path}:{getattr(node, 'lineno', '?')}: dynamic {enum_name} access"
                    )
    return ReachabilityReport(
        emitted={k: tuple(v) for k, v in emitted.items()},
        unresolved=tuple(unresolved),
        scanned_files=scanned,
        excluded=tuple(exclude_substrings),
    )
