"""SEARCH-only repeated-CV measurement with explicit uncertainty accounting.

The module deliberately keeps fold-assignment seeds and estimator seeds on two
independent, caller-supplied schedules.  It selects the V-6 SEARCH cohort
positively from custody before any fitting and revalidates the fit identities at
the pipeline boundary for every candidate/fold/seed evaluation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
from statistics import NormalDist
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import pandas as pd

from backend.accuracy.phase0_harness import canonical_digest, file_digest
from backend.brain.v5 import v6_arms
from backend.studies import load_study_spec
from backend.brain.v5.split_policy import _dataset_content_digest
from backend.runtime_paths import REPO_ROOT


SCHEMA_VERSION = "vixana.accuracy.measurement.1"
VARIANCE_CORRECTION = "Nadeau-Bengio corrected resampled t-test"
DEFAULT_FOLD_SEED_SCHEDULE = (42, 314159, 271828, 161803, 57721)
DEFAULT_MODEL_SEED_SCHEDULE = (7, 42, 314159)
METRIC_DIRECTIONS = {
    "balanced_accuracy": "maximize",
    "roc_auc": "maximize",
    "average_precision": "maximize",
    "log_loss": "minimize",
    "accuracy": "maximize",
}


class MeasurementError(RuntimeError):
    """The requested measurement cannot be executed without breaking its contract."""


@dataclass(frozen=True)
class CandidateSpec:
    """A named, receiptable estimator factory parameterized only by model seed."""

    candidate_id: str
    estimator_factory: Callable[[int], Any] = field(repr=False, compare=False)
    receipt_parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MeasurementConfig:
    """Explicit repeated-CV design; neither seed axis is derived from the other."""

    k_folds: int = 5
    fold_seed_schedule: tuple[int, ...] = DEFAULT_FOLD_SEED_SCHEDULE
    model_seed_schedule: tuple[int, ...] = DEFAULT_MODEL_SEED_SCHEDULE
    alpha: float = 0.05
    power: float = 0.80
    sidedness: str = "two-sided"

    def validate(self) -> None:
        if self.k_folds < 2:
            raise MeasurementError("k_folds must be at least 2")
        if len(self.fold_seed_schedule) < 2:
            raise MeasurementError("at least two explicit fold seeds are required")
        if len(self.model_seed_schedule) < 2:
            raise MeasurementError("at least two explicit model seeds are required")
        if len(set(self.fold_seed_schedule)) != len(self.fold_seed_schedule):
            raise MeasurementError("fold_seed_schedule must contain distinct explicit seeds")
        if len(set(self.model_seed_schedule)) != len(self.model_seed_schedule):
            raise MeasurementError("model_seed_schedule must contain distinct explicit seeds")
        if not 0.0 < self.alpha < 1.0 or not 0.0 < self.power < 1.0:
            raise MeasurementError("alpha and power must lie strictly between zero and one")
        if self.sidedness != "two-sided":
            raise MeasurementError("this phase supports only the governed two-sided test")


@dataclass(frozen=True)
class SearchDataset:
    frame: pd.DataFrame
    target: str
    row_ids: tuple[str, ...]
    binding: Mapping[str, Any]


def canonical_json_bytes(value: Any, *, pretty: bool = False) -> bytes:
    """Serialize deterministically; receipts intentionally carry no timestamp."""
    if pretty:
        return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def write_receipt(receipt: Mapping[str, Any], path: str | Path) -> bytes:
    payload = canonical_json_bytes(receipt, pretty=True)
    Path(path).write_bytes(payload)
    return payload


def _custody_payload(repo_root: Path, study_id: str = "v6_cls") -> dict[str, Any]:
    path = load_study_spec(study_id, repo_root=repo_root).custody_receipt_path
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MeasurementError("V-6 classification custody is unavailable") from exc


def _phase0_payload(repo_root: Path) -> dict[str, Any]:
    path = repo_root / "docs/accuracy/phase0_provenance_manifest.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MeasurementError("Phase-0 provenance manifest is unavailable") from exc


def validate_selection_identity(
    selected: pd.DataFrame,
    expected_row_ids: Sequence[str],
    *,
    row_id_col: str = "_row_id",
) -> dict[str, Any]:
    """P1: require exact positive SEARCH selection, including count and set identity."""
    if row_id_col not in selected:
        raise MeasurementError(f"selected frame has no custody identity column {row_id_col!r}")
    actual = tuple(str(value) for value in selected[row_id_col])
    expected = tuple(str(value) for value in expected_row_ids)
    actual_set, expected_set = set(actual), set(expected)
    extras = sorted(actual_set - expected_set)
    missing = sorted(expected_set - actual_set)
    duplicate_count = len(actual) - len(actual_set)
    if len(actual) != len(expected) or actual_set != expected_set or duplicate_count:
        raise MeasurementError(
            "SEARCH selection identity mismatch: "
            f"expected_count={len(expected)} actual_count={len(actual)} "
            f"extra={extras[:5]} missing={missing[:5]} duplicates={duplicate_count}"
        )
    return {
        "expected_count": len(expected),
        "actual_count": len(actual),
        "set_equality": True,
        "membership_digest": canonical_digest(sorted(actual)),
    }


def validate_content_binding(
    selected: pd.DataFrame,
    expected_content_digest: str,
    *,
    expected_row_ids: Sequence[str] | None = None,
    row_id_col: str = "_row_id",
) -> dict[str, Any]:
    """P2: reproduce custody's canonical ordered content digest without substitution."""
    actual_digest = _dataset_content_digest(selected, row_id_col=row_id_col)
    if actual_digest != expected_content_digest:
        extras: list[str] = []
        if expected_row_ids is not None and row_id_col in selected:
            extras = sorted(set(map(str, selected[row_id_col])) - set(map(str, expected_row_ids)))
        raise MeasurementError(
            "SEARCH content binding mismatch: "
            f"expected={expected_content_digest} actual={actual_digest} "
            f"intruding_identities={extras[:5]}"
        )
    return {
        "content_digest_rule": "backend.brain.v5.split_policy._dataset_content_digest",
        "expected_content_digest": expected_content_digest,
        "actual_content_digest": actual_digest,
        "matches": True,
    }


