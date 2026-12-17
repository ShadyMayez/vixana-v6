# Results log

## Re-analysis of v2 receipts (folds 0-2, T = 1.2B, old runs, new symmetric rules) — 2026-12-03
Source: .local-worktrees/v2-fair/docs/research/analysis/v2_fair/fair_reanalysis_v2_folds012.json
- G-final vs AG best: 26/3/1 (impute10), complete case 25/3/1 of 29, median +3.91%, CI [+0.56, +12.6], Holm p 0.0014.
- G-final vs AG extreme: complete case 20/4/1 of 25, +5.05%, CI [+0.05, +16.0]; sensitive to imputation.
- V5.7.1 vs AG best: 18/11/1, +0.21%, CI [-0.29, +4.52], Holm p 0.38 -> not shown to differ.
- V5.7.1 vs FLAML/H2O/LAMA/MLJAR: ahead under every policy (MLJAR borderline: CI low +0.02%, Holm p 0.047).
- Friedman (8 systems, 25 complete-case tables): chi2 55.7, p 1e-9; Nemenyi CD 2.10.
- Median within-table fold SD of d: ~2.5 percentage points.

## Audits
- Row-ID columns correlated with target: 1115 ID (rho .33), 40601 row_id (-.99), 46630 lesion_id (-.42). index_audit.json
- Formula targets: 46772 rent = rentsqm x area (err <= 4e-4); 46723 = B&E + larceny + vehicle theft (exact). Only 2 of 16.
- Pretraining: Kumo, TabICL, TabICLv2 synthetic only; TabDPT's 123 OpenML tables: none of our 30. TabArena-v0.1 and
  BeyondArena: no overlap. TALENT not checked by content.

