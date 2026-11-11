# Stacking cycle: lever specification and keep rule (registered before design round 1)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. 2026-11-11. Plan: `stacking_cycle_plan.md` (rev 2). Gate for the sealed
set: `vs_autogluon_v2_registration.md` §9 (Amendment 2). Code identity is registered in §7 once the code is
committed, before the first design cell.

## 1. T9 diagnostic: what AutoGluon's Prep model gains from (free check, done)

`tools/research/t9_prep_ablation.py`, run in the AutoGluon 1.6.3 GPU venv:
- AutoGluon's own extreme Prep LightGBM config, from `zeroshot_portfolio_commercial_2026_08_05`.
- 8-fold bagging, 600 s, on CV fold 0 of a seeded 5-fold split of the whole table.
- These are contaminated tables, so this is diagnosis only. Every arm uses the same LightGBM parameters; only the
  generators change.

| Task | Plain (no generators) | Full Prep | Only RSFC | Full minus RSFC |
|---|---|---|---|---|
| mozilla4 (AUC) | 0.9703 | 0.9944 | **0.9948** | 0.9763 |
| nafld1 (MAE) | 174.79 | 166.58 | **166.35** | 172.68 |
| open_payments (AUC) | 0.9053 | 0.9766 | **0.9748** | 0.9745 |

Further arms on mozilla4:
- Only GroupBy: 0.9703 (no features made).
- Only Arithmetic: 0.9766.
- A separate 5-fold LightGBM check: arithmetic features alone gave 0.976–0.978, below plain LightGBM at 0.980.

**Reading:**
- The gap on all three real T9 losses is AutoGluon's `RandomSubsetFeatureCompressionGenerator` (RSFC), not
  arithmetic and not the tuned configuration.
- RSFC hashes random subsets of rounded feature values into keys, then out-of-fold target-encodes each key.
- On open_payments, the categorical interaction and OOF target-encoding generators also close the gap. Vixana's A2
  already has those.
- Vixana's A2 member scored below plain LightGBM on mozilla4 in every cycle receipt (0.9802–0.9810 vs
  0.9806–0.9818), because it has no RSFC.
- A2b is therefore redefined as **RSFC**, not "arithmetic at AutoGluon scale".

## 2. Line, base and carried levers

- **Development line: CPU.** The base is the frozen V5.7.1 core (`vixana_core_v5_7_1`). Every lever below is
  line-independent.
- **The G line inherits the kept set at freeze.** It gets its own combined design run (§5.4) against frozen G-final.
- **Not carried: P1, A1, A2, P3a, P2.** Their only evidence is the failed contaminated reserve read. P1 cost about
  110 s of median wall for +0.002%. They are switched off in every new arm. No claim depends on them, so no ablation
  arm is spent on them.
- **A1 on the G line: untested this cycle, a candidate for later.** It is not "no effect": its reserve group was
  4 wins of 5 on G with median +0.51%, including profb, a loss against AutoGluon best (contaminated, re-ranking only).
- **S1' is folded into S5.** In the frozen cores, classification already reserves a level-2 window (`l1_fraction`
  0.6, `l2_end` 0.97 in best_cpu). Indicators_of_Anxiety's L2 did run; its loss was budget-bound level 1, not a
  missing stack. The T8 case without a stack level (ae_price) is regression, where the frozen `stack~*` projection
  failed. S5 gives regression the same reserved window. No separate S1' arm, and no row subsampling anywhere.
- **S3b (Kumo/TabICL as stacker): not built this cycle.** It is G-only, targets no real loss, and does not fit the
  two-round cap. Recorded as untested.

## 3. Levers (config fields default off; frozen presets unchanged)

### A2b `rsfc_members` — RSFC LightGBM member (targets T9: mozilla4, nafld1, open_payments)
- **Member:** `lightgbm~rsfc`, Vixana's default LightGBM, on the original features plus RSFC features. Fitted inside
  each CV fold on that fold's training rows only, as A2 is.
