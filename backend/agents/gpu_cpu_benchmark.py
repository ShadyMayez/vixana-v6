"""P9H item 2 — GPU-vs-CPU wall-clock benchmark for VixanaTabularNNClassifier.

Forces device="cuda" and device="cpu" on the same synthetic dataset/fold/seed and reports
wall-clock. UNGATED when run standalone (real hardware, real timing) — the gate only
exercises the harness's structure (test_gpu_cpu_benchmark_runs_both_paths), not the timing
comparison itself.
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd


def _synthetic_data(n_rows: int, n_features: int, seed: int = 0) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    X = pd.DataFrame(
        {f"f{i}": rng.normal(size=n_rows) for i in range(n_features)}
    )
    y = (X.sum(axis=1) > 0).astype(int).to_numpy()
    return X, y


def run_benchmark(n_rows: int = 5000, n_features: int = 30, max_epochs: int = 50, seed: int = 42) -> dict[str, dict[str, Any]]:
    from backend.agents.custom_tabular_nn import VixanaTabularNNClassifier

    X, y = _synthetic_data(n_rows, n_features, seed=seed)
    records: dict[str, dict[str, Any]] = {}
    for device in ("cpu", "gpu"):
        torch_device = "cuda" if device == "gpu" else "cpu"
        model = VixanaTabularNNClassifier(
            max_epochs=max_epochs, patience=max(2, max_epochs // 5),
            random_state=seed, device=torch_device,
        )
        start = time.perf_counter()
        model.fit(X, y)
        elapsed = time.perf_counter() - start
        records[device] = {
            "device_requested": device,
            "wall_clock_seconds": elapsed,
            "fit_backend": model.fit_backend_,
            "n_rows": n_rows,
            "n_features": n_features,
            "max_epochs": max_epochs,
        }
    return records


if __name__ == "__main__":
    import json
    import subprocess

    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
    ).stdout.strip()
    results = run_benchmark()
    print(json.dumps({"commit": commit, "results": results}, indent=2))
