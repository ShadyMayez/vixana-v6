# T-018 — planning turn: where the confirmation guarantee lives

**Date:** 2026-08-11 · **Tier:** A (planning turn, not a work order) · **HEAD:** `ab23409`
**Instrument:** `docs/t018_target_metric_authority_detector.py` (AST, not grep)
**Status:** RECON + RULING. **No production byte is changed by this turn.**

T-018 was filed as *"confirmation compares against `target_metric` instead of a preregistered
`absolute_floor`, plus the four hardcoded entry-point values."* Both halves of that sentence are
wrong about the repository, and the way they are wrong is the finding.

---

## 1. The enumeration — derived, not transcribed

`backend/`, syntax-aware, every occurrence of the name `target_metric`:

| kind | count | meaning |
|---|---|---|
| `READ` | 46 | value read, decides nothing |
| `KWARG` | 14 | passed by keyword into a constructor/call |
| `AUTHORITY_COMPARE` | 8 | a **score** is compared against it |
| `AUTHORITY_CALL` | 6 | flows into `is_target_met_with_confidence(score, std, ·)` |
| `PARAM` | 8 | parameter, no default |
| `PARAM_DEFAULT` | 8 | parameter **with a numeric default** |
| `STR_KEY` | 8 | string literal / dict key |
| `ASSIGN` | 6 | rebound from an expression |
| `GUARD_COMPARE` | 6 | compared against a **literal** — see below |
| **total** | **110** | across **20 files** |

**The reported "four" is wrong in both directions, for two different reasons.**

- **Hardcoded entry-point values: 8, not 4.** `PARAM_DEFAULT` — `0.9` at
  `v5_pipeline.py:132`, `workflow_supervisor.py:30`, `real_workflow_supervisor.py:34`,
  `stage3_advanced_lab.py:670`, `stage6_ceiling_audit.py:103`; `0.0` at
  `stage2_model_council.py:217`, `stage2_model_council.py:958`, `stage3_advanced_lab.py:221`.
- **Authority-bearing sites: 14, not 4.** Eight comparisons plus six threshold calls.

### 1.1 Six comparisons look authority-bearing and are not

`GUARD_COMPARE` is a split the detector had to make, and it matters. Six sites compare
`target_metric` against a **numeric literal**:

```
target_metric > 1.0     # unit normalisation: percent-or-fraction
target_metric > 0       # disabled sentinel
```

These decide nothing about a model — they are guards on the carrier itself. Counting them as
acceptance predicates inflates the class by 43%. **A grep-derived count of "comparisons involving
`target_metric`" would have reported 14 and been wrong; the correct authority count is also 14, by
coincidence, because the six guards are offset by the six threshold calls a comparison-only search
would have missed entirely.** Two errors cancelling is not a derivation.

### 1.2 Thirteen of the fourteen are legal

Of the 14 authority-bearing sites, **13 steer the search** — whether to escalate to Stage 4,
whether to invoke the research broker, whether the ceiling audit reports a gap, whether the
supervisor keeps looping. The controlling plan §9.1 permits exactly this: *`target_metric` may
remain only as advisory UI/planning metadata.* Steering the search **is** planning metadata.

**Exactly one site is confirmation:**

```python
# backend/brain/v5/v5_pipeline.py:1263  (_evaluate_confirmation)
if score < self.target_metric:
    return "FAIL", score, "CONFIRMATION_FLOOR_NOT_MET"
```

The reason code already **calls it a floor**. It is a pipeline attribute defaulting to `0.9`.

> **T-018 is a one-line authority problem wearing a 110-site costume.** Converting all 14 sites
> would be over-scoping; converting only the naming would be under-scoping. The package is: **one
> predicate moves out of the pipeline object.**

---

## 2. There are TWO confirmation predicates, and they disagree

`backend/brain/v5/confirmation_evaluator.py` defines `LockedConfirmationEvaluator`, whose
`evaluate_with_outcome` implements a completely different rule:

```python
threshold = development_score - self.min_practical_delta   # non-inferiority vs development
outcome = PASS if conf_score >= threshold else FAIL
```

| | live path (`_evaluate_confirmation`) | `LockedConfirmationEvaluator` |
|---|---|---|
| comparison mode | `ABSOLUTE` against `target_metric` | `NONINFERIORITY` against `development_score` |
| threshold source | pipeline attribute, default `0.9` | argument, default **`0.0`** |
| production importers | live at `v5_pipeline.py:1365` | **ZERO** — `tests/` only |

