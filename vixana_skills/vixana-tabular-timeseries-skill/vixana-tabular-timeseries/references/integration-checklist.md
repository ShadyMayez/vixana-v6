# Integration Checklist

## Backend

- Add `TabularTimeSeriesAgent` after Sherlock and before generic preprocessing.
- Add `TemporalValidationEngine` and make it own all time-dependent splits.
- Add `TemporalLeakageGuard` and run it before training each hypothesis.
- Add `TemporalFeatureEngineer` for fold-safe feature generation.
- Add memory tables for temporal profiles, validation plans, and feature plans.

## Frontend/Reports

Show:

- detected time column and panel columns;
- task variant;
- chosen validation strategy;
- leakage warnings;
- feature families selected;
- temporal baseline score;
- final model score;
- production prediction assumptions.

## Tests

- Time column detected.
- Random split rejected.
- Rolling target features shifted.
- Future covariates require known-in-advance flag.
- Panel future leakage blocked.
- Target encoding is fold-safe.
- Optional dependencies missing does not crash.

## Done Criteria

The skill is complete only when a sample tabular time-series dataset can run end-to-end with a leakage-safe split, temporal baseline, temporal feature plan, model hypotheses, and a report explaining why the selected method is valid.
