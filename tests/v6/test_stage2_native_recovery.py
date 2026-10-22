from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from backend.automl.v6.canonical import canonical_bytes
import tools.release_engineering.stage2_native_recovery as recovery
from tools.release_engineering.stage2_native_recovery import (
    OLD_POLICY_CIL_SHA256,
    OLD_POLICY_FC_SHA256,
    OLD_POLICY_TE_SHA256,
    PARTIAL_EVIDENCE_SHA256,
    RECOVERY_DECISION,
    RECOVERY_OBSERVATION_SCHEMA,
    RECOVERY_PACKET_SCHEMA,
    RecoveryAuthority,
    V3_PACKET_SHA256,
    V3_POLICY_PACKAGE_SHA256,
    execute_authorized_recovery,
    load_recovery_authority,
    policy_cil_bytes,
    recovery_proposal_bytes,
    validate_corrected_policy_semantics,
    validate_recovery_observation,
)
from tools.release_engineering.stage2_native_fedora import (
    validate_selinux_policy_artifacts,
)


REPO = Path(__file__).resolve().parents[2]


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def packet() -> dict:
    te = (REPO / "deploy/selinux/vixana_stage2.te").read_bytes()
    fc = (REPO / "deploy/selinux/vixana_stage2.fc").read_bytes()
    cil = policy_cil_bytes(REPO)
    corrected_pp = "a" * 64
    return {
        "schema": RECOVERY_PACKET_SCHEMA,
        "status": "OWNER_AUTHORIZATION_REQUIRED",
        "decision_requested": RECOVERY_DECISION,
        "architecture_id": "VIXANA_V6_STAGE2_NATIVE_FEDORA_1",
        "corrected_source": {
            "commit": "1" * 40, "tree": "2" * 40,
            "members": [{
                "path": path, "git_mode": "100644", "git_blob": "3" * 40,
                "bytes": 1, "sha256": "4" * 64,
            } for path in recovery._RECOVERY_SOURCE_PATHS],
        },
        "prior_v3_authority": {
            "decision": recovery.V3_DECISION,
            "packet_sha256": V3_PACKET_SHA256,
            "source_commit": recovery.V3_SOURCE_COMMIT,
            "manifest_sha256": recovery.V3_MANIFEST_SHA256,
            "runtime_archive_sha256": recovery.V3_RUNTIME_ARCHIVE_SHA256,
            "installed_policy_package_sha256": V3_POLICY_PACKAGE_SHA256,
        },
        "partial_installation_evidence": {
            "raw_sha256": PARTIAL_EVIDENCE_SHA256,
            "blocked_zip_sha256": recovery.BLOCKED_EVIDENCE_ZIP_SHA256,
            "status": "BLOCKED_SELINUX_RELABEL_GATE__PARTIAL_INACTIVE_INSTALLATION",
            "installed_file_count": 31, "label_mismatch_count": 38,
        },
        "corrected_policy": {
            "te_sha256": sha(te), "fc_sha256": sha(fc),
            "pp_sha256": corrected_pp, "pp_bytes": 100,
            "cil_sha256": sha(cil), "old_te_sha256": OLD_POLICY_TE_SHA256,
            "old_fc_sha256": OLD_POLICY_FC_SHA256,
            "old_pp_sha256": V3_POLICY_PACKAGE_SHA256,
            "old_cil_sha256": OLD_POLICY_CIL_SHA256,
            "semantic_delta": validate_corrected_policy_semantics(te, cil),
        },
        "tmpfiles_contract": {
            "source": recovery._TMPFILES_SOURCE,
            "destination": recovery._TMPFILES_DESTINATION,
            "old_sha256": recovery.OLD_TMPFILES_SHA256,
            "corrected_sha256": sha(
                (REPO / recovery._TMPFILES_SOURCE).read_bytes()),
            "semantic_contract": recovery.validate_tmpfiles_contract(
                (REPO / recovery._TMPFILES_SOURCE).read_bytes()),
        },
        "permitted_operations": list(recovery._PERMITTED_OPERATIONS),
        "policy_destinations": {
            "te": "/opt/vixana-stage2/release/policy/vixana_stage2.te",
            "fc": "/opt/vixana-stage2/release/policy/vixana_stage2.fc",
            "pp": "/opt/vixana-stage2/release/policy/vixana_stage2.pp",
        },
        "relabel_roots": [
            "/opt/vixana-stage2", "/etc/vixana-stage2", "/run/vixana-stage2",
            "/var/lib/vixana-stage2",
            "/etc/systemd/system/vixana-stage2-broker.service",
            "/etc/systemd/system/vixana-stage2-broker.socket",
            "/etc/systemd/system/vixana-stage2.slice",
            "/etc/tmpfiles.d/vixana-stage2-broker.conf",
        ],
        "expected_object_types": list(recovery._OBJECT_TYPES),
        "forbidden_paths": [
            "/etc/vixana-stage2/supervisor-ed25519.pub",
            "/run/vixana-stage2/broker.sock",
            "/var/lib/vixana-stage2/runs/broker.jsonl",
            "/var/lib/vixana-stage2/runs/broker.commit.json",
        ],
        "units": ["vixana-stage2-broker.service", "vixana-stage2-broker.socket"],
        "still_prohibited": list(recovery._STILL_PROHIBITED),
        "required_stop_conditions": list(recovery._STOP_CONDITIONS),
        "post_recovery_status": "INACTIVE_INSTALLATION_RECOVERED__PRIORITY_A_NOT_AUTHORIZED",
        "current_authorization": {
            "privileged_recovery": False, "activation": False,
            "protected_operation": False, "worker_execution": False,
            "token_or_physical_fit": False,
        },
        "physical_fit_authority": 0,
    }


