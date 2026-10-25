# Stage 3 B0 synthetic prediction custody and independent scoring

Status: `SOURCE_IMPLEMENTED`, `SYNTHETIC_CONTRACT_TESTED`, `RUNTIME_UNVERIFIED`, `SCIENTIFICALLY_UNAPPROVED`.

This source milestone adds a no-fit development chain in `stage3_b0_prediction_custody.py`. It does not acquire OpenML rows, fit a model, run a comparator, issue execution authority, or qualify a benchmark result. The B0 protocol and its primary metrics remain proposals pending Science and owner review.

## Evidence chain

A `SyntheticCustodyContext` binds an existing validated protocol, B0 slot, objective binding, candidate configuration, synthetic dataset admission, and synthetic evaluation split. It requires the pinned comparator environment and runner digests. For Core, an existing validated `CoreB0AdapterContract` may additionally be bound; this carries only a source reference. The context records the official OpenML split digest separately. Its `official_fold_correspondence` is always `NOT_ESTABLISHED_SYNTHETIC_FIXTURE`. The synthetic outer rows do not cover an official OpenML fold.

The selected synthetic split contains disjoint training, inner validation, and outer held-out row sets. The context commits to each set by digest and exposes only the outer row list to the prediction and truth validators. `PredictionEvidence` and `HeldOutTruthEvidence` require the complete ordered outer list, row-level alignment, canonical artifact and row-list digests, exact task/slot/configuration/environment/runner/split references, the metric and direction, an explicit outer-evaluation role, and synthetic provenance. They snapshot canonical JSON bytes before exposing a digest. Source-level structural checks do not prove a model was trained without leakage. Runtime custody must later independently attest data access, preprocessing fit scope, target separation, prediction origin, and full official held-out membership.

The prediction artifact supports finite binary scores or two ordered class probabilities for ROC-AUC, complete ordered multiclass probabilities for log loss, and finite scalar regression predictions for MAE. The held-out truth is a separate synthetic fixture artifact. Its source marker means an independently supplied fixture in this source test; it is not an authenticated external truth custodian. Classification class order is required to match across prediction and truth artifacts. A future admitted dataset must provide an independently verified class domain and label mapping.

`IndependentMetricEvidence` recomputes one fold from the two validated artifacts. `ReportedScoreComparison` keeps the independently computed score, optional reported score, normalized score, absolute difference, and `MATCH_WITH_PROPOSED_NUMERIC_POLICY`, `DISAGREEMENT`, or `MISSING_REPORTED_SCORE`. Failure, timeout, and incomplete outcomes cannot be promoted into a comparison score. `AMLB_NEGATED_OPTIMIZATION` explicitly negates a nonpositive AMLB loss scorer when the pinned objective uses `neg_`; raw scientific losses remain nonnegative with `MINIMIZE` direction. No representation conversion is implicit.

The existing v1 and v2 receipt validators remain unchanged. `bind_synthetic_recomputation_receipt` accepts only a v2 receipt bound to the same synthetic dataset/split, with `INCOMPLETE_EVIDENCE`, no score, and no execution evidence digests. The recomputed score stays in separate development evidence. The returned trace is synthetic and has physical fit authority zero. Existing v1 receipts still validate through the original validator; the new trace needs the v2 dataset/split links.

## Per-fold numeric conventions

- ROC-AUC uses the positive class at index 1 and average ranks for tied scores. It rejects a single-class held-out target population.
- Multiclass log loss uses the probability at the exact target-label column, floors zero/near-zero target probability at `1e-15`, takes the natural logarithm, and averages the positive loss. Each row must sum to 1 within an absolute `1e-12` tolerance; probabilities must lie in `[0, 1]`.
- MAE is the arithmetic mean of absolute scalar errors. It is not RMSE.
- Input numbers, arithmetic results, and reported scores must be finite. Boolean values are not accepted as numbers. Summation uses `math.fsum`.
- The proposed per-fold score comparison uses an absolute tolerance of `1e-12` and a relative tolerance of zero. This strict source-test convention is not a Science-approved benchmark acceptance threshold; a material mismatch remains explicit as `DISAGREEMENT`.

No fold or task aggregate is computed. Pooled predictions, fold averaging or weighting, uncertainty, paired tests, and practical significance thresholds still require Science decisions. Dataset content admission, framework runtime validation, hardware and resource parity, failure/timeout policy, actual prediction custody, and owner protocol approval remain open. The sealed confirmatory reserve is untouched.
