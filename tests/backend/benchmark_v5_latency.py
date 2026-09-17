import json
import logging
import time
from pathlib import Path
import numpy as np
import pandas as pd

from backend.brain.v4.ollama_brain import OllamaBrain, evict_ollama_model
from backend.brain.v5.v5_pipeline import V5Pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("V5Benchmark")


def generate_benchmark_dataset(n_rows: int = 500) -> pd.DataFrame:
    """Generate a realistic imbalanced mixed tabular benchmark dataset."""
    np.random.seed(42)

    # 5 continuous features
    f1 = np.random.normal(50, 15, n_rows)
    f2 = np.random.exponential(scale=2.0, size=n_rows)  # skewed feature
    f3 = np.random.uniform(0, 100, n_rows)
    f4 = np.random.normal(0, 1, n_rows)
    f5 = f1 * 0.5 + f3 * 0.2 + np.random.normal(0, 5, n_rows)

    # 3 categorical features
    cat1 = np.random.choice(["TypeA", "TypeB", "TypeC"], size=n_rows, p=[0.6, 0.3, 0.1])
    cat2 = np.random.choice(["Low", "Medium", "High"], size=n_rows, p=[0.5, 0.3, 0.2])
    cat3 = np.random.choice(["X", "Y"], size=n_rows, p=[0.7, 0.3])

    # Imbalanced binary target (~15% minority class ratio)
    target_prob = 1 / (1 + np.exp(-(f1 * 0.02 + f2 * 0.1 + (cat1 == "TypeC") * 1.5 - 2.5)))
    target = (np.random.uniform(0, 1, n_rows) < target_prob).astype(int)

    df = pd.DataFrame({
        "num_age": f1,
        "num_income": f2,
        "num_score": f3,
        "num_balance": f4,
        "num_ratio": f5,
        "cat_type": cat1,
        "cat_level": cat2,
        "cat_flag": cat3,
        "target": target,
    })
    df.name = "benchmark_imbalanced_mixed"
    return df