## v2_fair_v1 runs — reviewer recompute (2026-12-08, review session local_dcf81214)
Source of every number: my own scripts and their outputs in `secondary-memory/reviewer_recompute/`
(fair_recompute.py -> fair_out.json; fair_ranks.py -> fair_ranks.json; fair_seeds_p3.py -> fair_seeds_p3.json;
fair_walls.json). They read only the receipts: cell_env/*.json (verdict) and dev_*/fold*/*/receipt.json (status,
independent_score, wall) in v2-fair/artifacts/research_runs/v2_fair_v1, _seed1, _seed2, and the six comparators' folds
0-2 from vs_autogluon_v2_run (as registered). Run with .venv-finetune python (numpy/scipy). Nothing was edited or run.
Rules applied as registered: 5 folds; per-table mean over paired folds; d relative, + = first system better; tie
|d| <= 0.1%; primary = complete case (a table enters a pair only if both scored every fold; both-failed folds dropped);
every non-scored cell (error, memory kill, machine-limited) is a failure for its system (§4); bootstrap 10,000,
seed 20261203; two-sided Wilcoxon; Holm over all 21 pairs (G-final@tb and V5.7.1@tb vs every other arm), m = 21.

### Cells (fold 0-4, 30 tables = 150 per arm)
| Arm | scored | failed | memory-kill / machine-limited | median wall s (p90, max) |
|---|---|---|---|---|
| G-final@tb | 149 | 0 | 1 (45913 f2, cgroup OOM at 8 GiB) | 110.1 (266.3, 301.7) |
| V5.7.1@tb | 150 | 0 | 0 | 98.5 (296.8, 301.6) |
| G-final@tb_icl | 149 | 0 | 1 (45913 f2) | 110.4 |
| V5.7.1@tb_noicl | 150 | 0 | 0 | 98.0 |
| kumo_only | 140 | 0 | 10 (45913, 46026 all folds; cgroup OOM 8 GiB) | 5.5 (31.5, 46.0) |
| kumo_only@full | 120 | 10 (42345, 46026: status FAILED) | 20 (40922, 42821, 43078, 45913) | 4.7 (41.0, 113.2) |
| AG best | 150 | 0 | 0 | 304.1 (320.3, 354.7) |
| AG extreme | 125 | 25 (42821, 45913, 46026, 46288, 47287) | 0 | 110.4 |
| FLAML / H2O / LightAutoML / MLJAR | 150 each | 0 | 0 | 302.1 / 308.8 / 106.8 / 321.3 |
Runs over 1.2B = 360 s: FLAML 1, MLJAR 11, all others 0. Over B: G-final@tb 5, V5.7.1@tb 6, AG best 133, AG extreme 25,
FLAML 150, H2O 150, MLJAR 146, LightAutoML 0, kumo 0.

### Primary pairs (complete case; Holm m = 21)
| Pair | n | W/L/T (0.1%) | median d | 95% CI | p | Holm p |
|---|---|---|---|---|---|---|
| G-final@tb vs AG extreme | 25 | 18/4/3 | +4.49% | [+0.18, +12.16] | 8.5e-4 | 0.0076 |
| G-final@tb vs kumo_only | 28 | 14/11/3 | +0.07% | [-1.08, +1.58] | 0.99 | 1.0 |
| G-final@tb vs kumo_only@full | 24 | 7/15/2 | -1.22% | [-6.53, 0.00] | 0.025 | 0.15 |
| V5.7.1@tb vs AG best | 30 | 16/9/5 | +0.13% | [0.00, +3.80] | 0.16 | 0.62 |
| V5.7.1@tb vs FLAML | 30 | 21/4/5 | +4.12% | [+0.24, +7.02] | 4.1e-4 | 0.0045 |
| V5.7.1@tb vs H2O | 30 | 24/2/4 | +8.35% | [+2.93, +19.51] | 4.1e-7 | 8.2e-6 |
| V5.7.1@tb vs LightAutoML | 30 | 22/5/3 | +5.63% | [+0.69, +16.83] | 3.4e-4 | 0.0041 |
| V5.7.1@tb vs MLJAR | 30 | 18/8/4 | +1.32% | [+0.02, +6.56] | 0.012 | 0.085 |
| V5.7.1@tb vs AG extreme (cross-class) | 25 | 10/10/5 | +0.01% | [-2.33, +3.19] | 0.75 | 1.0 |
| G-final@tb vs V5.7.1@tb (lane, no blend) | 29 | 18/4/7 | +0.79% | [+0.05, +6.98] | 6.5e-4 | 0.0065 |
| V5.7.1@tb vs G-final@tb_icl (GPU lane) | 29 | 3/19/7 | -0.79% | [-7.50, -0.05] | 2.1e-4 | 0.0027 |
| G-final@tb vs G-final@tb_icl (CPU TabICLv2 blend) | 30 | 2/1/27 | 0.00% | [0, 0] | 0.042 | 0.21 |
| V5.7.1@tb vs V5.7.1@tb_noicl (CPU TabICLv2 blend) | 30 | 6/2/22 | 0.00% | [0, 0] | 0.15 | 0.62 |
| V5.7.1@tb vs kumo_only | 28 | 6/19/3 | -2.48% | [-6.63, -0.15] | 3.0e-3 | 0.024 |
| V5.7.1@tb vs kumo_only@full | 24 | 3/19/2 | -4.44% | [-24.68, -1.55] | 7.3e-5 | 0.0010 |
| G-final@tb vs V5.7.1@tb_noicl | 29 | 21/3/5 | +2.09% | [+0.23, +8.40] | 5.5e-5 | 9.3e-4 |
| G-final@tb vs AG best / FLAML / H2O / LightAutoML / MLJAR (cross-class) | 29 | 23/3/3, 22/3/4, 26/1/2, 25/3/1, 24/3/2 | +5.49 / +8.79 / +14.55 / +11.67 / +4.10% | all exclude 0 | | all Holm <= 0.0076 |

Failure-policy sensitivity (impute 0/5/10/20% and the 1.2B time rule for all): no pair changes the sign of its median.
Tables that enter only under imputation: G-final pairs +45913; kumo pairs +45913, 46026; @full pairs +40922, 42345,
42821, 43078, 45913, 46026; AG extreme pairs +42821, 45913, 46026, 46288, 47287. Under imputation G-final vs kumo_only is
16/11/3, +0.25% (p 0.62-0.69); G-final vs kumo_only@full 13/15/2, -0.08% (p 0.44-0.66); G-final vs AG extreme
23/4/3, +4.8% to +9.0%. Without the five leakage tables (46723, 46772, 1115, 40601, 46630) every pair keeps its sign;
V5.7.1 vs FLAML CI becomes [+0.01, +6.86] (still excludes 0); V5.7.1 vs MLJAR p 0.079.

### Ranks (Friedman, then Nemenyi CD at alpha 0.05)
- CPU class (7 systems, 30 tables, complete case = failure-last): chi2 49.4, p 6.2e-9, CD 1.645. Mean ranks: V5.7.1@tb
  2.53, @tb_noicl 2.85, AG best 3.32, MLJAR 4.25, FLAML 4.57, LightAutoML 5.07, H2O 5.42. V5.7.1@tb vs AG best: 0.78 < CD
  (no difference); vs MLJAR 1.72, FLAML 2.03, LightAutoML 2.53, H2O 2.88 > CD.
- GPU class (4 systems): complete case 22 tables: chi2 21.3, p 9.1e-5, CD 1.00; ranks kumo_only@full 1.89, kumo_only 2.21,
  G-final@tb 2.43, AG extreme 3.48. Failure-ranked-last, 30 tables: chi2 21.8, p 7.1e-5, CD 0.86; G-final 2.20, @full
  2.15, kumo 2.27, AG extreme 3.38. G-final vs AG extreme exceeds the CD in both; G-final vs either Kumo does not.

### Variance and seeds (p4, fold 0, seeds 0-2)
- Median relative seed SD of the score: G-final@tb 0.67%, V5.7.1@tb 0.43%, AG best 0.03% (7 tables identical).
  G-final 46026 seed 2 excluded (machine-memory-limited). Largest: Job_Profitability (MAE near 0), penguins.
- Median per-table SD of d: across seeds 0.59-0.73 pp; across the 5 folds 2.7-3.3 pp. Fold variation dominates.

### p3 (11.5 GiB cap, 11 GiB gate; 5 tables x 5 folds)
- AG extreme@cap12: 0 of 25 scored. 42821, 46288, 47287 (15): AutoGluon's own memory check skipped every model
  (no OOM, peak 1-2 GiB) -> harness "machine-memory-limited"; 45913, 46026 (10): status FAILED. Under §4 all 25 are
  failures; either way the cap gave AG extreme no score, so the GPU-class result is unchanged.
- G-final@tb_cap12: 24 of 25 scored; 46026 f1 invalid (start free 11.37 GiB < 11.5 cap, swap 375k pages, both
  attempts) -> correctly machine-limited, excluded. Scores equal the normal-cap runs on every common fold (d = 0.00%),
  and 45913 f2, killed at 8 GiB, scores at 11.5 GiB: the normal-cap G-final failure there is a memory-cap failure.

### §6 decisions (claims the paper may make; "on these 30 already-seen tables, B = 300 s, this laptop")
1. GPU class, G-final@tb more accurate than AutoGluon extreme: PASSES (Holm 0.0076, CI excludes 0, 18 > 4, sign holds
   under every policy and without the leakage tables; cap12 sensitivity changes nothing).
2. G-final@tb vs Kumo-Tabular alone: DOES NOT PASS (kumo_only: 14/11/3, +0.07%, Holm 1.0; kumo_only@full: 7/15/2,
   -1.22%, Holm 0.15). Per §6 the paper must say the foundation model explains the accuracy result, and Vixana's
   contribution is robustness/coverage only as far as shown: G-final scored 149/150 cells vs kumo_only 140/150 and
   kumo_only@full 120/150 at the registered caps (the Kumo failures are memory kills on large tables). It must also
   say that Kumo alone reached this accuracy with a median wall of 5.5 s against G-final's 110 s.
3. CPU class: V5.7.1@tb more accurate than FLAML, H2O and LightAutoML: PASSES. Than MLJAR: does NOT pass (Holm 0.085).
   Than AutoGluon best: does NOT pass (Holm 0.62, CI touches 0, Nemenyi difference 0.78 < CD).
4. Ablation: the GPU lane improves V5.7.1@tb (V5.7.1@tb vs G-final@tb_icl 3/19/7, Holm 0.0027): PASSES. The CPU
   TabICLv2 blend has no detectable effect (in G-final Holm 0.21; in V5.7.1 Holm 0.62): the CPU result does not rest
   on TabICLv2. Combined with item 2: the GPU lane's model (Kumo-Tabular) carries the GPU-class gain.
5. Cross-class (labelled, hardware stated, never a headline): G-final@tb vs AG best and the four others all pass.
6. V5.7.1 vs AG extreme is a cross-class tie (10/10/5).

### Classification and departures (for the owner and the paper session)
- kumo_only, kumo_only@full and G-final@tb / @tb_icl 45913 f2 are cgroup OOM kills of the arm's own memory under the
  registered 8 GiB cap (attempts valid, swap near 0). The harness labels them "machine-memory-limited", but §4 counts a
  memory kill as a failure of that system. The notes' "fold left out per Amendment 7, not a loss" is not in this
  registration: §4's primary drops the whole table from the pair (complete case), and the imputation rows count it as a
  failure. I applied §4. fair_analysis.py (committed 4b9d04d) also treats them as failures, so the two agree.
- AG extreme@cap12 on 42821/46288/47287: AutoGluon refused to train (its own memory estimate). Correctly "machine-limited"
  in v2 terms; under §4 a failure. No effect on any result.
- G-final@tb_cap12 46026 f1 and G-final@tb seed 2 on 46026: genuine machine invalidity (cap above the free memory, swap):
  excluding them is right.
- Registered vs run: p3 cap 12 -> 11.5 GiB (ac7b035) and gate 12 -> 11 GiB (b5d9c96), owner decisions before any p3
  cell; phase order p1, p2, p4, p3 instead of p1, p3, p2, p4. Both disclosed in 07-decisions.md; the paper must state
  the 11.5 GiB cap and 11 GiB gate. Arm names still read "cap12".
- I found no misclassified scored cell: every "valid" receipt with status PASS has an independent score, and the
  non-scored cells (67 in the 12 main arms, 26 in p3, 1 in the seed runs) are listed above by table and fold.


## 2026-12-08 T2b (V6.0, descriptive)
9/10 design tables identical library v6_0_cpu_off vs app V5.7.1 (max diff 0.0). cylinder-bands differs (0.875 vs 0.892): app uses the minority class as positive, library/harness the sorted-last class. Recorded in v6_0_d0_registration.md section 8. Fair study + paper published on public main 75a4fa7, f44fab0.
