# Core V5.5 — pre-registration

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-01 after V5.4 failed its rule (`v5_4_preregistration.md`
Result 1) and before any V5.5 code or result. Owner: "in case failed go for debugging, searching and developing
smartly out of the box and build v5.5 (automatically …)"; P4 (CPU in-context foundation model) approved "if
licence OK" (`autogluon_1_6_3_cpu_plan.md`).

## Evidence

1. V5.4 `@e` vs `@max2` (26 reference datasets, 120 s): multiclass 8/11 better (+3.5% median) thanks to level 2,
   regression 3/8 (−1.1%; fps_benchmark −30%, naval −33%), binary flat. Runs end ~22 s before the soft limit.
2. AutoGluon 1.6.3's own direction (source read): in-context foundation models for ≤ 100k rows (GPU preset),
   feature-engineered LightGBM, no stacking.
3. **TabICLv2 on CPU** (`tabicl` 2.2.0, BSD-3-Clause; checkpoint `jingang/TabICL`
   `tabicl-classifier-v2-20260212.ckpt`, BSD-3-Clause, sha256 prefix bdc7dbd5e4ff21f8, cached in
   `artifacts/models/tabicl/`), one internal member, context = the fold's full training rows, 2 CPU threads,
   fold 0 of 8 multiclass reference datasets: log loss below AutoGluon-120 s on 7/8 (optdigits 0.016 vs 0.047,
   vowel 0.022 vs 0.110, mfeat-fourier 0.281 vs 0.438, mfeat-zernike 0.234 vs 0.330, semeion 0.115 vs 0.179,
   mfeat-pixel 0.057 vs 0.077, splice 0.087 vs 0.093; mfeat-morphological 0.604 vs 0.590). Measured time
   ≈ 5 s + 1.1·10⁻⁴ × (context rows + predicted rows) × (features + 20).

## V5.5 design (fixed now; new module `research_core_v5_5.py`, system `vixana_core_v5_5`)

