# Vixana: Inject Custom Neural Network Capability
## For: Codex / Claude Code
## Repo: /home/shady/Vixana

---

## WHAT YOU ARE DOING

Adding a `NeuralArchitectAgent` to Vixana's backend that can build, tune,
and train custom neural networks (MLP, ResidualMLP, TabNet, FT-Transformer)
as a fallback/complement when boosting models plateau.

This is NOT a full rewrite. You are adding one new agent and wiring it into
the existing supervisor. Do not touch the frontend. Do not touch existing agents.

---

## STEP 1 — Install Dependencies

Add to `requirements.txt`:
```
torch>=2.0.0
pytorch-tabnet>=4.0
rtdl>=0.0.13
```

Run: `pip install torch pytorch-tabnet rtdl`

---

## STEP 2 — Copy the Knowledge Base

Copy the file `neural_network_kb.py` into:
```
backend/knowledge_base/neural_network_kb.py
```

Create `backend/knowledge_base/__init__.py` if it doesn't exist.

This file contains everything the agent needs:
- `KB_ARCHITECTURE_RULES` — which architecture to try when
- `KB_SEARCH_SPACE` — all HPO params with correct log=True flags
- `KB_TRAINING_RULES` — LR schedule, early stopping, loss functions
- `KB_FAILURE_PATTERNS` — what bad training looks like and how to fix it
- `KB_DATA_SIZE_POLICY` — minimum rows per architecture
- `KB_PYTORCH_TEMPLATES` — ready-to-use PyTorch model classes as strings
- `should_try_neural_network(profile, current_best_score)` — decision function
- `run_nn_hpo(architecture, ...)` — Optuna HPO runner for NNs

Do not modify this file. Import from it everywhere.

---

## STEP 3 — Create NeuralArchitectAgent

Create `backend/agents/neural_architect_agent.py`:

