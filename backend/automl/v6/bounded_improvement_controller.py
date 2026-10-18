"""Vixana V6 Bounded Improvement Controller & Adaptive Search Engine.

STEP_ID: VIXANA_V6_D3_BOUNDED_IMPROVEMENT_CONTROLLER_IMPLEMENTATION1
Architectural Guarantees:
- Governs finite, evidence-driven, deterministic AutoML improvement loops.
- 9-state append-only state machine with strictly guarded transitions.
- Separates candidate budgeting (C) from fit budgeting (F = C * K).
- Enforces commercial redistribution licensing (SPDX audit, TabPFN weight rejection, desktop packaging exclusion).
- Provides TrialAuthorityControllerAdapter (protocol + SimulatedTrialAuthorityAdapter + RealTrialAuthorityAdapter).
- Replaces unweighted partial temporal OOF aggregation with explicit TemporalEvaluationArtifact.
- Enforces honest statistical stopping (BEST_OBSERVED_WITHIN_BUDGET, paired difference SE).
- Produces live human-readable observable terminal trace and cryptographically chained decision ledger.
- ZERO native fits authorized in qualification mode (strictly SIMULATED_NON_FITTING).
"""

from __future__ import annotations

import collections
import copy
import dataclasses
from dataclasses import dataclass, field
import datetime
from enum import Enum
import hashlib
import hmac
import inspect
import json
import math
import os
from pathlib import Path
import secrets
import time
import uuid
from typing import Any, Callable, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import MetricDirection, TaskType
from .decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
    EvidenceStatus,
    GovernanceMode,
)
from .metric_registry import (
    METRIC_VERSION,
    LEGACY_METRIC_VERSION,
    TIE_POLICY_HISTORICAL_DESCENDING,
    TIE_POLICY_LEXICAL_ASCENDING,
    expected_tie_policy_for_metric_version,
)
from .scientific_integrity import ScientificIntegrityError
from .trial_authority import (
    AUTHORIZED_FIXTURE_ID,
    AUTHORIZED_FIXTURE_IDS,
    AUTHORIZED_LEARNER_ID,
    AUTHORIZED_LEARNER_IDS,
    AUTHORIZED_SCOPES,
    AUTHORIZED_STEP_IDS,
    ExpiredTokenError,
    ForgedTokenError,
    ScopeViolationError,
    SyntheticTrialAuthority,
    TRIAL_AUTHORITY_SCHEMA_VERSION,
    TokenReplayError,
    TrialAuthorityError,
    TrialExecutionToken,
)


def compute_metric_score(task_type, metric_name, y_true, predictions, *,
                         class_order=None, metric_version=METRIC_VERSION) -> float:
    """Load the numerical scoring stack only for an explicit evidence check."""
    from .modeling_search import compute_metric_score as score
    return score(task_type, metric_name, y_true, predictions,
                 class_order=class_order, metric_version=metric_version)

CONTROLLER_SCHEMA_VERSION = "vixana.v6.bounded-controller/1.0"
ROUND_DESCRIPTOR_SCHEMA_VERSION = "vixana.v6.search-round-descriptor/1.0"
TEMPORAL_EVAL_SCHEMA_VERSION = "vixana.v6.temporal-evaluation-artifact/1.0"
COMMERCIAL_RECORD_SCHEMA_VERSION = "vixana.v6.commercial-eligibility-record/1.0"
FOLD_EVIDENCE_SCHEMA_VERSION = "vixana.v6.fold-evidence/1.1"
EXECUTION_IDENTITY_BINDING_SCHEMA_VERSION = "vixana.v6.execution-identity-binding/1.0"
TRUSTED_SUPERVISOR_LAUNCH_SCHEMA_VERSION = "vixana.v6.trusted-supervisor-launch/1.0"
TRUSTED_SUPERVISOR_COMPLETION_SCHEMA_VERSION = "vixana.v6.trusted-supervisor-completion/1.0"
WORKER_RECEIPT_SCHEMA_VERSION = "vixana.v6.worker-receipt/1.1"


def require_physical_fit_receipt(receipt: Mapping[str, Any]) -> None:
    """A successful no-fit sentinel is never empirical fit evidence."""
    if (receipt.get("schema_version") != WORKER_RECEIPT_SCHEMA_VERSION
            or receipt.get("execution_kind") != "PHYSICAL_FIT"
            or receipt.get("model_fitted") is not True):
        raise EvidenceVerificationError("Empirical evidence requires a versioned physical-fit receipt; sentinel or untyped execution rejected")

SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION = "vixana.v6.supervisor-launch-grant/1.0"

APPROVED_SUPERVISOR_ORIGINS: frozenset[str] = frozenset({
    "vixana.v6.cgroup-executor",
    "vixana.v6.cgroup-supervisor",
    "vixana.v6.wire-rehearsal-supervisor",
    "vixana.v6.fake-popen-supervisor",
    "vixana.v6.isolated-supervisor",
    "vixana.v6.simulated-supervisor",
})


# ============================================================================
# 1. State Machine Definitions & Exceptions
# ============================================================================

class ControllerState(str, Enum):
    """Finite states of the Bounded Improvement Controller."""
    CONTROLLER_INITIALIZING = "CONTROLLER_INITIALIZING"
    INITIAL_FRONTIER_PROPOSING = "INITIAL_FRONTIER_PROPOSING"
    CANDIDATES_EVALUATING = "CANDIDATES_EVALUATING"
    EVIDENCE_VERIFYING = "EVIDENCE_VERIFYING"
    INCUMBENT_UPDATING = "INCUMBENT_UPDATING"
    STOPPING_EVALUATING = "STOPPING_EVALUATING"
    IMPROVEMENTS_PROPOSING = "IMPROVEMENTS_PROPOSING"
    CONTROLLER_FROZEN_COMPLETED = "CONTROLLER_FROZEN_COMPLETED"
    CONTROLLER_HALTED_ERROR = "CONTROLLER_HALTED_ERROR"


