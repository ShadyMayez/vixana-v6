"""RESEARCH_ONLY Core V5.6: Core V5.5.1 plus non-tree input preparation, TabPrep-lite and an optional GPU
(``docs/research/v5_6_feature_engineering_plan.md``; table preparation runs before this module, in
``research_prep_v5_6.py``). Both tasks use this module: regression with the ``@max2`` settings.

- N1 ``missing_flags``: linear, KNN and neural inputs get a 0/1 column per numeric column with missing values.
- N2 ``te_levels``: in linear, KNN and neural inputs, categoricals with more than this many levels become
  out-of-fold target means instead of one-hot columns (0 = off).
- P ``tabprep``: an extra screened LightGBM (``lightgbm#fe``) whose inputs add, for the 8 numeric columns with
  the highest gain in the screen's LightGBM fit, every pairwise ratio, product, difference and sum; crosses of
  up to 3 categoricals; and, for the first categorical, the per-level mean of the top 4 numerics and each row's
  deviation from it (all target-free, fitted on the training rows of each fold).
- G ``device``: "cuda" runs TabICL (with ``icl_estimators`` members), the neural networks and XGBoost on the
  GPU when one is available; everything else stays on CPU.

V5.5.1 description follows.

RESEARCH_ONLY Core V5.5.1: Core V5.5 with three robustness fixes (``docs/research/v5_5_preregistration.md``
Amendment 3; regression is routed to the V5.3 ``@max2`` path by the harness).

- R1: if no level-1 candidate completes but TabICL did, its predictions are returned instead of failing.
- R2: TabICL's projected time adds the quadratic term (context rows x predicted rows) measured on V5.5 runs.
- R3: after TabICL, level 1 keeps at least ``l1_min_share`` of the budget (never past the soft deadline).
- R4: TabICL stops between prediction chunks once it passes ``ICL_HARD_FACTOR`` x its projected share of the
  budget; the run then continues without it.

V5.5 description follows.

- ``icl`` (I1): TabICLv2 (BSD-3-Clause checkpoint, CPU, local file only) predicts a stratified 20% holdout
  from the other 80% and the evaluation rows from all training rows; one mixing weight with the calibrated
  ensemble is fitted on the holdout. Skipped when its projected time exceeds ``icl_share`` of the budget.

V5.4 description follows.

- ``l2`` (H1/H3): after level 1, neural, LightGBM-XT and linear stackers on the original features plus the
  out-of-fold predictions of the best level-1 candidates, cross-validated on the same folds and predicting
  with their fold models; level 1 ends at ``l1_fraction`` and level 2 at ``l2_end`` of the budget.
- ``lgb_xt`` (H2): LightGBM with ``extra_trees`` joins the screen.

V5.3 description follows.

- ``stack`` (S): second-level candidates on the out-of-fold predictions of the best first-level candidates.
- ``focus`` (T): 3-fold CV (and CV up to 100,000 rows) above 5,000 rows; portfolio items only for families
  whose first-pass default ranks in the top three.
- ``knn`` (K): k-nearest-neighbour candidates on the linear model's input view.
- ``xgboost`` (X): an XGBoost candidate (hist trees, native categoricals, early stopping, wall cap).
- ``neural`` (N): a compact PyTorch MLP candidate (CPU, wall-capped per epoch, inner early stopping),
  n ≤ 20,000 rows.
- ``deep_bag`` (D): 8-fold CV for n ≤ 5,000 rows, and each final member also averages its bagged
  fold models with its full-data refits.
- ``screen`` (T2): every default family (with X, N, K) is first fit once on one fold; full CV then runs in
  screening order, each candidate getting half of the remaining CV phase, so the strong learners train to
  convergence and weak ones are dropped.
- ``soft_budget_factor`` (O): internal time budget = factor × framework budget (AutoGluon-style soft
  limit; the factor is fixed in advance, not adapted per dataset).

V5.2 toggles, unchanged: ``CoreV55Config()`` reproduces the frozen V5.1 configuration (fair_share_capped schedule, 2 extra refit
seeds, log target, second CV repetition). Candidates (``docs/research/v5_2_preregistration.md``):

- ``surrogate_loss`` (A): regression scored by MAE trains the gradient-boosted learners on squared error
  and uses MAE only for early stopping and selection.
- ``portfolio`` (B): learned configurations (``tools/research/portfolio.py``) run after the first pass
  while the budget allows and join ensemble selection, repeated CV and refit like any other candidate.
  Adds a Random Forest family, which shares Extra Trees' input view and chunked growth.
- ``small_data_cv_repeats`` (C): up to this many CV repetitions when n ≤ 5,000 rows.
- ``surrogate_candidates`` (A′): for regression scored by MAE, squared-error variants of the boosted
  learners (``family~l2``) join as extra candidates after the first pass; ensemble selection decides.
- ``feature_prep`` (F): missing-value indicator columns for linear, Extra Trees and Random Forest inputs (F1);
  categoricals with more than 32 training levels get out-of-fold target encoding for every learner except
  CatBoost (F2). Both are fit on each training set only (per CV fold, per refit).
- ``hgb_target_encoding`` (F′): only HistGradientBoosting, and only categoricals with more than 255 levels
  (which it cannot fit), get the F2 encoding.

The frozen V5.1 module is not modified; V5.2 reuses its fitting primitives.
"""

from __future__ import annotations

import math
import resource
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from .research_core_v2 import _caruana, _frame, _Metric
from .research_core_v4 import _apply_temperature, _temperature
from .research_core_v5 import LEARNERS, _estimator, _pred
from .research_core_v5_1 import CHEAP_FIRST, V51Candidate, _fit_capped

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V5_6_IDENTITY = "V6_CORE_V5_6_RESEARCH_CANDIDATE/1"
SMALL_ROWS = 5000
SURROGATE_FAMILIES = ("lightgbm", "catboost", "hist_gradient_boosting")
HIGH_CARDINALITY = 32
HGB_MAX_LEVELS = 255  # HistGradientBoosting raises on categoricals with more levels
TE_FOLDS, TE_SMOOTHING = 5, 10.0
INDICATOR_FAMILIES = ("linear", "extra_trees", "random_forest")
MAX_RESERVED = 6  # refit reserve counts the most expensive members only
STACK_INPUTS = 6
FOCUS_ROWS, FOCUS_FOLDS, FOCUS_CV_MAX_ROWS = 5000, 3, 100000
KNN_MAX_WORK = 3e10  # train rows x eval rows x features per fold
DEEP_BAG_FOLDS = 8
SCREEN_FRACTION, SCREEN_MAX_ROWS = 0.25, 10000
SCREENED_FAMILIES = ("xgboost", "mlp", "knn")
NEURAL_MAX_ROWS = 20000
NEURAL_MIN_SHARE = 0.25  # the neural candidate needs this share of the budget still free before its stop
XGB_ITEM = {"name": "xgboost", "family": "xgboost", "params": {}}
NEURAL_ITEM = {"name": "mlp", "family": "mlp", "params": {}}
TABM_MEMBERS = 8
NN_HOLDOUT_PARAMS = {"style": "tabm", "batch": 512}
MLP_WIDE_ITEM = {"name": "mlp#wide", "family": "mlp", "params": {"width": 512, "dropout": 0.2, "lr": 1e-3}}
L2_INPUTS, L2_PER_FAMILY = 6, 2
ICL_CHECKPOINT = "tabicl-classifier-v2-20260212.ckpt"  # jingang/TabICL, BSD-3-Clause, sha256 bdc7dbd5e4ff21f8...
# R2: refitted on the 27 datasets where V5.5 ran TabICL (2 CPU threads):
# a + b * (2n + n_eval) * (features + c) + q * n * (n + n_eval); V5.5's linear model underestimated
# large sets (6,582 rows: 141 s measured, 104 s projected; 8,456 rows: 195 s vs 112 s).
ICL_SECONDS = (6.0, 1.0e-4, 20, 8.5e-7)
ICL_MAX_CELLS = 420_000  # context rows x features; about 6.7 KB each at peak, kept under the 4 GiB cell limit
ICL_KV_CLASSES, ICL_CHUNK = 10, 64  # the context cache works up to 10 classes; then predict in small chunks
ICL_HARD_FACTOR = 1.25  # R4: hard stop at this multiple of the allowed TabICL share (checked between chunks)
ICL_GPU_SPEEDUP = 8.0  # V5.6 G: provisional TabICL speed-up on the GPU, to be measured (R4 caps any error)
NONTREE = ("linear", "knn", "mlp")
TABPREP_ITEM = {"name": "lightgbm#fe", "family": "lightgbm", "params": {}, "screen": True}
TABPREP_NUMERIC, TABPREP_CATS, TABPREP_GROUP = 8, 3, 4
_DEVICE = "cpu"  # V5.6 G: set once per run from the configuration