**`LockedConfirmationEvaluator` has zero production importers.** It is the same shape as
`UniversalAgentKernel` ([[agent-layer-divergence-diff]]): the better-governed object exists, is
tested, and is not wired. Its `development_score` default of `0.0` means a caller who omits the
argument gets `threshold = -0.001` — **every finite score PASSes.**

Neither predicate is the one the normative spec describes. **BL21-CLAUSE-17** requires
`normalized(score) + comparison_tolerance >= normalized(absolute_floor) + minimum_meaningful_margin`,
and `normative_schema_registry.md:196` makes `absolute_floor` a **required** key of
`governance_thresholds`. Derived from bytes:

- **`absolute_floor` has ZERO references anywhere in `backend/`.** It exists in the WP0 pack, in
  `tests/backend/test_v5_pipeline.py`, and in memory. It was never implemented.
- `BenchmarkManifest` emits `governance.min_practical_delta`, `max_fold_std`,
  `max_calibration_error`, `resource_budget`… and **no `absolute_floor`**
  (`benchmark_manifest.py:117-125`). The implemented manifest is **non-conformant to the registry
  schema it is registered under.**

> **Three predicates: one specified, one built-and-unwired, one live. The live one is the only one
> nobody wrote a schema for.**

---

## 3. ⛔ P0 — the live confirmation path tunes a decision threshold on protected labels

This was not what T-018 was looking for and it is the most serious thing in this turn.

`_evaluate_confirmation` (line 1255) delegates scoring to `_evaluate_holdout`, which contains:

```python
# backend/brain/v5/v5_pipeline.py:1208-1212
if task_type == "binary" and probabilities is not None and probabilities.ndim == 2:
    y_prob_pos = probabilities[:, 1]
    best_tau, opt_acc = VixanaEnsembleSelector.optimize_threshold_oof(y_holdout, y_prob_pos)
    preds = (y_prob_pos >= best_tau).astype(int)
```

`y_holdout` here **is the confirmation partition's labels**. `optimize_threshold_oof`
(`ensemble_selector.py:90`) scans 41 thresholds in `[0.30, 0.70]` and returns the one that
**maximises accuracy against the labels it was handed**. The selected threshold is then used to
produce the predictions that are scored and compared against the floor.

**The confirmation score is therefore the maximum over 41 threshold choices fitted on the
confirmation labels.** Preconditions: `task_type == "binary"` and `predict_proba` available —
i.e. the ordinary case for the hard classification fixture.

Three aggravations, all from bytes:

1. **`confirmation_evaluator.py`'s own docstring forbids exactly this** — *"Prohibits fit/transform
   learning or threshold tuning on confirmation data."* The prohibition is written on the object
   that is **not wired**; the wired path does it.
2. **The same function scores the terminal partition** — `_evaluate_holdout` is called at `1255`
   (confirmation), `1467` and `1511` (terminal). The tuning is not confined to confirmation.
3. **The threshold optimises `accuracy` regardless of the declared metric.** `optimize_threshold_oof`
   is hardcoded to `accuracy_score`, while the score reported afterwards is `balanced_accuracy`.

> **Ceiling, immediate:** every confirmation and terminal score this pipeline has produced on a
> binary task with probability outputs is **a tuned-on-protected-data figure, not a protected
> measurement.** It joins the ~71% / 80.80% / 82.87–85.20% figures as unattributable. **T-051.**

### 3.1 Secondary defects found in the same function

- **`primary_metric` never reaches the scorer, and the correct access pattern is in the same file.**
  Line 1216 reads `getattr(self, "primary_metric", "balanced_accuracy")`. **`self.primary_metric` is
  never assigned anywhere in `v5_pipeline.py`** — derived: zero assignment sites, zero `setattr`.
  The attribute does not exist, so the default always wins. Lines **993** and **1041** of the same
  file read the manifest correctly via `getattr(self, "benchmark_manifest", {}).get("primary_metric")`.
  **The confirmation scorer is the one place that reads the attribute that was never created.**
  Same shape as **0-BLIND**: a lookup that cannot observe reality, reporting a value.
  Compounding it, lines **1219-1220** then silently rewrite a declared `accuracy` to
  `balanced_accuracy` on binary tasks — so `holdout_metric_name`, the label written into the
  receipt, can differ from the manifest's committed metric by construction. **T-052.**
