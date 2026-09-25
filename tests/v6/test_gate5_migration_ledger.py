from __future__ import annotations

from backend.automl.v6.gate5_types import (
    InFlightRule,
    MigrationPolicy,
    MigrationPolicyAction,
    PolicyActivationCapability,
    RolloutState,
)
from backend.automl.v6.migration import MigrationAdmissionAuthority
from backend.automl.v6.migration_ledger import MigrationEventLedger


def _capability(
    authority: MigrationAdmissionAuthority,
    proposed: MigrationPolicy,
    suffix: str = "test",
):
    return PolicyActivationCapability(
        capability_id=f"migration_capability_{suffix}",
        actor_identity="operator:test",
        issuer="gate5-scripted-test",
        allowed_actions=(MigrationPolicyAction.ROLLBACK,),
        expected_current_policy_identity=authority.policy.identity.value,
        proposed_policy_identity=proposed.identity.value,
        allowed_in_flight_rules=(InFlightRule.ALLOW_ADMITTED_TO_FINISH,),
        expected_next_sequence=authority.ledger.next_sequence,
        expected_previous_event_digest=authority.ledger.previous_digest,
        evidence_ref="test-evidence",
    )


def test_policy_activation_is_append_only_and_restart_reconstructable(tmp_path):
    root = tmp_path / "migration"
    initial = MigrationPolicy()
    first_ledger = MigrationEventLedger(
        root,
        clock=lambda: "2026-09-17T12:00:00Z",
    )
    authority = MigrationAdmissionAuthority(policy=initial, ledger=first_ledger)
    disabled = MigrationPolicy(
        rollout_state=RolloutState.V5_DEFAULT_V6_DISABLED,
        policy_version="1.0.1",
    )

    authority.activate_policy(
        disabled,
        capability=_capability(authority, disabled),
        action=MigrationPolicyAction.ROLLBACK,
        reason_code="ROLLBACK_TEST",
    )

    assert authority.policy == disabled
    assert first_ledger.events[-1].event_type.value == "POLICY_ACTIVATED"
    restarted = MigrationEventLedger(root)
    restored = restarted.replay_policy(initial)
    assert restored == disabled
    assert restarted.events[-1].digest == first_ledger.events[-1].digest


def test_ledger_rejects_tampered_event(tmp_path):
    root = tmp_path / "migration"
    ledger = MigrationEventLedger(root, clock=lambda: "2026-09-17T12:00:00Z")
    authority = MigrationAdmissionAuthority(ledger=ledger)
    authority.activate_policy(
        (disabled := MigrationPolicy(
            rollout_state=RolloutState.V5_DEFAULT_V6_DISABLED,
            policy_version="1.0.1",
        )),
        capability=_capability(authority, disabled, "tamper"),
        action=MigrationPolicyAction.ROLLBACK,
        reason_code="ROLLBACK_TEST",
    )
    path = next(root.glob("event_*.json"))
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("ROLLBACK_TEST", "FORGED_REASON"), encoding="utf-8")

    try:
        MigrationEventLedger(root)
    except ValueError as exc:
        assert "digest" in str(exc)
    else:
        raise AssertionError("tampered migration ledger was accepted")
