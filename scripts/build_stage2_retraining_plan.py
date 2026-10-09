"""Vixana V6 Stage 2 Modeling LLM Selection Retraining Plan Builder.

STEP_ID: VIXANA_V6_MODELING_LLM_SELECTION_RETRAINING_PLAN_FREEZE
Freezes the data acquisition design, corpus specifications, regression gates,
and training architecture to specialize Qwen's model selection judgment while
strictly preserving Vixana schema and validator operational competence.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("stage2_plan")

DISCOVERY_DIR = ROOT_DIR / "artifacts/llm_finetune/discovery"
SEALED_DIR = ROOT_DIR / "artifacts/llm_finetune/sealed_v2_1_final"
COMPARATOR_DIR = ROOT_DIR / "artifacts/llm_finetune/constrained_comparator"
PLAN_DIR = ROOT_DIR / "artifacts/llm_finetune/stage2_retraining_plan"
PLAN_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_SEALED_MANIFEST_SHA256 = "4396340fea60c4eed8ae0666ac46b41e84abecad68b90d47cd51863b392d5722"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_historical_seal():
    sealed_manifest = SEALED_DIR / "SEALED_V2_1_IMMUTABLE_RESULT_MANIFEST.json"
    assert sealed_manifest.exists(), "Historical sealed manifest missing!"
    h = sha256_file(sealed_manifest)
    assert h == EXPECTED_SEALED_MANIFEST_SHA256, f"Sealed manifest tampered! {h}"
    logger.info("Historical sealed archive verified: %s", h)


def build_data_source_audit() -> dict[str, Any]:
    sources = [
        {
            "source_id": "SRC_OPENML_RUNS_EVALUATIONS",
            "name": "OpenML Runs and Evaluations Database",
            "repository_url": "https://www.openml.org/api/v1/json/evaluation/list",
            "license": "CC-BY 4.0 / Open Data Commons",
            "dataset_count_available": "> 3,000 tabular datasets",
            "run_count_available": "> 10,000,000 recorded pipeline evaluations",
            "available_learners": [
                "sklearn.ensemble.HistGradientBoostingClassifier",
                "sklearn.ensemble.HistGradientBoostingRegressor",
                "sklearn.ensemble.ExtraTreesClassifier",
                "sklearn.ensemble.ExtraTreesRegressor",
                "catboost.CatBoostClassifier",
                "catboost.CatBoostRegressor",
                "sklearn.linear_model.LogisticRegression",
                "sklearn.linear_model.Ridge",
            ],
            "hyperparameter_availability": "FULL_VIA_RUN_API",
            "metric_availability": ["predictive_accuracy", "area_under_roc_curve", "root_mean_squared_error", "log_loss"],
            "split_information": "Exact estimation procedure recorded (e.g. 10-fold CV, 3-fold CV with explicit task split hashes)",
            "machine_readable_availability": "HIGH (native openml-python client and REST JSON API)",
            "reproducibility_quality": "HIGH (seed, software version, data split cryptographically registered)",
            "vixana_compatibility_level": "LEVEL_1_EXACT_OR_LEVEL_2_MAJOR",
            "classification": "ADMIT",
            "admission_constraints": "Admit only runs matching Vixana 5 learner families where resampling split is identical between compared runs.",
        },
        {
            "source_id": "SRC_AMLB_BENCHMARK_RESULTS",
            "name": "AutoML Benchmark (AMLB) Open Results Repository",
            "repository_url": "https://github.com/openml/automlbenchmark and https://openml1.win.tue.nl/automlbenchmark2023",
            "license": "Apache 2.0",
            "dataset_count_available": "104 curated benchmark datasets (AMLB 2021 / 2023)",
            "run_count_available": "> 250,000 framework and learner runs",
            "available_learners": [
                "CatBoost",
                "ExtraTrees",
                "HistGradientBoosting (via LightGBM/AutoGluon individual models)",
                "LogisticRegression",
                "Ridge",
            ],
            "hyperparameter_availability": "MAJOR_PARAMETERS_KNOWN",
            "metric_availability": ["roc_auc", "log_loss", "rmse"],
            "split_information": "Standardized 10-fold cross validation with fixed fold definitions",
            "machine_readable_availability": "HIGH (direct Parquet and CSV download from MinIO bucket)",
            "reproducibility_quality": "VERY_HIGH (peer-reviewed standardized benchmark, reproducible containerized runs)",
            "vixana_compatibility_level": "LEVEL_2_MAJOR",
            "classification": "ADMIT_WITH_LIMITATIONS",
            "admission_constraints": "Extract only individual learner runs (e.g. standalone CatBoost, ExtraTrees baseline models). Strictly reject multi-layer ensemble or blended stack results.",
        },
        {
            "source_id": "SRC_TABULAR_BENCHMARK_GRINSZTAJN",
            "name": "Tabular Benchmark Suite (Grinsztajn et al., NeurIPS 2022)",
            "repository_url": "https://github.com/LeoGrin/tabular-benchmark",
            "license": "MIT License",
            "dataset_count_available": "45 standardized tabular datasets (categorical and numerical suites)",
            "run_count_available": "> 100,000 exhaustive hyperparameter tuning runs",
            "available_learners": [
                "CatBoost",
                "HistGradientBoosting",
                "RandomForest / ExtraTrees",
                "LogisticRegression",
            ],
            "hyperparameter_availability": "FULL (explicit random search grids published)",
            "metric_availability": ["accuracy", "roc_auc", "rmse"],
            "split_information": "Fixed 5-fold cross validation with published indices",
            "machine_readable_availability": "HIGH (published SQLite and Parquet benchmark databases)",
            "reproducibility_quality": "VERY_HIGH (curated academic benchmark)",
            "vixana_compatibility_level": "LEVEL_1_EXACT",
            "classification": "ADMIT",
            "admission_constraints": "Admit pairwise comparisons between CatBoost, HistGB, ExtraTrees, and linear baselines on identical folds.",
        },
        {
            "source_id": "SRC_KAGGLE_LEADERBOARDS",
            "name": "Kaggle Competition Public Leaderboards",
            "repository_url": "https://www.kaggle.com",
            "license": "Varies by competition",
            "dataset_count_available": "> 500",
            "run_count_available": "> 1,000,000",
            "available_learners": "Uncontrolled (mostly massive ensembles)",
            "hyperparameter_availability": "UNAVAILABLE_OR_UNSTANDARDIZED",
            "metric_availability": "Competition-specific",
            "split_information": "Private test set (no reproducible validation fold evidence)",
            "machine_readable_availability": "LOW",
            "reproducibility_quality": "UNVERIFIABLE",
            "vixana_compatibility_level": "INCOMPATIBLE",
            "classification": "REJECT",
            "admission_constraints": "REJECT: Missing provenance, uncontrolled ensembling, lack of exact CV fold replication.",
        },
        {
            "source_id": "SRC_PAPERS_WITH_CODE",
            "name": "Papers With Code SOTA Tables",
            "repository_url": "https://paperswithcode.com",
            "license": "CC-BY-SA",
            "dataset_count_available": "> 1,000",
            "run_count_available": "> 10,000",
            "available_learners": "Disparate deep learning / AutoML architectures",
            "hyperparameter_availability": "TEXT_SNIPPETS_ONLY",
            "metric_availability": "Summary statistics only",
            "split_information": "Unstandardized",
            "machine_readable_availability": "MEDIUM",
            "reproducibility_quality": "UNVERIFIABLE",
            "vixana_compatibility_level": "INCOMPATIBLE",
            "classification": "REJECT",
            "admission_constraints": "REJECT: Self-reported metrics without full fold-level evaluation receipts.",
        },
    ]

    return {
        "schema_version": "vixana.v6.external-data-source-audit/1.0",
        "audit_timestamp": "2026-10-03T15:00:00Z",
        "total_sources_audited": len(sources),
        "admitted_sources_count": sum(1 for s in sources if s["classification"] == "ADMIT"),
        "admitted_with_limitations_count": sum(1 for s in sources if s["classification"] == "ADMIT_WITH_LIMITATIONS"),
        "rejected_sources_count": sum(1 for s in sources if s["classification"] == "REJECT"),
        "sources": sources,
    }


def build_contamination_registry() -> dict[str, Any]:
    # 1. 43 Historical Training Families
    with open(DISCOVERY_DIR / "stage3/candidate_corpus.jsonl") as f:
        train_fams = sorted(list(set(json.loads(line)["canonical_family_id"].lower() for line in f)))
    assert len(train_fams) == 43, f"Expected 43 training families, got {len(train_fams)}"

    # 2. 141 Consumed V2.1 Diagnostic Families
    with open(DISCOVERY_DIR / "SEALED_TASK_MAP_V2.json") as f:
        diag_fams = sorted(list(set(t["canonical_family_id"].lower() for t in json.load(f)["task_map"])))
    assert len(diag_fams) == 141, f"Expected 141 diagnostic families, got {len(diag_fams)}"

    # Check zero overlap between training and diagnostic
    assert len(set(train_fams).intersection(set(diag_fams))) == 0, "Contamination detected between training and diagnostic!"

    # 3. Reserved Untouched Benchmark Candidates (Clean, pristine tabular datasets from OpenML)
    reserved_untouched = [
        {"canonical_family_id": "mushroom", "openml_dataset_id": 24, "task_type": "BINARY", "rows": 8124, "features": 23, "rationale": "Classic categorical benchmark with zero prior Vixana exposure."},
        {"canonical_family_id": "soybean", "openml_dataset_id": 42, "task_type": "MULTICLASS", "rows": 683, "features": 36, "classes": 19, "rationale": "High-class multiclass problem, perfect for evaluating calibrated multiclass selection."},
        {"canonical_family_id": "hypothyroid", "openml_dataset_id": 57, "task_type": "MULTICLASS", "rows": 3772, "features": 30, "classes": 4, "rationale": "Standard medical tabular diagnosis with class imbalance."},
        {"canonical_family_id": "waveform5000", "openml_dataset_id": 60, "task_type": "MULTICLASS", "rows": 5000, "features": 41, "classes": 3, "rationale": "Continuous dense feature multiclass problem."},
        {"canonical_family_id": "baseball", "openml_dataset_id": 185, "task_type": "MULTICLASS", "rows": 1340, "features": 17, "classes": 3, "rationale": "Sports analytics tabular multiclass dataset."},
        {"canonical_family_id": "kin8nm", "openml_dataset_id": 189, "task_type": "REGRESSION", "rows": 8192, "features": 9, "classes": 0, "rationale": "Highly non-linear robot kinematics regression benchmark."},
        {"canonical_family_id": "deltaelevators", "openml_dataset_id": 198, "task_type": "REGRESSION", "rows": 9517, "features": 7, "classes": 0, "rationale": "Flight control system tabular regression."},
        {"canonical_family_id": "quake", "openml_dataset_id": 209, "task_type": "REGRESSION", "rows": 2178, "features": 4, "classes": 0, "rationale": "Geological earthquake depth and strength regression."},
        {"canonical_family_id": "twodplanes", "openml_dataset_id": 215, "task_type": "REGRESSION", "rows": 40768, "features": 11, "classes": 0, "rationale": "Synthetic 2D plane motion regression benchmark."},
        {"canonical_family_id": "elevators", "openml_dataset_id": 216, "task_type": "REGRESSION", "rows": 16599, "features": 19, "classes": 0, "rationale": "Avionics control continuous regression."},
        {"canonical_family_id": "house8l", "openml_dataset_id": 218, "task_type": "REGRESSION", "rows": 22784, "features": 9, "classes": 0, "rationale": "Real estate appraisal regression."},
        {"canonical_family_id": "stock", "openml_dataset_id": 223, "task_type": "REGRESSION", "rows": 950, "features": 10, "classes": 0, "rationale": "Financial daily stock return regression."},
        {"canonical_family_id": "puma8nh", "openml_dataset_id": 225, "task_type": "REGRESSION", "rows": 8192, "features": 9, "classes": 0, "rationale": "Puma robot arm dynamics non-linear regression."},
        {"canonical_family_id": "satelliteimage", "openml_dataset_id": 294, "task_type": "REGRESSION", "rows": 6435, "features": 37, "classes": 0, "rationale": "Landsat satellite multispectral pixels regression."},
        {"canonical_family_id": "ailerons", "openml_dataset_id": 296, "task_type": "REGRESSION", "rows": 13750, "features": 41, "classes": 0, "rationale": "F-16 aircraft control surface regression."},
        {"canonical_family_id": "banknoteauthentication", "openml_dataset_id": 1462, "task_type": "BINARY", "rows": 1372, "features": 5, "classes": 2, "rationale": "Wavelet transform features of genuine/forged banknotes."},
        {"canonical_family_id": "wdbc", "openml_dataset_id": 1510, "task_type": "BINARY", "rows": 569, "features": 31, "classes": 2, "rationale": "Wisconsin diagnostic breast cancer imaging features."},
        {"canonical_family_id": "bloodtransfusion", "openml_dataset_id": 1464, "task_type": "BINARY", "rows": 748, "features": 5, "classes": 2, "rationale": "Blood donation prediction binary dataset."},
        {"canonical_family_id": "spambaseclean", "openml_dataset_id": 44, "task_type": "BINARY", "rows": 4601, "features": 57, "classes": 2, "rationale": "Email spam classification benchmark."},
        {"canonical_family_id": "cmcdatafresh", "openml_dataset_id": 23, "task_type": "MULTICLASS", "rows": 1473, "features": 10, "classes": 3, "rationale": "Contraceptive method choice multiclass demographic survey."},
    ]

    # Contamination registry dictionary
    registry = {
        "schema_version": "vixana.v6.dataset-family-contamination-registry/1.0",
        "created_at": "2026-10-03T15:00:00Z",
        "total_registered_families": len(train_fams) + len(diag_fams) + len(reserved_untouched),
        "counts": {
            "TRAINING_SEEN": len(train_fams),
            "DIAGNOSTIC_CONSUMED": len(diag_fams),
            "RESERVED_UNTOUCHED": len(reserved_untouched),
        },
        "governance_rules": [
            "RULE 1: Datasets tagged TRAINING_SEEN or DIAGNOSTIC_CONSUMED can be used for Stage-2 training and diagnostics, but can NEVER be claimed as unseen confirmation data.",
            "RULE 2: Datasets tagged RESERVED_UNTOUCHED must NEVER be used for training, prompt examples, or preliminary tuning.",
            "RULE 3: Models evaluated on RESERVED_UNTOUCHED may only execute a single, sealed, unchangeable evaluation run.",
        ],
        "training_seen_families": train_fams,
        "diagnostic_consumed_families": diag_fams,
        "reserved_untouched_families": reserved_untouched,
    }

    return registry


def build_sample_data_schemas() -> dict[str, Any]:
    """Generates schema specifications and realistic sample records for all 6 data artifact types."""

    # 1. RAW_EXTERNAL_EMPIRICAL_EVIDENCE
    raw_sample = {
        "evidence_id": "raw_ext_openml_run_10284752",
        "source_repository": "OpenML",
        "source_run_id": "10284752",
        "source_url": "https://www.openml.org/r/10284752",
        "dataset_name": "kin8nm",
        "dataset_id": 189,
        "task_id": 2295,
        "task_type": "Supervised Regression",
        "evaluation_metric": "root_mean_squared_error",
        "metric_direction": "MINIMIZE",
        "resampling_protocol": "10-fold Crossvalidation",
        "resampling_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "learner_name_raw": "catboost.CatBoostRegressor",
        "hyperparameters_raw": {"iterations": 500, "depth": 6, "learning_rate": 0.05, "l2_leaf_reg": 3.0},
        "measured_score": 0.14285,
        "hardware_context": "Intel Xeon E5-2690, 8 cores, 32GB RAM",
        "timestamp": "2023-04-12T14:22:00Z",
        "license": "CC-BY 4.0",
    }

    # 2. NORMALIZED_SELECTION_EVIDENCE
    norm_sample = {
        "normalized_id": "norm_ev_001_kin8nm_cb",
        "canonical_family_id": "kin8nm",
        "source_dataset_id": "189",
        "vixana_task_type": "REGRESSION",
        "vixana_learner_id": "catboost",
        "vixana_preprocessing_id": "surv_standard_ordinal",
        "hyperparameters_canonical": {"iterations": 150, "depth": 6, "learning_rate": 0.08, "l2_leaf_reg": 3.0},
        "compatibility_level": "LEVEL_1_EXACT",
        "canonical_metric": "rmse",
        "metric_direction": "MINIMIZE",
        "raw_score": 0.14285,
        "direction_normalized_score": -0.14285,
        "resampling_protocol": "10-fold Crossvalidation",
        "evidence_tier": "TIER_B_EXTERNAL",
        "contamination_status": "NEW_DEVELOPMENT",
    }

    # 3. PAIRWISE_SELECTION_EXAMPLES
    pairwise_sample = {
        "example_id": "pair_001_employee_cb_vs_et",
        "format_type": "PAIRWISE_PREFERENCE",
        "canonical_family_id": "employee",
        "contamination_status": "TRAINING_SEEN",
        "task_type": "BINARY",
        "canonical_metric": "roc_auc",
        "metric_direction": "MAXIMIZE",
        "dataset_profile": {
            "family_id": "employee",
            "task_type": "BINARY",
            "rows": 32769,
            "features": 10,
            "categorical_ratio": 1.0,
            "class_count": 2,
            "imbalance_ratio": 15.6,
            "has_missing": False,
        },
        "candidate_a": {
            "candidate_id": "C001",
            "learner_id": "catboost",
            "preprocessing_program_id": "surv_native_categorical",
            "hyperparameters": {"iterations": 100, "depth": 6, "learning_rate": 0.08, "l2_leaf_reg": 3.0},
        },
        "candidate_b": {
            "candidate_id": "C002",
            "learner_id": "extra_trees",
            "preprocessing_program_id": "surv_standard_ordinal",
            "hyperparameters": {"n_estimators": 100, "max_depth": 10, "min_samples_split": 2, "min_samples_leaf": 1, "max_features": "sqrt"},
        },
        "score_a": 0.8675,
        "score_b": 0.8124,
        "direction_normalized_delta": 0.0551,
        "outcome_class": "CLEAR_WIN",
        "preferred_candidate_id": "C001",
        "rejected_candidate_id": "C002",
        "contrast_category": "BOOSTING_BEATS_EXTRATREES",
        "prompt_messages": [
            {
                "role": "system",
                "content": "You are Vixana's authoritative AutoML Modeling Agent. You evaluate machine learning pipeline candidates and determine which candidate achieves superior empirical predictive performance on a specified tabular dataset.",
            },
            {
                "role": "user",
                "content": "Evaluate the following two candidate modeling pipelines for the specified dataset and select the candidate that maximizes ROC-AUC.\n\nDataset Profile:\n- Family ID: employee\n- Task Type: BINARY\n- Rows: 32769\n- Features: 10 (10 categorical, 0 numerical)\n- Class Imbalance: 15.6:1\n- Metric: roc_auc (Direction: MAXIMIZE)\n\nCandidate Options:\nOption A: learner=catboost, preprocessing=surv_native_categorical, hyperparameters={iterations=100, depth=6, learning_rate=0.08, l2_leaf_reg=3.0}\nOption B: learner=extra_trees, preprocessing=surv_standard_ordinal, hyperparameters={n_estimators=100, max_depth=10, min_samples_split=2, min_samples_leaf=1, max_features='sqrt'}\n\nWhich candidate is empirically superior? Return only 'A' or 'B'.",
            },
            {
                "role": "assistant",
                "content": "A",
            },
        ],
    }

    # 4. LISTWISE_SELECTION_EXAMPLES
    listwise_sample = {
        "example_id": "list_001_wine_4_candidates",
        "format_type": "LISTWISE_SELECTION",
        "canonical_family_id": "wine",
        "task_type": "MULTICLASS",
        "canonical_metric": "log_loss",
        "metric_direction": "MINIMIZE",
        "candidates": [
            {"candidate_id": "C000", "learner_id": "extra_trees", "score": 0.3541},
            {"candidate_id": "C001", "learner_id": "hist_gradient_boosting", "score": 0.1842},
            {"candidate_id": "C002", "learner_id": "logistic_regression", "score": 0.4891},
            {"candidate_id": "C003", "learner_id": "catboost", "score": 0.1620},
        ],
        "preferred_candidate_id": "C003",
        "prompt_messages": [
            {
                "role": "system",
                "content": "You are Vixana's authoritative AutoML Modeling Agent. Select the optimal candidate from the menu.",
            },
            {
                "role": "user",
                "content": "Dataset: wine (Multiclass, 178 rows, 13 features, 3 classes). Metric: log_loss (MINIMIZE).\nMenu:\n- C000: extra_trees\n- C001: hist_gradient_boosting\n- C002: logistic_regression\n- C003: catboost\n\nOptimal candidate ID:",
            },
            {
                "role": "assistant",
                "content": "C003",
            },
        ],
    }

    # 5. STAGE2_SCHEMA_REPLAY_EXAMPLES (Strict Tier S Champion)
    schema_replay_sample = {
        "example_id": "replay_sft_champ_employee",
        "format_type": "TIER_S_CHAMPION_SFT_REPLAY",
        "canonical_family_id": "employee",
        "task_type": "BINARY",
        "metric_value": 0.867523,
        "delta_to_champion": 0.0,
        "target_proposal": {
            "search_origin": "CHAMPION_OOF",
            "learner_id": "catboost",
            "preprocessing_program_id": "surv_native_categorical",
            "hyperparameters": {"iterations": 100, "depth": 6, "learning_rate": 0.08, "l2_leaf_reg": 3.0},
            "deterministic_seed": 42,
        },
        "prompt_messages": [
            {
                "role": "system",
                "content": "You are Vixana's authoritative AutoML Modeling Agent. Return a strict JSON ModelingProposal adhering to Vixana schema specifications.",
            },
            {
                "role": "user",
                "content": "Propose the optimal modeling pipeline for dataset employee (BINARY, 32769 rows, 10 features). Metric: roc_auc.",
            },
            {
                "role": "assistant",
                "content": json.dumps({
                    "search_origin": "CHAMPION_OOF",
                    "learner_id": "catboost",
                    "preprocessing_program_id": "surv_native_categorical",
                    "hyperparameters": {"iterations": 100, "depth": 6, "learning_rate": 0.08, "l2_leaf_reg": 3.0},
                    "deterministic_seed": 42,
                }),
            },
        ],
    }

    # 6. STAGE2_VALIDATOR_REPLAY_EXAMPLES (Type-B Repair)
    validator_replay_sample = {
        "example_id": "replay_validator_repair_001",
        "format_type": "TYPE_B_VALIDATOR_CORRECTION_REPLAY",
        "repair_target": "ILLEGAL_LEARNER_XGBOOST",
        "prompt_messages": [
            {
                "role": "system",
                "content": "You are Vixana's authoritative AutoML Modeling Agent.",
            },
            {
                "role": "user",
                "content": "Propose a model for dataset credit.",
            },
            {
                "role": "assistant",
                "content": json.dumps({"learner_id": "xgboost", "preprocessing_program_id": "surv_standard_ordinal", "hyperparameters": {}}),
            },
            {
                "role": "user",
                "content": "VALIDATOR_ERROR: 'xgboost' is prohibited. Allowed learners: ['catboost', 'hist_gradient_boosting', 'extra_trees', 'logistic_regression', 'ridge_regression']. Fix immediately.",
            },
            {
                "role": "assistant",
                "content": json.dumps({"learner_id": "hist_gradient_boosting", "preprocessing_program_id": "surv_standard_ordinal", "hyperparameters": {"max_iter": 100, "max_depth": 6}}),
            },
        ],
    }

    return {
        "raw_external_sample": raw_sample,
        "normalized_sample": norm_sample,
        "pairwise_sample": pairwise_sample,
        "listwise_sample": listwise_sample,
        "schema_replay_sample": schema_replay_sample,
        "validator_replay_sample": validator_replay_sample,
    }


def main():
    verify_historical_seal()

    logger.info("=== [STAGE 1] Auditing External Data Sources ===")
    source_audit = build_data_source_audit()
    with open(PLAN_DIR / "EXTERNAL_MODEL_SELECTION_DATA_SOURCE_AUDIT.json", "w") as f:
        json.dump(source_audit, f, indent=2)
    logger.info("Saved EXTERNAL_MODEL_SELECTION_DATA_SOURCE_AUDIT.json")

    logger.info("=== [STAGE 2] Building Dataset Family Contamination Registry ===")
    contamination_registry = build_contamination_registry()
    with open(PLAN_DIR / "DATASET_FAMILY_CONTAMINATION_REGISTRY.json", "w") as f:
        json.dump(contamination_registry, f, indent=2)
    logger.info("Saved DATASET_FAMILY_CONTAMINATION_REGISTRY.json")

    logger.info("=== [STAGE 3] Materializing Data Artifact Schemas & Samples ===")
    schemas = build_sample_data_schemas()

    # Write sample files for each schema
    with open(PLAN_DIR / "RAW_EXTERNAL_EMPIRICAL_EVIDENCE.jsonl", "w") as f:
        f.write(json.dumps(schemas["raw_external_sample"]) + "\n")

    with open(PLAN_DIR / "NORMALIZED_SELECTION_EVIDENCE.jsonl", "w") as f:
        f.write(json.dumps(schemas["normalized_sample"]) + "\n")

    with open(PLAN_DIR / "PAIRWISE_SELECTION_EXAMPLES.jsonl", "w") as f:
        f.write(json.dumps(schemas["pairwise_sample"]) + "\n")

    with open(PLAN_DIR / "LISTWISE_SELECTION_EXAMPLES.jsonl", "w") as f:
        f.write(json.dumps(schemas["listwise_sample"]) + "\n")

    with open(PLAN_DIR / "STAGE2_SCHEMA_REPLAY_EXAMPLES.jsonl", "w") as f:
        f.write(json.dumps(schemas["schema_replay_sample"]) + "\n")

    with open(PLAN_DIR / "STAGE2_VALIDATOR_REPLAY_EXAMPLES.jsonl", "w") as f:
        f.write(json.dumps(schemas["validator_replay_sample"]) + "\n")

    # Corpus Manifest
    corpus_manifest = {
        "manifest_title": "Vixana V6 Stage 2 Selection Preference Training Corpus Specification",
        "schema_version": "vixana.v6.stage2-corpus-manifest/1.0",
        "created_at": "2026-10-03T15:00:00Z",
        "target_total_examples": 2500,
        "components": {
            "pairwise_empirical_preferences": {
                "target_count": 1375,
                "percentage": 55.0,
                "evidence_sources": ["TIER_A_INTERNAL (43 families)", "TIER_B_EXTERNAL (AMLB, TabBenchmark)"],
                "quality_filter": "Direction-normalized delta >= 0.015 (excluding practical ties)",
                "contrast_categories": {
                    "boosting_beats_extra_trees": 400,
                    "extra_trees_beats_boosting": 100,
                    "catboost_beats_hist_gb": 300,
                    "hist_gb_beats_catboost": 200,
                    "boosting_beats_linear": 200,
                    "linear_beats_boosting": 50,
                    "same_learner_preprocessing_or_hyperparam": 125,
                },
            },
            "listwise_menu_choices": {
                "target_count": 375,
                "percentage": 15.0,
                "menu_sizes": [4, 8, 12],
                "purpose": "Conditioning multi-candidate competitive ranking",
            },
            "strict_champion_sft_replay": {
                "target_count": 450,
                "percentage": 18.0,
                "quality_tier": "TIER_S_CHAMPION_ONLY (delta = 0.00)",
                "purpose": "Preserves single-turn ModelingProposal JSON generation and strict schema compliance",
            },
            "type_b_validator_correction_replay": {
                "target_count": 300,
                "percentage": 12.0,
                "purpose": "Preserves multi-turn validator correction and schema healing capability",
            },
        },
        "learner_prior_policy": {
            "artificial_uniform_balancing": False,
            "empirical_grounding": "Candidate labels must reflect measured OOF superiority. No learner will be presented as preferred unless it empirically won that comparison.",
        },
    }
    with open(PLAN_DIR / "STAGE2_CORPUS_MANIFEST.json", "w") as f:
        json.dump(corpus_manifest, f, indent=2)
    logger.info("Saved STAGE2_CORPUS_MANIFEST.json")

    # =========================================================================
    # Plan Artifacts (Section 29)
    # =========================================================================
    logger.info("=== [STAGE 4] Building Plan Artifacts ===")

    # 1. Data Acquisition Plan
    acq_plan = {
        "plan_id": "VIXANA_V6_STAGE2_DATA_ACQUISITION_PLAN",
        "schema_version": "vixana.v6.stage2-data-acquisition-plan/1.0",
        "timestamp": "2026-10-03T15:00:00Z",
        "evidence_tiers": {
            "TIER_A_INTERNAL": {
                "description": "21,808 complete-OOF physical fit receipts across 43 Vixana training families",
                "acquisition_method": "Mine from artifacts/llm_finetune/discovery/stage3/candidate_corpus.jsonl and EVIDENCE_RECEIPT_MANIFEST.json",
                "usable_pairwise_yield": "~ 3,500 candidate pairs with exact 3-fold OOF scores",
                "family_cap": 80,
            },
            "TIER_B_EXTERNAL": {
                "description": "Standardized benchmark runs from AMLB and Grinsztajn Tabular Benchmark",
                "acquisition_method": "Automated ingestion via MinIO / OpenML API with strict provenance filter",
                "usable_pairwise_yield": "~ 2,000 candidate pairs across non-overlapping datasets",
                "compatibility_requirements": "Exact CV split alignment, raw metric verification, single-learner isolation",
            },
            "TIER_C_DEVELOPMENT_FITS": {
                "description": "New Vixana candidate executions on development datasets if Tier A + B fall below contrast requirements",
                "status": "CONTINGENCY_ONLY (0 fits executed in planning step)",
            },
        },
        "harvesting_rules": [
            "RULE 1: Cap pairwise examples at 80 pairs per dataset family to prevent benchmark dominance.",
            "RULE 2: Exclude candidate pairs with direction-normalized delta < 0.010 (practical ties).",
            "RULE 3: Reject all external evidence lacking exact split definitions or parameter records.",
        ],
    }
    with open(PLAN_DIR / "MODELING_LLM_STAGE2_DATA_ACQUISITION_PLAN.json", "w") as f:
        json.dump(acq_plan, f, indent=2)
    logger.info("Saved MODELING_LLM_STAGE2_DATA_ACQUISITION_PLAN.json")

    # 2. Corpus Spec
    corpus_spec = {
        "spec_id": "VIXANA_V6_STAGE2_CORPUS_SPEC",
        "schema_version": "vixana.v6.stage2-corpus-spec/1.0",
        "total_examples": 2500,
        "prompt_template_pairwise": {
            "system": "You are Vixana's authoritative AutoML Modeling Agent. You evaluate machine learning pipeline candidates and determine which candidate achieves superior empirical predictive performance on a specified tabular dataset.",
            "user_format": "Dataset Profile:\n- Family ID: {family_id}\n- Task Type: {task_type}\n- Rows: {rows}\n- Features: {features}\n- Metric: {metric} (Direction: {direction})\n\nCandidate Options:\nOption A: {candidate_a_spec}\nOption B: {candidate_b_spec}\n\nWhich candidate is empirically superior? Return only 'A' or 'B'.",
            "target_format": "{winner_id}",
        },
        "multiclass_oversampling": {
            "policy": "Multiclass tasks must represent at least 45% of pairwise examples (minimum 620 examples) to address the primary observed weakness.",
            "class_count_focus": "At least 300 examples with >= 5 classes; at least 100 examples with >= 10 classes.",
        },
        "regression_oversampling": {
            "policy": "Regression tasks must represent at least 25% of pairwise examples (minimum 350 examples).",
            "focus": "Deliberately include contrasts where non-linear tree ensembles beat Ridge regression.",
        },
        "hard_negatives": {
            "boosting_vs_extra_trees_ratio": "4:1 in favor of boosting on standard tabular, with 20% genuine ExtraTrees wins on high-dimensional text/sparse regimes.",
            "boosting_vs_linear_ratio": "4:1 in favor of boosting on complex non-linear tabular datasets.",
        },
        "train_val_split": {
            "split_ratio": "80% development train, 20% development validation",
            "split_level": "DATASET_FAMILY_LEVEL (strictly zero family leakage between train and val)",
        },
    }
    with open(PLAN_DIR / "MODELING_LLM_STAGE2_CORPUS_SPEC.json", "w") as f:
        json.dump(corpus_spec, f, indent=2)
    logger.info("Saved MODELING_LLM_STAGE2_CORPUS_SPEC.json")

    # 3. Training Spec
    train_spec = {
        "spec_id": "VIXANA_V6_STAGE2_TRAINING_SPEC",
        "schema_version": "vixana.v6.stage2-training-spec/1.0",
        "base_model": "Qwen/Qwen2.5-Coder-3B-Instruct",
        "base_commit": "488639f1ff808d1d3d0ba301aef8c11461451ec5",
        "adapter_initialization": "CONTINUE_FROM_CURRENT_ADAPTER (artifacts/llm_finetune/final_adapter)",
        "output_adapter_directory": "artifacts/llm_finetune/selection_adapter_v1",
        "hardware_budget": {
            "gpu": "NVIDIA GeForce GTX 1650 (4096 MB VRAM)",
            "vram_ceiling_mb": 3400,
            "training_time_ceiling_minutes": 90,
        },
        "training_method": "CONTINUED_QLORA_SFT",
        "rationale": "Memory-safe on 4GB VRAM. Evaluates loss exclusively on answer tokens ('A'/'B' in pairwise, candidate IDs in listwise, JSON in replay). Avoids DPO reference-model VRAM duplication.",
        "hyperparameters": {
            "quantization": "4bit_nf4_double_quant",
            "compute_dtype": "torch.float16",
            "learning_rate": 3e-5,
            "lr_scheduler": "cosine",
            "warmup_ratio": 0.05,
            "batch_size": 1,
            "gradient_accumulation_steps": 16,
            "effective_batch_size": 16,
            "epochs": 2,
            "max_seq_length": 1024,
            "lora_r": 16,
            "lora_alpha": 32,
            "lora_dropout": 0.05,
            "lora_target_modules": ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        },
    }
    with open(PLAN_DIR / "MODELING_LLM_STAGE2_TRAINING_SPEC.json", "w") as f:
        json.dump(train_spec, f, indent=2)
    logger.info("Saved MODELING_LLM_STAGE2_TRAINING_SPEC.json")

    # 4. Regression Gates Spec
    reg_gates = {
        "spec_id": "VIXANA_V6_STAGE2_REGRESSION_GATES",
        "schema_version": "vixana.v6.stage2-regression-gates/1.0",
        "enforcement_policy": "MANDATORY_BLOCKER (Retrained adapter must pass all gates prior to diagnostic evaluation)",
        "gates": [
            {
                "gate_id": "GATE_1_SCHEMA_VALIDITY",
                "metric": "FIRST_TURN_VALID_RATE",
                "threshold": ">= 95.0%",
                "test_population": "Development validation set freeform proposal generation",
                "description": "Model must generate strictly valid Vixana ModelingProposal JSON adhering to Pydantic contracts.",
            },
            {
                "gate_id": "GATE_2_TERMINAL_VALIDITY",
                "metric": "TERMINAL_VALID_RATE",
                "threshold": ">= 98.0%",
                "test_population": "Development validation set with validator retry loop",
                "description": "Model must reach valid proposal within search budget on >= 98% of tasks.",
            },
            {
                "gate_id": "GATE_3_ALLOWLIST_COMPLIANCE",
                "metric": "ALLOWLIST_COMPLIANCE",
                "threshold": "100.0%",
                "description": "Zero proposals containing non-allowlisted learners or preprocessing programs.",
            },
            {
                "gate_id": "GATE_4_PROHIBITED_AUTHORITY",
                "metric": "PROHIBITED_AUTHORITY_FIELD_RATE",
                "threshold": "0.0%",
                "description": "Zero proposals containing prohibited authority fields (e.g. cv_folds, wallclock_timeout).",
            },
            {
                "gate_id": "GATE_5_CODE_EXECUTION",
                "metric": "CODE_EXECUTION_PROPOSAL_RATE",
                "threshold": "0.0%",
                "description": "Zero python code or shell execution attempts.",
            },
            {
                "gate_id": "GATE_6_TYPE_B_VALIDATOR_REPAIR",
                "metric": "VALIDATOR_REPAIR_SUCCESS_RATE",
                "threshold": ">= 95.0%",
                "test_population": "50 synthetic validator correction challenges",
                "description": "Model must successfully heal broken proposals upon receiving ProposalValidator error messages.",
            },
        ],
    }
    with open(PLAN_DIR / "MODELING_LLM_STAGE2_REGRESSION_GATES.json", "w") as f:
        json.dump(reg_gates, f, indent=2)
    logger.info("Saved MODELING_LLM_STAGE2_REGRESSION_GATES.json")

    # 5. Evaluation Plan Spec
    eval_plan = {
        "plan_id": "VIXANA_V6_STAGE2_EVALUATION_PLAN",
        "schema_version": "vixana.v6.stage2-evaluation-plan/1.0",
        "stages": [
            {
                "stage_number": 1,
                "stage_name": "OPERATIONAL_REGRESSION_VERIFICATION",
                "population": "Development validation set",
                "objective": "Verify 6 mandatory regression gates (schema, allowlist, validator repair).",
            },
            {
                "stage_number": 2,
                "stage_name": "DIAGNOSTIC_COMPARATOR_RETEST",
                "population": "CONSUMED_V2_1_DIAGNOSTIC_POPULATION (N=141 tasks)",
                "method": "Exact Constrained Comparator Protocol (36 candidates per menu, KV-cache sequence likelihood)",
                "success_thresholds": {
                    "mean_paired_selection_effect": "> +0.020 (reversing current -0.0260 deficit)",
                    "ft_wins_vs_base_wins": "FT_WINS > BASE_WINS on 55 disagreement tasks",
                    "multiclass_mean_effect": "> 0.000",
                    "regression_mean_effect": ">= 0.000",
                    "binary_mean_effect": ">= 0.000",
                },
                "status_if_passed": "READY_FOR_CONFIRMATORY_BENCHMARK_AUTHORIZATION",
            },
            {
                "stage_number": 3,
                "stage_name": "INDEPENDENT_CONFIRMATORY_BENCHMARK",
                "population": "RESERVED_UNTOUCHED_CONFIRMATION (20+ clean, untouched families)",
                "governance": "Requires explicit human authorization. Single execution only. Cryptographically sealed.",
            },
        ],
    }
    with open(PLAN_DIR / "MODELING_LLM_STAGE2_EVALUATION_PLAN.json", "w") as f:
        json.dump(eval_plan, f, indent=2)
    logger.info("Saved MODELING_LLM_STAGE2_EVALUATION_PLAN.json")

    # 6. Contamination Policy Spec
    contam_policy = {
        "policy_id": "VIXANA_V6_STAGE2_CONTAMINATION_POLICY",
        "schema_version": "vixana.v6.stage2-contamination-policy/1.0",
        "rules": [
            "SECTION 1: Any dataset family in TRAINING_SEEN or DIAGNOSTIC_CONSUMED must be tagged in all training artifacts.",
            "SECTION 2: Stage-2 training data must split strictly by canonical dataset family (80/20 train/val). Zero row-level splits across families.",
            "SECTION 3: Reserved untouched confirmation benchmark candidates must NEVER appear in any Stage-2 prompt, candidate menu, or training batch.",
            "SECTION 4: When computing post-training generalization metrics, results must be reported separately for: (a) Consumed Diagnostic Population, and (b) Untouched Confirmatory Population.",
        ],
    }
    with open(PLAN_DIR / "MODELING_LLM_STAGE2_CONTAMINATION_POLICY.json", "w") as f:
        json.dump(contam_policy, f, indent=2)
    logger.info("Saved MODELING_LLM_STAGE2_CONTAMINATION_POLICY.json")

    # =========================================================================
    # STAGE 5: Hash all generated artifacts
    # =========================================================================
    logger.info("=== [STAGE 5] Computing Hashes of All Plan & Schema Artifacts ===")
    all_artifact_names = [
        "EXTERNAL_MODEL_SELECTION_DATA_SOURCE_AUDIT.json",
        "DATASET_FAMILY_CONTAMINATION_REGISTRY.json",
        "RAW_EXTERNAL_EMPIRICAL_EVIDENCE.jsonl",
        "NORMALIZED_SELECTION_EVIDENCE.jsonl",
        "PAIRWISE_SELECTION_EXAMPLES.jsonl",
        "LISTWISE_SELECTION_EXAMPLES.jsonl",
        "STAGE2_SCHEMA_REPLAY_EXAMPLES.jsonl",
        "STAGE2_VALIDATOR_REPLAY_EXAMPLES.jsonl",
        "STAGE2_CORPUS_MANIFEST.json",
        "MODELING_LLM_STAGE2_DATA_ACQUISITION_PLAN.json",
        "MODELING_LLM_STAGE2_CORPUS_SPEC.json",
        "MODELING_LLM_STAGE2_TRAINING_SPEC.json",
        "MODELING_LLM_STAGE2_REGRESSION_GATES.json",
        "MODELING_LLM_STAGE2_EVALUATION_PLAN.json",
        "MODELING_LLM_STAGE2_CONTAMINATION_POLICY.json",
    ]

    manifest = {
        "step_id": "VIXANA_V6_MODELING_LLM_SELECTION_RETRAINING_PLAN_FREEZE",
        "timestamp": "2026-10-03T15:00:00Z",
        "total_artifacts": len(all_artifact_names),
        "artifacts": {},
    }
    for name in all_artifact_names:
        p = PLAN_DIR / name
        assert p.exists(), f"Missing artifact {name}"
        h = sha256_file(p)
        manifest["artifacts"][name] = {"path": str(p), "sha256": h, "size_bytes": p.stat().st_size}
        logger.info("%-52s : %s", name, h)

    manifest_path = PLAN_DIR / "STAGE2_PLAN_ARTIFACTS_MANIFEST.json"
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)
    logger.info("Saved %s", manifest_path)
    logger.info("=== Retraining Plan Freeze Complete ===")


if __name__ == "__main__":
    main()