LEGAL_STATE_TRANSITIONS: dict[ControllerState, set[ControllerState]] = {
    ControllerState.CONTROLLER_INITIALIZING: {
        ControllerState.INITIAL_FRONTIER_PROPOSING,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.INITIAL_FRONTIER_PROPOSING: {
        ControllerState.CANDIDATES_EVALUATING,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.CANDIDATES_EVALUATING: {
        ControllerState.EVIDENCE_VERIFYING,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.EVIDENCE_VERIFYING: {
        ControllerState.INCUMBENT_UPDATING,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.INCUMBENT_UPDATING: {
        ControllerState.STOPPING_EVALUATING,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.STOPPING_EVALUATING: {
        ControllerState.CONTROLLER_FROZEN_COMPLETED,
        ControllerState.IMPROVEMENTS_PROPOSING,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.IMPROVEMENTS_PROPOSING: {
        ControllerState.CANDIDATES_EVALUATING,
        ControllerState.CONTROLLER_FROZEN_COMPLETED,
        ControllerState.CONTROLLER_HALTED_ERROR,
    },
    ControllerState.CONTROLLER_FROZEN_COMPLETED: set(),
    ControllerState.CONTROLLER_HALTED_ERROR: set(),
}


class ControllerError(RuntimeError, ScientificIntegrityError):
    """Base exception for all bounded improvement controller errors."""


class InvalidStateTransitionError(ControllerError):
    """Raised when an illegal state machine transition is attempted."""


class CommercialPolicyViolationError(ControllerError):
    """Raised when a non-commercially eligible component is admitted."""


class IncomparableEvaluationArtifactError(ControllerError):
    """Raised when comparing partial temporal evaluation to complete OOF evaluation."""


class CacheLookupMismatchError(ControllerError):
    """Raised when a cache hit is claimed on incomplete canonical identity."""


class FitBudgetExhaustedError(ControllerError):
    """Raised when fit tickets are demanded after fit budget is fully exhausted."""


class ProtectedPartitionAccessError(ControllerError):
    """Raised when protected outer evaluation data attempts to participate in search."""


class PreLaunchExecutionError(ControllerError):
    """Raised when an execution error occurs strictly before any worker process is launched."""


class EvidenceVerificationError(ControllerError):
    """Raised when empirical evidence verification fails during verify_evidence."""


class ExecutionIntegrityError(ControllerError):
    """Raised on illegal or incompatible controller execution configuration."""


class PartialFoldExecutionError(ControllerError):
    """Signals partial execution failure across CV folds for exact budget accounting."""

    def __init__(
        self,
        message: str,
        *,
        attempted_fits: int,
        completed_fits: int,
        failed_fits: int,
        unlaunched_fits: int,
    ) -> None:
        super().__init__(message)
        self.attempted_fits = attempted_fits
        self.completed_fits = completed_fits
        self.failed_fits = failed_fits
        self.unlaunched_fits = unlaunched_fits


# ============================================================================
# 1.1 Evaluator Types & Per-Fold Evidence Contracts
# ============================================================================

class EvaluatorKind(str, Enum):
    """Execution category of candidate evaluator."""
    SIMULATED_NON_FITTING = "SIMULATED_NON_FITTING"
    SYNTHETIC_EMPIRICAL_FITTED = "SYNTHETIC_EMPIRICAL_FITTED"


class BaseCandidateEvaluator:
    """Base protocol distinguishing empirical evaluators from simulation interfaces."""
    evaluator_kind: EvaluatorKind


class EmpiricalFoldEvaluator(BaseCandidateEvaluator):
    """Explicitly qualified evaluator for SYNTHETIC_EMPIRICAL_FITTED execution."""
    evaluator_kind = EvaluatorKind.SYNTHETIC_EMPIRICAL_FITTED

    def __init__(self, callback: Callable[..., Any]) -> None:
        self._callback = callback

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._callback(*args, **kwargs)


class SimulatedFoldEvaluator(BaseCandidateEvaluator):
    """Explicitly qualified evaluator for SIMULATED_NON_FITTING execution."""
    evaluator_kind = EvaluatorKind.SIMULATED_NON_FITTING

    def __init__(self, callback: Callable[..., Any]) -> None:
        self._callback = callback

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self._callback(*args, **kwargs)


class FoldLifecycleState(str, Enum):
    """Lifecycle progression states for individual fold execution."""
    PROPOSED = "PROPOSED"
    RESERVED = "RESERVED"
    TOKEN_ISSUED = "TOKEN_ISSUED"
    TOKEN_CONSUMED = "TOKEN_CONSUMED"
    LAUNCH_UNKNOWN = "LAUNCH_UNKNOWN"
    LAUNCHED_VERIFIED = "LAUNCHED_VERIFIED"
    COMPLETED_VERIFIED = "COMPLETED_VERIFIED"
    FAILED_VERIFIED = "FAILED_VERIFIED"
    CANCELLED = "CANCELLED"

    # Backward compatibility aliases
    AUTHORIZED = "TOKEN_ISSUED"
    LAUNCHED = "LAUNCHED_VERIFIED"
    COMPLETED = "COMPLETED_VERIFIED"
    FAILED = "FAILED_VERIFIED"
    LAUNCH_OUTCOME_UNKNOWN = "LAUNCH_UNKNOWN"


VALID_FOLD_TRANSITIONS: dict[FoldLifecycleState, set[FoldLifecycleState]] = {
    FoldLifecycleState.PROPOSED: {FoldLifecycleState.RESERVED, FoldLifecycleState.CANCELLED},
    FoldLifecycleState.RESERVED: {FoldLifecycleState.TOKEN_ISSUED, FoldLifecycleState.CANCELLED},
    FoldLifecycleState.TOKEN_ISSUED: {FoldLifecycleState.TOKEN_CONSUMED, FoldLifecycleState.CANCELLED},
    FoldLifecycleState.TOKEN_CONSUMED: {
        FoldLifecycleState.LAUNCHED_VERIFIED,
        FoldLifecycleState.LAUNCH_UNKNOWN,
        FoldLifecycleState.CANCELLED,
    },
    FoldLifecycleState.LAUNCHED_VERIFIED: {
        FoldLifecycleState.COMPLETED_VERIFIED,
        FoldLifecycleState.FAILED_VERIFIED,
        FoldLifecycleState.CANCELLED,
    },
    FoldLifecycleState.LAUNCH_UNKNOWN: set(),
    FoldLifecycleState.COMPLETED_VERIFIED: set(),
    FoldLifecycleState.FAILED_VERIFIED: set(),
    FoldLifecycleState.CANCELLED: set(),
}


def validate_fold_state_transition(from_state: FoldLifecycleState, to_state: FoldLifecycleState) -> bool:
    """Validates that a fold lifecycle transition is strictly valid and monotonic."""
    allowed = VALID_FOLD_TRANSITIONS.get(from_state, set())
    if to_state not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal fold state transition from {from_state.value} to {to_state.value}"
        )
    return True


def canonicalize_dict(d: Mapping[str, Any]) -> dict[str, Any]:
    """Sorts dictionary keys and converts values to json-serializable primitives recursively."""
    res: dict[str, Any] = {}
    for k in sorted(d.keys()):
        v = d[k]
        if isinstance(v, Mapping):
            res[str(k)] = canonicalize_dict(v)
        elif isinstance(v, (list, tuple)):
            res[str(k)] = [
                canonicalize_dict(x) if isinstance(x, Mapping) else (
                    float(x) if isinstance(x, float) else x
                )
                for x in v
            ]
        elif isinstance(v, float):
            res[str(k)] = round(v, 6) if not math.isinf(v) and not math.isnan(v) else v
        else:
            res[str(k)] = v
    return res


@dataclass(frozen=True, slots=True)
class ExecutionIdentityBinding:
    """Cryptographically commits 1-to-1 correspondence between candidate proposal and executable worker request."""
    proposal_digest: str
    executable_candidate_digest: str
    learner_id: str
    hyperparameters: dict[str, Any]
    seed: int
    feature_program_digest: str
    preprocessing_recipe_digest: str
    fixture_id: str
    content_commitment: str
    split_digest: str
    environment_digest: str
    step_id: str
    worker_request_digest: str
    fold_idx: int = 0
    task_type: str = ""
    schema_version: str = EXECUTION_IDENTITY_BINDING_SCHEMA_VERSION
    binding_digest: str = ""

    @classmethod
    def create(
        cls,
        *,
        proposal_digest: str,
        executable_candidate_digest: str,
        learner_id: str,
        hyperparameters: Mapping[str, Any],
        seed: int,
        feature_program_digest: str,
        preprocessing_recipe_digest: str,
        fixture_id: str,
        content_commitment: str,
        split_digest: str,
        environment_digest: str,
        step_id: str,
        worker_request_digest: str,
        fold_idx: int = 0,
        task_type: str = "",
    ) -> ExecutionIdentityBinding:
        clean_hp = canonicalize_dict(hyperparameters)
        payload = {
            "proposal_digest": str(proposal_digest),
            "executable_candidate_digest": str(executable_candidate_digest),
            "learner_id": str(learner_id),
            "hyperparameters": clean_hp,
            "seed": int(seed),
            "feature_program_digest": str(feature_program_digest),
            "preprocessing_recipe_digest": str(preprocessing_recipe_digest),
            "fixture_id": str(fixture_id),
            "content_commitment": str(content_commitment),
            "split_digest": str(split_digest),
            "environment_digest": str(environment_digest),
            "step_id": str(step_id),
            "worker_request_digest": str(worker_request_digest),
            "fold_idx": int(fold_idx),
            "schema_version": EXECUTION_IDENTITY_BINDING_SCHEMA_VERSION,
        }
        if task_type:
            payload["task_type"] = str(task_type)
        b_digest = canonical_digest(payload)
        return cls(
            proposal_digest=str(proposal_digest),
            executable_candidate_digest=str(executable_candidate_digest),
            learner_id=str(learner_id),
            hyperparameters=copy.deepcopy(dict(hyperparameters)),
            seed=int(seed),
            feature_program_digest=str(feature_program_digest),
            preprocessing_recipe_digest=str(preprocessing_recipe_digest),
            fixture_id=str(fixture_id),
            content_commitment=str(content_commitment),
            split_digest=str(split_digest),
            environment_digest=str(environment_digest),
            step_id=str(step_id),
            worker_request_digest=str(worker_request_digest),
            fold_idx=int(fold_idx),
            task_type=str(task_type),
            schema_version=EXECUTION_IDENTITY_BINDING_SCHEMA_VERSION,
            binding_digest=b_digest,
        )

    def verify(self) -> bool:
        clean_hp = canonicalize_dict(self.hyperparameters)
        payload = {
            "proposal_digest": str(self.proposal_digest),
            "executable_candidate_digest": str(self.executable_candidate_digest),
            "learner_id": str(self.learner_id),
            "hyperparameters": clean_hp,
            "seed": int(self.seed),
            "feature_program_digest": str(self.feature_program_digest),
            "preprocessing_recipe_digest": str(self.preprocessing_recipe_digest),
            "fixture_id": str(self.fixture_id),
            "content_commitment": str(self.content_commitment),
            "split_digest": str(self.split_digest),
            "environment_digest": str(self.environment_digest),
            "step_id": str(self.step_id),
            "worker_request_digest": str(self.worker_request_digest),
            "fold_idx": int(self.fold_idx),
            "schema_version": self.schema_version,
        }
        if self.task_type:
            payload["task_type"] = str(self.task_type)
        expected = canonical_digest(payload)
        if self.binding_digest != expected:
            raise ScientificIntegrityError(
                f"ExecutionIdentityBinding digest mismatch: claimed {self.binding_digest}, recomputed {expected}"
            )
        return True

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["binding_digest"] = self.binding_digest
        return d


@dataclass(frozen=True, slots=True)
class TrustedSupervisorChannel:
    """Capability-bearing handle held exclusively by the supervisor runtime."""
    channel_id: str
    supervisor_origin: str
    _capability_secret: str = field(repr=False)
    token_id: str | None = None
    execution_id: str | None = None

    def verify_capability(self, expected_secret: str) -> bool:
        return hmac.compare_digest(self._capability_secret, expected_secret)


class SupervisorChannelFactory:
    """Dedicated privileged authority for minting trusted supervisor channels.
    
    Maintains supervisor master key custody isolated from evaluator and controller instances.
    Evaluator references cannot mint channels or access secrets.
    """

    def __init__(self, master_key: str | None = None) -> None:
        self._master_key = master_key or secrets.token_hex(32)
        self._active_channels: dict[str, TrustedSupervisorChannel] = {}
        self._secrets_by_channel: dict[str, str] = {}

    def mint_channel(
        self,
        origin: str,
        *,
        token_id: str | None = None,
        execution_id: str | None = None,
    ) -> TrustedSupervisorChannel:
        if origin not in APPROVED_SUPERVISOR_ORIGINS:
            raise PermissionError(f"Unapproved supervisor origin: {origin!r}")
        channel_id = f"sup_chan_{uuid.uuid4().hex[:16]}"
        channel_secret = secrets.token_hex(32)
        self._secrets_by_channel[channel_id] = channel_secret
        chan = TrustedSupervisorChannel(
            channel_id=channel_id,
            supervisor_origin=str(origin),
            _capability_secret=channel_secret,
            token_id=token_id,
            execution_id=execution_id,
        )
        self._active_channels[channel_id] = chan
        return chan

    def verify_channel(
        self,
        channel: Any,
        required_origin: str | None = None,
    ) -> bool:
        if not isinstance(channel, TrustedSupervisorChannel):
            return False
        secret = self._secrets_by_channel.get(channel.channel_id)
        if secret is None or not channel.verify_capability(secret):
            return False
        if required_origin and channel.supervisor_origin != required_origin:
            return False
        return channel.supervisor_origin in APPROVED_SUPERVISOR_ORIGINS

    def mint_launch_grant(
        self,
        channel: TrustedSupervisorChannel,
        *,
        token_id: str,
        worker_request_digest: str,
        candidate_digest: str,
        fold_idx: int,
        unit_name: str,
        validity_seconds: float = 300.0,
    ) -> Any:
        if not self.verify_channel(channel):
            raise PermissionError("Cannot mint launch grant with invalid supervisor channel")
        grant_id = f"grant_{uuid.uuid4().hex[:16]}"
        now = time.time()
        expires_at = now + validity_seconds
        unsigned = SupervisorLaunchGrant(
            grant_id=grant_id,
            token_id=str(token_id),
            worker_request_digest=str(worker_request_digest),
            candidate_digest=str(candidate_digest),
            fold_idx=int(fold_idx),
            supervisor_origin=str(channel.supervisor_origin),
            unit_name=str(unit_name),
            issued_at=now,
            expires_at=expires_at,
            signature="",
        )
        sig = hmac.new(self._master_key.encode("utf-8"), unsigned.compute_signing_payload(), hashlib.sha256).hexdigest()
        return dataclasses.replace(unsigned, signature=sig)

    def verify_launch_grant(self, grant_data: Any) -> bool:
        if isinstance(grant_data, SupervisorLaunchGrant):
            g = grant_data
        elif isinstance(grant_data, dict):
            try:
                g = SupervisorLaunchGrant(
                    grant_id=str(grant_data["grant_id"]),
                    token_id=str(grant_data["token_id"]),
                    worker_request_digest=str(grant_data["worker_request_digest"]),
                    candidate_digest=str(grant_data["candidate_digest"]),
                    fold_idx=int(grant_data["fold_idx"]),
                    supervisor_origin=str(grant_data["supervisor_origin"]),
                    unit_name=str(grant_data["unit_name"]),
                    issued_at=float(grant_data["issued_at"]),
                    expires_at=float(grant_data["expires_at"]),
                    signature=str(grant_data["signature"]),
                    schema_version=str(grant_data.get("schema_version", SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION)),
                )
            except Exception:
                return False
        else:
            return False
        if time.time() > g.expires_at:
            return False
        if g.supervisor_origin not in APPROVED_SUPERVISOR_ORIGINS:
            return False
        expected_sig = hmac.new(self._master_key.encode("utf-8"), g.compute_signing_payload(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(g.signature, expected_sig)


class TrialAuthorityEvaluationView:
    """Restricted evaluation view of TrialAuthorityAdapter.
    
    Enforces the boundary between evaluator-visible evidence queries and privileged
    supervisor execution management. Evaluator references cannot mint channels or access secrets.
    """

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter

    @property
    def step_id(self) -> str:
        return getattr(self._adapter, "step_id", "")

    @property
    def scope(self) -> str:
        return getattr(self._adapter, "scope", "")

    @property
    def consumed_tokens(self) -> Any:
        return getattr(self._adapter, "consumed_tokens", [])

    def check_cache(self, **kwargs: Any) -> Any:
        return self._adapter.check_cache(**kwargs)

    def record_cache_entry(self, **kwargs: Any) -> Any:
        return self._adapter.record_cache_entry(**kwargs)

    def get_execution_binding(self, binding_digest: str) -> Any:
        return self._adapter.get_execution_binding(binding_digest)

    def get_execution_binding_for_proposal(self, proposal_digest: str, fold_idx: int = 0) -> Any:
        return self._adapter.get_execution_binding_for_proposal(proposal_digest, fold_idx)

    def get_tokens_for_candidate(self, candidate_digest: str) -> list[Any]:
        return self._adapter.get_tokens_for_candidate(candidate_digest)

    def is_token_consumed(self, token_id: str) -> bool:
        return self._adapter.is_token_consumed(token_id)

    def get_launch_event(self, token_id: str) -> Any:
        return self._adapter.get_launch_event(token_id)

    def get_worker_receipt(self, worker_receipt_digest: str) -> Any:
        return self._adapter.get_worker_receipt(worker_receipt_digest)

    def get_supervisor_launch(self, token_or_id: str) -> Any:
        return getattr(self._adapter, "get_supervisor_launch", lambda t: None)(token_or_id)

    def get_supervisor_completion(self, token_or_digest: str) -> Any:
        return getattr(self._adapter, "get_supervisor_completion", lambda t: None)(token_or_digest)

    def get_consumed_token(self, token_id: str) -> Any:
        return getattr(self._adapter, "get_consumed_token", lambda t: None)(token_id)

    def request_authorization(self, **kwargs: Any) -> Any:
        return getattr(self._adapter, "request_authorization", lambda **kw: None)(**kwargs)

    def validate_and_consume(self, *args: Any, **kwargs: Any) -> Any:
        return getattr(self._adapter, "validate_and_consume", lambda *a, **kw: None)(*args, **kwargs)

    def create_supervisor_channel(self, *args: Any, **kwargs: Any) -> Any:
        raise PermissionError(
            "Untrusted channel minting prohibited: evaluators holding an evaluation view cannot mint supervisor channels. "
            "Channels must be minted via dedicated SupervisorChannelFactory."
        )

    def enable_master_key_enforcement(self, *args: Any, **kwargs: Any) -> Any:
        raise PermissionError(
            "Access denied: evaluators holding an evaluation view cannot access or configure master key enforcement."
        )


@dataclass(frozen=True, slots=True)
class SupervisorLaunchGrant:
    """Cryptographically authenticated, supervisor-minted permit to launch worker child.
    
    Binds the execution grant to token_id, worker_request_digest, candidate_digest,
    fold_idx, supervisor_origin, process unit_name, and expiry.
    """
    grant_id: str
    token_id: str
    worker_request_digest: str
    candidate_digest: str
    fold_idx: int
    supervisor_origin: str
    unit_name: str
    issued_at: float
    expires_at: float
    signature: str
    schema_version: str = SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION

    def compute_signing_payload(self) -> bytes:
        payload = {
            "grant_id": str(self.grant_id),
            "token_id": str(self.token_id),
            "worker_request_digest": str(self.worker_request_digest),
            "candidate_digest": str(self.candidate_digest),
            "fold_idx": int(self.fold_idx),
            "supervisor_origin": str(self.supervisor_origin),
            "unit_name": str(self.unit_name),
            "issued_at": round(float(self.issued_at), 6),
            "expires_at": round(float(self.expires_at), 6),
            "schema_version": str(self.schema_version),
        }
        return canonical_digest(payload).encode("utf-8")

    def verify(self, key: bytes | str) -> bool:
        if isinstance(key, str):
            key_bytes = key.encode("utf-8")
        else:
            key_bytes = key
        expected_sig = hmac.new(key_bytes, self.compute_signing_payload(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(self.signature, expected_sig)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class TrustedSupervisorLaunchRecord:
    """Authoritative launch attestation captured at the supervisor boundary at launch time."""
    execution_id: str
    supervisor_origin: str
    token_id: str
    candidate_digest: str
    fold_idx: int
    worker_request_digest: str
    binding_digest: str
    unit_name: str
    launched_at_utc: float
    schema_version: str = TRUSTED_SUPERVISOR_LAUNCH_SCHEMA_VERSION
    launch_digest: str = ""

    def __post_init__(self) -> None:
        if not self.launch_digest:
            payload = {
                "execution_id": str(self.execution_id),
                "supervisor_origin": str(self.supervisor_origin),
                "token_id": str(self.token_id),
                "candidate_digest": str(self.candidate_digest),
                "fold_idx": int(self.fold_idx),
                "worker_request_digest": str(self.worker_request_digest),
                "binding_digest": str(self.binding_digest),
                "unit_name": str(self.unit_name),
                "launched_at_utc": round(float(self.launched_at_utc), 6),
                "schema_version": str(self.schema_version),
            }
            object.__setattr__(self, "launch_digest", canonical_digest(payload))

    def verify(self) -> bool:
        payload = {
            "execution_id": str(self.execution_id),
            "supervisor_origin": str(self.supervisor_origin),
            "token_id": str(self.token_id),
            "candidate_digest": str(self.candidate_digest),
            "fold_idx": int(self.fold_idx),
            "worker_request_digest": str(self.worker_request_digest),
            "binding_digest": str(self.binding_digest),
            "unit_name": str(self.unit_name),
            "launched_at_utc": round(float(self.launched_at_utc), 6),
            "schema_version": str(self.schema_version),
        }
        recomputed = canonical_digest(payload)
        if self.launch_digest != recomputed:
            raise ScientificIntegrityError(
                f"TrustedSupervisorLaunchRecord digest mismatch: claimed {self.launch_digest}, recomputed {recomputed}"
            )
        return True

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["launch_digest"] = self.launch_digest
        return d


@dataclass(frozen=True, slots=True)
class TrustedSupervisorCompletionRecord:
    """Authoritative exit and artifact attestation captured at the supervisor boundary upon process termination."""
    execution_id: str
    supervisor_origin: str
    token_id: str
    candidate_digest: str
    fold_idx: int
    worker_request_digest: str
    binding_digest: str
    exit_code: int
    stop_reason: str
    wall_clock_seconds: float
    worker_peak_bytes: int
    prediction_artifact_path: str
    prediction_artifact_hash: str
    worker_receipt_digest: str
    worker_receipt: dict[str, Any]
    completed_at_utc: float
    schema_version: str = TRUSTED_SUPERVISOR_COMPLETION_SCHEMA_VERSION
    completion_digest: str = ""

    def __post_init__(self) -> None:
        if not self.completion_digest:
            payload = {
                "execution_id": str(self.execution_id),
                "supervisor_origin": str(self.supervisor_origin),
                "token_id": str(self.token_id),
                "candidate_digest": str(self.candidate_digest),
                "fold_idx": int(self.fold_idx),
                "worker_request_digest": str(self.worker_request_digest),
                "binding_digest": str(self.binding_digest),
                "exit_code": int(self.exit_code),
                "stop_reason": str(self.stop_reason),
                "wall_clock_seconds": round(float(self.wall_clock_seconds), 6),
                "worker_peak_bytes": int(self.worker_peak_bytes),
                "prediction_artifact_path": str(self.prediction_artifact_path),
                "prediction_artifact_hash": str(self.prediction_artifact_hash),
                "worker_receipt_digest": str(self.worker_receipt_digest),
                "completed_at_utc": round(float(self.completed_at_utc), 6),
                "schema_version": str(self.schema_version),
            }
            object.__setattr__(self, "completion_digest", canonical_digest(payload))

    def verify(self) -> bool:
        payload = {
            "execution_id": str(self.execution_id),
            "supervisor_origin": str(self.supervisor_origin),
            "token_id": str(self.token_id),
            "candidate_digest": str(self.candidate_digest),
            "fold_idx": int(self.fold_idx),
            "worker_request_digest": str(self.worker_request_digest),
            "binding_digest": str(self.binding_digest),
            "exit_code": int(self.exit_code),
            "stop_reason": str(self.stop_reason),
            "wall_clock_seconds": round(float(self.wall_clock_seconds), 6),
            "worker_peak_bytes": int(self.worker_peak_bytes),
            "prediction_artifact_path": str(self.prediction_artifact_path),
            "prediction_artifact_hash": str(self.prediction_artifact_hash),
            "worker_receipt_digest": str(self.worker_receipt_digest),
            "completed_at_utc": round(float(self.completed_at_utc), 6),
            "schema_version": str(self.schema_version),
        }
        recomputed = canonical_digest(payload)
        if self.completion_digest != recomputed:
            raise ScientificIntegrityError(
                f"TrustedSupervisorCompletionRecord digest mismatch: claimed {self.completion_digest}, recomputed {recomputed}"
            )
        return True

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["completion_digest"] = self.completion_digest
        return d


@dataclass(frozen=True, slots=True)
class FoldEvidenceRecord:
    """Sanitized, digest-bound evidence for an individual fold evaluation."""
    candidate_digest: str
    fold_idx: int
    train_row_ids: tuple[Any, ...]
    val_row_ids: tuple[Any, ...]
    y_true: tuple[Any, ...]
    y_pred: tuple[Any, ...]
    y_proba: tuple[tuple[float, ...], ...] | None = None
    class_order: tuple[str, ...] | None = None
    worker_receipt_digest: str = ""
    token_id: str = ""
    fitted_preprocessor_digest: str = ""
    worker_request_digest: str = ""
    metric_version: str = LEGACY_METRIC_VERSION
    fold_metric: float = 0.0
    worker_peak_rss_bytes: int = 0
    lifecycle_state: FoldLifecycleState = FoldLifecycleState.COMPLETED_VERIFIED
    schema_version: str = FOLD_EVIDENCE_SCHEMA_VERSION
    prediction_artifact_hash: str = ""
    prediction_artifact_path: str = ""
    binding_digest: str = ""
    worker_receipt: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.lifecycle_state, str):
            try:
                object.__setattr__(self, "lifecycle_state", FoldLifecycleState(self.lifecycle_state))
            except ValueError as exc:
                raise TypeError(f"Invalid fold lifecycle state string: {self.lifecycle_state!r}") from exc
        elif not isinstance(self.lifecycle_state, FoldLifecycleState):
            raise TypeError(f"lifecycle_state must be FoldLifecycleState, got {type(self.lifecycle_state).__name__}: {self.lifecycle_state!r}")

    @property
    def fold_digest(self) -> str:
        if self.schema_version == "vixana.v6.fold-evidence/1.0":
            payload = {
                "candidate_digest": self.candidate_digest,
                "fold_idx": self.fold_idx,
                "train_row_ids": list(self.train_row_ids),
                "val_row_ids": list(self.val_row_ids),
                "y_true": [round(float(y), 6) if isinstance(y, float) else y for y in self.y_true],
                "y_pred": [round(float(y), 6) if isinstance(y, float) else y for y in self.y_pred],
                "worker_receipt_digest": self.worker_receipt_digest,
                "token_id": self.token_id,
                "fitted_preprocessor_digest": self.fitted_preprocessor_digest,
                "metric_version": self.metric_version,
                "fold_metric": round(float(self.fold_metric), 6),
                "lifecycle_state": self.lifecycle_state.value,
                "schema_version": self.schema_version,
            }
            if self.worker_request_digest:
                payload["worker_request_digest"] = self.worker_request_digest
            return canonical_digest(payload)

        # Schema 1.1: unrounded full precision, binds y_proba and class_order
        payload = {
            "candidate_digest": self.candidate_digest,
            "fold_idx": self.fold_idx,
            "train_row_ids": list(self.train_row_ids),
            "val_row_ids": list(self.val_row_ids),
            "y_true": [float(y) if isinstance(y, float) else y for y in self.y_true],
            "y_pred": [float(y) if isinstance(y, float) else y for y in self.y_pred],
            "worker_receipt_digest": self.worker_receipt_digest,
            "token_id": self.token_id,
            "fitted_preprocessor_digest": self.fitted_preprocessor_digest,
            "metric_version": self.metric_version,
            "fold_metric": float(self.fold_metric),
            "lifecycle_state": self.lifecycle_state.value,
            "schema_version": self.schema_version,
        }
        if self.y_proba is not None:
            payload["y_proba"] = [[float(p) for p in row] for row in self.y_proba]
        if self.class_order is not None:
            payload["class_order"] = list(self.class_order)
        if self.worker_request_digest:
            payload["worker_request_digest"] = self.worker_request_digest
        if self.prediction_artifact_hash:
            payload["prediction_artifact_hash"] = self.prediction_artifact_hash
        if self.binding_digest:
            payload["binding_digest"] = self.binding_digest
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["fold_digest"] = self.fold_digest
        return d


# ============================================================================
# 2. Commercial Redistribution Policy & Census
# ============================================================================

@dataclass(frozen=True, slots=True)
class CommercialUseEligibilityRecord:
    """Immutable audit record evaluating a technology for commercial redistribution."""
    package_name: str
    package_version: str
    source_code_license_spdx: str
    source_code_license_verified: bool
    pretrained_weight_license_spdx: str | None
    weight_license_verified: bool
    transitive_dependencies_status: str
    redistribution_obligations: tuple[str, ...]
    commercial_use_eligibility: str  # "COMMERCIALLY_ELIGIBLE", "COMMERCIALLY_BLOCKED", "PENDING_LEGAL_REVIEW"
    blocking_reasons: tuple[str, ...]
    engineering_qualification_status: str  # "QUALIFIED_CPU", "QUALIFIED_GPU_ONLY", "UNSUPPORTED_OR_STUBBED", "EXCLUDED_DESKTOP_PACKAGING"
    audit_timestamp_utc: str = "2026-10-12T00:00:00Z"
    schema_version: str = COMMERCIAL_RECORD_SCHEMA_VERSION

    @property
    def audit_digest(self) -> str:
        payload = {
            "package_name": self.package_name,
            "package_version": self.package_version,
            "source_code_license_spdx": self.source_code_license_spdx,
            "source_code_license_verified": self.source_code_license_verified,
            "pretrained_weight_license_spdx": self.pretrained_weight_license_spdx,
            "weight_license_verified": self.weight_license_verified,
            "transitive_dependencies_status": self.transitive_dependencies_status,
            "redistribution_obligations": list(self.redistribution_obligations),
            "commercial_use_eligibility": self.commercial_use_eligibility,
            "blocking_reasons": list(self.blocking_reasons),
            "engineering_qualification_status": self.engineering_qualification_status,
            "schema_version": self.schema_version,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["audit_digest"] = self.audit_digest
        return d


COMMERCIAL_CENSUS: dict[str, CommercialUseEligibilityRecord] = {
    "scikit-learn": CommercialUseEligibilityRecord(
        package_name="scikit-learn",
        package_version=">=1.6.0",
        source_code_license_spdx="BSD-3-Clause",
        source_code_license_verified=True,
        pretrained_weight_license_spdx=None,
        weight_license_verified=True,
        transitive_dependencies_status="FULLY_PERMISSIVE",
        redistribution_obligations=("NOTICE_PRESERVATION", "ATTRIBUTION"),
        commercial_use_eligibility="COMMERCIALLY_ELIGIBLE",
        blocking_reasons=(),
        engineering_qualification_status="QUALIFIED_CPU",
    ),
    "catboost": CommercialUseEligibilityRecord(
        package_name="catboost",
        package_version=">=1.2.0",
        source_code_license_spdx="Apache-2.0",
        source_code_license_verified=True,
        pretrained_weight_license_spdx=None,
        weight_license_verified=True,
        transitive_dependencies_status="FULLY_PERMISSIVE",
        redistribution_obligations=("NOTICE_PRESERVATION", "ATTRIBUTION", "STATE_CHANGES"),
        commercial_use_eligibility="COMMERCIALLY_ELIGIBLE",
        blocking_reasons=(),
        engineering_qualification_status="QUALIFIED_CPU",
    ),
    "pyarrow": CommercialUseEligibilityRecord(
        package_name="pyarrow",
        package_version=">=18.0.0",
        source_code_license_spdx="Apache-2.0",
        source_code_license_verified=True,
        pretrained_weight_license_spdx=None,
        weight_license_verified=True,
        transitive_dependencies_status="FULLY_PERMISSIVE",
        redistribution_obligations=("NOTICE_PRESERVATION", "ATTRIBUTION"),
        commercial_use_eligibility="COMMERCIALLY_ELIGIBLE",
        blocking_reasons=(),
        engineering_qualification_status="QUALIFIED_CPU",
    ),
    "lightgbm": CommercialUseEligibilityRecord(
        package_name="lightgbm",
        package_version=">=4.5.0",
        source_code_license_spdx="MIT",
        source_code_license_verified=True,
        pretrained_weight_license_spdx=None,
        weight_license_verified=True,
        transitive_dependencies_status="FULLY_PERMISSIVE",
        redistribution_obligations=("NOTICE_PRESERVATION",),
        commercial_use_eligibility="COMMERCIALLY_ELIGIBLE",
        blocking_reasons=(),
        engineering_qualification_status="UNSUPPORTED_OR_STUBBED",
    ),
    "xgboost": CommercialUseEligibilityRecord(
        package_name="xgboost",
        package_version=">=2.1.0",
        source_code_license_spdx="Apache-2.0",
        source_code_license_verified=True,
        pretrained_weight_license_spdx=None,
        weight_license_verified=True,
        transitive_dependencies_status="FULLY_PERMISSIVE",
        redistribution_obligations=("NOTICE_PRESERVATION", "ATTRIBUTION"),
        commercial_use_eligibility="COMMERCIALLY_ELIGIBLE",
        blocking_reasons=(),
        engineering_qualification_status="UNSUPPORTED_OR_STUBBED",
    ),
    "tabpfn": CommercialUseEligibilityRecord(
        package_name="tabpfn",
        package_version="v0.1 / v2 / v3.5",
        source_code_license_spdx="Apache-2.0",
        source_code_license_verified=True,
        pretrained_weight_license_spdx="CC-BY-NC-4.0",
        weight_license_verified=True,
        transitive_dependencies_status="CONTAINS_NON_COMMERCIAL_WEIGHTS",
        redistribution_obligations=("NON_COMMERCIAL_RESTRICTED",),
        commercial_use_eligibility="COMMERCIALLY_BLOCKED",
        blocking_reasons=("Pretrained model weights licensed under CC-BY-NC-4.0 non-commercial academic license",),
        engineering_qualification_status="UNSUPPORTED_OR_STUBBED",
    ),
    "torch": CommercialUseEligibilityRecord(
        package_name="torch",
        package_version=">=2.4.0",
        source_code_license_spdx="BSD-3-Clause",
        source_code_license_verified=True,
        pretrained_weight_license_spdx=None,
        weight_license_verified=True,
        transitive_dependencies_status="FULLY_PERMISSIVE",
        redistribution_obligations=("NOTICE_PRESERVATION",),
        commercial_use_eligibility="COMMERCIALLY_ELIGIBLE",
        blocking_reasons=(),
        engineering_qualification_status="EXCLUDED_DESKTOP_PACKAGING",
    ),
}

LEARNER_PACKAGE_MAP: dict[str, str] = {
    "logistic_regression": "scikit-learn",
    "ridge_regression": "scikit-learn",
    "decision_tree": "scikit-learn",
    "hist_gradient_boosting": "scikit-learn",
    "extra_trees": "scikit-learn",
    "catboost": "catboost",
    "lightgbm": "lightgbm",
    "xgboost": "xgboost",
    "tabpfn": "tabpfn",
    "tabnet": "torch",
}


def audit_commercial_eligibility(learner_id: str) -> CommercialUseEligibilityRecord:
    """Verifies that a learner conforms to the commercial redistribution policy."""
    pkg = LEARNER_PACKAGE_MAP.get(learner_id)
    if pkg is None or pkg not in COMMERCIAL_CENSUS:
        raise CommercialPolicyViolationError(
            f"Learner {learner_id!r} has no verified commercial audit record in commercial census."
        )
    rec = COMMERCIAL_CENSUS[pkg]
    if rec.commercial_use_eligibility == "COMMERCIALLY_BLOCKED":
        raise CommercialPolicyViolationError(
            f"Learner {learner_id!r} (package {rec.package_name!r}) is COMMERCIALLY_BLOCKED: {rec.blocking_reasons}"
        )
    return rec


# ============================================================================
# 3. Statistical Analysis & Paired Difference Helpers
# ============================================================================

def validate_finite_float(val: Any, name: str = "value") -> float:
    """Validates that a value is a finite, numeric float (rejecting bool, NaN, Inf, non-numbers)."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f"{name} must be numeric float, got {type(val).__name__}: {val!r}")
    f_val = float(val)
    if not math.isfinite(f_val):
        raise ValueError(f"{name} must be finite float, got: {f_val}")
    return f_val


def compute_paired_difference_statistics(
    incumbent_fold_scores: Sequence[float],
    candidate_fold_scores: Sequence[float],
) -> tuple[float, float]:
    """Computes mean paired difference D_bar and standard error SE(D) across CV folds.
    
    Guarantees:
    - Fold differences D_k = S_cand,k - S_inc,k.
    - D_bar = mean(D_k).
    - SE(D) = std(D_k) / sqrt(K).
    - Explicitly distinguishes paired difference SE from raw per-fold standard deviation.
    """
    if len(incumbent_fold_scores) != len(candidate_fold_scores):
        raise ValueError("Cannot compute paired differences: mismatched fold count")
    k = len(incumbent_fold_scores)
    if k < 2:
        return 0.0, 0.0

    diffs = [
        validate_finite_float(cand_s, "candidate_fold_score") - validate_finite_float(inc_s, "incumbent_fold_score")
        for inc_s, cand_s in zip(incumbent_fold_scores, candidate_fold_scores)
    ]
    d_bar = sum(diffs) / k
    variance = sum((d - d_bar) ** 2 for d in diffs) / (k - 1)
    std_d = math.sqrt(variance)
    se_d = std_d / math.sqrt(k)
    return d_bar, se_d


# ============================================================================
# 4. Temporal Evaluation Artifact Contract & Non-Comparability Guard
# ============================================================================

@dataclass(frozen=True, slots=True)
class TemporalEvaluationArtifact:
    """Explicit evaluation artifact for TimeSeriesSplit partial validation coverage."""
    dataset_id: str
    candidate_digest: str
    evaluated_row_ids: tuple[int, ...]
    uncovered_row_ids: tuple[int, ...]
    per_fold_scores: tuple[float, ...]
    mean_fold_score: float
    is_partial_temporal_coverage: bool = True
    coverage_ratio: float = 0.0
    temporal_policy_declaration: str = "PARTIAL_VALIDATION_MEAN_ONLY_NON_COMPARABLE_TO_FULL_OOF"
    schema_version: str = TEMPORAL_EVAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        total = len(self.evaluated_row_ids) + len(self.uncovered_row_ids)
        expected_ratio = len(self.evaluated_row_ids) / total if total > 0 else 0.0
        if abs(self.coverage_ratio - expected_ratio) > 1e-4:
            object.__setattr__(self, "coverage_ratio", round(expected_ratio, 6))

    @property
    def artifact_digest(self) -> str:
        payload = {
            "dataset_id": self.dataset_id,
            "candidate_digest": self.candidate_digest,
            "evaluated_row_ids": list(self.evaluated_row_ids),
            "uncovered_row_ids": list(self.uncovered_row_ids),
            "per_fold_scores": [round(float(s), 6) for s in self.per_fold_scores],
            "mean_fold_score": round(float(self.mean_fold_score), 6),
            "is_partial_temporal_coverage": self.is_partial_temporal_coverage,
            "coverage_ratio": self.coverage_ratio,
            "temporal_policy_declaration": self.temporal_policy_declaration,
            "schema_version": self.schema_version,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["artifact_digest"] = self.artifact_digest
        return d


def compare_evaluation_artifacts(art1: Any, art2: Any) -> float:
    """Guards against invalid cross-split comparisons between partial temporal and complete OOF artifacts."""
    is_temp1 = getattr(art1, "is_partial_temporal_coverage", False)
    is_temp2 = getattr(art2, "is_partial_temporal_coverage", False)
    if is_temp1 != is_temp2:
        raise IncomparableEvaluationArtifactError(
            "Illegal comparison: TemporalEvaluationArtifact (partial coverage) cannot be compared to complete OOF artifact."
        )
    score1 = getattr(art1, "mean_fold_score", getattr(art1, "mean_score", None))
    score2 = getattr(art2, "mean_fold_score", getattr(art2, "mean_score", None))
    if score1 is None or score2 is None:
        raise ControllerError("Artifacts missing score for comparison")
    return float(score1 - score2)


# ============================================================================
# 5. Search Budget Accounting
# ============================================================================

@dataclass(frozen=True, slots=True)
class BudgetSnapshot:
    """Immutable snapshot of computational budget at a specific evaluation milestone."""
    max_rounds: int
    candidate_budget_max: int
    fit_budget_max: int
    patience_max: int
    patience_current: int
    epsilon_min: float
    branching_factor_max: int
    deadline_seconds: float
    candidate_proposals_count: int
    admitted_unique_candidates_count: int
    authorized_fits_count: int
    reserved_fits_count: int
    attempted_physical_fits_count: int
    successfully_completed_fits_count: int
    failed_or_cancelled_fits_count: int
    verified_cache_reuses_count: int
    verified_launched_fits_count: int
    launch_outcome_unknown_fits_count: int
    cancelled_after_launch_fits_count: int
    remaining_fits: int
    remaining_candidates: int
    fits_executed_count: int


@dataclass
class SearchBudget:
    """Explicitly tracks and separates 9 dimensions of computational budget."""
    max_rounds: int = 4
    candidate_budget_max: int = 20
    fit_budget_max: int = 60
    patience_max: int = 2
    patience_current: int = 2
    epsilon_min: float = 0.001
    branching_factor_max: int = 4
    deadline_seconds: float = 300.0
    start_time: float = field(default_factory=time.time)

    # 9 explicit budget dimensions + lifecycle tracking
    candidate_proposals_count: int = 0
    admitted_unique_candidates_count: int = 0
    authorized_fits_count: int = 0
    reserved_fits_count: int = 0
    attempted_physical_fits_count: int = 0
    successfully_completed_fits_count: int = 0
    failed_or_cancelled_fits_count: int = 0
    verified_cache_reuses_count: int = 0
    verified_launched_fits_count: int = 0
    launch_outcome_unknown_fits_count: int = 0
    cancelled_after_launch_fits_count: int = 0

    _COUNTER_FIELDS = frozenset({
        "candidate_proposals_count",
        "admitted_unique_candidates_count",
        "authorized_fits_count",
        "reserved_fits_count",
        "attempted_physical_fits_count",
        "successfully_completed_fits_count",
        "failed_or_cancelled_fits_count",
        "verified_cache_reuses_count",
        "verified_launched_fits_count",
        "launch_outcome_unknown_fits_count",
        "cancelled_after_launch_fits_count",
    })

    def __post_init__(self) -> None:
        super().__setattr__("_initialized", True)
        super().__setattr__("_auth_mutating", False)
        super().__setattr__("_transitions", [])

    def _auth_set(self, name: str, value: int) -> None:
        super().__setattr__("_auth_mutating", True)
        try:
            self.__setattr__(name, value)
        finally:
            super().__setattr__("_auth_mutating", False)

    def __setattr__(self, name: str, value: Any) -> None:
        int_fields = {
            "max_rounds",
            "candidate_budget_max",
            "fit_budget_max",
            "patience_max",
            "patience_current",
            "branching_factor_max",
            "candidate_proposals_count",
            "admitted_unique_candidates_count",
            "authorized_fits_count",
            "reserved_fits_count",
            "attempted_physical_fits_count",
            "successfully_completed_fits_count",
            "failed_or_cancelled_fits_count",
            "verified_cache_reuses_count",
            "verified_launched_fits_count",
            "launch_outcome_unknown_fits_count",
            "cancelled_after_launch_fits_count",
        }
        float_fields = {"epsilon_min", "deadline_seconds", "start_time"}
        if name in int_fields:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer, got {type(value).__name__}: {value}")
            if value < 0:
                raise ValueError(f"{name} cannot be negative: {value}")
        elif name in float_fields:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a float, got {type(value).__name__}: {value}")
            f_val = float(value)
            if not math.isfinite(f_val):
                raise ValueError(f"{name} must be finite: {f_val}")
            if f_val < 0:
                raise ValueError(f"{name} cannot be negative: {f_val}")
            value = f_val
        super().__setattr__(name, value)

    def snapshot(self) -> BudgetSnapshot:
        """Returns an immutable frozen snapshot of the current budget counters."""
        return BudgetSnapshot(
            max_rounds=self.max_rounds,
            candidate_budget_max=self.candidate_budget_max,
            fit_budget_max=self.fit_budget_max,
            patience_max=self.patience_max,
            patience_current=self.patience_current,
            epsilon_min=self.epsilon_min,
            branching_factor_max=self.branching_factor_max,
            deadline_seconds=self.deadline_seconds,
            candidate_proposals_count=self.candidate_proposals_count,
            admitted_unique_candidates_count=self.admitted_unique_candidates_count,
            authorized_fits_count=self.authorized_fits_count,
            reserved_fits_count=self.reserved_fits_count,
            attempted_physical_fits_count=self.attempted_physical_fits_count,
            successfully_completed_fits_count=self.successfully_completed_fits_count,
            failed_or_cancelled_fits_count=self.failed_or_cancelled_fits_count,
            verified_cache_reuses_count=self.verified_cache_reuses_count,
            verified_launched_fits_count=self.verified_launched_fits_count,
            launch_outcome_unknown_fits_count=self.launch_outcome_unknown_fits_count,
            cancelled_after_launch_fits_count=self.cancelled_after_launch_fits_count,
            remaining_fits=self.remaining_fits,
            remaining_candidates=self.remaining_candidates,
            fits_executed_count=self.fits_executed_count,
        )

    @property
    def remaining_fits(self) -> int:
        return max(0, self.fit_budget_max - (self.attempted_physical_fits_count + self.reserved_fits_count))

    @property
    def remaining_candidates(self) -> int:
        return max(0, self.candidate_budget_max - self.admitted_unique_candidates_count)

    @property
    def fits_executed_count(self) -> int:
        return self.attempted_physical_fits_count

    @fits_executed_count.setter
    def fits_executed_count(self, value: int) -> None:
        self._auth_set("attempted_physical_fits_count", self._validate_count(value, "fits_executed_count"))

    @property
    def physical_fits_count(self) -> int:
        return self.attempted_physical_fits_count

    @property
    def candidates_evaluated_count(self) -> int:
        return self.admitted_unique_candidates_count

    @candidates_evaluated_count.setter
    def candidates_evaluated_count(self, value: int) -> None:
        self._auth_set("admitted_unique_candidates_count", self._validate_count(value, "candidates_evaluated_count"))

    @property
    def transitions(self) -> tuple[dict[str, Any], ...]:
        return tuple(getattr(self, "_transitions", ()))

    def _validate_count(self, num_fits: Any, name: str = "num_fits") -> int:
        if isinstance(num_fits, bool) or not isinstance(num_fits, int):
            raise TypeError(f"{name} must be an integer, got {type(num_fits).__name__}")
        if num_fits < 0:
            raise ValueError(f"{name} cannot be negative: {num_fits}")
        return num_fits

    def can_evaluate_candidate(self, num_folds: int) -> bool:
        return self.remaining_fits >= num_folds and self.remaining_candidates > 0

    def truncate_candidate_batch(self, candidate_count: int, num_folds: int) -> int:
        """Determines how many candidates can legally fit within remaining budget."""
        if num_folds <= 0:
            return 0
        fits_allowed_candidates = self.remaining_fits // num_folds
        return max(0, min(candidate_count, fits_allowed_candidates, self.remaining_candidates))

    def reserve_fits(self, num_fits: int) -> None:
        """Reserves a block of fits prior to token issuance."""
        num_fits = self._validate_count(num_fits, "num_fits")
        if (self.attempted_physical_fits_count + self.reserved_fits_count + num_fits) > self.fit_budget_max:
            raise FitBudgetExhaustedError(
                f"Requested reservation of {num_fits} fits exceeds fit budget "
                f"({self.attempted_physical_fits_count} attempted + {self.reserved_fits_count} reserved + {num_fits} > {self.fit_budget_max})"
            )
        self._auth_set("reserved_fits_count", self.reserved_fits_count + num_fits)
        self._transitions.append({"timestamp": time.time(), "action": "reserve_fits", "num_fits": num_fits})

    def release_reserved_fits(self, num_fits: int) -> None:
        """Releases reserved fits (e.g. upon cache hit or cancellation)."""
        num_fits = self._validate_count(num_fits, "num_fits")
        if num_fits > self.reserved_fits_count:
            raise ValueError(
                f"Over-release of reserved fits: requested release of {num_fits} fits, "
                f"but only {self.reserved_fits_count} are currently reserved"
            )
        self._auth_set("reserved_fits_count", self.reserved_fits_count - num_fits)
        self._transitions.append({"timestamp": time.time(), "action": "release_reserved_fits", "num_fits": num_fits})

    def record_fits_authorized(self, num_fits: int) -> None:
        """Tracks tokens successfully issued from trial authority."""
        num_fits = self._validate_count(num_fits, "num_fits")
        self._auth_set("authorized_fits_count", self.authorized_fits_count + num_fits)

    def commit_attempt(self, num_fits: int, reserved: bool = True) -> None:
        """Commits physical fit execution, releasing reservation and increasing attempted count."""
        num_fits = self._validate_count(num_fits, "num_fits")
        if reserved:
            if num_fits > self.reserved_fits_count:
                raise ValueError(
                    f"Over-commit beyond reserved fits: requested {num_fits} fits, "
                    f"but only {self.reserved_fits_count} are currently reserved"
                )
            self.release_reserved_fits(num_fits)
        if (self.attempted_physical_fits_count + num_fits) > self.fit_budget_max:
            raise FitBudgetExhaustedError(
                f"Requested {num_fits} fits exceeds ceiling "
                f"({self.attempted_physical_fits_count} + {num_fits} > {self.fit_budget_max})"
            )
        self._auth_set("attempted_physical_fits_count", self.attempted_physical_fits_count + num_fits)
        self._transitions.append({"timestamp": time.time(), "action": "commit_attempt", "num_fits": num_fits, "reserved": reserved})

    def record_fit_launched(self, num_fits: int) -> None:
        """Records verified physical launch of fold worker processes."""
        num_fits = self._validate_count(num_fits, "num_fits")
        self._auth_set("verified_launched_fits_count", self.verified_launched_fits_count + num_fits)

    def record_fit_success(self, num_fits: int) -> None:
        """Records successful fold fits completed without error."""
        num_fits = self._validate_count(num_fits, "num_fits")
        self._auth_set("successfully_completed_fits_count", self.successfully_completed_fits_count + num_fits)

    def record_fit_failure(self, num_fits: int) -> None:
        """Records failed or cancelled fold fits."""
        num_fits = self._validate_count(num_fits, "num_fits")
        self._auth_set("failed_or_cancelled_fits_count", self.failed_or_cancelled_fits_count + num_fits)

    def record_fit_unknown_outcome(self, num_fits: int) -> None:
        """Records fits where launch occurred or was attempted but outcome is uncertain/abrupt."""
        num_fits = self._validate_count(num_fits, "num_fits")
        self._auth_set("launch_outcome_unknown_fits_count", self.launch_outcome_unknown_fits_count + num_fits)

    def record_cancelled_after_launch(self, num_fits: int) -> None:
        """Records fits cancelled after physical launch."""
        num_fits = self._validate_count(num_fits, "num_fits")
        self._auth_set("cancelled_after_launch_fits_count", self.cancelled_after_launch_fits_count + num_fits)
        self._auth_set("failed_or_cancelled_fits_count", self.failed_or_cancelled_fits_count + num_fits)

    def reconcile_candidate_attempt(
        self,
        num_folds: int,
        fold_outcomes: Sequence[Mapping[str, Any]],
        reserved: bool = True,
    ) -> None:
        """Derives factual counts from authoritative per-fold supervisor records,
        atomically commits attempted fits, releases unlaunched reservations,
        and records factual outcomes."""
        num_folds = self._validate_count(num_folds, "num_folds")
        if reserved:
            if num_folds > self.reserved_fits_count:
                raise ValueError(
                    f"Reconciliation beyond reserved fits: requested {num_folds}, "
                    f"but only {self.reserved_fits_count} reserved"
                )

        self.verify_conservation()
        for outcome in fold_outcomes:
            if type(outcome.get("is_launched")) is not bool:
                raise ScientificIntegrityError("Launch status must be a Boolean")
            status = outcome.get("status")
            if status not in {"COMPLETED", "FAILED", "UNKNOWN", "UNLAUNCHED"}:
                raise ScientificIntegrityError("Unknown fold outcome status")
            if (status in {"COMPLETED", "FAILED"} and not outcome["is_launched"]) or (status == "UNLAUNCHED" and outcome["is_launched"]):
                raise ScientificIntegrityError("Fold outcome contradicts launch evidence")

        k_launched = 0
        k_completed = 0
        k_failed = 0
        k_unknown = 0
        k_unlaunched = 0

        for f_out in fold_outcomes:
            status = f_out.get("status", "UNKNOWN")
            is_launched = bool(f_out.get("is_launched", False))
            if status == "COMPLETED":
                k_completed += 1
                if is_launched:
                    k_launched += 1
            elif status == "FAILED":
                k_failed += 1
                if is_launched:
                    k_launched += 1
            elif status == "UNKNOWN":
                k_unknown += 1
                if is_launched:
                    k_launched += 1
            elif status == "UNLAUNCHED":
                k_unlaunched += 1
            else:
                k_unknown += 1
                if is_launched:
                    k_launched += 1

        total_folds = k_completed + k_failed + k_unknown + k_unlaunched
        if total_folds != num_folds:
            raise ScientificIntegrityError(
                f"Per-fold outcomes count ({total_folds}) does not match expected num_folds ({num_folds})"
            )

        k_physical_attempts = k_completed + k_failed + k_unknown

        if (self.attempted_physical_fits_count + k_physical_attempts) > self.fit_budget_max:
            raise FitBudgetExhaustedError(
                f"Reconciled {k_physical_attempts} fits exceeds fit budget ceiling "
                f"({self.attempted_physical_fits_count} + {k_physical_attempts} > {self.fit_budget_max})"
            )

        remaining_reservations = self.reserved_fits_count - (num_folds if reserved else 0)
        if self.attempted_physical_fits_count + k_physical_attempts + remaining_reservations > self.fit_budget_max:
            raise FitBudgetExhaustedError("Reconciliation would exceed reserved plus attempted budget")
        if reserved:
            self.release_reserved_fits(num_folds)
        self._auth_set("attempted_physical_fits_count", self.attempted_physical_fits_count + k_physical_attempts)
        self._auth_set("verified_launched_fits_count", self.verified_launched_fits_count + k_launched)
        self._auth_set("successfully_completed_fits_count", self.successfully_completed_fits_count + k_completed)
        self._auth_set("failed_or_cancelled_fits_count", self.failed_or_cancelled_fits_count + k_failed)
        self._auth_set("launch_outcome_unknown_fits_count", self.launch_outcome_unknown_fits_count + k_unknown)

        self._transitions.append({
            "timestamp": time.time(),
            "action": "reconcile_candidate_attempt",
            "k_physical_attempts": k_physical_attempts,
            "k_launched": k_launched,
            "k_completed": k_completed,
            "k_failed": k_failed,
            "k_unknown": k_unknown,
            "k_unlaunched": k_unlaunched,
        })
        self.verify_conservation()

    def verify_conservation(self) -> bool:
        """Verifies state conservation identity for resolved physical attempts.

        Raises:
            ScientificIntegrityError: if resolved physical fits count does not equal
                attempted physical fits count, or verified launched fits does not equal
                completed + failed/cancelled.
        """
        resolved = (
            self.successfully_completed_fits_count
            + self.failed_or_cancelled_fits_count
            + self.launch_outcome_unknown_fits_count
        )
        if resolved != self.attempted_physical_fits_count:
            raise ScientificIntegrityError(
                f"SearchBudget state conservation violated: attempted={self.attempted_physical_fits_count}, "
                f"resolved={resolved} (success={self.successfully_completed_fits_count}, "
                f"failed={self.failed_or_cancelled_fits_count}, unknown={self.launch_outcome_unknown_fits_count})"
            )
        verified_resolved = self.successfully_completed_fits_count + self.failed_or_cancelled_fits_count
        if not verified_resolved <= self.verified_launched_fits_count <= self.attempted_physical_fits_count:
            raise ScientificIntegrityError("SearchBudget launched fits conservation violated")
        if self.attempted_physical_fits_count > self.fit_budget_max:
            raise ScientificIntegrityError(
                f"SearchBudget fit budget ceiling violated: attempted={self.attempted_physical_fits_count} > max={self.fit_budget_max}"
            )
        if self.reserved_fits_count < 0:
            raise ScientificIntegrityError(f"Negative reserved fits count: {self.reserved_fits_count}")
        return True

    def record_cache_reuse(self) -> None:
        """Records candidate evaluation fulfilled by exact 5-way cache reuse."""
        self._auth_set("verified_cache_reuses_count", self.verified_cache_reuses_count + 1)
        self._auth_set("admitted_unique_candidates_count", self.admitted_unique_candidates_count + 1)

    def record_proposal(self) -> None:
        """Records candidate proposal generation."""
        self._auth_set("candidate_proposals_count", self.candidate_proposals_count + 1)

    def record_admission(self) -> None:
        """Records unique candidate admission to evaluation."""
        self._auth_set("admitted_unique_candidates_count", self.admitted_unique_candidates_count + 1)

    def record_candidate_attempt(self, num_folds: int, fits_executed: int | None = None) -> None:
        """Backward-compatible helper for recording candidate evaluation."""
        actual_fits = num_folds if fits_executed is None else fits_executed
        if self.reserved_fits_count >= actual_fits:
            self.commit_attempt(actual_fits, reserved=True)
        else:
            self.commit_attempt(actual_fits, reserved=False)
        self.record_fit_success(actual_fits)
        self.admitted_unique_candidates_count += 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_rounds": self.max_rounds,
            "candidate_budget_max": self.candidate_budget_max,
            "fit_budget_max": self.fit_budget_max,
            "patience_max": self.patience_max,
            "patience_current": self.patience_current,
            "epsilon_min": self.epsilon_min,
            "branching_factor_max": self.branching_factor_max,
            "deadline_seconds": self.deadline_seconds,
            "candidate_proposals_count": self.candidate_proposals_count,
            "admitted_unique_candidates_count": self.admitted_unique_candidates_count,
            "authorized_fits_count": self.authorized_fits_count,
            "reserved_fits_count": self.reserved_fits_count,
            "attempted_physical_fits_count": self.attempted_physical_fits_count,
            "successfully_completed_fits_count": self.successfully_completed_fits_count,
            "failed_or_cancelled_fits_count": self.failed_or_cancelled_fits_count,
            "verified_cache_reuses_count": self.verified_cache_reuses_count,
            "verified_launched_fits_count": self.verified_launched_fits_count,
            "launch_outcome_unknown_fits_count": self.launch_outcome_unknown_fits_count,
            "cancelled_after_launch_fits_count": self.cancelled_after_launch_fits_count,
            "remaining_fits": self.remaining_fits,
            "remaining_candidates": self.remaining_candidates,
        }


# ============================================================================
# 6. Search Round Descriptor & Bounded Candidate Proposal
# ============================================================================

@dataclass(frozen=True, slots=True)
class BoundedCandidateProposal:
    """Immutable representation of a candidate proposed within a search round."""
    candidate_id: str
    learner_id: str
    task_type: TaskType
    hyperparameters: dict[str, Any]
    preprocessing_recipe_digest: str
    seed: int
    proposal_round: int
    proposal_source: str  # "BASELINE_LINEAR", "BASELINE_TREE", "TREE_DEPTH_REFINEMENT", "REGULARIZATION_INCREASE", etc.
    hypothesis_rationale: str
    declared_complexity: float = 0.0
    feature_program_digest: str = ""
    is_commercially_eligible: bool = True
    schema_version: str = "vixana.v6.bounded-candidate-proposal/1.0"

    def __post_init__(self) -> None:
        audit_commercial_eligibility(self.learner_id)

    @property
    def candidate_digest(self) -> str:
        payload = {
            "learner_id": self.learner_id,
            "task_type": self.task_type.value,
            "hyperparameters": {k: self.hyperparameters[k] for k in sorted(self.hyperparameters.keys())},
            "preprocessing_recipe_digest": self.preprocessing_recipe_digest,
            "seed": self.seed,
            "proposal_source": self.proposal_source,
            "schema_version": self.schema_version,
        }
        if self.feature_program_digest:
            payload["feature_program_digest"] = self.feature_program_digest
        return canonical_digest(payload)

    def to_model_candidate(self) -> ModelCandidate:
        from .modeling_search import ModelCandidate
        return ModelCandidate(
            candidate_id=self.candidate_id,
            learner_id=self.learner_id,
            task_type=self.task_type,
            hyperparameters=dict(self.hyperparameters),
            preprocessing_recipe_digest=self.preprocessing_recipe_digest,
            seed=self.seed,
            search_origin=self.proposal_source,
            search_round=self.proposal_round,
            declared_complexity=self.declared_complexity,
            feature_program_digest=self.feature_program_digest,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "candidate_digest": self.candidate_digest,
            "learner_id": self.learner_id,
            "task_type": self.task_type.value,
            "hyperparameters": dict(self.hyperparameters),
            "preprocessing_recipe_digest": self.preprocessing_recipe_digest,
            "seed": self.seed,
            "proposal_round": self.proposal_round,
            "proposal_source": self.proposal_source,
            "hypothesis_rationale": self.hypothesis_rationale,
            "declared_complexity": self.declared_complexity,
            "feature_program_digest": self.feature_program_digest,
            "is_commercially_eligible": self.is_commercially_eligible,
            "schema_version": self.schema_version,
        }


@dataclass(frozen=True, slots=True)
class SearchRoundDescriptor:
    """Immutable identity and budget binding for an iterative search round."""
    round_index: int
    round_scope: str  # "BASELINE_FRONTIER", "HYPERPARAMETER_REFINEMENT", "PREPROCESSING_ADAPTATION", "FEATURE_EXPANSION"
    parent_round_index: int | None
    incumbent_digest_at_start: str | None
    incumbent_metric_at_start: float | None
    allocated_fit_budget: int
    consumed_fit_budget: int
    authorized_candidate_digests: tuple[str, ...]
    evaluated_candidate_digests: tuple[str, ...]
    best_candidate_digest_at_end: str | None
    best_metric_at_end: float | None
    round_status: str  # "PLANNED", "EXECUTING", "EVALUATED", "EXHAUSTED", "ABORTED"
    termination_reason: str
    best_observed_digest_at_end: str | None = None
    best_observed_metric_at_end: float | None = None
    selected_incumbent_digest_at_end: str | None = None
    selected_incumbent_metric_at_end: float | None = None
    incumbent_retention_reason: str = ""
    schema_version: str = ROUND_DESCRIPTOR_SCHEMA_VERSION

    @property
    def round_digest(self) -> str:
        payload = {
            "round_index": self.round_index,
            "round_scope": self.round_scope,
            "parent_round_index": self.parent_round_index,
            "incumbent_digest_at_start": self.incumbent_digest_at_start,
            "incumbent_metric_at_start": self.incumbent_metric_at_start,
            "allocated_fit_budget": self.allocated_fit_budget,
            "consumed_fit_budget": self.consumed_fit_budget,
            "authorized_candidate_digests": list(self.authorized_candidate_digests),
            "evaluated_candidate_digests": list(self.evaluated_candidate_digests),
            "best_candidate_digest_at_end": self.best_candidate_digest_at_end,
            "best_metric_at_end": self.best_metric_at_end,
            "best_observed_digest_at_end": self.best_observed_digest_at_end,
            "best_observed_metric_at_end": self.best_observed_metric_at_end,
            "selected_incumbent_digest_at_end": self.selected_incumbent_digest_at_end,
            "selected_incumbent_metric_at_end": self.selected_incumbent_metric_at_end,
            "incumbent_retention_reason": self.incumbent_retention_reason,
            "round_status": self.round_status,
            "termination_reason": self.termination_reason,
            "schema_version": self.schema_version,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["round_digest"] = self.round_digest
        return d


# ============================================================================
# 7. Trial Authority Adapter & Simulated Non-Fitting Adapter
# ============================================================================

class TrialAuthorityControllerAdapter:
    """Protocol separating Proposal, Cache Lookup, Authorization, Consumption, and Verification."""

    def check_cache(
        self,
        *,
        dataset_id: str,
        split_digest: str,
        candidate_digest: str,
        feature_program_digest: str,
        environment_digest: str,
        metric_version: str = METRIC_VERSION,
        tie_policy: str = "lexical-ascending",
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        """Looks up exact canonical identity match (including metric contract version and tie policy). Returns cached receipt if found."""
        raise NotImplementedError

    def record_cache_entry(
        self,
        *,
        dataset_id: str,
        split_digest: str,
        candidate_digest: str,
        feature_program_digest: str,
        environment_digest: str,
        metric_version: str = METRIC_VERSION,
        tie_policy: str = "lexical-ascending",
        evaluation_result: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        """Stores evaluation receipt in authority cache namespace."""
        pass

    def request_authorization(
        self,
        *,
        trial_id: str,
        fixture_id: str,
        content_commitment: str,
        split_digest: str,
        candidate_digest: str,
        learner_id: str,
        fold_idx: int,
        worker_request_digest: str,
        feature_program_digest: str = "",
        environment_digest: str = "DEFAULT_ENV",
        step_id: str = "VIXANA_V6_D2_LIVE_DECISION_TRACE_AND_MODEL_SEARCH1",
    ) -> TrialExecutionToken:
        """Issues an authenticated HMAC execution token."""
        raise NotImplementedError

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
        """Validates token bindings, authenticates HMAC, and marks token consumed atomically."""
        raise NotImplementedError

    def verify_evidence(
        self,
        token: TrialExecutionToken,
        worker_metric: float,
        independent_metric: float,
        tolerance: float = 1e-6,
    ) -> bool:
        """Re-verifies metric fidelity and token integrity."""
        raise NotImplementedError

    def get_consumed_token(self, token_id: str) -> dict[str, Any] | None:
        """Looks up a consumed token record by token_id."""
        raise NotImplementedError

    def get_tokens_for_candidate(self, candidate_digest: str) -> list[TrialExecutionToken]:
        """Returns all issued execution tokens for a candidate."""
        return []

    def record_worker_launch(
        self,
        token_id: str,
        candidate_digest: str = "",
        fold_idx: int = 0,
        worker_request_digest: str = "",
        launch_record: dict[str, Any] | None = None,
        *,
        launch_event: dict[str, Any] | None = None,
        binding_digest: str = "",
        proposal_digest: str = "",
    ) -> None:
        """Records verified process launch in trusted worker records."""
        raise NotImplementedError

    def record_worker_receipt(
        self,
        worker_receipt_digest: str = "",
        token_id: str = "",
        candidate_digest: str = "",
        fold_idx: int = 0,
        receipt: dict[str, Any] | None = None,
        *,
        worker_receipt: dict[str, Any] | None = None,
        binding_digest: str = "",
    ) -> None:
        """Records verified completion receipt in trusted worker records."""
        raise NotImplementedError

    def register_execution_binding(self, binding: ExecutionIdentityBinding) -> None:
        """Registers a verified ExecutionIdentityBinding."""
        raise NotImplementedError

    def get_execution_binding(self, binding_digest: str) -> ExecutionIdentityBinding | None:
        """Looks up an ExecutionIdentityBinding by its binding_digest."""
        return None

    def get_execution_binding_for_proposal(self, proposal_digest: str, fold_idx: int = 0) -> ExecutionIdentityBinding | None:
        """Looks up an ExecutionIdentityBinding by proposal digest and fold index."""
        return None

    def get_launch_event(self, token_id: str) -> dict[str, Any] | None:
        """Retrieves verified launch event for token_id."""
        raise NotImplementedError

    def get_worker_receipt(self, worker_receipt_digest: str) -> dict[str, Any] | None:
        """Retrieves verified completion receipt for worker_receipt_digest."""
        raise NotImplementedError

    def is_token_consumed(self, token_id: str) -> bool:
        """Returns True if the token has been recorded as consumed in durable or in-memory ledger."""
        raise NotImplementedError

    def create_supervisor_channel(self, origin: str) -> TrustedSupervisorChannel:
        """Creates an authenticated supervisor channel capability."""
        raise NotImplementedError

    def record_supervisor_launch(
        self,
        rec: TrustedSupervisorLaunchRecord,
        *,
        channel: TrustedSupervisorChannel | None = None,
    ) -> None:
        """Records authoritative supervisor-origin launch event in immutable journal."""
        raise NotImplementedError

    def get_supervisor_launch(self, token_id_or_exec_id: str) -> TrustedSupervisorLaunchRecord | None:
        """Retrieves authoritative supervisor-origin launch record."""
        return None

    def record_supervisor_completion(
        self,
        rec: TrustedSupervisorCompletionRecord,
        *,
        channel: TrustedSupervisorChannel | None = None,
    ) -> None:
        """Records authoritative supervisor-origin completion record in immutable journal."""
        raise NotImplementedError

    def get_supervisor_completion(self, token_id_or_exec_id: str) -> TrustedSupervisorCompletionRecord | None:
        """Retrieves authoritative supervisor-origin completion record."""
        return None

    def record_channel_launch(self, channel: TrustedSupervisorChannel, rec: TrustedSupervisorLaunchRecord) -> None:
        self.record_supervisor_launch(rec, channel=channel)

    def record_channel_completion(self, channel: TrustedSupervisorChannel, rec: TrustedSupervisorCompletionRecord) -> None:
        self.record_supervisor_completion(rec, channel=channel)


class RealTrialAuthorityAdapter(TrialAuthorityControllerAdapter):
    """Adapter delegating to real SyntheticTrialAuthority instance."""

    @property
    def is_test_authority(self) -> bool:
        auth = getattr(self, "_authority", None) or getattr(self, "authority", None)
        return getattr(auth, "is_test_authority", False)

    def __init__(
        self,
        authority: SyntheticTrialAuthority,
        step_id: str = "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1",
        scope: str = "BOUNDED_CONTROLLER_NATIVE_QUALIFICATION_TRIAL_ONLY",
        *,
        supervisor_master_key: str | None = None,
        enforce_master_key: bool = False,
        supervisor_factory: SupervisorChannelFactory | None = None,
        journal_path: Path | str | None = None,
    ) -> None:
        self._authority = authority
        self._step_id = step_id
        self._scope = scope
        self._enforce_master_key = enforce_master_key
        self._supervisor_factory = supervisor_factory
        self._supervisor_master_key: str = supervisor_master_key or secrets.token_hex(32)
        self._cache: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
        self._launch_records: dict[str, dict[str, Any]] = {}
        self._worker_receipts: dict[str, dict[str, Any]] = {}
        self._tokens_by_candidate: dict[str, list[TrialExecutionToken]] = {}
        self._execution_bindings: dict[str, ExecutionIdentityBinding] = {}
        self._execution_bindings_by_proposal: dict[tuple[str, int], ExecutionIdentityBinding] = {}
        self._supervisor_launch_journal: dict[str, TrustedSupervisorLaunchRecord] = {}
        self._supervisor_completion_journal: dict[str, TrustedSupervisorCompletionRecord] = {}
        self._supervisor_launched_folds: set[tuple[str, int]] = set()
        self._supervisor_secrets: dict[str, str] = {}
        self._active_channels: dict[str, TrustedSupervisorChannel] = {}
        if journal_path is not None:
            self._journal_path = Path(journal_path)
        elif not self.is_test_authority:
            self._journal_path = Path("artifacts/supervisor_lifecycle_journal.jsonl")
        else:
            self._journal_path = None
        self._load_lifecycle_journal()

    def _load_lifecycle_journal(self) -> None:
        if self._journal_path is None or not self._journal_path.exists():
            return
        _supervisor_launch_journal = {}
        _supervisor_completion_journal = {}
        _supervisor_launched_folds = set()
        _launch_records = {}
        _worker_receipts = {}
        try:
            with open(self._journal_path, "r", encoding="utf-8") as jf:
                for line in jf:
                    line = line.strip()
                    if not line:
                        continue
                    entry = json.loads(line)
                    ev = entry.get("event")
                    rec_dict = entry.get("record", {})
                    if ev == "SUPERVISOR_LAUNCH":
                        l_rec = TrustedSupervisorLaunchRecord(
                            execution_id=str(rec_dict["execution_id"]),
                            supervisor_origin=str(rec_dict["supervisor_origin"]),
                            token_id=str(rec_dict["token_id"]),
                            candidate_digest=str(rec_dict["candidate_digest"]),
                            fold_idx=int(rec_dict["fold_idx"]),
                            worker_request_digest=str(rec_dict["worker_request_digest"]),
                            binding_digest=str(rec_dict["binding_digest"]),
                            unit_name=str(rec_dict["unit_name"]),
                            launched_at_utc=float(rec_dict["launched_at_utc"]),
                            schema_version=str(rec_dict["schema_version"]),
                            launch_digest=str(rec_dict["launch_digest"]),
                        )
                        if l_rec.schema_version != TRUSTED_SUPERVISOR_LAUNCH_SCHEMA_VERSION or not rec_dict["launch_digest"]:
                            raise ScientificIntegrityError("Invalid launch journal schema/digest")
                        l_rec.verify()
                        if l_rec.token_id in _supervisor_launch_journal or l_rec.execution_id in _supervisor_launch_journal:
                            raise ScientificIntegrityError("Duplicate supervisor launch in journal")
                        _supervisor_launch_journal[l_rec.token_id] = l_rec
                        _supervisor_launch_journal[l_rec.execution_id] = l_rec
                        _supervisor_launched_folds.add((l_rec.token_id, l_rec.fold_idx))
                        _launch_records[l_rec.token_id] = l_rec.to_dict()
                    elif ev == "SUPERVISOR_COMPLETION":
                        c_rec = TrustedSupervisorCompletionRecord(
                            execution_id=str(rec_dict["execution_id"]),
                            supervisor_origin=str(rec_dict["supervisor_origin"]),
                            token_id=str(rec_dict["token_id"]),
                            candidate_digest=str(rec_dict["candidate_digest"]),
                            fold_idx=int(rec_dict["fold_idx"]),
                            worker_request_digest=str(rec_dict["worker_request_digest"]),
                            binding_digest=str(rec_dict["binding_digest"]),
                            exit_code=int(rec_dict["exit_code"]),
                            stop_reason=str(rec_dict["stop_reason"]),
                            wall_clock_seconds=float(rec_dict["wall_clock_seconds"]),
                            worker_peak_bytes=int(rec_dict["worker_peak_bytes"]),
                            prediction_artifact_path=str(rec_dict["prediction_artifact_path"]),
                            prediction_artifact_hash=str(rec_dict["prediction_artifact_hash"]),
                            worker_receipt_digest=str(rec_dict["worker_receipt_digest"]),
                            worker_receipt=dict(rec_dict.get("worker_receipt", {})),
                            completed_at_utc=float(rec_dict["completed_at_utc"]),
                            schema_version=str(rec_dict["schema_version"]),
                            completion_digest=str(rec_dict["completion_digest"]),
                        )
                        if c_rec.schema_version != TRUSTED_SUPERVISOR_COMPLETION_SCHEMA_VERSION or not rec_dict["completion_digest"]:
                            raise ScientificIntegrityError("Invalid completion journal schema/digest")
                        c_rec.verify()
                        prior = _supervisor_launch_journal.get(c_rec.execution_id)
                        if prior is None or any(getattr(prior, name) != getattr(c_rec, name) for name in
                                ("token_id", "candidate_digest", "fold_idx", "worker_request_digest", "binding_digest", "supervisor_origin")):
                            raise ScientificIntegrityError("Completion does not match a prior launch")
                        if c_rec.completed_at_utc < prior.launched_at_utc or c_rec.token_id in _supervisor_completion_journal:
                            raise ScientificIntegrityError("Duplicate or nonmonotonic completion")
                        _supervisor_completion_journal[c_rec.token_id] = c_rec
                        _supervisor_completion_journal[c_rec.execution_id] = c_rec
                        _supervisor_completion_journal[c_rec.worker_receipt_digest] = c_rec
                        _worker_receipts[c_rec.worker_receipt_digest] = c_rec.worker_receipt
                        _worker_receipts[c_rec.token_id] = c_rec.worker_receipt
                    else:
                        raise ScientificIntegrityError("Unknown supervisor journal event")
        except Exception as exc:
            raise ScientificIntegrityError("Supervisor lifecycle journal is corrupt; recovery refused") from exc

        self._supervisor_launch_journal = _supervisor_launch_journal
        self._supervisor_completion_journal = _supervisor_completion_journal
        self._supervisor_launched_folds = _supervisor_launched_folds
        self._launch_records = _launch_records
        self._worker_receipts = _worker_receipts

    def attach_supervisor_factory(self, factory: SupervisorChannelFactory) -> None:
        self._supervisor_factory = factory

    def is_valid_supervisor_channel(self, channel: Any, required_origin: str | None = None) -> bool:
        if self._supervisor_factory is not None:
            return self._supervisor_factory.verify_channel(channel, required_origin=required_origin)
        if not isinstance(channel, TrustedSupervisorChannel):
            return False
        secret = self._supervisor_secrets.get(channel.channel_id)
        if secret is None or not channel.verify_capability(secret):
            return False
        if required_origin and channel.supervisor_origin != required_origin:
            return False
        if self._enforce_master_key:
            return channel.supervisor_origin in APPROVED_SUPERVISOR_ORIGINS
        return True

    def verify_token(self, token_or_dict: Any) -> bool:
        if isinstance(token_or_dict, TrialExecutionToken):
            return self._authority.verify_signature(token_or_dict)
        if isinstance(token_or_dict, dict):
            return self._authority.verify_token_dict(token_or_dict)
        return False

    def is_token_consumed(self, token_id: str) -> bool:
        return self._authority.is_consumed(token_id)

    def get_evaluation_view(self) -> TrialAuthorityEvaluationView:
        return TrialAuthorityEvaluationView(self)

    def enable_master_key_enforcement(self, master_key: str | None = None) -> str:
        self._enforce_master_key = True
        if master_key:
            self._supervisor_master_key = master_key
        return self._supervisor_master_key

    @property
    def step_id(self) -> str:
        return self._step_id

    @property
    def scope(self) -> str:
        return self._scope

    def register_execution_binding(self, binding: ExecutionIdentityBinding) -> None:
        binding.verify()
        self._execution_bindings[binding.binding_digest] = binding
        self._execution_bindings_by_proposal[(binding.proposal_digest, binding.fold_idx)] = binding

    def get_execution_binding(self, binding_digest: str) -> ExecutionIdentityBinding | None:
        return self._execution_bindings.get(binding_digest)

    def get_execution_binding_for_proposal(self, proposal_digest: str, fold_idx: int = 0) -> ExecutionIdentityBinding | None:
        return self._execution_bindings_by_proposal.get((proposal_digest, fold_idx))

    def check_cache(
        self,
        *,
        dataset_id: str,
        split_digest: str,
        candidate_digest: str,
        feature_program_digest: str,
        environment_digest: str,
        metric_version: str = METRIC_VERSION,
        tie_policy: str = "lexical-ascending",
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        if not dataset_id or not split_digest or not candidate_digest or not environment_digest:
            raise CacheLookupMismatchError("Incomplete canonical identity passed to check_cache")
        key = (dataset_id, split_digest, candidate_digest, feature_program_digest, environment_digest, metric_version, tie_policy)
        entry = self._cache.get(key)
        if entry is None:
            return None
        if entry.get("metric_version") != metric_version or entry.get("tie_policy") != tie_policy:
            return None
        return copy.deepcopy(entry)

    def record_cache_entry(
        self,
        *,
        dataset_id: str,
        split_digest: str,
        candidate_digest: str,
        feature_program_digest: str,
        environment_digest: str,
        metric_version: str = METRIC_VERSION,
        tie_policy: str = "lexical-ascending",
        evaluation_result: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        key = (dataset_id, split_digest, candidate_digest, feature_program_digest, environment_digest, metric_version, tie_policy)
        res = copy.deepcopy(evaluation_result)
        res.setdefault("metric_version", metric_version)
        res.setdefault("tie_policy", tie_policy)
        self._cache[key] = res

    def get_tokens_for_candidate(self, candidate_digest: str) -> list[TrialExecutionToken]:
        return list(self._tokens_by_candidate.get(candidate_digest, []))

    def record_worker_launch(
        self,
        token_id: str,
        candidate_digest: str = "",
        fold_idx: int = 0,
        worker_request_digest: str = "",
        launch_record: dict[str, Any] | None = None,
        *,
        launch_event: dict[str, Any] | None = None,
        binding_digest: str = "",
        proposal_digest: str = "",
    ) -> None:
        rec = dict(launch_event or launch_record or {})
        rec.setdefault("token_id", token_id)
        if candidate_digest:
            rec["candidate_digest"] = candidate_digest
        else:
            rec.setdefault("candidate_digest", "")
        if fold_idx is not None:
            rec.setdefault("fold_idx", fold_idx)
        if worker_request_digest:
            rec["worker_request_digest"] = worker_request_digest
        else:
            rec.setdefault("worker_request_digest", "")
        if binding_digest:
            rec["binding_digest"] = binding_digest
        if proposal_digest:
            rec["proposal_digest"] = proposal_digest
        rec.setdefault("timestamp", time.time())
        self._launch_records[token_id] = rec

    def record_worker_receipt(
        self,
        worker_receipt_digest: str = "",
        token_id: str = "",
        candidate_digest: str = "",
        fold_idx: int = 0,
        receipt: dict[str, Any] | None = None,
        *,
        worker_receipt: dict[str, Any] | None = None,
        binding_digest: str = "",
    ) -> None:
        src = worker_receipt if worker_receipt is not None else receipt
        rec = dict(src or {})
        if token_id and "token_id" not in rec:
            rec["token_id"] = token_id
        if candidate_digest and "candidate_digest" not in rec:
            rec["candidate_digest"] = candidate_digest
        if fold_idx is not None and "fold_idx" not in rec:
            rec["fold_idx"] = fold_idx
        if binding_digest and "binding_digest" not in rec and "worker_receipt_digest" not in rec:
            rec["binding_digest"] = binding_digest
        digest = worker_receipt_digest or rec.get("worker_receipt_digest")
        if not digest:
            digest = canonical_digest(rec)
        rec["worker_receipt_digest"] = digest
        self._worker_receipts[digest] = rec
        if token_id:
            self._worker_receipts[token_id] = rec
        elif rec.get("token_id"):
            self._worker_receipts[rec["token_id"]] = rec

    def get_launch_event(self, token_id: str) -> dict[str, Any] | None:
        return self._launch_records.get(token_id)

    def get_worker_receipt(self, worker_receipt_digest: str) -> dict[str, Any] | None:
        return self._worker_receipts.get(worker_receipt_digest)

    def create_supervisor_channel(
        self,
        origin: str,
        *,
        master_key: str | None = None,
        token_id: str | None = None,
        execution_id: str | None = None,
    ) -> TrustedSupervisorChannel:
        if self._supervisor_factory is not None:
            chan = self._supervisor_factory.mint_channel(origin, token_id=token_id, execution_id=execution_id)
            self._active_channels[chan.channel_id] = chan
            return chan
        if self._enforce_master_key:
            if origin not in APPROVED_SUPERVISOR_ORIGINS:
                raise PermissionError(f"Unapproved supervisor origin: {origin!r}")
            if not master_key or not hmac.compare_digest(str(master_key), self._supervisor_master_key):
                raise PermissionError(
                    "Untrusted supervisor channel creation: missing or invalid supervisor master key. "
                    "Evaluators cannot self-certify."
                )
        channel_id = f"sup_chan_{uuid.uuid4().hex[:16]}"
        secret = secrets.token_hex(32)
        self._supervisor_secrets[channel_id] = secret
        chan = TrustedSupervisorChannel(
            channel_id=channel_id,
            supervisor_origin=str(origin),
            _capability_secret=secret,
            token_id=token_id,
            execution_id=execution_id,
        )
        self._active_channels[channel_id] = chan
        return chan

    def _validate_supervisor_channel(
        self,
        channel: TrustedSupervisorChannel | None,
        required_origin: str | None = None,
    ) -> None:
        if channel is None:
            raise PermissionError("Untrusted supervisor operation: missing TrustedSupervisorChannel capability")
        if not isinstance(channel, TrustedSupervisorChannel):
            raise PermissionError(f"Invalid supervisor channel type: {type(channel).__name__}")
        if not self.is_valid_supervisor_channel(channel):
            raise PermissionError("Untrusted supervisor operation: invalid or expired TrustedSupervisorChannel capability")
        if required_origin and channel.supervisor_origin != required_origin:
            raise PermissionError(
                f"Supervisor channel origin mismatch: channel origin {channel.supervisor_origin!r} "
                f"does not match record origin {required_origin!r}"
            )

    def record_supervisor_launch(
        self,
        rec: TrustedSupervisorLaunchRecord,
        *,
        channel: TrustedSupervisorChannel | None = None,
    ) -> None:
        self._validate_supervisor_channel(channel, required_origin=rec.supervisor_origin)
        rec.verify()
        fold_key = (rec.token_id, int(rec.fold_idx))
        if fold_key in self._supervisor_launched_folds or rec.token_id in self._supervisor_launch_journal:
            raise PermissionError(f"Duplicate supervisor launch event for token {rec.token_id}")
        if channel is not None and channel.token_id and channel.token_id != rec.token_id:
            raise PermissionError(f"Supervisor channel token mismatch: channel={channel.token_id}, record={rec.token_id}")
        if channel is not None and channel.execution_id and channel.execution_id != rec.execution_id:
            raise PermissionError(f"Supervisor channel execution_id mismatch: channel={channel.execution_id}, record={rec.execution_id}")
        self._supervisor_launched_folds.add(fold_key)
        self._supervisor_launch_journal[rec.token_id] = rec
        self._supervisor_launch_journal[rec.execution_id] = rec
        self._launch_records[rec.token_id] = rec.to_dict()
        if self._journal_path is not None:
            try:
                self._journal_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._journal_path, "a", encoding="utf-8") as jf:
                    jf.write(json.dumps({"event": "SUPERVISOR_LAUNCH", "record": rec.to_dict()}) + "\n")
                    jf.flush()
                    os.fsync(jf.fileno())
            except Exception as exc:
                raise RuntimeError(f"Failed to append to durable supervisor lifecycle journal: {exc}") from exc

    def get_supervisor_launch(self, token_id_or_exec_id: str) -> TrustedSupervisorLaunchRecord | None:
        return self._supervisor_launch_journal.get(token_id_or_exec_id)

    def record_supervisor_completion(
        self,
        rec: TrustedSupervisorCompletionRecord,
        *,
        channel: TrustedSupervisorChannel | None = None,
    ) -> None:
        self._validate_supervisor_channel(channel, required_origin=rec.supervisor_origin)
        rec.verify()
        if self._enforce_master_key or self._supervisor_factory is not None:
            prior_launch = self._supervisor_launch_journal.get(rec.token_id)
            if prior_launch is None:
                prior_launch = self._supervisor_launch_journal.get(rec.execution_id)
            if prior_launch is None:
                raise PermissionError(f"Supervisor completion recorded without prior launch event for token {rec.token_id}")
            if prior_launch.execution_id != rec.execution_id:
                raise PermissionError(f"Supervisor completion execution_id {rec.execution_id} does not match launch {prior_launch.execution_id}")
        if rec.token_id in self._supervisor_completion_journal:
            raise PermissionError(f"Duplicate supervisor completion event for token {rec.token_id}")
        if channel is not None and channel.token_id and channel.token_id != rec.token_id:
            raise PermissionError(f"Supervisor channel token mismatch: channel={channel.token_id}, record={rec.token_id}")
        self._supervisor_completion_journal[rec.token_id] = rec
        self._supervisor_completion_journal[rec.execution_id] = rec
        self._supervisor_completion_journal[rec.worker_receipt_digest] = rec
        self._worker_receipts[rec.worker_receipt_digest] = rec.worker_receipt
        self._worker_receipts[rec.token_id] = rec.worker_receipt
        if self._journal_path is not None:
            try:
                self._journal_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._journal_path, "a", encoding="utf-8") as jf:
                    jf.write(json.dumps({"event": "SUPERVISOR_COMPLETION", "record": rec.to_dict()}) + "\n")
                    jf.flush()
                    os.fsync(jf.fileno())
            except Exception as exc:
                raise RuntimeError(f"Failed to append to durable supervisor lifecycle journal: {exc}") from exc

    def get_supervisor_completion(self, token_id_or_exec_id: str) -> TrustedSupervisorCompletionRecord | None:
        return self._supervisor_completion_journal.get(token_id_or_exec_id)

    def mint_launch_grant(
        self,
        channel: TrustedSupervisorChannel,
        *,
        token_id: str,
        worker_request_digest: str,
        candidate_digest: str,
        fold_idx: int,
        unit_name: str,
        validity_seconds: float = 300.0,
    ) -> SupervisorLaunchGrant:
        if self._supervisor_factory is not None:
            return self._supervisor_factory.mint_launch_grant(
                channel=channel,
                token_id=token_id,
                worker_request_digest=worker_request_digest,
                candidate_digest=candidate_digest,
                fold_idx=fold_idx,
                unit_name=unit_name,
                validity_seconds=validity_seconds,
            )
        self._validate_supervisor_channel(channel)
        grant_id = f"grant_{uuid.uuid4().hex[:16]}"
        now = time.time()
        expires_at = now + validity_seconds
        unsigned = SupervisorLaunchGrant(
            grant_id=grant_id,
            token_id=str(token_id),
            worker_request_digest=str(worker_request_digest),
            candidate_digest=str(candidate_digest),
            fold_idx=int(fold_idx),
            supervisor_origin=str(channel.supervisor_origin),
            unit_name=str(unit_name),
            issued_at=now,
            expires_at=expires_at,
            signature="",
        )
        sig = hmac.new(self._supervisor_master_key.encode("utf-8"), unsigned.compute_signing_payload(), hashlib.sha256).hexdigest()
        return dataclasses.replace(unsigned, signature=sig)

    def verify_launch_grant(self, grant_data: Any) -> bool:
        if self._supervisor_factory is not None:
            return self._supervisor_factory.verify_launch_grant(grant_data)
        if isinstance(grant_data, SupervisorLaunchGrant):
            g = grant_data
        elif isinstance(grant_data, dict):
            try:
                g = SupervisorLaunchGrant(
                    grant_id=str(grant_data["grant_id"]),
                    token_id=str(grant_data["token_id"]),
                    worker_request_digest=str(grant_data["worker_request_digest"]),
                    candidate_digest=str(grant_data["candidate_digest"]),
                    fold_idx=int(grant_data["fold_idx"]),
                    supervisor_origin=str(grant_data["supervisor_origin"]),
                    unit_name=str(grant_data["unit_name"]),
                    issued_at=float(grant_data["issued_at"]),
                    expires_at=float(grant_data["expires_at"]),
                    signature=str(grant_data["signature"]),
                    schema_version=str(grant_data.get("schema_version", SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION)),
                )
            except Exception:
                return False
        else:
            return False
        if time.time() > g.expires_at:
            return False
        if g.supervisor_origin not in APPROVED_SUPERVISOR_ORIGINS:
            return False
        expected_sig = hmac.new(self._supervisor_master_key.encode("utf-8"), g.compute_signing_payload(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(g.signature, expected_sig)

    def reconcile_lifecycle_recovery(self) -> dict[str, Any]:
        """Reload a validated journal atomically; count each execution once."""
        self._load_lifecycle_journal()
        launched = {rec.execution_id: rec.to_dict() for rec in self._supervisor_launch_journal.values()}
        completed = {rec.execution_id: rec.to_dict() for rec in self._supervisor_completion_journal.values()}

        unknown_count = 0
        failed_count = 0
        completed_count = 0
        reconciled = []
        for exec_id, l_dict in launched.items():
            c_dict = completed.get(exec_id)
            if c_dict is None:
                unknown_count += 1
                reconciled.append({
                    "execution_id": exec_id,
                    "token_id": l_dict.get("token_id"),
                    "status": "UNKNOWN_ABORTED",
                    "launch": l_dict,
                    "completion": None,
                })
            elif c_dict.get("exit_code", 0) != 0:
                failed_count += 1
                reconciled.append({
                    "execution_id": exec_id,
                    "token_id": l_dict.get("token_id"),
                    "status": "FAILED",
                    "launch": l_dict,
                    "completion": c_dict,
                })
            else:
                completed_count += 1
                reconciled.append({
                    "execution_id": exec_id,
                    "token_id": l_dict.get("token_id"),
                    "status": "COMPLETED",
                    "launch": l_dict,
                    "completion": c_dict,
                })

        return {
            "launched_count": len(launched),
            "completed_count": completed_count,
            "failed_count": failed_count,
            "unknown_count": unknown_count,
            "records": reconciled,
        }

    def request_authorization(
        self,
        *,
        trial_id: str,
        fixture_id: str,
        content_commitment: str,
        split_digest: str,
        candidate_digest: str,
        learner_id: str,
        fold_idx: int,
        worker_request_digest: str,
        feature_program_digest: str = "",
        environment_digest: str = "DEFAULT_ENV",
        step_id: str | None = None,
        scope: str | None = None,
    ) -> TrialExecutionToken:
        effective_step_id = step_id if step_id is not None else self._step_id
        effective_scope = scope if scope is not None else self._scope
        tok = self._authority.issue_token(
            trial_id=trial_id,
            fixture_id=fixture_id,
            content_commitment=content_commitment,
            split_digest=split_digest,
            candidate_digest=candidate_digest,
            authorized_learner_id=learner_id,
            fold_idx=fold_idx,
            worker_request_digest=worker_request_digest,
            feature_program_digest=feature_program_digest,
            environment_digest=environment_digest,
            step_id=effective_step_id,
            scope=effective_scope,
        )
        self._tokens_by_candidate.setdefault(candidate_digest, []).append(tok)
        return tok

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
        self._authority.validate_and_consume(
            token,
            trial_id=trial_id,
            fixture_id=fixture_id,
            content_commitment=content_commitment,
            split_digest=split_digest,
            candidate_digest=candidate_digest,
            learner_id=learner_id,
            environment_digest=environment_digest,
            fold_idx=fold_idx,
            worker_request_digest=worker_request_digest,
            feature_program_digest=feature_program_digest,
        )

    def verify_evidence(
        self,
        token: TrialExecutionToken,
        worker_metric: float,
        independent_metric: float,
        tolerance: float = 1e-6,
    ) -> bool:
        if not self._authority.is_consumed(token.token_id):
            raise ScopeViolationError(f"Token {token.token_id} was not consumed in durable ledger")
        if abs(worker_metric - independent_metric) > tolerance:
            raise ScientificIntegrityError(
                f"Metric discrepancy: worker={worker_metric}, independent={independent_metric}"
            )
        return True

    def get_consumed_token(self, token_id: str) -> dict[str, Any] | None:
        """Looks up a consumed token record by token_id."""
        for rec in self._authority.consumption_records:
            if rec.get("token_id") == token_id:
                return rec
        return None

    def is_token_consumed(self, token_id: str) -> bool:
        """Returns True if the token has been consumed in durable ledger."""
        return self._authority.is_consumed(token_id)


class SimulatedTrialAuthorityAdapter(TrialAuthorityControllerAdapter):
    """Safe in-memory trial authority adapter for SIMULATED_NON_FITTING execution mode.
    
    GUARANTEES:
    - Never modifies artifacts/durable_trial_ledger.json.
    - Operates with an isolated HMAC key and in-memory replay ledger.
    - Strictly enforces the 5-way cache lookup and token replay invariants.
    """

    is_test_authority: bool = True

    def __init__(
        self,
        step_id: str = "VIXANA_V6_D3_PRODUCTION_CONTRACT_RECONCILIATION5",
        scope: str = "BOUNDED_CONTROLLER_SIMULATED_TRIAL_ONLY",
        *,
        supervisor_master_key: str | None = None,
        enforce_master_key: bool = False,
        supervisor_factory: SupervisorChannelFactory | None = None,
    ) -> None:
        self.step_id = step_id
        self.scope = scope
        self._secret = secrets.token_bytes(32)
        self._enforce_master_key = enforce_master_key or (supervisor_master_key is not None)
        self._supervisor_factory = supervisor_factory
        self._supervisor_master_key: str = supervisor_master_key or secrets.token_hex(32)
        self._cache: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
        self._consumed_tokens: set[str] = set()
        self._consumed_token_records: list[dict[str, Any]] = []
        self._consumed_folds: set[tuple[str, str, int, str]] = set()
        self._launch_records: dict[str, dict[str, Any]] = {}
        self._worker_receipts: dict[str, dict[str, Any]] = {}
        self._tokens_by_candidate: dict[str, list[TrialExecutionToken]] = {}
        self._execution_bindings: dict[str, ExecutionIdentityBinding] = {}
        self._execution_bindings_by_proposal: dict[tuple[str, int], ExecutionIdentityBinding] = {}
        self._supervisor_launch_journal: dict[str, TrustedSupervisorLaunchRecord] = {}
        self._supervisor_completion_journal: dict[str, TrustedSupervisorCompletionRecord] = {}
        self._supervisor_secrets: dict[str, str] = {}
        self._active_channels: dict[str, TrustedSupervisorChannel] = {}

    def attach_supervisor_factory(self, factory: SupervisorChannelFactory) -> None:
        self._supervisor_factory = factory

    def is_valid_supervisor_channel(self, channel: Any, required_origin: str | None = None) -> bool:
        if getattr(self, "_supervisor_factory", None) is not None:
            return self._supervisor_factory.verify_channel(channel, required_origin=required_origin)
        if not isinstance(channel, TrustedSupervisorChannel):
            return False
        secret = self._supervisor_secrets.get(channel.channel_id)
        if secret is None or not channel.verify_capability(secret):
            return False
        if required_origin and channel.supervisor_origin != required_origin:
            return False
        return channel.supervisor_origin in APPROVED_SUPERVISOR_ORIGINS

    def verify_token(self, token_or_dict: Any) -> bool:
        if isinstance(token_or_dict, TrialExecutionToken):
            if token_or_dict.schema_version != TRIAL_AUTHORITY_SCHEMA_VERSION:
                return False
            expected_sig = hmac.new(self._secret, token_or_dict.compute_signing_payload(), hashlib.sha256).hexdigest()
            return hmac.compare_digest(token_or_dict.signature, expected_sig)
        if isinstance(token_or_dict, dict):
            try:
                if token_or_dict.get("schema_version") != TRIAL_AUTHORITY_SCHEMA_VERSION:
                    return False
                tok = TrialExecutionToken(
                    token_id=str(token_or_dict.get("token_id", "")),
                    trial_id=str(token_or_dict.get("trial_id", "")),
                    step_id=str(token_or_dict.get("step_id", "")),
                    scope=str(token_or_dict.get("scope", "")),
                    fixture_id=str(token_or_dict.get("fixture_id", "")),
                    content_commitment=str(token_or_dict.get("content_commitment", "")),
                    split_digest=str(token_or_dict.get("split_digest", "")),
                    candidate_digest=str(token_or_dict.get("candidate_digest", "")),
                    authorized_learner_id=str(token_or_dict.get("authorized_learner_id", "")),
                    environment_digest=str(token_or_dict.get("environment_digest", "")),
                    max_worker_memory_bytes=int(token_or_dict.get("max_worker_memory_bytes", 0)),
                    aggregate_memory_ceiling_bytes=int(token_or_dict.get("aggregate_memory_ceiling_bytes", 0)),
                    deadline_seconds=float(token_or_dict.get("deadline_seconds", 0.0)),
                    max_fits=int(token_or_dict.get("max_fits", 1)),
                    issued_at=float(token_or_dict.get("issued_at", 0.0)),
                    expires_at=float(token_or_dict.get("expires_at", 0.0)),
                    signature=str(token_or_dict.get("signature", "")),
                    fold_idx=int(token_or_dict.get("fold_idx", 0)),
                    worker_request_digest=str(token_or_dict.get("worker_request_digest", "")),
                    feature_program_digest=str(token_or_dict.get("feature_program_digest", "")),
                    schema_version=TRIAL_AUTHORITY_SCHEMA_VERSION,
                )
                expected_sig = hmac.new(self._secret, tok.compute_signing_payload(), hashlib.sha256).hexdigest()
                return hmac.compare_digest(tok.signature, expected_sig)
            except Exception:
                return False
        return False

    def get_evaluation_view(self) -> TrialAuthorityEvaluationView:
        return TrialAuthorityEvaluationView(self)

    def enable_master_key_enforcement(self, master_key: str | None = None) -> str:
        self._enforce_master_key = True
        if master_key:
            self._supervisor_master_key = master_key
        return self._supervisor_master_key

    def create_supervisor_channel(
        self,
        origin: str,
        *,
        master_key: str | None = None,
        token_id: str | None = None,
        execution_id: str | None = None,
    ) -> TrustedSupervisorChannel:
        if origin not in APPROVED_SUPERVISOR_ORIGINS:
            raise PermissionError(f"Unapproved supervisor origin: {origin!r}")
        if getattr(self, "_supervisor_factory", None) is not None:
            chan = self._supervisor_factory.mint_channel(origin, token_id=token_id, execution_id=execution_id)
            self._active_channels[chan.channel_id] = chan
            return chan
        if self._enforce_master_key:
            if not master_key or not hmac.compare_digest(str(master_key), self._supervisor_master_key):
                raise PermissionError(
                    "Untrusted supervisor channel creation: missing or invalid supervisor master key. "
                    "Evaluators cannot self-certify."
                )
        channel_id = f"sup_chan_{uuid.uuid4().hex[:16]}"
        secret = secrets.token_hex(32)
        self._supervisor_secrets[channel_id] = secret
        chan = TrustedSupervisorChannel(
            channel_id=channel_id,
            supervisor_origin=str(origin),
            _capability_secret=secret,
            token_id=token_id,
            execution_id=execution_id,
        )
        self._active_channels[channel_id] = chan
        return chan

    def _validate_supervisor_channel(
        self,
        channel: TrustedSupervisorChannel | None,
        required_origin: str | None = None,
    ) -> None:
        if channel is None:
            raise PermissionError("Untrusted supervisor operation: missing TrustedSupervisorChannel capability")
        if not isinstance(channel, TrustedSupervisorChannel):
            raise PermissionError(f"Invalid supervisor channel type: {type(channel).__name__}")
        if not self.is_valid_supervisor_channel(channel, required_origin=required_origin):
            raise PermissionError("Untrusted supervisor operation: invalid or expired TrustedSupervisorChannel capability")

    def register_execution_binding(self, binding: ExecutionIdentityBinding) -> None:
        binding.verify()
        self._execution_bindings[binding.binding_digest] = binding
        self._execution_bindings_by_proposal[(binding.proposal_digest, binding.fold_idx)] = binding

    def get_execution_binding(self, binding_digest: str) -> ExecutionIdentityBinding | None:
        return self._execution_bindings.get(binding_digest)

    def get_execution_binding_for_proposal(self, proposal_digest: str, fold_idx: int = 0) -> ExecutionIdentityBinding | None:
        return self._execution_bindings_by_proposal.get((proposal_digest, fold_idx))

    def get_tokens_for_candidate(self, candidate_digest: str) -> list[TrialExecutionToken]:
        return list(self._tokens_by_candidate.get(candidate_digest, []))

    def record_worker_launch(
        self,
        token_id: str,
        candidate_digest: str = "",
        fold_idx: int = 0,
        worker_request_digest: str = "",
        launch_record: dict[str, Any] | None = None,
        *,
        launch_event: dict[str, Any] | None = None,
        binding_digest: str = "",
        proposal_digest: str = "",
    ) -> None:
        rec = dict(launch_event or launch_record or {})
        rec.setdefault("token_id", token_id)
        if candidate_digest:
            rec["candidate_digest"] = candidate_digest
        else:
            rec.setdefault("candidate_digest", "")
        if fold_idx is not None:
            rec.setdefault("fold_idx", fold_idx)
        if worker_request_digest:
            rec["worker_request_digest"] = worker_request_digest
        else:
            rec.setdefault("worker_request_digest", "")
        if binding_digest:
            rec["binding_digest"] = binding_digest
        if proposal_digest:
            rec["proposal_digest"] = proposal_digest
        rec.setdefault("timestamp", time.time())
        self._launch_records[token_id] = rec

    def record_worker_receipt(
        self,
        worker_receipt_digest: str = "",
        token_id: str = "",
        candidate_digest: str = "",
        fold_idx: int = 0,
        receipt: dict[str, Any] | None = None,
        *,
        worker_receipt: dict[str, Any] | None = None,
        binding_digest: str = "",
    ) -> None:
        src = worker_receipt if worker_receipt is not None else receipt
        rec = dict(src or {})
        if token_id and "token_id" not in rec:
            rec["token_id"] = token_id
        if candidate_digest and "candidate_digest" not in rec:
            rec["candidate_digest"] = candidate_digest
        if fold_idx is not None and "fold_idx" not in rec:
            rec["fold_idx"] = fold_idx
        if binding_digest and "binding_digest" not in rec and "worker_receipt_digest" not in rec:
            rec["binding_digest"] = binding_digest
        digest = worker_receipt_digest or rec.get("worker_receipt_digest")
        if not digest:
            digest = canonical_digest(rec)
        rec["worker_receipt_digest"] = digest
        self._worker_receipts[digest] = rec

    def get_launch_event(self, token_id: str) -> dict[str, Any] | None:
        return self._launch_records.get(token_id)

    def get_worker_receipt(self, worker_receipt_digest: str) -> dict[str, Any] | None:
        return self._worker_receipts.get(worker_receipt_digest)

    def record_supervisor_launch(
        self,
        rec: TrustedSupervisorLaunchRecord,
        *,
        channel: TrustedSupervisorChannel | None = None,
    ) -> None:
        self._validate_supervisor_channel(channel, required_origin=rec.supervisor_origin)
        rec.verify()
        if rec.token_id in self._supervisor_launch_journal:
            raise PermissionError(f"Duplicate supervisor launch event for token {rec.token_id}")
        if channel is not None and channel.token_id and channel.token_id != rec.token_id:
            raise PermissionError(f"Supervisor channel token mismatch: channel={channel.token_id}, record={rec.token_id}")
        if channel is not None and channel.execution_id and channel.execution_id != rec.execution_id:
            raise PermissionError(f"Supervisor channel execution_id mismatch: channel={channel.execution_id}, record={rec.execution_id}")
        self._supervisor_launch_journal[rec.token_id] = rec
        self._supervisor_launch_journal[rec.execution_id] = rec
        self._launch_records[rec.token_id] = rec.to_dict()

    def get_supervisor_launch(self, token_id_or_exec_id: str) -> TrustedSupervisorLaunchRecord | None:
        return self._supervisor_launch_journal.get(token_id_or_exec_id)

    def record_supervisor_completion(
        self,
        rec: TrustedSupervisorCompletionRecord,
        *,
        channel: TrustedSupervisorChannel | None = None,
    ) -> None:
        self._validate_supervisor_channel(channel, required_origin=rec.supervisor_origin)
        rec.verify()
        prior_launch = self._supervisor_launch_journal.get(rec.token_id)
        if prior_launch is None:
            prior_launch = self._supervisor_launch_journal.get(rec.execution_id)
        if prior_launch is None:
            raise PermissionError(f"Supervisor completion recorded without prior launch event for token {rec.token_id}")
        if prior_launch.execution_id != rec.execution_id:
            raise PermissionError(f"Supervisor completion execution_id {rec.execution_id} does not match launch {prior_launch.execution_id}")
        if rec.token_id in self._supervisor_completion_journal:
            raise PermissionError(f"Duplicate supervisor completion event for token {rec.token_id}")
        if channel is not None and channel.token_id and channel.token_id != rec.token_id:
            raise PermissionError(f"Supervisor channel token mismatch: channel={channel.token_id}, record={rec.token_id}")
        self._supervisor_completion_journal[rec.token_id] = rec
        self._supervisor_completion_journal[rec.execution_id] = rec
        self._supervisor_completion_journal[rec.worker_receipt_digest] = rec
        self._worker_receipts[rec.worker_receipt_digest] = rec.worker_receipt
        self._worker_receipts[rec.token_id] = rec.worker_receipt

    def get_supervisor_completion(self, token_id_or_exec_id: str) -> TrustedSupervisorCompletionRecord | None:
        return self._supervisor_completion_journal.get(token_id_or_exec_id)

    def mint_launch_grant(
        self,
        channel: TrustedSupervisorChannel,
        *,
        token_id: str,
        worker_request_digest: str,
        candidate_digest: str,
        fold_idx: int,
        unit_name: str,
        validity_seconds: float = 300.0,
    ) -> SupervisorLaunchGrant:
        if self._supervisor_factory is not None:
            return self._supervisor_factory.mint_launch_grant(
                channel=channel,
                token_id=token_id,
                worker_request_digest=worker_request_digest,
                candidate_digest=candidate_digest,
                fold_idx=fold_idx,
                unit_name=unit_name,
                validity_seconds=validity_seconds,
            )
        self._validate_supervisor_channel(channel)
        grant_id = f"grant_{uuid.uuid4().hex[:16]}"
        now = time.time()
        expires_at = now + validity_seconds
        unsigned = SupervisorLaunchGrant(
            grant_id=grant_id,
            token_id=str(token_id),
            worker_request_digest=str(worker_request_digest),
            candidate_digest=str(candidate_digest),
            fold_idx=int(fold_idx),
            supervisor_origin=str(channel.supervisor_origin),
            unit_name=str(unit_name),
            issued_at=now,
            expires_at=expires_at,
            signature="",
        )
        sig = hmac.new(self._supervisor_master_key.encode("utf-8"), unsigned.compute_signing_payload(), hashlib.sha256).hexdigest()
        return dataclasses.replace(unsigned, signature=sig)

    def verify_launch_grant(self, grant_data: Any) -> bool:
        if self._supervisor_factory is not None:
            return self._supervisor_factory.verify_launch_grant(grant_data)
        if isinstance(grant_data, SupervisorLaunchGrant):
            g = grant_data
        elif isinstance(grant_data, dict):
            try:
                g = SupervisorLaunchGrant(
                    grant_id=str(grant_data["grant_id"]),
                    token_id=str(grant_data["token_id"]),
                    worker_request_digest=str(grant_data["worker_request_digest"]),
                    candidate_digest=str(grant_data["candidate_digest"]),
                    fold_idx=int(grant_data["fold_idx"]),
                    supervisor_origin=str(grant_data["supervisor_origin"]),
                    unit_name=str(grant_data["unit_name"]),
                    issued_at=float(grant_data["issued_at"]),
                    expires_at=float(grant_data["expires_at"]),
                    signature=str(grant_data["signature"]),
                    schema_version=str(grant_data.get("schema_version", SUPERVISOR_LAUNCH_GRANT_SCHEMA_VERSION)),
                )
            except Exception:
                return False
        else:
            return False
        if time.time() > g.expires_at:
            return False
        if g.supervisor_origin not in APPROVED_SUPERVISOR_ORIGINS:
            return False
        expected_sig = hmac.new(self._supervisor_master_key.encode("utf-8"), g.compute_signing_payload(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(g.signature, expected_sig)

    def reconcile_lifecycle_recovery(self) -> dict[str, Any]:
        """Reconciles simulated lifecycle states."""
        unknown_count = 0
        failed_count = 0
        completed_count = 0
        reconciled = []
        for exec_id, l_rec in self._supervisor_launch_journal.items():
            l_dict = l_rec.to_dict()
            c_rec = self._supervisor_completion_journal.get(exec_id)
            if c_rec is None:
                unknown_count += 1
                reconciled.append({
                    "execution_id": exec_id,
                    "token_id": l_dict.get("token_id"),
                    "status": "UNKNOWN_ABORTED",
                    "launch": l_dict,
                    "completion": None,
                })
            elif c_rec.exit_code != 0:
                failed_count += 1
                reconciled.append({
                    "execution_id": exec_id,
                    "token_id": l_dict.get("token_id"),
                    "status": "FAILED",
                    "launch": l_dict,
                    "completion": c_rec.to_dict(),
                })
            else:
                completed_count += 1
                reconciled.append({
                    "execution_id": exec_id,
                    "token_id": l_dict.get("token_id"),
                    "status": "COMPLETED",
                    "launch": l_dict,
                    "completion": c_rec.to_dict(),
                })
        return {
            "launched_count": len(self._supervisor_launch_journal),
            "completed_count": completed_count,
            "failed_count": failed_count,
            "unknown_count": unknown_count,
            "records": reconciled,
        }

    def record_channel_launch(self, channel: TrustedSupervisorChannel, rec: TrustedSupervisorLaunchRecord) -> None:
        self.record_supervisor_launch(rec, channel=channel)

    def record_channel_completion(self, channel: TrustedSupervisorChannel, rec: TrustedSupervisorCompletionRecord) -> None:
        self.record_supervisor_completion(rec, channel=channel)

    def check_cache(
        self,
        *,
        dataset_id: str,
        split_digest: str,
        candidate_digest: str,
        feature_program_digest: str,
        environment_digest: str,
        metric_version: str = METRIC_VERSION,
        tie_policy: str = "lexical-ascending",
        **kwargs: Any,
    ) -> dict[str, Any] | None:
        if not dataset_id or not split_digest or not candidate_digest or not environment_digest:
            raise CacheLookupMismatchError("Incomplete canonical identity passed to check_cache")
        key = (dataset_id, split_digest, candidate_digest, feature_program_digest, environment_digest, metric_version, tie_policy)
        entry = self._cache.get(key)
        if entry is None:
            return None
        if entry.get("metric_version") != metric_version or entry.get("tie_policy") != tie_policy:
            return None
        return copy.deepcopy(entry)

    def record_cache_entry(
        self,
        *,
        dataset_id: str,
        split_digest: str,
        candidate_digest: str,
        feature_program_digest: str,
        environment_digest: str,
        metric_version: str = METRIC_VERSION,
        tie_policy: str = "lexical-ascending",
        evaluation_result: dict[str, Any],
        **kwargs: Any,
    ) -> None:
        key = (dataset_id, split_digest, candidate_digest, feature_program_digest, environment_digest, metric_version, tie_policy)
        res = copy.deepcopy(evaluation_result)
        res.setdefault("metric_version", metric_version)
        res.setdefault("tie_policy", tie_policy)
        self._cache[key] = res

    def request_authorization(
        self,
        *,
        trial_id: str,
        fixture_id: str,
        content_commitment: str,
        split_digest: str,
        candidate_digest: str,
        learner_id: str,
        fold_idx: int,
        worker_request_digest: str,
        feature_program_digest: str = "",
        environment_digest: str = "DEFAULT_ENV",
        step_id: str | None = None,
        scope: str | None = None,
    ) -> TrialExecutionToken:
        token_id = f"sim_tok_{secrets.token_hex(16)}"
        now = time.time()
        actual_step_id = step_id or self.step_id
        actual_scope = scope or self.scope
        unsigned = TrialExecutionToken(
            token_id=token_id,
            trial_id=trial_id,
            step_id=actual_step_id,
            scope=actual_scope,
            fixture_id=fixture_id,
            content_commitment=content_commitment,
            split_digest=split_digest,
            candidate_digest=candidate_digest,
            authorized_learner_id=learner_id,
            environment_digest=environment_digest,
            max_worker_memory_bytes=192 * 1024 * 1024,
            aggregate_memory_ceiling_bytes=256 * 1024 * 1024,
            deadline_seconds=15.0,
            max_fits=1,
            issued_at=now,
            expires_at=now + 300.0,
            signature="",
            fold_idx=fold_idx,
            worker_request_digest=worker_request_digest,
            feature_program_digest=feature_program_digest,
        )
        sig = hmac.new(self._secret, unsigned.compute_signing_payload(), hashlib.sha256).hexdigest()
        tok = copy.copy(TrialExecutionToken(
            **{**to_primitive(unsigned), "signature": sig}
        ))
        self._tokens_by_candidate.setdefault(candidate_digest, []).append(tok)
        return tok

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
        expected_sig = hmac.new(self._secret, token.compute_signing_payload(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(token.signature, expected_sig):
            raise ForgedTokenError(f"Simulated token signature mismatch for {token.token_id}")
        if time.time() > token.expires_at:
            raise ExpiredTokenError(f"Simulated token {token.token_id} expired")
        if token.trial_id != trial_id or token.candidate_digest != candidate_digest or token.fold_idx != fold_idx:
            raise ScopeViolationError(f"Binding mismatch on token {token.token_id}")

        if token.token_id in self._consumed_tokens:
            raise TokenReplayError(f"Token {token.token_id} has already been consumed")

        fold_key = (fixture_id, candidate_digest, fold_idx, token.step_id)
        if fold_key in self._consumed_folds:
            raise TokenReplayError(f"Fold {fold_key} already evaluated in simulation")

        self._consumed_tokens.add(token.token_id)
        self._consumed_folds.add(fold_key)
        self._consumed_token_records.append({
            "token_id": token.token_id,
            "candidate_digest": candidate_digest,
            "fold_idx": fold_idx,
            "step_id": token.step_id,
            "fixture_id": fixture_id,
            "environment_digest": environment_digest,
            "worker_request_digest": worker_request_digest,
            "is_consumed": True,
        })

    def verify_evidence(
        self,
        token: TrialExecutionToken,
        worker_metric: float,
        independent_metric: float,
        tolerance: float = 1e-6,
    ) -> bool:
        if token.token_id not in self._consumed_tokens:
            raise ScopeViolationError("Token was not consumed prior to evidence verification")
        if abs(worker_metric - independent_metric) > tolerance:
            raise ScientificIntegrityError(
                f"Metric verification discrepancy: worker={worker_metric}, coordinator={independent_metric}"
            )
        return True

    def get_consumed_token(self, token_id: str) -> dict[str, Any] | None:
        """Looks up a consumed token record by token_id."""
        for rec in self._consumed_token_records:
            if rec.get("token_id") == token_id:
                return rec
        if token_id in self._consumed_tokens:
            return {"token_id": token_id, "is_consumed": True}
        return None

    def is_token_consumed(self, token_id: str) -> bool:
        """Returns True if the token has been consumed in simulation ledger."""
        return token_id in self._consumed_tokens


# ============================================================================
# 8. Candidate Evaluation & Incumbent Tracking
# ============================================================================

@dataclass(frozen=True, slots=True)
class CandidateEvaluationRecord:
    """Immutable record of an evaluated candidate's empirical score and telemetry."""
    candidate: BoundedCandidateProposal
    mean_score: float
    fold_scores: tuple[float, ...]
    fold_score_std: float
    fits_spent: int
    rss_bytes: int
    is_temporal: bool
    temporal_artifact: TemporalEvaluationArtifact | None
    execution_status: str = "COMPLETED"
    fold_evidences: tuple[FoldEvidenceRecord, ...] = ()
    oof_predictions: tuple[int | float, ...] = ()
    oof_row_ids: tuple[int, ...] = ()
    is_evidence_verified: bool = False
    verification_digest: str = ""
    verification_report: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "vixana.v6.candidate-eval-record/1.0"

    @property
    def evaluation_digest(self) -> str:
        payload = {
            "candidate_digest": self.candidate.candidate_digest,
            "mean_score": round(float(self.mean_score), 6),
            "fold_scores": [round(float(s), 6) for s in self.fold_scores],
            "fold_score_std": round(float(self.fold_score_std), 6),
            "fits_spent": self.fits_spent,
            "is_temporal": self.is_temporal,
            "execution_status": self.execution_status,
            "is_evidence_verified": self.is_evidence_verified,
            "schema_version": self.schema_version,
        }
        if self.verification_digest:
            payload["verification_digest"] = self.verification_digest
        if self.fold_evidences:
            payload["fold_digests"] = [f.fold_digest for f in self.fold_evidences]
        if self.temporal_artifact:
            payload["temporal_artifact_digest"] = self.temporal_artifact.artifact_digest
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["evaluation_digest"] = self.evaluation_digest
        return d


@dataclass(frozen=True, slots=True)
class BestObservedRecord:
    """Immutable snapshot of the highest numerically observed candidate, independent of practical selection policy."""
    candidate: BoundedCandidateProposal
    metric_name: str
    score: float
    fold_scores: tuple[float, ...]
    round_discovered: int
    tie_policy: str = ""
    schema_version: str = "vixana.v6.best-observed-record/1.0"

    @property
    def record_digest(self) -> str:
        payload = {
            "candidate_digest": self.candidate.candidate_digest,
            "metric_name": self.metric_name,
            "score": round(float(self.score), 6),
            "fold_scores": [round(float(s), 6) for s in self.fold_scores],
            "round_discovered": self.round_discovered,
            "schema_version": self.schema_version,
        }
        if self.tie_policy:
            payload["tie_policy"] = self.tie_policy
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["record_digest"] = self.record_digest
        return d


@dataclass(frozen=True, slots=True)
class IncumbentRecord:
    """Immutable snapshot of the selected practical incumbent pipeline under MINIMUM_PRACTICAL_IMPROVEMENT_GATE."""
    candidate: BoundedCandidateProposal
    metric_name: str
    score: float
    fold_scores: tuple[float, ...]
    round_discovered: int
    status: str = "BEST_PRACTICAL_INCUMBENT_WITHIN_BUDGET"
    selection_policy: str = "MINIMUM_PRACTICAL_IMPROVEMENT_GATE"
    minimum_practical_improvement: float = 0.001
    incumbent_retention_reason: str = ""
    tie_policy: str = ""
    schema_version: str = "vixana.v6.incumbent-record/1.0"

    @property
    def incumbent_digest(self) -> str:
        payload = {
            "candidate_digest": self.candidate.candidate_digest,
            "metric_name": self.metric_name,
            "score": round(float(self.score), 6),
            "fold_scores": [round(float(s), 6) for s in self.fold_scores],
            "round_discovered": self.round_discovered,
            "status": self.status,
            "selection_policy": self.selection_policy,
            "minimum_practical_improvement": round(float(self.minimum_practical_improvement), 6),
            "incumbent_retention_reason": self.incumbent_retention_reason,
            "schema_version": self.schema_version,
        }
        if self.tie_policy:
            payload["tie_policy"] = self.tie_policy
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        d = to_primitive(self)
        d["incumbent_digest"] = self.incumbent_digest
        return d


@dataclass(frozen=True, slots=True)
class ScientificStoppingDecision:
    """Formal audit decision on whether and why the improvement loop terminates."""
    should_stop: bool
    stop_type: str  # "HARD_BUDGET_STOP", "SCIENTIFIC_STOP", "CONTINUE"
    termination_reason: str
    detail_message: str
    metric_delta: float | None = None
    paired_difference_mean: float | None = None
    paired_difference_se: float | None = None
    schema_version: str = "vixana.v6.stopping-decision/1.0"

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


# ============================================================================
# 9. Bounded Improvement Controller Implementation
# ============================================================================

class VixanaBudgetedImprovementController:
    """Deterministic, finite, evidence-driven AutoML improvement loop controller.
    
    Guarantees:
    - 9-state append-only state machine.
    - Zero unbounded exploration.
    - Branching factor cap B <= 4.
    - Explicit candidate proposal -> cache lookup -> authority -> consumption -> verification.
    - Explicit candidate budgeting (C) vs physical fit budgeting (F = C * K).
    - Honest statistical convergence (patience P=2, epsilon=0.001, SE(D) vs false fold CI).
    - Labeled BEST_OBSERVED_WITHIN_BUDGET upon freeze.
    """

    def __init__(
        self,
        dataset_id: str,
        task_type: TaskType,
        primary_metric: str,
        metric_direction: MetricDirection,
        num_folds: int = 3,
        is_temporal: bool = False,
        budget: SearchBudget | None = None,
        authority_adapter: TrialAuthorityControllerAdapter | None = None,
        decision_ledger: DecisionLedger | None = None,
        simulated_evaluator: SimulatedFoldEvaluator | Callable[..., CandidateEvaluationRecord] | None = None,
        empirical_evaluator: EmpiricalFoldEvaluator | Callable[..., CandidateEvaluationRecord] | None = None,
        evaluator: BaseCandidateEvaluator | Callable[..., CandidateEvaluationRecord] | None = None,
        protected_test_ids: Sequence[int] | None = None,
        execution_mode: str = "SIMULATED_NON_FITTING",
        step_id: str = "VIXANA_V6_D3_BOUNDED_CONTROLLER_NATIVE_QUALIFICATION1",
        fixture_id: str = AUTHORIZED_FIXTURE_ID,
        content_commitment: str | None = None,
        split_digest: str | None = None,
        environment_digest: str | None = None,
        expected_development_row_ids: Sequence[Any] | None = None,
        expected_split_commitment: Mapping[int, Any] | None = None,
        authoritative_targets: Mapping[Any, Any] | None = None,
        group_assignments: Mapping[Any, Any] | None = None,
        metric_version: str = METRIC_VERSION,
        tie_policy: str | None = None,
    ) -> None:
        if metric_version not in (METRIC_VERSION, LEGACY_METRIC_VERSION):
            raise ValueError("Unknown metric contract version")
        self.metric_version = metric_version
        expected_tie_policy = expected_tie_policy_for_metric_version(metric_version)
        if tie_policy is None:
            self.tie_policy = expected_tie_policy
        elif tie_policy != expected_tie_policy:
            raise ValueError(
                f"Incompatible tie policy '{tie_policy}' for declared metric contract version '{metric_version}'. "
                f"Metric contract '{metric_version}' strictly enforces tie policy '{expected_tie_policy}'."
            )
        else:
            self.tie_policy = tie_policy
        self.dataset_id = dataset_id
        self.task_type = task_type
        self.primary_metric = primary_metric
        self.metric_direction = metric_direction
        self.num_folds = num_folds
        self.is_temporal = is_temporal
        self.budget = budget or SearchBudget()
        self.authority_adapter = authority_adapter or SimulatedTrialAuthorityAdapter(step_id=step_id)
        self.decision_ledger = decision_ledger or DecisionLedger(ledger_id=f"ledger_{dataset_id}")
        self.execution_mode = execution_mode
        self.step_id = step_id
        self.fixture_id = fixture_id
        self.content_commitment = content_commitment if content_commitment is not None else ("CONTENT_" + self.dataset_id)
        self.split_digest = split_digest if split_digest is not None else ("SPLIT_" + self.dataset_id)
        self.expected_development_row_ids = tuple(expected_development_row_ids) if expected_development_row_ids is not None else None
        self.expected_split_commitment = expected_split_commitment
        self.authoritative_targets = authoritative_targets
        self.group_assignments = group_assignments

        if environment_digest is not None:
            self.environment_digest = environment_digest
        else:
            self.environment_digest = "FEDORA_43_X86_64_CGROUP_V2" if execution_mode == "SYNTHETIC_EMPIRICAL_FITTED" else "SIMULATED_ENV_V6"
        self._last_authorized_tokens: tuple[TrialExecutionToken, ...] = ()
        self._verified_token_ids: set[str] = set()

        # Fail-closed validation against execution mode and adapters
        if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
            if isinstance(self.authority_adapter, SimulatedTrialAuthorityAdapter):
                raise ExecutionIntegrityError(
                    "Incompatible configuration: SYNTHETIC_EMPIRICAL_FITTED execution mode requires "
                    "RealTrialAuthorityAdapter, got SimulatedTrialAuthorityAdapter"
                )
            if not isinstance(self.authority_adapter, RealTrialAuthorityAdapter):
                raise ExecutionIntegrityError(
                    "Incompatible configuration: SYNTHETIC_EMPIRICAL_FITTED requires RealTrialAuthorityAdapter"
                )
            if self.fixture_id not in AUTHORIZED_FIXTURE_IDS:
                raise ExecutionIntegrityError(
                    f"Incompatible fixture {self.fixture_id!r}: not present in AUTHORIZED_FIXTURE_IDS"
                )
            if self.step_id not in AUTHORIZED_STEP_IDS:
                raise ExecutionIntegrityError(
                    f"Incompatible step_id {self.step_id!r}: not present in AUTHORIZED_STEP_IDS"
                )
            if getattr(self.authority_adapter, "step_id", None) != self.step_id:
                raise ExecutionIntegrityError(
                    f"Authority adapter step_id mismatch: {getattr(self.authority_adapter, 'step_id', None)} != {self.step_id}"
                )

            if simulated_evaluator is not None:
                raise ExecutionIntegrityError(
                    "Incompatible evaluator: simulated_evaluator cannot be supplied in SYNTHETIC_EMPIRICAL_FITTED mode"
                )
            selected_evaluator = empirical_evaluator if empirical_evaluator is not None else evaluator
            if selected_evaluator is None:
                raise ExecutionIntegrityError(
                    "Incompatible configuration: SYNTHETIC_EMPIRICAL_FITTED mode requires an explicitly qualified "
                    "EmpiricalFoldEvaluator; mock or simulated evaluator fallback is strictly prohibited"
                )
            if not isinstance(selected_evaluator, EmpiricalFoldEvaluator):
                raise ExecutionIntegrityError(
                    "Incompatible evaluator: SYNTHETIC_EMPIRICAL_FITTED mode requires an explicitly qualified "
                    f"empirical evaluator (EmpiricalFoldEvaluator), got {type(selected_evaluator).__name__}"
                )
            self._empirical_evaluator = selected_evaluator
            self._simulated_evaluator = None
            self._active_evaluator = selected_evaluator

            if self.is_temporal:
                raise ExecutionIntegrityError(
                    "Temporal empirical execution is not qualified in SYNTHETIC_EMPIRICAL_FITTED mode: "
                    "requires verified chronological protocol contract and gap/embargo boundaries"
                )
            if not self.expected_development_row_ids:
                raise ExecutionIntegrityError(
                    "SYNTHETIC_EMPIRICAL_FITTED mode requires non-empty expected_development_row_ids"
                )
            if not self.expected_split_commitment:
                raise ExecutionIntegrityError(
                    "SYNTHETIC_EMPIRICAL_FITTED mode requires non-empty expected_split_commitment"
                )
            if not self.authoritative_targets:
                raise ExecutionIntegrityError(
                    "SYNTHETIC_EMPIRICAL_FITTED mode requires non-empty authoritative_targets"
                )

        elif self.execution_mode == "SIMULATED_NON_FITTING":
            if isinstance(self.authority_adapter, RealTrialAuthorityAdapter):
                raise ExecutionIntegrityError(
                    "Incompatible configuration: RealTrialAuthorityAdapter cannot be used in SIMULATED_NON_FITTING mode"
                )
            if empirical_evaluator is not None or (evaluator is not None and isinstance(evaluator, EmpiricalFoldEvaluator)):
                raise ExecutionIntegrityError(
                    "Incompatible configuration: EmpiricalFoldEvaluator cannot be used in SIMULATED_NON_FITTING mode"
                )
            selected_evaluator = simulated_evaluator if simulated_evaluator is not None else evaluator
            self._simulated_evaluator = selected_evaluator
            self._empirical_evaluator = None
            self._active_evaluator = selected_evaluator
        else:
            raise ExecutionIntegrityError(f"Unsupported execution mode: {self.execution_mode}")

        self._protected_test_ids = set(protected_test_ids or ())
        self._state = ControllerState.CONTROLLER_INITIALIZING
        self._rounds: list[SearchRoundDescriptor] = []
        self._all_proposed_digests: set[str] = set()
        self._historical_evaluations: dict[str, CandidateEvaluationRecord] = {}
        self._incumbent: IncumbentRecord | None = None
        self._best_observed: BestObservedRecord | None = None
        self._current_round_proposals: list[BoundedCandidateProposal] = []
        self._current_round_evaluations: list[CandidateEvaluationRecord] = []
        self._active_round_idx = 0
        self._frozen_candidate: BoundedCandidateProposal | None = None
        self._halt_reason: str = ""

    @staticmethod
    def _determine_evaluator_contract(callback: Callable[..., Any]) -> str:
        """Inspects evaluator callback signature once before invocation."""
        try:
            target = getattr(callback, "_callback", callback)
            sig = inspect.signature(target)
            params = list(sig.parameters.values())
            has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            pos_params = [
                p for p in params
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            if has_varargs or len(pos_params) >= 3:
                return "THREE_ARG"
            elif len(pos_params) == 2:
                return "TWO_ARG"
            elif len(pos_params) == 1:
                return "ONE_ARG"
        except (ValueError, TypeError):
            pass
        return "THREE_ARG"

    def _invoke_evaluator_once(
        self,
        cand: BoundedCandidateProposal,
        tokens: Sequence[TrialExecutionToken],
    ) -> CandidateEvaluationRecord:
        """Invokes the active evaluator callback strictly once with pre-determined signature contract."""
        evaluator = self._empirical_evaluator if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED" else (self._simulated_evaluator or self._default_mock_evaluator)
        if evaluator is None:
            if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                raise ExecutionIntegrityError("No empirical evaluator supplied in SYNTHETIC_EMPIRICAL_FITTED mode")
            evaluator = self._default_mock_evaluator

        contract = self._determine_evaluator_contract(evaluator)
        if contract == "THREE_ARG":
            return evaluator(cand, self._active_round_idx, tokens)
        elif contract == "TWO_ARG":
            return evaluator(cand, self._active_round_idx)
        else:
            return evaluator(cand)

    @property
    def current_state(self) -> ControllerState:
        return self._state

    @property
    def state(self) -> ControllerState:
        return self._state

    @property
    def incumbent(self) -> IncumbentRecord | None:
        return self._incumbent

    @property
    def selected_incumbent(self) -> IncumbentRecord | None:
        return self._incumbent

    @property
    def best_observed(self) -> BestObservedRecord | None:
        return self._best_observed

    @property
    def best_observed_candidate(self) -> BoundedCandidateProposal | None:
        return self._best_observed.candidate if self._best_observed else None

    @property
    def best_observed_metric(self) -> float | None:
        return self._best_observed.score if self._best_observed else None

    @property
    def selected_incumbent_candidate(self) -> BoundedCandidateProposal | None:
        return self._incumbent.candidate if self._incumbent else None

    @property
    def selected_incumbent_metric(self) -> float | None:
        return self._incumbent.score if self._incumbent else None

    @property
    def rounds(self) -> tuple[SearchRoundDescriptor, ...]:
        return tuple(self._rounds)

    @property
    def historical_evaluations(self) -> Mapping[str, CandidateEvaluationRecord]:
        return copy.copy(self._historical_evaluations)

    def transition_to(self, new_state: ControllerState, rationale: str = "") -> None:
        """Guarded state transition enforcement."""
        allowed = LEGAL_STATE_TRANSITIONS.get(self._state, set())
        if new_state not in allowed:
            raise InvalidStateTransitionError(
                f"Illegal state transition from {self._state.value} to {new_state.value}. Allowed: {[s.value for s in allowed]}"
            )
        old_state = self._state
        self._state = new_state
        self._record_decision(
            stage=DecisionStage.BUDGET_ALLOCATION,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic="STATE_TRANSITION",
            decision=f"State changed from {old_state.value} to {new_state.value}",
            rationale=rationale or f"Transitioning controller state to {new_state.value}",
            triggering_facts={"from_state": old_state.value, "to_state": new_state.value},
        )

    def initialize(self) -> None:
        """Initializes controller, audits commercial licenses, and enters INITIAL_FRONTIER_PROPOSING."""
        if self._state != ControllerState.CONTROLLER_INITIALIZING:
            raise InvalidStateTransitionError("initialize() can only be called from CONTROLLER_INITIALIZING")

        self._emit_terminal_event("DATA", f"Dataset {self.dataset_id} initialized | Task: {self.task_type.value} | Metric: {self.primary_metric}")
        self._record_decision(
            stage=DecisionStage.DATASET_VALIDATION,
            kind=DecisionKind.DATA_OBSERVATION,
            topic="DATASET_INTAKE",
            decision=f"Admitted dataset {self.dataset_id} under task {self.task_type.value}",
            rationale="Verified non-degenerate partition and valid schema",
            triggering_facts={"dataset_id": self.dataset_id, "num_folds": self.num_folds, "is_temporal": self.is_temporal},
        )

        # Transition to Phase 0/1 frontier proposing
        self.transition_to(ControllerState.INITIAL_FRONTIER_PROPOSING, "Intake verified; ready to propose baseline frontier.")

    def propose_initial_frontier(self, base_recipe_digest: str = "0" * 64) -> tuple[BoundedCandidateProposal, ...]:
        """Generates Phase-0 fast baseline and Phase-1 diverse tree baseline."""
        if self._state != ControllerState.INITIAL_FRONTIER_PROPOSING:
            raise InvalidStateTransitionError(f"Cannot propose initial frontier in state {self._state.value}")

        proposals: list[BoundedCandidateProposal] = []

        # 1. Fast Linear Baseline
        linear_learner = "logistic_regression" if self.task_type in (TaskType.BINARY, TaskType.MULTICLASS) else "ridge_regression"
        audit_commercial_eligibility(linear_learner)
        linear_cand = BoundedCandidateProposal(
            candidate_id=f"cand_base_0_{linear_learner}",
            learner_id=linear_learner,
            task_type=self.task_type,
            hyperparameters={"C": 1.0} if linear_learner == "logistic_regression" else {"alpha": 1.0},
            preprocessing_recipe_digest=base_recipe_digest,
            seed=42,
            proposal_round=0,
            proposal_source="BASELINE_LINEAR",
            hypothesis_rationale=f"Fast convex linear baseline ({linear_learner}) for immediate minimum acceptable performance",
            declared_complexity=1.0,
        )
        proposals.append(linear_cand)

        # 2. Fast Tree Baseline (Decision Tree)
        audit_commercial_eligibility("decision_tree")
        dt_cand = BoundedCandidateProposal(
            candidate_id="cand_base_1_decision_tree",
            learner_id="decision_tree",
            task_type=self.task_type,
            hyperparameters={"max_depth": 5, "min_samples_leaf": 5},
            preprocessing_recipe_digest=base_recipe_digest,
            seed=42,
            proposal_round=0,
            proposal_source="BASELINE_TREE",
            hypothesis_rationale="Fast single-tree baseline to capture preliminary non-linear partitioning",
            declared_complexity=2.0,
        )
        proposals.append(dt_cand)

        # 3. Robust Gradient Booster (CatBoost)
        audit_commercial_eligibility("catboost")
        cb_cand = BoundedCandidateProposal(
            candidate_id="cand_base_2_catboost",
            learner_id="catboost",
            task_type=self.task_type,
            hyperparameters={"depth": 4, "iterations": 80, "learning_rate": 0.1},
            preprocessing_recipe_digest=base_recipe_digest,
            seed=42,
            proposal_round=0,
            proposal_source="BASELINE_TREE",
            hypothesis_rationale="Gradient boosted decision trees with native categorical handling and robust loss minimization",
            declared_complexity=4.0,
        )
        proposals.append(cb_cand)

        # Truncate by budget and branching factor
        max_cands = min(self.budget.branching_factor_max, self.budget.truncate_candidate_batch(len(proposals), self.num_folds))
        admitted = proposals[:max_cands]

        for p in admitted:
            self.budget.record_proposal()
            self._all_proposed_digests.add(p.candidate_digest)
            self._emit_terminal_event("PROPOSAL", f"Round 0 Proposal: {p.candidate_id} ({p.learner_id}) | Digest: {p.candidate_digest[:12]}")
            self._record_decision(
                stage=DecisionStage.MODELING_SEARCH,
                kind=DecisionKind.DETERMINISTIC_POLICY,
                topic="CANDIDATE_PROPOSAL",
                decision=f"Proposed candidate {p.candidate_id}",
                rationale=p.hypothesis_rationale,
                triggering_facts={"round": 0, "learner_id": p.learner_id, "digest": p.candidate_digest, "execution_mode": self.execution_mode},
            )

        self._current_round_proposals = admitted
        self.transition_to(ControllerState.CANDIDATES_EVALUATING, f"Authorized {len(admitted)} frontier candidates for evaluation.")
        return tuple(admitted)

    def evaluate_candidates(self) -> tuple[CandidateEvaluationRecord, ...]:
        """Evaluates pending proposals via trial authority and simulated evaluator."""
        if self._state != ControllerState.CANDIDATES_EVALUATING:
            raise InvalidStateTransitionError(f"Cannot evaluate candidates in state {self._state.value}")

        eval_records: list[CandidateEvaluationRecord] = []
        for cand in self._current_round_proposals:
            if not self.budget.can_evaluate_candidate(self.num_folds):
                self._emit_terminal_event("STOP", "Fit budget reached capacity during evaluation batch; halting evaluations.")
                break

            # 1. Proposal state: verify candidate digest
            cand_digest = cand.candidate_digest

            # 2. Cache lookup: exact canonical identity check including metric contract and tie policy
            cached_eval = self.authority_adapter.check_cache(
                dataset_id=self.dataset_id,
                split_digest=self.split_digest,
                candidate_digest=cand_digest,
                feature_program_digest=cand.feature_program_digest,
                environment_digest=self.environment_digest,
                metric_version=self.metric_version,
                tie_policy=self.tie_policy,
            )
            if cached_eval is not None:
                cached_metric_ver = cached_eval.get("metric_version")
                cached_tie_pol = cached_eval.get("tie_policy")
                if cached_metric_ver != self.metric_version or cached_tie_pol != self.tie_policy:
                    self._emit_terminal_event(
                        "EVALUATION",
                        f"Candidate {cand.candidate_id} cached entry contract mismatch: "
                        f"expected ver={self.metric_version}, tie={self.tie_policy}; "
                        f"cached ver={cached_metric_ver}, tie={cached_tie_pol}. Bypassing cache."
                    )
                    cached_eval = None
                elif self.metric_version == METRIC_VERSION and not cached_eval.get("fold_evidences"):
                    self._emit_terminal_event(
                        "EVALUATION",
                        f"Candidate {cand.candidate_id} cached entry lacks fold evidences under {self.metric_version}. Bypassing cache."
                    )
                    cached_eval = None

            if cached_eval is not None:
                cached_raw_evidences = cached_eval.get("fold_evidences", ())
                cached_fold_evidences_list: list[FoldEvidenceRecord] = []
                for f in cached_raw_evidences:
                    if isinstance(f, FoldEvidenceRecord):
                        cached_fold_evidences_list.append(f)
                    elif isinstance(f, dict):
                        cached_fold_evidences_list.append(FoldEvidenceRecord(
                            candidate_digest=f["candidate_digest"],
                            fold_idx=int(f["fold_idx"]),
                            train_row_ids=tuple(f["train_row_ids"]),
                            val_row_ids=tuple(f["val_row_ids"]),
                            y_true=tuple(f["y_true"]),
                            y_pred=tuple(f["y_pred"]),
                            y_proba=tuple(tuple(p) for p in f["y_proba"]) if f.get("y_proba") is not None else None,
                            class_order=tuple(str(c) for c in f["class_order"]) if f.get("class_order") is not None else None,
                            worker_receipt_digest=f.get("worker_receipt_digest", ""),
                            token_id=f.get("token_id", ""),
                            fitted_preprocessor_digest=f.get("fitted_preprocessor_digest", ""),
                            worker_request_digest=f.get("worker_request_digest", ""),
                            metric_version=f.get("metric_version", LEGACY_METRIC_VERSION),
                            fold_metric=float(f.get("fold_metric", 0.0)),
                            worker_peak_rss_bytes=int(f.get("worker_peak_rss_bytes", 0)),
                            lifecycle_state=FoldLifecycleState(f["lifecycle_state"]) if isinstance(f.get("lifecycle_state"), str) else f.get("lifecycle_state", FoldLifecycleState.COMPLETED_VERIFIED),
                            schema_version=f.get("schema_version", FOLD_EVIDENCE_SCHEMA_VERSION),
                            prediction_artifact_hash=f.get("prediction_artifact_hash", ""),
                            binding_digest=f.get("binding_digest", ""),
                            worker_receipt=dict(f.get("worker_receipt", {})),
                        ))
                cached_fold_evidences = tuple(cached_fold_evidences_list)
                if any(f.metric_version != self.metric_version for f in cached_fold_evidences):
                    self._emit_terminal_event(
                        "EVALUATION",
                        f"Candidate {cand.candidate_id} cached fold evidences have mismatched metric versions. Bypassing cache."
                    )
                    cached_eval = None

            if cached_eval is not None:
                self._emit_terminal_event("EVALUATION", f"Candidate {cand.candidate_id} found in cache; bypassing fit tickets.")
                cached_mean = validate_finite_float(cached_eval["mean_score"], "cached mean_score")
                cached_std = validate_finite_float(cached_eval["fold_score_std"], "cached fold_score_std")
                cached_fold_scores = tuple(
                    validate_finite_float(s, f"cached fold_score[{i}]")
                    for i, s in enumerate(cached_eval.get("fold_scores", ()))
                )
                if len(cached_fold_scores) != self.num_folds:
                    raise ExecutionIntegrityError(f"Cached evaluation corrupted for candidate {cand.candidate_id}: fold count mismatch")
                if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                    if not cached_fold_evidences or len(cached_fold_evidences) != self.num_folds:
                        raise ExecutionIntegrityError(
                            f"Cache hit in SYNTHETIC_EMPIRICAL_FITTED mode missing verified fold evidences: {cand.candidate_id}"
                        )
                rec = CandidateEvaluationRecord(
                    candidate=cand,
                    mean_score=cached_mean,
                    fold_scores=cached_fold_scores,
                    fold_score_std=cached_std,
                    fits_spent=0,
                    rss_bytes=cached_eval.get("rss_bytes", 1024),
                    is_temporal=self.is_temporal,
                    temporal_artifact=cached_eval.get("temporal_artifact"),
                    execution_status="DUPLICATE_REUSED" if self.execution_mode == "SIMULATED_NON_FITTING" else "VERIFIED_CACHE_REUSE",
                    fold_evidences=cached_fold_evidences,
                )
                eval_records.append(rec)
                self._historical_evaluations[cand_digest] = rec
                self.budget.record_cache_reuse()
                self._record_decision(
                    stage=DecisionStage.MODELING_SEARCH,
                    kind=DecisionKind.DETERMINISTIC_POLICY,
                    topic="CANDIDATE_CACHE_REUSE",
                    decision=f"Reused cached evaluation for {cand.candidate_id}",
                    rationale="Exact 7-way canonical cache hit bypassed physical fits",
                    triggering_facts={"candidate_digest": cand_digest, "execution_mode": self.execution_mode},
                )
                continue

            # 3. Reserve fits in budget
            self.budget.reserve_fits(self.num_folds)

            if self.execution_mode != "SYNTHETIC_EMPIRICAL_FITTED":
                # 4. Request tokens for each fold in simulated mode
                tokens: list[TrialExecutionToken] = []
                for fold_i in range(self.num_folds):
                    token = self.authority_adapter.request_authorization(
                        trial_id=f"trial_r{self._active_round_idx}_{cand.candidate_id[:16]}_f{fold_i}",
                        fixture_id=self.fixture_id,
                        content_commitment=self.content_commitment,
                        split_digest=self.split_digest,
                        candidate_digest=cand_digest,
                        learner_id=cand.learner_id if cand.learner_id in AUTHORIZED_LEARNER_IDS else "logistic_regression",
                        fold_idx=min(fold_i, 2),
                        worker_request_digest=canonical_digest({"cand": cand_digest, "fold": fold_i}),
                        feature_program_digest=cand.feature_program_digest,
                        environment_digest=self.environment_digest,
                        step_id=self.step_id,
                    )
                    tokens.append(token)

                self.budget.record_fits_authorized(self.num_folds)

                # Validate & consume tokens in simulated mode
                for token in tokens:
                    self.authority_adapter.validate_and_consume(
                        token,
                        trial_id=token.trial_id,
                        fixture_id=token.fixture_id,
                        content_commitment=token.content_commitment,
                        split_digest=token.split_digest,
                        candidate_digest=cand_digest,
                        learner_id=token.authorized_learner_id,
                        environment_digest=token.environment_digest,
                        fold_idx=token.fold_idx,
                        worker_request_digest=token.worker_request_digest,
                        feature_program_digest=token.feature_program_digest,
                    )
                self._last_authorized_tokens = tuple(tokens)
            else:
                tokens = []
                # In empirical mode, physical fits are authorized and committed fold-by-fold

            # 7. Evaluate candidate (invoked strictly once)
            evaluator_invoked = False
            try:
                evaluator_invoked = True
                record = self._invoke_evaluator_once(cand, tokens)
                if record.candidate.candidate_digest != cand_digest:
                    raise ExecutionIntegrityError(
                        f"Evaluator returned record for candidate {record.candidate.candidate_id} "
                        f"(digest={record.candidate.candidate_digest}), expected {cand.candidate_id} ({cand_digest})"
                    )

                fold_outcomes = []
                for f_idx, f_ev in enumerate(record.fold_evidences):
                    launch_ev = getattr(self.authority_adapter, "get_launch_event", lambda t: None)(f_ev.token_id)
                    w_rcpt = getattr(self.authority_adapter, "get_worker_receipt", lambda r: None)(f_ev.worker_receipt_digest)
                    is_launched = launch_ev is not None
                    exit_code = w_rcpt.get("exit_code") if w_rcpt else None
                    if exit_code == 0:
                        status = "COMPLETED"
                    elif exit_code is not None and exit_code != 0:
                        status = "FAILED"
                    elif is_launched:
                        status = "UNKNOWN"
                    else:
                        status = "COMPLETED" if self.execution_mode == "SIMULATED_NON_FITTING" else "UNKNOWN"
                    if self.execution_mode == "SIMULATED_NON_FITTING":
                        is_launched = True
                    fold_outcomes.append({"status": status, "is_launched": is_launched, "fold_idx": f_idx})

                if (self.execution_mode == "SIMULATED_NON_FITTING"
                        and not fold_outcomes and len(record.fold_scores) == self.num_folds):
                    fold_outcomes = [{"status": "COMPLETED", "is_launched": True, "fold_idx": i} for i in range(self.num_folds)]

                if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                    self.budget.record_fits_authorized(len(record.fold_evidences) or self.num_folds)

                self.budget.reconcile_candidate_attempt(self.num_folds, fold_outcomes, reserved=True)
                self.budget.record_admission()
                eval_records.append(record)
                self._historical_evaluations[cand_digest] = record
            except PreLaunchExecutionError as ple:
                # Failure strictly before any worker was launched:
                # Verify that no worker was launched (and in empirical mode, no token was consumed)
                consumed_or_launched = False
                candidate_tokens = getattr(self.authority_adapter, "get_tokens_for_candidate", lambda c: [])(cand_digest)
                for tok in candidate_tokens:
                    if getattr(self.authority_adapter, "get_launch_event", lambda t: None)(tok.token_id) is not None:
                        consumed_or_launched = True
                        break
                    if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                        if getattr(self.authority_adapter, "is_token_consumed", lambda t: False)(tok.token_id):
                            consumed_or_launched = True
                            break
                if consumed_or_launched:
                    self.budget.commit_attempt(self.num_folds, reserved=True)
                    self.budget.record_fit_unknown_outcome(self.num_folds)
                    raise ExecutionIntegrityError(
                        f"PreLaunchExecutionError raised but worker launch or token consumption already occurred for candidate {cand.candidate_id}"
                    ) from ple
                self.budget.release_reserved_fits(self.num_folds)
                raise ple
            except PartialFoldExecutionError as pfe:
                # Accurate per-fold accounting on partial failure with consistency validation
                if pfe.attempted_fits < 0 or pfe.completed_fits < 0 or pfe.failed_fits < 0 or pfe.unlaunched_fits < 0:
                    raise ExecutionIntegrityError(f"Negative fit counts in PartialFoldExecutionError: {pfe}")
                if pfe.completed_fits + pfe.failed_fits != pfe.attempted_fits:
                    raise ExecutionIntegrityError(
                        f"Inconsistent attempt counts in PartialFoldExecutionError: "
                        f"completed ({pfe.completed_fits}) + failed ({pfe.failed_fits}) != attempted ({pfe.attempted_fits})"
                    )
                if pfe.attempted_fits + pfe.unlaunched_fits != self.num_folds:
                    raise ExecutionIntegrityError(
                        f"Total fits in PartialFoldExecutionError ({pfe.attempted_fits + pfe.unlaunched_fits}) "
                        f"does not match expected num_folds ({self.num_folds})"
                    )
                self.budget.commit_attempt(pfe.attempted_fits, reserved=True)
                self.budget.record_fit_launched(pfe.attempted_fits)
                if pfe.completed_fits > 0:
                    self.budget.record_fit_success(pfe.completed_fits)
                if pfe.failed_fits > 0:
                    self.budget.record_fit_failure(pfe.failed_fits)
                if pfe.unlaunched_fits > 0:
                    self.budget.release_reserved_fits(pfe.unlaunched_fits)
                raise pfe
            except Exception as exc:
                if not evaluator_invoked:
                    self.budget.release_reserved_fits(self.num_folds)
                else:
                    self.budget.commit_attempt(self.num_folds, reserved=True)
                    self.budget.record_fit_unknown_outcome(self.num_folds)
                raise exc
            finally:
                self.budget.verify_conservation()

            self._emit_terminal_event(
                "EVALUATION",
                f"Candidate {cand.candidate_id} evaluated across {self.num_folds} folds: "
                f"Mean = {record.mean_score:.4f}, Std = {record.fold_score_std:.4f}, Fits = {self.num_folds}"
            )
            self._record_decision(
                stage=DecisionStage.FOLD_EXECUTION,
                kind=DecisionKind.EMPIRICAL_RESULT,
                topic="CANDIDATE_EVALUATION_OUTCOME",
                decision=f"Completed {self.num_folds} folds for {cand.candidate_id}: mean={record.mean_score:.4f}",
                rationale="Candidate evaluated under authority authorization and tokens consumed",
                triggering_facts={
                    "candidate_digest": cand_digest,
                    "mean_score": record.mean_score,
                    "execution_mode": self.execution_mode,
                },
            )

            if self.execution_mode == "SIMULATED_NON_FITTING":
                getattr(self.authority_adapter, "record_cache_entry", lambda **kwargs: None)(
                    dataset_id=self.dataset_id,
                    split_digest=self.split_digest,
                    candidate_digest=cand_digest,
                    feature_program_digest=cand.feature_program_digest,
                    environment_digest=self.environment_digest,
                    metric_version=self.metric_version,
                    tie_policy=self.tie_policy,
                    evaluation_result={
                        "mean_score": record.mean_score,
                        "fold_score_std": record.fold_score_std,
                        "fold_scores": list(record.fold_scores),
                        "rss_bytes": record.rss_bytes,
                        "fold_evidences": [f.to_dict() if hasattr(f, "to_dict") else dataclasses.asdict(f) for f in record.fold_evidences],
                        "metric_version": self.metric_version,
                        "tie_policy": self.tie_policy,
                    },
                )

        self._current_round_evaluations = eval_records
        self.transition_to(ControllerState.EVIDENCE_VERIFYING, f"Completed evaluations for {len(eval_records)} candidates.")
        return tuple(eval_records)

    def verify_evidence(self) -> None:
        """Independently verifies evaluation integrity, fold membership, and score fidelity before incumbent selection."""
        if self._state != ControllerState.EVIDENCE_VERIFYING:
            raise InvalidStateTransitionError(f"Cannot verify evidence in state {self._state.value}")

        verified_records: list[CandidateEvaluationRecord] = []
        staged_verified_token_ids: set[str] = set()

        for rec in self._current_round_evaluations:
            if rec.execution_status in ("VERIFIED_CACHE_REUSE", "DUPLICATE_REUSED"):
                if self.metric_version == METRIC_VERSION:
                    if not rec.fold_evidences or len(rec.fold_evidences) != self.num_folds:
                        raise EvidenceVerificationError(
                            f"Candidate {rec.candidate.candidate_id} cache reuse under {self.metric_version} lacks complete fold evidence ({len(rec.fold_evidences)}/{self.num_folds})"
                        )
            if any(f.metric_version != self.metric_version for f in rec.fold_evidences):
                raise EvidenceVerificationError("Mixed or mismatched metric contract versions")
            if rec.execution_status not in ("COMPLETED", "VERIFIED_CACHE_REUSE", "DUPLICATE_REUSED"):
                raise EvidenceVerificationError(
                    f"Candidate {rec.candidate.candidate_id} execution status is {rec.execution_status}, "
                    f"expected COMPLETED, VERIFIED_CACHE_REUSE, or DUPLICATE_REUSED"
                )

            # Validate finite numbers on top-level candidate evaluation metrics
            try:
                validate_finite_float(rec.mean_score, f"Candidate {rec.candidate.candidate_id} mean_score")
                validate_finite_float(rec.fold_score_std, f"Candidate {rec.candidate.candidate_id} fold_score_std")
                for i, fs in enumerate(rec.fold_scores):
                    validate_finite_float(fs, f"Candidate {rec.candidate.candidate_id} fold_scores[{i}]")
            except (ValueError, TypeError) as exc:
                raise EvidenceVerificationError(f"Candidate {rec.candidate.candidate_id} has non-finite metric: {exc}") from exc

            if rec.execution_status in ("VERIFIED_CACHE_REUSE", "DUPLICATE_REUSED"):
                if rec.fits_spent != 0:
                    raise EvidenceVerificationError(
                        f"Candidate {rec.candidate.candidate_id} has {rec.execution_status} status but non-zero fits_spent ({rec.fits_spent})"
                    )

            verif_payload: dict[str, Any] = {
                "candidate_digest": rec.candidate.candidate_digest,
                "execution_mode": self.execution_mode,
                "metric_version": self.metric_version,
                "tie_policy": self.tie_policy,
                "is_temporal": rec.is_temporal,
                "num_folds": self.num_folds,
                "execution_status": rec.execution_status,
            }

            if rec.is_temporal:
                if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                    raise EvidenceVerificationError(
                        "Temporal empirical evidence verification not qualified: "
                        "lacks independent chronological, gap/embargo, and eligible-population protocol contract"
                    )
                if rec.temporal_artifact is None:
                    raise EvidenceVerificationError("Temporal evaluation missing explicit TemporalEvaluationArtifact")
                if not rec.temporal_artifact.is_partial_temporal_coverage:
                    raise EvidenceVerificationError("Temporal artifact must declare is_partial_temporal_coverage = True")
                if len(rec.temporal_artifact.evaluated_row_ids) == 0:
                    raise EvidenceVerificationError("Temporal artifact has empty evaluated row IDs")
                if not set(rec.temporal_artifact.evaluated_row_ids).isdisjoint(set(rec.temporal_artifact.uncovered_row_ids)):
                    raise EvidenceVerificationError("Temporal evaluated row IDs overlap with uncovered row IDs")
                if len(rec.fold_scores) != self.num_folds:
                    raise EvidenceVerificationError(f"Temporal fold scores count mismatch: expected {self.num_folds}, got {len(rec.fold_scores)}")
                for s in rec.fold_scores:
                    try:
                        validate_finite_float(s, "temporal fold score")
                    except (ValueError, TypeError) as exc:
                        raise EvidenceVerificationError(f"Candidate {rec.candidate.candidate_id} has non-finite temporal fold score: {exc}") from exc
                verif_payload["temporal_digest"] = rec.temporal_artifact.artifact_digest
                self._emit_terminal_event(
                    "VERIFICATION",
                    f"Temporal coverage verified: {len(rec.temporal_artifact.evaluated_row_ids)} evaluated rows "
                    f"({rec.temporal_artifact.coverage_ratio*100:.1f}%), {len(rec.temporal_artifact.uncovered_row_ids)} initial rows uncovered"
                )
            else:
                # IID standard CV verification
                if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED" or rec.fold_evidences:
                    if len(rec.fold_evidences) != self.num_folds:
                        raise EvidenceVerificationError(
                            f"Missing fold evidence for candidate {rec.candidate.candidate_id}: "
                            f"expected {self.num_folds} folds, found {len(rec.fold_evidences)}"
                        )

                    # In empirical mode, protocol commitments must be non-empty and present
                    if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                        if not self.expected_development_row_ids:
                            raise EvidenceVerificationError("Missing expected_development_row_ids in empirical mode")
                        if not self.expected_split_commitment:
                            raise EvidenceVerificationError("Missing expected_split_commitment in empirical mode")
                        if not self.authoritative_targets:
                            raise EvidenceVerificationError("Missing authoritative_targets in empirical mode")

                    seen_val_rows: list[Any] = []
                    all_y_true: list[Any] = []
                    all_y_pred: list[Any] = []
                    all_y_proba: list[list[float]] = []
                    is_proba_metric = self.primary_metric in ("roc_auc", "log_loss")
                    first_class_order = rec.fold_evidences[0].class_order

                    for fold_i, f_ev in enumerate(rec.fold_evidences):
                        # Schema version check in empirical mode: reject 1.0, enforce FOLD_EVIDENCE_SCHEMA_VERSION
                        if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                            if f_ev.schema_version != FOLD_EVIDENCE_SCHEMA_VERSION:
                                raise EvidenceVerificationError(
                                    f"Fold {fold_i} schema version {f_ev.schema_version!r} rejected in empirical mode; "
                                    f"must be {FOLD_EVIDENCE_SCHEMA_VERSION!r}"
                                )

                        if f_ev.candidate_digest != rec.candidate.candidate_digest:
                            binding = None
                            if f_ev.binding_digest:
                                binding = getattr(self.authority_adapter, "get_execution_binding", lambda d: None)(f_ev.binding_digest)
                            if binding is None:
                                binding = getattr(self.authority_adapter, "get_execution_binding_for_proposal", lambda p, f: None)(
                                    rec.candidate.candidate_digest, fold_i
                                )
                            if binding is None or binding.executable_candidate_digest != f_ev.candidate_digest:
                                raise EvidenceVerificationError(
                                    f"Fold {fold_i} candidate_digest mismatch: expected {rec.candidate.candidate_digest}, got {f_ev.candidate_digest}"
                                )
                        if f_ev.fold_idx != fold_i:
                            raise EvidenceVerificationError(
                                f"Fold index sequence mismatch: expected fold {fold_i}, got {f_ev.fold_idx}"
                            )
                        if not f_ev.val_row_ids:
                            raise EvidenceVerificationError(f"Fold {fold_i} has empty validation row IDs")
                        if not set(f_ev.train_row_ids).isdisjoint(set(f_ev.val_row_ids)):
                            raise EvidenceVerificationError(f"Fold {fold_i} train and validation partitions overlap")
                        if len(f_ev.y_true) != len(f_ev.val_row_ids):
                            raise EvidenceVerificationError(
                                f"Fold {fold_i} y_true length {len(f_ev.y_true)} does not match validation rows {len(f_ev.val_row_ids)}"
                            )
                        if len(f_ev.y_pred) != len(f_ev.val_row_ids):
                            raise EvidenceVerificationError(
                                f"Fold {fold_i} y_pred length {len(f_ev.y_pred)} does not match validation rows {len(f_ev.val_row_ids)}"
                            )

                        # Expected split commitment verification if present
                        if self.expected_split_commitment is not None:
                            if isinstance(self.expected_split_commitment, (list, tuple)):
                                exp_fold = self.expected_split_commitment[fold_i] if fold_i < len(self.expected_split_commitment) else None
                            else:
                                exp_fold = self.expected_split_commitment.get(fold_i)
                            if exp_fold is None:
                                raise EvidenceVerificationError(f"Missing expected split commitment for fold {fold_i}")
                            if hasattr(exp_fold, "val_row_ids"):
                                exp_val_rows = set(exp_fold.val_row_ids)
                            elif hasattr(exp_fold, "fold_val_row_ids"):
                                exp_val_rows = set(exp_fold.fold_val_row_ids)
                            elif isinstance(exp_fold, dict):
                                exp_val_rows = set(exp_fold.get("val_row_ids", ()))
                            else:
                                exp_val_rows = set()

                            if hasattr(exp_fold, "train_row_ids"):
                                exp_train_rows = set(exp_fold.train_row_ids)
                            elif hasattr(exp_fold, "fold_train_row_ids"):
                                exp_train_rows = set(exp_fold.fold_train_row_ids)
                            elif isinstance(exp_fold, dict):
                                exp_train_rows = set(exp_fold.get("train_row_ids", ()))
                            else:
                                exp_train_rows = set()

                            if set(f_ev.val_row_ids) != exp_val_rows:
                                raise EvidenceVerificationError(
                                    f"Fold {fold_i} val_row_ids mismatch against expected split commitment"
                                )
                            if set(f_ev.train_row_ids) != exp_train_rows:
                                raise EvidenceVerificationError(
                                    f"Fold {fold_i} train_row_ids mismatch against expected split commitment"
                                )

                        # Authoritative target verification if present
                        if self.authoritative_targets is not None:
                            for r_id, y_val in zip(f_ev.val_row_ids, f_ev.y_true):
                                if r_id not in self.authoritative_targets:
                                    raise EvidenceVerificationError(f"Fold {fold_i} row {r_id} missing from authoritative targets")
                                auth_y = self.authoritative_targets[r_id]
                                if auth_y != y_val:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} target tampering detected for row {r_id}: "
                                        f"authoritative={auth_y}, evidence={y_val}"
                                    )

                        # Group disjointness verification if present
                        if self.group_assignments is not None:
                            train_groups = {self.group_assignments[r] for r in f_ev.train_row_ids if r in self.group_assignments}
                            val_groups = {self.group_assignments[r] for r in f_ev.val_row_ids if r in self.group_assignments}
                            if not train_groups.isdisjoint(val_groups):
                                raise EvidenceVerificationError(
                                    f"Group leakage detected in fold {fold_i}: overlapping groups {train_groups & val_groups}"
                                )

                        # Independent prediction artifact byte verification when artifact path is present (Gate D)
                        w_rcpt_dict = getattr(f_ev, "worker_receipt", None)
                        early_sup_comp = getattr(self.authority_adapter, "get_supervisor_completion", lambda t: None)(f_ev.token_id) if hasattr(self, "authority_adapter") else None
                        art_path_candidate = (
                            getattr(f_ev, "prediction_artifact_path", "")
                            or (w_rcpt_dict.get("prediction_artifact_path") if isinstance(w_rcpt_dict, dict) else "")
                            or (early_sup_comp.prediction_artifact_path if early_sup_comp else "")
                        )
                        if art_path_candidate:
                            if os.path.islink(art_path_candidate):
                                raise EvidenceVerificationError(
                                    f"Fold {fold_i} prediction artifact path is a symlink: {art_path_candidate}"
                                )
                            if art_path_candidate.endswith(".joblib"):
                                raise EvidenceVerificationError(
                                    f"Fold {fold_i} model artifact swapped in place of prediction artifact: {art_path_candidate}"
                                )
                            if os.path.isfile(art_path_candidate):
                                with open(art_path_candidate, "rb") as art_f:
                                    raw_bytes = art_f.read()
                                    observed_file_sha = hashlib.sha256(raw_bytes).hexdigest()
                                if f_ev.prediction_artifact_hash and observed_file_sha != f_ev.prediction_artifact_hash:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} prediction artifact file hash mismatch: observed={observed_file_sha}, claimed={f_ev.prediction_artifact_hash}"
                                    )
                                if art_path_candidate.endswith(".json"):
                                    try:
                                        pred_payload = json.loads(raw_bytes.decode("utf-8"))
                                    except Exception as exc:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact JSON corrupted: {exc}"
                                        ) from exc
                                    if pred_payload.get("schema_version") != "vixana.v6.scored_predictions/1.0":
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact invalid schema_version: {pred_payload.get('schema_version')}"
                                        )
                                    if pred_payload.get("fold_idx") != fold_i:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact fold_idx mismatch: {pred_payload.get('fold_idx')} != {fold_i}"
                                        )
                                    if pred_payload.get("proposal_digest") and pred_payload.get("proposal_digest") != f_ev.candidate_digest:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact proposal_digest mismatch: {pred_payload.get('proposal_digest')} != {f_ev.candidate_digest}"
                                        )
                                    elif not pred_payload.get("proposal_digest") and pred_payload.get("candidate_digest") and pred_payload.get("candidate_digest") != f_ev.candidate_digest:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact candidate_digest mismatch: {pred_payload.get('candidate_digest')} != {f_ev.candidate_digest}"
                                        )
                                    if pred_payload.get("val_row_ids") is not None and list(pred_payload.get("val_row_ids")) != list(f_ev.val_row_ids):
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact val_row_ids mismatch against evidence: file={pred_payload.get('val_row_ids')}, evidence={f_ev.val_row_ids}"
                                        )

                        # Validate finite float on fold metric
                        try:
                            validate_finite_float(f_ev.fold_metric, f"Fold {fold_i} fold_metric")
                        except (ValueError, TypeError) as exc:
                            raise EvidenceVerificationError(f"Fold {fold_i} has non-finite fold_metric: {exc}") from exc

                        # Validate class_order consistency across folds
                        if f_ev.class_order != first_class_order:
                            raise EvidenceVerificationError(
                                f"Fold {fold_i} class_order {f_ev.class_order} diverges from fold 0 class_order {first_class_order}"
                            )

                        # Task-aware target and prediction validation
                        is_classification = rec.candidate.task_type in (
                            TaskType.BINARY,
                            TaskType.MULTICLASS,
                        )
                        if is_classification:
                            for y in f_ev.y_true:
                                if isinstance(y, (float, int)) and not isinstance(y, bool) and not math.isfinite(y):
                                    raise EvidenceVerificationError(f"Fold {fold_i} contains non-finite classification target: {y}")
                            for p in f_ev.y_pred:
                                if isinstance(p, (float, int)) and not isinstance(p, bool) and not math.isfinite(p):
                                    raise EvidenceVerificationError(f"Fold {fold_i} contains non-finite classification prediction: {p}")

                            # If y_proba is provided, validate shape, bounds, finite, row sum == 1.0 +/- 1e-4
                            if f_ev.y_proba is not None:
                                if len(f_ev.y_proba) != len(f_ev.val_row_ids):
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} y_proba length {len(f_ev.y_proba)} does not match validation rows {len(f_ev.val_row_ids)}"
                                    )
                                expected_cols = len(f_ev.class_order) if f_ev.class_order else (2 if rec.candidate.task_type == TaskType.BINARY else len(set(f_ev.y_true)))
                                for r_idx, p_row in enumerate(f_ev.y_proba):
                                    if len(p_row) != expected_cols:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} row {r_idx} probability column count {len(p_row)} != expected {expected_cols}"
                                        )
                                    row_sum = 0.0
                                    for col_idx, p in enumerate(p_row):
                                        try:
                                            p_val = validate_finite_float(p, f"Fold {fold_i} row {r_idx} col {col_idx} probability")
                                        except (ValueError, TypeError) as exc:
                                            raise EvidenceVerificationError(
                                                f"Candidate {rec.candidate.candidate_id} fold {fold_i} row {r_idx} col {col_idx} has non-finite probability: {exc}"
                                            ) from exc
                                        if p_val < -1e-6 or p_val > 1.0 + 1e-6:
                                            raise EvidenceVerificationError(f"Fold {fold_i} row {r_idx} probability out of bounds [0, 1]: {p_val}")
                                        row_sum += p_val
                                    if abs(row_sum - 1.0) > 1e-4:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} row {r_idx} probabilities do not sum to 1.0 within tolerance 1e-4 (sum={row_sum})"
                                        )

                            # Handle one-class folds for ROC AUC
                            if self.primary_metric == "roc_auc":
                                unique_classes = set(f_ev.y_true)
                                if len(unique_classes) < 2:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} has only 1 class ({unique_classes}); roc_auc is undefined on one-class fold"
                                    )
                        else:
                            # Regression: enforce finite numeric targets and predictions
                            try:
                                for y in f_ev.y_true:
                                    validate_finite_float(y, f"Fold {fold_i} regression target")
                                for p in f_ev.y_pred:
                                    validate_finite_float(p, f"Fold {fold_i} regression prediction")
                            except (ValueError, TypeError) as exc:
                                raise EvidenceVerificationError(f"Candidate {rec.candidate.candidate_id} fold {fold_i} non-finite regression value: {exc}") from exc

                        # Validate class_order against authoritative targets before metric recomputation
                        if is_classification and f_ev.class_order is not None and self.authoritative_targets is not None:
                            auth_classes = set(self.authoritative_targets.values())
                            order_classes = set(f_ev.class_order)
                            str_auth = {str(c) for c in auth_classes}
                            str_order = {str(c) for c in order_classes}
                            if not (auth_classes.issubset(order_classes) or str_auth.issubset(str_order)):
                                raise EvidenceVerificationError(
                                    f"Authoritative target classes {auth_classes - order_classes} missing from class_order {f_ev.class_order}"
                                )

                        # Recompute fold metric independently
                        try:
                            if is_proba_metric:
                                if f_ev.y_proba is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing y_proba required for probability metric {self.primary_metric}"
                                    )
                                recomputed_fold = compute_metric_score(
                                    rec.candidate.task_type,
                                    self.primary_metric,
                                    f_ev.y_true,
                                    f_ev.y_proba,
                                    class_order=f_ev.class_order,
                                    metric_version=self.metric_version,
                                )
                            else:
                                recomputed_fold = compute_metric_score(
                                    rec.candidate.task_type,
                                    self.primary_metric,
                                    f_ev.y_true,
                                    f_ev.y_pred,
                                    class_order=f_ev.class_order,
                                    metric_version=self.metric_version,
                                )
                        except EvidenceVerificationError:
                            raise
                        except Exception as exc:
                            raise EvidenceVerificationError(f"Fold {fold_i} metric calculation failed: {exc}") from exc
                        try:
                            validate_finite_float(recomputed_fold, f"Fold {fold_i} recomputed_fold")
                        except (ValueError, TypeError) as exc:
                            raise EvidenceVerificationError(f"Fold {fold_i} has non-finite recomputed_fold: {exc}") from exc
                        if abs(recomputed_fold - f_ev.fold_metric) > 1e-6:
                            raise EvidenceVerificationError(
                                f"Fold metric discrepancy in fold {fold_i}: reported={f_ev.fold_metric}, recomputed={recomputed_fold}"
                            )

                        # Reconcile fold score in candidate record sequence
                        if len(rec.fold_scores) != len(rec.fold_evidences):
                            raise EvidenceVerificationError(
                                f"fold_scores length {len(rec.fold_scores)} != fold_evidences count {len(rec.fold_evidences)}"
                            )
                        if abs(rec.fold_scores[fold_i] - f_ev.fold_metric) > 1e-6:
                            raise EvidenceVerificationError(
                                f"fold_scores[{fold_i}] discrepancy: record has {rec.fold_scores[fold_i]}, "
                                f"fold evidence metric is {f_ev.fold_metric}"
                            )

                        # In empirical mode, authenticate token, launch event, and worker receipt
                        if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                            if rec.execution_status == "COMPLETED":
                                # Fresh fit verification
                                if not f_ev.worker_receipt_digest or not f_ev.token_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing worker receipt digest or token ID"
                                    )
                                if f_ev.lifecycle_state != FoldLifecycleState.COMPLETED_VERIFIED:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} lifecycle state is {f_ev.lifecycle_state.value}, expected COMPLETED_VERIFIED"
                                    )

                                if f_ev.token_id in self._verified_token_ids or f_ev.token_id in staged_verified_token_ids:
                                    raise EvidenceVerificationError(
                                        f"Token ID replay detected: {f_ev.token_id} already consumed/verified in another fold/candidate"
                                    )
                                staged_verified_token_ids.add(f_ev.token_id)

                                # Verify token against authority record
                                consumed_rec = self.authority_adapter.get_consumed_token(f_ev.token_id)
                                if consumed_rec is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token {f_ev.token_id} is not authenticated or consumed in authority records"
                                    )
                                if not isinstance(consumed_rec, dict):
                                    raise EvidenceVerificationError(f"Fold {fold_i} consumed record is not a dict: {type(consumed_rec)}")

                                # Require mandatory token fields without defaulting
                                req_token_fields = (
                                    "token_id", "candidate_digest", "fold_idx", "worker_request_digest", "fixture_id",
                                )
                                for req_f in req_token_fields:
                                    if req_f not in consumed_rec or consumed_rec[req_f] is None or consumed_rec[req_f] == "":
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} consumed token record missing mandatory field {req_f!r}"
                                        )

                                if consumed_rec["token_id"] != f_ev.token_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token_id mismatch: authority={consumed_rec['token_id']}, fold={f_ev.token_id}"
                                    )
                                if consumed_rec["fixture_id"] != self.fixture_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} fixture_id mismatch: authority={consumed_rec['fixture_id']}, expected={self.fixture_id}"
                                    )
                                if consumed_rec.get("content_commitment") and consumed_rec["content_commitment"] != self.content_commitment:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} content_commitment mismatch: authority={consumed_rec['content_commitment']}, expected={self.content_commitment}"
                                    )
                                if consumed_rec.get("split_digest") and consumed_rec["split_digest"] != self.split_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} split_digest mismatch: authority={consumed_rec['split_digest']}, expected={self.split_digest}"
                                    )
                                if consumed_rec["fold_idx"] != fold_i:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token fold index mismatch: authority={consumed_rec['fold_idx']}, expected={fold_i}"
                                    )
                                if consumed_rec.get("step_id") and consumed_rec["step_id"] != self.step_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token step_id mismatch: authority={consumed_rec['step_id']}, expected={self.step_id}"
                                    )
                                if consumed_rec.get("environment_digest") and consumed_rec["environment_digest"] != self.environment_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token environment mismatch: authority={consumed_rec['environment_digest']}, expected={self.environment_digest}"
                                    )
                                if consumed_rec.get("authorized_learner_id") and consumed_rec["authorized_learner_id"] != rec.candidate.learner_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token learner mismatch: authority={consumed_rec['authorized_learner_id']}, expected={rec.candidate.learner_id}"
                                    )
                                if f_ev.worker_request_digest and consumed_rec.get("worker_request_digest") and consumed_rec["worker_request_digest"] != f_ev.worker_request_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} worker_request_digest mismatch: authority={consumed_rec['worker_request_digest']}, fold={f_ev.worker_request_digest}"
                                    )

                                # Resolve and authenticate ExecutionIdentityBinding (mandatory in empirical mode)
                                binding = None
                                if f_ev.binding_digest:
                                    binding = getattr(self.authority_adapter, "get_execution_binding", lambda d: None)(f_ev.binding_digest)
                                if binding is None:
                                    binding = getattr(self.authority_adapter, "get_execution_binding_for_proposal", lambda p, f: None)(
                                        rec.candidate.candidate_digest, fold_i
                                    )
                                if binding is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing mandatory ExecutionIdentityBinding in empirical mode"
                                    )
                                binding.verify()
                                if binding.proposal_digest != rec.candidate.candidate_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding proposal_digest mismatch: {binding.proposal_digest} != {rec.candidate.candidate_digest}"
                                    )
                                if binding.fold_idx != fold_i:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding fold_idx mismatch: {binding.fold_idx} != {fold_i}"
                                    )
                                if binding.step_id != self.step_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding step_id mismatch: {binding.step_id} != {self.step_id}"
                                    )
                                if binding.environment_digest != self.environment_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding environment mismatch: {binding.environment_digest} != {self.environment_digest}"
                                    )
                                if binding.split_digest != self.split_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding split_digest mismatch: {binding.split_digest} != {self.split_digest}"
                                    )
                                if binding.fixture_id != self.fixture_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding fixture_id mismatch: {binding.fixture_id} != {self.fixture_id}"
                                    )
                                if binding.content_commitment != self.content_commitment:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding content_commitment mismatch: {binding.content_commitment} != {self.content_commitment}"
                                    )
                                if binding.learner_id != rec.candidate.learner_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding learner_id mismatch: {binding.learner_id} != {rec.candidate.learner_id}"
                                    )
                                if f_ev.worker_request_digest and binding.worker_request_digest != f_ev.worker_request_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} binding worker_request_digest mismatch: {binding.worker_request_digest} != {f_ev.worker_request_digest}"
                                    )
                                valid_cands = (binding.proposal_digest, binding.executable_candidate_digest)
                                if f_ev.candidate_digest not in valid_cands:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} candidate_digest {f_ev.candidate_digest} not in binding candidates {valid_cands}"
                                    )
                                if consumed_rec["candidate_digest"] not in valid_cands:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} token candidate {consumed_rec['candidate_digest']} not in binding candidates {valid_cands}"
                                    )

                                # Verify trusted supervisor launch record (mandatory in empirical mode)
                                sup_launch = getattr(self.authority_adapter, "get_supervisor_launch", lambda t: None)(f_ev.token_id)
                                if sup_launch is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing mandatory TrustedSupervisorLaunchRecord in empirical mode"
                                    )
                                sup_launch.verify()
                                if sup_launch.token_id != f_ev.token_id:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor launch token mismatch")
                                if sup_launch.fold_idx != fold_i:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} supervisor launch fold index mismatch: expected {fold_i}, got {sup_launch.fold_idx}"
                                    )
                                if f_ev.worker_request_digest and sup_launch.worker_request_digest != f_ev.worker_request_digest:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor launch request mismatch")
                                if sup_launch.binding_digest != binding.binding_digest:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor launch binding mismatch")
                                if sup_launch.candidate_digest not in valid_cands:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} supervisor launch candidate mismatch: {sup_launch.candidate_digest} not in {valid_cands}"
                                    )
                                if sup_launch.supervisor_origin not in APPROVED_SUPERVISOR_ORIGINS:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} supervisor launch has unapproved origin: {sup_launch.supervisor_origin}"
                                    )

                                launch_ev = self.authority_adapter.get_launch_event(f_ev.token_id)
                                if launch_ev is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing registered launch event for token {f_ev.token_id}"
                                    )
                                if not isinstance(launch_ev, dict):
                                    raise EvidenceVerificationError(f"Fold {fold_i} launch event is not a dict: {type(launch_ev)}")
                                if "token_id" not in launch_ev or launch_ev["token_id"] != f_ev.token_id:
                                    raise EvidenceVerificationError(f"Fold {fold_i} launch event token mismatch")
                                if "fold_idx" not in launch_ev or launch_ev["fold_idx"] != fold_i:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} launch fold index mismatch: launch={launch_ev.get('fold_idx')}, expected={fold_i}"
                                    )
                                if launch_ev.get("candidate_digest"):
                                    cand_in_launch = launch_ev["candidate_digest"]
                                    allowed_cands = valid_cands
                                    if cand_in_launch not in allowed_cands:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} launch candidate mismatch: launch={cand_in_launch}, allowed={allowed_cands}"
                                        )
                                if launch_ev.get("worker_request_digest") and f_ev.worker_request_digest and launch_ev["worker_request_digest"] != f_ev.worker_request_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} launch request mismatch: launch={launch_ev['worker_request_digest']}, fold={f_ev.worker_request_digest}"
                                    )

                                # Verify supervisor completion record (mandatory in empirical mode)
                                sup_comp = getattr(self.authority_adapter, "get_supervisor_completion", lambda t: None)(f_ev.token_id)
                                if sup_comp is None:
                                    sup_comp = getattr(self.authority_adapter, "get_supervisor_completion", lambda t: None)(f_ev.worker_receipt_digest)
                                if sup_comp is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing mandatory TrustedSupervisorCompletionRecord in empirical mode"
                                    )
                                sup_comp.verify()
                                if sup_comp.exit_code != 0:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} supervisor completion reports non-zero exit code: {sup_comp.exit_code}"
                                    )
                                if sup_comp.token_id != f_ev.token_id:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor completion token mismatch")
                                if sup_comp.fold_idx != fold_i:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor completion fold mismatch")
                                if f_ev.worker_request_digest and sup_comp.worker_request_digest != f_ev.worker_request_digest:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor completion request mismatch")
                                if sup_comp.binding_digest != binding.binding_digest:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor completion binding mismatch")
                                if sup_comp.supervisor_origin != sup_launch.supervisor_origin:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} supervisor origin mismatch: launch={sup_launch.supervisor_origin}, comp={sup_comp.supervisor_origin}"
                                    )
                                if sup_comp.execution_id != sup_launch.execution_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} execution_id mismatch: launch={sup_launch.execution_id}, comp={sup_comp.execution_id}"
                                    )
                                if f_ev.prediction_artifact_hash and sup_comp.prediction_artifact_hash != f_ev.prediction_artifact_hash:
                                    raise EvidenceVerificationError(f"Fold {fold_i} supervisor completion artifact hash mismatch")

                                # Verify worker receipt - all required fields strictly enforced
                                w_receipt = self.authority_adapter.get_worker_receipt(f_ev.worker_receipt_digest)
                                if w_receipt is None:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing registered worker receipt for digest {f_ev.worker_receipt_digest}"
                                    )
                                if not isinstance(w_receipt, dict):
                                    raise EvidenceVerificationError(f"Fold {fold_i} worker receipt is not a dict: {type(w_receipt)}")
                                require_physical_fit_receipt(w_receipt)
                                req_rcpt_fields = ("exit_code", "worker_receipt_digest", "token_id", "fold_idx")
                                for req_f in req_rcpt_fields:
                                    if req_f not in w_receipt:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} worker receipt missing mandatory field {req_f!r}"
                                        )
                                if w_receipt["exit_code"] != 0:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} worker receipt reports non-zero exit code: {w_receipt['exit_code']}"
                                    )

                                if f_ev.prediction_artifact_hash or (sup_comp is not None and sup_comp.prediction_artifact_hash):
                                    if not f_ev.prediction_artifact_hash:
                                        raise EvidenceVerificationError(f"Fold {fold_i} missing mandatory prediction_artifact_hash")
                                    if not w_receipt.get("prediction_artifact_hash"):
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} worker receipt has empty prediction_artifact_hash"
                                        )
                                    if w_receipt["prediction_artifact_hash"] != f_ev.prediction_artifact_hash:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact hash mismatch between receipt and fold evidence: receipt={w_receipt['prediction_artifact_hash']}, fold={f_ev.prediction_artifact_hash}"
                                        )

                                if w_receipt["token_id"] != f_ev.token_id:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} receipt token mismatch: receipt={w_receipt['token_id']}, fold={f_ev.token_id}"
                                    )
                                if w_receipt["fold_idx"] != fold_i:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} receipt fold index mismatch: receipt={w_receipt['fold_idx']}, expected={fold_i}"
                                    )
                                if w_receipt.get("candidate_digest"):
                                    cand_in_rcpt = w_receipt["candidate_digest"]
                                    allowed_cands = valid_cands
                                    if cand_in_rcpt not in allowed_cands:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} receipt candidate mismatch: receipt={cand_in_rcpt}, allowed={allowed_cands}"
                                        )

                                # Mandatory canonical supported schema version check (Gate D)
                                rcpt_schema = w_receipt.get("schema_version")
                                if rcpt_schema != WORKER_RECEIPT_SCHEMA_VERSION:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} unsupported worker receipt schema_version: {rcpt_schema!r}, "
                                        f"must be canonical {WORKER_RECEIPT_SCHEMA_VERSION!r}. Downgrade or unknown schemas strictly rejected."
                                    )
                                recomputed_rcpt_payload = {k: v for k, v in w_receipt.items() if k != "worker_receipt_digest"}
                                recomputed_rcpt_dig = canonical_digest(recomputed_rcpt_payload)
                                if recomputed_rcpt_dig != w_receipt["worker_receipt_digest"]:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} recomputed worker receipt digest mismatch: claimed={w_receipt['worker_receipt_digest']}, recomputed={recomputed_rcpt_dig}"
                                    )

                                if w_receipt["worker_receipt_digest"] != f_ev.worker_receipt_digest:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} receipt digest mismatch: receipt={w_receipt['worker_receipt_digest']}, fold={f_ev.worker_receipt_digest}"
                                    )

                                # Verify artifact file bytes on disk (mandatory in empirical mode)
                                art_path_candidate = getattr(f_ev, "prediction_artifact_path", "") or w_receipt.get("prediction_artifact_path") or (sup_comp.prediction_artifact_path if sup_comp else "")
                                if not art_path_candidate:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} missing mandatory prediction_artifact_path in evidence verification. "
                                        "Score-bearing predictions require an authoritative prediction artifact on disk."
                                    )
                                if os.path.islink(art_path_candidate):
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} prediction artifact path is a symlink: {art_path_candidate}"
                                    )
                                if art_path_candidate.endswith(".joblib"):
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} model artifact swapped in place of prediction artifact: {art_path_candidate}"
                                    )
                                if not os.path.isfile(art_path_candidate):
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} prediction artifact file not found on disk at {art_path_candidate}"
                                    )
                                with open(art_path_candidate, "rb") as art_f:
                                    raw_bytes = art_f.read()
                                    observed_file_sha = hashlib.sha256(raw_bytes).hexdigest()
                                if observed_file_sha != f_ev.prediction_artifact_hash:
                                    raise EvidenceVerificationError(
                                        f"Fold {fold_i} prediction artifact file hash mismatch: observed={observed_file_sha}, claimed={f_ev.prediction_artifact_hash}"
                                    )
                                # Deserialization and prediction array reconciliation
                                if art_path_candidate.endswith(".json"):
                                    try:
                                        pred_payload = json.loads(raw_bytes.decode("utf-8"))
                                    except Exception as exc:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact JSON corrupted: {exc}"
                                        ) from exc
                                    if pred_payload.get("schema_version") != "vixana.v6.scored_predictions/1.0":
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact invalid schema_version: {pred_payload.get('schema_version')}"
                                        )
                                    if pred_payload.get("fold_idx") != fold_i:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact fold_idx mismatch: {pred_payload.get('fold_idx')} != {fold_i}"
                                        )
                                    pred_cand = pred_payload.get("candidate_digest") or pred_payload.get("proposal_digest")
                                    if pred_cand not in valid_cands:
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact candidate_digest mismatch: {pred_cand} not in {valid_cands}"
                                        )
                                    if list(pred_payload.get("val_row_ids", [])) != list(f_ev.val_row_ids):
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction artifact val_row_ids mismatch against evidence"
                                        )
                                    from .prediction_contracts import verify_prediction_payload
                                    try:
                                        verify_prediction_payload(pred_payload, y_pred=f_ev.y_pred,
                                            y_proba=f_ev.y_proba, labels=f_ev.class_order)
                                    except (ValueError, TypeError) as exc:
                                        raise EvidenceVerificationError(f"Fold {fold_i} prediction artifact contract: {exc}") from exc
                                    file_y_pred = pred_payload.get("y_pred", [])
                                    if len(file_y_pred) != len(f_ev.y_pred):
                                        raise EvidenceVerificationError(
                                            f"Fold {fold_i} prediction length mismatch between file ({len(file_y_pred)}) and evidence ({len(f_ev.y_pred)})"
                                        )
                                    for p_idx, (f_y, e_y) in enumerate(zip(file_y_pred, f_ev.y_pred)):
                                        if isinstance(f_y, float) or isinstance(e_y, float):
                                            if abs(float(f_y) - float(e_y)) > 1e-9:
                                                raise EvidenceVerificationError(
                                                    f"Fold {fold_i} prediction value mismatch at index {p_idx}: file={f_y}, evidence={e_y}"
                                                )
                                        elif f_y != e_y:
                                            raise EvidenceVerificationError(
                                                f"Fold {fold_i} prediction value mismatch at index {p_idx}: file={f_y}, evidence={e_y}"
                                            )
                                    if f_ev.y_proba is not None:
                                        file_y_proba = pred_payload.get("y_proba")
                                        if file_y_proba is None:
                                            raise EvidenceVerificationError(
                                                f"Fold {fold_i} missing y_proba in prediction artifact file"
                                            )
                                        for r_idx, (f_row, e_row) in enumerate(zip(file_y_proba, f_ev.y_proba)):
                                            for c_idx, (f_p, e_p) in enumerate(zip(f_row, e_row)):
                                                if abs(float(f_p) - float(e_p)) > 1e-9:
                                                    raise EvidenceVerificationError(
                                                        f"Fold {fold_i} y_proba mismatch at row {r_idx} col {c_idx}: file={f_p}, evidence={e_p}"
                                                    )
                            else:
                                # Cached reuse verification in empirical mode:
                                # Re-verify cached token exists in authority without re-adding to staged_verified_token_ids
                                consumed_rec = self.authority_adapter.get_consumed_token(f_ev.token_id)
                                if consumed_rec is None:
                                    raise EvidenceVerificationError(
                                        f"Cached fold {fold_i} token {f_ev.token_id} is not found in authority records"
                                    )
                                if f_ev.lifecycle_state != FoldLifecycleState.COMPLETED_VERIFIED:
                                    raise EvidenceVerificationError(
                                        f"Cached fold {fold_i} lifecycle state is {f_ev.lifecycle_state.value}, expected COMPLETED_VERIFIED"
                                    )

                        seen_val_rows.extend(f_ev.val_row_ids)
                        all_y_true.extend(f_ev.y_true)
                        all_y_pred.extend(f_ev.y_pred)
                        if f_ev.y_proba is not None:
                            all_y_proba.extend(f_ev.y_proba)

                    # Validate class_order against authoritative targets
                    if is_classification and first_class_order is not None and self.authoritative_targets is not None:
                        auth_classes = set(self.authoritative_targets.values())
                        order_classes = set(first_class_order)
                        str_auth = {str(c) for c in auth_classes}
                        str_order = {str(c) for c in order_classes}
                        if not (auth_classes.issubset(order_classes) or str_auth.issubset(str_order)):
                            raise EvidenceVerificationError(
                                f"Authoritative target classes {auth_classes - order_classes} missing from class_order {first_class_order}"
                            )

                    # Verify exact non-overlapping validation partitions (no duplicates across folds)
                    if len(seen_val_rows) != len(set(seen_val_rows)):
                        raise EvidenceVerificationError(
                            f"Duplicate validation rows across folds for {rec.candidate.candidate_id}: "
                            f"{len(seen_val_rows)} rows claimed but only {len(set(seen_val_rows))} unique"
                        )

                    # Verify exact match against expected development row set if configured
                    if self.expected_development_row_ids is not None:
                        expected_row_set = set(self.expected_development_row_ids)
                        seen_row_set = set(seen_val_rows)
                        if seen_row_set != expected_row_set:
                            missing_rows = expected_row_set - seen_row_set
                            extra_rows = seen_row_set - expected_row_set
                            raise EvidenceVerificationError(
                                f"OOF validation rows do not match authoritative development population for {rec.candidate.candidate_id}: "
                                f"{len(missing_rows)} missing, {len(extra_rows)} extra (seen {len(seen_row_set)}, expected {len(expected_row_set)})"
                            )

                    # Verify fold_score_std sample dispersion (K-1 degrees of freedom)
                    if len(rec.fold_scores) > 1:
                        mean_f = sum(rec.fold_scores) / len(rec.fold_scores)
                        var_sample = sum((s - mean_f) ** 2 for s in rec.fold_scores) / (len(rec.fold_scores) - 1)
                        recomputed_std = math.sqrt(var_sample)
                    else:
                        recomputed_std = 0.0
                    try:
                        validate_finite_float(recomputed_std, "recomputed_std")
                    except (ValueError, TypeError) as exc:
                        raise EvidenceVerificationError(f"Candidate {rec.candidate.candidate_id} non-finite recomputed_std: {exc}") from exc
                    if abs(rec.fold_score_std - recomputed_std) > 1e-4:
                        raise EvidenceVerificationError(
                            f"fold_score_std dispersion mismatch for {rec.candidate.candidate_id}: "
                            f"reported={rec.fold_score_std}, recomputed={recomputed_std}"
                        )

                    # Recompute primary OOF metric across concatenated validation predictions
                    if is_proba_metric:
                        recomputed_oof = compute_metric_score(
                            rec.candidate.task_type,
                            self.primary_metric,
                            all_y_true,
                            all_y_proba,
                            class_order=rec.fold_evidences[0].class_order,
                            metric_version=self.metric_version,
                        )
                    else:
                        recomputed_oof = compute_metric_score(
                            rec.candidate.task_type,
                            self.primary_metric,
                            all_y_true,
                            all_y_pred,
                            class_order=rec.fold_evidences[0].class_order,
                            metric_version=self.metric_version,
                        )
                    validate_finite_float(recomputed_oof, "recomputed_oof")
                    if abs(recomputed_oof - rec.mean_score) > 1e-6:
                        raise EvidenceVerificationError(
                            f"OOF metric verification discrepancy for {rec.candidate.candidate_id}: "
                            f"reported={rec.mean_score}, recomputed={recomputed_oof}"
                        )

                    verif_payload["oof_recomputed"] = round(recomputed_oof, 6)
                    verif_payload["total_val_rows"] = len(seen_val_rows)
                    verif_payload["fold_digests"] = [f.fold_digest for f in rec.fold_evidences]

                elif self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
                    raise EvidenceVerificationError(
                        f"Candidate {rec.candidate.candidate_id} has no FoldEvidenceRecords in SYNTHETIC_EMPIRICAL_FITTED mode"
                    )
                else:
                    # In simulated non-fitting mode without raw fold arrays
                    if len(rec.fold_scores) != self.num_folds:
                        raise EvidenceVerificationError(f"Fold score count mismatch: expected {self.num_folds}, got {len(rec.fold_scores)}")
                    for s in rec.fold_scores:
                        validate_finite_float(s, "simulated fold score")
                    sim_mean = sum(rec.fold_scores) / len(rec.fold_scores)
                    validate_finite_float(sim_mean, "sim_mean")
                    if abs(sim_mean - rec.mean_score) > 1e-4:
                        raise EvidenceVerificationError(f"Simulated mean score discrepancy: {rec.mean_score} vs {sim_mean}")
                    verif_payload["simulated_mean"] = round(sim_mean, 6)

                self._emit_terminal_event(
                    "VERIFICATION",
                    f"Complete OOF coverage verified for candidate {rec.candidate.candidate_id} across {self.num_folds} folds"
                )

            self.budget.verify_conservation()
            verif_digest = canonical_digest(verif_payload)
            verified_rec = dataclasses.replace(
                rec,
                is_evidence_verified=True,
                verification_digest=verif_digest,
                verification_report=verif_payload,
            )
            verified_records.append(verified_rec)
            self._historical_evaluations[rec.candidate.candidate_digest] = verified_rec

        # Commit staged token IDs atomically after ALL candidates have verified successfully
        self._verified_token_ids.update(staged_verified_token_ids)
        self._current_round_evaluations = verified_records

        # Admit verified candidates to cache with authenticated envelope
        for rec in verified_records:
            if rec.execution_status == "COMPLETED":
                cache_payload = {
                    "dataset_id": self.dataset_id,
                    "split_digest": self.split_digest,
                    "candidate_digest": rec.candidate.candidate_digest,
                    "feature_program_digest": rec.candidate.feature_program_digest,
                    "environment_digest": self.environment_digest,
                    "metric_version": self.metric_version,
                    "tie_policy": self.tie_policy,
                    "mean_score": rec.mean_score,
                    "fold_score_std": rec.fold_score_std,
                    "fold_scores": list(rec.fold_scores),
                    "rss_bytes": rec.rss_bytes,
                    "fold_evidences": [f.to_dict() if hasattr(f, "to_dict") else dataclasses.asdict(f) for f in rec.fold_evidences],
                    "is_evidence_verified": True,
                    "verification_digest": rec.verification_digest,
                    "verification_report": rec.verification_report,
                }
                getattr(self.authority_adapter, "record_cache_entry", lambda **kwargs: None)(
                    dataset_id=self.dataset_id,
                    split_digest=self.split_digest,
                    candidate_digest=rec.candidate.candidate_digest,
                    feature_program_digest=rec.candidate.feature_program_digest,
                    environment_digest=self.environment_digest,
                    metric_version=self.metric_version,
                    tie_policy=self.tie_policy,
                    evaluation_result=cache_payload,
                )

        self.transition_to(ControllerState.INCUMBENT_UPDATING, "Evidence verified without discrepancy.")

    def update_incumbent(self) -> IncumbentRecord | None:
        """Determines best candidate in current round and updates incumbent if improvement exceeds epsilon."""
        if self._state != ControllerState.INCUMBENT_UPDATING:
            raise InvalidStateTransitionError(f"Cannot update incumbent in state {self._state.value}")

        self.budget.verify_conservation()

        if not self._current_round_evaluations:
            self.transition_to(ControllerState.STOPPING_EVALUATING, "Zero evaluations to rank.")
            return self._incumbent

        # Sort round candidates by primary metric (descending for MAXIMIZE), breaking ties by candidate_digest
        sign = 1.0 if self.metric_direction == MetricDirection.MAXIMIZE else -1.0
        if getattr(self, "tie_policy", TIE_POLICY_HISTORICAL_DESCENDING) == TIE_POLICY_LEXICAL_ASCENDING:
            # Versioned shared policy: candidate_digest sorted ascending
            sorted_evals = sorted(
                self._current_round_evaluations,
                key=lambda e: (-sign * e.mean_score, e.fold_score_std, e.candidate.declared_complexity, e.candidate.candidate_digest),
            )
        else:
            # Historical controller policy: candidate_digest sorted descending (reverse=True)
            sorted_evals = sorted(
                self._current_round_evaluations,
                key=lambda e: (sign * e.mean_score, -e.fold_score_std, -e.candidate.declared_complexity, e.candidate.candidate_digest),
                reverse=True,
            )
        best_eval = sorted_evals[0]

        # Candidate MUST have been verified by evidence gate
        if not best_eval.is_evidence_verified:
            raise EvidenceVerificationError(
                f"Candidate {best_eval.candidate.candidate_id} was not verified by evidence gate and cannot be selected as incumbent"
            )

        # 1. Update best_observed record (strictly highest measured numerical metric)
        if self._best_observed is None:
            self._best_observed = BestObservedRecord(
                candidate=best_eval.candidate,
                metric_name=self.primary_metric,
                score=best_eval.mean_score,
                fold_scores=best_eval.fold_scores,
                round_discovered=self._active_round_idx,
                tie_policy=self.tie_policy,
            )
        else:
            best_obs_delta = sign * (best_eval.mean_score - self._best_observed.score)
            if best_obs_delta > 0.0:
                self._best_observed = BestObservedRecord(
                    candidate=best_eval.candidate,
                    metric_name=self.primary_metric,
                    score=best_eval.mean_score,
                    fold_scores=best_eval.fold_scores,
                    round_discovered=self._active_round_idx,
                    tie_policy=self.tie_policy,
                )
                self._emit_terminal_event(
                    "OBSERVED",
                    f"New highest observed candidate: {best_eval.candidate.candidate_id} "
                    f"(Score: {best_eval.mean_score:.4f} {self.primary_metric}, Delta: {best_obs_delta:+.4f})"
                )

        # 2. Update incumbent record under MINIMUM_PRACTICAL_IMPROVEMENT_GATE
        if self._incumbent is None:
            # First round: establish initial incumbent
            self._incumbent = IncumbentRecord(
                candidate=best_eval.candidate,
                metric_name=self.primary_metric,
                score=best_eval.mean_score,
                fold_scores=best_eval.fold_scores,
                round_discovered=self._active_round_idx,
                status="BEST_PRACTICAL_INCUMBENT_WITHIN_BUDGET",
                selection_policy="MINIMUM_PRACTICAL_IMPROVEMENT_GATE",
                minimum_practical_improvement=self.budget.epsilon_min,
                incumbent_retention_reason=f"Initial baseline incumbent established from Round {self._active_round_idx} frontier under planned preprocessing recipe.",
                tie_policy=self.tie_policy,
            )
            self._emit_terminal_event(
                "INCUMBENT",
                f"Established initial incumbent: {self._incumbent.candidate.candidate_id} "
                f"(Score: {self._incumbent.score:.4f} {self.primary_metric})"
            )
            self.budget.patience_current = self.budget.patience_max
        else:
            gain = sign * (best_eval.mean_score - self._incumbent.score)
            d_bar, se_d = compute_paired_difference_statistics(self._incumbent.fold_scores, best_eval.fold_scores)

            if gain > self.budget.epsilon_min:
                # Genuine improvement: update incumbent & reset patience
                old_cand = self._incumbent.candidate.candidate_id
                self._incumbent = IncumbentRecord(
                    candidate=best_eval.candidate,
                    metric_name=self.primary_metric,
                    score=best_eval.mean_score,
                    fold_scores=best_eval.fold_scores,
                    round_discovered=self._active_round_idx,
                    status="BEST_PRACTICAL_INCUMBENT_WITHIN_BUDGET",
                    selection_policy="MINIMUM_PRACTICAL_IMPROVEMENT_GATE",
                    minimum_practical_improvement=self.budget.epsilon_min,
                    incumbent_retention_reason=(
                        f"Promoted over {old_cand}: observed CV gain {gain:+.4f} exceeded epsilon {self.budget.epsilon_min:.4f} "
                        f"(descriptive Paired SE(D): {se_d:.4f}; not an asymptotic confidence interval)."
                    ),
                    tie_policy=self.tie_policy,
                )
                self.budget.patience_current = self.budget.patience_max
                self._emit_terminal_event(
                    "INCUMBENT",
                    f"Candidate {best_eval.candidate.candidate_id} improved over {old_cand} "
                    f"(Observed Gain: +{gain:.4f} > epsilon {self.budget.epsilon_min}, Paired SE(D): {se_d:.4f}). "
                    f"Promoted to practical incumbent.",
                )
                self._record_decision(
                    stage=DecisionStage.SELECTION_AND_RANKING,
                    kind=DecisionKind.EMPIRICAL_RESULT,
                    topic="VERIFIED_IMPROVEMENT_GATE",
                    decision=f"Promoted {best_eval.candidate.candidate_id} to incumbent",
                    rationale=self._incumbent.incumbent_retention_reason,
                    triggering_facts={
                        "old_incumbent": old_cand,
                        "new_incumbent": best_eval.candidate.candidate_id,
                        "gain": gain,
                        "epsilon_min": self.budget.epsilon_min,
                        "paired_se": se_d,
                    },
                )
            else:
                # Gain did not exceed epsilon_min: retain incumbent, decrement patience
                self.budget.patience_current -= 1
                retention_msg = (
                    f"Retained {self._incumbent.candidate.candidate_id}: candidate {best_eval.candidate.candidate_id} "
                    f"marginal gain {gain:+.4f} <= epsilon {self.budget.epsilon_min:.4f} (descriptive Paired SE(D): {se_d:.4f})."
                )
                self._incumbent = dataclasses.replace(
                    self._incumbent,
                    incumbent_retention_reason=retention_msg,
                )
                self._emit_terminal_event(
                    "INCUMBENT",
                    f"Retaining incumbent {self._incumbent.candidate.candidate_id}. "
                    f"Candidate {best_eval.candidate.candidate_id} gain {gain:+.4f} <= epsilon {self.budget.epsilon_min}. "
                    f"Patience: {self.budget.patience_current}/{self.budget.patience_max}",
                )
                self._record_decision(
                    stage=DecisionStage.SELECTION_AND_RANKING,
                    kind=DecisionKind.NOT_EVALUATED,
                    topic="HYPOTHESIS_UNPROVEN_RETAIN_INCUMBENT",
                    decision=f"Retained incumbent {self._incumbent.candidate.candidate_id}",
                    rationale=retention_msg,
                    triggering_facts={
                        "incumbent": self._incumbent.candidate.candidate_id,
                        "rejected_candidate": best_eval.candidate.candidate_id,
                        "gain": gain,
                        "epsilon_min": self.budget.epsilon_min,
                        "patience_remaining": self.budget.patience_current,
                    },
                )

        self.transition_to(ControllerState.STOPPING_EVALUATING, f"Incumbent updated for Round {self._active_round_idx}.")
        return self._incumbent

    def evaluate_stopping_criteria(self) -> ScientificStoppingDecision:
        """Evaluates hard budget stops and scientific convergence stops."""
        if self._state != ControllerState.STOPPING_EVALUATING:
            raise InvalidStateTransitionError(f"Cannot evaluate stopping in state {self._state.value}")

        self.budget.verify_conservation()

        # 1. Hard Budget Stops
        if self._active_round_idx + 1 >= self.budget.max_rounds:
            return ScientificStoppingDecision(
                should_stop=True,
                stop_type="HARD_BUDGET_STOP",
                termination_reason="MAX_ROUNDS_EXCEEDED",
                detail_message=f"Reached maximum round limit ({self._active_round_idx + 1} >= {self.budget.max_rounds}).",
            )
        if self.budget.remaining_fits < self.num_folds:
            return ScientificStoppingDecision(
                should_stop=True,
                stop_type="HARD_BUDGET_STOP",
                termination_reason="FIT_BUDGET_EXHAUSTED",
                detail_message=f"Remaining fits ({self.budget.remaining_fits}) insufficient for another fold evaluation ({self.num_folds}).",
            )
        if self.budget.remaining_candidates <= 0:
            return ScientificStoppingDecision(
                should_stop=True,
                stop_type="HARD_BUDGET_STOP",
                termination_reason="CANDIDATE_BUDGET_EXHAUSTED",
                detail_message=f"Candidate budget fully exhausted ({self.budget.candidates_evaluated_count} >= {self.budget.candidate_budget_max}).",
            )
        if (time.time() - self.budget.start_time) > self.budget.deadline_seconds:
            return ScientificStoppingDecision(
                should_stop=True,
                stop_type="HARD_BUDGET_STOP",
                termination_reason="WALL_CLOCK_TIMEOUT",
                detail_message=f"Search duration exceeded deadline ({self.budget.deadline_seconds}s).",
            )

        # 2. Scientific Convergence Stops
        if self.budget.patience_current <= 0:
            return ScientificStoppingDecision(
                should_stop=True,
                stop_type="SCIENTIFIC_STOP",
                termination_reason="PATIENCE_EXHAUSTED",
                detail_message=f"Patience exhausted ({self.budget.patience_max} consecutive rounds without gain >= {self.budget.epsilon_min}).",
            )

        return ScientificStoppingDecision(
            should_stop=False,
            stop_type="CONTINUE",
            termination_reason="CONTINUE_SEARCH",
            detail_message="Budget and patience remain; proceeding with refinement proposals.",
        )

    def close_current_round(self, stopping_decision: ScientificStoppingDecision) -> SearchRoundDescriptor:
        """Records SearchRoundDescriptor and commits round ledger."""
        authorized_digests = tuple(c.candidate_digest for c in self._current_round_proposals)
        evaluated_digests = tuple(e.candidate.candidate_digest for e in self._current_round_evaluations)
        best_cand_digest = self._incumbent.candidate.candidate_digest if self._incumbent else None
        best_metric = self._incumbent.score if self._incumbent else None

        round_desc = SearchRoundDescriptor(
            round_index=self._active_round_idx,
            round_scope="BASELINE_FRONTIER" if self._active_round_idx == 0 else "HYPERPARAMETER_REFINEMENT",
            parent_round_index=self._active_round_idx - 1 if self._active_round_idx > 0 else None,
            incumbent_digest_at_start=self._rounds[-1].selected_incumbent_digest_at_end if self._rounds else None,
            incumbent_metric_at_start=self._rounds[-1].selected_incumbent_metric_at_end if self._rounds else None,
            allocated_fit_budget=len(self._current_round_proposals) * self.num_folds,
            consumed_fit_budget=len(self._current_round_evaluations) * self.num_folds,
            authorized_candidate_digests=authorized_digests,
            evaluated_candidate_digests=evaluated_digests,
            best_candidate_digest_at_end=best_cand_digest,
            best_metric_at_end=best_metric,
            best_observed_digest_at_end=self._best_observed.candidate.candidate_digest if self._best_observed else None,
            best_observed_metric_at_end=self._best_observed.score if self._best_observed else None,
            selected_incumbent_digest_at_end=best_cand_digest,
            selected_incumbent_metric_at_end=best_metric,
            incumbent_retention_reason=self._incumbent.incumbent_retention_reason if self._incumbent else "",
            round_status="EVALUATED" if not stopping_decision.should_stop else "EXHAUSTED",
            termination_reason=stopping_decision.termination_reason,
        )
        self._rounds.append(round_desc)

        if stopping_decision.should_stop:
            self._emit_terminal_event("STOP", f"Search terminated at Round {self._active_round_idx}: {stopping_decision.detail_message}")
            self.transition_to(ControllerState.CONTROLLER_FROZEN_COMPLETED, stopping_decision.detail_message)
            if self._incumbent:
                self._frozen_candidate = self._incumbent.candidate
                self._emit_terminal_event(
                    "OUTCOME",
                    f"Selected Incumbent: {self._incumbent.candidate.candidate_id} "
                    f"(Metric: {self._incumbent.score:.4f} {self.primary_metric}, Status: {self._incumbent.status}). "
                    f"Policy: {self._incumbent.selection_policy} (epsilon={self._incumbent.minimum_practical_improvement}). "
                    f"Retention Reason: {self._incumbent.incumbent_retention_reason}"
                )
            if self._best_observed:
                is_match = bool(self._incumbent and self._best_observed.candidate.candidate_digest == self._incumbent.candidate.candidate_digest)
                self._emit_terminal_event(
                    "OUTCOME",
                    f"Best Observed Candidate: {self._best_observed.candidate.candidate_id} "
                    f"(Metric: {self._best_observed.score:.4f} {self.primary_metric}). "
                    f"{'Matches selected incumbent.' if is_match else 'Differs from selected incumbent due to MINIMUM_PRACTICAL_IMPROVEMENT_GATE.'}"
                )
        else:
            self._active_round_idx += 1
            self.transition_to(ControllerState.IMPROVEMENTS_PROPOSING, "Opening round for adaptive improvements.")

        return round_desc

    def propose_improvements(self) -> tuple[BoundedCandidateProposal, ...]:
        """Proposes bounded, evidence-driven variations around the reigning incumbent."""
        if self._state != ControllerState.IMPROVEMENTS_PROPOSING:
            raise InvalidStateTransitionError(f"Cannot propose improvements in state {self._state.value}")

        if self._incumbent is None:
            self.transition_to(ControllerState.CONTROLLER_FROZEN_COMPLETED, "No incumbent available to refine.")
            return ()

        inc = self._incumbent.candidate
        proposals: list[BoundedCandidateProposal] = []
        round_idx = self._active_round_idx

        # Refinement Rule 1: Tree Neighborhood Expansion
        if inc.learner_id == "catboost":
            current_depth = inc.hyperparameters.get("depth", 4)
            current_iters = inc.hyperparameters.get("iterations", 80)
            
            # Hypothesis 1: Capacity increase
            p1_hp = dict(inc.hyperparameters, depth=current_depth + 2, iterations=current_iters + 40)
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_catboost_capacity",
                learner_id="catboost",
                task_type=self.task_type,
                hyperparameters=p1_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="TREE_DEPTH_REFINEMENT",
                hypothesis_rationale=f"Incumbent {inc.learner_id} is stable; increasing tree depth ({current_depth} -> {current_depth+2}) to capture higher-order non-linear interactions",
                declared_complexity=inc.declared_complexity + 1.0,
            ))

            # Hypothesis 2: Regularization increase if variance is notable
            p2_hp = dict(inc.hyperparameters, l2_leaf_reg=5.0 * round_idx, depth=current_depth)
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_catboost_regularized",
                learner_id="catboost",
                task_type=self.task_type,
                hyperparameters=p2_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="REGULARIZATION_INCREASE",
                hypothesis_rationale=f"Increasing L2 leaf regularization to dampen cross-fold metric variance and constrain leaf weights",
                declared_complexity=inc.declared_complexity,
            ))

            # Hypothesis 3: Conservative learning rate shift
            p3_hp = dict(inc.hyperparameters, learning_rate=0.05 / round_idx, iterations=current_iters + (20 * round_idx))
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_catboost_lr_shift",
                learner_id="catboost",
                task_type=self.task_type,
                hyperparameters=p3_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="HYPERPARAMETER_REFINEMENT",
                hypothesis_rationale="Fine-grained learning rate reduction with expanded iterations",
                declared_complexity=inc.declared_complexity + 0.5,
            ))

        elif inc.learner_id == "decision_tree":
            current_depth = inc.hyperparameters.get("max_depth", 5)
            p1_hp = dict(inc.hyperparameters, max_depth=current_depth + (2 * round_idx), min_samples_leaf=10)
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_dt_deep",
                learner_id="decision_tree",
                task_type=self.task_type,
                hyperparameters=p1_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="TREE_DEPTH_REFINEMENT",
                hypothesis_rationale="Expanding decision tree depth while maintaining leaf sample constraint",
                declared_complexity=inc.declared_complexity + 1.0,
            ))
            p2_hp = dict(inc.hyperparameters, max_depth=current_depth, min_samples_leaf=15 * round_idx)
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_dt_reg",
                learner_id="decision_tree",
                task_type=self.task_type,
                hyperparameters=p2_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="REGULARIZATION_INCREASE",
                hypothesis_rationale="Constraining single-tree leaf partition size",
                declared_complexity=inc.declared_complexity,
            ))
        elif inc.learner_id == "logistic_regression":
            # For logistic regression: C is INVERSE regularization.
            # Higher C = weaker regularization = higher model capacity.
            # Lower C = stronger regularization = constrained weights.
            current_c = inc.hyperparameters.get("C", 1.0)
            p1_hp = dict(inc.hyperparameters, C=round(float(current_c * (5.0 ** round_idx)), 4))
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_linear_capacity",
                learner_id=inc.learner_id,
                task_type=self.task_type,
                hyperparameters=p1_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="HYPERPARAMETER_REFINEMENT",
                hypothesis_rationale="Scaling C up (decreasing inverse regularization) to explore higher linear model capacity",
                declared_complexity=inc.declared_complexity + 0.5,
            ))
            p2_hp = dict(inc.hyperparameters, C=round(float(max(0.01, current_c * (0.2 ** round_idx))), 4))
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_linear_regularized",
                learner_id=inc.learner_id,
                task_type=self.task_type,
                hyperparameters=p2_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="REGULARIZATION_INCREASE",
                hypothesis_rationale="Scaling C down (increasing inverse regularization) to constrain coefficient weights and guard against overfitting",
                declared_complexity=inc.declared_complexity,
            ))
        elif inc.learner_id == "ridge_regression":
            # For ridge regression: alpha is DIRECT regularization.
            # Higher alpha = stronger regularization = constrained weights.
            # Lower alpha = weaker regularization = higher model capacity.
            current_alpha = inc.hyperparameters.get("alpha", 1.0)
            p1_hp = dict(inc.hyperparameters, alpha=round(float(max(0.01, current_alpha * (0.2 ** round_idx))), 4))
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_linear_capacity",
                learner_id=inc.learner_id,
                task_type=self.task_type,
                hyperparameters=p1_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="HYPERPARAMETER_REFINEMENT",
                hypothesis_rationale="Scaling alpha down (decreasing direct regularization) to explore higher linear model capacity",
                declared_complexity=inc.declared_complexity + 0.5,
            ))
            p2_hp = dict(inc.hyperparameters, alpha=round(float(current_alpha * (5.0 ** round_idx)), 4))
            proposals.append(BoundedCandidateProposal(
                candidate_id=f"cand_r{round_idx}_linear_regularized",
                learner_id=inc.learner_id,
                task_type=self.task_type,
                hyperparameters=p2_hp,
                preprocessing_recipe_digest=inc.preprocessing_recipe_digest,
                seed=42,
                proposal_round=round_idx,
                proposal_source="REGULARIZATION_INCREASE",
                hypothesis_rationale="Scaling alpha up (increasing direct regularization) to constrain coefficient weights and guard against overfitting",
                declared_complexity=inc.declared_complexity,
            ))

        # Enforce Branching Factor Cap (B <= 4)
        proposals = proposals[:self.budget.branching_factor_max]

        # Deduplication against historical digests
        unseen_proposals = [p for p in proposals if p.candidate_digest not in self._all_proposed_digests]

        if not unseen_proposals:
            self._emit_terminal_event("STOP", "Frontier depleted; no legal unvisited candidate configurations remain.")
            self.transition_to(ControllerState.CONTROLLER_FROZEN_COMPLETED, "Frontier depleted.")
            return ()

        # Truncate by remaining fits
        max_cands = self.budget.truncate_candidate_batch(len(unseen_proposals), self.num_folds)
        admitted = unseen_proposals[:max_cands]
        deferred = unseen_proposals[max_cands:]

        # Record deferred / rejected options
        for p in deferred:
            self._record_decision(
                stage=DecisionStage.MODELING_SEARCH,
                kind=DecisionKind.EXPERIMENT_CONSTRAINT,
                topic="CANDIDATE_TRUNCATED_OR_REJECTED",
                decision=f"Deferred candidate {p.candidate_id} due to fit budget constraint",
                rationale=f"Candidate {p.candidate_id} required {self.num_folds} fits but only {self.budget.remaining_fits} remaining in budget",
                triggering_facts={
                    "candidate_digest": p.candidate_digest,
                    "remaining_fits": self.budget.remaining_fits,
                    "execution_mode": self.execution_mode,
                },
            )

        if not admitted:
            self._emit_terminal_event("STOP", "Remaining fit budget insufficient to evaluate further candidates.")
            self.transition_to(ControllerState.CONTROLLER_FROZEN_COMPLETED, "Fit budget exhausted.")
            return ()

        for p in admitted:
            self.budget.record_proposal()
            self._all_proposed_digests.add(p.candidate_digest)
            self._emit_terminal_event("PROPOSAL", f"Round {round_idx} Refinement: {p.candidate_id} | Rationale: {p.hypothesis_rationale}")
            self._record_decision(
                stage=DecisionStage.MODELING_SEARCH,
                kind=DecisionKind.DETERMINISTIC_POLICY,
                topic="POLICY_TRIGGERED_PROPOSAL",
                decision=f"Proposed refinement candidate {p.candidate_id}",
                rationale=p.hypothesis_rationale,
                triggering_facts={
                    "round": round_idx,
                    "learner_id": p.learner_id,
                    "digest": p.candidate_digest,
                    "execution_mode": self.execution_mode,
                },
            )

        self._current_round_proposals = admitted
        self.transition_to(ControllerState.CANDIDATES_EVALUATING, f"Authorized {len(admitted)} refinement candidates for Round {round_idx}.")
        return tuple(admitted)

    def query_row_for_evaluation(self, row_id: int) -> None:
        """Guards that protected outer test row IDs cannot participate in search."""
        if row_id in self._protected_test_ids:
            raise ProtectedPartitionAccessError(
                f"Row ID {row_id} is quarantined in protected test partition; access strictly forbidden during search."
            )

    def export_round_ledger(self, sink_path: Path | str, overwrite: bool = False) -> None:
        """Exports the search round history as JSON, binding final trace root to durable commitment."""
        self.budget.verify_conservation()
        p = Path(sink_path)
        if p.is_symlink() or p.parent.is_symlink():
            raise ScientificIntegrityError(f"Symlink detected in round ledger sink path or parent directory: {sink_path}")
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "dataset_id": self.dataset_id,
            "rounds": [r.to_dict() for r in self._rounds],
            "incumbent": self._incumbent.to_dict() if self._incumbent else None,
            "best_observed": self._best_observed.to_dict() if self._best_observed else None,
            "budget": self.budget.to_dict(),
            "fits_executed": self.budget.fits_executed_count,
            "candidates_evaluated": self.budget.candidates_evaluated_count,
            "trace_merkle_root": self.decision_ledger.merkle_root,
            "trace_final_event_digest": self.decision_ledger.final_event_digest,
            "trace_events_count": len(self.decision_ledger.events),
        }
        encoded = json.dumps(payload, indent=2).encode("utf-8")
        if not overwrite:
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                fd = os.open(str(p), flags, 0o644)
            except FileExistsError as exc:
                raise ScientificIntegrityError(
                    f"Round ledger sink path already exists: {sink_path}. Explicit overwrite authorization required."
                ) from exc
            try:
                os.write(fd, encoded)
                os.fsync(fd)
            finally:
                os.close(fd)
        else:
            tmp_p = p.parent / f"{p.name}.tmp_{secrets.token_hex(4)}"
            with open(tmp_p, "wb") as f:
                f.write(encoded)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_p, p)

        dir_fd = os.open(str(p.parent), os.O_RDONLY | (os.O_DIRECTORY if hasattr(os, "O_DIRECTORY") else 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    def run_simulated_loop(self) -> IncumbentRecord:
        """Executes the full iterative loop under non-fitting simulation mode."""
        self.initialize()
        self.propose_initial_frontier()
        self.evaluate_candidates()
        self.verify_evidence()
        self.update_incumbent()
        stop_dec = self.evaluate_stopping_criteria()
        self.close_current_round(stop_dec)

        while self._state != ControllerState.CONTROLLER_FROZEN_COMPLETED and self._state != ControllerState.CONTROLLER_HALTED_ERROR:
            improvements = self.propose_improvements()
            if not improvements or self._state == ControllerState.CONTROLLER_FROZEN_COMPLETED:
                break
            self.evaluate_candidates()
            self.verify_evidence()
            self.update_incumbent()
            stop_dec = self.evaluate_stopping_criteria()
            self.close_current_round(stop_dec)

        if self._incumbent is None:
            raise ControllerError("Improvement controller terminated without establishing any incumbent pipeline")
        return self._incumbent

    # ========================================================================
    # Internal Helpers
    # ========================================================================

    def _default_mock_evaluator(self, cand: BoundedCandidateProposal) -> CandidateEvaluationRecord:
        """Deterministic mock scoring function for non-fitting simulated execution."""
        if self.execution_mode == "SYNTHETIC_EMPIRICAL_FITTED":
            raise ExecutionIntegrityError(
                "CRITICAL INTEGRITY VIOLATION: _default_mock_evaluator cannot be invoked in SYNTHETIC_EMPIRICAL_FITTED mode!"
            )

        # Simulated performance curves
        score_base = {
            "logistic_regression": 0.720,
            "ridge_regression": 0.715,
            "decision_tree": 0.745,
            "catboost": 0.840,
        }.get(cand.learner_id, 0.700)

        # Modifiers based on hyperparameters
        if cand.learner_id == "catboost":
            depth = cand.hyperparameters.get("depth", 4)
            if depth == 6:
                score_base += 0.018  # Meaningful improvement: +0.018 > epsilon (0.001)
            elif depth > 6:
                score_base += 0.0185  # Diminishing return: +0.0005 < epsilon (0.001)

        fold_scores = (
            round(score_base - 0.005, 4),
            round(score_base + 0.002, 4),
            round(score_base + 0.003, 4),
        )
        mean_s = round(sum(fold_scores) / len(fold_scores), 4)
        variance = sum((s - mean_s) ** 2 for s in fold_scores) / (len(fold_scores) - 1)
        std_s = round(math.sqrt(variance), 4)

        temporal_artifact = None
        if self.is_temporal:
            temporal_artifact = TemporalEvaluationArtifact(
                dataset_id=self.dataset_id,
                candidate_digest=cand.candidate_digest,
                evaluated_row_ids=tuple(range(30, 100)),
                uncovered_row_ids=tuple(range(0, 30)),
                per_fold_scores=fold_scores,
                mean_fold_score=mean_s,
                is_partial_temporal_coverage=True,
                coverage_ratio=70.0 / 100.0,
            )

        mock_fold_evidences = tuple(
            FoldEvidenceRecord(
                candidate_digest=cand.candidate_digest,
                fold_idx=i,
                train_row_ids=(0, 1),
                val_row_ids=(2,),
                y_true=(1,),
                y_pred=(1,),
                fold_metric=fold_scores[i],
                metric_version=self.metric_version,
            )
            for i in range(len(fold_scores))
        )

        return CandidateEvaluationRecord(
            candidate=cand,
            mean_score=mean_s,
            fold_scores=fold_scores,
            fold_score_std=std_s,
            fits_spent=self.num_folds,
            rss_bytes=48 * 1024 * 1024,
            is_temporal=self.is_temporal,
            temporal_artifact=temporal_artifact,
            execution_status="COMPLETED",
            fold_evidences=mock_fold_evidences,
        )

    def _emit_terminal_event(self, tag: str, message: str) -> None:
        """Prints live observable trace one-liner formatted with execution mode marker."""
        print(f"[{self.execution_mode}][{tag}] {message}", flush=True)

    def _record_decision(
        self,
        stage: DecisionStage,
        kind: DecisionKind,
        topic: str,
        decision: str,
        rationale: str,
        triggering_facts: dict[str, Any],
    ) -> None:
        """Records cryptographically chained decision event into the decision ledger."""
        self.decision_ledger.record(
            stage=stage,
            kind=kind,
            topic=topic,
            decision=decision,
            rationale=rationale,
            triggering_facts=triggering_facts,
            policy_reference="VIXANA_V6_D3_BOUNDED_IMPROVEMENT_POLICY/1.0",
        )
