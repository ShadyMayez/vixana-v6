"""No-fit Core B0 execution bridge and scoped compatibility tests."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_core_adapter import CoreB0AdapterContract
from tools.release_engineering.stage3_b0_core_execution_bridge import CoreExecutionBridge, build_final_preflight
from tools.release_engineering.stage3_b0_core_runtime_compat import (
    compatibility_record, scoped_openml_numpy_compatibility,
)
from tools.release_engineering.stage3_b0_core_scopes import VerifiedCoreScope
from tools.release_engineering.stage3_b0_dependency_evidence import (
    DependencyEnvironmentBinding, VerifiedDependencyEnvironment,
)
from tools.release_engineering.stage3_b0_runtime_qualification import (
    build_credit_g_smoke_plan,
)
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError
from tools.release_engineering.stage3_official_split_evidence import pinned_official_splits

from tests.v6 import test_stage3_b0_prediction_custody as custody_fixture

ROOT = Path(__file__).resolve().parents[2]
WHEELS = ROOT / "artifacts/stage3_b0_dependency_closure/wheels"
CORE_SOURCE = ROOT / "docs/benchmark/stage3_b0_environments/core"


def test_reference_checks_selected_seed_without_creating_authority():
    bridge = SimpleNamespace(
        smoke_plan=build_credit_g_smoke_plan(), digest="a" * 64,
        adapter=SimpleNamespace(future_input_reference=lambda refs, task_spec: dict(refs)),
        task_spec=object(),
    )
    kwargs = {
        "input_reference": {"fixture": "no-fit"}, "dataset_status": "FORMALLY_ADMITTED",
        "gate6_authorization_status": "AUTHORIZED", "protected_host_status": "READY",
        "resource_policy": {"cpu_cores": 2, "memory_limit_mb": 4096,
                            "time_limit_seconds": 300, "parallelism": "serial",
                            "attempts_per_slot": 1, "automatic_retry": False},
    }
    for wrong_seed in (None, 43, True):
        with unittest.TestCase().assertRaises(BenchmarkContractError):
            CoreExecutionBridge.prepare_future_authorized_reference(bridge, root_seed=wrong_seed, **kwargs)
    result = CoreExecutionBridge.prepare_future_authorized_reference(bridge, root_seed=42, **kwargs)
    assert result["derived_slot_seed"] == 999734655
    assert result["physical_fit_authority"] == 0
    assert result["execution_status"] == "SOURCE_IMPLEMENTED_REFERENCE_ONLY_PROTECTED_RUNTIME_PENDING"


@unittest.skipUnless(WHEELS.is_dir(), "ignored wheel bytes unavailable")
class CoreExecutionBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        custody_fixture.PredictionCustodyTests.setUpClass()
        cls.fixture = custody_fixture.PredictionCustodyTests()
        slot, objective, config, dataset, split, _ = cls.fixture.bound()
        cls.slot, cls.objective, cls.config, cls.dataset, cls.split = slot, objective, config, dataset, split
        cls.environment = VerifiedDependencyEnvironment(
            json.loads((CORE_SOURCE / "manifest.json").read_text()),
            input_path=CORE_SOURCE / "requirements.in", pylock_path=CORE_SOURCE / "pylock.toml",
            wheel_dir=WHEELS, metadata_dir=WHEELS.parent / "metadata")
        cls.binding = DependencyEnvironmentBinding(cls.environment, config, objective,
                                                   cls.fixture.protocol, slot)
        scopes = []
        for name in ("core_no_fit", "core_execution"):
            source = CORE_SOURCE.parent / name
            scopes.append(VerifiedCoreScope(
                json.loads((source / "manifest.json").read_text()),
                input_path=source / "requirements.in", lock_path=source / "pylock.toml",
                wheel_dir=WHEELS, metadata_dir=WHEELS.parent / "metadata"))
        cls.adapter = CoreB0AdapterContract(
            cls.fixture.protocol, slot, objective, config, cls.environment, cls.binding,
            pinned_official_splits()[168757], *scopes, fold=0)
        cls.task_spec = cls.adapter.build_core_task_spec(class_labels=("good", "bad"))
        cls.bridge = CoreExecutionBridge(cls.adapter, cls.task_spec, build_credit_g_smoke_plan())
        # Rebuild a synthetic context bound to this adapter, then use its fixture artifacts.
        cls.context = cls.fixture.bound(core_adapter=cls.adapter)[5]
        cls.truth, cls.pred = cls.fixture.artifacts(
            cls.context, ["good", "bad", "good", "bad"],
            [[.1], [.9], [.2], [.8]], ["good", "bad"], "bad", "BINARY_SCORE")
        cls.receipt = cls.fixture.receipt(cls.slot, cls.dataset, cls.split)

    def future_input(self):
        return self.bridge.build_future_input(
            dataset_admission_digest="a" * 64,
            dataset_content_digest=build_credit_g_smoke_plan()["official_fold"]["source_content_sha256"],
            nested_split_digest="c" * 64, role_assignment_digest="d" * 64,
            workload_authorization_digest="e" * 64, resource_policy_digest="f" * 64,
            budget_approval_digest="1" * 64,
            class_order_digest=canonical_digest(["good", "bad"]))

    def test_bridge_rehearses_complete_no_fit_custody_path(self):
        result = self.bridge.rehearse_synthetic(
            context=self.context, slot=self.slot, dataset=self.dataset, split=self.split,
            prediction_payload=self.pred, truth_payload=self.truth,
            receipt_payload=self.receipt, reported_score=1.0)
        self.assertEqual(result["status"], "SYNTHETIC_NO_FIT_PATH_COMPLETE_RUNTIME_UNVERIFIED")
        self.assertFalse(result["worker_fit_called"])
        self.assertFalse(result["worker_launch"])
        self.assertFalse(result["production_run_pipeline_called"])
        self.assertEqual(result["physical_fit_authority"], 0)

    def test_future_reference_fails_closed_until_every_approval_exists(self):
        refs = self.future_input()
        for kwargs in (
            {"root_seed": None, "dataset_status": "FORMALLY_ADMITTED", "gate6_authorization_status": "AUTHORIZED", "protected_host_status": "READY"},
            {"root_seed": 42, "dataset_status": "PENDING", "gate6_authorization_status": "AUTHORIZED", "protected_host_status": "READY"},
            {"root_seed": 42, "dataset_status": "FORMALLY_ADMITTED", "gate6_authorization_status": "PENDING", "protected_host_status": "READY"},
            {"root_seed": 42, "dataset_status": "FORMALLY_ADMITTED", "gate6_authorization_status": "AUTHORIZED", "protected_host_status": "PENDING"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(BenchmarkContractError):
                self.bridge.prepare_future_authorized_reference(
                    input_reference=refs, resource_policy={
                        "cpu_cores": 2, "memory_limit_mb": 4096, "time_limit_seconds": 300,
                        "parallelism": "serial", "attempts_per_slot": 1, "automatic_retry": False,
                    }, **kwargs)
        with self.assertRaises(BenchmarkContractError):
            self.bridge.prepare_future_authorized_reference(
                input_reference=refs, root_seed=42, dataset_status="FORMALLY_ADMITTED",
                gate6_authorization_status="AUTHORIZED", protected_host_status="READY",
                resource_policy={"cpu_cores": 2})

    def test_future_reference_is_still_reference_only_when_ready(self):
        result = self.bridge.prepare_future_authorized_reference(
            input_reference=self.future_input(), root_seed=42,
            dataset_status="FORMALLY_ADMITTED", gate6_authorization_status="AUTHORIZED",
            protected_host_status="READY", resource_policy={
                "cpu_cores": 2, "memory_limit_mb": 4096, "time_limit_seconds": 300,
                "parallelism": "serial", "attempts_per_slot": 1, "automatic_retry": False,
            })
        self.assertEqual(result["execution_status"], "SOURCE_IMPLEMENTED_REFERENCE_ONLY_PROTECTED_RUNTIME_PENDING")
        self.assertEqual(result["physical_fit_authority"], 0)
        self.assertEqual(self.bridge.reference()["production_entrypoint"],
                         "backend.automl.v6.v6_mainline.V6MainlineOrchestrator.run_pipeline")

    def test_wrong_artifact_identity_and_class_order_are_rejected(self):
        bad = deepcopy(self.pred)
        bad["class_order"] = ["bad", "good"]
        bad["positive_class"] = "good"
        bad["artifact_digest"] = canonical_digest(bad["rows"])
        with self.assertRaises(BenchmarkContractError):
            self.bridge.rehearse_synthetic(
                context=self.context, slot=self.slot, dataset=self.dataset, split=self.split,
                prediction_payload=bad, truth_payload=self.truth,
                receipt_payload=self.receipt, reported_score=1.0)
        with self.assertRaises(BenchmarkContractError):
            self.bridge.failure_reference(outcome="SUCCESS", detail="no")

    def test_plan_source_fold_and_future_class_identity_fail_closed(self):
        for key, bad_value in (("task_id", 168758), ("dataset_id", 32),
                               ("positive_class", "good"), ("class_order", ["bad", "good"]),
                               ("fold", 1)):
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                plan = deepcopy(build_credit_g_smoke_plan())
                parent = plan["official_fold"] if key == "fold" else plan["task"]
                parent[key] = bad_value
                plan["digest"] = canonical_digest({k: v for k, v in plan.items() if k != "digest"})
                CoreExecutionBridge(self.adapter, self.task_spec, plan)
        with self.assertRaises(BenchmarkContractError):
            self.bridge.build_future_input(
                dataset_admission_digest="a" * 64, dataset_content_digest="b" * 64,
                nested_split_digest="c" * 64, role_assignment_digest="d" * 64,
                workload_authorization_digest="e" * 64, resource_policy_digest="f" * 64,
                budget_approval_digest="1" * 64,
                class_order_digest=canonical_digest(["good", "bad"]))
        bad = self.future_input()
        bad["class_order_digest"] = canonical_digest(["bad", "good"])
        with self.assertRaises(BenchmarkContractError):
            self.adapter.future_input_reference(bad, task_spec=self.task_spec)

    def test_failure_and_timeout_are_terminal_without_scores(self):
        for outcome in ("FAILURE", "TIMEOUT", "INCOMPLETE_EVIDENCE", "AUTHORIZATION_FAILURE"):
            with self.subTest(outcome=outcome):
                record = self.bridge.failure_reference(outcome=outcome, detail="synthetic terminal evidence")
                self.assertIsNone(record["score"])
                self.assertEqual(record["status"], "TERMINAL_FAILURE_NO_SCORE")

    def test_final_preflight_distinguishes_remaining_authorizations(self):
        compatibility = json.loads((ROOT / "docs/benchmark/stage3_b0_core_runtime_compatibility.json").read_text())
        record = build_final_preflight(bridge=self.bridge, compatibility_digest=compatibility["digest"])
        self.assertEqual(record["status"], "BLOCKED_FIRST_FIT_AUTHORIZATION")
        self.assertEqual(record["status_matrix"]["synthetic_contract_and_custody"],
                         "TECHNICALLY_COMPLETE_WITHIN_SCOPE")
        self.assertEqual(record["status_matrix"]["physical_fit_authority"], "PHYSICAL_FIT_AUTHORITY_ZERO")
        self.assertEqual(record["status_matrix"]["protected_host_preparation"],
                         "PHASE_A_RECORD_HISTORICAL_PHASE_B_APPROVED")
        self.assertEqual(record["status_matrix"]["protected_host_qualification"],
                         "DIRECT_GATE6_PROTECTED_PATH_UNQUALIFIED")
        self.assertEqual(record["protected_host_observed_blocker"]["status"],
                         "DIRECT_GATE6_HOST_PATH_UNQUALIFIED")
        self.assertEqual(record["protected_broker_activation_check_digest"],
                         json.loads((ROOT / "docs/benchmark/stage3_b0_protected_broker_activation_check.json").read_text())["digest"])
        self.assertEqual(record["protected_host_socket_qualification_digest"],
                         json.loads((ROOT / "docs/benchmark/stage3_b0_protected_host_socket_qualification.json").read_text())["digest"])
        self.assertEqual(record["protected_host_preparation_digest"],
                         json.loads((ROOT / "docs/benchmark/stage3_b0_protected_host_preparation.json").read_text())["digest"])
        self.assertIn("protected_host_qualification", record["remaining_blockers"])
        self.assertEqual(record["physical_fit_authority"], 0)
        with self.assertRaises(BenchmarkContractError):
            build_final_preflight(bridge=self.bridge, compatibility_digest="2" * 64)

    def test_committed_final_preflight_binds_bridge_and_compatibility(self):
        compatibility = json.loads((ROOT / "docs/benchmark/stage3_b0_core_runtime_compatibility.json").read_text())
        final = json.loads((ROOT / "docs/benchmark/stage3_b0_core_first_fit_final_preflight.json").read_text())
        self.assertEqual(compatibility["digest"], canonical_digest({k: v for k, v in compatibility.items() if k != "digest"}))
        self.assertEqual(final, build_final_preflight(bridge=self.bridge,
                                                     compatibility_digest=compatibility["digest"]))
        for field, hash_field in (("overlay_source", "overlay_source_sha256"),
                                  ("sandbox_log", "observed_log_sha256"),
                                  ("read_only_loader_log", "read_only_loader_log_sha256")):
            path = ROOT / compatibility[field]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), compatibility[hash_field])
        upstream = ROOT / "artifacts/stage3_b0_runtime_qualification_20261025c/core/site" / compatibility["pristine_upstream_source"]
        self.assertEqual(hashlib.sha256(upstream.read_bytes()).hexdigest(),
                         compatibility["pristine_upstream_source_sha256"])


class ProtectedBrokerActivationEvidenceTests(unittest.TestCase):
    def test_current_preflight_binds_refreshed_resource_qualification(self):
        final = json.loads((ROOT / "docs/benchmark/stage3_b0_core_first_fit_final_preflight.json").read_text())
        compatibility = json.loads((ROOT / "docs/benchmark/stage3_b0_core_runtime_compatibility.json").read_text())

        class BridgeProxy:
            smoke_plan = build_credit_g_smoke_plan()
            digest = final["bridge_digest"]

            def reference(self):
                return final["bridge_reference"]

        rebuilt = build_final_preflight(bridge=BridgeProxy(), compatibility_digest=compatibility["digest"])
        self.assertEqual(final, rebuilt)
        stale = json.loads(json.dumps(final["bridge_reference"]))
        stale["production_source_sha256"]["backend/automl/v6/gate6_worker.py"] = "0" * 64
        class StaleBridgeProxy(BridgeProxy):
            digest = canonical_digest(stale)
            def reference(self):
                return stale
        with self.assertRaisesRegex(BenchmarkContractError, "bridge source identity"):
            build_final_preflight(bridge=StaleBridgeProxy(), compatibility_digest=compatibility["digest"])
        resource = json.loads((ROOT / "docs/benchmark/stage3_b0_os_resource_qualification.json").read_text())
        self.assertEqual(resource["status"], "DISPOSABLE_NO_FIT_PASS")
        self.assertEqual(resource["source_sha256"]["backend/automl/v6/gate6_os_resources.py"],
                         hashlib.sha256((ROOT / "backend/automl/v6/gate6_os_resources.py").read_bytes()).hexdigest())
        self.assertEqual(final["status"], "BLOCKED_FIRST_FIT_AUTHORIZATION")
        self.assertEqual(final["status_matrix"]["protected_runtime"],
                         "STAGE2_SOCKET_PASS_DIRECT_GATE6_UNQUALIFIED")
        self.assertEqual(final["physical_fit_authority"], 0)
        observed = json.loads((ROOT / "docs/benchmark/stage3_b0_protected_broker_activation_check.json").read_text())
        self.assertIs(observed["observed_activation_enabled"], False)
        self.assertEqual(observed["installed_config_schema"], "vixana.stage2.native-fedora-deployment/1")
        self.assertEqual(observed["installed_config_sha256"],
                         "c97491ff2b8bbcc1d11d7d4fef13c324bc6ce28a6b30253062af981d7c9675ab")
        route = json.loads((ROOT / "docs/benchmark/stage3_b0_protected_path_decision.json").read_text())
        self.assertEqual(final["protected_path_decision_digest"], route["digest"])
        self.assertEqual(
            route["source_sha256"]["backend/automl/v6/gate6_os_resources.py"],
            hashlib.sha256((ROOT / "backend/automl/v6/gate6_os_resources.py").read_bytes()).hexdigest(),
        )
        self.assertFalse(route["one_field_activation_toggle_valid"])
        self.assertFalse(route["stage2_broker_launches_worker"])
        self.assertFalse(route["b0_source_calls_stage2_local_broker"])
        self.assertEqual(route["production_pids_max"], "NOT_SET_BY_CGROUP_V2_ATTEMPT")
        # Current no-fit preflight is bound to the refreshed source-pinned route.


class CoreCompatibilityTests(unittest.TestCase):
    def test_scoped_table_restores_numpy_state(self):
        sentinel = object()
        previous = getattr(np, "sctypes", sentinel)
        if previous is not sentinel:
            delattr(np, "sctypes")
        try:
            with scoped_openml_numpy_compatibility():
                self.assertTrue(hasattr(np, "sctypes"))
                self.assertEqual(set(np.sctypes), {"int", "uint", "float", "complex", "others"})
            self.assertFalse(hasattr(np, "sctypes"))
        finally:
            if previous is not sentinel:
                np.sctypes = previous

    def test_compatibility_record_is_no_fit_and_version_pinned(self):
        record = compatibility_record(observed_log_sha256="3" * 64)
        self.assertEqual(record["upstream_openml"], "0.13.1")
        self.assertEqual(record["numpy_target"], "2.3.5")
        self.assertFalse(record["fit_called"])
        self.assertEqual(record["physical_fit_authority"], 0)


if __name__ == "__main__":
    unittest.main()
