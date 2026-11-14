# Compressed cycle: lever build spec, G-next and CPU-next (registered before any cycle cell)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. 2026-11-10. Required by compressed_cycle_plan §1, §5.5 and Amendments 1-3.
This was written **after** the reserve and its loss review were seen (plan §5.7c). Every setting below is fixed now.
None is tuned on a reserve result.

## 1. Where the levers live

- **New code:**
  - `backend/vixana_engine/levers.py` holds P3a, P4 and A2;
  - `lanes/gpu.py` holds P2 and the A1 fallback;
  - `models/neural.py` holds the network fix;
  - `compat.py` holds `run_next_gpu` and `run_next_cpu`;
  - `presets.py` holds `next_gpu` and `next_cpu`.
- **Config fields:** each lever is a field in `config.py` that defaults to off.
- **Frozen arms:** `best_gpu` and `best_cpu` set none of these fields, so they run the same code paths as before.
  This is checked by the P3 parity tests (§6).
- **Opt-in preset:** `best_next` is the pair `next_gpu` / `next_cpu`. Each is built from its frozen preset plus
  `presets.NEXT_LEVERS`, so every option not listed below keeps its frozen value (engine_P1_contract §11).

## 2. Levers: what each does, its settings and their sources

| # | Lever | Line | Behaviour | Settings and source |
|---|---|---|---|---|
| 1 | **P1** budget filling | both | Runs after the frozen repeat step. It adds repeated-CV bagging rounds (new fold seeds) for every completed level-1 member, best first, while a full pass is projected to finish before `fill_end` × the core budget. Each round averages the member's out-of-fold and test predictions, as the frozen repeat step does. Refits and extra seeds then end by 1.0 × the core budget, not by the 1.2 × soft deadline. | `fill_end` 0.85 and pass projection 1.2 × slowest fold × folds: a priori, chosen to meet the time rule (median ≤ 1.05 × budget). Up to 20 repeats: plan v2 order 1 ("repeats until the deadline"). |
| 2 | **P3a** fold-level early stopping | both | After ≥ 2 folds, stops a level-1 candidate whose partial out-of-fold score trails the best completed candidate, on the same rows, by more than 10% relative. Applies only to tables with ≥ 10,000 training rows. | Plan v2 order 2 ("large tables"; "forgiving"). The tolerance of 0.10 and the 10k floor were set after a **synthetic** smoke (§5). At 0.05 with no floor, the rule removed 8 of 9 candidates on a 1,500-row synthetic table. No reserve data was involved. |
| 3 | **P2** GPU second worker | G | Above 10,000 training rows, GPU XGBoost and GPU CatBoost join the lane after Kumo, on the core's own folds. Each fold model stops early on an inner 10% of its training rows, so the scored rows are never used for stopping. The test prediction is the mean of the fold models. The lane share rises from 0.6 to 0.7. | Plan v2 order 3 ("GPU XGBoost and CatBoost folds above 10k rows"). GBM settings: lr 0.05, depth 6, 3,000 rounds, patience 50, the engine's CPU XGBoost defaults. Lane share 0.7: a priori. **Not built:** the bagged TabM-style network on the GPU (§4). |
| 4 | **A1** Kumo-Medium | G | Up to 5,000 training rows, the lane runs `kumo:medium`, and falls back to `kumo:small` in the lane if Medium fails. This applies only when the frozen guard's Small time projection, **doubled**, fits within 0.9 × lane seconds. Otherwise the lane runs Small, as the frozen arm does. | Plan v2 order 4: the GTX 1650 smoke showed Medium fits 10k rows (58 s, 2.5 GB). The ×2 time factor and the 5k floor are a priori: there is no Medium timing model beyond that one smoke. |
| 5 | **P4** cross-fitted selector | both | Below 1,000 training rows, the ensemble selector is chosen by cross-fitting on the out-of-fold rows. The choices are Caruana (frozen), the best single member, or equal weights on the top 3. Each is fitted on one seeded half and scored on the other, both ways. The winner is then fitted on all out-of-fold rows, and ties go to Caruana. | Plan v2 order 5 ("below 1,000 rows", T6 selection overfit). The 3 choices are a priori. |
| 6 | **Queued** network fix and lane TabICLv2 | both / G | (a) The batch size is scaled from the row count, at the root (`_TorchMLP(scaled_batch)`): about 16 steps per epoch, 16 to 256 rows per batch. (b) Below 5,000 training rows, the cross-validated network is the TabM-style one with 8 members. (c) G only: below 1,000 training rows, TabICLv2 joins the lane. | V5.7.2's rule (mlp_batch_dev, FIX_GENERALITY_AUDIT row "nn_fix"), reimplemented in the model rather than as a subclass scope. `small_tabicl_rows` 1000: plan v2 order 6. |
| 7 | **A2** Prep members | both | From 1,000 training rows, a LightGBM member is trained on the frame plus prep features. The features are fitted on each fold's training rows only, so the member stays leak-free in CV, and ensemble selection can weight it to zero. The features are listed in §3. | §3. |

