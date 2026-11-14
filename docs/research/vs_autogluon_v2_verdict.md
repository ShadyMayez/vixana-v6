# vs_autogluon_v2: verdict (registered wording; reviewer ruling 2026-11-14)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

| File | sha256 |
|---|---|
| `docs/research/vs_autogluon_v2_result.json` | `6c0292e800a69777276d9fc0430d82300472054059095e6c90cebf2abb1f6934` |
| `docs/research/vs_autogluon_v2_descriptive.json` | `e22a94190121145863c498bf294d9c8f4a61ad8c56465fbcb58e63d5623b0afc` |
| `docs/research/analysis/v2_analysis.py` (registered analysis) | `c8d9f6fabca9356b8600f47db14651d1e0c323a10d2f18ae68572e4927a516ab` |

Run: `artifacts/research_runs/vs_autogluon_v2_run`, 720/720 cells (8 systems × 30 tasks × 3 folds). Every cell's
identity record shows backend 2d1d719d, tools 6414580b, backend/automl 265377f6, dirty false. Zero runner faults; kill
record present on every cell. Reviewer (session "Explain how Vixana works vs AutoGluon") recomputed all 12 pairs
independently from the cell receipts and matched W/L/T, medians and p exactly: **CONFIRMED**.

## Verdict

- **G-final (GPU line) beats all five systems** — AutoGluon 1.6.3 best_quality and extreme_quality, FLAML 2.8.0,
  H2O 3.46.0.12, LightAutoML 0.4.2, MLJAR 1.3.2 — on tables up to 100k rows, under the registered rule (§5, Amendment 4
  and addenda 1–4): every stratum passes, every p < 0.001, time rule passed.
- **V5.7.1 (CPU line) does not beat any system.** Against both AutoGluon presets it fails stratum M (5/5, median
  −1.27% vs best) and the overall test (p 0.21 / 0.51). Against FLAML, H2O, LightAutoML and MLJAR it passes every
  statistical rule (strata all pass; Holm p 0.011 / 0.00004 / 0.009 / 0.041) and **fails only the time rule** (max
  cell 361.32 s on 42125 folds 0 and 2, limit 360 s, missed by 1.3 s). These are reported with the time note; they
  are not passes.

## Claim wording (filled from the result file)

- On 29 of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana G-final won 25, lost 3 and tied 1 against AutoGluon 1.6.3 best_quality (median relative difference +3.91%, Wilcoxon p = 0.00015, n = 28).
- On 29 of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana G-final won 24, lost 4 and tied 1 against AutoGluon 1.6.3 extreme_quality (median relative difference +9.08%, Wilcoxon p = 0.00058, n = 28).
- On 29 of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana G-final won 24, lost 4 and tied 1 against FLAML 2.8.0 (median relative difference +7.24%, Wilcoxon p = 0.00019 (Holm-corrected across the four added systems), n = 28).
- On 29 of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana G-final won 26, lost 2 and tied 1 against H2O 3.46.0.12 (median relative difference +13.94%, Wilcoxon p = 6.2e-06 (Holm-corrected across the four added systems), n = 28).
- On 29 of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana G-final won 26, lost 2 and tied 1 against LightAutoML 0.4.2 (median relative difference +9.94%, Wilcoxon p = 8.3e-05 (Holm-corrected across the four added systems), n = 28).
- On 29 of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s budget with 2 CPUs and a 4 GB GPU, Vixana G-final won 25, lost 3 and tied 1 against MLJAR 1.3.2 (Compete) (median relative difference +2.09%, Wilcoxon p = 0.00019 (Holm-corrected across the four added systems), n = 28).

## Statements that go with the claim

1. **29 of 30 tables.** 46026 (Stylized_Meta_Album, 16,000 rows) is excluded from every G pair: G-final hit the 8 GiB
   cap on folds 0 and 1 (oom_kill 2 each, both attempts); fold 2 scored with oom_kill 1. This is a failure of the
   final on 1 of 30 tables (no memory guard) and is named as one. Sensitivity (reviewer): counting 46026 as a G
   failure instead, every G pair still passes (vs best 25/4/1, +3.04%, p 0.0006; vs extreme 24/5/1, +7.32%, p 0.0015;
   vs MLJAR +1.87%, p 0.0004).
2. **OOMPolicy=continue.** 6 G cells had oom_kill ≥ 1 and 4 still scored (45913 × 3, 46026 fold 2). Their scores
   equal the other systems' (45913: all systems at log loss ≈ ln 11 = 2.398; 46026: all ≈ 0), so no pair changes,
   but under the v1 regime they would have been failures.
3. **Two tables carry no signal** (45913, 46026): differences of 1e-4 or less decide win and loss there. The 1e-3
   tie result is reported beside the registered one (Table B).
