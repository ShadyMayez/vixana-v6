# Source Map Used for Skill Design

Use these sources for further implementation context:

- sktime forecasting documentation: forecasting differs from ordinary tabular prediction; sktime provides forecasting workflows, pipelines, temporal tuning, reductions, and backtesting concepts.
- statsmodels tsa documentation: AR, VAR, ARMA/ARIMA, exponential smoothing, state space, autocorrelation, periodogram, and statistical tests.
- Darts covariates documentation: distinguishes past covariates, future covariates, and static covariates.
- Nixtla MLForecast documentation: lag transformations such as rolling means and expanding statistics.
- tsfresh documentation: automated feature extraction for time-series and sequential data, with caveats for highly irregular series.
- scikit-learn TimeSeriesSplit documentation: time-ordered data needs special CV to avoid training on future data and testing on past data.
- pandas time-series documentation: resampling, upsampling, downsampling, frequency conversion, forward fill, and aggregation.
- Feature-engine datetime documentation: datetime features, cyclical features, and forecasting features.
