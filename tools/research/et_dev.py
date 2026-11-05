"""RESEARCH_ONLY ExtraTrees configuration study (vs_autogluon_v1 Stage L loss review, ae_price). On ae_price the
core's ExtraTrees (max_features 0.5, min_samples_leaf 2, categoricals above 32 levels target-encoded) scores test MAE
0.527 where sklearn's defaults with ordinal category codes score 0.433. This fits ExtraTrees alone on the dev suite
(fold 0, test rows capped at 5,000) in four configurations, to see whether the gap is general:

    python3 -m tools.research.et_dev --out docs/research/et_dev_v1.json
"""

from __future__ import annotations

import argparse
import json
import time

import numpy as np

from backend.automl.v6.research_core_v2 import _frame
from backend.automl.v6.research_core_v5_7 import prepare
from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, folds, load_dev
from tools.research.mlp_batch_dev import score

CONFIGS = {"core": ("te", 0.5, 2), "core_codes": ("te+codes", 0.5, 2), "default_te": ("te", 1.0, 1),
           "default_codes": ("te+codes", 1.0, 1)}


def _codes(Z):
    return Z.apply(lambda s: s.cat.codes if str(s.dtype) == "category" else s).fillna(-1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--max-train", type=int, default=30000)
    ap.add_argument("--out", default=str(REPO / "docs" / "research" / "et_dev_v1.json"))
    a = ap.parse_args()
    rows = []
    for did, (metric, _) in DEV_DATASETS.items():
        data = load_dev(did)
        regression = data["task_type"] == "REGRESSION"
        classes = data["class_order"]
        y = np.asarray(data["targets"], float) if regression else np.asarray([classes.index(v) for v in data["targets"]])
        tr, te = folds(data)[0]
        rng = np.random.default_rng(0)
        tr, te = np.sort(rng.permutation(tr)[:a.max_train]), np.sort(rng.permutation(te)[:5000])
        X, _ = _frame(data["features"], None)
        k = 0 if regression else len(classes)
        Xt, (Xe,) = prepare("extra_trees", X.iloc[tr], y[tr], [X.iloc[te]], k, regression, 0)
        high = [c for c in X.columns if str(X[c].dtype) == "category" and X[c].nunique() > 32]
        for name, (feat, mf, msl) in CONFIGS.items():
            A, B = _codes(Xt), _codes(Xe)
            if feat == "te+codes" and high:
                A = A.assign(**{f"{c}__code": _codes(X.iloc[tr][[c]])[c].to_numpy() for c in high})
                B = B.assign(**{f"{c}__code": _codes(X.iloc[te][[c]])[c].to_numpy() for c in high})
            from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
            t0 = time.perf_counter()
            if regression:
                m = ExtraTreesRegressor(300, max_features=mf, min_samples_leaf=msl, n_jobs=a.threads, random_state=0)
                p = m.fit(A, y[tr]).predict(B)
            else:
                m = ExtraTreesClassifier(300, max_features="sqrt", min_samples_leaf=msl, n_jobs=a.threads,
                                         random_state=0)
                p = np.zeros((len(te), k))
                m.fit(A, y[tr])
                p[:, m.classes_] = m.predict_proba(B)
            rows.append({"did": did, "name": data["name"], "metric": metric, "config": name, "high_card": len(high),
                         "seconds": time.perf_counter() - t0, "score": score(metric, y[te], p, k)})
            print(json.dumps(rows[-1]), flush=True)
        json.dump(rows, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