## 3. A2 generator settings and sources (reviewer requirement, losses_reserve §4)

**No setting came from looking at the mozilla4, nafld1 or open_payments runs.** The settings come from plan v2's
order-7 row, and from AutoGluon 1.6.3's published PrepLightGBM generators. Those generators were read from the
installed package (`autogluon/features/generators/`) and its CPU zero-shot portfolio, `GBM_PREP` `_r13`
(Arithmetic + CategoricalInteraction + OOFTargetEncoding).

| Setting | Value | Source |
|---|---|---|
| Arithmetic ops | + − × ÷ | AG `ArithmeticFeatureGenerator.interaction_types` ["/", "*", "-", "+"] |
| Arithmetic base selection | rank (Spearman-type) relevance to the target on the fold's training rows | AG `selection_method` option "spearman" (AG default is "random") |
| Arithmetic order and size | pairs (order 2) of the top 6 numerics: 15 pairs × 4 ops = 60 features | **Budget reduction, a priori.** AG uses order 3, 150 base features and 2,000 new ones; at 300 s on 2 CPUs this is cut to order 2 and 6 bases. |
| Target encoding | out-of-fold, 5 inner folds, m-estimate smoothing 10 | AG `OOFTargetEncodingFeatureGenerator` (`n_splits` 5, `alpha` 10) |
| Categorical crosses | pairwise crosses of the top 3 categoricals, target-encoded | AG `CategoricalInteractionFeatureGenerator` (max_order 3, reduced to 2), then OOF target encoding as in the `_r13` pipeline |
| Group-relative | value ÷ group mean, for the top 3 numerics within each of the top 3 categoricals | AG `GroupByFeatureGenerator` (`relative_to_aggs` "mean", `relative_ops` "ratio") |
| Row floor | 1,000 training rows | a priori: the 5 inner target-encoding folds need ≥ 200 rows each |
| Learner | LightGBM with the engine's default parameters | plan v2 order 7 ("extra members that GES can weight to zero"). AG's tuned `_r13` hyperparameters are **not** copied. |

## 4. Deviations from plan v2, stated before the run

1. **P1 time model:** P1 uses the run's own measured fold time × 1.2, not a per-family fit-time model fitted on
   serial receipts. The plan's model needs receipts the compressed cycle does not gather.
2. **P1 keep-rule:** every repeat is kept, with the frozen repeat averaging. v1's cross-fitted keep-rule is not
   implemented.
3. **P2:** the bagged TabM-style network on the GPU is not built. P2 is GPU XGBoost and CatBoost only.
4. **P3a scope:** limited to ≥ 10k training rows, after the synthetic smoke (§5).
5. **Product path:** the next presets run through `run_bundle`. `VixanaPredictor` save/load replay does not yet
   cover the new members (the lane GBMs, the prep member, the fallback member string) or the fill passes. Shipping
   `best_next` as a product preset needs that replay first (Amendment 1.6). The cycle cells do not use it.

## 5. Synthetic smoke (engineering only: no reserve, no dev scores used)

The smoke used `tests/vixana_engine/test_parity._table` with synthetic tables at budgets of 60 and 120 s, run with
the scratchpad script `smoke_next.py`. Both presets completed on binary, multiclass and regression tables of
300-18,000 rows. Every lever fired at least once:
- fill passes 5-46;
- the xfit selector picked best or caruana;
- `gpu~kumo_medium` (12 s, 29 s);
- `gpu~tabicl`;
- `gpu~xgb_gpu` and `gpu~cat_gpu` above 10k rows (1-2 s and 18-23 s);
- `lightgbm~prep`, weighted 0.12 on one table;
- the `tabm` route tag.

