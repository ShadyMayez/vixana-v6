"""REC-2347 numerical assertions against unchanged accepted R29 metric source.

This does not exercise coordinator adapters, exception translation or legacy
runtime replay. Only synthetic arrays and the pure current scoring API run.
"""
import unittest
from backend.automl.v6.metric_contract import (
    METRIC_VERSION, validate_metric_input, primary_score, independent_score,
)
from backend.automl.v6.metric_registry import validate_task_metric


def _score(task, metric, direction, targets, predictions, classes=None, *, metric_version=METRIC_VERSION):
    validate_task_metric(task, metric, direction)
    data = validate_metric_input(task, metric, targets, predictions, classes, metric_version=metric_version)
    primary = primary_score(data)
    independent = independent_score(data)
    unittest.TestCase().assertAlmostEqual(primary, independent, places=7)
    return independent


class RecoveredMetricRegressionTests(unittest.TestCase):

    def test_A01_constant_binary_accuracy(self):
        """A01: Always-zero classifier on [0, 1, 0, 1] evaluates to valid accuracy 0.5."""
        score = _score('BINARY', 'accuracy', 'MAXIMIZE', [0, 1, 0, 1], [0, 0, 0, 0], ['0', '1'])
        self.assertEqual(score, 0.5)

    def test_A01_constant_binary_balanced_accuracy(self):
        """A01: Always-zero classifier on [0, 1, 0, 1] evaluates to valid balanced accuracy 0.5."""
        score = _score('BINARY', 'balanced_accuracy', 'MAXIMIZE', [0, 1, 0, 1], [0, 0, 0, 0], ['0', '1'])
        self.assertEqual(score, 0.5)

    def test_A01_constant_regression_rmse(self):
        """A01: Constant mean prediction [1, 1] on [0, 2] evaluates to valid RMSE 1.0."""
        score = _score('REGRESSION', 'rmse', 'MINIMIZE', [0.0, 2.0], [1.0, 1.0])
        self.assertEqual(score, 1.0)

    def test_A01_constant_regression_mae(self):
        """A01: Constant mean prediction [1, 1] on [0, 2] evaluates to valid MAE 1.0."""
        score = _score('REGRESSION', 'mae', 'MINIMIZE', [0.0, 2.0], [1.0, 1.0])
        self.assertEqual(score, 1.0)

    def test_A01_constant_multiclass_accuracy(self):
        """A01: Always-class-0 on [0, 1, 2] evaluates to valid accuracy 1/3."""
        score = _score('MULTICLASS', 'accuracy', 'MAXIMIZE', ['0', '1', '2'], ['0', '0', '0'], ['0', '1', '2'])
        self.assertAlmostEqual(score, 1.0 / 3.0)

    def test_A01_constant_multiclass_balanced_accuracy(self):
        """A01: Always-class-0 on [0, 1, 2] evaluates to valid balanced accuracy 1/3."""
        score = _score('MULTICLASS', 'balanced_accuracy', 'MAXIMIZE', ['0', '1', '2'], ['0', '0', '0'], ['0', '1', '2'])
        self.assertAlmostEqual(score, 1.0 / 3.0)

    def test_A02_r2_scale_invariance_across_orders_of_magnitude(self):
        """A02: R2 is scale-invariant across large, small, micro, and astronomical scales."""
        scales = [1.0, 0.001, 1e-06, 1e-12, 1000000.0, 1000000000000.0]
        expected_r2 = 0.5
        for s in scales:
            y = [0.0 * s, 2.0 * s]
            p = [0.0 * s, 3.0 * s]
            score = _score('REGRESSION', 'r2', 'MAXIMIZE', y, p)
            self.assertAlmostEqual(score, expected_r2, places=6, msg=f'Failed scale invariance at scale {s}')

    def test_A02_r2_constant_target_identical_predictions(self):
        """A02: Constant targets with identical predictions return 1.0."""
        score = _score('REGRESSION', 'r2', 'MAXIMIZE', [5.0, 5.0, 5.0], [5.0, 5.0, 5.0])
        self.assertEqual(score, 1.0)

    def test_A02_r2_constant_target_divergent_predictions(self):
        """A02: Constant targets with divergent predictions return 0.0."""
        score = _score('REGRESSION', 'r2', 'MAXIMIZE', [5.0, 5.0, 5.0], [5.0, 6.0, 5.0])
        self.assertEqual(score, 0.0)

    def test_A03_invalid_probability_range_rejected(self):
        """A03: Probabilities outside [0.0, 1.0] are strictly rejected."""
        with self.assertRaises(ValueError):
            _score('BINARY', 'log_loss', 'MINIMIZE', [0, 1], [-0.1, 1.1], ['0', '1'])

    def test_A03_multiclass_probabilities_not_summing_to_one_rejected(self):
        """A03: Multiclass probability rows not summing to 1.0 are rejected."""
        with self.assertRaises(ValueError):
            _score('MULTICLASS', 'log_loss', 'MINIMIZE', ['0', '1'], [[0.4, 0.4], [0.3, 0.3]], ['0', '1'])

    def test_A03_nonfinite_probability_rejected(self):
        """A03: Non-finite probabilities (NaN, Inf) are strictly rejected."""
        with self.assertRaises(ValueError):
            _score('BINARY', 'log_loss', 'MINIMIZE', [0, 1], [float('nan'), 0.5], ['0', '1'])

    def test_A03_one_class_auc_refused(self):
        """A03: Binary ROC AUC evaluated on single-class population is refused as undefined."""
        with self.assertRaises(ValueError) as ctx:
            _score('BINARY', 'roc_auc', 'MAXIMIZE', [0, 0], [0.1, 0.2], ['0', '1'])
        self.assertIn('undefined', str(ctx.exception).lower())

    def test_unknown_metric_version_rejected(self):
        """Unknown or unratified metric version raises ScientificIntegrityError."""
        with self.assertRaises(ValueError):
            _score('BINARY', 'accuracy', 'MAXIMIZE', [0, 1], [0, 1], ['0', '1'], metric_version='vixana.v6.metric/99.0')

    def test_metric_direction_mismatch_rejected(self):
        """Mismatched metric direction (e.g. RMSE with MAXIMIZE) is strictly rejected."""
        with self.assertRaises(ValueError):
            _score('REGRESSION', 'rmse', 'MAXIMIZE', [0.0, 1.0], [0.0, 2.0])

    def test_primary_and_independent_arithmetic_parity(self):
        """Primary NumPy scorer and independent pure-Python scorer agree on all 7 metrics."""
        y_b = [0, 1, 1, 0, 1, 0]
        p_b = [0, 1, 0, 0, 1, 1]
        data = validate_metric_input('BINARY', 'accuracy', y_b, p_b, ['0', '1'])
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)
        data = validate_metric_input('BINARY', 'balanced_accuracy', y_b, p_b, ['0', '1'])
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)
        proba_b = [0.1, 0.9, 0.7, 0.2, 0.8, 0.4]
        data = validate_metric_input('BINARY', 'roc_auc', y_b, proba_b, ['0', '1'])
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)
        data = validate_metric_input('BINARY', 'log_loss', y_b, proba_b, ['0', '1'])
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)
        y_r = [1.2, 3.4, 5.6, 7.8]
        p_r = [1.1, 3.5, 5.2, 8.0]
        data = validate_metric_input('REGRESSION', 'mae', y_r, p_r)
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)
        data = validate_metric_input('REGRESSION', 'rmse', y_r, p_r)
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)
        data = validate_metric_input('REGRESSION', 'r2', y_r, p_r)
        self.assertAlmostEqual(primary_score(data), independent_score(data), places=7)

    def test_auc_ties_row_permutation_invariance(self):
        """ROC AUC calculation is invariant to row permutation under score ties."""
        y = [0, 1, 0, 1]
        p = [0.2, 0.2, 0.8, 0.8]
        score_fwd = _score('BINARY', 'roc_auc', 'MAXIMIZE', y, p, ['0', '1'])
        score_rev = _score('BINARY', 'roc_auc', 'MAXIMIZE', y[::-1], p[::-1], ['0', '1'])
        self.assertEqual(score_fwd, 0.5)
        self.assertEqual(score_fwd, score_rev)


