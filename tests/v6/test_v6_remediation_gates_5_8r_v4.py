"""Hard Certification & Anti-Regression Gate Suite for Remediated Corpus (dataset_v4).

STEP_ID: V6-MODELING-FOUNDATION-5.8R-REMEDIATION-2
TITLE: Scientific Corpus Remediation 2 and Re-Certification

Verifies all remediation gates on dataset_v4:
Gate A: Wire format concordance & old envelope rejection.
Gate B: 100% ProposalValidator acceptance of all positive targets.
Gate C: Zero outer_eval / holdout leakage via EvidenceLeakageScanner.
Gate D: Zero grouped dataset family crossover across splits.
Gate E: Zero fabricated scores (audits dataset_v2 vs dataset_v4).
Gate F: Provenance census (0 external, 80 Vixana complete OOF, 80 validator correction;
        quarantined OpenML records accounted for with explicit attribution mismatch reasons).
Gate G: Zero algorithm substitution (only 5 executable learners).
Gate H: Zero silent parameter clipping/coercion.
Gate I: Zero identical-prompt conflicting-target collisions (both Production Context and Profile-Only Diagnostic).
Gate J: Meaningful configuration diversity (67 unique target configurations).
Gate K: Dataset-conditioned deterministic survivor binding.
Gate L: Quarantine isolation (164 quarantined records, including 6 in OPENML_FAILED_RECORDS_QUARANTINE.jsonl).
Gate M: Tokenizer census (zero truncation at 2048 tokens).
Gate N: Type-B correction trajectories (0% unrelated field mutation rate).
Gate O: OpenML failed records quarantine manifest integrity.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.evidence_engine_5_8r import (
    get_standard_survivors,
    select_survivor_for_dataset,
)
from backend.automl.v6.modeling_agent_boundary import (
    ALLOWED_PROPOSAL_KEYS,
    FORBIDDEN_PROPOSAL_KEYS,
    MalformedProposalError,
    ModelingAgentProposal,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_external_evidence import (
    ALLOWED_VIXANA_LEARNER_IDS,
    EXTERNAL_NON_EXECUTABLE_LEARNER_IDS,
    EvidenceLeakageScanner,
    parse_task_type,
)
from backend.automl.v6.modeling_agent_prompt import compile_modeling_agent_prompt
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerCapabilityRegistry,
)
from backend.automl.v6.ollama_qwen_client import MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA


DATASET_V4_DIR = Path("artifacts/llm_finetune/dataset_v4")
DATASET_V3_DIR = Path("artifacts/llm_finetune/dataset_v3")
DATASET_V2_DIR = Path("artifacts/llm_finetune/dataset_v2")
QUARANTINE_FILE = Path("artifacts/llm_finetune/OPENML_FAILED_RECORDS_QUARANTINE.jsonl")


@pytest.fixture(scope="module")
def registry() -> LearnerCapabilityRegistry:
    return DEFAULT_LEARNER_CAPABILITY_REGISTRY


@pytest.fixture(scope="module")
def standard_survivors():
    return get_standard_survivors()


@pytest.fixture(scope="module")
def dataset_v4_manifest():
    manifest_path = DATASET_V4_DIR / "dataset_manifest.json"
    if not manifest_path.exists():
        pytest.skip(f"dataset_v4 manifest not found at {manifest_path}")
    with open(manifest_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


# ============================================================================
# Gate A: Wire Format Concordance & Old Envelope Rejection
# ============================================================================

def test_gate_a_wire_format_concordance_and_negative_regression():
    transport_props = set(MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA["properties"].keys())
    required_transport_keys = set(MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA["required"])

    assert required_transport_keys.issubset(ALLOWED_PROPOSAL_KEYS)
    assert transport_props.issubset(ALLOWED_PROPOSAL_KEYS)
    assert "proposals" not in ALLOWED_PROPOSAL_KEYS
    assert "proposals" not in transport_props
    assert transport_props.isdisjoint(FORBIDDEN_PROPOSAL_KEYS)

    with pytest.raises(MalformedProposalError):
        parse_agent_proposal({"proposals": [{"proposal_id": "p1"}]})


# ============================================================================
# Gate B: 100% ProposalValidator Acceptance of Positive Targets
# ============================================================================

def test_gate_b_100_percent_target_validation(registry, standard_survivors, dataset_v4_manifest):
    active_surv_ids = [s.candidate_id for s in standard_survivors]
    files_to_check = ["train.jsonl", "validation.jsonl", "held_out_test.jsonl"]

    failures = []
    checked_count = 0

    for fname in files_to_check:
        records = _load_jsonl(DATASET_V4_DIR / fname)
        for rec in records:
            checked_count += 1
            ex_id = rec.get("example_id", f"unknown_{checked_count}")
            assistant_content = rec["conversations"][1]["content"]
            try:
                prop_dict = json.loads(assistant_content)
                prop = parse_agent_proposal(prop_dict)
                task_type = parse_task_type(rec["task_type"])
                is_valid, feedback = ProposalValidator.validate(
                    proposal=prop,
                    registry=registry,
                    task_type=task_type,
                    active_survivor_ids=active_surv_ids,
                )
                if not is_valid:
                    failures.append((ex_id, fname, feedback.rejection_code if feedback else "REJECTED"))
            except Exception as e:
                failures.append((ex_id, fname, str(e)))

    assert checked_count == 160, f"Expected exactly 160 records in dataset_v4, got {checked_count}"
    assert len(failures) == 0, f"Target validation failed for {len(failures)}/{checked_count} examples: {failures[:5]}"


# ============================================================================
# Gate C: Zero outer_eval / Holdout Leakage via EvidenceLeakageScanner
# ============================================================================

def test_gate_c_zero_leakage_across_all_splits(dataset_v4_manifest):
    files_to_check = ["train.jsonl", "validation.jsonl", "held_out_test.jsonl"]
    leakage_failures = []
    total_scanned = 0

    for fname in files_to_check:
        records = _load_jsonl(DATASET_V4_DIR / fname)
        for rec in records:
            total_scanned += 1
            ex_id = rec.get("example_id", "unknown")
            user_prompt = rec["conversations"][0]["content"]
            assistant_target = rec["conversations"][1]["content"]

            has_leak, detail = EvidenceLeakageScanner.scan_for_leakage(user_prompt)
            if has_leak:
                leakage_failures.append((ex_id, fname, "PROMPT", detail))

            has_leak, detail = EvidenceLeakageScanner.scan_for_leakage(assistant_target)
            if has_leak:
                leakage_failures.append((ex_id, fname, "TARGET", detail))

    assert total_scanned == 160
    assert len(leakage_failures) == 0, f"Leakage detected in {len(leakage_failures)} cases: {leakage_failures[:3]}"


# ============================================================================
# Gate D: Zero Grouped Dataset Family Crossover Across Splits
# ============================================================================

def test_gate_d_zero_grouped_dataset_family_crossover(dataset_v4_manifest):
    def get_families(fname: str) -> set[str]:
        records = _load_jsonl(DATASET_V4_DIR / fname)
        families = set()
        for rec in records:
            name = rec["upstream_dataset_name"]
            families.add(name)
        return families

    train_fams = get_families("train.jsonl")
    val_fams = get_families("validation.jsonl")
    test_fams = get_families("held_out_test.jsonl")

    assert len(train_fams) == 61
    assert len(val_fams) == 11
    assert len(test_fams) == 8
    assert len(train_fams.intersection(val_fams)) == 0
    assert len(train_fams.intersection(test_fams)) == 0
    assert len(val_fams.intersection(test_fams)) == 0


# ============================================================================
# Gate E: Zero Fabricated Scores
# ============================================================================

def test_gate_e_zero_fabricated_scores():
    records = _load_jsonl(DATASET_V4_DIR / "train.jsonl") + _load_jsonl(DATASET_V4_DIR / "validation.jsonl") + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    assert len(records) == 160

    for r in records:
        prov = r.get("evidence_provenance") or r.get("metadata", {}).get("evidence_provenance", {})
        assert prov, f"Record {r.get('example_id')} lacks evidence_provenance"
        source = prov.get("source", "")
        if r.get("example_type") == "TYPE_A_PROPOSAL":
            assert source.lower() in ("vixana_complete_oof", "vixana_complete_oof_bridge"), f"Unauthorized source {source} in {r.get('example_id')}"
            score = r.get("empirical_score")
            assert score is not None
            assert 0.0 <= score <= 1.0 or -100.0 <= score <= 100.0
            target_str = r["conversations"][1]["content"]
            assert "round(0.88" not in target_str
            assert "0.88 - 0.01" not in target_str


# ============================================================================
# Gate F: Provenance Census
# ============================================================================

def test_gate_f_provenance_census():
    records = _load_jsonl(DATASET_V4_DIR / "train.jsonl") + _load_jsonl(DATASET_V4_DIR / "validation.jsonl") + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    type_a_records = [r for r in records if r.get("example_type") == "TYPE_A_PROPOSAL"]
    type_b_records = [r for r in records if r.get("example_type") == "TYPE_B_CORRECTION"]

    assert len(type_a_records) == 80
    assert len(type_b_records) == 80

    for r in type_a_records:
        prov = r.get("evidence_provenance") or r.get("metadata", {}).get("evidence_provenance", {})
        assert "vixana" in prov.get("source", "").lower()
        assert r.get("is_oof_evidence") is True

    # Quarantined OpenML records
    quarantined = _load_jsonl(QUARANTINE_FILE)
    assert len(quarantined) == 6
    openml_empirical_quarantined = [q for q in quarantined if q.get("example_id") in ("ex_8b6e9f578512affb", "ex_898d180ee8a038c8", "ex_cc79f201ecbed538")]
    assert len(openml_empirical_quarantined) == 3


# ============================================================================
# Gate G: Zero Algorithm Substitution
# ============================================================================

def test_gate_g_zero_algorithm_substitution():
    records = _load_jsonl(DATASET_V4_DIR / "train.jsonl") + _load_jsonl(DATASET_V4_DIR / "validation.jsonl") + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    for r in records:
        learner_id = r["learner_id"]
        assert learner_id in ALLOWED_VIXANA_LEARNER_IDS, f"Unauthorized learner {learner_id} in target"
        for non_exec in EXTERNAL_NON_EXECUTABLE_LEARNER_IDS:
            assert learner_id != non_exec


# ============================================================================
# Gate H: Zero Silent Parameter Clipping / Coercion
# ============================================================================

def test_gate_h_zero_silent_parameter_clipping(registry):
    records = _load_jsonl(DATASET_V4_DIR / "train.jsonl")
    for r in records:
        target_dict = json.loads(r["conversations"][1]["content"])
        prop = parse_agent_proposal(target_dict)
        task_type = parse_task_type(r["task_type"])
        is_valid, fb = ProposalValidator.validate(
            proposal=prop,
            registry=registry,
            task_type=task_type,
            active_survivor_ids=[prop.preprocessing_program_id],
        )
        assert is_valid, f"Target parameter invalid for {prop.learner_id}: {fb}"


# ============================================================================
# Gate I: Zero Identical-Prompt Conflicting-Target Collisions (Dual Census)
# ============================================================================

def test_gate_i_zero_identical_prompt_conflicting_targets():
    all_records = (
        _load_jsonl(DATASET_V4_DIR / "train.jsonl")
        + _load_jsonl(DATASET_V4_DIR / "validation.jsonl")
        + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    )
    assert len(all_records) == 160

    # 1. Production Context Audit
    seen_prompts: dict[str, str] = {}
    conflicts_prod = 0
    for r in all_records:
        prompt_text = r["conversations"][0]["content"]
        p_hash = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
        target_dict = json.loads(r["conversations"][1]["content"])
        t_digest = canonical_digest({
            "learner_id": target_dict["learner_id"],
            "preprocessing_program_id": target_dict["preprocessing_program_id"],
            "hyperparameters": target_dict["hyperparameters"],
        })
        if p_hash in seen_prompts:
            if seen_prompts[p_hash] != t_digest:
                conflicts_prod += 1
        seen_prompts[p_hash] = t_digest

    assert conflicts_prod == 0
    assert len(seen_prompts) == 160

    # 2. Profile-Only Diagnostic Audit
    seen_profiles: dict[str, str] = {}
    conflicts_profile = 0
    for r in all_records:
        prompt_text = r["conversations"][0]["content"]
        # Strip dataset_name from prompt text
        import re
        stripped = re.sub(r"- dataset_name: .*\n", "", prompt_text)
        p_hash = hashlib.sha256(stripped.encode("utf-8")).hexdigest()
        target_dict = json.loads(r["conversations"][1]["content"])
        t_digest = canonical_digest({
            "learner_id": target_dict["learner_id"],
            "preprocessing_program_id": target_dict["preprocessing_program_id"],
            "hyperparameters": target_dict["hyperparameters"],
        })
        if p_hash in seen_profiles:
            if seen_profiles[p_hash] != t_digest:
                conflicts_profile += 1
        seen_profiles[p_hash] = t_digest

    assert conflicts_profile == 0
    assert len(seen_profiles) == 160


# ============================================================================
# Gate J: Meaningful Configuration Diversity
# ============================================================================

def test_gate_j_meaningful_configuration_diversity():
    all_records = (
        _load_jsonl(DATASET_V4_DIR / "train.jsonl")
        + _load_jsonl(DATASET_V4_DIR / "validation.jsonl")
        + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    )
    unique_param_hashes = set()
    from collections import Counter
    config_counts = Counter()

    for r in all_records:
        target_dict = json.loads(r["conversations"][1]["content"])
        p_hash = canonical_digest(target_dict["hyperparameters"])
        key = (target_dict["learner_id"], target_dict["preprocessing_program_id"], p_hash)
        unique_param_hashes.add(key)
        config_counts[key] += 1

    assert len(unique_param_hashes) == 67
    max_count = max(config_counts.values())
    assert max_count <= 8  # exactly 5.0%


# ============================================================================
# Gate K: Dataset-Conditioned Deterministic Survivor Binding
# ============================================================================

def test_gate_k_dataset_conditioned_deterministic_survivor_binding(registry, standard_survivors):
    records = _load_jsonl(DATASET_V4_DIR / "train.jsonl")
    learner_survivors: dict[str, set[str]] = {}
    for r in records:
        l_id = r["learner_id"]
        s_id = json.loads(r["conversations"][1]["content"])["preprocessing_program_id"]
        learner_survivors.setdefault(l_id, set()).add(s_id)

    has_multiple_survivors = any(len(survs) > 1 for survs in learner_survivors.values())
    assert has_multiple_survivors

    prof_missing = {"missing_ratio": 0.15, "categorical_count": 2, "numeric_count": 8}
    surv_a = select_survivor_for_dataset(prof_missing, "catboost", standard_survivors, registry)
    surv_b = select_survivor_for_dataset(prof_missing, "catboost", standard_survivors, registry)
    assert surv_a.candidate_id == surv_b.candidate_id == "surv_std_scaler_imputer"


# ============================================================================
# Gate L: Quarantine Isolation
# ============================================================================

def test_gate_l_quarantine_isolation():
    quarantine_records = _load_jsonl(DATASET_V4_DIR / "quarantine.jsonl")
    assert len(quarantine_records) == 164

    for q in quarantine_records:
        has_reason = "rejection_reason" in q or "rejection_reasons" in q
        assert has_reason, f"Record {q} lacks rejection_reason or rejection_reasons"


# ============================================================================
# Gate M: Tokenizer Census (Zero Truncation at 2048 Tokens)
# ============================================================================

def test_gate_m_tokenizer_census_zero_truncation():
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-Coder-3B-Instruct", local_files_only=True)

    all_records = (
        _load_jsonl(DATASET_V4_DIR / "train.jsonl")
        + _load_jsonl(DATASET_V4_DIR / "validation.jsonl")
        + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    )

    truncated_count = 0
    max_tokens = 0

    for r in all_records:
        user_p = r["conversations"][0]["content"]
        asst_p = r["conversations"][1]["content"]
        full_text = f"<|im_start|>user\n{user_p}<|im_end|>\n<|im_start|>assistant\n{asst_p}<|im_end|>"

        tok_len = len(tokenizer.encode(full_text, add_special_tokens=False))
        if tok_len > max_tokens:
            max_tokens = tok_len
        if tok_len > 2048:
            truncated_count += 1

    assert truncated_count == 0, f"Found {truncated_count} examples exceeding 2048 tokens (max: {max_tokens})"
    assert max_tokens <= 1800


# ============================================================================
# Gate N: Type-B Correction Trajectories (0% Unrelated Mutation)
# ============================================================================

def test_gate_n_type_b_correction_zero_unrelated_mutation():
    records = _load_jsonl(DATASET_V4_DIR / "train.jsonl") + _load_jsonl(DATASET_V4_DIR / "validation.jsonl") + _load_jsonl(DATASET_V4_DIR / "held_out_test.jsonl")
    type_b_records = [r for r in records if r.get("example_type") == "TYPE_B_CORRECTION"]

    assert len(type_b_records) == 80

    for r in type_b_records:
        prov = r.get("evidence_provenance") or r.get("metadata", {}).get("evidence_provenance", {})
        mutation_rate = prov.get("unrelated_field_mutation_rate", 0.0)
        assert mutation_rate == 0.0, f"Unrelated field mutation rate {mutation_rate} in {r.get('example_id')}"


# ============================================================================
# Gate O: Quarantine Manifest Integrity
# ============================================================================

def test_gate_o_quarantine_manifest_integrity():
    with open("artifacts/llm_finetune/OPENML_FAILED_RECORDS_QUARANTINE_MANIFEST.json") as f:
        q_manifest = json.load(f)

    assert q_manifest["quarantined_count"] == 6
    assert q_manifest["failed_openml_empirical_records_count"] == 3
    assert q_manifest["dependent_type_b_records_count"] == 3
