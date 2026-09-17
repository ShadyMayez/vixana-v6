# Broad Data Processing Knowledge Map

This reference gives Vixana a broad catalog of processing choices for tabular and temporal data.

## Numeric Processing

- Standard scaling: linear models, SVMs, KNN, neural nets.
- Robust scaling: outlier-heavy numeric columns.
- Min-max scaling: bounded inputs and neural nets, but fragile with outliers.
- Quantile transform: non-Gaussian continuous variables, with interpretability caution.
- Power transforms: skew reduction for positive or mixed-sign distributions.
- Log/sqrt transforms: counts, money, intensity, heavy right skew.
- Winsorization/capping: measurement outliers, not legitimate extremes.
- Binning/discretization: nonlinear monotonic effects, noisy continuous variables.

## Missing Data

- Mean/median/mode for simple missingness.
- Constant marker plus missing flag when missingness may be informative.
- KNN/iterative imputation for correlated features, with fold-safe fitting.
- Forward fill for time series only when the last known value is production-available.
- Backward fill is usually leakage unless used only inside historical data cleaning where future values are available in production.
- Interpolation is suitable for smooth sensor-like signals, not arbitrary event data.
- Group-wise imputation for panel/category data, fit within folds.

## Categorical Processing

- One-hot for low-cardinality nominal variables.
- Ordinal only for true ordered categories.
- Frequency/count encoding for high-cardinality categories.
- Target encoding only with out-of-fold and temporal safety.
- CatBoost-style ordered encoding for categorical-heavy boosting.
- Hashing for extreme cardinality and memory control.
- Entity embeddings for very high-cardinality deep or hybrid models.

## Datetime Processing

- Extract calendar parts: hour, weekday, month, quarter, year, weekend, holiday.
- Use cyclical sin/cos for hour, weekday, month, day-of-year.
- Add business calendars when domain-relevant.
- Add time since event and age features.
- Normalize time zones and detect daylight-saving edge cases.

## Text-like Columns in Tabular Data

- Length, word count, numeric count, punctuation count.
- TF-IDF for short categorical descriptions.
- Embeddings for semantic text features.
- Hashing vectorizer for memory constraints.

## Feature Selection and Dimensionality

- Remove constants, duplicates, and near-duplicates.
- Use mutual information for nonlinear relevance.
- Use permutation importance after leakage-safe validation.
- Use L1/ElasticNet for sparse linear selection.
- Use Boruta/SHAP-style selection for tree models.
- Use PCA/SVD for dense or sparse high-dimensional features.
- Use feature agglomeration or clustering to compress redundant features.

## Drift Processing

- Split by time and compare train/validation distributions.
- Compute PSI or KS tests for important features.
- Down-weight old data when drift is strong.
- Use rolling training window for drifting domains.
- Monitor calibration drift for classification.

## Large Data Processing

- Sample for diagnosis, but train final candidates on full data when feasible.
- Use chunked loading and typed dtypes.
- Prefer histogram gradient boosting, LightGBM, XGBoost, CatBoost, SGD, incremental PCA, hashing.
- Cache engineered features.
- Avoid dense one-hot explosion.

## Small Data Processing

- Prefer simple models and strong validation discipline.
- Use repeated time-aware splits if enough periods exist.
- Avoid high-dimensional feature explosion.
- Use regularization, Bayesian/Optuna search with small budgets, and simple baselines.
