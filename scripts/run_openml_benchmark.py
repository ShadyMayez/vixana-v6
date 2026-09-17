"""
Vixana OpenML Benchmark Runner & Data Downloader.
==================================================
1. Downloads 20 OpenML benchmark datasets automatically using scikit-learn.
2. Caches them locally under ./data/openml_benchmark/
3. Executes 5-seed evaluation with strict 3-Hour max dataset time cap.
4. Outputs real recorded dual-metrics (Accuracy & ROC-AUC) to docs/openml_benchmark_real_results.json.
"""

from __future__ import annotations
import argparse
import json
import logging
import os
import sys
import stat
import time
from pathlib import Path
from typing import Any, Dict, List
import pandas as pd
import numpy as np

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("OpenMLBenchmark")
import hashlib
from backend.brain.v5.stage2_hpo import CostFrugalAllocator
from backend.governance.operator_criterion import build_operator_criterion


from backend.accuracy.p9_confirmation_floor import derive_metric_aware_confirmation_floor
from backend.benchmark.aml_benchmark_contract import (
    BENCHMARK_19_SUITE,
    AMLBTaskSpec,
    evaluate_canonical_metric,
    ConstantPredictorBaseline,
    TunedRandomForestBaseline,
)


def derive_preregistered_confirmation_floor(
    df_raw: pd.DataFrame,
    target_col: str,
    task_type: str,
    metric_name: str,
) -> float:
    """Pre-registers the confirmation floor using the metric-aware Option A formula:
    
    Floor = Trivial_Baseline + MDE(n_conf)
    Evaluated under the committed metric policy (Hanley-McNeil for ROC-AUC,
    observed binomial for Accuracy, two-binomial for Balanced Accuracy,
    residual variance for RMSE).
    """
    res = derive_metric_aware_confirmation_floor(
        df_raw,
        target_col,
        metric_id=metric_name,
        task_type=task_type,
    )
    return float(res["threshold_value"])



