# Vixana Neural Network Knowledge Base
# vixana/knowledge_base/neural_network_kb.py
# This file is imported by the NeuralArchitectAgent at runtime.
# It is NOT a config file — it is executable knowledge.

"""
VIXANA NEURAL NETWORK KNOWLEDGE BASE v1.0
==========================================
Purpose: Give Vixana everything it needs to build, tune, and validate
a custom neural network for complex tabular data — without guessing.

Structure:
  KB_ARCHITECTURE_RULES   — when to use which architecture
  KB_SEARCH_SPACE         — all HPO parameters with correct ranges and log flags
  KB_PREPROCESSING        — what preprocessing neural nets need vs tree models
  KB_TRAINING_RULES       — learning rate schedules, early stopping, batch size
  KB_FAILURE_PATTERNS     — what bad training looks like and how to fix it
  KB_DATA_SIZE_POLICY     — minimum data requirements per architecture
  KB_ENSEMBLE_POLICY      — when and how to ensemble NNs with boosting models
"""

# ─── SECTION 1: ARCHITECTURE SELECTION RULES ────────────────────────────────
# Input: dataset profile from SherlockAgent
# Output: ranked list of architectures to try, with reasons

KB_ARCHITECTURE_RULES = {

    "MLP_BASELINE": {
        "description": "Standard Multi-Layer Perceptron. First NN to try on any tabular data.",
        "trigger_conditions": {
            "n_rows":         (">=", 500),
            "n_numeric_cols": (">=", 3),
            "task_types":     ["binary_classification", "multiclass_classification", "regression"],
        },
        "do_not_use_when": [
            "n_rows < 500",          # too small, will overfit
            "n_cols > 500 and n_rows < 5000",  # high-dim low-data = bad
        ],
        "priority": 1,
        "expected_gain_over_lr": "+5% to +15% on nonlinear data",
        "pytorch_class": "MLPTabular",
    },

    "RESIDUAL_MLP": {
        "description": "MLP with skip connections. Better gradient flow for deep networks.",
        "trigger_conditions": {
            "n_rows":         (">=", 2000),
            "suspected_nonlinear": True,
            "n_numeric_cols": (">=", 10),
        },
        "do_not_use_when": [
            "n_rows < 2000",
            "n_cols < 5",
        ],
        "priority": 2,
        "expected_gain_over_mlp": "+1% to +5%",
        "pytorch_class": "ResidualMLPTabular",
    },

    "TABNET": {
        "description": "Attention-based tabular network. Self-supervised pretraining possible.",
        "trigger_conditions": {
            "n_rows":               (">=", 3000),
            "n_categorical_cols":   (">=", 3),   # TabNet handles categoricals natively
            "high_cardinality_cols": (">=", 1),
            "suspected_interactions": True,
        },
        "do_not_use_when": [
            "n_rows < 3000",         # TabNet needs data to learn attention masks
            "n_cols < 8",            # attention meaningless on very few features
        ],
        "priority": 3,
        "library": "pytorch-tabnet",
        "install": "pip install pytorch-tabnet",
        "pytorch_class": "TabNetClassifier",
    },

    "FT_TRANSFORMER": {
        "description": "Feature Tokenizer + Transformer. SOTA on many tabular benchmarks.",
        "trigger_conditions": {
            "n_rows":         (">=", 5000),
            "n_cols":         (">=", 10),
            "task_types":     ["binary_classification", "multiclass_classification"],
            "novelty_score":  (">=", 5),   # complex/novel data benefits most
        },
        "do_not_use_when": [
            "n_rows < 5000",   # transformers overfit badly on small data
            "gpu_available is False and n_rows > 20000",  # CPU too slow
        ],
        "priority": 4,
        "library": "rtdl",
        "install": "pip install rtdl",
        "pytorch_class": "FTTransformer",
    },

    "SAINT": {
        "description": "Self-Attention and Intersample Attention. Best for mixed-type tabular.",
        "trigger_conditions": {
            "n_rows":             (">=", 5000),
            "n_categorical_cols": (">=", 5),
            "n_numeric_cols":     (">=", 5),
        },
        "priority": 5,
        "library": "saint-tabular",
        "pytorch_class": "SAINT",
    },

    "WIDE_AND_DEEP": {
        "description": "Linear memorization + deep generalization. Good for high-cardinality.",
        "trigger_conditions": {
            "n_rows":               (">=", 2000),
            "high_cardinality_cols": (">=", 3),
            "n_categorical_cols":   (">=", 5),
        },
        "priority": 4,
        "pytorch_class": "WideAndDeep",
    },

    "AUTOENCODER_PRETRAIN": {
        "description": "Pretrain encoder on unlabeled rows, then fine-tune classifier head.",
        "trigger_conditions": {
            "n_rows":              (">=", 10000),
            "missing_pct_total":   (">=", 0.10),   # many missing values benefit from denoising AE
            "imbalance_ratio":     (">=", 5),       # semi-supervised helps with imbalance
        },
        "priority": 6,
        "notes": "Use DAE (Denoising AutoEncoder) variant for best results on noisy tabular data.",
    },
}


