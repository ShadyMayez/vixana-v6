# Problems in the design and the paper (our own reviews)

## Found while re-analysing (2026-12-03)
- Comparators also overrun B: AutoGluon best 79/90 runs over 300 s (median 304 s), FLAML and H2O 90/90, MLJAR 86/90
  (median 321 s, max 521 s). Vixana's medians ~110 s. "Equal budget" means the same requested limit; report wall times.
- AutoGluon extreme's 15 failed runs (5 tables) come from host-RAM limits under the 6/8 GiB cap (its own memory estimate
  7.2-16.8 GB above what it saw), not from the 4 GB GPU. The old paper wrongly blamed the card.
- The AutoGluon extreme pair depends on the failure rule: median +0.35% (0% imputation) vs +9.1% (10%).
- Two formula-target tables (46772, 46723) carry the biggest "wins"; the CPU ablation's ensemble-selection gains are on
  those same two tables.
- Skin_Cancer (46630) has several images per lesion and an ungrouped outer split: group leakage for every system.
- V5.7.1 also carries a foundation model (TabICLv2 blend), so the "CPU-only" class is not FM-free for Vixana.

## Review loop round 1 (5 fresh reviewers: design, structural, comprehension, zoom-out, style) — NOT clean; fixes APPLIED 2026-12-03 (see 04-plan.md step 5)
Blockers
1. Abstract and conclusion state outcomes of runs not yet done (Kumo-alone, ablation, AG extreme, MLJAR).
2. Claim "the system runs where the FM alone cannot" has no evidence: drop or measure.
3. AG extreme failures attributed to "the card": say "under the memory cap".
4. Old-run numbers (folds 0-2, T = 1.2B) unmarked in the main text; task-type table uses the old 1e-12 rule.
5. "Rules written before any run" must add: after the earlier results on these tables were known.
Majors
- Define d (relative difference) as a formula; state the Holm family size m.
- "level with" is an equivalence claim without an equivalence test: say "not shown to differ".
- Kumo-alone with Vixana's lane caps is tilted: added an uncapped arm.
- Friedman/Nemenyi per hardware class; failure-ranked-last policy in the protocol.
- Move the systems table into the protocol; add ablation and 12 GiB arms to it.
- Inner vs outer folds terminology; M/L run 5 of 10 outer folds: explain.
- Text and Algorithm 1 disagree; move algorithm to the appendix, drop phi.
- "Everything fitted on out-of-fold rows" contradicts the 20% holdout blend and the 80/20 route.
- Ablation numbers disagree (0.1% vs 0.12%); label old protocol (T = 1.2B, compound arm).
- Per-task table needs provenance and a legend; point to appendices A, C, E, F from the main text.
- Contamination section must cover TabDPT/TabICL (now checked: no overlap).
- Licence sentence: state facts, no legal conclusion. Drop the product sentence. Cite PyTorch.
Nits: one term for table/task, consistent system names, GB vs GiB, title shorter, LaTeX package order.

## D0 record-name collision (found 2026-12-16, not fixed)
Source: `tools/research/final_eval.py` `run_cells` skips a cell when `cell_env/dev_{did}_fold{f}__{system}.json` exists,
and `tools/research/v6_grid.py` builds the pressure cells (caps 3/4/5/6 GiB) with the same `system` name and the same
label as the grid cell (8 GiB). So the five cells of one (table, fold, arm) share one record and one run folder:
only the first in grid order runs; the other four are skipped silently.
- Registered grid: 2244 cells, only 1616 distinct record names. 628 cells are skipped (559 pressure, 69 grid).
- Example: 46955 fold0 `v6_0_cpu_off@ref` ran once, at the 3 GiB pressure cap (spec 0); the 8 GiB grid reference and the
  4/5/6 GiB cells never run.
- State 2026-12-16 13:53: 1404 records (1230 main, 174 b60); 212 distinct names left, ~6 h at the current ~36 cells/h
  (651 cells in the 18 h since the restart). D0 will report "done" with 628 cells never run.
- Not touched: the runner's code identity check would stop D0 if the code changed; D0 keeps running.
- Needed (reviewer decision): add the cap to the record name or label (e.g. `_cap3072`), re-register, and run the 628
  skipped cells; decide whether cells that ran at the wrong cap (first-of-name grid cells) count.
