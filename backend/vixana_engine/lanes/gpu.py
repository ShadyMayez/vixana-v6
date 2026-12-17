"""Vixana GPU lane (``research_gpu_lane``, verbatim; ``docs/research/gpu_tier_g1_plan.md``): tabular foundation
models whose weights are commercially usable, run in one GPU worker process while the CPU core trains.

The worker process is started with the ``spawn`` context and ``target=worker``; ``spawn`` pickles ``worker`` by
its qualified name, so the child imports this module (``backend.vixana_engine.lanes.gpu``) by itself, which needs
only the package ``__init__`` (kept import-free) and this file. ``MODELS`` uses ``parents[3]``, which is the
repository root from here exactly as from ``backend/automl/v6/``.

Members (checkpoints from ``artifacts/models/`` only; nothing is downloaded):

- ``kumo:<size>``: NVIDIA Kumo-Tabular v1.0.1 (OpenMDW-1.1), small / medium / large; ECOC above 10 classes,
  999 quantiles for regression (median for MAE, mean otherwise).
- ``tabicl``: TabICLv2 classifier / regressor (BSD-3-Clause).
- ``tabdpt``: TabDPT 1.3 (Apache-2.0); digit decomposition above 10 classes.
- ``nori``: Nori-30M (Apache-2.0), regression only.

Every regressor here predicts a distribution; the point prediction is its median for MAE and its mean otherwise.

Each member gives out-of-fold predictions on the core's own folds (context = the other folds) and test
predictions from the whole training set as context, so it joins ensemble selection and stacking like a CPU
candidate. Context above ``context_rows`` is subsampled (stratified for classification); on running out of GPU
memory the context is halved and the member retried, and a member that still fails is skipped with a note.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import math
import queue as queue_mod
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np

MODELS = Path(__file__).resolve().parents[3] / "artifacts" / "models"
KUMO_DIR = MODELS / "kumo_tabular_v1.0.1"
TABICL_CKPT = {"cls": MODELS / "tabicl" / "tabicl-classifier-v2-20260212.ckpt",
               "reg": MODELS / "tabicl" / "tabicl-regressor-v2-20260212.ckpt"}
TABDPT_WEIGHTS = MODELS / "tabdpt" / "tabdpt1_3.safetensors"
NORI_CKPT = MODELS / "nori_30m" / "nori.pt"
LICENSES = {"kumo": "OpenMDW-1.1", "tabicl": "BSD-3-Clause", "tabdpt": "Apache-2.0", "nori": "Apache-2.0"}
CHUNK = 500  # predicted rows per call: attention is not memory-efficient on pre-Ampere GPUs
MIN_CONTEXT = 500
PROBA_FLOOR = 1e-6


def numeric_view(X: Any, X_other: Any) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Float32 arrays for the FMs: categoricals become their codes (missing = NaN)."""
    import pandas as pd
    cat_idx = [j for j, c in enumerate(X.columns) if isinstance(X[c].dtype, pd.CategoricalDtype)]

    def conv(df: Any) -> np.ndarray:
        out = np.empty(df.shape, dtype=np.float32)
        for j, c in enumerate(df.columns):
            col = df[c]
            out[:, j] = col.cat.codes.replace(-1, np.nan).to_numpy(float) if j in cat_idx else col.to_numpy(float)
        return out

    return conv(X), conv(X_other), cat_idx


def _subsample(n_rows: int, y: np.ndarray, rows: int, regression: bool, seed: int) -> np.ndarray:
    if n_rows <= rows:
        return np.arange(n_rows)
    from sklearn.model_selection import train_test_split
    try:
        keep, _ = train_test_split(np.arange(n_rows), train_size=rows, random_state=seed % (2**31),
                                   stratify=None if regression else y)
    except ValueError:  # a class too rare to stratify
        keep = np.random.default_rng(seed).choice(n_rows, rows, replace=False)
    return np.sort(keep)


