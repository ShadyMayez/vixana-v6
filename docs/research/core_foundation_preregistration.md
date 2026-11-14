# Core foundation selection and enhancement — pre-registration

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-10-30, before any `vixana_core_v2@budget120`
receipt existed and before V5 regression results. No new Core versions are created; the result is
either **VIXANA Core V2.1** or **VIXANA Core V5.1**.

## Data and conditions

- Suite `dev_v1`: 14 OpenML datasets (8 classification, 6 regression), seeded 5-fold
  (FOLD_SEED 20261029), disjoint from B0. B0 results are never used for selection.
- Every cell: 2 CPUs, 4096 MiB cgroup, swap 0, network namespace, 120 s framework budget.
- Budget compliance is enforced in analysis from the receipt's recorded wall time: a cell over
  132 s (budget + 10%) is scored as a failure under the **strict** rule (the primary rule).
- Failed cells take the worst score observed in that fold; they are never dropped.
- Tool: `python3 -m tools.research.compare_dev A B` (paired per-fold differences, Nadeau–Bengio
  corrected 95% intervals, Wilcoxon signed-rank across datasets of relative differences,
  classification and regression separately).

## Phase 2–3: foundation decision rule

Compared: `vixana_core_v2@budget120` (V2 with its built-in budget guard, config-only adapter)
versus `vixana_core_v5`. The unrestricted `vixana_core_v2@strong_cv_ens` is reported but is not
a budget-matched comparator.

1. Acceptance threshold for a foundation: no failed cells and no strict over-budget cells.
   A system that misses it on more than 2 of 70 cells is not eligible unless both miss.
2. V5 is selected if, under the strict rule, it is better on at least 9 of 14 datasets **and**
   the median relative difference favours it. V2 is selected under the mirror condition.
3. Otherwise the difference is treated as uncertain and the simpler architecture (V2) is selected,
   unless V2 fails the acceptance threshold and V5 passes it.
4. Statistical superiority is claimed only when the Wilcoxon p < 0.05 within a task group.

## Phase 4–5: enhancement candidates (closed list)

Each candidate is a single toggle on the selected foundation's frozen reference configuration,
run on all 70 dev cells, compared to the reference with `compare_dev` (strict rule).

| ID | Hypothesis | Toggle |
|---|---|---|
| E1 | Budget starvation: an expensive first learner (CatBoost) can consume the budget on larger multiclass tasks, leaving one-member "ensembles". Running cheap learners first and capping each learner's CV share preserves ensemble diversity. | learner order cheap-first + per-learner share cap |
| E2 | Learner portfolio: LightGBM adds out-of-fold diversity worth its cost (for V5 this is the existing `@nolgb` removal ablation). | add / remove LightGBM |
| E3 | Final model: fold-model averaging versus a conditional full-data refit (for V5 the existing `@bag` ablation). | refit vs bag |
| E4 | Calibration: temperature scaling fitted on out-of-fold predictions lowers held-out log loss. Log-loss tasks only. | calibrate on/off |
| E5 | Unused budget, multi-seed: refitting the selected members with extra seeds and averaging reduces variance. | seeds = 3 when budget allows |
| E5b | Equal-cost alternative to E5: the same leftover time spent on a second CV repetition for selection and ensemble weights. | repeated CV x2 when budget allows |

Retention rule (all must hold): strict-rule median relative difference > 0 and better on ≥ 8/14
datasets; no dataset worse by more than 1% relative beyond its NB interval; no new failed or
over-budget cells; mean wall time increase ≤ 30%. E5 is retained only if it also beats E5b.
Candidates are evaluated against the same reference, then accepted ones are combined once and the
combination is checked on the full suite. No further candidates are added after seeing results;
any additional idea is recorded as future work for a separate, untouched confirmation suite.

## Known risk

`dev_v1` has already informed V2–V5 design choices, so dev-suite gains are optimistic. B0 is an
adaptive benchmark (earlier observations informed choices). A genuinely untouched task set is
reserved for later confirmation.

## Amendment 1 (2026-10-30, after the foundation decision, before any V5.1 ablation receipt)

Foundation = V5 (see `V2_V5_COMPARISON.md`). The comparison showed that in 20/70 reference cells
only CatBoost runs, so E2–E5b cannot be measured against the plain V5 reference (LightGBM, the
ensemble, refit and calibration are inactive in those cells). The candidates are therefore staged:

- **Stage 1:** `vixana_core_v5_1@ref` (V5.1 code, every toggle at the V5 setting) and `@e1`. The
  reference rerun also measures run-to-run noise against the original `vixana_core_v5` receipts.
- **Stage 2:** if E1 is retained it becomes reference R1, and E2, E3, E4, E5, E5b are each one toggle
  on R1. If E1 is rejected, stage 2 runs on the plain reference.
- E1 concrete design (fixed now): learner order linear → LightGBM → HistGradientBoosting → Extra
  Trees → CatBoost; each learner may use at most the remaining CV time divided by the number of
  learners still to run (unused share rolls forward; the last learner gets the remainder).
- E5 concrete design: after the final members are assembled, refit each refit-mode member with
  2 extra seeds while the projected refit fits the budget; average per member.
- E5b concrete design: after the first CV pass, run a second 5-fold repetition (different split
  seed) per completed learner, best-scoring first, while the projected cost plus reserved refit time
  fits the budget; average OOF predictions and fold-model test predictions over repetitions.
