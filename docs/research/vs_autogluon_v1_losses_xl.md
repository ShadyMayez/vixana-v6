# vs_autogluon_v1 final evaluation: XL review, item 1 (Vixana memory failures)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. 2026-11-07, after the run ended. **Tag: contaminated source.** It is used to
rank next work only, never to adopt a change.

## Case study: Vixana's own XL memory failures

| Task | Rows × features | Metric | G-final | V5.7.1 |
|---|---|---|---|---|
| 46684 HolisticBias | 472,991 × 14, 4 classes | log_loss | **FAILED** on both attempts (wall 1,258 / 1,200 s). No child peak recorded. Swap 827k / 279k pages | PASS, but invalid. Peak 8.4-8.7 GB, swap 176k / 113k pages. **Wall 2,134 / 1,998 s against the 1,800 s budget** |
| 46697 opensubtitles_inferred | 442,101 × 4 | mae | **FAILED** on both attempts (wall 650 / 649 s). Swap 395k / 277k pages | PASS, but invalid. Peak 10.6 GB, swap 83k / 71k pages. Wall 958 s |
| 1483 ldpa | 164,860 × 7, 11 classes | log_loss | PASS, but invalid. Peak 3.8-4.0 GB, swap 104k / 67k pages. Kumo hit GPU OOM and halved its context to 4,000 | valid |

**Observations, from the receipts only:**
- **Every G-final failure leaves the same trace.** It ends with leaked loky semaphores and has no peak-RSS record.
  That fits the child (or its GPU-lane worker) being killed under the registered 12 GiB memory cap after heavy
  swapping. The kill reason is not in the receipt, so this is **inferred, not established**.
- **The CPU line survives, but not within the rules.** It finishes with peaks of 8-11 GB, swaps past the validity
  limit, and on 46684 runs past the 1,800 s budget, by up to 19%.
- **Vixana never reads available memory.** Neither line projects peak memory against MemAvailable. At 440-470k
  rows, the 80/20 holdout and full-data refit hold several copies of the frame plus the member predictions. The G line
  also runs the GPU-lane worker process at the same time.

**Product consequence.** A user on a 16 GB laptop running G-final on a ~450k-row table would see a crash after 10-20
minutes. This is a real defect, independent of the benchmark.

## Fix candidate, registered as an engineering fix (not one of the compressed cycle's 7 levers)

**Memory-aware guard.** Before each phase (prep, CV, refit, lane start), project peak RSS from rows, features,
member family and fold count. Calibrate the projection on existing receipts' `child_peak_rss_bytes`. If projection >
0.8 × MemAvailable, step down in a fixed order:
1. Subsample the training rows for CV (stratified), keeping the full-data refit only if it fits.
2. Drop the heaviest members (projected).
3. Shrink the GPU lane context, or skip the lane.

Each step is recorded in the receipt notes.

**Requirements:**
- **Identity when memory suffices.** If no step-down fires, predictions are bit-identical to the frozen presets
  (P3 parity).
- **Registered test before any accuracy claim.** It needs fresh large tables, a 16 GiB-class limit and the time
  rule. Until then it ships to stop crashes, with no accuracy claim.
- **Time overrun.** CPU-line wall time up to 1.19 × budget on 46684 is reported with it. The compressed cycle's time
  rule (≤ 1.2 × max) applies to the next versions.

## Item 2: noise check on the XL lost pairs

**n is tiny.** Each XL task has 1 fold, so every loss below is a single test split. Method: `vs_ag_losses.noise`,
2000 draws (`part_noise.py`, output in `vs_autogluon_v1_final_xl_noise.json`).

| Pair | Task | Loss | 95% interval | Verdict |
|---|---|---|---|---|
| G-final vs AG best | 43429 CERN-Electron-Collision (100k × 17, mae) | −11.0% | [−15.1, −7.0] | real |
| V5.7.1 vs AG best | 43429 | **−191.4%** | [−202.5, −180.5] | real |

There are no other XL lost pairs among the decidable tasks.

### Case study: 43429 (contaminated source; for re-ranking only)

| System | MAE | Wall time | Ensemble |
|---|---|---|---|
| AG best | 0.366-0.368 | ~2,000 s | stacked L2: LightGBM_BAG_L2 0.8, LightGBMXT_BAG_L2 0.2 |
| G-final | 0.408 | **314 s of 1,800** | Kumo-Small at weight 0.96; the CPU members are nearly unused |
| V5.7.1 | 1.072 | **532 s of 1,800** | GBMs only (CatBoost and LightGBM variants) |

