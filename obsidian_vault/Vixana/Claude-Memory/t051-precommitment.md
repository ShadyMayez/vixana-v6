---
name: t051-precommitment
description: "T-051 pre-commitment — protected-partition fit boundary; closed list of 9 checks, attack red before implementation, scope enlarged by recon"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

# T-051 pre-commitment — protected-partition fit boundary

Attack: `docs/t051_protected_partition_fit_boundary_attack.py`, committed **red**, before
implementation. **9 checks · 5 PASSED · 4 FAILED · 0 NOT_EXERCISED.**

## The proposition (owner-stated, one only)
> **No fit, selection, or optimisation touches the confirmation or terminal partition.**

Owner ruling: make it a **boundary check on the protected partitions**, not a check that reads
`_evaluate_holdout`'s implementation, so it **survives the T-018 §5 refactor** that follows.
Honoured: the attack never reads that source, never asserts a call count, and never names
`optimize_threshold_oof` or `engineer_features_global`. It observes only the feature matrix handed
to the frozen model and the score handed back.

## ⛔ SCOPE ENLARGED BY RECON — "small and independent" is FALSE
The threshold is **one of four** members of the class, all inside `_evaluate_holdout`, all
"decision derived from the protected partition":

| # | line | what is derived from protected data | status |
|---|---|---|---|
| 1 | `1174` `fix_target()` | **target binarisation from the protected labels** | NEW |
| 2 | `1175` `engineer_features_global()` | **the FIT entry point**, called on the protected frame | NEW |
| 3 | `1178` | `task_type` from protected label cardinality | T-053, folds in |
| 4 | `1211` | decision threshold maximising accuracy on protected labels | T-051 as filed |

**#2 is worse than the threshold.** `DataTransformExecutor.fit()` *calls*
`engineer_features_global()`, and the class provides `transform()` for validation rows — the
docstring says *"Applies fitted feature formulas without re-evaluating feature decisions."*
`v5_pipeline.py:1175` calls **the fit path** on the protected partition. Group means, z-scores,
min-max ranges and frequency maps are computed over the protected rows.

> **Fourth instance of the named pattern:** `data_transforms.py:623` states *"Frequency encoding is
> deliberately **not** performed here: it is a learned statistic and belongs in Pass B"* — **seven
> lines below `freq_map = self.df[c_col].value_counts()` doing exactly that.** The prohibition is
> written next to the violation.

## The closed list — 9 checks, pre-committed
- **T-A[confirmation|terminal]** CONTROL — the boundary is observed at all. Vacuous otherwise.
- **T-B[·]** ROW-INVARIANCE — prediction for row *i* must not depend on which **other** rows are in
  the partition.
- **T-C[·]** LABEL-INDEPENDENCE — returned score must equal the score recomputed from the model's
  own probabilities at the committed threshold. Selection can only push it **above**; the
  inequality is one-directional.
- **T-D** ROW-INVARIANCE under an **engineered-feature finalist**.
- **T-E** PROTECTED LABELS IMMUTABLE.
- **T-F** DISCRIMINATION — a compliant reference scorer must PASS B and C.

## Red state, before implementation
**T-C[confirmation]** `0.836103` exceeds every committed-threshold value → threshold selected on
protected labels. **T-C[terminal]** same, `0.884134` — **the terminal partition too**.
**T-D** `57/60` retained rows changed their feature vector when unrelated rows were removed.
**T-E** 25 distinct labels scored as `balanced_accuracy`.
**T-F PASSED** — the instrument can go green, so the reds mean something.

## ⚠ TWO of my own checks passed for the wrong reason. Both caught, both recorded.
1. **T-B PASSED and my recon claim was stronger than the evidence.** With a finalist whose expected
   columns are the raw ones, the frame-fitted features are computed on the protected partition and
   then **discarded** — leak present in the call graph, never reaching the model. **T-D exists
   because I refused to report the feature-fitting leak as demonstrated when my own instrument said
   it was not.** T-D is the production shape (Stage 1 commits a plan, the finalist is fitted on its
   output) and it is red.
