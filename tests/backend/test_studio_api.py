"""Vixana Studio backend: Gate 5 knows core_v5_7, the Core V5.7 runner writes its outputs, the studio router reads them."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

import backend.main as main_module
from backend.automl.v6.gate5_types import MigrationPolicy
from backend.automl.v6.production_dispatch import WorkloadKind
from backend.model_registry import ModelRegistry
from backend.studio_api import build_studio_router


def test_core_v5_7_is_a_known_selectable_gate5_architecture():
    assert "core_v5_7" in MigrationPolicy().known_architectures
    capabilities = main_module._get_gate5_adapter_registry().capabilities(
        policy=main_module.GATE5_MIGRATION_AUTHORITY.policy, workload=WorkloadKind.TRAINING_WORKER)
    core = capabilities["core_v5_7"]
    assert core.selectable and core.runtime_capable and core.authorized
    assert core.adapter_identity == "backend.main._run_core_v5_7_pipeline"
    assert capabilities["v5_pipeline"].selectable  # the fallback stays available
    assert main_module.GATE5_MIGRATION_AUTHORITY.policy.default_architecture == "v5_pipeline"


def _dataset(path: Path, n: int = 240) -> Path:
    rng = np.random.default_rng(5)
    df = pd.DataFrame({"x1": rng.normal(size=n), "x2": rng.normal(size=n), "shop": rng.choice(["a", "b", "c"], n)})
    df["label"] = np.where(df["x1"] + (df["shop"] == "a") > 0.4, "buy", "skip")
    df.to_csv(path, index=False)
    return path


def test_core_v5_7_runner_writes_model_notebook_and_registers(tmp_path, monkeypatch):
    monkeypatch.setattr(main_module, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(main_module, "MODEL_REGISTRY", ModelRegistry(tmp_path / "registry.db", tmp_path))
    monkeypatch.setattr(main_module, "CORE_V5_7_MIN_SECONDS", 30)
    monkeypatch.setenv("VIXANA_CORE_THREADS", "2")
    run_id = "run_studio_test"
    run_dir = tmp_path / run_id
    run_dir.mkdir()
    csv = _dataset(run_dir / "shop.csv")
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    main_module.ensure_run_runtime(run_id)
    try:
        main_module._run_core_v5_7_pipeline(run_id, csv, "label", 0.9, task_type_override="classification",
                                            requested_max_minutes=0.5)
        state = main_module.RUNS[run_id]
        assert state["status"] == "completed", state.get("error")
        core = state["core_v5_7"]
        assert core["task_type"] == "BINARY" and core["metric_id"] == "roc_auc"
        assert core["execution_class"] == "PRODUCTION"
        for name in ("model/vixana_core_v5_7_model.pkl", "model_bundle/deployable.joblib", "leaderboard.json",
                     "metrics.json", "vixana_core_v5_7_setup.ipynb"):
            assert (run_dir / name).is_file(), name
        notebook = json.loads((run_dir / "vixana_core_v5_7_setup.ipynb").read_text())
        code = ["".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"]
        # the notebook rebuilds the model in plain code: it never imports Vixana and uses only its own folder
        assert all("backend" not in c and "vixana_engines" not in c and "/home/" not in c for c in code)
        assert any("def prepare(" in c for c in code) and any("def make_models(" in c for c in code)
        assert any("StratifiedKFold" in c for c in code) and any("vixana_scores(" in c for c in code)
        oof = pd.read_csv(run_dir / "oof_predictions.csv", dtype={"target": str})
        assert {"row", "target", "prediction", "prob_buy", "prob_skip"} <= set(oof.columns)
        saved = json.loads((run_dir / "core_v5_7_summary.json").read_text())
        assert saved["target_col"] == "label" and saved["dataset"] == "shop.csv"
        model_id = state["registry_model_id"]
        result = main_module.MODEL_REGISTRY.predict_frame(model_id, pd.read_csv(csv).drop(columns=["label"]).head(8),
                                                          log_prediction=False)
        assert set(result.predictions) <= {"buy", "skip"} and len(result.probabilities) == 8

        app = FastAPI()
        router, jupyter = build_studio_router(runs=main_module.RUNS, outputs_dir=tmp_path, repo_root=tmp_path,
                                              list_files=main_module.list_run_files,
                                              registry=main_module.MODEL_REGISTRY)
        app.include_router(router)
        client = TestClient(app)
        assert client.post(f"/studio/jobs/{run_id}/name", json={"name": "shop-test"}).status_code == 200
        jobs = client.get("/studio/jobs").json()["jobs"]
        assert jobs[0]["run_id"] == run_id and jobs[0]["name"] == "shop-test" and jobs[0]["status"] == "completed"
        detail = client.get(f"/studio/jobs/{run_id}").json()
        assert detail["core_v5_7"]["leaderboard"] and detail["notebook_path"] == f"{run_id}/vixana_core_v5_7_setup.ipynb"
        assert "model/vixana_core_v5_7_model.pkl" in detail["files"]
        assert client.get("/studio/jobs/run_missing").status_code == 404
        assert client.get("/studio/jupyter").json()["status"] == "Stopped"

        main_module.RUNS.pop(run_id)  # after a restart the job is read back from its output folder
        restored = client.get(f"/studio/jobs/{run_id}").json()
        assert restored["status"] == "completed" and restored["core_v5_7"]["metric_id"] == "roc_auc"
        assert jupyter.status()["installed"] in (True, False)
    finally:
        main_module.RUNS.pop(run_id, None)


def test_prediction_download_refuses_paths_outside_scoring(tmp_path):
    app = FastAPI()
    router, _ = build_studio_router(runs={}, outputs_dir=tmp_path, repo_root=tmp_path, list_files=lambda p: [],
                                    registry=None)
    app.include_router(router)
    (tmp_path / "scoring").mkdir()
    (tmp_path / "scoring" / "p.csv").write_text("prediction\n1\n")
    (tmp_path / "secret.csv").write_text("x\n")
    client = TestClient(app)
    assert client.get("/studio/predictions/p.csv").text == "prediction\n1\n"
    assert client.get("/studio/predictions/..%2Fsecret.csv").status_code == 404


def test_job_routes_refuse_run_ids_that_are_not_jobs(tmp_path):
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    router, _ = build_studio_router(runs={}, outputs_dir=outputs, repo_root=tmp_path, list_files=lambda p: [],
                                    registry=None)
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    assert client.get("/studio/jobs/..").status_code == 404
    assert client.post("/studio/jobs/../name", json={"name": "x"}).status_code in (404, 405)
    assert client.post("/studio/jobs/..%2F..%2Fx/name", json={"name": "x"}).status_code == 404
    assert not (tmp_path / "studio_job.json").exists()
