"""Phase 9 — budgeted, nested hyperparameter optimisation.

The structure is the whole point:

    outer folds (frozen)   <- judgment happens here, never visible to the optimiser
      inner folds (3)      <- Optuna optimises here

A hyperparameter chosen on the fold that judges it is not a measurement. This module
makes that structural: ``optimise_family`` is handed inner folds only and has no access
to the outer split, and ``NestedBoundaryViolation`` fires if a caller passes an inner
fold that overlaps the outer validation rows.

Spaces are conditional per family because a flat space is wrong -- ``num_leaves`` means
nothing to XGBoost and depth behaves differently in CatBoost. The spaces come from each
family's own declared ParamSpec list, so adding a family cannot forget to add its space.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from backend.accuracy.model_families import FAMILIES, ModelFamily, ParamSpec

DEFAULT_TRIALS = 25
DEFAULT_INNER_SPLITS = 3
DEFAULT_PLATEAU_TRIALS = 8


class HPOError(ValueError):
    """The optimisation cannot be run safely."""


class NestedBoundaryViolation(HPOError):
    """An inner fold touched rows the outer fold will judge."""


@dataclass(frozen=True)
class HPOResult:
    family: str
    best_config: Mapping[str, Any]
    best_inner_score: float
    n_trials_run: int
    n_trials_budget: int
    stopped_early: bool
    stop_reason: str
    trial_scores: tuple[float, ...]


def suggest_from_space(trial: Any, space: Sequence[ParamSpec]) -> dict[str, Any]:
    """Map a family's declared space onto an Optuna trial.

    Derived from the family's own ParamSpec list rather than a second, parallel
    description -- two descriptions of one space agree until one of them changes.
    """
    config: dict[str, Any] = {}
    for spec in space:
        if spec.kind == "categorical":
            config[spec.name] = trial.suggest_categorical(spec.name, list(spec.choices))
        elif spec.kind == "int":
            config[spec.name] = trial.suggest_int(
                spec.name, int(spec.low), int(spec.high), log=spec.log
            )
        else:
            config[spec.name] = trial.suggest_float(
                spec.name, float(spec.low), float(spec.high), log=spec.log
            )
    return config


def assert_nested(
    inner_folds: Sequence[tuple[Sequence[int], Sequence[int]]],
    outer_validation_positions: Sequence[int],
) -> None:
    """Refuse an inner split that can see the rows the outer fold will judge."""
    outer = set(int(i) for i in outer_validation_positions)
    for index, (train_idx, valid_idx) in enumerate(inner_folds, start=1):
        touched = (set(int(i) for i in train_idx) | set(int(i) for i in valid_idx)) & outer
        if touched:
            raise NestedBoundaryViolation(
                f"inner fold {index} touches {len(touched)} rows reserved for outer "
                f"validation; tuning on the fold that judges it is not a measurement"
            )


def optimise_family(
    family: ModelFamily,
    objective: Callable[[Mapping[str, Any]], float],
    *,
    n_trials: int = DEFAULT_TRIALS,
    seed: int = 42,
    plateau_trials: int = DEFAULT_PLATEAU_TRIALS,
    plateau_epsilon: float = 0.0,
) -> HPOResult:
    """Run a fixed trial budget with median pruning and a plateau stop.

    ``objective`` scores a config on the INNER folds and returns a value to maximise. The
    budget is committed before the run; a plateau returns the remainder rather than
    spending it to confirm a flat surface.
    """
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    if n_trials < 1:
        raise HPOError("trial budget must be at least 1")

    scores: list[float] = []
    state = {"best": -np.inf, "since_improvement": 0, "stopped": False, "reason": "budget exhausted"}

    def _objective(trial: Any) -> float:
        config = suggest_from_space(trial, family.space)
        value = float(objective(family.validate(config)))
        scores.append(value)
        if value > state["best"] + plateau_epsilon:
            state["best"] = value
            state["since_improvement"] = 0
        else:
            state["since_improvement"] += 1
        return value

    def _plateau(study: Any, _trial: Any) -> None:
        if state["since_improvement"] >= plateau_trials:
            state["stopped"] = True
            state["reason"] = (
                f"plateau: no improvement above {plateau_epsilon} in {plateau_trials} trials"
            )
            study.stop()

    study = optuna.create_study(
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=seed),
        pruner=optuna.pruners.MedianPruner(),
    )
    study.optimize(_objective, n_trials=n_trials, callbacks=[_plateau])
    return HPOResult(
        family=family.name,
        best_config=dict(study.best_params),
        best_inner_score=float(study.best_value),
        n_trials_run=len(study.trials),
        n_trials_budget=n_trials,
        stopped_early=bool(state["stopped"]),
        stop_reason=str(state["reason"]),
        trial_scores=tuple(scores),
    )


def conditional_spaces() -> dict[str, tuple[str, ...]]:
    """Per-family parameter names, so the conditionality is inspectable.

    A flat space across families would offer num_leaves to XGBoost and max_depth to
    LightGBM's leaf-wise growth, tuning parameters that do not mean what the name suggests.
    """
    return {name: tuple(p.name for p in fam.space) for name, fam in FAMILIES.items()}