- E2 on R1 = drop LightGBM. E3 on R1 = fold-model averaging instead of refit. E4 on R1 = no
  temperature scaling.

## Amendment 2 (2026-10-30, owner request "best as AutoML: data processing, model selection and hyperparameters", before any stage-2 receipt and before stage-1 results were inspected)

Evidence consulted (all from receipts that predate V5.1):

- Data processing: Core V1's deterministic feature search had no measurable effect
  (`vixana_core` vs `@nofs`: Wilcoxon p = 0.84 classification, 0.25 regression). The dev suite has
  little missing data (one dataset) and few categorical columns, so no new feature-engineering
  candidate is justified by evidence. Regression targets: skew 1.51 (insurance) and 1.62 (diamonds).
- Hyperparameters: on dev_44964 Core V1's Extra Trees configuration (holdout-selected) reached MAE
  4.99 against V5's CatBoost-only 6.49 and V2's HGB 5.67, so the configuration within a family matters.

Two candidates are added to stage 2 (same retention rule; each one toggle on R1):

| ID | Hypothesis | Toggle |
|---|---|---|
| E6 | Hyperparameters: one alternative configuration for each of the two best families (by OOF score after the first pass), run when the budget allows after reserving refit time and added to ensemble selection, finds better members than one default per family. Fixed table: Extra Trees max_features=1.0 (regression) / 0.5 (classification), min_samples_leaf=1; LightGBM num_leaves=127, learning_rate=0.03, min_child_samples=10, colsample_bytree=0.6; CatBoost depth=8, learning_rate=0.05; HGB max_leaf_nodes=63, min_samples_leaf=10, l2=0.1; linear 10x stronger regularisation. | `hp_alternatives=True` |
| E7 | Data processing (target): for regression with a positive target and skew > 1, learners are fit on log(y) and predictions are back-transformed with exp. For MAE the median is invariant under monotone transforms, so the L1 objective is unchanged in meaning. Only applies to dev_46931 and dev_44979; elsewhere it is a no-op. | `log_target=True` (run on the 5 regression datasets) |

Stage 2 therefore has E2, E3, E4, E5, E5b, E6 (70 cells each) and E7 (30 regression cells), on four
2-CPU lanes. A fifth lane is not used: it would oversubscribe the 8 cores and distort budget timings.
E5, E5b and E6 are alternative uses of the same leftover budget; if more than one is retained, the one
with the largest median gain is kept and the others are re-tested on top of it once.

## Amendment 3 (2026-10-30, after stage-1 results; disclosed post-hoc)

Stage 1 outcome (`v5_1_stage1_e1.json`): the V5.1 reference reproduces V5 exactly where no wall cap
triggers (≤ 0.5% elsewhere). **E1 is rejected**: better on 5/14 datasets, 2 new over-budget cells
(dev_41150, 130–135 s), dev_1497 log loss 0.0085 → 0.0134.

Diagnosed defect (from E1 receipts): Extra Trees and HistGradientBoosting have no per-fit wall cap;
under fair share they hit their share boundary mid-CV, raised `TimeoutError` and discarded 30–55 s of
work each (dev_44964: both failed, CatBoost then skipped; dev_41150: uncapped 54 s Extra Trees fit
caused the overrun). This is an implementation defect in the E1 design, not evidence against fair
budget sharing. One corrected variant is tested, then the stage proceeds; no further E1 variants.

- **E1'** `schedule="fair_share_capped"`: E1 plus warm-started chunked growth (50 trees / 50 boosting
  iterations per chunk) for Extra Trees and HGB under the same per-fit wall cap; partial models are
  kept; a learner is abandoned only past the global CV deadline.

Clarification of the retention rule, applied to E1' and all stage-2 candidates (fixed before their
results): datasets where the toggle produces identical predictions in every fold (a provable no-op)
are excluded from the "better on" count, and the count threshold is a strict majority of the affected
datasets. All other conditions (median > 0, no new failed or over-budget cells, ≤ 1% relative loss
beyond the NB interval on any dataset, wall increase ≤ 30%) are unchanged. Re-checked on E1 under the
clarified rule: still rejected (over-budget cells).

Because E1' was formed after seeing dev results, any gain it shows is adaptively selected; it needs
confirmation on untouched tasks before it can be called a general improvement.

## Amendment 4 (2026-10-30, after stage-2 results, before any stage-3 receipt)

Stage 2 outcome (`v5_1_stage2_e*.json`, rule as clarified in Amendment 3): E2, E3, E4 rejected; E5, E5b,
E6, E7 pass. E5 has the largest median gain among the three leftover-budget uses (+0.066% vs E5b
+0.012%, E6 +0.008%) and beats E5b directly (better on 10/14, median +0.13%). E7 changes only the
target transform and is independent of the leftover-budget candidates.

Stage 3 (fixed now, run once, no further candidates):

- **R2** = R1 + E5 + E7 (`@r2`). Combination check: R2 against R1 (`@e1p`) under the same rule.
- E5b and E6 are each re-tested once on top of R2 (`@r2e5b`, `@r2e6`) against R2 under the same rule.
- If R2 fails the check, the single best stage-2 toggle (E5) on R1 is the frozen configuration.
  If both re-tests pass, the one with the larger median gain is added; the other is not re-tested again.
- The frozen V5.1 configuration is whatever this procedure yields; it is then frozen without further tuning.
