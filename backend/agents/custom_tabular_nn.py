from __future__ import annotations

from typing import Any
import logging

logger = logging.getLogger(__name__)

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin, RegressorMixin
from sklearn.neural_network import MLPClassifier, MLPRegressor

# Lazy import inside the two _fit_* methods that use it (not at module top level):
# backend.brain.__init__ pulls in branch_executor, which imports CLASSIFICATION_MODELS
# from backend.agents — a real circular dependency (backend.agents -> this module ->
# backend.brain.v5.model_router -> backend.brain.__init__ -> backend.agents) that only
# "worked" at module top level by import-order luck (whichever package a caller imports
# first). backend.brain.v5.v5_pipeline.py already imports VRAMResourceLock the same lazy
# way for the same reason.

# Lazy PyTorch imports (do NOT import at module top-level to preserve Stage 1/2 isolation)
torch = None
nn = None
DataLoader = None
TensorDataset = None

def _ensure_torch():
    global torch, nn, DataLoader, TensorDataset
    if torch is None:
        try:
            import torch as _torch
            from torch import nn as _nn
            from torch.utils.data import DataLoader as _DataLoader, TensorDataset as _TensorDataset
            torch = _torch
            nn = _nn
            DataLoader = _DataLoader
            TensorDataset = _TensorDataset
        except Exception:
            pass
    return torch is not None


def _to_float32_array(X: Any) -> np.ndarray:
    if hasattr(X, "toarray"):
        X = X.toarray()
    elif isinstance(X, pd.DataFrame):
        X = X.to_numpy()
    else:
        X = np.asarray(X)
    if X.ndim == 1:
        X = X.reshape(-1, 1)
    return X.astype(np.float32, copy=False)


def _normalize_hidden_sizes(hidden_layer_sizes: Any) -> tuple[int, ...]:
    if isinstance(hidden_layer_sizes, str):
        items = [item.strip() for item in hidden_layer_sizes.split(",") if item.strip()]
        return tuple(max(8, int(item)) for item in items) or (128, 64)
    if isinstance(hidden_layer_sizes, (list, tuple)):
        return tuple(max(8, int(item)) for item in hidden_layer_sizes) or (128, 64)
    return (max(8, int(hidden_layer_sizes)),)


_TabularNet = None
_TabularTransformerNet = None
_nn_classes_built_with = None


