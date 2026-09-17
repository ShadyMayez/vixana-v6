# Time-Series Playbook for Tabular Vixana

## 1. First Diagnosis

Ask these questions before touching the data:

- Is there a timestamp, date column, period column, event order, or monotonic index?
- Is there a panel/entity column such as customer, product, store, sensor, location, stock, patient, or machine?
- Is the target a future value, future class, next event, future risk, demand, price, failure, churn, anomaly, or state?
- Are exogenous variables known before prediction time, known only after prediction time, or unknown?
- Does each row represent a time point, an event, a window, or an aggregate?
- Does the task require forecasting a value, classifying a future outcome, detecting anomalies, or ranking risk over time?

## 2. Task Taxonomy

### Forecasting
Predict future values of a target series. Examples: sales next week, temperature next hour, demand next month.

### Panel forecasting
Multiple related series share a schema. Examples: sales by store-product-day, sensor readings by machine, demand by region.

### Time-aware regression
Predict a numeric label where rows are time-ordered but the output is not necessarily a full future sequence. Examples: next-30-day revenue per customer, remaining useful life.

### Time-aware classification
Predict a class using only information available up to a prediction time. Examples: churn in next 30 days, failure in next 7 days, fraud risk at event time.

### Anomaly detection
Detect abnormal observations, windows, or entities. Requires avoiding contamination from known future anomalies.

### Event/sequence summarization
Rows are event logs; create per-entity windows, recency, frequency, trend, and transition features.

## 3. Temporal Structure Types

- **Single univariate series:** one timestamp, one target.
- **Multivariate series:** one timestamp, several observed variables.
- **Panel series:** entity ID + timestamp + target.
- **Hierarchical series:** product/store/region/category levels.
- **Irregular event stream:** events arrive at unequal intervals.
- **Windowed dataset:** each row already represents a time window.
- **Mixed tabular-time dataset:** regular tabular columns plus timestamp context.

## 4. Frequency Handling

Detect frequency by median timestamp difference, mode difference, domain hints, and index metadata. Mark frequency as hourly, daily, weekly, monthly, quarterly, yearly, irregular, event-driven, or unknown.

For irregular series:

- preserve event-time deltas;
- consider resampling only when domain-safe;
- include `time_since_previous_event` and `event_count_in_window`;
- avoid assuming equal spacing for features that require regular intervals.

## 5. Feature Families

### Calendar features
hour, day of week, day of month, week of year, month, quarter, year, weekend, business day, holiday, pay-day, month-end, quarter-end.

### Cyclical encodings
Encode cyclical variables with sine/cosine: hour, weekday, month, day-of-year.

### Lag features
Past target or covariate values at sensible lags. Choose lags by frequency and domain:

- hourly: 1, 2, 3, 6, 12, 24, 48, 168;
- daily: 1, 2, 3, 7, 14, 28, 30, 365;
- weekly: 1, 2, 4, 8, 13, 26, 52;
- monthly: 1, 2, 3, 6, 12, 24.

### Rolling features
Past-only rolling mean, median, min, max, std, quantiles, count, sum, slope, skew, kurtosis, volatility, rolling z-score.

### Expanding features
Cumulative mean, count, max, min, sum, historical conversion rate, historical failure rate.

### Exponential weighted features
EWMA, EWM variance, fast/slow EWMA difference, momentum.

### Difference features
first difference, seasonal difference, percent change, rolling percent change, acceleration.

### Decomposition features
trend, seasonal component, residual, Fourier seasonal terms, STL/MSTL component summaries.

### Recency and event features
age since first event, time since last event, time until next known scheduled event, count in last N periods, event density, burstiness.

### Panel aggregate features
entity history mean, entity rolling mean, category rolling aggregate, global lag aggregate, entity-vs-global ratio. Fit per fold to avoid future leakage.

### Window summary features
Use for sensor or event logs: mean, std, entropy, autocorrelation, peak count, zero-crossing count, FFT bands, quantiles, trend, energy.

## 6. Target Transformations

Use only when valid for the metric and domain:

- log1p or Box-Cox/Yeo-Johnson for positive skewed targets;
- differencing for non-stationary forecasting;
- seasonal differencing for seasonal series;
- clipping/winsorization only when outliers are measurement errors;
- quantile targets for probabilistic forecasting;
- classification thresholds for risk framing.

## 7. Baselines

Always compare against simple baselines:

- naive last value;
- seasonal naive;
- moving average;
- historical mean;
- entity-level historical mean;
- simple linear trend;
- dummy classifier for time-aware classification.

No complex model is credible until it beats the correct temporal baseline.
