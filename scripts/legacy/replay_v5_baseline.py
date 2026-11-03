"""Replay the frozen historical V5 ExtraTrees baseline without agents or HPO.

Run from the repository root: ``python -m backend.replay_v5_baseline``.
The command writes a provenance report and returns non-zero when the historical
score cannot be reproduced within the locked tolerance.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
from imblearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score
from sklearn.preprocessing import QuantileTransformer

from backend.agents.target_guard import TargetGuard
from backend.brain.v5.benchmark_manifest import canonical_hash, dependency_snapshot, frame_content_hash
from backend.brain.v5.data_transforms import DataTransformExecutor, GroupStatTransformer
from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter


ROOT = Path(__file__).resolve().parents[2]  # moved from backend/ to scripts/legacy/
CONFIG = ROOT / "backend/brain/v5/baselines/run_7fc73ae3a6ff.json"


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replay() -> dict:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    csv_path = ROOT / config["source_csv"]
    raw = pd.read_csv(csv_path)
    repaired, changed, repair_message = TargetGuard().auto_repair_target(raw, config["target"])
    repaired["_row_id"] = [f"real_{idx}" for idx in range(len(repaired))]
    repaired["_exclude_from_oof"] = False
    folds = json.loads((ROOT / config["fold_assignments"]).read_text(encoding="utf-8"))
    train = repaired[repaired["_row_id"].isin(folds)].copy()
    holdout = repaired[~repaired["_row_id"].isin(folds)].copy()
    plan = dict(config["stage1_recipe"])
    plan.update({
        "numeric_cols": ["Id", "Year", "Age", "Height", "Weight", "Sprint_40yd", "Vertical_Jump", "Bench_Press_Reps", "Broad_Jump", "Agility_3cone", "Shuttle"],
        "categorical_cols": ["School", "Player_Type", "Position_Type", "Position"],
        "physics_signature": {"sports_biomechanics": True},
    })
    # The holdout must be REPLAYED through the train-fitted recipe, never fitted
    # itself.  Fitting a fresh executor on the holdout derived its encodings and
    # frame-level statistics from the holdout's own labels — target leakage into
    # the partition reserved to measure generalisation.
    train = DataTransformExecutor(train, config["target"], plan).fix_target()
    holdout = DataTransformExecutor(holdout, config["target"], plan).fix_target()
    fitted = DataTransformExecutor(train, config["target"], plan)
    fitted.fit(train)
    train = fitted.df
    holdout = fitted.transform(holdout)
    controls = {config["target"], "_row_id", "_exclude_from_oof", "_sample_weight"}
    feature_cols = [col for col in train.columns if col not in controls]
    numeric = [col for col in feature_cols if pd.api.types.is_numeric_dtype(train[col])]
    categorical = [col for col in feature_cols if col not in numeric]
    try:
        from category_encoders import TargetEncoder
    except ImportError as exc:
        raise RuntimeError("Frozen legacy replay requires category_encoders.") from exc
    preprocess = Pipeline([
        ("imputer", ColumnTransformer([
            ("numeric", SimpleImputer(strategy="median"), numeric),
            ("categorical", SimpleImputer(strategy="most_frequent"), categorical),
        ], verbose_feature_names_out=False).set_output(transform="pandas")),
        ("group_stats", GroupStatTransformer(group_col="Position")),
        ("scaler", ColumnTransformer([("numeric", QuantileTransformer(output_distribution="normal", n_quantiles=min(1000, len(train))), numeric)], remainder="passthrough", verbose_feature_names_out=False).set_output(transform="pandas")),
        ("target_encoder", TargetEncoder(cols=categorical)),
        ("model", ExtraTreesClassifier(**config["extra_trees"])),
    ])
    X, y = train[feature_cols], train[config["target"]]
    splitter = PrecomputedFoldSplitter(folds, train["_row_id"], n_splits=len(set(folds.values())))
    oof = pd.Series(index=train.index, dtype=int)
    for train_idx, val_idx in splitter.split(X, y):
        clone = __import__("sklearn.base", fromlist=["clone"]).clone(preprocess)
        clone.fit(X.iloc[train_idx], y.iloc[train_idx])
        oof.iloc[val_idx] = clone.predict(X.iloc[val_idx])
    cv = float(accuracy_score(y, oof))
    preprocess.fit(X, y)
    holdout_score = float(accuracy_score(holdout[config["target"]], preprocess.predict(holdout[feature_cols])))
    dep_hash, freeze = dependency_snapshot()
    provenance = {
        "historical_run_id": config["historical_run_id"], "source_csv": str(csv_path), "raw_sha256": file_hash(csv_path),
        "repaired_hash": frame_content_hash(repaired.drop(columns=["_row_id", "_exclude_from_oof"])), "target_guard_repaired": changed,
        "target_guard_message": repair_message, "rows": len(repaired), "class_counts": repaired[config["target"]].value_counts().sort_index().to_dict(),
        "fold_assignment_hash": canonical_hash(dict(sorted(folds.items()))), "config": config, "cv_accuracy": cv,
        "holdout_accuracy": holdout_score, "requirements_hash": file_hash(ROOT / "backend/requirements.txt"),
        "dependency_lock_hash": dep_hash, "pip_freeze": freeze, "git_commit": subprocess.getoutput("git rev-parse HEAD"),
        "dirty_worktree_hash": canonical_hash(subprocess.getoutput("git diff --binary")),
    }
    provenance["reproduced"] = abs(cv - config["expected_cv_accuracy"]) <= config["score_tolerance"]
    provenance["discrepancy"] = None if provenance["reproduced"] else {
        "expected_cv_accuracy": config["expected_cv_accuracy"], "actual_cv_accuracy": cv, "tolerance": config["score_tolerance"]
    }
    return provenance


if __name__ == "__main__":
    report = replay()
    output = ROOT / "backend/outputs/run_7fc73ae3a6ff/replay_provenance.json"
    output.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("cv_accuracy", "holdout_accuracy", "reproduced", "discrepancy")}, indent=2))
    raise SystemExit(0 if report["reproduced"] else 2)
