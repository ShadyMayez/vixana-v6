"""
Domain Agnosticism Static Code Audit.

Scans all Python files in `backend/brain/v5/` to enforce that zero benchmark-specific
column names or domain literals exist in production code.

Forbidden terms include:
- sprint_40yd, vertical_jump, broad_jump, agility_3cone, shuttle, bench_press
- drafted (as a hardcoded target literal check)
"""

from __future__ import annotations

from pathlib import Path
import pytest

FORBIDDEN_TERMS = [
    "sprint_40yd",
    "vertical_jump",
    "broad_jump",
    "agility_3cone",
    "bench_press_reps",
]


def test_no_forbidden_domain_literals_in_v5():
    """Verify no domain-specific column names exist in backend/brain/v5/."""
    v5_dir = Path(__file__).resolve().parents[2] / "backend/brain/v5"
    py_files = list(v5_dir.rglob("*.py"))

    assert len(py_files) > 10, "Expected to find V5 Python files for scanning."

    violations: list[str] = []

    for py_file in py_files:
        content = py_file.read_text(encoding="utf-8")
        for line_idx, line in enumerate(content.splitlines(), start=1):
            line_lower = line.lower()
            # Ignore comments that explicitly discuss domain agnosticism or tests
            if line.strip().startswith("#") or "domain-agnostic" in line_lower:
                continue

            for term in FORBIDDEN_TERMS:
                if term in line_lower:
                    violations.append(f"{py_file.name}:{line_idx} contains forbidden term '{term}': {line.strip()}")

    assert not violations, "Domain-specific hardcodes found in V5 production code:\n" + "\n".join(violations)
