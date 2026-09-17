# Ensemble deduplication

## Problem

Scikit-learn `VotingClassifier`, `VotingRegressor`, and stacking estimators require unique estimator names. Vixana can generate multiple versions of the same model family, such as two XGBoost variants. Without deduplication the ensemble crashes.

## Required fix

```python
from collections import Counter


def unique_estimators(trained_models):
    """Return sklearn-compatible `(unique_name, model)` tuples.

    `trained_models` can contain `(name, model, score)` or `(name, model)` tuples.
    """
    counts = Counter()
    estimators = []
    for item in trained_models:
        name, model = item[0], item[1]
        index = counts[name]
        counts[name] += 1
        unique_name = name if index == 0 else f"{name}_v{index + 1}"
        estimators.append((unique_name, model))
    return estimators
```

## Ensemble acceptance rule

Only keep an ensemble if it improves the best individual model by at least 0.5 percent relative or improves the target metric in a statistically meaningful validation fold.

## Diversity rule

Avoid ensembles where all base models are the same family. A strong ensemble should combine at least two of:

- linear
- tree ensemble
- gradient boosting
- kernel/distance
- neural

## Probability rule

Use soft voting only if every classifier supports `predict_proba`. Otherwise use hard voting or calibrate probability-capable wrappers.