**One design change came from the smoke, before any registration:** P3a was narrowed, as described in §2 row 2.

## 6. Frozen parity after the build

The light-profile P3 parity and API tests were re-run on the built code: `test_parity.py` and `test_api.py`, with
CUDA hidden. The log is `artifacts/research_runs/engine_parity/light_levers_*.log`.

Result: see §9.

## 7. Coverage before the run (Amendment 1.5): reserve tasks each lever fires on, from shape

Training rows are 0.9 × n (10-fold splits).

| Task | Train rows | Cols | P1 | P3a ≥10k | P2 (G) >10k | A1 (G) | P4 <1k | Lane TabICL <1k | TabM <5k | A2 ≥1k |
|---|---|---|---|---|---|---|---|---|---|---|
| 470 profb | 605 | 9 | ✓ | | | ✓ | ✓ | ✓ | ✓ | |
| 1479 hill-valley | 1,091 | 100 | ✓ | | | ✓ | | | ✓ | ✓ |
| 312 scene | 2,166 | 299 | ✓ | | | ✗ (×2 projection 216 s > 189 s) | | | ✓ | ✓ |
| 23380 cjs | 2,516 | 34 | ✓ | | | ✓ | | | ✓ | ✓ |
| 45039 compas | 4,469 | 11 | ✓ | | | ✓ | | | ✓ | ✓ |
| 60 waveform | 4,500 | 40 | ✓ | | | ✓ | | | ✓ | ✓ |
| 24 mushroom | 7,312 | 22 | ✓ | | | | | | | ✓ |
| 44145 sulfur | 9,073 | 6 | ✓ | | | | | | | ✓ |
| 44125 MagicTelescope | 12,038 | 10 | ✓ | ✓ | ✓ | | | | | ✓ |
| 1046 mozilla4 | 13,990 | 5 | ✓ | ✓ | ✓ | | | | | ✓ |
| 45043 seattlecrime6 | 46,828 | 4 | ✓ | ✓ | ✓ | | | | | ✓ |
| 45035 albert | 52,427 | 31 | ✓ | ✓ | ✓ | | | | | ✓ |
| 23512 higgs | 88,245 | 28 | ✓ | ✓ | ✓ | | | | | ✓ |
| 45038 road-safety | 100,586 | 32 | ✓ | ✓ | ✓ | | | | | ✓ |
| **Fires on** | | | 14* | 6 | 6 | 5 | **1** | **1** | 6 | 13 |

\* P1 fires only where time is left before 0.85 × budget. The run notes report the actual count.

**Untested by this cycle (fires on ≤ 2 of 14):**
- **P4** fires only on 470.
- **Lane TabICLv2** fires only on 470.

Any gain cannot be credited to them, and the paper may not credit any single lever (plan §4).

**Run-time firing** is reported from the receipts after the run:
- fill notes;
- `EarlyStopped` failures;
- `gpu~xgb_gpu` and `gpu~cat_gpu`, `gpu~kumo_medium`;
- the `xfit selector` note;
- the `lightgbm~prep` candidate status.

A lever can be enabled and still not fire, for example when its time projection fails.

## 8. Harness changes for the cycle (additive; the final evaluation is over)

- **`final_eval.py`:**
  - `GPU_SYSTEMS` adds `vixana_next_g`;
  - `prepare` reads `spec["options_file"]` when given. Otherwise it reads `final_eval_options.json`, unchanged.
- **`run_fold.py`:**
  - `INTERPRETERS` maps `vixana_next_g` to the gpu venv;
  - `COMPARATOR_NAMES` maps both new systems to `VIXANA_CORE_V5_7`, the frozen arms' slot seeds, so each pair
    shares seeds.
- **`systems.py`:** `SYSTEMS` adds `vixana_next_g` and `vixana_next_cpu`, which call `run_bundle("next_gpu" |
  "next_cpu", bundle)`.