def authority() -> RecoveryAuthority:
    value = packet()
    return RecoveryAuthority("f" * 64, RECOVERY_DECISION, value)


def observation(auth: RecoveryAuthority, *, corrected: bool = False) -> dict:
    policy = auth.packet["corrected_policy"]
    return {
        "schema": RECOVERY_OBSERVATION_SCHEMA,
        "selinux_mode": "Enforcing",
        "identities_exact": True,
        "immutable_bytes_exact": True,
        "metadata_exact": True,
        "acls_exact": True,
        "dependencies_exact": True,
        "release_inventory_exact": True,
        "forbidden_paths_absent": True,
        "units_inactive": True,
        "units_not_enabled": True,
        "vixana_processes_absent": True,
        "runtime_directory_state": "EXACT" if corrected else "ABSENT",
        "tmpfiles_file_sha256": auth.packet["tmpfiles_contract"][
            "corrected_sha256" if corrected else "old_sha256"],
        "tmpfiles_repair_paths": (
            [] if corrected else list(recovery._TMPFILES_REPAIR_PATHS)),
        "active_policy_cil_sha256": (
            policy["cil_sha256"] if corrected else policy["old_cil_sha256"]),
        "policy_file_sha256": {
            "te": policy["te_sha256"] if corrected else policy["old_te_sha256"],
            "fc": policy["fc_sha256"],
            "pp": policy["pp_sha256"] if corrected else policy["old_pp_sha256"],
        },
        "label_mismatch_count": 0 if corrected else 38,
        "unexpected_labels": [],
        "new_avc_denials": [],
        "protected_journal_accessed": False,
        "physical_fit_authority": 0,
    }


class FixtureBackend:
    def __init__(self, auth: RecoveryAuthority, *, interrupt_after: str | None = None):
        self.auth = auth
        self.current = observation(auth)
        self.operations: list[str] = []
        self.interrupt_after = interrupt_after

    def observe(self, authority_value):
        return copy.deepcopy(self.current)

    def _step(self, name):
        self.operations.append(name)
        if self.interrupt_after == name:
            self.interrupt_after = None
            raise RuntimeError("synthetic interruption")

    def install_policy(self, package):
        self.current["active_policy_cil_sha256"] = self.auth.packet["corrected_policy"]["cil_sha256"]
        self._step("install_policy")

    def active_policy_cil_sha256(self):
        self._step("verify_active_policy")
        return self.current["active_policy_cil_sha256"]

    def install_policy_source(self, source, destination, mode):
        key = destination.rsplit(".", 1)[-1]
        self.current["policy_file_sha256"][key] = self.auth.packet["corrected_policy"][key + "_sha256"]
        self._step("install_" + key)

    def restore_labels(self, paths):
        self.current["label_mismatch_count"] = 0
        self._step("restore_labels")

    def install_tmpfiles_source(self, source):
        self.current["tmpfiles_file_sha256"] = self.auth.packet[
            "tmpfiles_contract"]["corrected_sha256"]
        self._step("install_tmpfiles")

    def reconcile_tmpfiles(self):
        self.current["runtime_directory_state"] = "EXACT"
        self.current["tmpfiles_repair_paths"] = []
        self._step("reconcile_tmpfiles")

    def new_avc_denials(self):
        return list(self.current["new_avc_denials"])