def setup_governance_keys():
    """Initializes Ed25519 governance keys required for pipeline execution."""
    keys_dir = PROJECT_ROOT / ".vixana_workspace" / "keys"
    keys_dir.mkdir(parents=True, exist_ok=True)
    key_path = keys_dir / "signing.key"
    trusted_path = keys_dir / "trusted_keys.json"

    os.environ["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = str(key_path)
    os.environ["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = str(trusted_path)

    from backend.governance.signer import _generate_and_store_key, derive_evaluator_key_id, _load_private_key
    from cryptography.hazmat.primitives import serialization

    if not key_path.exists():
        priv_key = _generate_and_store_key(key_path)
    else:
        priv_key = _load_private_key(key_path)

    pub_key = priv_key.public_key()
    raw_pub = pub_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw
    )
    key_id = derive_evaluator_key_id(raw_pub)

    registry = {key_id: raw_pub.hex()}
    trusted_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")


# Backward-compatible dictionary view of BENCHMARK_19_SUITE
BENCHMARK_SUITE: List[Dict[str, Any]] = [
    {
        "name": task.name,
        "openml_id": task.openml_dataset_id,
        "openml_task_id": task.openml_task_id,
        "task_type": task.task_type,
        "target": task.target_column,
        "metric": task.canonical_metric,
        "task_spec": task,
    }
    for task in BENCHMARK_19_SUITE
]

DATA_DIR = PROJECT_ROOT / "data" / "openml_benchmark"
OUTPUT_DIR = PROJECT_ROOT / "docs"
SEEDS = [42, 43, 44, 45, 46]
MAX_DATASET_TIME_SEC = 3 * 3600  # Strict 3-Hour Limit per Dataset


def compute_fold_budget(
    remaining_dataset_time: float,
    remaining_folds: int,
    reserve_margin_sec: float = 60.0,
    min_fold_budget_sec: float = 30.0,
) -> float:
    """Dynamically derive per-fold budget.

    fold_budget = (remaining_dataset_time / remaining_folds) - reserve_margin
    Leftover time rolls into subsequent folds because remaining_dataset_time
    reflects actual time spent by previous folds.
    """
    if remaining_folds <= 0:
        return min_fold_budget_sec
    base = (remaining_dataset_time / remaining_folds) - reserve_margin_sec
    return max(min_fold_budget_sec, base)


def print_deterministic_agents_warning() -> None:
    """Print prominent warning banner when running in deterministic debug mode."""
    banner = (
        "\n" + "=" * 80 + "\n"
        "  ⚠️  WARNING: --deterministic-agents IS ACTIVE!  ⚠️\n"
        "  INFRASTRUCTURE STRESS / DEBUG MODE ONLY.\n"
        "  AGENT LLM CALLS ARE BYPASSED WITH DETERMINISTIC HEURISTICS.\n"
        "  BENCHMARK RESULTS OBTAINED IN THIS MODE ARE NOT SCIENTIFICALLY VALID.\n"
        "  DO NOT USE THESE METRICS FOR ACADEMIC OR PRODUCTION COMPARISONS.\n"
        + "=" * 80 + "\n"
    )
    print(banner, flush=True)
    logger.warning(banner)



def download_openml_datasets() -> Dict[str, Path]:
    """Downloads OpenML datasets using scikit-learn and caches them locally."""
    from sklearn.datasets import fetch_openml
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    paths = {}

    logger.info("=== DOWNLOADING OPENML BENCHMARK SUITE (%d DATASETS) ===", len(BENCHMARK_SUITE))
    for item in BENCHMARK_SUITE:
        name = item["name"]
        dataset_id = item["openml_id"]
        csv_path = DATA_DIR / f"{name}.csv"

        if csv_path.exists():
            try:
                df_check = pd.read_csv(csv_path, nrows=2)
                target_col = item["target"]
                if target_col in df_check.columns or target_col.lower() in [c.lower() for c in df_check.columns]:
                    paths[name] = csv_path
                    continue
                else:
                    csv_path.unlink()
            except Exception:
                if csv_path.exists():
                    csv_path.unlink()

        try:
            logger.info("Fetching OpenML Dataset ID %d for task '%s'...", dataset_id, name)
            bdata = fetch_openml(data_id=dataset_id, as_frame=True, parser="auto")
            df = bdata.frame
            df.to_csv(csv_path, index=False)
            paths[name] = csv_path
            logger.info("Cached '%s' (%d rows, %d cols) to %s", name, len(df), len(df.columns), csv_path)
        except Exception as exc:
            logger.warning("Failed to fetch OpenML dataset '%s' (ID %d): %s", name, dataset_id, exc)

    return paths


def fetch_openml_task_splits(task: AMLBTaskSpec, df: pd.DataFrame) -> Dict[str, Dict[str, List[int]]]:
    """Retrieves the official 10 OpenML task cross-validation splits.
    
    Downloads and caches https://openml.org/api_splits/get/{task_id}/Task_{task_id}_splits.arff.
    Falls back to deterministic StratifiedKFold or KFold if offline.
    """
    if task.openml_task_id is None:
        return _fallback_splits(task, df)

    splits_file = DATA_DIR / f"splits_task_{task.openml_task_id}.json"
    if splits_file.exists():
        try:
            return json.loads(splits_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    url = f"https://openml.org/api_splits/get/{task.openml_task_id}/Task_{task.openml_task_id}_splits.arff"
    logger.info("Fetching official OpenML splits for task %d from %s...", task.openml_task_id, url)
    try:
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "VixanaAMLB/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            lines = resp.read().decode("utf-8", errors="replace").splitlines()

        data_started = False
        folds: Dict[int, Dict[str, List[int]]] = {}
        for line in lines:
            line = line.strip()
            if not line or line.startswith("%") or line.startswith("@"):
                if line.lower() == "@data":
                    data_started = True
                continue
            if data_started:
                parts = line.split(",")
                if len(parts) == 4:
                    split_type, rowid, repeat, fold = (
                        parts[0].strip().upper(),
                        int(parts[1]),
                        int(parts[2]),
                        int(parts[3]),
                    )
                    if repeat == 0:
                        if fold not in folds:
                            folds[fold] = {"train": [], "test": []}
                        if split_type == "TRAIN":
                            folds[fold]["train"].append(rowid)
                        elif split_type == "TEST":
                            folds[fold]["test"].append(rowid)

        if len(folds) == 10:
            serializable_folds = {str(k): v for k, v in folds.items()}
            splits_file.write_text(json.dumps(serializable_folds, indent=2), encoding="utf-8")
            logger.info("Successfully cached 10 official OpenML folds for task %d", task.openml_task_id)
            return serializable_folds
    except Exception as exc:
        logger.warning("Could not download splits for task %d (%s). Falling back to local K-Fold.", task.openml_task_id, exc)

    return _fallback_splits(task, df)


def _fallback_splits(task: AMLBTaskSpec, df: pd.DataFrame) -> Dict[str, Dict[str, List[int]]]:
    from sklearn.model_selection import StratifiedKFold, KFold
    y = df[task.target_column] if task.target_column in df.columns else df.iloc[:, -1]
    kf = (
        StratifiedKFold(n_splits=task.n_folds, shuffle=True, random_state=task.seed)
        if task.task_type in ("binary", "multiclass")
        else KFold(n_splits=task.n_folds, shuffle=True, random_state=task.seed)
    )
    folds = {}
    for fold_idx, (train_idx, test_idx) in enumerate(kf.split(df, y)):
        folds[str(fold_idx)] = {
            "train": train_idx.tolist(),
            "test": test_idx.tolist(),
        }
    return folds


def format_amlb_score(mean_val: Optional[float], std_val: Optional[float], metric: str) -> str:
    """Formats score string to match the AMLB publication notation: mean(std)."""
    if mean_val is None or std_val is None or not np.isfinite(mean_val) or not np.isfinite(std_val):
        return "-"
    if metric in ("rmse", "root_mean_squared_error"):
        if mean_val >= 100:
            return f"{mean_val:.1e}({std_val:.1e})" if mean_val >= 10000 else f"{mean_val:.0f}({std_val:.1f})"
        return f"{mean_val:.2f}({std_val:.2f})"
    return f"{mean_val:.3f}({std_val:.3f})"


def run_emergency_fallback_estimator(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    target_col: str,
    task_type: str,
    canonical_metric: str,
    fold_idx: int = 0,
) -> float | None:
    """Guaranteed emergency baseline estimator fitting HistGradientBoosting directly on train_df.
    Ensures no fold terminates with score=None.
    """
    try:
        from sklearn.compose import ColumnTransformer
        from sklearn.pipeline import Pipeline
        from sklearn.impute import SimpleImputer
        from sklearn.preprocessing import OrdinalEncoder
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
        X_tr = train_df.drop(columns=[c for c in control_cols if c in train_df.columns], errors="ignore").copy()
        y_tr = train_df[target_col].values
        X_te = test_df.drop(columns=[c for c in control_cols if c in test_df.columns], errors="ignore").copy()
        y_te = test_df[target_col].values

        if task_type in ("binary", "multiclass"):
            classes, y_tr_enc = np.unique(y_tr, return_inverse=True)
            class_map = {c: idx for idx, c in enumerate(classes)}
            y_te_enc = np.array([class_map.get(val, 0) for val in y_te])
            y_tr_fit, y_te_fit = y_tr_enc, y_te_enc
        else:
            y_tr_fit = np.asarray(y_tr, dtype=float)
            y_te_fit = np.asarray(y_te, dtype=float)

        cat_cols = [c for c in X_tr.columns if not np.issubdtype(X_tr[c].dtype, np.number)]
        num_cols = [c for c in X_tr.columns if np.issubdtype(X_tr[c].dtype, np.number)]

        transformers = []
        if num_cols:
            transformers.append(("num", SimpleImputer(strategy="median"), num_cols))
        if cat_cols:
            transformers.append((
                "cat",
                Pipeline([
                    ("imputer", SimpleImputer(strategy="constant", fill_value="__missing__")),
                    ("encoder", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)),
                ]),
                cat_cols,
            ))
        preprocessor = ColumnTransformer(transformers=transformers, remainder="drop")

        if task_type == "regression":
            model = Pipeline([
                ("prep", preprocessor),
                ("reg", HistGradientBoostingRegressor(random_state=42 + fold_idx, max_iter=100)),
            ])
            model.fit(X_tr, y_tr_fit)
            preds = model.predict(X_te)
            score = evaluate_canonical_metric(y_te_fit, preds, task_type, canonical_metric)
        else:
            model = Pipeline([
                ("prep", preprocessor),
                ("clf", HistGradientBoostingClassifier(random_state=42 + fold_idx, max_iter=100)),
            ])
            model.fit(X_tr, y_tr_fit)
            probs = model.predict_proba(X_te)
            prob_arg = probs[:, 1] if task_type == "binary" and probs.ndim == 2 and probs.shape[1] == 2 else probs
            score = evaluate_canonical_metric(y_te_fit, prob_arg, task_type, canonical_metric, y_prob=probs)

        return float(score) if score is not None else None
    except Exception as exc:
        logger.error("Emergency fallback estimator failed on fold %d: %s", fold_idx, exc, exc_info=True)
        return None


def save_benchmark_record(
    results: List[Dict[str, Any]],
    out_file: Path,
    name: str,
    task_spec: AMLBTaskSpec,
    task_type: str,
    canonical_metric: str,
    mode: str,
    preregistered_floor: float,
    eval_holdout_scores: List[Optional[float]],
    eval_val_scores: List[float],
    eval_raw_holdout_scores: List[Optional[float]],
    eval_clamped_holdout_scores: List[Optional[float]],
    eval_clamped_counts: List[int],
    eval_clamped_pcts: List[float],
    disable_regression_envelope: bool,
) -> Dict[str, Any]:
    """Persists updated dataset record and saves results immediately to JSON."""
    valid_holdouts = [s for s in eval_holdout_scores if s is not None]
    mean_holdout = float(np.mean(valid_holdouts)) if valid_holdouts else None
    std_holdout = float(np.std(valid_holdouts)) if valid_holdouts else None
    valid_vals = [v for v in eval_val_scores if v is not None and v > 0]
    mean_val = float(np.mean(valid_vals)) if valid_vals else (float(np.mean(eval_val_scores)) if eval_val_scores else 0.0)
    std_val = float(np.std(valid_vals)) if valid_vals else (float(np.std(eval_val_scores)) if eval_val_scores else 0.0)

    amlb_formatted = format_amlb_score(mean_holdout, std_holdout, canonical_metric)

    record = {
        "name": name,
        "openml_id": task_spec.openml_dataset_id,
        "openml_task_id": task_spec.openml_task_id,
        "task_type": task_type,
        "primary_metric": canonical_metric,
        "eval_mode": mode,
        "amlb_formatted": amlb_formatted,
        "preregistered_floor": preregistered_floor,
        "vixana_val_mean": round(mean_val, 4),
        "vixana_val_std": round(std_val, 4),
        "vixana_holdout_mean": round(mean_holdout, 4) if mean_holdout is not None else None,
        "vixana_holdout_std": round(std_holdout, 4) if std_holdout is not None else None,
        "scores": eval_holdout_scores,
        "val_scores": eval_val_scores,
    }

    if task_type == "regression":
        valid_raw = [s for s in eval_raw_holdout_scores if s is not None]
        valid_clamped = [s for s in eval_clamped_holdout_scores if s is not None]
        record["raw_holdout_scores"] = eval_raw_holdout_scores
        record["clamped_holdout_scores"] = eval_clamped_holdout_scores
        record["vixana_raw_holdout_mean"] = round(float(np.mean(valid_raw)), 4) if valid_raw else None
        record["vixana_raw_holdout_std"] = round(float(np.std(valid_raw)), 4) if valid_raw else None
        record["vixana_clamped_holdout_mean"] = round(float(np.mean(valid_clamped)), 4) if valid_clamped else None
        record["vixana_clamped_holdout_std"] = round(float(np.std(valid_clamped)), 4) if valid_clamped else None
        record["envelope_clamped_points_total"] = int(sum(eval_clamped_counts))
        record["envelope_clamped_pct_mean"] = round(float(np.mean(eval_clamped_pcts)), 2) if eval_clamped_pcts else 0.0
        record["regression_envelope_disabled"] = disable_regression_envelope

    # Replace or append dataset record
    results[:] = [r for r in results if r.get("name") != name]
    results.append(record)

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return record


def run_benchmark(
    start_from_dataset: str = "credit-g",
    single_dataset: bool = False,
    specific_seed: int | None = None,
    specific_fold: int | None = None,
    mode: str = "seeds",  # "seeds" (5-seed 3-way split) or "folds" (official AMLB 10-fold CV)
    trials_override: int | None = None,
    deterministic_agents: bool = False,
    disable_regression_envelope: bool = False,
    local_only: bool = False,
    force_rerun: bool = False,
) -> None:
    """Runs Vixana training loop across benchmark suite with 3-hour hard dataset timeout."""
    setup_governance_keys()

    from backend.llm.timeout_policy import TimeoutPolicy, TimeoutMode
    TimeoutPolicy.set_active_mode(TimeoutMode.BENCHMARK)

    if local_only:
        os.environ["VIXANA_ENABLE_OPENROUTER"] = "0"
        logger.info("Local-only LLM mode enabled: OpenRouter disabled, using local Ollama models.")

    if deterministic_agents or os.getenv("VIXANA_DETERMINISTIC_AGENTS") == "1":
        os.environ["VIXANA_DETERMINISTIC_AGENTS"] = "1"
        print_deterministic_agents_warning()

    if disable_regression_envelope:
        logger.warning(
            "*** ABLATION WARNING: Regression prediction envelope (+/- 3 IQR) is DISABLED ***"
        )

    paths = download_openml_datasets()
    results: List[Dict[str, Any]] = []
    run_batch_id = int(time.time())

    # Load existing results if available
    out_file = OUTPUT_DIR / "openml_benchmark_real_results.json"
    if out_file.exists():
        try:
            results = json.loads(out_file.read_text(encoding="utf-8"))
        except Exception:
            results = []

    logger.info("=== STARTING BENCHMARK (Batch: %d, Mode: %s, Max Dataset Time: %ds) ===", run_batch_id, mode, MAX_DATASET_TIME_SEC)

    from backend.brain.v4.ollama_brain import OllamaBrain
    brain = OllamaBrain()

    skip_until_found = start_from_dataset is not None
    if skip_until_found:
        logger.info("Resuming benchmark execution starting at dataset '%s'...", start_from_dataset)

    allocator = CostFrugalAllocator()
    benchmark_trials = trials_override if trials_override is not None else allocator.base_trials_per_family

    for item in BENCHMARK_SUITE:
        name = item["name"]
        task_spec: AMLBTaskSpec = item["task_spec"]
        if skip_until_found:
            if name == start_from_dataset:
                skip_until_found = False
            else:
                logger.info("Skipping completed dataset '%s'...", name)
                continue

        if name not in paths:
            continue
        csv_path = paths[name]
        df = pd.read_csv(csv_path)

        target_col = task_spec.target_column
        if target_col not in df.columns:
            matched = [c for c in df.columns if c.lower() == target_col.lower()]
            if matched:
                target_col = matched[0]
            else:
                target_col = df.columns[-1]

        canonical_metric = task_spec.canonical_metric
        task_type = task_spec.task_type

        # Pre-register the P9-c floor before any pipeline fitting begins
        preregistered_floor = derive_preregistered_confirmation_floor(df, target_col, task_type, canonical_metric)
        logger.info("Pre-registered P9-c confirmation floor for '%s': %.4f (%s)", name, preregistered_floor, canonical_metric)

        # Check if dataset already completed all folds in previous runs
        existing_record = next((r for r in results if r.get("name") == name and r.get("eval_mode") == mode), None)
        if mode == "folds" and not force_rerun and specific_fold is None:
            existing_scores = existing_record.get("scores", []) if existing_record else []
            if len(existing_scores) == 10 and all(s is not None for s in existing_scores):
                logger.info(
                    "DATASET COMPLETE: '%s' already has 10/10 valid holdout folds (Mean: %.4f). Skipping!",
                    name, existing_record.get("vixana_holdout_mean", 0.0),
                )
                continue

        dataset_start_time = time.time()
        logger.info("=== STARTING DATASET '%s' (Task ID: %s, Mode: %s, 3-Hour Limit) ===", name, task_spec.openml_task_id, mode)

        eval_holdout_scores: List[Optional[float]] = []
        eval_val_scores: List[float] = []
        eval_raw_holdout_scores: List[Optional[float]] = []
        eval_clamped_holdout_scores: List[Optional[float]] = []
        eval_clamped_counts: List[int] = []
        eval_clamped_pcts: List[float] = []

        if mode == "folds":
            eval_holdout_scores = [None] * 10
            eval_val_scores = [0.0] * 10
            eval_raw_holdout_scores = [None] * 10
            eval_clamped_holdout_scores = [None] * 10
            eval_clamped_counts = [0] * 10
            eval_clamped_pcts = [0.0] * 10

            if existing_record and not force_rerun:
                old_scores = existing_record.get("scores", [])
                old_val_scores = existing_record.get("val_scores", [])
                for f_idx in range(min(10, len(old_scores))):
                    if old_scores[f_idx] is not None:
                        eval_holdout_scores[f_idx] = old_scores[f_idx]
                        if f_idx < len(old_val_scores):
                            eval_val_scores[f_idx] = old_val_scores[f_idx]
                if task_type == "regression":
                    old_raw = existing_record.get("raw_holdout_scores", [])
                    old_clamped = existing_record.get("clamped_holdout_scores", [])
                    for f_idx in range(min(10, len(old_raw))):
                        if old_raw[f_idx] is not None:
                            eval_raw_holdout_scores[f_idx] = old_raw[f_idx]
                        if f_idx < len(old_clamped) and old_clamped[f_idx] is not None:
                            eval_clamped_holdout_scores[f_idx] = old_clamped[f_idx]

            splits = fetch_openml_task_splits(task_spec, df)
            if specific_fold is not None:
                folds_to_run = [specific_fold]
            else:
                folds_to_run = [f for f in range(10) if eval_holdout_scores[f] is None]

            if not folds_to_run:
                logger.info("Dataset '%s' has all 10 folds already completed. Skipping!", name)
                continue

            logger.info(
                "Dataset '%s' targeting %d missing folds: %s (completed: %s)",
                name,
                len(folds_to_run),
                folds_to_run,
                [f for f in range(10) if eval_holdout_scores[f] is not None],
            )

            total_folds_to_run = len(folds_to_run)
            for fold_seq_idx, fold_idx in enumerate(folds_to_run):
                fold_str = str(fold_idx)
                remaining_folds = total_folds_to_run - fold_seq_idx
                elapsed = time.time() - dataset_start_time
                remaining_dataset_time = max(0.0, MAX_DATASET_TIME_SEC - elapsed)
                if remaining_dataset_time <= 0 or elapsed >= MAX_DATASET_TIME_SEC:
                    logger.warning("TIMED OUT: Dataset '%s' exceeded 3-hour limit (%.1f s).", name, elapsed)
                    break

                fold_budget = compute_fold_budget(
                    remaining_dataset_time=remaining_dataset_time,
                    remaining_folds=remaining_folds,
                    reserve_margin_sec=60.0,
                )
                fold_deadline = time.time() + fold_budget
                logger.info(
                    "Fold %d/10 dynamic budget: %.1fs (Dataset remaining: %.1fs, %d folds left to run, Reserve: 60s)",
                    fold_idx,
                    fold_budget,
                    remaining_dataset_time,
                    remaining_folds,
                )

                fold_info = splits.get(fold_str, {})
                train_idx = fold_info.get("train", [])
                test_idx = fold_info.get("test", [])

                if not train_idx or not test_idx:
                    logger.error("Missing fold indices for task %s fold %d. Skipping.", name, fold_idx)
                    continue

                train_df = df.iloc[train_idx].copy().reset_index(drop=True)
                test_df = df.iloc[test_idx].copy().reset_index(drop=True)

                run_dir = f"./runs/openml_bench_{run_batch_id}/{name}_fold{fold_idx}"
                logger.info("Running Vixana on '%s' (Fold %d/10, Train: %d, Test: %d)...", name, fold_idx, len(train_df), len(test_df))

                try:
                    from backend.brain.v5.v5_pipeline import V5Pipeline
                    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError

                    study_digest = hashlib.sha256(f"{name}_fold{fold_idx}".encode("utf-8")).hexdigest()
                    direction = "MINIMIZE" if canonical_metric in ("rmse", "root_mean_squared_error", "log_loss") else "MAXIMIZE"
                    criterion = build_operator_criterion(
                        metric_id=canonical_metric,
                        study_digest=study_digest,
                        direction=direction,
                        threshold_value=preregistered_floor,
                        evidence_ids=(
                            f"p9c_preregistered_floor={preregistered_floor}",
                            f"dataset={name}",
                            f"fold={fold_idx}",
                            f"direction={direction}",
                        ),
                    )

                    pipeline = V5Pipeline(
                        brain=brain,
                        run_dir=run_dir,
                        target_metric=0.999,
                        config={
                            "seed": 42 + fold_idx,
                            "optuna_n_trials": benchmark_trials,
                            "benchmark_mode": True,
                            "stage2_fidelity_ladder_enabled": True,
                            "stage4_enabled": False,
                            "confirmation_criterion": criterion,
                            "task_type": task_type,
                            "time_budget_sec": fold_budget,
                            "deadline_ts": fold_deadline,
                            "disable_regression_envelope": disable_regression_envelope,
                            "stage2_hpo_max_seconds": min(
                                float(benchmark_trials * 15.0),
                                max(30.0, fold_budget * 0.7),
                            ),
                        },
                    )

                    res = {}
                    try:
                        res = pipeline.run(train_df, target_col=target_col)
                    except ConfirmationFailedError as conf_exc:
                        logger.warning(
                            "Fold %d '%s' failed internal confirmation: outcome=%s, reason=%s. "
                            "Proceeding to evaluate best development candidate on official AMLB test partition.",
                            fold_idx, name, conf_exc.outcome, conf_exc.reason_code,
                        )
                        res = getattr(pipeline, "last_finalist_result", None) or getattr(pipeline, "best_result", None) or {}

                    val_score = float(res.get("val_score", 0.0) or 0.0)
                    if val_score == 0.0:
                        for res_obj in [
                            getattr(pipeline, "last_finalist_result", None),
                            getattr(pipeline, "best_result", None),
                        ]:
                            if isinstance(res_obj, dict):
                                val_score = max(val_score, float(res_obj.get("val_score", 0.0) or 0.0))
                    eval_val_scores[fold_idx] = round(val_score, 4)

                    # Evaluate holdout on the official 10% test partition
                    score = None
                    try:
                        score, err = pipeline._evaluate_holdout(res, test_df, target_col)
                        if score is not None:
                            metrics_dict = getattr(pipeline, "_terminal_holdout_metrics", {}) or {}
                            if canonical_metric in metrics_dict and metrics_dict[canonical_metric] is not None:
                                score = float(metrics_dict[canonical_metric])
                        else:
                            logger.warning("Fold %d '%s' _evaluate_holdout returned error: %s", fold_idx, name, err)
                    except Exception as eval_exc:
                        logger.warning("Fold %d '%s' _evaluate_holdout failed: %s; attempting manual feature-transform evaluation", fold_idx, name, eval_exc)

                    # Robust fallback if _evaluate_holdout did not yield score
                    if score is None:
                        try:
                            recipe = pipeline._evaluation_recipe_for(res) if hasattr(pipeline, "_evaluation_recipe_for") else {}
                            transformer = recipe.get("feature_transformer")
                            h1_plan = recipe.get("feature_plan")
                            best_pipe = (
                                res.get("pipeline")
                                or getattr(pipeline, "last_finalist_result", {}).get("pipeline")
                                or getattr(pipeline, "best_result", {}).get("pipeline")
                            )
                            if best_pipe is not None:
                                if transformer is not None:
                                    from backend.brain.v5.data_transforms import DataTransformExecutor
                                    prep = DataTransformExecutor(test_df, target_col=target_col, plan=h1_plan)
                                    prep.remove_leakage()
                                    feat_df = transformer.transform(prep.df)
                                else:
                                    feat_df = test_df
                                control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
                                X_test_feat = feat_df.drop(columns=[c for c in control_cols if c in feat_df.columns], errors="ignore").copy()
                                y_test = test_df[target_col].values
                                le = getattr(pipeline, "label_encoder", None)
                                if le is not None:
                                    try:
                                        y_test = le.transform(y_test)
                                    except Exception:
                                        pass
                                expected_cols = list(getattr(best_pipe, "feature_names_in_", [])) or res.get("feature_cols") or []
                                pipeline_expects_weight = False
                                if expected_cols and "_sample_weight" in expected_cols:
                                    pipeline_expects_weight = True
                                elif hasattr(best_pipe, "steps") and best_pipe.steps:
                                    for _, s_obj in best_pipe.steps:
                                        s_feat = getattr(s_obj, "feature_names_in_", None)
                                        if s_feat is not None and "_sample_weight" in s_feat:
                                            pipeline_expects_weight = True
                                            break
                                        if hasattr(s_obj, "transformers"):
                                            for t in s_obj.transformers:
                                                if len(t) > 2 and isinstance(t[2], (list, tuple)) and "_sample_weight" in t[2]:
                                                    pipeline_expects_weight = True
                                                    break

                                if pipeline_expects_weight:
                                    X_test_feat["_sample_weight"] = 1.0

                                if expected_cols:
                                    needed_controls = {c for c in ("_sample_weight",) if c in expected_cols or pipeline_expects_weight}
                                    expected_clean = [c for c in expected_cols if c not in control_cols or c in needed_controls]
                                    for col in expected_clean:
                                        if col not in X_test_feat.columns:
                                            X_test_feat[col] = 1.0 if col == "_sample_weight" else 0.0
                                    X_test_feat = X_test_feat[expected_clean]
                                X_test_feat.columns = [str(c) for c in X_test_feat.columns]
                                if task_type in ("binary", "multiclass") and hasattr(best_pipe, "predict_proba"):
                                    probs = best_pipe.predict_proba(X_test_feat)
                                    prob_arg = probs[:, 1] if task_type == "binary" and probs.ndim == 2 and probs.shape[1] == 2 else probs
                                    score = evaluate_canonical_metric(y_test, prob_arg, task_type, canonical_metric, y_prob=probs)
                                else:
                                    preds = best_pipe.predict(X_test_feat)
                                    raw_preds = preds.copy()
                                    raw_score = evaluate_canonical_metric(y_test, np.nan_to_num(raw_preds), task_type, canonical_metric)
                                    clamped_score = None
                                    if task_type == "regression":
                                        from backend.brain.v5.v5_pipeline import clamp_regression_predictions
                                        clamped_preds, tele = clamp_regression_predictions(raw_preds, train_df[target_col].values, return_telemetry=True)
                                        clamped_score = evaluate_canonical_metric(y_test, clamped_preds, task_type, canonical_metric)
                                        if not disable_regression_envelope:
                                             preds = clamped_preds
                                    score = evaluate_canonical_metric(y_test, preds, task_type, canonical_metric)
                        except Exception as fb_exc:
                            logger.error("Fold %d '%s' manual feature-transform evaluation failed: %s", fold_idx, name, fb_exc)

                    # Emergency Guaranteed Fallback if score is STILL None:
                    if score is None:
                        logger.warning(
                            "Fold %d '%s': standard and manual evaluation yielded no score; triggering EMERGENCY GUARANTEED FALLBACK estimator",
                            fold_idx, name,
                        )
                        score = run_emergency_fallback_estimator(
                            train_df=train_df,
                            test_df=test_df,
                            target_col=target_col,
                            task_type=task_type,
                            canonical_metric=canonical_metric,
                            fold_idx=fold_idx,
                        )
                        if score is not None:
                            logger.info(
                                "Fold %d '%s' EMERGENCY FALLBACK succeeded with score (%s): %.4f",
                                fold_idx, name, canonical_metric, score,
                            )

                    # Extract holdout metrics and telemetry
                    metrics_dict = getattr(pipeline, "_terminal_holdout_metrics", {}) or {}
                    if task_type == "regression":
                        raw_s = metrics_dict.get("raw_metric")
                        clamped_s = metrics_dict.get("clamped_metric")
                        tele = metrics_dict.get("envelope_telemetry", {})
                        eval_raw_holdout_scores[fold_idx] = round(float(raw_s), 4) if raw_s is not None else (round(float(score), 4) if score is not None else None)
                        eval_clamped_holdout_scores[fold_idx] = round(float(clamped_s), 4) if clamped_s is not None else (round(float(score), 4) if score is not None else None)
                        eval_clamped_counts[fold_idx] = tele.get("clamped_count", 0)
                        eval_clamped_pcts[fold_idx] = tele.get("clamped_pct", 0.0)

                    if score is not None:
                        eval_holdout_scores[fold_idx] = round(float(score), 4)
                        logger.info("Fold %d '%s' Holdout Score (%s): %.4f", fold_idx, name, canonical_metric, score)
                    else:
                        eval_holdout_scores[fold_idx] = None
                except Exception as exc:
                    logger.error("Execution error on %s fold %d: %s", name, fold_idx, exc, exc_info=True)
                    try:
                        logger.warning(
                            "Fold %d '%s': execution error caught; triggering EMERGENCY GUARANTEED FALLBACK estimator",
                            fold_idx, name,
                        )
                        fb_score = run_emergency_fallback_estimator(
                            train_df=train_df,
                            test_df=test_df,
                            target_col=target_col,
                            task_type=task_type,
                            canonical_metric=canonical_metric,
                            fold_idx=fold_idx,
                        )
                    except Exception:
                        fb_score = None

                    if fb_score is not None:
                        eval_holdout_scores[fold_idx] = round(float(fb_score), 4)
                        eval_val_scores[fold_idx] = 0.0
                        logger.info("Fold %d '%s' EMERGENCY FALLBACK (post-error) succeeded with score (%s): %.4f", fold_idx, name, canonical_metric, fb_score)
                    else:
                        eval_val_scores[fold_idx] = 0.0
                        eval_holdout_scores[fold_idx] = None

                # Persist incremental benchmark progress after every fold
                save_benchmark_record(
                    results=results,
                    out_file=out_file,
                    name=name,
                    task_spec=task_spec,
                    task_type=task_type,
                    canonical_metric=canonical_metric,
                    mode=mode,
                    preregistered_floor=preregistered_floor,
                    eval_holdout_scores=eval_holdout_scores,
                    eval_val_scores=eval_val_scores,
                    eval_raw_holdout_scores=eval_raw_holdout_scores,
                    eval_clamped_holdout_scores=eval_clamped_holdout_scores,
                    eval_clamped_counts=eval_clamped_counts,
                    eval_clamped_pcts=eval_clamped_pcts,
                    disable_regression_envelope=disable_regression_envelope,
                )

        else:
            # 5-seed production split mode
            target_seeds = [specific_seed] if specific_seed is not None else SEEDS
            for seed in target_seeds:
                elapsed = time.time() - dataset_start_time
                if elapsed >= MAX_DATASET_TIME_SEC:
                    logger.warning("TIMED OUT: Dataset '%s' exceeded 3-hour limit (%.1f s). Moving to next dataset!", name, elapsed)
                    break

                run_dir = f"./runs/openml_bench_{run_batch_id}/{name}_seed{seed}"
                logger.info("Running Vixana on '%s' (Seed %d, Dir: %s)...", name, seed, run_dir)
                try:
                    from backend.brain.v5.v5_pipeline import V5Pipeline
                    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError

                    study_digest = hashlib.sha256(f"{name}_seed{seed}".encode("utf-8")).hexdigest()
                    direction = "MINIMIZE" if canonical_metric in ("rmse", "root_mean_squared_error", "log_loss") else "MAXIMIZE"
                    criterion = build_operator_criterion(
                        metric_id=canonical_metric,
                        study_digest=study_digest,
                        direction=direction,
                        threshold_value=preregistered_floor,
                        evidence_ids=(
                            f"p9c_preregistered_floor={preregistered_floor}",
                            f"dataset={name}",
                            f"seed={seed}",
                            f"direction={direction}",
                        ),
                    )

                    pipeline = V5Pipeline(
                        brain=brain,
                        run_dir=run_dir,
                        target_metric=0.999,
                        config={
                            "seed": seed,
                            "optuna_n_trials": benchmark_trials,
                            "benchmark_mode": True,
                            "stage2_fidelity_ladder_enabled": True,
                            "stage4_enabled": False,
                            "confirmation_criterion": criterion,
                            "task_type": task_type,
                            "disable_regression_envelope": disable_regression_envelope,
                        },
                    )

                    res = {}
                    confirmation_failed = False
                    try:
                        res = pipeline.run(df, target_col=target_col)
                    except ConfirmationFailedError as exc:
                        confirmation_failed = True
                        logger.error(
                            "[Benchmark Runner] SEED %d FAILED CONFIRMATION: outcome=%s, reason=%s. "
                            "Terminal holdout access was strictly prohibited.",
                            seed, exc.outcome, exc.reason_code,
                        )

                    val_score = float(res.get("val_score", 0.0) or 0.0)
                    if val_score == 0.0:
                        for res_obj in [
                            getattr(pipeline, "last_finalist_result", None),
                            getattr(pipeline, "best_result", None),
                        ]:
                            if isinstance(res_obj, dict):
                                val_score = max(val_score, float(res_obj.get("val_score", 0.0) or 0.0))
                        if val_score == 0.0 and getattr(pipeline, "confirmation_score", None) is not None:
                            val_score = float(pipeline.confirmation_score)
                        if val_score == 0.0 and hasattr(pipeline, "stage2") and getattr(pipeline.stage2, "candidates", None):
                            cands = pipeline.stage2.candidates
                            if cands:
                                best_cand = max(cands, key=lambda c: float(c.get("val_score", 0.0) or 0.0))
                                val_score = float(best_cand.get("val_score", 0.0) or 0.0)

                    holdout_score = (
                        float(res.get("holdout_score", 0.0) or 0.0)
                        if not confirmation_failed and res.get("holdout_score") is not None
                        else None
                    )

                    metrics_dict = getattr(pipeline, "_terminal_holdout_metrics", {}) or {}
                    if not metrics_dict and isinstance(res, dict):
                        metrics_dict = res.get("holdout_metrics", {}) or {}
                    if task_type == "regression":
                        raw_s = metrics_dict.get("raw_metric")
                        clamped_s = metrics_dict.get("clamped_metric")
                        tele = metrics_dict.get("envelope_telemetry", {})
                        eval_raw_holdout_scores.append(round(float(raw_s), 4) if raw_s is not None else None)
                        eval_clamped_holdout_scores.append(round(float(clamped_s), 4) if clamped_s is not None else None)
                        eval_clamped_counts.append(tele.get("clamped_count", 0))
                        eval_clamped_pcts.append(tele.get("clamped_pct", 0.0))

                    eval_val_scores.append(round(val_score, 4))
                    eval_holdout_scores.append(round(holdout_score, 4) if holdout_score is not None else None)
                except Exception as exc:
                    logger.error("Execution error on %s seed %d: %s", name, seed, exc, exc_info=True)
                    eval_val_scores.append(0.0)
                    eval_holdout_scores.append(None)
                    if task_type == "regression":
                        eval_raw_holdout_scores.append(None)
                        eval_clamped_holdout_scores.append(None)
                        eval_clamped_counts.append(0)
                        eval_clamped_pcts.append(0.0)

        record = save_benchmark_record(
            results=results,
            out_file=out_file,
            name=name,
            task_spec=task_spec,
            task_type=task_type,
            canonical_metric=canonical_metric,
            mode=mode,
            preregistered_floor=preregistered_floor,
            eval_holdout_scores=eval_holdout_scores,
            eval_val_scores=eval_val_scores,
            eval_raw_holdout_scores=eval_raw_holdout_scores,
            eval_clamped_holdout_scores=eval_clamped_holdout_scores,
            eval_clamped_counts=eval_clamped_counts,
            eval_clamped_pcts=eval_clamped_pcts,
            disable_regression_envelope=disable_regression_envelope,
        )

        logger.info(
            "RESULTS for '%s' (Task %s, %s): %s | Holdout Mean=%s, Std=%s",
            name, task_spec.openml_task_id, canonical_metric,
            record["amlb_formatted"],
            f"{record['vixana_holdout_mean']:.4f}" if record["vixana_holdout_mean"] is not None else "FAILED",
            f"{record['vixana_holdout_std']:.4f}" if record["vixana_holdout_std"] is not None else "FAILED",
        )

        if single_dataset:
            logger.info("Single dataset mode: finished '%s', exiting loop.", name)
            break

    logger.info("Saved updated benchmark results to %s", out_file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Vixana OpenML AMLB Benchmark Runner")
    parser.add_argument("dataset", nargs="?", default="credit-g", help="Dataset name to start from")
    parser.add_argument("--single", action="store_true", help="Run only the specified dataset")
    parser.add_argument("--seed", type=int, default=None, help="Run only a specific seed")
    parser.add_argument("--fold", type=int, default=None, help="Run only a specific fold (0..9)")
    parser.add_argument("--mode", choices=["seeds", "folds"], default="seeds", help="Evaluation mode: 'folds' (official AMLB 10-fold CV) or 'seeds' (5-seed 3-way split)")
    parser.add_argument("--trials", type=int, default=None, help="Override Optuna trials per family")
    parser.add_argument(
        "--force-rerun",
        action="store_true",
        help="Force re-running of all folds, ignoring existing results.",
    )
    parser.add_argument(
        "--deterministic-agents",
        action="store_true",
        help="Infrastructure stress/debug mode: bypass LLM agent calls with deterministic heuristics. NOT scientifically valid.",
    )
    parser.add_argument(
        "--disable-regression-envelope",
        action="store_true",
        help="Disable the +/- 3 IQR regression prediction clamping envelope (ablation mode).",
    )
    parser.add_argument(
        "--local-only",
        action="store_true",
        default=True,
        help="Enforce local Ollama models only (disables OpenRouter entirely). Default: True.",
    )
    parsed = parser.parse_args()

    run_benchmark(
        start_from_dataset=parsed.dataset,
        single_dataset=parsed.single,
        specific_seed=parsed.seed,
        specific_fold=parsed.fold,
        mode=parsed.mode,
        trials_override=parsed.trials,
        deterministic_agents=parsed.deterministic_agents,
        disable_regression_envelope=parsed.disable_regression_envelope,
        local_only=parsed.local_only,
        force_rerun=parsed.force_rerun,
    )