4. **The G lead is by task type** (Table A): large on regression and multiclass, a tie on binary AUC (vs best
   +0.15%, vs extreme +0.03%). The sealed set is 16 regression, 7 binary, 7 multiclass (Amendment 1); that is where
   the margin comes from.
5. **Thin margins.** The S stratum vs extreme is 6 wins, 3 losses, median +0.14%: it passes the rule narrowly.
6. **Time rule.** G max 358.77 s passes by 1.2 s; CPU max 361.32 s fails by 1.3 s. Same mechanism, opposite sides
   of the line.
7. **Hardware.** G-final uses the GPU lane; best_quality, FLAML, H2O, LightAutoML and MLJAR ran on CPU (§10 item 6).
   The same-hardware comparison is extreme_quality.
8. **AutoGluon extreme failed on 5 tables** (15 cells: 42821, 45913, 46026, 46288, 47287). Its logs show TabICLv2
   either taking the whole 300 s budget or failing its memory estimate (13–17 GB needed, about 10 GB available):
   AutoGluon's own behaviour on this laptop. 4 tasks are decided by the failure penalty; on the 25 tasks it
   completed, every stratum still passes.
9. **Multiplicity.** The registration corrects across the four secondary pairs only (Holm). The four primary pairs
   (two lines × best, extreme) are uncorrected; G's p values (0.00015, 0.00058) survive a ×4 correction.
10. **Registered statements (§5, §11), unchanged.** No large-table claim (> 100k rows). Foundation-model pretraining
    overlap with the drawn tables is unknown. Python/kernel differ from v1. One laptop; AutoGluon extreme is designed
    for large GPUs. AutoGluon's default portfolio was meta-learned on OpenML data (could favour AutoGluon, never
    Vixana). 10 tasks per stratum gives low power. The new versions were built after the reserve and its loss review
    were seen. The v1 final evaluation concluded "not established" because XL was undecidable; v2 does not alter
    that — it covers tables up to 100k rows only.

**Procedure.** No re-run, no rule change, no tuning on v2's losses. Every loss becomes a case study for a later
version, which cannot use v2 as its fresh test (§11 item 9).

## Table A — descriptive by task type (wins/losses of tasks, median relative difference)

| Pair | regression (16) | binary (7) | multiclass |
|---|---|---|---|
| G vs AG best | 14/2 of 16, +6.80% | 5/1 of 7, +0.15% | 6/0 of 6, +11.08% |
| G vs AG ext | 15/1 of 16, +10.56% | 5/1 of 7, +0.03% | 4/2 of 6, +4.83% |
| G vs FLAML | 13/3 of 16, +19.42% | 5/1 of 7, +0.06% | 6/0 of 6, +25.88% |
| G vs H2O | 15/1 of 16, +25.83% | 5/1 of 7, +0.12% | 6/0 of 6, +16.40% |
| G vs LAMA | 14/2 of 16, +26.24% | 6/0 of 7, +0.23% | 6/0 of 6, +20.44% |
| G vs MLJAR | 13/3 of 16, +7.05% | 6/0 of 7, +0.80% | 6/0 of 6, +30.31% |
| CPU vs AG best | 8/8 of 16, +0.37% | 5/1 of 7, +0.08% | 5/2 of 7, +0.33% |
| CPU vs AG ext | 9/7 of 16, +0.86% | 4/2 of 7, +0.03% | 5/2 of 7, +1.38% |
| CPU vs FLAML | 11/5 of 16, +3.49% | 5/1 of 7, +0.01% | 6/0 of 7, +7.27% |
| CPU vs H2O | 13/3 of 16, +14.12% | 5/1 of 7, +0.05% | 7/0 of 7, +12.50% |
| CPU vs LAMA | 11/5 of 16, +4.34% | 6/1 of 7, +0.22% | 7/0 of 7, +16.24% |
| CPU vs MLJAR | 8/8 of 16, +1.50% | 5/1 of 7, +0.11% | 7/0 of 7, +25.81% |

## Table B — tie tolerance (descriptive; registered tolerance is 1e-12)

