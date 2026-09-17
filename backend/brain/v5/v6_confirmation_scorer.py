"""The ONLY component permitted to read the V-6 confirmation partition.

⛔ IT NEVER READS THE TERMINAL PARTITION. The split is regenerated through the
deterministic custody path, which yields all three partitions; the terminal frame
is dropped immediately and deliberately never bound to a name that survives.

⛔ IT FAILS CLOSED AGAINST THE FROZEN CUSTODY RECEIPT. Before any protected row is
touched, the regenerated split is checked against the committed artifact's
``split_hash`` and both sealed content digests. If custody has moved, the event
does not happen -- a confirmation measured on a different split is not the
confirmation that was pre-committed.

Each finalist is REFIT on SEARCH and predicted on CONFIRMATION. Nothing carries a
fitted model over from development: a model fitted during development was fitted
under a fold assignment, and reusing it would score the folds rather than the
finalist.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.brain.v5 import v6_arms
from backend.brain.v5.split_policy import generate_split

_REPO = Path(__file__).resolve().parents[3]
_CUSTODY = {
    "v6_cls": _REPO / "docs/v6/custody/v6_cls_search_membership.json",
    "v6_reg": _REPO / "docs/v6/custody/v6_reg_search_membership.json",
}


class ConfirmationScorerError(RuntimeError):
    """The confirmation partition cannot be scored safely."""


def _committed_split(study: str):
    """Regenerate the committed split and verify it against the frozen receipt."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "v6_custody_generate", _REPO / "docs/v6/v6_custody_generate.py")
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)

    study_spec = generator.STUDIES[study]
    frame = generator._source_frame(study, study_spec)
    result = generate_split(
        frame,
        target_col=study_spec["target_col"],
        task_type=study_spec["task_type"],
        policy=study_spec["policy"],
        group_key=study_spec["group_key"],
        time_key=study_spec["time_key"],
        time_direction=generator.TIME_DIRECTION,
        seed=generator.SEED,
        row_id_col="_row_id",
    )
    artifact = json.loads(_CUSTODY[study].read_text(encoding="utf-8"))
    if result.split_hash != artifact["split_hash"]:
        raise ConfirmationScorerError(
            f"{study}: regenerated split_hash does not match the frozen custody receipt. A "
            f"confirmation measured on a different split is not the pre-committed confirmation.")
    from backend.brain.v5.split_policy import _dataset_content_digest

    for name, frame_ in (("confirmation", result.confirmation_df),
                         ("terminal", result.holdout_df)):
        expected = artifact["sealed"][name]["content_digest"]
        if _dataset_content_digest(frame_, row_id_col=result.row_id_col) != expected:
            raise ConfirmationScorerError(f"{study}: sealed {name} commitment does not match")
        if len(frame_) != artifact["sealed"][name]["count"]:
            raise ConfirmationScorerError(f"{study}: sealed {name} count does not match")
    # ⛔ The terminal frame has now served its ONLY purpose -- proving the split is
    # the committed one -- and is not returned. V-6 opens confirmation only.
    return result.search_df, result.confirmation_df, study_spec["target_col"]


def _cross_fitted_threshold(pipeline_factory, x_fit, y_fit, *, seed: int = 42) -> float | None:
    """Choose the decision threshold on the SEARCH rows, out-of-fold.

    ⛔ THE THRESHOLD NEVER SEES THE ROWS IT WILL SCORE. It is fitted on search only, by
    cross-validation within search, and then frozen. A threshold chosen on the partition
    being scored is the selection leak the whole program exists to prevent.

    Returns None when the model cannot produce probabilities, in which case the caller
    keeps the library default rather than inventing one.
    """
    from sklearn.model_selection import StratifiedKFold
    from backend.accuracy.threshold_policy import choose_threshold

    probe = pipeline_factory()
    if not hasattr(probe[-1], "predict_proba"):
        return None
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    oof = np.full(len(y_fit), np.nan, dtype=float)
    for train_idx, valid_idx in folds.split(np.zeros(len(y_fit)), y_fit):
        inner = pipeline_factory()
        inner.fit(x_fit.iloc[train_idx], y_fit.iloc[train_idx])
        oof[valid_idx] = inner.predict_proba(x_fit.iloc[valid_idx])[:, 1]
    if np.isnan(oof).any():
        return None
    return float(choose_threshold(np.asarray(y_fit, dtype=int), oof))


