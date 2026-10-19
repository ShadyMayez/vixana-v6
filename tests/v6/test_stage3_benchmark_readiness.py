from __future__ import annotations

import ast
from pathlib import Path
import unittest

from tools.release_engineering.stage3_benchmark_readiness import (
    ALLOWED_COMPARATORS,
    BenchmarkContractError,
    BenchmarkExecutionRefused,
    DryRunBenchmarkPlan,
    FailureRecord,
    NormalizedBudget,
    build_safe_b0_dry_run,
    proposed_b0_registry,
    reconcile_historical_fit_proposal,
)


class Stage3BenchmarkReadinessTests(unittest.TestCase):
    def budget(self):
        return NormalizedBudget(240, 1024, 2, 20261019, 48)

    def test_three_task_registry_is_exact_and_unadmitted(self):
        tasks = proposed_b0_registry()
        self.assertEqual([task.family for task in tasks], [
            "binary_classification", "multiclass_classification", "regression",
        ])
        self.assertEqual([(t.dataset_id, t.dataset_version, t.task_id, t.target) for t in tasks], [
            (31, 1, 168757, "class"),
            (1596, 4, 7593, "class"),
            (43939, 1, 362423, "median_house_value"),
        ])
        self.assertTrue(all(t.admission_status == "UNADMITTED" for t in tasks))
        self.assertTrue(all(t.content_sha256 is None for t in tasks))

    def test_dry_run_is_deterministic_and_non_executing(self):
        first = build_safe_b0_dry_run(budget=self.budget())
        second = build_safe_b0_dry_run(budget=self.budget())
        self.assertEqual(first.digest, second.digest)
        self.assertEqual(first.comparators, ALLOWED_COMPARATORS)
        self.assertFalse(first.download_allowed or first.fit_allowed or first.execute_allowed)
        with self.assertRaises(BenchmarkExecutionRefused):
            DryRunBenchmarkPlan(
                first.tasks, first.comparators, first.budget,
                first.metric_by_family, fit_allowed=True,
            )

    def test_historical_72_fit_proposal_and_budget_overflow_are_refused(self):
        with self.assertRaisesRegex(BenchmarkExecutionRefused, "requires 72"):
            reconcile_historical_fit_proposal(candidates=8, folds=3, tasks=3)
        with self.assertRaises(BenchmarkExecutionRefused):
            NormalizedBudget(240, 1024, 2, 1, 49)

    def test_comparator_and_failure_contracts_fail_closed(self):
        plan = build_safe_b0_dry_run(budget=self.budget())
        with self.assertRaises(BenchmarkContractError):
            DryRunBenchmarkPlan(
                plan.tasks, ("VIXANA_CORE", "UNKNOWN"), plan.budget,
                plan.metric_by_family,
            )
        record = FailureRecord(168757, "AUTOGLUON", "TIMEOUT", "bounded timeout")
        self.assertEqual(record.primitive()["schema"], "vixana.stage3.benchmark-failure/1")
        with self.assertRaises(BenchmarkContractError):
            FailureRecord(168757, "AUTOGLUON", "SUCCESS", "not a failure")

    def test_module_has_no_network_process_or_model_runtime_imports(self):
        path = Path("tools/release_engineering/stage3_benchmark_readiness.py")
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(imported.isdisjoint({
            "backend", "subprocess", "socket", "requests", "urllib",
            "openml", "sklearn", "autogluon", "flaml", "h2o", "gama",
        }))


if __name__ == "__main__":
    unittest.main()
