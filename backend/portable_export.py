from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _unwrap_pipeline(model: Any) -> tuple[Any | None, Any, bool]:
    from sklearn.pipeline import Pipeline

    if isinstance(model, Pipeline):
        preprocessor = model.named_steps.get("preprocessor")
        estimator = model.named_steps.get("model")
        return preprocessor, estimator, True
    return None, model, False


def _estimator_family(estimator: Any, model_name: str) -> str:
    cls = type(estimator).__name__.lower()
    name = model_name.lower()
    if "catboost" in cls or "catboost" in name:
        return "catboost"
    if "xgb" in cls or "xgboost" in name:
        return "xgboost"
    if "lgbm" in cls or "lightgbm" in name or "lightgbm" in cls:
        return "lightgbm"
    return "sklearn"


def _prepare_raw_frame(df: pd.DataFrame, artifact: dict[str, Any]) -> pd.DataFrame:
    working = df.copy()
    for column in artifact.get("dropped_columns", []):
        working = working.drop(columns=[column], errors="ignore")
    for column in artifact.get("datetime_cols", []):
        if column in working.columns:
            parsed = pd.to_datetime(working[column], errors="coerce")
            working[f"{column}_year"] = parsed.dt.year
            working[f"{column}_month"] = parsed.dt.month
            working[f"{column}_day"] = parsed.dt.day
            working[f"{column}_weekday"] = parsed.dt.weekday
            working[f"{column}_is_weekend"] = parsed.dt.weekday.isin([5, 6]).astype(float)
            working = working.drop(columns=[column], errors="ignore")
    for column in artifact.get("raw_feature_columns", artifact.get("feature_columns", [])):
        if column not in working.columns:
            working[column] = pd.NA
    raw_cols = artifact.get("raw_feature_columns") or artifact.get("feature_columns", [])
    if raw_cols:
        working = working[raw_cols]
    return working


def _transform_features(df: pd.DataFrame, preprocessor: Any, artifact: dict[str, Any]) -> np.ndarray:
    if preprocessor is None:
        cols = artifact.get("model_feature_columns") or artifact.get("feature_columns", [])
        frame = df[cols] if cols else df
        return np.asarray(frame, dtype=np.float32)
    transformed = preprocessor.transform(df)
    if hasattr(transformed, "toarray"):
        transformed = transformed.toarray()
    return np.asarray(transformed, dtype=np.float32)


def export_catboost(estimator: Any, path: Path) -> None:
    estimator.save_model(str(path))


def export_xgboost(estimator: Any, path: Path) -> None:
    if hasattr(estimator, "save_model"):
        estimator.save_model(str(path))
        return
    booster = estimator.get_booster()
    booster.save_model(str(path))


def export_lightgbm(estimator: Any, path: Path) -> None:
    if hasattr(estimator, "booster_"):
        estimator.booster_.save_model(str(path))
        return
    estimator.save_model(str(path))


def export_sklearn_onnx(estimator: Any, path: Path, n_features: int) -> str | None:
    try:
        from skl2onnx import convert_sklearn
        from skl2onnx.common.data_types import FloatTensorType
    except Exception:
        return "skl2onnx not installed"

    try:
        initial_type = [("features", FloatTensorType([None, n_features]))]
        onnx_model = convert_sklearn(estimator, initial_types=initial_type, target_opset=15)
        with path.open("wb") as handle:
            handle.write(onnx_model.SerializeToString())
        return None
    except Exception as exc:
        return str(exc)


