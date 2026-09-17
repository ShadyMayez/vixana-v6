from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import nbformat
import pandas as pd


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _json(payload: Any) -> str:
    return json.dumps(payload, indent=2, default=_json_default)


def _metrics_code(task_type: str) -> str:
    if task_type == "classification":
        return """
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score

def score_predictions(y_true, y_pred):
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "f1_weighted": float(f1_score(y_true, y_pred, average="weighted")),
        "precision_weighted": float(precision_score(y_true, y_pred, average="weighted", zero_division=0)),
        "recall_weighted": float(recall_score(y_true, y_pred, average="weighted", zero_division=0)),
    }
"""
    return """
from sklearn.metrics import r2_score, mean_squared_error, mean_absolute_error

def score_predictions(y_true, y_pred):
    return {
        "r2": float(r2_score(y_true, y_pred)),
        "rmse": float(mean_squared_error(y_true, y_pred, squared=False)),
        "mae": float(mean_absolute_error(y_true, y_pred)),
    }
"""


def copy_replay_assets(run_dir: Path, bundle_dir: Path, target_col: str, metrics: dict[str, Any], pipeline_config: dict[str, Any]) -> dict[str, str]:
    replay_dir = bundle_dir / "replay"
    examples_dir = bundle_dir / "examples"
    replay_dir.mkdir(parents=True, exist_ok=True)
    examples_dir.mkdir(parents=True, exist_ok=True)

    paths: dict[str, str] = {}
    val_src = run_dir / "processed_val.csv"
    y_src = run_dir / "y_val.csv"
    if val_src.exists():
        dest = replay_dir / "val_features.csv"
        shutil.copy2(val_src, dest)
        paths["val_features"] = str(dest.relative_to(bundle_dir))
    if y_src.exists():
        dest = replay_dir / "y_val.csv"
        shutil.copy2(y_src, dest)
        paths["y_val"] = str(dest.relative_to(bundle_dir))

    artifact = json.loads((bundle_dir / "artifact.json").read_text(encoding="utf-8"))
    manifest = json.loads((bundle_dir / "export_manifest.json").read_text(encoding="utf-8"))
    snapshot = {
        "target_col": target_col,
        "task_type": artifact.get("task_type"),
        "model_name": artifact.get("model_type"),
        "primary_format": manifest.get("primary_format"),
        "primary_model_file": manifest.get("primary_model_file"),
        "saved_validation_metrics": metrics,
        "pipeline_config": pipeline_config,
        "raw_feature_columns": artifact.get("raw_feature_columns", []),
        "dropped_columns": artifact.get("dropped_columns", []),
    }
    snapshot_path = replay_dir / "run_snapshot.json"
    snapshot_path.write_text(_json(snapshot), encoding="utf-8")
    paths["run_snapshot"] = str(snapshot_path.relative_to(bundle_dir))

    raw_cols = artifact.get("raw_feature_columns") or []
    if raw_cols and val_src.exists():
        sample = pd.read_csv(val_src).head(5)
        if set(raw_cols).issubset(sample.columns):
            template = sample[raw_cols]
        else:
            template = pd.DataFrame(columns=raw_cols)
    else:
        template = pd.DataFrame(columns=raw_cols)
    template_path = examples_dir / "new_data_template.csv"
    template.to_csv(template_path, index=False)
    paths["new_data_template"] = str(template_path.relative_to(bundle_dir))
    return paths