| Pair | registered W/L/T, p | tie tol 1e-3: W/L/T | p (uncorrected) | strata |
|---|---|---|---|---|
| G vs AG best | 25/3/1, 0.00015 | 23/3/3 | 0.00028 | S PASS M PASS L PASS |
| G vs AG ext | 24/4/1, 0.00058 | 21/4/4 | 0.00098 | S PASS M PASS L PASS |
| G vs FLAML | 24/4/1, 0.00019 | 21/4/4 | 0.00019 | S PASS M PASS L PASS |
| G vs H2O | 26/2/1, 6.2e-06 | 24/2/3 | 2.6e-06 | S PASS M PASS L PASS |
| G vs LAMA | 26/2/1, 8.3e-05 | 24/2/3 | 6e-05 | S PASS M PASS L PASS |
| G vs MLJAR | 25/3/1, 0.00019 | 23/3/3 | 0.00017 | S PASS M PASS L PASS |
| CPU vs AG best | 18/11/1, 0.21 | 15/10/5 | 0.22 | S PASS M FAIL L PASS |
| CPU vs AG ext | 18/11/1, 0.51 | 16/10/4 | 0.62 | S PASS M FAIL L PASS |
| CPU vs FLAML | 22/6/2, 0.011 | 19/6/5 | 0.0081 | S PASS M PASS L PASS |
| CPU vs H2O | 25/4/1, 3.5e-05 | 22/4/4 | 9.1e-06 | S PASS M PASS L PASS |
| CPU vs LAMA | 24/6/0, 0.009 | 22/6/2 | 0.0041 | S PASS M PASS L PASS |
| CPU vs MLJAR | 20/9/1, 0.041 | 18/8/4 | 0.043 | S PASS M PASS L PASS |

## Table C — every task, every pair (relative difference, positive = Vixana better; W/L/T)