def _study_quarantine(study: str) -> tuple[str, ...]:
    """Columns the study manifest forbids as model inputs, or none if it declares none."""
    from backend.studies import load_study_spec

    return load_study_spec(study, repo_root=v6_arms._REPO).quarantined_columns


def _fit_and_score(study: str, chosen_candidate: str, search_df: pd.DataFrame,
                   confirmation_df: pd.DataFrame, target: str) -> tuple[float, float]:
    from sklearn.dummy import DummyClassifier, DummyRegressor
    from sklearn.pipeline import Pipeline

    # Honour the study's quarantine. Without this the confirmation score is computed
    # over columns the audit disqualified -- which is how 0.8292 was produced, with a
    # post-outcome column feeding the model.
    quarantine = _study_quarantine(study)
    x_fit = v6_arms._feature_frame(search_df, target, quarantine=quarantine)
    y_fit = search_df[target]
    x_score = v6_arms._feature_frame(confirmation_df, target, quarantine=quarantine)
    y_score = confirmation_df[target]

    if chosen_candidate == "flaml_automl":
        automl = __import__("flaml", fromlist=["AutoML"]).AutoML()
        automl._v6_settings = {
            "task": "classification" if study == "v6_cls" else "regression",
            "metric": "accuracy" if study == "v6_cls" else "rmse",
            "time_budget": 60, "max_iter": 12, "n_jobs": 1, "seed": 42, "verbose": 0,
        }
        model: Any = v6_arms._FlamlFoldModel(automl)
    else:
        model = v6_arms._estimator(v6_arms._candidate(chosen_candidate), study)

    def _make_pipeline():
        """A FRESH estimator per fold. Reusing the fitted one would leak across folds."""
        return Pipeline([
            ("preprocess", v6_arms._build_preprocessor(x_fit)),
            ("model", v6_arms._estimator(v6_arms._candidate(chosen_candidate), study)),
        ])

    with v6_arms._single_thread_cpu():
        pipeline = Pipeline([("preprocess", v6_arms._build_preprocessor(x_fit)),
                             ("model", model)])
        pipeline.fit(x_fit, y_fit)

        # Cross-fitted operating point, chosen on SEARCH only. This is the single
        # measured gain of the accuracy program (+0.0381 balanced accuracy); leaving it
        # at the library default of 0.5 discards it.
        threshold = None
        if v6_arms._is_classification(study) and chosen_candidate != "flaml_automl":
            try:
                threshold = _cross_fitted_threshold(_make_pipeline, x_fit, y_fit)
            except Exception:  # noqa: BLE001 - a scoring event must not die on tuning
                threshold = None
        if threshold is not None and hasattr(pipeline[-1], "predict_proba"):
            predictions = (pipeline.predict_proba(x_score)[:, 1] >= threshold).astype(int)
        else:
            predictions = pipeline.predict(x_score)

        baseline_model = (DummyClassifier(strategy="prior") if study == "v6_cls"
                          else DummyRegressor(strategy="mean"))
        baseline_pipeline = Pipeline([("preprocess", v6_arms._build_preprocessor(x_fit)),
                                      ("model", baseline_model)])
        baseline_pipeline.fit(x_fit, y_fit)
        baseline_predictions = baseline_pipeline.predict(x_score)

    return (v6_arms._metric_score(study, y_score, predictions),
            v6_arms._metric_score(study, y_score, baseline_predictions))


def make_confirmation_scorer(finalists: list[dict[str, Any]]):
    """Build the injected scorer. Splits are regenerated once and reused."""
    by_digest = {entry["candidate_digest"]: entry for entry in finalists}
    cache: dict[str, tuple] = {}

    def scorer(*, handle: str, study: str, candidate_digest: str, metric: str) -> dict[str, float]:
        entry = by_digest.get(candidate_digest)
        if entry is None:
            raise ConfirmationScorerError(
                f"handle {handle} carries a candidate digest that is not in the frozen set; "
                f"an unfrozen finalist must never be scored")
        if study not in cache:
            cache[study] = _committed_split(study)
        search_df, confirmation_df, target = cache[study]
        score, baseline = _fit_and_score(study, entry["chosen_candidate"],
                                         search_df, confirmation_df, target)
        return {"score": score, "baseline": baseline}

    return scorer


__all__ = ["ConfirmationScorerError", "make_confirmation_scorer"]