- **Routing by task.** Regression runs the `@max2` path unchanged (`research_core_v5_3`, `@max2` options;
  owner preference from the max4 round, confirmed by V5.4's regression loss). Classification runs the V5.4 `@e`
  pipeline plus I1.
- **I1 — TabICL holdout blend (classification).** Before level 1: a stratified 20% holdout of the training rows
  is predicted by TabICLv2 with the other 80% as context, and the evaluation rows with all training rows as
  context (1 internal member, CPU, the run's thread count, local checkpoint only, no network). Runs only if the
  projected time (formula above, for both passes) is at most 45% of the internal budget; otherwise skipped.
  The remaining phases (screen, level 1, level 2) are rescheduled on the time left. At the end, one mixing
  weight α ∈ {0, 0.05, …, 1} between the V5.4 ensemble and TabICL is chosen on the holdout rows (where the
  ensemble's predictions are out-of-fold), and the ensemble temperature is fitted on that mix.
- Unchanged: soft budget 1.2 × framework budget, strict isolation (no network), 2 CPUs, 4 GiB.

## Evaluation

1. Development probes (fold 0) only to check correctness and time.
2. All 3 folds of the 26 reference datasets at 120 s, compared with AutoGluon 1.4.0 (existing receipts) —
   decision rule as V5.4 Amendment 2 (more wins than losses and median > 0, lenient rule).
3. If it passes: freeze (`core_v5_5_freeze.json`, tests), B0 smoke, then the benchmark of V5.4 Amendment 2 with
   V5.5 in place of V5.4 (31 other datasets at 120 s; all 57 at 300 s with AutoGluon 300 s on the 31; B0).
   If it fails: diagnose and iterate (owner Amendment 3).

Caveat: the 26 have been used for development since V5.3; a fresh sealed set is still needed for a general claim.

## Amendment 1 (2026-11-01, fold-0 probes; before any multi-fold V5.5 result)

Probes (vowel, optdigits, mfeat-pixel, coil2000) showed: (a) the ensemble temperature fitted on the
holdout mix over-corrected TabICL's already calibrated probabilities (vowel 0.048 vs 0.022 for TabICL alone
at α = 1); (b) a 45% time cap skipped TabICL on optdigits and mfeat-pixel (projected 97 s and 105 s), exactly
where it beats AutoGluon most. Changes: the ensemble temperature is fitted on the ensemble's OOF rows and
applied to the ensemble only, and α is chosen between the calibrated ensemble and raw TabICL; `icl_share`
0.75 (the remaining pipeline uses the time left).

## Amendment 2 (2026-11-01; before any multi-fold V5.5 result)

Memory check: TabICL peaked at 3.4 GB RSS on mfeat-pixel (cell limit 4 GiB). With TabICL's context cache
(`kv_cache`, up to 10 classes) and prediction in chunks of 64 rows, scores are identical and the peak falls to
2.6 GB (optdigits 2.7 → 2.1 GB), also faster (mfeat-pixel 72 → 45 s). TabICL is skipped when context rows ×
features exceed 420,000 (about 6.7 KB each at peak). Disk offload did not reduce the peak.

## Result 1 (2026-11-01): 26 reference datasets at 120 s — decision rule passes

`v5_5_vs_autogluon.json`; 78 runs, no failures; TabICL ran in 33 of 54 classification runs (mean α 0.86).

| Group | won / lost vs AutoGluon 1.4.0 | median | mean | wall (AG) |
|---|---|---|---|---|
| Regression (8) | 6 / 2 | +0.48% | +0.92% | 142 s (150) |
| Binary (7) | 2 / 5 | −0.01% | +0.12% | 124 s (145) |
| Multiclass (11) | **9 / 2** | **+23.8%** | +19.3% | 133 s (152) |
| All (26) | **17 / 9** | **+0.48%** | +8.5% | 134 s (149) |

Largest gains: vowel +84%, optdigits +59%, mfeat-pixel +32%, mfeat-fourier +30%, semeion +27%, kin8nm +25%,
mfeat-zernike +24%, fps_benchmark +14%. Losses: car −49% (blend chose the ensemble on a 230-row holdout),
naval −20%, red_wine −13%. **Rule passed → freeze and benchmark (Amendment 2 of V5.4, owner Amendment 3).**

## Amendment 3 (2026-11-01): V5.5.1 robustness fixes — written during the benchmark, before any V5.5.1 run

V5.5 stays frozen for the running benchmark; the fixes go into a new module `research_core_v5_5_1.py`
(system `vixana_core_v5_5_1`, wired only after the benchmark so running cells are not affected).

**Failure.** GesturePhaseSegmentation (4538) at 120 s failed on all 3 folds: TabICL was projected at 104 s
(under 0.75 × 144 s) but took about 141 s, leaving about 4 s; the network hit the CV deadline, every other
candidate was skipped, and the run returned FAILED with TabICL's predictions discarded. (At 300 s all 3 folds
passed.) The comparison script imputes a failed fold with the worst score any system recorded, which on this
dataset was better than AutoGluon's, so it showed a win; it is reported as a loss.

**Time model.** Measured vs projected TabICL time on the 27 datasets where V5.5 ran it: the linear model is
accurate below about 3,000 rows but underestimates larger sets (4538: 141 s vs 104 s; 46937: 195 s vs
112 s), i.e. the cost grows with context rows × predicted rows, not with the number of classes.

**Fixes (fixed now):**
- R1: if no level-1 candidate completes but TabICL did, return TabICL's predictions (weight 1) instead of
  failing; notes are kept.
- R2: projected time = 6 + 1.0·10⁻⁴ × (2n + n_eval) × (features + 20) + 8.5·10⁻⁷ × n × (n + n_eval)
  (least-squares fit on those 27; max error +14% / −12%). Effect on the confirmation set at 120 s: only 4538
  changes (TabICL now skipped, 147 s projected > 108 s); at 300 s none.
- R3: after TabICL, level 1 keeps at least 15% of the budget, never past the soft deadline.

**Test plan (after the benchmark, owner: no runs during it):** unit test; 4538 at 120 s, 3 folds, vs
AutoGluon 1.4.0, plus the three datasets where TabICL used close to its cap at 120 s and R3 can give level 1
a few more seconds (1475, 28, 40979). Expected: no failure. Datasets where TabICL took under about 100 s at
120 s, or that never ran it, behave as V5.5 by construction and are not re-run. Context subsampling (TabICL on a stratified subset when the full context is too slow) is a separate
idea, not part of V5.5.1.

## Amendment 4 (2026-11-01): two more TabICL time failures at 300 s — added to V5.5.1 before any V5.5.1 run

At 300 s V5.5 failed all 3 folds of jungle_chess (41027) and Amazon_employee_access (46905): TabICL was
projected at 224 s and 184 s (under 0.75 × 360 s) but ran for 900–1,800 s (one fold hit the harness's 1,800 s
wall limit). At 120 s both were skipped by the same projection, so they passed. The comparison script drops
a dataset when the failing system has no in-budget peer score (AutoGluon was also just over 330 s there), so
these two did not appear in the automatic summary; they are reported as losses.

The refitted time model of Amendment 3 (R2) projects 1,338 s and 773 s, so V5.5.1 would skip TabICL on both.
Added as a safety net: **R4** — TabICL checks the clock between its 64-row prediction chunks and stops at
1.25 × its allowed share of the budget (the run continues without it).

V5.5.1 test plan, extended: as Amendment 3, plus 41027 and 46905 at 300 s (3 folds each) vs AutoGluon 1.4.0.

## Result (2026-11-01): V5.5.1 and AutoGluon 1.6.3 on the 26 reference datasets, 120 s

Owner narrowed the run from 57 to the 26 reference datasets. 3 folds, 4 CPU lanes × 2 CPUs, CPU only, no failed
cells for any system. Wins counted per dataset (mean relative difference); data in
`ref26_120s_ag163_v551_v56.json`.

| Comparison | Won/lost | Regression | Binary | Multiclass | Median rel. | Mean wall |
|---|---|---|---|---|---|---|
| V5.5.1 vs AutoGluon 1.6.3 best_quality | 17/9 | 4/4 | 4/3 | 9/2 | +0.47% | 130 s vs 160 s |
| V5.5.1 vs AutoGluon 1.4.0 best_quality | 17/9 | 5/3 | 3/4 | 9/2 | +0.70% | 130 s vs 149 s |
| V5.5.1 vs V5.5 | 19/7 | 6/2 | 5/2 | 8/3 | +0.04% | 130 s vs 134 s |
| AutoGluon 1.6.3 vs 1.4.0 | 17/9 | 6/2 | 3/4 | 8/3 | +0.16% | 160 s vs 149 s |

The 300 s checks on 41027 and 46905 are still open.
