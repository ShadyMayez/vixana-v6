"""The results notebook's plain-code rebuild: Vixana's data preparation and final models, written out as ordinary
pandas, scikit-learn, LightGBM, CatBoost and XGBoost code that never imports Vixana.

What it reads from a trained model (V5.7.1; G-final where it has the same parts):

- ``model.prep._plan``: what the preparation decided per column (drop, number, number written as text, category, date,
  text), and the columns it dropped as duplicates;
- ``model.core.weights`` and ``model.core.members``: the blend's members and the fitted estimator objects, whose
  ``get_params()`` are the exact settings each member trained with.

Members that are not plain library estimators (Vixana's own neural network, the pretrained TabICL model, the stacked
second level) are left out and listed; the blend is renormalised over the rest. The notebook then shows its own score
next to Vixana's, with the difference: close, not identical, by design (owner, 2026-11-17).
"""

from __future__ import annotations

import inspect
import json
import math
from typing import Any

import numpy as np

LIBRARY = {"lightgbm": "LightGBM", "catboost": "CatBoost", "xgboost": "XGBoost"}  # the rest: scikit-learn
PLAIN_FAMILIES = ("lightgbm", "catboost", "xgboost", "hist_gradient_boosting", "extra_trees", "random_forest",
                  "linear", "knn")
EARLY_STOPPED = ("lightgbm", "catboost", "xgboost")
DROP_PARAMS = {"callbacks"}


class Unrenderable(Exception):
    """An object the notebook cannot write as plain constructor code."""


# ------------------------------------------------------------------ objects -> code
def _public_path(cls: type) -> str:
    """The shortest public module that exports ``cls`` (sklearn.linear_model, not sklearn.linear_model._logistic)."""
    import importlib

    parts = cls.__module__.split(".")
    for i in range(1, len(parts) + 1):
        mod = ".".join(parts[:i])
        if any(p.startswith("_") for p in parts[:i]):
            break
        try:
            if getattr(importlib.import_module(mod), cls.__name__, None) is cls:
                return mod
        except ImportError:
            continue
    if any(p.startswith("_") for p in parts):
        raise Unrenderable(f"{cls.__module__}.{cls.__name__} is not public")
    return cls.__module__


def _defaults(cls: type) -> dict[str, Any]:
    try:
        sig = inspect.signature(cls.__init__)
    except (TypeError, ValueError):
        return {}
    return {p.name: p.default for p in sig.parameters.values() if p.default is not inspect.Parameter.empty}


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    try:
        if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
            return False
        same = a == b
        return bool(same) if not isinstance(same, np.ndarray) else bool(same.all())
    except Exception:  # noqa: BLE001 - incomparable values count as different
        return False


def render(obj: Any, imports: set[str], depth: int = 0) -> str:
    """Python source that rebuilds ``obj``: estimators by their non-default parameters, plain values by repr."""
    if obj is None or isinstance(obj, (bool, str)):
        return repr(obj)
    if isinstance(obj, np.generic):
        obj = obj.item()
    if isinstance(obj, int):
        return repr(obj)
    if isinstance(obj, float):
        if math.isnan(obj):
            imports.add("import numpy as np")
            return "np.nan"
        return repr(obj)
    if isinstance(obj, np.ndarray):
        return render(obj.tolist(), imports, depth)
    if isinstance(obj, list):
        return _wrap("[", [render(v, imports, depth + 1) for v in obj], "]", depth)
    if isinstance(obj, tuple):
        inner = [render(v, imports, depth + 1) for v in obj]
        return _wrap("(", inner, ",)" if len(obj) == 1 else ")", depth)
    if isinstance(obj, dict):
        return _wrap("{", [f"{render(k, imports)}: {render(v, imports, depth + 1)}" for k, v in obj.items()], "}", depth)
    if type(obj).__name__ == "make_column_selector":
        imports.add("from sklearn.compose import make_column_selector")
        args = [f"{k}={render(getattr(obj, k), imports)}" for k in ("pattern", "dtype_include", "dtype_exclude")
                if getattr(obj, k, None) is not None]
        return f"make_column_selector({', '.join(args)})"
    if isinstance(obj, type) and obj.__module__ in ("numpy", "builtins"):
        if obj.__module__ == "numpy":
            imports.add("import numpy as np")
            return f"np.{obj.__name__}"
        return obj.__name__
    if hasattr(obj, "get_params"):
        cls = type(obj)
        mod = _public_path(cls)
        imports.add(f"from {mod} import {cls.__name__}")
        defaults = _defaults(cls)
        args = []
        for k, v in obj.get_params(deep=False).items():
            if k in DROP_PARAMS or (k in defaults and _same(v, defaults[k])):
                continue
            args.append(f"{k}={render(v, imports, depth + 1)}")
        return _wrap(f"{cls.__name__}(", args, ")", depth)
    raise Unrenderable(f"cannot write {type(obj).__name__} as code")


