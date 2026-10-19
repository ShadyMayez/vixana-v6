"""Comprehensive tests for safe, non-executing Stage 3 trust-boundary and admission contracts.

Covers:
- Forged Stage 2 acceptance and fail-closed production verification
- Arbitrary self-signed proposal refusal
- Wrong authorized signer denial
- Separation of duties between exit authority and proposal author
- Modified envelope schema, proposal digest, and post-signing payload tampering
- Candidate count and trial-budget consistency enforcement
- Unknown development rows, partition leakage, and duplicate row detection
- Exact development validation coverage
- Target and run provenance binding
- Unauthorized physical-fit flags denial
- Zero protected coordinator/worker runtime imports
- Single bit-flip signature corruption denial
"""

from __future__ import annotations

import copy
import sys
import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from tools.release_engineering.stage3_proposal import (
    CURRENT_AUTHORIZED_PHYSICAL_FITS,
    FitBudgetSpec,
    Stage2AcceptanceAttestation,
    Stage2PriorityReceipt,
    Stage3AdmissionRefused,
    Stage3AuthorizationPolicy,
    Stage3FoldProvenanceContract,
    Stage3ProposalEnvelope,
    Stage3ValidationError,
    create_synthetic_test_stage2_attestation,
    package_stage3_dry_run_proposal,
    verify_signature_bit_flip_denial,
    verify_stage3_proposal_admission,
)


def sample_budget() -> FitBudgetSpec:
    return FitBudgetSpec(
        time_limit_seconds=120,
        memory_limit_mb=512,
        cpu_core_limit=1,
        max_trials=10,
        max_candidate_fits=5,
        max_folds_per_candidate=4,
        max_total_fold_fits=24,
    )


def sample_attestation(exit_key: Ed25519PrivateKey) -> Stage2AcceptanceAttestation:
    return create_synthetic_test_stage2_attestation(exit_authority_private_key=exit_key)


def sample_policy(
    exit_key: Ed25519PrivateKey,
    author_key: Ed25519PrivateKey,
    target: str = "target",
    allow_physical: bool = False,
) -> Stage3AuthorizationPolicy:
    author_pub_hex = author_key.public_key().public_bytes_raw().hex()
    return Stage3AuthorizationPolicy(
        authorization_id="auth_stage3_hardened_001",
        declared_run_id="1" * 32,
        target_column=target,
        allowed_estimators=("RidgeClassifier", "RandomForestClassifier", "logistic_regression"),
        fit_budget=sample_budget(),
        stage2_attestation=sample_attestation(exit_key),
        authorized_proposal_signer_public_key_hex=author_pub_hex,
        allow_dry_run_packaging=True,
        allow_physical_fit=allow_physical,
    )


def sample_provenance(target: str = "target") -> Stage3FoldProvenanceContract:
    dev_rows = ("r1", "r2", "r3", "r4")
    prot_rows = ("r5", "r6")
    folds = (
        (("r2", "r3", "r4"), ("r1",)),
        (("r1", "r3", "r4"), ("r2",)),
        (("r1", "r2", "r4"), ("r3",)),
        (("r1", "r2", "r3"), ("r4",)),
    )
    return Stage3FoldProvenanceContract(
        dataset_manifest_sha256="e" * 64,
        target_column=target,
        development_row_ids=dev_rows,
        protected_row_ids=prot_rows,
        folds=folds,
    )


def sample_task(target: str = "target") -> TaskSpec:
    metric = MetricSpec("accuracy", MetricDirection.MAXIMIZE, "objective", "Accuracy")
    return TaskSpec("task_hardened_demo", TaskType.BINARY, target, metric, ("neg", "pos"))