# ─── SECTION 2: HPO SEARCH SPACE ────────────────────────────────────────────
# All parameters use Optuna naming conventions.
# Every float parameter spanning orders of magnitude MUST have log=True.
# Ranges are based on tabular deep learning literature (Gorishniy et al. 2021,
# Arik & Pfister 2021, Somepalli et al. 2021).

KB_SEARCH_SPACE = {

    # ── UNIVERSAL PARAMS (apply to all architectures) ──────────────────────
    "universal": {
        "learning_rate": {
            "type": "float", "low": 1e-5, "high": 1e-2, "log": True,
            "notes": "ALWAYS log=True. 1e-3 is a safe default. Below 1e-5 is too slow. Above 0.01 diverges.",
            "warm_start": 1e-3,
        },
        "weight_decay": {
            "type": "float", "low": 1e-6, "high": 1e-2, "log": True,
            "notes": "L2 regularisation. ALWAYS log=True. 1e-5 is a good default.",
            "warm_start": 1e-5,
        },
        "batch_size": {
            "type": "categorical", "choices": [64, 128, 256, 512, 1024],
            "notes": "Larger batch = more stable gradients but worse generalisation. "
                     "For n_rows < 2000 use 64-128. For n_rows > 50000 use 512-1024.",
            "warm_start": 256,
        },
        "dropout": {
            "type": "float", "low": 0.0, "high": 0.5, "log": False,
            "notes": "Uniform. 0.0 is valid (no dropout). Do not exceed 0.5 on tabular data.",
            "warm_start": 0.1,
        },
        "n_epochs": {
            "type": "fixed", "value": 200,
            "notes": "Always use early stopping instead of tuning epochs. "
                     "Set n_epochs high (200-500) and let early stopping decide.",
        },
        "early_stopping_patience": {
            "type": "fixed", "value": 20,
            "notes": "Stop if val loss does not improve for 20 epochs. "
                     "Lower (10) for fast prototyping. Higher (30) for final training.",
        },
        "optimizer": {
            "type": "categorical", "choices": ["AdamW", "Adam"],
            "notes": "AdamW is almost always better than Adam for tabular data due to "
                     "decoupled weight decay. Use Adam only as baseline.",
            "warm_start": "AdamW",
        },
    },

    # ── MLP SPECIFIC ────────────────────────────────────────────────────────
    "MLP_BASELINE": {
        "n_layers": {
            "type": "int", "low": 1, "high": 8,
            "notes": "Start with 2-3. More layers rarely help on small tabular data. "
                     "For n_rows > 50k, try up to 6-8.",
            "warm_start": 3,
        },
        "hidden_dim": {
            "type": "categorical", "choices": [64, 128, 256, 512, 1024],
            "notes": "Width matters more than depth on tabular data. "
                     "For n_cols > 100 start with 256+.",
            "warm_start": 256,
        },
        "activation": {
            "type": "categorical", "choices": ["ReLU", "GELU", "SiLU", "Mish"],
            "notes": "GELU and SiLU generally outperform ReLU on tabular data. "
                     "Mish is worth trying on complex tasks.",
            "warm_start": "GELU",
        },
        "use_batch_norm": {
            "type": "categorical", "choices": [True, False],
            "notes": "BatchNorm before activation usually helps. "
                     "Skip if n_rows < 500 (unstable batch stats).",
            "warm_start": True,
        },
        "use_layer_norm": {
            "type": "categorical", "choices": [True, False],
            "notes": "Alternative to BatchNorm. More stable for small batches. "
                     "Do NOT use both BatchNorm and LayerNorm together.",
            "warm_start": False,
        },
    },

    # ── RESIDUAL MLP SPECIFIC ────────────────────────────────────────────────
    "RESIDUAL_MLP": {
        "n_blocks": {
            "type": "int", "low": 1, "high": 6,
            "notes": "Each block = 2 linear layers + skip connection. "
                     "1-3 blocks usually optimal. Beyond 4 rarely helps.",
            "warm_start": 2,
        },
        "hidden_dim": {
            "type": "categorical", "choices": [128, 256, 512],
            "notes": "Must be same across all blocks for skip connections to work.",
            "warm_start": 256,
        },
        "hidden_factor": {
            "type": "float", "low": 1.0, "high": 4.0, "log": False,
            "notes": "Inner layer of each block = hidden_dim * hidden_factor. "
                     "Controls bottleneck width. 2.0 is standard.",
            "warm_start": 2.0,
        },
        "dropout_first": {
            "type": "float", "low": 0.0, "high": 0.5,
            "notes": "Dropout after first linear in each block.",
            "warm_start": 0.1,
        },
        "dropout_second": {
            "type": "float", "low": 0.0, "high": 0.5,
            "notes": "Dropout after second linear in each block.",
            "warm_start": 0.0,
        },
    },

    # ── TABNET SPECIFIC ──────────────────────────────────────────────────────
    "TABNET": {
        "n_d": {
            "type": "int", "low": 8, "high": 64,
            "notes": "Width of decision steps. Must equal n_a. "
                     "8-32 for small data, 32-64 for large.",
            "warm_start": 32,
        },
        "n_a": {
            "type": "int", "low": 8, "high": 64,
            "notes": "Width of attention embeddings. Set equal to n_d.",
            "warm_start": 32,
        },
        "n_steps": {
            "type": "int", "low": 3, "high": 10,
            "notes": "Number of sequential decision steps. "
                     "3-5 for simple data, 6-10 for complex. More steps = more compute.",
            "warm_start": 5,
        },
        "gamma": {
            "type": "float", "low": 1.0, "high": 2.0,
            "notes": "Feature reusage coefficient. 1.0 = no reuse. 2.0 = full reuse. "
                     "Literature suggests 1.3-1.5 is optimal.",
            "warm_start": 1.5,
        },
        "n_shared": {
            "type": "int", "low": 1, "high": 5,
            "notes": "Shared layers across decision steps. More = faster inference.",
            "warm_start": 2,
        },
        "n_independent": {
            "type": "int", "low": 1, "high": 5,
            "notes": "Independent layers per decision step.",
            "warm_start": 2,
        },
        "momentum": {
            "type": "float", "low": 0.01, "high": 0.4,
            "notes": "BN momentum for TabNet's ghost batch norm. 0.02 is literature default.",
            "warm_start": 0.02,
        },
    },

    # ── FT-TRANSFORMER SPECIFIC ──────────────────────────────────────────────
    "FT_TRANSFORMER": {
        "n_blocks": {
            "type": "int", "low": 1, "high": 6,
            "notes": "Number of transformer blocks. 3 is the literature sweet spot. "
                     "More blocks = overfitting risk on tabular.",
            "warm_start": 3,
        },
        "d_token": {
            "type": "categorical", "choices": [64, 128, 192, 256],
            "notes": "Token embedding dimension. Must be divisible by n_heads. "
                     "192 with 8 heads (24 per head) is literature default.",
            "warm_start": 192,
        },
        "n_heads": {
            "type": "categorical", "choices": [4, 8],
            "notes": "Attention heads. d_token must be divisible by n_heads.",
            "warm_start": 8,
        },
        "attention_dropout": {
            "type": "float", "low": 0.0, "high": 0.5,
            "notes": "Dropout on attention weights. 0.2 is a good default.",
            "warm_start": 0.2,
        },
        "ffn_d_hidden_factor": {
            "type": "float", "low": 1.0, "high": 4.0,
            "notes": "FFN hidden dim = d_token * ffn_d_hidden_factor. "
                     "4/3 to 2.0 is typical for tabular data.",
            "warm_start": 1.333,
        },
        "ffn_dropout": {
            "type": "float", "low": 0.0, "high": 0.5,
            "notes": "Dropout in FFN sublayers.",
            "warm_start": 0.1,
        },
        "residual_dropout": {
            "type": "float", "low": 0.0, "high": 0.2,
            "notes": "Dropout on residual connections. Keep low (0.0-0.1).",
            "warm_start": 0.0,
        },
    },
}


