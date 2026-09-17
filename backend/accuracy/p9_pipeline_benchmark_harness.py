"""P9: paired deterministic-baseline versus V5 pipeline benchmark.

This is an UNGATED harness.  It deliberately declines V5's terminal audit and
checks the associated one-shot ledger after every agent fold.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import functools
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd
from sklearn.datasets import fetch_openml
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import StratifiedKFold


STUDY_ID = "P9"
OPENML_DATA_ID = 1461
TARGET_COLUMN = "Class"
EXCLUDED_COLUMN = "V12"
DEFAULT_K_FOLDS = 5
DEFAULT_SEED = 20260825


@dataclass(frozen=True)
class DatasetSpec:
    """The registered, independently measured subject for one P9 run."""

    name: str
    openml_data_id: int
    target_column: str
    excluded_column: str | None = None
    k: int = DEFAULT_K_FOLDS
    seed: int = DEFAULT_SEED


DEFAULT_DATASET_SPEC = DatasetSpec(
    name="bank-marketing", openml_data_id=OPENML_DATA_ID,
    target_column=TARGET_COLUMN, excluded_column=EXCLUDED_COLUMN,
)

# Target names below are the standard OpenML names documented for these data
# sets.  They were not live-fetched in this sandbox; fetch_openml validation in
# load_p9_frame makes an incorrect registration fail loudly rather than guess.
COHORT_DATASET_SPECS: tuple[DatasetSpec, ...] = (
    DEFAULT_DATASET_SPEC,
    DatasetSpec("phishing-websites", 4534, "Result"),
    DatasetSpec("wilt", 40983, "class"),
    DatasetSpec("kr-vs-kp", 3, "class"),
    DatasetSpec("kc1", 1067, "defects"),
    # Live fetch verification identifies OpenML 40982's target column as "target".
    DatasetSpec("steel-plates-fault", 40982, "target"),
    DatasetSpec("car", 40975, "class"),
    DatasetSpec("cmc", 23, "Contraceptive_method_used"),
    DatasetSpec("credit-g", 31, "class"),
    DatasetSpec("blood-transfusion", 1464, "Class"),
)


class P9HarnessError(RuntimeError):
    """The pre-registered P9 measurement cannot safely continue."""


def _atomic_json_write(destination: Path, payload: dict[str, Any]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(destination)


def _ledger_snapshot(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "mtime_ns": None, "sha256": None}
    return {
        "exists": True,
        "mtime_ns": path.stat().st_mtime_ns,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def load_p9_frame(dataset_spec: DatasetSpec = DEFAULT_DATASET_SPEC) -> pd.DataFrame:
    """Load the registered OpenML frame without doing any scoring."""
    fetched = fetch_openml(data_id=dataset_spec.openml_data_id, as_frame=True, parser="auto")
    frame = fetched.frame
    required_columns = [dataset_spec.target_column]
    if dataset_spec.excluded_column is not None:
        required_columns.append(dataset_spec.excluded_column)
    if not isinstance(frame, pd.DataFrame) or any(column not in frame for column in required_columns):
        raise P9HarnessError(f"{dataset_spec.name} did not provide its registered target/exclusion columns")
    return frame.copy()


def drop_exact_duplicates(frame: pd.DataFrame) -> tuple[pd.DataFrame, int, float]:
    """Keep the first exact feature+target row to satisfy split content isolation."""
    original_count = len(frame)
    deduplicated = frame.drop_duplicates(keep="first").copy()
    dropped = original_count - len(deduplicated)
    return deduplicated, dropped, (dropped / original_count if original_count else 0.0)


def encode_target(frame: pd.DataFrame, target_column: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """Deterministically integer-encode the target column.

    V5Pipeline's problem-framing audit (backend/brain/v5/problem_framing.py) does
    `(y > 1).any()`, which assumes an already-numeric target -- the contract every
    production caller (backend/run_v5_production.py) implicitly satisfies. OpenML's
    `fetch_openml(as_frame=True)` returns the target as an unordered pandas
    Categorical of string labels, which raises TypeError on that comparison. Sorting
    the category strings before mapping keeps the encoding reproducible and
    independent of the order OpenML happens to return categories in.
    """
    frame = frame.copy()
    labels_as_str = frame[target_column].astype(str)
    categories = sorted(labels_as_str.unique())
    mapping = {category: index for index, category in enumerate(categories)}
    frame[target_column] = labels_as_str.map(mapping).astype("int64")
    return frame, mapping


def prepare_features(
    frame: pd.DataFrame, dataset_spec: DatasetSpec = DEFAULT_DATASET_SPEC,
) -> tuple[pd.DataFrame, pd.Series]:
    """Prepare a registered subject after its exclusion and duplicate hygiene."""
    target = dataset_spec.target_column
    excluded = dataset_spec.excluded_column
    if target not in frame or (excluded is not None and excluded not in frame):
        raise P9HarnessError(f"{dataset_spec.name} requires its registered target/exclusion columns")
    columns_to_drop = [target] + ([excluded] if excluded is not None else [])
    features = frame.drop(columns=columns_to_drop).copy()
    if target in features or (excluded is not None and excluded in features):
        raise P9HarnessError(f"{dataset_spec.name} feature preparation failed its exclusion invariant")
    for column in features.columns:
        if not pd.api.types.is_numeric_dtype(features[column]):
            # A single conversion before splitting retains a common category mapping
            # for each train/score pair, as required by HGB's native categorical path.
            features[column] = features[column].astype("category")
    return features, frame[target].copy()


def make_folds(labels: pd.Series, *, k: int, seed: int) -> list[tuple[np.ndarray, np.ndarray]]:
    if k < 2:
        raise P9HarnessError("k must be at least two")
    counts = labels.value_counts(dropna=False)
    if len(counts) != 2 or int(counts.min()) < k:
        raise P9HarnessError("P9 needs two classes with at least k examples each")
    return list(StratifiedKFold(n_splits=k, shuffle=True, random_state=seed).split(np.zeros(len(labels)), labels))


def fold_artifact(folds: Sequence[tuple[np.ndarray, np.ndarray]]) -> list[dict[str, list[int]]]:
    return [
        {"train_indices": train.astype(int).tolist(), "heldout_indices": heldout.astype(int).tolist()}
        for train, heldout in folds
    ]


def run_baseline_arm(
    features: pd.DataFrame, labels: pd.Series, folds: Sequence[tuple[np.ndarray, np.ndarray]], *, seed: int,
    excluded_column: str | None = EXCLUDED_COLUMN,
) -> list[float]:
    if excluded_column is not None and excluded_column in features:
        raise P9HarnessError(f"{excluded_column} reached the baseline arm")
    scores: list[float] = []
    for train_indices, heldout_indices in folds:
        model = HistGradientBoostingClassifier(
            learning_rate=0.1, max_iter=200, random_state=seed, categorical_features="from_dtype",
        )
        model.fit(features.iloc[train_indices], labels.iloc[train_indices])
        predictions = model.predict(features.iloc[heldout_indices])
        scores.append(float(balanced_accuracy_score(labels.iloc[heldout_indices], predictions)))
    return scores


def detection_floor(labels: pd.Series, *, k: int) -> dict[str, float | int | str]:
    minority_count = int(labels.value_counts(dropna=False).min())
    sd = 0.25 / math.sqrt(minority_count / k)
    floor = (1.96 + 0.84) * sd * math.sqrt(1 / (k - 1))
    return {
        "minority_count": minority_count,
        "k": k,
        "sd": sd,
        "value": floor,
        "formula": "(1.96 + 0.84) * (0.25 / sqrt(minority_count / k)) * sqrt(1 / (k - 1))",
    }


def _score_agent_holdout(
    pipeline: Any, summary: dict[str, Any], heldout: pd.DataFrame, target_column: str,
) -> tuple[float, str, str | None]:
    """Use V5's fitted evaluation recipe; fall back only when no artifact scores."""
    evaluator = getattr(pipeline, "_evaluate_holdout", None)
    if callable(evaluator) and summary.get("pipeline") is not None:
        _, error = evaluator(summary, heldout, target_column)
        metrics = getattr(pipeline, "_terminal_holdout_metrics", {})
        score = metrics.get("balanced_accuracy") if isinstance(metrics, dict) else None
        if error is None and score is not None and np.isfinite(score):
            return float(score), "externally_scored_heldout_pipeline", None
        failure = error or "fitted evaluation produced no balanced_accuracy"
    else:
        failure = "returned result did not expose a fitted pipeline evaluation artifact"
    score = summary.get("val_score")
    if score is None or not np.isfinite(score):
        raise P9HarnessError(f"agent fold has neither held-out score nor usable val_score: {failure}")
    return float(score), "pipeline_internal_val_score_fallback", failure