def export_native_formats(
    bundle_dir: Path,
    model: Any,
    model_name: str,
    task_type: str,
    artifact: dict[str, Any],
) -> dict[str, Any]:
    bundle_dir.mkdir(parents=True, exist_ok=True)
    preprocessor, estimator, is_pipeline = _unwrap_pipeline(model)

    manifest: dict[str, Any] = {
        "model_name": model_name,
        "task_type": task_type,
        "is_pipeline": is_pipeline,
        "formats": [],
        "primary_format": None,
        "primary_model_file": None,
        "preprocessor_file": None,
        "warnings": [],
    }

    if preprocessor is not None:
        pre_path = bundle_dir / "preprocessor.joblib"
        joblib.dump(preprocessor, pre_path)
        manifest["preprocessor_file"] = pre_path.name
        try:
            manifest["model_feature_columns"] = list(preprocessor.get_feature_names_out())
        except Exception:
            manifest["model_feature_columns"] = artifact.get("feature_columns", [])
    else:
        manifest["model_feature_columns"] = artifact.get("feature_columns", [])

    family = _estimator_family(estimator, model_name)
    n_features = len(manifest.get("model_feature_columns") or [])

    if family == "catboost":
        out = bundle_dir / "model.cbm"
        export_catboost(estimator, out)
        manifest["formats"].append({"id": "catboost_cbm", "file": out.name, "runtime": "catboost"})
        manifest["primary_format"] = "catboost_cbm"
        manifest["primary_model_file"] = out.name
    elif family == "xgboost":
        out = bundle_dir / "model.xgb.json"
        export_xgboost(estimator, out)
        manifest["formats"].append({"id": "xgboost_json", "file": out.name, "runtime": "xgboost"})
        manifest["primary_format"] = "xgboost_json"
        manifest["primary_model_file"] = out.name
    elif family == "lightgbm":
        out = bundle_dir / "model.lgb.txt"
        export_lightgbm(estimator, out)
        manifest["formats"].append({"id": "lightgbm_txt", "file": out.name, "runtime": "lightgbm"})
        manifest["primary_format"] = "lightgbm_txt"
        manifest["primary_model_file"] = out.name
    else:
        onnx_path = bundle_dir / "model.onnx"
        onnx_error = export_sklearn_onnx(estimator, onnx_path, max(n_features, 1))
        if onnx_error:
            manifest["warnings"].append(f"ONNX export skipped: {onnx_error}")
            skl_path = bundle_dir / "model.sklearn.joblib"
            joblib.dump(estimator, skl_path)
            manifest["formats"].append({"id": "sklearn_joblib", "file": skl_path.name, "runtime": "scikit-learn"})
            manifest["primary_format"] = "sklearn_joblib"
            manifest["primary_model_file"] = skl_path.name
        else:
            manifest["formats"].append({"id": "onnx", "file": onnx_path.name, "runtime": "onnxruntime"})
            manifest["primary_format"] = "onnx"
            manifest["primary_model_file"] = onnx_path.name

    # Full sklearn pipeline fallback (Python + same library versions)
    pipeline_path = bundle_dir / "pipeline.joblib"
    joblib.dump(model, pipeline_path)
    manifest["formats"].append({"id": "sklearn_pipeline_joblib", "file": pipeline_path.name, "runtime": "scikit-learn"})

    deployable_path = bundle_dir / "deployable.joblib"
    joblib.dump({**artifact, "model": model, "export_manifest": manifest}, deployable_path)
    manifest["formats"].append({"id": "deployable_joblib", "file": deployable_path.name, "runtime": "python-joblib"})

    manifest_path = bundle_dir / "export_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, default=_json_default), encoding="utf-8")
    return manifest


PREDICT_STANDALONE = '''
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from portable_predict import load_manifest, predict_frame


def main() -> None:
    parser = argparse.ArgumentParser(description="Vixana portable predictor")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--bundle-dir", default=".", help="Directory containing export_manifest.json")
    args = parser.parse_args()

    base = Path(args.bundle_dir).resolve()
    manifest = load_manifest(base)
    artifact_path = base / "artifact.json"
    artifact = json.loads(artifact_path.read_text(encoding="utf-8")) if artifact_path.exists() else {}

    df = pd.read_csv(args.input)
    preds = predict_frame(base, manifest, artifact, df)
    pd.DataFrame({"prediction": preds}).to_csv(args.output, index=False)
    print(f"Wrote {args.output} using format={manifest.get('primary_format')}")


if __name__ == "__main__":
    main()
'''.strip()