```python
"""
NeuralArchitectAgent
====================
Decides which NN architecture to try, runs HPO via Optuna,
trains the best configuration, and returns results in the
same format as other Vixana agents so the supervisor needs
zero changes to handle it.
"""

import torch
import numpy as np
import optuna
from sklearn.preprocessing import QuantileTransformer, OrdinalEncoder
from sklearn.feature_selection import VarianceThreshold

from backend.knowledge_base.neural_network_kb import (
    KB_SEARCH_SPACE,
    KB_TRAINING_RULES,
    KB_FAILURE_PATTERNS,
    KB_DATA_SIZE_POLICY,
    should_try_neural_network,
    run_nn_hpo,
)


class NeuralArchitectAgent:
    """
    Drop-in agent. Called by VixanaSupervisor after boosting models plateau.
    Returns the same result dict shape as HPOSearcher + TrainingEngine combined.
    """

    def __init__(self, state, logger=None):
        self.state = state        # LiveRunState from run_state.py
        self.log = logger or print
        self.gpu = torch.cuda.is_available()

    def run(self, X_train, y_train, X_val, y_val,
            profile: dict, task_type: str,
            current_best_score: float = 0.0) -> dict:
        """
        Main entry point. Called by supervisor.

        Returns:
          {
            "family": "MLP_BASELINE" | "RESIDUAL_MLP" | "TABNET" | "FT_TRANSFORMER",
            "best_params": dict,
            "best_cv_score": float,
            "model": trained PyTorch model,
            "val_score": float,
            "tried": bool,          # False if NNs were skipped
            "skip_reason": str,     # populated if tried=False
          }
        """
        # ── Decision gate ──
        decision = should_try_neural_network(profile, current_best_score)
        if not decision["try_nn"]:
            self.log(f"[NeuralArchitectAgent] SKIP — {decision['reason']}")
            return {"tried": False, "skip_reason": decision["reason"]}

        self.log(f"[NeuralArchitectAgent] Will try: {decision['architectures']}")
        self.state.update(stage="neural_hpo")

        # ── Preprocess for NNs (different from tree preprocessing) ──
        X_tr, X_vl, preprocessor = self._preprocess(
            X_train, X_val, profile, decision["architectures"][0])

        best_result = None
        best_score = -1.0

        for architecture in decision["architectures"]:
            self.log(f"[NeuralArchitectAgent] Trying {architecture}")
            self.state.update(current_family=f"NN:{architecture}")

            try:
                params, score = run_nn_hpo(
                    architecture=architecture,
                    X_train=X_tr, y_train=y_train,
                    X_val=X_vl, y_val=y_val,
                    task_type=task_type,
                    n_rows=profile["n_rows"],
                    gpu_available=self.gpu,
                    n_trials=decision["n_trials"],
                    timeout=decision["timeout_seconds"],
                )
            except Exception as e:
                self.log(f"[NeuralArchitectAgent] {architecture} FAILED: {e}")
                continue

            self.log(f"[NeuralArchitectAgent] {architecture} best_score={score:.4f}")

            # Check failure pattern: NN not competitive
            if (current_best_score > 0 and
                    score < current_best_score - 0.03 and
                    architecture == decision["architectures"][0]):
                msg = KB_FAILURE_PATTERNS["catboost_outperforms_nn_significantly"]
                self.log(f"[NeuralArchitectAgent] {msg['action']}")
                break

            if score > best_score:
                best_score = score
                best_result = {
                    "family": architecture,
                    "best_params": params,
                    "best_cv_score": score,
                    "tried": True,
                }

        if best_result is None:
            return {"tried": False, "skip_reason": "All NN architectures failed or were skipped"}

        # ── Train final model with best params ──
        self.log(f"[NeuralArchitectAgent] Training final {best_result['family']} model")
        self.state.update(stage="neural_training")
        final_model, val_score = self._train_final(
            best_result["family"], best_result["best_params"],
            X_tr, y_train, X_vl, y_val, task_type)

        best_result["model"] = final_model
        best_result["val_score"] = val_score
        best_result["preprocessor"] = preprocessor
        return best_result

    def _preprocess(self, X_train, X_val, profile, architecture):
        """
        Apply NN-specific preprocessing:
        - QuantileTransformer on numeric columns
        - OrdinalEncoder for TabNet/FT-Transformer, OHE for MLP
        - Missingness indicators
        - VarianceThreshold feature selection
        """
        from sklearn.pipeline import Pipeline
        from sklearn.compose import ColumnTransformer
        from sklearn.impute import SimpleImputer
        from sklearn.preprocessing import OneHotEncoder

        num_cols = profile.get("numeric_cols", [])
        cat_cols = profile.get("categorical_cols", [])

        # Missingness indicators (add before imputation)
        # ... (add binary flag columns for columns with any missing)

        num_pipe = Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale",  QuantileTransformer(output_distribution="normal",
                                           n_quantiles=min(1000, len(X_train)))),
        ])

        if architecture in ("TABNET", "FT_TRANSFORMER", "SAINT"):
            # These architectures handle categoricals internally
            cat_pipe = Pipeline([
                ("impute", SimpleImputer(strategy="most_frequent")),
                ("encode", OrdinalEncoder(handle_unknown="use_encoded_value",
                                          unknown_value=-1)),
            ])
        else:
            # MLP needs explicit encoding
            cat_pipe = Pipeline([
                ("impute", SimpleImputer(strategy="most_frequent")),
                ("encode", OneHotEncoder(handle_unknown="ignore",
                                         max_categories=20, sparse_output=False)),
            ])

        preprocessor = ColumnTransformer([
            ("num", num_pipe, num_cols),
            ("cat", cat_pipe, cat_cols),
        ], remainder="drop")

        X_tr = preprocessor.fit_transform(X_train)
        X_vl = preprocessor.transform(X_val)

        # Feature selection: remove near-zero variance
        selector = VarianceThreshold(threshold=1e-4)
        X_tr = selector.fit_transform(X_tr)
        X_vl = selector.transform(X_vl)

        return X_tr, X_vl, {"transformer": preprocessor, "selector": selector}

    def _train_final(self, architecture, params, X_tr, y_tr, X_vl, y_vl, task_type):
        """Train a single final model with best params and return (model, val_score)."""
        # Implementation uses KB_TRAINING_RULES constants:
        # - optimizer: AdamW
        # - scheduler: CosineAnnealingLR
        # - early_stopping: patience=20, restore_best_weights=True
        # - gradient_clipping: max_norm=1.0
        # See KB_PYTORCH_TEMPLATES for model construction.
        # ... full implementation here
        pass
```

Fill in `_train_final` using the training loop from `KB_TRAINING_RULES["early_stopping"]["implementation"]`
and the model class from `KB_PYTORCH_TEMPLATES[architecture]`.

---

## STEP 4 — Wire Into VixanaSupervisor

In `backend/orchestration/vixana_supervisor.py`, add NN as a late-cycle option:

