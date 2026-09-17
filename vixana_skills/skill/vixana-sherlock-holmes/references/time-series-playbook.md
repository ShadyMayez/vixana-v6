# Time-Series Playbook

## Detection

Treat data as time-aware if any of these are true:

- datetime index
- datetime column
- column names such as date, time, timestamp, period, quarter, week, month, year
- monotonic time-like ID with sequential target behavior
- repeated entities over time
- target depends on previous observations

## Validation

Never use random split for time-dependent targets.

Use one of:

- chronological holdout
- rolling-origin validation
- blocked cross-validation
- grouped time split for panel data

## Feature engineering

Use leakage-safe features only from the past:

- lags: t-1, t-2, t-3, t-7, t-14, t-30
- rolling mean, std, min, max, median
- expanding statistics
- differences and percent change
- trend index
- calendar features: hour, weekday, month, quarter, is_weekend
- cyclical encodings: sin/cos hour, weekday, month
- holidays/events when known
- panel/entity lags if grouped time series

## Model choices

Small univariate series:

- ARIMA
- SARIMA
- ETS/Holt-Winters
- STL decomposition

Trend and seasonality:

- Prophet
- SARIMA
- LightGBM with calendar and lag features

Tabular time series:

- LightGBM_TS
- XGBoost_TS
- CatBoost_TS
- RandomForest_TS baseline

Deep/foundation candidates:

- Chronos
- Lag-Llama
- PatchTST
- Temporal Fusion Transformer
- N-BEATS

## Leakage warnings

- Do not compute rolling stats using future rows.
- Do not target encode using future labels.
- Do not normalize using future-only distribution in evaluation.
- Do not shuffle before split.
- Do not train on data after validation period.