- **RSFC, following AutoGluon 1.6.3 `rsfc.py`:**
  - Numerics are rounded to 2 decimals.
  - Base features: up to 150, ordered category → object → binary → integer → float, by ascending cardinality.
  - Subsets: the full feature set, plus up to 49 unique random subsets. Sizes are uniform in [2, p−1], drawn with
    `default_rng(seed)`.
  - Key: `pd.util.hash_pandas_object` of each subset's rows.
- **Encoding:**
  - Out-of-fold m-estimate target encoding of every key on the fold's training rows: 5 inner folds, stratified for
    classification, **alpha 0** (AutoGluon RSFC's setting).
  - Other frames get the full-training mapping.
  - An unseen key gets the prior.
- **Width:** binary and regression get 1 column per subset; multiclass gets k columns per subset. This matches
  AutoGluon: `rsfc.py` `select_for_multiclass` defaults to False (lines 74, 276–279), and the extreme config
  (`n_subsets` 50, `random_state` 84) does not set it. AutoGluon's later `SpearmanFeatureSelector(max_features=2000)`
  is approximated by the subset-count bound below, not reimplemented.
- **Feature and memory bound:**
  - The subset count is `min(50, floor(2000 / max(1, k_cols)))`, so at most 2,000 new columns. That is AutoGluon's
    `SpearmanFeatureSelector(max_features=2000)` bound.
  - The member is skipped when `n × new_cols × 4 bytes × 3` exceeds 1.5 GiB, which covers train, valid and test
    copies. The skip is noted.
- **Fires on:** every task with p ≥ 2, **in CV and in holdout mode** (above 30k rows the member is a level-1
  candidate on the holdout split, with the same inner out-of-fold encoding on its training rows). So T9 coverage is
  3 of 3, open_payments (73,558 rows) included. Checked by a forced-holdout smoke run, binary and regression.
- **Record:** the subset count and column count in notes, plus **the share of each other frame's rows whose
  full-feature key (subset 0) occurs in the training rows**. The note after the refits ("final") gives the test
  frame's share against all training rows; `decide1` reports it per task.
- **Mechanism, stated plainly (reviewer item 4):**
  - RSFC memorises groups of rows that share rounded values. Under a random split, a repeated entity (mozilla4's
    repeated ids) is in both training and test, and the encoding looks it up.
  - The gain is real on these benchmarks, and AutoGluon gets it too. It does not transfer to entities never seen in
    training.
  - The paper states this, with the per-task test-key seen share.
  - Product note: when the share is high, the user should be warned that the table has repeated entities and that a
    group split may be the honest evaluation.

### S4 `l3_select` — final selection over L1 ∪ L2 with a cross-fit guard (targets selection overfit: scene)
- Compute Caruana(L1) and Caruana(L1 ∪ L2) on the OOF rows. `ensemble_rounds` is unchanged.
- **Cross-fit:** split the OOF rows into halves using P4's `_halves` with seed + 4111.
  - Fit each selector on one half and score it on the other, both ways.
  - Pick L1 ∪ L2 only if its mean cross-fit score is **strictly** better. Ties go to L1.
  - The chosen selector is then refitted on all OOF rows.
- When no L2 candidate completed, the selection is plain Caruana(L1), as frozen.
- **Record:** the OOF scores of Caruana(L1) and Caruana(L1 ∪ L2), and both cross-fit means, in notes. This gives the
  like-for-like ensemble-vs-ensemble number the reviewer asked for, on every design cell.
- **Unit tests:**
  - L2 ignored when it equals L1;
  - L2 chosen when it is clearly better on both halves;
  - L2 rejected when it is better on only one half (no strict mean gain);
  - deterministic for a fixed seed.

### S2 `l2_inputs` — level-2 inputs, AutoGluon rule (stacking quality)
- **`"ag"`:** the per-family cap follows AutoGluon's `_get_dynamic_max_base_models_per_type`:
  - 1 per family below 1,000 rows, 2 below 5,000, 3 below 10,000;
  - then +1 per 5,000 rows, up to 12 at ≥ 50,000.
  - Within a family, the top models by OOF score are kept. There is no total cap (AutoGluon `max_base_models`
    default 0).
- **`"all"`:** every completed L1 model, with no cap.
- **Inputs:** probabilities, as AutoGluon uses them. Binary gets the positive class only; multiclass gets all k
  columns. Regression gets predictions on the fitted scale (log if `log_target`), as frozen.
- **Frozen:** top 6 by score, at most 2 per family, all k log-probabilities.

### S3 `l2_regularised` — add a regularised LightGBM stacker (stacking quality)
- **Stacker:** `l2~lgbreg`, LightGBM with `num_leaves` 15, `min_data_in_leaf` 50, `lambda_l2` 10,
  `feature_fraction` 0.8 and `learning_rate` 0.05, using the original features as well (with_x).
- It is bagged on the same folds as the other stackers. The frozen stackers (`l2~linear`, `l2~mlp`, `l2~lgbxt`)
  stay.

### S5 `regression_l2` — AutoGluon-style L2 for regression (targets T8 regression: ae_price)
- Regression uses the classification L2 block in place of `stack~*`:
  - S2 inputs;
  - stackers `l2~linear`, `l2~lgbxt` and `l2~lgbreg`;
  - windows `l1_fraction` 0.6 and `l2_end` 0.97, as best_cpu classification.
- Selection is S4's guarded selection when S4 is on, otherwise Caruana over everything.

## 4. Arms of design round 1 (CPU line)

| Arm | Config over frozen V5.7.1 | Firing subset |
|---|---|---|
| F | none (frozen) | — |
| R | A2b | tasks with p ≥ 2 (CV and holdout) |
| L | S4 + S2 `"ag"` + S3 + S5 | CV tasks with ≥ 2 completed L1 |
| La | as L, with S2 `"all"` | as L |

S2, S3, S4 and S5 are tested together as one rebuilt level 2 (arm L). This is because S4 guards the others and S5
needs S2–S4. La is the only within-L2 fork, the S2 rule. A lever that fails inside L is not separately rescued.

**Keep units (reviewer item 1).** L and La are each judged **separately per task type**: classification (binary and
multiclass: S2–S4) and regression (S5 with S2–S4). A pooled pass could hide a regression loss that Amendment 2's
"median ≥ 0 within each task type" would catch only after the confirmation read. So the units are R (all tasks),
L:classification, L:regression, La:classification and La:regression. A kept L:classification with a dropped
L:regression means the frozen regression level 2 stays.

## 5. Protocol and keep rule (fixed now, before any design cell)

1. **Data:** the `corpus_v1` design split (58 tasks: 25 binary, 17 multiclass, 16 regression; 7 above 30k rows),
   folds 0–1 of `dev_suite.folds(k=3)` (`FOLD_SEED` 20261029, the corpus' own fold rule; the design/confirmation
   assignment is `vixana-corpus-v1/split/1`), 300 s budget. Cells run serially under the final-evaluation gates: 9 GiB memory, 15 GB disk,
   GPU free, power state, spawner RSS, and two attempts.
2. **Pairing:** every arm is paired with an F cell from the same environment and the same registered code identity,
   interleaved in a seeded order (seed 20261111, drawn once for all 464 cells). No receipt from before the Fedora
   upgrade is reused.
3. **Two stages (reviewer, 11-11).**
   - **Stage A:** fold 0, all four arms (232 cells).
   - **Futility:** a unit whose fold-0 median gain on its firing subset is ≤ 0 stops and is dropped. This is written
     to `stacking_cycle_r1_futility.json` before stage B starts.
   - **Stage B:** fold 1, the surviving units' arms (on their task type) and F on those tasks.
   - The keep rule below is applied to the 2-fold means, as registered. A stopped unit is reported on fold 0 and
     never kept. The worst case is the full 464 cells.
4. **Keep rule, per unit, on its firing subset.** Task score is the mean over the two folds; gain is relative to F.
   A unit is **kept** only if all of these hold:
   - median gain > 0;
   - wins ≥ 2 × losses (ties: |gain| ≤ 1e-6, which is exact equality given the 0.0 noise floor);
   - **no task worse than −1% for tables with ≥ 1,000 rows, or −3% below 1,000 rows** (fixed 11-11, before the code
     identity; on 2-fold means of sub-1,000-row tables any selection change moves a task by about 1%);
   - the time rule: max wall ≤ 1.2 × budget, median ≤ 1.05 × budget, and a cell over 1.2× counts as a failure.

   A firing subset under 5 tasks is reported as **untested** and not kept. If both L and La pass within a type, the
   one with the higher median gain is kept; on equality, L (the AutoGluon rule) is kept.
5. **Round 2, the combined check, per line.** This is the second and last design round:
   - the kept units combined, on the CPU line vs F;
   - the same set on the G line (G-final + kept levers) vs frozen G-final;
   - all 58 design tasks, folds 0–1.

   **Pass or fail is per line:** median gain > 0, wins > losses, and the time rule. A line that fails is not frozen;
   the other may proceed. If round 1 keeps **exactly one arm** (its units, R alone or one of L / La), its 2-fold
   round-1 CPU result stands as the CPU combined check (same code identity; arms repeat exactly), and round 2 runs
   the G line only. If nothing is kept, there is no round 2 and the owner decides. No lever is swapped in or out
   after round 1.
6. **Then:** freeze, register code identity, and run the confirmation read once per line under Amendment 2. Give the
   owner the odds estimate, then he decides on v2.

## 6. Cost estimate

- **Round 1:** at most 464 cells (≈ 35 h); stage A is 232 cells (≈ 17 h), and each unit stopped at stage A saves
  its fold-1 cells.
  - Arm R's firing subset is nearly all tasks.
  - L and La skip only the tasks above 30k rows: 7 of 58.
- **Round 2:** at most 4 arms (2 per line) × 116 cells ≈ 35 h; G line only (≈ 17 h) if round 1 keeps one arm.
- **Confirmation:** about 38 h.
- **Sealed v2:** 1–1.5 days.
- **Total:** about 4–6 days, depending on stage-A stops and round 2's shape.

## 7. Implementation and harness (additive)

- **Engine** (`backend/vixana_engine`): `levers.py` (S2 `ag_max_per_type`, `l2_inputs`, `l2_matrix`; S3
  `L2_LGBREG`; S4 `l3_select`; A2b `rsfc` and helpers); config fields `rsfc_members`, `l3_select`, `l2_inputs`,
  `l2_regularised` (both cores) and `regression_l2`, `l1_fraction`, `l2_end` (regression); hooks in
  `core/classification.py` and `core/regression.py`; presets `stack_r_cpu`, `stack_l_cpu`, `stack_la_cpu`
  (`presets.STACK_ARMS`); `compat.ARMS` entries. All default off.
- **Unit tests:** `tests/vixana_engine/test_stacking_levers.py` (27 tests: S2 table and caps, S2 matrix, S3 spec, S4
  pick / reject / tie / determinism, RSFC base order, seeded subsets, fold-only fitting, signal, multiclass width,
  memory skip, regression).
- **Harness:** `tools/research/stacking_cycle.py` (options, `plan A|B`, register-code, `round1 A|B`, futility,
  decide1 = §5.3–5.4 coded as registered: units, stages, size-dependent worst-task limit); `final_eval.prepare` kind `"corpus"`; systems `vixana_stack_r`, `vixana_stack_l`, `vixana_stack_la`
  and, for round 2, `vixana_stack_cpu2` / `vixana_stack_g2`: the frozen arms' engine runners (`run_bundle("best_cpu")`
  / `("best_gpu")`), whose levers come only from their options block, so round 2 needs no code change;
  `run_fold.COMPARATOR_NAMES` maps them to `VIXANA_CORE_V5_7` (the frozen arm's slot seeds, so every pair shares
  seeds); `vixana_stack_g2` runs in the GPU venv and is in `GPU_SYSTEMS`.
