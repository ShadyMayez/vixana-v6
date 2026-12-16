"""V6.0 enhancement CPU level-1 members (lever 1, ``docs/research/vixana_v6_enhancement_plan.md`` §4): TabM and
RealMLP-TD, each with its own family label (``tabm``, ``realmlp``) so the level-2 per-family cap does not crowd them
out behind the in-house networks (family ``mlp``).

- **TabM** (Gorishniy et al., ICLR 2025, arXiv 2410.24210): the model is the official TabM code as vendored in
  pytabkit 1.7.3 (``pytabkit/models/nn_models/tabm.py``, header "License: https://github.com/yandex-research/tabm",
  Apache-2.0; ``Model``, ``make_parameter_groups``) with the official piecewise-linear embeddings
  (``pytabkit/models/nn_models/rtdl_num_embeddings.py``, from yandex-research/rtdl-num-embeddings, MIT). The
  training recipe follows the official ``example.ipynb`` (QuantileTransformer to a normal distribution with 1e-5
  noise, AdamW lr 2e-3 / weight decay 3e-4, batches of 256 drawn per member, k = 32, TabM-mini with
  piecewise-linear embeddings of 48 bins and width 16, two blocks of 512, dropout 0.1, patience 16). Our own loop
  replaces pytabkit's ``TabMSubSplitInterface.fit`` only because that loop has no wall-clock stop; Vixana's fits must
  stop at their cap. Early stopping uses an inner 10% split, as the engine's other networks.
- **RealMLP-TD** (Holzmüller et al., NeurIPS 2024, arXiv 2407.04491): pytabkit 1.7.3 ``RealMLP_TD_Classifier`` /
  ``RealMLP_TD_Regressor`` (Apache-2.0, Copyright David Holzmüller), its own defaults, with pytabkit's
  ``time_to_fit_in_seconds`` as the wall cap.

pytabkit 1.7.3 is already pinned in ``requirements-v6-cpu.lock``. Its import needs ``regex`` (through torchmetrics →
transformers), which that lock lacks: see ``docs/research/v6_enhancement_build_log.md``. torch and pytabkit are
imported inside the functions only. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import math
import time
from typing import Any, Mapping

import numpy as np
import pandas as pd

TABM_DEFAULTS = dict(arch="tabm-mini", tabm_k=32, n_bins=48, d_embedding=16, d_block=512, n_blocks=None,
                     dropout=0.1, lr=2e-3, weight_decay=3e-4, batch=256)


class TabMMember:
    """TabM (official model code) with the engine's fit protocol: ``fit(X, y, stop_at, early)`` returns the best
    epoch; a refit (``epochs`` given) trains all rows for that many epochs. Stops at the wall cap."""

    PATIENCE, MAX_EPOCHS, EVAL_BATCH = 16, 10_000, 1024

    def __init__(self, regression: bool, metric_id: str, k: int, seed: int, threads: int, epochs: int | None,
                 **params: Any) -> None:
        self.regression, self.metric_id, self.k = regression, metric_id, k
        self.seed, self.threads, self.epochs = seed, threads, epochs
        self.p = {**TABM_DEFAULTS, **{key: v for key, v in params.items() if key in TABM_DEFAULTS}}
        self.classes_ = np.arange(k)

    # ------------------------------------------------------------------ preprocessing (fitted on the fit rows)
    def _fit_pre(self, X: Any) -> None:
        from sklearn.preprocessing import QuantileTransformer
        self.num_ = [c for c in X.columns if not isinstance(X[c].dtype, pd.CategoricalDtype)]
        self.cat_ = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
        N = X[self.num_].to_numpy(np.float64) if self.num_ else np.zeros((len(X), 0))
        self.median_ = np.nanmedian(N, axis=0) if N.shape[1] else np.zeros(0)
        self.median_ = np.where(np.isfinite(self.median_), self.median_, 0.0)
        N = np.where(np.isnan(N), self.median_, N)
        self.keep_ = ~np.all(N == N[:1], axis=0) if len(N) else np.zeros(N.shape[1], bool)
        N = N[:, self.keep_]
        self.qt_ = None
        if N.shape[1]:
            noise = np.random.default_rng(0).normal(0.0, 1e-5, N.shape)
            self.qt_ = QuantileTransformer(n_quantiles=max(min(len(N) // 30, 1000), 10), output_distribution="normal",
                                           subsample=10**9, random_state=self.seed % (2**31)).fit(N + noise)
        self.levels_ = []
        for c in self.cat_:
            s = X[c].astype(object)
            levels = sorted({str(v) for v in s.dropna()})
            if s.isna().any():
                levels.append("\x00nan")
            self.levels_.append({v: i for i, v in enumerate(levels)})

    def _transform(self, X: Any) -> tuple[Any, Any]:
        import torch
        xn = None
        if self.qt_ is not None:
            N = X[self.num_].to_numpy(np.float64)
            N = np.where(np.isnan(N), self.median_, N)[:, self.keep_]
            xn = torch.tensor(self.qt_.transform(N), dtype=torch.float32)
        xc = None
        if self.cat_:
            cols = []
            for c, lv in zip(self.cat_, self.levels_):
                vals = X[c].astype(object).to_numpy()
                cols.append([lv.get("\x00nan" if v is None or v != v else str(v), len(lv)) for v in vals])
            xc = torch.tensor(np.asarray(cols, dtype=np.int64).T.reshape(len(X), len(self.cat_)))
        return xn, xc

    # ------------------------------------------------------------------ model
    def _build(self, xn: Any) -> Any:
        from pytabkit.models.nn_models import rtdl_num_embeddings
        from pytabkit.models.nn_models.tabm import Model
        p = self.p
        n_num = 0 if xn is None else xn.shape[1]
        bins = None
        if n_num and p["n_bins"]:
            bins = rtdl_num_embeddings.compute_bins(xn, n_bins=max(2, min(p["n_bins"], len(xn) - 1)))
        cards = [len(lv) for lv in self.levels_]
        return Model(
            n_num_features=n_num, cat_cardinalities=cards, n_classes=1 if self.regression else self.k,
            backbone={"type": "MLP", "n_blocks": p["n_blocks"] or (3 if bins is None else 2), "d_block": p["d_block"],
                      "dropout": p["dropout"]},
            bins=bins,
            num_embeddings=None if bins is None else {"type": "PiecewiseLinearEmbeddings",
                                                      "d_embedding": p["d_embedding"], "activation": False,
                                                      "version": "B"},
            arch_type=p["arch"], k=p["tabm_k"], share_training_batches=False)

    def _forward(self, xn: Any, xc: Any) -> Any:
        """(N, k, d_out), evaluated in batches."""
        import torch
        n = len(xn) if xn is not None else len(xc)
        out = []
        with torch.inference_mode():
            for idx in torch.arange(n).split(self.EVAL_BATCH):
                out.append(self.model_(None if xn is None else xn[idx], None if xc is None else xc[idx]).float())
        return torch.cat(out)

    def _score(self, out: Any, t: Any) -> float:
        """Loss of the members' averaged prediction (lower is better)."""
        import torch
        if self.regression:
            return float(((out.mean(dim=1) - t) ** 2).mean())
        p = torch.softmax(out, dim=-1).mean(dim=1).clamp_min(1e-15)
        return float(torch.nn.functional.nll_loss(p.log(), t))

    def fit(self, X: Any, y: np.ndarray, stop_at: float, early: bool) -> int:
        import torch
        from pytabkit.models.nn_models.tabm import make_parameter_groups
        from sklearn.model_selection import train_test_split
        torch.set_num_threads(self.threads)
        torch.manual_seed(self.seed % (2**31))
        idx = np.arange(len(y))
        if early and self.epochs is None:
            try:
                tr, va = train_test_split(idx, test_size=0.1, random_state=self.seed % (2**31),
                                          stratify=None if self.regression else y)
            except ValueError:  # a class too small to stratify
                tr, va = train_test_split(idx, test_size=0.1, random_state=self.seed % (2**31))
        else:
            tr, va = idx, None
        self._fit_pre(X.iloc[tr])
        xn, xc = self._transform(X)
        if self.regression:
            self.mu_, self.sd_ = float(np.mean(y[tr])), float(np.std(y[tr]) or 1.0)
            t = torch.tensor((y - self.mu_) / self.sd_, dtype=torch.float32).reshape(-1, 1)
        else:
            t = torch.tensor(y, dtype=torch.long)
        sub = lambda z, r: None if z is None else z[torch.as_tensor(r)]  # noqa: E731
        xn_tr, xc_tr, t_tr = sub(xn, tr), sub(xc, tr), t[torch.as_tensor(tr)]
        self.model_ = self._build(xn_tr)
        opt = torch.optim.AdamW(make_parameter_groups(self.model_), lr=self.p["lr"], weight_decay=self.p["weight_decay"])
        kk, batch, n_tr = self.p["tabm_k"], self.p["batch"], len(tr)
        gen = torch.Generator().manual_seed(self.seed % (2**31))
        best, best_epoch, best_state = math.inf, 0, None
        epochs = self.epochs or self.MAX_EPOCHS
        for epoch in range(1, epochs + 1):
            self.model_.train()
            perm = torch.rand((kk, n_tr), generator=gen).argsort(dim=1)
            for part in perm.split(batch, dim=1):
                b = part.transpose(0, 1).flatten()
                opt.zero_grad(set_to_none=True)
                out = self.model_(None if xn_tr is None else xn_tr[b], None if xc_tr is None else xc_tr[b]).float()
                if self.regression:
                    loss = torch.nn.functional.mse_loss(out.flatten(0, 1), t_tr[b])
                else:
                    loss = torch.nn.functional.cross_entropy(out.flatten(0, 1), t_tr[b])
                loss.backward()
                opt.step()
            if va is not None:
                self.model_.eval()
                v = self._score(self._forward(sub(xn, va), sub(xc, va)), t[torch.as_tensor(va)])
                if v < best:
                    best, best_epoch = v, epoch
                    best_state = {n: q.detach().clone() for n, q in self.model_.state_dict().items()}
                elif epoch - best_epoch > self.PATIENCE:
                    break
            else:
                best_epoch = epoch
            if time.perf_counter() > stop_at:
                break
        if best_state is not None:
            self.model_.load_state_dict(best_state)
        self.model_.eval()
        return max(1, best_epoch)

    def predict(self, X: Any) -> np.ndarray:
        out = self._forward(*self._transform(X))
        return out.mean(dim=1).numpy().ravel() * self.sd_ + self.mu_

    def predict_proba(self, X: Any) -> np.ndarray:
        import torch
        return torch.softmax(self._forward(*self._transform(X)), dim=-1).mean(dim=1).numpy()


