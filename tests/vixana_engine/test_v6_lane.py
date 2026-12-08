"""V6.0 lane backstops, T3 (docs/research/vixana_core_v6_0_spec.md §4, §7). The parts that need no GPU run everywhere:
the OOM step-down (a mocked OOM halves the context; a non-OOM error re-raises), the watchdog limit and the fixed
lane-off rule, the watchdog's exit code 75, the ``rss`` branch, a dead child ending ``collect`` within about a
second, a deadline terminate not counted as a kill, and the lane-off rule in the G arms. The NVML default against
``vram_defaults`` needs the GPU venv (full profile)."""
from __future__ import annotations

import multiprocessing as mp
import time

import numpy as np
import pytest

from tests.vixana_engine.test_parity import FULL

torch = pytest.importorskip("torch")


def _stepdown(monkeypatch, errors):
    import backend.vixana_engine.lanes.gpu as gpu
    seen = []

    def fake(member, regression, metric_id, k, Xc, yc, Xp, cat_idx, estimators, seed, stop_at):
        seen.append(len(Xc))
        if errors:
            raise errors.pop(0)
        return np.zeros((len(Xp), k))

    monkeypatch.setattr(gpu, "fm_predict", fake)
    Xc, yc, Xp = np.zeros((4000, 3)), np.r_[np.zeros(2000), np.ones(2000)], np.zeros((10, 3))
    return gpu, seen, (Xc, yc, Xp)


def test_oom_halves_the_context(monkeypatch):
    gpu, seen, (Xc, yc, Xp) = _stepdown(monkeypatch, [torch.OutOfMemoryError("CUDA out of memory")])
    notes: list[str] = []
    gpu.predict_stepdown("kumo", False, "log_loss", 2, Xc, yc, Xp, [], 4, 0, 4000, time.time() + 60, notes)
    assert seen == [4000, 2000] and "context -> 2000" in notes[0]


@pytest.mark.skipif(getattr(torch, "AcceleratorError", None) is None, reason="torch has no AcceleratorError")
def test_accelerator_oom_is_caught_only_with_the_backstop(monkeypatch):
    accel = torch.AcceleratorError
    err = lambda msg: _make_accel(accel, msg)  # noqa: E731
    gpu, seen, (Xc, yc, Xp) = _stepdown(monkeypatch, [err("CUDA error: out of memory")])
    gpu.predict_stepdown("kumo", False, "log_loss", 2, Xc, yc, Xp, [], 4, 0, 4000, time.time() + 60, [], True)
    assert seen == [4000, 2000]
    gpu, seen, (Xc, yc, Xp) = _stepdown(monkeypatch, [err("CUDA error: out of memory")])
    with pytest.raises(accel):  # the frozen arms (backstop off) keep the old behaviour
        gpu.predict_stepdown("kumo", False, "log_loss", 2, Xc, yc, Xp, [], 4, 0, 4000, time.time() + 60, [])
    gpu, seen, (Xc, yc, Xp) = _stepdown(monkeypatch, [err("CUDA error: an illegal memory access was encountered")])
    with pytest.raises(accel):  # a non-OOM AcceleratorError re-raises even with the backstop
        gpu.predict_stepdown("kumo", False, "log_loss", 2, Xc, yc, Xp, [], 4, 0, 4000, time.time() + 60, [], True)


def _make_accel(cls, msg):
    try:
        return cls(msg)
    except TypeError:
        exc = cls.__new__(cls)
        exc.args = (msg,)
        return exc


def test_watchdog_limit_and_lane_off_rule():
    from backend.vixana_engine.lanes.gpu import GIB, lane_off_rule, watchdog_limit

    base = 1.0 * GIB
    assert watchdog_limit((base, 0.0), 0, 0) == pytest.approx(base + 1.5 * GIB)        # no cap: baseline + 1.5
    assert watchdog_limit((base, 0.0), 0, 2000) == pytest.approx(base + 0.5 * GIB)     # 0.6 cap below the floor
    assert watchdog_limit((base, 0.0), 0, 4096) == pytest.approx(0.6 * 4096 * 2**20)   # the 0.6 cap binds
    assert not lane_off_rule(None, 10**6, 4096) and not lane_off_rule((base, 0.0), 1, 0)
    assert lane_off_rule((3.0 * GIB, 0.0), 1, 4096) and not lane_off_rule((0.5 * GIB, 0.0), 1, 4096)


def _breach(q):
    from backend.vixana_engine.lanes.gpu import _start_watchdog
    _start_watchdog(q, 1.0, [0], time.time())  # a 1-byte limit: breached at the first sample
    time.sleep(5)


def _done_with_rss(q):
    q.put(("rss", 123 * 2**20))
    q.put(("done",))


def _exit_75(q):
    import os
    os._exit(75)


def _hang(q):
    time.sleep(30)


def _lane(target):
    from backend.vixana_engine.lanes.gpu import GpuLane
    lane = GpuLane(["kumo"], task_type="BINARY", metric_id="roc_auc", k=2, seed=0, status=True)
    ctx = mp.get_context("spawn")
    lane.q = ctx.Queue()
    lane.proc = ctx.Process(target=target, args=(lane.q,), daemon=True)
    lane.proc.start()
    return lane


def test_watchdog_exits_75():
    lane = _lane(_breach)
    lane.proc.join(timeout=10)
    assert lane.proc.exitcode == 75


def test_dead_child_ends_collect_within_a_second_and_counts_as_a_kill():
    lane = _lane(_exit_75)
    time.sleep(1.0)
    t = time.perf_counter()
    lane.collect(time.perf_counter() + 30)
    assert time.perf_counter() - t < 2.5 and lane.kill == 75


def test_rss_branch():
    lane = _lane(_done_with_rss)
    lane.collect(time.perf_counter() + 30)
    assert lane.rss_peak == 123 * 2**20 and lane.kill is None


def test_deadline_terminate_is_not_a_kill():
    lane = _lane(_hang)
    lane.collect(time.perf_counter() + 1.5)
    assert lane.kill is None and any("deadline" in nt for nt in lane.notes)


def test_lane_off_rule_fires_in_the_g_arms(monkeypatch):
    """The fixed rule switches the lane off before P1a, so the core sees no lane members (spec §4)."""
    import copy

    import backend.vixana_engine.compat as compat
    from tests.vixana_engine.test_parity import OPTIONS, _light, _table

    seen = []
    monkeypatch.setattr(compat, "small_data_guard", lambda b, key, fn, tag: (seen.append(b[key]["gpu"]["gpu_members"])
                                                                             or {"route": "stub"}))
    options = _light(OPTIONS["vixana_g1_2@final"])
    options["core_g1"]["gpu"].update(gpu_members=["kumo"], lane_watchdog_coef=[3.0 * 2**30, 0.0])
    bundle = {**_table("binary", 300, seed=1), **copy.deepcopy(options), "memory_cap_mb": 4096}
    out = compat.run_bundle("v6_0_gpu_off", bundle)
    assert seen == [[]] and "lane_off_rule" in out["route"]


@pytest.mark.skipif(not FULL, reason="needs the GPU venv (full profile)")
def test_nvml_default_equals_vram_defaults():
    from backend.vixana_engine.lanes.gpu import vram_defaults
    from backend.vixana_engine.policy.plan import nvml_context_default, nvml_total_gib

    assert nvml_context_default(nvml_total_gib()) == vram_defaults()["context_rows"]
