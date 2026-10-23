"""Fail-closed tests for the non-executing Stage 2 completion campaign."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage2_completion_campaign import (
    COMPLETION_PACKET_SCHEMA,
    DECISIONS,
    SECTION_ORDER,
    build_completion_authorization_packet,
    build_completion_status,
    collect_read_only_installation_preflight,
    completion_packet_bytes,
    load_scoped_owner_authorization,
    verify_disposable_dependency_environment,
    verify_completion_authorization_packet,
)
from tools.release_engineering.stage2_native_fedora import NativeResourcePolicy
from tools.release_engineering.stage2_native_installation import (
    build_native_installation_manifest,
    build_native_installation_proposal,
    build_native_runtime_archive,
    native_installation_manifest_bytes,
    native_installation_proposal_bytes,
    NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS,
    NATIVE_RUNTIME_SOURCE_PATHS,
    observe_native_dependency_runtime,
)


REPO = Path(__file__).resolve().parents[2]
class Stage2CompletionCampaignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest = build_native_installation_manifest(REPO)
        manifest_raw = native_installation_manifest_bytes(manifest)
        archive = build_native_runtime_archive(REPO, manifest)
        install_proposal = build_native_installation_proposal(
            manifest_raw=manifest_raw, runtime_archive=archive,
            host_observation={"synthetic_non_authorizing_test": True},
            resource_policy=NativeResourcePolicy().to_mapping(), host_tools=[],
            dependency_runtime=observe_native_dependency_runtime(REPO))
        install_raw = native_installation_proposal_bytes(install_proposal)
        cls.temporary = tempfile.TemporaryDirectory()
        cls.install_packet = Path(cls.temporary.name) / "installation.json"
        cls.install_packet.write_bytes(install_raw)
        cls.install_sha256 = hashlib.sha256(install_raw).hexdigest()
        cls.packet = build_completion_authorization_packet(
            REPO, installation_packet_path=cls.install_packet,
            installation_packet_sha256=cls.install_sha256)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_six_sections_are_independent_and_non_authorizing(self):
        self.assertEqual(self.packet["schema"], COMPLETION_PACKET_SCHEMA)
        self.assertEqual(
            [item["section_id"] for item in self.packet["sections"]],
            list(SECTION_ORDER))
        self.assertEqual(
            {item["decision_requested"] for item in self.packet["sections"]},
            set(DECISIONS.values()))
        self.assertTrue(all(item["authorized"] is False
                            for item in self.packet["sections"]))
        self.assertTrue(all(item["physical_fit_authority"] == 0
                            for item in self.packet["sections"]))
        self.assertFalse(self.packet["independent_science_exit"]["codex_may_accept"])

    def test_installation_reference_is_exact_but_not_owner_authorization(self):
        reference = self.packet["installation_proposal"]
        self.assertEqual(reference["raw_sha256"], self.install_sha256)
        self.assertEqual(reference["decision_requested"], DECISIONS["INSTALL"])
        self.assertFalse(reference["authorized"])
        install = self.packet["sections"][0]
        self.assertEqual(
            install["source"]["installation_packet_sha256"], self.install_sha256)
        self.assertEqual(install["resource_budget"]["primitive_fits"], 0)

    def test_source_members_and_coordinator_boundary_are_committed(self):
        by_id = {item["section_id"]: item for item in self.packet["sections"]}
        for section_id in ("A", "B", "C", "D", "E"):
            rows = by_id[section_id]["source"]["members"]
            self.assertGreater(len(rows), 0)
            for row in rows:
                self.assertEqual(len(row["git_blob"]), 40)
                self.assertEqual(len(row["sha256"]), 64)
                self.assertEqual(
                    hashlib.sha256((REPO / row["path"]).read_bytes()).hexdigest(),
                    row["sha256"])
        boundary = by_id["D"]["source"]["coordinator_boundary"]
        self.assertEqual(boundary["potential_eager_module_count"], 32)
        self.assertTrue(boundary["static_only"])
        self.assertEqual(len(by_id["D"]["source"]["members"]), 32)

    def test_dataset_and_fit_scope_remain_unadmitted_and_zero_authority(self):
        by_id = {item["section_id"]: item for item in self.packet["sections"]}
        tasks = by_id["C"]["source"]["prospective_tasks"]
        self.assertEqual([item["task_id"] for item in tasks], [168757, 7593, 362423])
        self.assertTrue(all(item["admission_status"] == "UNADMITTED" for item in tasks))
        self.assertTrue(all(item["content_sha256"] is None for item in tasks))
        budget = by_id["E"]["resource_budget"]
        self.assertEqual(budget["primitive_fits"], 0)
        self.assertEqual(budget["primitive_fits_per_task_maximum"], 24)
        self.assertEqual(budget["campaign_primitive_fits_maximum"], 72)
        self.assertFalse(budget["protected_execution_limits_approved"])

    def test_external_packet_digest_and_exact_section_decision_are_required(self):
        raw = completion_packet_bytes(self.packet)
        digest = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "campaign.json"
            path.write_bytes(raw)
            authority = load_scoped_owner_authorization(
                packet_path=path, trusted_packet_sha256=digest,
                section_id="A", trusted_decision=DECISIONS["A"])
            self.assertEqual(authority.section_id, "A")
            self.assertEqual(authority.source_commit, self.packet["source"]["commit"])
            with self.assertRaisesRegex(PermissionError, "exact external"):
                load_scoped_owner_authorization(
                    packet_path=path, trusted_packet_sha256=digest,
                    section_id="A", trusted_decision=DECISIONS["B"])
            changed = json.loads(raw)
            changed["sections"][1]["stop_conditions"].append(
                "self-consistent unauthorized replacement")
            path.write_bytes(completion_packet_bytes(changed))
            with self.assertRaisesRegex(PermissionError, "trust-root mismatch"):
                load_scoped_owner_authorization(
                    packet_path=path, trusted_packet_sha256=digest,
                    section_id="A", trusted_decision=DECISIONS["A"])

    def test_status_cannot_claim_protected_execution_or_science_acceptance(self):
        status = build_completion_status(self.packet)
        self.assertEqual(
            status["status"],
            "SAFE_UNBLOCKED_WORK_COMPLETE__PROTECTED_MILESTONES_BLOCKED")
        self.assertTrue(all(value is False
                            for value in status["protected_operations"].values()))
        self.assertEqual(status["physical_fit_authority"], 0)
        content = dict(status)
        digest = content.pop("canonical_sha256")
        self.assertEqual(digest, canonical_digest(content))

    def test_read_only_preflight_binds_release_without_granting_authority(self):
        result = collect_read_only_installation_preflight(
            REPO, installation_packet_path=self.install_packet,
            installation_packet_sha256=self.install_sha256)
        self.assertIn(
            result["status"],
            {"READY_EXCEPT_OWNER_AUTHORIZATION_AND_UNAPPROVED_RESOURCE_LIMITS",
             "PREFLIGHT_BLOCKED"})
        self.assertEqual(
            result["runtime_archive"]["member_count"],
            len(NATIVE_RUNTIME_SOURCE_PATHS))
        self.assertEqual(len(NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS), 19)
        self.assertEqual(
            set(NATIVE_RUNTIME_SOURCE_PATHS)
            - set(NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS),
            {
                "tools/release_engineering/stage2_local_authorization.py",
                "tools/release_engineering/stage2_local_broker_entrypoint.py",
            })
        self.assertEqual(result["installation_packet_sha256"], self.install_sha256)
        self.assertEqual(len(result["host_installation_tools"]), 8)
        self.assertGreater(len(result["dependencies"]), 0)
        self.assertIsNone(result["disposable_dependency_environment"])
        self.assertTrue(all("--hash" not in item["expected_version"]
                            for item in result["dependencies"]))
        self.assertTrue(all(len(item["sha256"]) >= 1
                            and all(len(digest) == 64 for digest in item["sha256"])
                            for item in result["dependencies"]))
        self.assertFalse(result["owner_authorization_observed"])
        self.assertFalse(result["protected_execution_limits_approved"])
        self.assertFalse(result["privileged_operations_performed"])
        self.assertEqual(result["physical_fit_authority"], 0)
        self.assertFalse(
            result["architecture"]["vm_isolation_guarantees_retained"])

    def test_disposable_dependency_verifier_rejects_incomplete_wheelhouse(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(PermissionError, "complete dependency"):
                verify_disposable_dependency_environment(
                    REPO, wheelhouse=Path(temporary))

    def test_structure_tampering_and_science_self_acceptance_are_refused(self):
        changed = json.loads(completion_packet_bytes(self.packet))
        changed["sections"][2]["decision_requested"] = DECISIONS["A"]
        with self.assertRaises(PermissionError):
            verify_completion_authorization_packet(changed)
        changed = json.loads(completion_packet_bytes(self.packet))
        changed["independent_science_exit"]["codex_may_accept"] = True
        with self.assertRaises(PermissionError):
            verify_completion_authorization_packet(changed)
        changed = json.loads(completion_packet_bytes(self.packet))
        changed["physical_fit_authority"] = 72
        with self.assertRaises(PermissionError):
            verify_completion_authorization_packet(changed)
        changed = json.loads(completion_packet_bytes(self.packet))
        changed["installation_proposal"]["raw_sha256"] = "0" * 64
        with self.assertRaisesRegex(PermissionError, "reference mismatch"):
            verify_completion_authorization_packet(changed)
        changed = json.loads(completion_packet_bytes(self.packet))
        changed["sections"][1]["source"]["members"][0]["git_blob"] = "bad"
        with self.assertRaisesRegex(PermissionError, "malformed scoped"):
            verify_completion_authorization_packet(changed)


if __name__ == "__main__":
    unittest.main()