class Stage3TrustBoundaryAndAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.exit_key = Ed25519PrivateKey.generate()
        self.author_key = Ed25519PrivateKey.generate()
        self.adversary_key = Ed25519PrivateKey.generate()

    def test_fit_budget_valid_and_deterministic_digest(self):
        budget1 = sample_budget()
        budget2 = sample_budget()
        self.assertEqual(budget1.digest, budget2.digest)
        self.assertEqual(len(budget1.digest), 64)
        self.assertEqual(CURRENT_AUTHORIZED_PHYSICAL_FITS, 0)

    def test_fit_budget_overflow_and_invalid_types_refused(self):
        # time limit ceiling 240
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=241, memory_limit_mb=512, cpu_core_limit=1, max_trials=10, max_candidate_fits=5, max_folds_per_candidate=2)
        # memory limit ceiling 1024
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=120, memory_limit_mb=1025, cpu_core_limit=1, max_trials=10, max_candidate_fits=5, max_folds_per_candidate=2)
        # cpu limit ceiling 2
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=120, memory_limit_mb=512, cpu_core_limit=3, max_trials=10, max_candidate_fits=5, max_folds_per_candidate=2)
        # max trials ceiling 24
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=120, memory_limit_mb=512, cpu_core_limit=1, max_trials=25, max_candidate_fits=5, max_folds_per_candidate=2)
        # candidate fits ceiling 16
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=120, memory_limit_mb=512, cpu_core_limit=1, max_trials=10, max_candidate_fits=17, max_folds_per_candidate=2)
        # max folds ceiling 10
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=120, memory_limit_mb=512, cpu_core_limit=1, max_trials=10, max_candidate_fits=5, max_folds_per_candidate=11)
        # Per-task primitive-fit proposals cannot exceed scientific authority's
        # global per-experiment ceiling of 24.
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=120, memory_limit_mb=512, cpu_core_limit=1, max_trials=10, max_candidate_fits=5, max_folds_per_candidate=4, max_total_fold_fits=25)
        # negative / non-int
        with self.assertRaises(Stage3ValidationError):
            FitBudgetSpec(time_limit_seconds=0, memory_limit_mb=512, cpu_core_limit=1, max_trials=10, max_candidate_fits=5, max_folds_per_candidate=2)

    def test_forged_stage2_acceptance_and_production_fail_closed(self):
        # 1. Attempting production mode without genuine VM qualification must fail closed
        with self.assertRaises(Stage3AdmissionRefused) as ctx:
            Stage2AcceptanceAttestation(
                receipts=tuple(
                    Stage2PriorityReceipt(p, f"Title {p}", "a" * 64, "VERIFIED")
                    for p in ("Priority_A", "Priority_B", "Priority_C", "Priority_D", "Priority_E", "Priority_F")
                ),
                stage2_exit_authority_public_key_hex="b" * 64,
                exit_signature_hex="c" * 128,
                acceptance_timestamp_iso="2026-10-19T12:00:00Z",
                is_disposable_test_fixture=False,  # Production mode
            )
        self.assertIn("authentic production receipts for Priorities A-F are not yet qualified", str(ctx.exception))

        # 2. Synthetic mode with invalid fixture marker fails closed
        with self.assertRaises(Stage3AdmissionRefused) as ctx:
            Stage2AcceptanceAttestation(
                receipts=tuple(
                    Stage2PriorityReceipt(p, f"Title {p}", "a" * 64, "VERIFIED")
                    for p in ("Priority_A", "Priority_B", "Priority_C", "Priority_D", "Priority_E", "Priority_F")
                ),
                stage2_exit_authority_public_key_hex="b" * 64,
                exit_signature_hex="c" * 128,
                acceptance_timestamp_iso="2026-10-19T12:00:00Z",
                is_disposable_test_fixture=True,
                fixture_marker="FAKE_MARKER",
            )
        self.assertIn("invalid fixture marker", str(ctx.exception))

        # 3. Forged signature in disposable fixture fails verification
        fake_sig = "0" * 128
        pub_hex = self.exit_key.public_key().public_bytes_raw().hex()
        with self.assertRaises(Stage3AdmissionRefused) as ctx:
            Stage2AcceptanceAttestation(
                receipts=tuple(
                    Stage2PriorityReceipt(p, f"Title {p}", "a" * 64, "VERIFIED")
                    for p in ("Priority_A", "Priority_B", "Priority_C", "Priority_D", "Priority_E", "Priority_F")
                ),
                stage2_exit_authority_public_key_hex=pub_hex,
                exit_signature_hex=fake_sig,
                acceptance_timestamp_iso="2026-10-19T12:00:00Z",
                is_disposable_test_fixture=True,
                fixture_marker="DISPOSABLE_SYNTHETIC_TEST_FIXTURE_DO_NOT_USE_IN_PROD",
            )
        self.assertIn("Stage 2 exit authority signature verification failed", str(ctx.exception))

    def test_separation_of_duties_exit_authority_vs_proposal_author(self):
        # The proposal author cannot use their own key as the Stage 2 exit authority
        same_key = self.author_key
        attestation = create_synthetic_test_stage2_attestation(exit_authority_private_key=same_key)
        same_key_pub = same_key.public_key().public_bytes_raw().hex()

        with self.assertRaises(Stage3ValidationError) as ctx:
            Stage3AuthorizationPolicy(
                authorization_id="auth_test",
                declared_run_id="1" * 32,
                target_column="target",
                allowed_estimators=("RidgeClassifier",),
                fit_budget=sample_budget(),
                stage2_attestation=attestation,
                authorized_proposal_signer_public_key_hex=same_key_pub,  # IDENTICAL TO EXIT AUTHORITY
            )
        self.assertIn("separation of duties violation", str(ctx.exception))

    def test_arbitrary_self_signed_proposal_acceptance_denied(self):
        # Adversary signs a proposal with their own key and embeds their key in the envelope
        policy = sample_policy(self.exit_key, self.author_key)
        task = sample_task()
        prov = sample_provenance()
        candidates = [{"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}]

        # Packaging with wrong key is rejected at packaging time
        with self.assertRaises(Stage3AdmissionRefused) as ctx:
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=task,
                provenance_contract=prov,
                candidate_specs=candidates,
                signer_private_key=self.adversary_key,
            )
        self.assertIn("does not match policy authorized signer", str(ctx.exception))

        # Even if an envelope was manually constructed with adversary's public key
        legit_envelope = package_stage3_dry_run_proposal(
            policy=policy,
            task_spec=task,
            provenance_contract=prov,
            candidate_specs=candidates,
            signer_private_key=self.author_key,
        )
        adversary_pub = self.adversary_key.public_key().public_bytes_raw().hex()
        forged_envelope = Stage3ProposalEnvelope(
            schema=legit_envelope.schema,
            proposal_digest=legit_envelope.proposal_digest,
            payload=legit_envelope.payload,
            signature_hex=legit_envelope.signature_hex,
            signer_public_key_hex=adversary_pub,
        )
        self.assertFalse(forged_envelope.verify_signature(policy))

    def test_modified_envelope_schema_fails_verification(self):
        policy = sample_policy(self.exit_key, self.author_key)
        envelope = package_stage3_dry_run_proposal(
            policy=policy,
            task_spec=sample_task(),
            provenance_contract=sample_provenance(),
            candidate_specs=[{"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}],
            signer_private_key=self.author_key,
        )
        self.assertTrue(envelope.verify_signature(policy))

        tampered_schema = Stage3ProposalEnvelope(
            schema="vixana.stage3.envelope/9.9",
            proposal_digest=envelope.proposal_digest,
            payload=envelope.payload,
            signature_hex=envelope.signature_hex,
            signer_public_key_hex=envelope.signer_public_key_hex,
        )
        self.assertFalse(tampered_schema.verify_signature(policy))

    def test_modified_proposal_digest_fails_verification(self):
        policy = sample_policy(self.exit_key, self.author_key)
        envelope = package_stage3_dry_run_proposal(
            policy=policy,
            task_spec=sample_task(),
            provenance_contract=sample_provenance(),
            candidate_specs=[{"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}],
            signer_private_key=self.author_key,
        )
        tampered_digest = Stage3ProposalEnvelope(
            schema=envelope.schema,
            proposal_digest="0" * 64,
            payload=envelope.payload,
            signature_hex=envelope.signature_hex,
            signer_public_key_hex=envelope.signer_public_key_hex,
        )
        self.assertFalse(tampered_digest.verify_signature(policy))

    def test_modified_payload_after_signing_fails_verification(self):
        policy = sample_policy(self.exit_key, self.author_key)
        envelope = package_stage3_dry_run_proposal(
            policy=policy,
            task_spec=sample_task(),
            provenance_contract=sample_provenance(),
            candidate_specs=[{"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}],
            signer_private_key=self.author_key,
        )
        # Tamper with payload (e.g. inject an unauthorized estimator or trial)
        tampered_payload = copy.deepcopy(dict(envelope.payload))
        tampered_payload["candidate_count"] = 99
        tampered_envelope = Stage3ProposalEnvelope(
            schema=envelope.schema,
            proposal_digest=envelope.proposal_digest,
            payload=tampered_payload,
            signature_hex=envelope.signature_hex,
            signer_public_key_hex=envelope.signer_public_key_hex,
        )
        self.assertFalse(tampered_envelope.verify_signature(policy))

    def test_candidate_count_exceeding_fit_budget_refused(self):
        policy = sample_policy(self.exit_key, self.author_key)  # max_candidate_fits = 5
        too_many_candidates = [
            {"candidate_id": f"c{i}", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}
            for i in range(6)
        ]
        with self.assertRaises(Stage3ValidationError) as ctx:
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=sample_task(),
                provenance_contract=sample_provenance(),
                candidate_specs=too_many_candidates,
                signer_private_key=self.author_key,
            )
        self.assertIn("exceeds fit budget allowance", str(ctx.exception))

    def test_candidate_trial_budget_inconsistencies_refused(self):
        policy = sample_policy(self.exit_key, self.author_key)  # max_trials = 10
        # 1. Total candidate trials exceed max_trials
        candidates_overflow = [
            {"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 6, "folds": 4},
            {"candidate_id": "c2", "estimator": "RidgeClassifier", "trials": 5, "folds": 4},  # total 11 > 10
        ]
        with self.assertRaises(Stage3ValidationError) as ctx:
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=sample_task(),
                provenance_contract=sample_provenance(),
                candidate_specs=candidates_overflow,
                signer_private_key=self.author_key,
            )
        self.assertIn("exceeds authorized budget", str(ctx.exception))

        # 2. Individual candidate trials exceeds max_trials
        single_overflow = [
            {"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 11, "folds": 4},
        ]
        with self.assertRaises(Stage3ValidationError):
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=sample_task(),
                provenance_contract=sample_provenance(),
                candidate_specs=single_overflow,
                signer_private_key=self.author_key,
            )

        # 3. Non-positive trials
        invalid_trials = [
            {"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 0, "folds": 4},
        ]
        with self.assertRaises(Stage3ValidationError):
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=sample_task(),
                provenance_contract=sample_provenance(),
                candidate_specs=invalid_trials,
                signer_private_key=self.author_key,
            )

    def test_unknown_development_rows_in_folds_refused(self):
        dev = ("r1", "r2", "r3", "r4")
        prot = ("r5", "r6")
        # Fold uses unknown row 'r99'
        folds = (
            (("r2", "r3", "r99"), ("r1",)),
            (("r1", "r3", "r4"), ("r2",)),
            (("r1", "r2", "r4"), ("r3",)),
            (("r1", "r2", "r3"), ("r4",)),
        )
        with self.assertRaises(Stage3ValidationError) as ctx:
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="e" * 64,
                target_column="target",
                development_row_ids=dev,
                protected_row_ids=prot,
                folds=folds,
            )
        self.assertIn("unknown or non-development rows", str(ctx.exception))

    def test_duplicate_fold_and_row_identities_refused(self):
        # 1. Duplicate in development_row_ids
        with self.assertRaises(Stage3ValidationError) as ctx:
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="e" * 64,
                target_column="target",
                development_row_ids=("r1", "r2", "r2"),
                protected_row_ids=("r3", "r4"),
                folds=((("r2",), ("r1",)),),
            )
        self.assertIn("development_row_ids contains duplicate row identities", str(ctx.exception))

        # 2. Duplicate in fold train_rows
        dev = ("r1", "r2", "r3")
        folds_dup_train = (
            (("r2", "r2", "r3"), ("r1",)),  # duplicate r2 in train
            (("r1", "r3"), ("r2",)),
            (("r1", "r2"), ("r3",)),
        )
        with self.assertRaises(Stage3ValidationError) as ctx:
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="e" * 64,
                target_column="target",
                development_row_ids=dev,
                protected_row_ids=("r4",),
                folds=folds_dup_train,
            )
        self.assertIn("train rows contain duplicate identities", str(ctx.exception))

    def test_missing_and_repeated_validation_coverage_refused(self):
        dev = ("r1", "r2", "r3", "r4")
        prot = ("r5", "r6")

        # 1. Missing coverage (only r1, r2 covered in validation)
        folds_missing = (
            (("r2", "r3", "r4"), ("r1",)),
            (("r1", "r3", "r4"), ("r2",)),
        )
        with self.assertRaises(Stage3ValidationError) as ctx:
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="e" * 64,
                target_column="target",
                development_row_ids=dev,
                protected_row_ids=prot,
                folds=folds_missing,
            )
        self.assertIn("do not establish exact development coverage", str(ctx.exception))

        # 2. Repeated coverage (r1 validated twice)
        folds_repeated = (
            (("r2", "r3", "r4"), ("r1",)),
            (("r2", "r3", "r4"), ("r1",)),
            (("r1", "r2", "r4"), ("r3",)),
            (("r1", "r2", "r3"), ("r4",)),
        )
        with self.assertRaises(Stage3ValidationError) as ctx:
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="e" * 64,
                target_column="target",
                development_row_ids=dev,
                protected_row_ids=prot,
                folds=folds_repeated,
            )
        self.assertIn("validation rows overlap with prior fold", str(ctx.exception))

    def test_malformed_dataset_and_run_provenance_refused(self):
        dev = ("r1", "r2")
        prot = ("r3", "r4")
        folds = ((("r2",), ("r1",)), (("r1",), ("r2",)))

        # Bad dataset digest
        with self.assertRaises(Stage3ValidationError):
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="bad_digest",
                target_column="target",
                development_row_ids=dev,
                protected_row_ids=prot,
                folds=folds,
            )

        # Empty target
        with self.assertRaises(Stage3ValidationError):
            Stage3FoldProvenanceContract(
                dataset_manifest_sha256="e" * 64,
                target_column="",
                development_row_ids=dev,
                protected_row_ids=prot,
                folds=folds,
            )

        # Bad run_id
        author_pub = self.author_key.public_key().public_bytes_raw().hex()
        with self.assertRaises(Stage3ValidationError):
            Stage3AuthorizationPolicy(
                authorization_id="auth1",
                declared_run_id="short_run_id",
                target_column="target",
                allowed_estimators=("RidgeClassifier",),
                fit_budget=sample_budget(),
                stage2_attestation=sample_attestation(self.exit_key),
                authorized_proposal_signer_public_key_hex=author_pub,
            )

    def test_unauthorized_physical_fit_flags_refused(self):
        # 1. Policy allow_physical_fit=True refused
        author_pub = self.author_key.public_key().public_bytes_raw().hex()
        with self.assertRaises(Stage3AdmissionRefused) as ctx:
            Stage3AuthorizationPolicy(
                authorization_id="auth1",
                declared_run_id="1" * 32,
                target_column="target",
                allowed_estimators=("RidgeClassifier",),
                fit_budget=sample_budget(),
                stage2_attestation=sample_attestation(self.exit_key),
                authorized_proposal_signer_public_key_hex=author_pub,
                allow_physical_fit=True,  # PROHIBITED
            )
        self.assertIn("Physical fitting is not authorized in Stage 3 pre-implementation", str(ctx.exception))

        # 2. Candidate spec attempting physical fit flags refused
        policy = sample_policy(self.exit_key, self.author_key)
        malicious_candidates = [
            {"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4, "allow_physical_fit": True}
        ]
        with self.assertRaises(Stage3AdmissionRefused) as ctx:
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=sample_task(),
                provenance_contract=sample_provenance(),
                candidate_specs=malicious_candidates,
                signer_private_key=self.author_key,
            )
        self.assertIn("attempted to set physical fitting flags", str(ctx.exception))

    def test_signature_validity_does_not_imply_operational_authorization(self):
        policy = sample_policy(self.exit_key, self.author_key)
        envelope = package_stage3_dry_run_proposal(
            policy=policy,
            task_spec=sample_task(),
            provenance_contract=sample_provenance(),
            candidate_specs=[{"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}],
            signer_private_key=self.author_key,
        )
        # Signature is valid
        self.assertTrue(envelope.verify_signature(policy))

        # Full admission verification strictly limits admission to dry-run
        res = verify_stage3_proposal_admission(envelope, policy)
        self.assertTrue(res.admitted)
        self.assertTrue(res.is_dry_run)
        self.assertFalse(res.physical_fit_authorized)
        self.assertEqual(res.candidate_count, 1)
        self.assertEqual(res.total_trials_budgeted, 1)
        self.assertEqual(res.total_effective_fold_fits, 4)

    def test_candidate_effective_fold_fit_budget_overflow_refused(self):
        # Even if candidate_count <= max_candidate_fits and total_trials <= max_trials,
        # the effective physical fits (trials * folds) cannot exceed max_total_fold_fits.
        policy = sample_policy(self.exit_key, self.author_key)  # max_total_fold_fits=24
        # 3 candidates, each with trials=3 and folds=4:
        # candidate_count = 3 <= 5
        # total_trials = 9 <= 10
        # BUT total_effective_fold_fits = 3 * (3 * 4) = 36 > 24!
        candidates = [
            {"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 3, "folds": 4},
            {"candidate_id": "c2", "estimator": "RidgeClassifier", "trials": 3, "folds": 4},
            {"candidate_id": "c3", "estimator": "RidgeClassifier", "trials": 3, "folds": 4},
        ]
        with self.assertRaises(Stage3ValidationError) as ctx:
            package_stage3_dry_run_proposal(
                policy=policy,
                task_spec=sample_task(),
                provenance_contract=sample_provenance(),
                candidate_specs=candidates,
                signer_private_key=self.author_key,
            )
        self.assertIn("Total effective fold fits", str(ctx.exception))
        self.assertIn("exceeds authorized budget", str(ctx.exception))

    def test_actual_single_bit_flip_in_signature_denial(self):
        policy = sample_policy(self.exit_key, self.author_key)
        envelope = package_stage3_dry_run_proposal(
            policy=policy,
            task_spec=sample_task(),
            provenance_contract=sample_provenance(),
            candidate_specs=[{"candidate_id": "c1", "estimator": "RidgeClassifier", "trials": 1, "folds": 4}],
            signer_private_key=self.author_key,
        )
        self.assertTrue(envelope.verify_signature(policy))
        # Exact 1-bit flip
        self.assertTrue(verify_signature_bit_flip_denial(envelope, policy))

    def test_attempted_protected_coordinator_runtime_import_prohibited(self):
        prohibited = [
            "backend.automl.v6.modeling_worker_child",
            "backend.automl.v6.stage2_worker_child",
            "backend.automl.v6.stage3_mass_execution",
            "backend.automl.v6.production_dispatch",
            "backend.automl.v6.deterministic_coordinator",
        ]
        for mod in prohibited:
            self.assertNotIn(mod, sys.modules)


if __name__ == "__main__":
    unittest.main()
