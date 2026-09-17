---
name: vixana-neural-network
description: >
  Custom neural network design, HPO, and training knowledge for Vixana. Use this skill
  whenever Vixana needs to build a neural network for complex tabular data, select an
  architecture (MLP, ResidualMLP, TabNet, FT-Transformer, SAINT), define correct HPO
  search spaces with log-scale parameters, implement training loops with early stopping
  and cosine annealing, detect training failure patterns, decide when NNs beat boosting,
  or ensemble NNs with CatBoost/XGBoost. Also use for: GPU vs CPU routing for NNs,
  preprocessing pipelines specific to neural networks (quantile transform, ordinal encoding
  for TabNet/FT-Transformer), Optuna integration with MedianPruner, warm-start trial 0
  with literature defaults, and the `should_try_neural_network()` decision function.
compatibility: "Python >=3.11. Requires: torch>=2.0, optuna, pytorch-tabnet, rtdl, sklearn"
---

# Vixana Neural Network Skill

This skill gives Vixana the ability to build, tune, and validate custom neural networks
for complex tabular data. It wraps the full knowledge base in
`vixana/knowledge_base/neural_network_kb.py`.

---

## When to Use Neural Networks (Decision Gate)

Call `should_try_neural_network(profile, current_best_score)` from the supervisor.
It returns `{try_nn: bool, architectures: list, n_trials: int, timeout_seconds: int}`.

**Hard rules:**
- Never use NNs if n_rows < 500
- Skip if a previous NN run scored >3% below current boosting best
- Skip FT-Transformer and SAINT on CPU if n_rows > 20000 (too slow)

**Use NNs when:**
- Boosting is plateauing around 0.80-0.85 on complex data
- n_rows > 5000 with many categoricals (TabNet/FT-Transformer shine here)
- novelty_score > 6 (unusual data that boosting assumptions may not fit)
- imbalance_ratio > 10 (NNs with pos_weight handle this natively)

---

## Architecture Priority Order

| Architecture | Min Rows | GPU Needed | Best For |
|---|---|---|---|
| MLP_BASELINE | 500 | No | First NN to try always |
| RESIDUAL_MLP | 2000 | No | Nonlinear patterns, 10+ numeric features |
| TABNET | 3000 | Optional | 3+ categorical cols, attention on features |
| FT_TRANSFORMER | 5000 | Recommended | SOTA tabular, complex mixed data |
| SAINT | 5000 | Yes | Many categoricals + numerics |

---

## Critical HPO Rules

**ALL log-scale parameters MUST have log=True in Optuna:**
```python
# WRONG — looks random, wastes trials:
lr = trial.suggest_float("learning_rate", 1e-5, 1e-2)

# CORRECT — explores log-space properly:
lr = trial.suggest_float("learning_rate", 1e-5, 1e-2, log=True)
```

Parameters requiring log=True: `learning_rate`, `weight_decay`, `reg_lambda`,
`reg_alpha`, `l2_leaf_reg`, `random_strength`

Parameters using linear/uniform: `dropout`, `subsample`, `feature_fraction`,
`hidden_factor`, `gamma` (TabNet)

**Always enqueue a warm-start trial 0** using literature defaults from
`KB_SEARCH_SPACE[architecture]["warm_start"]` values. Do not start cold.

---

## Preprocessing for Neural Networks

Neural nets need DIFFERENT preprocessing than tree models:

1. **Numeric scaling:** Use `QuantileTransformer(output_distribution='normal')`
   NOT StandardScaler. NNs are very sensitive to input distribution.

2. **Categorical encoding:**
   - For MLP: OneHotEncoder (low-card) + LeaveOneOutEncoder (high-card)
   - For TabNet/FT-Transformer: OrdinalEncoder only (they handle embeddings internally)

3. **Missing values:** Always add a binary missingness indicator column alongside imputation.

4. **Feature selection:** Apply VarianceThreshold + mutual_info filter to top 200 features
   before feeding to NN. NNs do not have built-in feature selection.

---

## Training Rules (Non-Negotiable)

- **Optimizer:** Always AdamW, never plain Adam
- **LR Schedule:** CosineAnnealingLR with 5-epoch linear warmup
- **Early stopping:** patience=20, restore_best_weights=True, monitor val_loss
- **Gradient clipping:** `clip_grad_norm_(model.parameters(), max_norm=1.0)` always
- **Loss:** BCEWithLogitsLoss for binary (includes sigmoid), CrossEntropyLoss for multiclass
- **Imbalanced binary:** Use `BCEWithLogitsLoss(pos_weight=neg_count/pos_count)`
- **n_epochs:** Set to 200-500, let early stopping decide actual stopping point

---

## Failure Pattern Detection

The training monitor must detect these and act:

| Symptom | Cause | Auto-Action |
|---|---|---|
| loss=NaN at epoch 1 | lr too high or NaN in input | Stop trial, halve lr, retry |
| val_loss flat for 15 epochs | lr too low or wrong loss | Prune Optuna trial |
| train↓ val↑ (overfitting) | dropout too low | Early stopping handles it |
| NN score < boosting - 3% | Data doesn't benefit from NNs | Skip remaining NN archs |
| epoch >60s on CPU | Model too large or wrong device | Switch to MLP-only, check GPU |

---

## Ensemble Policy

Combine NN with boosting **only if** nn_val_score >= boosting_val_score - 0.02.
Use soft voting with learned weights (optimize weight on validation set, not test).
Never use manual stacking without out-of-fold predictions (causes leakage).

---

## Key Files

- `vixana/knowledge_base/neural_network_kb.py` — full knowledge base, search spaces,
  templates, decision function. Import this everywhere.
- `vixana/agents/neural_architect_agent.py` — agent that uses this skill
- `vixana/agents/neural_trainer.py` — training loop implementation

## Import Pattern

```python
from vixana.knowledge_base.neural_network_kb import (
    KB_ARCHITECTURE_RULES,
    KB_SEARCH_SPACE,
    KB_TRAINING_RULES,
    KB_FAILURE_PATTERNS,
    KB_DATA_SIZE_POLICY,
    KB_ENSEMBLE_POLICY,
    KB_PYTORCH_TEMPLATES,
    should_try_neural_network,
    run_nn_hpo,
)
```