# ─── SECTION 3: PREPROCESSING RULES FOR NEURAL NETWORKS ─────────────────────
# Neural nets need DIFFERENT preprocessing than tree models.
# These rules override the default Vixana preprocessing when NN is the target.

KB_PREPROCESSING = {

    "numeric_scaling": {
        "required": True,
        "method": "quantile_transform",
        "reason": "Neural nets are sensitive to input scale. Quantile transform maps "
                  "to uniform [0,1] or Gaussian, which stabilises gradients better "
                  "than StandardScaler for skewed features.",
        "alternative": "StandardScaler if quantile_transform causes info loss",
        "do_NOT_use": ["RobustScaler", "MinMaxScaler with outliers present"],
        "implementation": "sklearn.preprocessing.QuantileTransformer(output_distribution='normal')",
    },

    "categorical_encoding": {
        "for_MLP": {
            "low_cardinality":  "OneHotEncoder (<=10 unique)",
            "med_cardinality":  "BinaryEncoder (10-50 unique)",
            "high_cardinality": "LeaveOneOutEncoder or EmbeddingEncoder",
            "reason": "MLP has no native categorical handling. Encode before input.",
        },
        "for_TabNet": {
            "method": "OrdinalEncoder for all categoricals",
            "reason": "TabNet has built-in categorical embeddings. Feed raw ordinal indices.",
        },
        "for_FTTransformer": {
            "method": "OrdinalEncoder for all categoricals",
            "reason": "FT-Transformer tokenizes categoricals internally with learned embeddings.",
        },
    },

    "missing_values": {
        "numeric":     "median imputation THEN add missingness indicator column",
        "categorical": "mode imputation THEN add missingness indicator column",
        "reason": "Neural nets cannot handle NaN. Missingness indicator preserves "
                  "the information that a value was missing.",
        "do_NOT_use": "KNNImputer or IterativeImputer before NN — too slow",
    },

    "target_encoding": {
        "binary":      "0/1 integer, use BCEWithLogitsLoss",
        "multiclass":  "integer class indices, use CrossEntropyLoss",
        "regression":  "StandardScaler on target, inverse transform predictions",
    },

    "feature_selection_before_nn": {
        "recommended": True,
        "method": "VarianceThreshold + mutual_info filter to top 200 features",
        "reason": "NNs do not have built-in feature selection like tree models. "
                  "Too many noisy features hurts NN more than boosting models.",
        "threshold": "Remove features with variance < 1e-4",
    },
}


