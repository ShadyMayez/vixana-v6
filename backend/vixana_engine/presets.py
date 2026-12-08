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


# ------------------------------------------------------------------ compressed cycle (compressed_cycle_levers.md)
# G-next / CPU-next: the frozen arms plus the seven levers, opt-in only ("best_next"). The frozen presets above are
# unchanged; these are built from them, so every unlisted option is the frozen value.
NEXT_LEVERS: dict[str, Any] = {
    "fill_budget": True,       # P1
    "fill_end": 0.85,          # P1
    "early_stop_tol": 0.10,    # P3a (forgiving: 10% relative)
    "early_stop_min_rows": 10000,  # P3a: large tables only
    "xfit_select_rows": 1000,  # P4
    "mlp_scaled_batch": True,  # queued network fix
    "prep_members": True,      # A2
    "prep_min_rows": 1000,     # A2
}


def _next(frozen: str, key: str, extra: dict[str, Any]) -> dict[str, Any]:
    import copy
    out = copy.deepcopy(PRESETS[frozen])
    for route in ("classification", "regression"):
        out[key][route] = {**out[key][route], **NEXT_LEVERS}
    out.update(extra)
    return out


PRESETS["next_gpu"] = _next("best_gpu", "core_g1", {
    "small_tabicl_rows": 1000,   # queued: lane TabICLv2 below 1,000 training rows
    "nn_tabm_rows": 5000,        # queued network fix: TabM-style net below 5,000 training rows
    "kumo_medium_rows": 5000,    # A1: Kumo-Medium (falls back to Small) up to 5,000 rows, if projected to fit
    "gpu_gbm_rows": 10000,       # P2: GPU XGBoost and CatBoost lane members above 10,000 rows
})
PRESETS["next_gpu"]["core_g1"]["gpu"] = {**PRESETS["next_gpu"]["core_g1"]["gpu"], "gpu_share": 0.7}  # P2
PRESETS["next_cpu"] = _next("best_cpu", "core_v5_7", {"nn_tabm_rows": 5000})


# ------------------------------------------------------------------ stacking cycle (stacking_cycle_levers.md)
# Round-1 arms on the CPU line: frozen best_cpu plus one lever group each. P1, A1, A2, P3a and P2 stay off.
STACK_ARMS: dict[str, dict[str, Any]] = {
    "stack_r_cpu": {"rsfc_members": True},                                         # arm R: A2b
    "stack_l_cpu": {"l3_select": True, "l2_inputs": "ag", "l2_regularised": True,  # arm L: S4 + S2 ag + S3 + S5
                    "regression_l2": True},
    "stack_la_cpu": {"l3_select": True, "l2_inputs": "all", "l2_regularised": True,  # arm La: L with S2 "all"
                     "regression_l2": True},
}


def _stack(frozen: str, key: str, levers: dict[str, Any]) -> dict[str, Any]:
    import copy
    out = copy.deepcopy(PRESETS[frozen])
    for route in ("classification", "regression"):
        lv = {k: v for k, v in levers.items() if route == "regression" or k != "regression_l2"}
        out[key][route] = {**out[key][route], **lv}
    return out


for _name, _levers in STACK_ARMS.items():
    PRESETS[_name] = _stack("best_cpu", "core_v5_7", _levers)


# V6.0 (docs/research/vixana_core_v6_0_spec.md §6): the frozen arms at T = B (soft_budget_factor 1.0, the v2_fair_v1
# "@tb" definition) plus the V6 switches. "_off" runs the frozen plan; "_on" the learned policy; "_prior" the
# analytic prior only (H5). Receipts on in every V6 arm; lane backstops on in every G arm (watchdog coefficients
# are set from D0; None = watchdog off).
V6_ARMS: dict[str, tuple[str, str, str]] = {  # name -> (frozen preset, route key, policy mode)
    "v6_0_cpu_on": ("best_cpu", "core_v5_7", "learned"),
    "v6_0_cpu_off": ("best_cpu", "core_v5_7", "off"),
    "v6_0_gpu_on": ("best_gpu", "core_g1", "learned"),
    "v6_0_gpu_off": ("best_gpu", "core_g1", "off"),
    "v6_0_gpu_prior": ("best_gpu", "core_g1", "prior"),
}


def _v6(frozen: str, key: str, mode: str) -> dict[str, Any]:
    import copy
    out = copy.deepcopy(PRESETS[frozen])
    for route in ("classification", "regression"):
        out[key][route] = {**out[key][route], "soft_budget_factor": 1.0, "receipts": True, "policy_mode": mode}
    if "gpu" in out[key]:
        out[key]["gpu"] = {**out[key]["gpu"], "lane_status": True, "lane_watchdog_coef": None}
    return out


for _name, (_frozen, _key, _mode) in V6_ARMS.items():
    PRESETS[_name] = _v6(_frozen, _key, _mode)
