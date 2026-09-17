# Smart matching rules

## Rule order

Apply higher-risk dataset rules first, then general diversity.

1. Leakage suspicion
2. Time dependency
3. Imbalance
4. High cardinality
5. Small data
6. Wide data
7. Large data
8. Outliers/skew
9. Text-like columns
10. General diversity

## Rules

### Imbalanced classification

Trigger: `task_type` is classification and `imbalance_ratio > 5`.

Use:

- class weights
- `scale_pos_weight` for XGBoost/LightGBM
- threshold tuning
- PR-AUC/F1/recall-oriented metrics
- SMOTE only inside CV folds

Avoid:

- accuracy-only optimization
- oversampling before train/validation split
- random splits without stratification

### High-cardinality categoricals

Trigger: more than three categorical columns with cardinality above 20 or any ID-like feature.

Use:

- CatBoost native categoricals
- leakage-safe target encoding
- frequency/count encoding
- hashing for memory pressure

Avoid:

- huge one-hot matrices by default
- target encoding fitted on full data
- treating IDs as ordinal numeric values

### Small datasets

Trigger: `n_rows < 500`.

Use:

- Ridge/LogisticRegression/RidgeClassifier
- LinearSVC
- GaussianNB where assumptions fit
- LOOCV or repeated stratified CV
- strong regularization

Avoid:

- deep neural networks
- high-depth trees
- aggressive feature expansion

### Many features

Trigger: `n_cols > 50` or feature-to-row ratio high.

Use:

- SelectKBest, mutual information, L1 models
- PCA/SVD for linear/kernel models
- ExtraTrees/Boruta-style importance screening

Avoid:

- polynomial expansion before filtering
- KNN/SVC without dimensionality control

### Large dataset on 16 GB RAM

Trigger: `size_mb > 200` or projected feature matrix is large.

Use:

- LightGBM/HistGradientBoosting
- chunked profiling
- sparse matrices where appropriate
- capped featuretools DFS

Avoid:

- deep DFS with unlimited features
- full dense one-hot on high-cardinality columns
- TPOT/evolutionary search as first choice

## Hypothesis generation minimum

For a normal tabular classification run, generate at least:

- 2 boosting hypotheses
- 2 tree ensemble hypotheses
- 2 linear hypotheses
- 1 kernel/distance hypothesis if rows allow
- 1 naive/probabilistic baseline when compatible
- 1 ensemble candidate only after individual models exist

Sort by confidence, but preserve family diversity in the top 10.