# ─── SECTION 4: TRAINING RULES ───────────────────────────────────────────────

KB_TRAINING_RULES = {

    "learning_rate_schedule": {
        "recommended": "cosine_annealing_with_warmup",
        "warmup_epochs": 5,
        "reason": "Warm-up prevents early instability. Cosine annealing finds better "
                  "minima than step decay for tabular NNs.",
        "implementation": """
from torch.optim.lr_scheduler import CosineAnnealingLR, LinearLR, SequentialLR

warmup = LinearLR(optimizer, start_factor=0.01, end_factor=1.0, total_iters=warmup_steps)
cosine = CosineAnnealingLR(optimizer, T_max=total_steps - warmup_steps, eta_min=1e-6)
scheduler = SequentialLR(optimizer, schedulers=[warmup, cosine], milestones=[warmup_steps])
""",
        "alternative": "ReduceLROnPlateau(patience=10, factor=0.5) for simpler setup",
    },

    "early_stopping": {
        "monitor": "val_loss",
        "patience": 20,
        "restore_best_weights": True,
        "min_delta": 1e-4,
        "reason": "Always restore best weights. Never use final epoch weights.",
        "implementation": """
best_val_loss = float('inf')
patience_counter = 0
best_state = None

for epoch in range(max_epochs):
    train_one_epoch(model, train_loader, optimizer)
    val_loss = evaluate(model, val_loader)
    scheduler.step()

    if val_loss < best_val_loss - min_delta:
        best_val_loss = val_loss
        patience_counter = 0
        best_state = {k: v.clone() for k, v in model.state_dict().items()}
    else:
        patience_counter += 1
        if patience_counter >= patience:
            model.load_state_dict(best_state)
            break
""",
    },

    "loss_functions": {
        "binary_classification":      "BCEWithLogitsLoss (includes sigmoid, numerically stable)",
        "multiclass_classification":  "CrossEntropyLoss",
        "regression":                 "MSELoss or HuberLoss (HuberLoss for outlier robustness)",
        "imbalanced_binary": {
            "method": "BCEWithLogitsLoss(pos_weight=negative_count/positive_count)",
            "reason": "pos_weight automatically handles class imbalance without oversampling.",
        },
    },

    "batch_size_rules": {
        "n_rows_lt_1000":   {"batch_size": 64,  "reason": "Small batch for small data"},
        "n_rows_lt_5000":   {"batch_size": 128, "reason": ""},
        "n_rows_lt_20000":  {"batch_size": 256, "reason": "Standard"},
        "n_rows_lt_100000": {"batch_size": 512, "reason": "Larger batch for stability"},
        "n_rows_ge_100000": {"batch_size": 1024,"reason": "Maximum batch for GPU efficiency"},
        "rule": "Never use batch_size > n_rows / 10 — each batch should see diverse examples",
    },

    "gradient_clipping": {
        "use": True,
        "max_norm": 1.0,
        "reason": "Prevents exploding gradients. Almost always beneficial for tabular NNs.",
        "implementation": "torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)",
    },

    "weight_initialisation": {
        "linear_layers": "kaiming_uniform (He init) — default for ReLU/GELU",
        "embedding_layers": "normal(mean=0, std=0.01)",
        "layer_norm": "weight=1, bias=0",
        "reason": "Poor init = slow convergence or NaN loss in first epoch.",
    },
}


