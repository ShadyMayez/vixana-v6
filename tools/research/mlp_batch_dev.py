"""RESEARCH_ONLY development diagnostic (Stage S loss review, 2026-11-04): Vixana's MLP member uses batches of 256,
so a table under 256 training rows gets one optimiser step per epoch and early stopping (patience 15 epochs) ends it
after ~10 steps. This fits the MLP alone, batch 256 against a size-scaled batch, on the dev suite's datasets with the
training rows cut to 200, 800 and 2,000 (the fold's test rows, at most 3,000, are scored). Development data only.

    python3 -m tools.research.mlp_batch_dev --rules 256 n16 --out docs/research/mlp_batch_dev_v1.json
"""

from __future__ import annotations

import argparse
import json
import math
import time

import numpy as np

from backend.automl.v6.research_core_v2 import _frame
from backend.automl.v6.research_core_v5_7 import build_estimator
from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, folds, load_dev

SIZES, FOLDS, SEED, TEST_MAX = (200, 800, 2000), (0, 1), 20261104, 3000


RULES = {  # rule -> MLP params on top of the batch (dropout/lr/style as in the frozen ``_TorchMLP``)
    "256": {}, "n16": {}, "n16_d3": {"dropout": 0.3}, "n16_lr1": {"lr": 1e-3}, "n16_d3_lr1": {"dropout": 0.3, "lr": 1e-3},
    "n16_tabm": {"style": "tabm", "members": 8}, "256_tabm": {"style": "tabm", "members": 8},
}


def batch_for(rule: str, n: int) -> int:
    """``256*``: the frozen batch. ``n16*``: about 16 steps per epoch, between 16 and 256 rows."""
    return 256 if rule.startswith("256") else int(min(256, max(16, n // 16)))


def score(metric: str, y: np.ndarray, p: np.ndarray, k: int) -> float:
    from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score
    if metric == "mae":
        return float(mean_absolute_error(y, p))
    if metric == "roc_auc":
        return float(roc_auc_score(y, p[:, 1]))
    return float(log_loss(y, np.clip(p, 1e-15, 1), labels=list(range(k))))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", nargs="+", default=["256", "n16"])
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--classification-only", action="store_true")
    ap.add_argument("--regression-only", action="store_true")
    ap.add_argument("--sizes", nargs="+", type=int, default=list(SIZES))
    ap.add_argument("--out", default=str(REPO / "docs" / "research" / "mlp_batch_dev_v1.json"))
    a = ap.parse_args()
    rows = []
    for did, (metric, _) in DEV_DATASETS.items():
        if did == 41150 or (a.classification_only and metric == "mae") or (a.regression_only and metric != "mae"):
            continue
        data = load_dev(did)
        regression = data["task_type"] == "REGRESSION"
        classes = data["class_order"]
        y_all = np.asarray(data["targets"], dtype=float) if regression else \
            np.asarray([classes.index(v) for v in data["targets"]])
        X_all, _ = _frame(data["features"], None)
        k = len(classes) if not regression else 0
        for f in FOLDS:
            tr0, te = folds(data)[f]
            te = np.random.default_rng(SEED + f).permutation(te)[:TEST_MAX]
            for size in a.sizes:
                if size >= len(tr0):
                    continue
                tr = np.sort(np.random.default_rng(SEED + f + size).choice(tr0, size, replace=False))
                if not regression and len(np.unique(y_all[tr])) < k:
                    continue
                for rule in a.rules:
                    t0 = time.perf_counter()
                    est = build_estimator("mlp", {"batch": batch_for(rule, int(0.9 * size)), **RULES[rule]}, data["task_type"],
                                          metric, k, SEED, a.threads, size, None, False)
                    epochs = est.fit(X_all.iloc[tr], y_all[tr], math.inf, True)
                    p = est.predict(X_all.iloc[te]) if regression else est.predict_proba(X_all.iloc[te])
                    rows.append({"did": did, "name": data["name"], "metric": metric, "fold": f, "size": size,
                                 "rule": rule, "epochs": epochs, "seconds": time.perf_counter() - t0,
                                 "score": score(metric, y_all[te], p, k)})
                    print(json.dumps(rows[-1]), flush=True)
    json.dump(rows, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
