# AIP Phase 0 — the 19-dataset benchmark report is NOT admissible evidence

**Verdict: SUPERSEDED.** 7 of 19 datasets were scored on the wrong data. The report's
root-cause analysis is falsified, but not in the way the plan predicted.

## The mechanism, named

`scripts/run_openml_benchmark.py` downloads and caches datasets to
`data/openml_benchmark/<name>.csv`. **For 7 of 19 the cached file does not contain the
named dataset.** Verified by shape against the report's own specification table:

| dataset | report says | cached file is | |
|---|---|---|---|
| `vehicle` | 846 x 18, 4-class | **1941 x 33, binary** | wrong dataset |
| `california_housing` | 20,640 x 8 | **284 x 9** | wrong dataset |
| `cpu_act` | 8,192 x 21 | **209 x 7** | wrong dataset |
| `segment` | 2,310 x 19 | **1,080 x 856** | wrong dataset |
| `concrete` | 1,030 x 8 | **583 x 10** | wrong dataset |
| `auto_prices` | 205 x 25 | **159 x 15** | wrong dataset |
| `wine_quality` | 6,497 x 11 | **4,898 x 11** | wrong subset |

`california_housing.csv` has columns `P85, P75, RMT85, CS82, SS82, S82, ME84, REV84, REG,
CL` — a socioeconomic panel, not housing. **R2 = -31.2 is a regressor fit on 284 rows of an
unrelated dataset.** That is the whole explanation; no ceiling is involved.

`vehicle.csv` is 1941 rows and binary, matching steel-plates-fault's row count rather than
vehicle's 846. The pipeline's own record for `vehicle_seed46` shows what it saw:
`n_rows 1552, n_cols 48, task_type binary` — vehicle is 846 rows and 4-class.
**The 1.0000 is a perfect CV score on a different, easier problem recorded under vehicle's
name.** `stage6_ceiling_audit_report.json` for that run reports `cv_score: 1.0` and
`empirical_local_consistency_ceiling: 1.0`.

## What this does NOT explain, and that matters more

**`bank-marketing` (45,211 x 16) and `blood-transfusion` (748 x 4) both load CORRECTLY.**
Their AUC of 0.5002 and 0.5264 is therefore a genuine pipeline defect, exactly as the plan
argued -- not a data-loading artifact and not a Bayes ceiling. **P1 keeps its target.**

## Provenance (Part 0.3)

1. **Harness:** `scripts/run_openml_benchmark.py`, in `/home/shady/Vixana` (the main
   checkout at `ab23409` with 32 dirty files) -- NOT the canonical `/srv/vixana`. It does
   NOT bypass the reasoning plane: it constructs `OllamaBrain` and `V5Pipeline` directly.
   The plan's assumption that it bypassed the governed path is **wrong**.
2. **Confirmation never ruled.** Every run directory contains a
   `confirmation_failure_receipt.json` with `outcome: INCONCLUSIVE`,
   `reason_code: CONFIRMATION_UNCOMPUTABLE`. The script catches `ConfirmationFailedError`
   and continues (`except ConfirmationFailedError: pass`).
3. **The reported score is `max(stage2 candidate val_score)`** -- a maximum over candidates
   of a VALIDATION score. That is the winner's-curse statistic, not a holdout result. No
   reported number is a confirmation score.
4. **On exception the score is recorded as 0.0** and averaged into the mean. A crash is
   indistinguishable from a genuinely terrible model.
5. **The "Accuracy" and "ROC-AUC" columns can be the same number.** `best_acc` falls back
   to `best_primary` when `raw_accuracy` is absent, and `best_auc` is set to `val_score`
   whenever the primary metric is not roc_auc.
6. **The seed arrays are not in the cited source.** `docs/openml_benchmark_real_results.json`
   contains only mean and std -- no per-seed values -- while the report presents 5-element
   arrays and calls them "100% directly from" that file. They are consistent with the
   mean/std and per-seed run directories exist, so they are probably real; but the report's
   own "Zero Estimation" policy is not satisfied by its stated source.

## Phase 0 acceptance gate

- Every score re-derived, or report superseded -> **SUPERSEDED.** 7 datasets scored on the
  wrong data; the remaining 12 report a max-of-candidates validation score, not a holdout.
- `vehicle` 1.0000 explained by a named mechanism -> **YES: wrong dataset cached.**
- Harness identified and its relationship to the reasoning plane stated -> **YES.**
- Every "Bayes ceiling" claim measured or retracted -> **RETRACTED.** No ceiling was
  measured anywhere; the claim was inferred from bad scores that had other causes.

## Consequence for the plan

- **Part 7's target table is unusable as written.** Targets for the 7 mislabelled datasets
  compare against numbers produced on different data. Re-derive after the loader is fixed.
- **P1 is now two jobs:** fix the dataset loader (identity, not just download), and fix the
  executor defect that puts correctly-loaded `bank-marketing` at chance.
- **The scoring path itself is a defect.** Reporting max-of-candidate validation score as a
  benchmark result guarantees selection optimism in every future run.