# ─── SECTION 5: FAILURE PATTERN RECOGNITION ──────────────────────────────────
# These are symptoms the training monitor should detect and act on.

KB_FAILURE_PATTERNS = {

    "loss_nan_from_epoch_1": {
        "symptom": "train_loss = NaN after first batch",
        "causes": ["learning_rate too high (>0.01 with AdamW)",
                   "input contains NaN or Inf",
                   "BCEWithLogitsLoss receiving targets not in {0,1}"],
        "fixes": ["Halve learning_rate",
                  "Assert no NaN in input tensors before training",
                  "Clamp targets to [0,1]"],
        "auto_action": "STOP trial, halve lr, retry once",
    },

    "val_loss_not_decreasing": {
        "symptom": "val_loss stuck at same value for first 10 epochs",
        "causes": ["learning_rate too low",
                   "batch_size too large relative to dataset",
                   "all outputs collapsed to one class (vanishing gradient)",
                   "wrong loss function for task"],
        "fixes": ["Multiply learning_rate by 10",
                  "Reduce batch_size by half",
                  "Check model output distribution with model.eval() on first batch"],
        "auto_action": "PRUNE Optuna trial at epoch 15 if val_loss < 0.001 improvement",
    },

    "train_loss_decreasing_val_loss_increasing": {
        "symptom": "Classic overfitting",
        "causes": ["dropout too low", "weight_decay too low",
                   "model too large for dataset", "n_epochs too many"],
        "fixes": ["Increase dropout to 0.3-0.5",
                  "Increase weight_decay by 10x",
                  "Reduce n_layers or hidden_dim",
                  "Early stopping is already handling this — check patience"],
        "auto_action": "Restore best weights (early stopping handles automatically)",
    },

    "training_very_slow_cpu": {
        "symptom": "Each epoch takes >60s on CPU for n_rows < 50000",
        "causes": ["batch_size too small", "too many DataLoader workers",
                   "model too large", "GPU not being used when available"],
        "fixes": ["Increase batch_size to 512",
                  "Set num_workers=0 on Windows, num_workers=4 on Linux",
                  "Check torch.cuda.is_available() and move model+data to GPU"],
        "auto_action": "Skip FT-Transformer and SAINT if GPU not available and n_rows > 20000",
    },

    "catboost_outperforms_nn_significantly": {
        "symptom": "NN val_accuracy < CatBoost val_accuracy - 0.03 after full training",
        "interpretation": "This dataset does not benefit from NNs. "
                          "Boosting models are likely optimal here.",
        "action": "Skip remaining NN architectures. Return to boosting ensemble.",
        "exception": "If n_rows > 100000, try FT-Transformer before giving up.",
    },

    "gradient_exploding": {
        "symptom": "grad_norm > 10.0 during training",
        "fixes": ["Reduce learning_rate by 10x",
                  "Enable gradient clipping: max_norm=1.0",
                  "Use LayerNorm instead of BatchNorm"],
        "auto_action": "Clip gradients, log warning, continue",
    },
}


