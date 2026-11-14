"""Portfolio B for Core V5.2: configuration space, meta-evaluation on the design split, greedy selection.

Pre-registered in ``docs/research/v5_2_preregistration.md``. Meta-evaluation uses only fold-0 training rows
of design datasets (inner seeded 80/20 split, ≤ 20,000 training rows, 30 s per fit); no outer held-out rows
and no confirmation dataset are touched.

    python3 -m tools.research.portfolio meta --cpu-offset 0 --datasets 44958 ...
    python3 -m tools.research.portfolio build
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

from tools.research.corpus import FOLDS, specs
from tools.research.datasets import REPO
from tools.research.dev_suite import folds, load_dev

SPACE_SEED = 20261030
PER_FAMILY = 16
PORTFOLIO_SIZE = 12  # configurations added to the five defaults
MAX_ROWS = 20000
FIT_SECONDS = 30.0
DEFAULTS = ("linear", "lightgbm", "hist_gradient_boosting", "extra_trees", "catboost")
META_DIR = REPO / "artifacts" / "research_runs" / "portfolio_meta"
OUT = REPO / "docs" / "research" / "v5_2_portfolio.json"


def space() -> list[dict]:
    """Fixed, seeded configuration list (the defaults are the plain family names)."""
    rng = np.random.default_rng(SPACE_SEED)
    log = lambda lo, hi: float(np.exp(rng.uniform(np.log(lo), np.log(hi))))
    ilog = lambda lo, hi: int(round(log(lo, hi)))
    items: list[dict] = []

    def add(family: str, params: dict) -> None:
        items.append({"name": f"{family}#p{sum(i['family'] == family for i in items):02d}", "family": family,
                      "params": params})

    for _ in range(PER_FAMILY):
        add("lightgbm", dict(learning_rate=log(0.01, 0.1), num_leaves=ilog(8, 256), min_child_samples=ilog(2, 100),
                             colsample_bytree=float(rng.uniform(0.4, 1.0)), subsample=float(rng.uniform(0.5, 1.0)),
                             reg_lambda=log(1e-3, 10), extra_trees=bool(rng.integers(2))))
    for _ in range(PER_FAMILY):
        add("catboost", dict(learning_rate=log(0.02, 0.15), depth=int(rng.integers(4, 10)),
                             l2_leaf_reg=log(1, 10), rsm=float(rng.uniform(0.5, 1.0))))
    for _ in range(PER_FAMILY):
        add("hist_gradient_boosting", dict(learning_rate=log(0.02, 0.2), max_leaf_nodes=ilog(8, 128),
                                           min_samples_leaf=ilog(2, 64), l2_regularization=log(1e-3, 10),
                                           max_features=float(rng.uniform(0.5, 1.0))))
    grid = [(mf, leaf) for mf in ("sqrt", 0.2, 0.4, 0.6, 0.8, 1.0) for leaf in (1, 2, 4, 8)]
    for family in ("extra_trees", "random_forest"):
        for idx in rng.choice(len(grid), PER_FAMILY, replace=False):
            mf, leaf = grid[int(idx)]
            add(family, dict(max_features=mf, min_samples_leaf=leaf))
    for _ in range(4):
        add("linear", dict(reg=log(1e-3, 1e3)))
    return items


def meta(datasets: list[int], cpu_offset: int, cpus: int) -> None:
    from sklearn.model_selection import train_test_split
    from scipy.stats import skew

    from backend.automl.v6.research_core_v2 import _frame, _Metric
    from backend.automl.v6.research_core_v5 import _pred
    from backend.automl.v6.research_core_v5_1 import _fit_capped
    from backend.automl.v6.research_core_v5_2 import _plumb, build_estimator

    os.sched_setaffinity(0, set(sorted(os.sched_getaffinity(0))[cpu_offset:cpu_offset + cpus]))
    design = specs("design")
    configs = [{"name": f, "family": f, "params": {}} for f in DEFAULTS] + space()
    META_DIR.mkdir(parents=True, exist_ok=True)
    for did in datasets:
        if did not in design:
            raise SystemExit(f"{did} is not a design dataset")
        out_path = META_DIR / f"{did}.json"
        results = json.loads(out_path.read_text())["results"] if out_path.exists() else {}
        data = load_dev(did, design[did])
        train = folds(data, FOLDS)[0][0]
        rng = np.random.default_rng(did)
        if len(train) > MAX_ROWS:
            train = np.sort(rng.choice(train, MAX_ROWS, replace=False))
        regression = data["task_type"] == "REGRESSION"
        targets = np.asarray([data["targets"][i] for i in train], dtype=object)
        tr, va = train_test_split(np.arange(len(train)), test_size=0.2, random_state=did,
                                  stratify=None if regression else targets.astype(str))
        feats = lambda idx: {c: [v[train[i]] for i in idx] for c, v in data["features"].items()}
        X, cats = _frame(feats(tr), None)
        Xv, _ = _frame(feats(va), cats)
        if regression:
            y = targets.astype(float)
        else:
            index = {c: i for i, c in enumerate(data["class_order"])}
            y = np.asarray([index[str(v)] for v in targets], dtype=int)
        k = 1 if regression else len(data["class_order"])
        y_fit, inv = y, (lambda p: p)
        if regression and y[tr].min() > 0 and skew(y[tr]) > 1.0:
            y_fit, inv = np.log(y), np.exp
        metric = _Metric(data["metric"], data["class_order"], data["positive"])
        for cfg in configs:
            if cfg["name"] in results:
                continue
            start = time.perf_counter()
            try:
                est = build_estimator(cfg["family"], cfg["params"], data["task_type"], data["metric"], k, did, cpus,
                                      len(tr), None, False)
                fam = _plumb(cfg["family"])
                _fit_capped(fam, est, X, y_fit[tr], did, True, start + FIT_SECONDS)
                score = float(metric(y[va], inv(_pred(fam, est, Xv, regression, k))))
                results[cfg["name"]] = {"score": score, "seconds": time.perf_counter() - start, "status": "OK"}
            except Exception as exc:
                results[cfg["name"]] = {"score": None, "seconds": time.perf_counter() - start,
                                        "status": f"{type(exc).__name__}: {exc}"[:200]}
            out_path.write_text(json.dumps({"did": did, "metric": data["metric"], "higher": metric.higher,
                                            "rows": [len(tr), len(va)], "results": results}, indent=1))
        print(f"meta {did}: {sum(r['status'] == 'OK' for r in results.values())}/{len(configs)} ok", flush=True)


def _normalized(meta_rows: dict[int, dict], names: list[str]) -> dict[int, dict[str, float]]:
    """Per dataset: error normalized to [0, 1] between the best and the median configuration; failures = 1."""
    out = {}
    for did, m in meta_rows.items():
        sign = -1.0 if m["higher"] else 1.0
        err = {n: sign * r["score"] for n, r in m["results"].items() if r["score"] is not None and np.isfinite(r["score"])}
        if not err:
            continue
        best, med = min(err.values()), float(np.median(list(err.values())))
        span = med - best if med > best else 1.0
        out[did] = {n: float(np.clip((err[n] - best) / span, 0.0, 1.0)) if n in err else 1.0 for n in names}
    return out


def greedy(norm: dict[int, dict[str, float]], names: list[str]) -> list[str]:
    chosen = list(DEFAULTS)
    current = {d: min(v[c] for c in chosen) for d, v in norm.items()}
    picks: list[str] = []
    for _ in range(PORTFOLIO_SIZE):
        best = min((n for n in names if n not in chosen),
                   key=lambda n: (float(np.mean([min(current[d], norm[d][n]) for d in norm])), n))
        chosen.append(best)
        picks.append(best)
        current = {d: min(current[d], norm[d][best]) for d in norm}
    return picks


def build() -> dict:
    items = {i["name"]: i for i in space()}
    names = list(DEFAULTS) + list(items)
    meta_rows = {int(p.stem): json.loads(p.read_text()) for p in META_DIR.glob("*.json")}
    design = set(specs("design"))
    missing = sorted(design - set(meta_rows))
    if missing:
        raise SystemExit(f"meta-evaluation missing for {missing}")
    norm = _normalized({d: meta_rows[d] for d in sorted(design)}, names)
    final = greedy(norm, names)
    lodo = {str(d): greedy({e: v for e, v in norm.items() if e != d}, names) for d in sorted(norm)}
    doc = {"schema": "vixana.research.portfolio/1", "space_seed": SPACE_SEED, "size": PORTFOLIO_SIZE,
           "datasets": sorted(norm), "items": items, "final": final, "lodo": lodo,
           "mean_normalized_error": {"defaults": float(np.mean([min(v[c] for c in DEFAULTS) for v in norm.values()])),
                                     "portfolio": float(np.mean([min(v[c] for c in list(DEFAULTS) + final)
                                                                 for v in norm.values()]))}}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    return doc


def resolve(portfolio_file: str, did: int | None, lodo: bool) -> tuple[dict, ...]:
    """Runtime list for one dataset: its leave-one-out portfolio on design data, else the final one."""
    doc = json.loads((REPO / portfolio_file).read_text())
    names = doc["lodo"].get(str(did)) if lodo and did is not None and str(did) in doc["lodo"] else doc["final"]
    return tuple(doc["items"][n] for n in names)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    mp = sub.add_parser("meta")
    mp.add_argument("--datasets", nargs="+", type=int, required=True)
    mp.add_argument("--cpu-offset", type=int, default=0)
    mp.add_argument("--cpus", type=int, default=2)
    sub.add_parser("build")
    a = ap.parse_args()
    if a.cmd == "meta":
        meta(a.datasets, a.cpu_offset, a.cpus)
    else:
        doc = build()
        print("final", doc["final"], doc["mean_normalized_error"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