def write_how_to_use(
    bundle_dir: Path,
    manifest: dict[str, Any],
    artifact: dict[str, Any],
    metrics: dict[str, Any],
    replay_paths: dict[str, str],
) -> None:
    primary = manifest.get("primary_format", "unknown")
    primary_file = manifest.get("primary_model_file", "")
    raw_cols = artifact.get("raw_feature_columns", [])
    target = artifact.get("target_col", "target")
    task = artifact.get("task_type", "classification")

    content = f"""# How to use this Vixana model bundle

This folder is **self-contained**. You do not need the Vixana repository — only Python and the files listed below.

## Folder map

```
model_bundle/
├── HOW_TO_USE.md              ← this guide
├── inference.ipynb            ← step-by-step notebook (start here)
├── export_manifest.json       ← which model file format is primary
├── artifact.json              ← column contract for NEW data
├── model_metadata.json        ← training score and model name
├── {primary_file:<28} ← primary model ({primary})
├── preprocessor.joblib        ← sklearn preprocessing (if present)
├── pipeline.joblib            ← full sklearn pipeline fallback
├── portable_predict.py        ← inference library used by notebook + CLI
├── predict_standalone.py      ← command-line predictions
├── requirements.txt
├── replay/
│   ├── val_features.csv       ← validation features from training run
│   ├── y_val.csv              ← true validation labels
│   └── run_snapshot.json      ← saved metrics + pipeline settings
└── examples/
    └── new_data_template.csv  ← example column layout for new CSVs
```

## The three pieces (same idea as the Vixana training notebook)

| Piece | File(s) | Role |
|-------|---------|------|
| **Data** | Your CSV or `replay/val_features.csv` | Rows must match the contract in `artifact.json` |
| **Model** | `{primary_file}` | Native export — independent of Vixana source tree |
| **Process** | `preprocessor.joblib` + `portable_predict.py` | Same transforms as training, then predict |

## Data contract (critical)

**New predictions** — CSV must include these columns (target **not** required):

{chr(10).join(f'- `{c}`' for c in raw_cols) if raw_cols else '- (see artifact.json)'}

- Do **not** include columns listed in `dropped_columns` (they are removed automatically).
- Categorical / numeric types should match training data when possible.
- Target column for training was: **`{target}`** (task: **{task}**).

**Replay validation** — use bundled `replay/val_features.csv` + `replay/y_val.csv` to reproduce the saved score:

```json
{_json(metrics)}
```

## Quick commands

```bash
cd model_bundle
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# New data
python predict_standalone.py --input examples/new_data_template.csv --output predictions.csv

# Or open inference.ipynb in Jupyter
```

## Reverse workflow (training → export → you)

1. Vixana trained on your uploaded CSV with target `{target}`.
2. It saved processed splits, metrics, and this `model_bundle/`.
3. You copy `model_bundle/` to any machine.
4. You run `inference.ipynb` or `predict_standalone.py` with CSVs that match `artifact.json`.
5. Output is a `prediction` column — same logic as the validation replay cell in the notebook.

## Matching another dataset

Any new dataset that should behave like training must:

1. Use the **same feature columns** (or superset — extra columns are dropped if listed in `dropped_columns`).
2. Use the **same preprocessing path** (handled automatically via `preprocessor.joblib`).
3. Use the **same model file** (`{primary_file}`).

If replay metrics in the notebook match `run_snapshot.json` within rounding, your environment is wired correctly.
"""
    (bundle_dir / "HOW_TO_USE.md").write_text(content, encoding="utf-8")