Both Vixana lines log "log_target applied". The frozen V5.2-lineage option fits the GBMs on log(y) for MAE
regression, and on this table the GBM ensemble is about 3× worse than AutoGluon's. G-final is rescued only by Kumo.
Above 30k rows both lines also select on one 80/20 holdout (the known handicap).

**Causes, as hypotheses, not established:**
- (a) A fixed log-target transform for MAE that does not suit this target. It was not chosen per dataset by OOF.
- (b) Budget under-use at 1,800 s: Vixana used 17-30% of the budget.
- (c) Holdout selection above 30k rows.

**Levers (re-ranking only):**
- **P1 (budget filling):** strong evidence, from both lines using under 30% of the budget.
- **Research-only arm "regression target transform chosen by OOF":** in next_cycle_plan_v2 §2 this was "weak
  evidence". This case moves it up. It is not in the compressed cycle's 7 levers, so it needs its own registration.
- **A3 (full CV above 30k):** remains closed for the compressed cycle.

## Note for future runs (reviewer)

Record each cell scope's cgroup `memory.events` (oom and oom_kill counters) and `memory.peak` at scope stop, so a
kill is established rather than inferred.

## Item 3: defect check on 43429 (reviewer's 4 points, receipts and code only, no runs)

1. **Target range.** The transform is applied only when `y.min() > 0` and `skew(y) > 1.0` (`research_core_v5_7.py`
   529-533). The note "log_target applied" therefore proves y > 0 and skew > 1 on the training rows. There is no
   shift and no clipping.
2. **Build and inverse.**
   - It uses `np.log` / `np.exp`, a matched pair, not log1p.
   - `inv` is applied exactly once, to each member's raw prediction (OOF at 627, screen at 675, test at 628 / 809 /
     826), before any averaging or blending. The ensemble blends original-scale predictions.
   - The stack input path (736) maps them back with `fwd = np.log` for level-2 inputs only.
   - There is no double inverse.
3. **Scoring scale.**
   - The OOF and holdout scores are `metric(y[va], inv(...))`, on the original scale, so Caruana and selection score
     on the same scale as the final MAE.
   - Receipt: the Vixana GBM holdout MAEs are 1.54-2.20, and the CPU ensemble selection score is 1.26. These are
     consistent with the test MAE of 1.072. No internal-vs-test mismatch.
4. **Amendment 5.**
   - The sidecar records 75 train and 10 test rows dropped, at the split, before the bundle is built.
   - The bundle has 89,925 train and 9,990 test rows, and the 9,990 predictions contain no NaN.
   - A NaN target would have made `y.min() > 0` false, so the transform could not have fired on NaN.

**Result: no defect found** in the transform path.

**Where the gap comes from** (AutoGluon best's log, validation MAE):

| Model | Validation MAE |
|---|---|
| LightGBMXT_BAG_L1 | 1.057 |
| LightGBM_BAG_L1 | 1.013 |
| CatBoost (line 90) | 0.835 |
| WeightedEnsemble_L2 | 0.709 |
| **LightGBM_BAG_L2** | **0.525** |
| WeightedEnsemble_L3 | 0.521 |

- **Level-1 GBMs:** AutoGluon's are 1.0-1.06 bagged over 8 folds; Vixana's are 1.5-2.2 on one 80/20 holdout with
  log(y). That is a 1.5-1.9× gap. Plausible contributors are the log-target, holdout fitting and budget use. None is
  established.
- **Most of AutoGluon's lead comes from multi-layer stacking:** 1.01 → 0.52 MAE. The target is a physics quantity,
  invariant mass, a nonlinear function of the energies and momenta, so it rewards stacked composition.
- **Vixana has no stack level above 30k training rows.** This is the known handicap.

This stays a hypothesis set for the "target transform chosen by OOF" registration and for large-table stacking.

**Reviewer addition (accepted).** The member-level gap (1.5-2.2 vs AutoGluon's bagged L1 at 1.01-1.06) comes before
any stacking. A squared-error objective fitted on log(y) and inverted with exp predicts the conditional geometric
mean, not the median that MAE rewards: an objective-to-metric mismatch, even though the transform is implemented
correctly.

**Later test, on dev tables only.** Member OOF MAE with and without the log transform, plus an L1/quantile objective
in log space, on positive, skewed regression tables.

**Final hypothesis set** (none adopted from 43429):
- (a) a target transform chosen by OOF, with an objective consistent with the metric;
- (b) stacking above 30k rows;
- (c) A2 arithmetic interactions. The invariant-mass target is a contaminated pointer only.
