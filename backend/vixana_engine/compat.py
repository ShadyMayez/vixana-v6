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
from pathlib import Path
from dataclasses import asdict
from typing import Any, Callable

from .config import GPU_FIELDS, V6_FIELDS, ClassificationConfig, RegressionConfig, normalise_task_type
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
    route_opts = routes.get("regression" if regression else "classification", {})
    receipt = None
    if route_opts.get("receipts"):  # V6 (spec §5.1): one receipt per run, written next to the cell's scratch files
        from .receipts import Receipt
        scratch = bundle.get("scratch_dir")
        receipt = Receipt(Path(scratch) / "v6_receipt.json" if scratch else None,
                          engine_version="g6.0" if lane else "v6.0", cap_mb=int(route_opts.get("cap_mb") or 0),
                          budget_s=bundle.get("framework_budget_seconds"))
        receipt.phase("prep")
        if fit_state is not None:
            fit_state["receipt"] = receipt
    start = time.perf_counter()
    options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if regression else {})}
    prep = PrepV56(bundle["task_type"], tuple(bundle["class_order"]), bundle["seed"], **options)
    train = prep.fit_transform(bundle["train_features"], bundle["train_targets"])
    evals = prep.transform(bundle["eval_features"])
    prep_seconds = time.perf_counter() - start
    if receipt is not None:  # V6 receipt (spec §5.1): the shape the engine sees after preparation, and the P1a plans
        from dataclasses import asdict as _asdict
        from .policy.plan import nvml_total_gib, shape_from_features
        receipt.set(shape=_asdict(shape_from_features(train, bundle["train_targets"], bundle["class_order"],
                                                      bundle["task_type"], nvml_total_gib() if lane else 0.0)))
        p1a = bundle.get("_v6_p1a") or {}
        receipt.merge("plan_frozen", p1a.get("frozen", {}))
        receipt.merge("plan_chosen", p1a.get("chosen", {}))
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
    for key in ("gpu_members", "learners", "lane_watchdog_coef", "member_plan"):  # JSON lists -> tuples
        if opts.get(key) is not None:
            opts[key] = tuple(opts[key])
    core_state = {} if fit_state is not None else None
    result = run_core(
        config=Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=train, train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=evals, eval_row_ids=bundle["eval_row_ids"],
        fit_state=core_state, receipt=receipt)
    if receipt is not None:
        receipt.members(result.candidates, {}, [c.learner for c in result.candidates if c.learner.startswith("gpu")])
        receipt.finish(result.ensemble_selection_score)
    out = asdict(result)
    if receipt is not None:
        out["v6_receipt"] = receipt.data
    # V6 (spec §6): a V6 field still at its default is left out of the config record, so the frozen arms'
    # records are unchanged.
    defaults = asdict(Config())
    out["config"] = {key: value for key, value in out["config"].items()
                     if not (key in V6_FIELDS and value == defaults.get(key))}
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


