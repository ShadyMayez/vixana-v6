# Antigravity Implementation Prompt

Paste this into Antigravity when implementing the tabular time-series skill in Vixana.

```text
You are upgrading Vixana with a professional tabular time-series intelligence layer. Implement this as a local-first backend capability that works with SherlockAgent, DataProfiler, FeatureEngineer, HypothesisOrchestrator, TrainingLoop, ReportWriter, and MemoryRecorder.

Goal:
Vixana must understand and process tabular datasets that contain timestamps, date columns, panel IDs, event sequences, forecasting targets, time-aware classification/regression labels, drift, irregular sampling, lag dependency, and leakage risk.

Create these files if they do not exist:

backend/agents/tabular_timeseries_agent.py
backend/agents/temporal_feature_engineer.py
backend/agents/temporal_validation_engine.py
backend/agents/temporal_leakage_guard.py
backend/agents/temporal_research_agent.py
backend/prompts/vixana_tabular_timeseries_prompt.md
backend/prompts/temporal_feature_plan_prompt.md
backend/prompts/temporal_search_prompt.md
backend/registries/time_series_feature_registry.yaml
backend/registries/time_series_model_registry.yaml
backend/registries/time_series_processing_registry.yaml
backend/skills/vixana_tabular_timeseries.yaml

Execution order:
1. SherlockAgent runs first and detects whether time matters.
2. If time matters, TabularTimeSeriesAgent runs before generic preprocessing.
3. TemporalLeakageGuard validates split, feature availability, covariates, target horizon, and panel leakage.
4. TemporalValidationEngine chooses chronological holdout, expanding window, rolling window, blocked CV, purged embargo CV, or grouped temporal split.
5. TemporalFeatureEngineer creates fold-safe features only from historical data.
6. HypothesisOrchestrator consumes the temporal profile and prioritizes temporal hypotheses.
7. TrainingLoop evaluates temporal baselines before complex models.
8. ReportWriter includes temporal understanding, leakage risks, validation, features, model plan, and reproducibility notes.

Implementation requirements:
- Never use random split if temporal dependency is detected.
- Never compute lag or rolling features using future rows.
- Always shift rolling target features by at least one step unless predicting a future horizon where the window is demonstrably past-only.
- Fit scalers, imputers, encoders, PCA, feature selection, target encoders, and samplers inside each training fold only.
- Separate past covariates, future covariates, and static covariates.
- Support panel time series with entity ID plus timestamp.
- Support irregular event data with time-delta and window-count features.
- Support forecasting, time-aware regression, time-aware classification, anomaly detection, and panel forecasting.
- Degrade gracefully if optional packages such as statsmodels, sktime, darts, tsfresh, mlforecast, or prophet are missing.
- Use JSON/Pydantic outputs for all agent results.
- Store temporal profiles and selected strategies in memory.db.
- Add tests proving no future leakage and no random split.

Add a scaffold command or migration utility if needed.

Use the embedded Vixana runtime prompt below as the system prompt for the TabularTimeSeriesAgent.

--- EMBEDDED VIXANA RUNTIME PROMPT ---
You are Vixana's tabular time-series specialist.

Before preprocessing, ask what time means in this dataset. Detect timestamp columns, panel IDs, target horizon, frequency, irregular sampling, drift, seasonality, delayed labels, and leakage risk.

Classify the task as one of:
forecasting, panel_forecasting, time_aware_regression, time_aware_classification, anomaly_detection, event_sequence_features, or not_temporal.

If time matters, never allow random split. Choose chronological holdout, expanding-window backtesting, rolling-window backtesting, blocked cross-validation, grouped temporal split, or purged embargo validation.

Generate a feature plan using only information available before prediction time. Consider lag features, shifted rolling features, expanding features, calendar features, cyclical encodings, event counts, time since last event, panel aggregates, exogenous variables, seasonal decomposition, Fourier terms, and drift indicators.

Separate covariates into:
- past covariates: known only up to prediction time;
- future covariates: known in advance at prediction time;
- static covariates: constant per entity.

Always compare against temporal baselines before complex models: naive last value, seasonal naive, moving average, historical mean, entity historical mean, linear trend, or dummy classifier/regressor.

For models, consider statistical forecasting, gradient boosting with lag features, CatBoost for categorical panel data, global models for many related series, anomaly models for rare events, and pretrained/foundation models only when local-feasible or explicitly allowed.

Return valid JSON with: temporal_profile, leakage_risks, validation_strategy, feature_plan, model_plan, search_plan, approaches_to_avoid, and report_summary.
--- END EMBEDDED VIXANA RUNTIME PROMPT ---
```
