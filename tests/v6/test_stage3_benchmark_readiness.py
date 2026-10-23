from __future__ import annotations

import ast
from pathlib import Path
import unittest

from tools.release_engineering.stage3_benchmark_readiness import (
    ALLOWED_COMPARATORS,
    CURRENT_AUTHORIZED_PHYSICAL_FITS,
    BenchmarkContractError,
    BenchmarkExecutionRefused,
    DryRunBenchmarkPlan,
    DryRunComparisonSlot,
    FailureRecord,
    NormalizedBudget,
    build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
    benchmark_ladder,
    historical_fit_proposal_summary,
    proposed_b0_registry,
    reconcile_historical_fit_proposal,
)
from tools.release_engineering.stage3_proposal import MAX_TOTAL_FOLD_FITS


class Stage3BenchmarkReadinessTests(unittest.TestCase):
    def budget(self):
        return NormalizedBudget(240, 1024, 2, 20261019, 24)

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

    def test_b0_plan_rejects_substituted_task_identity(self):
        tasks = proposed_b0_registry()
        substituted = (
            tasks[0].__class__(
                "binary_classification", "OpenML", 999, "substitute", 1, 999,
                "class", "openml-task-999-official-cv", "roc_auc", "unreviewed",
            ),
            *tasks[1:],
        )
        with self.assertRaisesRegex(BenchmarkContractError, "exact B0 task registry"):
            DryRunBenchmarkPlan(
                substituted, ("VIXANA_CORE",), self.budget(),
                {task.family: task.metric for task in substituted},
            )

    def test_b0_plan_digest_is_stable_after_input_map_mutation(self):
        tasks = proposed_b0_registry()
        metrics = {task.family: task.metric for task in tasks}
        comparators = ["VIXANA_CORE"]
        plan = DryRunBenchmarkPlan(tasks, comparators, self.budget(), metrics)
        original_digest = plan.digest
        metrics["binary_classification"] = "arbitrary"
        comparators.append("VIXANA_SEMANTIC")
        self.assertEqual(plan.digest, original_digest)
        self.assertEqual(plan.comparators, ("VIXANA_CORE",))
        self.assertEqual(plan.metric_by_family["binary_classification"], "roc_auc")
        with self.assertRaises(TypeError):
            plan.metric_by_family["binary_classification"] = "arbitrary"

    def test_b0_comparison_matrix_covers_every_exact_pair_with_matched_budget(self):
        plan = build_safe_b0_dry_run(budget=self.budget())
        slots = build_safe_b0_comparison_matrix(plan)
        self.assertEqual(len(slots), len(plan.tasks) * len(plan.comparators))
        self.assertEqual(
            [(slot.task.task_id, slot.comparator) for slot in slots],
            [(task.task_id, comparator)
             for task in plan.tasks for comparator in plan.comparators],
        )
        self.assertEqual(len({slot.digest for slot in slots}), len(slots))
        for slot in slots:
            payload = slot.primitive()
            self.assertEqual(payload["plan_digest"], plan.digest)
            self.assertEqual(payload["task"]["metric"], slot.task.metric)
            self.assertEqual(payload["task"]["split_id"], slot.task.split_id)
            self.assertEqual(payload["budget"], plan.budget.__dict__)
            self.assertEqual(payload["task"]["admission_status"], "UNADMITTED")
            self.assertFalse(payload["download_allowed"])
            self.assertFalse(payload["fit_allowed"])
            self.assertFalse(payload["execute_allowed"])
        self.assertEqual(
            [slot.digest for slot in slots],
            [slot.digest for slot in build_safe_b0_comparison_matrix(plan)],
        )
        original_digest = slots[0].digest
        exported = slots[0].primitive()
        exported["budget"]["seed"] = -1
        self.assertEqual(slots[0].digest, original_digest)
        self.assertEqual(slots[0].budget.seed, plan.budget.seed)

    def test_b0_comparison_matrix_rejects_unbound_or_substituted_inputs(self):
        plan = build_safe_b0_dry_run(
            budget=self.budget(), comparators=("VIXANA_CORE", "VIXANA_SEMANTIC"),
        )
        self.assertEqual(len(build_safe_b0_comparison_matrix(plan)), 6)
        with self.assertRaises(BenchmarkContractError):
            build_safe_b0_comparison_matrix(object())
        with self.assertRaises(BenchmarkContractError):
            DryRunComparisonSlot(plan, plan.tasks[0], "UNAPPROVED")
        with self.assertRaises(BenchmarkContractError):
            DryRunComparisonSlot(object(), plan.tasks[0], "VIXANA_CORE")
        substituted = plan.tasks[0].__class__(
            "binary_classification", "OpenML", 999, "substitute", 1, 999,
            "class", "openml-task-999-official-cv", "roc_auc", "unreviewed",
        )
        with self.assertRaises(BenchmarkContractError):
            DryRunComparisonSlot(plan, substituted, "VIXANA_CORE")

    def test_historical_72_fit_proposal_and_budget_overflow_are_refused(self):
        summary = historical_fit_proposal_summary(candidates=8, folds=3, tasks=3)
        self.assertEqual(summary["primitive_fits_per_task"], 24)
        self.assertEqual(summary["campaign_primitive_fits"], 72)
        self.assertEqual(summary["currently_authorized_physical_fits"], 0)
        self.assertEqual(CURRENT_AUTHORIZED_PHYSICAL_FITS, 0)
        with self.assertRaisesRegex(BenchmarkExecutionRefused, "72 campaign fits"):
            reconcile_historical_fit_proposal(candidates=8, folds=3, tasks=3)
        with self.assertRaises(BenchmarkExecutionRefused):
            NormalizedBudget(240, 1024, 2, 1, 25)

    def test_b0_to_b3_ladder_is_metadata_only_and_pinned(self):
        ladder = benchmark_ladder()
        self.assertEqual([phase.phase_id for phase in ladder], ["B0", "B1", "B2", "B3"])
        self.assertEqual([phase.planned_task_count for phase in ladder], [3, 19, 50, 104])
        self.assertEqual(ladder[-1].openml_suite_ids, (271, 269))
        self.assertTrue(all(phase.admission_status == "UNADMITTED_PLANNING_ONLY"
                            for phase in ladder))

    def test_budget_constants_match_scientific_authority_statically(self):
        path = Path("backend/automl/v6/trial_authority.py")
        tree = ast.parse(path.read_text(encoding="utf-8"))
        values = {}
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(target, ast.Name) and target.id in {
                    "MAX_EXPERIMENT_FITS", "AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT",
                }:
                    if (isinstance(node.value, ast.Call)
                            and isinstance(node.value.func, ast.Name)
                            and node.value.func.id == "set"
                            and not node.value.args and not node.value.keywords):
                        values[target.id] = set()
                    else:
                        values[target.id] = ast.literal_eval(node.value)
        self.assertEqual(values["MAX_EXPERIMENT_FITS"], 24)
        self.assertEqual(values["AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT"], set())
        self.assertEqual(MAX_TOTAL_FOLD_FITS, 24)
        self.assertEqual(CURRENT_AUTHORIZED_PHYSICAL_FITS, 0)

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
