# V6 / G6 technique scan, December 2026

Owner request, 2026-12-08: "download this paper [LightAutoML] and look for new technologies, and add it to the new
versions if it has a very smart technique, maybe in data handling or model handling … to have like a novelty and at the
same time ahead of accuracy of the others."

Status: proposal. Each item below joins the V6.1 / G6.1 lever bundle (`docs/research/vixana_v6_g6_version_plan.md`
§3) and, like every lever, is kept only if its keep test passes. Nothing here changes V6.0 (the policy study) or the
frozen V5.7.1 / G-final.

## Why this matters now: the v2_fair_v1 result

The reviewer's recompute (2026-12-08, `secondary-memory/06-results.md`) found that G-final@tb does **not** beat
Kumo-Tabular alone (14/11/3, +0.07%, Holm 1.0), and Kumo alone with every training row as context is ahead of G-final
(7/15/2, −1.22%, not significant). The foundation model explains the GPU accuracy; Vixana adds coverage (149 of 150 runs
scored, against 140 and 120 for Kumo alone) while Kumo alone runs in a median 5.5 s against G-final's 110 s.

So G6's budget is mostly spent on CPU learners that the ensemble barely uses. The two strongest ideas found below aim at
that gap: spend the budget **on the foundation model** (aggregation) and **on the data** (pattern features), under
the V6 policy's time and memory plan.

## Sources read

