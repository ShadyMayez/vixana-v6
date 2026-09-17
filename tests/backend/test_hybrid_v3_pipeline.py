import pandas as pd

from backend.runtime.architecture_mode import resolve_architecture_mode
from backend.runtime.hybrid_v3_pipeline import run_hybrid_v3_pipeline


def test_hybrid_v3_pipeline_writes_required_artifacts(tmp_path, monkeypatch):
    run_id = "run_hybrid_shell"
    monkeypatch.setenv("VIXANA_ALLOW_UNGOVERNED", "1")
    csv_path = tmp_path / "data.csv"
    pd.DataFrame({"x": [1, 2, 3, 4], "target": [0, 1, 0, 1]}).to_csv(csv_path, index=False)
    state = {"artifacts": {}, "started_at": 0.0, "best_score": 0.0, "target_score": 0.9}

    def fake_legacy(*args, **kwargs):
        state["stage"] = "completed"
        state["best_score"] = 0.91
        state["best_model_name"] = "HistGradientBoosting"
        state["evaluated_finalists"] = 3
        state["families_tried"] = ["HistGradientBoosting"]
        state["export_from_keeper"] = True
        state["artifacts"]["model_path"] = str(tmp_path / "model.joblib")

    run_hybrid_v3_pipeline(
        run_id=run_id,
        csv_path=csv_path,
        target_col="target",
        goal_metric=0.9,
        max_minutes=1,
        output_dir=tmp_path,
        state=state,
        legacy_runner=fake_legacy,
        config={},
        mode_resolution=resolve_architecture_mode("hybrid_v3", config={}),
    )

    run_dir = tmp_path / run_id
    for name in [
        "hybrid_v3_run_summary.json",
        "hybrid_v3_capability_pass_report.json",
        "hybrid_v3_seeded_hypotheses.json",
        "hybrid_v3_traffic_decisions.jsonl",
        "hybrid_v3_loop_governor_report.json",
        "hybrid_v3_memory_snapshot.json",
        "hybrid_v3_stage3_gate_report.json",
        "hybrid_v3_artifact_index.json",
        "architecture_benchmark.json",
    ]:
        assert (run_dir / name).exists()
    assert state["hybrid_v3_primary_trainer"] == "legacy_linear_v1"
