# VIXANA V6 Stage 3 B0 — First-Fit Decision Sheet

**State:** proposed and blocked; `PHYSICAL_FIT_AUTHORITY = 0`.

## Proposed scientific decisions

- credit-g: ROC-AUC, maximize; source class order `good,bad`; proposed positive
  class `bad` and probability column 1.
- covertype: log loss, minimize; preserve all seven source-ordered columns.
- California Housing: MAE, minimize.
- Core starts with raw source-ordered features and its declared single-inner-
  validation selector. Any alternative preprocessing mode must be selected
  before B0.
- Semantic is excluded from the initial primary B0.
- Core and Tuned RF receive the first engineering smoke; the full Core/Tuned
  RF/FLAML/AutoGluon B0 pilot follows separate qualification.

These are recommendations for independent Science review, not approvals.

## Required external decisions

1. Independent Science metric, eligibility, class-probability, Core-selection,
   and exclusion review.
2. Owner approval of the exact credit-g fold-0 smoke packet and the root seed.
3. Formal rights/admission authority for credit-g before any content access.
4. Registered Gate 6 resource policy and protected execution authority for the
   named task, comparator, fold, and budget.
5. Tuned RF compatibility decision after the observed NumPy and scikit-learn
   import failures; no unreviewed patch or version substitution.

## Exact engineering-smoke request

Approve only this proposed envelope, after the decisions above are recorded:

- task 168757 / dataset 31 (`credit-g`), official repeat 0 / fold 0;
- VIXANA Core and Tuned RF, one isolated comparator process at a time;
- 2 CPU cores, 4096 MiB, 300 seconds per comparator/fold;
- one attempt, no automatic retry;
- approved root seed recorded before launch;
- Core raw preprocessing and single-inner-validation selection;
- ROC-AUC with `bad` positive and source probability order `good,bad`;
- independent held-out prediction custody, scorer recomputation, and terminal
  success/failure receipt required for every slot.

The exact machine-readable plan is
[`stage3_b0_credit_g_engineering_smoke.json`](stage3_b0_credit_g_engineering_smoke.json),
digest `629137085a56c148ed3e3eb165dca6fe5d2f8893c8c433edc0efbd8760cad5d`.
Approval of this smoke is not approval of the three-task scientific B0 pilot.

## One next step

After owner and Science sign the exact packet and Gate 6 registers the matching
resource/authority records, perform **one protected credit-g fold-0 Core smoke
attempt** through the existing custody → worker → adapter → held-out prediction
→ independent scorer → receipt path; stop and report the first terminal result.