- **Options:** `docs/research/stacking_cycle_options.json`: F = `final_eval_options.json`'s `vixana_core_v5_7_1`
  block; R / L / La = the engine presets.
- **Order:** 464 cells, `numpy.random.default_rng(20261111)` permutation of the four arms per task and fold.

## 8. Code identity

Recorded in `docs/research/stacking_cycle_code.json` by `register-code`, before the first design cell.

## 9. Amendment 1 (reviewer, 2026-11-11 06:11 EET; docs only, no tools/ or backend/ change; registered while stage A runs)

**When:** 8 of stage A's 232 cells had finished (all PASS valid). No result had been read beyond the four first-cell
checks of table 6 (validity, identity, order, notes). The futility file had not been computed.

**Why:** on table 6 (letter: 20,000 rows, 26 classes) arm R's `lightgbm~rsfc` was NOT_RUN with
TIME_BUDGET_PROJECTION. The member is an ordinary level-1 extra queued after the portfolio configs, so its time
projection can fail on large or many-class tables. The queue order is not changed mid-round.

**Gap 1: "firing subset" is run-time firing.**
- a. The firing subset of every unit is **run-time firing, as coded**: `stacking_cycle._fires` reads the arm's own
  receipt notes (R: an `lightgbm~rsfc rsfc:` note that is not a skip; L / La: an `l2 inputs:` note), on any fold
  used. The shape rule in §3 ("every task with p ≥ 2") describes where the member may run, not the subset. Run-time
  firing selects tasks with spare budget, so it is not a random subset.
