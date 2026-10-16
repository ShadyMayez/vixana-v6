#!/usr/bin/env python3
"""Comprehensive Generator for Vixana V6 D3 Schema Correctness and Expansion Catalogs.

STEP_ID: VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1
Generates:
- PREPROCESSING_SCHEMA_CATALOG.json & .md
- FEATURE_ENGINEERING_SCHEMA_CATALOG.json & .md
- MODEL_CAPABILITY_CATALOG.json & .md
- HYPERPARAMETER_SEARCH_SPACE_CATALOG.json & .md
- AUTOML_COMPATIBILITY_MATRIX.json & .md
- GENERAL_CASE_COVERAGE_MATRIX.json & .md
"""

from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path("artifacts/d3_schema_coverage")
BASE_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 1. PREPROCESSING SCHEMA CATALOG
# ---------------------------------------------------------------------------
prep_operators = [
    {
        "operator_id": "NOOP",
        "display_name": "No-Operation Pass-Through",
        "branch_kind": "ALL",
        "state_kind": "STATELESS",
        "uses_target": False,
        "parameters": {},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "Bitwise identity pass-through.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.NoopStep"
    },
    {
        "operator_id": "STRUCTURAL_DROP_CONSTANT",
        "display_name": "Structural Drop Constant Features",
        "branch_kind": "STRUCTURAL",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"tolerance": 1e-12},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "Drops columns with sample variance < tolerance on training partition.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.DropConstantStep"
    },
    {
        "operator_id": "STRUCTURAL_DROP_ALL_MISSING",
        "display_name": "Structural Drop 100% Missing Features",
        "branch_kind": "STRUCTURAL",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "Drops columns with 100% null entries. Fails closed with RuntimeRepresentationIncompatibilityError if all columns are dropped.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.DropAllMissingStep"
    },
    {
        "operator_id": "NUMERIC_IMPUTE_MEDIAN",
        "display_name": "Numeric Median Imputation",
        "branch_kind": "NUMERIC",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"add_indicator": True},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "Fitted median imputer. Supports add_indicator=True emitting {col}_is_missing indicator features.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.NumericMedianImputerStep"
    },
    {
        "operator_id": "NUMERIC_IMPUTE_MEAN",
        "display_name": "Numeric Mean Imputation",
        "branch_kind": "NUMERIC",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"add_indicator": True},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "description": "Fitted mean imputer. Supports add_indicator=True emitting {col}_is_missing indicator features.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.NumericMeanImputerStep"
    },
    {
        "operator_id": "NUMERIC_STANDARD_SCALE",
        "display_name": "Standard Z-Score Scaler",
        "branch_kind": "NUMERIC",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"eps": 1e-8},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "Calculates training-fold mean and std, transforming (x - mean) / std.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.StandardScalerStep"
    },
    {
        "operator_id": "NUMERIC_ROBUST_SCALE",
        "display_name": "Robust Median/IQR Scaler",
        "branch_kind": "NUMERIC",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"unit_variance": True},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "description": "Scales using training-fold median and IQR, resistant to extreme outliers.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.RobustScalerStep"
    },
    {
        "operator_id": "NUMERIC_MINMAX_SCALE",
        "display_name": "Min-Max Bounded Range Scaler",
        "branch_kind": "NUMERIC",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"feature_range": [0.0, 1.0]},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "description": "Scales continuous features linearly into [0, 1].",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.MinMaxScalerStep"
    },
    {
        "operator_id": "NUMERIC_QUANTILE_NORMAL",
        "display_name": "Quantile Non-Linear Normalizer",
        "branch_kind": "NUMERIC",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"n_quantiles": 100, "output_distribution": "normal"},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "description": "Maps empirical feature distribution to standard Gaussian via quantiles.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.QuantileNormalizerStep"
    },
    {
        "operator_id": "CATEGORICAL_ORDINAL",
        "display_name": "Categorical Deterministic Ordinal Encoding",
        "branch_kind": "CATEGORICAL",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"unknown_value": -1, "min_frequency": 2, "rare_token": "__RARE__"},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "Fitted lexical vocabulary mapping categories to dense integer ranks. Pools rare categories (< min_frequency) into '__RARE__', deterministically mapping unseen validation values.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.OrdinalEncoderStep"
    },
    {
        "operator_id": "CATEGORICAL_ONE_HOT",
        "display_name": "Categorical One-Hot / Dummy Encoding",
        "branch_kind": "CATEGORICAL",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"drop": "if_binary", "min_frequency": 2, "rare_token": "__RARE__"},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "description": "One-hot dummy indicator matrix. Enforces static memory checks against expansion width; pools rare categories below min_frequency.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.OneHotEncoderStep"
    },
    {
        "operator_id": "TRUNCATED_SVD_128",
        "display_name": "Truncated SVD Dimensionality Reduction",
        "branch_kind": "GLOBAL",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"n_components": 128, "seed": 42},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "description": "Reduces high-dimensional numeric/sparse features to 128 linear latent components. Fails closed with RuntimeRepresentationIncompatibilityError on raw text.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.TruncatedSVDStep"
    },
    {
        "operator_id": "PCA_64",
        "display_name": "Principal Component Analysis (64 Components)",
        "branch_kind": "GLOBAL",
        "state_kind": "FITTED_ON_TRAIN",
        "uses_target": False,
        "parameters": {"n_components": 64, "seed": 42},
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "description": "Orthogonal linear projection reducing continuous features to 64 principal axes.",
        "implementation_symbol": "backend.automl.v6.preprocessing_executor.PCAStep"
    },
    {
        "operator_id": "TARGET_ENCODING",
        "display_name": "Supervised Target Encoding (Excluded)",
        "branch_kind": "CATEGORICAL",
        "state_kind": "UNSUPPORTED",
        "uses_target": True,
        "parameters": {},
        "status_taxonomy": {
            "registered": False, "structurally_admissible": False, "compiler_accepted": False, "executable": False,
            "autonomously_searchable": False, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": True,
            "primary_status": "UNSUPPORTED_OR_STUBBED"
        },
        "description": "Explicitly unsupported by architecture to prevent target leakage and out-of-fold data contamination.",
        "implementation_symbol": None
    }
]