def load_study_search(study_id: str, *, repo_root: str | Path = REPO_ROOT) -> SearchDataset:
    """Load one study's committed source, then positively select and bind its SEARCH rows.

    Before Package D2 this existed only as ``load_v6_classification_search`` with
    ``"v6_cls"`` written into five call sites, so the Phase 1 harness could not be
    pointed at any other study.
    """
    root = Path(repo_root).resolve()
    custody = _custody_payload(root, study_id)
    phase0 = _phase0_payload(root)
    identities, membership_digest, sealed = v6_arms._load_custody_membership(
        study_id, repo_root=root
    )
    source, target = v6_arms._committed_source_frame(study_id, repo_root=root)
    selected = v6_arms._custody_selected_frame(
        source, identities, study_id, target, repo_root=root
    )

    identity_proof = validate_selection_identity(selected, identities)
    content_proof = validate_content_binding(
        selected,
        custody["search"]["content_digest"],
        expected_row_ids=identities,
    )
    phase0_dataset = phase0["studies"][study_id]["dataset"]
    source_path = root / phase0_dataset["path"]
    actual_source_digest = file_digest(source_path)
    if actual_source_digest != phase0_dataset["sha256"]:
        raise MeasurementError("classification source no longer matches Phase-0 provenance")

    binding = {
        "dataset_path": phase0_dataset["path"],
        "phase0_dataset_sha256": phase0_dataset["sha256"],
        "custody_dataset_sha256": custody["dataset_sha256"],
        "dataset_digest_discrepancy_unresolved": (
            phase0_dataset["sha256"] != custody["dataset_sha256"]
        ),
        "receipt_binding": "custody_search_content_digest",
        "search_content_digest": custody["search"]["content_digest"],
        "search_membership_digest": membership_digest,
        "row_accounting": {
            "phase0_raw_row_count": int(phase0_dataset["row_count"]),
            "binary_study_row_count": len(source),
            "custody_search_count": len(selected),
            "custody_confirmation_count_sealed": int(sealed["confirmation"]["count"]),
            "custody_terminal_count_sealed": int(sealed["terminal"]["count"]),
            "custody_excluded_count": int(custody["exclusions"]["excluded_count"]),
            "raw_rows_outside_binary_study": int(phase0_dataset["row_count"]) - len(source),
            "selection_rule": "positive custody SEARCH identity membership only",
        },
        "whole_dataset_digest_discrepancy": {
            "phase0_provenance_value": phase0_dataset["sha256"],
            "custody_value": custody["dataset_sha256"],
            "status": "UNRESOLVED_OUT_OF_SCOPE",
            "values_recorded_verbatim": True,
        },
        "target": target,
        "task_type": custody["task_type"],
        "selection_identity_proof": identity_proof,
        "content_binding_proof": content_proof,
        "sealed_commitments_read_only": sealed,
    }
    return SearchDataset(selected, target, identities, binding)


