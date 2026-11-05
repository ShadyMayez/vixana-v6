"""RESEARCH_ONLY generality study of the Stage L fixes on the core's real input path (supersedes ``et_dev_v1``,
``gen_study_v1`` and ``fe_study_v1``, which fed the models ``research_core_v5_7.prepare``'s inputs: target encoding
above 32 levels and missing indicators. Every benchmarked version runs with ``feature_prep`` off, so Extra Trees sees
``research_core_v2._ordinal`` codes with gaps left as NaN and LightGBM sees native categories).

Each fix is tested alone, on the model it changes, where it fires, over 3 seeded folds per table, on the dev suite
and on the fresh generality set ``gen_v1.json`` (owner rule: fixes must be general):

- ``t11`` (regression tables): Extra Trees with the core's max_features 0.5 / min_samples_leaf 2 vs 1.0 / 1;
- ``t10`` (tables where ``research_prep_units`` fires): Extra Trees and LightGBM without vs with the step;
- ``t9`` (tables with at most 30 features): LightGBM without vs with ``research_fe.FeatureGen``.

    python3 -m tools.research.fix_study --out docs/research/fix_study_v1.json
"""

from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from backend.automl.v6.research_core_v2 import _frame, _ordinal
from backend.automl.v6.research_fe import FeatureGen
from backend.automl.v6.research_prep_units import UnitPrep
from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, load_dev
from tools.research.mlp_batch_dev import score

SEED, FOLDS, MAX_TRAIN, NARROW = 20261105, 3, 30000, 30


def _et(A, ya, B, regression: bool, k: int, mf, msl, threads: int) -> np.ndarray:
    from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
    A, B = _ordinal(A), _ordinal(B)
    if regression:
        return ExtraTreesRegressor(300, max_features=mf, min_samples_leaf=msl, n_jobs=threads,
                                   random_state=0).fit(A, ya).predict(B)
    m = ExtraTreesClassifier(300, max_features="sqrt", n_jobs=threads, random_state=0).fit(A, ya)
    p = np.zeros((len(B), k))
    p[:, m.classes_] = m.predict_proba(B)
    return p


def _lgb(A, ya, B, regression: bool, k: int, metric: str, threads: int) -> np.ndarray:
    import lightgbm as lgb
    kw = dict(n_estimators=500, learning_rate=0.05, n_jobs=threads, verbose=-1, random_state=0)
    if regression:
        return lgb.LGBMRegressor(objective="l1" if metric == "mae" else "l2", **kw).fit(A, ya).predict(B)
    m = lgb.LGBMClassifier(**kw).fit(A, ya)
    p = np.zeros((len(B), k))
    p[:, m.classes_] = m.predict_proba(B)
    return p


def _tables():
    yield from (("dev", did, None) for did in DEV_DATASETS)
    for t in json.loads((REPO / "docs" / "research" / "gen_v1.json").read_text())["tasks"]:
        yield "gen", t["did"], (t["metric"], None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--studies", nargs="+", default=["t11", "t10", "t9"])
    ap.add_argument("--out", default=str(REPO / "docs" / "research" / "fix_study_v1.json"))
    a = ap.parse_args()
    from sklearn.model_selection import KFold, StratifiedKFold
    rows = json.load(open(a.out)) if os.path.exists(a.out) else []
    done = {(r["did"], r["study"]) for r in rows}
    for source, did, spec in _tables():
        data = load_dev(did, spec)
        regression = data["task_type"] == "REGRESSION"
        classes, metric = data["class_order"], data["metric"]
        y = np.asarray(data["targets"], float) if regression else np.asarray([classes.index(v) for v in data["targets"]])
        keep = np.flatnonzero(~np.isnan(y)) if regression else np.arange(len(y))
        feats = {c: [v[i] for i in keep] for c, v in data["features"].items()}
        y = y[keep]
        studies = [s for s in a.studies if (did, s) not in done and (
            (s == "t11" and regression) or (s == "t10" and UnitPrep().fit(feats).plan)
            or (s == "t9" and len(feats) <= NARROW))]
        if not studies:
            continue
        k = 0 if regression else len(classes)
        X, _ = _frame(feats, None)
        splitter = KFold(FOLDS, shuffle=True, random_state=SEED) if regression else \
            StratifiedKFold(FOLDS, shuffle=True, random_state=SEED)
        for f, (tr, te) in enumerate(splitter.split(np.zeros(len(y)), None if regression else y)):
            tr = np.sort(np.random.default_rng(SEED).permutation(tr)[:MAX_TRAIN])
            for study in studies:
                arms, t0 = {}, time.perf_counter()
                if study == "t11":
                    arms["core"] = _et(X.iloc[tr], y[tr], X.iloc[te], True, k, 0.5, 2, a.threads)
                    arms["defaults"] = _et(X.iloc[tr], y[tr], X.iloc[te], True, k, 1.0, 1, a.threads)
                elif study == "t10":
                    u = UnitPrep().fit({c: [v[i] for i in tr] for c, v in feats.items()})
                    Xu, _ = _frame(u.transform(feats), None)
                    for arm, Z in (("without", X), ("with", Xu)):
                        arms[f"extra_trees:{arm}"] = _et(Z.iloc[tr], y[tr], Z.iloc[te], regression, k, 1.0, 1,
                                                         a.threads)
                        arms[f"lightgbm:{arm}"] = _lgb(Z.iloc[tr], y[tr], Z.iloc[te], regression, k, metric,
                                                       a.threads)
                else:
                    g = FeatureGen().fit(X.iloc[tr])
                    arms["plain"] = _lgb(X.iloc[tr], y[tr], X.iloc[te], regression, k, metric, a.threads)
                    arms["fe"] = _lgb(g.transform(X.iloc[tr]), y[tr], g.transform(X.iloc[te]), regression, k, metric,
                                      a.threads)
                for arm, p in arms.items():
                    rows.append({"source": source, "did": did, "name": data["name"], "metric": metric,
                                 "study": study, "fold": f, "arm": arm, "score": score(metric, y[te], p, k),
                                 "seconds": time.perf_counter() - t0})
                    print(json.dumps(rows[-1]), flush=True)
        json.dump(rows, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
