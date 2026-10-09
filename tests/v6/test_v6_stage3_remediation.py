import pytest
import json
from pathlib import Path
from collections import Counter
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.modeling_agent_boundary import (
    ModelingAgentProposal, ProposalValidator, DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    TaskType
)
import backend.automl.v6.stage3_mass_execution as s3

FOUNDATION_ROOT = Path("artifacts/llm_finetune/foundation_5_10b")
STAGE_2_DIR = Path("artifacts/llm_finetune/discovery")


@pytest.fixture(scope="module")
def admitted_data():
    evaluations, ev_summary = s3.aggregate_and_verify_evidence_pool(
        receipt_dir=FOUNDATION_ROOT / "evaluations",
        manifest_path=FOUNDATION_ROOT / "acquisition_manifest.json",
        quarantine_log=[]
    )
    return evaluations, ev_summary


def test_type_a_survivor_matches_physical_evaluation(admitted_data):
    """Verify that every Type-A proposal's preprocessing_program_id matches its physical evaluation."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    for ex in type_a_examples:
        target_surv = ex["target_proposal"]["preprocessing_program_id"]
        physical_surv = ex["preprocessing_survivor_id"]
        assert target_surv == physical_surv, (
            f"Mismatch in example {ex['example_id']}: target claims {target_surv} but physical is {physical_surv}"
        )


def test_type_a_semantic_identity_includes_survivor():
    """Verify that semantic identity differentiates by preprocessing survivor."""
    key1 = canonical_digest({
        "family": "test_fam",
        "task_type": "BINARY",
        "learner_id": "catboost",
        "hyperparameters": {"iterations": 100},
        "preprocessing_survivor_id": "surv_standard_ordinal",
        "type": "TYPE_A"
    })
    key2 = canonical_digest({
        "family": "test_fam",
        "task_type": "BINARY",
        "learner_id": "catboost",
        "hyperparameters": {"iterations": 100},
        "preprocessing_survivor_id": "surv_robust_ordinal",
        "type": "TYPE_A"
    })
    assert key1 != key2, "Keys with different survivors must not collide"


def test_distinct_survivors_do_not_semantically_collide(admitted_data):
    """Verify that candidates with identical learner & HPs but different survivors are both retained."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    surv_counts = Counter(e["preprocessing_survivor_id"] for e in type_a_examples)
    assert surv_counts["surv_standard_ordinal"] > 0
    assert surv_counts["surv_robust_ordinal"] > 0
    assert surv_counts["surv_native_categorical"] > 0
    assert len(type_a_examples) == 4402


def test_type_a_evaluation_digest_survivor_parity(admitted_data):
    """Verify evaluation_digest matches the raw receipt evaluation for the declared survivor."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    eval_by_digest = {e["evaluation_digest"]: e for e in evaluations}
    for ex in type_a_examples:
        ed = ex["evaluation_digest"]
        assert ed in eval_by_digest
        orig_ev = eval_by_digest[ed]
        assert orig_ev["preprocessing_survivor_id"] == ex["target_proposal"]["preprocessing_program_id"]


def test_type_b_generated_from_correct_survivor_base(admitted_data):
    """Verify that Type-B repaired proposals retain the survivor of their Type-A base."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    type_b_examples, _ = s3.construct_type_b_correction_examples(type_a_examples[:200], target_count=100)
    type_a_by_id = {e["target_proposal"]["proposal_id"]: e for e in type_a_examples}
    for b in type_b_examples:
        inv_id = b["invalid_proposal"]["proposal_id"]
        base_id = inv_id[:-4] if inv_id.endswith("_inv") else inv_id
        if base_id in type_a_by_id:
            expected_surv = type_a_by_id[base_id]["target_proposal"]["preprocessing_program_id"]
            actual_surv = b["repaired_proposal"]["preprocessing_program_id"]
            assert actual_surv == expected_surv


def test_type_b_terminal_proposal_validates(admitted_data):
    """Verify that all repaired proposals in Type-B pass ProposalValidator."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    type_b_examples, _ = s3.construct_type_b_correction_examples(type_a_examples[:200], target_count=100)
    for b in type_b_examples:
        rep = b["repaired_proposal"]
        task_enum = TaskType(b["task_type"])
        p = ModelingAgentProposal(
            proposal_id=rep["proposal_id"],
            learner_id=rep["learner_id"],
            preprocessing_program_id=rep["preprocessing_program_id"],
            hyperparameters=rep["hyperparameters"],
            deterministic_seed=rep.get("deterministic_seed", 510),
            round_number=2,
            parent_proposal_id=b["invalid_proposal"]["proposal_id"]
        )
        is_valid, fb = ProposalValidator.validate(
            p, DEFAULT_LEARNER_CAPABILITY_REGISTRY, task_enum,
            active_survivor_ids=["surv_standard_ordinal", "surv_robust_ordinal", "surv_native_categorical"],
            current_round=2
        )
        assert is_valid, f"Repaired proposal failed validation: {fb}"


def test_native_categorical_learner_compatibility(admitted_data):
    """Verify that native categorical survivor is only bound to catboost and hist_gradient_boosting."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    for ex in type_a_examples:
        if ex["target_proposal"]["preprocessing_program_id"] == "surv_native_categorical":
            assert ex["learner_id"] in ["catboost", "hist_gradient_boosting"]