def _wrap(open_: str, items: list[str], close: str, depth: int, width: int = 88) -> str:
    """One line when it fits, else one item per line, indented one level deeper than ``depth``."""
    flat = open_ + ", ".join(items) + close
    if len(flat) + 4 * depth <= width and "\n" not in flat:
        return flat
    pad = "    " * (depth + 1)
    return open_ + "\n" + "".join(f"{pad}{i},\n" for i in items) + "    " * depth + close.lstrip(",")


# ------------------------------------------------------------------ the model's parts
def _fitted(node: Any) -> list[Any]:
    """Every fitted estimator under a member's bag structure (lists/tuples of weights, row indices, estimators)."""
    if hasattr(node, "fit") and hasattr(node, "predict"):
        return [node]
    if isinstance(node, (list, tuple)):
        return [e for x in node for e in _fitted(x)]
    return []


def _trees(est: Any) -> int | None:
    for attr in ("best_iteration_", "tree_count_", "n_iter_"):
        v = getattr(est, attr, None)
        if isinstance(v, (int, np.integer)) and v > 0:
            return int(v)
    v = getattr(est, "best_iteration", None)
    return int(v) + 1 if isinstance(v, (int, np.integer)) else None


def members(model: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The blend's members as plain code (name, family, weight, constructor source, imports, trees used), and the
    members left out with the reason."""
    core = getattr(model, "core", None)
    weights = dict(getattr(core, "weights", None) or {})
    fam = getattr(core, "fam", None) or {}
    board = {r["model"]: r for r in model.leaderboard()}
    kept, left = [], []
    for name, w in sorted(weights.items(), key=lambda kv: -kv[1]):
        if w <= 0:
            continue
        family = fam.get(name, name.split("#")[0])
        ests = _fitted((getattr(core, "members", None) or {}).get(name))
        why = ""
        if name.startswith("l2~"):
            why = "second-level (stacked) model"
        elif family not in PLAIN_FAMILIES:
            why = {"mlp": "Vixana's own neural network (PyTorch)"}.get(family, f"{family} is not a plain library model")
        elif not ests:
            why = "no fitted estimator kept"
        if not why:
            imports: set[str] = set()
            try:
                code = render(ests[0], imports, depth=2)
            except Unrenderable as exc:
                why = str(exc)
            else:
                trees = [t for t in (_trees(e) for e in ests) if t]
                kept.append({"name": name, "family": family, "weight": float(w), "code": code,
                             "imports": sorted(imports), "trees": int(np.median(trees)) if trees else None,
                             "cv_score": board.get(name, {}).get("cv_score")})
                continue
        left.append({"name": name, "weight": float(w), "why": why})
    # the pretrained foundation model blended outside the core (TabICL)
    for r in board.values():
        if r["status"] == "COMPLETED" and r["model"] not in weights and (r.get("ensemble_weight") or 0) > 0:
            left.append({"name": r["model"], "weight": float(r["ensemble_weight"]),
                         "why": "pretrained TabICL foundation model, blended with the rest"})
    return kept, left


def fallback_member(model: Any, seed: int, threads: int) -> dict[str, Any]:
    """When no blend member is a plain model: LightGBM with the settings Vixana starts its LightGBM from."""
    regression = model.task_type == "REGRESSION"
    cls = "LGBMRegressor" if regression else "LGBMClassifier"
    return {"name": "lightgbm", "family": "lightgbm", "weight": 1.0, "trees": None, "cv_score": None,
            "imports": [f"from lightgbm import {cls}"],
            "code": (f"{cls}(n_estimators=3000, learning_rate=0.05, colsample_bytree=0.8, reg_lambda=1.0, "
                     f"random_state={seed}, n_jobs={threads}, verbose=-1)")}


def prep_plan(model: Any) -> dict[str, Any]:
    """Per original column: what the preparation did. Falls back to the prep report when the plan is not kept."""
    prep = getattr(model, "prep", None)
    plan = dict(getattr(prep, "_plan", None) or {})
    if not plan:
        rep = getattr(model, "prep_report", None) or model.summary().get("prep_report") or {}
        for c in rep.get("dropped_constant", []) + rep.get("dropped_id", []):
            plan[c] = ("drop",)
    out: dict[str, Any] = {"drop": [], "numtext": [], "dates": [], "text": [], "keep_text": [], "cats": [], "nums": []}
    for c, p in plan.items():
        kind = p[0]
        if kind == "drop":
            out["drop"].append(c)
        elif kind == "numtext":
            out["numtext"].append(c)
        elif kind == "date":
            out["dates"].append([c, bool(p[1])])
        elif kind == "text":
            out["text"].append(c)
            if p[1]:
                out["keep_text"].append(c)
        elif kind == "cat":
            out["cats"].append(c)
        else:
            out["nums"].append(c)
    out["duplicates"] = list(getattr(prep, "_dups", None) or [])
    svd = 0
    for c in out["text"]:
        parts = (getattr(prep, "_text", None) or {}).get(c)
        if parts and parts[2] is not None:
            svd = int(getattr(parts[2], "n_components", 0) or 0)
    out["svd"] = svd
    out["known"] = bool(plan)
    return out


# ------------------------------------------------------------------ notebook source
PREP_HELPERS = '''import re
import numpy as np
import pandas as pd

def to_number(v):
    """'1,234.5', '$12', '(3)', '45%' -> a number, as Vixana reads numbers written as text."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if not isinstance(v, str):
        return float(v)
    s = v.strip().replace(" ", "")
    neg = s.startswith("(") and s.endswith(")")
    s = re.sub(r"[()$€£¥,%]", "", s)
    try:
        x = float(s)
    except ValueError:
        return np.nan
    return -x if neg else x

def date_features(name, d):
    """Calendar parts of a date column, with cyclic month and weekday and a missing flag."""
    f = {f"{name}__days": (d - pd.Timestamp("1970-01-01")).dt.total_seconds() / 86400}
    for part in ("year", "month", "day", "dayofweek", "dayofyear"):
        f[f"{name}__{part}"] = getattr(d.dt, part).astype(float)
    hours = d.dt.hour + d.dt.minute / 60
    if (hours.fillna(0) != 0).any():
        f[f"{name}__hour"] = hours
        f[f"{name}__hour_sin"], f[f"{name}__hour_cos"] = np.sin(2 * np.pi * hours / 24), np.cos(2 * np.pi * hours / 24)
    f[f"{name}__month_sin"], f[f"{name}__month_cos"] = np.sin(2 * np.pi * d.dt.month / 12), np.cos(2 * np.pi * d.dt.month / 12)
    f[f"{name}__weekday_sin"] = np.sin(2 * np.pi * d.dt.dayofweek / 7)
    f[f"{name}__weekday_cos"] = np.cos(2 * np.pi * d.dt.dayofweek / 7)
    f[f"{name}__missing"] = d.isna().astype(float)
    return pd.DataFrame(f, index=d.index)

def text_features(name, s):
    """Simple counts from a free-text column (Vixana also adds TF-IDF summaries; see the next cell)."""
    s = s.where(s.map(lambda v: isinstance(v, str)), "")
    n = s.str.len().clip(lower=1)
    return pd.DataFrame({f"{name}__chars": s.str.len().astype(float), f"{name}__words": s.str.split().str.len().astype(float),
                         f"{name}__upper": s.str.count(r"[A-Z]") / n, f"{name}__digits": s.str.count(r"[0-9]") / n,
                         f"{name}__punct": s.str.count(r"[!?.,;:]").astype(float)}, index=s.index)
'''


def prep_source(plan: dict[str, Any]) -> str:
    """``prepare(raw, fit)``: the table as the models see it. ``fit`` learns the category levels (and the text
    summaries) from the training rows only."""
    lines = [
        f"DROP = {plan['drop']!r}  # ID-like, constant or empty columns",
        f"NUMBERS_AS_TEXT = {plan['numtext']!r}",
        f"DATES = {plan['dates']!r}  # [column, day first?]",
        f"TEXT = {plan['text']!r}",
        f"TEXT_ALSO_AS_CATEGORY = {plan['keep_text']!r}",
        f"DUPLICATES = {plan['duplicates']!r}  # derived columns equal to another one, or constant",
        f"SVD_DIMS = {plan['svd'] or 64}",
        f"CATEGORIES = {sorted(set(plan['cats'] + plan['keep_text']))!r}  # columns Vixana treats as categories",
        "LEVELS = {}  # category levels, learned from the training rows",
        "TEXT_MODELS = {}",
        "",
        "def prepare(raw, fit=False):",
        "    parts = []",
        "    X = raw.drop(columns=[c for c in DROP if c in raw.columns])",
        "    for c in NUMBERS_AS_TEXT:",
        "        X[c] = X[c].map(to_number)",
        "    parsed = {}",
        "    for c, dayfirst in DATES:",
        "        d = pd.to_datetime(X.pop(c), errors='coerce', dayfirst=dayfirst, format='mixed', utc=True).dt.tz_convert(None)",
        "        parsed[c] = d",
        "        parts.append(date_features(c, d))",
        "    names = list(parsed)",
        "    for i in range(len(names)):",
        "        for j in range(i + 1, len(names)):",
        "            gap = (parsed[names[j]] - parsed[names[i]]).dt.total_seconds() / 86400",
        "            parts.append(gap.rename(f'{names[j]}__minus__{names[i]}__days').to_frame())",
        "    for c in TEXT:",
        "        s = X[c] if c in TEXT_ALSO_AS_CATEGORY else X.pop(c)",
        "        parts.append(text_features(c, s))",
        "        docs = s.where(s.map(lambda v: isinstance(v, str)), '')",
        "        if fit:",
        "            from sklearn.decomposition import TruncatedSVD",
        "            from sklearn.feature_extraction.text import TfidfVectorizer",
        "            tfidf = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=20000, sublinear_tf=True)",
        "            M = tfidf.fit_transform(docs)",
        "            svd = TruncatedSVD(n_components=max(1, min(SVD_DIMS, M.shape[1] - 1)), random_state=SEED).fit(M)",
        "            TEXT_MODELS[c] = (tfidf, svd)",
        "        tfidf, svd = TEXT_MODELS[c]",
        "        Z = svd.transform(tfidf.transform(docs))",
        "        parts.append(pd.DataFrame(Z, index=X.index, columns=[f'{c}__svd{j}' for j in range(Z.shape[1])]))",
        "    X = pd.concat([X] + parts, axis=1)",
        "    X = X.drop(columns=[c for c in DUPLICATES if c in X.columns])",
        "    for c in X.columns:  # categories (levels from the training rows); everything else is a number",
        "        if c in CATEGORIES or (not CATEGORIES and not pd.api.types.is_numeric_dtype(X[c])) or pd.api.types.is_bool_dtype(X[c]):",
        "            s = X[c].map(lambda v: None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v))",
        "            if fit:",
        "                LEVELS[c] = sorted({v for v in s.dropna()})",
        "            X[c] = pd.Categorical(s, categories=LEVELS.get(c, []))",
        "        else:",
        "            X[c] = pd.to_numeric(X[c], errors='coerce').astype(float)",
        "    return X[sorted(X.columns)]  # Vixana orders the columns by name",
    ]
    return "\n".join(lines)


FIT_SOURCE = '''from sklearn.model_selection import train_test_split

def view(family, X):
    """Each library's input: CatBoost takes categories as text, Extra Trees as integer codes, the rest as they are."""
    if family == "catboost":
        return X.apply(lambda s: s.astype(str) if isinstance(s.dtype, pd.CategoricalDtype) else s)
    if family in ("extra_trees", "random_forest"):
        return X.apply(lambda s: s.cat.codes.replace(-1, np.nan).astype(float) if isinstance(s.dtype, pd.CategoricalDtype) else s)
    return X

def fit_model(family, est, X, y):
    """Boosted trees stop early on 10% of their training rows, as Vixana does; the rest fit as usual."""
    V = view(family, X)
    if family in ("lightgbm", "catboost", "xgboost"):
        tr, va = train_test_split(np.arange(len(y)), test_size=0.1, random_state=SEED,
                                  stratify=None if REGRESSION else y)
        if family == "lightgbm":
            import lightgbm as lgb
            est.fit(V.iloc[tr], y[tr], eval_set=[(V.iloc[va], y[va])], callbacks=[lgb.early_stopping(50, verbose=False)])
        elif family == "catboost":
            cats = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
            est.fit(V.iloc[tr], y[tr], cat_features=cats, eval_set=(V.iloc[va], y[va]), use_best_model=True)
        else:
            est.fit(V.iloc[tr], y[tr], eval_set=[(V.iloc[va], y[va])], verbose=False)
        return est
    return est.fit(V, y)

def predict_model(family, est, X):
    """Regression: the prediction. Classification: one probability column per class in CLASSES order."""
    V = view(family, X)
    if REGRESSION:
        return np.asarray(est.predict(V), dtype=float)
    out = np.zeros((len(X), len(CLASSES)))
    out[:, [int(c) for c in est.classes_]] = est.predict_proba(V)
    return out
'''


def build(model: Any, *, target_col: str, data_file: str, test_file: str | None, reported: dict[str, Any],
          seed: int, threads: int) -> tuple[list[tuple[str, str]], dict[str, Any]]:
    """The notebook's plain-code part as (kind, source) cells, and facts for the markdown around it."""
    regression = model.task_type == "REGRESSION"
    classes = [str(c) for c in model.class_order]
    core = getattr(model, "core", None)
    kept, left = members(model)
    fallback = not kept
    if fallback:
        kept = [fallback_member(model, seed, threads)]
    total = sum(m["weight"] for m in kept)
    for m in kept:
        m["share"] = m["weight"] / total
    plan = prep_plan(model)
    log_target = bool(getattr(core, "log_target", False)) and regression
    temperature = getattr(core, "temperature", None)
    primary = model.metric_id
    imports = sorted({i for m in kept for i in m["imports"]})

    cells: list[tuple[str, str]] = []
    cells.append(("code",
                  "from pathlib import Path\nimport json\n"
                  + PREP_HELPERS.split("import numpy as np\nimport pandas as pd\n", 1)[0]
                  + "import numpy as np\nimport pandas as pd\n\n"
                  f"SEED = {seed}\nTHREADS = {threads}\nTARGET = {target_col!r}\nREGRESSION = {regression}\n"
                  + ("" if regression else f"CLASSES = {classes!r}  # class order; probabilities follow it\n")
                  + "RUN_DIR = Path.cwd()  # this notebook's folder: the experiment's output folder\n"
                  "reported = json.loads((RUN_DIR / 'metrics.json').read_text())  # Vixana's scores, to compare with\n\n"
                  f"raw = pd.read_csv(RUN_DIR / {data_file!r})\n"
                  "raw = raw[raw[TARGET].notna()].reset_index(drop=True)\n"
                  + ("y = raw[TARGET].astype(float).to_numpy()\n" if regression else
                     "label = raw[TARGET].map(lambda v: str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))\n"
                     "y = label.map({c: i for i, c in enumerate(CLASSES)}).to_numpy()\n")
                  + "print(raw.shape[0], 'rows,', raw.shape[1] - 1, 'feature columns')\nraw.head()"))
    cells.append(("md", "## 3. Prepare the data\n\nThe same decisions Vixana made on this table, as pandas code. "
                        + _prep_summary(plan)))
    cells.append(("code", PREP_HELPERS.split("import pandas as pd\n", 1)[1].lstrip()))
    cells.append(("code", prep_source(plan) + "\n\nX_all = prepare(raw.drop(columns=[TARGET]), fit=True)\n"
                                              "print(X_all.shape[1], 'model columns')\nX_all.dtypes.value_counts()"))
    member_rows = "\n".join(
        f"| `{m['name']}` | {LIBRARY.get(m['family'], 'scikit-learn')} | {m['share']:.3f} | "
        + (f"{m['cv_score']:.5g}" if isinstance(m.get("cv_score"), (int, float)) else "")
        + f" | {m['trees'] or ''} |" for m in kept)
    left_rows = "".join(f"\n- `{m['name']}` (weight {m['weight']:.3f}): {m['why']}" for m in left)
    cells.append(("md",
                  "## 4. The models and their settings\n\n"
                  + ("No member of Vixana's blend is a plain library model (it used its own neural network or the "
                     "pretrained TabICL model), so this notebook uses **LightGBM with the settings Vixana starts "
                     "from**." if fallback else
                     "Vixana's final model is a weighted blend. These members are plain library models; their "
                     "settings below are read from the fitted models Vixana kept (`get_params()`), so they are the "
                     "exact hyperparameters.")
                  + "\n\n| member | library | blend share | Vixana CV score | trees used (median over folds) |\n"
                  "|---|---|---|---|---|\n" + member_rows
                  + (("\n\nLeft out (the blend is re-weighted over the members above):" + left_rows) if left else "")
                  + ("\n\nThe target is skewed, so the models learn its logarithm and predictions are turned back "
                     "with `exp` (as Vixana does)." if log_target else "")))
    blend = ",\n".join(f"        {m['name']!r}: ({m['share']!r}, {m['family']!r}, {m['code']})" for m in kept)
    cells.append(("code", "\n".join(imports) + "\n\n"
                  "def make_models():\n"
                  "    \"\"\"name -> (blend share, library, a fresh unfitted model with Vixana's settings).\"\"\"\n"
                  "    return {\n" + blend + ",\n    }\n\n"
                  "for name, (share, family, est) in make_models().items():\n"
                  "    print(f'{share:.3f}  {name}  ({type(est).__name__})')"))
    cells.append(("code", FIT_SOURCE))
    fit_target = "np.log(y[tr])" if log_target else "y[tr]"
    back = "np.exp(p)" if log_target else "p"
    temp = (f"\nTEMPERATURE = {float(temperature)!r}  # Vixana's probability calibration\n"
            "def calibrate(p):\n    q = np.clip(p, 1e-15, 1) ** (1 / TEMPERATURE)\n    return q / q.sum(axis=1, keepdims=True)\n"
            if temperature and not regression else "\ndef calibrate(p):\n    return p\n")
    cells.append(("md",
                  "## 5. Retrain and evaluate\n\n"
                  "Five-fold cross-validation: each fold's models train on the other folds' rows (preparation "
                  "included) and predict rows they never saw. The blend of those predictions is scored with the "
                  "same metrics Vixana reports."))
    cells.append(("code", temp + "\n"
                  "from sklearn.model_selection import KFold, StratifiedKFold\n\n"
                  "def fit_blend(X, y_fit):\n"
                  "    fitted = []\n"
                  "    for name, (share, family, est) in make_models().items():\n"
                  "        fitted.append((share, family, fit_model(family, est, X, y_fit)))\n"
                  "    return fitted\n\n"
                  "def predict_blend(fitted, X):\n"
                  f"    p = sum(share * predict_model(family, est, X) for share, family, est in fitted)\n"
                  f"    return {back} if REGRESSION else calibrate(p)\n\n"
                  "splitter = (KFold if REGRESSION else StratifiedKFold)(5, shuffle=True, random_state=SEED)\n"
                  "oof = np.zeros(len(raw)) if REGRESSION else np.zeros((len(raw), len(CLASSES)))\n"
                  "features = raw.drop(columns=[TARGET])\n"
                  "for k, (tr, va) in enumerate(splitter.split(features, y)):\n"
                  "    LEVELS.clear(); TEXT_MODELS.clear()\n"
                  "    X_tr = prepare(features.iloc[tr], fit=True)\n"
                  "    X_va = prepare(features.iloc[va])\n"
                  f"    fitted = fit_blend(X_tr, {fit_target})\n"
                  "    oof[va] = predict_blend(fitted, X_va)\n"
                  "    print(f'fold {k + 1}/5 done')"))
    cells.append(("code", _score_code(model.task_type, classes)))
    cells.append(("code",
                  "mine = vixana_scores(y if REGRESSION else np.array(CLASSES, dtype=object)[y], oof)\n"
                  "rows = [{'metric': m, 'this notebook': v, 'Vixana (out-of-fold)': reported['oof'].get(m)} for m, v in mine.items()]\n"
                  "result = pd.DataFrame(rows)\n"
                  "result['difference'] = result['this notebook'] - result['Vixana (out-of-fold)']\n"
                  f"head = result[result.metric == {primary!r}].iloc[0]\n"
                  "print(f\"{head.metric}: this notebook {head['this notebook']:.5f}, Vixana {head['Vixana (out-of-fold)']:.5f}, \"\n"
                  "      f\"difference {head['difference']:+.5f}\")\n"
                  "result"))
    if test_file:
        cells.append(("md", "### The test file\n\nThe blend now trains on every training row and predicts the "
                            "separate test file, which no model has seen."))
        cells.append(("code",
                      "LEVELS.clear(); TEXT_MODELS.clear()\n"
                      "X_all = prepare(features, fit=True)\n"
                      f"final = fit_blend(X_all, {'np.log(y)' if log_target else 'y'})\n"
                      f"test = pd.read_csv(RUN_DIR / {test_file!r})\n"
                      "test = test[test[TARGET].notna()].reset_index(drop=True)\n"
                      "truth = test[TARGET].astype(float) if REGRESSION else "
                      "test[TARGET].map(lambda v: str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))\n"
                      "test_scores = vixana_scores(truth, predict_blend(final, prepare(test.drop(columns=[TARGET]))))\n"
                      "pd.DataFrame([{'metric': m, 'this notebook': v, 'Vixana (test)': reported.get('test', {}).get(m)}"
                      " for m, v in test_scores.items()])"))
    else:
        cells.append(("md", "## 6. Train on every row and predict\n\nThe final models train on all rows; "
                            "`predict_blend` then scores new rows with the same columns (without the target)."))
        cells.append(("code",
                      "LEVELS.clear(); TEXT_MODELS.clear()\n"
                      "X_all = prepare(features, fit=True)\n"
                      f"final = fit_blend(X_all, {'np.log(y)' if log_target else 'y'})\n"
                      "new_rows = features.head(10)  # replace with your own table\n"
                      "pred = predict_blend(final, prepare(new_rows))\n"
                      + ("pd.DataFrame({TARGET: raw[TARGET].head(10), 'prediction': pred})" if regression else
                         "pd.DataFrame(pred, columns=CLASSES).assign(prediction=np.array(CLASSES)[pred.argmax(axis=1)],"
                         " actual=raw[TARGET].head(10).values)")))
    facts = {"kept": kept, "left": left, "fallback": fallback, "plan": plan}
    return cells, facts


def _prep_summary(plan: dict[str, Any]) -> str:
    said = []
    if plan["drop"]:
        said.append(f"drops {', '.join(f'`{c}`' for c in plan['drop'])} (IDs, constant or empty)")
    if plan["numtext"]:
        said.append(f"reads {', '.join(f'`{c}`' for c in plan['numtext'])} as numbers")
    if plan["dates"]:
        said.append(f"turns the dates {', '.join(f'`{c}`' for c, _ in plan['dates'])} into calendar features")
    if plan["text"]:
        said.append(f"summarises the free text in {', '.join(f'`{c}`' for c in plan['text'])} (counts and a TF-IDF "
                    "summary; Vixana also adds out-of-fold text-model scores, which this notebook leaves out)")
    if plan["duplicates"]:
        said.append(f"drops derived columns that repeat another one ({', '.join(f'`{c}`' for c in plan['duplicates'])})")
    said.append("keeps text columns as categories and everything else as numbers")
    return "It " + "; ".join(said) + "." + ("" if plan["known"] else
                                             " (This model did not keep its full preparation plan; the steps are "
                                             "rebuilt from its report.)")


def _score_code(task_type: str, classes: list[str]) -> str:
    from .vixana_core_v5_7_outputs import _score_code as score

    return score(task_type, classes)


def facts_json(facts: dict[str, Any]) -> str:
    return json.dumps({"members": [{k: m[k] for k in ("name", "family", "share")} for m in facts["kept"]],
                       "left_out": facts["left"], "fallback": facts["fallback"]})
