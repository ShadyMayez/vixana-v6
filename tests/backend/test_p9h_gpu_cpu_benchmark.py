"""P9H item 3 — GATED structural test for the GPU-vs-CPU benchmark harness.

Only asserts the harness runs both paths and returns records with the expected shape.
Does NOT assert GPU is faster than CPU — that is the UNGATED finding, reported separately.
"""
from __future__ import annotations

from backend.agents.gpu_cpu_benchmark import run_benchmark


def test_gpu_cpu_benchmark_runs_both_paths():
    records = run_benchmark(n_rows=200, n_features=20, max_epochs=3)
    assert set(records.keys()) == {"cpu", "gpu"}
    for device, record in records.items():
        assert record["device_requested"] == device
        assert record["wall_clock_seconds"] > 0
        assert record["fit_backend"] == "torch"
