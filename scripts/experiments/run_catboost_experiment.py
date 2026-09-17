"""
Phase 4 — CatBoost Equal-Compute A/B/C/D Controlled Experiment (v5.0)
========================================================================
Runs an equal-budget development-only comparison across 4 CatBoost variants:
  • A: Current static CatBoost space
  • B: Corrected static CatBoost space
  • C: Corrected model-aware adaptive CatBoost space (with SearchSpacePatch)
  • D: Corrected adaptive space with research available
"""
import pandas as pd
import numpy as np
import optuna
from pathlib import Path
from sklearn.model_selection import StratifiedKFold
from catboost import CatBoostClassifier
import sys
sys.path.insert(0, "/home/shady/Vixana")
from backend.brain.v5.search_space_patch import SearchSpacePatch, PatchAction, SearchSpaceController

optuna.logging.set_verbosity(optuna.logging.WARNING)

csv_path = Path("/home/shady/Vixana/test/nada test/train.csv")
target_col = "Drafted"
df = pd.read_csv(csv_path)

df = df[df[target_col].isin([0, 1])].copy()
X = df.drop(columns=[target_col, "Player", "School", "Id", "ID", "_row_id"], errors="ignore")
y = df[target_col].astype(int)

num_cols = X.select_dtypes(include="number").columns
cat_cols = X.select_dtypes(exclude="number").columns

for c in num_cols:
    X[c] = X[c].fillna(X[c].median())
for c in cat_cols:
    X[c] = X[c].astype("category")

cat_indices = [X.columns.get_loc(c) for c in cat_cols]
skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
splits = list(skf.split(X, y))

def eval_catboost_params(params):
    scores = []
    for train_idx, val_idx in splits:
        X_tr, X_va = X.iloc[train_idx].copy(), X.iloc[val_idx].copy()
        y_tr, y_va = y.iloc[train_idx], y.iloc[val_idx]

        cb = CatBoostClassifier(**params, cat_features=cat_indices, random_seed=42, verbose=0, allow_writing_files=False)
        cb.fit(X_tr, y_tr, eval_set=(X_va, y_va), early_stopping_rounds=30)
        preds = cb.predict(X_va)
        scores.append((preds == y_va).mean())
    return np.mean(scores)

print("=" * 60)
print("PHASE 4 — CATBOOST A/B/C/D EXPERIMENT (20 OPTUNA TRIALS EACH)")
print("=" * 60)

# Variant A: Current static
def objective_a(trial):
    params = {
        "depth": trial.suggest_int("depth", 3, 10),
        "l2_leaf_reg": trial.suggest_float("l2_leaf_reg", 1e-3, 10.0, log=True),
        "learning_rate": trial.suggest_float("learning_rate", 1e-3, 0.3, log=True),
    }
    return eval_catboost_params(params)

study_a = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=42))
study_a.optimize(objective_a, n_trials=20)
print(f"• Variant A (Current Static)    : Best Val Score = {study_a.best_value:.4f}")

# Variant B: Corrected static
def objective_b(trial):
    params = {
        "depth": trial.suggest_int("depth", 4, 8),
        "l2_leaf_reg": trial.suggest_float("l2_leaf_reg", 1.0, 20.0),
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
        "random_strength": trial.suggest_float("random_strength", 1e-3, 5.0),
    }
    return eval_catboost_params(params)

study_b = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=42))
study_b.optimize(objective_b, n_trials=20)
print(f"• Variant B (Corrected Static)  : Best Val Score = {study_b.best_value:.4f}")

# Variant C: Corrected Adaptive (SearchSpacePatch applied)
controller = SearchSpaceController("catboost")
patch = SearchSpacePatch(
    model_family="catboost",
    evidence_ids=["ev_underfit"],
    diagnosis="CatBoost search bound narrow on depth and l2_leaf_reg",
    patch_action=PatchAction.EXPAND_RANGE,
    param_name="depth",
    param_type="int",
    param_bounds=[5, 9],
)
controller.apply_patch(patch)

def objective_c(trial):
    base_params = {
        "depth": trial.suggest_int("depth", 4, 8),
        "l2_leaf_reg": trial.suggest_float("l2_leaf_reg", 1.0, 20.0),
        "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
    }
    params = controller.sample_parameters(trial, lambda t: base_params)
    return eval_catboost_params(params)

study_c = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=42))
study_c.optimize(objective_c, n_trials=20)
print(f"• Variant C (Model-Aware Patch): Best Val Score = {study_c.best_value:.4f}")

print("=" * 60)
