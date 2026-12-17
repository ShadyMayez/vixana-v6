"""RESEARCH_ONLY V6.0 test T2b (spec §7; descriptive): the engine's V6 arm through the library API
(``VixanaPredictor().fit(..., presets="v6_0_cpu_off")``) against the app's V5.7.1 (``VixanaCoreV57Model``, which runs
``fit_retained``), on 10 design tables, fold 0, with no time budget, same seed and threads. Reports, per table, the
score of each and the largest difference between their predictions; it decides nothing.

    python3.14 -m tools.research.v6_t2b      # writes docs/research/v6_0_t2b.json
"""
from __future__ import annotations

import hashlib
import json
import time

import numpy as np
import pandas as pd

from tools.research import final_eval as fe

OUT = fe.REPO / "docs" / "research" / "v6_0_t2b.json"
SEED, THREADS = 42, 2


def _frame(data: dict, rows) -> pd.DataFrame:
    df = pd.DataFrame({c: [v[i] for i in rows] for c, v in data["features"].items()})
    df["__y__"] = [data["targets"][i] for i in rows]
    return df


def main() -> int:
    from backend.automl.vixana_core_v5_7 import VixanaCoreV57Model
    from backend.vixana_engine.api import VixanaPredictor
    from tools.research import corpus, v6_grid
    from tools.research.dev_suite import folds, load_dev
    from tools.research.independent_scorer import score as metric_score

    ts = sorted((t for t in v6_grid.tables() if t["n"] <= 3000),
                key=lambda t: hashlib.sha256(f"t2b:{t['did']}".encode()).hexdigest())[:10]
    rows = []
    for t in ts:
        data = load_dev(t["did"], tuple(t["dspec"]))
        tr, te = folds(data, corpus.FOLDS)[0]
        train, test = _frame(data, tr), _frame(data, te)
        X_test = test.drop(columns="__y__")
        t0 = time.perf_counter()
        lib = VixanaPredictor(label="__y__").fit(train, time_limit=None, presets="v6_0_cpu_off", seed=SEED,
                                                 num_cpus=THREADS)
        t_lib = time.perf_counter() - t0
        t0 = time.perf_counter()
        app = VixanaCoreV57Model().fit(train, "__y__", budget_seconds=None, seed=SEED, threads=THREADS)
        t_app = time.perf_counter() - t0
        regression = data["task_type"] == "REGRESSION"
        if regression:
            a, b = np.asarray(lib.predict(X_test), float).reshape(-1, 1), np.asarray(app.predict(X_test), float).reshape(-1, 1)
        else:
            proba = lib.predict_proba(X_test)  # DataFrame, one column per class label, in the library's class order
            a = np.asarray(proba, float)
            b = np.asarray(app.predict_proba(X_test), float)
            order_lib, order_app = [str(c) for c in proba.columns], [str(c) for c in app.class_order]
            b = b[:, [order_app.index(c) for c in order_lib]]
        truth = [data["targets"][i] for i in te]
        order = order_lib if not regression else []
        s_lib = metric_score(data["metric"], truth, a.tolist(), order, data["positive"])["value"]
        s_app = metric_score(data["metric"], truth, b.tolist(), order, data["positive"])["value"]
        rows.append({"did": t["did"], "name": t["name"], "n": t["n"], "metric": data["metric"],
                     "library_v6_0_cpu_off": s_lib, "app_v5_7_1": s_app, "max_abs_pred_diff": float(np.abs(a - b).max()),
                     "seconds": {"library": round(t_lib, 1), "app": round(t_app, 1)}})
        print(rows[-1], flush=True)
        # written after every table, so a crash keeps the finished rows
        OUT.write_text(json.dumps({"test": "T2b (descriptive)", "seed": SEED, "threads": THREADS, "fold": 0,
                                   "complete": len(rows) == len(ts), "rows": rows}, indent=1))
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