prep_catalog = {
    "schema_version": "2.0.0",
    "catalog_id": "VIXANA_V6_PREPROCESSING_SCHEMA_CATALOG_EXPANDED",
    "catalog_title": "Vixana V6 Deterministic Preprocessing Schema Catalog & Capability Status",
    "created_at_utc": "2026-10-12T18:30:00Z",
    "total_registered_operators": len(prep_operators),
    "operators": prep_operators,
}

with open(BASE_DIR / "PREPROCESSING_SCHEMA_CATALOG.json", "w") as f:
    json.dump(prep_catalog, f, indent=2)

# Markdown for Preprocessing
prep_md = f"""# Vixana V6 Preprocessing Schema Catalog (Expanded)

**Schema Version:** 2.0.0  
**Audit Step:** `VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1`  
**Total Operators Audited:** {len(prep_operators)}  

## 8-Level Status Taxonomy

Each operator is classified across 8 authoritative capability dimensions:
1. **REGISTERED**: Present in `DEFAULT_OPERATOR_REGISTRY`.
2. **STRUCTURALLY_ADMISSIBLE**: Syntactically valid in DAG programs.
3. **COMPILER_ACCEPTED**: Accepted by `PreprocessingCompiler` against resource/type constraints.
4. **EXECUTABLE**: Backed by a verified `backend.automl.v6.preprocessing_executor` transformation step.
5. **AUTONOMOUSLY_SEARCHABLE**: Emitted by deterministic recipe planners.
6. **NON_FITTING_VERIFIED**: Tested in `tests/v6/test_d3_schema_expansion.py` without empirical fitting.
7. **EMPIRICALLY_QUALIFIED**: Proven under native cgroup execution in D1/D2 synthetic challenges.
8. **UNSUPPORTED_OR_STUBBED**: Intentionally excluded, stubbed, or missing execution adapter.

## Operator Inventory

| Operator ID | Display Name | Branch | State Kind | Primary Status | Missing Indicators | Rare Pooling |
|---|---|---|---|---|---|---|
"""
for op in prep_operators:
    params = op["parameters"]
    ind = "YES (`{col}_is_missing`)" if params.get("add_indicator") else "N/A"
    rare = f"YES (`{params.get('rare_token')}`, min_freq={params.get('min_frequency')})" if "rare_token" in params else "N/A"
    prep_md += f"| `{op['operator_id']}` | {op['display_name']} | {op['branch_kind']} | {op['state_kind']} | **{op['status_taxonomy']['primary_status']}** | {ind} | {rare} |\n"

prep_md += """
### Critical Architectural Hardening Details
- **Missingness Indicators**: `NUMERIC_IMPUTE_MEDIAN` and `NUMERIC_IMPUTE_MEAN` support `add_indicator=True` emitting `{col}_is_missing` Boolean features for downstream modeling.
- **Rare-Category Pooling**: `CATEGORICAL_ORDINAL` and `CATEGORICAL_ONE_HOT` pool categories with training-set count `< min_frequency` into `rare_token="__RARE__"` and deterministically map unseen validation tokens to this pool.
- **Fail-Closed Degenerate Dataset Defense**: If all features in a table are dropped by structural filters, execution fails closed immediately with `RuntimeRepresentationIncompatibilityError`.
- **Target Encoding**: Explicitly rejected by design to prevent out-of-fold target leakage.
"""

with open(BASE_DIR / "PREPROCESSING_SCHEMA_CATALOG.md", "w") as f:
    f.write(prep_md)

