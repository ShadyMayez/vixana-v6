# v2_fair_v1: the fair re-evaluation behind the paper

Registration: `docs/research/v2_fair_v1_registration.md`. Options of every arm: `docs/research/v2_fair_v1_options.json`.
Harness: `tools/research/v2_fair_run.py` (driver), `tools/research/fm_only.py` (Kumo-Tabular alone), with
`tools/research/final_eval.py`, `run_fold.py` and `systems.py` (arm names only).

## Data

`per_run_scores.csv` has one row per run: 30 tables x 5 outer folds for every arm, seeds 1 and 2 for the three seed-replicated
arms, and the 11.5 GiB memory-cap runs (`v2_fair_v1_p3`). Columns:

| Column | Meaning |
|---|---|
| `source` | `v2_fair_v1` (new runs), `vs_autogluon_v2` (comparators' outer folds 0-2, reused unchanged), `v2_fair_v1_seed1/2`, `v2_fair_v1_p3`, `v2_fair_v1_kumo` (the 40 Kumo-alone reruns of amendment kumo_v1; they replace the `v2_fair_v1` rows of the same cell in the paper's analysis) |
| `did`, `name`, `metric` | OpenML dataset id, name, metric (`roc_auc` higher is better; MAE lower is better) |
| `outer_fold`, `system` | outer fold 0-4; arm name as in the options file |
| `score` | independent score on the outer test fold; empty when the run produced no valid prediction |
| `wall_seconds` | wall time of the run |
| `kind` | `ok`, `failed` (the system failed: counts against it), or `machine-limited` (the harness verdict was not valid) |
| `verdict` | the harness verdict for the cell |

The full per-run receipts (logs, predictions, memory records; about 14 GB) are available on request.

## Which script gives which result

| Paper | Script | Output |
|---|---|---|
| Table 2 (pairs within hardware classes, Holm over 21 pairs, bootstrap CIs, imputation sensitivity) | `reviewer_recompute/fair_recompute.py` | `reviewer_recompute/fair_out.json` |
| Figure 2 (Friedman and Nemenyi ranks within hardware classes) | `reviewer_recompute/fair_ranks.py` | `reviewer_recompute/fair_ranks.json` |
| Seed variation and the 11.5 GiB memory-cap runs (Section 4.5) | `reviewer_recompute/fair_seeds_p3.py` | `reviewer_recompute/fair_seeds_p3.json` |
| Table 2, Section 4.3 and 4.5 with the kumo_v1 reruns in place (`docs/research/v2_fair_v1_kumo_amendment.md`) | `reviewer_recompute/fair_recompute_kumo_v1.py` | `reviewer_recompute/fair_out_kumo_v1.json`, `reviewer_recompute/fair_ranks_kumo_v1.json` |
| Run times (Table 4) | data | `reviewer_recompute/fair_walls.json` (before the reruns); the Kumo-alone rows use the `v2_fair_v1_kumo` rows of `per_run_scores.csv` |
| Row-identifier audit (Section 4.6) | `index_audit.py` | `index_audit.json` |
| Earlier re-analysis of folds 0-2 under the symmetric rules | `fair_analysis.py` | `fair_reanalysis_v2_folds012.json` |

The `reviewer_recompute/` scripts were written by a separate checking session that recomputed every reported number from the
receipts. They read the receipts from absolute paths on the machine that ran the study; change `W`, `V2` and `SEEDS` at the
top of `fair_recompute.py` to point at your copy.