def _gpu_routes(bundle: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """``best_gpu``'s lane rules, shared by ``run_best_gpu`` and the V6 G arms: ``small_tabicl_rows`` (TabICLv2 joins
    Kumo in the lane below that many training rows), then the lane guard. The order is the frozen arm's."""
    routes = dict(bundle.get("core_g1", {}))
    gpu, tags = dict(routes.get("gpu", {})), []
    if len(bundle["train_targets"]) < bundle.get("small_tabicl_rows", 0):
        gpu["gpu_members"] = list(gpu.get("gpu_members", ["kumo"])) + ["tabicl"]
        tags.append("tabicl")
    gpu, guard = _lane_guard(bundle, gpu)
    tags += [guard] if guard else []
    routes["gpu"] = gpu
    return routes, tags


def run_best_gpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """``systems.run_vixana_g1_2`` with ``nn_fix`` false: ``_gpu_routes``, then the small-data guard around the
    lane-on run."""
    if bundle.get("nn_fix"):
        raise NotImplementedError("nn_fix (V5.7.2 scaled-batch MLP / TabM routes) is not part of the engine")
    routes, tags = _gpu_routes(bundle)
    out = small_data_guard({**bundle, "core_g1": routes}, "core_g1", _run_gpu, "g1_1")
    out["route"] = f"g1_2({','.join(tags)}):" + out["route"]
    return out


def _v6_cap(bundle: dict[str, Any], routes: dict[str, Any]) -> dict[str, Any]:
    """The harness's ``memory_cap_mb`` becomes the route blocks' ``cap_mb`` (the memory cap the policy plans for)."""
    cap = int(bundle.get("memory_cap_mb") or bundle.get("cap_mb") or 0)
    routes = dict(routes)
    for route in ("classification", "regression"):
        routes[route] = {**routes.get(route, {}), "cap_mb": cap}
    return routes


def run_v6_cpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """Core V6.0 (spec §1): ``best_cpu`` at T = B with the plan layer (P1b, P2 in the cores; no lane fields)."""
    out = run_best_cpu({**bundle, "core_v5_7": _v6_cap(bundle, bundle.get("core_v5_7", {}))})
    out["route"] = "v6_0:" + out["route"]
    return out


def run_v6_gpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """G6.0 (spec §1, §3.1): ``_gpu_routes``, then P1a (lane mode and context) written into the option blocks, then
    the small-data guard around the lane-on run. With the policy off and no ``plan_override`` the plan equals the
    frozen one and the option blocks are unchanged."""
    from .policy.plan import apply_p1a, choose_p1a, frozen_plan, shape_from_bundle
    routes, tags = _gpu_routes({**bundle, "core_g1": _v6_cap(bundle, bundle.get("core_g1", {}))})
    task = bundle["task_type"]
    key = "regression" if task == "REGRESSION" else "classification"
    route_opts, gpu_opts = routes.get(key, {}), routes.get("gpu", {})
    shape = shape_from_bundle(bundle)
    # V6 fixed lane-off rule (spec §4), in every G arm and before P1a: when the predicted lane baseline leaves no
    # room under the cap. Needs the watchdog coefficients from D0 (None until then: the rule never fires).
    from .lanes.gpu import lane_off_rule
    from .policy.plan import nvml_context_default
    ctx = int(gpu_opts.get("gpu_context_rows") or 0) or nvml_context_default(shape.vram_gib)
    cells = min(shape.rows, ctx) * min(shape.cols, int(gpu_opts.get("gpu_max_features", 300)))
    if gpu_opts.get("gpu_members") and lane_off_rule(gpu_opts.get("lane_watchdog_coef"), cells,
                                                     int(route_opts.get("cap_mb", 0))):
        gpu_opts = {**gpu_opts, "gpu_members": []}
        tags.append("lane_off_rule")
    frozen = frozen_plan(task, route_opts, gpu_opts, shape, lane=True)
    plan = choose_p1a(task, route_opts, gpu_opts, shape, int(route_opts.get("cap_mb", 0)),
                      bundle.get("framework_budget_seconds"), route_opts.get("policy_mode", "off"),
                      override=route_opts.get("plan_override"))
    gpu_opts, route_opts = apply_p1a(gpu_opts, route_opts, plan, frozen)
    if plan != frozen:
        tags.append(f"plan:{plan.lane_mode}:{plan.lane_context_rows}")
    routes = {**routes, "gpu": gpu_opts, key: route_opts}
    lane_part = lambda p: {"lane_mode": p.lane_mode, "lane_context_rows": p.lane_context_rows}  # noqa: E731
    p1a = {"frozen": lane_part(frozen), "chosen": lane_part(plan) if gpu_opts.get("gpu_members") else
           {"lane_mode": "off", "lane_context_rows": None}}
    out = small_data_guard({**bundle, "core_g1": routes, "_v6_p1a": p1a}, "core_g1", _run_gpu, "g1_1")
    out["route"] = f"g6_0({','.join(tags)}):" + out["route"]
    return out


def _next_routes(bundle: dict[str, Any], key: str) -> tuple[dict[str, Any], list[str]]:
    """Queued network fix: below ``nn_tabm_rows`` training rows the CV'd network is the TabM-style one (8 members),
    in both routes; the scaled batch applies at every size (``mlp_scaled_batch`` in the route options)."""
    routes, tags = copy.deepcopy(bundle.get(key, {})), []
    if len(bundle["train_targets"]) < bundle.get("nn_tabm_rows", 0):
        for route in ("classification", "regression"):
            routes[route] = {**routes.get(route, {}), "neural_members": 8}
        tags.append("tabm")
    return routes, tags


def run_next_cpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """CPU-next: ``best_cpu`` plus the levers (``presets.NEXT_LEVERS``) and the network fix."""
    routes, tags = _next_routes(bundle, "core_v5_7")
    out = run_best_cpu({**bundle, "core_v5_7": routes})
    out["route"] = f"next({','.join(tags)}):" + out["route"]
    return out


def _kumo_member(bundle: dict[str, Any], gpu: dict[str, Any]) -> str:
    """A1: Kumo-Medium (falling back to Small in the lane) when the table has at most ``kumo_medium_rows`` rows and
    the guard's Small projection, doubled for Medium, fits the lane; else Small via the VRAM default."""
    from .guards import KUMO_BASE_S, KUMO_CELL_S, LANE_MARGIN
    n, p = len(bundle["train_targets"]), len(bundle["train_features"])
    budget = bundle.get("framework_budget_seconds")
    if not budget or n > bundle.get("kumo_medium_rows", 0):
        return "kumo"
    rows, cols = min(int(0.8 * n), gpu.get("gpu_context_rows") or 8000), min(p, gpu.get("gpu_max_features", 300))
    fits = KUMO_BASE_S + 2.0 * KUMO_CELL_S * rows * cols <= LANE_MARGIN * gpu.get("gpu_share", 0.6) * budget
    return "kumo:medium>kumo:small" if fits else "kumo"


def run_next_gpu(bundle: dict[str, Any]) -> dict[str, Any]:
    """G-next: ``best_gpu``'s lane rules (TabICL below ``small_tabicl_rows``, the row guard, the small-data guard)
    plus A1 (Kumo-Medium), P2 (GPU GBM members above ``gpu_gbm_rows``), the levers and the network fix."""
    routes, tags = _next_routes(bundle, "core_g1")
    gpu = dict(routes.get("gpu", {}))
    n = len(bundle["train_targets"])
    kumo = _kumo_member(bundle, gpu)
    members = [kumo if m == "kumo" else m for m in gpu.get("gpu_members", ["kumo"])]
    if kumo != "kumo":
        tags.append("kumo_medium")
    if n < bundle.get("small_tabicl_rows", 0):
        members.append("tabicl")
        tags.append("tabicl")
    if bundle.get("gpu_gbm_rows") and n > bundle["gpu_gbm_rows"]:
        members += ["xgb_gpu", "cat_gpu"]
        tags.append("gpu_gbm")
    gpu["gpu_members"] = members
    gpu, guard = _lane_guard(bundle, gpu)
    tags += [guard] if guard else []
    routes["gpu"] = gpu
    out = small_data_guard({**bundle, "core_g1": routes}, "core_g1", _run_gpu, "g1_1")
    out["route"] = f"next({','.join(tags)}):" + out["route"]
    return out


FIT_STATE_KEY = "_vixana_fit_state"  # P2: bundle key through which api.fit collects the fitted state
ARMS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {"best_gpu": run_best_gpu, "best_cpu": run_best_cpu,
                                                         "next_gpu": run_next_gpu, "next_cpu": run_next_cpu,
                                                         # stacking cycle round 1 (presets.STACK_ARMS): the frozen CPU
                                                         # arm's runner with the arm's lever options
                                                         "stack_r_cpu": run_best_cpu, "stack_l_cpu": run_best_cpu,
                                                         "stack_la_cpu": run_best_cpu,
                                                         # V6.0 (docs/research/vixana_core_v6_0_spec.md)
                                                         "v6_0_cpu_on": run_v6_cpu, "v6_0_cpu_off": run_v6_cpu,
                                                         "v6_0_gpu_on": run_v6_gpu, "v6_0_gpu_off": run_v6_gpu,
                                                         "v6_0_gpu_prior": run_v6_gpu}


def run_bundle(preset: str, bundle: dict[str, Any]) -> dict[str, Any]:
    """Run ``bundle`` (a research-harness bundle: task fields plus, optionally, option blocks) on ``preset``'s arm.
    The preset's option blocks fill in only the top-level keys the bundle does not carry; keys the bundle carries
    win whole (no deep merge), so a bundle built from ``final_eval_options.json`` runs exactly those options."""
    if preset not in ARMS:
        raise ValueError(f"unknown preset {preset!r}; expected one of {sorted(ARMS)}")
    normalise_task_type(bundle.get("task_type"))  # P2: BINARY / MULTICLASS / REGRESSION only, else ValueError
    return ARMS[preset]({**copy.deepcopy(PRESETS[preset]), **bundle})
