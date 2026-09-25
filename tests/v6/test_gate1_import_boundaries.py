from __future__ import annotations

import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
V6_ROOT = ROOT / "backend" / "automl" / "v6"


def test_v6_isolated_engine_does_not_import_legacy_brain_or_agent_modules() -> None:
    forbidden_prefixes = (
        "backend.brain",
        "backend.agents",
        "backend.llm",
    )
    violations: list[str] = []

    for source in V6_ROOT.rglob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                if name.startswith(forbidden_prefixes):
                    violations.append(f"{source.relative_to(ROOT)} imports {name}")

    assert violations == []


def test_v6_tree_contains_no_autogluon_reference() -> None:
    offending = [
        str(source.relative_to(ROOT))
        for source in V6_ROOT.rglob("*.py")
        if "autogluon" in source.read_text(encoding="utf-8").lower()
    ]
    assert offending == []


def test_gate1_verified_evidence_paths_are_tracked_source_paths() -> None:
    status_path = ROOT / "docs" / "architecture" / "v6" / "audits" / "gate_status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    gate = status["gates"]["1"]

    assert gate["status"] == "VERIFIED"
    assert gate["validation"]["real_fit_run"] is False
    assert gate["validation"]["benchmark_run"] is False
    assert gate["validation"]["comparative_experiment_run"] is False
    assert gate["validation"]["live_ollama_run"] is False
    for evidence_path in gate["evidence"]:
        assert (ROOT / evidence_path).exists(), evidence_path