def _kumo(size: str, regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray, Xp: np.ndarray,
          cat_idx: list[int], estimators: int, stop_at: float) -> np.ndarray:
    import pandas as pd
    import sdm
    import sdm.models.kumo.tabular.model as km
    km.download_checkpoint = lambda repo_id, filename, revision=None, config_filename=None: str(KUMO_DIR / filename)
    cols = [f"f{j}" for j in range(Xc.shape[1])]
    tr = pd.DataFrame(Xc, columns=cols).assign(target=yc)
    te = pd.DataFrame(Xp, columns=cols)
    overrides = {cols[j]: "categorical" for j in cat_idx}
    overrides["target"] = "numerical" if regression else "categorical"
    st = sdm.infer_stypes(tr, overrides=overrides)
    ttr = sdm.TableTensor.from_pandas(df=tr, stypes=st, device="cuda")
    tte = sdm.TableTensor.from_pandas(df=te, stypes={c: s for c, s in st.items() if c != "target"}, device="cuda")
    m = sdm.models.KumoTabular(task="regression" if regression else "classification", size=size, device="cuda")
    m.fit(x=ttr.drop_columns("target"), y=ttr[:, "target"], num_estimators=estimators)
    parts = []
    for i in range(0, len(te), CHUNK):
        if time.time() > stop_at:
            raise TimeoutError("GPU lane deadline")
        parts.append(m.predict(tte[i:i + CHUNK]).to_pandas())
    m.clear()
    out = pd.concat(parts, ignore_index=True)
    if regression:
        q = out[[c for c in out.columns if str(c).startswith("q")]]
        return (q["q500"] if metric_id == "mae" else q.mean(axis=1)).to_numpy(float)[:, None]
    proba = np.zeros((len(out), k))
    for c in out.columns:
        proba[:, int(float(c))] = out[c].to_numpy(float)
    return proba


def _tabicl(regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray, Xp: np.ndarray, estimators: int, seed: int,
            stop_at: float) -> np.ndarray:
    from tabicl import TabICLClassifier, TabICLRegressor
    kw = dict(n_estimators=estimators, device="cuda", allow_auto_download=False, random_state=seed % (2**31),
              kv_cache=regression or k <= 10)
    if regression:
        m = TabICLRegressor(model_path=str(TABICL_CKPT["reg"]), **kw).fit(Xc, yc)
        point = "median" if metric_id == "mae" else "mean"
        pred = lambda Z: m.predict(Z, output_type=point)[:, None]
    else:
        m = TabICLClassifier(model_path=str(TABICL_CKPT["cls"]), **kw).fit(Xc, yc)
        cols = [int(c) for c in m.classes_]

        def pred(Z: np.ndarray) -> np.ndarray:
            out = np.zeros((len(Z), k))
            out[:, cols] = m.predict_proba(Z)
            return out
    parts = []
    for i in range(0, len(Xp), CHUNK):
        if time.time() > stop_at:
            raise TimeoutError("GPU lane deadline")
        parts.append(pred(Xp[i:i + CHUNK]))
    return np.vstack(parts)


def _bar_median(logits: Any, borders: Any) -> np.ndarray:
    """Median of a bar distribution (bin probabilities over ``borders``), interpolated inside its bin."""
    import torch
    p = torch.softmax(logits.float(), dim=-1).cpu().numpy()
    b = borders.float().cpu().numpy()
    cdf = np.cumsum(p, axis=1)
    j = np.clip((cdf < 0.5).sum(axis=1), 0, p.shape[1] - 1)
    rows = np.arange(len(p))
    before = np.where(j > 0, cdf[rows, np.maximum(j - 1, 0)], 0.0)
    frac = np.clip((0.5 - before) / np.maximum(p[rows, j], 1e-12), 0.0, 1.0)
    return b[j] + frac * (b[j + 1] - b[j])


def _tabdpt(regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray, Xp: np.ndarray, estimators: int, seed: int,
            stop_at: float) -> np.ndarray:
    from tabdpt import TabDPTClassifier, TabDPTRegressor
    kw = dict(device="cuda", use_flash=False, compile=False, verbose=False, model_weight_path=str(TABDPT_WEIGHTS))
    m = (TabDPTRegressor if regression else TabDPTClassifier)(**kw)
    m.fit(Xc, yc)  # fit() returns None
    labels = np.unique(yc).astype(int)
    parts = []
    for i in range(0, len(Xp), CHUNK):
        if time.time() > stop_at:
            raise TimeoutError("GPU lane deadline")
        Z = Xp[i:i + CHUNK]
        if regression and metric_id == "mae":
            full = m.predict(Z, n_ensembles=estimators, seed=seed % (2**31), output_type="full")
            parts.append(_bar_median(full["logits"], full["borders"])[:, None])
        elif regression:
            parts.append(np.asarray(m.predict(Z, n_ensembles=estimators, seed=seed % (2**31)))[:, None])
        else:
            out = np.zeros((len(Z), k))
            out[:, labels] = np.asarray(m.ensemble_predict_proba(Z, n_ensembles=estimators, seed=seed % (2**31)))
            parts.append(out)
    return np.vstack(parts)


