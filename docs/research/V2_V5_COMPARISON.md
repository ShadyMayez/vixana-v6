# V2_V5_COMPARISON_COMPLETE

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED · 2026-10-30 · suite `dev_v1` · decision rule fixed beforehand in
`core_foundation_preregistration.md` · machine-readable: `v2_v5_comparison.json`
(`python3 -m tools.research.compare_dev vixana_core_v2@budget120 vixana_core_v5`).

## Coverage and provenance

| System | Cells | PASS | Failed | Over 132 s | Source |
|---|---|---|---|---|---|
| `vixana_core_v2@budget120` (V2 + its own 120 s projection guard, config-only) | 70 | 70 | 0 | **13** | `research_core_v2.py` 811c27f4531a |
| `vixana_core_v5` | 70 | 70 | 0 | 0 | `research_core_v5.py` 4049011235cb, v2 811c27f4531a, v4 ee3697c7a666 |

- 14 datasets × 5 folds. All systems see identical held-out rows per fold (seeded split, FOLD_SEED
  20261029; eval row counts checked equal across all systems). Per-system seeds come from the
  slot-seed rule; `@budget120` shares the V2 family seed.
- Every cell: 2 pinned CPUs, 4096 MiB cgroup, swap 0, no network, 1800 s hard ceiling.
- Completion is taken from cell receipts only. The 249 receipts produced while `systems.py` had a
  SyntaxError stay in `dev_v1_quarantine_infra_syntax/`; no `dev_v1` receipt contains that error.
- The unrestricted `vixana_core_v2@strong_cv_ens` receipts are kept unchanged and are not used as the
  budget-matched comparator.

## Budget enforcement

V2's built-in guard only projects from completed learners and does not account for the final refit, so
it overran on the larger multiclass and regression tasks (dev_1497 mean 208 s, max 235 s; dev_44979 147 s;
dev_182 137 s). V5's per-fit wall caps kept every cell under 120 s. Primary (strict) rule: a cell over
132 s is scored as a failure and takes the worst in-budget score any system recorded in that fold.

## Results (positive = V5 better)

| Dataset | Metric | V2b mean | V5 mean | V2b strict | V5 rel. (strict) | NB 95% CI (strict) | V5 fold wins | Wall V2b / V5 (s) | Over-budget | Peak RSS MiB | Learners fit (×folds) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev_1067 | roc_auc | 0.84073 | 0.84019 | 0.84073 | -0.06% | [-0.00541, +0.00433] | 2/5 | 19 / 25 | 0 / 0 | 489 / 489 | 20 / 25 |
| dev_1464 | roc_auc | 0.75189 | 0.75453 | 0.75189 | +0.35% | [-0.0245, +0.0297] | 4/5 | 14 / 16 | 0 / 0 | 482 / 483 | 20 / 25 |
| dev_1489 | roc_auc | 0.96872 | 0.96883 | 0.96872 | +0.01% | [-0.00165, +0.00186] | 2/5 | 27 / 40 | 0 / 0 | 490 / 490 | 20 / 25 |
| dev_1494 | roc_auc | 0.93985 | 0.93894 | 0.93985 | -0.10% | [-0.00374, +0.00193] | 2/5 | 20 / 27 | 0 / 0 | 486 / 486 | 20 / 25 |
| dev_1497 | log_loss | 0.0070715 | 0.0087382 | 0.012701 | +31.20% | [-0.0021, +0.01] | 5/5 | 208 / 109 | 5 / 0 | 497 / 498 | 20 / 5 |
| dev_182 | log_loss | 0.20008 | 0.20814 | 0.21412 | +2.79% | [-0.0338, +0.0457] | 2/5 | 137 / 103 | 2 / 0 | 509 / 511 | 20 / 5 |
| dev_188 | log_loss | 0.7141 | 0.72678 | 0.7141 | -1.77% | [-0.0561, +0.0307] | 2/5 | 94 / 90 | 0 / 0 | 633 / 527 | 20 / 5 |
| dev_23 | log_loss | 0.90836 | 0.90329 | 0.90836 | +0.56% | [-0.00459, +0.0147] | 4/5 | 31 / 34 | 0 / 0 | 489 / 490 | 20 / 25 |
| dev_41150 | roc_auc | 0.98605 | 0.98613 | 0.98494 | +0.12% | [-0.00325, +0.00563] | 3/5 | 119 / 99 | 1 / 0 | 1259 / 955 | 15 / 13 |
| dev_44957 | mae | 0.99272 | 0.97504 | 0.99272 | +1.78% | [-0.0562, +0.0916] | 3/5 | 53 / 73 | 0 / 0 | 483 / 483 | 20 / 25 |
| dev_44959 | mae | 2.6675 | 2.6607 | 2.6675 | +0.25% | [-0.226, +0.24] | 4/5 | 42 / 52 | 0 / 0 | 483 / 483 | 20 / 25 |
| dev_44964 | mae | 5.6672 | 6.4913 | 5.6672 | **-14.54%** | [-1.02, -0.627] | 0/5 | 129 / 110 | 0 / 0 | 613 / 612 | 10 / 5 |
| dev_44979 | mae | 256.91 | 257.49 | 292.03 | +11.83% | [+24.1, +45] | 5/5 | 147 / 117 | 5 / 0 | 1379 / 1269 | 20 / 25 |
| dev_46931 | mae | 1624.3 | 1613.3 | 1624.3 | +0.68% | [-92.6, +115] | 4/5 | 32 / 41 | 0 / 0 | 484 / 484 | 20 / 25 |