# ─── SECTION 6: DATA SIZE POLICY ─────────────────────────────────────────────

KB_DATA_SIZE_POLICY = {
    "lt_500_rows": {
        "verdict": "DO NOT use neural networks",
        "reason": "Tabular NNs overfit severely below 500 rows. Use Ridge, SVM, or boosting.",
        "fallback": ["Ridge", "SVC_RBF", "RandomForest"],
    },
    "500_to_2000_rows": {
        "verdict": "Use MLP_BASELINE only, heavily regularised",
        "max_hidden_dim": 128,
        "max_n_layers": 2,
        "min_dropout": 0.3,
        "min_weight_decay": 1e-3,
    },
    "2000_to_10000_rows": {
        "verdict": "MLP_BASELINE and RESIDUAL_MLP are viable",
        "try_tabnet": "Only if n_categorical_cols >= 3",
        "max_hidden_dim": 256,
        "max_n_layers": 4,
    },
    "10000_to_100000_rows": {
        "verdict": "All architectures viable. TabNet and FT-Transformer recommended.",
        "gpu_required_for": ["FT_TRANSFORMER", "SAINT"],
    },
    "gt_100000_rows": {
        "verdict": "FT-Transformer or SAINT. NNs finally have a clear advantage over boosting.",
        "gpu_required": True,
        "note": "At this scale, NNs can match or beat boosting on complex tabular data.",
    },
}


# ─── SECTION 7: ENSEMBLE POLICY ──────────────────────────────────────────────

KB_ENSEMBLE_POLICY = {
    "when_to_ensemble_nn_with_boosting": {
        "condition": "nn_val_score >= boosting_val_score - 0.02",
        "reason": "NNs and boosting make different errors due to different inductive biases. "
                  "Combining them reduces variance even if neither dominates.",
        "method": "soft voting with learned weights (optimize on validation set)",
        "weight_search_space": {
            "nn_weight":      {"type": "float", "low": 0.1, "high": 0.9},
            "boosting_weight": "1.0 - nn_weight",
        },
    },
    "stacking_with_nn": {
        "method": "Use NN predictions as meta-features for a simple LR meta-learner",
        "cv_folds": 5,
        "warning": "Always use out-of-fold predictions to avoid leakage",
    },
    "do_not_ensemble_if": [
        "nn_val_score < boosting_val_score - 0.03",  # NN not competitive
        "n_rows < 1000",                              # too small for reliable OOF
    ],
}


# ─── SECTION 8: PYTORCH IMPLEMENTATION TEMPLATES ─────────────────────────────

KB_PYTORCH_TEMPLATES = {

    "MLP_BASELINE": '''
import torch
import torch.nn as nn

class MLPTabular(nn.Module):
    """
    Standard MLP for tabular data.
    Params: n_layers, hidden_dim, activation, dropout, use_batch_norm
    """
    def __init__(self, input_dim: int, output_dim: int, n_layers: int = 3,
                 hidden_dim: int = 256, activation: str = "GELU",
                 dropout: float = 0.1, use_batch_norm: bool = True):
        super().__init__()
        act_map = {"ReLU": nn.ReLU, "GELU": nn.GELU, "SiLU": nn.SiLU, "Mish": nn.Mish}
        act = act_map[activation]

        layers = [nn.Linear(input_dim, hidden_dim)]
        if use_batch_norm: layers.append(nn.BatchNorm1d(hidden_dim))
        layers.append(act())
        if dropout > 0: layers.append(nn.Dropout(dropout))

        for _ in range(n_layers - 1):
            layers.append(nn.Linear(hidden_dim, hidden_dim))
            if use_batch_norm: layers.append(nn.BatchNorm1d(hidden_dim))
            layers.append(act())
            if dropout > 0: layers.append(nn.Dropout(dropout))

        layers.append(nn.Linear(hidden_dim, output_dim))
        self.net = nn.Sequential(*layers)

        # Weight initialisation
        for m in self.modules():
            if isinstance(m, nn.Linear):
                nn.init.kaiming_uniform_(m.weight, nonlinearity="relu")
                nn.init.zeros_(m.bias)

    def forward(self, x):
        return self.net(x)
''',

    "RESIDUAL_MLP": '''
import torch
import torch.nn as nn

class ResidualBlock(nn.Module):
    def __init__(self, dim: int, hidden_factor: float = 2.0,
                 dropout_first: float = 0.1, dropout_second: float = 0.0):
        super().__init__()
        inner = int(dim * hidden_factor)
        self.block = nn.Sequential(
            nn.LayerNorm(dim),
            nn.Linear(dim, inner),
            nn.GELU(),
            nn.Dropout(dropout_first),
            nn.Linear(inner, dim),
            nn.Dropout(dropout_second),
        )
    def forward(self, x):
        return x + self.block(x)   # skip connection

class ResidualMLPTabular(nn.Module):
    def __init__(self, input_dim: int, output_dim: int, n_blocks: int = 2,
                 hidden_dim: int = 256, hidden_factor: float = 2.0,
                 dropout_first: float = 0.1, dropout_second: float = 0.0,
                 dropout_input: float = 0.0):
        super().__init__()
        self.input_proj = nn.Linear(input_dim, hidden_dim)
        self.input_drop = nn.Dropout(dropout_input)
        self.blocks = nn.Sequential(*[
            ResidualBlock(hidden_dim, hidden_factor, dropout_first, dropout_second)
            for _ in range(n_blocks)
        ])
        self.head = nn.Sequential(nn.LayerNorm(hidden_dim), nn.Linear(hidden_dim, output_dim))

    def forward(self, x):
        x = self.input_drop(self.input_proj(x))
        x = self.blocks(x)
        return self.head(x)
''',
}


