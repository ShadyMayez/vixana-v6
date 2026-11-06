"""Compatibility entry point: ``run_bundle(preset, bundle)`` reproduces the two frozen final-evaluation arms
(``tools/research/systems.run_vixana_g1_2`` for ``best_gpu``, ``run_vixana_core_v5_7_1`` for ``best_cpu``) on the
consolidated engine: their routing, outputs and ``route`` strings.

Both arms run the same two cores (``core.classification.run_classification``, ``core.regression.run_regression``);
the CPU arm runs them with the GPU lane off. Glue taken from the harness:

- ``_core_options``: verbatim (``systems._core_options``), except its import line (``.portfolio.resolve``).
- ``run_prepared``: ``systems.run_vixana_g1`` with a ``lane`` switch; ``lane=False`` is ``run_vixana_core_v5_7``
  (with ``run_vixana_core_v5_5_1`` for classification): no ``gpu`` option block, the CPU cores' own
  ``core_identity`` and config record (without the lane fields), and the CPU route strings.
- ``run_best_cpu`` / ``run_best_gpu``: ``run_vixana_core_v5_7_1`` / ``run_vixana_g1_2`` (with ``nn_fix`` false,
  the only value either arm uses; ``nn_fix`` true raises, since V5.7.2's scaled-batch MLP is not in the engine).

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

import copy
import time
from dataclasses import asdict
from typing import Any, Callable

from .config import GPU_FIELDS, ClassificationConfig, RegressionConfig, normalise_task_type
from .core.classification import run_classification
from .core.common import CORE_V5_5_1_IDENTITY, CORE_V5_7_IDENTITY
from .core.regression import run_regression
from .guards import _lane_guard, small_data_guard
from .prep import PrepV56
from .presets import PRESETS


def _core_options(bundle: dict[str, Any], opts: dict[str, Any]) -> dict[str, Any]:
    opts = dict(opts)
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:
        from .portfolio import resolve
        opts["portfolio"] = resolve(opts.pop("portfolio_file"), bundle.get("openml_task_id"), opts.pop("lodo", False))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    return opts


def run_prepared(bundle: dict[str, Any], *, routes_key: str, lane: bool) -> dict[str, Any]:
    """V5.6 table preparation (preparation time is taken out of the core's budget; ``prep_regression`` overrides
    ``prep`` for regression), then the classification or regression core.

    ``lane=True`` is ``systems.run_vixana_g1``: the ``gpu`` option block joins the route's options and the
    result keeps the G1 identity and full config. ``lane=False`` is ``systems.run_vixana_core_v5_7``: no ``gpu``
    block (lane options in the route block raise ``TypeError``, as the frozen CPU configs have no such fields), and
    the result reports the CPU cores' identity and config record, as the frozen arm does.

    P2: when the bundle carries ``FIT_STATE_KEY`` (a dict, set by ``api.VixanaPredictor.fit``), the fitted
    ``PrepV56`` and the core's fitted state are stored in it; the run itself is unchanged."""
    fit_state = bundle.get(FIT_STATE_KEY)
    routes = bundle.get(routes_key, {})
    regression = bundle["task_type"] == "REGRESSION"
    start = time.perf_counter()
    options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if regression else {})}
    prep = PrepV56(bundle["task_type"], tuple(bundle["class_order"]), bundle["seed"], **options)
    train = prep.fit_transform(bundle["train_features"], bundle["train_targets"])
    evals = prep.transform(bundle["eval_features"])
    prep_seconds = time.perf_counter() - start
    budget = bundle.get("framework_budget_seconds")
    inner = {**bundle, "framework_budget_seconds": max(0.5 * budget, budget - prep_seconds) if budget else budget}
    if regression:
        Config, run_core = RegressionConfig, run_regression
    else:
        Config, run_core = ClassificationConfig, run_classification
    opts = _core_options(inner, {**routes.get("regression" if regression else "classification", {}),
                                 **(routes.get("gpu", {}) if lane else {})})
    if not lane and any(key in opts for key in GPU_FIELDS):
        raise TypeError(f"GPU lane options in a lane-off run: {[key for key in GPU_FIELDS if key in opts]}")
    for key in ("gpu_members", "learners"):  # JSON lists -> the config's tuples
        if key in opts:
            opts[key] = tuple(opts[key])
    core_state = {} if fit_state is not None else None
    result = run_core(
        config=Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=train, train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=evals, eval_row_ids=bundle["eval_row_ids"],
        fit_state=core_state)
    out = asdict(result)
    if not lane:  # the frozen CPU arm ran CoreV551Config / CoreV57Config: no lane fields, its own identity
        out["core_identity"] = CORE_V5_7_IDENTITY if regression else CORE_V5_5_1_IDENTITY
        out["config"] = {key: value for key, value in out["config"].items() if key not in GPU_FIELDS}
    out["predictions"] = out.pop("eval_predictions")
    if lane:
        out["route"] = "g1:" + ("regression:v5_7" if regression else "classification:v5_5_1")
    else:
        out["route"] = "regression:v5_7" if regression else "v5_7:classification:v5_5_1"
    out["prep_report"], out["prep_seconds"] = prep.report, prep_seconds
    if fit_state is not None:
        fit_state.update(prep=prep, core=core_state, core_kind="regression" if regression else "classification",
                         lane=lane, prep_seconds=prep_seconds, inner_route=out["route"])
    return out


