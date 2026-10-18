"""Vixana V6 Supervisor Synthetic Trial Authority.

STEP_ID: VIXANA_V6_D1_FIRST_EMPIRICAL_SYNTHETIC_FIT1
Architectural Invariants:
- Worker processes and untrusted callers cannot issue or modify approval.
- Run identity, synthetic fixture commitment, candidate identity, learner identity,
  environment, and strict execution ceilings are cryptographically bound.
- Tokens are signed using a supervisor-held HMAC-SHA256 secret.
- Replay prevention: tokens are strictly single-use and tracked in a fail-closed ledger.
- Real data, arbitrary models, and production activation remain strictly prohibited.
"""

from __future__ import annotations

from contextlib import contextmanager
import copy
import dataclasses
from dataclasses import dataclass, field
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import threading
import time
from typing import Any, Mapping, Protocol, runtime_checkable

from .canonical import canonical_digest, to_primitive
from .scientific_integrity import ScientificIntegrityError


@runtime_checkable
class ProductionAuthorityInterface(Protocol):
    """Mandatory typed interface for production trial authorities and adapters."""

    def verify_token(self, token_or_dict: Any) -> bool:
        ...

    def is_valid_supervisor_channel(self, channel: Any, required_origin: str | None = None) -> bool:
        ...

    def is_token_consumed(self, token_id: str) -> bool:
        ...

    def get_execution_binding_for_proposal(self, proposal_digest: str, fold_idx: int = 0) -> Any:
        ...

    def get_execution_binding(self, binding_digest: str) -> Any:
        ...

    def record_supervisor_launch(self, record: Any, *, channel: Any = None) -> None:
        ...

    def record_supervisor_completion(self, record: Any, *, channel: Any = None) -> None:
        ...

    def record_worker_launch(self, token_id: str, *args: Any, **kwargs: Any) -> None:
        ...

    def get_supervisor_launch(self, token_id_or_exec_id: str) -> Any:
        ...

    def get_supervisor_completion(self, token_id_or_digest: str) -> Any:
        ...

    def get_worker_receipt(self, worker_receipt_digest: str) -> Any:
        ...

    def get_consumed_token(self, token_id: str) -> Any:
        ...

    def mint_launch_grant(
        self,
        *,
        channel: Any,
        token_id: str,
        worker_request_digest: str,
        candidate_digest: str,
        fold_idx: int,
        unit_name: str,
        ttl_seconds: float = 30.0,
    ) -> Any:
        ...

    def verify_launch_grant(self, grant: Any) -> bool:
        ...



TRIAL_AUTHORITY_SCHEMA_VERSION = "vixana.v6.trial-authority/1.0"
AUTHORIZED_STEP_ID = "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1"
AUTHORIZED_SCOPE = "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY"
AUTHORIZED_STEP_IDS = {
    "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1",
    "VIXANA_V6_D2_LIVE_DECISION_TRACE_AND_MODEL_SEARCH1",
    "VIXANA_V6_D2_EVIDENCE_AUTHORITY_AND_D3_READINESS1",
    "VIXANA_V6_D2_DETERMINISTIC_ENGINE_QUALIFICATION1",
    "VIXANA_V6_D1_EMPIRICAL_INTEGRITY_AND_CHALLENGE1",
    "VIXANA_V6_D1_DATA_TO_MODEL_EMPIRICAL_INTEGRATION1",
    "VIXANA_V6_D1_EMPIRICAL_CV_AND_SELECTION1",
    "VIXANA_V6_D1_FIRST_EMPIRICAL_SYNTHETIC_FIT1",
}
AUTHORIZED_SCOPES = {
    "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY",
    "LIVE_DECISION_TRACE_AND_MODEL_SEARCH_TRIAL_ONLY",
    "EVIDENCE_AUTHORITY_AND_D3_READINESS_TRIAL_ONLY",
    "DETERMINISTIC_ENGINE_QUALIFICATION_TRIAL_ONLY",
    "EMPIRICAL_INTEGRITY_AND_CHALLENGE_TRIAL_ONLY",
    "DATA_TO_MODEL_EMPIRICAL_INTEGRATION_TRIAL_ONLY",
    "EMPIRICAL_CV_AND_SELECTION_TRIAL_ONLY",
    "SYNTHETIC_EMPIRICAL_FIT_TRIAL_ONLY",
}
# Physical fit is prohibited in engineering qualification milestones (including Closure 9).
# An empty set strictly enforces zero physical fits across all entry points.
AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT: set[str] = set()
# A future approval must pin exactly one new run directory in reviewed source.
# None prevents creating fresh ledgers to reset a native qualification ceiling.
STAGE2_AUTHORIZED_RUN_DIR: str | None = None
AUTHORIZED_FIXTURE_ID = "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1"
AUTHORIZED_FIXTURE_IDS = {
    "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1",
    "VIXANA_TRUSTED_FIXTURE_BINARY_V1",
    "VIXANA_TRUSTED_FIXTURE_NONLINEAR_INTERACTION_V1",
    "VIXANA_TRUSTED_FIXTURE_LINEAR_ADDITIVE_V1",
}
AUTHORIZED_LEARNER_ID = "logistic_regression"
AUTHORIZED_LEARNER_IDS = {"logistic_regression", "decision_tree"}

