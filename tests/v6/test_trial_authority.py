"""Tests for Vixana V6 SyntheticTrialAuthority.

STEP_ID: VIXANA_V6_D1_FIRST_EMPIRICAL_SYNTHETIC_FIT1
Verifies:
- Authentic token generation and signature verification.
- Forged signature rejection.
- Tampered payload rejection.
- Expired token rejection.
- Single-use consumption and replay prevention.
- Bound identity mismatches (fixture, split, candidate, learner, environment).
- Out-of-bounds limits rejection.
- Concurrent claim protection.
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import time
import pytest

from backend.automl.v6.trial_authority import (
    AUTHORIZED_FIXTURE_ID,
    AUTHORIZED_LEARNER_ID,
    AUTHORIZED_SCOPE,
    AUTHORIZED_STEP_ID,
    ExpiredTokenError,
    ForgedTokenError,
    MAX_AGGREGATE_MEMORY_BYTES,
    MAX_DEADLINE_SECONDS,
    MAX_FITS_PER_TRIAL,
    MAX_WORKER_MEMORY_BYTES,
    ScopeViolationError,
    SyntheticTrialAuthority,
    TokenReplayError,
)


@pytest.fixture
def authority() -> SyntheticTrialAuthority:
    auth = SyntheticTrialAuthority(is_test_instance=True)
    auth.reset_for_tests()
    return auth


def test_valid_token_issuance_and_consumption(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        authorized_learner_id="logistic_regression",
        environment_digest="env_12345",
        worker_request_digest="req_digest_001",
    )
    assert token.signature
    assert authority.verify_signature(token)
    assert not authority.is_consumed(token.token_id)

    # Valid consumption succeeds
    authority.validate_and_consume(
        token,
        trial_id="trial_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        learner_id="logistic_regression",
        environment_digest="env_12345",
        worker_request_digest="req_digest_001",
    )
    assert authority.is_consumed(token.token_id)


def test_empty_or_missing_worker_request_digest_fails_closed(authority: SyntheticTrialAuthority) -> None:
    # Empty string at issuance
    with pytest.raises(ScopeViolationError, match="worker_request_digest must be a non-empty canonical digest"):
        authority.issue_token(
            trial_id="trial_empty_req",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            worker_request_digest="",
        )

    # Whitespace at issuance
    with pytest.raises(ScopeViolationError, match="worker_request_digest must be a non-empty canonical digest"):
        authority.issue_token(
            trial_id="trial_ws_req",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            worker_request_digest="   ",
        )


def test_forged_token_signature_rejected(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_002",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        worker_request_digest="req_digest_002",
    )
    # Tamper with signature
    forged = dataclasses.replace(token, signature="bad_hex_signature_" + "0" * 48)
    assert not authority.verify_signature(forged)

    with pytest.raises(ForgedTokenError):
        authority.validate_and_consume(
            forged,
            trial_id="trial_002",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            worker_request_digest="req_digest_002",
        )


def test_tampered_payload_rejected(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_003",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        worker_request_digest="req_digest_003",
    )
    # Tamper with payload without updating signature
    tampered = dataclasses.replace(token, max_fits=2)
    with pytest.raises(ForgedTokenError):
        authority.validate_and_consume(
            tampered,
            trial_id="trial_003",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            worker_request_digest="req_digest_003",
        )


def test_expired_token_rejected(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_004",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        validity_seconds=0.01,
        worker_request_digest="req_digest_004",
    )
    time.sleep(0.05)
    with pytest.raises(ExpiredTokenError):
        authority.validate_and_consume(
            token,
            trial_id="trial_004",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            worker_request_digest="req_digest_004",
        )


def test_token_replay_rejected(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_005",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        worker_request_digest="req_digest_005",
    )
    authority.validate_and_consume(
        token,
        trial_id="trial_005",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        learner_id="logistic_regression",
        environment_digest="DEFAULT_ENV",
        worker_request_digest="req_digest_005",
    )
    # Replay attempt
    with pytest.raises(TokenReplayError):
        authority.validate_and_consume(
            token,
            trial_id="trial_005",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            worker_request_digest="req_digest_005",
        )


def test_bound_identity_mismatches_rejected(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_006",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_12345",
        split_digest="split_12345",
        candidate_digest="cand_12345",
        authorized_learner_id="logistic_regression",
        environment_digest="env_12345",
        worker_request_digest="req_digest_006",
    )
    # Mismatched candidate_digest
    with pytest.raises(ScopeViolationError, match="candidate_digest mismatch"):
        authority.validate_and_consume(
            token,
            trial_id="trial_006",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_DIFFERENT",
            learner_id="logistic_regression",
            environment_digest="env_12345",
            worker_request_digest="req_digest_006",
        )

    # Mismatched learner_id
    with pytest.raises(ScopeViolationError, match="learner_id mismatch"):
        authority.validate_and_consume(
            token,
            trial_id="trial_006",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            learner_id="ridge_regression",
            environment_digest="env_12345",
            worker_request_digest="req_digest_006",
        )

    # Mismatched worker_request_digest
    with pytest.raises(ScopeViolationError, match="worker_request_digest mismatch"):
        authority.validate_and_consume(
            token,
            trial_id="trial_006",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_12345",
            split_digest="split_12345",
            candidate_digest="cand_12345",
            learner_id="logistic_regression",
            environment_digest="env_12345",
            worker_request_digest="tampered_worker_request_digest",
        )


def test_excessive_limits_rejected_at_issuance(authority: SyntheticTrialAuthority) -> None:
    # Memory > 192 MiB
    with pytest.raises(ScopeViolationError):
        authority.issue_token(
            trial_id="trial_007",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="c",
            split_digest="s",
            candidate_digest="d",
            max_worker_memory_bytes=300 * 1024 * 1024,
            worker_request_digest="req_digest_007",
        )

    # Deadline > 15s
    with pytest.raises(ScopeViolationError):
        authority.issue_token(
            trial_id="trial_008",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="c",
            split_digest="s",
            candidate_digest="d",
            deadline_seconds=30.0,
            worker_request_digest="req_digest_008",
        )

    # max_fits > 1
    with pytest.raises(ScopeViolationError):
        authority.issue_token(
            trial_id="trial_009",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="c",
            split_digest="s",
            candidate_digest="d",
            max_fits=2,
            worker_request_digest="req_digest_009",
        )


def test_concurrent_consumption_claims_fail_closed(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_concurrent",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_c",
        split_digest="split_s",
        candidate_digest="cand_d",
        worker_request_digest="req_digest_concurrent",
    )

    successes = 0
    failures = 0

    def attempt() -> None:
        authority.validate_and_consume(
            token,
            trial_id="trial_concurrent",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_c",
            split_digest="split_s",
            candidate_digest="cand_d",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            worker_request_digest="req_digest_concurrent",
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(attempt) for _ in range(8)]
        for f in futures:
            try:
                f.result()
                successes += 1
            except TokenReplayError:
                failures += 1

    assert successes == 1
    assert failures == 7


def test_fold_idx_and_request_digest_binding(authority: SyntheticTrialAuthority) -> None:
    token = authority.issue_token(
        trial_id="trial_fold_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_c",
        split_digest="split_s",
        candidate_digest="cand_d",
        authorized_learner_id="decision_tree",
        fold_idx=1,
        worker_request_digest="req_digest_12345",
    )
    assert token.fold_idx == 1
    assert token.worker_request_digest == "req_digest_12345"
    assert token.authorized_learner_id == "decision_tree"

    # Mismatched fold_idx
    with pytest.raises(ScopeViolationError, match="fold_idx mismatch"):
        authority.validate_and_consume(
            token,
            trial_id="trial_fold_001",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_c",
            split_digest="split_s",
            candidate_digest="cand_d",
            learner_id="decision_tree",
            environment_digest="DEFAULT_ENV",
            fold_idx=0,
            worker_request_digest="req_digest_12345",
        )

    # Mismatched worker_request_digest
    with pytest.raises(ScopeViolationError, match="worker_request_digest mismatch"):
        authority.validate_and_consume(
            token,
            trial_id="trial_fold_001",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_c",
            split_digest="split_s",
            candidate_digest="cand_d",
            learner_id="decision_tree",
            environment_digest="DEFAULT_ENV",
            fold_idx=1,
            worker_request_digest="req_digest_DIFFERENT",
        )

    # Correct parameters succeed
    authority.validate_and_consume(
        token,
        trial_id="trial_fold_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_c",
        split_digest="split_s",
        candidate_digest="cand_d",
        learner_id="decision_tree",
        environment_digest="DEFAULT_ENV",
        fold_idx=1,
        worker_request_digest="req_digest_12345",
    )


def test_experiment_budget_limit_enforced(authority: SyntheticTrialAuthority) -> None:
    from backend.automl.v6.trial_authority import MAX_EXPERIMENT_FITS_BY_STEP, AUTHORIZED_STEP_ID
    step_limit = MAX_EXPERIMENT_FITS_BY_STEP.get(AUTHORIZED_STEP_ID, 24)
    tokens = []
    for i in range(step_limit):
        cand_id = f"cand_test_{i // 3}"
        fold_idx = i % 3
        tok = authority.issue_token(
            trial_id=f"trial_{cand_id}_f{fold_idx}",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_c",
            split_digest="split_s",
            candidate_digest=cand_id,
            authorized_learner_id="logistic_regression",
            fold_idx=fold_idx,
            worker_request_digest=f"req_{cand_id}_f{fold_idx}",
        )
        tokens.append(tok)

    for t in tokens:
        authority.validate_and_consume(
            t,
            trial_id=t.trial_id,
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_c",
            split_digest="split_s",
            candidate_digest=t.candidate_digest,
            learner_id=t.authorized_learner_id,
            environment_digest="DEFAULT_ENV",
            fold_idx=t.fold_idx,
            worker_request_digest=f"req_{t.candidate_digest}_f{t.fold_idx}",
        )

    # Next fit beyond step_limit fails closed
    extra_token = authority.issue_token(
        trial_id=f"trial_extra_{step_limit + 1}",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_c",
        split_digest="split_s",
        candidate_digest="cand_extra_overflow",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="req_extra_overflow",
    )
    with pytest.raises(ScopeViolationError, match="Experiment fit budget exceeded"):
        authority.validate_and_consume(
            extra_token,
            trial_id=f"trial_extra_{step_limit + 1}",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_c",
            split_digest="split_s",
            candidate_digest="cand_extra_overflow",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            fold_idx=0,
            worker_request_digest="req_extra_overflow",
        )


def test_nonlinear_interaction_fixture_authorized(authority: SyntheticTrialAuthority) -> None:
    tok = authority.issue_token(
        trial_id="trial_nli_001",
        fixture_id="VIXANA_TRUSTED_FIXTURE_NONLINEAR_INTERACTION_V1",
        content_commitment="comm_nli",
        split_digest="split_nli",
        candidate_digest="cand_nli",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="req_nli_001",
    )
    assert authority.verify_signature(tok)
    authority.validate_and_consume(
        tok,
        trial_id="trial_nli_001",
        fixture_id="VIXANA_TRUSTED_FIXTURE_NONLINEAR_INTERACTION_V1",
        content_commitment="comm_nli",
        split_digest="split_nli",
        candidate_digest="cand_nli",
        learner_id="logistic_regression",
        environment_digest="DEFAULT_ENV",
        fold_idx=0,
        worker_request_digest="req_nli_001",
    )
    assert authority.is_consumed(tok.token_id)


def test_linear_additive_fixture_authorized(authority: SyntheticTrialAuthority) -> None:
    """Verifies that the D2 linear additive fixture is authorized for trial execution."""
    tok = authority.issue_token(
        trial_id="trial_lin_001",
        fixture_id="VIXANA_TRUSTED_FIXTURE_LINEAR_ADDITIVE_V1",
        content_commitment="comm_lin",
        split_digest="split_lin",
        candidate_digest="cand_lin",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="req_lin_001",
    )
    assert authority.verify_signature(tok)
    authority.validate_and_consume(
        tok,
        trial_id="trial_lin_001",
        fixture_id="VIXANA_TRUSTED_FIXTURE_LINEAR_ADDITIVE_V1",
        content_commitment="comm_lin",
        split_digest="split_lin",
        candidate_digest="cand_lin",
        learner_id="logistic_regression",
        environment_digest="DEFAULT_ENV",
        fold_idx=0,
        worker_request_digest="req_lin_001",
    )
    assert authority.is_consumed(tok.token_id)


def test_corrupt_ledger_fails_closed(tmp_path) -> None:
    """Verifies that corrupted ledger files raise TrialAuthorityError and fail closed."""
    from backend.automl.v6.trial_authority import TrialAuthorityError

    ledger_file = tmp_path / "corrupted_ledger.json"
    ledger_file.write_text("{not valid json at all", encoding="utf-8")

    with pytest.raises(TrialAuthorityError, match="corrupted"):
        SyntheticTrialAuthority(ledger_path=ledger_file)


def test_invalid_schema_ledger_fails_closed(tmp_path) -> None:
    """Verifies that ledger files with invalid schema fail closed."""
    from backend.automl.v6.trial_authority import TrialAuthorityError

    ledger_file = tmp_path / "bad_schema_ledger.json"
    ledger_file.write_text('{"consumed": "not-a-list"}', encoding="utf-8")

    with pytest.raises(TrialAuthorityError, match="invalid schema"):
        SyntheticTrialAuthority(ledger_path=ledger_file)


def test_durable_ledger_persists_across_restarts(tmp_path) -> None:
    """Verifies that token consumption is durably recorded and prevents replay across supervisor restarts."""
    ledger_file = tmp_path / "durable_ledger.json"

    auth1 = SyntheticTrialAuthority(ledger_path=ledger_file)
    tok = auth1.issue_token(
        trial_id="trial_durable_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_dur",
        split_digest="split_dur",
        candidate_digest="cand_dur",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="req_dur_001",
    )
    auth1.validate_and_consume(
        tok,
        trial_id="trial_durable_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_dur",
        split_digest="split_dur",
        candidate_digest="cand_dur",
        learner_id="logistic_regression",
        environment_digest="DEFAULT_ENV",
        fold_idx=0,
        worker_request_digest="req_dur_001",
    )
    assert auth1.is_consumed(tok.token_id)

    # Supervisor restarts with fresh instance
    auth2 = SyntheticTrialAuthority(ledger_path=ledger_file)
    assert auth2.is_consumed(tok.token_id)

    # Replay on restarted supervisor fails closed
    with pytest.raises(TokenReplayError):
        auth2.validate_and_consume(
            tok,
            trial_id="trial_durable_001",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_dur",
            split_digest="split_dur",
            candidate_digest="cand_dur",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            fold_idx=0,
            worker_request_digest="req_dur_001",
        )


def test_unauthorized_reset_on_active_authority_fails_closed(tmp_path) -> None:
    """Verifies that calling reset_for_tests() on non-test authority instances fails closed."""
    from backend.automl.v6.trial_authority import GLOBAL_TRIAL_AUTHORITY, TrialAuthorityError

    # Global trial authority refuses reset
    with pytest.raises(TrialAuthorityError, match="strictly forbidden on non-isolated persistent authority"):
        GLOBAL_TRIAL_AUTHORITY.reset_for_tests()

    # Any instance with is_test_instance=False refuses reset
    auth = SyntheticTrialAuthority(ledger_path=tmp_path / "prod_ledger.json", is_test_instance=False)
    with pytest.raises(TrialAuthorityError, match="strictly forbidden on non-isolated persistent authority"):
        auth.reset_for_tests()


def test_symlink_key_path_fails_closed(tmp_path) -> None:
    """Verifies that an authority key pointing to a symlink fails closed."""
    from backend.automl.v6.trial_authority import TrialAuthorityError

    real_target = tmp_path / "real_key.bin"
    real_target.write_bytes(b"x" * 32)

    ledger_dir = tmp_path / "ledger_dir"
    ledger_dir.mkdir()
    symlink_key = ledger_dir / ".trial_authority.key"
    symlink_key.symlink_to(real_target)

    with pytest.raises(TrialAuthorityError, match="Symlink detected at authority key path"):
        SyntheticTrialAuthority(ledger_path=ledger_dir / "ledger.json", is_test_instance=True)


def test_symlink_ledger_path_fails_closed(tmp_path) -> None:
    """Verifies that a ledger path pointing to a symlink fails closed."""
    from backend.automl.v6.trial_authority import TrialAuthorityError

    real_target = tmp_path / "real_ledger.json"
    real_target.write_text('{"consumed": []}', encoding="utf-8")

    symlink_ledger = tmp_path / "symlink_ledger.json"
    symlink_ledger.symlink_to(real_target)

    with pytest.raises(TrialAuthorityError, match="Symlink detected at authority ledger path"):
        SyntheticTrialAuthority(ledger_path=symlink_ledger, is_test_instance=True)


def test_symlink_lock_path_fails_closed(tmp_path) -> None:
    """Verifies that a lock path pointing to a symlink fails closed."""
    from backend.automl.v6.trial_authority import TrialAuthorityError

    real_target = tmp_path / "real_lock"
    real_target.touch()

    ledger_file = tmp_path / "my_ledger.json"
    symlink_lock = tmp_path / "my_ledger.json.lock"
    symlink_lock.symlink_to(real_target)

    with pytest.raises(TrialAuthorityError, match="Symlink detected at authority lock path"):
        SyntheticTrialAuthority(ledger_path=ledger_file, is_test_instance=True)


def test_lock_file_never_unlinked_by_reset(tmp_path) -> None:
    """Verifies that reset_for_tests() never deletes the active lock file."""
    ledger_file = tmp_path / "test_ledger.json"
    auth = SyntheticTrialAuthority(ledger_path=ledger_file, is_test_instance=True)
    lock_file = tmp_path / "test_ledger.json.lock"
    assert lock_file.exists()

    auth.reset_for_tests()
    # Lock file must remain present on disk to avoid races with concurrent processes!
    assert lock_file.exists()


def test_concurrent_issuers_and_consumers(tmp_path) -> None:
    """Verifies thread-safe and process-safe atomic consumption under concurrent claims."""
    ledger_file = tmp_path / "concurrent_ledger.json"
    auth = SyntheticTrialAuthority(ledger_path=ledger_file, is_test_instance=True)

    tokens = [
        auth.issue_token(
            trial_id=f"trial_conc_{i:03d}",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_conc",
            split_digest="split_conc",
            candidate_digest=f"cand_conc_{i:03d}",
            authorized_learner_id="logistic_regression",
            fold_idx=0,
            worker_request_digest=f"req_conc_{i:03d}",
        )
        for i in range(5)
    ]

    consumed_count = 0
    errors = []

    def consume(tok):
        try:
            auth.validate_and_consume(
                tok,
                trial_id=tok.trial_id,
                fixture_id=AUTHORIZED_FIXTURE_ID,
                content_commitment="comm_conc",
                split_digest="split_conc",
                candidate_digest=tok.candidate_digest,
                learner_id="logistic_regression",
                environment_digest="DEFAULT_ENV",
                fold_idx=0,
                worker_request_digest=tok.worker_request_digest,
            )
            return True
        except Exception as e:
            errors.append(e)
            return False

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(consume, tokens))

    assert sum(results) == 5
    assert len(errors) == 0


def test_step_fit_budget_overflow_fails_closed(tmp_path) -> None:
    """Verifies that exceeding the step fit budget fails closed."""
    from backend.automl.v6.trial_authority import MAX_EXPERIMENT_FITS_BY_STEP, ScopeViolationError

    ledger_file = tmp_path / "budget_overflow_ledger.json"
    auth = SyntheticTrialAuthority(ledger_path=ledger_file, is_test_instance=True)

    budget = MAX_EXPERIMENT_FITS_BY_STEP.get(AUTHORIZED_STEP_ID, 6)
    tokens = [
        auth.issue_token(
            trial_id=f"trial_budget_{i:03d}",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_b",
            split_digest="split_b",
            candidate_digest=f"cand_b_{i:03d}",
            authorized_learner_id="logistic_regression",
            fold_idx=0,
            worker_request_digest=f"req_b_{i:03d}",
        )
        for i in range(budget + 1)
    ]

    for tok in tokens[:budget]:
        auth.validate_and_consume(
            tok,
            trial_id=tok.trial_id,
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_b",
            split_digest="split_b",
            candidate_digest=tok.candidate_digest,
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            fold_idx=0,
            worker_request_digest=tok.worker_request_digest,
        )

    # (budget + 1)-th fit exceeds authorized budget
    with pytest.raises(ScopeViolationError, match="Experiment fit budget exceeded for step"):
        auth.validate_and_consume(
            tokens[budget],
            trial_id=tokens[budget].trial_id,
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_b",
            split_digest="split_b",
            candidate_digest=tokens[budget].candidate_digest,
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            fold_idx=0,
            worker_request_digest=tokens[budget].worker_request_digest,
        )


def test_preserves_historical_records_from_previous_step(tmp_path) -> None:
    """Verifies that historical records from D2 are preserved and not replayed."""
    ledger_file = tmp_path / "historical_ledger.json"
    import json

    # Pre-populate with D2 historical record
    historical_record = {
        "consumed": [
            {
                "token_id": "tok_historical_d2_001",
                "trial_id": "trial_d2_hist_001",
                "step_id": "VIXANA_V6_D2_DETERMINISTIC_ENGINE_QUALIFICATION1",
                "consumed_at": 1791800000.0,
                "candidate_digest": "cand_d2_hist",
                "fold_idx": 0,
                "worker_request_digest": "req_d2_hist",
                "fixture_id": "VIXANA_TRUSTED_FIXTURE_LINEAR_ADDITIVE_V1",
            }
        ]
    }
    ledger_file.write_text(json.dumps(historical_record), encoding="utf-8")

    auth = SyntheticTrialAuthority(ledger_path=ledger_file, is_test_instance=True)
    assert auth.is_consumed("tok_historical_d2_001")

    # Issue a token for the current step and consume it
    tok = auth.issue_token(
        trial_id="trial_current_001",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_c",
        split_digest="split_c",
        candidate_digest="cand_c",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="req_c_001",
    )
    auth.validate_and_consume(
        tok,
        trial_id=tok.trial_id,
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_c",
        split_digest="split_c",
        candidate_digest="cand_c",
        learner_id="logistic_regression",
        environment_digest="DEFAULT_ENV",
        fold_idx=0,
        worker_request_digest="req_c_001",
    )

    # Reload from disk: both historical and current records exist
    auth2 = SyntheticTrialAuthority(ledger_path=ledger_file, is_test_instance=True)
    assert auth2.is_consumed("tok_historical_d2_001")
    assert auth2.is_consumed(tok.token_id)


def test_tabular_mixed_fixture_authorized() -> None:
    """Verifies that the new tabular mixed fixture is authorized in trial authority."""
    from backend.automl.v6.trial_authority import AUTHORIZED_FIXTURE_IDS
    assert "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1" in AUTHORIZED_FIXTURE_IDS