class Stage2NativeRecoveryPolicyTests(unittest.TestCase):
    def test_corrected_policy_has_only_standard_object_classification(self):
        te = (REPO / "deploy/selinux/vixana_stage2.te").read_bytes()
        fc = (REPO / "deploy/selinux/vixana_stage2.fc").read_bytes()
        validation = validate_selinux_policy_artifacts(te, fc)
        semantics = validate_corrected_policy_semantics(te, policy_cil_bytes(REPO))
        self.assertEqual(validation["status"], "OFFLINE_SOURCE_VALIDATED_NOT_INSTALLED")
        self.assertEqual(
            semantics["added_attributes"],
            ["file_type", "non_auth_file_type", "non_security_file_type"])
        self.assertFalse(semantics["direct_relabel_allow_added"])
        self.assertNotIn(b"allow unconfined_t", te)
        self.assertNotIn(b"permissive ", te)

    def test_validator_rejects_missing_classification_and_process_broadening(self):
        te = (REPO / "deploy/selinux/vixana_stage2.te").read_bytes()
        fc = (REPO / "deploy/selinux/vixana_stage2.fc").read_bytes()
        with self.assertRaises(PermissionError):
            validate_selinux_policy_artifacts(
                te.replace(b"    attribute file_type;\n", b""), fc)
        with self.assertRaises(PermissionError):
            validate_selinux_policy_artifacts(
                te + b"typeattribute vixana_stage2_broker_t file_type;\n", fc)


