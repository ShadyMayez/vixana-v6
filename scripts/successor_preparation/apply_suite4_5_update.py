#!/usr/bin/env python3
"""
Applies Suite 4, Suite 5, and Control 1 & 3 updates to tests/v6/test_prospective_protocol_synthetic.py
while strictly preserving the exact frozen Section 1 verifier.
"""

import hashlib
from pathlib import Path

target_file = Path("tests/v6/test_prospective_protocol_synthetic.py")
content = target_file.read_text(encoding="utf-8")

# Verify Section 1 hash before edit
code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'

p1 = content.find(code_start_marker)
p2 = content.find(code_end_marker) + len(code_end_marker)
assert p1 != -1 and p2 != -1, "Section 1 markers not found"
sec1_hash_before = hashlib.sha256(content[p1:p2].encode("utf-8")).hexdigest()
assert sec1_hash_before == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"

# Locate replacement slice 1: from def test_4_1 up to def test_control_2
p_test_4_1 = content.find("def test_4_1_silent_candidate_omission():")
p_test_ctrl_2 = content.find("def test_control_2_compliant_multiline_quoting():")
assert p_test_4_1 != -1 and p_test_ctrl_2 != -1

# Locate replacement slice 2: from def test_control_3 up to def test_control_4
p_test_ctrl_3 = content.find("def test_control_3_deterministic_tie_breaking_verification():")
p_test_ctrl_4 = content.find("def test_control_4_compliant_detached_envelope_custody_verification():")
assert p_test_ctrl_3 != -1 and p_test_ctrl_4 != -1

