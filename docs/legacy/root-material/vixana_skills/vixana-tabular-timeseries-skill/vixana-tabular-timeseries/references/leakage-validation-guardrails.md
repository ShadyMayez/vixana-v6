# Leakage and Validation Guardrails

## Non-Negotiable Rules

1. Never random-split time-dependent data.
2. Sort by time before splitting, lagging, rolling, expanding, resampling, target encoding, or imputing.
3. Build all features inside each training fold. Do not build lag/rolling features on the full dataset before cross-validation unless the operation is proven past-only and fold-safe.
4. Treat target encoding, scaling, PCA, feature selection, imputation, and class balancing as train-only operations.
5. Never use future covariates unless they are known at prediction time, such as calendar features, planned promotions, public holidays, or official weather forecasts available before prediction.
6. For panels, do not let future rows from the same entity leak into training.
7. For labels with future windows, use purging and embargo when train and test label windows overlap.
8. Report the prediction timestamp and feature availability timestamp.

## Validation Strategies

### Chronological holdout
Use for simple MVP. Train on earlier time, validate on later time.

### Expanding-window backtest
Train window grows over time. Useful when production will accumulate all past history.

### Rolling-window backtest
Train window keeps fixed length. Useful when concept drift makes old data less useful.

### Blocked cross-validation
Use non-overlapping contiguous time blocks.

### Purged/embargoed validation
Use when labels are computed over future horizons or when observations overlap in time. Purge overlapping rows and optionally embargo rows around the test window.

### Grouped temporal split
For panel data, split by time within each entity or hold out future blocks for all entities. Avoid mixing one entity future into its past.

## Feature Leakage Checklist

- Does the feature use target values from after prediction time?
- Does the rolling window include the current target when predicting the current target?
- Does the aggregate use global data from validation/test periods?
- Does imputation use validation/test distribution?
- Does resampling/aggregation include future points in the bin?
- Is the target derived from a future event window that overlaps training windows?
- Are duplicate events spread across train and validation?
- Are IDs proxies for future-known outcomes?

## Safe Feature Construction Pattern

For every fold:

1. Split by time first.
2. Fit preprocessing on train only.
3. Create lag/rolling features using train history plus past context only.
4. Transform validation using only historical state available before each validation timestamp.
5. Score on validation.
6. Log leakage assumptions.

## Failure Triggers

Trigger a Vixana warning if:

- validation score is suspiciously high versus baseline;
- a feature has near-perfect correlation with target;
- the timestamp itself is after the target window;
- validation rows are earlier than training rows;
- target encoders were fit globally;
- SMOTE or resampling is applied before temporal split;
- rolling features are not shifted.