def _missing_flags(frames: list) -> list:
    """N1: a 0/1 column for every numeric column with missing values in the training frame."""
    import pandas as pd
    cols = [c for c in frames[0].columns if not isinstance(frames[0][c].dtype, pd.CategoricalDtype)
            and frames[0][c].isna().any()]
    if not cols:
        return frames
    return [f.assign(**{f"{c}__missing": f[c].isna().astype(float).to_numpy() for c in cols}) for f in frames]


def _tabprep(frames: list, numeric: list[str], cats: list[str]) -> list:
    """P: target-free interaction features, levels and group means taken from the training frame only."""
    import pandas as pd
    train = frames[0]
    out = [dict() for _ in frames]
    for i, a in enumerate(numeric):
        for b in numeric[i + 1:]:
            for o, f in zip(out, frames):
                x, z = f[a].astype(float), f[b].astype(float)
                o[f"{a}__div__{b}"] = (x / z.where(z.abs() > 1e-12)).replace([np.inf, -np.inf], np.nan).to_numpy()
                o[f"{a}__mul__{b}"] = (x * z).to_numpy()
                o[f"{a}__sub__{b}"] = (x - z).to_numpy()
                o[f"{a}__add__{b}"] = (x + z).to_numpy()
    for i, a in enumerate(cats):
        for b in cats[i + 1:]:
            key = lambda f: f[a].astype(str) + "|" + f[b].astype(str)
            levels = sorted(set(key(train)))
            for o, f in zip(out, frames):
                o[f"{a}__x__{b}"] = pd.Categorical(key(f), categories=levels)
    if cats:
        g = cats[0]
        for a in numeric[:TABPREP_GROUP]:
            means = train.groupby(g, observed=True)[a].mean()
            for o, f in zip(out, frames):
                m = f[g].map(means).astype(float)
                o[f"{a}__mean_by__{g}"] = m.to_numpy()
                o[f"{a}__dev_by__{g}"] = (f[a].astype(float) - m).to_numpy()
    return [pd.concat([f, pd.DataFrame(o, index=f.index)], axis=1) for f, o in zip(frames, out)]


def _icl_model_path() -> str:
    from pathlib import Path
    return str(Path(__file__).resolve().parents[3] / "artifacts" / "models" / "tabicl" / ICL_CHECKPOINT)


def _icl_predict(X_ctx: Any, y_ctx: np.ndarray, X_pred: Any, k: int, seed: int, threads: int,
                 stop_at: float = math.inf, members: int = 1) -> np.ndarray:
    """TabICLv2 in-context prediction on CPU from the local checkpoint (never downloads); R4: raises
    TimeoutError between chunks once ``stop_at`` has passed."""
    import torch
    from tabicl import TabICLClassifier
    torch.set_num_threads(threads)
    kv = len(np.unique(y_ctx)) <= ICL_KV_CLASSES
    m = TabICLClassifier(n_estimators=members, device=_DEVICE, model_path=_icl_model_path(), allow_auto_download=False,
                         random_state=seed % (2**31), kv_cache=kv)
    m.fit(X_ctx, y_ctx)
    out = np.zeros((len(X_pred), k))
    cols = [int(c) for c in m.classes_]
    step = ICL_CHUNK if kv else len(X_pred)
    for i in range(0, len(X_pred), max(1, step)):
        if time.perf_counter() > stop_at:
            raise TimeoutError("TabICL time cap")
        out[i:i + step, cols] = m.predict_proba(X_pred.iloc[i:i + step])
    return out
L2_STACKERS = (("l2~linear", "linear", {}, False), ("l2~mlp", "mlp", {}, True),
               ("l2~lgbxt", "lightgbm", {"extra_trees": True}, True))
LGB_XT_ITEM = {"name": "lightgbm#xt", "family": "lightgbm", "params": {"extra_trees": True}, "screen": True}
MULTICLASS_DROP = ("xgboost", "extra_trees", "random_forest")  # near-zero ensemble weight on multiclass log loss
KNN_ITEMS = ({"name": "knn", "family": "knn", "params": {"n_neighbors": 10, "weights": "distance"}},
             {"name": "knn#k30", "family": "knn", "params": {"n_neighbors": 30, "weights": "uniform"}})


@dataclass(frozen=True)
class CoreV56Config:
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
    missing_flags: bool = False                  # V5.6 N1
    te_levels: int = 0                           # V5.6 N2 (0 = off)
    tabprep: bool = False                        # V5.6 P
    device: str = "cpu"                          # V5.6 G: "cuda" for TabICL, neural nets, XGBoost
    icl_estimators: int = 1                      # V5.6 G: TabICL internal members
    bag_only: bool = False                       # V5.4: every member predicts with its fold models (no refit/seeds)
    screen_fraction: float = SCREEN_FRACTION     # V5.4: share of the (remaining) budget for the screen


@dataclass
class CoreV56Result:
    execution_class: str
    core_identity: str
    config: dict[str, Any]
    seed: int
    selection_scheme: str
    candidates: list[V51Candidate]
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


def _plumb(family: str) -> str:
    """Fitting/prediction path: Random Forest uses Extra Trees' ordinal view and chunked growth; k-NN uses
    the linear model's pipeline path."""
    return {"random_forest": "extra_trees", "knn": "linear"}.get(family, family)