class Stage2NativeRecoveryStateMachineTests(unittest.TestCase):
    def setUp(self):
        self.auth = authority()
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.pp = root / "vixana_stage2.pp"
        self.te = root / "vixana_stage2.te"
        self.fc = root / "vixana_stage2.fc"
        self.tmpfiles = root / "vixana-stage2-broker.conf"
        for path in (self.pp, self.te, self.fc, self.tmpfiles):
            path.write_bytes(b"fixture")

    def tearDown(self):
        self.temp.cleanup()

    def test_complete_recovery_and_repeat_are_inactive_and_idempotent(self):
        backend = FixtureBackend(self.auth)
        result = execute_authorized_recovery(
            self.auth, backend=backend, policy_package=self.pp,
            policy_te=self.te, policy_fc=self.fc,
            tmpfiles_source=self.tmpfiles)
        self.assertEqual(result["state_after"], "RECOVERED_INACTIVE")
        self.assertFalse(result["service_started"])
        self.assertNotIn("start", " ".join(backend.operations))
        self.assertNotIn("install_fc", backend.operations)
        expected_order = [
            "install_policy", "verify_active_policy", "install_te", "install_pp",
            "restore_labels", "install_tmpfiles", "reconcile_tmpfiles",
        ]
        self.assertEqual(backend.operations, expected_order)
        count = len(backend.operations)
        repeated = execute_authorized_recovery(
            self.auth, backend=backend, policy_package=self.pp,
            policy_te=self.te, policy_fc=self.fc,
            tmpfiles_source=self.tmpfiles)
        self.assertTrue(repeated["operations_skipped_as_already_complete"])
        self.assertEqual(len(backend.operations), count)

    def test_interrupted_policy_replacement_resumes_without_reinstall(self):
        backend = FixtureBackend(self.auth, interrupt_after="install_policy")
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            execute_authorized_recovery(
                self.auth, backend=backend, policy_package=self.pp,
                policy_te=self.te, policy_fc=self.fc,
                tmpfiles_source=self.tmpfiles)
        self.assertEqual(
            validate_recovery_observation(self.auth, backend.observe(self.auth), final=False),
            "POLICY_REPLACED_SOURCE_PENDING")
        result = execute_authorized_recovery(
            self.auth, backend=backend, policy_package=self.pp,
            policy_te=self.te, policy_fc=self.fc,
            tmpfiles_source=self.tmpfiles)
        self.assertEqual(result["state_after"], "RECOVERED_INACTIVE")
        self.assertEqual(backend.operations.count("install_policy"), 1)

    def test_every_mutating_step_is_retry_safe_after_interruption(self):
        for interrupted in (
                "restore_labels", "install_tmpfiles", "reconcile_tmpfiles"):
            with self.subTest(interrupted=interrupted):
                backend = FixtureBackend(self.auth, interrupt_after=interrupted)
                with self.assertRaisesRegex(RuntimeError, "interruption"):
                    execute_authorized_recovery(
                        self.auth, backend=backend, policy_package=self.pp,
                        policy_te=self.te, policy_fc=self.fc,
                        tmpfiles_source=self.tmpfiles)
                result = execute_authorized_recovery(
                    self.auth, backend=backend, policy_package=self.pp,
                    policy_te=self.te, policy_fc=self.fc,
                    tmpfiles_source=self.tmpfiles)
                self.assertEqual(result["state_after"], "RECOVERED_INACTIVE")
                self.assertEqual(backend.operations.count("install_policy"), 1)
                self.assertEqual(backend.operations.count("install_tmpfiles"), 1)
                self.assertEqual(backend.operations.count("reconcile_tmpfiles"), 1)

    def test_policy_activation_is_verified_before_any_following_mutation(self):
        backend = FixtureBackend(self.auth)
        backend.active_policy_cil_sha256 = lambda: self.auth.packet[
            "corrected_policy"]["old_cil_sha256"]
        with self.assertRaisesRegex(PermissionError, "did not become active"):
            execute_authorized_recovery(
                self.auth, backend=backend, policy_package=self.pp,
                policy_te=self.te, policy_fc=self.fc,
                tmpfiles_source=self.tmpfiles)
        self.assertEqual(backend.operations, ["install_policy"])

    def test_absent_volatile_runtime_directory_is_recreated_by_tmpfiles_after_relabel(self):
        backend = FixtureBackend(self.auth)
        backend.current["runtime_directory_state"] = "ABSENT"
        result = execute_authorized_recovery(
            self.auth, backend=backend, policy_package=self.pp,
            policy_te=self.te, policy_fc=self.fc,
            tmpfiles_source=self.tmpfiles)
        self.assertEqual(result["state_after"], "RECOVERED_INACTIVE")
        self.assertIn("reconcile_tmpfiles", backend.operations)
        self.assertLess(
            backend.operations.index("restore_labels"),
            backend.operations.index("reconcile_tmpfiles"))
        already_corrected = FixtureBackend(self.auth)
        already_corrected.current = observation(self.auth, corrected=True)
        already_corrected.current["runtime_directory_state"] = "ABSENT"
        result = execute_authorized_recovery(
            self.auth, backend=already_corrected, policy_package=self.pp,
            policy_te=self.te, policy_fc=self.fc,
            tmpfiles_source=self.tmpfiles)
        self.assertEqual(result["state_after"], "RECOVERED_INACTIVE")
        self.assertEqual(
            already_corrected.operations,
            ["verify_active_policy", "reconcile_tmpfiles"])

    def test_drift_metadata_extra_file_policy_substitution_and_avc_fail_closed(self):
        fields = (
            "immutable_bytes_exact", "metadata_exact", "acls_exact",
            "dependencies_exact", "release_inventory_exact",
            "forbidden_paths_absent", "units_inactive", "units_not_enabled",
            "vixana_processes_absent",
        )
        for field in fields:
            with self.subTest(field=field):
                value = observation(self.auth)
                value[field] = False
                with self.assertRaises(PermissionError):
                    validate_recovery_observation(self.auth, value, final=False)
        substituted = observation(self.auth)
        substituted["active_policy_cil_sha256"] = "9" * 64
        with self.assertRaises(PermissionError):
            validate_recovery_observation(self.auth, substituted, final=False)
        denial = observation(self.auth)
        denial["new_avc_denials"] = ["avc: denied"]
        with self.assertRaises(PermissionError):
            validate_recovery_observation(self.auth, denial, final=False)
        wrong_repair_path = observation(self.auth)
        wrong_repair_path["tmpfiles_repair_paths"] = ["/etc"]
        with self.assertRaises(PermissionError):
            validate_recovery_observation(
                self.auth, wrong_repair_path, final=False)
        substituted_tmpfiles = observation(self.auth)
        substituted_tmpfiles["tmpfiles_file_sha256"] = "8" * 64
        with self.assertRaises(PermissionError):
            validate_recovery_observation(
                self.auth, substituted_tmpfiles, final=False)
        premature_tmpfiles = observation(self.auth)
        premature_tmpfiles["tmpfiles_file_sha256"] = self.auth.packet[
            "tmpfiles_contract"]["corrected_sha256"]
        with self.assertRaises(PermissionError):
            validate_recovery_observation(
                self.auth, premature_tmpfiles, final=False)

    def test_activation_or_key_presence_is_refused_before_mutation(self):
        value = observation(self.auth)
        value["units_inactive"] = False
        backend = FixtureBackend(self.auth)
        backend.current = value
        with self.assertRaises(PermissionError):
            execute_authorized_recovery(
                self.auth, backend=backend, policy_package=self.pp,
                policy_te=self.te, policy_fc=self.fc,
                tmpfiles_source=self.tmpfiles)
        self.assertEqual(backend.operations, [])
        value = observation(self.auth)
        value["forbidden_paths_absent"] = False
        with self.assertRaises(PermissionError):
            validate_recovery_observation(self.auth, value, final=False)


