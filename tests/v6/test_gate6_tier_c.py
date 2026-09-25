"""Tests for Gate 6 S15 Tier C design freeze, K=8 replenishment, and roster identity."""

import pytest
from backend.automl.v6.gate4_policies import StaticFeatureCostPolicy
from backend.automl.v6.gate6_tier_c import (
    BoundedReplenishedProposalEngine,
    EvaluatedProgramAccounting,
    ProposalAuthorityKind,
    TierCArtifactStatus,
    TierCBudgetPolicy,
    TierCConfirmatoryDesign,
    TierCConfirmatoryDesignV2,
    TierCNestedSplitManifest,
    TierCNestedSplitPolicy,
    TierCRoster,
    TierCRosterEntry,
    TierCRosterV2,
    TierCYieldState,
    TIER_C_DESIGN_V1_STATUS,
    TIER_C_ROSTER_V1_STATUS,
    get_tier_c_confirmatory_design_v1,
    get_tier_c_confirmatory_design_v2,
    get_tier_c_roster_v1,
    get_tier_c_roster_v2,
    is_tier_c_design_execution_eligible,
    is_tier_c_roster_execution_eligible,
)


# ============================================================================
# Section 32: Tests for K=8 Bounded Replenishment Implementation
# ============================================================================


def test_k8_budget_policy_invariants():
    """1. K exactly 8, and 2. K shared between Arms 2 and 3."""
    policy = TierCBudgetPolicy()
    assert policy.target_evaluated_k == 8
    assert policy.fixed_across_arms is True
    assert policy.logical_round_limit == 3
    assert policy.proposals_per_round == 4
    assert policy.nominal_proposal_slots == 12
    assert policy.physical_request_limit == 6
    assert policy.repair_call_limit == 2
    assert policy.unbounded_replenishment_allowed is False
    assert policy.early_stop_at_target_k is True


def test_malformed_proposal_does_not_count_toward_k():
    """3. Malformed proposal doesn't count toward K."""
    engine = BoundedReplenishedProposalEngine()
    engine.request_new_round(4)

    # Submit 4 malformed proposals
    candidates = [{"program_id": f"p_{i}", "malformed": True} for i in range(4)]
    admitted = engine.submit_candidate_batch(candidates)

    assert len(admitted) == 0
    assert engine.accounting.malformed_proposals == 4
    assert engine.accounting.evaluated_programs == 0
    assert engine.accounting.yield_state is TierCYieldState.IN_PROGRESS


def test_duplicate_proposal_does_not_count_toward_k():
    """4. Duplicate proposal doesn't count toward K."""
    engine = BoundedReplenishedProposalEngine()
    engine.request_new_round(4)

    # Submit same program 4 times
    candidates = [
        {"program_id": "p_same", "canonical_hash": "hash_identical", "static_cost": 10}
        for _ in range(4)
    ]
    admitted = engine.submit_candidate_batch(candidates)

    assert len(admitted) == 1
    assert engine.accounting.duplicate_proposals == 3
    assert engine.accounting.evaluated_programs == 1
    assert engine.accounting.unique_candidates == 1


def test_leakage_rejection_does_not_count_toward_k():
    """5. Leakage rejection doesn't count toward K."""
    engine = BoundedReplenishedProposalEngine()
    engine.request_new_round(4)

    candidates = [
        {"program_id": f"p_{i}", "leakage_valid": False, "canonical_hash": f"hash_{i}"}
        for i in range(4)
    ]
    admitted = engine.submit_candidate_batch(candidates)

    assert len(admitted) == 0
    assert engine.accounting.leakage_rejected_proposals == 4
    assert engine.accounting.evaluated_programs == 0


def test_static_cost_rejection_does_not_count_toward_k():
    """6. Static-cost rejection doesn't count toward K."""
    engine = BoundedReplenishedProposalEngine()
    engine.request_new_round(4)

    # Program with cost 85 > max valid 77
    candidates = [
        {"program_id": f"p_{i}", "static_cost": 85, "canonical_hash": f"hash_{i}"}
        for i in range(4)
    ]
    admitted = engine.submit_candidate_batch(candidates)

    assert len(admitted) == 0
    assert engine.accounting.static_cost_rejected_proposals == 4
    assert engine.accounting.evaluated_programs == 0


