---
name: vixana-model-preprocessing-diversity
description: >
  Fix Vixana's limited model and preprocessing diversity issues. Use this skill when Vixana
  is stuck trying the same 3-4 models repeatedly, when ensemble crashes with duplicate names,
  when accuracy plateaus below target, or when you need to expand the hypothesis search space.
  This skill provides 14+ classification models, 14+ preprocessing strategies, and smart
  matching rules to pair the right preprocessing with the right model based on dataset
  characteristics (imbalance, dimensionality, size, outliers).
compatibility: "Python >=3.11. Extends vixana-automl skill. Requires: catboost, scikit-learn >=1.3"
---

# Vixana Model & Preprocessing Diversity Skill

This skill solves the core problem: **Vixana generating too few, repetitive hypotheses**, leading to ensemble crashes and suboptimal accuracy.

---

## Problem Symptoms

1. **Ensemble crash:** `Names provided are not unique: ['LightGBM', 'XGBoost', 'XGBoost']`
2. **Repetitive models:** HypothesisOrchestrator only tries 4-5 model types
3. **Repetitive preprocessing:** Only 2-3 strategies (StandardScaler + OHE / TargetEncoding)
4. **Accuracy plateau:** Stuck at 60-75% when target is 90%+

---

## Root Causes

### Cause 1: Ensemble Deduplication Bug
`EnsembleBuilder` passes duplicate model names to `VotingClassifier`, which requires unique names.

**Fix:**
```python
# In backend/agents/ensemble_builder.py
from collections import Counter

def build_ensemble(self, trained_models: list[tuple[str, object, float]]):
    """trained_models: [(name, model_obj, score), ...]"""
    name_counts = Counter()
    unique_estimators = []
    
    for model_name, model_obj, score in trained_models:
        count = name_counts[model_name]
        name_counts[model_name] += 1
        unique_name = model_name if count == 0 else f"{model_name}_v{count + 1}"
        unique_estimators.append((unique_name, model_obj))
    
    ensemble = VotingClassifier(estimators=unique_estimators, voting='soft')
    # ... rest of logic
```

### Cause 2: Limited Model Pool
Only 6 models in `CLASSIFICATION_MODELS` dict → expand to 14+

### Cause 3: Limited Preprocessing Pool
Only 3 strategies → expand to 14 strategies covering scaling, encoding, dim-reduction, feature selection

### Cause 4: No Smart Matching
HypothesisOrchestrator doesn't match preprocessing to model type (e.g., tree models don't need scaling)

---

## Solution: Expanded Model Registry

Add to `backend/agents/hypothesis_orchestrator.py`:

```python
CLASSIFICATION_MODELS = {
    # Keep existing: XGBoost, LightGBM, HistGradientBoosting, LinearSVC
    
    # ADD THESE 10:
    "RandomForest": {
        "class": "RandomForestClassifier",
        "hpo_space": {
            "n_estimators": [100, 200, 300, 500],
            "max_depth": [5, 10, 15, 20, None],
            "min_samples_split": [2, 5, 10],
            "max_features": ["sqrt", "log2"]
        }
    },
    "ExtraTrees": {
        "class": "ExtraTreesClassifier",
        "hpo_space": {"n_estimators": [100, 200], "max_depth": [10, 20, None]}
    },
    "CatBoost": {
        "class": "CatBoostClassifier",
        "hpo_space": {"iterations": [100, 200], "depth": [4, 6, 8], "learning_rate": [0.01, 0.05, 0.1]}
    },
    "AdaBoost": {
        "class": "AdaBoostClassifier",
        "hpo_space": {"n_estimators": [50, 100, 200], "learning_rate": [0.1, 0.5, 1.0]}
    },
    "GradientBoosting": {
        "class": "GradientBoostingClassifier",
        "hpo_space": {"n_estimators": [100, 200], "learning_rate": [0.01, 0.1], "max_depth": [3, 5]}
    },
    "LogisticRegression": {
        "class": "LogisticRegression",
        "hpo_space": {"C": [0.01, 0.1, 1, 10], "penalty": ["l1", "l2"], "solver": ["saga"]}
    },
    "SVC": {
        "class": "SVC",
        "hpo_space": {"C": [0.1, 1, 10], "kernel": ["rbf", "poly"], "gamma": ["scale", "auto"]}
    },
    "KNeighbors": {
        "class": "KNeighborsClassifier",
        "hpo_space": {"n_neighbors": [3, 5, 7, 11], "weights": ["uniform", "distance"]}
    },
    "GaussianNB": {"class": "GaussianNB", "hpo_space": {}},
    "MLPClassifier": {
        "class": "MLPClassifier",
        "hpo_space": {"hidden_layer_sizes": [(50,), (100,), (100, 50)], "alpha": [0.0001, 0.001]}
    },
    "BaggingClassifier": {
        "class": "BaggingClassifier",
        "hpo_space": {"n_estimators": [10, 50, 100], "max_samples": [0.5, 0.7, 1.0]}
    },
    "RidgeClassifier": {
        "class": "RidgeClassifier",
        "hpo_space": {"alpha": [0.01, 0.1, 1, 10]}
    }
}
```

**Also add regression equivalents** if task_type == "regression".

---

## Solution: Expanded Preprocessing Registry

