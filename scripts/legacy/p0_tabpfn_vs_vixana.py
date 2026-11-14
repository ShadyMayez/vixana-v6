"""
P0 — Is Vixana's pipeline better than a single TabPFN forward pass?

TabPFN-2.5 reportedly beats four-hour-tuned AutoGluon on small/medium tables,
and credit-g (1000 x 20) sits inside its stated envelope. If a forward pass
matches or beats the full agent pipeline here, the feature-synthesis roadmap
needs reframing before any of it is built.

The comparison is only meaningful on IDENTICAL partitions, so this imports the
production splitter and reproduces the pipeline's own row-id and flag setup
rather than constructing a fresh split.

Run with the interpreter that has tabpfn:
    PYTHONPATH=. backend/.venv312/bin/python scripts/p0_tabpfn_vs_vixana.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.brain.v5.split_policy import generate_three_way_split  # noqa: E402

CONTROL_COLS = {"_row_id", "_exclude_from_oof", "_sample_weight"}


def encode(frame: pd.DataFrame, target_col: str, categories: dict[str, list]) -> pd.DataFrame:
    """Ordinal-encode categoricals against a mapping fitted on the search split.

    Fitting the mapping on the search partition only keeps the holdout unseen,
    matching the guarantee the pipeline itself is trying to make.
    """
    out = frame.drop(columns=[c for c in CONTROL_COLS if c in frame.columns], errors="ignore")
    out = out.drop(columns=[target_col], errors="ignore")
    for col in out.columns:
        if col in categories:
            lookup = {value: idx for idx, value in enumerate(categories[col])}
            out[col] = out[col].astype(str).map(lookup).fillna(-1).astype(float)
        else:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.fillna(out.median(numeric_only=True)).fillna(0.0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="credit-g")
    parser.add_argument("--target", default="class")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    csv = ROOT / "data" / "openml_benchmark" / f"{args.dataset}.csv"
    df_raw = pd.read_csv(csv)

    # Reproduce the pipeline's pre-split setup exactly (v5_pipeline.py:510-512).
    df_raw = df_raw.copy()
    df_raw["_row_id"] = [f"real_{i}" for i in range(len(df_raw))]
    df_raw["_exclude_from_oof"] = False

    split = generate_three_way_split(df_raw, target_col=args.target, seed=args.seed)
    search, confirmation, holdout = split.search_df, split.confirmation_df, split.holdout_df

    print(f"dataset={args.dataset} seed={args.seed}")
    print(f"partitions: search={len(search)} confirmation={len(confirmation)} holdout={len(holdout)}")

    # Disjointness is the precondition for the comparison meaning anything.
    ids = {"search": set(search["_row_id"]), "conf": set(confirmation["_row_id"]), "hold": set(holdout["_row_id"])}
    assert not (ids["search"] & ids["hold"]), "search/holdout overlap"
    assert not (ids["conf"] & ids["hold"]), "confirmation/holdout overlap"
    print("partition disjointness: OK")

    y_raw = df_raw[args.target]
    classes = sorted(y_raw.dropna().unique().tolist())
    if len(classes) != 2:
        print(f"SKIP: P0 is written for binary targets, found {len(classes)} classes")
        return 2
    positive = classes[-1]

    feature_cols = [c for c in df_raw.columns if c not in CONTROL_COLS and c != args.target]
    categories = {
        col: sorted(search[col].astype(str).unique().tolist())
        for col in feature_cols
        if not pd.api.types.is_numeric_dtype(df_raw[col])
    }

    X_tr = encode(search, args.target, categories)
    X_ho = encode(holdout, args.target, categories)[X_tr.columns]
    y_tr = (search[args.target] == positive).astype(int).to_numpy()
    y_ho = (holdout[args.target] == positive).astype(int).to_numpy()

    results: dict[str, float] = {}

    # --- Arm 1: TabPFN, single forward pass, no tuning ---
    try:
        from tabpfn import TabPFNClassifier

        clf = TabPFNClassifier()
        clf.fit(X_tr.to_numpy(), y_tr)
        proba = clf.predict_proba(X_ho.to_numpy())[:, 1]
        results["tabpfn_forward_pass"] = float(roc_auc_score(y_ho, proba))
    except Exception as exc:  # pragma: no cover - environment dependent
        print(f"TabPFN arm failed: {exc}")
        results["tabpfn_forward_pass"] = float("nan")

    # --- Arm 2: untuned GBDT, the "did you need any of this" control ---
    try:
        from sklearn.ensemble import HistGradientBoostingClassifier

        gbm = HistGradientBoostingClassifier(random_state=args.seed)
        gbm.fit(X_tr, y_tr)
        results["hist_gbdt_default"] = float(roc_auc_score(y_ho, gbm.predict_proba(X_ho)[:, 1]))
    except Exception as exc:
        print(f"GBDT arm failed: {exc}")
        results["hist_gbdt_default"] = float("nan")

    print("\n=== P0 RESULTS (holdout roc_auc, identical partitions) ===")
    for name, score in results.items():
        print(f"  {name:26} {score:.4f}")
    print("  vixana_recorded_holdout    0.7837   (openml_bench_1788799609, seed 42)")

    out = ROOT / "runs" / "p0_tabpfn_vs_vixana.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "dataset": args.dataset,
                "seed": args.seed,
                "partition_sizes": {"search": len(search), "confirmation": len(confirmation), "holdout": len(holdout)},
                "results": results,
                "vixana_recorded_holdout": 0.7836904761904763,
                "vixana_run": "openml_bench_1788799609/credit-g_seed42",
                "caveat": (
                    "Vixana's figure is read from a prior run's artifact, not recomputed here. "
                    "Both used seed 42 and the same splitter defaults, but the Vixana run predates "
                    "the current working-tree changes."
                ),
            },
            indent=2,
        )
    )
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