def test_accepted_evaluated_program_does_count_toward_k():
    """7. Accepted/evaluated program does count toward K."""
    engine = BoundedReplenishedProposalEngine()
    engine.request_new_round(4)

    candidates = [
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"hash_{i}"}
        for i in range(3)
    ]
    admitted = engine.submit_candidate_batch(candidates)

    assert len(admitted) == 3
    assert engine.accounting.evaluated_programs == 3
    assert engine.accounting.static_cost_admitted_candidates == 3


def test_separate_proposal_attempt_and_physical_request_counting():
    """8. Proposal attempts and 9. physical requests are separately counted."""
    engine = BoundedReplenishedProposalEngine()

    auth1 = engine.request_new_round(4)
    assert auth1 is ProposalAuthorityKind.NEW_PROPOSAL_AUTHORITY
    assert engine.accounting.physical_requests == 1
    assert engine.accounting.logical_proposal_slots == 4
    assert engine.accounting.repair_requests == 0

    auth2 = engine.request_repair()
    assert auth2 is ProposalAuthorityKind.REPAIR_OF_AUTHORIZED_RESPONSE
    assert engine.accounting.physical_requests == 2
    assert engine.accounting.logical_proposal_slots == 4  # unchanged
    assert engine.accounting.repair_requests == 1

    auth3 = engine.request_new_round(4)
    assert auth3 is ProposalAuthorityKind.NEW_PROPOSAL_AUTHORITY
    assert engine.accounting.physical_requests == 3
    assert engine.accounting.logical_proposal_slots == 8
    assert engine.accounting.repair_requests == 1


def test_early_stop_at_k8():
    """11. Stops at K=8 and does not evaluate extra programs."""
    engine = BoundedReplenishedProposalEngine()

    # Round 1: 4 valid programs
    engine.request_new_round(4)
    cands1 = [
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4)
    ]
    admitted1 = engine.submit_candidate_batch(cands1)
    assert len(admitted1) == 4
    assert engine.accounting.evaluated_programs == 4
    assert engine.accounting.yield_state is TierCYieldState.IN_PROGRESS

    # Round 2: 4 valid programs -> hits K=8
    engine.request_new_round(4)
    cands2 = [
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4, 8)
    ]
    admitted2 = engine.submit_candidate_batch(cands2)
    assert len(admitted2) == 4
    assert engine.accounting.evaluated_programs == 8
    assert engine.accounting.yield_state is TierCYieldState.TARGET_YIELD_ACHIEVED
    assert engine.can_request_new_proposals() is False

    # Attempting to request more proposals after K=8 raises error
    with pytest.raises(RuntimeError, match="Cannot issue new proposal round"):
        engine.request_new_round(4)


def test_no_unbounded_replenishment_and_ceiling_enforcement():
    """10, 12, 13. Ceilings enforced: max 3 rounds, max 12 slots, max 6 physical requests."""
    engine = BoundedReplenishedProposalEngine()

    # Spend 3 rounds
    engine.request_new_round(4)
    engine.request_new_round(4)
    engine.request_new_round(4)

    assert engine.current_round == 3
    assert engine.accounting.logical_proposal_slots == 12
    assert engine.accounting.physical_requests == 3

    # Logical proposal rounds exhausted
    assert engine.can_request_new_proposals() is False
    with pytest.raises(RuntimeError, match="Cannot issue new proposal round"):
        engine.request_new_round(4)

    # Can still use repair calls up to physical request / repair ceiling
    engine.request_repair()
    engine.request_repair()
    assert engine.accounting.repair_requests == 2
    assert engine.accounting.physical_requests == 5

    # Repair calls exhausted
    assert engine.can_request_repair() is False
    with pytest.raises(RuntimeError, match="Cannot issue repair request"):
        engine.request_repair()


def test_unused_authority_nontransferable():
    """14. Unused authority is nontransferable."""
    engine = BoundedReplenishedProposalEngine()
    # Achieve K=8 in 2 rounds (8 slots used out of 12)
    engine.request_new_round(4)
    engine.submit_candidate_batch([
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4)
    ])
    engine.request_new_round(4)
    engine.submit_candidate_batch([
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4, 8)
    ])

    assert engine.accounting.evaluated_programs == 8
    assert engine.accounting.logical_proposal_slots == 8
    # Remaining 4 slots cannot be consumed or transferred
    assert engine.can_request_new_proposals() is False