MAX_WORKER_MEMORY_BYTES = 192 * 1024 * 1024  # 192 MiB
MAX_AGGREGATE_MEMORY_BYTES = 256 * 1024 * 1024  # 256 MiB
MAX_DEADLINE_SECONDS = 15.0
MAX_FITS_PER_TRIAL = 1
MAX_EXPERIMENT_FITS_BY_STEP: Mapping[str, int] = {
    # Prepared Stage 2 identity is deliberately dormant: a later, separately
    # reviewed authorization candidate must explicitly raise this from zero.
    "VIXANA_V6_STAGE2_NATIVE_SCIENTIFIC_QUALIFICATION1": 0,
    "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1": 12,
    "VIXANA_V6_D2_LIVE_DECISION_TRACE_AND_MODEL_SEARCH1": 24,
    "VIXANA_V6_D2_EVIDENCE_AUTHORITY_AND_D3_READINESS1": 6,
    "VIXANA_V6_D2_DETERMINISTIC_ENGINE_QUALIFICATION1": 24,
    "VIXANA_V6_D1_EMPIRICAL_INTEGRITY_AND_CHALLENGE1": 12,
    "VIXANA_V6_D1_DATA_TO_MODEL_EMPIRICAL_INTEGRATION1": 12,
    "VIXANA_V6_D1_EMPIRICAL_CV_AND_SELECTION1": 6,
    "VIXANA_V6_D1_FIRST_EMPIRICAL_SYNTHETIC_FIT1": 1,
}
MAX_EXPERIMENT_FITS = 24
MAX_EXPERIMENT_DURATION_SECONDS = 240.0


class TrialAuthorityError(RuntimeError, ScientificIntegrityError):
    """Base exception for all trial authority failures."""


class ForgedTokenError(TrialAuthorityError):
    """Raised when token signature does not match supervisor secret."""


class ExpiredTokenError(TrialAuthorityError):
    """Raised when token has expired."""


class TokenReplayError(TrialAuthorityError):
    """Raised when an execution token is replayed."""


class ScopeViolationError(TrialAuthorityError):
    """Raised when token scope, limits, or bound identities violate authorization."""


@dataclass(frozen=True, slots=True)
class TrialExecutionToken:
    """Cryptographically authenticated, supervisor-signed token authorizing exactly one synthetic trial."""

    token_id: str
    trial_id: str
    step_id: str
    scope: str
    fixture_id: str
    content_commitment: str
    split_digest: str
    candidate_digest: str
    authorized_learner_id: str
    environment_digest: str
    max_worker_memory_bytes: int
    aggregate_memory_ceiling_bytes: int
    deadline_seconds: float
    max_fits: int
    issued_at: float
    expires_at: float
    signature: str
    fold_idx: int = 0
    worker_request_digest: str = ""
    feature_program_digest: str = ""
    schema_version: str = TRIAL_AUTHORITY_SCHEMA_VERSION

    def compute_signing_payload(self) -> bytes:
        payload = {
            "token_id": self.token_id,
            "trial_id": self.trial_id,
            "step_id": self.step_id,
            "scope": self.scope,
            "fixture_id": self.fixture_id,
            "content_commitment": self.content_commitment,
            "split_digest": self.split_digest,
            "candidate_digest": self.candidate_digest,
            "fold_idx": self.fold_idx,
            "worker_request_digest": self.worker_request_digest,
            "feature_program_digest": self.feature_program_digest,
            "authorized_learner_id": self.authorized_learner_id,
            "environment_digest": self.environment_digest,
            "max_worker_memory_bytes": self.max_worker_memory_bytes,
            "aggregate_memory_ceiling_bytes": self.aggregate_memory_ceiling_bytes,
            "deadline_seconds": self.deadline_seconds,
            "max_fits": self.max_fits,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "schema_version": self.schema_version,
        }
        canonical_str = canonical_digest(payload)
        return canonical_str.encode("utf-8")

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


