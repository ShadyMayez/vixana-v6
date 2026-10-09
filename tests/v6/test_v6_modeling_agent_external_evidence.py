"""Tests for V6 External AutoML Evidence Normalization & Fine-Tuning Corpus Engine.

STEP_ID: V6-MODELING-FOUNDATION-5.6B
PROTOCOL: vixana.v6.modeling-agent-external-evidence/1.0
"""

import hashlib
import json
import os
from pathlib import Path

import pytest

from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.modeling_agent_boundary import (
    AgentProposalFeedback,
    FailureCategory,
    ModelingAgentContext,
    ModelingAgentProposal,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_external_evidence import (
    ALLOWED_VIXANA_LEARNER_IDS,
    EXTERNAL_NON_EXECUTABLE_LEARNER_IDS,
    EvidenceLeakageScanner,
    ExternalModelEvidence,
    NormalizedDatasetMetaFeatures,
    VixanaTrainingExample,
    build_type_a_proposal_example,
    build_type_b_correction_example,
    map_external_hyperparameters,
    parse_task_type,
    resolve_learner_identity,
)
from backend.automl.v6.modeling_agent_prompt import (
    ModelingAgentPromptCompiler,
    ModelingAgentPromptEnvelope,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
)
from backend.automl.v6.build_finetune_corpus import (
    get_standard_survivor_recipes,
    generate_vixana_bridge_examples,
    generate_correction_examples,
    split_and_deduplicate_corpus,
)


@pytest.fixture
def registry():
    return DEFAULT_LEARNER_CAPABILITY_REGISTRY


@pytest.fixture
def survivors():
    return get_standard_survivor_recipes()


# ============================================================================
# 1. Anti-Substitution Law Tests
# ============================================================================

def test_anti_substitution_law_exact_mappings():
    """Verifies exact 1-to-1 matches for supported Vixana learners."""
    exact_cases = [
        ("sklearn.linear_model.logistic.LogisticRegression", "logistic_regression"),
        ("sklearn.ensemble.forest.ExtraTreesClassifier", "extra_trees"),
        ("CatBoostModel", "catboost"),
        ("catboost", "catboost"),
        ("XTModel", "extra_trees"),
        ("HistGradientBoostingClassifier", "hist_gradient_boosting"),
        ("Ridge", "ridge_regression"),
    ]
    for upstream, expected in exact_cases:
        learner_id, status = resolve_learner_identity(upstream)
        assert status == "EXACT_MATCH"
        assert learner_id == expected


def test_anti_substitution_law_rejects_external_non_executable_learners():
    """Verifies that non-executable algorithms (xgboost, lightgbm, random_forest) are rejected."""
    forbidden = [
        "xgboost",
        "XGBClassifier",
        "lightgbm",
        "LGBMClassifier",
        "random_forest",
        "RandomForestClassifier",
        "fastai",
        "tabpfn",
        "realmlp",
        "svm",
        "knn",
        "constantpredictor",
    ]
    for algo in forbidden:
        learner_id, status = resolve_learner_identity(algo)
        assert status == "EXTERNAL_NON_EXECUTABLE_LEARNER"
        assert learner_id is None


# ============================================================================
# 2. Hyperparameter Normalization & No Silent Clipping Tests
# ============================================================================

def test_hyperparameter_mapping_preserves_valid_and_filters_runtime(registry):
    """Verifies that valid parameters are mapped and runtime/system parameters are filtered."""
    raw_catboost = {
        "iterations": 150,
        "depth": 6,
        "learning_rate": 0.05,
        "l2_leaf_reg": 3.0,
        "random_seed": 42,
        "thread_count": 8,
        "verbose": False,
    }
    is_valid, mapped, rej = map_external_hyperparameters("catboost", raw_catboost, registry)
    assert is_valid
    assert rej is None
    assert mapped == {
        "iterations": 150,
        "depth": 6,
        "learning_rate": 0.05,
        "l2_leaf_reg": 3.0,
    }
    assert "random_seed" not in mapped
    assert "thread_count" not in mapped


def test_hyperparameter_mapping_rejects_out_of_bounds_no_silent_clipping(registry):
    """Verifies that out-of-bounds parameters are strictly rejected without silent clipping."""
    # CatBoost max iterations is 300
    too_many_iters = {"iterations": 500, "depth": 6}
    is_valid, mapped, rej = map_external_hyperparameters("catboost", too_many_iters, registry)
    assert not is_valid
    assert "BOUNDS_VIOLATION" in rej
    assert mapped == {}

    # LogisticRegression max C is 100.0
    c_too_large = {"C": 1000.0}
    is_valid, mapped, rej = map_external_hyperparameters("logistic_regression", c_too_large, registry)
    assert not is_valid
    assert "BOUNDS_VIOLATION" in rej


def test_hyperparameter_mapping_rejects_invalid_type_or_choice(registry):
    """Verifies rejection of invalid parameter types or categorical choices."""
    invalid_choice = {"max_features": "invalid_option"}
    is_valid, mapped, rej = map_external_hyperparameters("extra_trees", invalid_choice, registry)
    assert not is_valid
    assert "INVALID_CHOICE" in rej


# ============================================================================
# 3. Information Leakage Scanner Tests
# ============================================================================

def test_leakage_scanner_blocks_forbidden_patterns():
    """Verifies that outer_eval, holdout, filesystem paths, and worker PIDs are caught."""
    leakage_cases = [
        "This contains outer_eval score = 0.95",
        "Holdout validation score is 0.88",
        "Saved model to /home/shady/models/model.pkl",
        "Worker process pid = 12345 completed",
    ]
    for case in leakage_cases:
        has_leak, detail = EvidenceLeakageScanner.scan_for_leakage(case)
        assert has_leak
        assert "LEAKAGE_DETECTED" in detail


def test_leakage_scanner_passes_clean_content():
    """Verifies that clean prompt and proposal contents pass without leakage flags."""
    clean = "Propose an extra_trees model with n_estimators=100 and max_depth=10 for binary classification."
    has_leak, detail = EvidenceLeakageScanner.scan_for_leakage(clean)
    assert not has_leak
    assert detail is None


# ============================================================================
# 4. Type A Proposal Training Example Tests
# ============================================================================

def test_build_type_a_proposal_example_validation_certified(registry, survivors):
    """Verifies that Type A examples are compiled through the real compiler and pass ProposalValidator."""
    evidence = ExternalModelEvidence(
        source="OpenML",
        source_record_id="537355",
        dataset_name="diabetes",
        dataset_task_id=59,
        dataset_meta_features={
            "n_rows": 768,
            "n_features": 8,
            "task_type": "BINARY",
            "n_classes": 2,
        },
        learner_id="logistic_regression",
        upstream_learner_name="sklearn.linear_model.logistic.LogisticRegression",
        hyperparameters={"C": 1.0, "max_iter": 200, "solver": "lbfgs", "penalty": "l2"},
        metric_name="roc_auc",
        metric_direction="maximize",
        score=0.83,
        evaluation_protocol="10_fold_cv",
        is_oof_score=True,
        license="BSD-3-Clause",
        provenance="OpenML run 537355",
    )

    is_ok, ex, err = build_type_a_proposal_example(evidence, survivors, registry=registry)
    assert is_ok
    assert ex is not None
    assert err is None
    assert ex.example_type == "TYPE_A_PROPOSAL"
    assert ex.provenance_annotation == "EXTERNAL_EMPIRICAL_MODEL_EVIDENCE + VIXANA_GENERATED_SURVIVOR_BINDING"

    # Verify target proposal passes ProposalValidator
    target_dict = json.loads(ex.target_proposal_json)
    prop = parse_agent_proposal(target_dict)
    active_ids = [s.candidate_id for s in survivors]
    valid, feedback = ProposalValidator.validate(prop, registry, TaskType.BINARY, active_ids)
    assert valid
    assert feedback is None


# ============================================================================
# 5. Type B Correction Training Example Tests
# ============================================================================

def test_build_type_b_correction_example_real_validator_feedback(registry, survivors):
    """Verifies that Type B correction examples use real feedback from ProposalValidator."""
    evidence = ExternalModelEvidence(
        source="TabArena",
        source_record_id="tab_cat_01",
        dataset_name="anneal",
        dataset_task_id=363614,
        dataset_meta_features={"n_rows": 898, "n_features": 39, "task_type": "MULTICLASS"},
        learner_id="catboost",
        upstream_learner_name="catboost",
        hyperparameters={"depth": 6, "iterations": 100, "learning_rate": 0.05, "l2_leaf_reg": 3.0},
        metric_name="accuracy",
        metric_direction="maximize",
        score=0.88,
        evaluation_protocol="10_fold_cv",
        is_oof_score=True,
        license="Apache-2.0",
    )
    _, valid_ex, _ = build_type_a_proposal_example(evidence, survivors, registry=registry)

    # Invalid proposal: iterations exceeds max bound (999 > 300)
    invalid_proposal = json.loads(valid_ex.target_proposal_json)
    invalid_proposal["hyperparameters"]["iterations"] = 999

    is_ok, cor_ex, err = build_type_b_correction_example(
        valid_example=valid_ex,
        invalid_proposal_dict=invalid_proposal,
        survivors=survivors,
        round_number=2,
        registry=registry,
    )
    assert is_ok
    assert cor_ex is not None
    assert cor_ex.example_type == "TYPE_B_CORRECTION"
    assert "ROUND 2 OF 3" in cor_ex.prompt_text
    assert "PARAMETER_ABOVE_MAX" in cor_ex.prompt_text
    assert cor_ex.provenance_annotation == "SYNTHETIC_SELF_REPAIR_TRAJECTORY_VIA_DETERMINISTIC_VALIDATOR"


def test_hard_stop_cannot_become_correction_example(registry, survivors):
    """Verifies that proposals triggering Hard Scientific Stops CANNOT become correction examples."""
    evidence = ExternalModelEvidence(
        source="OpenML",
        source_record_id="run_01",
        dataset_name="test_ds",
        dataset_task_id=1,
        dataset_meta_features={"n_rows": 500, "n_features": 10, "task_type": "BINARY"},
        learner_id="logistic_regression",
        upstream_learner_name="LogisticRegression",
        hyperparameters={"C": 1.0},
        metric_name="roc_auc",
        metric_direction="maximize",
        score=0.8,
        evaluation_protocol="10_fold_cv",
        is_oof_score=True,
    )
    _, valid_ex, _ = build_type_a_proposal_example(evidence, survivors, registry=registry)

    # Invalid proposal attempting outer_eval leakage
    invalid_hard_stop = json.loads(valid_ex.target_proposal_json)
    invalid_hard_stop["outer_eval"] = {"leak": "holdout_data"}

    is_ok, cor_ex, err = build_type_b_correction_example(
        valid_example=valid_ex,
        invalid_proposal_dict=invalid_hard_stop,
        survivors=survivors,
        round_number=2,
        registry=registry,
    )
    assert not is_ok
    assert cor_ex is None
    assert "HARD_STOP" in err


# ============================================================================
# 6. Grouped Dataset Splitting & Deduplication Tests
# ============================================================================

def test_grouped_dataset_splitting_zero_leakage():
    """Verifies that train, val, and held-out test splits have 0 dataset overlap."""
    dataset_dir = Path("artifacts/llm_finetune/dataset")
    if not (dataset_dir / "dataset_manifest.json").exists():
        pytest.skip("Dataset manifest not found on disk")

    def load_datasets(filepath):
        ds_names = set()
        with open(filepath, "r") as f:
            for line in f:
                rec = json.loads(line)
                ds_names.add(rec["upstream_dataset_name"])
        return ds_names

    train_ds = load_datasets(dataset_dir / "train.jsonl")
    val_ds = load_datasets(dataset_dir / "validation.jsonl")
    test_ds = load_datasets(dataset_dir / "held_out_test.jsonl")

    # Strictly disjoint
    assert len(train_ds.intersection(val_ds)) == 0
    assert len(train_ds.intersection(test_ds)) == 0
    assert len(val_ds.intersection(test_ds)) == 0


def test_dataset_manifest_hashes_match_disk():
    """Verifies that file contents match the SHA-256 hashes recorded in the manifest."""
    dataset_dir = Path("artifacts/llm_finetune/dataset")
    manifest_path = dataset_dir / "dataset_manifest.json"
    if not manifest_path.exists():
        pytest.skip("Dataset manifest not found on disk")

    with open(manifest_path, "r") as f:
        manifest = json.load(f)

    for key, path_key in [
        ("train_sha256", "train_file"),
        ("validation_sha256", "validation_file"),
        ("held_out_test_sha256", "held_out_test_file"),
        ("quarantine_sha256", "quarantine_file"),
    ]:
        expected_hash = manifest[key]
        filepath = Path(manifest[path_key])
        assert filepath.exists()
        h = hashlib.sha256()
        with open(filepath, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        assert h.hexdigest() == expected_hash, f"Hash mismatch for {filepath}"


def test_all_corpus_targets_validated():
    """Verifies that 100% of assistant targets across train, val, and test pass ProposalValidator."""
    dataset_dir = Path("artifacts/llm_finetune/dataset")
    if not (dataset_dir / "dataset_manifest.json").exists():
        pytest.skip("Dataset manifest not found on disk")

    reg = DEFAULT_LEARNER_CAPABILITY_REGISTRY
    survivors = get_standard_survivor_recipes()
    active_surv_ids = [s.candidate_id for s in survivors]

    for fname in ["train.jsonl", "validation.jsonl", "held_out_test.jsonl"]:
        fpath = dataset_dir / fname
        with open(fpath, "r") as f:
            for line in f:
                rec = json.loads(line)
                assistant_content = rec["conversations"][1]["content"]
                prop_dict = json.loads(assistant_content)
                prop = parse_agent_proposal(prop_dict)
                task_type = parse_task_type(rec["task_type"])
                is_valid, feedback = ProposalValidator.validate(
                    proposal=prop,
                    registry=reg,
                    task_type=task_type,
                    active_survivor_ids=active_surv_ids,
                )
                assert is_valid, f"Proposal in {fname} failed validation: {feedback}"