| Source | What it is | Licence of code / weights |
|---|---|---|
| LightAutoML (Vakhrushev et al., arXiv 2109.01528), saved at `paper/automl-papers/pdf/2021_lightautoml.pdf` | The LAMA system paper | Apache-2.0 |
| TabPrep (Tschalzev et al., arXiv 2606.02384, Jun 2026) | Feature generators for three structural patterns | Apache-2.0 (repo sidebar; generators live in AutoGluon's features module) |
| Test-Time Compute for Tabular FMs (Ning et al., arXiv 2610.12005, Oct 2026) | Adaptation, aggregation, context construction for FMs | Code Apache-2.0; tested FMs mostly non-commercial weights |
| Ensembling Tabular FMs: a diversity ceiling and a calibration trap (Tanna et al., arXiv 2605.18696, May 2026) | Six FMs, six ensemble strategies, 153 OpenML tasks | none linked |
| TabPack (Gorishniy et al., arXiv 2607.05380, ICML 2026) | Hyperparameter ensembles of MLPs in one run | Apache-2.0 (repo sidebar) |
| Tabra Blends (Jia and Wang, arXiv 2611.32859, Nov 2026) | Fixed 50/50 blend of Kumo and LimiX | Integration Apache-2.0; LimiX-2-1016 weights non-commercial |
| TabArena living leaderboard (arXiv 2506.16791 and snapshots) | Context: FMs lead single models; post-hoc ensembling of configurations is what lifts tuned models | — |

Numbers below are from the sources (abstract or full text, as noted in the reading report); none has been reproduced here.

## Proposed new levers

### Lever 8 (G6, new): budget-aware FM aggregation  — the main novelty candidate

**Idea.** Instead of one Kumo prediction per fold, run Kumo in several cheap *views* on the same shared folds and choose
their weights by Caruana greedy selection with replacement on the out-of-fold rows, minimising log loss
(classification) or RMSE/MAE (regression), exactly as Vixana already selects ensembles. Views vary: number of Kumo
estimators (1, 2, 4, 8, 16), feature scaling (quantile / robust / none), categorical handling, appending the original
features, polynomial features on/off, softmax temperature.

**Evidence.**
- Test-time compute paper: greedy selection over 96 preprocessing variants of TabPFN-3 reduced error by **2.44%**
  (95% CI −4.75 to −0.80) against the default; uniform averaging made it **worse** (+3.68%). Selection used up to 8-fold
  OOF predictions, not a holdout. With only 1/8 of the OOF labels it was worse than the default, so the gain needs
  full OOF, which Vixana has.
- Tabra Blends: Kumo averaged over 4 estimators is close to its best; more estimators add almost nothing.
- Our own result: Kumo alone runs in ~5.5 s per fold, so a 300 s budget fits 10–30 views where the paper's TabPFN-3
  needed 247 H100-hours.

**Why it is novel for Vixana.** The paper does aggregation with no budget and on an H100. Vixana would choose the
number and kind of views **from its cost and memory model** (the V6 policy), on a 4 GB consumer GPU, inside the user's
time budget, with the CPU learners as a fallback when the GPU lane fails. That is the claim the fair study could not
support: that the AutoML layer adds accuracy over the FM.

**Test.** Keep test against G6 with lever 8 off, on development tables, then in the bundle's study. Registered
outcome: accuracy at equal budget, and the H1 failure rate (memory).

### Lever 9 (V6 + G6, new): data-pattern features (TabPrep)  — the main accuracy candidate for the CPU line

**Idea.** Three feature generators, each fitted inside the training folds only:
1. **OAFE**, ordered arithmetic expansion: pairs (up to order 3) of numeric features combined by ÷, ×, −, + in a fixed
   order; at most 150 base features and 2,000 generated ones; target-free.
2. **CatPrep**: out-of-fold target encoding (5 folds, smoothing 10); categorical interactions up to order 3, each
   target-encoded out of fold (at most 100); relative group-by features (a numeric value's ratio to its category mean
   and its within-group percentile; at most 500).
3. **RSFC**: rounded numeric features (2 decimals) combined into keys from 50 random subsets, each target-encoded out of
   fold.

Features beyond 2,000 are cut by absolute Spearman correlation with the target.

**Evidence (TabArena Elo, the paper's Table 7).** LightGBM default 1174 → 1375; LightGBM tuned+ensembled 1417 → 1578;
RealTabPFN-2.5 tuned+ensembled 1596 → 1663; TabM tuned+ensembled 1425 → 1574; linear 937 → 1285. Win rates: LightGBM
85% of datasets, TabM 82%, RealTabPFN-2.5 66%. The "LightGBM beats AutoGluon" claim holds only on medium tables
(10k–100k rows); on the full board AutoGluon 1.4 (1624) stays ahead of PrepLightGBM (1578).

**Cost.** About 6× LightGBM train time (tuned+ensembled 413 → 2408 s per 1k rows in their table). In a 300 s budget it
must be a policy option: the planner turns it on only where the cost model says it fits, and per member, not globally.

**Why it fits.** Our CPU line ties AutoGluon best (16/9/5, +0.13%, not significant). This is the largest documented
single-component gain for GBDTs in the scan, and it also helps FMs, so it applies to both lines. Two of our tables
already show formula targets (46772, 46723), which OAFE targets directly; the paper must keep reporting results with
and without those tables.

**Risk.** Leakage if any encoder sees validation rows: the generators must be refitted inside every fold and every
level, with a test that fails if a fold's statistics touch held-out rows (like the existing preparation tests).

### Lever 7, extended (V6 + G6): two LightAutoML ideas

Lever 7 already has frequency encoding. Two more from the LAMA paper, both cheap:
- **Auto-typing by encoding quality.** For each integer or float column, compare the normalised Gini of the raw value
  with frequency encoding, out-of-fold target encoding and quantile-discretised target encoding; treat the column as
  categorical when an encoding wins (LAMA, §3.2 and Appendix B; ten expert rules). Catches numeric-coded categories.
- **Coordinate-descent blend weights with dropping** (LAMA §3.6.2), as an alternative to greedy selection; models with
  near-zero weight are removed, which also cuts prediction time.

Not taken from LAMA: its time-utilisation multi-start (our budget_fill_v1 tested the same idea and failed its keep rule)
and permutation-based forward selection (a prediction-cost tool, not an accuracy one; lever 6 covers wide tables).

### Lever 1, extended (V6 + G6): TabPack as a third MLP candidate

TabPack trains many MLPs with sampled hyperparameters in one run and selects members during training; at default
settings it matches tuned baselines. In the paper's table it beats TabM on 13 of 17 datasets and RealMLP on 10 of 17
(several within one standard deviation). Apache-2.0. CPU-only speed is **not** reported (the paper used a GPU and Apple
MPS), so its first check is CPU time at 2 threads, like TabM and RealMLP.

## Changes to existing levers

- **Lever 3 (several FMs in the GPU lane) is demoted.** The FM-ensembling study found six modern FMs nearly redundant
  (mean pairwise Q-statistic 0.961): the best ensemble gained +0.18% accuracy over the best single FM at 253× the
  compute, and stacking with a logistic meta-learner had the worst log-loss rank. It stays in scope but runs after
  levers 8–9, and only if D0 shows real diversity between Kumo and TabDPT-Turbo / Mitra-v2 on our tables.
- **Lever 2 (context selection)**: the test-time compute paper found context expansion and attention-guided retrieval
  gave no consistent gain. Context selection stays only as a **memory** tool (to make large tables fit), not as an
  accuracy claim. This matches our own failures: kumo_only ran out of memory on the large tables.

## Rejected

| Idea | Why |
|---|---|
| Kumo + LimiX blend (Tabra) | LimiX-2-1016 weights are non-commercial; the product needs commercial-clean weights |
| DiagScale fine-tuning of the FM | 6.6 H100-hours per run in the paper; no fit in a 300 s budget on a 4 GB card. Our own kumo_ft_v1 also failed |
| TabPFN-3 / TabFM aggregation as published | Non-commercial weights |
| Uniform averaging of FM views | Worse than the default in the paper (+3.68% error); greedy selection only |

## Order inside the V6.1 / G6.1 bundle (owner-approved 2026-12-08: "Yes, move them up")

1. Levers 4–5 (policy options), as planned.
2. **Lever 8** (FM aggregation) and **lever 9** (data-pattern features) first among the member levers, because they
   target the fair-study gap directly.
3. Lever 1 (TabM, RealMLP, TabPack), then lever 3 only if D0 shows FM diversity.
4. Levers 6–7 (with the LAMA additions).

The owner approved this order on 2026-12-08. It re-ranks the bundle set on 2026-12-06; policy first (V6.0) stays
fixed, and every lever still needs its keep test.

## Sources

- LightAutoML: https://arxiv.org/abs/2109.01528
- TabPrep: https://arxiv.org/abs/2606.02384, https://github.com/atschalz/tabprep
- Test-time compute for tabular FMs: https://arxiv.org/abs/2610.12005
- Ensembling tabular FMs: https://arxiv.org/abs/2605.18696
- TabPack: https://arxiv.org/abs/2607.05380, https://github.com/yandex-research/tabpack
- Tabra Blends: https://arxiv.org/abs/2611.32859
- TabArena: https://arxiv.org/abs/2506.16791