class SyntheticTrialAuthority:
    """Supervisor-owned authority that issues, signs, and consumes single-use trial tokens.

    AUTHORIZATION SCOPE & TRUST ARCHITECTURE:
    - This authority operates strictly within the supervisor-to-worker process hierarchy.
    - Local supervisor HMAC keys ensure execution-request binding and token consumption integrity,
      preventing uncontained fits, unauthorized reuse, or token forgery by child processes.
    - LOCAL SUPERVISOR HMAC KEYS DO NOT CONSTITUTE OUT-OF-BAND OWNER AUTHORITY OR REAL DATA LICENSE.
    - Real datasets, production routes, and Stage 3 operations remain strictly prohibited.
    """

    def __init__(
        self,
        secret_key: bytes | None = None,
        ledger_path: Path | str | None = None,
        is_test_instance: bool = False,
    ) -> None:
        self._is_test_instance = bool(is_test_instance or (ledger_path is None))
        self._ledger_path = Path(ledger_path) if ledger_path is not None else None
        self._lock_path = Path(str(self._ledger_path) + ".lock") if self._ledger_path is not None else None

        if secret_key is not None:
            self._secret = secret_key
        elif self._ledger_path is not None:
            key_path = self._ledger_path.parent / ".trial_authority.key"
            if key_path.is_symlink():
                raise TrialAuthorityError(f"Symlink detected at authority key path {key_path}; refusing unsafe operation")
            if key_path.exists():
                try:
                    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                    fd = os.open(str(key_path), flags)
                    with os.fdopen(fd, "rb") as f:
                        self._secret = f.read()
                except Exception as exc:
                    raise TrialAuthorityError(f"Inaccessible authority secret at {key_path}: {exc}") from exc
            else:
                self._secret = secrets.token_bytes(32)
                try:
                    self._ledger_path.parent.mkdir(parents=True, exist_ok=True)
                    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
                    fd = os.open(str(key_path), flags, 0o600)
                    with os.fdopen(fd, "wb") as f:
                        f.write(self._secret)
                except FileExistsError:
                    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                    fd = os.open(str(key_path), flags)
                    with os.fdopen(fd, "rb") as f:
                        self._secret = f.read()
                except Exception as exc:
                    raise TrialAuthorityError(f"Failed to persist authority secret at {key_path}: {exc}") from exc
        else:
            self._secret = secrets.token_bytes(32)

        self._lock = threading.Lock()
        self._consumed_token_ids: set[str] = set()
        self._consumed_trial_ids: set[str] = set()
        self._consumed_fold_keys: set[tuple[str, str, int, str]] = set()
        self._consumption_records: list[dict[str, Any]] = []
        self._supervisor_launches: dict[str, Any] = {}
        self._supervisor_completions: dict[str, Any] = {}
        self._worker_receipts: dict[str, Any] = {}
        self._execution_bindings: dict[Any, Any] = {}
        if self._ledger_path is not None:
            with self._file_lock():
                self._load_ledger()

    @contextmanager
    def _file_lock(self):
        if self._lock_path is None:
            yield
            return
        if self._lock_path.is_symlink():
            raise TrialAuthorityError(f"Symlink detected at authority lock path {self._lock_path}; refusing unsafe operation")
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_fd = None
        try:
            flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
            lock_fd = os.open(str(self._lock_path), flags, 0o600)
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            yield
        finally:
            if lock_fd is not None:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                    os.close(lock_fd)
                except Exception:
                    pass

    def _load_ledger(self) -> None:
        if self._ledger_path is None or not self._ledger_path.exists():
            return
        if self._ledger_path.is_symlink():
            raise TrialAuthorityError(f"Symlink detected at authority ledger path {self._ledger_path}; refusing unsafe operation")
        try:
            with open(self._ledger_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as exc:
            raise TrialAuthorityError(
                f"Trial authority durable ledger is corrupted at {self._ledger_path}: {exc}"
            ) from exc
        except (OSError, PermissionError) as exc:
            raise TrialAuthorityError(
                f"Trial authority durable ledger is inaccessible at {self._ledger_path}: {exc}"
            ) from exc

        if not isinstance(data, dict) or "consumed" not in data or not isinstance(data["consumed"], list):
            raise TrialAuthorityError(
                f"Trial authority durable ledger at {self._ledger_path} has invalid schema (expected dict with 'consumed' list)"
            )

        self._consumed_token_ids.clear()
        self._consumed_trial_ids.clear()
        self._consumed_fold_keys.clear()
        self._consumption_records.clear()

        for rec in data["consumed"]:
            if not isinstance(rec, dict) or "token_id" not in rec or "trial_id" not in rec:
                raise TrialAuthorityError(
                    f"Corrupt record in trial authority ledger at {self._ledger_path}: {rec!r}"
                )
            self._consumed_token_ids.add(rec["token_id"])
            self._consumed_trial_ids.add(rec["trial_id"])
            step_id = rec.get("step_id", "VIXANA_V6_D2_DETERMINISTIC_ENGINE_QUALIFICATION1")
            if "candidate_digest" in rec and "fold_idx" in rec:
                self._consumed_fold_keys.add((
                    rec.get("fixture_id", ""),
                    rec["candidate_digest"],
                    int(rec["fold_idx"]),
                    step_id,
                ))
            self._consumption_records.append(rec)

    def _persist_ledger(self) -> None:
        if self._ledger_path is None:
            return
        if self._ledger_path.is_symlink():
            raise TrialAuthorityError(f"Symlink detected at authority ledger path {self._ledger_path}; refusing unsafe operation")
        try:
            self._ledger_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._ledger_path.parent / f"{self._ledger_path.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}"
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(str(tmp_path), flags, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"consumed": self._consumption_records}, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self._ledger_path)
        except Exception as exc:
            raise TrialAuthorityError(
                f"Failed to atomically persist trial authority durable ledger to {self._ledger_path}: {exc}"
            ) from exc

    def issue_token(
        self,
        *,
        trial_id: str,
        fixture_id: str,
        content_commitment: str,
        split_digest: str,
        candidate_digest: str,
        authorized_learner_id: str = AUTHORIZED_LEARNER_ID,
        fold_idx: int = 0,
        worker_request_digest: str = "",
        feature_program_digest: str = "",
        environment_digest: str = "DEFAULT_ENV",
        step_id: str = AUTHORIZED_STEP_ID,
        scope: str = AUTHORIZED_SCOPE,
        max_worker_memory_bytes: int = MAX_WORKER_MEMORY_BYTES,
        aggregate_memory_ceiling_bytes: int = MAX_AGGREGATE_MEMORY_BYTES,
        deadline_seconds: float = MAX_DEADLINE_SECONDS,
        max_fits: int = MAX_FITS_PER_TRIAL,
        validity_seconds: float = 300.0,
    ) -> TrialExecutionToken:
        """Issues an authenticated, HMAC-signed execution token."""
        if step_id not in AUTHORIZED_STEP_IDS:
            raise ScopeViolationError(f"step_id {step_id!r} not in {AUTHORIZED_STEP_IDS}")
        if scope not in AUTHORIZED_SCOPES:
            raise ScopeViolationError(f"scope {scope!r} not in {AUTHORIZED_SCOPES}")
        if fixture_id not in AUTHORIZED_FIXTURE_IDS:
            raise ScopeViolationError(f"fixture_id {fixture_id!r} not in {AUTHORIZED_FIXTURE_IDS}")
        if not worker_request_digest or not isinstance(worker_request_digest, str) or not worker_request_digest.strip():
            raise ScopeViolationError("worker_request_digest must be a non-empty canonical digest")
        if authorized_learner_id not in AUTHORIZED_LEARNER_IDS:
            raise ScopeViolationError(f"authorized_learner_id {authorized_learner_id!r} not in {AUTHORIZED_LEARNER_IDS}")
        if fold_idx not in (0, 1, 2):
            raise ScopeViolationError(f"fold_idx {fold_idx} not in (0, 1, 2)")
        if max_worker_memory_bytes > MAX_WORKER_MEMORY_BYTES:
            raise ScopeViolationError(f"max_worker_memory_bytes {max_worker_memory_bytes} > {MAX_WORKER_MEMORY_BYTES}")
        if aggregate_memory_ceiling_bytes > MAX_AGGREGATE_MEMORY_BYTES:
            raise ScopeViolationError(f"aggregate_memory_ceiling_bytes {aggregate_memory_ceiling_bytes} > {MAX_AGGREGATE_MEMORY_BYTES}")
        if deadline_seconds > MAX_DEADLINE_SECONDS:
            raise ScopeViolationError(f"deadline_seconds {deadline_seconds} > {MAX_DEADLINE_SECONDS}")
        if max_fits > MAX_FITS_PER_TRIAL:
            raise ScopeViolationError(f"max_fits {max_fits} > {MAX_FITS_PER_TRIAL}")

        token_id = f"tok_{secrets.token_hex(16)}"
        now = time.time()
        expires_at = now + validity_seconds

        unsigned_token = TrialExecutionToken(
            token_id=token_id,
            trial_id=trial_id,
            step_id=step_id,
            scope=scope,
            fixture_id=fixture_id,
            content_commitment=content_commitment,
            split_digest=split_digest,
            candidate_digest=candidate_digest,
            authorized_learner_id=authorized_learner_id,
            environment_digest=environment_digest,
            max_worker_memory_bytes=max_worker_memory_bytes,
            aggregate_memory_ceiling_bytes=aggregate_memory_ceiling_bytes,
            deadline_seconds=deadline_seconds,
            max_fits=max_fits,
            issued_at=now,
            expires_at=expires_at,
            signature="",
            fold_idx=fold_idx,
            worker_request_digest=worker_request_digest,
            feature_program_digest=feature_program_digest,
        )

        sig = hmac.new(self._secret, unsigned_token.compute_signing_payload(), hashlib.sha256).hexdigest()

        return dataclasses.replace(unsigned_token, signature=sig)

    def verify_signature(self, token: TrialExecutionToken) -> bool:
        """Verifies HMAC signature of token using supervisor private key."""
        expected_sig = hmac.new(self._secret, token.compute_signing_payload(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(token.signature, expected_sig)

    def verify_token_dict(self, token_dict: dict[str, Any]) -> bool:
        """Verifies cryptographic HMAC signature of raw authorization token dictionary."""
        if not isinstance(token_dict, dict):
            return False
        try:
            tok = TrialExecutionToken(
                token_id=str(token_dict.get("token_id", "")),
                trial_id=str(token_dict.get("trial_id", "")),
                step_id=str(token_dict.get("step_id", "")),
                scope=str(token_dict.get("scope", "")),
                fixture_id=str(token_dict.get("fixture_id", "")),
                content_commitment=str(token_dict.get("content_commitment", "")),
                split_digest=str(token_dict.get("split_digest", "")),
                candidate_digest=str(token_dict.get("candidate_digest", "")),
                authorized_learner_id=str(token_dict.get("authorized_learner_id", "")),
                environment_digest=str(token_dict.get("environment_digest", "")),
                max_worker_memory_bytes=int(token_dict.get("max_worker_memory_bytes", 0)),
                aggregate_memory_ceiling_bytes=int(token_dict.get("aggregate_memory_ceiling_bytes", 0)),
                deadline_seconds=float(token_dict.get("deadline_seconds", 0.0)),
                max_fits=int(token_dict.get("max_fits", 1)),
                issued_at=float(token_dict.get("issued_at", 0.0)),
                expires_at=float(token_dict.get("expires_at", 0.0)),
                signature=str(token_dict.get("signature", "")),
                fold_idx=int(token_dict.get("fold_idx", 0)),
                worker_request_digest=str(token_dict.get("worker_request_digest", "")),
                feature_program_digest=str(token_dict.get("feature_program_digest", "")),
                schema_version=str(token_dict.get("schema_version", TRIAL_AUTHORITY_SCHEMA_VERSION)),
            )
            return self.verify_signature(tok)
        except Exception:
            return False

    def verify_token(self, token_or_dict: Any) -> bool:
        """Unified permit verification for either TrialExecutionToken or raw dict."""
        if isinstance(token_or_dict, TrialExecutionToken):
            return self.verify_signature(token_or_dict)
        if isinstance(token_or_dict, dict):
            return self.verify_token_dict(token_or_dict)
        return False

    def is_valid_supervisor_channel(self, channel: Any, required_origin: str | None = None) -> bool:
        """Validates supervisor channel capability object."""
        if not hasattr(channel, "supervisor_origin"):
            return False
        origin = getattr(channel, "supervisor_origin", "")
        if required_origin and origin != required_origin:
            return False
        from .bounded_improvement_controller import APPROVED_SUPERVISOR_ORIGINS
        return origin in APPROVED_SUPERVISOR_ORIGINS

    @property
    def is_test_authority(self) -> bool:
        return self._is_test_instance

    def validate_and_consume(
        self,
        token: TrialExecutionToken,
        *,
        trial_id: str,
        fixture_id: str,
        content_commitment: str,
        split_digest: str,
        candidate_digest: str,
        learner_id: str,
        environment_digest: str,
        fold_idx: int = 0,
        worker_request_digest: str = "",
        feature_program_digest: str = "",
    ) -> None:
        """Validates all bound fields, authenticates signature, and atomically consumes token."""
        # 1. Signature check
        if not self.verify_signature(token):
            raise ForgedTokenError(f"TrialExecutionToken {token.token_id!r} has invalid HMAC signature")

        # 2. Expiration check
        now = time.time()
        if now > token.expires_at:
            raise ExpiredTokenError(f"TrialExecutionToken {token.token_id!r} expired at {token.expires_at} (now {now})")

        # 3. Scope & step validation
        if token.scope not in AUTHORIZED_SCOPES:
            raise ScopeViolationError(f"Token scope {token.scope!r} not in {AUTHORIZED_SCOPES}")
        if token.step_id not in AUTHORIZED_STEP_IDS:
            raise ScopeViolationError(f"Token step_id {token.step_id!r} not in {AUTHORIZED_STEP_IDS}")

        # 4. Identity bindings
        if token.trial_id != trial_id:
            raise ScopeViolationError(f"trial_id mismatch: {token.trial_id!r} != {trial_id!r}")
        if token.fixture_id not in AUTHORIZED_FIXTURE_IDS or token.fixture_id != fixture_id:
            raise ScopeViolationError(f"fixture_id mismatch or unauthorized: {token.fixture_id!r} != {fixture_id!r}")
        if token.content_commitment != content_commitment:
            raise ScopeViolationError(f"content_commitment mismatch: {token.content_commitment!r} != {content_commitment!r}")
        if token.split_digest != split_digest:
            raise ScopeViolationError(f"split_digest mismatch: {token.split_digest!r} != {split_digest!r}")
        if token.candidate_digest != candidate_digest:
            raise ScopeViolationError(f"candidate_digest mismatch: {token.candidate_digest!r} != {candidate_digest!r}")
        if token.authorized_learner_id != learner_id:
            raise ScopeViolationError(f"learner_id mismatch: {token.authorized_learner_id!r} != {learner_id!r}")
        if token.environment_digest != environment_digest:
            raise ScopeViolationError(f"environment_digest mismatch: {token.environment_digest!r} != {environment_digest!r}")
        if token.fold_idx != fold_idx:
            raise ScopeViolationError(f"fold_idx mismatch: {token.fold_idx} != {fold_idx}")
        if not token.worker_request_digest:
            raise ScopeViolationError("Token must contain a non-empty worker_request_digest")
        if not worker_request_digest:
            raise ScopeViolationError("Provided worker_request_digest must be non-empty")
        if token.worker_request_digest != worker_request_digest:
            raise ScopeViolationError(
                f"worker_request_digest mismatch: expected {token.worker_request_digest!r}, got {worker_request_digest!r}"
            )
        if token.feature_program_digest and feature_program_digest and token.feature_program_digest != feature_program_digest:
            raise ScopeViolationError(
                f"feature_program_digest mismatch: {token.feature_program_digest!r} != {feature_program_digest!r}"
            )

        # 5. Limits enforcement
        if token.max_worker_memory_bytes > MAX_WORKER_MEMORY_BYTES:
            raise ScopeViolationError(f"Worker memory {token.max_worker_memory_bytes} exceeds {MAX_WORKER_MEMORY_BYTES}")
        if token.deadline_seconds > MAX_DEADLINE_SECONDS:
            raise ScopeViolationError(f"Deadline {token.deadline_seconds} exceeds {MAX_DEADLINE_SECONDS}")
        if token.max_fits > MAX_FITS_PER_TRIAL:
            raise ScopeViolationError(f"Max fits {token.max_fits} exceeds {MAX_FITS_PER_TRIAL}")

        # 6. Atomic check-and-consume under both in-process lock and durable file lock
        with self._lock:
            with self._file_lock():
                if self._ledger_path is not None:
                    # Reload latest state to synchronize across concurrent supervisor processes
                    self._load_ledger()

                if token.token_id in self._consumed_token_ids:
                    raise TokenReplayError(f"TrialExecutionToken {token.token_id!r} has already been consumed (replay prevented)")
                
                fold_key = (token.fixture_id, token.candidate_digest, token.fold_idx, token.step_id)
                if fold_key in self._consumed_fold_keys:
                    raise TokenReplayError(
                        f"Candidate {token.candidate_digest[:12]} fold {token.fold_idx} on fixture {token.fixture_id} for step {token.step_id} has already consumed a token (replay prevented)"
                    )

                step_fits = sum(1 for r in self._consumption_records if r.get("step_id", "VIXANA_V6_D2_DETERMINISTIC_ENGINE_QUALIFICATION1") == token.step_id)
                step_limit = MAX_EXPERIMENT_FITS_BY_STEP.get(token.step_id, MAX_EXPERIMENT_FITS)
                if step_fits >= step_limit:
                    raise ScopeViolationError(
                        f"Experiment fit budget exceeded for step {token.step_id}: {step_fits} >= {step_limit}"
                    )

                self._consumed_token_ids.add(token.token_id)
                self._consumed_trial_ids.add(token.trial_id)
                self._consumed_fold_keys.add(fold_key)
                self._consumption_records.append({
                    "token_id": token.token_id,
                    "trial_id": token.trial_id,
                    "step_id": token.step_id,
                    "scope": token.scope,
                    "consumed_at": now,
                    "candidate_digest": token.candidate_digest,
                    "fold_idx": token.fold_idx,
                    "worker_request_digest": token.worker_request_digest,
                    "fixture_id": token.fixture_id,
                    "feature_program_digest": token.feature_program_digest,
                })
                self._persist_ledger()

    def is_consumed(self, token_id: str) -> bool:
        with self._lock:
            with self._file_lock():
                if self._ledger_path is not None and self._ledger_path.exists():
                    self._load_ledger()
                return token_id in self._consumed_token_ids

    def is_token_consumed(self, token_id: str) -> bool:
        """Alias for is_consumed satisfying ProductionAuthorityInterface."""
        return self.is_consumed(token_id)

    def mint_launch_grant(
        self,
        *,
        channel: Any,
        token_id: str,
        worker_request_digest: str,
        candidate_digest: str,
        fold_idx: int,
        unit_name: str,
        ttl_seconds: float = 30.0,
    ) -> Any:
        """Mints a cryptographically signed SupervisorLaunchGrant for modeling_worker_child."""
        from .bounded_improvement_controller import SupervisorLaunchGrant
        origin = getattr(channel, "supervisor_origin", "vixana.v6.cgroup-executor")
        now = time.time()
        grant = SupervisorLaunchGrant(
            grant_id=f"grant_{token_id[:12]}_{secrets.token_hex(8)}",
            token_id=token_id,
            worker_request_digest=worker_request_digest,
            candidate_digest=candidate_digest,
            fold_idx=fold_idx,
            supervisor_origin=origin,
            unit_name=unit_name,
            issued_at=now,
            expires_at=now + ttl_seconds,
            signature="",
        )
        signature = hmac.new(self._secret, grant.compute_signing_payload(), hashlib.sha256).hexdigest()
        return dataclasses.replace(grant, signature=signature)

    def verify_launch_grant(self, grant: Any) -> bool:
        """Verifies HMAC signature and validity of a SupervisorLaunchGrant."""
        from .bounded_improvement_controller import SupervisorLaunchGrant
        if not isinstance(grant, SupervisorLaunchGrant):
            if isinstance(grant, dict):
                try:
                    grant = SupervisorLaunchGrant(
                        grant_id=str(grant.get("grant_id", "")),
                        token_id=str(grant.get("token_id", "")),
                        worker_request_digest=str(grant.get("worker_request_digest", "")),
                        candidate_digest=str(grant.get("candidate_digest", "")),
                        fold_idx=int(grant.get("fold_idx", 0)),
                        supervisor_origin=str(grant.get("supervisor_origin", "")),
                        unit_name=str(grant.get("unit_name", "")),
                        issued_at=float(grant.get("issued_at", 0.0)),
                        expires_at=float(grant.get("expires_at", 0.0)),
                        schema_version=str(grant.get("schema_version", "")),
                        signature=str(grant.get("signature", "")),
                    )
                except Exception:
                    return False
            else:
                return False
        if not grant.issued_at <= time.time() < grant.expires_at:
            return False
        return grant.verify(self._secret)

    def get_consumed_token(self, token_id: str) -> dict[str, Any] | None:
        """Looks up a consumed token record by token_id."""
        with self._lock:
            with self._file_lock():
                if self._ledger_path is not None and self._ledger_path.exists():
                    self._load_ledger()
                for rec in self._consumption_records:
                    if rec.get("token_id") == token_id:
                        return dict(rec)
                if token_id in self._consumed_token_ids:
                    return {"token_id": token_id, "is_consumed": True}
                return None

    def record_supervisor_launch(self, record: Any, *, channel: Any = None) -> None:
        token_id = getattr(record, "token_id", None)
        if token_id:
            self._supervisor_launches[token_id] = record
            exec_id = getattr(record, "execution_id", None)
            if exec_id:
                self._supervisor_launches[exec_id] = record

    def record_supervisor_completion(self, record: Any, *, channel: Any = None) -> None:
        token_id = getattr(record, "token_id", None)
        if token_id:
            self._supervisor_completions[token_id] = record
            c_digest = getattr(record, "completion_digest", None)
            if c_digest:
                self._supervisor_completions[c_digest] = record

    def record_worker_launch(self, token_id: str, *args: Any, **kwargs: Any) -> None:
        pass

    def get_supervisor_launch(self, token_id_or_exec_id: str) -> Any:
        return self._supervisor_launches.get(token_id_or_exec_id)

    def get_supervisor_completion(self, token_id_or_digest: str) -> Any:
        return self._supervisor_completions.get(token_id_or_digest)

    def get_worker_receipt(self, worker_receipt_digest: str) -> Any:
        return self._worker_receipts.get(worker_receipt_digest)

    def get_execution_binding_for_proposal(self, proposal_digest: str, fold_idx: int = 0) -> Any:
        return self._execution_bindings.get((proposal_digest, fold_idx))

    def get_execution_binding(self, binding_digest: str) -> Any:
        return self._execution_bindings.get(binding_digest)

    @property
    def consumed_tokens(self) -> set[str]:
        with self._lock:
            with self._file_lock():
                if self._ledger_path is not None and self._ledger_path.exists():
                    self._load_ledger()
                return set(self._consumed_token_ids)

    @property
    def consumption_records(self) -> list[dict[str, Any]]:
        with self._lock:
            with self._file_lock():
                if self._ledger_path is not None and self._ledger_path.exists():
                    self._load_ledger()
                return list(self._consumption_records)

    def reset_for_tests(self) -> None:
        """Resets authority state ONLY for isolated test instances. Active authorities refuse reset."""
        if not self._is_test_instance:
            raise TrialAuthorityError(
                "Cannot reset active persistent trial authority. "
                "reset_for_tests() is strictly forbidden on non-isolated persistent authority."
            )
        with self._lock:
            with self._file_lock():
                self._consumed_token_ids.clear()
                self._consumed_trial_ids.clear()
                self._consumed_fold_keys.clear()
                self._consumption_records.clear()
                if self._ledger_path and self._ledger_path.exists():
                    try:
                        self._ledger_path.unlink()
                    except Exception:
                        pass
                if self._ledger_path:
                    key_path = self._ledger_path.parent / ".trial_authority.key"
                    if key_path.exists():
                        try:
                            key_path.unlink()
                        except Exception:
                            pass
                # NOTE: NEVER unlink self._lock_path to avoid races with concurrent processes!


# A durable authority must be constructed explicitly by an authorized supervisor.
# Importing this module must never read/create a key or ledger.
DEFAULT_DURABLE_LEDGER_PATH = Path("artifacts/durable_trial_ledger.json")


class _LazyLegacyTrialAuthority:
    """Preserve historical explicit callers without creating authority on import.

    This compatibility object is not accepted by coordinator admission as a
    grant. Its first actual use retains the historical persistent authority
    behavior, so legacy scripts still require their existing execution gates.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._instance: SyntheticTrialAuthority | None = None

    def __getattr__(self, name: str) -> Any:
        with self._lock:
            if self._instance is None:
                self._instance = SyntheticTrialAuthority(
                    ledger_path=DEFAULT_DURABLE_LEDGER_PATH,
                    is_test_instance=False,
                )
            instance = self._instance
        return getattr(instance, name)


GLOBAL_TRIAL_AUTHORITY = _LazyLegacyTrialAuthority()
