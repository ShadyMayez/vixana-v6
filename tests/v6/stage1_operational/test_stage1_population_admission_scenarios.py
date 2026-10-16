"""
Vixana V6 — Stage 1 Population Admission & Frozen Verifier Integration Scenarios
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_OPERATIONAL_TRUST_AND_CUSTODY_REMEDIATION1

Tests the 6 mandatory committed 32-candidate admission scenarios through
the frozen Gate 3 PopulationRankingVerifier without modifying any frozen contracts:

Scenario 1: 30 successes + 2 authenticated failures -> exactly 16 eligible
Scenario 2: 28 successes + 4 authenticated failures -> exactly 16 eligible
Scenario 3: 16 successes + 16 authenticated failures -> exactly 16 eligible
Scenario 4: 15 successes + 17 failures -> INSUFFICIENT_SUCCESSFUL_POPULATION
Scenario 5: Missing candidate identity or evidence -> fail-closed rejection
Scenario 6: Invalid signatures or conflicting metric direction -> fail-closed rejection
"""

import os
import sys
import hashlib
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from tests.v6.test_prospective_protocol_synthetic import (
    PopulationRankingVerifier,
    PopulationRankingError,
    CommittedRunContract,
    HostStateStore,
    HostTrustAnchor,
    make_signed_candidate,
    canonical_json
)
from backend.automl.v6.stage1_operational.hostd import canonical_json_bytes


@pytest.fixture(autouse=True)
def reset_host_trust():
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()
    yield
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()



def build_32_candidate_grid():
    return [
        {
            "candidate_id": f"c_{i:02d}",
            "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()
        }
        for i in range(32)
    ]


def build_sealed_contract_fixture(grid, worker_pubkeys, authority_priv, host_state, run_id="run_scenario_01", direction="MAXIMIZE"):
    auth_pub_hex = authority_priv.public_key().public_bytes_raw().hex()
    contract_payload = {
        "version": "vixana-run-contract/v1",
        "run_id": run_id,
        "dataset_id": "synth_ds_01",
        "group_id": "grp_stage1",
        "learner_id": "RidgeClassifier",
        "preprocessing_recipe_id": "recipe_std",
        "metric_name": "accuracy",
        "metric_direction": direction,
        "expected_population_size": 32,
        "minimum_success_threshold": 16,
        "candidate_grid": grid,
        "trusted_worker_pubkeys": sorted(list(worker_pubkeys))
    }
    # Sign canonical payload body (excluding authority_pubkey_hex and signature_hex)
    body_bytes = canonical_json(contract_payload)
    sig = authority_priv.sign(body_bytes).hex()
    contract_payload["authority_pubkey_hex"] = auth_pub_hex
    contract_payload["signature_hex"] = sig

    host_state.register_authority(auth_pub_hex)
    host_state.seal_run_contract(run_id, contract_payload)
    return contract_payload


def build_test_population(grid, worker_priv, run_id, num_success, num_failure):
    pop = []
    # Build successes
    for i in range(num_success):
        cid = grid[i]["candidate_id"]
        cfg_hash = grid[i]["configuration_sha256"]
        metric_val = round(0.95 - (i * 0.01), 4)
        c = make_signed_candidate(
            worker_priv=worker_priv,
            candidate_id=cid,
            run_id=run_id,
            metric_val=metric_val,
            cfg_hash=cfg_hash,
            dataset_id="synth_ds_01",
            group_id="grp_stage1",
            learner_id="RidgeClassifier",
            recipe_id="recipe_std",
            metric_name="accuracy",
            status="SUCCESS"
        )
        pop.append(c)

    # Build authenticated failures
    for j in range(num_failure):
        idx = num_success + j
        cid = grid[idx]["candidate_id"]
        cfg_hash = grid[idx]["configuration_sha256"]
        status = "TIMEOUT" if j % 2 == 0 else "FAILED"
        c = make_signed_candidate(
            worker_priv=worker_priv,
            candidate_id=cid,
            run_id=run_id,
            metric_val=None,
            cfg_hash=cfg_hash,
            dataset_id="synth_ds_01",
            group_id="grp_stage1",
            learner_id="RidgeClassifier",
            recipe_id="recipe_std",
            metric_name="accuracy",
            status=status
        )
        pop.append(c)

    return pop


