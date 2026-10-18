"""R29 contract and entry-admission regressions on synthetic declarations only.

Run with only the eight safe V6 import modules visible; controller, coordinator,
worker, trial authority, ledger and scientific integrity are never imported.
"""

import ast
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

from backend.automl.v6.authorization import (
    AuthorizationRefused, ExecutionAuthorization, ExecutionGuard, WorkloadKind,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.metric_registry import (
    LEGACY_METRIC_VERSION, METRIC_VERSION, DIRECTIONS,
    TIE_POLICY_HISTORICAL_DESCENDING, TIE_POLICY_LEXICAL_ASCENDING,
    expected_tie_policy_for_metric_version,
)
from backend.automl.v6.policies import SplitPolicy, SplitStrategy
from backend.automl.v6.scientific_admission import validate_coordinator_admission


SOURCE = Path(os.environ.get(
    "R29_SOURCE_ROOT", str(Path(__file__).resolve().parents[2] / "backend/automl/v6")))
# Replayed from accepted-source R28 baseline and candidate under both Python modes.
EXPECTED = {
    "BINARY": {"metric": "88956416c4025ae8348e1d2bbceef05037d2c026bae0f46942c00855e62e7875",
               "task": "449089d2663f52215b84734f55091c53f01562b3e96011946d0c4215ef7aeffe"},
    "MULTICLASS": {"metric": "36e023e113935a76a7c61acd8b7909e2eda51b7cf0adb27409c4c862f95f0d12",
                   "task": "07bf01e160fb100e02cd56750e94da232576d84fae96ea1c53a5ebaf1a60ee7d"},
    "REGRESSION": {"metric": "a4ccfb0e2a7a555560fba3f4f22f048089dd899df97a5abc2442ec23ca7c7349",
                   "task": "2624903ef889077a534b8b8653ecd99e3aa51ffc38a9dfa70a48f24e7df21205"},
    "split_IID": "1301d1cfc37a925f517b50fbe2a7b5a50db824d9d1d4dd3ddad22c338a7d7669",
    "split_GROUP": "9a568d57787755f7efa93af331a033c0486e352595a854c090bd6a02e83307f0",
    "split_TEMPORAL": "ae72ba3849a77033796b30eaa26f8b1c5182a42e1b956bd22823f1a5d9d33e0d",
}


def request(**changes):
    fields = dict(task_type=TaskType.BINARY, metric_name="accuracy",
                  metric_direction=MetricDirection.MAXIMIZE, split_policy="IID",
                  groups=None, temporal_order=None, row_ids=("r1", "r2"),
                  dataset_records={"target": ("n", "p")}, target_column="target",
                  is_synthetic=True,
                  authority_token=None, source_hash="0" * 64,
                  split_digest=None, environment_digest=None)
    fields.update(changes)
    return SimpleNamespace(**fields)


def config(**changes):
    fields = dict(trial_execution_token=None, enable_worker_bridge=False,
                  allow_real_fitting=False, execution_capability=None,
                  authority_adapter=None, trial_execution_tokens=None)
    fields.update(changes)
    return SimpleNamespace(**fields)


class ScientificAdmissionTests(unittest.TestCase):
    def test_r28_split_input_regressions_reconciled_with_r29(self):
        """Keep R28's valid negative cases without its retired AUTO/worker grants."""
        for kwargs in (
            {"strategy": "NOT_A_STRATEGY"},
            {"strategy": SplitStrategy.IID, "group_column": "g"},
            {"strategy": SplitStrategy.GROUP, "group_column": "g", "time_column": "t"},
            {"strategy": SplitStrategy.TEMPORAL, "time_column": "t", "group_column": "g"},
            {"strategy": SplitStrategy.GROUP, "group_column": 4},
            {"search_fraction": 0.5}, {"search_fraction": float("nan")},
            {"search_fraction": True}, {"seed": "1"}, {"embargo_rows": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SplitPolicy(**kwargs)

    def test_valid_contract_identities_preserved(self):
        cases = ((TaskType.BINARY, "accuracy", MetricDirection.MAXIMIZE, ("n", "p")),
                 (TaskType.MULTICLASS, "log_loss", MetricDirection.MINIMIZE, ("a", "b", "c")),
                 (TaskType.REGRESSION, "rmse", MetricDirection.MINIMIZE, ()))
        for task_type, metric_name, direction, labels in cases:
            with self.subTest(task=task_type.value):
                metric = MetricSpec(metric_name, direction, "objective", "Reporting")
                task = TaskSpec("synthetic_task", task_type, "synthetic_target", metric, labels)
                self.assertEqual(metric.digest, EXPECTED[task_type.value]["metric"])
                self.assertEqual(task.digest, EXPECTED[task_type.value]["task"])
                self.assertEqual(task.digest, canonical_digest(task))

    def test_valid_split_identities_preserved(self):
        cases = (("split_IID", SplitPolicy()),
                 ("split_GROUP", SplitPolicy(strategy=SplitStrategy.GROUP,
                                             group_column="g")),
                 ("split_TEMPORAL", SplitPolicy(strategy=SplitStrategy.TEMPORAL,
                                                time_column="t")))
        for name, policy in cases:
            self.assertEqual(policy.digest, EXPECTED[name])

    def test_task_metric_direction_and_type_rejection(self):
        for name, direction in (("rmse", MetricDirection.MINIMIZE),
                                ("mae", MetricDirection.MINIMIZE)):
            with self.assertRaisesRegex(ValueError, "Metric/task mismatch"):
                TaskSpec("bad", TaskType.BINARY, "target",
                         MetricSpec(name, direction, "objective", "Metric"), ("n", "p"))
        for bad in ("MAXIMIZE", object()):
            with self.assertRaises(ValueError):
                MetricSpec("accuracy", bad, "objective", "Accuracy")
        with self.assertRaisesRegex(ValueError, "direction mismatch"):
            MetricSpec("accuracy", MetricDirection.MINIMIZE, "objective", "Accuracy")
        with self.assertRaises(ValueError):
            TaskSpec("bad", "BINARY", "target",
                     MetricSpec("accuracy", MetricDirection.MAXIMIZE, "o", "A"), ("n", "p"))
        # A generic, direction-aware selection can still represent a custom
        # metric, but the scientific TaskSpec boundary refuses to execute it.
        custom = MetricSpec("custom", MetricDirection.MAXIMIZE, "custom", "Custom")
        self.assertEqual(custom.metric_id, "custom")
        with self.assertRaisesRegex(ValueError, "Unsupported metric"):
            TaskSpec("bad", TaskType.BINARY, "target", custom, ("n", "p"))

    def test_split_aliases_and_typed_policy(self):
        self.assertEqual(validate_coordinator_admission(request(), config()), "IID")
        for alias in ("GROUPED", "GroupKFold"):
            self.assertEqual(validate_coordinator_admission(request(
                split_policy=alias, groups=("a", "b"),
                dataset_records={"target": ("n", "p"), "g": ("a", "b")}), config()), "GROUPED")
        for alias in ("TEMPORAL", "TimeSeriesSplit"):
            self.assertEqual(validate_coordinator_admission(request(
                split_policy=alias, temporal_order=(1, 2),
                dataset_records={"target": ("n", "p"), "t": (1, 2)}), config()), "TEMPORAL")
        grouped = SplitPolicy(strategy=SplitStrategy.GROUP, group_column="g")
        temporal = SplitPolicy(strategy=SplitStrategy.TEMPORAL, time_column="t")
        self.assertEqual(validate_coordinator_admission(request(
            split_policy=grouped, groups=("a", "b"),
            dataset_records={"g": ("a", "b")}), config()), "GROUPED")
        self.assertEqual(validate_coordinator_admission(request(
            split_policy=temporal, temporal_order=(1, 2),
            dataset_records={"t": (1, 2)}), config()), "TEMPORAL")

    def test_auto_grouped_temporal_and_bad_metadata_rejected(self):
        grouped = SplitPolicy(strategy=SplitStrategy.GROUP, group_column="g")
        temporal = SplitPolicy(strategy=SplitStrategy.TEMPORAL, time_column="t")
        bad_requests = (
            request(split_policy="AUTO"),
            request(split_policy="GROUPED_TEMPORAL", groups=("a", "b"), temporal_order=(1, 2)),
            request(split_policy="GROUPED"), request(split_policy="TEMPORAL"),
            request(split_policy="GroupKFold", groups=("a", "b")),
            request(split_policy="TimeSeriesSplit", temporal_order=(1, 2)),
            request(split_policy="IID", groups=("a", "b")),
            request(split_policy=grouped, groups=("a", "b")),
            request(split_policy=grouped, groups=("a",)),
            request(split_policy=grouped, groups=("a", "b"), dataset_records={"g": ("a", "x")}),
            request(split_policy=temporal, temporal_order=(1, 2)),
            request(split_policy=temporal, temporal_order=(1,)),
            request(split_policy=temporal, temporal_order=(1, 2), dataset_records={"t": (1, 3)}),
            request(split_policy="GroupKFold", groups=("a", None)),
            request(split_policy="TimeSeriesSplit", temporal_order=(1, None)),
        )
        for bad in bad_requests:
            with self.subTest(split=bad.split_policy, groups=bad.groups,
                              temporal=bad.temporal_order), self.assertRaises(ValueError):
                validate_coordinator_admission(bad, config())
        for kwargs in ({"strategy": "IID"},
                       {"strategy": SplitStrategy.GROUPED_TEMPORAL, "group_column": "g", "time_column": "t"},
                       {"strategy": SplitStrategy.GROUP}, {"strategy": SplitStrategy.TEMPORAL}):
            with self.assertRaises(ValueError):
                SplitPolicy(**kwargs)

    def test_authority_presence_and_self_digest_never_grant_execution(self):
        cap_fields = dict(capability_id="synthetic", scope="WORKER_FIT_BRIDGE_SYNTHETIC_ONLY",
                          source_hash="0" * 64, split_digest="1" * 64,
                          candidate_digest="2" * 64, environment_digest="3" * 64,
                          max_memory_bytes=1024, timeout_seconds=1.0, expires_at=4102444800.0)
        fake_cap = SimpleNamespace(**cap_fields, signature=canonical_digest(cap_fields))
        for cfg in (
            config(enable_worker_bridge=True),
            config(enable_worker_bridge=True, authority_adapter=object(),
                   trial_execution_tokens={("2" * 64, 0): object()}, execution_capability=fake_cap),
            config(allow_real_fitting=True, authority_adapter=object(),
                   trial_execution_tokens={"synthetic": object()}, execution_capability=fake_cap),
            config(enable_worker_bridge=True, authority_adapter=object(),
                   trial_execution_tokens={"wrong_candidate": object()}),
        ):
            with self.subTest(config=cfg), self.assertRaisesRegex(ValueError, "worker"):
                validate_coordinator_admission(request(), cfg)

    def test_invalid_before_protected_effects(self):
        for bad in (request(task_type=TaskType.BINARY, metric_name="rmse",
                            metric_direction=MetricDirection.MINIMIZE),
                    request(metric_direction=MetricDirection.MINIMIZE),
                    request(task_type="BINARY"), request(is_synthetic=False),
                    request(authority_token="fake")):
            with self.assertRaises(ValueError):
                validate_coordinator_admission(bad, config())
        with self.assertRaises(ValueError):
            validate_coordinator_admission(request(), config(trial_execution_token=object()))
        for material in (config(authority_adapter=object()),
                         config(trial_execution_tokens={"candidate": object()}),
                         config(execution_capability=object()),
                         config(token_issuer=lambda *_: object())):
            with self.assertRaisesRegex(ValueError, "worker credentials"):
                validate_coordinator_admission(request(), material)

    def test_implementation_only_rejects_real_fit_and_scope_mismatch(self):
        task = TaskSpec("synthetic", TaskType.BINARY, "target",
                        MetricSpec("accuracy", MetricDirection.MAXIMIZE, "o", "Accuracy"), ("n", "p"))
        auth = ExecutionAuthorization.implementation_only(
            authorization_id="auth_v6_r29_synthetic", declared_run_id="r29_run", scope_digest=task.digest)
        guard = ExecutionGuard()
        self.assertTrue(guard.require(WorkloadKind.SCRIPTED_TEST, auth,
                                      run_id="r29_run", scope_digest=task.digest).allowed)
        for kind, run, scope in ((WorkloadKind.REAL_FIT, "r29_run", task.digest),
                                 (WorkloadKind.SCRIPTED_TEST, "wrong", task.digest),
                                 (WorkloadKind.SCRIPTED_TEST, "r29_run", "0" * 64)):
            with self.assertRaises(AuthorizationRefused):
                guard.require(kind, auth, run_id=run, scope_digest=scope)

    def test_static_coordinator_order_and_disabled_worker(self):
        coordinator = (SOURCE / "deterministic_coordinator.py").read_text()
        module = ast.parse(coordinator)
        cls = next(node for node in module.body if isinstance(node, ast.ClassDef)
                   and node.name == "DeterministicAutoMLCoordinator")
        run = next(node for node in cls.body if isinstance(node, ast.FunctionDef)
                   and node.name == "run")
        self.assertIsInstance(run.body[1], ast.Assign)  # body[0] is docstring
        self.assertEqual(ast.unparse(run.body[1].value),
                         "validate_coordinator_admission(request, self.config)")
        self.assertNotIn("GLOBAL_TRIAL_AUTHORITY", coordinator)
        self.assertIn("auth_to_consume.validate_and_consume", coordinator)
        admission = (SOURCE / "scientific_admission.py").read_text()
        self.assertIn("worker execution lacks authenticated pre-effect admission", admission)
        self.assertNotIn('"AUTO": "IID"', admission)
        folds = (SOURCE / "preprocessing_search.py").read_text()
        self.assertIn('elif split_policy == "IID":', folds)
        self.assertIn('raise ValueError(f"Unsupported split policy: {split_policy}")', folds)

    def test_static_lazy_legacy_authority_and_metric_exports(self):
        authority = (SOURCE / "trial_authority.py").read_text()
        module = ast.parse(authority)
        top_calls = [node for node in module.body if isinstance(node, ast.Assign)
                     and isinstance(node.value, ast.Call)
                     and isinstance(node.value.func, ast.Name)
                     and node.value.func.id == "SyntheticTrialAuthority"]
        self.assertEqual(top_calls, [])
        self.assertIn("GLOBAL_TRIAL_AUTHORITY = _LazyLegacyTrialAuthority()", authority)
        self.assertEqual(DIRECTIONS["rmse"], "MINIMIZE")
        self.assertEqual(expected_tie_policy_for_metric_version(METRIC_VERSION),
                         TIE_POLICY_LEXICAL_ASCENDING)
        self.assertEqual(expected_tie_policy_for_metric_version(LEGACY_METRIC_VERSION),
                         TIE_POLICY_HISTORICAL_DESCENDING)
        metric_contract = (SOURCE / "metric_contract.py").read_text()
        self.assertIn("from .metric_registry import", metric_contract)

    def test_import_allowlist(self):
        if os.environ.get("R29_ISOLATED") != "1":
            self.skipTest("module allowlist is asserted in the isolated R29 runner")
        imported = {name for name in sys.modules if name == "backend.automl.v6"
                    or name.startswith("backend.automl.v6.")}
        self.assertEqual(imported, {"backend.automl.v6", "backend.automl.v6.canonical",
                                    "backend.automl.v6.lineage", "backend.automl.v6.contracts",
                                    "backend.automl.v6.policies", "backend.automl.v6.authorization",
                                    "backend.automl.v6.metric_registry",
                                    "backend.automl.v6.scientific_admission"})


if __name__ == "__main__":
    unittest.main()
