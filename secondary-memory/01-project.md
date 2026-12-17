# Project

**Vixana** is a local-first AutoML system for tabular classification and regression (laptop, 2 CPU threads, optional
4 GB GPU). Licence PolyForm Noncommercial; its third-party parts are commercially licensed.

## Engines (frozen 2026-11-05)
- **V5.7.1** — CPU engine: bagged GBDTs, linear, kNN, MLP, 12-config portfolio, 2-level stacking, Caruana selection,
  calibration; classification also blends TabICLv2 (a CPU foundation model) on a 20% holdout.
- **G-final** — V5.7.1 plus a GPU lane running Kumo-Tabular (small; NVIDIA, synthetic-pretrained, OpenMDW-1.1) on the same
  folds, with the TabICLv2 blend off.

## Paper
Q2-journal paper comparing Vixana with AutoGluon 1.6.3 (best and extreme quality), FLAML 2.8.0, H2O 3.46, LightAutoML
0.4.2, MLJAR 1.3.2 on 30 OpenML tables (S/M/L strata, 16 regression, 7 binary, 7 multiclass), 300 s, one laptop
(i5-11300H, 16 GB, GTX 1650 4 GB). An external reviewer (PDF: ~/Downloads/Vixana paper review.pdf) asked for a major
revision: the comparison was unfair and the statistics weak. See 02-review-comments.md.

## Evaluation history
- vs_autogluon_v1 (Nov 2026): "beats AutoGluon" not established.
- vs_autogluon_v2 (2026-11-14): 720 cells, 3 folds, Vixana planned to 1.2B with a Vixana-only time rule, 10% failure
  penalty. G-final passed against all six; V5.7.1 passed against none. These rules were the reviewer's main objection.
- v2 budget sensitivity: 60 s (720 cells) and 1 h (50 cells), same old rules.
- Second set: 17 UCI/HF tables, descriptive.
- **v2_fair_v1 (now)**: the re-evaluation under fair rules (equal budget, symmetric failures, 5 folds, FM-alone
  baseline, single-switch ablation). See 05-running-now.md.
- The 30 v2 tables are spent as a fresh test: any new result on them is a re-evaluation, never a held-out claim.