- b. For every unit, the report gives **the all-task numbers beside the firing-subset numbers**: won / lost / tied
  and median over all tasks of the unit's type. decide1's `rows` hold every task with its `fired` flag; the
  all-task numbers are computed from them.
- c. **Harm check on the non-fired tasks.** Their gain should be a tie. Every non-fired task with |gain| > 1e-6 is
  listed with its cause. A unit is **not kept** if its non-fired tasks have a median below 0, or any non-fired task
  is beyond the size-dependent worst-task limit (−1% at ≥ 1,000 rows, −3% below).
- b and c are computed from `stacking_cycle_r1_result.json` (and, for stage A, the fold-0 rows) by an analysis
  script outside `tools/` and `backend/`, whose source and output are committed beside the result, so the
  registered code identity is untouched.

**Gap 2: round 2's pass rule could fail by construction.** With "median gain > 0" over all 58 tasks, levers that fire
on fewer than half the tasks give a median of exactly 0 whatever the wins. **Replaced**, for round 2 and for the
single-kept-arm shortcut alike (the shortcut is judged on all 58 design tasks, both folds):
- over all 58 tasks: wins > losses;
- median gain ≥ 0;
- median gain over the non-tied tasks (|gain| > 1e-6) > 0;
- the time rule.

Amendment 2's confirmation gate is unchanged: the Wilcoxon test drops zero differences, and its per-type condition is
already "median ≥ 0". The odds estimate for the owner will say that many ties leave fewer effective pairs, so less
power.

**Added to the futility report (stage A), per unit:**
- the firing count and the all-task numbers (b), plus the harm-check list (c) on fold 0;
- for R, every task where `lightgbm~rsfc` was NOT_RUN, with its rows, columns and classes;
- whether the three motivating shapes are inside R's firing subset: mozilla4 15,545 × 5, nafld1 12,588 × 6,
  open_payments 73,558 × 5, roughly 13k–74k rows and 5–6 columns. The futility rule itself (median gain ≤ 0 on the
  firing subset → stop) is unchanged.

**Spec text correction (reviewer condition 4, 11-11 05:55):** in §5.5, "arms repeat exactly" holds for the CPU line
(max 1.1e-05 run to run on the reserve), not for G-final (6e-4 on 312). The single-kept-arm shortcut applies to the
CPU line only, as written.