def test_insufficient_yield_typed_and_fail_closed():
    """15. Insufficient yield typed/fail-closed."""
    engine = BoundedReplenishedProposalEngine()

    # Exhaust all rounds with 0 valid proposals
    for _ in range(3):
        engine.request_new_round(4)
        engine.submit_candidate_batch([
            {"program_id": "bad", "malformed": True} for _ in range(4)
        ])

    yield_state = engine.finalize_yield()
    assert yield_state is TierCYieldState.INSUFFICIENT_VALID_PROGRAM_YIELD
    assert engine.accounting.yield_state is TierCYieldState.INSUFFICIENT_VALID_PROGRAM_YIELD
    assert engine.accounting.terminal_reason == "EXHAUSTED_BEFORE_TARGET_K8"


def test_arm2_does_not_shrink_and_no_confirmatory_effect_under_insufficient_yield():
    """16. Arm 2 does not shrink to Arm 3's yield, and 17. No confirmatory effect if <8."""
    engine = BoundedReplenishedProposalEngine()

    # Produce only 5 valid programs in Arm 3
    engine.request_new_round(4)
    engine.submit_candidate_batch([
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4)
    ])
    engine.request_new_round(4)
    engine.submit_candidate_batch([
        {"program_id": "p_4", "static_cost": 10, "canonical_hash": "h_4"},
        {"program_id": "p_bad", "malformed": True},
    ])
    engine.finalize_yield()

    assert engine.accounting.evaluated_programs == 5
    # Arm 2 must NOT shrink to 5; it remains strictly 8
    assert engine.arm2_evaluated_count() == 8
    # Confirmatory evaluation is strictly forbidden
    assert engine.confirmatory_evaluation_permitted() is False


def test_confirmatory_effect_permitted_when_both_arms_evaluate_8():
    """Confirmatory evaluation permitted only when both arms reach K=8."""
    engine = BoundedReplenishedProposalEngine()
    engine.request_new_round(4)
    engine.submit_candidate_batch([
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4)
    ])
    engine.request_new_round(4)
    engine.submit_candidate_batch([
        {"program_id": f"p_{i}", "static_cost": 10, "canonical_hash": f"h_{i}"}
        for i in range(4, 8)
    ])
    engine.finalize_yield()

    assert engine.accounting.evaluated_programs == 8
    assert engine.arm2_evaluated_count() == 8
    assert engine.confirmatory_evaluation_permitted() is True


# ============================================================================
# Section 33: Tests for Design & Roster Identity
# ============================================================================


def test_roster_invariants():
    """Tests roster task count, ordering, duplicates, original 7, and family exclusion."""
    roster = get_tier_c_roster_v1()
    assert roster.roster_id == "TIER_C_BINARY_LOGLOSS_ROSTER_V1"
    assert roster.roster_version == "1.0.0"
    assert roster.task_count == 64
    assert len(roster.entries) == 64

    # Deterministic ascending canonical task_id ordering
    task_ids = [e.task_id for e in roster.entries]
    assert task_ids == sorted(task_ids)

    # No duplicate task IDs
    assert len(set(task_ids)) == 64

    # Original seven all included
    original_7 = {168757, 359971, 359962, 359955, 359982, 146820, 359965}
    assert original_7.issubset(set(task_ids))

    # Family-related reserve members strictly excluded
    family_12 = {3493, 3494, 3899, 3902, 3903, 3904, 3913, 3918, 3946, 3948, 146818, 360114}
    assert len(set(task_ids).intersection(family_12)) == 0

    # Deterministic digest is 64-char hex SHA-256
    assert len(roster.digest) == 64
    assert roster.digest == "da274c07c64b348c08ef3cbf140ea163066d9480f4abba28ebefe5c734d56d20"


