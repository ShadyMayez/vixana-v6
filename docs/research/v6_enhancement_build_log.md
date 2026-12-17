# V6.0 / G6.0 enhancement build log (2026-12-16)

Plan: `docs/research/vixana_v6_enhancement_plan.md` §§3, 4, 6 (main checkout; owner request 2026-12-16). Branch
`claude/v6-enhance-737740`, cut from `research/v6` at `5b00251` (the commit D0 runs). Built beside the running D0:
nothing was run from, edited in or committed to the `research-v6` worktree; no GPU; no package installed into
`v6cpu` / `v6gpu`. Tests ran in an own venv (`~/venvs/v6enh`: `uv pip sync requirements-v6-cpu.lock` plus `regex`, see
below), one test process at a time, pinned to CPUs 6-7 at nice 19, 2 threads, `CUDA_VISIBLE_DEVICES=""`, through a
guard (the starting session's conditions) that starts a test above ~9.7 GiB `MemAvailable` and kills it below 9.5 GiB
or when `/proc/vmstat` pswpout grows by more than 10,000 pages, retrying no faster than every 5 minutes. Nothing
pushed; frozen V5.7.1 / G-final code untouched.

## What was built (every option off by default)

| # | Option (both configs) | Where | Source reused | Tests |
|---|---|---|---|---|
| 1a | `oafe_member` → member `<prep_view_family>~oafe` | `datalayer.oafe`, `enhance.member_items` | AutoGluon 1.6.3 `ArithmeticFeatureGenerator` (random selection, its constants) | `test_v6_datalayer.py`, `test_v6_enhance_core.py` |
| 1b | `catprep_member` → member `<prep_view_family>~catprep` | `datalayer.catprep` | AG 1.6.3 `OOFTargetEncodingFeatureGenerator`, `CategoricalInteractionFeatureGenerator`, `GroupByFeatureGenerator`, `SpearmanFeatureSelector` | same |
| 1c | `freq_encoding` (every categorical gets `__freq_<c>`) | `datalayer.DataLayer` | LightAutoML 0.4.2 `FreqEncoder` (unknown = 1) | same |
| 1d | `auto_typing` (numeric columns typed categorical by encoding quality) | `datalayer.autotype_*` | LightAutoML 0.4.2 `get_numeric_roles_stat`, `calc_encoding_rules`, `rule_based_roles_guess` | same |
| 1e | `probe_select`, `probe_min_cols=200` | `datalayer.probe_drop` | mljar-supervised 1.3.2 random feature + permutation importance, "version 2" drop rule | same |
| 1f | leakage | `DataLayer.fits`, spies | — | `test_no_statistic_touches_held_out_rows` (9 cases), `test_fold_statistics_never_touch_held_out_rows` (core spy) |
| 2 | `tabm_member`, `realmlp_member` (families `tabm`, `realmlp`; n ≤ 20,000) | `models/pytabkit_members.py`, `estimators.NEW_NN_FAMILIES` | pytabkit 1.7.3: official TabM model code (yandex-research/tabm) and RealMLP-TD | `test_tabm_and_realmlp_members_complete_with_own_family`, `test_strong_new_member_reaches_level2_inputs` (own label: reaches L2; labelled `mlp`: crowded out) |
| 3 | `l2_tabm` (n ≤ 20,000), `l2_catboost` | `enhance.l2_stackers` | — | `test_l2_tabm_and_catboost_stackers` |
| 4a | `best_of_family`, `bof_max_rows=5000` | `enhance.best_of_family` | H2O AutoML "best of family" (idea only) | `test_best_of_family_*` |
| 4b | `sample_first`, `sample_first_rows=30000` | `enhance.sample_first*`, both screens | FLAML sample-size growth (idea only) | `test_sample_first_*` |
| 5 | lever 8 CPU half (view grid, budget plan, view transform, Caruana aggregation) | `lanes/views.py` | Ning et al. 2026 (idea only) | `test_v6_views.py` |
| 6 | equivalence | — | — | `test_v6_enhance_equivalence.py` (base engine from git vs this branch, D0 CPU option blocks, bitwise) |

Core edits (`core/classification.py`, `core/regression.py`) are anchored insertions, each behind an option that is off
by default: extra items appended after the RSFC item, a `DataLayer` call and a view branch at the top of `prep` (after
the stacked-frame branch), the neural minimum-share test widened from `== "mlp"` to `in ("mlp", "tabm", "realmlp")`
(identical for every existing family), sample-first in the screen, extra stackers appended to the L2 list, a
best-of-family branch in selection (after the P4 cross-fit selector, before S4), and notes. `replay` refuses a fit
state with any enhancement option on (`NotImplementedError`) rather than predicting differently.

Precedence in selection: P4 `xfit_select_rows`, then `best_of_family`, then S4 `l3_select`, then Caruana.

## Departures from the sources (recorded, deliberate)

- OAFE: AutoGluon's order-3 duplicate test is a substring test on names ("flawed logic retained" in its source); here
  it uses the expression's leaves, plus a canonical key that sorts associative `+` / `×` chains.
- CatPrep: categorical interactions are target-encoded out of fold; they are not also added as raw categoricals
  (high-cardinality categoricals overfit LightGBM). Group-by: an unseen group's ratio uses the training mean.
- OOF target encoding: the smoothing prior is AG's (the mean of the per-category means of the rows a table is fitted
  on), so a fold's prior never sees its held-out rows. Found by the leakage test on the first draft, which used the
  all-training-rows mean.
