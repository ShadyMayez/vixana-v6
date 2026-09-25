from __future__ import annotations

import pytest

from backend.automl.v6.authorization import (
    AuthorizationRefused,
    ExecutionAuthorization,
    ExecutionGuard,
    WorkloadKind,
)
from backend.automl.v6.canonical import canonical_digest


def _implementation_authorization() -> ExecutionAuthorization:
    return ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate1",
        declared_run_id="run_v6_gate1",
        scope_digest=canonical_digest({"scope": "gate1"}),
    )


def test_implementation_authorization_allows_only_scripted_tests() -> None:
    authorization = _implementation_authorization()
    assert authorization.allowed_workloads == (WorkloadKind.SCRIPTED_TEST,)
    assert authorization.user_authorized is False

    with pytest.raises(AuthorizationRefused, match="REAL_FIT"):
        ExecutionGuard().require(
            WorkloadKind.REAL_FIT,
            authorization,
            run_id="run_v6_gate1",
        )


def test_missing_or_wrong_scope_is_refused_before_work_starts() -> None:
    guard = ExecutionGuard()
    authorization = _implementation_authorization()

    with pytest.raises(AuthorizationRefused, match="no authorization"):
        guard.require(
            WorkloadKind.SCRIPTED_TEST,
            None,
            run_id="run_v6_gate1",
        )
    with pytest.raises(AuthorizationRefused, match="scope digest"):
        guard.require(
            WorkloadKind.SCRIPTED_TEST,
            authorization,
            run_id="run_v6_gate1",
            scope_digest=canonical_digest({"scope": "different"}),
        )


def test_material_authorization_requires_explicit_user_evidence() -> None:
    with pytest.raises(ValueError, match="explicit user authorization evidence"):
        ExecutionAuthorization(
            authorization_id="auth_v6_bad",
            declared_run_id="run_v6_gate1",
            issuer="implementation",
            scope_digest=canonical_digest({"scope": "bad"}),
            allowed_workloads=(WorkloadKind.BENCHMARK,),
            user_authorized=False,
            evidence_ref="",
        )


def test_authorization_scope_must_be_a_real_sha256_digest() -> None:
    with pytest.raises(ValueError, match="SHA-256 digest"):
        ExecutionAuthorization.implementation_only(
            authorization_id="auth_v6_bad_digest",
            declared_run_id="run_v6_gate1",
            scope_digest="z" * 64,
        )