def run_latency_benchmark(run_dir: str = "v5_benchmark_run") -> dict:
    """Runs the V5 pipeline with high-precision timing instrumentation."""
    out_dir = Path(run_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = generate_benchmark_dataset(n_rows=500)
    logger.info("Generated benchmark dataset: %d rows x %d cols (target min_class_ratio=%.2f)",
                len(df), len(df.columns) - 1,
                df["target"].value_counts().min() / len(df))

    brain = OllamaBrain()
    pipeline = V5Pipeline(brain, run_dir=str(out_dir), target_metric=0.88)

    # Instrumentation counters and timing accumulators
    stage_timings = {
        "stage1_total_s": 0.0,
        "stage1_calls": 0,
        "stage2_total_s": 0.0,
        "stage2_calls": 0,
        "stage3_total_s": 0.0,
        "stage3_calls": 0,
        "vram_swaps_count": 0,
        "vram_swap_total_s": 0.0,
    }

    # Wrap stage entry points with timer decorators
    orig_stage1_run = pipeline.stage1.run
    orig_stage2_run = pipeline.stage2.run
    orig_stage3_run = pipeline.stage3.run

    def timed_stage1(*args, **kwargs):
        t0 = time.perf_counter()
        res = orig_stage1_run(*args, **kwargs)
        elapsed = time.perf_counter() - t0
        stage_timings["stage1_total_s"] += elapsed
        stage_timings["stage1_calls"] += 1
        logger.info("[Benchmark Instrumentation] Stage 1 pass completed in %.2fs", elapsed)
        return res

    def timed_stage2(*args, **kwargs):
        t0 = time.perf_counter()
        res = orig_stage2_run(*args, **kwargs)
        elapsed = time.perf_counter() - t0
        stage_timings["stage2_total_s"] += elapsed
        stage_timings["stage2_calls"] += 1
        logger.info("[Benchmark Instrumentation] Stage 2 pass completed in %.2fs", elapsed)
        return res

    def timed_stage3(*args, **kwargs):
        t0 = time.perf_counter()
        res = orig_stage3_run(*args, **kwargs)
        elapsed = time.perf_counter() - t0
        stage_timings["stage3_total_s"] += elapsed
        stage_timings["stage3_calls"] += 1
        logger.info("[Benchmark Instrumentation] Stage 3 pass completed in %.2fs", elapsed)
        return res

    pipeline.stage1.run = timed_stage1
    pipeline.stage2.run = timed_stage2
    pipeline.stage3.run = timed_stage3

    # Instrument VRAM model swap eviction
    import backend.brain.v4.ollama_brain as ollama_module
    orig_evict = ollama_module.evict_ollama_model

    def timed_evict(model_name, *args, **kwargs):
        t0 = time.perf_counter()
        res = orig_evict(model_name, *args, **kwargs)
        elapsed = time.perf_counter() - t0
        stage_timings["vram_swaps_count"] += 1
        stage_timings["vram_swap_total_s"] += elapsed
        logger.info("[Benchmark Instrumentation] Model eviction of '%s' completed in %.2fs", model_name, elapsed)
        return res

    ollama_module.evict_ollama_model = timed_evict

    # Execute full pipeline end-to-end
    logger.info("Starting V5 end-to-end benchmark execution...")
    t_start = time.perf_counter()

    pipeline_result = pipeline.run(df, target_col="target")

    total_wall_clock = time.perf_counter() - t_start
    logger.info("Pipeline execution completed in %.2fs", total_wall_clock)

    # Collect report statistics
    llm_stats = brain.stats()

    benchmark_report = {
        "dataset": {
            "name": df.name,
            "n_rows": len(df),
            "n_cols": len(df.columns) - 1,
            "min_class_ratio": round(float(df["target"].value_counts().min() / len(df)), 2),
        },
        "performance": {
            "total_wall_clock_seconds": round(total_wall_clock, 2),
            "stage1_duration_seconds": round(stage_timings["stage1_total_s"], 2),
            "stage1_passes": stage_timings["stage1_calls"],
            "stage2_duration_seconds": round(stage_timings["stage2_total_s"], 2),
            "stage2_passes": stage_timings["stage2_calls"],
            "stage3_duration_seconds": round(stage_timings["stage3_total_s"], 2),
            "stage3_passes": stage_timings["stage3_calls"],
            "vram_swaps_count": stage_timings["vram_swaps_count"],
            "vram_swap_duration_seconds": round(stage_timings["vram_swap_total_s"], 2),
        },
        "llm_stats": llm_stats,
        "pipeline_result": {
            "best_model": pipeline_result.get("model", pipeline_result.get("model_family", "unknown")),
            "val_score": round(float(pipeline_result.get("val_score", 0.0)), 4),
            "holdout_score": round(float(pipeline_result.get("holdout_score", 0.0)), 4) if pipeline_result.get("holdout_score") is not None else None,
            "source": pipeline_result.get("source", "unknown"),
        },
    }

    report_path = out_dir / "v5_latency_benchmark.json"
    report_path.write_text(json.dumps(benchmark_report, indent=2), encoding="utf-8")
    logger.info("Saved benchmark report to %s", report_path)

    return benchmark_report


if __name__ == "__main__":
    report = run_latency_benchmark()
    print("\n" + "=" * 60)
    print(" VIXANA V5 END-TO-END LATENCY BENCHMARK REPORT ")
    print("=" * 60)
    print(f" Dataset:               {report['dataset']['name']} ({report['dataset']['n_rows']} rows x {report['dataset']['n_cols']} cols)")
    print(f" Total Wall-Clock Time: {report['performance']['total_wall_clock_seconds']}s")
    print(f"   - Stage 1 Duration:  {report['performance']['stage1_duration_seconds']}s ({report['performance']['stage1_passes']} pass)")
    print(f"   - Stage 2 Duration:  {report['performance']['stage2_duration_seconds']}s ({report['performance']['stage2_passes']} pass)")
    print(f"   - Stage 3 Duration:  {report['performance']['stage3_duration_seconds']}s ({report['performance']['stage3_passes']} pass)")
    print(f" VRAM Eviction Swaps:   {report['performance']['vram_swaps_count']} swaps ({report['performance']['vram_swap_duration_seconds']}s total overhead)")
    print(f" LLM Calls:             {report['llm_stats']['total_calls']} calls ({report['llm_stats']['total_elapsed_seconds']}s total LLM time)")
    print(f" Best Model:            {report['pipeline_result']['best_model']}")
    print(f" Validation Score:      {report['pipeline_result']['val_score']}")
    print(f" Holdout Score:         {report['pipeline_result']['holdout_score']}")
    print("=" * 60 + "\n")
