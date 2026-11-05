"""RESEARCH_ONLY generality study of the Stage L fixes on the fresh tables of ``gen_v1.json`` (owner rule: fixes must
be general). Each fix is tested where it fires, on the model it changes, alone, over 3 seeded folds per table:

- ``t11`` (regression tables): ExtraTrees with the core's 0.5 / 2 vs sklearn's 1.0 / 1;
- ``codes`` (high-cardinality tables): the core's ExtraTrees inputs (categoricals above 32 levels target-encoded)
  vs the same plus each such column's ordinal code; core parameters (regression at the T11 defaults);
- ``t10`` (tables where ``research_prep_units`` fires): ExtraTrees and LightGBM on the core's inputs, without vs with
  the numbers-in-text step.

    python3 -m tools.research.gen_study --out docs/research/gen_study_v1.json
"""

from __future__ import annotations

import argparse
import json
import time

import numpy as np

from backend.automl.v6.research_core_v2 import _frame
from backend.automl.v6.research_core_v5_7 import prepare
from backend.automl.v6.research_prep_units import UnitPrep
from tools.research.datasets import REPO
from tools.research.dev_suite import load_dev
from tools.research.mlp_batch_dev import score

SEED, FOLDS, MAX_TRAIN = 20261105, 3, 30000


def _codes(Z):
    return Z.apply(lambda s: s.cat.codes if str(s.dtype) == "category" else s).fillna(-1)


def _fit(model: str, A, ya, B, regression: bool, k: int, mf, msl, threads: int) -> np.ndarray:
    if model == "lightgbm":
        import lightgbm as lgb
        m = (lgb.LGBMRegressor if regression else lgb.LGBMClassifier)(n_estimators=400, learning_rate=0.05,
                                                                       n_jobs=threads, verbose=-1, random_state=0)
    else:
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
        m = (ExtraTreesRegressor(300, max_features=mf, min_samples_leaf=msl, n_jobs=threads, random_state=0)
             if regression else ExtraTreesClassifier(300, max_features="sqrt", n_jobs=threads, random_state=0))
    m.fit(A, ya)
    if regression:
        return m.predict(B)
    p = np.zeros((len(B), k))
    p[:, m.classes_] = m.predict_proba(B)
    return p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--out", default=str(REPO / "docs" / "research" / "gen_study_v1.json"))
    a = ap.parse_args()
    from sklearn.model_selection import KFold, StratifiedKFold
    import os
    rows = json.load(open(a.out)) if os.path.exists(a.out) else []
    done = {(r["did"], r["study"]) for r in rows}
    for t in json.loads((REPO / "docs" / "research" / "gen_v1.json").read_text())["tasks"]:
        data = load_dev(t["did"], (t["metric"], None))
        regression = data["task_type"] == "REGRESSION"
        classes = data["class_order"]
        y = np.asarray(data["targets"], float) if regression else np.asarray([classes.index(v) for v in data["targets"]])
        k = 0 if regression else len(classes)
        keep = np.flatnonzero(~np.isnan(y)) if regression else np.flatnonzero(np.asarray(data["targets"]) != "nan")
        if len(keep) < len(y):  # rows without a target are dropped
            data = {**data, "features": {c: [v[i] for i in keep] for c, v in data["features"].items()},
                    "targets": [data["targets"][i] for i in keep]}
            y = y[keep]
        units = UnitPrep().fit(data["features"])
        studies = [s for s, trait in (("t11", "regression"), ("codes", "highcard")) if trait in t["traits"]]
        studies += ["t10"] if units.plan else []
        splitter = KFold(FOLDS, shuffle=True, random_state=SEED) if regression else \
            StratifiedKFold(FOLDS, shuffle=True, random_state=SEED)
        for f, (tr, te) in enumerate(splitter.split(np.zeros(len(y)), y if not regression else None)):
            tr = np.sort(np.random.default_rng(SEED).permutation(tr)[:MAX_TRAIN])
            ytr = y[tr]
            for study in studies:
                if (t["did"], study) in done:
                    continue
                arms = {}
                if study == "t10":
                    plan = UnitPrep().fit({c: [v[i] for i in tr] for c, v in data["features"].items()})
                    variants = {"without": data["features"], "with": plan.transform(data["features"])}
                    for arm, feats in variants.items():
                        X, _ = _frame(feats, None)
                        A, (B,) = prepare("extra_trees", X.iloc[tr], ytr, [X.iloc[te]], k, regression, 0)
                        for model in ("extra_trees", "lightgbm"):
                            arms[f"{model}:{arm}"] = _fit(model, _codes(A), ytr, _codes(B), regression, k, 1.0, 1,
                                                          a.threads)
                else:
                    X, _ = _frame(data["features"], None)
                    A, (B,) = prepare("extra_trees", X.iloc[tr], ytr, [X.iloc[te]], k, regression, 0)
                    A, B = _codes(A), _codes(B)
                    if study == "t11":
                        arms["core"] = _fit("extra_trees", A, ytr, B, True, k, 0.5, 2, a.threads)
                        arms["defaults"] = _fit("extra_trees", A, ytr, B, True, k, 1.0, 1, a.threads)
                    else:
                        high = [c for c in X.columns if str(X[c].dtype) == "category" and X[c].nunique() > 32]
                        A2 = A.assign(**{f"{c}__code": _codes(X.iloc[tr][[c]])[c].to_numpy() for c in high})
                        B2 = B.assign(**{f"{c}__code": _codes(X.iloc[te][[c]])[c].to_numpy() for c in high})
                        arms["te"] = _fit("extra_trees", A, ytr, B, regression, k, 1.0, 1, a.threads)
                        arms["te+codes"] = _fit("extra_trees", A2, ytr, B2, regression, k, 1.0, 1, a.threads)
                for arm, p in arms.items():
                    rows.append({"did": t["did"], "name": t["name"], "metric": t["metric"], "study": study,
                                 "fold": f, "arm": arm, "score": score(t["metric"], y[te], p, k)})
                    print(json.dumps(rows[-1]), flush=True)
        json.dump(rows, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