def _nori(metric_id: str, Xc: np.ndarray, yc: np.ndarray, Xp: np.ndarray) -> np.ndarray:
    from synthefy_nori import NoriRegressor
    m = NoriRegressor(model_path=str(NORI_CKPT), device="cuda", memory_policy="max_context")
    point = "median" if metric_id == "mae" else "mean"
    return np.asarray(m.fit(Xc, yc).predict(Xp, output_type=point), dtype=float)[:, None]


def fm_predict(member: str, regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray,
               Xp: np.ndarray, cat_idx: list[int], estimators: int, seed: int, stop_at: float) -> np.ndarray:
    import torch
    torch.manual_seed(seed % (2**31))
    model, _, size = member.partition(":")
    if model == "kumo":
        out = _kumo(size or "small", regression, metric_id, k, Xc, yc, Xp, cat_idx, estimators, stop_at)
    elif model == "tabicl":
        out = _tabicl(regression, metric_id, k, Xc, yc, Xp, estimators, seed, stop_at)
    elif model == "tabdpt":
        out = _tabdpt(regression, metric_id, k, Xc, yc, Xp, estimators, seed, stop_at)
    elif model == "nori":
        out = _nori(metric_id, Xc, yc, Xp)
    else:
        raise ValueError(f"unknown GPU member {member}")
    if not regression:
        out = np.clip(np.nan_to_num(out, nan=0.0), PROBA_FLOOR, None)
        out = out / out.sum(axis=1, keepdims=True)
    return out


def is_cuda_oom(exc: BaseException) -> bool:
    """V6 backstop (spec §4): a ``torch.AcceleratorError`` whose message says "out of memory" is an out-of-memory
    error too (the CUDA caching allocator raises it instead of ``OutOfMemoryError`` on some paths)."""
    import torch
    accel = getattr(torch, "AcceleratorError", None)
    return accel is not None and isinstance(exc, accel) and "out of memory" in str(exc).lower()


def predict_stepdown(member: str, regression: bool, metric_id: str, k: int, Xc: np.ndarray, yc: np.ndarray,
                     Xp: np.ndarray, cat_idx: list[int], estimators: int, seed: int, rows: int,
                     stop_at: float, notes: list[str], accel_oom: bool = False) -> np.ndarray:
    """``fm_predict`` on at most ``rows`` context rows; halves the context on GPU out-of-memory. ``accel_oom`` (V6
    backstop, off in the frozen arms): an ``AcceleratorError`` "out of memory" is treated the same way; any other
    ``AcceleratorError`` is re-raised."""
    import torch
    oom_types: tuple = (torch.OutOfMemoryError,)
    if accel_oom and getattr(torch, "AcceleratorError", None) is not None:
        oom_types += (torch.AcceleratorError,)
    while True:
        keep = _subsample(len(Xc), yc, rows, regression, seed)
        try:
            return fm_predict(member, regression, metric_id, k, Xc[keep], yc[keep], Xp, cat_idx, estimators, seed,
                              stop_at)
        except oom_types as exc:
            if not isinstance(exc, torch.OutOfMemoryError) and not is_cuda_oom(exc):
                raise
            torch.cuda.empty_cache()
            rows = min(rows, len(keep)) // 2
            notes.append(f"{member}: out of GPU memory, context -> {rows}")
            if rows < MIN_CONTEXT:
                raise


GBM_MEMBERS = ("xgb_gpu", "cat_gpu")  # P2 (compressed cycle): GPU gradient boosting as a second lane worker
GBM_ROUNDS, GBM_LR, GBM_DEPTH, GBM_PATIENCE, GBM_INNER = 3000, 0.05, 6, 50, 0.1  # the CPU XGBoost defaults