class Stage2NativeRecoveryAuthorityTests(unittest.TestCase):
    def test_tmpfiles_contract_rejects_broader_modes_missing_masks_and_extra_paths(self):
        raw = (REPO / recovery._TMPFILES_SOURCE).read_bytes()
        semantics = recovery.validate_tmpfiles_contract(raw)
        self.assertEqual(semantics["repair_paths"], list(recovery._TMPFILES_REPAIR_PATHS))
        for changed in (
                raw.replace(b" 0710 ", b" 0750 ", 1),
                raw.replace(b",m::--x", b"", 1),
                raw + b"d /etc/unrelated 0755 root root -\n"):
            with self.subTest(changed=sha(changed)):
                with self.assertRaises(PermissionError):
                    recovery.validate_tmpfiles_contract(changed)

    def test_absent_runtime_root_is_the_only_skipped_label_observation(self):
        rows = [
            {"path": "/run/vixana-stage2"},
            {"path": "/opt/vixana-stage2/release"},
        ]
        self.assertEqual(
            recovery._observable_label_rows(rows, "ABSENT"),
            ({"path": "/opt/vixana-stage2/release"},))
        self.assertEqual(
            recovery._observable_label_rows(rows, "EXACT"), tuple(rows))

    def test_installed_file_digest_accepts_empty_regular_file_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            empty = Path(temporary) / "__init__.py"
            empty.write_bytes(b"")
            self.assertEqual(
                recovery.FedoraRecoveryBackend._file_digest(str(empty)),
                sha(b""))
            with self.assertRaises(PermissionError):
                recovery._bounded_regular_bytes(empty)

    def test_missing_malformed_and_self_consistent_authority_are_rejected(self):
        value = packet()
        raw = recovery_proposal_bytes(value)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "packet.json"
            path.write_bytes(raw)
            digest = sha(raw)
            loaded = load_recovery_authority(
                packet_path=path, trusted_raw_sha256=digest,
                trusted_decision=RECOVERY_DECISION)
            self.assertEqual(loaded.raw_sha256, digest)
            with self.assertRaises(PermissionError):
                load_recovery_authority(
                    packet_path=path, trusted_raw_sha256="0" * 64,
                    trusted_decision=RECOVERY_DECISION)
            changed = json.loads(raw)
            changed["relabel_roots"].append("/etc")
            changed_raw = canonical_bytes(changed) + b"\n"
            path.write_bytes(changed_raw)
            with self.assertRaises(PermissionError):
                load_recovery_authority(
                    packet_path=path, trusted_raw_sha256=sha(changed_raw),
                    trusted_decision=RECOVERY_DECISION)


if __name__ == "__main__":
    unittest.main()
