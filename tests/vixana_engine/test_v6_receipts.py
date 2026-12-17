"""V6.0 receipts, T7 (docs/research/vixana_core_v6_0_spec.md §5.1, §7): schema; phase coverage; the receipt survives a
kill; sampler overhead under 2% [proposed]; receipts never change predictions."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import time

import numpy as np

from tests.vixana_engine.test_parity import OPTIONS, ROOT, _light, _table

KEYS = {"engine_version", "shape", "cap_mb", "budget_s", "plan_frozen", "plan_chosen", "predicted", "phases",
        "members", "screen_scores", "best_so_far", "final_oof", "lane_rss_peak_mb", "events"}


def _bundle(kind: str, receipts: bool, scratch=None) -> dict:
    options = _light(OPTIONS["vixana_core_v5_7_1"])
    route = "regression" if kind == "regression" else "classification"
    options["core_v5_7"][route]["receipts"] = receipts
    out = {**_table(kind, 400, seed=400 + len(kind)), **copy.deepcopy(options), "framework_budget_seconds": None}
    if scratch is not None:
        out["scratch_dir"] = str(scratch)
    return out


def test_schema_and_phase_coverage(tmp_path):
    from backend.vixana_engine.compat import run_bundle
    from backend.vixana_engine.receipts import PHASES

    out = run_bundle("v6_0_cpu_off", _bundle("binary", True, tmp_path))
    saved = json.loads((tmp_path / "v6_receipt.json").read_text())
    assert KEYS <= set(saved), KEYS - set(saved)
    names = [p["name"] for p in saved["phases"]]
    assert names[0] == "prep" and "screen" in names and "l1" in names and "select" in names
    assert all(n in PHASES for n in names)
    assert all(p["end_s"] is not None and p["end_s"] >= p["start_s"] for p in saved["phases"])
    assert all(p["peak_rss_mb"] > 0 for p in saved["phases"])
    assert saved["members"] and {m["status"] for m in saved["members"]} <= {"completed", "failed", "skipped",
                                                                             "plan_skipped"}
    assert saved["final_oof"] == out["ensemble_selection_score"]
    assert saved["screen_scores"] and saved["best_so_far"]


def test_receipts_never_change_predictions():
    from backend.vixana_engine.compat import run_bundle

    for kind in ("binary", "regression"):
        a = np.asarray(run_bundle("v6_0_cpu_off", _bundle(kind, False))["predictions"], dtype=float)
        b = np.asarray(run_bundle("v6_0_cpu_off", _bundle(kind, True))["predictions"], dtype=float)
        assert np.array_equal(a, b), kind


def test_receipt_survives_a_kill(tmp_path):
    """A process killed mid-run leaves the receipt of the phases it reached (atomic writes, one per phase)."""
    path = tmp_path / "v6_receipt.json"
    code = (f"import os, sys; sys.path.insert(0, {str(ROOT)!r})\n"
            "from backend.vixana_engine.receipts import Receipt\n"
            f"r = Receipt({str(path)!r}, engine_version='v6.0')\n"
            "r.phase('prep'); r.phase('screen'); r.event('fallback', member='x')\n"
            "os._exit(137)\n")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert proc.returncode == 137
    saved = json.loads(path.read_text())
    assert [p["name"] for p in saved["phases"]] == ["prep", "screen"]
    assert saved["events"][0]["what"] == "fallback"
    assert not (tmp_path / "v6_receipt.json.tmp").exists()


def test_sampler_overhead_below_two_percent():
    """One sample (this process tree's RSS) must cost under 2% of the 0.2 s sampling period."""
    from backend.vixana_engine.receipts import RSS_PERIOD, tree_rss_bytes

    tree_rss_bytes()
    t = time.perf_counter()
    for _ in range(50):
        tree_rss_bytes()
    per_sample = (time.perf_counter() - t) / 50
    assert per_sample < 0.02 * RSS_PERIOD, per_sample


def test_unknown_phase_or_event_is_rejected():
    import pytest

    from backend.vixana_engine.receipts import Receipt

    r = Receipt(None, engine_version="v6.0", sample=False)
    with pytest.raises(ValueError):
        r.phase("not_a_phase")
    with pytest.raises(ValueError):
        r.event("not_an_event")
