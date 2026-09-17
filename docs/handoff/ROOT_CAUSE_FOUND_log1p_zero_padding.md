# ROOT CAUSE FOUND: `transform_validation` pads missing engineered columns with 0.0

Established 2026-09-08 by direct measurement of production artifacts from run
`openml_bench_1788885799` (credit-g, seed 42, holdout 0.7020, confusion matrix `[[0,60],[0,140]]`).
This is the first mechanism in this investigation confirmed rather than falsified. Eight
hypotheses preceded it.

## The mechanism, end to end

**1. `data_transforms.py:1137-1141` pads, it does not recompute:**

```python
if hasattr(self, "fitted_feature_names_") and self.fitted_feature_names_:
    for col in self.fitted_feature_names_:
        if col not in res.columns:
            default_val = 1 if "_freq_tier" in col else 0.0
            res[col] = default_val
```

When a fitted engineered column is absent from the transformed validation/holdout frame, it is
filled with a CONSTANT 0.0. The transform is not re-applied, and the fitted median the executor
already stores is not consulted.

**2. The measured consequence on the holdout meta-features:**

| column | Layer-2 coef | train mean | holdout mean | logit shift |
|---|---|---|---|---|
| `raw:log1p_credit_amount` | -0.707 | **7.730** | **0.000** | **+6.97** |
| `raw:log1p_duration` | -0.171 | **2.917** | **0.000** | **+0.91** |
| all other 47 columns combined | — | — | — | ~-0.05 |
| | | | **TOTAL** | **+7.83** |

Intercept 1.19. A mean-logit shift of +7.83 saturates the sigmoid: every holdout row is predicted
class 1. **That is exactly the observed `[[0,60],[0,140]]`.**

**3. The correct fill value existed and was bypassed.** The persisted
`Layer2PipelineWrapper.num_fill_values` DOES contain `log1p_credit_amount = 7.668` and
`log1p_duration = 2.945`. The wrapper applies that fill only when a column is ABSENT from the
incoming frame:

```python
fill_val = self.num_fill_values.get(col, 0.0)
s = pd.to_numeric(X[col], errors="coerce").fillna(fill_val) if col in X.columns else pd.Series([fill_val]*n_rows)
```

Because step 1 already inserted the column as literal zeros, `col in X.columns` is TRUE, the
zeros are not NaN, and the correct fill never fires. **Two mechanisms that would each have caught
this cancel each other out.**

## Why this evaded every earlier hypothesis

Every reconstruction I built used ONE consistent encoding for train and holdout, so the padding
path never executed and none of them collapsed (0.7960-0.7987 vs production 0.7020). The defect is
not in the method, the folds, the encoding scheme, or the meta-learner — it is in schema
reconciliation between partitions, which only the real pipeline performs.

## Relationship to the guard added earlier in this session

`_warn_and_check_missing_feature_cols` (added at the start of this session) covers the
BASE-CANDIDATE prediction path only. Its warnings in this run name only
`_row_id, _exclude_from_oof, _sample_weight`. The RAW meta-feature block has no guard at all, and
the padding at `data_transforms.py:1137` happens upstream of both.

Same defect class as the very first fix of this session, at a site the fix never covered. That is
the fourth instance this session of "fixed one site, missed its twin".

Note also: a COUNT-based threshold (`MAX_SILENT_MISSING_FEATURE_COLS = 3`) could never have caught
this. Two columns were enough to saturate the sigmoid. **The danger is magnitude, not count** —
zero-filling a column whose training mean is 7.73 is catastrophic; zero-filling five columns whose
means are near zero is harmless.

## Not yet established

- WHY `log1p_*` is missing from the transformed holdout frame in the first place. The padding is
  the amplifier; the absence is the trigger, and it has not been traced.
- Whether seed 43 (which does NOT collapse, holdout 0.8181) shows the same zeroed columns. That
  control run is in progress and is required before this is called complete.

## Do not write a fix yet

The obvious fix -- pad with the fitted median instead of 0.0 -- would mask the absence rather than
correct it, and would still feed the meta-model a constant column. Trace WHY the column goes
missing first. Eight hypotheses have already died from acting before measuring.

---

# CONTROL COMPLETED — mechanism confirmed with dose-response

Seed 43 (`openml_bench_1788887737`, holdout 0.8174, does NOT collapse) was run as the control.

**The zero-padding bug is present in BOTH seeds**, so it is not by itself what separates collapse
from health:

| seed | zeroed columns (train mean -> holdout mean) |
|---|---|
| 42 | `log1p_credit_amount` 7.730 -> 0.000, `log1p_duration` 2.917 -> 0.000 |
| 43 | `log1p_duration` 2.941 -> 0.000, `log1p_age` 3.541 -> 0.000 |

What separates them is the resulting SHIFT, which depends on which column is zeroed and what weight
the meta-model gave it:

| seed | total logit shift | intercept | logit + intercept | sigmoid | observed confusion matrix | holdout |
|---|---|---|---|---|---|---|
| 42 | **+7.831** | +1.193 | +9.02 | ~0.9999 | `[[0,60],[0,140]]` — fully degenerate | 0.7020 |
| 43 | **+1.081** | +1.193 | +2.27 | ~0.906 | `[[14,46],[2,138]]` — skewed, not degenerate | 0.8174 |

**The predicted saturation matches the observed confusion matrix in both cases.** This is a
dose-response relationship, which is considerably stronger evidence than a single-seed association.

## Final statement of the mechanism

1. `transform_validation` (`data_transforms.py:1137-1141`) pads any fitted column missing from the
   holdout frame with a constant **0.0**.
2. `log1p_*` features are among those missing, and their training means are large (2.9-7.7).
3. The Layer-2 wrapper's correct fill values (`num_fill_values`, which DOES hold 7.668 / 2.945) are
   bypassed, because the column is now present-and-zero rather than absent.
4. A standardised linear meta-learner turns that constant offset into a large mean-logit shift.
5. When the shift saturates the sigmoid, every holdout row is predicted one class: AUC collapses
   and the confusion matrix degenerates.

Severity is a lottery over which column happens to be zeroed and how much weight it carries —
which is also a plausible contributor to Vixana's run-to-run sd of 0.047 versus an untuned
RandomForest's 0.017.

## Still not established

WHY `log1p_*` goes missing from the transformed holdout frame. The padding is the amplifier; the
absence is the trigger. **That is the next thing to trace, and no fix should be written before it
is.** Padding with the fitted median would suppress the symptom while still feeding the meta-model
a constant column.