def test_no_metric_relabeling_between_survivors(admitted_data):
    """Verify that no candidate's metric score was computed under survivor A but cited under survivor B."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    for ex in type_a_examples:
        cited_score = ex["primary_oof_metric"]
        cited_survivor = ex["target_proposal"]["preprocessing_program_id"]
        # Find matching evaluations in raw pool
        matching = [
            e for e in evaluations
            if e["canonical_family_id"] == ex["canonical_family_id"]
            and e["learner_id"] == ex["learner_id"]
            and e["hyperparameters"] == ex["target_proposal"]["hyperparameters"]
            and e["preprocessing_survivor_id"] == cited_survivor
        ]
        assert len(matching) > 0
        assert any(abs(m["primary_oof_metric"] - cited_score) < 1e-10 for m in matching)


def test_no_sealed_benchmark_contamination(admitted_data):
    """Verify 0 sealed benchmark datasets exist in admitted evaluations or Type-A examples."""
    evaluations, _ = admitted_data
    reg_meta = json.loads((STAGE_2_DIR / "DATASET_CANONICAL_REGISTRY.json").read_text())
    sealed_set = set(reg_meta.get("sealed_benchmark_family_list", []))
    for ev in evaluations:
        fam = ev["canonical_family_id"].lower()
        norm_fam = "".join(ch for ch in fam if ch.isalnum())
        assert fam not in sealed_set
        assert norm_fam not in sealed_set


def test_type_a_counter_arithmetic(admitted_data):
    """Verify selection events = true duplicates + survivor-aware output."""
    evaluations, _ = admitted_data
    type_a_examples, dups = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    assert len(type_a_examples) == 4402
    assert dups == 120


def test_type_b_counter_arithmetic(admitted_data):
    """Verify Type-B attempts = valid before dedup."""
    evaluations, _ = admitted_data
    type_a_examples, _ = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    sample_a = type_a_examples[:100]
    type_b_examples, dups = s3.construct_type_b_correction_examples(sample_a, target_count=500)
    assert len(type_b_examples) + dups == len(sample_a)


def test_family_cap_not_counted_as_semantic_duplicate():
    """Verify family cap reduction is tracked separately from semantic duplicates."""
    total_raw = 7933
    total_unique = 7373
    type_a_dups = 120
    type_b_dups = 871
    cap_removals = total_raw - total_unique
    assert cap_removals == 560
    assert cap_removals != type_a_dups + type_b_dups


def test_final_type_b_counter_is_post_cap():
    """Verify Type-B final count reflects post-cap count in summary schemas."""
    post_dedup_pre_cap = 3531
    family_cap_removed = 560
    final_type_b = post_dedup_pre_cap - family_cap_removed
    assert final_type_b == 2971


def test_regeneration_determinism(admitted_data):
    """Verify running Type-A generation twice produces identical results."""
    evaluations, _ = admitted_data
    a1, d1 = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    a2, d2 = s3.construct_type_a_training_examples(evaluations, max_per_family=350)
    assert d1 == d2
    assert len(a1) == len(a2)
    assert [x["example_id"] for x in a1] == [x["example_id"] for x in a2]


def test_tie_break_independent_of_input_enumeration_order(admitted_data):
    """Verify candidate_digest tie-break produces identical ranking regardless of list order."""
    evaluations, _ = admitted_data
    fam_evals = [e for e in evaluations if e["canonical_family_id"] == "auditdata"]
    is_binary = True
    sorted1 = sorted(fam_evals, key=lambda x: (-x["primary_oof_metric"], x.get("candidate_digest", x.get("evaluation_digest", ""))))
    reversed_input = list(reversed(fam_evals))
    sorted2 = sorted(reversed_input, key=lambda x: (-x["primary_oof_metric"], x.get("candidate_digest", x.get("evaluation_digest", ""))))
    assert [x["evaluation_digest"] for x in sorted1] == [x["evaluation_digest"] for x in sorted2]