class MetricImportBoundaryTests(unittest.TestCase):
    def test_fresh_process_refuses_every_other_v6_module(self):
        import subprocess
        import sys
        from pathlib import Path
        code = '''
import importlib.abc, sys
allowed = {"backend.automl.v6", *["backend.automl.v6."+x for x in
    ("authorization", "canonical", "contracts", "lineage", "metric_registry", "policies", "metric_contract")]}
class Boundary(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith("backend.automl.v6") and fullname not in allowed:
            raise RuntimeError("unqualified import: " + fullname)
sys.meta_path.insert(0, Boundary())
from backend.automl.v6.metric_contract import validate_metric_input, primary_score, independent_score
x = validate_metric_input("BINARY", "accuracy", [0,1], [0,0], ["0","1"])
if primary_score(x) != 0.5 or independent_score(x) != 0.5:
    raise RuntimeError("synthetic score differs")
observed = {x for x in sys.modules if x.startswith("backend.automl.v6")}
if observed != allowed:
    raise RuntimeError("import inventory differs: " + repr(observed))
print("eight allowed modules; no controller/authority/worker")
'''
        command = [sys.executable] + (['-O'] if sys.flags.optimize else []) + ['-c', code]
        result = subprocess.run(command, cwd=Path(__file__).resolve().parents[2], text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('eight allowed modules', result.stdout)
