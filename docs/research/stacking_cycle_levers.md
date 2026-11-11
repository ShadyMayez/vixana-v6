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
- **Width:** binary and regression get 1 column per subset; multiclass gets k columns per subset.
- **Feature and memory bound:**
  - The subset count is `min(50, floor(2000 / max(1, k_cols)))`, so at most 2,000 new columns. That is AutoGluon's
    `SpearmanFeatureSelector(max_features=2000)` bound.
  - The member is skipped when `n × new_cols × 4 bytes × 3` exceeds 1.5 GiB, which covers train, valid and test
    copies. The skip is noted.
- **Fires on:** every CV task with p ≥ 2.
- **Record:** the subset count, column count and seconds per fold, in notes.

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
| R | A2b | CV tasks with p ≥ 2 |
| L | S4 + S2 `"ag"` + S3 + S5 | CV tasks with ≥ 2 completed L1 |
| La | as L, with S2 `"all"` | as L |

S2, S3, S4 and S5 are tested together as one rebuilt level 2 (arm L). This is because S4 guards the others and S5
needs S2–S4. La is the only within-L2 fork, the S2 rule. A lever that fails inside L is not separately rescued.

## 5. Protocol and keep rule (fixed now, before any design cell)

1. **Data:** the `corpus_v1` design split (58 tasks), folds 0–1, 300 s budget, seeded splits
   (`vixana-corpus-v1/split/1`). Cells run serially under the final-evaluation gates: 9 GiB memory, 15 GB disk,
   GPU free, power state, spawner RSS, and two attempts.
2. **Pairing:** every arm is paired with an F cell from the same environment and the same registered code identity,
   interleaved in a seeded order (seed 20261111). No receipt from before the Fedora upgrade is reused.
3. **Keep rule, per arm, on its firing subset.** Task score is the mean over the two folds; gain is relative to F.
   An arm is **kept** only if all of these hold:
   - median gain > 0;
   - wins ≥ 2 × losses (ties: |gain| ≤ 1e-6, which is exact equality given the 0.0 noise floor);
   - no task worse than −1%;
   - the time rule: max wall ≤ 1.2 × budget, median ≤ 1.05 × budget, and a cell over 1.2× counts as a failure.

   A firing subset under 5 tasks is reported as **untested** and not kept. If both L and La pass, the one with the
   higher median gain is kept; on equality, L (the AutoGluon rule) is kept.
4. **Round 2, the combined check.** This is the second and last design round:
   - the kept arms combined, on the CPU line vs F;
   - the same set on the G line (G-final + kept levers) vs frozen G-final;
   - all 58 design tasks, folds 0–1.

   It passes if median gain > 0, wins > losses, and the time rule holds. If it fails, nothing is frozen and the
   owner decides. No lever is swapped in or out after round 1.
5. **Then:** freeze, register code identity, and run the confirmation read once per line under Amendment 2. Give the
   owner the odds estimate, then he decides on v2.

## 6. Cost estimate

- **Round 1:** 4 arms × 58 tasks × 2 folds = 464 cells, at about 4.5 min each with overhead ≈ 35 h.
  - Arm R's firing subset is nearly all tasks.
  - L and La skip only the tasks above 30k rows: 7 of 58.
- **Round 2:** 4 arms (2 per line) × 116 cells ≈ 35 h.
- **Confirmation:** about 38 h.
- **Sealed v2:** 1–1.5 days.
- **Total:** about 5–6 days. This is one day over plan rev 2. To cut round 1 to fold 0 only (≈ 17 h), the reviewer
  must agree before round 1.

## 7. Code identity

Filled in at registration, before the first design cell.
