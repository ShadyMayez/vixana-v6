"""RESEARCH_ONLY neural-member training study (vs_autogluon_v1 loss re-check, 2026-11-04). V5.7.2's scaled batch
did not turn the S/M neural-net losses: on small tables the network still stops after 1-7 epochs, because early
stopping watches an inner 10% split (about 15 rows on seeds). AutoGluon's FastAI net trains with a one-cycle
schedule and early-stops on a larger held-out part. This fits one network per variant, alone, and scores it on the
test rows: on the lost tasks' own folds (post-hoc, owner rule: Amendment 2) and on development data.

    python3 -m tools.research.mlp_variants --variants base val20 onecycle fastai --out docs/research/mlp_variants_v1.json
"""

from __future__ import annotations

import argparse
import json
import math
import time
from typing import Any

import numpy as np

from backend.automl.v6.research_core_v2 import _frame
from backend.automl.v6 import research_core_v5_7 as c57
from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, folds, load_dev

# Lost tasks (stage, OpenML id) the network is meant to repair; scored on their own folds (post-hoc).
LOST = (("S", 1499), ("S", 49), ("S", 47063), ("S", 676), ("S", 46163), ("S", 463), ("M", 46720))
DEV_SIZES, SEED = (200, 800), 20261104

VARIANTS: dict[str, dict[str, Any]] = {
    "base": {},                                                     # V5.7.2: TabM-style, scaled batch, 10% val
    "plain": {"style": "plain"},                                    # V5.7's plain MLP (scaled batch, 10% val)
    "val20": {"val": 0.2, "min_val": 40, "min_epochs": 10, "patience": 20},
    "onecycle": {"val": 0.2, "min_val": 40, "schedule": "onecycle", "epochs": 40, "max_lr": 3e-3},
    "fastai": {"val": 0.2, "min_val": 40, "schedule": "onecycle", "epochs": 30, "max_lr": 1e-2, "style": "fastai",
               "patience": 6},
    "wd": {"val": 0.2, "min_val": 40, "min_epochs": 10, "patience": 20, "wd": 1e-2, "dropout": 0.25},
}