def _run_cpu(bundle: dict[str, Any]) -> dict[str, Any]:
    return run_prepared(bundle, routes_key="core_v5_7", lane=False)


def _run_gpu(bundle: dict[str, Any]) -> dict[str, Any]:
    return run_prepared(bundle, routes_key="core_g1", lane=True)


def run_best_cpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """``systems.run_vixana_core_v5_7_1``: the small-data guard around the lane-off run."""
    return small_data_guard(bundle, "core_v5_7", _run_cpu, "v5_7_1")


def run_best_gpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """``systems.run_vixana_g1_2`` with ``nn_fix`` false: ``small_tabicl_rows`` (TabICLv2 joins Kumo in the lane
    below that many training rows), the lane guard, then the small-data guard around the lane-on run."""
    if bundle.get("nn_fix"):
        raise NotImplementedError("nn_fix (V5.7.2 scaled-batch MLP / TabM routes) is not part of the engine")
    routes = dict(bundle.get("core_g1", {}))
    gpu, tags = dict(routes.get("gpu", {})), []
    if len(bundle["train_targets"]) < bundle.get("small_tabicl_rows", 0):
        gpu["gpu_members"] = list(gpu.get("gpu_members", ["kumo"])) + ["tabicl"]
        tags.append("tabicl")
    gpu, guard = _lane_guard(bundle, gpu)
    tags += [guard] if guard else []
    routes["gpu"] = gpu
    out = small_data_guard({**bundle, "core_g1": routes}, "core_g1", _run_gpu, "g1_1")
    out["route"] = f"g1_2({','.join(tags)}):" + out["route"]
    return out


FIT_STATE_KEY = "_vixana_fit_state"  # P2: bundle key through which api.fit collects the fitted state
ARMS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {"best_gpu": run_best_gpu, "best_cpu": run_best_cpu}


def run_bundle(preset: str, bundle: dict[str, Any]) -> dict[str, Any]:
    """Run ``bundle`` (a research-harness bundle: task fields plus, optionally, option blocks) on ``preset``'s arm.
    The preset's option blocks fill in only the top-level keys the bundle does not carry; keys the bundle carries
    win whole (no deep merge), so a bundle built from ``final_eval_options.json`` runs exactly those options."""
    if preset not in ARMS:
        raise ValueError(f"unknown preset {preset!r}; expected one of {sorted(ARMS)}")
    normalise_task_type(bundle.get("task_type"))  # P2: BINARY / MULTICLASS / REGRESSION only, else ValueError
    return ARMS[preset]({**copy.deepcopy(PRESETS[preset]), **bundle})