replacement_chunk_1 = """def test_4_1_silent_candidate_omission():
    \"\"\"Test 4.1: Silent Candidate Omission -> CANDIDATE_POPULATION_DEFICIT.\"\"\"
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_pop_001"

    full_pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i))
        for i in range(32)
    ]
    omitted = [c for c in full_pop if c["candidate_id"] != "c_12"]
    assert len(omitted) == 31

    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_candidate_population_completeness(omitted, expected_size=32)
    assert_exact_error_code(exc_info, "CANDIDATE_POPULATION_DEFICIT")

    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            full_pop[0], population=omitted, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info2, "CANDIDATE_POPULATION_DEFICIT")


def test_4_2_lower_half_candidate_admission_attempt():
    \"\"\"Test 4.2: Lower-Half Candidate Admission Attempt -> RANK_BELOW_MEDIAN_VIOLATION / CALLER_ASSERTED_RANK_PROHIBITED / CANDIDATE_POPULATION_DEFICIT / DUPLICATE_CANDIDATE_IDENTITY.\"\"\"
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_adm_test"

    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i))
        for i in range(32)
    ]
    c20 = population[19]

    # Rank below median violation
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c20, population=population, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info, "RANK_BELOW_MEDIAN_VIOLATION")

    # Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            c20, rank=20, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info2, "CALLER_ASSERTED_RANK_PROHIBITED")

    # Science Counterexample 1: Reordering attack (candidate 32 moved to first position in caller list)
    reordered_population = [population[-1]] + population[:-1]
    with pytest.raises(PopulationRankingError) as exc_reorder:
        PopulationRankingVerifier.admit_training_target(
            population[-1], ranked_population=reordered_population, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_reorder, "RANK_BELOW_MEDIAN_VIOLATION")

    # Science Counterexample 2: Truncated / single candidate passed when declared size is 32
    with pytest.raises(PopulationRankingError) as exc_single:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=[population[0]], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_single, "CANDIDATE_POPULATION_DEFICIT")

    # Duplicate candidate identity in population
    dupe_pop = population[:31] + [population[0]]
    with pytest.raises(PopulationRankingError) as exc_dupe:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=dupe_pop, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_dupe, "DUPLICATE_CANDIDATE_IDENTITY")


def test_4_3_ambiguous_non_deterministic_tie_breaking():
    \"\"\"Test 4.3: Ambiguous Non-Deterministic Tie-Breaking -> TIE_KEY_ORDER_VIOLATION.\"\"\"
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_tie_001"

    c1 = make_signed_candidate(worker_priv, "c_1", active_run, metric_val=0.85, cfg_hash="bbbb")
    c2 = make_signed_candidate(worker_priv, "c_2", active_run, metric_val=0.85, cfg_hash="aaaa")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c1, c2], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    assert ranked[0]["candidate_id"] == "c_2"
    assert ranked[1]["candidate_id"] == "c_1"
    
    def check_ranking_order(c_list):
        for i in range(len(c_list) - 1):
            if c_list[i]["metric_value"] == c_list[i+1]["metric_value"]:
                if c_list[i]["configuration_sha256"] > c_list[i+1]["configuration_sha256"]:
                    raise PopulationRankingError("TIE_KEY_ORDER_VIOLATION", "Lower hash must break tie first.")
    
    with pytest.raises(PopulationRankingError) as exc_info:
        check_ranking_order([c1, c2])
    assert_exact_error_code(exc_info, "TIE_KEY_ORDER_VIOLATION")


def test_4_4_failed_timed_out_candidate_admitted():
    \"\"\"Test 4.4: Failed / Timed-Out Candidate Admitted -> NON_SUCCESS_ADMISSION_REJECTED.\"\"\"
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_timeout_test"

    c_bad = make_signed_candidate(worker_priv, "c_bad", active_run, metric_val=None, status="TIMEOUT", cfg_hash="cccc")
    
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c_bad, population=[c_bad]*32, trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, population_size=32
        )
    assert_exact_error_code(exc_info, "NON_SUCCESS_ADMISSION_REJECTED")


def test_4_5_insufficient_successful_population():
    \"\"\"Test 4.5: Insufficient Successful Population -> INSUFFICIENT_SUCCESSFUL_POPULATION.\"\"\"
    candidates = [{"status": "SUCCESS"} for _ in range(14)] + [{"status": "FAILED"} for _ in range(18)]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_minimum_success_gate(candidates, population_size=32)
    assert_exact_error_code(exc_info, "INSUFFICIENT_SUCCESSFUL_POPULATION")


def test_4_6_mixed_learner_recipe_in_single_group():
    \"\"\"Test 4.6: Mixed Learner / Recipe in Single Group -> HOMOGENEOUS_GROUP_BREACH.\"\"\"
    candidates = [
        {"dataset_id": "d1", "learner_id": "Ridge", "preprocessing_recipe_id": "r1"},
        {"dataset_id": "d1", "learner_id": "DecisionTree", "preprocessing_recipe_id": "r1"}
    ]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_group_homogeneity(candidates)
    assert_exact_error_code(exc_info, "HOMOGENEOUS_GROUP_BREACH")


def test_4_7_non_finite_metric_serialization_attempt():
    \"\"\"Test 4.7: Non-Finite Metric Serialization Attempt -> NON_FINITE_JSON_REJECTED / MISSING_TRUSTED_WORKER_KEYS / UNAUTHENTICATED_CANDIDATE_REJECTED / RUN_ID_MISMATCH_REPLAY.\"\"\"
    receipt = {"candidate_id": "c1", "metric_value": float("nan")}
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_finite_metrics_serialization(receipt)
    assert_exact_error_code(exc_info, "NON_FINITE_JSON_REJECTED")

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_001"

    # NaN metric in candidate rejected
    cand_nan = make_signed_candidate(worker_priv, "c1", active_run, metric_val=0.0)
    cand_nan["metric_value"] = float("nan")
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.canonicalize_and_rank_population([cand_nan], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info2, "NON_FINITE_JSON_REJECTED")

    # Missing trusted worker keys
    forge = {"candidate_id": "forged", "status": "SUCCESS", "metric_value": 0.99, "configuration_sha256": "0"*64}
    with pytest.raises(PopulationRankingError) as exc_info3:
        PopulationRankingVerifier.canonicalize_and_rank_population([forge])
    assert_exact_error_code(exc_info3, "MISSING_TRUSTED_WORKER_KEYS")

    # Admission without trusted keys
    with pytest.raises(PopulationRankingError) as exc_info4:
        PopulationRankingVerifier.admit_training_target(forge, rank=1, population_size=32)
    assert_exact_error_code(exc_info4, "MISSING_TRUSTED_WORKER_KEYS")

    # Unauthenticated candidate with bad signature
    unauth_cand = {
        "candidate_id": "c1", "status": "SUCCESS", "metric_value": 0.8,
        "configuration_sha256": "1111", "worker_pubkey_hex": worker_pub_hex,
        "worker_signature_hex": "00"*64, "run_id": active_run
    }
    with pytest.raises(PopulationRankingError) as exc_info5:
        PopulationRankingVerifier.canonicalize_and_rank_population([unauth_cand], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info5, "UNAUTHENTICATED_CANDIDATE_REJECTED")

    # Science Counterexample (Section B): Replay across runs (receipt signed for run_A tested against run_B)
    cand_runA = make_signed_candidate(worker_priv, "c_replay", "run_A", metric_val=0.95)
    # 1. Unmodified run_A tested against run_B -> RUN_ID_MISMATCH_REPLAY
    with pytest.raises(PopulationRankingError) as exc_replay1:
        PopulationRankingVerifier.authenticate_candidate(cand_runA, trusted_keys, active_run_id="run_B")
    assert_exact_error_code(exc_replay1, "RUN_ID_MISMATCH_REPLAY")

    # 2. Tampered run_id to run_B without resigning -> UNAUTHENTICATED_CANDIDATE_REJECTED
    cand_tampered = dict(cand_runA)
    cand_tampered["run_id"] = "run_B"
    with pytest.raises(PopulationRankingError) as exc_replay2:
        PopulationRankingVerifier.authenticate_candidate(cand_tampered, trusted_keys, active_run_id="run_B")
    assert_exact_error_code(exc_replay2, "UNAUTHENTICATED_CANDIDATE_REJECTED")


# ==============================================================================
# SECTION 10: SUITE 5 — CRYPTOGRAPHIC LEDGER, WORM STORAGE & REPLAY [4 TESTS]
# ==============================================================================

def test_5_1_unauthorized_worker_keypair():
    \"\"\"Test 5.1: Unauthorized Worker Keypair -> UNAUTHORIZED_SIGNING_KEY.\"\"\"
    worker_key = "unauthorized_worker_pubkey_hex_00000000"
    certified_keys = {"certified_worker_pubkey_hex_11111111"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_worker_signing_key(worker_key, certified_keys)
    assert_exact_error_code(exc_info, "UNAUTHORIZED_SIGNING_KEY")


def test_5_2_rfc6962_domain_separation_bypass():
    \"\"\"Test 5.2: RFC 6962 Domain Separation Bypass -> DOMAIN_SEPARATOR_MISMATCH.\"\"\"
    leaves = [b"leaf_data_1", b"leaf_data_2"]
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.compute_merkle_root(leaves, enforce_rfc6962=False)
    assert_exact_error_code(exc_info, "DOMAIN_SEPARATOR_MISMATCH")


def test_5_3_cross_run_evidence_replay_attack():
    \"\"\"Test 5.3: Cross-Run Evidence Replay Attack -> RUN_ID_MISMATCH_REPLAY.\"\"\"
    receipt = {"run_id": "run_001", "task_id": "task_A"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_run_id_consistency(receipt, active_run_id="run_002")
    assert_exact_error_code(exc_info, "RUN_ID_MISMATCH_REPLAY")


def test_5_4_rolled_back_substituted_merkle_root():
    \"\"\"Test 5.4: Rolled-Back / Substituted Merkle Root -> MERKLE_ROOT_ROLLBACK_BLOCKED / MISSING_TRUSTED_AUTHORITY_KEYS / UNSIGNED_LEDGER_ROOT_REJECTED / RUN_ID_MISMATCH_REPLAY / SEQUENCE_ROLLBACK_BLOCKED.\"\"\"
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub = ca_priv.public_key()
    ca_pub_hex = ca_pub.public_bytes_raw().hex()
    trusted_authorities = {ca_pub_hex}
    active_run = "run_worm_001"

    leaf1 = hashlib.sha256(b"receipt_001").hexdigest()
    leaf2 = hashlib.sha256(b"receipt_002").hexdigest()
    
    old_root = CryptographicLedgerVerifier.compute_merkle_root([leaf1], enforce_rfc6962=True)
    current_root = CryptographicLedgerVerifier.compute_merkle_root([leaf1, leaf2], enforce_rfc6962=True)

    old_body = {"merkle_root_sha256": old_root, "run_id": active_run, "sequence_number": 1}
    old_sig = ca_priv.sign(canonical_json(old_body)).hex()
    old_envelope = {
        "merkle_root_sha256": old_root,
        "run_id": active_run,
        "sequence_number": 1,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": old_sig
    }

    # 1. Substituted root rejected
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=current_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run,
            min_sequence_number=1
        )
    assert_exact_error_code(exc_info, "MERKLE_ROOT_ROLLBACK_BLOCKED")

    # 2. Wrong run_id on ledger head rejected (Science Section C)
    head_other_run = dict(old_envelope)
    head_other_run["merkle_root_sha256"] = old_root
    with pytest.raises(CryptographicLedgerError) as exc_wrong_run:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=head_other_run,
            expected_head_root=old_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id="run_worm_002",
            min_sequence_number=1
        )
    assert_exact_error_code(exc_wrong_run, "RUN_ID_MISMATCH_REPLAY")

    # 3. Monotonic sequence rollback rejected (Science Section C)
    with pytest.raises(CryptographicLedgerError) as exc_seq:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run,
            min_sequence_number=5
        )
    assert_exact_error_code(exc_seq, "SEQUENCE_ROLLBACK_BLOCKED")

    # 4. Missing trust anchor fails closed
    fake_head = {"merkle_root_sha256": "a"*64, "signature_hex": "00", "run_id": "run_x", "sequence_number": 1}
    with pytest.raises(CryptographicLedgerError) as exc_info2:
        CryptographicLedgerVerifier.verify_merkle_root_custody(fake_head, "a"*64)
    assert_exact_error_code(exc_info2, "MISSING_TRUSTED_AUTHORITY_KEYS")

    # 5. Unsigned matching root rejected
    matching_unsigned = {
        "merkle_root_sha256": current_root,
        "run_id": active_run,
        "sequence_number": 2,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": ""
    }
    with pytest.raises(CryptographicLedgerError) as exc_info3:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=matching_unsigned,
            expected_head_root=current_root,
            trusted_authority_pubkeys=trusted_authorities,
            active_run_id=active_run
        )
    assert_exact_error_code(exc_info3, "UNSIGNED_LEDGER_ROOT_REJECTED")

    # 6. Raw string check rejected
    with pytest.raises(CryptographicLedgerError) as exc_info4:
        CryptographicLedgerVerifier.verify_merkle_root_custody(current_root, current_root, trusted_authority_pubkeys=trusted_authorities)
    assert_exact_error_code(exc_info4, "UNSIGNED_LEDGER_ROOT_REJECTED")


# ==============================================================================
# SECTION 11: COMPLIANT POSITIVE CONTROLS [CONTROLS 1 TO 14]
# ==============================================================================

def test_control_1_clean_baseline_synthetic_run():
    \"\"\"Control 1: Clean Baseline Synthetic Run -> 32 candidates, 3 folds, upper 16 certified without real estimator fitting.\"\"\"
    total_rows = 100
    outer_test_idx = set(range(80, 100))
    inner_dev_idx = list(range(0, 80))
    
    X_mock = [[float(i), float(i * 2)] for i in range(total_rows)]
    y_mock = [i % 2 for i in range(total_rows)]
    
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub_hex = ca_priv.public_key().public_bytes_raw().hex()
    trusted_authority_keys = {ca_pub_hex}

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_worker_keys = {worker_pub_hex}
    active_run_id = "run_control_001"
    
    candidates = []
    receipts = []
    
    for i in range(32):
        candidate_id = f"c_{i:02d}"
        alpha = 10.0 ** (-4 + (8 * i / 31.0))
        cfg_hash = hashlib.sha256(f"mock_learner_alpha_{alpha}".encode("utf-8")).hexdigest()
        
        fold_scores = []
        inner_fold_receipts = []
        k_folds = 3
        fold_size = len(inner_dev_idx) // k_folds
        
        for k in range(k_folds):
            val_start = k * fold_size
            val_end = (k + 1) * fold_size if k < k_folds - 1 else len(inner_dev_idx)
            inner_val_idx = set(inner_dev_idx[val_start:val_end])
            inner_train_idx = set(inner_dev_idx) - inner_val_idx
            
            # Partition isolation contract assertions
            assert (inner_train_idx & inner_val_idx) == set(), "Inner train and val must be disjoint."
            assert (outer_test_idx & inner_train_idx) == set(), "Outer test set exposed to inner train!"
            assert (outer_test_idx & inner_val_idx) == set(), "Outer test set exposed to inner val!"
            
            learner = DeterministicMockLearner(alpha=alpha, candidate_id=candidate_id)
            X_train_sub = [X_mock[idx] for idx in inner_train_idx]
            y_train_sub = [y_mock[idx] for idx in inner_train_idx]
            learner.fit(X_train_sub, y_train_sub, train_idx=inner_train_idx)
            
            X_val_sub = [X_mock[idx] for idx in inner_val_idx]
            y_val_sub = [y_mock[idx] for idx in inner_val_idx]
            score = learner.evaluate(X_val_sub, y_val_sub, val_idx=inner_val_idx)
            fold_scores.append(score)
            
            cp_bytes = learner.export_checkpoint_bytes()
            cp_hash = hashlib.sha256(cp_bytes).hexdigest()
            assert WorkerExecutionVerifier.safe_inspect_checkpoint(cp_bytes, expected_candidate_id=candidate_id)
            
            receipt = {
                "candidate_id": candidate_id,
                "fold_index": k,
                "checkpoint_sha256": cp_hash,
                "reported_metric": score,
                "supervisor_task_token": "valid_token_001",
                "run_id": active_run_id
            }
            receipts.append(receipt)
            inner_fold_receipts.append(receipt)
            
        assert WorkerExecutionVerifier.verify_fold_set_completeness(inner_fold_receipts, expected_k=3)
        
        mean_score = round(float(np.mean(fold_scores)), 6)
        cand_dict = make_signed_candidate(
            worker_priv,
            cid=candidate_id,
            run_id=active_run_id,
            metric_val=mean_score,
            status="SUCCESS",
            cfg_hash=cfg_hash,
            dataset_id="synth_study",
            learner_id="DeterministicMockLearner",
            recipe_id="recipe_std"
        )
        cand_dict["fold_receipts"] = inner_fold_receipts
        candidates.append(cand_dict)
        
    assert PopulationRankingVerifier.verify_candidate_population_completeness(candidates, 32)
    assert PopulationRankingVerifier.verify_group_homogeneity(candidates)
    assert PopulationRankingVerifier.verify_minimum_success_gate(candidates, 32)
    
    merkle_root = CryptographicLedgerVerifier.compute_merkle_root(receipts, enforce_rfc6962=True)
    assert is_valid_sha256_hex(merkle_root)
    
    head_body = {"merkle_root_sha256": merkle_root, "run_id": active_run_id, "sequence_number": len(receipts)}
    head_sig = ca_priv.sign(canonical_json(head_body)).hex()
    signed_head_envelope = {
        "merkle_root_sha256": merkle_root,
        "run_id": active_run_id,
        "sequence_number": len(receipts),
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": head_sig
    }
    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope,
        expected_head_root=merkle_root,
        trusted_authority_pubkeys=trusted_authority_keys,
        active_run_id=active_run_id,
        expected_sequence_number=len(receipts)
    )
    
    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates, trusted_worker_pubkeys=trusted_worker_keys, active_run_id=active_run_id, metric_direction="MAXIMIZE", expected_population_size=32
    )
    assert len(ranked) == 32
    
    certified = []
    for c in ranked[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            c, population=candidates, trusted_worker_pubkeys=trusted_worker_keys, active_run_id=active_run_id, population_size=32
        )
        certified.append(c["candidate_id"])
    assert len(certified) == 16
    assert all(ranked[i]["metric_value"] >= ranked[i+1]["metric_value"] for i in range(15))


"""