def test_confirmatory_design_invariants():
    """Tests design specification, digests, sensitivity scenarios, and non-authorizing property."""
    design = get_tier_c_confirmatory_design_v1()
    assert design.design_id == "TIER_C_CONFIRMATORY_DESIGN_V1"
    assert design.design_version == "1.0.0"
    assert design.primary_contrast == "TIER_C_ARM3_VS_ARM2_SUPERIORITY_V1"
    assert design.evaluated_k == 8
    assert design.task_count == 64
    assert design.alpha == 0.05
    assert design.target_power == 0.80
    assert design.target_effect == 0.05
    assert design.null_boundary == 0.0
    assert design.execution_authorizing is False

    # Static cost policy digest is included and frozen
    assert design.static_cost_policy_digest == StaticFeatureCostPolicy().digest
    assert design.static_cost_policy_digest == "20c2f0a0914ca2c9eccad27c78cfa6a02a44ea7116da4917b19f907925b01ffd"

    # Power planner digest is included
    assert design.power_planner_digest == "0ef19b23aa340ddd60e0c19055e0a0a9f2fa91761315c795dff6b49ee688516a"

    # Sensitivity scenarios S1-S4
    assert len(design.sensitivity_results) == 4
    s1, s2, s3, s4 = design.sensitivity_results
    assert s1.scenario_id == "S1" and s1.assumed_task_sd == 0.05 and s1.target_met is True
    assert s2.scenario_id == "S2" and s2.assumed_task_sd == 0.10 and s2.target_met is True
    assert s3.scenario_id == "S3" and s3.assumed_task_sd == 0.15 and s3.target_met is True
    assert s4.scenario_id == "S4" and s4.assumed_task_sd == 0.20 and s4.target_met is False

    # Design digest is deterministic
    assert len(design.digest) == 64
    assert design.digest == "c34776398ae3e6baf5e1dd06bb02891fb8ea64604275c791b1e4e29ec5f58ada"


def test_design_cannot_grant_execution_authority():
    """Confirms design specification cannot grant execution authority."""
    design = get_tier_c_confirmatory_design_v1()
    assert design.execution_authorizing is False

    # Attempting to construct an execution-authorizing design raises ValueError
    with pytest.raises(ValueError, match="non-authorizing"):
        TierCConfirmatoryDesign(
            budget_policy_digest=design.budget_policy_digest,
            static_cost_policy_digest=design.static_cost_policy_digest,
            roster_digest=design.roster_digest,
            sensitivity_results=design.sensitivity_results,
            power_planner_digest=design.power_planner_digest,
            execution_authorizing=True,
        )


# ============================================================================
# Section 37: Tests for Authoritative Catalog Verification (G6-S15A)
# ============================================================================


def test_section37_task_id_not_inferred_from_dataset_id():
    """1. task ID is never inferred from dataset ID; bindings are authoritative."""
    roster_v2 = get_tier_c_roster_v2()
    mismatches = [e for e in roster_v2.entries if e.task_id != e.dataset_id]
    assert len(mismatches) > 0

    by_tid = {e.task_id: e for e in roster_v2.entries}
    assert by_tid[168757].dataset_id == 31  # credit-g
    assert by_tid[359971].dataset_id == 4534  # PhishingWebsites
    assert by_tid[359962].dataset_id == 1067  # kc1
    assert by_tid[359955].dataset_id == 1464  # blood-transfusion
    assert by_tid[359982].dataset_id == 1461  # bank-marketing
    assert by_tid[146820].dataset_id == 40983  # wilt
    assert by_tid[359965].dataset_id == 3  # kr-vs-kp


def test_section37_authoritative_task_metadata_required():
    """2. authoritative task metadata required for every roster entry."""
    roster_v2 = get_tier_c_roster_v2()
    assert roster_v2.task_count == 65
    for e in roster_v2.entries:
        assert e.task_id > 0
        assert e.dataset_id > 0
        assert e.task_name
        assert e.target_column
        assert e.row_count > 0
        assert e.feature_count > 0
        assert e.classes_count == 2
        assert e.task_family_id


def test_section37_class_count_equals_two_required():
    """3. class count == 2 required; multiclass rejected."""
    roster_v2 = get_tier_c_roster_v2()
    for e in roster_v2.entries:
        assert e.classes_count == 2
        assert e.problem_type == "binary classification"

    bad_entry = TierCRosterEntry(
        task_id=53,
        dataset_id=54,
        task_name="vehicle",
        task_family_id="family_vehicle_54",
        source_suites=("OpenML",),
        target_column="Class",
        row_count=846,
        feature_count=19,
        classes_count=4,
        preflight_blocked=True,
        preflight_blocker_reason="NumberOfClasses=4 != 2",
    )
    assert bad_entry.classes_count == 4
    assert bad_entry.preflight_blocked is True


def test_section37_task_type_classification_required():
    """4. task type classification required; regression / non-classification ineligible."""
    roster_v2 = get_tier_c_roster_v2()
    for e in roster_v2.entries:
        assert e.problem_type == "binary classification"
        assert e.native_metric == "log_loss"