| Task | Str. | Metric | G vs AG best | G vs AG ext | G vs FLAML | G vs H2O | G vs LAMA | G vs MLJAR | CPU vs AG best | CPU vs AG ext | CPU vs FLAML | CPU vs H2O | CPU vs LAMA | CPU vs MLJAR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RAM_price (40601) | S | mae | W +39.41% | W +0.13% | W +93.96% | W +79.96% | L -338.17% | W +58.48% | W +39.46% | W +0.21% | W +93.96% | W +79.98% | L -337.84% | W +58.51% |
| calendarDOW (40663) | S | log_loss | W +9.32% | L -1.14% | W +5.48% | W +8.80% | W +12.19% | W +8.80% | W +8.87% | L -1.64% | W +5.01% | W +8.34% | W +11.76% | W +8.35% |
| grub-damage (1026) | S | roc_auc | L -4.02% | L -2.53% | L -2.53% | W +7.74% | T +0.00% | W +0.80% | L -4.21% | L -2.72% | L -2.72% | W +7.53% | L -0.20% | W +0.60% |
| lowbwt (203) | S | mae | W +1.21% | W +1.91% | L -0.75% | L -10.48% | L -1.01% | L -1.52% | W +0.80% | W +1.51% | L -1.16% | L -10.93% | L -1.42% | L -1.94% |
| lsvt (1484) | S | roc_auc | W +3.91% | W +5.55% | W +5.50% | W +9.16% | W +7.67% | W +0.84% | W +1.77% | W +3.38% | W +3.34% | W +6.92% | W +5.46% | L -1.23% |
| penguins (42585) | S | log_loss | W +12.85% | W +16.03% | W +44.53% | W +60.70% | W +28.68% | W +84.29% | L -2.35% | W +1.38% | W +34.85% | W +53.84% | W +16.24% | W +81.55% |
| sa-heart (1498) | S | roc_auc | W +0.56% | W +0.14% | W +0.53% | L -0.42% | W +2.81% | W +1.64% | W +0.64% | W +0.22% | W +0.60% | L -0.34% | W +2.88% | W +1.72% |
| teachingAssistant (1115) | S | log_loss | W +47.98% | L -30.19% | W +65.32% | W +24.01% | W +73.53% | W +51.81% | W +59.75% | L -0.74% | W +73.17% | W +41.20% | W +79.52% | W +62.71% |
| veteran (497) | S | mae | W +6.29% | W +17.30% | W +20.86% | W +24.25% | W +9.94% | W +7.27% | W +7.26% | W +18.16% | W +21.69% | W +25.03% | W +10.87% | W +8.23% |
| zoo (965) | S | roc_auc | T +0.00% | T +0.00% | T +0.00% | T +0.00% | W +4.94% | T +0.00% | T +0.00% | T +0.00% | T +0.00% | T +0.00% | W +4.94% | T +0.00% |
| 1000-Cameras-Dataset (43714) | M | mae | W +29.41% | W +27.18% | W +28.74% | W +32.69% | W +41.74% | L -7.91% | L -4.99% | L -8.31% | L -5.98% | L -0.12% | W +13.35% | L -60.49% |
| Indian_pines (41972) | M | log_loss | W +52.49% | W +71.48% | W +69.82% | W +61.70% | W +70.58% | W +67.52% | L -8.53% | W +34.84% | W +31.05% | W +12.50% | W +32.78% | W +25.81% |
| NovAsia_Property_Listing_Dedup_Synthetic (48184) | M | roc_auc | W +0.67% | W +0.01% | W +0.38% | W +0.74% | W +0.20% | W +0.96% | W +0.69% | W +0.03% | W +0.39% | W +0.76% | W +0.22% | W +0.98% |
| Skin_Cancer_PAD-UFES-20 (46630) | M | roc_auc | W +0.15% | W +0.05% | W +0.06% | W +0.12% | W +0.23% | W +0.18% | W +0.08% | L -0.01% | W +0.00% | W +0.05% | W +0.17% | W +0.11% |
| Violent_Crime_by_County_1975_to_2016 (46723) | M | mae | W +89.72% | W +15.39% | W +87.84% | W +90.33% | W +45.60% | W +90.59% | W +24.75% | L -519.40% | W +10.96% | W +29.19% | L -298.23% | W +31.08% |
| employee_salaries (42125) | M | mae | W +12.64% | W +20.16% | W +30.59% | W +68.48% | W +41.74% | W +24.34% | L -8.74% | L -5.19% | L -2.04% | W +9.66% | W +2.28% | L -4.80% |
| mauna-loa-atmospheric-co2 (41187) | M | mae | W +7.31% | W +12.02% | W +14.11% | W +15.89% | W +15.45% | W +6.83% | L -2.61% | W +2.61% | W +4.92% | W +6.89% | W +6.40% | L -3.14% |
| munich-rent-index-1999 (46772) | M | mae | W +86.90% | W +40.44% | W +91.90% | W +93.34% | W +93.32% | W +79.46% | W +41.61% | L -165.51% | W +63.88% | W +70.32% | W +70.23% | W +8.44% |
| treasury (42367) | M | mae | W +24.66% | W +5.05% | W +17.98% | W +28.32% | W +36.89% | W +19.98% | W +8.72% | L -15.04% | W +0.62% | W +13.15% | W +23.53% | W +3.05% |
| vancouver_employee (42090) | M | mae | L -2.39% | L -4.21% | W +77.13% | W +23.99% | W +29.48% | W +2.09% | L -7.20% | L -9.11% | W +76.05% | W +20.42% | W +26.16% | L -2.51% |
| BNG(echoMonths) (1199) | L | mae | W +1.41% | W +9.08% | W +5.93% | W +5.80% | W +2.29% | W +1.42% | L -0.06% | W +7.72% | W +4.52% | W +4.39% | W +0.83% | L -0.05% |
| Code_Smells_Blob (43078) | L | mae | W +25.71% | W +29.27% | W +25.83% | W +27.42% | W +2.19% | W +27.01% | W +25.71% | W +29.27% | W +25.83% | W +27.42% | W +2.19% | W +27.01% |
| Job_Profitability (44311) | L | mae | L -31.98% | W +23.62% | L -28.64% | W +49.67% | W +37.09% | L -8.16% | L -122.65% | L -28.85% | L -117.02% | W +15.09% | L -6.13% | L -82.47% |
| NASA_PHM2008 (42821) | L | mae | W +0.18% | W +9.09% | W +1.91% | W +1.33% | W +0.15% | W +0.46% | L -0.51% | W +9.09% | W +1.22% | W +0.64% | L -0.54% | L -0.23% |
| Run_or_walk_information (40922) | L | roc_auc | W +0.00% | W +0.03% | W +0.01% | W +0.01% | W +0.01% | W +0.01% | W +0.00% | W +0.03% | W +0.01% | W +0.01% | W +0.00% | W +0.01% |
| Stylized_Meta_Album_APL_STY_Mini (46026) | L | log_loss | excl. | excl. | excl. | excl. | excl. | excl. | W +100.00% | W +9.09% | T +0.00% | W +100.00% | W +100.00% | W +100.00% |
| Traffic_violations (42345) | L | log_loss | W +0.29% | W +0.56% | W +7.24% | W +2.01% | W +3.63% | W +0.50% | W +0.33% | W +0.60% | W +7.27% | W +2.04% | W +3.66% | W +0.54% |
| kegg_metabolic_directed (46288) | L | mae | W +5.68% | W +9.09% | L -6.10% | W +13.94% | W +30.77% | W +5.92% | W +8.20% | W +9.09% | L -3.28% | W +16.23% | W +32.61% | W +8.42% |
| medicaid-dental-paid-by-state-2018-2024 (47287) | L | mae | W +2.18% | W +9.09% | W +9.47% | W +6.93% | W +23.01% | W +10.91% | L -5.39% | W +9.09% | W +2.45% | L -0.28% | W +17.05% | W +4.01% |
| padding-attack-dataset-OpenSSL-1.1.1k-2021-07-23 (45913) | L | log_loss | W +0.00% | W +9.09% | W +0.01% | W +0.01% | W +0.00% | W +0.03% | W +0.00% | W +9.09% | W +0.01% | W +0.01% | W +0.00% | W +0.03% |

Full scores per system: `docs/research/V2_RESULTS.md` Table 4.