def _gbm_fit_predict(member: str, regression: bool, metric_id: str, k: int, X: np.ndarray, y: np.ndarray,
                     Xps: Sequence[np.ndarray], seed: int) -> list[np.ndarray]:
    """One GPU GBM fit on ``X`` (early stopping on an inner 10% of these rows, never on the scored rows), then
    predictions for each frame of ``Xps``."""
    from sklearn.model_selection import train_test_split
    idx = np.arange(len(y))
    try:
        tr, va = train_test_split(idx, test_size=GBM_INNER, random_state=seed % (2**31),
                                  stratify=None if regression else y)
    except ValueError:
        tr, va = train_test_split(idx, test_size=GBM_INNER, random_state=seed % (2**31))
    if member == "xgb_gpu":
        import xgboost as xgb
        if regression:
            obj = "reg:absoluteerror" if metric_id == "mae" else "reg:squarederror"
        else:
            obj = "binary:logistic" if k == 2 else "multi:softprob"
        m = (xgb.XGBRegressor if regression else xgb.XGBClassifier)(
            n_estimators=GBM_ROUNDS, learning_rate=GBM_LR, max_depth=GBM_DEPTH, subsample=0.8, colsample_bytree=0.8,
            tree_method="hist", device="cuda", objective=obj, early_stopping_rounds=GBM_PATIENCE, n_jobs=1,
            random_state=seed % (2**31), verbosity=0)
        m.fit(X[tr], y[tr], eval_set=[(X[va], y[va])], verbose=False)
    else:
        import catboost as cb
        if regression:
            m = cb.CatBoostRegressor(loss_function="MAE" if metric_id == "mae" else "RMSE", iterations=GBM_ROUNDS,
                                     learning_rate=GBM_LR, depth=GBM_DEPTH, od_type="Iter", od_wait=GBM_PATIENCE,
                                     task_type="GPU", thread_count=1, random_seed=seed % (2**31), verbose=0)
        else:
            m = cb.CatBoostClassifier(loss_function="Logloss" if k == 2 else "MultiClass", iterations=GBM_ROUNDS,
                                      learning_rate=GBM_LR, depth=GBM_DEPTH, od_type="Iter", od_wait=GBM_PATIENCE,
                                      task_type="GPU", thread_count=1, random_seed=seed % (2**31), verbose=0)
        m.fit(X[tr], y[tr], eval_set=(X[va], y[va]))
    out = []
    for Z in Xps:
        if regression:
            out.append(np.asarray(m.predict(Z), dtype=float).reshape(-1, 1))
        else:
            proba, cols = np.zeros((len(Z), k)), [int(c) for c in m.classes_]
            proba[:, cols] = m.predict_proba(Z)
            proba = np.clip(proba, PROBA_FLOOR, None)
            out.append(proba / proba.sum(axis=1, keepdims=True))
    return out


def gbm_oof(member: str, regression: bool, metric_id: str, k: int, X: np.ndarray, y: np.ndarray,
            X_eval: np.ndarray, folds: Sequence[tuple[np.ndarray, np.ndarray]], seed: int,
            stop_at: float) -> tuple[np.ndarray, np.ndarray]:
    """P2: out-of-fold predictions on the core's folds; test = the mean of the fold models (bagging)."""
    oof = np.zeros((len(y), 1 if regression else k))
    test = np.zeros((len(X_eval), 1 if regression else k))
    for tr, va in folds:
        if time.time() > stop_at:
            raise TimeoutError("GPU lane deadline")
        pv, pt = _gbm_fit_predict(member, regression, metric_id, k, X[tr], y[tr], [X[va], X_eval], seed)
        oof[va], test = pv, test + pt / len(folds)
    return oof, test


