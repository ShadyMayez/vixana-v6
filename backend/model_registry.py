from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from .agents import compute_metrics
from .portable_export import _prepare_raw_frame


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _json_dumps(payload: Any) -> str:
    return json.dumps(payload, default=_json_default, sort_keys=True)


def _json_loads(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except Exception:
        return fallback


def dataset_hash_from_profile(profile: dict[str, Any], target_col: str) -> str:
    base = {
        "target_col": target_col,
        "n_rows": profile.get("n_rows"),
        "n_cols": profile.get("n_cols"),
        "task_type": profile.get("task_type"),
        "dtypes": profile.get("dtypes", {}),
        "datetime_cols": profile.get("datetime_cols", []),
        "high_cardinality_cols": profile.get("high_cardinality_cols", []),
    }
    return hashlib.sha256(_json_dumps(base).encode("utf-8")).hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class PredictionResult:
    predictions: list[Any]
    probabilities: list[Any]
    drift_report: dict[str, Any]
    output_path: str = ""


class ModelRegistry:
    def __init__(self, db_path: str | Path, outputs_dir: str | Path) -> None:
        self.db_path = Path(db_path)
        self.outputs_dir = Path(outputs_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._deployable_cache: dict[str, tuple[float, Any, dict[str, Any]]] = {}
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS model_registry (
                    model_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    target_col TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    metric_name TEXT NOT NULL,
                    metric_value REAL NOT NULL,
                    dataset_hash TEXT NOT NULL,
                    run_dir TEXT NOT NULL,
                    model_path TEXT NOT NULL,
                    bundle_dir TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    trust_json TEXT NOT NULL,
                    artifacts_json TEXT NOT NULL,
                    notes TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_model_registry_run_id ON model_registry(run_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_model_registry_metric ON model_registry(metric_value DESC)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS prediction_logs (
                    id INTEGER PRIMARY KEY,
                    model_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    row_count INTEGER NOT NULL,
                    input_hash TEXT NOT NULL,
                    output_path TEXT NOT NULL,
                    drift_json TEXT NOT NULL
                )
                """
            )

    def _next_version(self, run_id: str) -> int:
        with self._connect() as conn:
            value = conn.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 FROM model_registry WHERE run_id = ?",
                (run_id,),
            ).fetchone()[0]
        return int(value)

    def register_run(
        self,
        *,
        run_id: str,
        run_dir: Path,
        target_col: str,
        profile: dict[str, Any],
        pipeline_config: dict[str, Any],
        metrics: dict[str, Any],
        trust_status: dict[str, Any],
        artifacts: dict[str, Any],
        notes: str = "",
    ) -> dict[str, Any]:
        model_path = Path(artifacts.get("model_path") or run_dir / "model.joblib")
        bundle_dir = Path(artifacts.get("model_bundle_dir") or run_dir / "model_bundle")
        metric_name = "accuracy" if profile.get("task_type") == "classification" else "r2"
        metric_value = float(metrics.get(metric_name, pipeline_config.get("score", 0.0)) or 0.0)
        version = self._next_version(run_id)
        model_id = f"{run_id}_v{version}"
        now = utc_now_iso()
        dataset_hash = dataset_hash_from_profile(profile, target_col)
        status = "production_ready" if trust_status.get("production_ready") else "experimental"
        metadata = {
            "pipeline": pipeline_config,
            "profile_summary": {
                "n_rows": profile.get("n_rows"),
                "n_cols": profile.get("n_cols"),
                "task_type": profile.get("task_type"),
                "imbalance_ratio": profile.get("imbalance_ratio"),
                "validation_strategy": artifacts.get("validation_strategy", ""),
            },
        }
        record = {
            "model_id": model_id,
            "run_id": run_id,
            "version": version,
            "status": status,
            "created_at": now,
            "updated_at": now,
            "target_col": target_col,
            "task_type": profile.get("task_type", ""),
            "model_name": pipeline_config.get("model", ""),
            "metric_name": metric_name,
            "metric_value": metric_value,
            "dataset_hash": dataset_hash,
            "run_dir": str(run_dir),
            "model_path": str(model_path),
            "bundle_dir": str(bundle_dir),
            "metadata": metadata,
            "metrics": metrics,
            "trust": trust_status,
            "artifacts": artifacts,
            "notes": notes,
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO model_registry (
                    model_id, run_id, version, status, created_at, updated_at,
                    target_col, task_type, model_name, metric_name, metric_value,
                    dataset_hash, run_dir, model_path, bundle_dir, metadata_json,
                    metrics_json, trust_json, artifacts_json, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    model_id,
                    run_id,
                    version,
                    status,
                    now,
                    now,
                    target_col,
                    record["task_type"],
                    record["model_name"],
                    metric_name,
                    metric_value,
                    dataset_hash,
                    str(run_dir),
                    str(model_path),
                    str(bundle_dir),
                    _json_dumps(metadata),
                    _json_dumps(metrics),
                    _json_dumps(trust_status),
                    _json_dumps(artifacts),
                    notes,
                ),
            )
        return record

    def _row_to_record(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "model_id": row["model_id"],
            "run_id": row["run_id"],
            "version": row["version"],
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "target_col": row["target_col"],
            "task_type": row["task_type"],
            "model_name": row["model_name"],
            "metric_name": row["metric_name"],
            "metric_value": row["metric_value"],
            "dataset_hash": row["dataset_hash"],
            "run_dir": row["run_dir"],
            "model_path": row["model_path"],
            "bundle_dir": row["bundle_dir"],
            "metadata": _json_loads(row["metadata_json"], {}),
            "metrics": _json_loads(row["metrics_json"], {}),
            "trust": _json_loads(row["trust_json"], {}),
            "artifacts": _json_loads(row["artifacts_json"], {}),
            "notes": row["notes"],
        }

    def get_model(self, model_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM model_registry WHERE model_id = ?", (model_id,)).fetchone()
        return self._row_to_record(row) if row else None

    def list_models(self, limit: int = 100, include_experimental: bool = True) -> list[dict[str, Any]]:
        query = "SELECT * FROM model_registry"
        params: list[Any] = []
        if not include_experimental:
            query += " WHERE status IN ('approved', 'production_ready')"
        query += " ORDER BY metric_value DESC, created_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_record(row) for row in rows]

    def update_status(self, model_id: str, status: str, notes: str = "") -> dict[str, Any]:
        allowed = {"registered", "experimental", "production_ready", "approved", "archived"}
        if status not in allowed:
            raise ValueError(f"Unsupported model status: {status}")
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE model_registry SET status = ?, notes = ?, updated_at = ? WHERE model_id = ?",
                (status, notes, now, model_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(model_id)
        record = self.get_model(model_id)
        if record is None:
            raise KeyError(model_id)
        return record

    def delete_model(self, model_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM model_registry WHERE model_id = ?", (model_id,))
            return cursor.rowcount > 0

    def scan_run_leaderboard(self, limit: int = 100) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for run_dir in sorted(self.outputs_dir.glob("run_*"), reverse=True):
            metrics_path = run_dir / "validation_metrics.json"
            pipeline_path = run_dir / "pipeline_config.json"
            profile_path = run_dir / "profile.json"
            outcome_path = run_dir / "run_outcome_status.json"
            if not metrics_path.exists() or not pipeline_path.exists():
                continue
            metrics = _json_loads(metrics_path.read_text(encoding="utf-8"), {})
            pipeline = _json_loads(pipeline_path.read_text(encoding="utf-8"), {})
            profile = _json_loads(profile_path.read_text(encoding="utf-8"), {}) if profile_path.exists() else {}
            outcome = _json_loads(outcome_path.read_text(encoding="utf-8"), {}) if outcome_path.exists() else {}
            metric_name = "accuracy" if profile.get("task_type") == "classification" else "r2"
            rows.append(
                {
                    "run_id": run_dir.name,
                    "model_id": "",
                    "status": outcome.get("final_status", "artifact_only"),
                    "model_name": pipeline.get("model", ""),
                    "metric_name": metric_name,
                    "metric_value": float(metrics.get(metric_name, pipeline.get("score", 0.0)) or 0.0),
                    "task_type": profile.get("task_type", ""),
                    "target_col": profile.get("target_col", ""),
                    "run_dir": str(run_dir),
                    "source": "artifact_scan",
                }
            )
        rows.sort(key=lambda item: float(item.get("metric_value", 0.0)), reverse=True)
        return rows[:limit]

    def leaderboard(self, limit: int = 100) -> list[dict[str, Any]]:
        registered = [{**item, "source": "registry"} for item in self.list_models(limit=limit)]
        seen_runs = {item["run_id"] for item in registered}
        scanned = [item for item in self.scan_run_leaderboard(limit=limit) if item["run_id"] not in seen_runs]
        combined = registered + scanned
        combined.sort(key=lambda item: float(item.get("metric_value", 0.0)), reverse=True)
        return combined[:limit]

    def _load_deployable(self, record: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
        bundle_dir = Path(record["bundle_dir"])
        deployable_path = bundle_dir / "deployable.joblib"
        if deployable_path.exists():
            key, mtime = str(deployable_path), deployable_path.stat().st_mtime
            cached = self._deployable_cache.get(key)
            if cached is not None and cached[0] == mtime:
                return cached[1], cached[2]
            payload = joblib.load(deployable_path)
            if len(self._deployable_cache) >= 4:
                self._deployable_cache.pop(next(iter(self._deployable_cache)))
            self._deployable_cache[key] = (mtime, payload["model"], payload)
            return payload["model"], payload
        model_path = Path(record["model_path"])
        if not model_path.exists():
            model_path = bundle_dir / "pipeline.joblib"
        if not model_path.exists():
            raise FileNotFoundError(f"No model artifact found for {record['model_id']}")
        artifact_path = bundle_dir / "artifact.json"
        artifact = _json_loads(artifact_path.read_text(encoding="utf-8"), {}) if artifact_path.exists() else {}
        return joblib.load(model_path), artifact

    def _drift_report(self, record: dict[str, Any], df: pd.DataFrame, artifact: dict[str, Any]) -> dict[str, Any]:
        expected = list(artifact.get("raw_feature_columns") or artifact.get("feature_columns") or [])
        incoming = list(df.columns)
        numeric_null_pct = {
            column: float(df[column].isna().mean())
            for column in incoming
            if pd.api.types.is_numeric_dtype(df[column])
        }
        return {
            "row_count": int(len(df)),
            "expected_columns": expected,
            "missing_columns": [column for column in expected if column not in incoming],
            "extra_columns": [column for column in incoming if column not in expected and column != record.get("target_col")],
            "numeric_null_pct": numeric_null_pct,
            "status": "schema_warning" if any(column not in incoming for column in expected) else "ok",
        }

    def predict_frame(
        self,
        model_id: str,
        df: pd.DataFrame,
        *,
        output_path: str | Path | None = None,
        log_prediction: bool = True,
    ) -> PredictionResult:
        record = self.get_model(model_id)
        if record is None:
            raise KeyError(model_id)
        model, artifact = self._load_deployable(record)
        prepared = _prepare_raw_frame(df, artifact)
        predictions = model.predict(prepared)
        probabilities: list[Any] = []
        if record.get("task_type") == "classification" and hasattr(model, "predict_proba"):
            try:
                probabilities = model.predict_proba(prepared).tolist()
            except Exception:
                probabilities = []
        result_df = df.copy()
        result_df["prediction"] = predictions
        if probabilities:
            result_df["prediction_proba"] = [json.dumps(item, default=_json_default) for item in probabilities]
        if output_path is None:
            scoring_dir = self.outputs_dir / "scoring"
            scoring_dir.mkdir(parents=True, exist_ok=True)
            output_path = scoring_dir / f"{model_id}_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}_predictions.csv"
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        result_df.to_csv(output_path, index=False)
        drift = self._drift_report(record, df, artifact)
        if log_prediction:
            self.log_prediction(model_id, df, output_path, drift)
        return PredictionResult(
            predictions=json.loads(json.dumps(pd.Series(predictions).tolist(), default=_json_default)),
            probabilities=probabilities,
            drift_report=drift,
            output_path=str(output_path),
        )

    def evaluate_final_test(self, model_id: str, df: pd.DataFrame, target_col: str) -> dict[str, Any]:
        record = self.get_model(model_id)
        if record is None:
            raise KeyError(model_id)
        if target_col not in df.columns:
            result = self.predict_frame(model_id, df, log_prediction=False)
            return {
                "has_target": False,
                "prediction_output_path": result.output_path,
                "drift_report": result.drift_report,
            }
        y_true = df[target_col]
        X = df.drop(columns=[target_col])
        result = self.predict_frame(model_id, X, log_prediction=False)
        y_pred = pd.Series(result.predictions)
        if record.get("task_type") == "classification":
            _, artifact = self._load_deployable(record)
            classes = list(artifact.get("target_classes") or [])
            if classes:
                class_to_index = {str(label): index for index, label in enumerate(classes)}
                mapped = y_true.astype(str).map(class_to_index)
                if not mapped.isna().any():
                    y_true = mapped.astype(int)
        y_proba = None
        if result.probabilities:
            try:
                y_proba = pd.DataFrame(result.probabilities).iloc[:, -1]
            except Exception:
                y_proba = None
        metrics = compute_metrics(record.get("task_type", "classification"), y_true, y_pred, y_proba)
        return {
            "has_target": True,
            "metrics": metrics,
            "prediction_output_path": result.output_path,
            "drift_report": result.drift_report,
        }

    def log_prediction(self, model_id: str, df: pd.DataFrame, output_path: Path, drift_report: dict[str, Any]) -> None:
        input_hash = hashlib.sha256(pd.util.hash_pandas_object(df, index=True).values.tobytes()).hexdigest()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO prediction_logs (model_id, created_at, row_count, input_hash, output_path, drift_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    model_id,
                    utc_now_iso(),
                    int(len(df)),
                    input_hash,
                    str(output_path),
                    _json_dumps(drift_report),
                ),
            )

    def prediction_logs(self, model_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT created_at, row_count, input_hash, output_path, drift_json
                FROM prediction_logs
                WHERE model_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (model_id, limit),
            ).fetchall()
        return [
            {
                "created_at": row["created_at"],
                "row_count": row["row_count"],
                "input_hash": row["input_hash"],
                "output_path": row["output_path"],
                "drift": _json_loads(row["drift_json"], {}),
            }
            for row in rows
        ]
