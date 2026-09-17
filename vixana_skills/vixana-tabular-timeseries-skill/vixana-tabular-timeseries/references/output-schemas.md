# Structured Output Schemas

## Temporal Profile JSON

```json
{
  "has_time": true,
  "time_columns": ["date"],
  "panel_columns": ["store_id", "product_id"],
  "frequency": "daily",
  "task_variant": "panel_forecasting",
  "prediction_horizon": "unknown_or_n_steps",
  "temporal_risks": ["future covariate uncertainty", "panel leakage"],
  "recommended_validation": "rolling_origin_grouped_by_time",
  "feature_families": ["lags", "rolling", "calendar", "panel_aggregates"],
  "model_families": ["seasonal_naive", "lightgbm_lag_model", "catboost_panel_model"],
  "search_needed": false,
  "summary": "string"
}
```

## Feature Plan JSON

```json
{
  "split_first": true,
  "target_transformations": [],
  "time_features": [],
  "lag_features": [],
  "rolling_features": [],
  "panel_features": [],
  "exogenous_features": {
    "past_covariates": [],
    "future_covariates": [],
    "static_covariates": []
  },
  "leakage_guards": [],
  "fallback_plan": []
}
```

## Model Plan JSON

```json
{
  "baselines": [],
  "primary_candidates": [],
  "secondary_candidates": [],
  "avoid": [],
  "validation": "string",
  "metric_plan": [],
  "plateau_escape": []
}
```

## Vixana Report Section

Use this report structure:

1. Temporal understanding
2. Leakage risks
3. Validation strategy
4. Feature engineering plan
5. Model plan
6. Baseline comparison
7. External research findings, if any
8. Final selected pipeline
9. Reproducibility settings
