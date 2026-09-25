"""Fail-closed execution authorization for Vixana V6 workloads."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from .canonical import canonical_digest


AUTHORIZATION_SCHEMA_VERSION = "vixana.v6.execution-authorization/1.0"
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


class WorkloadKind(str, Enum):
    SCRIPTED_TEST = "SCRIPTED_TEST"
    REAL_FIT = "REAL_FIT"
    TRAINING_WORKER = "TRAINING_WORKER"
    BENCHMARK = "BENCHMARK"
    COMPARATIVE_EXPERIMENT = "COMPARATIVE_EXPERIMENT"
    LIVE_OLLAMA = "LIVE_OLLAMA"


MATERIAL_WORKLOADS = frozenset(
    {
        WorkloadKind.REAL_FIT,
        WorkloadKind.TRAINING_WORKER,
        WorkloadKind.BENCHMARK,
        WorkloadKind.COMPARATIVE_EXPERIMENT,
        WorkloadKind.LIVE_OLLAMA,
    }
)


class AuthorizationRefused(PermissionError):
    """Execution was refused before a protected workload could start."""

    reason_code = "V6_EXECUTION_NOT_AUTHORIZED"

    def __init__(self, workload: WorkloadKind, detail: str) -> None:
        super().__init__(f"{self.reason_code}: {workload.value}: {detail}")
        self.workload = workload
        self.detail = detail


@dataclass(frozen=True, slots=True)
class ExecutionAuthorization:
    authorization_id: str
    declared_run_id: str
    issuer: str
    scope_digest: str
    allowed_workloads: tuple[WorkloadKind, ...]
    user_authorized: bool
    evidence_ref: str
    schema_version: str = AUTHORIZATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.authorization_id.startswith("auth_v6_"):
            raise ValueError("V6 authorization IDs must start with auth_v6_")
        if not self.declared_run_id.strip() or not self.issuer.strip():
            raise ValueError("authorization run and issuer are required")
        if _SHA256_RE.fullmatch(self.scope_digest) is None:
            raise ValueError("authorization scope_digest must be a SHA-256 digest")
        if not self.allowed_workloads:
            raise ValueError("authorization must name at least one workload")
        if len(set(self.allowed_workloads)) != len(self.allowed_workloads):
            raise ValueError("authorized workloads must be unique")
        if any(kind in MATERIAL_WORKLOADS for kind in self.allowed_workloads):
            if not self.user_authorized or not self.evidence_ref.strip():
                raise ValueError(
                    "material workloads require explicit user authorization evidence"
                )

    @classmethod
    def implementation_only(
        cls, *, authorization_id: str, declared_run_id: str, scope_digest: str
    ) -> "ExecutionAuthorization":
        """Create the only authorization used by ordinary Gate 1 tests."""

        return cls(
            authorization_id=authorization_id,
            declared_run_id=declared_run_id,
            issuer="vixana-v6-implementation",
            scope_digest=scope_digest,
            allowed_workloads=(WorkloadKind.SCRIPTED_TEST,),
            user_authorized=False,
            evidence_ref="implementation-authorization-only",
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    decision_id: str
    authorization_digest: str
    workload: WorkloadKind
    allowed: bool
    reason_code: str


class ExecutionGuard:
    """Validates authorization before fitting or dispatching protected work."""

    def require(
        self,
        workload: WorkloadKind,
        authorization: ExecutionAuthorization | None,
        *,
        run_id: str,
        scope_digest: str | None = None,
    ) -> AuthorizationDecision:
        if authorization is None:
            raise AuthorizationRefused(workload, "no authorization supplied")
        if authorization.declared_run_id != run_id:
            raise AuthorizationRefused(workload, "authorization belongs to another run")
        if scope_digest is not None and authorization.scope_digest != scope_digest:
            raise AuthorizationRefused(workload, "authorization scope digest does not match")
        if workload not in authorization.allowed_workloads:
            raise AuthorizationRefused(workload, "workload absent from declared scope")
        if workload in MATERIAL_WORKLOADS and not authorization.user_authorized:
            raise AuthorizationRefused(workload, "explicit user authorization is absent")

        decision_payload = {
            "authorization_digest": authorization.digest,
            "run_id": run_id,
            "workload": workload.value,
            "allowed": True,
            "reason_code": "AUTHORIZED",
        }
        return AuthorizationDecision(
            decision_id=f"decision_{canonical_digest(decision_payload)[:20]}",
            authorization_digest=authorization.digest,
            workload=workload,
            allowed=True,
            reason_code="AUTHORIZED",
        )