# ─── SECTION 9: OPTUNA INTEGRATION TEMPLATE ──────────────────────────────────

KB_OPTUNA_TEMPLATE = '''
import optuna
from backend.knowledge_base.neural_network_kb import (
    KB_SEARCH_SPACE, KB_TRAINING_RULES, KB_FAILURE_PATTERNS
)

def build_nn_objective(X_train, y_train, X_val, y_val,
                        architecture: str, task_type: str,
                        n_rows: int, gpu_available: bool):
    """
    Returns an Optuna objective function for a specific NN architecture.
    All search spaces use correct log flags from KB_SEARCH_SPACE.
    """
    universal = KB_SEARCH_SPACE["universal"]
    arch_space = KB_SEARCH_SPACE.get(architecture, {})

    def objective(trial):
        # ── Sample universal params ──
        lr = trial.suggest_float("learning_rate",
                                  universal["learning_rate"]["low"],
                                  universal["learning_rate"]["high"],
                                  log=universal["learning_rate"]["log"])
        wd = trial.suggest_float("weight_decay",
                                  universal["weight_decay"]["low"],
                                  universal["weight_decay"]["high"],
                                  log=universal["weight_decay"]["log"])
        dropout = trial.suggest_float("dropout",
                                       universal["dropout"]["low"],
                                       universal["dropout"]["high"])
        batch_size = trial.suggest_categorical("batch_size",
                                                universal["batch_size"]["choices"])

        # ── Sample architecture-specific params ──
        arch_params = {}
        for param_name, spec in arch_space.items():
            if spec["type"] == "int":
                arch_params[param_name] = trial.suggest_int(
                    param_name, spec["low"], spec["high"])
            elif spec["type"] == "float":
                arch_params[param_name] = trial.suggest_float(
                    param_name, spec["low"], spec["high"],
                    log=spec.get("log", False))
            elif spec["type"] == "categorical":
                arch_params[param_name] = trial.suggest_categorical(
                    param_name, spec["choices"])
            elif spec["type"] == "fixed":
                arch_params[param_name] = spec["value"]

        # ── Build model ──
        model = build_model(architecture, input_dim=X_train.shape[1],
                            output_dim=get_output_dim(task_type, y_train),
                            dropout=dropout, **arch_params)

        if gpu_available:
            model = model.cuda()

        # ── Optimizer ──
        optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=wd)

        # ── Scheduler ──
        total_steps = KB_TRAINING_RULES["early_stopping"]["patience"] * 3
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer, T_max=total_steps, eta_min=1e-6)

        # ── Training loop with Optuna pruning ──
        best_val = float("inf")
        patience_counter = 0
        patience = KB_TRAINING_RULES["early_stopping"]["patience"]

        for epoch in range(200):
            train_loss = _train_epoch(model, X_train, y_train, batch_size,
                                       optimizer, task_type)
            val_loss, val_score = _eval_epoch(model, X_val, y_val, task_type)
            scheduler.step()

            # Report to Optuna for pruning
            trial.report(val_score, epoch)
            if trial.should_prune():
                raise optuna.exceptions.TrialPruned()

            # Early stopping
            if val_loss < best_val - 1e-4:
                best_val = val_loss
                best_score = val_score
                patience_counter = 0
            else:
                patience_counter += 1
                if patience_counter >= patience:
                    break

        return best_score

    return objective


def run_nn_hpo(architecture, X_train, y_train, X_val, y_val,
               task_type, n_rows, gpu_available,
               n_trials=30, timeout=600):
    """
    Run HPO for a neural architecture with MedianPruner for efficiency.
    """
    pruner = optuna.pruners.MedianPruner(n_startup_trials=5, n_warmup_steps=10)
    sampler = optuna.samplers.TPESampler(seed=42)
    study = optuna.create_study(direction="maximize", pruner=pruner, sampler=sampler)

    # Warm start: trial 0 uses literature defaults
    warm = {
        param: spec["warm_start"]
        for space in [KB_SEARCH_SPACE["universal"], KB_SEARCH_SPACE.get(architecture, {})]
        for param, spec in space.items()
        if "warm_start" in spec and spec.get("type") != "fixed"
    }
    study.enqueue_trial(warm)

    objective = build_nn_objective(X_train, y_train, X_val, y_val,
                                    architecture, task_type, n_rows, gpu_available)
    study.optimize(objective, n_trials=n_trials, timeout=timeout)

    return study.best_params, study.best_value
'''


