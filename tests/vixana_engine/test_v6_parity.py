"""V6.0 parity, T2a (docs/research/vixana_core_v6_0_spec.md §7): ``v6_0_*_off`` equals the frozen ``@tb`` oracle with no
time budget and the same seed (with no budget, T = B and T = 1.2 B are the same run, so the oracle is the frozen arm
itself). Exact on the CPU; the GPU case (full profile, CUDA torch) within 1e-6 [proposed]."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from tests.vixana_engine.test_parity import FULL, OPTIONS, _light, _table

PAIRS = {"v6_0_cpu_off": ("best_cpu", "vixana_core_v5_7_1"), "v6_0_gpu_off": ("best_gpu", "vixana_g1_2@final")}


def _bundle(frozen_key: str, kind: str, n: int) -> dict:
    options = OPTIONS[frozen_key] if FULL else _light(OPTIONS[frozen_key])
    return {**_table(kind, n, seed=n + len(kind)), **copy.deepcopy(options), "framework_budget_seconds": None}


@pytest.mark.parametrize("kind,n", [("binary", 600), ("multiclass", 600), ("regression", 600), ("binary", 200)])
@pytest.mark.parametrize("v6", sorted(PAIRS))
def test_v6_off_equals_frozen(v6: str, kind: str, n: int) -> None:
    from backend.vixana_engine.compat import run_bundle

    frozen, key = PAIRS[v6]
    if v6 == "v6_0_gpu_off" and not FULL:
        pytest.skip("GPU case: full profile (VIXANA_PARITY_PROFILE=full, the GPU venv)")
    # The V6 presets add soft_budget_factor 1.0 / receipts / policy_mode; the bundle's option blocks win whole
    # (run_bundle), so the V6 arm is given the V6 preset's own route blocks on top of the same table.
    from backend.vixana_engine.presets import PRESETS
    table = _bundle(key, kind, n)
    if v6.startswith("v6_0_gpu"):
        # The frozen G arm cannot run without a budget (its lane collect waits on an infinite timeout), so the GPU
        # case uses the registered 300 s budget at one thread (as test_gpu_lane_exercised_and_equal) and the "@tb"
        # oracle: the frozen arm with soft_budget_factor 1.0, the V6 arms' T = B.
        table.update(framework_budget_seconds=300.0, threads=1)
        for route in ("classification", "regression"):
            table["core_g1"][route] = {**table["core_g1"][route], "soft_budget_factor": 1.0}
    v6_bundle = {**table, **{blk: _v6_blocks(PRESETS[v6][blk], table[blk]) for blk in ("core_v5_7", "core_g1")
                             if blk in table}}
    a = np.asarray(run_bundle(frozen, copy.deepcopy(table))["predictions"], dtype=float)
    out = run_bundle(v6, v6_bundle)
    e = np.asarray(out["predictions"], dtype=float)
    assert out["route"].startswith(("v6_0:", "g6_0("))
    tol = 0.0 if v6.startswith("v6_0_cpu") else 1e-6
    if np.abs(a - e).max() <= tol:
        return
    # A1 control (as in test_parity): if the frozen arm differs from itself, the case is not repeatable (XFAIL,
    # never a pass); otherwise the difference is the V6 arm's and the test fails.
    for _ in range(2):
        b = np.asarray(run_bundle(frozen, copy.deepcopy(table))["predictions"], dtype=float)
        if not np.array_equal(a, b):
            pytest.xfail(f"A1: frozen arm not repeatable (max diff {np.abs(a - b).max():.3g}); "
                         f"V6 vs frozen max diff {np.abs(e - a).max():.3g}")
    raise AssertionError((v6, kind, n, float(np.abs(e - a).max())))


def _v6_blocks(v6_routes: dict, table_routes: dict) -> dict:
    """The table's (possibly light-profile) route blocks plus the V6 preset's V6-only keys."""
    out = copy.deepcopy(table_routes)
    for route, opts in v6_routes.items():
        if route in out:
            extra = {k: v for k, v in opts.items() if k in ("soft_budget_factor", "receipts", "policy_mode",
                                                            "lane_status", "lane_watchdog_coef")}
            out[route] = {**out[route], **extra}
    return out


def test_frozen_config_record_has_no_v6_fields() -> None:
    """The V6 fields at their defaults are left out of the record, so the frozen arms' records are unchanged."""
    from backend.vixana_engine.compat import run_bundle
    from backend.vixana_engine.config import V6_FIELDS

    out = run_bundle("best_cpu", _bundle("vixana_core_v5_7_1", "binary", 200))
    assert not set(out["config"]) & set(V6_FIELDS), sorted(set(out["config"]) & set(V6_FIELDS))
