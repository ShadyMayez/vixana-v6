"""Run configuration and result dataclasses.

- ``ClassificationConfig`` = ``research_core_v5_5_1.CoreV551Config`` + the G1 lane fields of
  ``research_core_g1_classification.CoreG1ClassificationConfig`` (same fields, order and defaults, flattened).
- ``RegressionConfig`` = ``research_core_v5_7.CoreV57Config`` + the G1 lane fields of
  ``research_core_g1_regression.CoreG1RegressionConfig`` (flattened likewise).
- ``Candidate`` = ``research_core_v5.V5Candidate`` + ``research_core_v5_1.V51Candidate`` (fields in the same
  order, so ``asdict`` is unchanged).
- ``CoreResult`` = ``CoreV551Result`` / ``CoreV57Result`` (identical field lists).

``gpu_members=()`` (the default) switches the GPU lane off; the run is then the CPU parent's run.
``GPU_FIELDS`` names the lane fields, which the frozen CPU arm's configs do not have.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .core.common import FOCUS_CV_MAX_ROWS, SCREEN_FRACTION
from .models.estimators import LEARNERS

GPU_FIELDS = ("gpu_members", "gpu_share", "gpu_estimators", "gpu_context_rows", "gpu_max_features",
              "lane_watchdog_coef", "lane_status")  # V6.0: lane backstops (docs/research/vixana_core_v6_0_spec.md §4)
# V6.0 (spec §6): fields stripped from a config record while they hold their default, so the frozen arms' records
# stay unchanged.
# V6.0 enhancements (docs/research/vixana_v6_enhancement_plan.md, enhance.py): stripped likewise at their defaults.
ENHANCEMENT_FIELDS = ("oafe_member", "catprep_member", "prep_view_family", "auto_typing", "freq_encoding",
                      "probe_select", "probe_min_cols", "tabm_member", "realmlp_member", "l2_tabm", "l2_catboost",
                      "best_of_family", "bof_max_rows", "sample_first", "sample_first_rows")
V6_FIELDS = ("policy_mode", "policy_models", "cap_mb", "receipts", "member_plan", "drop_priority", "plan_override",
             "lane_final", "lane_watchdog_coef", "lane_status") + ENHANCEMENT_FIELDS


class TaskType(str, Enum):
    """The task types the cores receive (mirrors ``backend/automl/v6/contracts.TaskType``, not imported; the same
    strings as ``tools/research/dev_suite.py:74``). The copied cores still compare plain strings."""

    BINARY = "BINARY"
    MULTICLASS = "MULTICLASS"
    REGRESSION = "REGRESSION"


def normalise_task_type(value: Any) -> str:
    """``TaskType`` member or one of its exact strings -> that string; anything else raises ``ValueError``."""
    if isinstance(value, TaskType):
        return value.value
    if isinstance(value, str) and value in {t.value for t in TaskType}:
        return value
    raise ValueError(f"task type must be one of {[t.value for t in TaskType]}, got {value!r}")


@dataclass
class Candidate:
    learner: str
    status: str = "NOT_RUN"
    score: float | None = None
    seconds: float = 0.0
    fold_seconds: float = 0.0
    iterations: int | None = None
    final_mode: str | None = None     # "refit" | "bag"
    failure: str | None = None
    cv_repeats: int = 0
    seeds: int = 0


@dataclass
class CoreResult:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    selection_scheme: str
    candidates: list[Candidate]
    ensemble_weights: dict[str, float]
    ensemble_selection_score: float | None
    temperature: float | None
    best_single: str | None
    eval_row_ids: tuple[str, ...]
    eval_predictions: list[list[float]] | None
    wall_seconds: float = 0.0
    peak_rss_bytes: int = 0
    status: str = "FAILED"
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ClassificationConfig:
    learners: tuple[str, ...] = LEARNERS
    cv_folds: int = 5
    cv_max_rows: int = 30000
    ensemble_rounds: int = 25
    refit: bool = True
    calibrate: bool = True
    time_budget_seconds: float | None = None
    cv_fraction: float = 0.7
    fit_cap_fraction: float = 0.2
    extra_seeds: int = 2
    repeat_cv: bool = True
    log_target: bool = True
    surrogate_loss: bool = False                 # A
    portfolio: tuple[dict, ...] = ()             # B: ({"name", "family", "params"}, ...)
    small_data_cv_repeats: int = 2               # C
    surrogate_candidates: bool = False           # A′
    feature_prep: bool = False                   # F
    hgb_target_encoding: bool = False            # F′
    stack: bool = False                          # V5.3 S
    focus: bool = False                          # V5.3 T
    knn: bool = False                            # V5.3 K
    xgboost: bool = False                        # V5.3 X
    neural: bool = False                         # V5.3 N
    deep_bag: bool = False                       # V5.3 D
    soft_budget_factor: float = 1.0              # V5.3 O
    screen: bool = False                         # V5.3 T2
    focus_cv_max_rows: int = FOCUS_CV_MAX_ROWS   # V5.3.1: CV (not holdout) up to this many rows under focus
    neural_bag_only: bool = False                # V5.3.1: neural members use their fold models, never a refit
    stack_lightgbm_min_rows: int = 0             # V5.3.1: stack~lightgbm only from this many rows
    screen_surrogates: bool = False              # V5.3.1: A′ squared-error variants join the screen
    multiclass_focus: bool = False               # V5.3.2: multiclass drops XGBoost/Extra Trees/RF, adds a wide MLP
    member_temperature: bool = False             # V5.3.2: log loss: each member calibrated before selection
    nn_holdout: bool = False                     # V5.3.3 (max4): multiclass TabM-style net, one fit, holdout blend
    nn_share: float = 0.3                        # V5.3.3: wall share of the budget for that fit
    neural_members: int = 0                      # V5.3.3 (max4): >0 = CV'd network uses RealMLP prep + TabM members
    neural_folds: int = 0                        # max4: >0 = the network uses its own k-fold OOF split
    neural_priority: float = 0.0                 # max4: >0 = network CV'd first after the screen with this share
    l2: bool = False                             # V5.4 H1: second level on features + level-1 OOF
    l1_fraction: float = 0.55                    # V5.4 H3: level 1 (screen + CV) ends here when l2 is on
    l2_end: float = 0.85                         # V5.4 H3: level 2 ends here
    lgb_xt: bool = False                         # V5.4 H2: LightGBM extra-trees default in the screen
    icl: bool = False                            # V5.5 I1: TabICL holdout blend (classification)
    icl_share: float = 0.75                      # V5.5 I1: maximum projected share of the budget
    l1_min_share: float = 0.15                   # V5.5.1 R3: level-1 time kept after TabICL
    bag_only: bool = False                       # V5.4: every member predicts with its fold models (no refit/seeds)
    screen_fraction: float = SCREEN_FRACTION     # V5.4: share of the (remaining) budget for the screen
    gpu_members: tuple[str, ...] = ()            # G1: GPU lane members (kumo, tabicl, tabdpt, nori); () = parent
    gpu_share: float = 0.6                       # G1: the lane's results are collected at this share of the budget
    gpu_estimators: int = 4                      # G1: ensemble members per FM prediction
    gpu_context_rows: int = 0                    # G1: context cap; 0 = by GPU memory
    gpu_max_features: int = 300                  # G1: columns above this are cut by LightGBM gain for the FMs
    # compressed-cycle levers (levers.py; best_next presets). All off = the frozen run, unchanged.
    fill_budget: bool = False                    # P1: repeated-CV bagging rounds until fill_end of the budget
    fill_end: float = 0.85                       # P1: share of the core's own budget (no soft factor) to fill to
    fill_max_repeats: int = 20                   # P1: at most this many CV repeats per member
    early_stop_tol: float = 0.0                  # P3a: >0 = drop a level-1 candidate trailing the best by this share
    early_stop_min_rows: int = 10000             # P3a: only on tables with at least this many training rows
    xfit_select_rows: int = 0                    # P4: >0 = cross-fitted selector below this many training rows
    mlp_scaled_batch: bool = False               # queued network fix: batch from the row count (16-256)
    prep_members: bool = False                   # A2: prep feature members (LightGBM on fold-fitted features)
    prep_min_rows: int = 1000                    # A2: only from this many training rows
    # stacking-cycle levers (stacking_cycle_levers.md). All off = the frozen run, unchanged.
    rsfc_members: bool = False                   # A2b: LightGBM member on RSFC features (fold-fitted)
    l3_select: bool = False                      # S4: final selection over L1 and L1+L2 with a cross-fit guard
    l2_inputs: str = ""                          # S2: "" = frozen top-6/2-per-family; "ag" = AutoGluon cap; "all"
    l2_regularised: bool = False                 # S3: adds the regularised LightGBM stacker l2~lgbreg
    # V6.0 (docs/research/vixana_core_v6_0_spec.md). All defaults = the frozen run, unchanged.
    policy_mode: str = "off"                     # "off" | "prior" | "learned"
    policy_models: str = ""                      # pinned cost/gain model file (artifacts/v6_models/<sha>.json)
    cap_mb: int = 0                              # memory cap the policy plans against (0 = none)
    receipts: bool = False                       # write v6_receipt.json (receipts.py)
    member_plan: tuple[str, ...] | None = None   # allowed member names or families; None = all (frozen)
    drop_priority: bool = False                  # drop the unscreened priority network
    plan_override: dict | None = None            # D0 grid / tests: force a plan in any mode
    lane_final: str = "ensemble"                 # "ensemble" | "alone" (best lane member alone)
    lane_watchdog_coef: tuple[float, float] | None = None  # lane RSS baseline a + b*rows*cols (bytes); None = off
    lane_status: bool = False                    # collect polls and reports lane exit status
    # V6.0 enhancements (docs/research/vixana_v6_enhancement_plan.md; enhance.py). All defaults = the run above.
    oafe_member: bool = False                    # <prep_view_family>~oafe on fold-fitted OAFE features (TabPrep)
    catprep_member: bool = False                 # <prep_view_family>~catprep on fold-fitted CatPrep features
    prep_view_family: str = "lightgbm"           # the learner of the two view members
    auto_typing: bool = False                    # LightAutoML: numeric columns typed categorical by encoding quality
    freq_encoding: bool = False                  # LightAutoML: frequency column for every categorical
    probe_select: bool = False                   # MLJAR: random-probe feature selection
    probe_min_cols: int = 200                    # ... only from this many columns (wide tables)
    tabm_member: bool = False                    # TabM (official model code via pytabkit), family "tabm"
    realmlp_member: bool = False                 # RealMLP-TD (pytabkit), family "realmlp"
    l2_tabm: bool = False                        # level-2 TabM stacker with the original features (n <= 20,000)
    l2_catboost: bool = False                    # level-2 CatBoost stacker with the original features
    best_of_family: bool = False                 # H2O best-of-family blend as a cross-fitted safety choice
    bof_max_rows: int = 5000                     # ... on tables up to this many training rows
    sample_first: bool = False                   # FLAML sample-first: a second, larger screening stage
    sample_first_rows: int = 30000               # ... on tables above this many training rows


@dataclass(frozen=True)
class RegressionConfig:
    learners: tuple[str, ...] = LEARNERS
    cv_folds: int = 5
    cv_max_rows: int = 30000
    ensemble_rounds: int = 25
    refit: bool = True
    calibrate: bool = True
    time_budget_seconds: float | None = None
    cv_fraction: float = 0.7
    fit_cap_fraction: float = 0.2
    extra_seeds: int = 2
    repeat_cv: bool = True
    log_target: bool = True
    snap_lattice: bool = False                   # V5.7 C
    surrogate_loss: bool = False                 # A
    portfolio: tuple[dict, ...] = ()             # B: ({"name", "family", "params"}, ...)
    small_data_cv_repeats: int = 2               # C
    surrogate_candidates: bool = False           # A′
    feature_prep: bool = False                   # F
    hgb_target_encoding: bool = False            # F′
    stack: bool = False                          # V5.3 S
    focus: bool = False                          # V5.3 T
    knn: bool = False                            # V5.3 K
    xgboost: bool = False                        # V5.3 X
    neural: bool = False                         # V5.3 N
    deep_bag: bool = False                       # V5.3 D
    soft_budget_factor: float = 1.0              # V5.3 O
    screen: bool = False                         # V5.3 T2
    focus_cv_max_rows: int = FOCUS_CV_MAX_ROWS   # V5.3.1: CV (not holdout) up to this many rows under focus
    neural_bag_only: bool = False                # V5.3.1: neural members use their fold models, never a refit
    stack_lightgbm_min_rows: int = 0             # V5.3.1: stack~lightgbm only from this many rows
    screen_surrogates: bool = False              # V5.3.1: A′ squared-error variants join the screen
    multiclass_focus: bool = False               # V5.3.2: multiclass drops XGBoost/Extra Trees/RF, adds a wide MLP
    member_temperature: bool = False             # V5.3.2: log loss: each member calibrated before selection
    nn_holdout: bool = False                     # V5.3.3 (max4): multiclass TabM-style net, one fit, holdout blend
    nn_share: float = 0.3                        # V5.3.3: wall share of the budget for that fit
    neural_members: int = 0                      # V5.3.3 (max4): >0 = CV'd network uses RealMLP prep + TabM members
    neural_folds: int = 0                        # max4: >0 = the network uses its own k-fold OOF split
    neural_priority: float = 0.0                 # max4: >0 = network CV'd first after the screen with this share
    gpu_members: tuple[str, ...] = ()            # G1: GPU lane members (kumo, tabicl, tabdpt, nori); () = parent
    gpu_share: float = 0.6                       # G1: the lane's results are collected at this share of the budget
    gpu_estimators: int = 4                      # G1: ensemble members per FM prediction
    gpu_context_rows: int = 0                    # G1: context cap; 0 = by GPU memory
    gpu_max_features: int = 300                  # G1: columns above this are cut by LightGBM gain for the FMs
    # compressed-cycle levers (levers.py; best_next presets). All off = the frozen run, unchanged.
    fill_budget: bool = False                    # P1: repeated-CV bagging rounds until fill_end of the budget
    fill_end: float = 0.85                       # P1: share of the core's own budget (no soft factor) to fill to
    fill_max_repeats: int = 20                   # P1: at most this many CV repeats per member
    early_stop_tol: float = 0.0                  # P3a: >0 = drop a level-1 candidate trailing the best by this share
    early_stop_min_rows: int = 10000             # P3a: only on tables with at least this many training rows
    xfit_select_rows: int = 0                    # P4: >0 = cross-fitted selector below this many training rows
    mlp_scaled_batch: bool = False               # queued network fix: batch from the row count (16-256)
    prep_members: bool = False                   # A2: prep feature members (LightGBM on fold-fitted features)
    prep_min_rows: int = 1000                    # A2: only from this many training rows
    # stacking-cycle levers (stacking_cycle_levers.md). All off = the frozen run, unchanged.
    rsfc_members: bool = False                   # A2b: LightGBM member on RSFC features (fold-fitted)
    l3_select: bool = False                      # S4: final selection over L1 and L1+L2 with a cross-fit guard
    l2_inputs: str = ""                          # S2: "" = frozen top-6/2-per-family; "ag" = AutoGluon cap; "all"
    l2_regularised: bool = False                 # S3: adds the regularised LightGBM stacker l2~lgbreg
    regression_l2: bool = False                  # S5: AutoGluon-style L2 block replaces stack~* for regression
    l1_fraction: float = 0.6                     # S5: level 1 ends here when regression_l2 is on
    l2_end: float = 0.97                         # S5: level 2 ends here when regression_l2 is on
    # V6.0 (docs/research/vixana_core_v6_0_spec.md). All defaults = the frozen run, unchanged.
    policy_mode: str = "off"                     # "off" | "prior" | "learned"
    policy_models: str = ""                      # pinned cost/gain model file (artifacts/v6_models/<sha>.json)
    cap_mb: int = 0                              # memory cap the policy plans against (0 = none)
    receipts: bool = False                       # write v6_receipt.json (receipts.py)
    member_plan: tuple[str, ...] | None = None   # allowed member names or families; None = all (frozen)
    drop_priority: bool = False                  # drop the unscreened priority network
    plan_override: dict | None = None            # D0 grid / tests: force a plan in any mode
    lane_final: str = "ensemble"                 # "ensemble" | "alone" (best lane member alone)
    lane_watchdog_coef: tuple[float, float] | None = None  # lane RSS baseline a + b*rows*cols (bytes); None = off
    lane_status: bool = False                    # collect polls and reports lane exit status
    # V6.0 enhancements (docs/research/vixana_v6_enhancement_plan.md; enhance.py). All defaults = the run above.
    oafe_member: bool = False                    # <prep_view_family>~oafe on fold-fitted OAFE features (TabPrep)
    catprep_member: bool = False                 # <prep_view_family>~catprep on fold-fitted CatPrep features
    prep_view_family: str = "lightgbm"           # the learner of the two view members
    auto_typing: bool = False                    # LightAutoML: numeric columns typed categorical by encoding quality
    freq_encoding: bool = False                  # LightAutoML: frequency column for every categorical
    probe_select: bool = False                   # MLJAR: random-probe feature selection
    probe_min_cols: int = 200                    # ... only from this many columns (wide tables)
    tabm_member: bool = False                    # TabM (official model code via pytabkit), family "tabm"
    realmlp_member: bool = False                 # RealMLP-TD (pytabkit), family "realmlp"
    l2_tabm: bool = False                        # level-2 TabM stacker with the original features (n <= 20,000)
    l2_catboost: bool = False                    # level-2 CatBoost stacker with the original features
    best_of_family: bool = False                 # H2O best-of-family blend as a cross-fitted safety choice
    bof_max_rows: int = 5000                     # ... on tables up to this many training rows
    sample_first: bool = False                   # FLAML sample-first: a second, larger screening stage
    sample_first_rows: int = 30000               # ... on tables above this many training rows
