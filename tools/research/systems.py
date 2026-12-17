"""AutoML systems runnable inside the isolated research child.

Each system receives only outer-train features/targets and unlabeled outer-eval
features, and returns probability rows (in ``class_order``) or scalar rows.
Comparators optimise the same B0 objective (roc_auc / log_loss / mae) as Core.
"""

from __future__ import annotations

import time
from typing import Any, Callable


def run_vixana_core(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
    from backend.automl.v6.research_core import ResearchCoreRunner

    direction = MetricDirection.MAXIMIZE if bundle["metric_id"] == "roc_auc" else MetricDirection.MINIMIZE
    task_type = TaskType(bundle["task_type"])
    spec = TaskSpec(
        task_id=f"openml_task_{bundle['openml_task_id']}", task_type=task_type, target_column=bundle["target"],
        metric=MetricSpec(bundle["metric_id"], direction, bundle["metric_id"], bundle["metric_id"]),
        class_labels=tuple(bundle["class_order"]),
    )
    generator = None
    if bundle.get("core_v1_no_feature_search"):  # ablation: V1 with its K=8 feature search disabled
        from backend.automl.v6.v6_deterministic_feature_search import DeterministicFeatureProgramGeneratorV1

        class _NoPrograms(DeterministicFeatureProgramGeneratorV1):
            def generate_candidates(self, **kwargs: Any) -> Any:
                result = super().generate_candidates(**{**kwargs, "target_k": 0})
                return type(result)(programs=(), status="ABLATION_FEATURE_SEARCH_DISABLED",
                                    candidate_rejections=(), inspected_schema_digest=result.inspected_schema_digest,
                                    target_k=0)

        generator = _NoPrograms()
    runner = ResearchCoreRunner(seed=bundle["seed"], thread_limit=bundle["threads"], feature_generator=generator)
    result = runner.run(
        task_spec=spec, openml_task_id=bundle["openml_task_id"], dataset_digest=bundle["dataset_sha256"],
        train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v2(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v2 import CoreV2Config, run_core_v2

    cfg = CoreV2Config(**bundle.get("core_v2", {}))
    result = run_core_v2(
        config=cfg, task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"], feature_proposals=bundle.get("feature_proposals", ()),
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v3(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v3 import CoreV3Config, run_core_v3

    opts = dict(bundle.get("core_v3", {}))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v3(
        config=CoreV3Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v4(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v4 import CoreV4Config, run_core_v4

    opts = dict(bundle.get("core_v4", {}))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v4(
        config=CoreV4Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v5(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v5 import CoreV5Config, run_core_v5

    opts = dict(bundle.get("core_v5", {}))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v5(
        config=CoreV5Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v5_1(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v5_1 import CoreV51Config, run_core_v5_1

    opts = dict(bundle.get("core_v5_1", {}))
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v5_1(
        config=CoreV51Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v5_2(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v5_2 import CoreV52Config, run_core_v5_2

    opts = dict(bundle.get("core_v5_2", {}))
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:  # B: leave-one-dataset-out list on design data, else the final list
        from tools.research.portfolio import resolve
        opts["portfolio"] = resolve(opts.pop("portfolio_file"), bundle.get("openml_task_id"), opts.pop("lodo", False))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v5_2(
        config=CoreV52Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v5_3(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v5_3 import CoreV53Config, run_core_v5_3

    opts = dict(bundle.get("core_v5_3", {}))
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:  # B: leave-one-dataset-out list on design data, else the final list
        from tools.research.portfolio import resolve
        opts["portfolio"] = resolve(opts.pop("portfolio_file"), bundle.get("openml_task_id"), opts.pop("lodo", False))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v5_3(
        config=CoreV53Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v5_4(bundle: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    from backend.automl.v6.research_core_v5_4 import CoreV54Config, run_core_v5_4

    opts = dict(bundle.get("core_v5_4", {}))
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:  # B: leave-one-dataset-out list on design data, else the final list
        from tools.research.portfolio import resolve
        opts["portfolio"] = resolve(opts.pop("portfolio_file"), bundle.get("openml_task_id"), opts.pop("lodo", False))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core_v5_4(
        config=CoreV54Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    return out


def run_vixana_core_v5_5(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.5 routes by task: regression runs the V5.3 ``@max2`` path, classification the V5.5 core."""
    from dataclasses import asdict

    routes = bundle.get("core_v5_5", {})
    regression = bundle["task_type"] == "REGRESSION"
    if regression:
        from backend.automl.v6.research_core_v5_3 import CoreV53Config as Config, run_core_v5_3 as run_core
    else:
        from backend.automl.v6.research_core_v5_5 import CoreV55Config as Config, run_core_v5_5 as run_core
    opts = dict(routes.get("regression" if regression else "classification", {}))
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:
        from tools.research.portfolio import resolve
        opts["portfolio"] = resolve(opts.pop("portfolio_file"), bundle.get("openml_task_id"), opts.pop("lodo", False))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    result = run_core(
        config=Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    out["route"] = "regression:v5_3@max2" if regression else "classification:v5_5"
    return out


def _core_options(bundle: dict[str, Any], opts: dict[str, Any]) -> dict[str, Any]:
    opts = dict(opts)
    if "learners" in opts:
        opts["learners"] = tuple(opts["learners"])
    if "portfolio_file" in opts:
        from tools.research.portfolio import resolve
        opts["portfolio"] = resolve(opts.pop("portfolio_file"), bundle.get("openml_task_id"), opts.pop("lodo", False))
    if bundle.get("framework_budget_seconds") and "time_budget_seconds" not in opts:
        opts["time_budget_seconds"] = float(bundle["framework_budget_seconds"])
    return opts


def run_vixana_core_v5_5_1(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.5.1: V5.5 routing; classification runs the V5.5.1 core (TabICL robustness fixes R1-R4)."""
    from dataclasses import asdict

    routes = bundle.get("core_v5_5_1", {})
    regression = bundle["task_type"] == "REGRESSION"
    if regression:
        from backend.automl.v6.research_core_v5_3 import CoreV53Config as Config, run_core_v5_3 as run_core
    else:
        from backend.automl.v6.research_core_v5_5_1 import CoreV551Config as Config, run_core_v5_5_1 as run_core
    opts = _core_options(bundle, routes.get("regression" if regression else "classification", {}))
    result = run_core(
        config=Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=bundle["train_features"], train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=bundle["eval_features"],
        eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    out["route"] = "regression:v5_3@max2" if regression else "classification:v5_5_1"
    return out


def run_vixana_core_v5_7(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7: V5.6 table preparation (CPU; digit-string categories kept), then the V5.5.1 routing and cores.
    Preparation time is taken out of the core's budget; ``prep_regression`` overrides ``prep`` for regression."""
    import time

    from backend.automl.v6.research_prep_v5_6 import PrepV56

    routes = bundle.get("core_v5_7", {})
    start = time.perf_counter()
    options = {**routes.get("prep", {}), **(routes.get("prep_regression", {}) if bundle["task_type"] == "REGRESSION" else {})}
    prep = PrepV56(bundle["task_type"], tuple(bundle["class_order"]), bundle["seed"], **options)
    train = prep.fit_transform(bundle["train_features"], bundle["train_targets"])
    evals = prep.transform(bundle["eval_features"])
    prep_seconds = time.perf_counter() - start
    budget = bundle.get("framework_budget_seconds")
    inner = {**bundle, "train_features": train, "eval_features": evals, "core_v5_5_1": routes,
             "framework_budget_seconds": max(0.5 * budget, budget - prep_seconds) if budget else budget}
    if bundle["task_type"] == "REGRESSION":  # the V5.3 code V5.5.1 runs, plus the V5.7 regression options
        from dataclasses import asdict

        from backend.automl.v6.research_core_v5_7 import CoreV57Config, run_core_v5_7
        result = run_core_v5_7(
            config=CoreV57Config(**_core_options(inner, routes.get("regression", {}))), task_type=bundle["task_type"],
            metric_id=bundle["metric_id"], class_order=bundle["class_order"],
            positive_class=bundle.get("positive_class"), seed=bundle["seed"], threads=bundle["threads"],
            train_features=train, train_targets=bundle["train_targets"], train_row_ids=bundle["train_row_ids"],
            eval_features=evals, eval_row_ids=bundle["eval_row_ids"])
        out = asdict(result)
        out["predictions"] = out.pop("eval_predictions")
        out["route"] = "regression:v5_7"
    else:
        out = run_vixana_core_v5_5_1(inner)
        out["route"] = "v5_7:" + out["route"]
    out["prep_report"], out["prep_seconds"] = prep.report, prep_seconds
    return out


def run_vixana_core_v5_7_1(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7.1: V5.7 plus a small-data guard for classification (owner report 2026-11-03: Iris, 40 training rows,
    V5.7 last on log loss). Below ``small_rows`` training rows the out-of-fold predictions are too few to fit a
    temperature (a perfect CV drives it to 0.25 and sharpens every probability), so calibration is off and the
    probabilities are shrunk towards the training class frequencies with ``small_prior`` pseudo-rows:
    p = (n p + s pi) / (n + s). At ``small_rows`` rows or more the run is V5.7's, unchanged."""
    import numpy as np

    n = len(bundle["train_targets"])
    if bundle["task_type"] == "REGRESSION" or n >= bundle.get("small_rows", 400):
        out = run_vixana_core_v5_7(bundle)
        out["route"] = "v5_7_1:" + out["route"]
        return out
    routes = dict(bundle.get("core_v5_7", {}))
    routes["classification"] = {**routes.get("classification", {}), "calibrate": False, "member_temperature": False}
    out = run_vixana_core_v5_7({**bundle, "core_v5_7": routes})
    s = float(bundle.get("small_prior", 1.0))
    if s > 0 and out.get("predictions"):
        order = list(bundle["class_order"])
        y = np.array([order.index(str(v)) if str(v) in order else order.index(v) for v in bundle["train_targets"]])
        pi = np.bincount(y, minlength=len(order)) / n
        p = np.asarray(out["predictions"], dtype=float)
        if p.ndim == 2 and p.shape[1] == len(order):
            out["predictions"] = ((n * p + s * pi) / (n + s)).tolist()
    out["route"] = f"v5_7_1:small(n={n},prior={s:g}):" + out["route"]
    return out


def run_vixana_g1(bundle: dict[str, Any]) -> dict[str, Any]:
    """G1 (``docs/research/gpu_tier_g1_plan.md``): V5.7's preparation and routing with the G1 cores, which add the
    GPU lane. ``core_g1`` holds V5.7's option blocks plus ``gpu`` (G1 options shared by both routes)."""
    import time
    from dataclasses import asdict

    from backend.automl.v6.research_prep_v5_6 import PrepV56

    routes = bundle.get("core_g1", {})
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
        from backend.automl.v6.research_core_g1_regression import CoreG1RegressionConfig as Config
        from backend.automl.v6.research_core_g1_regression import run_core_g1_regression as run_core
    else:
        from backend.automl.v6.research_core_g1_classification import CoreG1ClassificationConfig as Config
        from backend.automl.v6.research_core_g1_classification import run_core_g1_classification as run_core
    opts = _core_options(inner, {**routes.get("regression" if regression else "classification", {}),
                                 **routes.get("gpu", {})})
    for key in ("gpu_members", "learners"):  # JSON lists -> the config's tuples
        if key in opts:
            opts[key] = tuple(opts[key])
    result = run_core(
        config=Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=train, train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=evals, eval_row_ids=bundle["eval_row_ids"])
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    out["route"] = "g1:" + ("regression:v5_7" if regression else "classification:v5_5_1")
    out["prep_report"], out["prep_seconds"] = prep.report, prep_seconds
    return out


def run_vixana_g1_1(bundle: dict[str, Any]) -> dict[str, Any]:
    """G1.1: G1 (Kumo) plus V5.7.1's small-data guard, exactly as ``run_vixana_core_v5_7_1`` applies it: for
    classification with fewer than ``small_rows`` training rows, calibration and member temperature off, then
    p = (n p + s pi) / (n + s). Otherwise G1 unchanged."""
    import numpy as np

    n = len(bundle["train_targets"])
    if bundle["task_type"] == "REGRESSION" or n >= bundle.get("small_rows", 400):
        out = run_vixana_g1(bundle)
        out["route"] = "g1_1:" + out["route"]
        return out
    routes = dict(bundle.get("core_g1", {}))
    routes["classification"] = {**routes.get("classification", {}), "calibrate": False, "member_temperature": False}
    out = run_vixana_g1({**bundle, "core_g1": routes})
    s = float(bundle.get("small_prior", 1.0))
    if s > 0 and out.get("predictions"):
        order = list(bundle["class_order"])
        y = np.array([order.index(str(v)) if str(v) in order else order.index(v) for v in bundle["train_targets"]])
        pi = np.bincount(y, minlength=len(order)) / n
        p = np.asarray(out["predictions"], dtype=float)
        if p.ndim == 2 and p.shape[1] == len(order):
            out["predictions"] = ((n * p + s * pi) / (n + s)).tolist()
    out["route"] = f"g1_1:small(n={n},prior={s:g}):" + out["route"]
    return out


def _scaled_batch_mlp():
    """V5.7.2 neural fix (vs_autogluon_v1 Stage S loss review): the frozen MLP trains in batches of 256, so below
    256 training rows it takes one optimiser step per epoch and early stopping ends it after ~10 steps. This
    subclass sets the batch at fit time to about 16 steps per epoch (16 to 256 rows); at 4,096+ fitted rows it is
    256, the frozen value. An explicit batch (``NN_HOLDOUT_PARAMS``) is kept. Used as a scope; the frozen sources
    are not edited."""
    from contextlib import contextmanager

    from backend.automl.v6 import research_core_v5_5_1 as c551
    from backend.automl.v6 import research_core_v5_7 as c57

    def subclass(base: type) -> type:
        class ScaledBatchMLP(base):
            def fit(self, X: Any, y: Any, stop_at: float, early: bool) -> int:
                if self.batch == 256:
                    rows = int(len(y) * (0.9 if early and self.epochs is None else 1.0))
                    self.batch = int(min(256, max(16, rows // 16)))
                return super().fit(X, y, stop_at, early)
        return ScaledBatchMLP

    @contextmanager
    def scope():
        saved = {m: m._TorchMLP for m in (c551, c57)}
        try:
            for m, base in saved.items():
                m._TorchMLP = subclass(base)
            yield
        finally:
            for m, base in saved.items():
                m._TorchMLP = base
    return scope()


def _v5_7_2_routes(bundle: dict[str, Any], key: str) -> dict[str, Any]:
    """Below ``nn_tabm_rows`` training rows the CV'd network is the TabM-style one (``neural_members`` 8, RealMLP
    preprocessing), in both routes; above it the frozen plain MLP. The batch fix applies at every size."""
    routes = dict(bundle.get(key, {}))
    if len(bundle["train_targets"]) < bundle.get("nn_tabm_rows", 5000):
        for route in ("classification", "regression"):
            routes[route] = {**routes.get(route, {}), "neural_members": int(bundle.get("nn_members", 8))}
    return routes


def run_vixana_core_v5_7_2(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7.2: V5.7.1 plus the neural fix of the Stage S loss review (scaled batch; TabM-style net on small
    tables). Everything else is V5.7.1, including the small-data guard."""
    with _scaled_batch_mlp():
        out = run_vixana_core_v5_7_1({**bundle, "core_v5_7": _v5_7_2_routes(bundle, "core_v5_7")})
    n = len(bundle["train_targets"])
    out["route"] = f"v5_7_2:nn({'tabm' if n < bundle.get('nn_tabm_rows', 5000) else 'mlp'}):" + out["route"]
    return out


KUMO_BASE_S, KUMO_CELL_S, LANE_MARGIN = 30.0, 1.8e-4, 0.9  # GTX 1650, Kumo small, 5 folds + full: s ≈ 30 + 1.8e-4·rows·cols


def _lane_guard(bundle: dict[str, Any], gpu: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """G1.2 wide-table guard (vs_autogluon_v1 Stage M, USPS): the lane must finish inside its share of the budget,
    else it runs to the deadline, fails, and takes CPU from the core the whole time. The Kumo time is projected
    from the vs_autogluon_v1 S/M lane timings (``KUMO_*``; Speech, 2,653 × 300, did not finish in 180 s while
    mtp, 3,560 × 202, took 162 s); when it passes ``LANE_MARGIN`` of the lane's seconds, ``rows``
    cuts the context and ``features`` cuts the columns (LightGBM gain, as above 300) until it fits."""
    mode = bundle.get("lane_guard")
    budget = bundle.get("framework_budget_seconds")
    if not mode or not budget:
        return gpu, ""
    n, p = len(bundle["train_targets"]), len(bundle["train_features"])
    rows, cols = min(int(0.8 * n), gpu.get("gpu_context_rows") or 8000), min(p, gpu.get("gpu_max_features", 300))
    room = LANE_MARGIN * gpu.get("gpu_share", 0.6) * budget - KUMO_BASE_S
    if KUMO_BASE_S + KUMO_CELL_S * rows * cols <= room + KUMO_BASE_S:
        return gpu, ""
    if mode == "rows":
        cut = max(500, int(room / (KUMO_CELL_S * cols)))
        return {**gpu, "gpu_context_rows": cut}, f"guard(rows {rows}->{cut})"
    cut = max(20, int(room / (KUMO_CELL_S * rows)))
    return {**gpu, "gpu_max_features": cut}, f"guard(cols {cols}->{cut})"


def run_vixana_g1_2(bundle: dict[str, Any]) -> dict[str, Any]:
    """G1.2 candidate: G1.1 plus the fixes of the vs_autogluon_v1 S/M loss reviews, each switchable for the
    development ablation: ``nn_fix`` (V5.7.2's scaled batch and TabM-style net), ``lane_guard`` (``rows`` or
    ``features``, see ``_lane_guard``) and ``small_tabicl_rows`` (TabICLv2 joins Kumo in the lane below that many
    training rows)."""
    from contextlib import nullcontext

    routes = _v5_7_2_routes(bundle, "core_g1") if bundle.get("nn_fix") else dict(bundle.get("core_g1", {}))
    gpu, tags = dict(routes.get("gpu", {})), []
    if len(bundle["train_targets"]) < bundle.get("small_tabicl_rows", 0):
        gpu["gpu_members"] = list(gpu.get("gpu_members", ["kumo"])) + ["tabicl"]
        tags.append("tabicl")
    gpu, guard = _lane_guard(bundle, gpu)
    tags += [guard] if guard else []
    routes["gpu"] = gpu
    with _scaled_batch_mlp() if bundle.get("nn_fix") else nullcontext():
        out = run_vixana_g1_1({**bundle, "core_g1": routes})
    out["route"] = f"g1_2({','.join(tags + (['nn'] if bundle.get('nn_fix') else []))}):" + out["route"]
    return out


def run_vixana_core_v5_7_3(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7.3 candidate (Stage S loss review, cause T5): on classification tables below ``icl_oof_rows`` training
    rows, CPU TabICLv2 predicts out-of-fold on the core's CV folds (``research_cpu_icl_lane``) and joins selection
    and stacking as a member, in place of V5.5.1's holdout blend. It runs through the G1 classification core with
    the CPU lane swapped in for the GPU lane (``icl_share`` of the budget, before the CPU candidates). Larger tables
    and regression are V5.7.1 unchanged. ``repeat_cv`` options pass through as in V5.7.1's option blocks.
    ``icl_bag_test`` (cause T7): the test prediction averages TabICL's fold-context predictions, as its OOF rows had."""
    import json
    from contextlib import contextmanager

    n = len(bundle["train_targets"])
    if bundle["task_type"] == "REGRESSION" or n >= bundle.get("icl_oof_rows", 1000):
        out = run_vixana_core_v5_7_1(bundle)
        out["route"] = "v5_7_3:" + out["route"]
        return out
    from backend.automl.v6 import research_core_g1_classification as g1c
    from backend.automl.v6.research_cpu_icl_lane import CpuIclLane

    lane = type("BaggedCpuIclLane", (CpuIclLane,), {"BAG_TEST": True}) if bundle.get("icl_bag_test") else CpuIclLane

    @contextmanager
    def cpu_lane():
        saved = g1c.GpuLane
        g1c.GpuLane = lane
        try:
            yield
        finally:
            g1c.GpuLane = saved

    routes = json.loads(json.dumps(bundle.get("core_v5_7", {})))
    routes["classification"] = {**routes.get("classification", {}), "icl": False}
    routes["gpu"] = {"gpu_members": ["tabicl_cpu"], "gpu_share": float(bundle.get("icl_share", 0.3))}
    with cpu_lane():
        out = run_vixana_g1_1({**bundle, "core_g1": routes})
    out["route"] = "v5_7_3:icl_oof:" + out["route"]
    return out


def _bagged_selection(rows_below: int, bags: int = 20):
    """Cause T6 (vs_autogluon_v1 heart-c case study): on very small tables Caruana selection fits the noise of the
    out-of-fold rows (heart-c fold 0: CV 0.938, test 0.889). Below ``rows_below`` selection rows this scope runs
    Caruana on ``bags`` bootstrap samples of those rows and averages the weights (bagged ensemble selection, Caruana
    et al. 2006); the reported score is the averaged ensemble on all rows. Patched into the cores that import
    ``_caruana``; the frozen sources are not edited."""
    from contextlib import contextmanager

    import numpy as np

    from backend.automl.v6 import research_core_g1_classification as g1c
    from backend.automl.v6 import research_core_g1_regression as g1r
    from backend.automl.v6 import research_core_v5_5_1 as c551
    from backend.automl.v6 import research_core_v5_7 as c57

    mods = [m for m in (g1c, g1r, c551, c57) if hasattr(m, "_caruana")]
    base = mods[0]._caruana

    def bagged(preds, y, metric, rounds):
        if len(y) >= rows_below:
            return base(preds, y, metric, rounds)
        rng = np.random.default_rng(len(y))
        acc: dict[str, float] = {}
        for _ in range(bags):
            j = rng.integers(0, len(y), len(y))
            if not metric.higher or len(np.unique(y[j])) > 1:
                w, _ = base({n: p[j] for n, p in preds.items()}, y[j], metric, rounds)
                for n, v in w.items():
                    acc[n] = acc.get(n, 0.0) + v
        if not acc:
            return base(preds, y, metric, rounds)
        total = sum(acc.values())
        weights = {n: v / total for n, v in acc.items()}
        return weights, float(metric(y, sum(w * preds[n] for n, w in weights.items())))

    @contextmanager
    def scope():
        saved = {m: m._caruana for m in mods}
        try:
            for m in mods:
                m._caruana = bagged
            yield
        finally:
            for m, f in saved.items():
                m._caruana = f
    return scope()


def run_vixana_core_v5_7_4(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7.4 candidate: V5.7.3 with bagged ensemble selection below ``bag_select_rows`` training rows (cause T6)."""
    with _bagged_selection(int(bundle.get("bag_select_rows", 1000))):
        out = run_vixana_core_v5_7_3(bundle)
    out["route"] = "v5_7_4:" + out["route"]
    return out


def run_vixana_g1_3(bundle: dict[str, Any]) -> dict[str, Any]:
    """G1.3 candidate: G1.2 (``small_tabicl_rows`` puts TabICLv2 in the GPU lane) with bagged ensemble selection
    below ``bag_select_rows`` training rows (cause T6, as V5.7.4)."""
    with _bagged_selection(int(bundle.get("bag_select_rows", 1000))):
        out = run_vixana_g1_2(bundle)
    out["route"] = "g1_3:" + out["route"]
    return out


def _with_units(bundle: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Cause T10 (Stage L loss review): numbers with units, numeric ranges and JSON lists stored as text are
    rewritten before V5.6's preparation (``research_prep_units``; plans fitted on the training rows only)."""
    from backend.automl.v6.research_prep_units import UnitPrep
    u = UnitPrep().fit(bundle["train_features"])
    if not u.plan:
        return bundle, {}
    return {**bundle, "train_features": u.transform(bundle["train_features"]),
            "eval_features": u.transform(bundle["eval_features"])}, u.report()


def run_vixana_core_v5_7_5(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7.5 candidate: V5.7.3 after the T10 numbers-in-text step."""
    inner, rep = _with_units(bundle)
    out = run_vixana_core_v5_7_3(inner)
    out["route"] = "v5_7_5" + (f"(units {sum(map(len, rep.values()))})" if rep else "") + ":" + out["route"]
    return out


def _regression_et_defaults():
    """Cause T11 (Stage L loss review, ae_price; et_dev_v1.json): regression ExtraTrees with sklearn's defaults
    (max_features 1.0, min_samples_leaf 1) in place of the frozen 0.5 / 2. Dev suite: 5 of 5 regression datasets
    better, median +7.75%; classification is unchanged (min_samples_leaf 1 ruins log loss there). A scope over the
    modules whose ``build_estimator`` calls ``_estimator``; the frozen sources are not edited."""
    from contextlib import contextmanager

    from backend.automl.v6 import research_core_v5 as c5
    from backend.automl.v6 import research_core_v5_3 as c53
    from backend.automl.v6 import research_core_v5_5_1 as c551
    from backend.automl.v6 import research_core_v5_7 as c57

    mods = (c5, c53, c551, c57)
    base = c5._estimator

    def estimator(learner, task_type, *a, **kw):
        est = base(learner, task_type, *a, **kw)
        if learner == "extra_trees" and task_type == "REGRESSION":
            est.set_params(max_features=1.0, min_samples_leaf=1)
        return est

    @contextmanager
    def scope():
        saved = {m: m._estimator for m in mods}
        try:
            for m in mods:
                m._estimator = estimator
            yield
        finally:
            for m, f in saved.items():
                m._estimator = f
    return scope()


def run_vixana_core_v5_7_6(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.7.6 candidate: V5.7.5 (T10 numbers in text) with regression ExtraTrees at sklearn's defaults (T11)."""
    with _regression_et_defaults():
        out = run_vixana_core_v5_7_5(bundle)
    out["route"] = "v5_7_6:" + out["route"]
    return out


FE_ITEM = {"name": "lightgbm#fe", "family": "lgbfe", "params": {}, "screen": True}
FE_MAX_FEATURES = 30


class FeLightGBM:
    """Cause T9 candidate ``lightgbm#fe``: the core's own LightGBM plus a ``research_fe.FeatureGen`` fitted on the
    rows of each fit (screen, each CV fold, refit) and applied to that fit's held-out and eval rows."""

    def __init__(self, inner: Any):
        self.inner, self.fe = inner, None


def _fe_candidate(n_features: int):
    """Cause T9 (Stage L loss review; design agreed with the reviewer session): one extra candidate ``lightgbm#fe``
    for tables with at most ``FE_MAX_FEATURES`` features; every other member is untouched and selection decides. A
    scope over ``tools.research.portfolio.resolve`` (adds the item) and over ``_plumb`` / ``build_estimator`` /
    ``_fit3`` / ``_pred3`` in every core module that has them (dispatch on the estimator's type); the frozen sources
    are not edited."""
    from contextlib import contextmanager

    from backend.automl.v6 import research_core_g1_classification as g1c
    from backend.automl.v6 import research_core_g1_regression as g1r
    from backend.automl.v6 import research_core_v5_3 as c53
    from backend.automl.v6 import research_core_v5_5_1 as c551
    from backend.automl.v6 import research_core_v5_7 as c57
    from backend.automl.v6.research_fe import FeatureGen
    from tools.research import portfolio

    mods = (c53, c551, c57, g1c, g1r)
    saved = {(m, a): getattr(m, a) for m in mods for a in ("_plumb", "build_estimator", "_fit3", "_pred3")}
    resolve = portfolio.resolve

    def wrap(m):
        plumb, build, fit3, pred3 = (saved[(m, a)] for a in ("_plumb", "build_estimator", "_fit3", "_pred3"))

        def _plumb(family):
            return "lightgbm" if family == "lgbfe" else plumb(family)

        def build_estimator(family, params, *a, **kw):
            return FeLightGBM(build("lightgbm", params, *a, **kw)) if family == "lgbfe" else build(family, params, *a, **kw)

        def _fit3(family, est, X, *a, **kw):
            if isinstance(est, FeLightGBM):
                est.fe = FeatureGen().fit(X)
                return fit3(family, est.inner, est.fe.transform(X), *a, **kw)
            return fit3(family, est, X, *a, **kw)

        def _pred3(family, est, X, *a, **kw):
            if isinstance(est, FeLightGBM):
                return pred3(family, est.inner, est.fe.transform(X), *a, **kw)
            return pred3(family, est, X, *a, **kw)
        return {"_plumb": _plumb, "build_estimator": build_estimator, "_fit3": _fit3, "_pred3": _pred3}

    def resolve_fe(*a, **kw):
        return tuple(resolve(*a, **kw)) + (dict(FE_ITEM),)

    @contextmanager
    def scope():
        if n_features > FE_MAX_FEATURES:
            yield
            return
        try:
            for m in mods:
                for a, f in wrap(m).items():
                    setattr(m, a, f)
            portfolio.resolve = resolve_fe
            yield
        finally:
            for (m, a), f in saved.items():
                setattr(m, a, f)
            portfolio.resolve = resolve
    return scope()


def _has_text(features: Mapping[str, Sequence[Any]], numtext_min_unique: int = 10) -> bool:
    """V5.6 preparation's text rule on the training rows (``research_prep_v5_6.PrepV56.fit_transform``): a string
    column that is not numeric text or dates, with unique share above TEXT_UNIQUE and at least TEXT_WORDS words on
    average. Used to keep ``lightgbm#fe`` to narrow tables without text, as pre-registered."""
    import numpy as np

    from backend.automl.v6 import research_prep_v5_6 as p6
    for col in features.values():
        strs = p6._strings(list(col))
        if not strs:
            continue
        parsed = [p6._num(v) for v in strs]
        formatted = any(ch in v for v in strs[:2000] for ch in ",%$€£¥(.")
        if sum(x is not None for x in parsed) >= p6.PARSE_SHARE * len(strs) and (
                formatted or len(set(strs)) > numtext_min_unique):
            continue
        if any(p6._dates(strs[:2000], dayfirst, True).notna().mean() >= p6.PARSE_SHARE for dayfirst in (False, True)):
            continue
        uniq = len(set(strs)) / max(1, len(strs))
        if uniq > p6.TEXT_UNIQUE and float(np.mean([len(v.split()) for v in strs])) >= p6.TEXT_WORDS:
            return True
    return False


def run_vixana_core_v5_8(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.8 candidate line: V5.7.1 plus the Stage L loss-review fixes, each switched by a flag so each can pass its
    own system-level check (``pre_xl_fix_plan.md``): ``icl_oof`` (V5.7.3's CPU TabICL out-of-fold lane, log loss only
    when ``icl_logloss_only``), ``units`` (T10), ``et_defaults`` (T11), ``fe`` (T9 ``lightgbm#fe``)."""
    from contextlib import ExitStack

    tags, inner = [], bundle
    with ExitStack() as stack:
        if bundle.get("units"):
            inner, rep = _with_units(inner)
            tags += ["units"] if rep else []
        if bundle.get("et_defaults"):
            stack.enter_context(_regression_et_defaults())
            tags.append("et")
        if bundle.get("fe"):  # pre-registered trigger: <= 30 features and no text column (prep's text rule)
            n_feat = len(inner["train_features"]) if not _has_text(inner["train_features"]) else FE_MAX_FEATURES + 1
            stack.enter_context(_fe_candidate(n_feat))
            tags += ["fe"] if n_feat <= FE_MAX_FEATURES else []
        icl = bundle.get("icl_oof") and not (bundle.get("icl_logloss_only") and bundle["metric_id"] != "log_loss")
        out = run_vixana_core_v5_7_3(inner) if icl else run_vixana_core_v5_7_1(inner)
    out["route"] = f"v5_8({','.join(tags + (['icl'] if icl else []))}):" + out["route"]
    return out


def _subsample_folds(n_full: int, rows: int, seed: int):
    """T12 arm (d): the core's CV folds (``splitter.split(np.zeros(n), y)`` on its full training size) are drawn from a
    seeded (stratified) subsample of ``rows`` rows only, so screening, out-of-fold scores, Caruana selection and the l2
    stack use the subsample while the core's own refit trains the selected level-1 members on all rows. Any other
    split (target encoding on fold rows, text preparation on at most 10,000 rows) has another length and passes
    through. The GPU lane receives the same folds from the core. A scope over ``sklearn.model_selection``."""
    from contextlib import contextmanager

    import numpy as np
    import sklearn.model_selection as ms

    base = {"KFold": ms.KFold, "StratifiedKFold": ms.StratifiedKFold}
    stats = {"intercepted_splits": 0}

    def wrap(cls):
        class Sub(cls):
            def split(self, X, y=None, groups=None):
                if not (isinstance(X, np.ndarray) and X.ndim == 1 and len(X) == n_full and n_full > rows):
                    yield from super().split(X, y, groups)
                    return
                stats["intercepted_splits"] += 1
                if cls is base["StratifiedKFold"]:
                    sub, _ = ms.train_test_split(np.arange(n_full), train_size=rows, random_state=seed % (2**31),
                                                 stratify=y)
                else:
                    sub = np.random.default_rng(seed).choice(n_full, rows, replace=False)
                sub = np.sort(sub)
                for tr, va in super().split(np.zeros(len(sub)), None if y is None else np.asarray(y)[sub], groups):
                    yield sub[tr], sub[va]
        return Sub

    @contextmanager
    def scope():
        try:
            for name, cls in base.items():
                setattr(ms, name, wrap(cls))
            yield stats
        finally:
            for name, cls in base.items():
                setattr(ms, name, cls)
    return scope()


def _subsample_refit_guard(n_full: int, rows: int, deadline: float):
    """T12 arm (d), reviewer round on the arm code: a refit on all rows (``_fit3(..., early=False)`` on ``n_full``
    rows) is refused, so the core keeps that member's bagged fold models (its own ``except`` path), when (1) the
    member is a stacker (``__stack_`` / ``__l1_`` input columns: their out-of-fold inputs exist only on the
    subsample rows), or (2) its projected time, the member's measured fold fits scaled by the row ratio, would end
    past ``deadline``. Iterations are left as the core sets them (a known underfit risk). Scope over ``_fit3`` in every
    core module; counts are returned for the run's notes."""
    from contextlib import contextmanager

    from backend.automl.v6 import research_core_g1_classification as g1c
    from backend.automl.v6 import research_core_g1_regression as g1r
    from backend.automl.v6 import research_core_v5_3 as c53
    from backend.automl.v6 import research_core_v5_5_1 as c551
    from backend.automl.v6 import research_core_v5_7 as c57

    mods = (c53, c551, c57, g1c, g1r)
    saved = {m: m._fit3 for m in mods}
    stats = {"refit": 0, "fallback_stacked": 0, "fallback_time": 0, "fold_fits": 0}
    fold_time: dict[str, list[float]] = {}

    def key(family, est):
        return f"{family}:{type(est).__name__}:{sorted((k, str(v)) for k, v in est.get_params().items())}" \
            if hasattr(est, "get_params") else f"{family}:{type(est).__name__}"

    def wrap(fit3):
        def _fit3(family, est, X, y, seed, early, stop_at):
            import time as _t
            n = len(X)
            if not early and n == n_full:
                if any(str(c).startswith(("__stack_", "__l1_")) for c in getattr(X, "columns", [])):
                    stats["fallback_stacked"] += 1
                    raise RuntimeError("t12(d): stacked member keeps its bagged fold models")
                times = fold_time.get(key(family, est))
                if times:
                    projected = (sum(times) / len(times)) * n_full / max(1.0, rows * 2 / 3)
                    if _t.perf_counter() + projected > deadline:
                        stats["fallback_time"] += 1
                        raise RuntimeError(f"t12(d): refit projected {projected:.0f}s past the deadline")
                out = fit3(family, est, X, y, seed, early, stop_at)
                stats["refit"] += 1
                return out
            if any(str(c).startswith(("__stack_", "__l1_")) for c in getattr(X, "columns", [])):
                stats["stacked_fit_rows_max"] = max(stats.get("stacked_fit_rows_max", 0), n)
                if n > rows:  # unit check: a stacker never trains on rows outside the subsample
                    stats["stacked_fit_outside_subsample"] = stats.get("stacked_fit_outside_subsample", 0) + 1
            t0 = _t.perf_counter()
            out = fit3(family, est, X, y, seed, early, stop_at)
            if n < n_full:
                stats["fold_fits"] += 1
                fold_time.setdefault(key(family, est), []).append(_t.perf_counter() - t0)
            return out
        return _fit3

    @contextmanager
    def scope():
        try:
            for m in mods:
                m._fit3 = wrap(saved[m])
            yield stats
        finally:
            for m, f in saved.items():
                m._fit3 = f
    return scope()


def _t12_routes(routes: dict[str, Any], arm: str) -> dict[str, Any]:
    import json
    out = json.loads(json.dumps(routes))
    for key in ("classification", "regression"):
        block = out.setdefault(key, {})
        if arm in ("b", "c", "d"):
            block["focus_cv_max_rows"] = 10**9  # CV (3 folds above 5,000 rows) at any size
        if arm == "c":  # fold models are the final predictor, no refit (V5.5.1 classification: bag_only;
            block["bag_only" if key == "classification" else "refit"] = key == "classification"  # V5.7 regression: refit off)
        if arm == "d" and key == "classification":  # (d) refits the selected level-1 members on all rows: the frozen
            block["bag_only"] = False  # classification route bags (bag_only), which would make (d) a copy of (c)
    return out


def _cpu_kumo_scope():
    """C3k: the G1 cores build ``CpuKumoLane`` in place of ``GpuLane`` (frozen cores untouched; parent process only,
    the lane's own worker lives in ``research_cpu_kumo_lane``)."""
    from contextlib import contextmanager

    from backend.automl.v6 import research_core_g1_classification as g1c
    from backend.automl.v6 import research_core_g1_regression as g1r
    from backend.automl.v6.research_cpu_kumo_lane import CpuKumoLane

    @contextmanager
    def scope():
        saved = {m: m.GpuLane for m in (g1c, g1r)}
        try:
            for m in saved:
                m.GpuLane = CpuKumoLane
            yield
        finally:
            for m, cls in saved.items():
                m.GpuLane = cls
    return scope()


def _cpu_lane_guard(bundle: dict[str, Any], lane: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """C3k lane guard from probe 1 (Kumo small on CPU, 1 estimator; 5 OOF folds + the test call ~ 6 calls):
    lane seconds ~ ``cpu_kumo_base_s`` + ``cpu_kumo_k`` * rows^2 * (cols/10)^``cpu_kumo_col_exp``, times
    ``cpu_kumo_contention`` because the lane shares the cell's CPUs with the core. The context (rows) is the largest
    that fits ``LANE_MARGIN`` of the lane's share of the budget, capped by ``gpu_context_rows``; when the fit is
    below both ``cpu_kumo_min_rows`` and the table's own context the lane is off for the table (the core alone, i.e. V5.7.1)."""
    import math
    budget = bundle.get("framework_budget_seconds")
    if not budget:
        return lane, ""
    base, k = float(bundle["cpu_kumo_base_s"]), float(bundle["cpu_kumo_k"])
    exp, cont = float(bundle["cpu_kumo_col_exp"]), float(bundle["cpu_kumo_contention"])
    n, p = len(bundle["train_targets"]), len(bundle["train_features"])
    cols = min(p, lane.get("gpu_max_features", 300))
    cap = min(int(0.8 * n), int(lane.get("gpu_context_rows") or 4000))
    room = LANE_MARGIN * lane.get("gpu_share", 0.6) * budget / cont - base
    fit = int(math.sqrt(room / (k * (max(cols, 1) / 10) ** exp))) if room > 0 else 0
    rows = min(cap, fit)
    if fit < min(cap, int(bundle.get("cpu_kumo_min_rows", 500))):  # small tables keep the lane
        return {**lane, "gpu_members": []}, f"lane_off(fit {fit} rows at {cols} cols)"
    return {**lane, "gpu_context_rows": rows}, (f"guard(rows {cap}->{rows})" if rows < cap else "")


def run_vixana_core_v5_7_1k(bundle: dict[str, Any]) -> dict[str, Any]:
    """C3k (CPU plan 2026-11-14): V5.7.1 plus Kumo-Tabular small as a CPU lane member, the G-final mechanism on the
    CPU. Same routing as G1.1 (V5.7.1's small-data guard) on the G1 cores; ``core_g1`` holds V5.7.1's own option
    blocks (CPU TabICL blend kept) plus ``gpu`` (lane options). The lane runs beside the core in its own process
    with ``CpuKumoLane.lane_threads`` torch threads; ``_cpu_lane_guard`` fits its context to the budget or turns it
    off. Runs in the GPU venv (``sdm``) with CUDA hidden."""
    import os

    os.environ["CUDA_VISIBLE_DEVICES"] = ""  # CPU version: before any CUDA init; the spawned lane inherits it
    import torch
    if torch.cuda.is_initialized():
        raise RuntimeError("C3k must run without CUDA, but CUDA was initialised before the arm started")
    from backend.automl.v6.research_cpu_kumo_lane import CpuKumoLane

    routes = dict(bundle.get("core_g1", {}))
    lane, tag = _cpu_lane_guard(bundle, dict(routes.get("gpu", {})))
    routes["gpu"] = lane
    CpuKumoLane.lane_threads = int(bundle.get("lane_threads", 1))
    with _cpu_kumo_scope():
        out = run_vixana_g1_1({**bundle, "core_g1": routes})
    out["route"] = f"v5_7_1k({tag or 'lane'}):" + out["route"]
    return out


def run_vixana_t12(bundle: dict[str, Any]) -> dict[str, Any]:
    """T12 forced arms (pre_xl_fix_plan.md; above 30,000 training rows today's core uses one 80/20 holdout):
    (a) holdout (today); (b) 3-fold CV on all rows + l2 stack; (c) 3-fold CV on a seeded (stratified) subsample of
    ``t12_rows`` rows, fold models bagged as the final predictor; (d) 3-fold CV on that subsample for screening,
    Caruana weights and the l2 stack, then the core's refit of the selected level-1 members on all rows. Base: the
    CPU core (``t12_base`` "cpu", V5.7.1, identical to V5.7.3 at these sizes) or the G1 line ("gpu", G1.2), whose
    lane receives the arm's rows and folds."""
    from contextlib import nullcontext

    arm, rows, gpu = bundle.get("t12_arm", "a"), int(bundle.get("t12_rows", 50000)), bundle.get("t12_base") == "gpu"
    key = "core_g1" if gpu else "core_v5_7"
    inner = {**bundle, key: _t12_routes(bundle.get(key, {}), arm)}
    n = len(bundle["train_targets"])
    if arm == "c" and n > rows:
        from sklearn.model_selection import train_test_split
        import numpy as np
        idx = np.arange(n)
        strat = None if bundle["task_type"] == "REGRESSION" else [str(v) for v in bundle["train_targets"]]
        keep = np.sort(train_test_split(idx, train_size=rows, random_state=bundle["seed"] % (2**31), stratify=strat)[0])
        inner.update(train_features={c: [v[i] for i in keep] for c, v in bundle["train_features"].items()},
                     train_targets=[bundle["train_targets"][i] for i in keep],
                     train_row_ids=[bundle["train_row_ids"][i] for i in keep])
    import time
    from contextlib import ExitStack
    budget = float(bundle.get("framework_budget_seconds") or 0)
    deadline = time.perf_counter() + budget * float(inner[key].get("regression", {}).get("soft_budget_factor", 1.2)) \
        if budget else float("inf")
    with ExitStack() as stack:
        splits = stack.enter_context(_subsample_folds(n, rows, bundle["seed"])) if arm == "d" else None
        refits = stack.enter_context(_subsample_refit_guard(n, rows, deadline)) if arm == "d" else None
        out = run_vixana_g1_2(inner) if gpu else run_vixana_core_v5_7_1(inner)
    out["route"] = f"t12({arm},{rows if arm in 'cd' else n}):" + out["route"]
    if arm == "d":
        out.setdefault("notes", []).append(f"t12(d): {splits} {refits}")
    return out


def run_vixana_core_v5_6(bundle: dict[str, Any]) -> dict[str, Any]:
    """V5.6: table preparation (cleaning, numbers stored as text, dates, text), then the V5.6 core for both
    tasks (regression with the ``@max2`` settings). Preparation time is taken out of the core's budget."""
    import time
    from dataclasses import asdict

    from backend.automl.v6.research_core_v5_6 import CoreV56Config, run_core_v5_6
    from backend.automl.v6.research_prep_v5_6 import PrepV56

    routes = bundle.get("core_v5_6", {})
    regression = bundle["task_type"] == "REGRESSION"
    start = time.perf_counter()
    prep = PrepV56(bundle["task_type"], tuple(bundle["class_order"]), bundle["seed"], **routes.get("prep", {}))
    train = prep.fit_transform(bundle["train_features"], bundle["train_targets"])
    evals = prep.transform(bundle["eval_features"])
    prep_seconds = time.perf_counter() - start
    opts = _core_options(bundle, routes.get("regression" if regression else "classification", {}))
    if opts.get("time_budget_seconds"):
        opts["time_budget_seconds"] = max(0.5 * opts["time_budget_seconds"], opts["time_budget_seconds"] - prep_seconds)
    result = run_core_v5_6(
        config=CoreV56Config(**opts), task_type=bundle["task_type"], metric_id=bundle["metric_id"],
        class_order=bundle["class_order"], positive_class=bundle.get("positive_class"), seed=bundle["seed"],
        threads=bundle["threads"], train_features=train, train_targets=bundle["train_targets"],
        train_row_ids=bundle["train_row_ids"], eval_features=evals, eval_row_ids=bundle["eval_row_ids"],
    )
    out = asdict(result)
    out["predictions"] = out.pop("eval_predictions")
    out["route"] = "regression:v5_6@max2" if regression else "classification:v5_6"
    out["prep_report"], out["prep_seconds"] = prep.report, prep_seconds
    return out


def _frames(bundle: dict[str, Any]) -> tuple[Any, Any, Any]:
    """Raw pandas frames: numeric float columns, nominal columns as pandas category."""
    import pandas as pd

    train = pd.DataFrame(bundle["train_features"])
    test = pd.DataFrame(bundle["eval_features"])
    for col in train.columns:
        if not pd.api.types.is_numeric_dtype(train[col]):  # object (pandas 2) or str (pandas 3) columns
            cats = sorted({str(v) for v in train[col].dropna()})
            train[col] = pd.Categorical(train[col], categories=cats)
            test[col] = pd.Categorical(test[col], categories=cats)
        else:
            train[col] = train[col].astype(float)
            test[col] = test[col].astype(float)
    y = pd.Series(bundle["train_targets"])
    y = y.astype(float) if bundle["task_type"] == "REGRESSION" else y.astype(str)
    return train, y, test


def _ordered(proba: Any, classes: Any, class_order: list[str]) -> list[list[float]]:
    classes = [str(c) for c in classes]
    idx = [classes.index(c) for c in class_order]
    return [[float(row[i]) for i in idx] for row in proba]


def _sklearn_scorer(metric_id: str, class_order: list[str]) -> Any:
    from sklearn.metrics import make_scorer, log_loss, mean_absolute_error, roc_auc_score

    if metric_id == "roc_auc":
        return "roc_auc"
    if metric_id == "log_loss":
        return make_scorer(log_loss, greater_is_better=False, response_method="predict_proba", labels=class_order)
    return make_scorer(mean_absolute_error, greater_is_better=False)


def run_tuned_rf(bundle: dict[str, Any]) -> dict[str, Any]:
    """AMLB-style TunedRandomForest: CV-select ``max_features`` on the objective, then refit."""
    import numpy as np
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score

    train, y, test = _frames(bundle)
    for col in train.columns:  # ordinal codes; unseen/missing categories → NaN (native RF support)
        if str(train[col].dtype) == "category":
            train[col] = train[col].cat.codes.replace(-1, np.nan).astype(float)
            test[col] = test[col].cat.codes.replace(-1, np.nan).astype(float)
    regression = bundle["task_type"] == "REGRESSION"
    seed, threads = bundle["seed"] % (2**31), bundle["threads"]
    n = len(train)
    rng = np.random.default_rng(seed)
    tune_idx = np.sort(rng.choice(n, size=min(n, 20000), replace=False))
    Xt, yt = train.iloc[tune_idx], y.iloc[tune_idx]
    cls = RandomForestRegressor if regression else RandomForestClassifier
    cv = (KFold if regression else StratifiedKFold)(n_splits=5, shuffle=True, random_state=seed)
    scorer = _sklearn_scorer(bundle["metric_id"], bundle["class_order"])
    p = train.shape[1]
    grid = sorted({max(1, int(round(f * p))) for f in (0.1, 0.25, 0.5, 0.75, 1.0)} | {max(1, int(np.sqrt(p)))})
    cv_scores = {}
    for mf in grid:
        est = cls(n_estimators=100, max_features=mf, n_jobs=threads, random_state=seed)
        cv_scores[mf] = float(np.mean(cross_val_score(est, Xt, yt, scoring=scorer, cv=cv)))
    best = max(cv_scores, key=cv_scores.get)
    final = cls(n_estimators=500 if n <= 50000 else 100, max_features=best, n_jobs=threads, random_state=seed)
    final.fit(train, y)
    if regression:
        preds = [[float(v)] for v in final.predict(test)]
    else:
        preds = _ordered(final.predict_proba(test), final.classes_, bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"max_features_grid": grid, "cv_scores": cv_scores, "selected_max_features": best,
                       "tuning_rows": int(len(tune_idx)), "final_n_estimators": final.n_estimators}}


def run_flaml(bundle: dict[str, Any]) -> dict[str, Any]:
    from flaml import AutoML

    train, y, test = _frames(bundle)
    regression = bundle["task_type"] == "REGRESSION"
    automl = AutoML()
    automl.fit(X_train=train, y_train=y, task="regression" if regression else "classification",
               metric=bundle["metric_id"], time_budget=bundle["framework_budget_seconds"],
               n_jobs=bundle["threads"], seed=bundle["seed"] % (2**31), verbose=0)
    if regression:
        preds = [[float(v)] for v in automl.predict(test)]
    else:
        preds = _ordered(automl.predict_proba(test), automl.classes_, bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"best_estimator": automl.best_estimator, "best_config": automl.best_config,
                       "best_loss": automl.best_loss, "time_budget": bundle["framework_budget_seconds"]}}


def run_autogluon(bundle: dict[str, Any]) -> dict[str, Any]:
    import os
    import tempfile

    from autogluon.tabular import TabularPredictor

    train, y, test = _frames(bundle)
    if bundle.get("ag_raw_strings"):  # nominal columns as the raw strings, so AutoGluon's own date and text
        import pandas as pd  # feature generators see them (beyondarena_v1_rerun amendment)
        for col in train.columns:
            if isinstance(train[col].dtype, pd.CategoricalDtype):
                train[col] = pd.Series(bundle["train_features"][col], dtype=object)
                test[col] = pd.Series(bundle["eval_features"][col], dtype=object)
    label = "__target__"
    train[label] = y.values
    problem = {"BINARY": "binary", "MULTICLASS": "multiclass", "REGRESSION": "regression"}[bundle["task_type"]]
    metric = {"roc_auc": "roc_auc", "log_loss": "log_loss", "mae": "mean_absolute_error"}[bundle["metric_id"]]
    with tempfile.TemporaryDirectory(prefix="ag_", dir=bundle.get("scratch_dir")) as path:
        # log kept in the cell folder so a failed fit can be diagnosed (logging only; training is unchanged)
        predictor = TabularPredictor(label=label, problem_type=problem, eval_metric=metric, path=path, verbosity=2,
                                     log_to_file=True, log_file_path=os.path.join(bundle["scratch_dir"], "autogluon_log.txt"))
        predictor.fit(train, time_limit=bundle["framework_budget_seconds"], presets=bundle.get("ag_presets", "best_quality"),
                      num_cpus=bundle["threads"], num_gpus=bundle.get("ag_num_gpus", 0),  # 0 in every CPU study
                      ag_args_ensemble={"fold_fitting_strategy": "sequential_local"},
                      dynamic_stacking=bundle.get("ag_dynamic_stacking", False))
        if problem == "regression":
            preds = [[float(v)] for v in predictor.predict(test)]
        else:
            proba = predictor.predict_proba(test)
            preds = _ordered(proba.values, proba.columns, bundle["class_order"])
        board = predictor.leaderboard(silent=True)
        config = {"best_model": predictor.model_best, "n_models": int(len(board)),
                  "presets": bundle.get("ag_presets", "best_quality"), "num_gpus": bundle.get("ag_num_gpus", 0), "time_limit": bundle["framework_budget_seconds"], "dynamic_stacking": bundle.get("ag_dynamic_stacking", False),
                  "raw_strings": bool(bundle.get("ag_raw_strings")),
                  "special_features": {k: list(v) for k, v in predictor.feature_metadata_in.get_type_map_special().items() if v}}
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": config}


def run_h2o(bundle: dict[str, Any]) -> dict[str, Any]:
    """H2O AutoML defaults (as AMLB): one JVM per cell, heap ~2/3 of the cell's memory, sort by the task metric."""
    import h2o
    from h2o.automl import H2OAutoML

    train, y, test = _frames(bundle)
    regression = bundle["task_type"] == "REGRESSION"
    label = "__target__"
    order = bundle["class_order"]
    # class labels as tokens: H2O re-parses label strings ("1.0" becomes level "1"), so map back by index
    train[label] = y.values if regression else y.map({c: f"k{i}" for i, c in enumerate(order)}).values
    mem = int(bundle.get("h2o_heap_mb", 2560))  # 3,072 MB heap was OOM-killed in a 4 GiB cell (JVM overhead)
    h2o.init(nthreads=bundle["threads"], max_mem_size=f"{mem}M", ice_root=bundle["scratch_dir"], port=54321,
             bind_to_localhost=True, verbose=False)
    h2o.no_progress()
    try:
        tr = h2o.H2OFrame(train)
        te = h2o.H2OFrame(test, column_types={c: t for c, t in tr.types.items() if c != label})  # same schema
        if not regression:
            tr[label] = tr[label].asfactor()
        sort = {"roc_auc": "AUC", "log_loss": "logloss", "mae": "mae"}[bundle["metric_id"]]
        aml = H2OAutoML(max_runtime_secs=bundle["framework_budget_seconds"], seed=bundle["seed"] % (2**31),
                        sort_metric=sort, project_name="vixana_bench")
        aml.train(y=label, training_frame=tr)
        pred = aml.leader.predict(te).as_data_frame(use_multi_thread=True)
        if regression:
            preds = [[float(v)] for v in pred["predict"]]
        else:
            cols = [c for c in pred.columns if c != "predict"]  # in level order; "0"/"1" come back as p0/p1
            pos = {lv: j for j, lv in enumerate(tr[label].levels()[0])}  # a class absent from train gets 0
            preds = [[float(row[pos[f"k{i}"]]) if f"k{i}" in pos else 0.0 for i in range(len(order))]
                     for row in pred[cols].values]
        config = {"leader": aml.leader.model_id, "n_models": int(aml.leaderboard.nrows),
                  "max_runtime_secs": bundle["framework_budget_seconds"], "h2o_version": h2o.__version__,
                  "heap_mb": mem}
    finally:
        h2o.cluster().shutdown()
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": config}


def run_lightautoml(bundle: dict[str, Any]) -> dict[str, Any]:
    """LightAutoML TabularAutoML defaults (as AMLB), optimising the task metric."""
    import lightautoml
    from lightautoml.automl.presets.tabular_presets import TabularAutoML
    from lightautoml.tasks import Task

    train, y, test = _frames(bundle)
    if bundle.get("lama_raw_strings"):  # nominal columns as the raw strings, so LightAutoML's reader can type
        import pandas as pd  # date columns itself (beyondarena_v1_rerun amendment)
        for col in train.columns:
            if isinstance(train[col].dtype, pd.CategoricalDtype):
                train[col] = pd.Series(bundle["train_features"][col], dtype=object)
                test[col] = pd.Series(bundle["eval_features"][col], dtype=object)
    label = "__target__"
    train[label] = y.values
    task = {"BINARY": lambda: Task("binary", metric="auc"),
            "MULTICLASS": lambda: Task("multiclass", metric="crossentropy"),
            "REGRESSION": lambda: Task("reg", loss="mae", metric="mae")}[bundle["task_type"]]()
    automl = TabularAutoML(task=task, timeout=bundle["framework_budget_seconds"], cpu_limit=bundle["threads"],
                           reader_params={"n_jobs": bundle["threads"], "random_state": bundle["seed"] % (2**31)})
    automl.fit_predict(train, roles={"target": label}, verbose=0)
    if bundle.get("lama_raw_strings"):  # test frame gets the training types: a string column the reader stored as
        import numpy as np  # numbers (numeric, or a category of numbers) is parsed as numbers, unparseable codes
        import pandas as pd  # (e.g. ".b") missing
        for col, role in automl.reader.roles.items():
            if np.issubdtype(np.dtype(role.dtype), np.number) and col in test.columns and test[col].dtype == object:
                test[col] = pd.to_numeric(test[col], errors="coerce")
    out = automl.predict(test).data
    if bundle["task_type"] == "REGRESSION":
        preds = [[float(v)] for v in out[:, 0]]
    else:
        mapping = automl.reader.class_mapping
        if isinstance(mapping, dict):
            classes = [k for k, _ in sorted(mapping.items(), key=lambda kv: kv[1])]
        else:
            classes = sorted(y.unique())
        if bundle["task_type"] == "BINARY":  # one column: probability of the class mapped to 1
            out = [[1.0 - float(p), float(p)] for p in out[:, 0]]
        preds = _ordered(out, classes, bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"timeout": bundle["framework_budget_seconds"], "lightautoml_version": lightautoml.__version__,
                       "raw_strings": bool(bundle.get("lama_raw_strings")),
                       "roles": {str(k): str(v.name) for k, v in automl.reader.roles.items()}}}


def run_mljar(bundle: dict[str, Any]) -> dict[str, Any]:
    """mljar-supervised in Compete mode (as AMLB), optimising the task metric."""
    import os
    import supervised
    from supervised.automl import AutoML

    import pandas as pd
    train, y, test = _frames(bundle)
    for col in train.columns:  # nominal columns as the raw strings: mljar's CatBoost fails on NaN it never saw in
        if isinstance(train[col].dtype, pd.CategoricalDtype):  # training, which unseen categories would become
            train[col] = pd.Series(bundle["train_features"][col], dtype=object)
            test[col] = pd.Series(bundle["eval_features"][col], dtype=object)
    task = {"BINARY": "binary_classification", "MULTICLASS": "multiclass_classification",
            "REGRESSION": "regression"}[bundle["task_type"]]
    metric = {"roc_auc": "auc", "log_loss": "logloss", "mae": "mae"}[bundle["metric_id"]]
    automl = AutoML(results_path=os.path.join(bundle["scratch_dir"], "mljar"), mode=bundle.get("mljar_mode", "Compete"),
                    ml_task=task, eval_metric=metric, total_time_limit=bundle["framework_budget_seconds"],
                    n_jobs=bundle["threads"], random_state=bundle["seed"] % (2**31), explain_level=0, verbose=0)
    automl.fit(train, y)
    out = automl.predict_all(test)
    if task == "regression":
        preds = [[float(v)] for v in out["prediction"]]
    else:
        cols = [c for c in out.columns if c.startswith("prediction_")]
        preds = _ordered(out[cols].values, [c[len("prediction_"):] for c in cols], bundle["class_order"])
    return {"status": "PENDING_INDEPENDENT_SCORING", "eval_row_ids": bundle["eval_row_ids"], "predictions": preds,
            "config": {"mode": bundle.get("mljar_mode", "Compete"), "mljar_version": supervised.__version__}}


SYSTEMS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "vixana_core": run_vixana_core,
    "vixana_core_v2": run_vixana_core_v2,
    "vixana_core_v3": run_vixana_core_v3,
    "vixana_core_v4": run_vixana_core_v4,
    "vixana_core_v5": run_vixana_core_v5,
    "vixana_core_v5_1": run_vixana_core_v5_1,
    "vixana_core_v5_2": run_vixana_core_v5_2,
    "vixana_core_v5_3": run_vixana_core_v5_3,
    "vixana_core_v5_4": run_vixana_core_v5_4,
    "vixana_core_v5_5": run_vixana_core_v5_5,
    "vixana_core_v5_5_1": run_vixana_core_v5_5_1,
    "vixana_core_v5_6": run_vixana_core_v5_6,
    "vixana_core_v5_7": run_vixana_core_v5_7,
    "vixana_core_v5_7_1": run_vixana_core_v5_7_1,
    "vixana_core_v5_7_2": run_vixana_core_v5_7_2,
    "vixana_core_v5_7_3": run_vixana_core_v5_7_3,
    "vixana_g1_1": run_vixana_g1_1,
    "vixana_g1_2": run_vixana_g1_2,
    "vixana_core_v5_7_1k": run_vixana_core_v5_7_1k,
    "vixana_core_v5_7_4": run_vixana_core_v5_7_4,
    "vixana_g1_3": run_vixana_g1_3,
    "vixana_core_v5_7_5": run_vixana_core_v5_7_5,
    "vixana_core_v5_7_6": run_vixana_core_v5_7_6,
    "vixana_core_v5_8": run_vixana_core_v5_8,
    "vixana_t12": run_vixana_t12,
    "vixana_g1": run_vixana_g1,
    "vixana_next_g": lambda b: __import__("backend.vixana_engine.compat", fromlist=["run_bundle"]).run_bundle("next_gpu", b),
    "vixana_next_cpu": lambda b: __import__("backend.vixana_engine.compat", fromlist=["run_bundle"]).run_bundle("next_cpu", b),
    # stacking cycle (stacking_cycle_levers.md): the frozen arms' runners; each arm's levers come from its options block
    **{s_: (lambda b: __import__("backend.vixana_engine.compat", fromlist=["run_bundle"]).run_bundle("best_cpu", b))
       for s_ in ("vixana_stack_r", "vixana_stack_l", "vixana_stack_la", "vixana_stack_cpu2", "vixana_fill_cpu")},
    "vixana_stack_g2": lambda b: __import__("backend.vixana_engine.compat", fromlist=["run_bundle"]).run_bundle("best_gpu", b),
    # V6.0 (vixana_core_v6_0_spec.md §6): the engine's V6 arms; a cell's plan comes from its options block
    **{k_: (lambda b, k_=k_: __import__("backend.vixana_engine.compat", fromlist=["run_bundle"]).run_bundle(k_, b))
       for k_ in ("v6_0_cpu_on", "v6_0_cpu_off", "v6_0_gpu_on", "v6_0_gpu_off", "v6_0_gpu_prior")},
    "tuned_rf": run_tuned_rf,
    "flaml": run_flaml,
    "autogluon": run_autogluon,
    "autogluon163": run_autogluon,
    "autogluon163gpu": run_autogluon,
    "flaml270": run_flaml,
    "flaml280": run_flaml,  # vs_autogluon_v2 Amendment 3: the owner chose FLAML 2.8.0
    "h2o": run_h2o,
    "lightautoml": run_lightautoml,
    "mljar": run_mljar,
    # v2_fair_v1 (paper review R15): Kumo-Tabular alone, as the GPU lane runs it
    "kumo_only": lambda b: __import__("tools.research.fm_only", fromlist=["run_kumo_only"]).run_kumo_only(b),
    # v5_agents_v1: the V5 LLM multi-agent pipeline (tools/research/agents_v5.py); "@off" sets agents_off in its options
    "vixana_agents_v5": lambda b: __import__("tools.research.agents_v5", fromlist=["run"]).run(b),
}


def run_system(name: str, bundle: dict[str, Any]) -> dict[str, Any]:
    t0 = time.perf_counter()
    out = SYSTEMS[name](bundle)
    out.setdefault("wall_seconds", time.perf_counter() - t0)
    return out