def load_v6_classification_search(*, repo_root: str | Path = REPO_ROOT) -> SearchDataset:
    """Back-compat entry point for the V-6 classification study."""
    return load_study_search("v6_cls", repo_root=repo_root)


def _sample_variance(values: np.ndarray, *, axis: int) -> np.ndarray:
    return np.var(values, axis=axis, ddof=1)


def variance_components(values: np.ndarray) -> dict[str, float]:
    """Decompose an R x S x K score cube without summing the components."""
    array = np.asarray(values, dtype=float)
    if array.ndim != 3 or min(array.shape) < 2:
        raise MeasurementError("variance decomposition requires an R x S x K cube with axes >= 2")
    fold_variance = float(np.mean(_sample_variance(array, axis=2)))
    repeat_means = np.mean(array, axis=2)  # R x S; compare repeats at each model seed.
    repeat_variance = float(np.mean(_sample_variance(repeat_means, axis=0)))
    model_variance = float(np.mean(_sample_variance(array, axis=1)))
    return {
        "fold_to_fold_variance": fold_variance,
        "repeat_to_repeat_variance": repeat_variance,
        "model_seed_variance": model_variance,
        "components_summed": False,
    }


def corrected_resampled_interval(
    values: Sequence[float],
    *,
    k_folds: int,
    alpha: float,
) -> dict[str, float | int | str]:
    """Nadeau-Bengio corrected interval for repeated k-fold observations."""
    from scipy.stats import t

    observations = np.asarray(values, dtype=float)
    if observations.ndim != 1 or len(observations) < 2:
        raise MeasurementError("corrected interval requires at least two scalar observations")
    sample_variance = float(np.var(observations, ddof=1))
    n = len(observations)
    correction_factor = (1.0 / n) + (1.0 / (k_folds - 1.0))
    standard_error = sqrt(correction_factor * sample_variance)
    critical = float(t.ppf(1.0 - alpha / 2.0, df=n - 1))
    mean = float(np.mean(observations))
    return {
        "lower": mean - critical * standard_error,
        "upper": mean + critical * standard_error,
        "standard_error": standard_error,
        "sample_variance": sample_variance,
        "correction_factor": correction_factor,
        "test_to_train_ratio": 1.0 / (k_folds - 1.0),
        "degrees_of_freedom": n - 1,
        "observations": n,
        "alpha": alpha,
        "sidedness": "two-sided",
        "variance_correction": VARIANCE_CORRECTION,
    }


def naive_t_interval(
    values: Sequence[float],
    *,
    alpha: float,
) -> dict[str, float | int | str]:
    """Uncorrected reference interval retained only to demonstrate discrimination."""
    from scipy.stats import t

    observations = np.asarray(values, dtype=float)
    sample_variance = float(np.var(observations, ddof=1))
    n = len(observations)
    standard_error = sqrt(sample_variance / n)
    critical = float(t.ppf(1.0 - alpha / 2.0, df=n - 1))
    mean = float(np.mean(observations))
    return {
        "lower": mean - critical * standard_error,
        "upper": mean + critical * standard_error,
        "standard_error": standard_error,
        "degrees_of_freedom": n - 1,
        "alpha": alpha,
        "sidedness": "two-sided",
        "variance_correction": "naive independent-samples t-interval (reference only)",
    }


def minimum_detectable_effect(
    standard_error: float,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
) -> float:
    """Two-sided normal-approximation MDE on the supplied observed standard error."""
    if standard_error < 0:
        raise MeasurementError("standard_error cannot be negative")
    normal = NormalDist()
    return float(
        (normal.inv_cdf(1.0 - alpha / 2.0) + normal.inv_cdf(power)) * standard_error
    )


