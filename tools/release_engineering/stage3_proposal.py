"""Safe, non-executing Stage 3 pre-implementation and entry validation contracts.

ARCHITECTURAL INVARIANTS:
1. No operational model fitting, genuine tokens, or worker child process launch.
2. No live imports of protected coordinator or controller runtime loops.
3. Pure deterministic validation of fit budgets, resource envelopes, and proposal schemas.
4. Fail-closed refusal if Stage 2 formal acceptance dependencies are unverified.
5. Strict separation of duties: Stage 2 exit authority cannot be identical to proposal author.
6. Cryptographic signature validation binds schema, proposal digest, policy digest, payload, and authorized signer identity.
7. Valid cryptographic signature does not automatically grant operational or physical execution rights.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any, Mapping, Sequence, Set, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey, Ed25519PublicKey,
)

from backend.automl.v6.canonical import canonical_bytes, canonical_digest, to_primitive
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType

_HEX_32_RE = re.compile(r"^[a-f0-9]{32}$")
_HEX_64_RE = re.compile(r"^[a-f0-9]{64}$")
_HEX_128_RE = re.compile(r"^[a-f0-9]{128}$")
_STAGE3_SCHEMA = "vixana.stage3.proposal/1.0"
_ENVELOPE_SCHEMA = "vixana.stage3.envelope/1.0"
_SYNTHETIC_FIXTURE_MARKER = "DISPOSABLE_SYNTHETIC_TEST_FIXTURE_DO_NOT_USE_IN_PROD"

# Proposal ceilings reconciled with existing VIXANA V6 scientific contracts
# (trial_authority.py: MAX_EXPERIMENT_DURATION_SECONDS=240.0, MAX_EXPERIMENT_FITS=24;
#  stage2_resource_profile.py: STAGE2_AGGREGATE_MEMORY_BYTES=1024*1024*1024, STAGE2_TASKS_MAX=16, STAGE2_THREAD_LIMIT=1)
# These values only constrain a dry-run proposal. They do not grant primitive-fit
# authority. The current scientific authority has no physical-fit-enabled step,
# so the independently authorized physical-fit ceiling remains zero.
MAX_TIME_LIMIT_SECONDS = 240
MAX_MEMORY_LIMIT_MB = 1024
MAX_CPU_CORES = 2
MAX_TRIALS_PER_RUN = 24
MAX_CANDIDATE_FITS = 16
MAX_FOLDS = 10
MAX_TOTAL_FOLD_FITS = 24
CURRENT_AUTHORIZED_PHYSICAL_FITS = 0

ALLOWED_ESTIMATORS = (
    "logistic_regression",
    "decision_tree",
    "ridge",
    "elasticnet",
    "sgd",
    "lightgbm_cpu",
    "RidgeClassifier",
    "RandomForestClassifier",
)

PRIORITY_IDS = (
    "Priority_A",
    "Priority_B",
    "Priority_C",
    "Priority_D",
    "Priority_E",
    "Priority_F",
)


class Stage3ValidationError(ValueError):
    """Raised when a Stage 3 proposal, budget, or contract violates structural constraints."""


class Stage3AdmissionRefused(PermissionError):
    """Raised when Stage 3 entry is refused due to missing authorization or unverified Stage 2."""


@dataclass(frozen=True)
class FitBudgetSpec:
    """Deterministic, bounded compute resource budget for candidate fits."""
    time_limit_seconds: int
    memory_limit_mb: int
    cpu_core_limit: int
    max_trials: int
    max_candidate_fits: int
    max_folds_per_candidate: int
    max_total_fold_fits: int = 24

    def __post_init__(self):
        for name, val in (
            ("time_limit_seconds", self.time_limit_seconds),
            ("memory_limit_mb", self.memory_limit_mb),
            ("cpu_core_limit", self.cpu_core_limit),
            ("max_trials", self.max_trials),
            ("max_candidate_fits", self.max_candidate_fits),
            ("max_folds_per_candidate", self.max_folds_per_candidate),
            ("max_total_fold_fits", self.max_total_fold_fits),
        ):
            if type(val) is not int:
                raise Stage3ValidationError(f"{name} must be an integer, got {type(val).__name__}")
            if val <= 0:
                raise Stage3ValidationError(f"{name} must be strictly positive, got {val}")

        if self.time_limit_seconds > MAX_TIME_LIMIT_SECONDS:
            raise Stage3ValidationError(
                f"time_limit_seconds ({self.time_limit_seconds}) exceeds ceiling ({MAX_TIME_LIMIT_SECONDS})"
            )
        if self.memory_limit_mb > MAX_MEMORY_LIMIT_MB:
            raise Stage3ValidationError(
                f"memory_limit_mb ({self.memory_limit_mb}) exceeds ceiling ({MAX_MEMORY_LIMIT_MB})"
            )
        if self.cpu_core_limit > MAX_CPU_CORES:
            raise Stage3ValidationError(
                f"cpu_core_limit ({self.cpu_core_limit}) exceeds ceiling ({MAX_CPU_CORES})"
            )
        if self.max_trials > MAX_TRIALS_PER_RUN:
            raise Stage3ValidationError(
                f"max_trials ({self.max_trials}) exceeds ceiling ({MAX_TRIALS_PER_RUN})"
            )
        if self.max_candidate_fits > MAX_CANDIDATE_FITS:
            raise Stage3ValidationError(
                f"max_candidate_fits ({self.max_candidate_fits}) exceeds ceiling ({MAX_CANDIDATE_FITS})"
            )
        if self.max_folds_per_candidate > MAX_FOLDS:
            raise Stage3ValidationError(
                f"max_folds_per_candidate ({self.max_folds_per_candidate}) exceeds ceiling ({MAX_FOLDS})"
            )
        if self.max_total_fold_fits > MAX_TOTAL_FOLD_FITS:
            raise Stage3ValidationError(
                f"max_total_fold_fits ({self.max_total_fold_fits}) exceeds ceiling ({MAX_TOTAL_FOLD_FITS})"
            )

    @property
    def digest(self) -> str:
        return canonical_digest({
            "time_limit_seconds": self.time_limit_seconds,
            "memory_limit_mb": self.memory_limit_mb,
            "cpu_core_limit": self.cpu_core_limit,
            "max_trials": self.max_trials,
            "max_candidate_fits": self.max_candidate_fits,
            "max_folds_per_candidate": self.max_folds_per_candidate,
            "max_total_fold_fits": self.max_total_fold_fits,
        })


@dataclass(frozen=True)
class Stage2PriorityReceipt:
    """Individual qualification evidence receipt for one of Priorities A through F."""
    priority_id: str
    title: str
    receipt_sha256: str
    verification_status: str

    def __post_init__(self):
        if self.priority_id not in PRIORITY_IDS:
            raise Stage3ValidationError(
                f"Invalid priority_id '{self.priority_id}', must be one of {PRIORITY_IDS}"
            )
        if not isinstance(self.title, str) or not self.title.strip():
            raise Stage3ValidationError("title must be a non-empty string")
        if not isinstance(self.receipt_sha256, str) or not _HEX_64_RE.match(self.receipt_sha256):
            raise Stage3ValidationError(
                f"receipt_sha256 for {self.priority_id} must be a 64-character hex SHA-256 digest"
            )
        if not isinstance(self.verification_status, str) or not self.verification_status.strip():
            raise Stage3ValidationError("verification_status must be a non-empty string")


@dataclass(frozen=True)
class Stage2AcceptanceAttestation:
    """Cryptographic attestation representing Stage 2 formal exit authority.
    
    INVARIANTS:
    1. Caller-supplied booleans or unverified digest strings alone cannot establish acceptance.
    2. Must contain valid receipts for all six Priorities A through F.
    3. Must bear a valid cryptographic signature from the Stage 2 Exit Authority.
    4. Production verification fails closed while authentic Stage 2 deployment qualification is incomplete.
    5. Synthetic acceptance is permitted only in explicitly marked disposable test fixtures.
    """
    receipts: Tuple[Stage2PriorityReceipt, ...]
    stage2_exit_authority_public_key_hex: str
    exit_signature_hex: str
    acceptance_timestamp_iso: str
    is_disposable_test_fixture: bool = False
    fixture_marker: str = ""

    def __post_init__(self):
        if not isinstance(self.receipts, tuple) or len(self.receipts) != 6:
            raise Stage3ValidationError("receipts must be a tuple containing exactly 6 Stage2PriorityReceipt items (Priorities A-F)")

        observed_priorities = [r.priority_id for r in self.receipts]
        if observed_priorities != list(PRIORITY_IDS):
            raise Stage3ValidationError(
                f"receipts must contain Priorities A through F in order, got: {observed_priorities}"
            )

        if not isinstance(self.stage2_exit_authority_public_key_hex, str) or not _HEX_64_RE.match(self.stage2_exit_authority_public_key_hex):
            raise Stage3ValidationError("stage2_exit_authority_public_key_hex must be a 64-character hex Ed25519 public key")

        if not isinstance(self.exit_signature_hex, str) or not _HEX_128_RE.match(self.exit_signature_hex):
            raise Stage3ValidationError("exit_signature_hex must be a 128-character hex Ed25519 signature")

        if not isinstance(self.acceptance_timestamp_iso, str) or not self.acceptance_timestamp_iso.strip():
            raise Stage3ValidationError("acceptance_timestamp_iso must be a non-empty string")

        # Fail-closed production verification:
        if not self.is_disposable_test_fixture:
            raise Stage3AdmissionRefused(
                "Stage 2 acceptance cannot be verified: authentic production receipts for Priorities A-F "
                "are not yet qualified on the approved deployment architecture and exit authority signature is unavailable. "
                "Production entry remains strictly fail-closed."
            )

        # In disposable test fixture mode: verify fixture marker and signature
        if self.fixture_marker != _SYNTHETIC_FIXTURE_MARKER:
            raise Stage3AdmissionRefused(
                f"Synthetic Stage 2 attestation rejected: invalid fixture marker '{self.fixture_marker}'. "
                f"Expected '{_SYNTHETIC_FIXTURE_MARKER}'"
            )

        # Verify cryptographic signature of exit authority over canonical receipts payload
        self._verify_exit_signature()

    def _verify_exit_signature(self) -> None:
        payload = {
            "receipts": [
                {
                    "priority_id": r.priority_id,
                    "title": r.title,
                    "receipt_sha256": r.receipt_sha256,
                    "verification_status": r.verification_status,
                }
                for r in self.receipts
            ],
            "acceptance_timestamp_iso": self.acceptance_timestamp_iso,
            "is_disposable_test_fixture": True,
            "fixture_marker": self.fixture_marker,
        }
        canonical_data = canonical_bytes(payload)
        try:
            pubkey = Ed25519PublicKey.from_public_bytes(bytes.fromhex(self.stage2_exit_authority_public_key_hex))
            pubkey.verify(bytes.fromhex(self.exit_signature_hex), canonical_data)
        except (InvalidSignature, ValueError) as err:
            raise Stage3AdmissionRefused(f"Stage 2 exit authority signature verification failed: {err}") from err

    @property
    def digest(self) -> str:
        return canonical_digest({
            "receipts": [
                {
                    "priority_id": r.priority_id,
                    "title": r.title,
                    "receipt_sha256": r.receipt_sha256,
                    "verification_status": r.verification_status,
                }
                for r in self.receipts
            ],
            "stage2_exit_authority_public_key_hex": self.stage2_exit_authority_public_key_hex,
            "acceptance_timestamp_iso": self.acceptance_timestamp_iso,
            "is_disposable_test_fixture": self.is_disposable_test_fixture,
        })


def create_synthetic_test_stage2_attestation(
    exit_authority_private_key: Ed25519PrivateKey,
    receipts: Sequence[Stage2PriorityReceipt] | None = None,
    timestamp_iso: str = "2026-10-19T12:00:00Z",
) -> Stage2AcceptanceAttestation:
    """Factory creating an explicitly marked disposable test fixture attestation.
    
    Synthetic signatures are permitted ONLY in disposable, explicitly marked test fixtures.
    """
    if receipts is None:
        receipts = (
            Stage2PriorityReceipt("Priority_A", "Deployed Broker Authentication & Inert Dispatch", "a" * 64, "SYNTHETIC_VERIFIED"),
            Stage2PriorityReceipt("Priority_B", "Genuine Kernel, Cgroup & Collector Evidence", "b" * 64, "SYNTHETIC_VERIFIED"),
            Stage2PriorityReceipt("Priority_C", "Approved Authentic Dataset Custody & Leakage", "c" * 64, "SYNTHETIC_VERIFIED"),
            Stage2PriorityReceipt("Priority_D", "Protected 32-Module Coordinator Qualification", "d" * 64, "SYNTHETIC_VERIFIED"),
            Stage2PriorityReceipt("Priority_E", "Authentic Full-OOF and Legacy Admission Decision", "e" * 64, "SYNTHETIC_VERIFIED"),
            Stage2PriorityReceipt("Priority_F", "Consolidated Independent Science Review Acceptance", "f" * 64, "SYNTHETIC_VERIFIED"),
        )
    receipts_tuple = tuple(receipts)

    payload = {
        "receipts": [
            {
                "priority_id": r.priority_id,
                "title": r.title,
                "receipt_sha256": r.receipt_sha256,
                "verification_status": r.verification_status,
            }
            for r in receipts_tuple
        ],
        "acceptance_timestamp_iso": timestamp_iso,
        "is_disposable_test_fixture": True,
        "fixture_marker": _SYNTHETIC_FIXTURE_MARKER,
    }
    canonical_data = canonical_bytes(payload)
    sig_hex = exit_authority_private_key.sign(canonical_data).hex()
    pub_hex = exit_authority_private_key.public_key().public_bytes_raw().hex()

    return Stage2AcceptanceAttestation(
        receipts=receipts_tuple,
        stage2_exit_authority_public_key_hex=pub_hex,
        exit_signature_hex=sig_hex,
        acceptance_timestamp_iso=timestamp_iso,
        is_disposable_test_fixture=True,
        fixture_marker=_SYNTHETIC_FIXTURE_MARKER,
    )


@dataclass(frozen=True)
class Stage3AuthorizationPolicy:
    """Pre-authorization policy required to admit a Stage 3 dry-run proposal.
    
    INVARIANTS:
    1. Stage 2 exit authority cannot be identical to proposal author key (separation of duties).
    2. authorized_proposal_signer_public_key_hex is pinned; unapproved signers are denied.
    3. allow_physical_fit must be False; physical fitting is not authorized in pre-implementation.
    """
    authorization_id: str
    declared_run_id: str
    target_column: str
    allowed_estimators: Tuple[str, ...]
    fit_budget: FitBudgetSpec
    stage2_attestation: Stage2AcceptanceAttestation
    authorized_proposal_signer_public_key_hex: str
    allow_dry_run_packaging: bool = True
    allow_physical_fit: bool = False

    def __post_init__(self):
        if not isinstance(self.authorization_id, str) or not self.authorization_id.strip():
            raise Stage3ValidationError("authorization_id must be a non-empty string")
        if not isinstance(self.declared_run_id, str) or not _HEX_32_RE.match(self.declared_run_id):
            raise Stage3ValidationError("declared_run_id must be a valid 32-character hex string")
        if not isinstance(self.target_column, str) or not self.target_column.strip():
            raise Stage3ValidationError("target_column must be a non-empty string")
        if not isinstance(self.allowed_estimators, tuple) or not self.allowed_estimators:
            raise Stage3ValidationError("allowed_estimators must be a non-empty tuple of estimator names")
        for est in self.allowed_estimators:
            if not isinstance(est, str) or not est.strip():
                raise Stage3ValidationError("Every estimator in allowed_estimators must be a non-empty string")
            if est not in ALLOWED_ESTIMATORS:
                raise Stage3AdmissionRefused(
                    f"Estimator '{est}' violates scientific contract allowlist: {ALLOWED_ESTIMATORS}"
                )
        if not isinstance(self.fit_budget, FitBudgetSpec):
            raise Stage3ValidationError("fit_budget must be a FitBudgetSpec instance")
        if not isinstance(self.stage2_attestation, Stage2AcceptanceAttestation):
            raise Stage3ValidationError("stage2_attestation must be a Stage2AcceptanceAttestation instance")

        if not isinstance(self.authorized_proposal_signer_public_key_hex, str) or not _HEX_64_RE.match(self.authorized_proposal_signer_public_key_hex):
            raise Stage3ValidationError("authorized_proposal_signer_public_key_hex must be a 64-character hex Ed25519 public key")

        # SEPARATION OF DUTIES: Stage 2 exit authority cannot be identical to proposal author
        if self.authorized_proposal_signer_public_key_hex == self.stage2_attestation.stage2_exit_authority_public_key_hex:
            raise Stage3ValidationError(
                "Stage 2 exit authority cannot be identical to proposal author key: separation of duties violation"
            )

        # Operational restriction: physical fitting cannot be authorized in pre-implementation
        if self.allow_physical_fit:
            raise Stage3AdmissionRefused(
                "Physical fitting is not authorized in Stage 3 pre-implementation: production execution gate remains locked"
            )

    @property
    def digest(self) -> str:
        return canonical_digest({
            "authorization_id": self.authorization_id,
            "declared_run_id": self.declared_run_id,
            "target_column": self.target_column,
            "allowed_estimators": list(self.allowed_estimators),
            "fit_budget_digest": self.fit_budget.digest,
            "stage2_attestation_digest": self.stage2_attestation.digest,
            "authorized_proposal_signer_public_key_hex": self.authorized_proposal_signer_public_key_hex,
            "allow_dry_run_packaging": self.allow_dry_run_packaging,
            "allow_physical_fit": self.allow_physical_fit,
        })


@dataclass(frozen=True)
class Stage3FoldProvenanceContract:
    """Provenance and leakage prevention invariants for Stage 3 validation folds.
    
    INVARIANTS:
    1. Every training and validation row belongs to the declared development partition.
    2. Duplicate, unknown, missing and improperly overlapping row identities are rejected.
    3. Complete development validation coverage is established exactly.
    4. Protected evaluation rows never enter development training or validation folds.
    """
    dataset_manifest_sha256: str
    target_column: str
    development_row_ids: Tuple[str, ...]
    protected_row_ids: Tuple[str, ...]
    folds: Tuple[Tuple[Tuple[str, ...], Tuple[str, ...]], ...]

    def __post_init__(self):
        if not isinstance(self.dataset_manifest_sha256, str) or not _HEX_64_RE.match(self.dataset_manifest_sha256):
            raise Stage3ValidationError("dataset_manifest_sha256 must be a 64-hex SHA-256 digest")
        if not isinstance(self.target_column, str) or not self.target_column.strip():
            raise Stage3ValidationError("target_column must be a non-empty string")
        if not isinstance(self.development_row_ids, tuple) or not self.development_row_ids:
            raise Stage3ValidationError("development_row_ids must be a non-empty tuple")
        if not isinstance(self.protected_row_ids, tuple) or not self.protected_row_ids:
            raise Stage3ValidationError("protected_row_ids must be a non-empty tuple")

        dev_set = set(self.development_row_ids)
        if len(dev_set) != len(self.development_row_ids):
            raise Stage3ValidationError("development_row_ids contains duplicate row identities")

        prot_set = set(self.protected_row_ids)
        if len(prot_set) != len(self.protected_row_ids):
            raise Stage3ValidationError("protected_row_ids contains duplicate row identities")

        overlap = dev_set & prot_set
        if overlap:
            raise Stage3ValidationError(f"Partition overlap detected between development and protected rows: {overlap}")

        if not isinstance(self.folds, tuple) or not self.folds:
            raise Stage3ValidationError("folds must be a non-empty tuple of (train_rows, val_rows)")

        all_val_rows = set()
        for idx, fold in enumerate(self.folds):
            if not isinstance(fold, tuple) or len(fold) != 2:
                raise Stage3ValidationError(f"Fold {idx} must be a tuple containing exactly (train_rows, val_rows)")
            train_rows, val_rows = fold
            if not isinstance(train_rows, tuple) or not isinstance(val_rows, tuple):
                raise Stage3ValidationError(f"Fold {idx} train_rows and val_rows must be tuples")

            train_set = set(train_rows)
            val_set = set(val_rows)

            if len(train_set) != len(train_rows):
                raise Stage3ValidationError(f"Fold {idx} train rows contain duplicate identities")
            if len(val_set) != len(val_rows):
                raise Stage3ValidationError(f"Fold {idx} validation rows contain duplicate identities")

            if not train_set or not val_set:
                raise Stage3ValidationError(f"Fold {idx} has empty train or validation set")

            # Invariant: Every training and validation row must belong to development partition
            unknown_train = train_set - dev_set
            if unknown_train:
                raise Stage3ValidationError(f"Fold {idx} train rows contain unknown or non-development rows: {unknown_train}")

            unknown_val = val_set - dev_set
            if unknown_val:
                raise Stage3ValidationError(f"Fold {idx} validation rows contain unknown or non-development rows: {unknown_val}")

            fold_overlap = train_set & val_set
            if fold_overlap:
                raise Stage3ValidationError(f"Fold {idx} has train/val row leakage: {fold_overlap}")

            # Protected rows must never enter folds
            leakage_into_prot = (train_set | val_set) & prot_set
            if leakage_into_prot:
                raise Stage3ValidationError(f"Fold {idx} contains protected evaluation rows: {leakage_into_prot}")

            if val_set & all_val_rows:
                raise Stage3ValidationError(f"Fold {idx} validation rows overlap with prior fold validation rows: {val_set & all_val_rows}")
            all_val_rows.update(val_set)

        # Invariant: Exact development validation coverage
        if all_val_rows != dev_set:
            missing_dev = dev_set - all_val_rows
            unexpected_dev = all_val_rows - dev_set
            raise Stage3ValidationError(
                f"Validation folds do not establish exact development coverage. "
                f"Missing: {len(missing_dev)} rows, Unexpected: {len(unexpected_dev)} rows"
            )

    @property
    def digest(self) -> str:
        return canonical_digest({
            "dataset_manifest_sha256": self.dataset_manifest_sha256,
            "target_column": self.target_column,
            "development_row_ids": list(self.development_row_ids),
            "protected_row_ids": list(self.protected_row_ids),
            "folds": [[list(tr), list(va)] for tr, va in self.folds],
        })


@dataclass(frozen=True)
class Stage3ProposalEnvelope:
    """Pre-dispatch, canonically packaged dry-run Stage 3 proposal with signature."""
    schema: str
    proposal_digest: str
    payload: Mapping[str, Any]
    signature_hex: str
    signer_public_key_hex: str

    def verify_signature(self, policy: Stage3AuthorizationPolicy) -> bool:
        """Verify the Ed25519 signature binding schema, digest, policy, and authorized signer key."""
        if not isinstance(policy, Stage3AuthorizationPolicy):
            raise Stage3ValidationError("policy must be a Stage3AuthorizationPolicy instance")

        # Invariant: Envelope schema must match expected schema
        if self.schema != _ENVELOPE_SCHEMA:
            return False

        # Invariant: No unapproved signer may establish authorization by embedding its own public key
        if self.signer_public_key_hex != policy.authorized_proposal_signer_public_key_hex:
            return False

        # Invariant: Proposal digest must match canonical payload digest
        expected_proposal_digest = canonical_digest(self.payload)
        if self.proposal_digest != expected_proposal_digest:
            return False

        # Invariant: Payload authorization_digest must match policy digest
        if self.payload.get("authorization_digest") != policy.digest:
            return False

        signed_context = {
            "schema": self.schema,
            "proposal_digest": self.proposal_digest,
            "signer_public_key_hex": self.signer_public_key_hex,
            "authorization_digest": policy.digest,
            "payload": self.payload,
        }
        signed_bytes = canonical_bytes(signed_context)

        try:
            public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(self.signer_public_key_hex))
            sig_bytes = bytes.fromhex(self.signature_hex)
            public_key.verify(sig_bytes, signed_bytes)
            return True
        except (InvalidSignature, ValueError):
            return False


@dataclass(frozen=True)
class ProposalAdmissionResult:
    """Result of full authorization and admission verification for a Stage 3 proposal."""
    admitted: bool
    is_dry_run: bool
    physical_fit_authorized: bool
    proposal_digest: str
    authorization_id: str
    candidate_count: int
    total_trials_budgeted: int
    total_effective_fold_fits: int
    reason: str


def verify_stage3_proposal_admission(
    envelope: Stage3ProposalEnvelope,
    policy: Stage3AuthorizationPolicy,
) -> ProposalAdmissionResult:
    """Verify cryptographic signature and scientific/operational authorization.
    
    INVARIANT: A valid cryptographic signature does not automatically imply operational authorization.
    """
    if not isinstance(envelope, Stage3ProposalEnvelope):
        raise Stage3ValidationError("envelope must be a Stage3ProposalEnvelope")
    if not isinstance(policy, Stage3AuthorizationPolicy):
        raise Stage3ValidationError("policy must be a Stage3AuthorizationPolicy")

    # Cryptographic verification
    if not envelope.verify_signature(policy):
        raise Stage3AdmissionRefused("Proposal envelope failed cryptographic signature verification or policy binding")

    # Operational authorization verification
    payload = envelope.payload
    if payload.get("schema_version") != _STAGE3_SCHEMA:
        raise Stage3ValidationError(f"Invalid proposal schema_version: {payload.get('schema_version')}")

    if payload.get("run_id") != policy.declared_run_id:
        raise Stage3ValidationError(f"Proposal run_id '{payload.get('run_id')}' does not match policy '{policy.declared_run_id}'")

    if not payload.get("is_dry_run"):
        raise Stage3AdmissionRefused("Proposal claims non-dry-run status, which is strictly prohibited")

    if payload.get("physical_fit_authorized"):
        raise Stage3AdmissionRefused("Proposal claims physical fit authorization, which is strictly prohibited")

    candidate_count = payload.get("candidate_count", 0)
    if candidate_count > policy.fit_budget.max_candidate_fits:
        raise Stage3ValidationError(f"candidate_count ({candidate_count}) exceeds budget ceiling ({policy.fit_budget.max_candidate_fits})")

    total_trials = payload.get("total_trials_budgeted", 0)
    if total_trials > policy.fit_budget.max_trials:
        raise Stage3ValidationError(f"total_trials_budgeted ({total_trials}) exceeds budget ceiling ({policy.fit_budget.max_trials})")

    total_effective_fold_fits = payload.get("total_effective_fold_fits", 0)
    if total_effective_fold_fits > policy.fit_budget.max_total_fold_fits:
        raise Stage3ValidationError(
            f"total_effective_fold_fits ({total_effective_fold_fits}) exceeds budget ceiling ({policy.fit_budget.max_total_fold_fits})"
        )

    return ProposalAdmissionResult(
        admitted=True,
        is_dry_run=True,
        physical_fit_authorized=False,
        proposal_digest=envelope.proposal_digest,
        authorization_id=policy.authorization_id,
        candidate_count=candidate_count,
        total_trials_budgeted=total_trials,
        total_effective_fold_fits=total_effective_fold_fits,
        reason="Cryptographic signature and dry-run pre-implementation invariants verified",
    )


def package_stage3_dry_run_proposal(
    policy: Stage3AuthorizationPolicy,
    task_spec: TaskSpec,
    provenance_contract: Stage3FoldProvenanceContract,
    candidate_specs: Sequence[Mapping[str, Any]],
    signer_private_key: Ed25519PrivateKey,
) -> Stage3ProposalEnvelope:
    """Package an immutable dry-run Stage 3 proposal.
    
    Zero operational execution or fitting occurs. Pure canonical packaging.
    """
    if not isinstance(policy, Stage3AuthorizationPolicy):
        raise Stage3ValidationError("policy must be a Stage3AuthorizationPolicy")
    if not isinstance(task_spec, TaskSpec):
        raise Stage3ValidationError("task_spec must be a TaskSpec")
    if not isinstance(provenance_contract, Stage3FoldProvenanceContract):
        raise Stage3ValidationError("provenance_contract must be a Stage3FoldProvenanceContract")
    if not candidate_specs:
        raise Stage3ValidationError("candidate_specs cannot be empty")

    if len(candidate_specs) > policy.fit_budget.max_candidate_fits:
        raise Stage3ValidationError(
            f"candidate_specs count ({len(candidate_specs)}) exceeds fit budget allowance ({policy.fit_budget.max_candidate_fits})"
        )

    if task_spec.target_column != policy.target_column:
        raise Stage3ValidationError(
            f"Target column mismatch: task specifies '{task_spec.target_column}', policy authorizes '{policy.target_column}'"
        )
    if provenance_contract.target_column != policy.target_column:
        raise Stage3ValidationError(
            f"Target column mismatch: provenance specifies '{provenance_contract.target_column}', policy authorizes '{policy.target_column}'"
        )

    # Validate signer private key matches policy pinned authorized signer public key
    signer_pub_hex = signer_private_key.public_key().public_bytes_raw().hex()
    if signer_pub_hex != policy.authorized_proposal_signer_public_key_hex:
        raise Stage3AdmissionRefused(
            f"Signer private key ({signer_pub_hex}) does not match policy authorized signer ({policy.authorized_proposal_signer_public_key_hex})"
        )

    # Validate candidates against budget, allowlist, and structure
    total_trials = 0
    total_effective_fold_fits = 0
    validated_candidates = []
    for c_idx, candidate in enumerate(candidate_specs):
        if not isinstance(candidate, Mapping):
            raise Stage3ValidationError(f"Candidate {c_idx} must be a Mapping, got {type(candidate).__name__}")

        c_id = candidate.get("candidate_id")
        if not isinstance(c_id, str) or not c_id.strip():
            raise Stage3ValidationError(f"Candidate {c_idx} missing valid 'candidate_id' string")

        est_name = candidate.get("estimator")
        if not est_name or est_name not in policy.allowed_estimators:
            raise Stage3AdmissionRefused(
                f"Candidate {c_idx} estimator '{est_name}' is not in authorized list: {policy.allowed_estimators}"
            )

        c_trials = candidate.get("trials", 1)
        if type(c_trials) is not int or c_trials <= 0:
            raise Stage3ValidationError(f"Candidate {c_idx} trials must be a positive integer, got {c_trials}")
        if c_trials > policy.fit_budget.max_trials:
            raise Stage3ValidationError(f"Candidate {c_idx} trials ({c_trials}) exceeds budget max_trials ({policy.fit_budget.max_trials})")
        total_trials += c_trials

        c_folds = candidate.get("folds", len(provenance_contract.folds))
        if type(c_folds) is not int or c_folds != len(provenance_contract.folds):
            raise Stage3ValidationError(
                f"Candidate {c_idx} fold count ({c_folds}) does not match provenance folds ({len(provenance_contract.folds)})"
            )
        if c_folds > policy.fit_budget.max_folds_per_candidate:
            raise Stage3ValidationError(
                f"Candidate {c_idx} fold count ({c_folds}) exceeds budget max_folds_per_candidate ({policy.fit_budget.max_folds_per_candidate})"
            )

        total_effective_fold_fits += (c_trials * c_folds)

        # Prohibit unauthorized flags inside candidates
        if candidate.get("allow_physical_fit") or candidate.get("execute_fit"):
            raise Stage3AdmissionRefused(f"Candidate {c_idx} attempted to set physical fitting flags")

        validated_candidates.append(to_primitive(candidate))

    if total_trials > policy.fit_budget.max_trials:
        raise Stage3ValidationError(
            f"Total candidate trials ({total_trials}) exceeds authorized budget ({policy.fit_budget.max_trials})"
        )

    if total_effective_fold_fits > policy.fit_budget.max_total_fold_fits:
        raise Stage3ValidationError(
            f"Total effective fold fits ({total_effective_fold_fits} = sum(trials * folds)) "
            f"exceeds authorized budget ({policy.fit_budget.max_total_fold_fits})"
        )

    proposal_payload = {
        "schema_version": _STAGE3_SCHEMA,
        "run_id": policy.declared_run_id,
        "authorization_digest": policy.digest,
        "task_digest": task_spec.digest,
        "budget_digest": policy.fit_budget.digest,
        "provenance_digest": provenance_contract.digest,
        "candidate_count": len(validated_candidates),
        "total_trials_budgeted": total_trials,
        "total_effective_fold_fits": total_effective_fold_fits,
        "candidates": validated_candidates,
        "is_dry_run": True,
        "physical_fit_authorized": False,
    }

    proposal_digest = canonical_digest(proposal_payload)
    signed_context = {
        "schema": _ENVELOPE_SCHEMA,
        "proposal_digest": proposal_digest,
        "signer_public_key_hex": signer_pub_hex,
        "authorization_digest": policy.digest,
        "payload": proposal_payload,
    }
    raw_signed_bytes = canonical_bytes(signed_context)
    sig = signer_private_key.sign(raw_signed_bytes).hex()

    return Stage3ProposalEnvelope(
        schema=_ENVELOPE_SCHEMA,
        proposal_digest=proposal_digest,
        payload=proposal_payload,
        signature_hex=sig,
        signer_public_key_hex=signer_pub_hex,
    )


def verify_signature_bit_flip_denial(envelope: Stage3ProposalEnvelope, policy: Stage3AuthorizationPolicy) -> bool:
    """Demonstrate that an exact 1-bit corruption in the Ed25519 signature fails verification."""
    original_sig = bytes.fromhex(envelope.signature_hex)
    # Flip bit 0 of the first byte
    tampered_sig = bytes([original_sig[0] ^ 0x01]) + original_sig[1:]
    tampered_envelope = Stage3ProposalEnvelope(
        schema=envelope.schema,
        proposal_digest=envelope.proposal_digest,
        payload=envelope.payload,
        signature_hex=tampered_sig.hex(),
        signer_public_key_hex=envelope.signer_public_key_hex,
    )
    return not tampered_envelope.verify_signature(policy)
