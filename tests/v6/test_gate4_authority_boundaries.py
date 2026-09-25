from __future__ import annotations

import ast
from dataclasses import fields
from pathlib import Path

from backend.automl.v6.feature_programs import (
    FeatureExecutionRequest,
    FeatureProgram,
)
from backend.automl.v6.feature_search import (
    FeatureEvaluationRequest,
    FeatureSearchAuthority,
)
from backend.automl.v6.gate4_types import ExecutionMode, Origin


ROOT = Path(__file__).resolve().parents[2]
V6 = ROOT / "backend" / "automl" / "v6"
GATE4_MODULES = (
    "agent_context.py",
    "agent_transport.py",
    "feature_programs.py",
    "feature_proposals.py",
    "feature_search.py",
    "gate4_engine.py",
    "gate4_manifest.py",
    "gate4_policies.py",
    "gate4_receipts.py",
    "gate4_types.py",
)


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_gate4_does_not_reuse_legacy_ollama_brain_or_autogluon() -> None:
    source = "\n".join((V6 / name).read_text(encoding="utf-8") for name in GATE4_MODULES)
    lowered = source.lower()

    assert "backend.llm" not in source
    assert "shared_ollama" not in source
    assert "backend.brain" not in source
    assert "autogluon" not in lowered
    assert "openrouter" not in lowered
    assert "zenmux" not in lowered


def test_execution_and_evaluation_contracts_are_agent_blind() -> None:
    forbidden = {
        "prompt",
        "model",
        "response_text",
        "raw_response",
        "agent_context",
        "target_values",
        "promotion_evidence",
        "terminal_evidence",
    }
    execution_fields = {field.name for field in fields(FeatureExecutionRequest)}
    evaluation_fields = {field.name for field in fields(FeatureEvaluationRequest)}

    assert execution_fields.isdisjoint(forbidden)
    assert evaluation_fields.isdisjoint(forbidden)
    assert "execution_evidence_digest" in evaluation_fields


def test_feature_program_has_no_executable_code_field_or_multi_output_field() -> None:
    names = {field.name for field in fields(FeatureProgram)}
    assert "source" not in names
    assert "source_code" not in names
    assert "python" not in names
    assert "output_node_id" in names
    assert "output_node_ids" not in names


def test_origin_and_execution_mode_are_orthogonal_closed_enums() -> None:
    assert {item.value for item in Origin} == {
        "DETERMINISTIC",
        "MODEL_AUTHORED",
    }
    assert {item.value for item in ExecutionMode} == {
        "LIVE",
        "CACHE",
        "REPLAY",
        "SCRIPTED",
    }


def test_feature_search_authority_exposes_no_core_or_protected_mutator() -> None:
    public = {
        name
        for name in dir(FeatureSearchAuthority)
        if not name.startswith("_")
    }
    assert public == {"consider", "state", "transitions"}
    assert not {
        "set_cpu_incumbent",
        "select_promotion",
        "lock_refit",
        "freeze_artifact",
        "consume_terminal",
    } & public


def test_gate4_modules_do_not_import_protected_evaluation_or_production_dispatch() -> None:
    imports = {
        imported
        for name in GATE4_MODULES
        for imported in imported_modules(V6 / name)
    }
    assert not any("protected_evaluation" in imported for imported in imports)
    assert not any("backend.api" in imported for imported in imports)