# ─── SECTION 10: DECISION FUNCTION ───────────────────────────────────────────
# Called by VixanaSupervisor to decide whether to try a NN at all.

def should_try_neural_network(profile: dict, current_best_score: float) -> dict:
    """
    Given a dataset profile from SherlockAgent, decide:
    - Should we try NNs at all?
    - Which architecture first?
    - What is the HPO budget?

    Returns a dict with:
      try_nn: bool
      architectures: list of architecture names in priority order
      n_trials: int
      timeout_seconds: int
      reason: str
    """
    n_rows = profile.get("n_rows", 0)
    n_cols = profile.get("n_cols", 0)
    gpu = profile.get("gpu_available", False)
    novelty = profile.get("novelty_score", 0)
    imbalance = profile.get("imbalance_ratio", 1.0)
    n_cat = len(profile.get("categorical_cols", []))
    n_num = len(profile.get("numeric_cols", []))

    # Hard no: too little data or a strong classical anchor already exists.
    if n_rows < 3000:
        is_stuck = bool(profile.get("plateau_detected") or profile.get("weak_accuracy_detected") or profile.get("preprocessing_pivot_needed"))
        if is_stuck and n_rows >= 500:
            # Stuck/plateaued on a small dataset -> allow neural/transformer search as a recovery path
            pass
        else:
            if current_best_score >= 0.75:
                return {
                    "try_nn": False,
                    "reason": f"n_rows < 3000 and classical anchor {current_best_score:.4f} is already competitive",
                }
            return {
                "try_nn": False,
                "reason": "n_rows < 3000: keep the search in classical tabular families",
            }

    # Hard no: NN already shown to be uncompetitive this run
    if current_best_score > 0.0 and profile.get("nn_tried_before", False):
        nn_prev = profile.get("nn_best_score", 0.0)
        if current_best_score - nn_prev > 0.03:
            return {"try_nn": False,
                    "reason": f"NN previously scored {nn_prev:.4f} vs boosting {current_best_score:.4f}. Not competitive."}

    # Determine architectures
    architectures = ["MLP_BASELINE"]

    if n_rows >= 2000 and n_num >= 10:
        architectures.append("RESIDUAL_MLP")

    if n_rows >= 3000 and n_cat >= 3:
        architectures.append("TABNET")

    if n_rows >= 5000 and gpu and n_cols >= 10:
        architectures.append("FT_TRANSFORMER")

    # Budget based on data size.
    # Keep the NN path bounded even when it is allowed, because it is
    # meant to be a recovery branch rather than the default search track.
    if n_rows < 5000:
        n_trials, timeout = 8, 180
    elif n_rows < 10000:
        n_trials, timeout = 16, 360
    else:
        n_trials, timeout = 24, 540

    return {
        "try_nn": True,
        "architectures": architectures,
        "n_trials": n_trials,
        "timeout_seconds": timeout,
        "reason": f"n_rows={n_rows}, n_cat={n_cat}, gpu={gpu}, novelty={novelty}",
    }
