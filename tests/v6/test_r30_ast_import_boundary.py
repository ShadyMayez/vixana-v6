"""R27/R28 boundary regressions adapted to the committed R29 source tree."""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import unittest


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools/recovery/ast_import_boundary.py"
SPEC = importlib.util.spec_from_file_location("r30_ast_boundary", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("R30 AST analyzer missing")
boundary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boundary)


class CommittedBoundaryTests(unittest.TestCase):
    def test_function_local_import_is_deferred_but_class_body_is_eager(self):
        known = {"backend.automl.v6", "backend.automl.v6.x",
                 "backend.automl.v6.y"}
        function = ast.parse("def later():\n    from . import y\n")
        class_body = ast.parse("class C:\n    from . import y\n")
        self.assertNotIn("backend.automl.v6.y",
                         boundary.dependencies("backend.automl.v6.x", function, known))
        self.assertIn("backend.automl.v6.y",
                      boundary.dependencies("backend.automl.v6.x", class_body, known))

    def test_import_time_calls_exclude_function_body_but_include_default(self):
        tree = ast.parse("def later(x=make_default()):\n    dangerous()\n")
        calls = boundary.evaluated_calls(tree)
        self.assertEqual([row["callee"] for row in calls], ["make_default"])

    def test_pinned_current_source_inventory_and_controller_boundary(self):
        result = boundary.analyze(REPO)
        self.assertEqual(result["module_count"], 205)
        self.assertEqual(len(result["source_sha256"]), 205)
        self.assertEqual(result["roots"]["bounded_improvement_controller"]
                         ["potential_eager_modules"], 11)
        self.assertIn("backend.automl.v6.trial_authority",
                      result["roots"]["bounded_improvement_controller"]
                      ["hazard_named_modules"])
        self.assertFalse(result["actual_import_performed"])

    def test_in_memory_ledger_static_guards(self):
        result = boundary.analyze(REPO)
        self.assertEqual(result["decision_ledger"],
                         {"default_sink_is_none": True,
                          "record_persistence_has_sink_guard": True})
        self.assertEqual(result["roots"]["decision_trace"]["hazard_named_modules"], [])

    def test_r28_metric_registry_and_controller_cancel_contracts(self):
        modules = boundary.committed_modules(REPO, "HEAD")
        metric_tree = ast.parse(modules["backend.automl.v6.metric_registry"][1])
        assignments = {target.id: node.value for node in metric_tree.body
                       if isinstance(node, ast.Assign) for target in node.targets
                       if isinstance(target, ast.Name)}
        directions = ast.literal_eval(assignments["DIRECTIONS"])
        allowed = assignments["ALLOWED_TASK_METRICS"]
        task_metrics = {ast.literal_eval(key): set(ast.literal_eval(value.args[0]))
                        for key, value in zip(allowed.keys, allowed.values)}
        self.assertEqual(set(task_metrics), {"BINARY", "MULTICLASS", "REGRESSION"})
        self.assertEqual(set.union(*task_metrics.values()), set(directions))
        scoring = ast.parse(modules["backend.automl.v6.metric_contract"][1])
        self.assertTrue(any(isinstance(node, ast.ImportFrom)
                            and node.module == "metric_registry" and node.level == 1
                            for node in scoring.body))

        controller = ast.parse(modules["backend.automl.v6.bounded_improvement_controller"][1])
        classes = {node.name: node for node in controller.body if isinstance(node, ast.ClassDef)}
        budget_methods = {node.name for node in classes["SearchBudget"].body
                          if isinstance(node, ast.FunctionDef)}
        self.assertIn("record_cancelled_after_launch", budget_methods)
        controller_methods = {node.name for node in
                              classes["VixanaBudgetedImprovementController"].body
                              if isinstance(node, ast.FunctionDef)}
        self.assertIn("transition_to", controller_methods)


if __name__ == "__main__":
    unittest.main()