def build_estimator(family: str, params: Mapping[str, Any], task_type: str, metric_id: str, k: int, seed: int,
                    threads: int, n_rows: int, iterations: int | None, surrogate: bool) -> Any:
    regression = task_type == "REGRESSION"
    if family == "xgboost":
        import xgboost as xgb
        if regression:
            objective = "reg:absoluteerror" if metric_id == "mae" and not surrogate else "reg:squarederror"
            eval_metric = "mae" if metric_id == "mae" else "rmse"
        else:
            objective, eval_metric = ("binary:logistic", "logloss") if k == 2 else ("multi:softprob", "mlogloss")
        kw = dict(n_estimators=iterations or 3000, learning_rate=0.05, max_depth=6, subsample=0.8,
                  colsample_bytree=0.8, reg_lambda=1.0, tree_method="hist", enable_categorical=True,
                  objective=objective, eval_metric=eval_metric, n_jobs=threads, random_state=seed % (2**31),
                  verbosity=0, device=_DEVICE)
        if iterations is None:
            kw["early_stopping_rounds"] = 50
        return (xgb.XGBRegressor if regression else xgb.XGBClassifier)(**kw)
    if family == "mlp":
        if params.get("style") == "tabm":
            pre = _robust_pre(task_type)
        else:
            pre = _estimator("linear", task_type, metric_id, k, seed, threads, n_rows, None).steps[0][1]
        return _TorchMLP(pre, regression, metric_id, k, seed, threads, iterations,
                         **{p: params[p] for p in ("width", "dropout", "lr", "style", "members", "batch") if p in params})
    if family == "knn":
        from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
        est = _estimator("linear", task_type, metric_id, k, seed, threads, n_rows, iterations)
        est.steps[-1] = ("knn", (KNeighborsRegressor if regression else KNeighborsClassifier)(
            n_neighbors=params["n_neighbors"], weights=params["weights"], n_jobs=threads))
        return est
    if family == "random_forest":
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        est = (RandomForestRegressor if regression else RandomForestClassifier)(
            n_estimators=300 if n_rows <= 100000 else 100, n_jobs=threads, random_state=seed % (2**31))
    else:
        est = _estimator(family, task_type, metric_id, k, seed, threads, n_rows, iterations)
    if params:
        if family == "linear":
            est.steps[-1][1].set_params(**{("alpha" if regression else "C"): params["reg"]})
        elif family == "lightgbm" and "subsample" in params:
            est.set_params(subsample_freq=1, **params)
        else:
            est.set_params(**params)
    if surrogate and regression and metric_id == "mae":
        if family == "lightgbm":
            est.set_params(objective="l2", metric="l1")
        elif family == "catboost":
            est.set_params(loss_function="RMSE", eval_metric="MAE")
        elif family == "hist_gradient_boosting":
            est.set_params(loss="squared_error", scoring="neg_mean_absolute_error")
    return est


def _te_columns(y: np.ndarray, k: int, regression: bool) -> np.ndarray:
    """Encoding targets: the (possibly log) target for regression, P(class 1) for binary, one-hot for multiclass."""
    if regression:
        return y.reshape(-1, 1).astype(float)
    if k == 2:
        return (y == 1).astype(float).reshape(-1, 1)
    return np.eye(k)[y]


def _te_map(codes: np.ndarray, T: np.ndarray, levels: int, prior: np.ndarray) -> np.ndarray:
    """Smoothed per-level means; level ``levels`` stands for missing/unseen and maps to the prior."""
    sums = np.zeros((levels + 1, T.shape[1]))
    np.add.at(sums, codes, T)
    counts = np.bincount(codes, minlength=levels + 1)[:, None].astype(float)
    table = (sums + TE_SMOOTHING * prior) / (counts + TE_SMOOTHING)
    table[levels] = prior
    return table


def prepare(family: str, X_train: Any, y_train: np.ndarray, others: Sequence[Any], k: int, regression: bool,
            seed: int) -> tuple[Any, list]:
    """F: fit feature preparation on ``X_train`` only and apply it to ``others``."""
    frames = [X_train.copy()] + [o.copy() for o in others]
    if family in INDICATOR_FAMILIES:
        for c in X_train.columns:
            if X_train[c].isna().any():
                for f in frames:
                    f[f"{c}__missing"] = f[c].isna().astype(float).to_numpy()
    if family == "catboost":
        return frames[0], frames[1:]
    return target_encode(frames, y_train, k, regression, seed, HIGH_CARDINALITY)


def target_encode(frames: list, y_train: np.ndarray, k: int, regression: bool, seed: int,
                  threshold: int) -> tuple[Any, list]:
    """F2: categoricals of ``frames[0]`` with more than ``threshold`` levels become out-of-fold target means."""
    import pandas as pd
    from sklearn.model_selection import KFold

    X_train = frames[0]
    high = [c for c in X_train.columns if isinstance(X_train[c].dtype, pd.CategoricalDtype)
            and len(X_train[c].cat.categories) > threshold]
    if not high:
        return frames[0], frames[1:]
    T = _te_columns(y_train, k, regression)
    prior = T.mean(axis=0)
    inner = list(KFold(min(TE_FOLDS, len(T)), shuffle=True, random_state=seed % (2**31)).split(T))
    added: list[dict[str, np.ndarray]] = [{} for _ in frames]
    for c in high:
        levels = len(X_train[c].cat.categories)
        codes = [np.where(f[c].cat.codes.to_numpy() < 0, levels, f[c].cat.codes.to_numpy()) for f in frames]
        enc = [np.zeros((len(f), T.shape[1])) for f in frames]
        for tr, va in inner:
            enc[0][va] = _te_map(codes[0][tr], T[tr], levels, prior)[codes[0][va]]
        table = _te_map(codes[0], T, levels, prior)
        for i in range(1, len(frames)):
            enc[i] = table[codes[i]]
        for cols, e in zip(added, enc):
            cols.update({f"{c}__te{j}": e[:, j] for j in range(T.shape[1])})
    frames = [pd.concat([f.drop(columns=high), pd.DataFrame(cols, index=f.index)], axis=1)
              for f, cols in zip(frames, added)]
    return frames[0], frames[1:]