- **`task_type` is re-derived from the protected partition.** Line 1178:
  `"regression" if df_holdout_feat[target_col].nunique() > 20 else ...`. The task type — a
  committed manifest field — is recomputed from the confirmation partition's own label
  distribution. A confirmation slice with ≤20 distinct values silently becomes a classification
  task. **T-053.**
- **Stacked finalists make confirmation structurally uncomputable.** Lines 1181-1183 (`is_stacked`)
  bind `df_clean_holdout` and `preds` but **never bind `X_holdout`**; line 1204 then evaluates
  `pipeline.predict_proba(X_holdout)`. `NameError` is not in the `except (AttributeError,
  ValueError)` tuple, so it reaches the outer handler and returns `(None, err)` →
  **`INCONCLUSIVE` → `S_END`**. A `StackedEnsemble` finalist on a non-regression task can never
  reach terminal evaluation. **T-054.**

---

## 4. The ruling

**The confirmation guarantee does not live in the pipeline. It lives in a committed record held by
custody, and the predicate that reads it must not be a method of the object being judged.**

`self.target_metric` fails this on structure alone: a predicate reading an attribute of the
pipeline is one assignment away from being set by the thing it judges, and nothing in-process
prevents that assignment (**A2/C2b are open** — the boundary is advisory). Renaming the attribute or
sourcing its value from the manifest **does not fix this**; it relocates the number while leaving
the authority inside the judged object.

Accordingly:

1. **`absolute_floor` is NOT resurrected.** The controlling plan §9.1 replaces it with a
   metric-aware, direction-aware `ConfirmationCriterion`. Implementing the registry's
   `absolute_floor` key now would build a **MAXIMIZE-only** predicate and then have to delete it at
   V-5. The registry schema's `governance_thresholds.absolute_floor` requirement is a **known
   divergence to be amended**, not a gap to be filled. → **T-055** (spec amendment, same shape as
   `c8deebd`).
2. **Direction is the reason T-018 is a generality blocker, not a governance nicety.** Every one of
   the three predicates hardcodes higher-is-better (`score < floor`, `conf_score >= threshold`,
   `score >= target`). **V-5 requires a lower-is-better metric.** Under RMSE, all three predicates
   pass a *worse* model and fail a better one. This is not a policy preference — it is the engine
   producing an inverted verdict, silently, on the second dataset. **`direction` is the field the
   package exists for.**
3. **The 13 steering sites stay.** They are §9.1-legal advisory metadata. They are **not** renamed
   in this package; a rename touching 110 sites to fix one is exactly the maximum-instrument /
   minimum-stakes trade [[process-tiers]] forbids.
4. **Metric identity is derived and asserted, never defaulted.** The criterion binds a metric ID;
   the scorer asserts the metric it computed equals the metric the criterion names, and refuses
   otherwise. `getattr(self, "primary_metric", …)` is the defect class, not the fix.
5. **The P0 in §3 is separable and comes first.** It is a live defect invalidating existing
   figures; it does not depend on the criterion existing.

---

## 5. Finite package specification — the successor to T-018

**Not authorised by this turn. This is the spec the owner rules on.**

### 5.1 `ConfirmationCriterion` — the record

Per plan §9.1, minimum fields (to be added to §5.1 of the normative spec so the **conformance
registry derives them**, exactly as `Observation`/`VerifierResult` were handled at `c8deebd`):

`criterion_id` · `schema_version` · `study_digest` · `metric_id` · `metric_version` ·
`metric_params` · **`direction` ∈ {MAXIMIZE, MINIMIZE}** ·
`comparison_mode` ∈ {ABSOLUTE, BASELINE_RELATIVE, NONINFERIORITY} · `threshold_value` ·
`baseline_artifact_digest` (required iff mode ≠ ABSOLUTE) · `uncertainty_method` ·
`confidence_level` · `margin` · `aggregation_policy` · `slice_policy` · `derivation_method` ·
`evidence_ids` · `development_closure_receipt` · `committed_by` · `commitment_digest`.

The registry's `governance_thresholds` block is amended: `absolute_floor` → `criterion_ref`.

