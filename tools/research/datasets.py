"""Benchmark task registry and verified loaders for RESEARCH_ONLY experiments.

Dataset and split bytes are checked against the SHA-256 pins recorded in
``docs/benchmark``; a mismatch stops the run. Rows keep OpenML source order and
zero-based string row IDs, matching the official split ARFF ``rowid`` column.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
MAIN_REPO = Path("/home/shady/Vixana-V6-automl")
DATA_DIR = REPO / "artifacts" / "research_data" / "openml"
PINS = REPO / "docs" / "benchmark" / "stage3_b0_official_split_pins.json"


@dataclass(frozen=True)
class BenchmarkTask:
    name: str
    openml_task_id: int
    dataset_id: int
    dataset_version: int
    target: str
    task_type: str            # BINARY | MULTICLASS | REGRESSION
    metric_id: str            # roc_auc | log_loss | mae
    dataset_file: str
    dataset_sha256: str | None
    positive_class: str | None = None

    @property
    def split_file(self) -> Path:
        return DATA_DIR / f"task_{self.openml_task_id}_splits.arff"

    @property
    def dataset_path(self) -> Path:
        local = DATA_DIR / self.dataset_file
        if local.exists():
            return local
        return MAIN_REPO / "artifacts" / "stage3_b0_credit_g_bounded_retrieval_20261026" / self.dataset_file


TASKS: dict[str, BenchmarkTask] = {
    "credit-g": BenchmarkTask(
        "credit-g", 168757, 31, 1, "class", "BINARY", "roc_auc", "credit-g.arff",
        "768be84ef749110d5fcac109a6541f2df190e8c6987e1dc432c0a4f29d0642f5", positive_class="bad",
    ),
    # SHA-256 recorded 2026-10-29 after the bytes matched the MD5 in OpenML metadata whose
    # JSON SHA-256 equals the values pinned in docs/benchmark/stage3_b0_protocol_decisions.md.
    "covertype": BenchmarkTask(
        "covertype", 7593, 1596, 4, "class", "MULTICLASS", "log_loss", "covertype.arff",
        "689d65323b4c24659de6116bb3d6f2250c9c1dfcfe4f348f07688583dea75edf",
    ),
    "california_housing": BenchmarkTask(
        "california_housing", 362423, 43939, 1, "median_house_value", "REGRESSION", "mae", "california_housing.arff",
        "c4d895f661384b4030fb560ad031bb82f3e826af3c64907217bb633c0db65386",
    ),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rows_digest(row_ids: list[str]) -> str:
    return hashlib.sha256(json.dumps([str(r) for r in row_ids], separators=(",", ":")).encode("ascii")).hexdigest()


def split_pin(task: BenchmarkTask) -> dict[str, Any]:
    for pin in json.loads(PINS.read_text()):
        if f"/{task.openml_task_id}/" in pin["effective_url"]:
            return pin
    raise KeyError(f"no official split pin for task {task.openml_task_id}")


def load_fold(task: BenchmarkTask, fold: int, repeat: int = 0) -> tuple[list[str], list[str], dict[str, Any]]:
    """Return (train_row_ids, test_row_ids, evidence) for an official OpenML fold, verified against pins."""
    pin = split_pin(task)
    actual = sha256_file(task.split_file)
    if actual != pin["artifact_sha256"]:
        raise RuntimeError(f"split ARFF SHA-256 {actual} differs from pin {pin['artifact_sha256']}")
    train, test = [], []
    rep_s, fold_s = str(repeat), str(fold)
    with task.split_file.open() as fh:
        for line in fh:
            if not line.startswith(("TRAIN", "TEST")):
                continue
            kind, rowid, rep, f = line.strip().split(",")[:4]
            if rep == rep_s and f == fold_s:
                (train if kind == "TRAIN" else test).append(rowid)
    train.sort(key=int)
    test.sort(key=int)
    member = next(m for m in pin["memberships"] if m["fold"] == fold and m["repeat"] == repeat)
    evidence = {
        "split_artifact_sha256": actual, "repeat": repeat, "fold": fold,
        "train_count": len(train), "test_count": len(test),
        "train_rows_digest": rows_digest(train), "test_rows_digest": rows_digest(test),
    }
    if (evidence["train_rows_digest"], evidence["test_rows_digest"]) != (member["train_rows_digest"], member["test_rows_digest"]):
        raise RuntimeError("fold membership digests differ from the official split pin")
    if set(train) & set(test):
        raise RuntimeError("official fold train/test overlap")
    return train, test, evidence


def load_dataset(task: BenchmarkTask) -> tuple[dict[str, list[Any]], list[Any], list[str], dict[str, Any]]:
    """Return (features, targets, class_order, evidence) in ARFF source order.

    Numeric attributes become floats (NaN → None); nominal attributes become str.
    ``class_order`` is the ARFF nominal declaration order of the target (empty for regression).
    """
    import numpy as np
    from scipy.io import arff

    path = task.dataset_path
    digest = sha256_file(path)
    if task.dataset_sha256 is not None and digest != task.dataset_sha256:
        raise RuntimeError(f"dataset SHA-256 {digest} differs from admitted {task.dataset_sha256}")
    data, meta = arff.loadarff(str(path))
    features: dict[str, list[Any]] = {}
    targets: list[Any] = []
    class_order: list[str] = []
    for name in meta.names():
        kind, domain = meta[name]
        col = data[name]
        if kind == "nominal":
            values = [None if v in (b"?", "?") else (v.decode() if isinstance(v, bytes) else str(v)) for v in col]
        else:
            values = [None if not np.isfinite(v) else float(v) for v in col.astype(float)]
        if name == task.target:
            targets = values
            class_order = list(domain) if kind == "nominal" else []
        else:
            features[_identifier(name)] = values
    if not targets:
        raise RuntimeError(f"target {task.target!r} absent from dataset")
    evidence = {"dataset_sha256": digest, "dataset_bytes": path.stat().st_size, "row_count": len(targets),
                "feature_count": len(features), "row_identity_digest": rows_digest([str(i) for i in range(len(targets))]),
                "class_order": class_order}
    return features, targets, class_order, evidence


def _identifier(name: str) -> str:
    out = "".join(c if c.isalnum() or c in "_.-" else "_" for c in name)
    return out if out[:1].isalpha() else f"f_{out}"