def write_inference_notebook(
    bundle_dir: Path,
    manifest: dict[str, Any],
    artifact: dict[str, Any],
    metrics: dict[str, Any],
    replay_paths: dict[str, str],
) -> str:
    task_type = artifact.get("task_type", "classification")
    target_col = artifact.get("target_col", "target")
    primary_file = manifest.get("primary_model_file", "model.onnx")
    primary_format = manifest.get("primary_format", "onnx")
    raw_cols_json = _json(artifact.get("raw_feature_columns", []))
    metrics_json = _json(metrics)

    val_path = replay_paths.get("val_features", "replay/val_features.csv")
    y_path = replay_paths.get("y_val", "replay/y_val.csv")
    template_path = replay_paths.get("new_data_template", "examples/new_data_template.csv")

    setup_code = f"""from pathlib import Path
import json
import sys

import pandas as pd

BUNDLE_DIR = Path(".").resolve()
if str(BUNDLE_DIR) not in sys.path:
    sys.path.insert(0, str(BUNDLE_DIR))

from portable_predict import load_manifest, predict_frame, _prepare_raw

manifest = load_manifest(BUNDLE_DIR)
artifact = json.loads((BUNDLE_DIR / "artifact.json").read_text(encoding="utf-8"))
snapshot = json.loads((BUNDLE_DIR / "replay/run_snapshot.json").read_text(encoding="utf-8"))

print("Bundle:", BUNDLE_DIR)
print("Primary model:", manifest.get("primary_model_file"), f"({manifest.get('primary_format')})")
print("Task:", artifact.get("task_type"), "| Target was:", artifact.get("target_col"))
print("Raw feature columns:", len(artifact.get("raw_feature_columns", [])))"""

    replay_code = f"""# Replay validation — should match saved metrics in run_snapshot.json
VAL_PATH = BUNDLE_DIR / "{val_path}"
Y_PATH = BUNDLE_DIR / "{y_path}"

X_val = pd.read_csv(VAL_PATH)
_y_df = pd.read_csv(Y_PATH)
_target = artifact["target_col"]
y_val = _y_df[_target] if _target in _y_df.columns else _y_df.iloc[:, 0]

replay_preds = predict_frame(BUNDLE_DIR, manifest, artifact, X_val)
replay_metrics = score_predictions(y_val, replay_preds)

print("Replay metrics:", replay_metrics)
print("Saved metrics:  ", snapshot.get("saved_validation_metrics"))
replay_metrics"""

    new_data_code = f"""# Predict on new rows — CSV must match artifact.json columns
NEW_CSV = BUNDLE_DIR / "{template_path}"  # change path to your file

new_df = pd.read_csv(NEW_CSV)
prepared_preview = _prepare_raw(new_df, artifact)
print("Prepared shape:", prepared_preview.shape)
print(prepared_preview.head())

new_preds = predict_frame(BUNDLE_DIR, manifest, artifact, new_df)
out_path = BUNDLE_DIR / "predictions.csv"
pd.DataFrame({{"prediction": new_preds}}).to_csv(out_path, index=False)
print("Wrote", out_path)"""

    pipeline_fallback = """# Optional: exact sklearn pipeline fallback (Python + sklearn only)
import joblib

pipeline_path = BUNDLE_DIR / "pipeline.joblib"
if pipeline_path.exists():
    pipeline = joblib.load(pipeline_path)
    if (BUNDLE_DIR / "replay/val_features.csv").exists():
        X_val = pd.read_csv(BUNDLE_DIR / "replay/val_features.csv")
        pipe_preds = pipeline.predict(X_val)
        print("Pipeline replay sample:", pipe_preds[:5])"""

    nb = nbformat.v4.new_notebook()
    nb.cells = [
        nbformat.v4.new_markdown_cell(
            f"""# Vixana portable inference notebook

This notebook is generated from the **same run artifacts** as the main Vixana report (`../report.ipynb` in the parent run folder).

| Step | What you need |
|------|----------------|
| 1. Setup | This `model_bundle/` directory |
| 2. Replay | `replay/val_features.csv` + `replay/y_val.csv` |
| 3. New data | Any CSV with columns: see `artifact.json` |

**Primary model:** `{primary_file}` (`{primary_format}`)  
**Saved validation metrics:**

```json
{metrics_json}
```"""
        ),
        nbformat.v4.new_markdown_cell("## 1. Setup"),
        nbformat.v4.new_code_cell(setup_code),
        nbformat.v4.new_markdown_cell(
            f"""## 2. Data contract

Your **new** CSV files must include these feature columns (target `{target_col}` not required for inference):

```json
{raw_cols_json}
```"""
        ),
        nbformat.v4.new_code_cell(_metrics_code(task_type)),
        nbformat.v4.new_markdown_cell(
            "## 3. Replay validation (same score check)\n\n"
            "Runs the exported model on the bundled validation split. "
            "Metrics should be close to `run_snapshot.json` → `saved_validation_metrics`."
        ),
        nbformat.v4.new_code_cell(replay_code),
        nbformat.v4.new_markdown_cell(
            "## 4. Predict on new data\n\n"
            "Point `NEW_CSV` at your file. Columns must match the contract above."
        ),
        nbformat.v4.new_code_cell(new_data_code),
        nbformat.v4.new_markdown_cell("## 5. Optional: full sklearn pipeline"),
        nbformat.v4.new_code_cell(pipeline_fallback),
        nbformat.v4.new_markdown_cell(
            "## CLI equivalent\n\n"
            "```bash\n"
            "python predict_standalone.py --input your_data.csv --output predictions.csv\n"
            "```"
        ),
    ]

    notebook_path = bundle_dir / "inference.ipynb"
    notebook_path.write_text(nbformat.writes(nb), encoding="utf-8")
    return str(notebook_path)


def finalize_portable_bundle(
    run_dir: Path,
    bundle_dir: Path,
    manifest: dict[str, Any],
    artifact: dict[str, Any],
    metrics: dict[str, Any],
    pipeline_config: dict[str, Any],
    target_col: str,
) -> dict[str, str]:
    replay_paths = copy_replay_assets(run_dir, bundle_dir, target_col, metrics, pipeline_config)
    write_how_to_use(bundle_dir, manifest, artifact, metrics, replay_paths)
    notebook_path = write_inference_notebook(bundle_dir, manifest, artifact, metrics, replay_paths)
    return {"inference_notebook_path": notebook_path, **replay_paths}