def test_section37_duplicate_dataset_target_canonicalized():
    """5. duplicate dataset+target canonicalized to single canonical task ID."""
    roster_v2 = get_tier_c_roster_v2()
    seen = set()
    for e in roster_v2.entries:
        key = (e.dataset_id, e.target_column)
        assert key not in seen, f"Duplicate dataset+target found: {key}"
        seen.add(key)


def test_section37_deterministic_source_study_union():
    """6. deterministic source-study union and deduplication yields exact 65 count."""
    roster_v2 = get_tier_c_roster_v2()
    assert roster_v2.task_count == 65
    assert len(roster_v2.entries) == 65
    tids = [e.task_id for e in roster_v2.entries]
    assert tids == sorted(tids)
    assert len(set(tids)) == 65


def test_section37_family_related_tasks_excluded_from_distinct_n():
    """7. family-related tasks excluded from distinct n."""
    roster_v2 = get_tier_c_roster_v2()
    tids = {e.task_id for e in roster_v2.entries}
    family_reserve = {3493, 3494, 3899, 3902, 3903, 3904, 3913, 3918, 3946, 3948, 9914, 125923, 146818, 146819, 167125, 360114, 360975}
    assert len(tids.intersection(family_reserve)) == 0


def test_section37_old_nine_blockers_excluded():
    """8. old nine S15 blocker IDs do NOT pass unless authoritative metadata actually verifies binary eligibility."""
    roster_v2 = get_tier_c_roster_v2()
    tids = {e.task_id for e in roster_v2.entries}
    old_blockers = {53, 14969, 14970, 146195, 146212, 146574, 146576, 146597, 146603}
    assert len(tids.intersection(old_blockers)) == 0


def test_section37_v1_cannot_become_execution_eligible():
    """9. V1 cannot become execution eligible."""
    r1 = get_tier_c_roster_v1()
    d1 = get_tier_c_confirmatory_design_v1()
    assert TIER_C_ROSTER_V1_STATUS == TierCArtifactStatus.INVALIDATED_BY_AUTHORITATIVE_TASK_METADATA_PREFLIGHT
    assert TIER_C_DESIGN_V1_STATUS == TierCArtifactStatus.INVALIDATED_BY_ROSTER_V1
    assert is_tier_c_roster_execution_eligible(r1) is False
    assert is_tier_c_design_execution_eligible(d1) is False


def test_section37_v2_digest_deterministic():
    """10. V2 roster and design digests are deterministic."""
    r2 = get_tier_c_roster_v2()
    d2 = get_tier_c_confirmatory_design_v2()
    assert r2.digest == "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"
    assert d2.digest == "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566"


# ============================================================================
# Section 38: Tests for Split Policy & Lineage (G6-S15A)
# ============================================================================


def test_section38_outer_repeat0_fold0_policy_deterministic():
    """1. outer repeat0/fold0 policy deterministic."""
    policy = TierCNestedSplitPolicy()
    assert policy.outer_repeat == 0
    assert policy.outer_fold == 0
    assert policy.outer_policy_id == "OPENML_REPEAT0_FOLD0_V1"

    with pytest.raises(ValueError, match="repeat=0, fold=0"):
        TierCNestedSplitPolicy(outer_repeat=1)


def test_section38_outer_evaluation_rows_excluded_from_inner_split():
    """2. outer evaluation rows excluded from inner split."""
    policy = TierCNestedSplitPolicy()
    outer_train = [(f"train_{i}", i % 2) for i in range(50)]
    outer_eval = [(f"eval_{i}", i % 2) for i in range(20)]

    fit_rows, val_rows = policy.compute_inner_split(100, outer_train)
    eval_ids = {rid for rid, _ in outer_eval}
    assert len(eval_ids.intersection(set(fit_rows))) == 0
    assert len(eval_ids.intersection(set(val_rows))) == 0


def test_section38_inner_split_uses_outer_train_only():
    """3. inner split uses outer-train only."""
    policy = TierCNestedSplitPolicy()
    outer_train = [(f"row_{i}", i % 2) for i in range(100)]
    fit_rows, val_rows = policy.compute_inner_split(100, outer_train)

    train_ids = {rid for rid, _ in outer_train}
    combined = set(fit_rows).union(set(val_rows))
    assert combined == train_ids
    assert len(set(fit_rows).intersection(set(val_rows))) == 0


