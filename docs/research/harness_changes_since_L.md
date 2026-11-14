# Harness changes since the Stage L freeze (reviewer B3a)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. The Stage L freeze (`core_g1_2_freeze.json`, `core_v5_7_3_freeze.json`)
was written 2026-11-04 at 10:45 local time (08:45Z).

**Source.** Every Edit/Write tool call on these files, and every Bash patch that names them, in this project's
session transcripts after 07:30Z on 11-04. The search covered all three files. Other sessions cannot write into this
worktree, because a hook blocks writes across worktrees. The files are untracked in git, so the transcripts are the
only history.

**Call paths.** The frozen final-evaluation arms run through:
- `run_vixana_g1_2` with the `@final` options, which calls `run_vixana_g1_1`, `run_vixana_g1` and `_frames`;
- `run_vixana_core_v5_7_1`;
- `run_autogluon` (category and raw arms), which also uses `_frames`;
- the drivers: `dev_suite.run`, `run_fold.execute_isolated` and `score_output`;
- the splits: `vs_ag.make_splits` (XL) and `gpu_unseen.splits` (reserve).

| # | Time (local) | File | Change | On a frozen-arm path? | Why behaviour is unchanged for the frozen arms |
|---|---|---|---|---|---|
| 1 | 11-04 18:56 | systems.py | T10: new `_with_units`, `run_vixana_core_v5_7_5`, and a `SYSTEMS` entry | No | New functions; called only by v5_7_5 and by v5_8 with `units` set. |
| 2 | 11-04 18:56 | run_fold.py | `COMPARATOR_NAMES["vixana_core_v5_7_5"]` added | No | Dict addition. Existing keys and their seed lineage are untouched. |
| 3 | 11-04 19:20 | systems.py | T11: new `_regression_et_defaults` (a scope over `_estimator`) and `run_vixana_core_v5_7_6` | No | The scope patches only inside v5_7_6 and v5_8 with `et_defaults`, and restores on exit. |
| 4 | 11-04 19:20 | run_fold.py | `COMPARATOR_NAMES["vixana_core_v5_7_6"]` | No | Dict addition. |
| 5 | 11-04 20:13 | systems.py | T9: new `FE_ITEM`, `FE_MAX_FEATURES`, class `FeLightGBM`, `_fe_candidate` (a scope over `_plumb`/`build_estimator`/`_fit3`/`_pred3` and `portfolio.resolve`), and `run_vixana_core_v5_8` | No | Module-level definitions only. Patching happens only inside v5_8 with `fe`, and is restored on exit. |
| 6 | 11-04 20:13 | run_fold.py | `COMPARATOR_NAMES["vixana_core_v5_8"]` | No | Dict addition. |
| 7 | 11-04 20:24 | systems.py | `_has_text` (T9 trigger), with a local numpy import | No | Called only by v5_8. |
| 8 | 11-04 20:49 | systems.py | T12: `_subsample_folds` (a scope over sklearn `KFold`/`StratifiedKFold`), `_t12_routes`, `run_vixana_t12` | No | The sklearn patch is active only inside `run_vixana_t12` arm d, and is restored on exit. |
| 9 | 11-04 20:49 | run_fold.py | `COMPARATOR_NAMES["vixana_t12"]` | No | Dict addition. |
| 10 | 11-04 20:51-20:52 | systems.py | T12: `_subsample_refit_guard` (a scope over `_fit3`), intercept counters, a stacked-fit unit check | No | Only inside `run_vixana_t12` arm d. |
| 11 | 11-04 22:11, 22:14 | systems.py | `_t12_routes` arm c `refit` and arm d `bag_only` | No | Only builds options for T12 arms. |
| 12 | 11-04 22:19 | vs_ag.py | `make_splits`: Amendment 5 missing-target drop after the split, plus a sidecar record | **Yes (XL)** | When no target is missing (`bad.any()` False), it returns `[folds[f] for f in s["folds"]]` exactly as before; this was checked on USPS. Only XL 43429 changes, as Amendment 5 registers, and it changes for every system alike. The reserve uses `gpu_unseen.splits`, which was not edited. |
| 13 | 11-04 22:22 | vs_ag.py | New `missing_target_check`, called from `_gate_main` | No (analysis only) | Reads receipts. It does not run systems. |
| 14 | 11-05 00:22 | vs_ag.py | New `g_route_check` | No (analysis only) | Reads child outputs. |
| 15 | 11-05 06:33 | dev_suite.py | `load_dev`: if positive is None, the metric is roc_auc and there are 2 classes, then positive = sorted-last class | **Driver: yes; branch: no** | Every final-evaluation cell passes an explicit positive: the reserve from the Amendment 6 table, XL from `vs_ag.specs` (MINORITY). So the new branch never runs. `vs_ag.specs` calls `load_dev(did, ("roc_auc", None))` only to read the targets; the positive it gets back is not used. |
| 16 | 11-05 14:2x | sys_check.py | `xl_order(names, systems)`, `--label`, `--only` for gen_xl | No | The final evaluation imports only `_meminfo`, `_clean_tmp`, `_release_parent_memory` and `SWAP_OUT_MAX_PAGES` from it. The 14:2x edit did not touch them. (`_release_parent_memory` and `parent_rss_kb` were added at 06:35 for the gen_xl stall: gc + malloc_trim in the parent, which never touches a system's child process.) |

**Not found after the L freeze, but on a frozen path:**
- `run_autogluon`'s `ag_raw_strings` branch and `special_features` were added on 11-02 (before L). Stage L's
  AutoGluon receipts already carry `raw_strings: false` and `special_features`.
- `run_vixana_g1_2` (nn_fix / lane_guard / small_tabicl_rows), `run_vixana_g1_1`, `run_vixana_core_v5_7_1`, `_frames`
  and `run_fold.execute_isolated` / `score_output` had no edits after 08:45Z on 11-04.

**`vs_ag.VERSIONS`** (analysis only): XL still names G1.2 / V5.7.3. The final evaluation does not use it:
`final_eval.analyze` takes S/M/L from `vs_ag.gate` as registered and computes XL and the reserve with the frozen
`@final` / V5.7.1 keys.

**Behavioural check (B3b).** `artifacts/research_runs/identity_check_since_L/` re-runs Stage S 40705 tokyo1 and
47063 LimeSoda, fold 0, 300 s, with the same slot seeds, for G-final, V5.7.1 and autogluon163. They are compared
with the Stage S receipts (G-final against G1.1, whose code differs only by the row guard) in `comparison.json`. It
runs after the G smoke, never concurrently with it.

**Current shas.** `core_g1_final_freeze.json` and `core_v5_7_1_final_freeze.json` record the current sha256 of every
source on the path, plus the list of harness files changed since the base freeze (B3c).
