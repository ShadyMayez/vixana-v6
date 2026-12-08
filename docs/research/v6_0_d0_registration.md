# v6_0_d0: registration (draft for the reviewer's signature, 2026-12-08)

Parent: `docs/research/vixana_core_v6_0_spec.md` (draft 6, accepted by the owner 2026-12-06), §5.2. Plan:
`docs/research/v6_combined_plan.md` (owner, 2026-12-08: run the full D0; do the later steps beside it).

## 1. Purpose and what D0 decides

D0 is a **measurement** study on development tables. It decides nothing about V6 versus anything else and makes no
accuracy claim. Its outputs, all fixed before S1:
- the data for the policy's cost model (time per phase, peak anonymous memory) and gain model (relative change per option);
- the S1 memory cap per line (spec §2.2 cap rule) and the power estimate;
- the lane watchdog coefficients (a, b) from the lane children's self-reported peaks (`lane_rss_peak_mb` in each receipt);
- the 60 s and additivity checks of spec §5.2.

## 2. Cells (`tools/research/v6_grid.py`; 2,244 cells)

Tables: the 58 corpus_v1 design tables (25 binary, 17 multiclass, 16 regression; 9 with at least 20,000 rows, 5 with at
least 200 columns), corpus_v1's seeded 3-fold split. Every cell: 2 CPU threads, the GPU idle at start, kill record,
OOMPolicy=continue, anonymous memory sampled every 0.2 s from outside the cell's cgroup, the V6 receipt
(`v6_receipt.json`). Arms: `v6_0_cpu_off` and `v6_0_gpu_off` (policy off, `soft_budget_factor` 1.0, receipts on, lane
status on, watchdog off) with one forced plan each (`plan_override`); options file `docs/research/v6_0_d0_options.json`.

| Part | Cells | What |
|---|---|---|
| grid | 1,260 | fold 0, 300 s, 8 GiB; per table every plan of both lines: CPU classification ref, icl off, six families off (LightGBM, CatBoost, XGBoost, kNN, MLP with the priority network, linear), two splits; CPU regression ref, six families off, cv_fraction 0.8 and 0.6; GPU ref, lane off, lane alone, half context, six families off, two splits |
| pressure | 724 | caps 3, 4, 5, 6 GiB; ref and the cheapest plan per line (GPU: lane off; CPU classification: icl off; CPU regression: ref only); folds 0–2 on the 13 large or wide tables, fold 0 on 10 S/M tables chosen by sha256(did) |
| b60 | 200 | 60 s budget, fold 0, ref plus 4 options, 20 tables chosen by sha256, both lines |
| additivity | 60 | 10 tables chosen by sha256, 3 option pairs per line forced together |

Order: one seeded permutation (seed 20261208) of all cells; one cell at a time. Expected wall time: about 190–200 h.

## 3. Validity and failure (unchanged harness rules)

- A cell starts only with 9 GiB available, 15 GB disk, the GPU free and the registered power state.
- Valid: peak below the memory available at start, swap-out at most `SWAP_OUT_MAX_PAGES`, power unchanged. An invalid
  attempt is repeated once; a cell invalid twice is machine-limited and left out.
- A valid cell that ends in a cap kill of the main process is a **failure** and is kept as such (no retry, spec §2.2):
  pressure cells exist to observe these.
- A lane kill (exit 75, -9, MemoryLimit) does not fail the cell; the receipt records it.
- Code identity: `docs/research/v6_0_d0_code.json` (commit and options sha256) is written once before the first cell;
  the runner stops on any change. D0b (lever 8 and lever 9 cells) is a separate registration at its own commit.

## 4. Uses fixed now (before any cell)

- Cost model target: per cell, the peak anonymous memory (`anon_peak_bytes`) and the per-phase seconds of the receipt;
  killed cells are imputed as spec §3.3 states.
- Gain model target: per (table, option), the relative change of the fold-0 score against `ref` on the same table and
  line, with the v2_fair_v1 metrics.
- Cap rule and power: spec §2.2, from the pressure cells, as written there.
- The lane watchdog coefficients: least squares of `lane_rss_peak_mb` on rows × columns over the grid's GPU cells.

## 5. [proposed] values the reviewer fixes at signature

| Value | Proposed |
|---|---|
| Main cap | 8 GiB (v2 cap for L) |
| Pressure caps | 3, 4, 5, 6 GiB |
| Families switched off | LightGBM, CatBoost, XGBoost, kNN, MLP, linear |
| Splits | (0.10, 0.70, 0.97), (0.15, 0.50, 0.97); cv_fraction 0.8, 0.6 |
| S/M pressure tables | 10, by sha256(did) |

## 6. Not in D0

No comparator, no evaluation table, no policy-on arm, no claim. Lever 8 (FM aggregation) and lever 9 (TabPrep features)
cells are D0b, registered separately at the commit that adds them.
