"""
Phase 2 — Trusted Development Baseline (v5.0)
==============================================
Recomputes development-only baseline using:
  • 1 shared fold manifest
  • Standard accuracy metric
  • Default threshold tau=0.50 (NO threshold optimization)
  • ZERO holdout access
  • Fold scores, mean, variance, and confidence intervals
"""
import pandas as pd
import numpy as np
from pathlib import Path
from sklearn.model_selection import StratifiedKFold
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, ExtraTreesClassifier, RandomForestClassifier

csv_path = Path("/home/shady/Vixana/test/nada test/train.csv")
target_col = "Drafted"
df = pd.read_csv(csv_path)

# Filter binary targets
df = df[df[target_col].isin([0, 1])].copy()
X = df.drop(columns=[target_col, "Player", "School", "Id", "ID", "_row_id"], errors="ignore")
y = df[target_col].astype(int)

# Separate numeric and categorical
num_cols = X.select_dtypes(include="number").columns
cat_cols = X.select_dtypes(exclude="number").columns

# Median fill numeric, string fill categoricals
for c in num_cols:
    X[c] = X[c].fillna(X[c].median())
for c in cat_cols:
    X[c] = X[c].astype("category")

cat_indices = [X.columns.get_loc(c) for c in cat_cols]

skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
splits = list(skf.split(X, y))

models = {
    "CatBoost": CatBoostClassifier(cat_features=cat_indices, random_seed=42, verbose=0, allow_writing_files=False),
    "LightGBM": LGBMClassifier(random_state=42, verbose=-1),
    "XGBoost": XGBClassifier(enable_categorical=True, random_state=42, verbosity=0),
    "HistGB": HistGradientBoostingClassifier(categorical_features=cat_indices, random_state=42),
    "ExtraTrees": ExtraTreesClassifier(random_state=42),
    "RandomForest": RandomForestClassifier(random_state=42),
}

print("=" * 60)
print("PHASE 2 — TRUSTED DEVELOPMENT BASELINE (DEFAULT TAU=0.50)")
print("=" * 60)

for name, model in models.items():
    scores = []
    for train_idx, val_idx in splits:
        X_tr, X_va = X.iloc[train_idx].copy(), X.iloc[val_idx].copy()
        y_tr, y_va = y.iloc[train_idx], y.iloc[val_idx]

        if name in ("ExtraTrees", "RandomForest"):
            # One-hot encode categoricals for sklearn trees
            X_tr = pd.get_dummies(X_tr)
            X_va = pd.get_dummies(X_va)
            X_tr, X_va = X_tr.align(X_va, join="left", axis=1, fill_value=0)

        model.fit(X_tr, y_tr)
        preds = model.predict(X_va)
        acc = (preds == y_va).mean()
        scores.append(acc)

    scores = np.array(scores)
    mean_acc = scores.mean()
    std_acc = scores.std()
    ci = 1.96 * std_acc / np.sqrt(len(scores))
    print(f"• {name:12s}: Mean={mean_acc:.4f} (±{std_acc:.4f}) | 95% CI=[{mean_acc-ci:.4f}, {mean_acc+ci:.4f}] | Folds={np.round(scores, 4)}")

print("=" * 60)
