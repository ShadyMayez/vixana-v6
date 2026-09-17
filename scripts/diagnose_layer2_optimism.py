"""
Diagnostic: which component's validation score is optimistic?

Three causal hypotheses were proposed for the Layer-2 val-to-holdout collapse and all three were
falsified (family blacklist, noisy argmax selection, non-nested CV). Rather than propose a fourth,
this measures the thing directly.

For every seed, on the SAME production partitions the pipeline uses, it fits Layer-1 base models
and Layer-2 meta-learners, and records for each:

    val_score   -- k-fold CV on the search partition (what selection sees)
    holdout     -- score on the touchless holdout (what generalisation actually is)
    optimism    -- val - holdout

If Layer-2's optimism is systematically larger than the base models', the inflation is specific to
stacking. If both are similar, the val-to-holdout gap is a property of the dataset and partition
size, and Layer-2 is not the culprit -- which would refute the remaining hypothesis too.

This makes no claim about WHY; it localises WHERE, so the next contract can be written against a
measured mechanism instead of a guess.

Run:
    PYTHONPATH=. backend/.venv312/bin/python scripts/diagnose_layer2_optimism.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.brain.v5.split_policy import generate_three_way_split  # noqa: E402

CONTROL_COLS = {"_row_id", "_exclude_from_oof", "_sample_weight"}
N_FOLDS = 5


def base_models(seed: int) -> dict[str, object]:
    return {
        "RandomForest": RandomForestClassifier(n_estimators=300, random_state=seed, n_jobs=-1),
        "HistGBDT": HistGradientBoostingClassifier(random_state=seed),
        "LogisticRegression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
    }


def meta_models(seed: int) -> dict[str, object]:
    # Mirrors the meta-learners the pipeline builds at v5_pipeline.py:1660.
    return {
        "Layer2_LogisticRegression": make_pipeline(
            StandardScaler(), LogisticRegression(C=0.5, max_iter=300, random_state=seed)
        ),
        "Layer2_LightGBM": HistGradientBoostingClassifier(
            max_iter=50, min_samples_leaf=10, l2_regularization=1.0, random_state=seed
        ),
        "Layer2_RandomForest": RandomForestClassifier(n_estimators=30, max_depth=6, random_state=seed),
    }


def encode(frame: pd.DataFrame, cols: list[str], categories: dict[str, list]) -> pd.DataFrame:
    out = frame[cols].copy()
    for col in out.columns:
        if col in categories:
            lookup = {v: i for i, v in enumerate(categories[col])}
            out[col] = out[col].astype(str).map(lookup).fillna(-1).astype(float)
        else:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.fillna(0.0)


def run_seed(df_raw: pd.DataFrame, target_col: str, seed: int) -> list[dict]:
    split = generate_three_way_split(df_raw, target_col=target_col, seed=seed)
    search, holdout = split.search_df, split.holdout_df

    feature_cols = [c for c in df_raw.columns if c not in CONTROL_COLS and c != target_col]
    categories = {
        c: sorted(search[c].astype(str).unique().tolist())
        for c in feature_cols
        if not pd.api.types.is_numeric_dtype(df_raw[c])
    }
    positive = sorted(df_raw[target_col].dropna().unique().tolist())[-1]

    X_tr = encode(search, feature_cols, categories).to_numpy()
    X_ho = encode(holdout, feature_cols, categories).to_numpy()
    y_tr = (search[target_col] == positive).astype(int).to_numpy()
    y_ho = (holdout[target_col] == positive).astype(int).to_numpy()

    folds = np.array([i % N_FOLDS for i in range(len(y_tr))])
    rows: list[dict] = []
    oof_by_model: dict[str, np.ndarray] = {}

    # --- Layer 1 ---
    for name, proto in base_models(seed).items():
        oof = np.zeros(len(y_tr))
        for f in range(N_FOLDS):
            tr, va = folds != f, folds == f
            from sklearn.base import clone

            oof[va] = clone(proto).fit(X_tr[tr], y_tr[tr]).predict_proba(X_tr[va])[:, 1]
        oof_by_model[name] = oof
        val = roc_auc_score(y_tr, oof)
        ho = roc_auc_score(y_ho, proto.fit(X_tr, y_tr).predict_proba(X_ho)[:, 1])
        rows.append({"seed": seed, "layer": "L1", "model": name, "val": val, "holdout": ho, "optimism": val - ho})

    # --- Layer 2, on [X_raw || L1 OOF], exactly as the pipeline assembles it ---
    l1_tr = np.column_stack([oof_by_model[m] for m in oof_by_model])
    meta_tr = np.column_stack([X_tr, l1_tr])
    # Holdout meta-features come from L1 models refit on all of search — the same
    # thing Layer2PipelineWrapper does at inference time.
    l1_ho = np.column_stack(
        [base_models(seed)[m].fit(X_tr, y_tr).predict_proba(X_ho)[:, 1] for m in oof_by_model]
    )
    meta_ho = np.column_stack([X_ho, l1_ho])

    for name, proto in meta_models(seed).items():
        from sklearn.base import clone

        oof = np.zeros(len(y_tr))
        for f in range(N_FOLDS):
            tr, va = folds != f, folds == f
            oof[va] = clone(proto).fit(meta_tr[tr], y_tr[tr]).predict_proba(meta_tr[va])[:, 1]
        val = roc_auc_score(y_tr, oof)
        ho = roc_auc_score(y_ho, proto.fit(meta_tr, y_tr).predict_proba(meta_ho)[:, 1])
        rows.append({"seed": seed, "layer": "L2", "model": name, "val": val, "holdout": ho, "optimism": val - ho})

    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="credit-g")
    ap.add_argument("--target", default="class")
    ap.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44, 45, 46])
    args = ap.parse_args()

    df_raw = pd.read_csv(ROOT / "data" / "openml_benchmark" / f"{args.dataset}.csv")
    df_raw["_row_id"] = [f"real_{i}" for i in range(len(df_raw))]
    df_raw["_exclude_from_oof"] = False

    all_rows: list[dict] = []
    for seed in args.seeds:
        all_rows += run_seed(df_raw, args.target, seed)
        print(f"seed {seed} done")

    frame = pd.DataFrame(all_rows)
    print("\n=== optimism (val - holdout), mean across seeds ===")
    summary = frame.groupby(["layer", "model"])[["val", "holdout", "optimism"]].agg(["mean", "std"])
    print(summary.round(4).to_string())

    print("\n=== the decisive comparison ===")
    l1 = frame[frame.layer == "L1"]["optimism"]
    l2 = frame[frame.layer == "L2"]["optimism"]
    print(f"  L1 optimism: mean={l1.mean():+.4f}  sd={l1.std():.4f}  n={len(l1)}")
    print(f"  L2 optimism: mean={l2.mean():+.4f}  sd={l2.std():.4f}  n={len(l2)}")
    print(f"  difference (L2 - L1): {l2.mean() - l1.mean():+.4f}")
    print(
        "\n  If L2 optimism is materially larger, the inflation is specific to stacking."
        "\n  If they are similar, the gap is a property of the partition and L2 is not the culprit."
    )

    out = ROOT / "runs" / f"diagnose_layer2_optimism_{args.dataset}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(all_rows, indent=2))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
