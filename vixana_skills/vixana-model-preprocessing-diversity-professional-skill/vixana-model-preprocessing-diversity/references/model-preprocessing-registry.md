# Model and preprocessing registry

## Model families

Vixana must not treat all models as interchangeable. Each model family requires different preprocessing and has different failure modes.

### Classification candidates

| Family | Models | Best for | Watch out for |
|---|---|---|---|
| Linear | LogisticRegression, RidgeClassifier, SGDClassifier, LinearSVC | small data, high dimensional sparse data, explainable baselines | needs scaling; underfits nonlinear structure |
| Tree ensembles | RandomForest, ExtraTrees | robust mixed tabular baselines | can overfit small/noisy data; large memory use |
| Gradient boosting | XGBoost, LightGBM, CatBoost, HistGradientBoosting | high-accuracy tabular learning | leakage through encoders; over-tuning |
| Kernel/distance | SVC, KNeighbors | small nonlinear or clustered datasets | needs scaling; poor scaling to large rows |
| Probabilistic | GaussianNB, BernoulliNB, MultinomialNB, ComplementNB | text/count/binary feature baselines | independence assumptions |
| Neural | MLPClassifier | nonlinear numeric patterns with enough rows | needs scaling and careful regularization |
| Meta-ensembles | VotingClassifier, StackingClassifier, BaggingClassifier | combining diverse signals | duplicate names, correlated base learners |

### Regression candidates

| Family | Models | Best for | Watch out for |
|---|---|---|---|
| Linear | Ridge, Lasso, ElasticNet, SGDRegressor | small/medium data, strong baselines | underfits nonlinear data |
| Tree ensembles | RandomForestRegressor, ExtraTreesRegressor | mixed nonlinear tabular data | less extrapolation ability |
| Gradient boosting | XGBoostRegressor, LightGBMRegressor, CatBoostRegressor, HistGradientBoostingRegressor | strong tabular performance | target leakage; skewed target handling |
| Kernel/distance | SVR, KNeighborsRegressor | small nonlinear data | needs scaling; expensive |
| Neural | MLPRegressor | enough data, nonlinear signal | sensitive to scaling and noise |

## Preprocessing strategies

| Strategy | Components | Best for | Danger |
|---|---|---|---|
| `standard_ohe` | StandardScaler + OneHotEncoder | linear/SVM/MLP with low-cardinality categoricals | sparse explosion |
| `robust_ohe` | RobustScaler + OneHotEncoder | outlier-heavy numeric data | still sparse |
| `minmax_ohe` | MinMaxScaler + OneHotEncoder | KNN/MLP | outlier-sensitive |
| `no_scaling_target` | median/mode impute + target encoding | boosting and high-cardinality categoricals | must be leakage-safe |
| `no_scaling_frequency` | frequency encoding | high-cardinality categoricals, trees | loses category-specific target info |
| `catboost_native` | CatBoost native categoricals | categorical-heavy data | requires preserving categorical columns |
| `pca_standard_ohe` | StandardScaler + OHE + PCA/SVD | many numeric/sparse features | can reduce interpretability |
| `kbest_target` | target/frequency encoding + SelectKBest | many weak features | must fit only on training |
| `polynomial_standard` | scaling + selected interactions | linear models with interactions | feature explosion |
| `quantile_ohe` | QuantileTransformer + OHE | non-Gaussian numeric features | distribution distortion |
| `power_target` | PowerTransformer + target/frequency encoding | skewed numeric features | not for negative Box-Cox inputs |
| `text_tfidf_linear` | TF-IDF + LinearSVC/LogisticRegression | text-like columns | high dimensional |
| `time_lag_boosting` | lag/rolling/calendar features + boosting | time-aware tabular data | random split forbidden |

## Required registry metadata

Each model candidate in code should contain:

```json
{
  "name": "LightGBMClassifier",
  "family": "gradient_boosting",
  "task_types": ["binary_classification", "multiclass_classification"],
  "needs_scaling": false,
  "handles_missing": true,
  "handles_categorical_native": false,
  "supports_class_weight": true,
  "hpo_space": {},
  "risks": []
}
```