def _ensure_nn_classes() -> bool:
    """Import torch (if needed) and build the real torch-backed model classes.

    Class *construction* must not happen until _ensure_torch() has actually
    succeeded — building them at module import time (the previous shape, an
    `if nn is not None:` gate at module top level) silently binds these names
    to no-op stub classes for the life of the process, since nothing calls
    _ensure_torch() before that top-level code runs exactly once (T-079).
    Idempotent: builds once per distinct `nn` object, caches on the module
    globals below. The cache is keyed on `nn`'s identity, not just "already
    built" — a test that monkeypatches this module's `nn` to a fake stub
    (to exercise the fallback path) would otherwise poison the cache
    permanently: build once against the fake, and every subsequent real fit
    in the same process gets a class whose base is the fake, not
    torch.nn.Module. Keying on identity means the next call after the
    monkeypatch is undone rebuilds against the real module.

    Returns True iff torch is available and the classes are torch-backed,
    False iff torch import failed (fallback is the only option).
    """
    global _TabularNet, _TabularTransformerNet, _nn_classes_built_with
    if not _ensure_torch():
        return False
    if _TabularNet is not None and _nn_classes_built_with is nn:
        return True

    class _TabularNetImpl(nn.Module):
        def __init__(
            self,
            input_dim: int,
            output_dim: int,
            hidden_layer_sizes: tuple[int, ...],
            dropout: float,
            batch_norm: bool,
            use_layer_norm: bool = False,
        ) -> None:
            super().__init__()
            layers: list[nn.Module] = []
            in_features = input_dim
            for width in hidden_layer_sizes:
                layers.append(nn.Linear(in_features, width))
                if use_layer_norm:
                    layers.append(nn.LayerNorm(width))
                elif batch_norm:
                    layers.append(nn.BatchNorm1d(width))
                layers.append(nn.ReLU())
                if dropout > 0:
                    layers.append(nn.Dropout(dropout))
                in_features = width
            layers.append(nn.Linear(in_features, output_dim))
            self.network = nn.Sequential(*layers)

        def forward(self, x):
            return self.network(x)

    class _TabularTransformerNetImpl(nn.Module):
        """Feature Tokenization Transformer for tabular data.

        Each feature is independently projected to a d_token embedding vector.
        The resulting sequence of tokens is passed through a standard
        Transformer encoder (multi-head self-attention + FFN).
        The [CLS] token representation is used for final prediction.

        Architecture:
          Input [B, F]
          → Feature tokenizer [B, F+1, d_token]  (F features + 1 CLS token)
          → Transformer encoder layers (n_layers × [MHA + FFN])
          → CLS token → head MLP → output logits
        """

        def __init__(
            self,
            input_dim: int,
            output_dim: int,
            d_token: int = 64,
            n_heads: int = 4,
            n_layers: int = 2,
            ffn_factor: float = 1.333,
            dropout: float = 0.1,
            residual_dropout: float = 0.0,
            embedding_dropout: float = 0.1,
        ) -> None:
            super().__init__()
            assert d_token % n_heads == 0, "d_token must be divisible by n_heads"

            # Feature tokenizer: one linear per feature (no shared weights)
            self.feature_tokenizer = nn.Linear(input_dim, input_dim * d_token, bias=False)
            self._input_dim = input_dim
            self._d_token = d_token
            self.embedding_dropout = nn.Dropout(embedding_dropout)

            # CLS token
            self.cls_token = nn.Parameter(torch.zeros(1, 1, d_token))
            nn.init.normal_(self.cls_token, std=0.02)

            # Positional embedding (optional, learned)
            self.pos_embed = nn.Parameter(torch.zeros(1, input_dim + 1, d_token))
            nn.init.normal_(self.pos_embed, std=0.02)

            # Transformer encoder
            encoder_layer = nn.TransformerEncoderLayer(
                d_model=d_token,
                nhead=n_heads,
                dim_feedforward=max(4, int(d_token * ffn_factor)),
                dropout=dropout,
                activation="relu",
                batch_first=True,
                norm_first=True,   # Pre-LN (more stable for small datasets)
            )
            self.transformer = nn.TransformerEncoder(encoder_layer, num_layers=n_layers)

            # Output head: LN → Linear → GELU → Linear
            self.head = nn.Sequential(
                nn.LayerNorm(d_token),
                nn.Linear(d_token, max(d_token // 2, 32)),
                nn.GELU(),
                nn.Dropout(residual_dropout + dropout * 0.5),
                nn.Linear(max(d_token // 2, 32), output_dim),
            )

        def forward(self, x: "torch.Tensor") -> "torch.Tensor":  # [B, F]
            B = x.shape[0]

            # Feature tokenization: reshape linear output to [B, F, d_token]
            tokens = self.feature_tokenizer(x)  # [B, F * d_token]
            tokens = tokens.view(B, self._input_dim, self._d_token)  # [B, F, d_token]
            tokens = self.embedding_dropout(tokens)

            # Prepend CLS token: [B, 1+F, d_token]
            cls = self.cls_token.expand(B, -1, -1)
            tokens = torch.cat([cls, tokens], dim=1)  # [B, 1+F, d_token]

            # Add positional embeddings
            tokens = tokens + self.pos_embed[:, : tokens.shape[1], :]

            # Transformer encoder
            encoded = self.transformer(tokens)  # [B, 1+F, d_token]

            # Use CLS token for classification
            cls_out = encoded[:, 0, :]  # [B, d_token]

            return self.head(cls_out)   # [B, output_dim]

    _TabularNet = _TabularNetImpl
    _TabularTransformerNet = _TabularTransformerNetImpl
    _nn_classes_built_with = nn
    return True


class _BaseVixanaTabularNN(BaseEstimator):
    def __init__(
        self,
        hidden_layer_sizes: tuple[int, ...] | list[int] | str = (256, 128),
        learning_rate: float = 1e-3,
        batch_size: int = 128,
        max_epochs: int = 200,
        patience: int = 20,
        dropout: float = 0.1,
        weight_decay: float = 0.05,
        batch_norm: bool = True,
        random_state: int = 42,
        device: str = "auto",
        verbose: bool = False,
        label_smoothing: float = 0.05,
    ) -> None:
        self.hidden_layer_sizes = hidden_layer_sizes
        self.learning_rate = learning_rate
        self.batch_size = batch_size
        self.max_epochs = max_epochs
        self.patience = patience
        self.dropout = dropout
        self.weight_decay = weight_decay
        self.batch_norm = batch_norm
        self.random_state = random_state
        self.device = device
        self.verbose = verbose
        self.label_smoothing = label_smoothing

    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        if hasattr(self, "model_") and self._is_torch_model():
            state["model_state_dict_"] = {k: v.cpu() for k, v in self.model_.state_dict().items()}
            state["model_"] = None
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if "model_state_dict_" in state and state["model_state_dict_"] is not None:
            if not _ensure_nn_classes():
                raise RuntimeError(
                    "Cannot restore a torch-backed VixanaTabularNN model: torch is "
                    "unavailable in this environment."
                )
            resolved_device = self._resolve_device()
            hidden = _normalize_hidden_sizes(self.hidden_layer_sizes)
            self.model_ = _TabularNet(
                input_dim=self.n_features_in_,
                output_dim=self.output_dim_,
                hidden_layer_sizes=hidden,
                dropout=float(self.dropout),
                batch_norm=self.use_batch_norm_,
                use_layer_norm=self.use_layer_norm_,
            )
            self.model_.load_state_dict(state["model_state_dict_"])
            self.model_.cpu()
            self.model_.eval()

    def _resolve_device(self) -> str:
        if torch is None:
            return "cpu"
        if self.device != "auto":
            return self.device
        try:
            from backend.brain.v5.plan_b_config import get_plan_b_config
            if get_plan_b_config().ml_device == "cpu":
                return "cpu"
        except Exception:
            pass
        return "cuda" if bool(torch.cuda.is_available()) else "cpu"

    def _validation_indices(self, n_rows: int) -> tuple[np.ndarray, np.ndarray]:
        if n_rows < 20:
            idx = np.arange(n_rows)
            return idx, idx[:0]
        rng = np.random.default_rng(self.random_state)
        indices = rng.permutation(n_rows)
        val_size = max(1, min(n_rows // 5, 512))
        return indices[val_size:], indices[:val_size]

    def _fallback_fit(self, X: Any, y: Any, classifier: bool, sample_weight: Any = None) -> "_BaseVixanaTabularNN":
        hidden = _normalize_hidden_sizes(self.hidden_layer_sizes)
        estimator = (
            MLPClassifier(
                hidden_layer_sizes=hidden,
                alpha=self.weight_decay,
                learning_rate_init=self.learning_rate,
                batch_size=max(16, int(self.batch_size)),
                max_iter=max(50, int(self.max_epochs * 10)),
                random_state=self.random_state,
            )
            if classifier
            else MLPRegressor(
                hidden_layer_sizes=hidden,
                alpha=self.weight_decay,
                learning_rate_init=self.learning_rate,
                batch_size=max(16, int(self.batch_size)),
                max_iter=max(50, int(self.max_epochs * 10)),
                random_state=self.random_state,
            )
        )
        X_np = _to_float32_array(X)
        if sample_weight is not None:
            import inspect
            if "sample_weight" in inspect.signature(estimator.fit).parameters:
                estimator.fit(X_np, y, sample_weight=np.asarray(sample_weight))
            else:
                estimator.fit(X_np, y)
        else:
            estimator.fit(X_np, y)
        self.model_ = estimator
        self.classes_ = getattr(estimator, "classes_", None)
        self.n_features_in_ = X_np.shape[1]
        if isinstance(X, pd.DataFrame):
            self.feature_names_in_ = list(X.columns)
        return self

    def _fit_neural(self, X: Any, y: Any, classifier: bool, sample_weight: Any = None) -> "_BaseVixanaTabularNN":
        X_np = _to_float32_array(X)
        hidden = _normalize_hidden_sizes(self.hidden_layer_sizes)
        if isinstance(X, pd.DataFrame):
            self.feature_names_in_ = list(X.columns)
        self.n_features_in_ = X_np.shape[1]

        train_idx, val_idx = self._validation_indices(len(X_np))
        X_train = X_np[train_idx]
        X_val = X_np[val_idx] if len(val_idx) else X_np[train_idx]
        resolved_device = self._resolve_device()
        torch.manual_seed(int(self.random_state))

        # Setup sample weights
        if sample_weight is not None:
            sample_weight_np = np.asarray(sample_weight, dtype=np.float32)
            w_train = sample_weight_np[train_idx]
        else:
            w_train = np.ones(len(train_idx), dtype=np.float32)

        if classifier:
            classes, y_encoded = np.unique(np.asarray(y), return_inverse=True)
            self.classes_ = classes
            y_train = y_encoded[train_idx]
            y_val = y_encoded[val_idx] if len(val_idx) else y_encoded[train_idx]
            output_dim = 1 if len(classes) <= 2 else len(classes)
            if output_dim == 1:
                positives = max(float(np.sum(y_train == 1)), 1.0)
                negatives = max(float(np.sum(y_train == 0)), 1.0)
                pos_weight = torch.tensor([negatives / positives], dtype=torch.float32, device=resolved_device)
                criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight, reduction="none")
            else:
                criterion = nn.CrossEntropyLoss(reduction="none", label_smoothing=getattr(self, "label_smoothing", 0.05))
        else:
            y_array = np.asarray(y, dtype=np.float32)
            y_train = y_array[train_idx]
            y_val = y_array[val_idx] if len(val_idx) else y_array[train_idx]
            output_dim = 1
            criterion = nn.MSELoss(reduction="none")

        self.output_dim_ = output_dim
        self.use_batch_norm_ = bool(self.batch_norm) and len(X_train) >= 500
        self.use_layer_norm_ = bool(self.batch_norm) and len(X_train) < 500

        from backend.brain.v5.model_router import VRAMResourceLock
        with VRAMResourceLock().acquire():
            model = _TabularNet(
                input_dim=X_np.shape[1],
                output_dim=output_dim,
                hidden_layer_sizes=hidden,
                dropout=float(self.dropout),
                batch_norm=self.use_batch_norm_,
                use_layer_norm=self.use_layer_norm_,
            ).to(resolved_device)
        optimizer = torch.optim.AdamW(
            model.parameters(),
            lr=float(self.learning_rate),
            weight_decay=float(self.weight_decay),
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer,
            T_max=max(1, int(self.max_epochs)),
            eta_min=1e-6,
        )

        X_train_tensor = torch.tensor(X_train, dtype=torch.float32)
        w_train_tensor = torch.tensor(w_train, dtype=torch.float32)
        if classifier and output_dim == 1:
            y_train_tensor = torch.tensor(y_train, dtype=torch.float32)
            y_val_tensor = torch.tensor(y_val, dtype=torch.float32)
        elif classifier:
            y_train_tensor = torch.tensor(y_train, dtype=torch.long)
            y_val_tensor = torch.tensor(y_val, dtype=torch.long)
        else:
            y_train_tensor = torch.tensor(y_train, dtype=torch.float32)
            y_val_tensor = torch.tensor(y_val, dtype=torch.float32)

        dataset = TensorDataset(X_train_tensor, y_train_tensor, w_train_tensor)
        loader = DataLoader(
            dataset,
            batch_size=max(16, min(int(self.batch_size), len(dataset))),
            shuffle=True,
        )
        X_val_tensor = torch.tensor(X_val, dtype=torch.float32, device=resolved_device)
        y_val_tensor = y_val_tensor.to(resolved_device)

        best_state: dict[str, Any] | None = None
        best_loss = float("inf")
        stale_epochs = 0

        for _ in range(max(4, int(self.max_epochs))):
            model.train()
            for batch_X, batch_y, batch_w in loader:
                batch_X = batch_X.to(resolved_device)
                batch_y = batch_y.to(resolved_device)
                batch_w = batch_w.to(resolved_device)
                optimizer.zero_grad()
                logits = model(batch_X)
                if classifier and output_dim == 1:
                    smooth_y = batch_y
                    ls = getattr(self, "label_smoothing", 0.05)
                    if ls > 0:
                        smooth_y = batch_y * (1.0 - ls) + 0.5 * ls
                    loss_elements = criterion(logits.squeeze(-1), smooth_y)
                elif classifier:
                    loss_elements = criterion(logits, batch_y)
                else:
                    loss_elements = criterion(logits.squeeze(-1), batch_y)
                loss = (loss_elements * batch_w).mean()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                optimizer.step()
            scheduler.step()

            model.eval()
            with torch.no_grad():
                val_logits = model(X_val_tensor)
                if classifier and output_dim == 1:
                    smooth_val_y = y_val_tensor
                    ls = getattr(self, "label_smoothing", 0.05)
                    if ls > 0:
                        smooth_val_y = y_val_tensor * (1.0 - ls) + 0.5 * ls
                    val_loss_elements = nn.BCEWithLogitsLoss(reduction="none")(val_logits.squeeze(-1), smooth_val_y)
                elif classifier:
                    val_loss_elements = nn.CrossEntropyLoss(reduction="none", label_smoothing=getattr(self, "label_smoothing", 0.05))(val_logits, y_val_tensor)
                else:
                    val_loss_elements = nn.MSELoss(reduction="none")(val_logits.squeeze(-1), y_val_tensor)
                val_loss = float(val_loss_elements.mean().item())

            if val_loss + 1e-5 < best_loss:
                best_loss = val_loss
                best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
                stale_epochs = 0
            else:
                stale_epochs += 1
                if stale_epochs >= max(2, int(self.paws if hasattr(self, "paws") else self.patience)):
                    break

        if best_state is not None:
            model.load_state_dict(best_state)
        self.model_ = model.cpu()
        self.device_ = resolved_device
        return self

    def _predict_tensor(self, X: Any):
        if torch is None or nn is None or not self._is_torch_model():
            return None
        X_np = _to_float32_array(X)
        self.model_.eval()
        with torch.no_grad():
            logits = self.model_(torch.tensor(X_np, dtype=torch.float32))
        return logits

    def _is_torch_model(self) -> bool:
        return nn is not None and hasattr(self, "model_") and isinstance(self.model_, nn.Module)


class VixanaTabularNNClassifier(_BaseVixanaTabularNN, ClassifierMixin):
    def fit(self, X: Any, y: Any, sample_weight: Any = None):
        if not _ensure_nn_classes():
            self.fit_backend_ = "sklearn_fallback_missing_torch"
            return self._fallback_fit(X, y, classifier=True, sample_weight=sample_weight)
        try:
            fitted = self._fit_neural(X, y, classifier=True, sample_weight=sample_weight)
            if not hasattr(fitted, "model_"):
                raise RuntimeError("Neural fit completed without initializing model_.")
            self.fit_backend_ = "torch"
            return fitted
        except RuntimeError as exc:
            self.last_fit_error_ = str(exc)
            self.fit_backend_ = "sklearn_fallback_after_torch_failure"
            return self._fallback_fit(X, y, classifier=True, sample_weight=sample_weight)

    def predict_proba(self, X: Any) -> np.ndarray:
        model = getattr(self, "model_", None)
        if model is None:
            raise RuntimeError("Model is not fitted.")
        if hasattr(model, "predict_proba") and not self._is_torch_model():
            return model.predict_proba(_to_float32_array(X))
        logits = self._predict_tensor(X)
        if logits is None:
            raise RuntimeError("Model is not fitted.")
        if logits.ndim == 1 or logits.shape[1] == 1:
            positive = torch.sigmoid(logits.reshape(-1)).cpu().numpy()
            return np.column_stack([1.0 - positive, positive])
        return torch.softmax(logits, dim=1).cpu().numpy()

    def predict(self, X: Any):
        model = getattr(self, "model_", None)
        if model is None:
            raise RuntimeError("Model is not fitted.")
        if hasattr(model, "predict") and not self._is_torch_model():
            return model.predict(_to_float32_array(X))
        proba = self.predict_proba(X)
        if proba.shape[1] == 2:
            indices = (proba[:, 1] >= 0.5).astype(int)
        else:
            indices = np.argmax(proba, axis=1)
        return np.asarray(self.classes_)[indices]


class VixanaTabularNNRegressor(_BaseVixanaTabularNN, RegressorMixin):
    def fit(self, X: Any, y: Any, sample_weight: Any = None):
        if not _ensure_nn_classes():
            self.fit_backend_ = "sklearn_fallback_missing_torch"
            return self._fallback_fit(X, y, classifier=False, sample_weight=sample_weight)
        try:
            fitted = self._fit_neural(X, y, classifier=False, sample_weight=sample_weight)
            if not hasattr(fitted, "model_"):
                raise RuntimeError("Neural fit completed without initializing model_.")
            self.fit_backend_ = "torch"
            return fitted
        except RuntimeError as exc:
            self.last_fit_error_ = str(exc)
            self.fit_backend_ = "sklearn_fallback_after_torch_failure"
            return self._fallback_fit(X, y, classifier=False, sample_weight=sample_weight)

    def predict(self, X: Any) -> np.ndarray:
        model = getattr(self, "model_", None)
        if model is None:
            raise RuntimeError("Model is not fitted.")
        if hasattr(model, "predict") and not self._is_torch_model():
            return np.asarray(model.predict(_to_float32_array(X)), dtype=float)
        logits = self._predict_tensor(X)
        if logits is None:
            raise RuntimeError("Model is not fitted.")
        return logits.reshape(-1).cpu().numpy()


# ─────────────────────────────────────────────────────────────────────────────
# V5: Tabular Transformer (Feature Tokenization Transformer — FT-Transformer)
# ─────────────────────────────────────────────────────────────────────────────

class _BaseVixanaTabularTransformer(BaseEstimator):
    """Base class for FT-Transformer based tabular models.

    Uses the same sklearn estimator interface as _BaseVixanaTabularNN.
    Falls back to sklearn MLP (same as VixanaTabularNN) if torch unavailable.

    Hyperparameters:
        d_token:    Feature embedding dimension (must be divisible by n_heads)
        n_heads:    Number of attention heads
        n_layers:   Number of Transformer encoder layers
        ffn_factor: Multiplier for the FFN hidden dim (d_token × ffn_factor)
        residual_dropout: Dropout on residual connections in transformer
    """

    def __init__(
        self,
        d_token: int = 64,
        n_heads: int = 4,
        n_layers: int = 2,
        ffn_factor: float = 1.333,
        dropout: float = 0.1,
        residual_dropout: float = 0.0,
        learning_rate: float = 5e-4,
        weight_decay: float = 0.05,
        batch_size: int = 128,
        max_epochs: int = 150,
        patience: int = 20,
        random_state: int = 42,
        device: str = "auto",
        verbose: bool = False,
        label_smoothing: float = 0.05,
    ) -> None:
        self.d_token = d_token
        self.n_heads = n_heads
        self.n_layers = n_layers
        self.ffn_factor = ffn_factor
        self.dropout = dropout
        self.residual_dropout = residual_dropout
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay
        self.batch_size = batch_size
        self.max_epochs = max_epochs
        self.patience = patience
        self.random_state = random_state
        self.device = device
        self.verbose = verbose
        self.label_smoothing = label_smoothing

    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        if hasattr(self, "model_") and self._is_torch_model():
            state["model_state_dict_"] = {k: v.cpu() for k, v in self.model_.state_dict().items()}
            state["model_"] = None
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if "model_state_dict_" in state and state["model_state_dict_"] is not None:
            if not _ensure_nn_classes():
                raise RuntimeError(
                    "Cannot restore a torch-backed VixanaTabularTransformer model: "
                    "torch is unavailable in this environment."
                )
            resolved_device = self._resolve_device()
            self.model_ = _TabularTransformerNet(
                input_dim=self.n_features_in_,
                output_dim=self.output_dim_,
                d_token=self.d_token_resolved_,
                n_heads=self.n_heads,
                n_layers=max(1, int(self.n_layers)),
                ffn_factor=float(self.ffn_factor),
                dropout=float(self.dropout),
                residual_dropout=float(self.residual_dropout),
                embedding_dropout=0.1,
            )
            self.model_.load_state_dict(state["model_state_dict_"])
            self.model_.cpu()
            self.model_.eval()

    # Re-use helpers from _BaseVixanaTabularNN
    def _resolve_device(self) -> str:
        if torch is None:
            return "cpu"
        if self.device != "auto":
            return self.device
        return "cuda" if bool(torch.cuda.is_available()) else "cpu"

    def _validation_indices(self, n_rows: int) -> tuple[np.ndarray, np.ndarray]:
        if n_rows < 20:
            idx = np.arange(n_rows)
            return idx, idx[:0]
        rng = np.random.default_rng(self.random_state)
        indices = rng.permutation(n_rows)
        val_size = max(1, min(n_rows // 5, 512))
        return indices[val_size:], indices[:val_size]

    def _fallback_fit(self, X: Any, y: Any, classifier: bool, sample_weight: Any = None) -> "_BaseVixanaTabularTransformer":
        """Fallback to sklearn MLP when torch is unavailable."""
        estimator = (
            MLPClassifier(
                hidden_layer_sizes=(256, 128),
                alpha=self.weight_decay,
                learning_rate_init=self.learning_rate,
                batch_size=max(16, int(self.batch_size)),
                max_iter=max(50, int(self.max_epochs * 10)),
                random_state=self.random_state,
            )
            if classifier
            else MLPRegressor(
                hidden_layer_sizes=(256, 128),
                alpha=self.weight_decay,
                learning_rate_init=self.learning_rate,
                batch_size=max(16, int(self.batch_size)),
                max_iter=max(50, int(self.max_epochs * 10)),
                random_state=self.random_state,
            )
        )
        X_np = _to_float32_array(X)
        if sample_weight is not None:
            import inspect
            if "sample_weight" in inspect.signature(estimator.fit).parameters:
                estimator.fit(X_np, y, sample_weight=np.asarray(sample_weight))
            else:
                estimator.fit(X_np, y)
        else:
            estimator.fit(X_np, y)
        self.model_ = estimator
        self.classes_ = getattr(estimator, "classes_", None)
        self.n_features_in_ = X_np.shape[1]
        if isinstance(X, pd.DataFrame):
            self.feature_names_in_ = list(X.columns)
        return self

    def _fit_transformer(self, X: Any, y: Any, classifier: bool, sample_weight: Any = None) -> "_BaseVixanaTabularTransformer":
        """Train the FT-Transformer architecture."""
        X_np = _to_float32_array(X)
        if isinstance(X, pd.DataFrame):
            self.feature_names_in_ = list(X.columns)
        self.n_features_in_ = X_np.shape[1]

        train_idx, val_idx = self._validation_indices(len(X_np))
        X_train_np = X_np[train_idx]
        X_val_np = X_np[val_idx] if len(val_idx) else X_np[train_idx]
        resolved_device = self._resolve_device()
        torch.manual_seed(int(self.random_state))

        # Setup sample weights
        if sample_weight is not None:
            sample_weight_np = np.asarray(sample_weight, dtype=np.float32)
            w_train = sample_weight_np[train_idx]
        else:
            w_train = np.ones(len(train_idx), dtype=np.float32)

        # Ensure d_token divisible by n_heads
        d_token = self.d_token
        n_heads = self.n_heads
        if d_token % n_heads != 0:
            d_token = max(n_heads, (d_token // n_heads) * n_heads)

        if classifier:
            classes, y_encoded = np.unique(np.asarray(y), return_inverse=True)
            self.classes_ = classes
            y_train = y_encoded[train_idx]
            y_val = y_encoded[val_idx] if len(val_idx) else y_encoded[train_idx]
            output_dim = 1 if len(classes) <= 2 else len(classes)
            if output_dim == 1:
                positives = max(float(np.sum(y_train == 1)), 1.0)
                negatives = max(float(np.sum(y_train == 0)), 1.0)
                pos_weight = torch.tensor([negatives / positives], dtype=torch.float32, device=resolved_device)
                criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight, reduction="none")
            else:
                criterion = nn.CrossEntropyLoss(reduction="none", label_smoothing=getattr(self, "label_smoothing", 0.05))
        else:
            y_array = np.asarray(y, dtype=np.float32)
            y_train = y_array[train_idx]
            y_val = y_array[val_idx] if len(val_idx) else y_array[train_idx]
            output_dim = 1
            criterion = nn.MSELoss(reduction="none")

        self.output_dim_ = output_dim
        self.d_token_resolved_ = d_token

        from backend.brain.v5.model_router import VRAMResourceLock
        with VRAMResourceLock().acquire():
            model = _TabularTransformerNet(
                input_dim=X_np.shape[1],
                output_dim=output_dim,
                d_token=d_token,
                n_heads=n_heads,
                n_layers=max(1, int(self.n_layers)),
                ffn_factor=float(self.ffn_factor),
                dropout=float(self.dropout),
                residual_dropout=float(self.residual_dropout),
                embedding_dropout=0.1,
            ).to(resolved_device)

        optimizer = torch.optim.AdamW(
            model.parameters(),
            lr=float(self.learning_rate),
            weight_decay=float(self.weight_decay),
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer,
            T_max=max(1, int(self.max_epochs)),
            eta_min=1e-7,
        )

        X_train_tensor = torch.tensor(X_train_np, dtype=torch.float32)
        w_train_tensor = torch.tensor(w_train, dtype=torch.float32)
        X_val_tensor = torch.tensor(X_val_np, dtype=torch.float32, device=resolved_device)
        if classifier and output_dim == 1:
            y_train_tensor = torch.tensor(y_train, dtype=torch.float32)
            y_val_tensor = torch.tensor(y_val, dtype=torch.float32).to(resolved_device)
        elif classifier:
            y_train_tensor = torch.tensor(y_train, dtype=torch.long)
            y_val_tensor = torch.tensor(y_val, dtype=torch.long).to(resolved_device)
        else:
            y_train_tensor = torch.tensor(y_train, dtype=torch.float32)
            y_val_tensor = torch.tensor(y_val, dtype=torch.float32).to(resolved_device)

        dataset = TensorDataset(X_train_tensor, y_train_tensor, w_train_tensor)
        loader = DataLoader(
            dataset,
            batch_size=max(16, min(int(self.batch_size), len(dataset))),
            shuffle=True,
        )

        best_state: dict[str, Any] | None = None
        best_loss = float("inf")
        stale_epochs = 0

        for _ in range(max(4, int(self.max_epochs))):
            model.train()
            for batch_X, batch_y, batch_w in loader:
                batch_X = batch_X.to(resolved_device)
                batch_y = batch_y.to(resolved_device)
                batch_w = batch_w.to(resolved_device)
                optimizer.zero_grad()
                logits = model(batch_X)
                if classifier and output_dim == 1:
                    smooth_y = batch_y
                    ls = getattr(self, "label_smoothing", 0.05)
                    if ls > 0:
                        smooth_y = batch_y * (1.0 - ls) + 0.5 * ls
                    loss_elements = criterion(logits.squeeze(-1), smooth_y)
                elif classifier:
                    loss_elements = criterion(logits, batch_y)
                else:
                    loss_elements = criterion(logits.squeeze(-1), batch_y)
                loss = (loss_elements * batch_w).mean()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                optimizer.step()
            scheduler.step()

            model.eval()
            with torch.no_grad():
                val_logits = model(X_val_tensor)
                if classifier and output_dim == 1:
                    smooth_val_y = y_val_tensor
                    ls = getattr(self, "label_smoothing", 0.05)
                    if ls > 0:
                        smooth_val_y = y_val_tensor * (1.0 - ls) + 0.5 * ls
                    val_loss_elements = nn.BCEWithLogitsLoss(reduction="none")(val_logits.squeeze(-1), smooth_val_y)
                elif classifier:
                    val_loss_elements = nn.CrossEntropyLoss(reduction="none", label_smoothing=getattr(self, "label_smoothing", 0.05))(val_logits, y_val_tensor)
                else:
                    val_loss_elements = nn.MSELoss(reduction="none")(val_logits.squeeze(-1), y_val_tensor)
                val_loss = float(val_loss_elements.mean().item())

            if val_loss + 1e-5 < best_loss:
                best_loss = val_loss
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
                stale_epochs = 0
            else:
                stale_epochs += 1
                if stale_epochs >= max(2, int(self.patience)):
                    break

        if best_state is not None:
            model.load_state_dict(best_state)
        self.model_ = model.cpu()
        self.device_ = resolved_device
        return self

    def _predict_tensor(self, X: Any):
        if torch is None or nn is None or not self._is_torch_model():
            return None
        X_np = _to_float32_array(X)
        self.model_.eval()
        with torch.no_grad():
            logits = self.model_(torch.tensor(X_np, dtype=torch.float32))
        return logits

    def _is_torch_model(self) -> bool:
        return nn is not None and hasattr(self, "model_") and isinstance(self.model_, nn.Module)


class VixanaTabularTransformerClassifier(_BaseVixanaTabularTransformer, ClassifierMixin):
    """FT-Transformer based tabular classifier.

    Uses multi-head self-attention over feature tokens (one embedding per feature).
    Falls back to sklearn MLP when PyTorch is not available.
    """

    def fit(self, X: Any, y: Any, sample_weight: Any = None) -> "VixanaTabularTransformerClassifier":
        if not _ensure_nn_classes():
            self.fit_backend_ = "sklearn_fallback_missing_torch"
            return self._fallback_fit(X, y, classifier=True, sample_weight=sample_weight)
        try:
            fitted = self._fit_transformer(X, y, classifier=True, sample_weight=sample_weight)
            if not hasattr(fitted, "model_"):
                raise RuntimeError("Transformer fit completed without model_.")
            self.fit_backend_ = "torch_transformer"
            return fitted
        except RuntimeError as exc:
            self.last_fit_error_ = str(exc)
            self.fit_backend_ = "sklearn_fallback_after_torch_failure"
            return self._fallback_fit(X, y, classifier=True, sample_weight=sample_weight)

    def predict_proba(self, X: Any) -> np.ndarray:
        model = getattr(self, "model_", None)
        if model is None:
            raise RuntimeError("Model is not fitted.")
        if hasattr(model, "predict_proba") and not self._is_torch_model():
            return model.predict_proba(_to_float32_array(X))
        logits = self._predict_tensor(X)
        if logits is None:
            raise RuntimeError("Model is not fitted.")
        classes_ = getattr(self, "classes_", None)
        if logits.ndim == 1 or logits.shape[1] == 1:
            positive = torch.sigmoid(logits.reshape(-1)).cpu().numpy()
            return np.column_stack([1.0 - positive, positive])
        return torch.softmax(logits, dim=1).cpu().numpy()

    def predict(self, X: Any):
        model = getattr(self, "model_", None)
        if model is None:
            raise RuntimeError("Model is not fitted.")
        if hasattr(model, "predict") and not self._is_torch_model():
            return model.predict(_to_float32_array(X))
        proba = self.predict_proba(X)
        if proba.shape[1] == 2:
            indices = (proba[:, 1] >= 0.5).astype(int)
        else:
            indices = np.argmax(proba, axis=1)
        return np.asarray(self.classes_)[indices]


class VixanaTabularTransformerRegressor(_BaseVixanaTabularTransformer, RegressorMixin):
    """FT-Transformer based tabular regressor.

    Uses multi-head self-attention over feature tokens.
    Falls back to sklearn MLP when PyTorch is not available.
    """

    def fit(self, X: Any, y: Any, sample_weight: Any = None) -> "VixanaTabularTransformerRegressor":
        if not _ensure_nn_classes():
            self.fit_backend_ = "sklearn_fallback_missing_torch"
            return self._fallback_fit(X, y, classifier=False, sample_weight=sample_weight)
        try:
            fitted = self._fit_transformer(X, y, classifier=False, sample_weight=sample_weight)
            if not hasattr(fitted, "model_"):
                raise RuntimeError("Transformer fit completed without model_.")
            self.fit_backend_ = "torch_transformer"
            return fitted
        except RuntimeError as exc:
            self.last_fit_error_ = str(exc)
            self.fit_backend_ = "sklearn_fallback_after_torch_failure"
            return self._fallback_fit(X, y, classifier=False, sample_weight=sample_weight)

    def predict(self, X: Any) -> np.ndarray:
        model = getattr(self, "model_", None)
        if model is None:
            raise RuntimeError("Model is not fitted.")
        if hasattr(model, "predict") and not self._is_torch_model():
            return np.asarray(model.predict(_to_float32_array(X)), dtype=float)
        logits = self._predict_tensor(X)
        if logits is None:
            raise RuntimeError("Model is not fitted.")
        return logits.reshape(-1).cpu().numpy()


def get_tabpfn_max_classes() -> int:
    try:
        import tabpfn
        version_str = getattr(tabpfn, "__version__", "0.0.0")
        try:
            from packaging.version import parse as parse_version
            v = parse_version(version_str)
            major = v.major
        except ImportError:
            parts = []
            for p in version_str.split('.'):
                clean_p = ""
                for char in p:
                    if char.isdigit():
                        clean_p += char
                    else:
                        break
                parts.append(int(clean_p) if clean_p else 0)
            major = parts[0] if parts else 0

        if major >= 3:
            return 160
        else:
            return 10
    except ImportError:
        return 0


class VixanaTabPFNClassifier(BaseEstimator, ClassifierMixin):
    """Wrapper around TabPFNClassifier with fallback to VixanaTabularNNClassifier."""

    def __init__(self, random_state: int = 42, device: str = "auto") -> None:
        self.random_state = random_state
        self.device = device
        self.model_ = None

    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        if self.model_ is not None and getattr(self, "fit_backend_", None) == "tabpfn":
            state["X_train_"] = getattr(self, "X_train_", None)
            state["y_train_"] = getattr(self, "y_train_", None)
            state["model_"] = None
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if getattr(self, "fit_backend_", None) == "tabpfn" and state.get("X_train_") is not None and state.get("y_train_") is not None:
            try:
                try:
                    from tabpfn import TabPFNClassifier
                except ImportError:
                    from tabpfn.scripts.transformer_prediction_interface import TabPFNClassifier
                import inspect
                sig = inspect.signature(TabPFNClassifier.__init__)
                kwargs = {}
                dev_auto = "cpu"
                try:
                    from backend.brain.v5.plan_b_config import get_plan_b_config
                    if get_plan_b_config().ml_device != "cpu" and torch and torch.cuda.is_available():
                        dev_auto = "cuda"
                except Exception:
                    if torch and torch.cuda.is_available():
                        dev_auto = "cuda"
                if "device" in sig.parameters:
                    kwargs["device"] = self.device if self.device != "auto" else dev_auto
                elif "device_id" in sig.parameters:
                    kwargs["device_id"] = 0 if self.device == "cuda" or (self.device == "auto" and dev_auto == "cuda") else -1
                if "random_state" in sig.parameters:
                    kwargs["random_state"] = self.random_state
                elif "seed" in sig.parameters:
                    kwargs["seed"] = self.random_state
                self.model_ = TabPFNClassifier(**kwargs)
                self.model_.fit(state["X_train_"], state["y_train_"])
            except Exception as exc:
                logger.error("[TabPFN Serialization] Failed to rebuild TabPFNClassifier: %s", exc)

    def fit(self, X: Any, y: Any, sample_weight: Any = None) -> "VixanaTabPFNClassifier":
        try:
            try:
                from tabpfn import TabPFNClassifier
            except ImportError:
                from tabpfn.scripts.transformer_prediction_interface import TabPFNClassifier

            classes = np.unique(np.asarray(y))
            self.classes_ = classes
            n_classes = len(classes)
            max_classes = get_tabpfn_max_classes()

            if max_classes == 0:
                raise ImportError("tabpfn is not importable")

            try:
                from tabpfn.browser_auth import get_cached_token
                if get_cached_token() is None:
                    raise ValueError("No TabPFN auth token available (set TABPFN_TOKEN or log in via browser)")
            except (ImportError, ValueError):
                raise
            except Exception:
                pass

            if n_classes > max_classes:
                raise ValueError(f"Number of classes {n_classes} exceeds TabPFN max classes {max_classes}")

            import inspect
            sig = inspect.signature(TabPFNClassifier.__init__)
            dev_auto = "cpu"
            try:
                from backend.brain.v5.plan_b_config import get_plan_b_config
                if get_plan_b_config().ml_device != "cpu" and torch and torch.cuda.is_available():
                    dev_auto = "cuda"
            except Exception:
                if torch and torch.cuda.is_available():
                    dev_auto = "cuda"

            kwargs = {}
            if "device" in sig.parameters:
                kwargs["device"] = self.device if self.device != "auto" else dev_auto
            elif "device_id" in sig.parameters:
                kwargs["device_id"] = 0 if self.device == "cuda" or (self.device == "auto" and dev_auto == "cuda") else -1

            if "random_state" in sig.parameters:
                kwargs["random_state"] = self.random_state
            elif "seed" in sig.parameters:
                kwargs["seed"] = self.random_state

            target_device = kwargs.get("device", dev_auto)
            n_samples = X.shape[0] if hasattr(X, "shape") else len(X)
            if target_device == "cpu" and n_samples > 5000:
                raise ValueError(f"Dataset has {n_samples} samples, exceeding TabPFN CPU limit of 5,000 samples.")

            self.model_ = TabPFNClassifier(**kwargs)
            self.model_.fit(X, y)
            self.X_train_ = np.asarray(X)
            self.y_train_ = np.asarray(y)
            self.fit_backend_ = "tabpfn"
            return self
        except (ImportError, ValueError, RuntimeError) as exc:
            logger.warning("[TabPFN] TabPFNClassifier fallback to VixanaTabularNNClassifier: %s", exc)
            self.model_ = VixanaTabularNNClassifier(random_state=self.random_state, device=self.device)
            self.model_.fit(X, y, sample_weight=sample_weight)
            self.classes_ = self.model_.classes_
            self.fit_backend_ = "vixana_nn_fallback"
            return self
        except Exception as exc:
            logger.warning("[TabPFN] TabPFNClassifier encountered unexpected error (%s). Falling back to VixanaTabularNNClassifier.", exc)
            self.model_ = VixanaTabularNNClassifier(random_state=self.random_state, device=self.device)
            self.model_.fit(X, y, sample_weight=sample_weight)
            self.classes_ = self.model_.classes_
            self.fit_backend_ = "vixana_nn_fallback"
            return self

    def predict(self, X: Any) -> np.ndarray:
        if self.model_ is None:
            raise RuntimeError("Model not fitted.")
        return self.model_.predict(X)

    def predict_proba(self, X: Any) -> np.ndarray:
        if self.model_ is None:
            raise RuntimeError("Model not fitted.")
        if hasattr(self.model_, "predict_proba"):
            return self.model_.predict_proba(X)
        raise NotImplementedError("The fitted model backend does not support predict_proba.")


class VixanaTabPFNRegressor(BaseEstimator, RegressorMixin):
    """Wrapper around TabPFNRegressor with fallback to VixanaTabularNNRegressor."""

    def __init__(self, random_state: int = 42, device: str = "auto") -> None:
        self.random_state = random_state
        self.device = device
        self.model_ = None

    def __getstate__(self) -> dict[str, Any]:
        state = self.__dict__.copy()
        if self.model_ is not None and getattr(self, "fit_backend_", None) == "tabpfn":
            state["X_train_"] = getattr(self, "X_train_", None)
            state["y_train_"] = getattr(self, "y_train_", None)
            state["model_"] = None
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if getattr(self, "fit_backend_", None) == "tabpfn" and state.get("X_train_") is not None and state.get("y_train_") is not None:
            try:
                from tabpfn import TabPFNRegressor
                import inspect
                sig = inspect.signature(TabPFNRegressor.__init__)
                kwargs = {}
                dev_auto = "cpu"
                try:
                    from backend.brain.v5.plan_b_config import get_plan_b_config
                    if get_plan_b_config().ml_device != "cpu" and torch and torch.cuda.is_available():
                        dev_auto = "cuda"
                except Exception:
                    if torch and torch.cuda.is_available():
                        dev_auto = "cuda"
                if "device" in sig.parameters:
                    kwargs["device"] = self.device if self.device != "auto" else dev_auto
                elif "device_id" in sig.parameters:
                    kwargs["device_id"] = 0 if self.device == "cuda" or (self.device == "auto" and dev_auto == "cuda") else -1
                if "random_state" in sig.parameters:
                    kwargs["random_state"] = self.random_state
                elif "seed" in sig.parameters:
                    kwargs["seed"] = self.random_state
                self.model_ = TabPFNRegressor(**kwargs)
                self.model_.fit(state["X_train_"], state["y_train_"])
            except Exception as exc:
                logger.error("[TabPFN Serialization] Failed to rebuild TabPFNRegressor: %s", exc)

    def fit(self, X: Any, y: Any, sample_weight: Any = None) -> "VixanaTabPFNRegressor":
        try:
            from tabpfn import TabPFNRegressor
            max_classes = get_tabpfn_max_classes()
            if max_classes == 0:
                raise ImportError("tabpfn is not importable")

            try:
                from tabpfn.browser_auth import get_cached_token
                if get_cached_token() is None:
                    raise ValueError("No TabPFN auth token available (set TABPFN_TOKEN or log in via browser)")
            except (ImportError, ValueError):
                raise
            except Exception:
                pass

            import inspect
            sig = inspect.signature(TabPFNRegressor.__init__)
            dev_auto = "cpu"
            try:
                from backend.brain.v5.plan_b_config import get_plan_b_config
                if get_plan_b_config().ml_device != "cpu" and torch and torch.cuda.is_available():
                    dev_auto = "cuda"
            except Exception:
                if torch and torch.cuda.is_available():
                    dev_auto = "cuda"

            kwargs = {}
            if "device" in sig.parameters:
                kwargs["device"] = self.device if self.device != "auto" else dev_auto
            elif "device_id" in sig.parameters:
                kwargs["device_id"] = 0 if self.device == "cuda" or (self.device == "auto" and dev_auto == "cuda") else -1

            if "random_state" in sig.parameters:
                kwargs["random_state"] = self.random_state
            elif "seed" in sig.parameters:
                kwargs["seed"] = self.random_state

            target_device = kwargs.get("device", dev_auto)
            n_samples = X.shape[0] if hasattr(X, "shape") else len(X)
            if target_device == "cpu" and n_samples > 5000:
                raise ValueError(f"Dataset has {n_samples} samples, exceeding TabPFN CPU limit of 5,000 samples.")

            self.model_ = TabPFNRegressor(**kwargs)
            self.model_.fit(X, y)
            self.X_train_ = np.asarray(X)
            self.y_train_ = np.asarray(y)
            self.fit_backend_ = "tabpfn"
            return self
        except (ImportError, ValueError, RuntimeError) as exc:
            logger.warning("[TabPFN] TabPFNRegressor fallback to VixanaTabularNNRegressor: %s", exc)
            self.model_ = VixanaTabularNNRegressor(random_state=self.random_state, device=self.device)
            self.model_.fit(X, y, sample_weight=sample_weight)
            self.fit_backend_ = "vixana_nn_fallback"
            return self
        except Exception as exc:
            logger.warning("[TabPFN] TabPFNRegressor encountered unexpected error (%s). Falling back to VixanaTabularNNRegressor.", exc)
            self.model_ = VixanaTabularNNRegressor(random_state=self.random_state, device=self.device)
            self.model_.fit(X, y, sample_weight=sample_weight)
            self.fit_backend_ = "vixana_nn_fallback"
            return self

    def predict(self, X: Any) -> np.ndarray:
        if self.model_ is None:
            raise RuntimeError("Model not fitted.")
        return self.model_.predict(X)


def get_deployable_size(estimator: Any) -> int:
    """Calculate the deployable size of an estimator in bytes.

    For PyTorch models, it serializes only the state_dict.
    For GBDTs (XGBoost, LightGBM, CatBoost), it serializes the underlying booster.
    For standard sklearn estimators, it serializes the estimator.
    """
    import pickle
    if estimator is None:
        return 0

    # 1. PyTorch custom wrapper classes
    model = getattr(estimator, "model_", None)
    if model is not None and hasattr(model, "state_dict"):
        try:
            return len(pickle.dumps(model.state_dict()))
        except Exception:
            pass

    # 2. Pipeline wrapper: if it's a pipeline, get the size of its final estimator
    if hasattr(estimator, "named_steps") and "estimator" in estimator.named_steps:
        return get_deployable_size(estimator.named_steps["estimator"])

    # 3. GBDTs
    # XGBoost
    if hasattr(estimator, "get_booster"):
        try:
            booster = estimator.get_booster()
            return len(booster.save_raw())
        except Exception:
            pass
    # LightGBM
    if hasattr(estimator, "booster_"):
        try:
            return len(estimator.booster_.model_to_string().encode("utf-8"))
        except Exception:
            pass
    # CatBoost
    if hasattr(estimator, "save_model") and hasattr(estimator, "is_fitted"):
        if getattr(estimator, "is_fitted", lambda: False)():
            try:
                import tempfile
                import os
                with tempfile.NamedTemporaryFile(delete=False) as f:
                    tmp_name = f.name
                try:
                    estimator.save_model(tmp_name)
                    size = os.path.getsize(tmp_name)
                    return size
                finally:
                    if os.path.exists(tmp_name):
                        os.remove(tmp_name)
            except Exception:
                pass

    # 4. Fallback: pickle the estimator itself
    try:
        return len(pickle.dumps(estimator))
    except Exception:
        return 999999999


def is_target_met_with_confidence(val_score: float, val_std: float, target: float, margin_coef: float = 0.5) -> bool:
    """Check if the validation score meets the target with a confidence margin."""
    if val_score is None:
        return False
    std = val_std if val_std is not None else 0.0
    return (val_score - margin_coef * std) >= target