# ============================================================================
# 6 MANDATORY COMMITTED ADMISSION SCENARIOS
# ============================================================================

def test_scenario_1_30_successes_2_authenticated_failures():
    """Scenario 1: 30 successes + 2 authenticated failures -> exactly 16 eligible under frozen verifier."""
    grid = build_32_candidate_grid()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)

    contract = build_sealed_contract_fixture(grid, {worker_pub_hex}, auth_priv, host_state, run_id="run_scen_01")
    pop = build_test_population(grid, worker_priv, "run_scen_01", num_success=30, num_failure=2)

    # 1. Canonicalize and rank via frozen verifier
    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates=pop,
        run_contract=contract,
        host_state=host_state
    )
    assert len(ranked) == 32

    # 2. Top 16 upper half admitted
    for rank_idx in range(16):
        target = ranked[rank_idx]
        admitted = PopulationRankingVerifier.admit_training_target(
            target_receipt=target,
            population=pop,
            run_contract=contract,
            host_state=host_state
        )
        assert admitted is True, f"Candidate at rank {rank_idx+1} failed admission"

    # 3. Lower half (ranks 17-30 successes + ranks 31-32 failures) strictly rejected
    for rank_idx in range(16, 30):
        target = ranked[rank_idx]
        with pytest.raises(PopulationRankingError) as exc_info:
            PopulationRankingVerifier.admit_training_target(
                target_receipt=target,
                population=pop,
                run_contract=contract,
                host_state=host_state
            )
        assert exc_info.value.code == "RANK_BELOW_MEDIAN_VIOLATION"

    for rank_idx in range(30, 32):
        target = ranked[rank_idx]
        with pytest.raises(PopulationRankingError) as exc_info:
            PopulationRankingVerifier.admit_training_target(
                target_receipt=target,
                population=pop,
                run_contract=contract,
                host_state=host_state
            )
        assert exc_info.value.code == "NON_SUCCESS_ADMISSION_REJECTED"


def test_scenario_2_28_successes_4_authenticated_failures():
    """Scenario 2: 28 successes + 4 authenticated failures -> exactly 16 eligible under frozen verifier."""
    grid = build_32_candidate_grid()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)

    contract = build_sealed_contract_fixture(grid, {worker_pub_hex}, auth_priv, host_state, run_id="run_scen_02")
    pop = build_test_population(grid, worker_priv, "run_scen_02", num_success=28, num_failure=4)

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates=pop,
        run_contract=contract,
        host_state=host_state
    )
    assert len(ranked) == 32

    # Exactly top 16 admitted
    for rank_idx in range(16):
        assert PopulationRankingVerifier.admit_training_target(
            target_receipt=ranked[rank_idx],
            population=pop,
            run_contract=contract,
            host_state=host_state
        ) is True

    # Ranks 17-28 rejected with RANK_BELOW_MEDIAN_VIOLATION
    for rank_idx in range(16, 28):
        with pytest.raises(PopulationRankingError) as exc_info:
            PopulationRankingVerifier.admit_training_target(
                target_receipt=ranked[rank_idx],
                population=pop,
                run_contract=contract,
                host_state=host_state
            )
        assert exc_info.value.code == "RANK_BELOW_MEDIAN_VIOLATION"


def test_scenario_3_16_successes_16_authenticated_failures():
    """Scenario 3: 16 successes + 16 authenticated failures -> exactly 16 eligible (boundary case)."""
    grid = build_32_candidate_grid()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)

    contract = build_sealed_contract_fixture(grid, {worker_pub_hex}, auth_priv, host_state, run_id="run_scen_03")
    pop = build_test_population(grid, worker_priv, "run_scen_03", num_success=16, num_failure=16)

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates=pop,
        run_contract=contract,
        host_state=host_state
    )
    assert len(ranked) == 32

    # All 16 successes admitted
    for rank_idx in range(16):
        assert PopulationRankingVerifier.admit_training_target(
            target_receipt=ranked[rank_idx],
            population=pop,
            run_contract=contract,
            host_state=host_state
        ) is True

    # All 16 failures rejected with NON_SUCCESS_ADMISSION_REJECTED
    for rank_idx in range(16, 32):
        with pytest.raises(PopulationRankingError) as exc_info:
            PopulationRankingVerifier.admit_training_target(
                target_receipt=ranked[rank_idx],
                population=pop,
                run_contract=contract,
                host_state=host_state
            )
        assert exc_info.value.code == "NON_SUCCESS_ADMISSION_REJECTED"


