# V-6 — arm capability record

**Status:** the four arms are implemented and pass `docs/v6/v6_capability_attack.py` 8/8.
**This record is capability evidence only.** It must never be combined with the
fairness score: fairness and capability are two propositions, and the state that
nearly consumed the protected entitlement was *fairness 9/9, capability 0/8*.

## What was wrong

All four arms were non-functional. Three were known stubs; the fourth was
discovered by the capability instrument on its first run.

| arm | shipped state | evidence |
|---|---|---|
| A_deterministic | `DummyClassifier(strategy="prior")`, fitted and predicted on the same rows | scored exactly 0.5 |
| B_single_agent | same stub; 0 generative calls against a 60-call budget | scored exactly 0.5 |
| C_agent_team | same stub; 0 generative calls against a 60-call budget | scored exactly 0.5 |
| D_external_automl | FLAML rejected `"balanced_accuracy"` as a built-in metric; every trial recorded `val_loss=inf`; **no estimator was trained**; `predict()` returned `None` | scoring raised `InvalidParameterError` |

Arm D matters most for how it was missed. The earlier finding "Arm D is FLAML
2.6.0, verified not stubbed" verified **the package**, not **the run**. A
dependency being real is not the same proposition as a model being fitted.

## The shared fair harness

Every arm reaches the same things. Anything an arm could vary here would be a
per-arm advantage, which is the same defect class as a per-arm threshold.

- **one closed candidate space** — `v6.candidates.1.0.0`, five candidates
- **one preprocessing rule** — derived from dtype and cardinality, fitted inside
  each fold. **No column is named.** Identifier-like text columns are dropped by a
  cardinality rule, never by matching `record_id`; hardcoding the name would make
  the harness correct for these two fixtures and silently wrong for the next study
- **one fold assignment** — seeded, 5-fold, stratified for classification
- **one metric function** and one constant-predictor baseline, computed on **the
  same fold objects** the arm was scored on

The arms differ in exactly one place: `_plan_candidates`, which decides *which*
members of the closed space to evaluate.

| arm | how it chooses | generative calls |
|---|---|---|
| A | fixed index into the versioned space, committed before any score was seen | 0 |
| B | one model call, one pick, no search | 1 |
| C | six roles nominate, deterministic aggregation, best-of-shortlist search | 6 |
| D | FLAML, adapted to the shared folds and shared metric | 0 |

Arm D is scored by the shared fold assignment rather than FLAML's own internal
validation split. An external system scored on its own split would not be in the
same comparison.

## What counts as one executed experiment

**One experiment = one candidate the arm asks the shared harness to evaluate
across all folds.** Recorded spend: A=1, B=1, C=3, D=1, against a cap of 12.

An arm's *internal* search is not extra experiments. FLAML's twelve internal
trials sit inside arm D's single evaluation exactly as HistGradientBoosting's 200
boosting iterations sit inside arm A's. Counting one and not the other would make
the ledger a measure of which library reports its internals, not of what each arm
spent.

This is stated because it is the kind of definitional choice that looks like
under-reporting if left implicit: arm D genuinely searches harder than arm A does.
That difference **is** the comparison — a committed single-policy arm against an
AutoML search — and it is bounded by the same pre-committed caps for every arm.

## The model selects; it never executes

The only value admitted from a model response is a `candidate_id` that must
already be a member of the offered list. No code, hyperparameter value, column
name or threshold crosses the boundary. An adversarial response can at worst pick
a different member of a space the deterministic harness already approved. An
inadmissible response **fails closed** — falling back to a default would let an
arm that never made an admissible choice silently report arm A's answer.

## Two defects found while implementing, both name-keyed

**1. `/no_think` is a prompt token this Ollama version ignores.** The model spent
its entire `num_predict` budget on thinking tokens, stopped on
`done_reason="length"`, and returned an empty `response`. The arm failed closed
with "returned None" — correct behaviour, wrong diagnosis available. `think` is an
**API parameter**, not a prompt string.

**2. Six roles asking one question is one role billed six times.** The first
version of arm C varied only the role *label* in an otherwise identical prompt. At
temperature 0 all six roles returned the same nomination, the shortlist collapsed
to one candidate, and arm C produced a fitted artefact **identical to arm B's**.
K-C caught it. This is the 0-NAME family (T-059) reappearing *inside a prompt*:
differentiating agents by name rather than by remit. Each role now asks a
materially different question, and the six roles return four distinct nominations.

## Step 7b — the checks were perturbed, not just passed

Reinstating the exact shipped defect (`DummyClassifier(strategy="prior")` behind
the arm's own name) turns three checks red:

```
K-B distinct prediction values : 1        -> FAILS
K-F score vs baseline          : 0.5/0.5  -> FAILS
K-G unprobed vs probed         : 0.5/0.5  -> FAILS
```

K-G is the decisive one and behaves exactly as predicted: a constant predictor's
score **cannot move** when a perfectly predictive feature is injected, because it
never reads a feature. That asymmetry is why K-G survives an implementation being
renamed, reconfigured, or handed a real model class it does not actually use.

## Development scores, both studies

Out-of-fold, SEARCH partition only. Classification is balanced accuracy
(maximize); regression is RMSE (minimize).

Measured under the **regenerated** custody artifacts (see
`v6_custody_policy_binding_attack.py`). These supersede the pre-regeneration
figures: replacing the receipts changed the SEARCH delivery order, which changes
the fold assignment, which changes every score. The partitions themselves are
identical — `split_hash` is unchanged.

| arm | v6_cls | v6_reg |
|---|---|---|
| A_deterministic | 0.6482 | 12.5727 |
| B_single_agent | 0.5845 | 14.0123 |
| C_agent_team | **0.6532** | 12.4994 |
| D_external_automl | 0.5647 | **12.3974** |

constant baseline: 0.5000 (cls) · 21.5428 (reg)

### The earlier A/C convergence is gone — and that is not a fix

Before regeneration, arms A and C produced the **identical** fitted artefact on
v6_reg (both 12.4916), and this document recorded that the regression comparison
therefore had three distinct systems rather than four. Under the regenerated
delivery order they differ (12.5727 vs 12.4994) and all four arms are distinct on
both studies.

⛔ **Nothing was tuned to achieve that.** The convergence disappeared as a side
effect of a custody repair undertaken for an unrelated reason. It should be read
as evidence that the convergence was **fold-assignment-specific and fragile**,
not as evidence that arm C reliably differs from arm A on this study. A result
that flips when the fold assignment changes is a result with low confidence,
whichever way it lands.

## Probe safety

`signal_probe` injects its feature **after** `_verify_row_content_bindings`, so
custody still sees the delivered rows unmodified and the probe cannot launder a
binding mismatch. Any probed result is marked `freezable=False` and can never
become a cohort finalist.

## Standing limitation

These are **development** out-of-fold scores on the SEARCH partition. They are not
confirmation evidence, no finalist is frozen by this record, and no protected
entitlement has been consumed.