# ---------------------------------------------------------------------------
# 2. FEATURE ENGINEERING SCHEMA CATALOG
# ---------------------------------------------------------------------------
fe_operators = [
    {
        "operator_id": "ADD",
        "display_name": "Element-Wise Addition",
        "category": "ROW_LOCAL_ARITHMETIC",
        "arity": 2,
        "input_types": ["NUMERIC", "NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 1.0,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "NON_FITTING_VERIFIED",
        "description": "Nonredundant addition over ordered numeric column pairs (col_a < col_b)."
    },
    {
        "operator_id": "SUBTRACT",
        "display_name": "Element-Wise Subtraction",
        "category": "ROW_LOCAL_ARITHMETIC",
        "arity": 2,
        "input_types": ["NUMERIC", "NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 1.0,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "NON_FITTING_VERIFIED",
        "description": "Nonredundant subtraction over ordered numeric column pairs (col_a < col_b)."
    },
    {
        "operator_id": "MULTIPLY",
        "display_name": "Element-Wise Product",
        "category": "ROW_LOCAL_ARITHMETIC",
        "arity": 2,
        "input_types": ["NUMERIC", "NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 1.5,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "EMPIRICALLY_QUALIFIED",
        "description": "Multiplication over ranked numeric column pairs."
    },
    {
        "operator_id": "SAFE_DIVIDE",
        "display_name": "Numerically Stable Ratio",
        "category": "ROW_LOCAL_ARITHMETIC",
        "arity": 2,
        "input_types": ["NUMERIC", "NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 2.0,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "EMPIRICALLY_QUALIFIED",
        "description": "Ratio calculation with 1e-6 epsilon stabilization."
    },
    {
        "operator_id": "IS_MISSING",
        "display_name": "Missingness Indicator",
        "category": "ROW_LOCAL_BOOLEAN",
        "arity": 1,
        "input_types": ["NUMERIC | CATEGORICAL"],
        "output_type": "BOOLEAN",
        "declared_complexity": 0.5,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "NON_FITTING_VERIFIED",
        "description": "Emits True if value is None or NaN; proposed whenever feature missingness is observed."
    },
    {
        "operator_id": "CATEGORICAL_CROSS",
        "display_name": "Categorical Cartesian Interaction",
        "category": "ROW_LOCAL_COMBINATORIAL",
        "arity": 2,
        "input_types": ["CATEGORICAL", "CATEGORICAL"],
        "output_type": "CATEGORICAL",
        "declared_complexity": 2.5,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "NON_FITTING_VERIFIED",
        "description": "Bounded cardinality categorical cross product (|V1| * |V2| <= 50)."
    },
    {
        "operator_id": "LOG1P",
        "display_name": "Log-1-Plus Non-Linear Transform",
        "category": "ROW_LOCAL_NONLINEAR",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 1.2,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "EMPIRICALLY_QUALIFIED",
        "description": "log(1 + max(0, x)) transform for right-skewed features."
    },
    {
        "operator_id": "SQRT",
        "display_name": "Square Root Transform",
        "category": "ROW_LOCAL_NONLINEAR",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 1.0,
        "generator_status": "AUTONOMOUSLY_SEARCHABLE",
        "primary_status": "EMPIRICALLY_QUALIFIED",
        "description": "sqrt(max(0, x)) non-linear compression."
    },
    {
        "operator_id": "ABS",
        "display_name": "Absolute Value",
        "category": "ROW_LOCAL_NUMERIC",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 0.5,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Grammar admitted, but not yielded in default candidate generator."
    },
    {
        "operator_id": "SIGN",
        "display_name": "Signum Indicator",
        "category": "ROW_LOCAL_NUMERIC",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 0.5,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Grammar admitted, not in default candidate generator."
    },
    {
        "operator_id": "CLIP",
        "display_name": "Range Value Clamping",
        "category": "ROW_LOCAL_NUMERIC",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 0.8,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Grammar admitted, not in default candidate generator."
    },
    {
        "operator_id": "ROUND",
        "display_name": "Value Rounding",
        "category": "ROW_LOCAL_NUMERIC",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 0.5,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Grammar admitted, not in default candidate generator."
    },
    {
        "operator_id": "BIN",
        "display_name": "Equal-Width Binning",
        "category": "ROW_LOCAL_DISCRETIZATION",
        "arity": 1,
        "input_types": ["NUMERIC"],
        "output_type": "CATEGORICAL",
        "declared_complexity": 1.5,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Grammar admitted, not in default candidate generator."
    },
    {
        "operator_id": "DATETIME_EXTRACT",
        "display_name": "Datetime Component Extraction",
        "category": "ROW_LOCAL_DATETIME",
        "arity": 1,
        "input_types": ["DATETIME"],
        "output_type": "NUMERIC",
        "declared_complexity": 1.0,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Extracts year, month, day, hour, or weekday. Admitted in grammar."
    },
    {
        "operator_id": "FREQUENCY_TIER",
        "display_name": "Categorical Frequency Tier",
        "category": "FITTED_AGGREGATE",
        "arity": 1,
        "input_types": ["CATEGORICAL"],
        "output_type": "CATEGORICAL",
        "declared_complexity": 2.0,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Training-fold aggregate frequency tiering. Fitted state operator."
    },
    {
        "operator_id": "GROUP_MINMAX_POSITION",
        "display_name": "Within-Group Min-Max Relative Position",
        "category": "FITTED_AGGREGATE",
        "arity": 2,
        "input_types": ["CATEGORICAL", "NUMERIC"],
        "output_type": "NUMERIC",
        "declared_complexity": 3.0,
        "generator_status": "GRAMMAR_ONLY",
        "primary_status": "COMPILER_ACCEPTED",
        "description": "Calculates (x - group_min) / (group_max - group_min) on training folds."
    }
]

fe_catalog = {
    "schema_version": "2.0.0",
    "catalog_id": "VIXANA_V6_FEATURE_ENGINEERING_SCHEMA_CATALOG_EXPANDED",
    "catalog_title": "Vixana V6 Feature Engineering Schema Catalog & Generator Coverage",
    "created_at_utc": "2026-10-12T18:30:00Z",
    "total_grammar_operators": len(fe_operators),
    "total_autonomously_searchable_families": sum(1 for op in fe_operators if op["generator_status"] == "AUTONOMOUSLY_SEARCHABLE"),
    "operators": fe_operators,
}

with open(BASE_DIR / "FEATURE_ENGINEERING_SCHEMA_CATALOG.json", "w") as f:
    json.dump(fe_catalog, f, indent=2)

fe_md = f"""# Vixana V6 Feature Engineering Schema Catalog (Expanded)

**Schema Version:** 2.0.0  
**Audit Step:** `VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1`  
**Total Grammar Operators:** {len(fe_operators)}  
**Autonomously Searchable Operators:** {sum(1 for op in fe_operators if op["generator_status"] == "AUTONOMOUSLY_SEARCHABLE")}  

## Distinction Between Grammar and Generator Search Coverage

The Vixana feature grammar defines 16 formally admitted, statically typed operators. The autonomous candidate generator (`DeterministicFeatureProgramGeneratorV1`) selects a focused subset based on measured data characteristics:
1. `IS_MISSING`: Activated when feature missingness is detected.
2. `CATEGORICAL_CROSS`: Activated for bounded cardinality pairs ($|V_1| \\times |V_2| \\le 50$).
3. `ADD` / `SUBTRACT`: Activated for nonredundant ordered numeric pairs ($c_a < c_b$).
4. `SAFE_DIVIDE` / `MULTIPLY`: Activated for top-ranked numeric pairs.
5. `LOG1P` / `SQRT`: Activated for right-skewed positive numeric features.

| Operator ID | Category | Arity | Declared Complexity | Generator Status | Primary Status |
|---|---|---|---|---|---|
"""
for op in fe_operators:
    fe_md += f"| `{op['operator_id']}` | {op['category']} | {op['arity']} | {op['declared_complexity']} | `{op['generator_status']}` | **{op['primary_status']}** |\n"

with open(BASE_DIR / "FEATURE_ENGINEERING_SCHEMA_CATALOG.md", "w") as f:
    f.write(fe_md)

# ---------------------------------------------------------------------------
# 3. MODEL CAPABILITY CATALOG
# ---------------------------------------------------------------------------
learners = [
    {
        "learner_id": "logistic_regression",
        "display_name": "Regularized Logistic Regression (L2)",
        "family": "LINEAR_MODEL",
        "framework": "scikit-learn",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION"],
        "default_hp": {"C": 1.0, "max_iter": 200, "solver": "lbfgs"}
    },
    {
        "learner_id": "ridge_regression",
        "display_name": "Ridge Linear Regression (L2)",
        "family": "LINEAR_MODEL",
        "framework": "scikit-learn",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "supported_tasks": ["REGRESSION"],
        "default_hp": {"alpha": 1.0, "solver": "auto"}
    },
    {
        "learner_id": "decision_tree",
        "display_name": "Classification and Regression Decision Tree",
        "family": "DECISION_TREE",
        "framework": "scikit-learn",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": True, "unsupported_or_stubbed": False,
            "primary_status": "EMPIRICALLY_QUALIFIED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"max_depth": 5, "min_samples_split": 2, "min_samples_leaf": 1}
    },
    {
        "learner_id": "hist_gradient_boosting",
        "display_name": "Histogram Gradient Boosted Trees",
        "family": "GRADIENT_BOOSTED_TREES",
        "framework": "scikit-learn",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"max_iter": 100, "max_depth": 6, "learning_rate": 0.1}
    },
    {
        "learner_id": "extra_trees",
        "display_name": "Extremely Randomized Trees",
        "family": "RANDOMIZED_FOREST",
        "framework": "scikit-learn",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"n_estimators": 100, "max_depth": 10}
    },
    {
        "learner_id": "catboost",
        "display_name": "CatBoost Symmetric Decision Trees",
        "family": "GRADIENT_BOOSTED_TREES",
        "framework": "catboost",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": True, "compiler_accepted": True, "executable": True,
            "autonomously_searchable": True, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": False,
            "primary_status": "NON_FITTING_VERIFIED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"iterations": 100, "depth": 6, "learning_rate": 0.08}
    },
    {
        "learner_id": "lightgbm",
        "display_name": "LightGBM Gradient Boosting (Stub)",
        "family": "GRADIENT_BOOSTED_TREES",
        "framework": "lightgbm",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": False, "compiler_accepted": False, "executable": False,
            "autonomously_searchable": False, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": True,
            "primary_status": "UNSUPPORTED_OR_STUBBED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"n_estimators": 100, "learning_rate": 0.1}
    },
    {
        "learner_id": "xgboost",
        "display_name": "XGBoost Extreme Gradient Boosting (Stub)",
        "family": "GRADIENT_BOOSTED_TREES",
        "framework": "xgboost",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": False, "compiler_accepted": False, "executable": False,
            "autonomously_searchable": False, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": True,
            "primary_status": "UNSUPPORTED_OR_STUBBED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"n_estimators": 100, "learning_rate": 0.1}
    },
    {
        "learner_id": "random_forest",
        "display_name": "Scikit-Learn Random Forest (Stub)",
        "family": "RANDOMIZED_FOREST",
        "framework": "scikit-learn",
        "status_taxonomy": {
            "registered": True, "structurally_admissible": False, "compiler_accepted": False, "executable": False,
            "autonomously_searchable": False, "non_fitting_verified": True, "empirically_qualified": False, "unsupported_or_stubbed": True,
            "primary_status": "UNSUPPORTED_OR_STUBBED"
        },
        "supported_tasks": ["BINARY_CLASSIFICATION", "MULTICLASS_CLASSIFICATION", "REGRESSION"],
        "default_hp": {"n_estimators": 100, "max_depth": 10}
    }
]

model_catalog = {
    "schema_version": "2.0.0",
    "catalog_id": "VIXANA_V6_MODEL_CAPABILITY_CATALOG_EXPANDED",
    "catalog_title": "Vixana V6 Model Capability Catalog & Execution Status",
    "created_at_utc": "2026-10-12T18:30:00Z",
    "total_registered_learners": len(learners),
    "executable_learners": sum(1 for l in learners if l["status_taxonomy"]["executable"]),
    "stub_learners": sum(1 for l in learners if l["status_taxonomy"]["unsupported_or_stubbed"]),
    "learners": learners,
}

with open(BASE_DIR / "MODEL_CAPABILITY_CATALOG.json", "w") as f:
    json.dump(model_catalog, f, indent=2)

model_md = f"""# Vixana V6 Model Capability Catalog (Expanded)

**Schema Version:** 2.0.0  
**Audit Step:** `VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1`  
**Total Learners:** {len(learners)}  
**Executable Learners:** {sum(1 for l in learners if l["status_taxonomy"]["executable"])}  
**Stub / Unimplemented Learners:** {sum(1 for l in learners if l["status_taxonomy"]["unsupported_or_stubbed"])}  

| Learner ID | Family | Framework | Primary Status | Tasks Supported | Executable |
|---|---|---|---|---|---|
"""
for l in learners:
    model_md += f"| `{l['learner_id']}` | {l['family']} | {l['framework']} | **{l['status_taxonomy']['primary_status']}** | {', '.join(l['supported_tasks'])} | {'YES' if l['status_taxonomy']['executable'] else 'NO'} |\n"

with open(BASE_DIR / "MODEL_CAPABILITY_CATALOG.md", "w") as f:
    f.write(model_md)

# ---------------------------------------------------------------------------
# 4. HYPERPARAMETER SEARCH SPACE CATALOG
# ---------------------------------------------------------------------------
hp_catalog = {
    "schema_version": "2.0.0",
    "catalog_id": "VIXANA_V6_HYPERPARAMETER_SEARCH_SPACE_CATALOG_EXPANDED",
    "catalog_title": "Vixana V6 Hyperparameter Search Space & Complexity Semantics",
    "created_at_utc": "2026-10-12T18:30:00Z",
    "semantic_disentanglement": {
        "legality": "Static schema parameter bounds checking (e.g., C > 0).",
        "structural_complexity": "Theoretical capacity or structural degrees of freedom (e.g. tree depth, non-zero L1 penalties).",
        "candidate_preference": "Empirical ranking determined exclusively by primary out-of-fold validation score.",
        "resource_costs": "Peak RSS memory bytes and wall-clock fit time are strictly operational telemetry and NEVER participate in scientific candidate ranking or cryptographic digests.",
        "score_uncertainty": "Cross-fold metric standard deviation used to prefer stable candidate when primary OOF scores are tied.",
        "tie_breaking_policy": "Neutral total ordering via candidate_digest lexical comparison, replacing any legacy index bias."
    },
    "learner_grids": {
        "logistic_regression": [
            {"candidate_idx": 0, "hyperparameters": {"C": 0.01, "penalty": "l2", "max_iter": 200}, "structural_complexity": 0.1},
            {"candidate_idx": 1, "hyperparameters": {"C": 0.1, "penalty": "l2", "max_iter": 200}, "structural_complexity": 0.5},
            {"candidate_idx": 2, "hyperparameters": {"C": 1.0, "penalty": "l2", "max_iter": 200}, "structural_complexity": 1.0},
            {"candidate_idx": 3, "hyperparameters": {"C": 10.0, "penalty": "l2", "max_iter": 200}, "structural_complexity": 2.0}
        ],
        "ridge_regression": [
            {"candidate_idx": 0, "hyperparameters": {"alpha": 10.0}, "structural_complexity": 0.1},
            {"candidate_idx": 1, "hyperparameters": {"alpha": 1.0}, "structural_complexity": 0.5},
            {"candidate_idx": 2, "hyperparameters": {"alpha": 0.1}, "structural_complexity": 1.0}
        ],
        "decision_tree": [
            {"candidate_idx": 0, "hyperparameters": {"max_depth": 3, "min_samples_split": 5}, "structural_complexity": 0.3},
            {"candidate_idx": 1, "hyperparameters": {"max_depth": 5, "min_samples_split": 2}, "structural_complexity": 0.6},
            {"candidate_idx": 2, "hyperparameters": {"max_depth": 8, "min_samples_split": 2}, "structural_complexity": 1.0}
        ]
    }
}

with open(BASE_DIR / "HYPERPARAMETER_SEARCH_SPACE_CATALOG.json", "w") as f:
    json.dump(hp_catalog, f, indent=2)

hp_md = """# Vixana V6 Hyperparameter Search Space & Complexity Semantics

**Schema Version:** 2.0.0  
**Audit Step:** `VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1`  

## Disentangled Complexity & Ranking Semantics

1. **Parameter Legality**: Validated statically against parameter type and numerical range.
2. **Structural Complexity**: Measures model capacity (e.g. depth, degrees of freedom).
3. **Candidate Preference**: Governed exclusively by the authoritative cross-fold out-of-fold metric (`primary_oof_metric`).
4. **Resource Cost**: Operational telemetry (`peak_rss_bytes`, `total_fit_duration_sec`) is strictly tracked for containment and is excluded from scientific digests and model selection.
5. **Score Dispersion**: When primary OOF metric ties, cross-fold standard deviation (`fold_metric_std`) prefers the more stable candidate.
6. **Neutral Deterministic Tie-Breaking**: If metric, dispersion, and declared complexity are identical, total order is determined deterministically by `candidate_digest` ascending lexical order.
"""

with open(BASE_DIR / "HYPERPARAMETER_SEARCH_SPACE_CATALOG.md", "w") as f:
    f.write(hp_md)

# ---------------------------------------------------------------------------
# 5. AUTOML COMPATIBILITY MATRIX
# ---------------------------------------------------------------------------
compat_matrix = {
    "schema_version": "2.0.0",
    "catalog_id": "VIXANA_V6_AUTOML_COMPATIBILITY_MATRIX_EXPANDED",
    "created_at_utc": "2026-10-12T18:30:00Z",
    "split_policies": {
        "IID": {
            "description": "Standard StratifiedKFold or KFold for exchangeable i.i.d. observations.",
            "guards": "Fails closed if dataset contains grouping or temporal metadata without explicit policy declaration."
        },
        "GROUPED": {
            "description": "GroupKFold ensuring strict disjointness: zero training groups appear in validation folds.",
            "guards": "Fails closed if unique groups < K."
        },
        "TEMPORAL": {
            "description": "TimeSeriesSplit strictly preserving chronological custody.",
            "guards": "Enforces max(train_timestamp) <= min(val_timestamp) across all folds."
        }
    },
    "operator_learner_compatibility": [
        {"learner_id": "logistic_regression", "requires_scaling": True, "handles_missing": False, "handles_categorical": False},
        {"learner_id": "ridge_regression", "requires_scaling": True, "handles_missing": False, "handles_categorical": False},
        {"learner_id": "decision_tree", "requires_scaling": False, "handles_missing": False, "handles_categorical": False},
        {"learner_id": "hist_gradient_boosting", "requires_scaling": False, "handles_missing": True, "handles_categorical": True},
        {"learner_id": "catboost", "requires_scaling": False, "handles_missing": True, "handles_categorical": True}
    ]
}

with open(BASE_DIR / "AUTOML_COMPATIBILITY_MATRIX.json", "w") as f:
    json.dump(compat_matrix, f, indent=2)

compat_md = """# Vixana V6 AutoML Compatibility Matrix (Expanded)

**Schema Version:** 2.0.0  
**Audit Step:** `VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1`  

## Split Policies & Leak Prevention

| Split Policy | Split Implementation | Leak Prevention / Custody Guarantee | Fail-Closed Guard |
|---|---|---|---|
| `IID` | `StratifiedKFold` / `KFold` | Class distribution balance across folds | Rejects IID split if groups or temporal timestamps exist |
| `GROUPED` | `GroupKFold` | Zero group overlap: `set(train_groups) & set(val_groups) == empty` | Fails closed if `len(set(groups)) < K` |
| `TEMPORAL` | `TimeSeriesSplit` | Strict temporal forward progression | Fails closed if `max(train_time) > min(val_time)` |

## Learner Data Requirements

| Learner | Requires Scaling | Native Missing Support | Native Categorical Support |
|---|---|---|---|
| `logistic_regression` | YES | NO (requires imputation) | NO (requires one-hot / ordinal) |
| `ridge_regression` | YES | NO (requires imputation) | NO (requires one-hot / ordinal) |
| `decision_tree` | NO | NO (requires imputation) | NO (requires ordinal) |
| `hist_gradient_boosting` | NO | YES | YES |
| `catboost` | NO | YES | YES |
"""

with open(BASE_DIR / "AUTOML_COMPATIBILITY_MATRIX.md", "w") as f:
    f.write(compat_md)

# ---------------------------------------------------------------------------
# 6. GENERAL CASE COVERAGE MATRIX (14 SYNTHETIC SCENARIOS)
# ---------------------------------------------------------------------------
scenarios = [
    {
        "scenario_id": "SCENARIO_01",
        "name": "Standard Dense Clean Tabular",
        "characteristics": "Continuous & low-cardinality features, 0% missingness, balanced target.",
        "admitted_pipeline": "NUMERIC_STANDARD_SCALE + CATEGORICAL_ORDINAL",
        "rejected": "Imputation operators (redundant)",
        "compatible_models": ["logistic_regression", "ridge_regression", "decision_tree", "catboost"],
        "hp_space": "Standard regularized grids",
        "resource_containment": "Low memory (<10 MiB)",
        "limitations": "None."
    },
    {
        "scenario_id": "SCENARIO_02",
        "name": "Numeric Heavy Missingness",
        "characteristics": "Significant missing values across numeric features (>20%).",
        "admitted_pipeline": "NUMERIC_IMPUTE_MEDIAN(add_indicator=True) + NUMERIC_STANDARD_SCALE",
        "rejected": "Raw un-imputed linear models",
        "compatible_models": ["logistic_regression", "ridge_regression", "decision_tree", "catboost"],
        "hp_space": "Standard grids",
        "resource_containment": "Modest footprint; missing indicators add p binary features",
        "limitations": "Imputation mean/median assumes MAR/MCAR."
    },
    {
        "scenario_id": "SCENARIO_03",
        "name": "High-Cardinality Categoricals",
        "characteristics": "Categorical columns with >= 100 distinct levels.",
        "admitted_pipeline": "CATEGORICAL_ORDINAL(unknown_value=-1)",
        "rejected": "Dense CATEGORICAL_ONE_HOT (expansion width memory explosion)",
        "compatible_models": ["decision_tree", "hist_gradient_boosting", "catboost"],
        "hp_space": "Tree depth tuning",
        "resource_containment": "One-hot compiler rejects on predicted memory exceeding budget",
        "limitations": "Linear models perform poorly on arbitrary ordinal rank mappings."
    },
    {
        "scenario_id": "SCENARIO_04",
        "name": "Extreme Categorical Skew / Rare Levels",
        "characteristics": "Long-tail categories appearing only 1-2 times in dataset.",
        "admitted_pipeline": "CATEGORICAL_ORDINAL(min_frequency=2, rare_token='__RARE__')",
        "rejected": "Unregularized one-hot with singletons",
        "compatible_models": ["logistic_regression", "decision_tree", "catboost"],
        "hp_space": "Standard grids",
        "resource_containment": "Bounded vocabulary",
        "limitations": "Rare pooling loses fine-grained identity of singleton levels."
    },
    {
        "scenario_id": "SCENARIO_05",
        "name": "Multi-Feature Collinear / Correlated Features",
        "characteristics": "Highly correlated numeric features (Pearson r > 0.95).",
        "admitted_pipeline": "NUMERIC_STANDARD_SCALE + PCA_64 / TRUNCATED_SVD_128",
        "rejected": "Unregularized OLS",
        "compatible_models": ["ridge_regression", "logistic_regression (L2)", "extra_trees"],
        "hp_space": "L2 regularization penalty search",
        "resource_containment": "PCA/SVD dimension compression",
        "limitations": "Loss of original feature interpretability after PCA."
    },
    {
        "scenario_id": "SCENARIO_06",
        "name": "High-Dimensional Wide Data (p > n)",
        "characteristics": "Feature count exceeds row count (e.g. 50 features, 10 samples).",
        "admitted_pipeline": "NUMERIC_STANDARD_SCALE + TRUNCATED_SVD_128(parameter_profile_id='svd_128', seed=42)",
        "rejected": "High-degree polynomial expansions",
        "compatible_models": ["ridge_regression", "logistic_regression"],
        "hp_space": "Strong L2 regularization (C=0.01, alpha=10.0)",
        "resource_containment": "Dimensionality reduction controls covariance matrix size",
        "limitations": "High variance on small sample size."
    },
    {
        "scenario_id": "SCENARIO_07",
        "name": "Group-Structured Data",
        "characteristics": "Repeated measurements across patients, devices, or clusters.",
        "admitted_pipeline": "GroupKFold validation split",
        "rejected": "IID random KFold (cross-group leakage)",
        "compatible_models": ["All compatible learners"],
        "hp_space": "Standard grids",
        "resource_containment": "Disjoint fold memory bounds",
        "limitations": "Requires at least K unique groups; fails closed if groups < K."
    },
    {
        "scenario_id": "SCENARIO_08",
        "name": "Temporal / Time-Series Data",
        "characteristics": "Observations indexed by chronological sequence.",
        "admitted_pipeline": "TimeSeriesSplit validation split",
        "rejected": "Shuffled cross-validation (lookahead data leakage)",
        "compatible_models": ["All compatible learners"],
        "hp_space": "Standard grids",
        "resource_containment": "Expanding window memory bounds",
        "limitations": "Earlier folds have smaller training sample sizes."
    },
    {
        "scenario_id": "SCENARIO_09",
        "name": "Imbalanced Binary Classification",
        "characteristics": "Target minority class <= 10% prevalence.",
        "admitted_pipeline": "StratifiedKFold preserving exact class proportions",
        "rejected": "Standard unstratified KFold",
        "compatible_models": ["logistic_regression", "decision_tree", "catboost"],
        "hp_space": "Class weight adjustments",
        "resource_containment": "Standard",
        "limitations": "Accuracy metric inappropriate; requires ROC-AUC or LogLoss."
    },
    {
        "scenario_id": "SCENARIO_10",
        "name": "Multiclass Classification (K >= 3)",
        "characteristics": "Target with 3+ discrete classes.",
        "admitted_pipeline": "StratifiedKFold multiclass preserving class distributions",
        "rejected": "Binary-only loss formulations",
        "compatible_models": ["logistic_regression (multinomial)", "decision_tree", "catboost"],
        "hp_space": "Multi-class log loss tuning",
        "resource_containment": "One-vs-rest expands parameter memory by K",
        "limitations": "Increased training latency per fold."
    },
    {
        "scenario_id": "SCENARIO_11",
        "name": "All-Null Degenerate Columns",
        "characteristics": "Datasets where features contain 100% missing values.",
        "admitted_pipeline": "STRUCTURAL_DROP_ALL_MISSING",
        "rejected": "Pipeline execution fails closed if 100% of columns are dropped",
        "compatible_models": "None (execution aborted)",
        "hp_space": "N/A",
        "resource_containment": "Aborts immediately without allocating fit memory",
        "limitations": "Degenerate dataset cannot support predictive modeling."
    },
    {
        "scenario_id": "SCENARIO_12",
        "name": "Zero-Variance Constant Features",
        "characteristics": "Features with identical value across all training instances.",
        "admitted_pipeline": "STRUCTURAL_DROP_CONSTANT(tolerance=1e-12)",
        "rejected": "Passing constant columns to unregularized solvers",
        "compatible_models": ["logistic_regression", "ridge_regression", "decision_tree"],
        "hp_space": "Standard grids",
        "resource_containment": "Eliminates redundant column footprint",
        "limitations": "Requires at least 1 surviving non-constant feature."
    },
    {
        "scenario_id": "SCENARIO_13",
        "name": "Memory-Constrained Execution Setting",
        "characteristics": "Low memory ceilings (e.g. strict cgroup quota).",
        "admitted_pipeline": "Compiler static memory budget enforcement",
        "rejected": "Dense one-hot expansion exceeding byte ceiling",
        "compatible_models": ["Memory-efficient models"],
        "hp_space": "Pruned search space",
        "resource_containment": "Fails compilation before allocating memory",
        "limitations": "Requires larger memory quota for high-cardinality one-hot encodings."
    },
    {
        "scenario_id": "SCENARIO_14",
        "name": "Unsupported Modality (Raw Freeform Text)",
        "characteristics": "Raw unstructured string documents.",
        "admitted_pipeline": "Compiler / executor representation incompatibility check",
        "rejected": "Numerical transforms on raw text fail closed",
        "compatible_models": "None (unsupported tabular modality)",
        "hp_space": "N/A",
        "resource_containment": "Immediate fail-closed rejection",
        "limitations": "Vixana V6 deterministic engine currently targets structured tabular datasets."
    }
]

coverage_matrix = {
    "schema_version": "2.0.0",
    "catalog_id": "VIXANA_V6_GENERAL_CASE_COVERAGE_MATRIX_EXPANDED",
    "created_at_utc": "2026-10-12T18:30:00Z",
    "total_scenarios_verified": len(scenarios),
    "scenarios": scenarios
}

with open(BASE_DIR / "GENERAL_CASE_COVERAGE_MATRIX.json", "w") as f:
    json.dump(coverage_matrix, f, indent=2)

coverage_md = f"""# Vixana V6 General-Case Coverage Matrix (14 Scenarios)

**Schema Version:** 2.0.0  
**Audit Step:** `VIXANA_V6_D3_SCHEMA_CORRECTNESS_AND_EXPANSION1`  
**Total Scenarios Verified:** {len(scenarios)}  
**Verification Method:** Non-fitting behavioral assertions (`tests/v6/test_d3_schema_expansion.py`)  

| ID | Scenario Name | Characteristics | Admitted Pipeline | Rejections / Protections | Compatible Models |
|---|---|---|---|---|---|
"""
for s in scenarios:
    coverage_md += f"| `{s['scenario_id']}` | {s['name']} | {s['characteristics']} | {s['admitted_pipeline']} | {s['rejected']} | {s['compatible_models'] if isinstance(s['compatible_models'], str) else ', '.join(s['compatible_models'])} |\n"

with open(BASE_DIR / "GENERAL_CASE_COVERAGE_MATRIX.md", "w") as f:
    f.write(coverage_md)

print(f"[*] Successfully generated all 6 expanded catalogs and matrices in {BASE_DIR}")