### 5.2 Scope — exactly this, nothing adjacent

| in scope | out of scope |
|---|---|
| `ConfirmationCriterion` schema + spec §5.1 entry + registry entries | the six-role agent team (V-4) |
| the **one** site `v5_pipeline.py:1263` | the 13 steering sites |
| direction-aware predicate as a **free function**, criterion in / verdict out | process isolation (V-8, A2/C2b) |
| custody commit + `development_closure_receipt` binding | `LockedConfirmationEvaluator` — **not deleted**, not wired |
| metric-identity assertion replacing `getattr` (T-052) | the WP0 pack rebuild |

The predicate must be a **pure function of (criterion, score, uncertainty)** living outside
`V5Pipeline`. If it can read `self`, the ruling has not been implemented.

### 5.3 Attack, before implementation (rule: attacks first, CONTROL first)

1. **CONTROL** — a MAXIMIZE criterion reproduces the current verdict on a known score pair. If
   CONTROL does not go red when the predicate is reverted, the attack proves nothing.
2. **DIRECTION** — identical scores under a MINIMIZE criterion invert the verdict. This is the
   discriminating check; a predicate that passes both directions with one comparison operator is
   not reading `direction`.
3. **NO-CRITERION** — confirmation with no committed criterion **refuses**; it does not default,
   and it does not PASS.
4. **METRIC MISMATCH** — a criterion naming `roc_auc` against a scorer computing
   `balanced_accuracy` refuses. Must go red today (T-052).
5. **NO-TUNING** — the confirmation scorer, given the same frozen candidate and partition, returns
   a score **independent of the partition's labels beyond the metric computation**. Concretely:
   permuting `y_true` must not change the *decision threshold*. Must go red today (§3 P0).
6. **BLIND-CHECK (rule 0-BLIND)** — every check above must be shown to discriminate by reverting
   the implementation and observing red. A hardcoded absence is not a derivation.
7. **NOT_EXERCISED is a failure.** Any check whose precondition fails must report, not skip
   (rule 0ao — three silent-skip sites were found this way at T-013).

### 5.4 Sequencing

**P0 first (§3), criterion second.** They are independent: the tuning defect is live and
invalidates figures now; the criterion is a **V-6 prerequisite** and V-4/V-5 never touch protected
evaluation (plan §9.2). Building the criterion before V-4 would gate the agent slice on a record
the agent slice cannot use.

---

## 6. Tickets opened by this turn

| id | severity | statement |
|---|---|---|
| **T-051** | **P0** | Confirmation and terminal scoring tune a decision threshold on protected labels (`v5_pipeline.py:1208-1212`), maximising `accuracy` regardless of declared metric. All existing binary confirmation/terminal figures are unattributable. |
| **T-052** | P1 | `self.primary_metric` is never assigned; the manifest's fail-closed `primary_metric` reaches the scorer through a `getattr` default (`v5_pipeline.py:1216`). |
| **T-053** | P1 | `task_type` is re-derived from the protected partition's label cardinality (`v5_pipeline.py:1178`) instead of the committed manifest. |
| **T-054** | P2 | `X_holdout` is unbound on the `is_stacked` path (`v5_pipeline.py:1181-1204`); a `StackedEnsemble` finalist forces `INCONCLUSIVE` → `S_END`. |
| **T-055** | P2 | `normative_schema_registry.md:196` requires `governance_thresholds.absolute_floor`; it has zero backend references and `BenchmarkManifest` does not emit it. Amend to `criterion_ref`. |
| **T-056** | P2 | `LockedConfirmationEvaluator` has zero production importers and a `development_score` default of `0.0` that makes every finite score PASS. Not deleted; disposition decided with the criterion package. |

## 7. What this turn did NOT establish

- **Whether the P0 changes any specific historical number.** The figures were already
  unattributable for other reasons; this adds a mechanism, not a measurement.
- **Whether `StackedEnsemble` finalists actually occur** in a real V5 run. T-054 is derived from
  control flow, not observed.
- **Anything about the other three pipelines.** They still have **no confirmation path at all**
  (unchanged ceiling); T-013 gates them, it did not fix them.
- **Any claim that the criterion, once built, is enforced.** It will be **advisory by convention**
  until process isolation lands. **A2 and C2b remain open.**
