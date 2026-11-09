"""Engine consolidation P1 parity checks (docs/research/engine_P1_contract.md).

The consolidated package must give exactly the frozen research arms' predictions on the same bundle. The oracle
is the frozen code itself (``tools.research.systems``), read-only. While the final evaluation runs, the light
profile applies: no GPU lane, no network, no CPU TabICL, small synthetic tables (contract §3). The full profile
runs after it ends (P3).
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
OPTIONS = json.loads((ROOT / "docs/research/final_eval_options.json").read_text())
ARMS = {"best_gpu": ("vixana_g1_2@final", "run_vixana_g1_2"), "best_cpu": ("vixana_core_v5_7_1", "run_vixana_core_v5_7_1")}
FULL = os.environ.get("VIXANA_PARITY_PROFILE") == "full"


def _light(options: dict) -> dict:
    """Light profile: switch off the parts that need torch, the GPU or a TabICL checkpoint."""
    options = copy.deepcopy(options)
    for key in ("core_g1", "core_v5_7"):
        routes = options.get(key)
        if not routes:
            continue
        for route in ("classification", "regression"):
            if route in routes:
                routes[route]["neural"] = False
                if route == "classification":  # the regression config has no icl field (11-09 test fix)
                    routes[route]["icl"] = False
        if "gpu" in routes:
            routes["gpu"]["gpu_members"] = []
    return options


def _table(kind: str, n: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=n), rng.uniform(-2, 2, size=n)
    cat = rng.choice(["a", "b", "c", "d"], size=n)
    miss = np.where(rng.uniform(size=n) < 0.1, np.nan, rng.normal(size=n))
    score = 1.2 * x1 - 0.8 * x2 + (cat == "b") * 0.9 + rng.normal(scale=0.7, size=n)
    if kind == "regression":
        y, task, metric, classes, positive = [float(v) for v in score], "REGRESSION", "mae", [], None
    elif kind == "binary":
        y = ["yes" if v > 0 else "no" for v in score]
        task, metric, classes, positive = "BINARY", "roc_auc", ["no", "yes"], "yes"
    else:
        y = [("lo", "mid", "hi")[int(np.digitize(v, [-0.7, 0.7]))] for v in score]
        task, metric, classes, positive = "MULTICLASS", "log_loss", ["hi", "lo", "mid"], None
    features = {"x1": x1.tolist(), "x2": x2.tolist(), "cat": cat.tolist(),
                "miss": [None if np.isnan(v) else float(v) for v in miss]}
    cut = int(0.75 * n)
    ids = [str(i) for i in range(n)]
    return {"execution_class": "research", "openml_task_id": None, "task_type": task, "target": "y",
            "metric_id": metric, "class_order": classes, "positive_class": positive, "seed": 7, "threads": 2,
            "train_row_ids": ids[:cut], "eval_row_ids": ids[cut:],
            "train_features": {c: v[:cut] for c, v in features.items()}, "train_targets": y[:cut],
            "eval_features": {c: v[cut:] for c, v in features.items()}, "framework_budget_seconds": 60.0}


CASES = [("binary", 600), ("multiclass", 600), ("regression", 600), ("binary", 200), ("multiclass", 200)]


def _bundle(preset: str, kind: str, n: int) -> dict:
    key, _ = ARMS[preset]
    options = OPTIONS[key] if FULL else _light(OPTIONS[key])
    return {**_table(kind, n, seed=n + len(kind)), **copy.deepcopy(options)}


@pytest.mark.parametrize("threads", [1, 2])
@pytest.mark.parametrize("preset", sorted(ARMS))
@pytest.mark.parametrize("kind,n", CASES)
def test_predictions_match_frozen_arm(preset: str, kind: str, n: int, threads: int) -> None:
    """Exact equality with the frozen arm. P1 A1 (repeatability control first) and A4 (threads=1 variant): if engine and
    frozen differ, the frozen arm is run once more; if it differs from itself the case is XFAIL ("not repeatable",
    never a pass), otherwise it is an engine defect and the test fails."""
    from tools.research import systems

    from backend.vixana_engine.compat import run_bundle

    def bundle() -> dict:
        return {**_bundle(preset, kind, n), "threads": threads}

    fn = getattr(systems, ARMS[preset][1])
    f1 = fn(bundle())
    engine = run_bundle(preset, bundle())
    a, e = np.asarray(f1["predictions"], dtype=float), np.asarray(engine["predictions"], dtype=float)
    assert engine["route"] == f1["route"]
    if np.array_equal(e, a):
        return
    for _ in range(3):  # 11-09: up to 3 more runs; a 2-run control can pass by luck against thread-ordered sums
        b = np.asarray(fn(bundle())["predictions"], dtype=float)
        if not np.array_equal(a, b):
            pytest.xfail(f"A1: frozen arm not repeatable at threads={threads} (max diff {np.abs(a - b).max():.3g}); "
                         f"engine vs frozen max diff {np.abs(e - a).max():.3g}")
    raise AssertionError((preset, kind, n, threads, float(np.abs(e - a).max())))


@pytest.mark.skipif(not FULL, reason="full profile only (CUDA torch: run with artifacts/venvs/gpu/bin/python)")
@pytest.mark.parametrize("kind,n", [("binary", 600), ("regression", 600), ("multiclass", 600)])
def test_gpu_lane_exercised_and_equal(kind: str, n: int) -> None:
    """11-10 (vixana-loop step 5a): a pass must exercise the GPU lane. At the 60 s test budget Kumo stops at the lane
    deadline, so this case uses the registered 300 s budget at threads=1. The frozen run must contain a completed
    gpu~ member, otherwise the test FAILS as NOT_EXERCISED. Then exact equality, with the A1 repeat control."""
    from tools.research import systems

    from backend.vixana_engine.compat import run_bundle

    def bundle() -> dict:
        return {**_bundle("best_gpu", kind, n), "threads": 1, "framework_budget_seconds": 300.0}

    def gpu_members(out: dict) -> list[str]:
        return [c["learner"] for c in out["candidates"] if c["learner"].startswith("gpu") and c["status"] == "COMPLETED"]

    f1 = systems.run_vixana_g1_2(bundle())
    assert gpu_members(f1), f"NOT_EXERCISED: no completed gpu member in the frozen run; notes {f1.get('notes')}"
    engine = run_bundle("best_gpu", bundle())
    assert gpu_members(engine) == gpu_members(f1) and engine["route"] == f1["route"]
    a, e = np.asarray(f1["predictions"], dtype=float), np.asarray(engine["predictions"], dtype=float)
    if np.array_equal(e, a):
        return
    for _ in range(3):
        b = np.asarray(systems.run_vixana_g1_2(bundle())["predictions"], dtype=float)
        if not np.array_equal(a, b):
            pytest.xfail(f"A1: frozen G arm not repeatable with the GPU lane (max diff {np.abs(a - b).max():.3g}); "
                         f"engine vs frozen max diff {np.abs(e - a).max():.3g}")
    raise AssertionError(("best_gpu", kind, n, float(np.abs(e - a).max())))


def test_control_seed_changes_predictions() -> None:
    """CONTROL (vixana-loop step 3): the comparison must be able to fail. A different seed on the frozen arm
    must move at least one prediction, else exact equality above certifies nothing."""
    from tools.research import systems

    a = _bundle("best_cpu", "binary", 600)
    b = {**_bundle("best_cpu", "binary", 600), "seed": 8}
    pa = np.asarray(systems.run_vixana_core_v5_7_1(a)["predictions"], dtype=float)
    pb = np.asarray(systems.run_vixana_core_v5_7_1(b)["predictions"], dtype=float)
    assert not np.array_equal(pa, pb)


def test_engine_does_not_import_research_modules() -> None:
    """The consolidated package stands alone: no import of backend.automl.v6.research_* or tools.research."""
    import ast

    pkg = ROOT / "backend" / "vixana_engine"
    offenders = []
    for path in pkg.rglob("*.py"):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [("." * node.level) + node.module]
            offenders += [f"{path.relative_to(ROOT)}:{node.lineno} {n}" for n in names
                          if "research_" in n or n.startswith("tools")]
        if "importlib" in path.read_text() or "__import__" in path.read_text():
            offenders.append(f"{path.relative_to(ROOT)}: dynamic import")
    assert pkg.is_dir() and not offenders, offenders
