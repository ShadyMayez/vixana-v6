#!/usr/bin/env python3
"""Generate Vixana model/preprocessing diversity registries and YAML skills.

Usage:
  python generate_scaffold.py /path/to/Vixana
"""
from pathlib import Path
import shutil
import sys

MODEL_REGISTRY = """classification:\n  logistic_regression:\n    family: linear\n    needs_scaling: true\n    best_for: [baseline, interpretable, small_medium_tabular]\n  linear_svc:\n    family: linear_margin\n    needs_scaling: true\n    best_for: [high_dimensional, text_tfidf]\n  random_forest:\n    family: tree_ensemble\n    needs_scaling: false\n    best_for: [mixed_features, robust_baseline]\n  extra_trees:\n    family: tree_ensemble\n    needs_scaling: false\n    best_for: [fast_tree_baseline, noisy_features]\n  xgboost:\n    family: gradient_boosting\n    needs_scaling: false\n    best_for: [tabular_accuracy, imbalance]\n  lightgbm:\n    family: gradient_boosting\n    needs_scaling: false\n    best_for: [large_tabular, fast_accuracy]\n  catboost:\n    family: gradient_boosting\n    needs_scaling: false\n    best_for: [categorical_heavy, high_cardinality]\n  svc:\n    family: kernel\n    needs_scaling: true\n    best_for: [small_nonlinear]\n  knn:\n    family: distance\n    needs_scaling: true\n    best_for: [clustered_small_data]\n  gaussian_nb:\n    family: probabilistic\n    needs_scaling: false\n    best_for: [fast_baseline]\n  mlp:\n    family: neural\n    needs_scaling: true\n    best_for: [nonlinear_numeric_enough_rows]\n"""

PREPROCESSING_REGISTRY = """strategies:\n  standard_ohe:\n    scaler: StandardScaler\n    categorical: OneHotEncoder\n    best_for: [linear, svm, neural, low_cardinality]\n  robust_ohe:\n    scaler: RobustScaler\n    categorical: OneHotEncoder\n    best_for: [outliers, linear, svm]\n  no_scaling_target:\n    scaler: null\n    categorical: TargetEncoder\n    best_for: [boosting, high_cardinality]\n    guardrail: cross_fold_target_encoding_required\n  no_scaling_frequency:\n    scaler: null\n    categorical: FrequencyEncoder\n    best_for: [tree_models, high_cardinality]\n  catboost_native:\n    scaler: null\n    categorical: native\n    best_for: [catboost, categorical_heavy]\n  pca_standard_ohe:\n    scaler: StandardScaler\n    categorical: OneHotEncoder\n    dim_reduction: PCA_or_TruncatedSVD\n    best_for: [wide_data, linear, svm]\n  kbest_target:\n    scaler: StandardScaler\n    categorical: TargetEncoder\n    feature_selection: SelectKBest\n    guardrail: fit_on_train_only\n  polynomial_standard:\n    scaler: StandardScaler\n    categorical: OneHotEncoder\n    polynomial_degree: 2\n    best_for: [linear_interactions]\n"""


def write_if_missing(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(content, encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python generate_scaffold.py /path/to/Vixana")
        return 2
    root = Path(sys.argv[1]).expanduser().resolve()
    write_if_missing(root / "backend/registries/model_registry.yaml", MODEL_REGISTRY)
    write_if_missing(root / "backend/registries/preprocessing_registry.yaml", PREPROCESSING_REGISTRY)
    skill_dir = root / "backend/skills"
    skill_dir.mkdir(parents=True, exist_ok=True)
    source_dir = Path(__file__).resolve().parents[1] / "references" / "builtin_skill_yamls"
    if source_dir.exists():
        for src in source_dir.glob("*.yaml"):
            dst = skill_dir / src.name
            if not dst.exists():
                shutil.copy2(src, dst)
    print(f"Generated Vixana diversity registries at {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