def _default_custody_preflight() -> dict[str, object]:
    from backend.governance.init_custody import require_initialised_custody
    return require_initialised_custody()


def _default_brain() -> Any:
    from backend.brain.v4.ollama_brain import OllamaBrain
    from backend.main import resolve_ollama_model
    return OllamaBrain(ollama_url="http://127.0.0.1:11434/api/generate", model_name=resolve_ollama_model())


def _default_pipeline_factory(
    brain: Any, run_dir: Path, *,
    confirmation_criterion: dict[str, Any] | None = None,
    seed: int = 42,
) -> Any:
    from backend.brain.v5.v5_pipeline import V5Pipeline
    config: dict[str, Any] = {"decline_terminal_audit": True, "seed": seed}
    if confirmation_criterion is not None:
        config["confirmation_criterion"] = confirmation_criterion
    return V5Pipeline(brain=brain, run_dir=str(run_dir), config=config)


def run_measurement(
    *, output: str | Path, dataset_spec: DatasetSpec = DEFAULT_DATASET_SPEC,
    k: int | None = None, seed: int | None = None,
    frame: pd.DataFrame | None = None, brain: Any | None = None,
    custody_preflight: Callable[[], dict[str, object]] | None = None,
    pipeline_factory: Callable[[Any, Path], Any] | None = None,
    confirmation_criterion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run P9. Injection seams exist solely so tests do not call OpenML or Ollama."""
    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError
    # Production's custody preflight is a run-level precondition, never a
    # per-fold operation.  It deliberately happens before any measurement work.
    custody_status = (custody_preflight or _default_custody_preflight)()
    k = dataset_spec.k if k is None else k
    seed = dataset_spec.seed if seed is None else seed
    source_frame = load_p9_frame(dataset_spec) if frame is None else frame.copy()
    original_row_count = len(source_frame)
    if dataset_spec.excluded_column is not None:
        raw_frame = source_frame.drop(columns=[dataset_spec.excluded_column]).copy()
    else:
        raw_frame = source_frame.copy()
    raw_frame, duplicate_rows_dropped, duplicate_row_fraction = drop_exact_duplicates(raw_frame)
    raw_frame, target_label_mapping = encode_target(raw_frame, dataset_spec.target_column)
    features, labels = prepare_features(raw_frame, DatasetSpec(
        dataset_spec.name, dataset_spec.openml_data_id, dataset_spec.target_column, None, k, seed,
    ))
    folds = make_folds(labels, k=k, seed=seed)
    serialized_folds = fold_artifact(folds)
    floor = detection_floor(labels, k=k)
    baseline_scores = run_baseline_arm(features, labels, folds, seed=seed, excluded_column=dataset_spec.excluded_column)

    agent_brain = brain if brain is not None else _default_brain()
    create_pipeline = pipeline_factory or functools.partial(
        _default_pipeline_factory, confirmation_criterion=confirmation_criterion, seed=seed,
    )
    destination = Path(output)
    run_dirs = [destination.parent / f"{destination.stem}.p9_v5_fold_{index}" for index in range(k)]
    ledger_paths = [run_dir / "terminal_eval_ledger.json" for run_dir in run_dirs]
    ledger_before = [_ledger_snapshot(path) for path in ledger_paths]
    agent_scores: list[float] = []
    agent_paths: list[dict[str, Any]] = []
    agent_fold_indices: list[int] = []
    non_pass_folds: list[dict[str, Any]] = []

    def partial_failure(reason: str) -> None:
        partial = {
            "study": STUDY_ID, "dataset": dataset_spec.name, "status": "PARTIAL_FAILURE", "failure": reason,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "folds": serialized_folds,
            "baseline": {"fold_balanced_accuracy": baseline_scores},
            "agent_first": {"fold_scores_completed": agent_scores, "fold_scoring_paths_completed": agent_paths},
            "design": {"dataset": {"name": dataset_spec.name, "openml_data_id": dataset_spec.openml_data_id, "target": dataset_spec.target_column, "excluded_column": dataset_spec.excluded_column}, "duplicate_rows_dropped": duplicate_rows_dropped, "duplicate_row_fraction": duplicate_row_fraction, "target_label_mapping": target_label_mapping},
            "safety_assertions": {
                "duration_column_excluded": dataset_spec.excluded_column == EXCLUDED_COLUMN,
                "registered_excluded_column_absent": dataset_spec.excluded_column is None or dataset_spec.excluded_column not in features,
                "terminal_ledgers_before": ledger_before,
            },
        }
        _atomic_json_write(destination, partial)

    for fold_index, (train_indices, heldout_indices) in enumerate(folds):
        # The V5 arm receives a raw training frame in the pipeline sense (including
        # target), but V12 is removed before it can inspect any feature values.
        train_raw = raw_frame.iloc[train_indices].copy()
        heldout_raw = raw_frame.iloc[heldout_indices].copy()
        excluded = dataset_spec.excluded_column
        if excluded is not None and (excluded in train_raw or excluded in heldout_raw or excluded in features):
            partial_failure(f"{excluded} exclusion invariant failed before agent fit")
            raise P9HarnessError(f"{excluded} exclusion invariant failed before agent fit")
        pipeline = create_pipeline(agent_brain, run_dirs[fold_index])
        try:
            summary = pipeline.run(df_raw=train_raw, target_col=dataset_spec.target_column)
        except ConfirmationFailedError as exc:
            # A non-PASS confirmation is a real, first-class outcome, not a harness
            # error: V5Pipeline correctly refuses the terminal partition and raises
            # before returning any summary, so this fold contributes no agent score.
            ledgers_after_fold = [_ledger_snapshot(path) for path in ledger_paths]
            if ledgers_after_fold != ledger_before:
                partial_failure(f"terminal ledger changed during agent fold {fold_index}")
                raise P9HarnessError(f"terminal ledger changed during agent fold {fold_index}; aborting")
            non_pass_folds.append({
                "fold": fold_index, "confirmation_outcome": exc.outcome.value, "reason_code": exc.reason_code,
            })
            continue
        if not isinstance(summary, dict):
            partial_failure(f"agent fold {fold_index} returned a non-dict result")
            raise P9HarnessError(f"agent fold {fold_index} returned a non-dict result")
        # This check is deliberately immediately after run(): terminal-ledger
        # immutability is the load-bearing property, not a post-processing note.
        ledgers_after_fold = [_ledger_snapshot(path) for path in ledger_paths]
        if ledgers_after_fold != ledger_before:
            partial_failure(f"terminal ledger changed during agent fold {fold_index}")
            raise P9HarnessError(f"terminal ledger changed during agent fold {fold_index}; aborting")
        score, path, note = _score_agent_holdout(pipeline, summary, heldout_raw, dataset_spec.target_column)
        agent_scores.append(score)
        agent_paths.append({"fold": fold_index, "path": path, "note": note})
        agent_fold_indices.append(fold_index)

    deltas = [
        float(agent - baseline_scores[fold_index])
        for agent, fold_index in zip(agent_scores, agent_fold_indices)
    ]
    non_pass_fold_fraction = len(non_pass_folds) / k
    artifact = {
        "study": STUDY_ID,
        "status": "COMPLETED",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "design": {
            "dataset": {"name": dataset_spec.name, "openml_data_id": dataset_spec.openml_data_id, "target": dataset_spec.target_column, "excluded_column": dataset_spec.excluded_column},
            "original_row_count": original_row_count,
            "duplicate_rows_dropped": duplicate_rows_dropped,
            "duplicate_row_fraction": duplicate_row_fraction,
            "target_label_mapping": target_label_mapping,
            "metric": "balanced_accuracy",
            "k": k,
            "seed": seed,
            "baseline": {"name": "HistGradientBoostingClassifier", "learning_rate": 0.1, "max_iter": 200, "random_state": seed, "categorical_features": "from_dtype"},
            "agent_config": {"decline_terminal_audit": True, "confirmation_criterion_registered": confirmation_criterion is not None},
        },
        "folds": serialized_folds,
        "baseline": {"fold_balanced_accuracy": baseline_scores, "mean_balanced_accuracy": float(np.mean(baseline_scores))},
        "agent_first": {
            "fold_balanced_accuracy": agent_scores,
            "mean_balanced_accuracy": float(np.mean(agent_scores)) if agent_scores else None,
            "fold_scoring_paths": agent_paths,
            "fold_indices_scored": agent_fold_indices,
            "non_pass_folds": non_pass_folds,
            "non_pass_fold_fraction": non_pass_fold_fraction,
            "internal_val_score_note": "Only folds marked pipeline_internal_val_score_fallback are V5 internal validation, not externally scored held-out folds.",
        },
        "paired_comparison": {
            "fold_agent_minus_baseline": deltas,
            "mean_agent_minus_baseline": float(np.mean(deltas)) if deltas else None,
            "floor": floor,
            "computed_over_fold_indices": agent_fold_indices,
        },
        "safety_assertions": {
            "duration_column_excluded": dataset_spec.excluded_column == EXCLUDED_COLUMN and EXCLUDED_COLUMN not in features,
            "registered_excluded_column_absent": dataset_spec.excluded_column is None or dataset_spec.excluded_column not in features,
            "baseline_feature_columns": list(features.columns),
            "agent_training_feature_columns": [name for name in raw_frame.columns if name != dataset_spec.target_column],
            "fold_indices_identical_for_baseline_and_agent": True,
            "terminal_ledgers_unchanged": True,
            "terminal_ledger_paths": [str(path) for path in ledger_paths],
            "terminal_ledgers_before": ledger_before,
            "terminal_ledgers_after": [_ledger_snapshot(path) for path in ledger_paths],
            "custody_preflight": custody_status,
        },
    }
    _atomic_json_write(destination, artifact)
    return artifact


def run_cohort_batch(
    specs: Sequence[DatasetSpec], output_dir: str | Path, *,
    criteria: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run registered datasets independently; one failure never stops the cohort.

    `criteria` maps dataset name -> a `confirmation_criterion` mapping (from
    `build_operator_criterion`). A dataset with no entry runs with `criterion_ref=None`,
    same as before P9-c -- every fold INCONCLUSIVE by construction, not a crash.
    """
    directory = Path(output_dir)
    outcomes: list[dict[str, Any]] = []
    for spec in specs:
        destination = directory / f"{spec.name}.json"
        try:
            confirmation_criterion = (criteria or {}).get(spec.name)
            artifact = run_measurement(output=destination, dataset_spec=spec, confirmation_criterion=confirmation_criterion)
            paired = artifact.get("paired_comparison", {})
            outcomes.append({"name": spec.name, "status": artifact.get("status", "COMPLETED"), "output": str(destination), "mean_agent_minus_baseline": paired.get("mean_agent_minus_baseline"), "floor": paired.get("floor")})
        except Exception as exc:
            error = {"study": STUDY_ID, "dataset": spec.name, "status": "ERROR", "error": f"{type(exc).__name__}: {exc}", "generated_at_utc": datetime.now(timezone.utc).isoformat()}
            _atomic_json_write(destination, error)
            outcomes.append({"name": spec.name, "status": "ERROR", "output": str(destination), "error": error["error"], "mean_agent_minus_baseline": None, "floor": None})
    summary = {"study": STUDY_ID, "generated_at_utc": datetime.now(timezone.utc).isoformat(), "datasets": outcomes}
    _atomic_json_write(directory / "summary.json", summary)
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the UNGATED P9 paired V5 pipeline benchmark.")
    parser.add_argument("--k", type=int, default=DEFAULT_K_FOLDS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch", action="store_true", help="Run all registered cohort specs; --output is an output directory.")
    args = parser.parse_args(argv)
    try:
        if args.batch:
            specs = tuple(DatasetSpec(spec.name, spec.openml_data_id, spec.target_column, spec.excluded_column, args.k, args.seed) for spec in COHORT_DATASET_SPECS)
            run_cohort_batch(specs, args.output)
        else:
            run_measurement(output=args.output, k=args.k, seed=args.seed)
    except P9HarnessError as exc:
        print(f"P9 harness failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