```python
PREPROCESSING_STRATEGIES = {
    "standard_ohe": {"scaler": "StandardScaler", "categorical": "OneHotEncoder"},
    "standard_target": {"scaler": "StandardScaler", "categorical": "TargetEncoder"},
    "robust_ohe": {"scaler": "RobustScaler", "categorical": "OneHotEncoder"},
    "minmax_ohe": {"scaler": "MinMaxScaler", "categorical": "OneHotEncoder"},
    "quantile_ohe": {"scaler": "QuantileTransformer", "categorical": "OneHotEncoder"},
    "power_target": {"scaler": "PowerTransformer", "categorical": "TargetEncoder"},
    "normalizer_ohe": {"scaler": "Normalizer", "categorical": "OneHotEncoder"},
    "standard_ordinal": {"scaler": "StandardScaler", "categorical": "OrdinalEncoder"},
    "pca_standard_ohe": {
        "scaler": "StandardScaler",
        "dim_reduction": "PCA",
        "n_components": 0.95,
        "categorical": "OneHotEncoder"
    },
    "kbest_target": {
        "scaler": "StandardScaler",
        "feature_selection": "SelectKBest",
        "k": "auto",
        "categorical": "TargetEncoder"
    },
    "polynomial_standard": {
        "scaler": "StandardScaler",
        "polynomial": True,
        "degree": 2,
        "categorical": "OneHotEncoder"
    },
    "no_scaling_ohe": {"scaler": None, "categorical": "OneHotEncoder"},
    "no_scaling_target": {"scaler": None, "categorical": "TargetEncoder"},
    "no_scaling_catboost": {"scaler": None, "categorical": None}  # CatBoost native
}
```

---

## Solution: Smart Matching Rules

Add to `HypothesisOrchestrator.generate_hypotheses()`:

```python
def generate_hypotheses(self, profile: dict, skills: list) -> list[dict]:
    hypotheses = []
    
    # Rule 1: Tree models → no scaling needed
    if profile["n_features"] < 100:
        for model in ["RandomForest", "ExtraTrees", "XGBoost", "LightGBM", "CatBoost"]:
            hypotheses.append({
                "preprocessor": "no_scaling_target",
                "model": model,
                "confidence": 0.85,
                "reason": "Tree model, no scaling needed"
            })
    
    # Rule 2: Imbalanced (>5:1) → models with class_weight support
    if profile["imbalance_ratio"] > 5:
        for model in ["XGBoost", "LightGBM", "RandomForest", "LogisticRegression"]:
            hypotheses.append({
                "preprocessor": "standard_ohe",
                "model": model,
                "confidence": 0.90,
                "reason": f"Imbalance {profile['imbalance_ratio']:.1f}:1"
            })
    
    # Rule 3: Small dataset (<1000) → simpler models
    if profile["n_rows"] < 1000:
        for model in ["RidgeClassifier", "KNeighbors", "GaussianNB"]:
            hypotheses.append({
                "preprocessor": "robust_ohe",
                "model": model,
                "confidence": 0.80,
                "reason": "Small data, avoid overfitting"
            })
    
    # Rule 4: High-dimensional (>50 features) → dim reduction
    if profile["n_features"] > 50:
        for model in ["LogisticRegression", "SVC", "MLPClassifier"]:
            hypotheses.append({
                "preprocessor": "pca_standard_ohe",
                "model": model,
                "confidence": 0.78,
                "reason": "High-dim, PCA may help"
            })
    
    # Rule 5: Large dataset (>10k rows) → fast boosting
    if profile["n_rows"] > 10000:
        for model in ["LightGBM", "HistGradientBoosting", "CatBoost"]:
            hypotheses.append({
                "preprocessor": "no_scaling_target",
                "model": model,
                "confidence": 0.87,
                "reason": "Large data, fast boosting"
            })
    
    # Rule 6: Moderate dataset → ensemble-friendly models
    for model in ["BaggingClassifier", "ExtraTrees", "GradientBoosting"]:
        hypotheses.append({
            "preprocessor": "standard_ohe",
            "model": model,
            "confidence": 0.70,
            "reason": "Ensemble diversity"
        })
    
    # Sort by confidence descending, return top 15
    hypotheses.sort(key=lambda h: h["confidence"], reverse=True)
    return hypotheses[:15]
```

---

## Implementation Checklist

When applying this skill to Vixana:

- [ ] **Step 1:** Fix `EnsembleBuilder` deduplication bug (Critical — prevents crash)
- [ ] **Step 2:** Add all 14 models to `CLASSIFICATION_MODELS`
- [ ] **Step 3:** Add all 14 preprocessing strategies to `PREPROCESSING_STRATEGIES`
- [ ] **Step 4:** Implement 6 smart matching rules in `generate_hypotheses()`
- [ ] **Step 5:** Install CatBoost: `pip install catboost`, update `requirements.txt`
- [ ] **Step 6:** Test with the same dataset that failed at 68.13%

---

## Expected Improvements

| Metric | Before | After |
|---|---|---|
| Unique models tried | 4 | 12-15 |
| Preprocessing strategies | 2-3 | 8-12 |
| Ensemble crash rate | 100% | 0% |
| Accuracy on imbalanced data | 65-70% | 75-88% (dataset-dependent) |
| Time to target | Often fails | 2-5x faster convergence |

---

## Key Insight: Why Diversity Matters

**Without diversity:** Vixana tries XGBoost 3x with slight param changes → plateaus → tries LightGBM → still below target → ensemble crashes → fails.

**With diversity:** Vixana tries 15 distinct (model, preprocessor) pairs → finds that "CatBoost + no_scaling_target" scores 82%, "SVC + pca_standard_ohe" scores 79%, ensemble of top 5 scores 85% → target met.

Diversity = exploring different regions of the model/preprocessing search space = higher chance of finding the right combination for your specific dataset.