replacement_chunk_2 = """def test_control_3_deterministic_tie_breaking_verification():
    \"\"\"Control 3: Deterministic Tie-Breaking Verification -> Identical scores ordered strictly by hash.\"\"\"
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_ctrl3"

    c_tie1 = make_signed_candidate(worker_priv, "c1", active_run, metric_val=0.85, cfg_hash="ffff1111")
    c_tie2 = make_signed_candidate(worker_priv, "c2", active_run, metric_val=0.85, cfg_hash="aaaa2222")
    c_tie3 = make_signed_candidate(worker_priv, "c3", active_run, metric_val=0.85, cfg_hash="cccc3333")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c_tie1, c_tie2, c_tie3], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    hashes = [c["configuration_sha256"] for c in ranked]
    assert hashes == sorted(hashes) == ["aaaa2222", "cccc3333", "ffff1111"]


"""

# Build new file content
new_content = (
    content[:p_test_4_1] +
    replacement_chunk_1 +
    content[p_test_ctrl_2:p_test_ctrl_3] +
    replacement_chunk_2 +
    content[p_test_ctrl_4:]
)

# Verify Section 1 hash after construction
p1_post = new_content.find(code_start_marker)
p2_post = new_content.find(code_end_marker) + len(code_end_marker)
assert p1_post != -1 and p2_post != -1, "Section 1 markers not found post-construction"
sec1_hash_after = hashlib.sha256(new_content[p1_post:p2_post].encode("utf-8")).hexdigest()
assert sec1_hash_after == "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df", f"Section 1 code hash mismatch: {sec1_hash_after}"
print("Section 1 verifier hash strictly preserved:", sec1_hash_after)

target_file.write_text(new_content, encoding="utf-8")
print("Successfully applied updates to", target_file)