class RealMLPMember:
    """pytabkit RealMLP-TD with its defaults (its own 20% validation split and best-epoch selection); the wall cap
    goes to pytabkit's ``time_to_fit_in_seconds``. Numerics are median-imputed from the fit rows (RealMLP-TD does
    not impute); categoricals are passed as categories with missing as its own level."""

    def __init__(self, regression: bool, metric_id: str, k: int, seed: int, threads: int, epochs: int | None,
                 **params: Any) -> None:
        self.regression, self.metric_id, self.k = regression, metric_id, k
        self.seed, self.threads, self.params = seed, threads, dict(params)
        self.classes_ = np.arange(k)

    def _frame(self, X: Any) -> Any:
        F = X.copy()
        for c in self.num_:
            F[c] = F[c].astype(float).fillna(self.median_[c])
        for c in self.cat_:
            F[c] = pd.Categorical(F[c].astype(object).where(F[c].notna(), "\x00nan").astype(str),
                                  categories=self.levels_[c])
        return F

    def fit(self, X: Any, y: np.ndarray, stop_at: float, early: bool) -> None:
        from pytabkit import RealMLP_TD_Classifier, RealMLP_TD_Regressor
        self.num_ = [c for c in X.columns if not isinstance(X[c].dtype, pd.CategoricalDtype)]
        self.cat_ = [c for c in X.columns if isinstance(X[c].dtype, pd.CategoricalDtype)]
        med = X[self.num_].median() if self.num_ else pd.Series(dtype=float)
        self.median_ = {c: (float(med[c]) if np.isfinite(med[c]) else 0.0) for c in self.num_}
        self.levels_ = {c: sorted({str(v) for v in X[c].astype(object).dropna()} | {"\x00nan"}) for c in self.cat_}
        cls = RealMLP_TD_Regressor if self.regression else RealMLP_TD_Classifier
        self.est_ = cls(random_state=self.seed % (2**31), n_threads=self.threads, device="cpu", verbosity=0,
                        **{key: v for key, v in self.params.items() if key in ("n_epochs", "hidden_sizes", "lr")})
        left = stop_at - time.perf_counter()
        cap = None if not math.isfinite(left) else max(1, int(math.ceil(left)))
        self.est_.fit(self._frame(X), np.asarray(y, dtype=float if self.regression else np.int64),
                      cat_col_names=self.cat_ or None, time_to_fit_in_seconds=cap)
        if not self.regression:
            self.classes_ = np.asarray(self.est_.classes_)
        return None

    def predict(self, X: Any) -> np.ndarray:
        return np.asarray(self.est_.predict(self._frame(X)), dtype=float).ravel()

    def predict_proba(self, X: Any) -> np.ndarray:
        return np.asarray(self.est_.predict_proba(self._frame(X)), dtype=float)


def build_member(family: str, params: Mapping[str, Any], task_type: str, metric_id: str, k: int, seed: int,
                 threads: int, n_rows: int, iterations: int | None) -> Any:
    regression = task_type == "REGRESSION"
    if family == "tabm":
        return TabMMember(regression, metric_id, k, seed, threads, iterations, **dict(params))
    if family == "realmlp":
        return RealMLPMember(regression, metric_id, k, seed, threads, iterations, **dict(params))
    raise ValueError(family)