def effect_conclusion(
    improvement_delta: float,
    *,
    mde: float,
    improvement_ci_lower: float,
    improvement_ci_upper: float,
) -> str:
    """Never claim improvement when the corrected effect is unresolved or below MDE."""
    if improvement_delta > mde and improvement_ci_lower > 0.0:
        return "improved"
    if improvement_delta < -mde and improvement_ci_upper < 0.0:
        return "worse"
    return "not distinguished"


def _identity_digest(row_ids: Sequence[str]) -> str:
    return sha256(canonical_json_bytes(list(map(str, row_ids)))).hexdigest()


def _assert_fit_search_subset(
    fit_row_ids: Sequence[str],
    search_row_ids: Sequence[str],
    *,
    candidate_id: str,
    pair_id: str,
) -> dict[str, Any]:
    """P4 guard executed immediately before Pipeline.fit."""
    fit_set, search_set = set(map(str, fit_row_ids)), set(map(str, search_row_ids))
    intruders = sorted(fit_set - search_set)
    if intruders:
        raise MeasurementError(
            f"protected/non-SEARCH row reached fit for {candidate_id} at {pair_id}: {intruders[:5]}"
        )
    return {
        "pair_id": pair_id,
        "fit_row_count": len(fit_row_ids),
        "fit_identity_digest": _identity_digest(fit_row_ids),
        "fit_is_search_subset": True,
    }


def _score_metrics(y_true: pd.Series, predictions: np.ndarray, probabilities: np.ndarray) -> dict[str, float]:
    from sklearn.metrics import (
        accuracy_score,
        average_precision_score,
        balanced_accuracy_score,
        log_loss,
        roc_auc_score,
    )

    return {
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predictions)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "average_precision": float(average_precision_score(y_true, probabilities)),
        "log_loss": float(log_loss(y_true, probabilities, labels=[0, 1])),
        "accuracy": float(accuracy_score(y_true, predictions)),
    }


def _candidate_summary(cube: np.ndarray, config: MeasurementConfig) -> dict[str, Any]:
    # Model-seed replicates share the same fold assignment and are averaged before
    # resampled-CV inference; S is therefore not misrepresented as extra folds.
    inference_units = np.mean(cube, axis=1).reshape(-1)
    interval = corrected_resampled_interval(
        inference_units,
        k_folds=config.k_folds,
        alpha=config.alpha,
    )
    return {
        "mean": float(np.mean(cube)),
        "sigma": float(np.std(inference_units, ddof=1)),
        "confidence_interval": interval,
        "variance_components": variance_components(cube),
    }


def _paired_summary(
    cube_a: np.ndarray,
    cube_b: np.ndarray,
    *,
    direction: str,
    config: MeasurementConfig,
) -> dict[str, Any]:
    raw_delta_cube = cube_b - cube_a
    inference_units = np.mean(raw_delta_cube, axis=1).reshape(-1)
    interval = corrected_resampled_interval(
        inference_units,
        k_folds=config.k_folds,
        alpha=config.alpha,
    )
    naive = naive_t_interval(inference_units, alpha=config.alpha)
    sign = 1.0 if direction == "maximize" else -1.0
    improvement_mean = sign * float(np.mean(raw_delta_cube))
    if sign > 0:
        improvement_lower = float(interval["lower"])
        improvement_upper = float(interval["upper"])
    else:
        improvement_lower = -float(interval["upper"])
        improvement_upper = -float(interval["lower"])
    mde = minimum_detectable_effect(
        float(interval["standard_error"]),
        alpha=config.alpha,
        power=config.power,
    )
    conclusion = effect_conclusion(
        improvement_mean,
        mde=mde,
        improvement_ci_lower=improvement_lower,
        improvement_ci_upper=improvement_upper,
    )
    return {
        "delta_definition": "candidate_b_minus_candidate_a",
        "mean_delta": float(np.mean(raw_delta_cube)),
        "sigma": float(np.std(inference_units, ddof=1)),
        "confidence_interval": interval,
        "naive_reference_interval": naive,
        "variance_components": variance_components(raw_delta_cube),
        "improvement_direction": direction,
        "improvement_delta": improvement_mean,
        "improvement_confidence_interval": {
            "lower": improvement_lower,
            "upper": improvement_upper,
        },
        "minimum_detectable_effect": {
            "value": mde,
            "alpha": config.alpha,
            "power": config.power,
            "sidedness": config.sidedness,
            "standard_error_used": float(interval["standard_error"]),
        },
        "conclusion": conclusion,
    }


