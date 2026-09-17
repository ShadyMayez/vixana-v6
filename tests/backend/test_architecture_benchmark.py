from backend.runtime.architecture_benchmark import run_architecture_benchmark


def test_architecture_benchmark_writes_comparison_artifact(tmp_path):
    payload = run_architecture_benchmark(
        run_id="run_bench",
        output_dir=tmp_path,
        runners={
            "legacy_linear": lambda: {"best_score": 0.8, "best_model_name": "HistGB", "target_met": False},
            "brain_v2_executor": lambda: {"best_score": 0.75, "best_model_name": "CatBoost", "target_met": False},
            "hybrid_v3": lambda: {"best_score": 0.81, "best_model_name": "HistGB", "target_met": False},
        },
    )

    assert payload["path"].endswith("architecture_benchmark.json")
    assert len(payload["comparison"]) == 3