- LightAutoML auto-typing: a column typed categorical is converted only up to 255 levels (HistGradientBoosting's
  limit); `ginic` sorts stably; the target encodings are Vixana's m-estimate (alpha 10) on 5 folds.
- MLJAR probe: scored by 3 inner-fold LightGBM models (200 trees) fitted on the outer fold's training rows; MLJAR uses
  each algorithm's own CV models.
- TabM: pytabkit's training loop has no wall-clock stop, so the member runs the official model code in its own loop
  (official recipe, inner 10% early stopping like the engine's other networks, MSE for regression as in the recipe).
- Best of family: the engine's Caruana instead of H2O's non-negative GLM metalearner; chosen by a two-half cross-fit
  (as S4), ties to Caruana over all.
- Sample-first: stage 2 refits the better half of the screen on 4× the rows, best first; FLAML's ECI is not used
  (one configuration per learner in the screen).

## Licences (read from the installed LICENSE / METADATA files, 2026-12-16)

| Package (version) | Licence (file read) | Use | Status |
|---|---|---|---|
| pytabkit 1.7.3 | Apache-2.0 (`pytabkit-1.7.3.dist-info/licenses/LICENSE.txt`) | dependency (already in both locks) | clean |
| TabM model code inside pytabkit | Apache-2.0 (header `License: https://github.com/yandex-research/tabm/blob/main/LICENSE`) | imported, not vendored | clean |
| rtdl_num_embeddings inside pytabkit | MIT (yandex-research/rtdl-num-embeddings) | imported | clean |
| AutoGluon features 1.6.3 | Apache-2.0 (`METADATA` License-Expression; the dist-info has no LICENSE file; the AutoGluon repo is Apache-2.0) | re-implemented, not vendored, attribution in `datalayer.py` | clean |
| LightAutoML 0.4.2 | Apache-2.0 (`lightautoml-0.4.2.dist-info/LICENSE`) | re-implemented, attribution in `datalayer.py` | clean (the plan's "check its licence file": done) |
| mljar-supervised 1.3.2 | MIT (`licenses/LICENSE`, Copyright (c) 2018 MLJAR Sp. z o.o.) | re-implemented, attribution in `datalayer.py` | clean |
| H2O-3, FLAML | Apache-2.0, MIT (project licences; ideas only, no code) | — | clean |
| tabprep repo (github.com/atschalz/tabprep) | **not verified**: no copy on this machine; the generators used are AutoGluon's | not used | do not vendor until its LICENSE file is read |
| OpenFE | **not verified** | not used | not vendored |
| regex 2026.12.10 | **Apache-2.0 AND CNRI-Python** (`METADATA`) | needed at import time by pytabkit (torchmetrics → transformers → `regex`); installed in the own venv only | **owner / reviewer**: CNRI-Python is permissive but outside the Apache/MIT/BSD list |

## Findings for the owner / reviewer

1. **`import pytabkit` fails in `v6cpu`, `v6gpu` and the system Python**: `requirements-v6-cpu.lock` and
   `requirements-v6-gpu.lock` pin pytabkit 1.7.3 and transformers 5.14.1 but not `regex`, which transformers imports
   (pytabkit → pytorch_lightning → torchmetrics → transformers). So TabM / RealMLP cells (and the existing
   `research_core_v4._RealMLP`) cannot run in the D0 venvs as locked. The D0 extension needs `regex` added to both
   locks (in copies of the venvs, then the frozen-equivalence tests there, as the version plan's risk table says), and
   the CNRI-Python part of its licence accepted.
2. The existing A2 (`levers._te`) and A2b (`levers._rsfc_encode`) encoders use the all-training-rows mean as the prior
   inside their inner folds, the small leak fixed here for the new generators. Not changed (they are D0-era code paths);
   a follow-up if those levers come back.
3. Saved predictors cannot replay any enhancement option (guarded); A2 / A2b are not replayed either and are not
   guarded (pre-existing).
4. GPU: lever 3 (Mitra-v2, TabDPT-Turbo) is spec only; lever 8's lane wiring is spec only
   (`docs/research/v6_enhancement_gpu_spec.md`); nothing ran on the GPU, so G6 equivalence was not re-run here (the lane
   file is unchanged).

## Test results

See the table at the end (filled from the guarded runs).