def run_measurement(
    dataset: SearchDataset,
    candidates: Sequence[CandidateSpec],
    *,
    config: MeasurementConfig = MeasurementConfig(),
) -> dict[str, Any]:
    """Evaluate exactly two candidates on structurally paired repeated folds."""
    from sklearn.model_selection import StratifiedKFold
    from sklearn.pipeline import Pipeline

    config.validate()
    if len(candidates) != 2 or len({candidate.candidate_id for candidate in candidates}) != 2:
        raise MeasurementError("paired measurement requires exactly two distinctly named candidates")
    frame = dataset.frame
    validate_selection_identity(frame, dataset.row_ids)
    validate_content_binding(
        frame,
        str(dataset.binding["search_content_digest"]),
        expected_row_ids=dataset.row_ids,
    )
    y = frame[dataset.target].copy()
    features = v6_arms._feature_frame(frame, dataset.target).copy()
    features.index = pd.Index(dataset.row_ids, name="_row_id")
    y.index = features.index
    r_count = len(config.fold_seed_schedule)
    s_count = len(config.model_seed_schedule)
    shape = (r_count, s_count, config.k_folds)
    score_cubes = {
        candidate.candidate_id: {
            metric: np.empty(shape, dtype=float) for metric in METRIC_DIRECTIONS
        }
        for candidate in candidates
    }
    fold_assignments: list[dict[str, Any]] = []
    paired_observations: list[dict[str, Any]] = []
    fit_audit = {candidate.candidate_id: [] for candidate in candidates}

    for repeat_index, fold_seed in enumerate(config.fold_seed_schedule):
        splitter = StratifiedKFold(
            n_splits=config.k_folds,
            shuffle=True,
            random_state=fold_seed,
        )
        folds = list(splitter.split(np.zeros(len(y)), y))
        repeat_folds: list[dict[str, Any]] = []
        for fold_index, (_fit_idx, score_idx) in enumerate(folds):
            validation_ids = tuple(str(dataset.row_ids[i]) for i in score_idx)
            repeat_folds.append({
                "fold_index": fold_index,
                "validation_row_ids": list(validation_ids),
                "validation_identity_digest": _identity_digest(validation_ids),
            })
        fold_assignments.append({
            "repeat_index": repeat_index,
            "fold_seed": fold_seed,
            "folds": repeat_folds,
            "assignment_digest": canonical_digest(repeat_folds),
        })

        for model_seed_index, model_seed in enumerate(config.model_seed_schedule):
            for fold_index, (fit_idx, score_idx) in enumerate(folds):
                pair_id = f"repeat-{repeat_index}/seed-{model_seed_index}/fold-{fold_index}"
                fit_ids = tuple(str(dataset.row_ids[i]) for i in fit_idx)
                validation_ids = tuple(str(dataset.row_ids[i]) for i in score_idx)
                pair_record: dict[str, Any] = {
                    "pair_id": pair_id,
                    "repeat_index": repeat_index,
                    "fold_index": fold_index,
                    "fold_seed": fold_seed,
                    "model_seed": model_seed,
                    "validation_identity_digest": _identity_digest(validation_ids),
                    "candidate_scores": {},
                }
                for candidate in candidates:
                    audit = _assert_fit_search_subset(
                        fit_ids,
                        dataset.row_ids,
                        candidate_id=candidate.candidate_id,
                        pair_id=pair_id,
                    )
                    fit_audit[candidate.candidate_id].append(audit)
                    train_features = features.iloc[fit_idx]
                    score_features = features.iloc[score_idx]
                    pipeline = Pipeline([
                        ("preprocess", v6_arms._build_preprocessor(train_features)),
                        ("model", candidate.estimator_factory(model_seed)),
                    ])
                    # P4 is immediately above this fit boundary; transformers and
                    # estimators receive only this positively selected subset.
                    pipeline.fit(train_features, y.iloc[fit_idx])
                    predictions = np.asarray(pipeline.predict(score_features))
                    if not hasattr(pipeline, "predict_proba"):
                        raise MeasurementError(
                            f"candidate {candidate.candidate_id} does not expose predict_proba"
                        )
                    probability_matrix = np.asarray(pipeline.predict_proba(score_features))
                    classes = np.asarray(pipeline.named_steps["model"].classes_)
                    positive = np.flatnonzero(classes == 1)
                    if len(positive) != 1:
                        raise MeasurementError(
                            f"candidate {candidate.candidate_id} has no unique positive class"
                        )
                    probabilities = probability_matrix[:, int(positive[0])]
                    scores = _score_metrics(y.iloc[score_idx], predictions, probabilities)
                    pair_record["candidate_scores"][candidate.candidate_id] = scores
                    for metric, score in scores.items():
                        score_cubes[candidate.candidate_id][metric][
                            repeat_index, model_seed_index, fold_index
                        ] = score
                paired_observations.append(pair_record)

    candidate_a, candidate_b = candidates
    metric_receipts: dict[str, Any] = {}
    for metric, direction in METRIC_DIRECTIONS.items():
        cube_a = score_cubes[candidate_a.candidate_id][metric]
        cube_b = score_cubes[candidate_b.candidate_id][metric]
        metric_receipts[metric] = {
            "direction": direction,
            "candidates": {
                candidate_a.candidate_id: _candidate_summary(cube_a, config),
                candidate_b.candidate_id: _candidate_summary(cube_b, config),
            },
            "paired_comparison": {
                "candidate_a": candidate_a.candidate_id,
                "candidate_b": candidate_b.candidate_id,
                **_paired_summary(cube_a, cube_b, direction=direction, config=config),
            },
        }

    receipt: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "purpose": "measurement_instrument_demonstration_not_model_selection",
        "dataset": dict(dataset.binding),
        "design": {
            "k_folds": config.k_folds,
            "repeats": r_count,
            "model_seed_count": s_count,
            "seed_schedule": {
                "fold_seeds": list(config.fold_seed_schedule),
                "model_seeds": list(config.model_seed_schedule),
                "axes_independent": True,
                "derivation_rule": None,
            },
            "splitter": {
                "identity": "sklearn.model_selection.StratifiedKFold",
                "shuffle": True,
            },
            "metrics": list(METRIC_DIRECTIONS),
            "variance_correction": VARIANCE_CORRECTION,
            "inference_unit": "repeat-fold score averaged across explicit model seeds",
        },
        "candidates": [
            {
                "candidate_id": candidate.candidate_id,
                "parameters": dict(candidate.receipt_parameters),
            }
            for candidate in candidates
        ],
        "fold_assignments": fold_assignments,
        "paired_observations": paired_observations,
        "fit_audit": fit_audit,
        "metrics": metric_receipts,
    }
    receipt["receipt_digest"] = canonical_digest(receipt)
    return receipt


