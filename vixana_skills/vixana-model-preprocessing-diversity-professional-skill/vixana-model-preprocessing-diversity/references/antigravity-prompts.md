# Antigravity prompts

## Implement diversity layer

```text
Upgrade Vixana's HypothesisOrchestrator, FeatureEngineer, and EnsembleBuilder with a professional model and preprocessing diversity layer. Add model registries for linear, tree ensemble, boosting, kernel, distance, probabilistic, neural, and ensemble models. Add preprocessing registries for scaling, encoding, feature selection, PCA/SVD, polynomial features, text features, and high-cardinality categorical handling. Generate hypotheses using dataset-aware smart matching rules. Preserve family diversity in the top candidates. Add tests proving that at least four model families are considered before plateau escape.
```

## Fix ensemble bug

```text
Patch EnsembleBuilder so duplicate estimator names are always made unique before constructing VotingClassifier, VotingRegressor, StackingClassifier, or StackingRegressor. Add unit tests where two XGBoost variants and two LightGBM variants are passed into the same ensemble and no duplicate-name exception occurs.
```

## Add plateau awareness

```text
Add PlateauAwareness to Vixana. Track model family, preprocessing strategy, score, metric, and validation strategy for every attempt. If the score improves by less than 0.005 over three meaningful attempts, trigger a new class of strategy instead of more minor hyperparameter tuning. Add minor, major, and emergency plateau levels.
```

## Add YAML skill integration

```text
Load the built-in YAML files for imbalanced classification, high-cardinality categoricals, small datasets, many features, and large datasets. Use them as hypothesis boosts, not as hard overrides. Implement operator parsing for conditions like >5, <500, >=200, and derived counts such as high_cardinality_cols_count.
```