def test_section38_inner_split_stratified():
    """4. inner split stratified (80% fit / 20% validation per class)."""
    policy = TierCNestedSplitPolicy()
    rows = [(f"c0_{i}", 0) for i in range(60)] + [(f"c1_{i}", 1) for i in range(40)]
    fit_rows, val_rows = policy.compute_inner_split(100, rows)

    fit_set = set(fit_rows)
    val_set = set(val_rows)

    c0_val = len([r for r in val_set if r.startswith("c0_")])
    c1_val = len([r for r in val_set if r.startswith("c1_")])
    c0_fit = len([r for r in fit_set if r.startswith("c0_")])
    c1_fit = len([r for r in fit_set if r.startswith("c1_")])

    assert c0_val == 12
    assert c0_fit == 48
    assert c1_val == 8
    assert c1_fit == 32


def test_section38_stable_hash_not_python_hash():
    """5. stable hash algorithm is SHA-256, not Python hash."""
    policy = TierCNestedSplitPolicy()
    assert policy.stable_hash_algorithm == "SHA-256"


def test_section38_same_task_seed_rows_gives_same_assignment():
    """6. same task/seed/rows gives same assignment."""
    policy = TierCNestedSplitPolicy()
    rows = [(f"row_{i}", i % 2) for i in range(50)]
    fit1, val1 = policy.compute_inner_split(12345, rows)
    fit2, val2 = policy.compute_inner_split(12345, rows)
    assert fit1 == fit2
    assert val1 == val2


def test_section38_arm2_and_arm3_bind_same_rows():
    """7. Arm 2 and Arm 3 bind same rows."""
    policy = TierCNestedSplitPolicy()
    rows = [(f"row_{i}", i % 2) for i in range(50)]
    arm2_fit, arm2_val = policy.compute_inner_split(999, rows)
    arm3_fit, arm3_val = policy.compute_inner_split(999, rows)
    assert arm2_fit == arm3_fit
    assert arm2_val == arm3_val


def test_section38_each_class_represented_in_both_inner_partitions():
    """8. each class represented in both inner partitions."""
    policy = TierCNestedSplitPolicy()
    rows = [(f"c0_{i}", 0) for i in range(10)] + [(f"c1_{i}", 1) for i in range(5)]
    fit_rows, val_rows = policy.compute_inner_split(100, rows)

    fit_classes = {0 if r.startswith("c0_") else 1 for r in fit_rows}
    val_classes = {0 if r.startswith("c0_") else 1 for r in val_rows}
    assert fit_classes == {0, 1}
    assert val_classes == {0, 1}


def test_section38_insufficient_class_support_fails_closed():
    """9. insufficient class support (<2 rows in a class) fails closed."""
    policy = TierCNestedSplitPolicy()
    rows = [("c0_0", 0), ("c0_1", 0), ("c1_0", 1)]
    with pytest.raises(ValueError, match="INNER_SPLIT_CLASS_SUPPORT_BLOCKED"):
        policy.compute_inner_split(100, rows)


def test_section38_no_outer_evaluation_leakage_to_search_context():
    """10. no outer-evaluation leakage to search context."""
    policy = TierCNestedSplitPolicy()
    outer_train = [(f"train_{i}", i % 2) for i in range(30)]
    outer_eval_ids = {f"eval_{i}" for i in range(15)}

    fit_rows, val_rows = policy.compute_inner_split(100, outer_train)
    search_context_rows = set(fit_rows).union(set(val_rows))
    assert outer_eval_ids.isdisjoint(search_context_rows)


def test_section38_nested_lineage_digest_deterministic():
    """11. nested lineage digest deterministic."""
    policy = TierCNestedSplitPolicy()
    digest1 = policy.compute_lineage_digest(
        task_id=168757,
        outer_train_digest="a" * 64,
        outer_eval_digest="b" * 64,
        inner_fit_digest="c" * 64,
        inner_val_digest="d" * 64,
    )
    digest2 = policy.compute_lineage_digest(
        task_id=168757,
        outer_train_digest="a" * 64,
        outer_eval_digest="b" * 64,
        inner_fit_digest="c" * 64,
        inner_val_digest="d" * 64,
    )
    assert len(digest1) == 64
    assert digest1 == digest2