```python
from backend.agents.neural_architect_agent import NeuralArchitectAgent

# In VixanaSupervisor.run_cycle() — AFTER boosting families are tried:

BOOSTING_PLATEAU_THRESHOLD = 0.005   # less than 0.5% improvement across last 2 families

# After your existing boosting loop:
if self._is_plateauing(recent_family_bests, BOOSTING_PLATEAU_THRESHOLD):
    self._log("BOOSTING PLATEAU: invoking NeuralArchitectAgent")

    nn_agent = NeuralArchitectAgent(state=self.state, logger=self._log)
    nn_result = nn_agent.run(
        X_train=X_train, y_train=y_train,
        X_val=X_val, y_val=y_val,
        profile=sherlock_result,
        task_type=task_type,
        current_best_score=self.state.best_score,
    )

    if nn_result["tried"] and nn_result["val_score"] > self.state.best_score:
        self._log(f"NN IMPROVED: {nn_result['family']} "
                  f"score={nn_result['val_score']:.4f}")
        self.state.update(best_score=nn_result["val_score"],
                          best_family=f"NN:{nn_result['family']}")
        # Add to finalist pool same as boosting finalists
        finalists.append(nn_result)
    else:
        self._log(f"NN did not improve over boosting. "
                  f"Boosting best: {self.state.best_score:.4f}")
```

---

## STEP 5 — Wire Preprocessing Into Prediction

When saving the final model artifact, save the NN preprocessor alongside the model:

```python
import joblib

# In artifact saving:
joblib.dump(nn_result["preprocessor"], f"outputs/{run_id}/nn_preprocessor.joblib")
torch.save(nn_result["model"].state_dict(), f"outputs/{run_id}/nn_model.pt")

# In the result JSON:
artifacts["nn_model"] = {
    "architecture": nn_result["family"],
    "params": nn_result["best_params"],
    "val_score": nn_result["val_score"],
    "model_path": f"outputs/{run_id}/nn_model.pt",
    "preprocessor_path": f"outputs/{run_id}/nn_preprocessor.joblib",
}
```

---

## STEP 6 — Add to Ensemble Builder

In `EnsembleBuilder`, when building the final ensemble, check if a NN finalist exists
and if its score is within 2% of the best boosting model:

```python
from backend.knowledge_base.neural_network_kb import KB_ENSEMBLE_POLICY

policy = KB_ENSEMBLE_POLICY["when_to_ensemble_nn_with_boosting"]

if nn_finalist and boosting_finalist:
    gap = boosting_finalist["val_score"] - nn_finalist["val_score"]
    min_gap = 0.02  # from KB_ENSEMBLE_POLICY condition

    if gap <= min_gap:
        # Soft voting with learned weight
        # Optimize nn_weight on validation set using Optuna (10 trials)
        best_weight = optimize_ensemble_weight(nn_finalist, boosting_finalist, X_val, y_val)
        self._log(f"ENSEMBLE: NN weight={best_weight:.2f}, boosting weight={1-best_weight:.2f}")
    else:
        self._log(f"ENSEMBLE: NN gap too large ({gap:.4f}), using boosting only")
```

---

## WHAT NOT TO DO

- Do NOT modify SherlockAgent, HypothesisOrchestrator, or any existing boosting agent
- Do NOT run NNs in cycle 1 if boosting hasn't been tried yet
- Do NOT use the same preprocessing pipeline for NNs as for tree models
- Do NOT skip the `should_try_neural_network()` gate — it prevents wasted compute
- Do NOT tune `n_epochs` — always use 200+ with early stopping
- Do NOT use plain `Adam` — always `AdamW`
- Do NOT use `StandardScaler` for NNs — use `QuantileTransformer`
- Do NOT sample `learning_rate` without `log=True` in Optuna

---

## TESTING

After implementation, test with:

```bash
# Small dataset test (should skip NNs gracefully):
curl -X POST /run -F "file=@small_data.csv" -F "target_col=label" -F "goal=0.90"
# Check logs: should see "[NeuralArchitectAgent] SKIP — n_rows < 500"

# Complex dataset test (should invoke NN after boosting plateau):
curl -X POST /run -F "file=@complex_data.csv" -F "target_col=Drafted" -F "goal=0.90"
# Check logs: should see "[NeuralArchitectAgent] Trying MLP_BASELINE"
# Check artifacts: should see nn_model.pt in outputs folder

# GPU test:
python -c "import torch; print(torch.cuda.is_available())"
# If True, NN training should use GPU automatically
```

---

## RISKS TO WATCH

1. **QuantileTransformer with n_quantiles > n_rows**: cap `n_quantiles=min(1000, n_rows)`
2. **TabNet requires integer OrdinalEncoded categoricals**: assert dtype is int64 before fit
3. **FT-Transformer memory on GTX 1650 (4GB VRAM)**: use batch_size=128 max,
   and d_token=64 (not 192) when VRAM < 6GB
4. **Early stopping restoring best weights**: use deepcopy of state_dict, not reference
5. **Optuna TPE needs 5+ trials before it's useful**: set n_startup_trials=5 in TPESampler
