# Model Selection Map for Tabular Time-Series

## Baselines

- Naive last value
- Seasonal naive
- Moving average
- Historical mean
- Entity historical mean
- Linear trend
- Dummy classifier/regressor

## Classical Forecasting

- ARIMA/SARIMAX: univariate or exogenous variables, good for small/medium series.
- ETS/Exponential Smoothing: level, trend, seasonality.
- Theta: strong simple baseline for many forecasting tasks.
- STL + model: decompose then forecast residual/seasonal components.
- VAR/VECM: multivariate interdependent series.
- TBATS/BATS: multiple seasonalities.
- Croston/SBA/TSB: intermittent demand.

## Machine Learning With Lag Features

- Linear/Ridge/ElasticNet with lags: interpretable baseline.
- Random Forest/Extra Trees with lag features: robust nonlinear baseline.
- LightGBM/XGBoost/CatBoost: usually strong for tabular time-series with many covariates.
- HistGradientBoosting: sklearn-native scalable baseline.
- Quantile regression variants: prediction intervals.

## Global Forecasting Models

Use one model across many related series when panel data exists.

- MLForecast with LightGBM/XGBoost/CatBoost.
- StatsForecast for many fast statistical series.
- NeuralForecast/Darts for deep global models.
- HierarchicalForecast for coherent hierarchical predictions.

## Deep Models

Use only when data volume supports them or pretrained/foundation models are available.

- LSTM/GRU: sequence patterns, medium data.
- TCN: temporal convolution, longer history.
- N-BEATS/N-HiTS: deep forecasting.
- TFT: known future covariates, static covariates, interpretable attention.
- PatchTST/Informer/Transformer variants: long sequence and multivariate tasks.

## Foundation and Pretrained Models

Search/consider when low data, many heterogeneous series, or a novel domain appears.

- Chronos-style foundation models.
- Lag-Llama style probabilistic pretrained forecasting.
- TimeGPT or other external APIs only if user allows non-local external model calls.

## Time-Aware Classification and Regression

- Logistic/Ridge/ElasticNet as baselines.
- LightGBM/XGBoost/CatBoost with temporal features.
- Survival models if labels represent time-to-event.
- Anomaly detection if positives are extremely rare or label quality is weak.
- Calibration and threshold tuning when probabilities matter.

## Selection Heuristics

- Few observations: classical/statistical and regularized models.
- Many series: global models and entity/panel features.
- Strong categorical/entity features: CatBoost or target/frequency encoding with temporal safety.
- Intermittent demand: Croston-family, zero-inflated features, two-stage occurrence+amount model.
- Strong calendar effects: calendar/cyclical features + boosted trees or Prophet-like models.
- High drift: rolling-window validation, recent-data weighting.
- Need interpretability: linear models, GAMs, SHAP on boosting, decomposition features.
