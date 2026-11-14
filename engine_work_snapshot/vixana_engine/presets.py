"""The two frozen final-evaluation arms as option data.

``PRESETS["best_gpu"]`` equals ``docs/research/final_eval_options.json`` ``"vixana_g1_2@final"`` and
``PRESETS["best_cpu"]`` equals its ``"vixana_core_v5_7_1"`` block (copied from the JSON text, ``True`` /
``False`` written as ``True`` / ``False``), except that ``portfolio_file`` names the packaged portfolio
(``portfolio.PORTFOLIO_FILE`` = ``"v5_2_portfolio.json"``) instead of the repository path; both resolve to the
same bytes. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
 "best_gpu": {
  "core_g1": {
   "prep": {
    "text": True,
    "dates": True,
    "clean": True,
    "numtext_min_unique": 10,
    "text_fit_rows": 10000,
    "text_folds": 3,
    "text_max_iter": 300,
    "text_char_min": 3,
    "fast_dates": True,
    "text_char_max_rows": 20000
   },
   "regression": {
    "portfolio_file": "v5_2_portfolio.json",
    "lodo": False,
    "surrogate_candidates": True,
    "hgb_target_encoding": True,
    "stack": True,
    "focus": True,
    "knn": True,
    "xgboost": True,
    "neural": True,
    "deep_bag": True,
    "soft_budget_factor": 1.2,
    "screen": True,
    "focus_cv_max_rows": 30000,
    "neural_bag_only": True,
    "stack_lightgbm_min_rows": 5000,
    "screen_surrogates": True,
    "snap_lattice": True
   },
   "classification": {
    "portfolio_file": "v5_2_portfolio.json",
    "lodo": False,
    "surrogate_candidates": True,
    "hgb_target_encoding": True,
    "stack": True,
    "focus": True,
    "knn": True,
    "xgboost": True,
    "neural": True,
    "deep_bag": True,
    "soft_budget_factor": 1.2,
    "screen": True,
    "focus_cv_max_rows": 30000,
    "neural_bag_only": True,
    "stack_lightgbm_min_rows": 5000,
    "screen_surrogates": True,
    "l2": True,
    "lgb_xt": True,
    "bag_only": True,
    "repeat_cv": False,
    "l1_fraction": 0.6,
    "l2_end": 0.97,
    "screen_fraction": 0.15,
    "neural_priority": 0.5,
    "icl": False
   },
   "prep_regression": {
    "text": False
   },
   "gpu": {
    "gpu_members": [
     "kumo"
    ]
   }
  },
  "small_rows": 400,
  "small_prior": 1.0,
  "nn_fix": False,
  "lane_guard": "rows",
  "small_tabicl_rows": 0
 },
 "best_cpu": {
  "core_v5_7": {
   "prep": {
    "text": True,
    "dates": True,
    "clean": True,
    "numtext_min_unique": 10,
    "text_fit_rows": 10000,
    "text_folds": 3,
    "text_max_iter": 300,
    "text_char_min": 3,
    "fast_dates": True,
    "text_char_max_rows": 20000
   },
   "regression": {
    "portfolio_file": "v5_2_portfolio.json",
    "lodo": False,
    "surrogate_candidates": True,
    "hgb_target_encoding": True,
    "stack": True,
    "focus": True,
    "knn": True,
    "xgboost": True,
    "neural": True,
    "deep_bag": True,
    "soft_budget_factor": 1.2,
    "screen": True,
    "focus_cv_max_rows": 30000,
    "neural_bag_only": True,
    "stack_lightgbm_min_rows": 5000,
    "screen_surrogates": True,
    "snap_lattice": True
   },
   "classification": {
    "portfolio_file": "v5_2_portfolio.json",
    "lodo": False,
    "surrogate_candidates": True,
    "hgb_target_encoding": True,
    "stack": True,
    "focus": True,
    "knn": True,
    "xgboost": True,
    "neural": True,
    "deep_bag": True,
    "soft_budget_factor": 1.2,
    "screen": True,
    "focus_cv_max_rows": 30000,
    "neural_bag_only": True,
    "stack_lightgbm_min_rows": 5000,
    "screen_surrogates": True,
    "l2": True,
    "lgb_xt": True,
    "bag_only": True,
    "repeat_cv": False,
    "l1_fraction": 0.6,
    "l2_end": 0.97,
    "screen_fraction": 0.15,
    "neural_priority": 0.5,
    "icl": True
   },
   "prep_regression": {
    "text": False
   }
  },
  "small_rows": 400,
  "small_prior": 1
 },
}
