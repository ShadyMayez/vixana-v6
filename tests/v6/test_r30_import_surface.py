"""Inert syntax tests for the partial REC-1617 import-surface adaptation."""

from pathlib import Path

from tools.recovery.r30_import_surface import analyze, inspect_source


def test_syntactic_edges_include_deferred_imports_and_package_initializers() -> None:
    known = {"backend.automl.v6", "backend.automl.v6.a", "backend.automl.v6.b"}
    source = b"""\
from . import b
class Box:
    def later(self):
        import backend.automl.v6.a
        return importlib.import_module('backend.automl.v6.b')
"""
    row = inspect_source(source, "backend.automl.v6.a", False, known)
    assert row["all_syntactic_v6_edges"] == ["backend.automl.v6", "backend.automl.v6.b"]
    assert row["dynamic_import_calls"] == [
        {"line": 5, "callee": "importlib.import_module", "scope": "function"}
    ]


def test_definition_time_dynamic_calls_are_not_labeled_deferred() -> None:
    row = inspect_source(
        b"@importlib.import_module('decorator')\n"
        b"def later(value=importlib.import_module('default')):\n"
        b"    return importlib.import_module('body')\n",
        "backend.automl.v6.a", False, {"backend.automl.v6.a"},
    )
    assert [call["scope"] for call in row["dynamic_import_calls"]] == [
        "module", "module", "function"
    ]


def test_committed_inventory_is_observation_without_runtime_import() -> None:
    result = analyze(Path(__file__).resolve().parents[2])
    assert result["module_count"] > 30
    assert result["actual_v6_import"] is False
    assert result["historical_r17_classification_reused"] is False
    controller = result["modules"]["backend.automl.v6.bounded_improvement_controller"]
    assert len(controller["sha256"]) == 64
    assert "backend.automl.v6.trial_authority" in controller["all_syntactic_v6_edges"]