def demo_candidates() -> tuple[CandidateSpec, CandidateSpec]:
    """Two cheap seeded sklearn candidates used only to exercise the instrument."""
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression

    return (
        CandidateSpec(
            "logistic_regression",
            lambda model_seed: LogisticRegression(
                max_iter=1000,
                solver="liblinear",
                random_state=model_seed,
            ),
            {"max_iter": 1000, "solver": "liblinear"},
        ),
        CandidateSpec(
            "small_random_forest",
            lambda model_seed: RandomForestClassifier(
                n_estimators=40,
                min_samples_leaf=2,
                max_depth=8,
                random_state=model_seed,
                n_jobs=1,
            ),
            {
                "n_estimators": 40,
                "min_samples_leaf": 2,
                "max_depth": 8,
                "n_jobs": 1,
            },
        ),
    )


def build_demo_receipt(
    *,
    repo_root: str | Path = REPO_ROOT,
    config: MeasurementConfig = MeasurementConfig(),
) -> dict[str, Any]:
    dataset = load_v6_classification_search(repo_root=repo_root)
    return run_measurement(dataset, demo_candidates(), config=config)


def main(argv: Sequence[str] | None = None) -> int:
    """Generate the deterministic default demonstration receipt."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "docs/accuracy/phase1_measurement_receipt.json",
    )
    args = parser.parse_args(argv)
    receipt = build_demo_receipt(repo_root=REPO_ROOT)
    write_receipt(receipt, args.output)
    print(json.dumps({
        "output": str(args.output),
        "receipt_digest": receipt["receipt_digest"],
        "search_count": receipt["dataset"]["row_accounting"]["custody_search_count"],
        "purpose": receipt["purpose"],
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