PORTABLE_PREDICT = '''
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


def load_manifest(bundle_dir: Path) -> dict[str, Any]:
    return json.loads((bundle_dir / "export_manifest.json").read_text(encoding="utf-8"))


def _prepare_raw(df: pd.DataFrame, artifact: dict[str, Any]) -> pd.DataFrame:
    working = df.copy()
    for column in artifact.get("dropped_columns", []):
        working = working.drop(columns=[column], errors="ignore")
    for column in artifact.get("datetime_cols", []):
        if column in working.columns:
            parsed = pd.to_datetime(working[column], errors="coerce")
            working[f"{column}_year"] = parsed.dt.year
            working[f"{column}_month"] = parsed.dt.month
            working[f"{column}_day"] = parsed.dt.day
            working[f"{column}_weekday"] = parsed.dt.weekday
            working[f"{column}_is_weekend"] = parsed.dt.weekday.isin([5, 6]).astype(float)
            working = working.drop(columns=[column], errors="ignore")
    raw_cols = artifact.get("raw_feature_columns") or artifact.get("feature_columns", [])
    for column in raw_cols:
        if column not in working.columns:
            working[column] = pd.NA
    return working[raw_cols] if raw_cols else working


def _transform(df: pd.DataFrame, bundle_dir: Path, manifest: dict[str, Any], artifact: dict[str, Any]) -> np.ndarray:
    prepared = _prepare_raw(df, artifact)
    pre_file = manifest.get("preprocessor_file")
    if pre_file:
        preprocessor = joblib.load(bundle_dir / pre_file)
        matrix = preprocessor.transform(prepared)
        if hasattr(matrix, "toarray"):
            matrix = matrix.toarray()
        return np.asarray(matrix, dtype=np.float32)
    cols = manifest.get("model_feature_columns") or artifact.get("feature_columns", [])
    return np.asarray(prepared[cols], dtype=np.float32)


def predict_frame(bundle_dir: Path, manifest: dict[str, Any], artifact: dict[str, Any], df: pd.DataFrame):
    fmt = manifest.get("primary_format")
    model_file = manifest.get("primary_model_file")
    if not model_file:
        raise RuntimeError("export_manifest.json missing primary_model_file")

    X = _transform(df, bundle_dir, manifest, artifact)
    path = bundle_dir / model_file

    if fmt == "catboost_cbm":
        from catboost import CatBoostClassifier, CatBoostRegressor

        task = manifest.get("task_type", "classification")
        model = CatBoostClassifier() if task == "classification" else CatBoostRegressor()
        model.load_model(str(path))
        return model.predict(X)

    if fmt == "xgboost_json":
        import xgboost as xgb

        booster = xgb.Booster()
        booster.load_model(str(path))
        dmatrix = xgb.DMatrix(X)
        return booster.predict(dmatrix)

    if fmt == "lightgbm_txt":
        import lightgbm as lgb

        booster = lgb.Booster(model_file=str(path))
        return booster.predict(X)

    if fmt == "onnx":
        import onnxruntime as ort

        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        input_name = session.get_inputs()[0].name
        outputs = session.run(None, {input_name: X.astype(np.float32)})
        result = outputs[0]
        if getattr(result, "ndim", 1) > 1 and result.shape[1] == 1:
            result = result.ravel()
        return result

    if fmt == "sklearn_joblib":
        model = joblib.load(path)
        return model.predict(X)

    pipeline = joblib.load(bundle_dir / "pipeline.joblib")
    prepared = _prepare_raw(df, artifact)
    return pipeline.predict(prepared)


def predict_proba_frame(bundle_dir: Path, manifest: dict[str, Any], artifact: dict[str, Any], df: pd.DataFrame):
    if manifest.get("task_type") != "classification":
        raise ValueError("predict_proba only applies to classification tasks")
    preds = predict_frame(bundle_dir, manifest, artifact, df)
    return preds
'''.strip()


def write_predict_scripts(bundle_dir: Path) -> None:
    (bundle_dir / "portable_predict.py").write_text(PORTABLE_PREDICT + "\n", encoding="utf-8")
    (bundle_dir / "predict_standalone.py").write_text(PREDICT_STANDALONE + "\n", encoding="utf-8")


def validate_export(bundle_dir: Path, manifest: dict[str, Any], artifact: dict[str, Any]) -> str:
    try:
        sample_cols = artifact.get("raw_feature_columns") or artifact.get("feature_columns", [])
        if not sample_cols:
            return "no feature columns in artifact"
        row = {col: 0.0 for col in sample_cols}
        df = pd.DataFrame([row])
        predict_module_path = bundle_dir / "portable_predict.py"
        if not predict_module_path.exists():
            return "portable_predict.py missing"

        import importlib.util
        import sys

        bundle_str = str(bundle_dir.resolve())
        if bundle_str not in sys.path:
            sys.path.insert(0, bundle_str)

        spec = importlib.util.spec_from_file_location("vixana_portable_predict", predict_module_path)
        if spec is None or spec.loader is None:
            return "could not load portable_predict"
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.predict_frame(bundle_dir, manifest, artifact, df)
        return ""
    except Exception as exc:
        return str(exc)
