import json
import logging
import pandas as pd
from pathlib import Path

from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.main import resolve_ollama_model
from backend.runtime_paths import load_operational_paths

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("Run3")

def main():
    paths = load_operational_paths()
    csv_path = paths.classification_dataset
    output_dir = paths.output_for("v5_live_run3")
    output_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(csv_path)
    logger.info("Loaded CSV from %s, shape=%s", csv_path, df.shape)

    model_name = resolve_ollama_model()
    logger.info("Resolved primary model for brain: %s", model_name)

    brain = OllamaBrain(
        ollama_url="http://127.0.0.1:11434/api/generate",
        model_name=model_name,
    )

    pipeline = V5Pipeline(
        brain=brain,
        run_dir=str(output_dir),
        target_metric=0.90,
    )

    logger.info("Starting V5 Pipeline Live Run 3 (Phase 3: RAS Percentiles + Bayesian OOF Target Encoding + 10-Seed Stacking)...")
    summary = pipeline.run(df_raw=df, target_col="Drafted")

    summary_file = output_dir / "v5_run_summary.json"
    logger.info("Run 3 completed. Summary saved to %s", summary_file)

    if summary_file.exists():
        data = json.loads(summary_file.read_text(encoding="utf-8"))
        print("\n" + "="*50)
        print("RUN 3 FINAL SUMMARY:")
        print(f"Source: {data.get('source')}")
        print(f"Model Family: {data.get('model_family')}")
        print(f"Validation Score (CV): {data.get('val_score')}")
        print(f"Holdout Score (Touchless): {data.get('holdout_score')}")
        print(f"Feasibility Warning: {data.get('feasibility_warning')}")
        print("="*50 + "\n")

if __name__ == "__main__":
    main()