| Group (datasets) | Rule | V5 better on | Median rel. diff | Wilcoxon p |
|---|---|---|---|---|
| Classification (9) | strict | 6/9 | +0.12% | 0.25 |
| Classification (9) | lenient (ignore budget) | 4/9 | -0.06% | 0.36 |
| Regression (5) | strict | 4/5 | +0.68% | 0.63 |
| Regression (5) | lenient | 3/5 | +0.25% | 0.81 |

(dev_41150 / MiniBooNE is a binary task; the suite is 9 classification + 5 regression.)

## Reading the evidence

- Where both systems stay inside the budget, they are statistically indistinguishable: every
  per-dataset NB interval contains zero except dev_44964.
- V2's strict-rule losses come entirely from overrunning the budget (13/70 cells). Ignoring the budget,
  V2 is better on the three slowest tasks (dev_1497 −24% log loss for V5, dev_182, dev_188) because it
  completes four learners where V5 completes one.
- **V5 weakness, measured:** in 20/70 cells (dev_1497, dev_182, dev_188, dev_44964 — all folds) V5's
  first learner, CatBoost, used the whole CV phase (84 s = 0.7 × 120 s) and every other learner was
  skipped (`TIME_BUDGET_PROJECTION`), so the ensemble was CatBoost alone. On dev_44964 CatBoost alone
  (MAE 6.49) is far behind HistGradientBoosting (V2: 5.67) and even Core V1 (4.99).
- Unused budget: the median V5 cell used 46% of its 120 s; small tasks use 13–35%.
- V5 ablations already run: removing LightGBM (`@nolgb`) and replacing refit by fold averaging
  (`@bag`) show no reliable effect (Wilcoxon p ≥ 0.06; `@bag` is worse on 5/5 regression tasks). Both
  are confounded by the starvation above, since LightGBM was skipped in the starved cells.
- Memory: both peak at 0.5–1.4 GiB; V5 is equal or lower on every dataset.
- External context (lenient rule, since AutoGluon/FLAML spend the full 120 s plus 15–30 s of framework
  overhead): V5 vs AutoGluon — better on 6/9 classification, 1/5 regression; V5 vs FLAML — better on
  8/9 classification (p = 0.012), 2/5 regression; V5 vs Core V1 — better on 8/9 classification, 4/5
  regression. AutoGluon leads V5 on dev_44959 (−12%), dev_44964 (−25%), dev_44957, dev_46931, dev_188.

## Decision: foundation = Core V5 → next architecture is **VIXANA Core V5.1**

Pre-registered rule 1 (eligibility): V2 under its own budget guard misses the acceptance threshold
(13/70 cells over budget); V5 passes (0 failures, 0 over budget). Rule 2 also holds under the strict rule:
V5 better on 10/14 datasets with a positive median relative difference. No statistical superiority is
claimed (Wilcoxon p = 0.25 classification, 0.63 regression).

Limitations: the decision rests mainly on budget compliance, not on accuracy. Within budget the two are
tied, and V5's two extra mechanisms (LightGBM, calibration) have not shown an effect yet. V5's
learner order is the cause of its largest loss, and that is the first target for V5.1. `dev_v1` has
informed V2–V5 design, so these results are optimistic for both.
