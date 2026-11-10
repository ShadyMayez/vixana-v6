"""Compact torch MLP and TabM-mini network (``research_core_v5_5_1``; byte-identical in ``research_core_v5_7``),
verbatim. torch is imported inside the functions only. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import math
import time
from typing import Any

import numpy as np

TABM_MEMBERS = 8


class _TorchMLP:
    """Compact MLP on the linear model's preprocessing (median impute, standardize, one-hot): three SiLU
    layers of 256 with dropout 0.1, AdamW, batches of 256. Early stopping on an inner 10% split (patience
    15, best epoch restored); a refit trains all rows for the learned epoch count. Stops at the wall cap."""

    MAX_EPOCHS, PATIENCE, BATCH = 300, 15, 256

    def __init__(self, pre: Any, regression: bool, metric_id: str, k: int, seed: int, threads: int,
                 epochs: int | None, width: int = 256, dropout: float = 0.1, lr: float = 2e-3,
                 style: str = "plain", members: int = TABM_MEMBERS, batch: int = 256, scaled_batch: bool = False):
        self.pre, self.regression, self.metric_id, self.k = pre, regression, metric_id, k
        self.seed, self.threads, self.epochs = seed, threads, epochs
        self.width, self.dropout, self.lr, self.style = width, dropout, lr, style
        self.members, self.batch = members, batch
        self.scaled_batch = scaled_batch  # queued network fix: batch from the row count (V5.7.2 rule, at the root)
        self.classes_ = np.arange(k)

    def _net(self, d: int) -> Any:
        import torch.nn as nn
        out = 1 if self.regression else self.k
        w, p = self.width, self.dropout
        if self.style == "tabm":
            return _tabm_net(d, out, w, p, self.members)
        return nn.Sequential(nn.Linear(d, w), nn.SiLU(), nn.Dropout(p), nn.Linear(w, w), nn.SiLU(),
                             nn.Dropout(p), nn.Linear(w, w), nn.SiLU(), nn.Linear(w, out))

    def fit(self, X: Any, y: np.ndarray, stop_at: float, early: bool) -> int:
        import torch
        from sklearn.model_selection import train_test_split
        torch.set_num_threads(self.threads)
        torch.manual_seed(self.seed % (2**31))
        if self.scaled_batch and self.batch == 256:  # about 16 steps per epoch, 16 to 256 rows per batch
            rows = int(len(y) * (0.9 if early and self.epochs is None else 1.0))
            self.batch = int(min(256, max(16, rows // 16)))
        Z = np.asarray(self.pre.fit_transform(X), dtype=np.float32)
        if self.regression:
            self.mu, self.sd = float(np.mean(y)), float(np.std(y) or 1.0)
            t = torch.tensor(((y - self.mu) / self.sd).reshape(-1, 1), dtype=torch.float32)
            loss_fn = torch.nn.L1Loss() if self.metric_id == "mae" else torch.nn.MSELoss()
        else:
            t = torch.tensor(y, dtype=torch.long)
            loss_fn = torch.nn.CrossEntropyLoss()
        idx = np.arange(len(y))
        if early and self.epochs is None:
            tr, va = train_test_split(idx, test_size=0.1, random_state=self.seed % (2**31),
                                      stratify=None if self.regression else y)
        else:
            tr, va = idx, None
        Zt = torch.tensor(Z)
        self.net = self._net(Z.shape[1])
        if self.style == "tabm":  # RealMLP: β2 = 0.95, scaling layer at 6× the learning rate
            scale = [self.net.scale]
            rest = [q for q in self.net.parameters() if q is not self.net.scale]
            opt = torch.optim.AdamW([{"params": rest}, {"params": scale, "lr": 6 * self.lr}], lr=self.lr,
                                    betas=(0.9, 0.95), weight_decay=1e-4)
            loss_fn = _member_loss(loss_fn)
        else:
            opt = torch.optim.AdamW(self.net.parameters(), lr=self.lr, weight_decay=1e-5)
        rng = np.random.default_rng(self.seed)
        best, best_state, best_epoch, epochs = math.inf, None, 0, self.epochs or self.MAX_EPOCHS
        for epoch in range(1, epochs + 1):
            self.net.train()
            for b in np.array_split(rng.permutation(tr), max(1, len(tr) // self.batch)):
                opt.zero_grad()
                loss_fn(self.net(Zt[b]), t[b]).backward()
                opt.step()
            if va is not None:
                self.net.eval()
                with torch.no_grad():
                    v = float(self._val_loss(self.net(Zt[va]), t[va], loss_fn))
                if v < best:
                    best, best_epoch = v, epoch
                    best_state = {n: p.detach().clone() for n, p in self.net.state_dict().items()}
                elif epoch - best_epoch >= self.PATIENCE:
                    break
            else:
                best_epoch = epoch
            if time.perf_counter() > stop_at:
                break
        if best_state is not None:
            self.net.load_state_dict(best_state)
        self.net.eval()
        return max(1, best_epoch)

    def _val_loss(self, out: Any, t: Any, loss_fn: Any) -> Any:
        """Plain: the training loss. TabM: the loss of the members' averaged prediction (what is scored)."""
        import torch
        if self.style != "tabm":
            return loss_fn(out, t)
        if self.regression:
            return (out.mean(dim=1) - t).abs().mean() if self.metric_id == "mae" else ((out.mean(dim=1) - t) ** 2).mean()
        p = torch.softmax(out, dim=2).mean(dim=1).clamp_min(1e-15)
        return torch.nn.functional.nll_loss(p.log(), t)

    def _forward(self, X: Any) -> Any:
        import torch
        with torch.no_grad():
            return self.net(torch.tensor(np.asarray(self.pre.transform(X), dtype=np.float32)))

    def predict(self, X: Any) -> np.ndarray:
        out = self._forward(X)
        out = out.mean(dim=1) if self.style == "tabm" else out
        return out.numpy().ravel() * self.sd + self.mu

    def predict_proba(self, X: Any) -> np.ndarray:
        import torch
        out = self._forward(X)
        if self.style == "tabm":
            return torch.softmax(out, dim=2).mean(dim=1).numpy()
        return torch.softmax(out, dim=1).numpy()


