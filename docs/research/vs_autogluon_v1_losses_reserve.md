# vs_autogluon_v1 final evaluation — reserve loss review

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. 2026-11-06 ~11:50, during XL. **Tag: contaminated source.** These are
final-evaluation tasks, so they are used only for S3 re-ranking of next-cycle levers, never for adoption
(next_cycle_plan_v2 §3).

**Inputs:**
- `vs_autogluon_v1_final_reserve_post.json` (190c41c9…).
- The registered paired-bootstrap noise check (`vs_ag_losses.noise`, 2000 draws, run by
  `/home/shady/vixana-engine-work/analysis/reserve_noise.py`), output in `reserve_noise.json`.
- Receipts and AutoGluon logs, read only.

## 1. Noise check on every lost pair

| Pair | Task | Loss | 95% interval | Verdict |
|---|---|---|---|---|
| G vs AG best | profb (470) | −1.89% | [−5.27, +1.60] | noise |
| G vs AG best | mozilla4 (1046) | −0.10% | [−0.21, −0.00] | real (tiny) |
| G vs AG extreme | hill-valley (1479) | −0.02% | [−0.69, +0.60] | noise |
| G vs AG extreme | waveform-5000 (60) | −0.53% | [−1.82, +0.86] | noise |
| G vs AG extreme | **mozilla4 (1046)** | **−1.15%** | [−1.43, −0.89] | **real** |
| CPU vs AG best | profb (470) | −2.58% | [−6.01, +0.69] | noise |
| CPU vs AG best | **scene (312)** | **−0.73%** | [−1.58, −0.07] | **real** |
| CPU vs AG best | mozilla4 (1046) | −0.15% | [−0.26, −0.04] | real (tiny) |
| CPU vs AG best | albert (45035) | −0.03% | [−0.15, +0.08] | noise |
| CPU vs AG best | higgs (23512) | −0.05% | [−0.12, +0.01] | noise |

cjs (23380) is the near-zero-reference flag. It shows +100% relative, but the absolute log-loss difference is
+0.0005 (G vs best) and +0.0001 (G vs extreme), so it carries no weight as a win.

## 2. Case studies (real losses)

### mozilla4 (1046): 15k rows, 5 numeric features, binary, AUC

- **Result:** G-final 0.980-0.986, V5.7.1 0.980-0.986, AG best 0.984-0.986, **AG extreme 0.993-0.996**.
- **AG extreme's ensemble:** `PrepLightGBM_BAG_L1` alone, at weight 1.0 in all 3 folds. That is LightGBM with
  generated features: GroupBy, arithmetic (up to 2,000 new features), categorical interactions and OOF target
  encoding.
- **AG best (no Prep)** ties Vixana. So the whole gap comes from the generated features.
- **Vixana:** a mix of linear L2, ExtraTrees and LightGBM, finishing in about 115-150 s of 300 s.
- **Cause:** no generated arithmetic or interaction features on a low-dimensional numeric table. This is the same
  pattern as Stage L's nafld1 and open_payments losses (T9).
- **Lever:** this is direct evidence for **A2 (clean Prep feature members)**. It is the third task where AutoGluon's
  Prep generators decide the outcome. It ranks A2 higher, but A2 is still decided only by its own pre-registered
  screen and system check.

### scene (312): 2,407 rows, 299 features, binary, AUC, CPU line

- **Result:**
  - Fold 0: V5.7.1 0.9993 vs AG best 0.9992 (tie).
  - Folds 1-2: 0.9758 / 0.9656 vs 0.9840 / 0.9792.
- **CV scores:** the top 7 candidates are within about 0.002 of each other (0.988-0.991), from one CV repetition
  (`cv_repeats` 1).
- **Vixana's selection:**
  - The ensemble's CV score was 0.9925-0.9938, but its test AUC was 0.966-0.976.
  - In folds 1-2 it weighted HGB, XGBoost and CatBoost variants. `lightgbm#xt` was a completed candidate with a
    near-top CV score, but got no weight.
  - In fold 0 it took `lightgbm#xt` at 0.44 and tied AG.
- **AG best:** `LightGBMXT_BAG_L1` dominates at 0.67-0.92 weight in every fold, bagged over 8 folds.
- **Cause:** selection overfit among near-equal candidates. The CV gap between models is far below the CV-vs-test
  gap, on a small, wide table with one repetition.
- **Levers:** evidence for **P1 (repeated bagging to the budget)**, which lowers variance in the OOF predictions
  that selection uses, and **P4 (cross-fitted selector)**. P4's registered scope is below 1,000 rows; scene, at 2.4k
  rows, is in the 1k-5k bucket that P4 reports separately.
- **Budget:** V5.7.1 used 178-224 s.

### Noise-only losses

profb has a wide interval (±3-5%), and its interval covers 0 for both arms. No case study, per the method.

## 3. S3 re-ranking signal (input only; adoption unchanged)

| Lever | Evidence here |
|---|---|
| A2 Prep feature members | mozilla4 vs extreme: the largest real loss of the reserve |
| P1 repeated bagging | scene: selection variance |
| P4 cross-fitted selector | scene (1k-5k bucket) |

No change to the frozen code; the final evaluation continues unchanged.

## 4. Reviewer cautions (accepted 11-06)

1. **A2 adoption evidence comes only from gen_v3 halves A/B under next_cycle_plan_v2's rules.** The contaminated
   cases (mozilla4, nafld1, open_payments) only move A2 up the order.
   - Correction of a premise: **no A2 spec exists yet.** Only the plan v2 row (§2, order 7) was written before these
     case studies. Any A2 spec written from now on is written after them.
   - So it must take its generator settings only from plan v2's row and the published TabPrep description, and it
     states that it was written after the reserve review.
   - Its settings are frozen at registration and never tuned to mozilla4.
2. **scene is in P4's 1k-5k bucket, which is reported apart and never adopted from.** P4's 1,000-row cut stays as
   registered. A different cut would need its own bucket test, registered before any gen_v3 data is drawn.
3. **A2 spec requirement (reviewer, 11-06).** The spec gives a source for every generator setting:
   - the plan v2 row;
   - a section or table of the TabPrep paper;
   - or AutoGluon 1.6.3's published PrepLightGBM config, as the documented reference.

   It also says in so many words that no setting came from looking at the mozilla4, nafld1 or open_payments runs.