class _TorchMLP:
    """Compact MLP on the linear model's preprocessing (median impute, standardize, one-hot): three SiLU
    layers of 256 with dropout 0.1, AdamW, batches of 256. Early stopping on an inner 10% split (patience
    15, best epoch restored); a refit trains all rows for the learned epoch count. Stops at the wall cap."""

    MAX_EPOCHS, PATIENCE, BATCH = 300, 15, 256

    def __init__(self, pre: Any, regression: bool, metric_id: str, k: int, seed: int, threads: int,
                 epochs: int | None, width: int = 256, dropout: float = 0.1, lr: float = 2e-3,
                 style: str = "plain", members: int = TABM_MEMBERS, batch: int = 256):
        self.pre, self.regression, self.metric_id, self.k = pre, regression, metric_id, k
        self.seed, self.threads, self.epochs = seed, threads, epochs
        self.width, self.dropout, self.lr, self.style = width, dropout, lr, style
        self.members, self.batch = members, batch
        self.classes_ = np.arange(k)

    def _net(self, d: int) -> Any:
        import torch.nn as nn
        out = 1 if self.regression else self.k
        w, p = self.width, self.dropout
        if self.style == "tabm":
            return _tabm_net(d, out, w, p, self.members)
        return nn.Sequential(nn.Linear(d, w), nn.SiLU(), nn.Dropout(p), nn.Linear(w, w), nn.SiLU(),
                             nn.Dropout(p), nn.Linear(w, w), nn.SiLU(), nn.Linear(w, out))

    def fit(self, X: Any, y: np.ndarray, stop_at: float, early: bool) -> int:
        import torch
        from sklearn.model_selection import train_test_split
        torch.set_num_threads(self.threads)
        torch.manual_seed(self.seed % (2**31))
        Z = np.asarray(self.pre.fit_transform(X), dtype=np.float32)
        if self.regression:
            self.mu, self.sd = float(np.mean(y)), float(np.std(y) or 1.0)
            t = torch.tensor(((y - self.mu) / self.sd).reshape(-1, 1), dtype=torch.float32)
            loss_fn = torch.nn.L1Loss() if self.metric_id == "mae" else torch.nn.MSELoss()
        else:
            t = torch.tensor(y, dtype=torch.long)
            loss_fn = torch.nn.CrossEntropyLoss()
        idx = np.arange(len(y))
        if early and self.epochs is None:
            tr, va = train_test_split(idx, test_size=0.1, random_state=self.seed % (2**31),
                                      stratify=None if self.regression else y)
        else:
            tr, va = idx, None
        self.device = _DEVICE
        Zt = torch.tensor(Z).to(self.device)
        t = t.to(self.device)
        self.net = self._net(Z.shape[1]).to(self.device)
        if self.style == "tabm":  # RealMLP: β2 = 0.95, scaling layer at 6× the learning rate
            scale = [self.net.scale]
            rest = [q for q in self.net.parameters() if q is not self.net.scale]
            opt = torch.optim.AdamW([{"params": rest}, {"params": scale, "lr": 6 * self.lr}], lr=self.lr,
                                    betas=(0.9, 0.95), weight_decay=1e-4)
            loss_fn = _member_loss(loss_fn)
        else:
            opt = torch.optim.AdamW(self.net.parameters(), lr=self.lr, weight_decay=1e-5)
        rng = np.random.default_rng(self.seed)
        best, best_state, best_epoch, epochs = math.inf, None, 0, self.epochs or self.MAX_EPOCHS
        for epoch in range(1, epochs + 1):
            self.net.train()
            for b in np.array_split(rng.permutation(tr), max(1, len(tr) // self.batch)):
                opt.zero_grad()
                loss_fn(self.net(Zt[b]), t[b]).backward()
                opt.step()
            if va is not None:
                self.net.eval()
                with torch.no_grad():
                    v = float(self._val_loss(self.net(Zt[va]), t[va], loss_fn))
                if v < best:
                    best, best_epoch = v, epoch
                    best_state = {n: p.detach().clone() for n, p in self.net.state_dict().items()}
                elif epoch - best_epoch >= self.PATIENCE:
                    break
            else:
                best_epoch = epoch
            if time.perf_counter() > stop_at:
                break
        if best_state is not None:
            self.net.load_state_dict(best_state)
        if self.device != "cpu":
            import torch
            torch.cuda.empty_cache()
        self.net.eval()
        return max(1, best_epoch)

    def _val_loss(self, out: Any, t: Any, loss_fn: Any) -> Any:
        """Plain: the training loss. TabM: the loss of the members' averaged prediction (what is scored)."""
        import torch
        if self.style != "tabm":
            return loss_fn(out, t)
        if self.regression:
            return (out.mean(dim=1) - t).abs().mean() if self.metric_id == "mae" else ((out.mean(dim=1) - t) ** 2).mean()
        p = torch.softmax(out, dim=2).mean(dim=1).clamp_min(1e-15)
        return torch.nn.functional.nll_loss(p.log(), t)

    def _forward(self, X: Any) -> Any:
        import torch
        with torch.no_grad():
            return self.net(torch.tensor(np.asarray(self.pre.transform(X), dtype=np.float32)).to(self.device)).cpu()

    def predict(self, X: Any) -> np.ndarray:
        out = self._forward(X)
        out = out.mean(dim=1) if self.style == "tabm" else out
        return out.numpy().ravel() * self.sd + self.mu

    def predict_proba(self, X: Any) -> np.ndarray:
        import torch
        out = self._forward(X)
        if self.style == "tabm":
            return torch.softmax(out, dim=2).mean(dim=1).numpy()
        return torch.softmax(out, dim=1).numpy()


def _tabm_net(d: int, out: int, width: int, dropout: float, members: int) -> Any:
    """TabM-mini (Gorishniy et al., ICLR 2025): a shared MLP whose input is multiplied per member by a fixed
    ±1-initialised adapter; one linear head per member. RealMLP's learnable scaling layer comes first."""
    import torch
    import torch.nn as nn

    class Net(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.scale = nn.Parameter(torch.ones(d))
            self.r = nn.Parameter(torch.randint(0, 2, (members, d)).float() * 2 - 1)
            self.body = nn.Sequential(nn.Linear(d, width), nn.SiLU(), nn.Dropout(dropout), nn.Linear(width, width),
                                      nn.SiLU(), nn.Dropout(dropout), nn.Linear(width, width), nn.SiLU(),
                                      nn.Dropout(dropout))
            self.head_w = nn.Parameter(torch.randn(members, width, out) / width ** 0.5)
            self.head_b = nn.Parameter(torch.zeros(members, out))

        def forward(self, x: Any) -> Any:  # (B, d) -> (B, members, out)
            h = self.body((x * self.scale).unsqueeze(1) * self.r)
            return torch.einsum("bkw,kwo->bko", h, self.head_w) + self.head_b

    return Net()


def _member_loss(loss_fn: Any) -> Any:
    """Mean of the members' losses (TabM trains every member on the same batch)."""
    def f(out: Any, t: Any) -> Any:
        members = out.shape[1]
        if t.dim() == 2:  # regression targets (B, 1)
            return loss_fn(out, t.unsqueeze(1).expand(-1, members, -1))
        return loss_fn(out.reshape(-1, out.shape[2]), t.repeat_interleave(members))
    return f


def _robust_pre(task_type: str) -> Any:
    """RealMLP numeric preprocessing: median impute, robust scaling, smooth clipping to about ±3; one-hot."""
    from sklearn.compose import make_column_selector, make_column_transformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, RobustScaler
    clip = FunctionTransformer(lambda z: z / np.sqrt(1 + (z / 3) ** 2))
    return make_column_transformer(
        (make_pipeline(SimpleImputer(strategy="median"), RobustScaler(), clip), make_column_selector(dtype_include="number")),
        (make_pipeline(SimpleImputer(strategy="most_frequent"),
                       OneHotEncoder(handle_unknown="ignore", min_frequency=10, sparse_output=False)),
         make_column_selector(dtype_include="category")),
    )


def _xgb_frame(X: Any) -> Any:
    """XGBoost rejects categoricals without levels (all missing in training): pass them as numeric NaN."""
    import pandas as pd
    empty = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype) and len(X[c].cat.categories) == 0]
    return X.assign(**{c: np.nan for c in empty}) if empty else X


def _fit3(family: str, est: Any, X: Any, y: np.ndarray, seed: int, early: bool, stop_at: float) -> int | None:
    """V5.2 fitting plus the XGBoost (inner 10% early stopping, wall cap) and neural paths."""
    if family == "xgboost":
        import xgboost as xgb
        from sklearn.model_selection import train_test_split

        class _Cap(xgb.callback.TrainingCallback):
            def after_iteration(self, model: Any, epoch: int, evals_log: Any) -> bool:
                return time.perf_counter() > stop_at

        X = _xgb_frame(X)
        classifier = est.__class__.__name__.endswith("Classifier")
        labels = y
        if classifier:  # XGBoost needs contiguous labels; keep the map for prediction
            est._vixana_classes, labels = np.unique(y, return_inverse=True)
        est.set_params(callbacks=[_Cap()])
        if early:
            tr, va = train_test_split(np.arange(len(y)), test_size=0.1, random_state=seed % (2**31),
                                      stratify=labels if classifier else None)
            est.fit(X.iloc[tr], labels[tr], eval_set=[(X.iloc[va], labels[va])], verbose=False)
            return int(est.best_iteration) + 1
        est.fit(X, labels, verbose=False)
        return None
    if family == "mlp":
        return est.fit(X, y, stop_at, early)
    return _fit_capped(family, est, X, y, seed, early, stop_at)


def _pred3(family: str, est: Any, X: Any, regression: bool, k: int) -> np.ndarray:
    if family in ("xgboost", "mlp"):
        if family == "xgboost":
            X = _xgb_frame(X)
        if regression:
            return np.asarray(est.predict(X), dtype=float).reshape(-1, 1)
        classes = getattr(est, "_vixana_classes", None)
        if classes is None:
            classes = est.classes_
        out = np.zeros((len(X), k))
        out[:, [int(c) for c in classes]] = np.asarray(est.predict_proba(X), dtype=float)
        return out
    return _pred(family, est, X, regression, k)


def _reserve(cands: Sequence[V51Candidate], factor: float) -> float:
    secs = sorted((c.fold_seconds for c in cands), reverse=True)[:MAX_RESERVED]
    return factor * sum(secs)


def run_core_v5_6(*, config: CoreV56Config, task_type: str, metric_id: str, class_order: Sequence[str],
                 positive_class: str | None, seed: int, threads: int,
                 train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
                 train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
                 eval_row_ids: Sequence[str]) -> CoreV56Result:
    from sklearn.model_selection import KFold, StratifiedKFold, train_test_split

    global _DEVICE
    _DEVICE = "cpu"
    if config.device == "cuda":
        try:
            import torch
            _DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            pass
    t0 = time.perf_counter()
    budget = config.time_budget_seconds * config.soft_budget_factor if config.time_budget_seconds else None
    deadline = t0 + budget if budget else math.inf
    cv_deadline = t0 + budget * (config.l1_fraction if config.l2 else config.cv_fraction) if budget else math.inf
    fit_cap = budget * config.fit_cap_fraction if budget else math.inf
    regression = task_type == "REGRESSION"
    if set(train_row_ids) & set(eval_row_ids):
        raise ValueError("train/eval row overlap")
    X, cats = _frame(train_features, None)
    X_eval, _ = _frame(eval_features, cats)
    if regression:
        y = np.asarray(train_targets, dtype=float)
    else:
        index = {c: i for i, c in enumerate(class_order)}
        y = np.asarray([index[str(v)] for v in train_targets], dtype=int)
    n, k = len(y), (1 if regression else len(class_order))
    metric = _Metric(metric_id, class_order, positive_class)
    cv_folds, cv_max_rows = config.cv_folds, config.cv_max_rows
    if config.deep_bag and n <= SMALL_ROWS:
        cv_folds = DEEP_BAG_FOLDS
    if config.focus and n > FOCUS_ROWS:
        cv_folds, cv_max_rows = FOCUS_FOLDS, max(cv_max_rows, config.focus_cv_max_rows)
    use_cv = n <= cv_max_rows
    notes: list[str] = []
    y_fit, inv = y, (lambda p: p)
    if config.log_target and regression and y.min() > 0:
        from scipy.stats import skew
        if skew(y) > 1.0:
            y_fit, inv = np.log(y), np.exp
            notes.append("log_target applied")
    multiclass_focus = config.multiclass_focus and not regression and k >= 3
    learners = tuple(l for l in config.learners if not (multiclass_focus and l in MULTICLASS_DROP))
    specs: dict[str, tuple[str, dict, bool]] = {l: (l, {}, config.surrogate_loss) for l in learners}
    extras: list[dict] = []
    if config.surrogate_candidates and regression and metric_id == "mae":
        extras = [{"name": f"{f}~l2", "family": f, "params": {}, "surrogate": True}
                  for f in SURROGATE_FAMILIES if f in learners]
    if config.knn:
        per_fold = n * (cv_folds - 1) / cv_folds * (n / cv_folds + len(X_eval)) * max(1, X.shape[1])
        if per_fold <= KNN_MAX_WORK:
            extras += list(KNN_ITEMS)
        else:
            notes.append("knn skipped: neighbour search too large")
    if config.xgboost:
        extras.append(dict(XGB_ITEM))
    if config.neural and n <= NEURAL_MAX_ROWS:
        extras.append(dict(NEURAL_ITEM, params={"style": "tabm", "members": config.neural_members})
                      if config.neural_members else dict(NEURAL_ITEM))
    if config.lgb_xt:
        extras.append(dict(LGB_XT_ITEM))
    if config.tabprep:
        extras.append(dict(TABPREP_ITEM))
    if multiclass_focus and config.neural and n <= NEURAL_MAX_ROWS:
        extras.append(dict(MLP_WIDE_ITEM))
    portfolio_names = {item["name"] for item in config.portfolio}
    extras += list(config.portfolio)
    if multiclass_focus:
        extras = [i for i in extras if i["family"] not in MULTICLASS_DROP]
    for item in extras:
        specs[item["name"]] = (item["family"], dict(item["params"]), item.get("surrogate", config.surrogate_loss))
    fam = {name: _plumb(f) for name, (f, _, _) in specs.items()}

    def make(name: str, s: int, rows: int, iterations: int | None) -> Any:
        family, params, surrogate = specs[name]
        return build_estimator(family, params, task_type, metric_id, k, s, threads, rows, iterations, surrogate)

    stacked: dict[str, bool] = {}  # stack candidate -> uses original features too
    stack_frames: dict[str, Any] = {}

    def prep(name: str, rows: np.ndarray | None, others: Sequence[Any]) -> tuple[Any, list]:
        """Training frame for ``rows`` (all rows if None) and the matching frames for ``others``."""
        if name in stacked:
            import pandas as pd
            base, base_eval = (X, X_eval) if stacked[name] else (X.iloc[:, :0], X_eval.iloc[:, :0])
            Z, Z_eval = stack_frames["train"], stack_frames["eval"]
            idx = lambda r: slice(None) if r is None else r
            Xr = pd.concat([base.iloc[idx(rows)], Z.iloc[idx(rows)]], axis=1)
            parts = [pd.concat([base.iloc[o], Z.iloc[o]], axis=1) if isinstance(o, np.ndarray)
                     else pd.concat([base_eval, Z_eval], axis=1) for o in others]
            return Xr, parts
        Xr = X if rows is None else X.iloc[rows]
        parts = [X.iloc[o] if isinstance(o, np.ndarray) else o for o in others]
        if config.hgb_target_encoding and not config.feature_prep and specs[name][0] == "hist_gradient_boosting":
            return target_encode([Xr] + parts, y_fit if rows is None else y_fit[rows], k, regression, seed,
                                 HGB_MAX_LEVELS)
        family = specs[name][0]
        if family in NONTREE and (config.missing_flags or config.te_levels):
            frames = [Xr] + list(parts)
            if config.missing_flags:
                frames = _missing_flags(frames)
            if config.te_levels:
                f0, rest = target_encode(frames, y_fit if rows is None else y_fit[rows], k, regression, seed,
                                         config.te_levels)
                frames = [f0] + rest
            return frames[0], frames[1:]
        if name == TABPREP_ITEM["name"]:
            frames = _tabprep([Xr] + list(parts), tabprep_cols[0], tabprep_cols[1])
            return frames[0], frames[1:]
        if not config.feature_prep:
            return Xr, parts
        return prepare(specs[name][0], Xr, y_fit if rows is None else y_fit[rows], parts, k, regression, seed)

    import pandas as pd
    numeric_cols = [c for c in X.columns if not isinstance(X[c].dtype, pd.CategoricalDtype)]
    cat_cols = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)
                and 2 <= len(X[c].cat.categories) <= 1000]
    tabprep_cols = (numeric_cols[:TABPREP_NUMERIC], cat_cols[:TABPREP_CATS])

    def split(split_seed: int) -> list:
        if use_cv:
            splitter = (KFold if regression else StratifiedKFold)(cv_folds, shuffle=True,
                                                                  random_state=split_seed % (2**31))
            return list(splitter.split(np.zeros(n), y))
        tr, va = train_test_split(np.arange(n), test_size=0.2, random_state=split_seed % (2**31),
                                  stratify=None if regression else y)
        return [(tr, va)]

    folds = split(seed)
    sel = np.concatenate([va for _, va in folds])

    # max4: one TabM-style network (Gorishniy et al. 2025; RealMLP preprocessing) trained once on 80% of the
    # rows. It is not cross-validated; its single blend weight is fitted on the 20% it never saw.
    nn_hold = None
    if config.nn_holdout and not regression and k >= 3 and n <= NEURAL_MAX_ROWS and use_cv:
        try:
            trh, hold = train_test_split(np.arange(n), test_size=0.2, random_state=(seed + 17) % (2**31), stratify=y)
            est = build_estimator("mlp", NN_HOLDOUT_PARAMS, task_type, metric_id, k, seed, threads, len(trh), None, False)
            stop_nn = time.perf_counter() + config.nn_share * budget if budget else math.inf
            epochs = _fit3("mlp", est, X.iloc[trh], y_fit[trh], seed, True, stop_nn)
            nn_hold = (hold, _pred3("mlp", est, X.iloc[hold], regression, k), _pred3("mlp", est, X_eval, regression, k))
            notes.append(f"nn_holdout: {epochs} epochs, {time.perf_counter() - t0:.0f}s")
        except Exception as exc:
            notes.append(f"nn_holdout {type(exc).__name__}"[:120])
        if budget:  # the CV phase is a share of what is left after the network
            cv_deadline = time.perf_counter() + config.cv_fraction * (deadline - time.perf_counter())
    hold_label = "tabm~holdout"
    if config.icl and not regression and use_cv and nn_hold is None:
        a, b, c, q = ICL_SECONDS
        rows = 2 * n + len(X_eval)
        projected = a + b * rows * (X.shape[1] + c) + q * n * (n + len(X_eval))
        projected *= config.icl_estimators / (ICL_GPU_SPEEDUP if _DEVICE == "cuda" else 1.0)
        cells = (n if k <= ICL_KV_CLASSES else n + len(X_eval)) * X.shape[1]
        if budget and projected > config.icl_share * budget:
            notes.append(f"icl skipped: projected {projected:.0f}s")
        elif cells > ICL_MAX_CELLS:
            notes.append(f"icl skipped: {cells} context cells (memory)")
        else:
            try:
                trh, hold = train_test_split(np.arange(n), test_size=0.2, random_state=(seed + 17) % (2**31), stratify=y)
                start_icl = time.perf_counter()
                icl_stop = t0 + ICL_HARD_FACTOR * config.icl_share * budget if budget else math.inf
                m_icl = config.icl_estimators
                nn_hold = (hold, _icl_predict(X.iloc[trh], y[trh], X.iloc[hold], k, seed, threads, icl_stop, m_icl),
                           _icl_predict(X, y, X_eval, k, seed, threads, icl_stop, m_icl))
                hold_label = "tabicl~holdout"
                notes.append(f"icl: {time.perf_counter() - start_icl:.0f}s (projected {projected:.0f}s)")
            except Exception as exc:
                notes.append(f"icl {type(exc).__name__}: {exc}"[:160])
            if budget:  # level 1 keeps its share of what is left before the level-2 deadline
                l2_abs = t0 + (config.l2_end if config.l2 else 1.0) * budget
                share = (config.l1_fraction / config.l2_end) if config.l2 else config.cv_fraction
                now = time.perf_counter()
                cv_deadline = max(now + share * max(0.0, l2_abs - now), min(deadline, now + config.l1_min_share * budget))
    phase_start = time.perf_counter()

    def cv_pass(name: str, fold_set: list, stop: float) -> tuple[np.ndarray, np.ndarray, float, list]:
        """One CV pass; per-fold wall cap shares ``stop`` over the remaining folds. Original target scale."""
        pred, test_sum, used, slowest = np.zeros((n, k)), np.zeros((len(X_eval), k)), [], 0.0
        for i, (tr, va) in enumerate(fold_set):
            fs = time.perf_counter()
            cap = min(fit_cap, max(1.0, (stop - fs) / max(1, len(fold_set) - i)))
            est = make(name, seed, len(tr), None)
            X_tr, (X_va, X_te) = prep(name, tr, [va, X_eval])
            used.append(_fit3(fam[name], est, X_tr, y_fit[tr], seed, True, fs + cap))
            pred[va] = inv(_pred3(fam[name], est, X_va, regression, k))
            test_sum += inv(_pred3(fam[name], est, X_te, regression, k))
            slowest = max(slowest, time.perf_counter() - fs)
            limit = cv_deadline if stop <= cv_deadline else stop
            if time.perf_counter() > limit and i < len(fold_set) - 1:
                raise TimeoutError("CV phase budget reached")
        return pred, test_sum / len(fold_set), slowest, used

    cands: list[V51Candidate] = []
    oof: dict[str, np.ndarray] = {}
    bag: dict[str, np.ndarray] = {}

    def evaluate(cand: V51Candidate, stop: float, fold_set: list | None = None) -> None:
        start = time.perf_counter()
        try:
            pred, test, cand.fold_seconds, used = cv_pass(cand.learner, fold_set or folds, stop)
            oof[cand.learner], bag[cand.learner] = pred, test
            cand.score = metric(y[sel], pred[sel])
            its = [u for u in used if u]
            cand.iterations = int(np.median(its) * (1.0 + 1.0 / cv_folds if use_cv else 1.1)) if its else None
            cand.status, cand.cv_repeats = "COMPLETED", 1
        except Exception as exc:
            cand.status, cand.failure = "FAILED", f"{type(exc).__name__}: {exc}"[:300]
        cand.seconds = time.perf_counter() - start

    # First pass: one default per family, cheap first, fair share of the CV phase (V5.1 E1').
    order = tuple([l for l in CHEAP_FIRST if l in learners] + [l for l in learners if l not in CHEAP_FIRST])
    if config.screen:
        # T2: one capped fit per candidate on fold 0 (≤ 10,000 training rows), then full CV best-first.
        priority = [i for i in extras if config.neural_priority > 0 and i["family"] == "mlp"]
        extras = [i for i in extras if i not in priority]
        screened_extra = lambda i: i["family"] in SCREENED_FAMILIES or i.get("screen") or \
            (config.screen_surrogates and i.get("surrogate"))
        pool = list(order) + [i["name"] for i in extras if screened_extra(i)]
        extras = [i for i in extras if not screened_extra(i)]
        tr0, va0 = folds[0]
        if len(tr0) > SCREEN_MAX_ROWS:
            tr0 = np.sort(np.random.default_rng(seed).choice(tr0, SCREEN_MAX_ROWS, replace=False))
        screen_end = phase_start + (deadline - phase_start) * config.screen_fraction if budget else math.inf
        screened: dict[str, float] = {}
        for j, name in enumerate(pool):
            now = time.perf_counter()
            cap = (screen_end - now) / (len(pool) - j)
            if cap < 0.5:
                break
            try:
                est = make(name, seed, len(tr0), None)
                X_tr, (X_va,) = prep(name, tr0, [va0])
                _fit3(fam[name], est, X_tr, y_fit[tr0], seed, True, now + cap)
                screened[name] = metric(y[va0], inv(_pred3(fam[name], est, X_va, regression, k)))
                if name == "lightgbm" and config.tabprep and hasattr(est, "booster_"):
                    gain = dict(zip(est.booster_.feature_name(), est.booster_.feature_importance("gain")))
                    by_gain = lambda cols: sorted(cols, key=lambda c: (-gain.get(c, 0.0), c))
                    tabprep_cols = (by_gain(numeric_cols)[:TABPREP_NUMERIC], by_gain(cat_cols)[:TABPREP_CATS])
            except Exception as exc:
                notes.append(f"screen {name}: {type(exc).__name__}"[:120])
        ranked = sorted(screened, key=lambda nm: (-screened[nm] if metric.higher else screened[nm], nm))
        for item in priority:  # max4: the network gets a reserved share of the CV phase, on its own folds
            cand = V51Candidate(learner=item["name"])
            cands.append(cand)
            nn_folds = folds
            if config.neural_folds and use_cv:
                nn_folds = list((KFold if regression else StratifiedKFold)(
                    config.neural_folds, shuffle=True, random_state=(seed + 31) % (2**31)).split(np.zeros(n), y))
            now = time.perf_counter()
            evaluate(cand, now + config.neural_priority * (cv_deadline - now), nn_folds)
        notes.append("screen order: " + ", ".join(ranked))
        for name in ranked + [nm for nm in pool if nm not in screened]:
            cand = V51Candidate(learner=name)
            cands.append(cand)
            now = time.perf_counter()
            stop = now + 0.5 * (cv_deadline - now)
            if name not in screened or stop - now < 0.5 * len(folds):
                cand.failure = "SCREEN_SKIPPED" if name not in screened else "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)
    for j, learner in enumerate(order if not config.screen else ()):
        cand = V51Candidate(learner=learner)
        cands.append(cand)
        now = time.perf_counter()
        stop = now + (cv_deadline - now) / (len(order) - j)
        if stop - now < 0.5 * len(folds):
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    # A′ variants, then B portfolio configurations in learned order, within the CV phase, after
    # reserving refit time.
    base_cost = {fam[c.learner]: c.fold_seconds for c in cands if c.status == "COMPLETED"}
    first = sorted((c for c in cands if c.status == "COMPLETED"), key=lambda c: -c.score if metric.higher else c.score)
    top_families = {c.learner for c in first[:3]}
    for item in extras:
        cand = V51Candidate(learner=item["name"])
        cands.append(cand)
        if config.focus and item["name"] in portfolio_names and _plumb(item["family"]) not in top_families:
            cand.failure = "FOCUS_SKIPPED"
            continue
        cost = base_cost.get({"xgboost": "lightgbm"}.get(fam[item["name"]], fam[item["name"]]))
        done = [c for c in cands if c.status == "COMPLETED"]
        stop = min(cv_deadline, deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0))
        if fam[item["name"]] == "mlp":  # no cost estimate: needs a fixed share of the budget left
            cost = 0.0 if budget is None or stop - time.perf_counter() >= NEURAL_MIN_SHARE * budget else None
        if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
            cand.failure = "TIME_BUDGET_PROJECTION"
            continue
        evaluate(cand, stop)

    # S: second level on out-of-fold predictions of the best first-level candidates (same folds). Test
    # inputs are the first-level bagged test predictions, frozen here.
    done = [c for c in cands if c.status == "COMPLETED"]
    level1 = sorted(done, key=lambda c: -c.score if metric.higher else c.score)[:STACK_INPUTS]
    if config.l2 and use_cv and len(done) >= 2:
        # V5.4 H1: AutoGluon-style level 2 (features + top level-1 OOF, at most two per family).
        import pandas as pd
        per: dict[str, int] = {}
        level1 = []
        for c in sorted(done, key=lambda c: -c.score if metric.higher else c.score):
            f = specs[c.learner][0]
            if per.get(f, 0) < L2_PER_FAMILY:
                per[f] = per.get(f, 0) + 1
                level1.append(c)
            if len(level1) >= L2_INPUTS:
                break
        if regression:
            fwd = np.log if inv is np.exp else (lambda p: p)
        else:
            fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
        cols = [f"__l1_{c.learner}_{j}" for c in level1 for j in range(k)]
        stack_frames["train"] = pd.DataFrame(np.hstack([fwd(oof[c.learner]) for c in level1]), columns=cols, index=X.index)
        stack_frames["eval"] = pd.DataFrame(np.hstack([fwd(bag[c.learner]) for c in level1]), columns=cols,
                                            index=X_eval.index)
        notes.append("l2 inputs: " + ", ".join(c.learner for c in level1))
        l2_stop = t0 + config.l2_end * budget if budget else math.inf
        for j, (name, family, params, with_x) in enumerate(L2_STACKERS):
            if family == "mlp" and (not config.neural or n > NEURAL_MAX_ROWS):
                continue
            specs[name], fam[name], stacked[name] = (family, dict(params), False), _plumb(family), with_x
            cand = V51Candidate(learner=name)
            cands.append(cand)
            now = time.perf_counter()
            stop = now + (l2_stop - now) / (len(L2_STACKERS) - j)
            if stop - now < 0.5 * len(folds):
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)
    elif config.stack and use_cv and len(level1) >= 2:
        import pandas as pd
        if regression:
            fwd = np.log if inv is np.exp else (lambda p: p)
        else:
            fwd = lambda p: np.log(np.clip(p, 1e-6, 1.0))
        cols = [f"__stack_{c.learner}_{j}" for c in level1 for j in range(k)]
        stack_frames["train"] = pd.DataFrame(np.hstack([fwd(oof[c.learner]) for c in level1]), columns=cols, index=X.index)
        stack_frames["eval"] = pd.DataFrame(np.hstack([fwd(bag[c.learner]) for c in level1]), columns=cols,
                                            index=X_eval.index)
        for name, family, with_x in (("stack~lightgbm", "lightgbm", True), ("stack~linear", "linear", False)):
            if family == "lightgbm" and n < config.stack_lightgbm_min_rows:
                continue
            specs[name], fam[name], stacked[name] = (family, {}, False), family, with_x
            cand = V51Candidate(learner=name)
            cands.append(cand)
            cost = base_cost.get(family)
            stop = deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0)
            if cost is None or time.perf_counter() + 1.5 * cost * len(folds) > stop:
                cand.failure = "TIME_BUDGET_PROJECTION"
                continue
            evaluate(cand, stop)

    done = [c for c in cands if c.status == "COMPLETED"]
    rank = {c.learner: i for i, c in enumerate(cands)}
    repeats = config.small_data_cv_repeats if n <= SMALL_ROWS else 2
    if config.repeat_cv and use_cv and done:
        for r in range(2, repeats + 1):
            folds_r = split(seed + 7919 * (r - 1))
            for cand in sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner])):
                if cand.cv_repeats != r - 1 or cand.learner in stacked or \
                        (config.neural_folds and fam[cand.learner] == "mlp"):
                    continue
                stop = deadline - _reserve(done, 1.25 if config.refit and not (config.bag_only and use_cv) else 0.0)
                if time.perf_counter() + cand.fold_seconds * len(folds_r) > stop:
                    continue
                try:
                    start = time.perf_counter()
                    pred_r, test_r, _, _ = cv_pass(cand.learner, folds_r, stop)
                    w = 1.0 / r
                    oof[cand.learner] = (1 - w) * oof[cand.learner] + w * pred_r
                    bag[cand.learner] = (1 - w) * bag[cand.learner] + w * test_r
                    cand.score = metric(y[sel], oof[cand.learner][sel])
                    cand.cv_repeats = r
                    cand.seconds += time.perf_counter() - start
                except Exception as exc:
                    notes.append(f"repeat_cv {cand.learner}: {type(exc).__name__}"[:120])

    if not done and nn_hold is not None:  # R1: TabICL alone rather than a failed run
        notes.append(f"no completed candidate: {hold_label} alone")
        hold, nn_h, nn_te = nn_hold
        return CoreV56Result(
            execution_class=EXECUTION_CLASS, core_identity=CORE_V5_6_IDENTITY, config=asdict(config), seed=seed,
            selection_scheme="holdout", candidates=cands, ensemble_weights={hold_label: 1.0},
            ensemble_selection_score=metric(y[hold], nn_h), temperature=None, best_single=hold_label,
            eval_row_ids=tuple(eval_row_ids), eval_predictions=np.asarray(nn_te).tolist(),
            wall_seconds=time.perf_counter() - t0,
            peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
            status="PENDING_INDEPENDENT_SCORING", notes=notes,
        )
    if not done:
        return CoreV56Result(EXECUTION_CLASS, CORE_V5_6_IDENTITY, asdict(config), seed, "cv" if use_cv else "holdout",
                              cands, {}, None, None, None, tuple(eval_row_ids), None, time.perf_counter() - t0, 0,
                              "FAILED", notes + ["no completed candidate"])
    oos = {c.learner: oof[c.learner][sel] for c in done}
    member_t: dict[str, float] = {}
    if config.member_temperature and not regression and metric_id == "log_loss":
        for c in done:  # one temperature per member on its OOF predictions, before ensemble selection
            t = _temperature(oos[c.learner] / oos[c.learner].sum(axis=1, keepdims=True), y[sel])
            if t != 1.0:
                member_t[c.learner] = t
                oos[c.learner] = _apply_temperature(oos[c.learner], t)
    best = sorted(done, key=lambda c: (-c.score if metric.higher else c.score, rank[c.learner]))[0]
    if len(done) > 1:
        weights, ens = _caruana(oos, y[sel], metric, config.ensemble_rounds)
    else:
        weights, ens = {best.learner: 1.0}, best.score
    by = {c.learner: c for c in cands}
    member: dict[str, list[np.ndarray]] = {}
    for learner, w in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
        cand = by[learner]
        refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
        if config.refit and not (config.bag_only and use_cv) and not (config.neural_bag_only and fam[learner] == "mlp") \
                and not (config.l2 and learner in stacked) \
                and time.perf_counter() + refit_cost <= deadline:
            try:
                est = make(learner, seed, n, cand.iterations)
                X_all, (X_te,) = prep(learner, None, [X_eval])
                _fit3(fam[learner], est, X_all, y_fit, seed, False, max(deadline, time.perf_counter() + refit_cost))
                member[learner] = [inv(_pred3(fam[learner], est, X_te, regression, k))]
                cand.final_mode, cand.seeds = "refit", 1
                continue
            except Exception as exc:
                cand.failure = f"refit {type(exc).__name__}: {exc}"[:300]
        member[learner] = [bag[learner]]
        cand.final_mode = "bag" if use_cv else "holdout_model"
    for s in range(1, config.extra_seeds + 1):
        for learner, _ in sorted(weights.items(), key=lambda kv: (-kv[1], kv[0])):
            cand = by[learner]
            refit_cost = cand.fold_seconds * (1.25 if use_cv else 1.3)
            if cand.final_mode != "refit" or time.perf_counter() + refit_cost > deadline:
                continue
            try:
                est = make(learner, seed + 104729 * s, n, cand.iterations)
                X_all, (X_te,) = prep(learner, None, [X_eval])
                _fit3(fam[learner], est, X_all, y_fit, seed + 104729 * s, False, deadline)
                member[learner].append(inv(_pred3(fam[learner], est, X_te, regression, k)))
                cand.seeds += 1
            except Exception as exc:
                notes.append(f"extra seed {learner}: {type(exc).__name__}"[:120])
    if config.deep_bag and use_cv:  # D: fold models join the refits in each member's average
        for learner in weights:
            if by[learner].final_mode == "refit":
                member[learner].append(bag[learner])
    final = np.zeros((len(X_eval), k))
    for learner, w in weights.items():
        p = np.mean(member[learner], axis=0)
        if learner in member_t:
            p = _apply_temperature(p / p.sum(axis=1, keepdims=True), member_t[learner])
        final += w * p
    temperature = None
    if not regression:
        final = final / final.sum(axis=1, keepdims=True)
        if config.calibrate and metric_id == "log_loss":  # ensemble temperature on its OOF rows, as in V5.4
            oof_ens = sum(w * oos[nm] for nm, w in weights.items())
            oof_ens = oof_ens / oof_ens.sum(axis=1, keepdims=True)
            temperature = _temperature(oof_ens, y[sel])
            if temperature != 1.0:
                final = _apply_temperature(final, temperature)
        if nn_hold is not None:  # one mixing weight between the calibrated ensemble and the holdout model
            hold, nn_h, nn_te = nn_hold
            ens_h = sum(w * (_apply_temperature(oof[nm][hold] / oof[nm][hold].sum(axis=1, keepdims=True), member_t[nm])
                             if nm in member_t else oof[nm][hold]) for nm, w in weights.items())
            ens_h = ens_h / ens_h.sum(axis=1, keepdims=True)
            if temperature is not None and temperature != 1.0:
                ens_h = _apply_temperature(ens_h, temperature)
            grid = [a / 20 for a in range(21)]
            scores = [metric(y[hold], (1 - a) * ens_h + a * nn_h) for a in grid]
            alpha = grid[int(np.argmax(scores) if metric.higher else np.argmin(scores))]
            notes.append(f"{hold_label} alpha {alpha:.2f}")
            if alpha > 0:
                final = (1 - alpha) * final + alpha * nn_te
                weights = {**{nm: w * (1 - alpha) for nm, w in weights.items()}, hold_label: alpha}
    return CoreV56Result(
        execution_class=EXECUTION_CLASS, core_identity=CORE_V5_6_IDENTITY, config=asdict(config), seed=seed,
        selection_scheme="cv" if use_cv else "holdout", candidates=cands, ensemble_weights=weights,
        ensemble_selection_score=ens, temperature=temperature, best_single=best.learner,
        eval_row_ids=tuple(eval_row_ids), eval_predictions=final.tolist(), wall_seconds=time.perf_counter() - t0,
        peak_rss_bytes=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024,
        status="PENDING_INDEPENDENT_SCORING", notes=notes,
    )
