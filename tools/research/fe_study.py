"""RESEARCH_ONLY feature-generation study (cause T9, ``research_fe.FeatureGen``). LightGBM alone on the core's
inputs, without vs with generated features, over 3 seeded folds per table: on the dev suite and on the fresh
generality set ``gen_v1.json`` (owner rule: fixes must be general). Tables with more than ``--max-features`` columns
are skipped (the generator targets narrow tables).

    python3 -m tools.research.fe_study --out docs/research/fe_study_v1.json
"""

from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from backend.automl.v6.research_core_v2 import _frame
from backend.automl.v6.research_core_v5_7 import prepare
from backend.automl.v6.research_fe import FeatureGen
from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, load_dev
from tools.research.mlp_batch_dev import score

SEED, FOLDS, MAX_TRAIN = 20261105, 3, 30000


def _lgb(A, ya, B, regression: bool, k: int, metric: str, threads: int) -> np.ndarray:
    import lightgbm as lgb
    kw = dict(n_estimators=500, learning_rate=0.05, n_jobs=threads, verbose=-1, random_state=0)
    if regression:
        return lgb.LGBMRegressor(objective="l1" if metric == "mae" else "l2", **kw).fit(A, ya).predict(B)
    m = lgb.LGBMClassifier(**kw).fit(A, ya)
    p = np.zeros((len(B), k))
    p[:, m.classes_] = m.predict_proba(B)
    return p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--max-features", type=int, default=30)
    ap.add_argument("--out", default=str(REPO / "docs" / "research" / "fe_study_v1.json"))
    a = ap.parse_args()
    from sklearn.model_selection import KFold, StratifiedKFold
    rows = json.load(open(a.out)) if os.path.exists(a.out) else []
    done = {r["did"] for r in rows}
    tables = [("dev", did, None) for did in DEV_DATASETS] + \
        [("gen", t["did"], (t["metric"], None)) for t in json.loads((REPO / "docs" / "research" / "gen_v1.json").read_text())["tasks"]]
    for source, did, spec in tables:
        if did in done:
            continue
        data = load_dev(did, spec)
        if len(data["features"]) > a.max_features:
            continue
        regression = data["task_type"] == "REGRESSION"
        classes, metric = data["class_order"], data["metric"]
        y = np.asarray(data["targets"], float) if regression else np.asarray([classes.index(v) for v in data["targets"]])
        keep = np.flatnonzero(~np.isnan(y)) if regression else np.arange(len(y))
        X, _ = _frame(data["features"], None)
        X, y = X.iloc[keep].reset_index(drop=True), y[keep]
        k = 0 if regression else len(classes)
        splitter = KFold(FOLDS, shuffle=True, random_state=SEED) if regression else \
            StratifiedKFold(FOLDS, shuffle=True, random_state=SEED)
        for f, (tr, te) in enumerate(splitter.split(np.zeros(len(y)), None if regression else y)):
            tr = np.sort(np.random.default_rng(SEED).permutation(tr)[:MAX_TRAIN])
            for arm in ("plain", "fe"):
                t0 = time.perf_counter()
                Xa, Xb = X.iloc[tr], X.iloc[te]
                if arm == "fe":
                    g = FeatureGen().fit(Xa)
                    Xa, Xb = g.transform(Xa), g.transform(Xb)
                A, (B,) = prepare("lightgbm", Xa, y[tr], [Xb], k, regression, 0)
                p = _lgb(A, y[tr], B, regression, k, metric, a.threads)
                rows.append({"source": source, "did": did, "name": data["name"], "metric": metric, "fold": f,
                             "arm": arm, "features": int(A.shape[1]), "seconds": time.perf_counter() - t0,
                             "score": score(metric, y[te], p, k)})
                print(json.dumps(rows[-1]), flush=True)
        json.dump(rows, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