def test_scenario_4_15_successes_17_failures_fails_closed():
    """Scenario 4: 15 successes + 17 failures -> INSUFFICIENT_SUCCESSFUL_POPULATION."""
    grid = build_32_candidate_grid()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)

    contract = build_sealed_contract_fixture(grid, {worker_pub_hex}, auth_priv, host_state, run_id="run_scen_04")
    pop = build_test_population(grid, worker_priv, "run_scen_04", num_success=15, num_failure=17)

    # Ranking must fail closed immediately
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.canonicalize_and_rank_population(
            candidates=pop,
            run_contract=contract,
            host_state=host_state
        )
    assert exc_info.value.code == "INSUFFICIENT_SUCCESSFUL_POPULATION"

    # Admission of top candidate also fails closed
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            target_receipt=pop[0],
            population=pop,
            run_contract=contract,
            host_state=host_state
        )
    assert exc_info.value.code == "INSUFFICIENT_SUCCESSFUL_POPULATION"


def test_scenario_5_missing_candidate_identity_or_evidence_fails_closed():
    """Scenario 5: Missing candidate identity or evidence -> fail-closed rejection."""
    grid = build_32_candidate_grid()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)

    contract = build_sealed_contract_fixture(grid, {worker_pub_hex}, auth_priv, host_state, run_id="run_scen_05")
    pop = build_test_population(grid, worker_priv, "run_scen_05", num_success=30, num_failure=2)

    # Case A: Omit one candidate (population deficit)
    incomplete_pop = pop[:-1]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.canonicalize_and_rank_population(
            candidates=incomplete_pop,
            run_contract=contract,
            host_state=host_state
        )
    assert exc_info.value.code == "CANDIDATE_POPULATION_DEFICIT"

    # Case B: Substitute an uncommitted alien candidate ID
    alien_pop = list(pop)
    alien_pop[31] = make_signed_candidate(
        worker_priv=worker_priv,
        candidate_id="c_alien_99",
        run_id="run_scen_05",
        metric_val=None,
        cfg_hash="aa"*32,
        dataset_id="synth_ds_01",
        group_id="grp_stage1",
        learner_id="RidgeClassifier",
        recipe_id="recipe_std",
        metric_name="accuracy",
        status="FAILED"
    )
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.canonicalize_and_rank_population(
            candidates=alien_pop,
            run_contract=contract,
            host_state=host_state
        )
    assert exc_info.value.code == "UNREGISTERED_CANDIDATE_GRID_REJECTED"


def test_scenario_6_invalid_signatures_or_conflicting_metric_direction_fails_closed():
    """Scenario 6: Invalid signatures or conflicting metric direction -> fail-closed rejection."""
    grid = build_32_candidate_grid()
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    auth_priv = ed25519.Ed25519PrivateKey.generate()
    auth_pub_hex = auth_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={auth_pub_hex}, privileged=True)

    contract = build_sealed_contract_fixture(grid, {worker_pub_hex}, auth_priv, host_state, run_id="run_scen_06", direction="MAXIMIZE")
    pop = build_test_population(grid, worker_priv, "run_scen_06", num_success=30, num_failure=2)

    # Case A: Tampered worker signature
    tampered_pop = list(pop)
    bad_cand = dict(tampered_pop[0])
    bad_cand["worker_signature_hex"] = "00" * 64
    tampered_pop[0] = bad_cand

    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.canonicalize_and_rank_population(
            candidates=tampered_pop,
            run_contract=contract,
            host_state=host_state
        )
    assert exc_info.value.code == "UNAUTHENTICATED_CANDIDATE_REJECTED"

    # Case B: Conflicting metric direction (caller asserts MINIMIZE on MAXIMIZE contract)
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.canonicalize_and_rank_population(
            candidates=pop,
            run_contract=contract,
            metric_direction="MINIMIZE",
            host_state=host_state
        )
    assert exc_info.value.code == "METRIC_DIRECTION_MUTATION_PROHIBITED"