def _tabm_net(d: int, out: int, width: int, dropout: float, members: int) -> Any:
    """TabM-mini (Gorishniy et al., ICLR 2025): a shared MLP whose input is multiplied per member by a fixed
    ±1-initialised adapter; one linear head per member. RealMLP's learnable scaling layer comes first."""
    import torch
    import torch.nn as nn

    class Net(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.scale = nn.Parameter(torch.ones(d))
            self.r = nn.Parameter(torch.randint(0, 2, (members, d)).float() * 2 - 1)
            self.body = nn.Sequential(nn.Linear(d, width), nn.SiLU(), nn.Dropout(dropout), nn.Linear(width, width),
                                      nn.SiLU(), nn.Dropout(dropout), nn.Linear(width, width), nn.SiLU(),
                                      nn.Dropout(dropout))
            self.head_w = nn.Parameter(torch.randn(members, width, out) / width ** 0.5)
            self.head_b = nn.Parameter(torch.zeros(members, out))

        def forward(self, x: Any) -> Any:  # (B, d) -> (B, members, out)
            h = self.body((x * self.scale).unsqueeze(1) * self.r)
            return torch.einsum("bkw,kwo->bko", h, self.head_w) + self.head_b

    return Net()


def _member_loss(loss_fn: Any) -> Any:
    """Mean of the members' losses (TabM trains every member on the same batch)."""
    def f(out: Any, t: Any) -> Any:
        members = out.shape[1]
        if t.dim() == 2:  # regression targets (B, 1)
            return loss_fn(out, t.unsqueeze(1).expand(-1, members, -1))
        return loss_fn(out.reshape(-1, out.shape[2]), t.repeat_interleave(members))
    return f
