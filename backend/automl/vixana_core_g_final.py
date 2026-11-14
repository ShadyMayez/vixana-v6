"""RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED: Vixana G-final for the app (``g_final`` architecture; needs the GPU).

Same steps as the research arm ``vixana_g1_2@final`` (``tools/research/systems.run_vixana_g1_2`` with
``nn_fix=false``, ``small_tabicl_rows=0``, ``lane_guard="rows"``; options key ``vixana_g1_2@final`` of
``docs/research/vs_autogluon_v2_options.json``, freeze ``docs/research/core_g1_final_freeze.json``):

1. V5.6 table preparation, as in V5.7.1 (the ``core_g1`` prep blocks are V5.7's).
2. The Kumo context-row guard (``systems._lane_guard``) on the full budget, before preparation time is taken out.
3. G1.1: V5.7.1's small-data guard (classification below 400 training rows).
4. The G1 cores: V5.5.1 classification / V5.7 regression plus the GPU lane (Kumo-Tabular), through
   ``app_core_v5_7.fit_retained``. Saved models predict through the lane again (``app_gpu_lane.FmMember``).

It runs in the GPU venv (torch with CUDA, ``sdm`` for Kumo). The app and the CLI reach it through
``backend.automl.gpu_engine``, which starts ``backend.automl.gpu_worker`` in that venv.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from .vixana_core_v5_7 import REPO_ROOT, VixanaCoreV57Model, _core_options

SYSTEM_NAME = "Vixana G-final"
ARCHITECTURE = "g_final"
OPTIONS_FILE = REPO_ROOT / "docs" / "research" / "vs_autogluon_v2_options.json"
OPTIONS_KEY = "vixana_g1_2@final"
FREEZE_FILE = REPO_ROOT / "docs" / "research" / "core_g1_final_freeze.json"


def g_final_options() -> dict[str, Any]:
    """The frozen G-final block, checked against the freeze record and the knobs this app copy supports."""
    options = json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))[OPTIONS_KEY]
    if options != json.loads(FREEZE_FILE.read_text(encoding="utf-8"))["options"]:
        raise RuntimeError("G-final options differ from the freeze record")
    if options.get("nn_fix") or options.get("small_tabicl_rows", 0) or options.get("lane_guard") != "rows":
        raise NotImplementedError("the app copy supports G-final's nn_fix=false, small_tabicl_rows=0, lane_guard=rows")
    return options


class VixanaGFinalModel(VixanaCoreV57Model):
    """Fitted G-final model; same interface as ``VixanaCoreV57Model``."""

    system_name = SYSTEM_NAME
    settings_name = "G-final"
    engine = "gpu"
    architecture = ARCHITECTURE
    freeze_file = FREEZE_FILE

    def _routes(self) -> dict[str, Any]:
        return g_final_options()["core_g1"]

    def _small_guard(self) -> tuple[int, float]:
        options = g_final_options()
        return int(options["small_rows"]), float(options["small_prior"])

    def _core_config(self, regression: bool, small: bool, small_prior: float, routes: dict[str, Any], *,
                     n_rows: int, n_cols: int, budget: float | None, inner_budget: float | None,
                     say: Callable[[str], None]) -> Any:
        """``run_vixana_g1_2`` -> ``run_vixana_g1_1`` -> ``run_vixana_g1`` routing: the core config and ``self.route``."""
        from tools.research.systems import _lane_guard

        from .v6.research_core_g1_classification import CoreG1ClassificationConfig
        from .v6.research_core_g1_regression import CoreG1RegressionConfig

        options = g_final_options()
        bundle = {"lane_guard": options["lane_guard"], "framework_budget_seconds": budget,
                  "train_targets": range(n_rows), "train_features": range(n_cols)}
        gpu, guard = _lane_guard(bundle, dict(routes.get("gpu", {})))
        route_key = "regression" if regression else "classification"
        opts = dict(routes.get(route_key, {}))
        g1 = "g1:" + ("regression:v5_7" if regression else "classification:v5_5_1")
        if small:
            opts = {**opts, "calibrate": False, "member_temperature": False}
            g1_1 = f"g1_1:small(n={n_rows},prior={small_prior:g}):" + g1
        else:
            g1_1 = "g1_1:" + g1
        self.route = f"g1_2({guard}):" + g1_1
        if guard:
            say(f"GPU lane {guard}: Kumo's context is cut to fit its share of the budget")
        opts = _core_options({**opts, **gpu}, inner_budget)
        for key in ("gpu_members", "learners"):
            if key in opts:
                opts[key] = tuple(opts[key])
        Config = CoreG1RegressionConfig if regression else CoreG1ClassificationConfig
        return Config(**opts)