def member_oof(member: str, regression: bool, metric_id: str, k: int, X: np.ndarray, y: np.ndarray,
               X_eval: np.ndarray, folds: Sequence[tuple[np.ndarray, np.ndarray]], cat_idx: list[int],
               estimators: int, seed: int, rows: int, stop_at: float,
               notes: list[str], accel_oom: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Out-of-fold predictions on ``folds`` and test predictions with all training rows as context."""
    if member in GBM_MEMBERS:
        return gbm_oof(member, regression, metric_id, k, X, y, X_eval, folds, seed, stop_at)
    oof = np.zeros((len(y), 1 if regression else k))
    for tr, va in folds:
        oof[va] = predict_stepdown(member, regression, metric_id, k, X[tr], y[tr], X[va], cat_idx, estimators,
                                   seed, rows, stop_at, notes, accel_oom)
    test = predict_stepdown(member, regression, metric_id, k, X, y, X_eval, cat_idx, estimators, seed, rows,
                            stop_at, notes, accel_oom)
    return oof, test


WATCHDOG_EXIT, WATCHDOG_PERIOD = 75, 0.1  # V6 lane watchdog (spec §4): exit code 75 is the authoritative signal
GIB = 2**30


def watchdog_limit(coef: Sequence[float], cells: int, cap_mb: int) -> float:
    """The lane child's RSS limit in bytes: clamp(baseline + 1.5 GiB, low = baseline + 0.5 GiB, high = 0.6 x cap),
    with baseline = a + b * cells predicted from its own data shape (rows x columns)."""
    a, b = coef
    baseline = a + b * cells
    high = 0.6 * cap_mb * 2**20 if cap_mb else math.inf
    return max(baseline + 0.5 * GIB, min(baseline + 1.5 * GIB, high))


def lane_off_rule(coef: Sequence[float] | None, cells: int, cap_mb: int) -> bool:
    """V6 fixed rule (spec §4): the lane is off in every G arm when baseline + 0.5 GiB > 0.6 x cap."""
    if not coef or not cap_mb:
        return False
    a, b = coef
    return a + b * cells + 0.5 * GIB > 0.6 * cap_mb * 2**20


def _vmrss() -> int:
    with open("/proc/self/status") as fh:
        for line in fh:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    return 0


def _start_watchdog(q: Any, limit: float | None, peak: list, started: float) -> None:
    """V6: a thread in the lane child reads VmRSS every 0.1 s, keeps the peak, and on a breach sends a best-effort
    ``MemoryLimit`` failure and exits with code 75 (the message may be lost; the exit code is authoritative)."""
    import os
    import threading

    def run() -> None:
        while True:
            rss = _vmrss()
            peak[0] = max(peak[0], rss)
            if limit is not None and rss > limit:
                try:
                    q.put(("fail", "?", "MemoryLimit", time.time() - started, []))
                    q.cancel_join_thread()
                finally:
                    os._exit(WATCHDOG_EXIT)
            time.sleep(WATCHDOG_PERIOD)

    threading.Thread(target=run, name="v6-lane-watchdog", daemon=True).start()


def _select_features(X: np.ndarray, y: np.ndarray, regression: bool, cap: int, seed: int) -> np.ndarray:
    """Top ``cap`` columns by LightGBM gain on the training rows (CPU, one quick fit)."""
    import lightgbm as lgb
    est = (lgb.LGBMRegressor if regression else lgb.LGBMClassifier)(
        n_estimators=100, learning_rate=0.1, num_leaves=31, importance_type="gain", n_jobs=1, verbose=-1,
        random_state=seed % (2**31))
    est.fit(X, y)
    return np.sort(np.argsort(-est.feature_importances_, kind="stable")[:cap])


def worker(q: Any, payload: dict) -> None:
    """GPU worker process: runs the members in order and sends each finished one to ``q``."""
    import torch
    torch.set_num_threads(1)
    stop_at = time.time() + payload["seconds"]
    X, y, X_eval, cat_idx = payload["X"], payload["y"], payload["X_eval"], payload["cat_idx"]
    regression = payload["regression"]
    status, peak = payload.get("status", False), [0]
    if status:  # V6 backstops (spec §4); off in the frozen arms
        try:
            with open("/proc/self/oom_score_adj", "w") as fh:
                fh.write("1000")  # the kernel kills the lane child first, never the core
        except OSError:
            pass
        coef = payload.get("watchdog_coef")
        limit = watchdog_limit(coef, X.shape[0] * X.shape[1], payload.get("cap_mb", 0)) if coef else None
        _start_watchdog(q, limit, peak, time.time())
    try:
        defaults = vram_defaults()  # CUDA is first touched here, never in the core's process
        members = [defaults["kumo"] if m == "kumo" else m for m in payload["members"]]
        rows = payload["context_rows"] or defaults["context_rows"]
        q.put(("note", f"gpu lane: {', '.join(members)} on {defaults['gb']:.0f} GB, context {rows}"))
        ctx_info = {"models": members, "context_rows_cap": int(rows), "train_rows": int(X.shape[0]),
                    "cols_in": int(X.shape[1]), "max_features": int(payload["max_features"]), "vram_gb": defaults["gb"]}
        if X.shape[1] > payload["max_features"]:
            cols = _select_features(X, y, regression, payload["max_features"], payload["seed"])
            X, X_eval = X[:, cols], X_eval[:, cols]
            cat_idx = [int(np.searchsorted(cols, j)) for j in cat_idx if j in set(cols.tolist())]
            q.put(("note", f"gpu lane: {len(cols)} of {payload['X'].shape[1]} features (LightGBM gain)"))
        ctx_info["cols_used"] = int(X.shape[1])
        if status:
            q.put(("ctx", ctx_info))
        fallback: dict[str, str] = {}  # A1: "kumo:medium>kumo:small" = try medium, on failure small
        queue_ = list(members)
        while queue_:
            member = queue_.pop(0)
            if ">" in member:
                member, fallback[member.split(">", 1)[0]] = member.split(">", 1)[0], member.split(">", 1)[1]
            if member.startswith("nori") and not regression:
                continue
            start, member_notes = time.time(), []
            try:
                oof, test = member_oof(member, regression, payload["metric_id"], payload["k"], X, y, X_eval,
                                       payload["folds"], cat_idx, payload["estimators"], payload["seed"],
                                       rows, stop_at, member_notes, status)
                q.put(("member", member, oof, test, time.time() - start, member_notes))
            except Exception as exc:
                q.put(("fail", member, f"{type(exc).__name__}: {exc}"[:200], time.time() - start, member_notes))
                if member in fallback and time.time() < stop_at:
                    queue_.insert(0, fallback[member])
                    q.put(("note", f"gpu lane: {member} failed, trying {fallback[member]}"))
            finally:
                torch.cuda.empty_cache()
            if time.time() > stop_at:
                break
    finally:
        if status:
            q.put(("rss", max(peak[0], _vmrss())))
        q.put(("done",))


def vram_defaults() -> dict[str, Any]:
    """Context rows and Kumo size by GPU memory (4 GB development card vs a 24 GB benchmark card)."""
    import torch
    gb = torch.cuda.get_device_properties(0).total_memory / 2**30
    if gb < 6:
        return {"context_rows": 8000, "kumo": "kumo:small", "gb": gb}
    if gb < 16:
        return {"context_rows": 20000, "kumo": "kumo:medium", "gb": gb}
    return {"context_rows": 50000, "kumo": "kumo:large", "gb": gb}


class GpuLane:
    """Starts the worker on the core's folds, then hands back the finished members at ``collect``."""

    def __init__(self, members: Sequence[str], *, task_type: str, metric_id: str, k: int, seed: int,
                 estimators: int = 4, context_rows: int = 0, max_features: int = 300,
                 watchdog_coef: Sequence[float] | None = None, cap_mb: int = 0, status: bool = False):
        self.members, self.task_type, self.metric_id, self.k, self.seed = list(members), task_type, metric_id, k, seed
        self.estimators, self.context_rows, self.max_features = estimators, context_rows, max_features
        self.watchdog_coef, self.cap_mb, self.status = watchdog_coef, cap_mb, status  # V6 backstops (spec §4)
        self.context: dict = {}            # V6: the child's resolved context (models, rows cap, columns, halvings)
        self.kill: int | None = None       # V6: the child's exit code when it was killed (75, -9) or a MemoryLimit
        self.rss_peak: int = 0             # V6: the child's peak RSS, posted at its normal end
        self.proc, self.q, self.notes = None, None, []
        self.results: dict[str, tuple[np.ndarray, np.ndarray, float]] = {}

    def start(self, X: Any, y: np.ndarray, X_eval: Any, folds: Sequence[tuple[np.ndarray, np.ndarray]],
              seconds: float) -> None:
        import multiprocessing as mp
        import os
        try:
            import torch
            if not torch.cuda.is_available():  # does not create a CUDA context in this process
                self.notes.append("gpu lane off: no CUDA device")
                return
        except Exception as exc:  # no torch build with CUDA: run as the CPU core alone
            self.notes.append(f"gpu lane off: {type(exc).__name__}")
            return
        os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")  # inherited by the worker
        Xn, Xe, cat_idx = numeric_view(X, X_eval)
        ctx = mp.get_context("spawn")
        self.q = ctx.Queue()
        payload = {"X": Xn, "y": np.asarray(y), "X_eval": Xe, "cat_idx": cat_idx, "folds": list(folds),
                   "members": self.members, "regression": self.task_type == "REGRESSION", "metric_id": self.metric_id,
                   "k": self.k, "seed": self.seed, "estimators": self.estimators,
                   "context_rows": self.context_rows, "max_features": self.max_features,
                   "seconds": max(1.0, seconds)}
        if self.status:
            payload.update(status=True, watchdog_coef=self.watchdog_coef, cap_mb=self.cap_mb)
        self.proc = ctx.Process(target=worker, args=(self.q, payload), daemon=True)
        self.proc.start()

    def collect(self, wait_until: float) -> dict[str, tuple[np.ndarray, np.ndarray, float]]:
        """Finished members by ``wait_until`` (``time.perf_counter`` clock); the worker is then stopped."""
        if self.proc is None:
            return {}
        if self.status:
            return self._collect_status(wait_until)
        while True:
            remaining = wait_until - time.perf_counter()
            try:
                msg = self.q.get(timeout=max(0.05, remaining)) if remaining > 0 else self.q.get_nowait()
            except queue_mod.Empty:
                self.notes.append("gpu lane: stopped at its deadline")
                break
            if msg[0] == "done":
                break
            if msg[0] == "note":
                self.notes.append(msg[1])
            elif msg[0] == "member":
                _, name, oof, test, secs, extra = msg
                label = "gpu~" + name.replace(":", "_")  # LightGBM rejects ':' in stacked column names
                self.results[label] = (oof, test, secs)
                self.notes += extra + [f"{label}: {secs:.0f}s"]
            else:
                _, name, err, secs, extra = msg
                self.notes += extra + [f"gpu~{name} failed after {secs:.0f}s: {err}"]
        if self.proc.is_alive():
            self.proc.terminate()
        self.proc.join(timeout=10)
        self.proc = None
        return self.results

    def _collect_status(self, wait_until: float) -> dict[str, tuple[np.ndarray, np.ndarray, float]]:
        """V6 (spec §4): poll with a 1 s timeout, checking that the child is alive, so a killed child ends
        ``collect`` within about a second. Kills: exit 75 (watchdog), exit -9 (kernel), or a ``MemoryLimit`` /
        ``MemoryError`` message. A terminate at the deadline (-15) is normal."""
        while True:
            remaining = wait_until - time.perf_counter()
            if remaining <= 0:
                self.notes.append("gpu lane: stopped at its deadline")
                break
            try:
                msg = self.q.get(timeout=min(1.0, remaining))
            except queue_mod.Empty:
                if not self.proc.is_alive():
                    code = self.proc.exitcode
                    if code in (WATCHDOG_EXIT, -9):
                        self.kill = code
                    self.notes.append(f"gpu lane: child exited with code {code}")
                    break
                continue
            if msg[0] == "done":
                break
            if msg[0] == "note":
                self.notes.append(msg[1])
            elif msg[0] == "rss":
                self.rss_peak = int(msg[1])
            elif msg[0] == "ctx":
                self.context = dict(msg[1])
            elif msg[0] == "member":
                _, name, oof, test, secs, extra = msg
                label = "gpu~" + name.replace(":", "_")
                self.results[label] = (oof, test, secs)
                self.notes += extra + [f"{label}: {secs:.0f}s"]
            else:
                _, name, err, secs, extra = msg
                if err == "MemoryLimit" or err.startswith("MemoryError"):
                    self.kill = self.kill or WATCHDOG_EXIT
                self.notes += extra + [f"gpu~{name} failed after {secs:.0f}s: {err}"]
        if self.proc.is_alive():
            self.proc.terminate()
        self.proc.join(timeout=10)
        if self.kill is None and self.proc.exitcode in (WATCHDOG_EXIT, -9):
            self.kill = self.proc.exitcode
        halvings = [int(n.rsplit("-> ", 1)[1]) for n in self.notes if "out of GPU memory, context -> " in n]
        if self.context:
            self.context["halvings"] = halvings  # each step-down's new context rows, in order
        self.proc = None
        return self.results


def lane_seconds(t0: float, budget: float | None, share: float) -> float:
    """Wall seconds the lane gets: ``share`` of the core budget from ``t0`` (perf_counter clock)."""
    return (t0 + share * budget - time.perf_counter()) if budget else math.inf


# ---------------------------------------------------------------- P2: predict-time replay (engine_P2_contract.md §3)
def predict_worker(q: Any, payload: dict) -> None:
    """Predict-only twin of ``worker`` (P2): for each requested member, the test prediction ``member_oof`` makes,
    ``predict_stepdown(..., X, y, X_eval, ...)`` with every training row as context, on new rows. Member names,
    context rows and the LightGBM-gain column cut are derived exactly as ``worker`` derives them (same GPU, same
    seed); there is no deadline."""
    import torch
    torch.set_num_threads(1)
    stop_at = time.time() + payload["seconds"]
    X, y, X_eval, cat_idx = payload["X"], payload["y"], payload["X_eval"], payload["cat_idx"]
    regression = payload["regression"]
    try:
        defaults = vram_defaults()
        members = [defaults["kumo"] if m == "kumo" else m for m in payload["members"]]
        rows = payload["context_rows"] or defaults["context_rows"]
        if X.shape[1] > payload["max_features"]:
            cols = _select_features(X, y, regression, payload["max_features"], payload["seed"])
            X, X_eval = X[:, cols], X_eval[:, cols]
            cat_idx = [int(np.searchsorted(cols, j)) for j in cat_idx if j in set(cols.tolist())]
        for member in members:
            label = "gpu~" + member.replace(":", "_")
            if label not in payload["labels"]:
                continue
            member_notes: list[str] = []
            try:
                test = predict_stepdown(member, regression, payload["metric_id"], payload["k"], X, y, X_eval, cat_idx,
                                        payload["estimators"], payload["seed"], rows, stop_at, member_notes)
                q.put(("member", label, test, member_notes))
            except Exception as exc:
                q.put(("fail", label, f"{type(exc).__name__}: {exc}"[:200], member_notes))
            finally:
                torch.cuda.empty_cache()
    finally:
        q.put(("done",))


def lane_predict(labels: Sequence[str], members: Sequence[str], *, task_type: str, metric_id: str, k: int,
                 seed: int, estimators: int, context_rows: int, max_features: int, X: Any, y: np.ndarray,
                 X_eval: Any) -> dict[str, np.ndarray]:
    """P2: test predictions of the lane members ``labels`` (``gpu~...``) for the rows of ``X_eval``, in a spawned
    worker as at fit time (CUDA never touches this process). Raises if a member cannot predict: the fitted
    ensemble cannot be replayed without it."""
    import multiprocessing as mp
    import os
    if not labels:
        return {}
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    Xn, Xe, cat_idx = numeric_view(X, X_eval)
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    payload = {"X": Xn, "y": np.asarray(y), "X_eval": Xe, "cat_idx": cat_idx, "members": list(members),
               "labels": list(labels), "regression": task_type == "REGRESSION", "metric_id": metric_id, "k": k,
               "seed": seed, "estimators": estimators, "context_rows": context_rows, "max_features": max_features,
               "seconds": math.inf}
    proc = ctx.Process(target=predict_worker, args=(q, payload), daemon=True)
    proc.start()
    out: dict[str, np.ndarray] = {}
    errors: list[str] = []
    try:
        while True:
            try:
                msg = q.get(timeout=5.0)
            except queue_mod.Empty:
                if not proc.is_alive():  # the worker died without its "done" message
                    errors.append(f"worker exited with code {proc.exitcode}")
                    break
                continue
            if msg[0] == "done":
                break
            if msg[0] == "member":
                out[msg[1]] = msg[2]
            else:
                errors.append(f"{msg[1]}: {msg[2]}")
    finally:
        proc.join(timeout=10)
        if proc.is_alive():
            proc.terminate()
    missing = [label for label in labels if label not in out]
    if missing:
        raise RuntimeError(f"GPU lane members could not predict: {missing}; {errors}")
    return out
