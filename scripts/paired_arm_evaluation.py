"""
Paired multi-seed arm comparison on identical production partitions.

Why this exists: a single 200-row credit-g holdout gives a bootstrap 95% CI of
roughly +/-0.068 on AUC, while the effects under discussion are ~0.016. That
instrument cannot resolve the question it is being asked, in either direction.

Pairing is the fix. Both arms see the SAME split for a given seed, so
between-split variance -- which dominates the unpaired CI -- cancels in the
difference. The reported MDE is therefore computed on the paired differences,
never on the raw per-arm spread.

Usage:
    PYTHONPATH=. backend/.venv312/bin/python \
        scripts/paired_arm_evaluation.py --dataset credit-g --seeds 42 43 44 45 46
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.brain.v5.split_policy import generate_three_way_split  # noqa: E402

CONTROL_COLS = {"_row_id", "_exclude_from_oof", "_sample_weight"}


def build_arms(seed: int) -> dict[str, object]:
    """Arms are constructed per seed so no state leaks between folds."""
    return {
        "hist_gbdt_default": HistGradientBoostingClassifier(random_state=seed),
        "random_forest_default": RandomForestClassifier(n_estimators=300, random_state=seed, n_jobs=-1),
        "logistic_regression": LogisticRegression(max_iter=2000),
    }


def encode(frame: pd.DataFrame, feature_cols: list[str], categories: dict[str, list]) -> pd.DataFrame:
    out = frame[feature_cols].copy()
    for col in out.columns:
        if col in categories:
            lookup = {value: idx for idx, value in enumerate(categories[col])}
            out[col] = out[col].astype(str).map(lookup).fillna(-1).astype(float)
        else:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.fillna(0.0)


def evaluate_seed(df_raw: pd.DataFrame, target_col: str, seed: int) -> dict[str, float]:
    split = generate_three_way_split(df_raw, target_col=target_col, seed=seed)
    search, holdout = split.search_df, split.holdout_df

    feature_cols = [c for c in df_raw.columns if c not in CONTROL_COLS and c != target_col]
    # Category vocabulary is fitted on the search partition only; the holdout
    # must stay unseen or the comparison inherits the leak it is measuring.
    categories = {
        col: sorted(search[col].astype(str).unique().tolist())
        for col in feature_cols
        if not pd.api.types.is_numeric_dtype(df_raw[col])
    }
    positive = sorted(df_raw[target_col].dropna().unique().tolist())[-1]

    X_tr = encode(search, feature_cols, categories)
    X_ho = encode(holdout, feature_cols, categories)
    y_tr = (search[target_col] == positive).astype(int).to_numpy()
    y_ho = (holdout[target_col] == positive).astype(int).to_numpy()

    scores: dict[str, float] = {}
    for name, model in build_arms(seed).items():
        try:
            model.fit(X_tr, y_tr)
            scores[name] = float(roc_auc_score(y_ho, model.predict_proba(X_ho)[:, 1]))
        except Exception as exc:
            print(f"  arm {name} failed on seed {seed}: {exc}")
            scores[name] = float("nan")
    return scores


def paired_report(per_seed: dict[int, dict[str, float]], arms: list[str]) -> dict[str, dict]:
    """Paired differences against the first arm, with the MDE stated."""
    baseline = arms[0]
    report: dict[str, dict] = {}
    for arm in arms[1:]:
        diffs = np.array(
            [per_seed[s][arm] - per_seed[s][baseline] for s in per_seed if np.isfinite(per_seed[s][arm])]
        )
        n = len(diffs)
        if n < 2:
            continue
        mean = float(diffs.mean())
        sd = float(diffs.std(ddof=1))
        se = sd / np.sqrt(n)
        # 95% MDE at 80% power for a paired design: (1.96 + 0.84) * SE.
        mde = float(2.80 * se)
        report[f"{arm}_vs_{baseline}"] = {
            "mean_paired_diff": mean,
            "sd_of_diffs": sd,
            "n_seeds": n,
            "mde_95_80": mde,
            "resolvable": bool(abs(mean) > mde),
        }
    return report


def load_vixana_scores(dataset: str, seeds: list[int]) -> dict[int, float]:
    """Read Vixana's recorded holdout score per seed from run artifacts.

    Vixana cannot be re-fit inside this harness (a run takes ~40 minutes), so
    its arm is read from artifacts. That is only legitimate because the run
    used the SAME splitter and seed, giving the same partitions -- the
    precondition for pairing. The most recent run per seed wins.
    """
    scores: dict[int, float] = {}
    for seed in seeds:
        best_mtime, best_score = -1.0, None
        for summary in ROOT.glob(f"runs/*/{dataset}_seed{seed}/v5_run_summary.json"):
            try:
                payload = json.loads(summary.read_text())
            except Exception:
                continue
            value = payload.get("holdout_score")
            if value is None:
                continue
            mtime = summary.stat().st_mtime
            if mtime > best_mtime:
                best_mtime, best_score = mtime, float(value)
        if best_score is not None:
            scores[seed] = best_score
    return scores


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", default="credit-g")
    parser.add_argument("--target", default="class")
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44, 45, 46])
    parser.add_argument("--include-vixana", action="store_true",
                        help="Add Vixana as an arm, read from run artifacts for the same seeds.")
    args = parser.parse_args()

    df_raw = pd.read_csv(ROOT / "data" / "openml_benchmark" / f"{args.dataset}.csv")
    df_raw["_row_id"] = [f"real_{i}" for i in range(len(df_raw))]
    df_raw["_exclude_from_oof"] = False

    per_seed: dict[int, dict[str, float]] = {}
    for seed in args.seeds:
        per_seed[seed] = evaluate_seed(df_raw, args.target, seed)
        shown = "  ".join(f"{k}={v:.4f}" for k, v in per_seed[seed].items())
        print(f"seed {seed}: {shown}")

    if args.include_vixana:
        vixana = load_vixana_scores(args.dataset, args.seeds)
        missing = [s for s in args.seeds if s not in vixana]
        if missing:
            print(f"\nWARNING: no Vixana artifact for seed(s) {missing}; "
                  f"pairing will use only the {len(vixana)} seed(s) present.")
        for seed, score in vixana.items():
            per_seed[seed]["vixana_pipeline"] = score
        # Pairing requires every arm on every seed; drop seeds Vixana lacks so
        # the comparison stays paired rather than silently becoming unpaired.
        for seed in list(per_seed):
            if "vixana_pipeline" not in per_seed[seed]:
                del per_seed[seed]

    if not per_seed:
        print("No seeds with a complete set of arms; nothing to compare.")
        return 1

    arms = list(next(iter(per_seed.values())).keys())
    print("\n=== per-arm across seeds (unpaired view) ===")
    for arm in arms:
        vals = np.array([per_seed[s][arm] for s in per_seed])
        print(f"  {arm:24} mean={vals.mean():.4f}  sd={vals.std(ddof=1):.4f}")

    print("\n=== paired comparisons (this is the one that can decide) ===")
    report = paired_report(per_seed, arms)
    for key, stats in report.items():
        verdict = "RESOLVABLE" if stats["resolvable"] else "below MDE - cannot decide"
        print(
            f"  {key:44} diff={stats['mean_paired_diff']:+.4f} "
            f"MDE={stats['mde_95_80']:.4f}  {verdict}"
        )

    out = ROOT / "runs" / f"paired_arms_{args.dataset}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"per_seed": per_seed, "paired": report}, indent=2))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
