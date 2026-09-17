import pandas as pd
import numpy as np
from catboost import CatBoostClassifier
from sklearn.model_selection import StratifiedKFold, cross_val_score

train_df = pd.read_csv("./test/nada test/train.csv")
target_col = "Drafted"

# Separate target and filter binary classes if needed
train_df = train_df[train_df[target_col].isin([0, 1])].copy()
X = train_df.drop(columns=[target_col, "Player", "School", "Id"], errors="ignore")
y = train_df[target_col].astype(int)

# Fill missing and encode categorical
num_cols = X.select_dtypes(include="number").columns
cat_cols = X.select_dtypes(exclude="number").columns

for col in num_cols:
    X[col] = X[col].fillna(X[col].median())

for col in cat_cols:
    X[col] = X[col].astype(str).fillna("missing")

cat_indices = [X.columns.get_loc(c) for c in cat_cols]

cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)

scores = []
for train_idx, val_idx in cv.split(X, y):
    X_train, X_val = X.iloc[train_idx], X.iloc[val_idx]
    y_train, y_val = y.iloc[train_idx], y.iloc[val_idx]
    
    cb = CatBoostClassifier(cat_features=cat_indices, random_seed=42, verbose=0, allow_writing_files=False)
    cb.fit(X_train, y_train)
    acc = cb.score(X_val, y_val)
    scores.append(acc)

scores = np.array(scores)
print(f"CatBoost 5-Fold CV Accuracy: {scores.mean():.4f} (± {scores.std():.4f}) [Min: {scores.min():.4f}, Max: {scores.max():.4f}]")
