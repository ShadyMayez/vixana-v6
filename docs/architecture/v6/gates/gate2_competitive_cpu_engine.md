# Gate 2 — competitive CPU engine

Status: **VERIFIED**
Architecture brief: `1.0.0`
Verified: 2026-09-17

Gate 2 implements the Vixana-owned competitive CPU-engine contracts under
`backend/automl/v6/`. Verification is entirely static or scripted. No estimator
was fitted, no benchmark or comparative experiment was run, and no production
dispatch was changed.

## Review history

The first implementation review left Gate 2 as **IMPLEMENTED_UNVERIFIED**. It
identified three related defects:

1. A calibrator's `cross_fitted` request could be accepted without proving the
   source predictor's fitted ancestors excluded the evaluated rows.
2. Ensemble lineage assigned the evaluation-row digest without deriving it
   from every nonzero-weight parent.
3. Target-encoding state stored an exclusion digest without checking that it
   represented the exact rows being evaluated.

The shared root cause was that child metadata could claim stronger evaluation
independence than its fitted ancestors proved. The history is retained here
because passing tests after the fix must not erase the original audit finding.

## Authoritative exclusion invariant

`backend/automl/v6/lineage.py` is the single authority for exclusion claims.
It uses:

- canonical, order-independent `RowSetIdentity` values;
- `FitStageExclusion` records containing the exact training rows, exact
  excluded rows, and typed fitted-stage role;
- enforced disjointness between training and excluded membership;
- reducible `ExclusionEvidence` carrying all score-affecting parent stages;
- the derived statuses `PROVEN_CROSS_FITTED`, `NOT_CROSS_FITTED`,
  `INSUFFICIENT_LINEAGE`, and `LINEAGE_CONFLICT`.

`cross_fitted=True` is only a request. It is never evidence. Proven status
requires all fitted stages to establish the same exact evaluation-row set.
Missing, partial, conflicting, wrong-fold, or corrupt lineage fails closed.
Provenance origin and fold labels do not establish exclusion.

The authority is applied consistently:

- Target-informed feature state requires typed target-encoding evidence and
  exact row-set proof when cross-fitted transformation is requested.
- Ensembles reduce only nonzero-weight parent evidence and require separate
  ensemble-weight-fit evidence for a cross-fitted claim. Zero-weight candidates
  do not become prediction ancestors.
- Non-identity calibration reduces source preprocessing, learner, ensemble (if
  present), and calibrator evidence. Identity calibration can only inherit what
  its source already proves.
- Prediction-store serialization preserves the complete typed proof. Missing
  proof after deserialization cannot be upgraded by a metadata flag.

Non-independent development diagnostics remain supported when cross-fitted
evidence is not requested. They do not receive proven exclusion status.

## Delivered engine components

- Three replay-only, model-specific feature views: native categorical,
  enhanced boosting, and sparse/scaled linear, including datetime and
  missingness handling with immutable fitted state.
- Exact CPU adapter descriptors for CatBoost, LightGBM, XGBoost, Extra Trees,
  Random Forest, Histogram Gradient Boosting, Logistic Regression, and Ridge.
  Optional packages are detected without estimator construction; unavailable
  backends are `SKIPPED_UNAVAILABLE` and never substituted.
- Deterministic fixed-work and externally timed deadline scheduling, incumbent
  priority, staged predecessor checks, explicit exhaustion/cancellation, CPU
  and memory limits, and finalization reserve.
- Append-only indexed `PredictionStore` admission with exact row, class,
  scope, partition, fold, recipe, fitted-state, training, learner, provenance,
  completeness, and lineage identities.
- Central probability validation before optional, disclosed numerical floors.
- One direction-aware `SelectionAuthority`, required uncertainty when the
  one-standard-error policy is active, deterministic ties, incumbent
  preservation, and diversity/cost-aware frozen Search shortlists.
- Greedy weighted ensemble selection with replacement, nonnegative normalized
  weights, scoring of actual averaged predictions, and best-individual
  comparison.
- Identity, temperature, and binary-sigmoid scripted calibration candidates.
- A guarded caller-to-consumer scripted path producing runtime evidence for
  each Gate 2 capability without fitting an estimator.

## Caller, consumer, and proof map

| Capability | Implementation | Intended caller | Downstream consumer | Verification evidence |
|---|---|---|---|---|
| Feature views | `feature_views.py` | Gate 2 engine / future authorized fit worker | learner adapter | `test_gate2_feature_views.py`, exclusion-lineage tests |
| CPU adapters | `learner_adapters.py` | scheduler/engine | future authorized fit boundary | adapter/scheduler tests |
| Scheduler | `scheduler.py` | Gate 2 engine | candidate execution boundary | adapter/scheduler tests, runtime trace |
| Predictions | `predictions.py`, `probability.py` | adapter output consumer | metrics, selection, ensemble | prediction/probability tests, persistence tests |
| Selection | `selection.py` | Gate 2 engine | ensemble | selection tests, frozen-shortlist trace |
| Ensemble | `ensemble.py` | Gate 2 engine | calibration | ensemble and exclusion negative tests |
| Calibration | `calibration.py` | Gate 2 engine | scripted result / future bundle | calibration and exclusion negative tests |
| Exclusion proof | `lineage.py` | feature, ensemble, calibration | evidence status and serialization | `test_gate2_exclusion_lineage.py` |

## Verification

| Command | Result |
|---|---|
| `python -m pytest tests/v6 -q` | `80 passed in 0.33s` |
| `python -m compileall -q backend/automl/v6 tests/v6` | Exit 0, no output |
| `git diff --check` | Exit 0, no output |
| `python -m ruff check backend/automl/v6 tests/v6` | Not executed: Ruff is not installed (`No module named ruff`). |

The focused closure suite includes negative cases for invalid, missing,
partial, wrong-fold, and corrupt parent evidence; zero-weight ensemble parents;
training/exclusion overlap; cross-fitted calibration; target-encoding replay;
and serialization/restart preservation.

## Acceptance boundary and limitations

Gate 2 is verified as engineering infrastructure: immutable contracts,
deterministic scripted behavior, fail-closed lineage, bounded resources, and
observable caller-to-consumer wiring.

It is not scientific evidence. No claim is made that any learner, feature view,
ensemble, or calibration candidate improves prediction quality. Real adapter
construction, fitting, persistence, and resource measurement remain unverified
until a separately authorized bounded smoke workload. Promotion, Terminal,
production rollout, and live agents remain later gates.

Canonical training/exclusion row identities are intentionally explicit in the
proof contract. A future production persistence design must account for their
storage and privacy cost without weakening mechanical membership proof.

## Focused closure review

- Plan alignment: **PASS**. The three reviewed defects share one central
  authority and have positive, negative, and persistence coverage.
- System integrity: **PASS**. The changes remain isolated under V6, introduce
  no production dispatch, and preserve the execution authorization boundary.
- Production readiness for Gate 2 scope: **PASS**. Cross-fit requests fail on
  missing, partial, conflicting, wrong-fold, wrong-stage, overlapping-training,
  or corrupt evidence. Non-independent diagnostics remain explicitly allowed.

Focused question: can a V6 artifact claim cross-fitted/evaluation-row exclusion
without every score-affecting fitted ancestor proving exclusion of those exact
rows? **No.** A proven result is derived only by `ExclusionLineageAuthority`
from canonical, typed, disjoint training/exclusion membership for every reduced
fitted stage. The negative suite mechanically exercises each failure mode.
