"""The GPU busy check ignores the app's own CUDA context (importing torch creates one) but not other programs."""

from __future__ import annotations

import os
import subprocess

from backend.automl import gpu_engine


def test_own_process_is_not_other_gpu_work(monkeypatch):
    lines = f"{os.getpid()}, 52\n999999, 1200\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=lines, stderr=""))
    assert gpu_engine._other_gpu_processes() == ["pid 999999 (1200 MiB)"]