class VariantMLP(c57._TorchMLP):
    """The V5.7 network with a configurable training loop: validation share (``val``, at least ``min_val`` rows),
    ``min_epochs`` before early stopping counts, ``patience``, weight decay ``wd``, a one-cycle schedule over
    ``epochs`` with peak ``max_lr``, and a FastAI-like body (``style='fastai'``: 200-100 with BatchNorm)."""

    def __init__(self, *a: Any, opts: dict[str, Any], **kw: Any):
        self.opts = opts
        style = "plain" if opts.get("style") == "fastai" else opts.get("style", "tabm")
        super().__init__(*a, style=style, **{k: opts[k] for k in ("dropout",) if k in opts}, **kw)

    def _net(self, d: int) -> Any:
        import torch.nn as nn
        if self.opts.get("style") != "fastai":
            return super()._net(d)
        out = 1 if self.regression else self.k
        return nn.Sequential(nn.BatchNorm1d(d), nn.Linear(d, 200), nn.ReLU(), nn.BatchNorm1d(200), nn.Dropout(0.1),
                             nn.Linear(200, 100), nn.ReLU(), nn.BatchNorm1d(100), nn.Dropout(0.1), nn.Linear(100, out))

    def fit(self, X: Any, y: np.ndarray, stop_at: float, early: bool) -> int:
        import torch
        from sklearn.model_selection import train_test_split
        o = self.opts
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
        share = max(o.get("val", 0.1), min(0.5, o.get("min_val", 0) / len(y)))
        tr, va = train_test_split(idx, test_size=share, random_state=self.seed % (2**31),
                                  stratify=None if self.regression else y)
        self.batch = int(min(256, max(16, len(tr) // 16)))
        Zt = torch.tensor(Z)
        self.net = self._net(Z.shape[1])
        tabm = self.style == "tabm"
        if tabm:
            scale = [self.net.scale]
            rest = [q for q in self.net.parameters() if q is not self.net.scale]
            opt = torch.optim.AdamW([{"params": rest}, {"params": scale, "lr": 6 * self.lr}], lr=self.lr,
                                    betas=(0.9, 0.95), weight_decay=o.get("wd", 1e-4))
            loss_fn = c57._member_loss(loss_fn)
        else:
            opt = torch.optim.AdamW(self.net.parameters(), lr=self.lr, weight_decay=o.get("wd", 1e-5))
        steps_per_epoch = max(1, len(tr) // self.batch)
        epochs = o.get("epochs", self.MAX_EPOCHS)
        sched = None
        if o.get("schedule") == "onecycle":
            sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[o["max_lr"]] * len(opt.param_groups),
                                                        total_steps=epochs * steps_per_epoch)
        rng = np.random.default_rng(self.seed)
        best, best_state, best_epoch = math.inf, None, 0
        patience, min_epochs = o.get("patience", self.PATIENCE), o.get("min_epochs", 0)
        for epoch in range(1, epochs + 1):
            self.net.train()
            for b in np.array_split(rng.permutation(tr), steps_per_epoch):
                if len(b) < 2:
                    continue
                opt.zero_grad()
                loss_fn(self.net(Zt[b]), t[b]).backward()
                opt.step()
                if sched is not None:
                    sched.step()
            self.net.eval()
            with torch.no_grad():
                v = float(self._val_loss(self.net(Zt[va]), t[va], loss_fn))
            if v < best:
                best, best_epoch = v, epoch
                best_state = {n: p.detach().clone() for n, p in self.net.state_dict().items()}
            elif epoch > min_epochs and epoch - best_epoch >= patience:
                break
            if time.perf_counter() > stop_at:
                break
        if best_state is not None:
            self.net.load_state_dict(best_state)
        self.net.eval()
        return best_epoch


def _make(variant: str, task_type: str, metric: str, k: int, threads: int, seed: int = SEED) -> Any:
    o = {"style": "tabm", **VARIANTS[variant]}
    pre = c57._robust_pre(task_type) if o["style"] != "plain" else \
        c57._estimator("linear", task_type, metric, k, SEED, threads, 0, None).steps[0][1]
    return VariantMLP(pre, task_type == "REGRESSION", metric, k, seed, threads, None, opts=o,
                      **({"members": 8} if o["style"] == "tabm" else {}))


def _score(metric: str, y: np.ndarray, p: np.ndarray, k: int) -> float:
    from tools.research.mlp_batch_dev import score
    return score(metric, y, p, k)


def _cells(dev: bool, lost: tuple = LOST):
    """(label, data, train idx, test idx) for the lost tasks' folds and, with ``dev``, the dev suite cut to
    ``DEV_SIZES`` (fold 0)."""
    from tools.research.vs_ag import _rows, make_splits, specs
    for stage, did in lost:
        r = next(x for x in _rows(stage) if x["did"] == did)
        data = load_dev(did, specs([r])[did])
        for f, (tr, te) in enumerate(make_splits([r])(data)):
            yield f"lost:{stage}:{r['name']}", f, data, tr, te
    if dev:
        for did, (metric, _) in DEV_DATASETS.items():
            if did in (41150, 44979, 44964):
                continue
            data = load_dev(did)
            tr0, te = folds(data)[0]
            te = np.random.default_rng(SEED).permutation(te)[:3000]
            for size in DEV_SIZES:
                if size < len(tr0):
                    yield f"dev:{data['name']}:{size}", 0, data, np.sort(np.random.default_rng(SEED + size).choice(
                        tr0, size, replace=False)), te


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="+", default=list(VARIANTS))
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--no-dev", action="store_true")
    ap.add_argument("--seeds", type=int, default=1, help="average this many networks (seeds) per variant")
    ap.add_argument("--lost", nargs="+", help="stage:did pairs instead of LOST, e.g. M:41082")
    ap.add_argument("--out", default=str(REPO / "docs" / "research" / "mlp_variants_v1.json"))
    a = ap.parse_args()
    rows = []
    lost = tuple((s, int(d)) for s, d in (x.split(":") for x in a.lost)) if a.lost else LOST
    for label, f, data, tr, te in _cells(not a.no_dev, lost):
        regression = data["task_type"] == "REGRESSION"
        classes = data["class_order"]
        y = np.asarray(data["targets"], dtype=float) if regression else \
            np.asarray([classes.index(v) for v in data["targets"]])
        if not regression and len(np.unique(y[tr])) < len(classes):
            continue
        X, _ = _frame(data["features"], None)
        k = 0 if regression else len(classes)
        for v in a.variants:
            t0 = time.perf_counter()
            ps, eps = [], []
            for s in range(a.seeds):
                est = _make(v, data["task_type"], data["metric"], k, a.threads, SEED + 7919 * s)
                eps.append(est.fit(X.iloc[tr], y[tr], time.perf_counter() + 240, True))
                ps.append(est.predict(X.iloc[te]) if regression else est.predict_proba(X.iloc[te]))
            p, ep = np.mean(ps, axis=0), float(np.mean(eps))
            rows.append({"cell": label, "fold": f, "metric": data["metric"], "variant": v, "seeds": a.seeds, "epochs": ep,
                         "seconds": time.perf_counter() - t0, "score": _score(data["metric"], y[te], p, k)})
            print(json.dumps(rows[-1]), flush=True)
        json.dump(rows, open(a.out, "w"), indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
