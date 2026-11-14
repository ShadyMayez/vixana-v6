# Core V5.1 ablation log

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED · suite `dev_v1` (14 datasets × 5 folds, 120 s, 2 CPUs, 4 GiB) ·
rules in `core_foundation_preregistration.md` (Amendments 1–3) · comparisons with
`python3 -m tools.research.compare_dev <reference> <candidate>`. "Affected" = datasets where the toggle
changes predictions in at least one fold.

## Stage 1

| Candidate | vs | Better / affected | Median rel. (affected) | Over budget | Wall | Decision |
|---|---|---|---|---|---|---|
| `@ref` (V5 settings) | `vixana_core_v5` | — | 0 (identical except ≤ 0.5% where caps trigger) | 0 | ≈ | reproducibility check |
| E1 `@e1` fair share | `@ref` | 5/7 | +0.6% | **2** (dev_41150) | +2% | **rejected** |
| E1' `@e1p` fair share + capped growth | `@ref` | 6/10 | +0.001% | 0 | +6% | **retained → R1** |

E1' details (`v5_1_stage1_e1p.json`): dev_44964 MAE 6.449 → 4.960 (5/5 folds, NB CI [+1.28, +1.70]);
dev_182 log loss 0.2074 → 0.2040; dev_188 0.7264 → 0.7231; dev_44979 MAE 257.9 → 258.5 (−0.24%,
CI excludes 0, below the 1% limit); dev_1497 0.00854 → 0.00888 (−4%, CI includes 0). Classification
datasets where V5 already ran all learners are unchanged. E1' is a post-hoc correction (Amendment 3),
so its dev gain is adaptively selected.

## Stage 2 (each toggle on R1 = `@e1p`)

445/445 cells PASS, 0 failed, 0 over 132 s (max wall 125.6 s). JSON: `v5_1_stage2_e*.json`.

| Candidate | Better / affected | Median rel. | Loss > 1% beyond NB CI | Wall | Decision |
|---|---|---|---|---|---|
| E2 no LightGBM | 4/12 | −0.05% | dev_44979 −1.48% | −2% | **rejected** |
| E3 fold averaging instead of refit | 4/14 | −0.17% | dev_44957 −11.1%, dev_44959 −10.4%, dev_182 −3.9%, dev_44964 −2.2%, dev_44979 −1.1% | −19% | **rejected** |
| E4 no temperature scaling | 7/10 | +0.01% | dev_182 −1.32% | 0% | **rejected** |
| E5 2 extra refit seeds | 13/14 | +0.07% | none | +12% | passes |
| E5b second CV repetition | 8/14 | +0.01% | none | +25% | passes |
| E6 hyperparameter alternatives | 8/14 | +0.01% | none | +20% | passes |
| E7 log target (5 regression) | 3/5 | +0.03% | none | −1% | passes |

- E5 vs E5b directly (pre-registered requirement): E5 better on 10/14, median +0.13%, wall −10%.
- E3: refit on all rows is clearly better than averaging fold models, especially for regression.
- E4: calibration matters on dev_182 (log loss); removing it is not justified.
- E2: dropping LightGBM helps dev_1497 (+14%) but costs dev_44979 1.5%, so the portfolio stays.
- E6: large gains on dev_44957 (+7.9%) and dev_44959 (+4.9%), small losses elsewhere; median ≈ 0.
- E7 transforms only dev_44979 (+1.39%) and dev_46931 (+0.63%); the other three regression datasets
  differ by ≤ 0.1% from timing noise of the wall caps (a measure of run-to-run noise).

## Stage 3 (Amendment 4)

210/210 cells PASS, 0 over 132 s (max 123.8 s). All stage-2 and stage-3 receipts (and `@e1p`) were
produced by the same `research_core_v5_1.py` (sha256 286fb9b58d35…), so every comparison is
within one source version. JSON: `v5_1_stage3_*.json`.

| Comparison | Better / affected | Median rel. | Loss > 1% beyond NB CI | Wall | Group Wilcoxon p (cls / reg) | Decision |
|---|---|---|---|---|---|---|
| R2 (`@r2` = R1 + E5 + E7) vs R1 | 12/14 | +0.20% | none | +12% | 0.027 / 0.062 | **combination retained** |
| `@r2e5b` (R2 + E5b) vs R2 | 12/14 | +0.055% | none | +20% | 0.43 / 0.062 | passes, larger median → **added** |
| `@r2e6` (R2 + E6) vs R2 | 8/14 | +0.006% | none | +18% | 0.65 / 0.31 | passes, smaller median → not added |

Per Amendment 4, when both re-tests pass the one with the larger median gain is added, so the final
configuration is **R2 + E5b = `vixana_core_v5_1@r2e5b`**. E6 is not re-tested again; its effect is
concentrated in two regression datasets (dev_44957 +9.5%, dev_44959 +3.5%) and is recorded as the
first candidate for an untouched confirmation suite.

## Final V5.1 against V5 (`v5_vs_v5_1.json`, strict rule)

Better on 12/14 datasets: classification 7/9 (median +0.08%, Wilcoxon p = 0.074), regression 5/5
(median +1.0%, p = 0.062). Only NB interval excluding zero: dev_44964 MAE 6.49 → 4.96. Losses:
dev_23 −0.26% and dev_41150 −0.02% (both CIs include 0). 0 failed, 0 over budget; mean wall rises
because the leftover budget is now spent (e.g. dev_46931 41 → 105 s), maximum 123.8 s.
No result is statistically significant at p < 0.05 at the group level.

# ARCHITECTURE_ENHANCEMENT_COMPLETE

Retained (in order): E1' fair-share schedule with capped chunked growth; E5 two extra refit seeds;
E7 log target for positive skewed regression targets; E5b a second CV repetition for selection and
ensemble weights. Rejected: E1 (over budget), E2 (portfolio reduction), E3 (fold averaging), E4
(no calibration). Not added: E6 (passes alone, smaller gain than E5b on top of R2).

Limitations: dev_v1 informed V2–V5 and all V5.1 choices; E1' was post-hoc; selection among passing
candidates used the same suite. Gains are optimistic and need an untouched confirmation suite.