- **`compressed_cycle.py`:** the `options`, `plan`, `cycle` and `decide` commands. `decide` applies the owner's
  rule:
  - per line, +1% median and ≥ 10/14 won;
  - final_eval's failure rule;
  - an over-1.2 × budget cell counts as a failure, with the time rule reported;
  - the noise floor, frozen run 1 vs run 2.
- **`compressed_cycle_options.json`:** the frozen blocks are copied verbatim from `final_eval_options.json`, and
  the next blocks are the engine presets.

## 9. Parity result

The run took 2026-11-10 10:28-10:52, 23 min 51 s, with Python 3.14.10, CUDA hidden and taskset 2-3. The log is
`light_levers_1110-1028.log`.

**72 passed, 5 skipped, 5 XFAIL, 0 failed.**
- Under the amended tests (engine_P1_contract §12-13), an XFAIL is possible only when the frozen reference arm
  differs from itself across up to 4 runs at threads=2. It is never a pass and never an engine defect.
- The 5 skips are the full-profile-only cases.
- So, within this light profile, the lever build leaves the frozen presets bit-identical to the frozen arms wherever
  the frozen arm is repeatable.
- **GPU lane re-run** (`test_gpu_lane_exercised_and_equal`, full profile, 300 s, threads=1, gpu venv; log
  `gpu_lane_levers_*.log`): **3 passed**. The rewritten member loop leaves the frozen lane bit-identical, with a
  completed gpu~ member asserted on all 3 tables.
- **Full profile re-run** (reviewer condition 1; 2026-11-10 11:04-11:13; log `full_parity_levers_1110-1104.log`;
  CUDA hidden): **21 passed, 1 XFAIL, 0 failed.**
  - The XFAIL is `multiclass-600-best_gpu` at threads=2. The frozen arm differs from itself by up to 6.47e-14, so it
    is not repeatable, and the engine differs from it by 4.05e-13.
  - The engine's difference is larger than the frozen self-difference seen in those runs. Under the registered rule
    (§12-13) this is XFAIL, never a pass. It is noted here explicitly.
  - The same case at threads=1 passed bit-identical.
- **The cycle's frozen arms do not run the engine.** `vixana_g1_2@final` and `vixana_core_v5_7_1` run
  `tools/research/systems.py` → `backend/automl/v6` research cores and `research_gpu_lane`. `git diff 9712ab2
  7d300cd -- backend/automl` is empty. The parity tests tie the engine to those arms. They are not a precondition
  for the frozen arms' own code, which is unchanged.

**Harness smoke** (dev table Stage S 40705, fold 0, 300 s, `fe.run_cells`, label `cycle_harness_smoke`, scores
unused): `vixana_next_g` and `vixana_next_cpu` both passed and were valid, at 258 s wall each.
- The routes were `next(tabm,kumo_medium,tabicl)` and `next(tabm)`.
- Fill ran to 255 s of 300 s.
- The slot seed equals the frozen arms' (4102845572).

## 10. Code identity and freeze (reviewer condition 2)

- `compressed_cycle.py register-code` writes `docs/research/compressed_cycle_code.json` once, with HEAD and the git
  tree ids of `backend/` and `tools/`.
- `cycle` runs the 168 cells one at a time through `fe.run_cells`, which is unchanged. Before each cell it refuses to
  start if `backend/` or `tools/` has uncommitted or untracked changes, or if either tree differs from the
  registered one. It writes the identity it checked to `artifacts/research_runs/compressed_cycle/code_identity/`.
- **The levers are frozen from the registration.** If a reserve result leads to any change in a lever setting, that
  is a new version and needs its own fresh benchmark. The sealed 30-task set is read once, with the code as
  registered.

## 11. Decision report (reviewer condition 3)

`decide` reports, per line:
- the owner's rule against the frozen arm of the same window;
- the noise floor beside it: the median |run 2 vs run 1| of that frozen arm, per task;
- the verdict "not distinguishable from noise" when the median gain is not above that floor, even if +1% / 10 of 14
  passes.

It also reports:
- the time rule per arm, new and frozen, with the over-1.2 × failure rule applied to **both** arms;
- a descriptive split of the gain by lever coverage group: P3a/P2 tasks, A1 tasks and the rest. No lever is
  credited.
