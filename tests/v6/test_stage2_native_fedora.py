"""Safe Fedora-native Stage 2 engineering tests; no protected execution."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import textwrap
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
from tools.release_engineering.stage2_native_installation import (
    NATIVE_COMPLETE_PATHS,
    NATIVE_DEPLOYMENT_PATHS,
    NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS,
    NATIVE_HOST_TOOL_PATHS,
    NATIVE_INSTALL_DECISION_V2,
    NATIVE_LOCAL_RUNTIME_SOURCE_PATHS,
    NATIVE_RUNTIME_SOURCE_PATHS,
    NativeInstallationAuthorization,
    build_native_installation_manifest,
    build_native_installation_proposal,
    build_native_runtime_archive,
    load_native_installation_authorization,
    native_access_matrix,
    native_installation_manifest_bytes,
    native_installation_proposal_bytes,
    native_runtime_import_closure,
    observe_host_installation_tools,
    observe_native_dependency_runtime,
    preflight_authorized_native_installation,
    verify_authorized_native_payload,
    verify_native_runtime_archive,
)
from tools.release_engineering.stage2_release_install import (
    TRANSFER_AUTHORIZATION_DECISION,
    load_transfer_authorization,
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
        tmpfiles = (REPO / "deploy/tmpfiles/vixana-stage2-broker.conf").read_bytes()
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
        self.assertIn(b"d /var/lib/vixana-stage2 0710 root root -", tmpfiles)
        self.assertIn(
            b"a+ /var/lib/vixana-stage2 - - - - "
            b"u:61001:--x,u:61002:--x,g::---,m::--x",
            tmpfiles)
        self.assertIn(
            b"a+ /var/lib/vixana-stage2/runs - - - - "
            b"u:61002:--x,g::---,m::--x", tmpfiles)
        self.assertNotIn(b"broker.jsonl", tmpfiles)
        self.assertNotIn(b"broker.commit.json", tmpfiles)
        self.assertEqual(tmpfiles, render_native_tmpfiles(config))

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

    def test_tmpfiles_acl_contract_is_reboot_persistent_and_idempotent(self):
        if not shutil.which("systemd-tmpfiles"):
            self.skipTest("systemd-tmpfiles unavailable")
        config = native_owner_input_config()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "etc").mkdir()
            uid = os.getuid()
            gid = os.getgid()
            (root / "etc/passwd").write_text(
                f"root:x:{uid}:{gid}:root:/root:/usr/sbin/nologin\n"
                f"vixana-stage2-runtime:x:{uid}:{gid}::/nonexistent:/usr/sbin/nologin\n"
                "vixana-stage2-worker:x:61002:61002::/nonexistent:/usr/sbin/nologin\n")
            (root / "etc/group").write_text(
                f"root:x:{gid}:\n"
                f"vixana-stage2-read:x:{gid}:vixana-stage2-runtime\n"
                "vixana-stage2-worker:x:61002:\n")
            source_contract = REPO / "deploy/tmpfiles/vixana-stage2-broker.conf"
            parsed = subprocess.run(
                ["systemd-tmpfiles", f"--root={root}", "--dry-run", "--create",
                 str(source_contract)], capture_output=True, text=True, timeout=15)
            self.assertEqual(parsed.returncode, 0, parsed.stderr)
            disposable_lines = []
            for line in source_contract.read_text().splitlines():
                fields = line.split()
                if fields[0] == "d":
                    fields[3:5] = [str(uid), str(gid)]
                disposable_lines.append(" ".join(fields))
            contract = root / "disposable-tmpfiles.conf"
            contract.write_text("\n".join(disposable_lines) + "\n")
            for application in range(2):
                result = subprocess.run(
                    ["systemd-tmpfiles", f"--root={root}", "--create",
                     str(contract)], capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("Failed to parse ACL", result.stderr)
                for relative, mode in (
                        ("run/vixana-stage2", 0o750),
                        ("var/lib/vixana-stage2", 0o710),
                        ("var/lib/vixana-stage2/runs", 0o710)):
                    self.assertEqual(
                        (root / relative).stat().st_mode & 0o777, mode,
                        (application, relative))
                acl = subprocess.run(
                    ["getfacl", "-cpE", str(root / "var/lib/vixana-stage2"),
                     str(root / "var/lib/vixana-stage2/runs")],
                    capture_output=True, text=True, timeout=15, check=True).stdout
                self.assertEqual(acl.count("mask::--x"), 2)
                self.assertEqual(acl.count("group::---"), 2)
                self.assertIn("user:vixana-stage2-runtime:--x", acl)
                self.assertEqual(acl.count("user:vixana-stage2-worker:--x"), 2)
                if application == 0:
                    for relative in (
                            "var/lib/vixana-stage2",
                            "var/lib/vixana-stage2/runs"):
                        target = root / relative
                        target.chmod(0o700)
                        subprocess.run(
                            ["setfacl", "-m", "m::---", str(target)],
                            capture_output=True, text=True, timeout=15, check=True)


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
        with self.assertRaisesRegex(PermissionError, "directory-only"):
            validate_selinux_policy_artifacts(
                self.te,
                self.fc.replace(
                    b"/var/lib/vixana-stage2/runs/[^/]+       -d ",
                    b"/var/lib/vixana-stage2/runs/[^/]+          "))

    def test_selinux_worker_has_traversal_and_output_but_no_journal_file_access(self):
        policy = self.te.decode("ascii")
        self.assertIn(
            "allow vixana_stage2_worker_t vixana_stage2_journal_t:dir search;",
            policy)
        self.assertNotIn(
            "vixana_stage2_worker_t vixana_stage2_journal_t:file", policy)
        self.assertIn(
            "vixana_stage2_worker_t vixana_stage2_worker_input_t:file "
            "{ getattr open read }", policy)
        self.assertIn(
            "vixana_stage2_worker_t vixana_stage2_worker_output_t:file",
            policy)
        contexts = self.fc.decode("ascii")
        self.assertIn("vixana_stage2_supervisor_inbox_t", contexts)
        self.assertIn("vixana_stage2_worker_parent_t", contexts)
        self.assertIn("vixana_stage2_worker_input_t", contexts)
        self.assertIn(
            "/var/lib/vixana-stage2/runs/[^/]+       -d "
            "system_u:object_r:vixana_stage2_worker_parent_t:s0",
            contexts)

    def test_fedora_file_context_selection_is_exact_and_type_aware(self):
        if not shutil.which("matchpathcon"):
            self.skipTest("Fedora matchpathcon unavailable")
        run = "/var/lib/vixana-stage2/runs/" + "a" * 32
        cases = (
            ("file", "/var/lib/vixana-stage2/runs/broker.jsonl",
             "vixana_stage2_journal_t"),
            ("file", "/var/lib/vixana-stage2/runs/broker.commit.json",
             "vixana_stage2_journal_t"),
            ("dir", run, "vixana_stage2_worker_parent_t"),
            ("file", run, "vixana_stage2_journal_t"),
            ("dir", run + "/input", "vixana_stage2_worker_input_t"),
            ("file", run + "/input/request.json", "vixana_stage2_worker_input_t"),
            ("dir", run + "/worker-output", "vixana_stage2_worker_output_t"),
            ("file", run + "/worker-output/result.json",
             "vixana_stage2_worker_output_t"),
            ("dir", "/var/lib/vixana-stage2/supervisor/inbox",
             "vixana_stage2_supervisor_inbox_t"),
            ("sock_file", "/run/vixana-stage2/broker.sock",
             "vixana_stage2_runtime_t"),
            ("file", "/opt/vixana-stage2/release/tools/release_engineering/"
             "stage2_broker_service.py", "vixana_stage2_release_t"),
        )
        for kind, path, expected_type in cases:
            with self.subTest(kind=kind, path=path):
                result = subprocess.run(
                    ["matchpathcon", "-N", "-n", "-f",
                     str(REPO / NATIVE_SELINUX_FC), "-m", kind, path],
                    capture_output=True, text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    result.stdout.strip(),
                    f"system_u:object_r:{expected_type}:s0")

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

    def test_historical_amendment_four_contract_uses_disposable_single_link_copy(self):
        source = (REPO / "docs/engineering/recovery"
                  / "STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4.json")
        expected = "f07dd7cc7b4b3d6dc332fc33697fa6ab3d64b01bdf0a059d0b86a6712e05ad60"
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), expected)
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / source.name
            shutil.copyfile(source, copy)
            self.assertEqual(copy.stat().st_nlink, 1)
            authority = load_transfer_authorization(
                authorization_path=copy, trusted_raw_sha256=expected,
                trusted_decision=TRANSFER_AUTHORIZATION_DECISION)
        self.assertEqual(authority.raw_sha256, expected)


class NativeFedoraInstallationClosureTests(unittest.TestCase):
    def test_runtime_import_closure_is_exact_and_host_tools_are_excluded(self):
        closure = native_runtime_import_closure(REPO)
        self.assertEqual(closure, NATIVE_RUNTIME_SOURCE_PATHS)
        self.assertNotIn(
            "tools/release_engineering/stage2_native_fedora.py", closure)
        self.assertNotIn(
            "tools/release_engineering/stage2_native_installation.py", closure)
        self.assertNotIn(
            "tools/release_engineering/stage2_native_recovery.py", closure)
        self.assertIn("tools/release_engineering/stage2_deployment.py", closure)
        self.assertEqual(
            set(NATIVE_COMPLETE_PATHS),
            set(NATIVE_RUNTIME_SOURCE_PATHS)
            | set(NATIVE_DEPLOYMENT_PATHS) | set(NATIVE_HOST_TOOL_PATHS))

    def test_committed_runtime_archive_imports_without_development_tree(self):
        manifest = build_native_installation_manifest(REPO)
        archive = build_native_runtime_archive(REPO, manifest)
        verified = verify_native_runtime_archive(REPO, manifest, archive)
        self.assertEqual(verified["member_count"], len(NATIVE_RUNTIME_SOURCE_PATHS))
        self.assertEqual(len(observe_host_installation_tools()), 8)
        dependency = observe_native_dependency_runtime(REPO)
        self.assertEqual(dependency["cache_tag"], "cpython-312")
        self.assertEqual(dependency["wheel_count"], 15)
        self.assertFalse(dependency["installed"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with tarfile.open(fileobj=__import__("io").BytesIO(archive), mode="r:") as handle:
                handle.extractall(root, filter="data")
            result = subprocess.run(
                [os.sys.executable, "-P", "-B", "-c",
                 "import sys;sys.path.insert(0,sys.argv[1]);"
                 "import tools.release_engineering.stage2_broker_service as s;"
                 "print(s.__file__)", str(root)],
                cwd="/tmp", capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.strip().startswith(str(root)))

    def test_external_packet_digest_rejects_self_consistent_replacement(self):
        manifest = build_native_installation_manifest(REPO)
        manifest_raw = native_installation_manifest_bytes(manifest)
        archive = build_native_runtime_archive(REPO, manifest)
        proposal = build_native_installation_proposal(
            manifest_raw=manifest_raw, runtime_archive=archive,
            host_observation={"synthetic": True},
            resource_policy=NativeResourcePolicy().to_mapping(),
            host_tools=[], dependency_runtime=observe_native_dependency_runtime(REPO))
        raw = native_installation_proposal_bytes(proposal)
        trusted = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            packet = Path(temporary) / "packet.json"
            packet.write_bytes(raw)
            authority = load_native_installation_authorization(
                packet_path=packet, trusted_raw_sha256=trusted,
                trusted_decision=NATIVE_INSTALL_DECISION_V2)
            self.assertIsInstance(authority, NativeInstallationAuthorization)
            verified = verify_authorized_native_payload(
                authority, manifest_raw=manifest_raw, runtime_archive=archive)
            self.assertEqual(
                verified["status"], "AUTHORIZED_BYTES_VERIFIED_NOT_INSTALLED")
            replaced = dict(proposal)
            replaced["source"] = dict(proposal["source"])
            replaced["source"]["commit"] = "5" * 40
            packet.write_bytes(native_installation_proposal_bytes(replaced))
            with self.assertRaisesRegex(PermissionError, "trust-root mismatch"):
                load_native_installation_authorization(
                    packet_path=packet, trusted_raw_sha256=trusted,
                    trusted_decision=NATIVE_INSTALL_DECISION_V2)
            with self.assertRaisesRegex(PermissionError, "payload mismatch"):
                verify_authorized_native_payload(
                    authority, manifest_raw=manifest_raw + b" ",
                    runtime_archive=archive)

    def test_v3_contract_is_complete_deferred_key_and_fail_closed(self):
        manifest = build_native_installation_manifest(REPO)
        manifest_raw = native_installation_manifest_bytes(manifest)
        archive = build_native_runtime_archive(REPO, manifest)
        proposal = build_native_installation_proposal(
            manifest_raw=manifest_raw, runtime_archive=archive,
            host_observation={"synthetic_non_authorizing_test": True},
            resource_policy=NativeResourcePolicy().to_mapping(), host_tools=[],
            dependency_runtime=observe_native_dependency_runtime(REPO))
        self.assertEqual(
            proposal["decision_requested"],
            "AUTHORIZE_STAGE2_NATIVE_FEDORA_INACTIVE_INSTALLATION_3")
        self.assertEqual(
            proposal["supervisor_public_key_contract"]["status"],
            "DEFERRED_NO_APPROVED_PUBLIC_KEY_RECORD_FOUND")
        self.assertIsNone(
            proposal["measured_inactive_configuration"]["canonical_json"]
            ["supervisor_public_key_hex"])
        destinations = {row["path"]: row for row in proposal["destinations"]}
        runtime_destinations = {
            path.removeprefix("/opt/vixana-stage2/release/")
            for path in destinations
            if path.startswith("/opt/vixana-stage2/release/")
            and path.endswith(".py")
        }
        self.assertEqual(
            runtime_destinations, set(NATIVE_LOCAL_RUNTIME_SOURCE_PATHS))
        self.assertEqual(
            set(NATIVE_LOCAL_RUNTIME_SOURCE_PATHS)
            - set(NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS),
            {
                "tools/release_engineering/stage2_local_authorization.py",
                "tools/release_engineering/stage2_local_broker_entrypoint.py",
            })
        self.assertEqual(len(NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS), 19)
        self.assertEqual(len(runtime_destinations), 21)
        self.assertEqual(
            set(NATIVE_RUNTIME_SOURCE_PATHS), runtime_destinations)
        self.assertFalse(destinations[
            "/etc/vixana-stage2/supervisor-ed25519.pub"]
            ["required_for_inactive_install"])
        self.assertEqual(destinations[
            "/var/lib/vixana-stage2/runs/broker.jsonl"]["kind"], "absent")
        raw = native_installation_proposal_bytes(proposal)
        with tempfile.TemporaryDirectory() as temporary:
            packet = Path(temporary) / "packet.json"
            packet.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            authority = load_native_installation_authorization(
                packet_path=packet, trusted_raw_sha256=digest,
                trusted_decision=NATIVE_INSTALL_DECISION_V2)
            wheelhouse = Path("/home/shady/.codex/vixana-r21-work/wheelhouse")
            if wheelhouse.is_dir():
                result = preflight_authorized_native_installation(
                    authority, repo=REPO, manifest_raw=manifest_raw,
                    runtime_archive=archive, wheelhouse=wheelhouse,
                    inspect_destinations=False)
                self.assertEqual(
                    result["status"],
                    "AUTHORIZED_COMPLETE_INPUTS_PREFLIGHT_PASS__NO_MUTATION")
                self.assertEqual(result["wheel_count"], 15)
                self.assertFalse(result["privileged_mutation_performed"])

    def test_v3_contract_rejects_mapping_config_activation_and_packet_aliases(self):
        manifest = build_native_installation_manifest(REPO)
        manifest_raw = native_installation_manifest_bytes(manifest)
        archive = build_native_runtime_archive(REPO, manifest)
        proposal = build_native_installation_proposal(
            manifest_raw=manifest_raw, runtime_archive=archive,
            host_observation={"synthetic_non_authorizing_test": True},
            resource_policy=NativeResourcePolicy().to_mapping(), host_tools=[],
            dependency_runtime=observe_native_dependency_runtime(REPO))
        mutations = []
        missing = json.loads(native_installation_proposal_bytes(proposal))
        missing["destinations"].pop()
        mutations.append(missing)
        traversal = json.loads(native_installation_proposal_bytes(proposal))
        traversal["destinations"][0]["path"] = "/opt/vixana-stage2/../escape"
        mutations.append(traversal)
        owner = json.loads(native_installation_proposal_bytes(proposal))
        owner["destinations"][0]["owner"] = "vixana-stage2-runtime"
        mutations.append(owner)
        label = json.loads(native_installation_proposal_bytes(proposal))
        label["destinations"][0]["selinux_type"] = "etc_t"
        mutations.append(label)
        activated = json.loads(native_installation_proposal_bytes(proposal))
        activated["measured_inactive_configuration"]["canonical_json"][
            "activation_enabled"] = True
        mutations.append(activated)
        public_key = json.loads(native_installation_proposal_bytes(proposal))
        public_key["measured_inactive_configuration"]["canonical_json"][
            "supervisor_public_key_hex"] = "11" * 32
        mutations.append(public_key)
        with tempfile.TemporaryDirectory() as temporary:
            packet = Path(temporary) / "packet.json"
            for changed in mutations:
                changed_raw = native_installation_proposal_bytes(changed)
                packet.write_bytes(changed_raw)
                with self.assertRaises(PermissionError):
                    load_native_installation_authorization(
                        packet_path=packet,
                        trusted_raw_sha256=hashlib.sha256(changed_raw).hexdigest(),
                        trusted_decision=NATIVE_INSTALL_DECISION_V2)
            packet.write_bytes(native_installation_proposal_bytes(proposal))
            alias = Path(temporary) / "alias.json"
            os.link(packet, alias)
            with self.assertRaisesRegex(PermissionError, "single-link"):
                load_native_installation_authorization(
                    packet_path=packet,
                    trusted_raw_sha256=hashlib.sha256(packet.read_bytes()).hexdigest(),
                    trusted_decision=NATIVE_INSTALL_DECISION_V2)

    def test_disposable_user_namespace_proves_dac_positive_and_negative_paths(self):
        if not shutil.which("unshare") or not shutil.which("setfacl"):
            self.skipTest("user namespace or ACL tools unavailable")
        probe = textwrap.dedent('''
            import json, os, pathlib, subprocess, sys, tempfile
            root = pathlib.Path(tempfile.mkdtemp(prefix="vixana-dac-"))
            os.chmod(root, 0o700)
            runs = root / "runs"; supervisor = root / "supervisor"
            inbox = supervisor / "inbox"; run = runs / ("a" * 32)
            input_dir = run / "input"; output = run / "worker-output"
            for path, mode in ((runs,0o700),(supervisor,0o750),(inbox,0o700),
                               (run,0o710),(input_dir,0o750),(output,0o700)):
                path.mkdir(); os.chmod(path, mode)
            os.chown(supervisor,0,2001); os.chown(inbox,1001,2001)
            os.chown(run,0,2002); os.chown(input_dir,0,2002); os.chown(output,1002,2002)
            journal = runs / "broker.jsonl"; journal.write_text("secret"); os.chmod(journal,0o600)
            inbox_file = inbox / "request.json"; inbox_file.write_text("request"); os.chown(inbox_file,1001,2001); os.chmod(inbox_file,0o600)
            input_file = input_dir / "request.json"; input_file.write_text("input"); os.chown(input_file,0,2002); os.chmod(input_file,0o640)
            subprocess.run(["setfacl","-m","u:1001:--x,u:1002:--x",str(root)],check=True)
            subprocess.run(["setfacl","-m","u:1002:--x",str(runs)],check=True)
            def child(uid,gid,groups,checks):
                pid=os.fork()
                if pid==0:
                    os.setgroups(groups); os.setgid(gid); os.setuid(uid)
                    ok=True
                    for expected,path,mode in checks:
                        try:
                            if mode=="read": pathlib.Path(path).read_bytes()
                            else:
                                fd=os.open(path,os.O_CREAT|os.O_WRONLY,0o600); os.close(fd)
                            observed=True
                        except PermissionError: observed=False
                        ok &= observed is expected
                    os._exit(0 if ok else 1)
                return os.waitpid(pid,0)[1] == 0
            results={
              "supervisor":child(1001,2001,[2001],[(True,inbox_file,"read"),(False,journal,"read"),(False,output/"x","write")]),
              "worker":child(1002,2002,[2002],[(True,input_file,"read"),(True,output/"result","write"),(False,journal,"read")]),
              "ordinary":child(1003,2003,[],[(False,inbox_file,"read"),(False,journal,"read"),(False,output/"y","write")]),
            }
            print(json.dumps(results,sort_keys=True))
            sys.exit(0 if all(results.values()) else 1)
        ''').lstrip()
        result = subprocess.run(
            ["unshare", "--map-auto", "--setuid", "0", "--setgid", "0",
             os.sys.executable, "-c", probe], capture_output=True, text=True,
            timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(
            json.loads(result.stdout),
            {"ordinary": True, "supervisor": True, "worker": True})
        statuses = {row["status"] for row in native_access_matrix()}
        self.assertIn("DYNAMIC_RUN_CREATION_REQUIRES_PROTECTED_QUALIFICATION", statuses)


if __name__ == "__main__":
    unittest.main()
