"""Safe Fedora-native Stage 2 engineering tests; no protected execution."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tools.release_engineering.stage2_broker_plan import fixed_systemd_command
from tools.release_engineering.stage2_native_fedora import (
    NATIVE_CONFIG_TEMPLATE,
    NATIVE_INSTALL_DECISION,
    NATIVE_DEPENDENCY_LOCK,
    NATIVE_RESOURCE_SCHEMA,
    NATIVE_SELINUX_FC,
    NATIVE_SELINUX_TE,
    NativeDeploymentConfig,
    NativeResourcePolicy,
    collect_native_host_observation,
    complete_disposable_config,
    evaluate_native_resource_observation,
    native_install_authorization_packet,
    native_owner_input_config,
    offline_validate_native,
    render_native_service,
    render_native_slice,
    render_native_socket,
    render_native_tmpfiles,
    validate_native_host_observation,
    validate_selinux_policy_artifacts,
    verify_checked_in_native_artifacts,
)


REPO = Path(__file__).resolve().parents[2]


class NativeFedoraConfigurationTests(unittest.TestCase):
    def test_canonical_native_template_is_inactive_and_roundtrips(self):
        config = native_owner_input_config()
        raw = (REPO / NATIVE_CONFIG_TEMPLATE).read_bytes()
        self.assertEqual(raw, config.to_bytes())
        self.assertEqual(NativeDeploymentConfig.from_bytes(raw), config)
        result = offline_validate_native(config)
        self.assertEqual(result["status"], "VALIDATED_INCOMPLETE_OWNER_INPUT_REQUIRED")
        self.assertFalse(result["ready_for_privileged_installation"])
        self.assertFalse(result["ready_for_activation"])
        self.assertFalse(result["service_started"])
        self.assertFalse(result["worker_launched"])
        self.assertEqual(result["physical_fit_authority"], 0)
        self.assertEqual(config.target_os_id, "fedora")
        self.assertEqual(config.target_os_version_id, "44")
        self.assertEqual(config.target_deployment_kind, "native-host")

    def test_unknown_noncanonical_and_vm_substitution_are_refused(self):
        config = native_owner_input_config()
        value = json.loads(config.to_bytes())
        value["unexpected"] = True
        with self.assertRaises(PermissionError):
            NativeDeploymentConfig.from_bytes(
                json.dumps(value, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        with self.assertRaises(PermissionError):
            NativeDeploymentConfig.from_bytes(config.to_bytes().replace(b'"schema"', b'"schema" '))
        with self.assertRaises(PermissionError):
            replace(config, target_os_id="ubuntu").validate_structure()
        with self.assertRaises(PermissionError):
            replace(config, activation_enabled=True).validate_structure()

    def test_inactive_units_are_hardened_and_unstartable(self):
        config = native_owner_input_config()
        service = render_native_service(config)
        socket = render_native_socket(config)
        worker_slice = render_native_slice(NativeResourcePolicy())
        tmpfiles = render_native_tmpfiles(config)
        for unit in (service, socket):
            self.assertIn(b"RefuseManualStart=yes", unit)
            self.assertNotIn(b"[Install]", unit)
        for directive in (
                b"User=root", b"CapabilityBoundingSet=", b"AmbientCapabilities=",
                b"NoNewPrivileges=yes", b"PrivateNetwork=yes",
                b"ProtectSystem=strict", b"ProtectControlGroups=yes",
                b"RestrictAddressFamilies=AF_UNIX", b"IPAddressDeny=any",
                b"SELinuxContext=system_u:system_r:vixana_stage2_broker_t:s0"):
            self.assertIn(directive, service)
        self.assertNotIn(b"--activate", service)
        self.assertIn(b"SocketMode=0660", socket)
        self.assertIn(b"SocketGroup=vixana-stage2-read", socket)
        self.assertIn(b"RefuseManualStart=yes", worker_slice)
        self.assertIn(b"MemoryMax=1073741824", worker_slice)
        self.assertIn(b"MemorySwapMax=0", worker_slice)
        self.assertIn(b"CPUQuota=100%", worker_slice)
        self.assertIn(b"TasksMax=16", worker_slice)
        self.assertNotIn(b"[Install]", worker_slice)
        self.assertIn(b"d /var/lib/vixana-stage2 0700 root root -", tmpfiles)
        self.assertNotIn(b"broker.jsonl", tmpfiles)
        self.assertNotIn(b"broker.commit.json", tmpfiles)
        checked = verify_checked_in_native_artifacts(REPO, config)
        self.assertEqual(checked["status"], "PASS")
        self.assertFalse(checked["installed"])
        self.assertFalse(checked["service_started"])

    def test_native_config_reuses_frozen_broker_and_worker_scope_contracts(self):
        config = complete_disposable_config(native_owner_input_config())
        policy = config.policy()
        command = fixed_systemd_command(
            policy, run_id="a" * 32, fold_idx=0)
        joined = "\n".join(command)
        self.assertIn("--system", command)
        self.assertIn("--property=MemoryMax=805306368", command)
        self.assertIn("--property=MemorySwapMax=0", command)
        self.assertIn("--property=TasksMax=16", command)
        self.assertIn("--property=CPUQuota=100%", command)
        self.assertIn("--property=KillMode=control-group", command)
        self.assertIn("--property=PrivateNetwork=yes", command)
        self.assertIn("vixana_stage2_worker_t", joined)
        self.assertFalse(policy.enabled)

    def test_units_pass_host_systemd_parser_without_installing(self):
        if not shutil.which("systemd-analyze"):
            self.skipTest("systemd-analyze unavailable")
        config = native_owner_input_config()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            service = render_native_service(config).replace(
                str(config.python_path).encode(), b"/usr/bin/true", 1)
            (root / "vixana-stage2-broker.service").write_bytes(service)
            (root / "vixana-stage2-broker.socket").write_bytes(
                render_native_socket(config))
            (root / "vixana-stage2.slice").write_bytes(
                render_native_slice(NativeResourcePolicy()))
            env = dict(os.environ)
            env["SYSTEMD_UNIT_PATH"] = (
                f"{root}:/usr/lib/systemd/system:/usr/lib/systemd/user")
            result = subprocess.run(
                ["systemd-analyze", "verify",
                 str(root / "vixana-stage2-broker.service"),
                 str(root / "vixana-stage2-broker.socket"),
                 str(root / "vixana-stage2.slice")],
                capture_output=True, text=True, timeout=15, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")


class NativeFedoraResourceTests(unittest.TestCase):
    def observation(self, **changes):
        value = {
            "mem_available_bytes": 6 * 1024**3,
            "swap_total_bytes": 40 * 1024**3,
            "root_available_bytes": 40 * 1024**3,
            "cpu_online": 8,
            "cgroup_controllers": ["cpu", "memory", "pids"],
        }
        value.update(changes)
        return value

    def test_resource_policy_is_proposal_not_authority(self):
        policy = NativeResourcePolicy()
        policy.validate()
        self.assertEqual(policy.schema, NATIVE_RESOURCE_SCHEMA)
        self.assertEqual(policy.worker_memory_max_bytes, 768 * 1024**2)
        self.assertEqual(policy.aggregate_memory_max_bytes, 1024**3)
        self.assertEqual(policy.host_available_floor_bytes, 3 * 1024**3)
        self.assertEqual(policy.swap_max_bytes, 0)
        self.assertEqual(policy.approval_status, "OWNER_APPROVAL_REQUIRED")
        self.assertFalse(policy.protected_execution_authorized)
        result = evaluate_native_resource_observation(policy, self.observation())
        self.assertEqual(
            result["status"], "MEASURED_PROPOSAL_GATES_PASS_OWNER_APPROVAL_REQUIRED")
        self.assertFalse(result["swap_counted_as_available_memory"])
        self.assertFalse(result["protected_execution_authorized"])

    def test_swap_cannot_rescue_memory_and_missing_controller_fails(self):
        policy = NativeResourcePolicy()
        low = evaluate_native_resource_observation(
            policy, self.observation(mem_available_bytes=1, swap_total_bytes=100 * 1024**3))
        self.assertFalse(low["memory_pass"])
        self.assertEqual(low["status"], "MEASURED_PROPOSAL_GATE_FAILED")
        missing = evaluate_native_resource_observation(
            policy, self.observation(cgroup_controllers=["cpu", "pids"]))
        self.assertFalse(missing["controllers_pass"])
        with self.assertRaises(PermissionError):
            replace(policy, protected_execution_authorized=True).validate()

    def test_actual_host_probe_is_read_only_and_not_qualification(self):
        observed = collect_native_host_observation()
        validate_native_host_observation(observed)
        self.assertEqual(observed["os_id"], "fedora")
        self.assertEqual(observed["os_version_id"], "44")
        self.assertEqual(observed["cgroup_filesystem"], "cgroup2fs")
        self.assertTrue({"cpu", "memory", "pids"}.issubset(
            observed["cgroup_controllers"]))
        self.assertEqual(observed["selinux_mode"], "Enforcing")
        self.assertFalse(observed["privileged_installation_observed"])
        self.assertFalse(observed["service_activation_observed"])
        self.assertFalse(observed["protected_execution_observed"])
        for changes in (
                {"os_id": "ubuntu"}, {"selinux_mode": "Permissive"},
                {"cgroup_filesystem": "tmpfs"}, {"service_activation_observed": True},
                {"cgroup_controllers": ["cpu", "pids"]}):
            with self.subTest(changes=changes), self.assertRaises(PermissionError):
                validate_native_host_observation({**observed, **changes})


class NativeFedoraSelinuxAndAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.config = native_owner_input_config()
        self.te = (REPO / NATIVE_SELINUX_TE).read_bytes()
        self.fc = (REPO / NATIVE_SELINUX_FC).read_bytes()

    def test_selinux_sources_are_bounded_and_compile_offline(self):
        result = validate_selinux_policy_artifacts(self.te, self.fc)
        self.assertEqual(result["status"], "OFFLINE_SOURCE_VALIDATED_NOT_INSTALLED")
        self.assertEqual(
            result,
            json.loads((REPO / "docs/engineering/recovery"
                        / "STAGE2_NATIVE_FEDORA_SELINUX_VALIDATION.json").read_text()))
        self.assertFalse(result["installed"])
        self.assertFalse(result["enforced_against_vixana_process"])
        if shutil.which("checkmodule") and shutil.which("semodule_package"):
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                te = root / "vixana_stage2.te"
                fc = root / "vixana_stage2.fc"
                te.write_bytes(self.te)
                fc.write_bytes(self.fc)
                module = root / "vixana_stage2.mod"
                package = root / "vixana_stage2.pp"
                compiled = subprocess.run(
                    ["checkmodule", "-M", "-m", "-o", str(module), str(te)],
                    capture_output=True, text=True, timeout=15)
                self.assertEqual(compiled.returncode, 0, compiled.stderr)
                packaged = subprocess.run(
                    ["semodule_package", "-o", str(package), "-m", str(module),
                     "-f", str(fc)], capture_output=True, text=True, timeout=15)
                self.assertEqual(packaged.returncode, 0, packaged.stderr)
                self.assertGreater(package.stat().st_size, 0)

    def test_selinux_broadening_and_missing_labels_are_refused(self):
        for replacement in (
                self.te + b"permissive vixana_stage2_worker_t;\n",
                self.te + b"# execmem\n",
                self.te.replace(b"type vixana_stage2_journal_t;\n", b"")):
            with self.assertRaises(PermissionError):
                validate_selinux_policy_artifacts(replacement, self.fc)
        with self.assertRaises(PermissionError):
            validate_selinux_policy_artifacts(
                self.te, self.fc.replace(b"/run/vixana-stage2", b"/run/substitute"))

    def test_install_packet_requests_exact_future_permission_only(self):
        observed = json.loads(
            (REPO / "docs/engineering/recovery"
             / "STAGE2_NATIVE_FEDORA_HOST_OBSERVATION.json").read_text())
        selinux = validate_selinux_policy_artifacts(self.te, self.fc)
        packet = native_install_authorization_packet(
            self.config, host_observation=observed,
            service_unit=render_native_service(self.config),
            socket_unit=render_native_socket(self.config),
            slice_unit=render_native_slice(NativeResourcePolicy()),
            tmpfiles=render_native_tmpfiles(self.config),
            dependency_lock=(REPO / NATIVE_DEPENDENCY_LOCK).read_bytes(),
            selinux_validation=selinux)
        self.assertEqual(packet["decision_requested"], NATIVE_INSTALL_DECISION)
        self.assertEqual(packet["status"], "OWNER_AUTHORIZATION_REQUIRED")
        self.assertTrue(all(value is False
                            for value in packet["current_authorization"].values()))
        self.assertIn("service or socket enablement or start",
                      packet["still_prohibited"])
        self.assertTrue(any("token issuance or physical fitting" in item
                            for item in packet["still_prohibited"]))
        self.assertIn("units disabled and stopped",
                      packet["post_install_stop_condition"])
        self.assertEqual(len(packet["artifact_sha256"]["dependency_lock"]), 64)
        self.assertTrue(any("preserve protected journal" in item
                            for item in packet["rollback_if_approved"]))
        self.assertEqual(
            packet,
            json.loads((REPO / "docs/engineering/recovery"
                        / "STAGE2_NATIVE_FEDORA_INSTALLATION_AUTHORIZATION_PACKET.json").read_text()))


class NativeFedoraHistoricalBoundaryTests(unittest.TestCase):
    def test_historical_vm_authorizations_remain_byte_identical(self):
        expected = {
            "STAGE2_PRIORITY_A_VM_PROVISIONING_AUTHORIZATION_PACKET.json":
                "27a7f9e9fcbdafb170c1763019c402743b2873c45d2239836e44d7ce8c7e23ff",
            "STAGE2_PRIORITY_A_FEDORA_HOST_ENABLEMENT_AMENDMENT.json":
                "bc6501e3e219cb65c2c345b59e8d64ec3e1482949f4145cdcbbdc26799b60a9a",
            "STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4.json":
                "f07dd7cc7b4b3d6dc332fc33697fa6ab3d64b01bdf0a059d0b86a6712e05ad60",
        }
        root = REPO / "docs/engineering/recovery"
        for name, digest in expected.items():
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
