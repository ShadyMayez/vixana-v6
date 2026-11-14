"""G-final in the app: the GPU engine's fit/predict copy is the frozen research arm ``vixana_g1_2@final``.

The equivalence runs need the GPU venv, the Kumo-Tabular weights and an idle GPU; without them they are skipped.
``VIXANA_GPU_PYTHON`` / ``VIXANA_MODELS_DIR`` point at the venv and the weights; the frozen arm runs from
``VIXANA_RESEARCH_ROOT`` (a checkout whose ``artifacts/models`` holds the weights, since the frozen lane reads them
from its own tree), by default this checkout.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from backend.automl import gpu_engine
from backend.automl import vixana_core_g_final as G
from backend.automl.vixana_engines import get_engine

REPO = Path(__file__).resolve().parents[2]
WORKER = Path(__file__).with_name("g_final_equivalence_worker.py")


def test_g_final_options_match_the_freeze_and_v2_block():
    freeze = json.loads((REPO / "docs/research/core_g1_final_freeze.json").read_text())
    v2 = json.loads((REPO / "docs/research/vs_autogluon_v2_options.json").read_text())
    assert G.g_final_options() == freeze["options"] == v2["vixana_g1_2@final"]
    for rel in freeze["engine_sources_unchanged_since_g1_2_freeze"]:
        assert hashlib.sha256((REPO / rel).read_bytes()).hexdigest() == freeze["sources_sha256"][rel], rel


def test_engines_name_both_systems():
    assert get_engine("cpu").SYSTEM_NAME == "Vixana Core V5.7.1" and get_engine("cpu").available() == (True, "")
    assert get_engine("GPU").SYSTEM_NAME == "Vixana G-final" and get_engine("gpu").architecture == "g_final"
    with pytest.raises(ValueError):
        get_engine("tpu")


def test_gpu_reports_a_reason_when_the_venv_is_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("VIXANA_GPU_PYTHON", str(tmp_path / "missing" / "python"))
    ok, reason = gpu_engine.gpu_available(refresh=True)
    assert not ok and "GPU environment not found" in reason
    gpu_engine.gpu_status(refresh=True)  # do not leave the fake status cached


def test_plain_frames_round_trip():
    import pandas as pd
    df = pd.DataFrame({"a": [1.5, None, 3.0], "b": ["x", None, "z"], "c": [1, 2, 3], "d": [True, False, True]})
    back = gpu_engine.from_plain(gpu_engine.to_plain(df))
    pd.testing.assert_frame_equal(back, df)


def test_g_final_is_a_gate5_architecture_and_needs_the_gpu(monkeypatch):
    from fastapi.testclient import TestClient

    import backend.main as main_module
    from backend.automl.v6.gate5_types import MigrationPolicy, WorkloadKind
    from backend.automl.v6.migration import _ARCHITECTURE_ALIASES

    assert "g_final" in MigrationPolicy().known_architectures
    assert _ARCHITECTURE_ALIASES["vixana_g_final"] == "g_final"
    capabilities = main_module._get_gate5_adapter_registry().capabilities(
        policy=main_module.GATE5_MIGRATION_AUTHORITY.policy, workload=WorkloadKind.TRAINING_WORKER)
    g_final = capabilities["g_final"]
    assert g_final.selectable and g_final.runtime_capable and g_final.authorized
    assert g_final.adapter_identity == "backend.main._run_g_final_pipeline"
    monkeypatch.setattr("backend.automl.vixana_engines.gpu_available", lambda refresh=False: (False, "no CUDA GPU is visible"))
    reply = TestClient(main_module.app).post(
        "/run", files={"file": ("d.csv", b"x,y\n1,a\n2,b\n3,a\n4,b\n", "text/csv")},
        data={"target_col": "y", "goal_metric": "0.9", "max_minutes": "1", "architecture_mode": "g_final"})
    assert reply.status_code == 409 and "no CUDA GPU is visible" in reply.json()["detail"]


def _research_root() -> Path:
    raw = os.environ.get("VIXANA_RESEARCH_ROOT")
    return Path(raw) if raw else REPO


@pytest.mark.parametrize("task,rows", [("multiclass", 190), ("binary", 560), ("regression", 260)])
def test_g_final_app_equals_the_frozen_arm(task, rows, tmp_path):
    """Same seed and a budget that never binds: identical candidates, weights and held-out predictions."""
    ok, reason = gpu_engine.gpu_available(refresh=True)
    if not ok:
        pytest.skip(reason)
    root = _research_root()
    if not (root / "artifacts" / "models" / gpu_engine.KUMO_DIRNAME).is_dir():
        pytest.skip(f"the frozen arm reads Kumo from {root}/artifacts/models; set VIXANA_RESEARCH_ROOT")
    python, env = str(gpu_engine.gpu_python()), gpu_engine.worker_env()
    subprocess.run([python, str(WORKER), "app", task, str(rows), str(tmp_path)], check=True, cwd=REPO, env=env,
                   timeout=1800)
    subprocess.run([python, str(WORKER), "ref", str(tmp_path)], check=True, cwd=root,
                   env={**env, "PYTHONPATH": str(root)}, timeout=1800)
    app, ref = (json.loads((tmp_path / f"{side}.json").read_text()) for side in ("app", "ref"))
    assert app["route"] == ref["route"]
    assert app["candidates"] == ref["candidates"]
    assert app["scores"] == pytest.approx(ref["scores"], nan_ok=True)
    assert app["weights"] == pytest.approx(ref["weights"])
    assert any(name.startswith("gpu~kumo") for name in app["candidates"])  # the GPU lane ran
    np.testing.assert_allclose(np.asarray(app["predictions"]), np.asarray(ref["predictions"]), rtol=1e-6, atol=1e-6)