2. **T-E's first form was VACUOUS.** It probed T-053 directly — widen protected label cardinality
   past the regression threshold, assert the metric does not switch — and **PASSED**. Reason:
   `fix_target()` binarises the protected target **before** task type is derived, so 25 labels
   became 2 and the switch never had the chance to happen. **One defect masked the other and the
   result was a green light.** Reshaped to a proposition that cannot be masked.
   Then it passed **again**: the caller's frame is unmutated because the scorer works on a copy.
   Final form checks **coherence** — a 25-class ground truth cannot honestly be scored as
   `balanced_accuracy`. Now red.

> **Third and fourth instances this session of a check passing for the wrong reason** (T-013 T-D,
> kernel T-D, now T-B over-claim and T-E twice). **The instrument is the thing most likely to lie.**

## The fix — LANDED at `6097018`, verified from bytes
Owner's shape, generalised from the threshold to the class: **the entire recipe is a committed
artifact from the search partition; the protected partition is only ever `transform()`ed and
scored.** `_commit_evaluation_recipe` (v5_pipeline.py:1170) freezes target policy, fitted
transform state, task type and threshold; confirmation (1490) and terminal (1525) consume it.
Frozen attack **9/9, byte-untouched**. Backend selection **82 passed, 1 failed** — the failure
fails **identically at baseline** (verified by stashing), so it is pre-existing.

## ⛔ THE 9/9 DID NOT MEAN WHAT IT APPEARED TO — fifth instance, and the sharpest
Tracing the fix's own symbols through the green run:
`_commit_evaluation_recipe` **0** · `fit` **0** · `_capture_fitted_transform_state` **0** ·
`transform` **0** · `_evaluation_recipe_for` **12 (all fallback)**.

> **Every line the fix installed was unreachable from the instrument that accepted it.**

The frozen attack drives `_evaluate_holdout` with a legacy candidate carrying no recipe → the
no-transformer fallback → the engineered feature is **never computed at all**. Row-invariance over a
matrix missing the row-dependent feature is **vacuous**. Pure 0-BLIND: the success condition was met
precisely BECAUSE the check could not observe the mechanism. **A frozen pre-commitment does not
protect against a fix that relocates the mechanism outside the instrument's reach.**

Hence `docs/t051_committed_recipe_coverage_attack.py` — **6/6**, driving the real path. Provenance
stated **in the file**: written AFTER reading the implementation, therefore coverage of a known
design, not blind pre-commitment — recorded as the weaker evidence it is.
U-B: engineered column reaches the model, score **0.8346** vs **0.5299 (chance)** on the fallback.
U-D: values match committed SEARCH statistics, differ from a protected recompute on **120/120** rows.
U-F: a refit-on-protected scorer moves **57/60** rows — same figure as T-D's original red.

## OPEN — the fallback scores a degraded matrix instead of halting
`score=0.5298507462686567`, **`error=None`**, on a finalist whose expected column is absent.
**Not reachable in production** (1472 commits the recipe before 1490/1525) → latent landmine, not a
live breach. The fail-closed fix is **BLOCKED**: it produces no model call for the frozen attack's
legacy engineered candidate, and T-D reports no-call as `NOT_EXERCISED` → gate goes 8/9.
**Codex reported this as a BLOCKER rather than adjusting the frozen file — 0ap/0aq paying for
itself a second time.** Awaiting an owner ruling; Claude must not resolve a conflict by editing its
own frozen instrument.

## New tickets
**T-058** `_capture_fitted_transform_state` re-implements the pair-selection loop of
`_synthesize_dynamic_features` instead of recording what was chosen — two implementations of one
rule that must stay in sync, diverging silently. **T-059** `physics_unit_policy` resolves columns by
substring match (`token in name`) — 0-NAME family.

## Not established
T-054 (`X_holdout` unbound on the stacked path) is **not** exercised — the fixture's finalist is not
a `StackedEnsemble`. Still control-flow-derived, **not observed**. **T-052** (metric identity via
`getattr`) is a different class — metric identity, not fit-on-protected — and stays with §5.

Related: [[t018-confirmation-authority]] · [[active-task]] · [[process-tiers]] · [[tickets]]
