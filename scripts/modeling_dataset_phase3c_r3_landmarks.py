"""Isolated, development-only dataset-level landmark evidence interface.

The caller supplies an explicit trusted partition boundary. No candidate OOF
outcomes or protected evaluation labels are accepted by this API.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
import platform
import threading
import time
from typing import Any, Mapping

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_name] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""

import numpy as np
import pandas as pd
import psutil
import scipy
import sklearn

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.preprocessing_search import generate_development_folds
from modeling_dataset_phase2b_characterize import (
    SEED as HISTORICAL_SEED, encoder, landmark_models, landmark_score,
    preserve_training_classes, profile_fold, raw_frame,
)

PROTOCOL_VERSION = "vixana.phase3c-r3.dataset-level-landmark/1.0"
EVIDENCE_SCHEMA_VERSION = "vixana.phase3c-r3.selector-evidence/1.0"
CANONICALIZATION_VERSION = "json-sort-keys-compact-utf8/1.0"
MODEL_NAMES = ("linear", "tree", "extra_trees", "hgb", "knn", "gaussian_nb")
DIFFERENCES = (("tree_minus_linear", "tree", "linear"),
               ("hgb_minus_linear", "hgb", "linear"),
               ("hgb_minus_tree", "hgb", "tree"),
               ("knn_minus_linear", "knn", "linear"))


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


@dataclass(frozen=True)
class AuthorizedTrainingBoundary:
    family_id: str
    dataset_id: str
    dataset_version_sha256: str
    allowed_row_ids_sha256: str
    expected_feature_schema_sha256: str
    expected_target_schema_sha256: str
    role: str
    allowed_family_ids: frozenset[str]
    sealed_confirmatory_family_ids: frozenset[str]
    protected_row_ids: frozenset[str]
    authority_manifest_sha256: str


def _verified_payload(raw: bytes, boundary: AuthorizedTrainingBoundary) -> tuple[dict[str, Any], list[str]]:
    if boundary.role not in {"CERTIFIED_DEVELOPMENT", "TEST_AUTHORIZED_TRAINING"}:
        raise ValueError("UNAUTHORIZED_PARTITION_ROLE")
    if boundary.family_id not in boundary.allowed_family_ids:
        raise ValueError("FAMILY_NOT_IN_AUTHORIZED_TRAINING_ALLOWLIST")
    if boundary.family_id in boundary.sealed_confirmatory_family_ids:
        raise ValueError("SEALED_CONFIRMATORY_ACCESS_DENIED")
    if hashlib.sha256(raw).hexdigest() != boundary.dataset_version_sha256:
        raise ValueError("INPUT_PARTITION_DIGEST_MISMATCH")
    payload = json.loads(raw)
    if any("protected" in key.lower() or "candidate_oof" in key.lower() or "candidate_result" in key.lower()
           for key in payload):
        raise ValueError("FORBIDDEN_SELECTOR_INPUT_FIELD")
    if payload.get("source_family_id") != boundary.family_id or payload.get("source_dataset_id") != boundary.dataset_id:
        raise ValueError("DATASET_IDENTITY_MISMATCH")
    if payload.get("task_type") != "BINARY":
        raise ValueError("BINARY_TASK_REQUIRED")
    rows = [f"r{i}" for i in range(len(payload.get("targets", [])))]
    if not rows or digest(rows) != boundary.allowed_row_ids_sha256:
        raise ValueError("AUTHORIZED_ROW_SET_MISMATCH")
    if set(rows) & boundary.protected_row_ids:
        raise ValueError("PROTECTED_LABEL_ACCESS_DENIED")
    if len(payload["targets"]) != len(rows) or len(set(map(str, payload["targets"]))) != 2:
        raise ValueError("INVALID_BINARY_TARGET")
    if any(len(v) != len(rows) for v in payload["data"].values()):
        raise ValueError("FEATURE_ROW_ALIGNMENT_FAILURE")
    return payload, rows


def compute_selector_evidence(raw: bytes, boundary: AuthorizedTrainingBoundary, *,
                              seed: int = HISTORICAL_SEED,
                              code_sha256: str,
                              include_profile: bool = True) -> dict[str, Any]:
    """Compute one authorized dataset-level vector before candidate OOF inputs exist."""
    payload, rows = _verified_payload(raw, boundary)
    x, numeric, categorical = raw_frame(payload)
    y = np.asarray(payload["targets"])
    classes = sorted(map(str, set(y)))
    feature_schema = {"columns": list(x.columns), "numeric": numeric, "categorical": categorical}
    target_schema = {"task": "BINARY", "classes": classes, "target_type": "string_labels"}
    if digest(feature_schema) != boundary.expected_feature_schema_sha256:
        raise ValueError("FEATURE_SCHEMA_DIGEST_MISMATCH")
    if digest(target_schema) != boundary.expected_target_schema_sha256:
        raise ValueError("TARGET_SCHEMA_DIGEST_MISMATCH")
    source_sha = hashlib.sha256(raw).hexdigest()
    partition_digest = digest({"source_sha256": source_sha, "row_ids": rows,
                               "targets_sha256": digest(list(map(str, y))),
                               "feature_schema_sha256": digest(feature_schema)})
    folds = generate_development_folds(rows, num_folds=5, seed=seed,
                                       task_type=TaskType.BINARY, targets=y)
    # Historical rare-class development families may use 3 folds.
    if min(np.unique(y, return_counts=True)[1]) < 5:
        folds = generate_development_folds(rows, num_folds=3, seed=seed,
                                           task_type=TaskType.BINARY, targets=y)
    proc = psutil.Process()
    cpu_before = sum(proc.cpu_times()[:2])
    peak_rss = [proc.memory_info().rss]
    stopping = threading.Event()

    def sample_memory():
        while not stopping.wait(.02):
            peak_rss[0] = max(peak_rss[0], proc.memory_info().rss)

    monitor = threading.Thread(target=sample_memory, daemon=True)
    monitor.start()
    begin = time.monotonic()
    profile_seconds = 0.0
    preprocessing_seconds = 0.0
    landmark_fit_score_seconds = 0.0
    fold_profiles = []
    results = []
    try:
        for index, fold in enumerate(folds):
            train_ids = list(fold.fold_train_row_ids)
            valid_ids = list(fold.fold_val_row_ids)
            train_idx = np.asarray([int(v[1:]) for v in train_ids], dtype=int)
            valid_idx = np.asarray([int(v[1:]) for v in valid_ids], dtype=int)
            if set(train_ids) & set(valid_ids) or set(train_ids + valid_ids) != set(rows):
                raise ValueError("INTERNAL_FOLD_PARTITION_FAILURE")
            if include_profile:
                started = time.monotonic()
                fold_profiles.append(profile_fold(x, y, numeric, categorical, train_idx, "BINARY"))
                profile_seconds += time.monotonic() - started
            rng = np.random.default_rng(HISTORICAL_SEED + index)
            full_train = train_idx
            if len(train_idx) > 2000:
                train_idx = np.sort(rng.choice(train_idx, 2000, replace=False))
            train_idx = preserve_training_classes(train_idx, full_train, y, rng)
            if len(valid_idx) > 2000:
                valid_idx = np.sort(rng.choice(valid_idx, 2000, replace=False))
            x_train, x_val = x.iloc[train_idx], x.iloc[valid_idx]
            y_train, y_val = y[train_idx], y[valid_idx]
            if categorical:
                x_train = x_train.copy()
                x_val = x_val.copy()
                for column in categorical:
                    x_train[column] = x_train[column].astype("string").fillna("__MISSING__").astype(str)
                    x_val[column] = x_val[column].astype("string").fillna("__MISSING__").astype(str)
            prep_start = time.monotonic()
            prep = encoder(numeric, categorical)
            t = np.asarray(prep.fit_transform(x_train), dtype=float)
            v = np.asarray(prep.transform(x_val), dtype=float)
            preprocessing_seconds += time.monotonic() - prep_start
            for name, model in landmark_models("BINARY").items():
                fit_start = time.monotonic()
                try:
                    if set(map(str, y_train)) != set(classes):
                        raise ValueError("BOUNDED_SAMPLE_LOST_CLASS")
                    model.fit(t, y_train)
                    loss = landmark_score("BINARY", model, v, y_val, classes)
                    if not math.isfinite(loss):
                        raise ValueError("NONFINITE_LANDMARK_LOSS")
                    status, reason = "COMPLETED", None
                except (ValueError, TypeError, FloatingPointError) as exc:
                    loss, status, reason = None, "FIT_EXCEPTION", f"{type(exc).__name__}: {str(exc)[:160]}"
                seconds = time.monotonic() - fit_start
                landmark_fit_score_seconds += seconds
                results.append({"fold_index": index, "model": name, "status": status,
                                "canonical_loss": loss, "failure_reason": reason,
                                "runtime_seconds": seconds,
                                "fold_digest": fold.fold_digest,
                                "full_inner_train_row_ids_sha256": digest(train_ids),
                                "full_inner_validation_row_ids_sha256": digest(valid_ids),
                                "fit_sample_row_ids_sha256": digest([rows[j] for j in train_idx]),
                                "score_sample_row_ids_sha256": digest([rows[j] for j in valid_idx]),
                                "preprocessing_fit_row_ids_sha256": digest([rows[j] for j in train_idx]),
                                "preprocessing_identity": "historical-Phase2B-encoder", "metric": "1-minus-ROC-AUC"})
    finally:
        stopping.set()
        monitor.join(timeout=1)
        peak_rss[0] = max(peak_rss[0], proc.memory_info().rss)
    elapsed = time.monotonic() - begin
    cpu_seconds = sum(proc.cpu_times()[:2]) - cpu_before
    fold_frame = pd.DataFrame(results)
    good = fold_frame[fold_frame.status == "COMPLETED"]
    features = {}
    for name in MODEL_NAMES:
        values = good.loc[good.model == name, "canonical_loss"]
        features[name] = float(values.mean()) if len(values) else None
    for name, a, b in DIFFERENCES:
        features[name] = features[a] - features[b] if features[a] is not None and features[b] is not None else None
    profile = {}
    if fold_profiles:
        frame = pd.DataFrame(fold_profiles)
        profile = {name: (float(value) if pd.notna(value) else None)
                   for name, value in frame.mean(numeric_only=True).items()}
    provenance = {"dataset_id": boundary.dataset_id, "family_id": boundary.family_id,
                  "dataset_version_sha256": source_sha,
                  "authorized_training_partition_sha256": partition_digest,
                  "authorized_row_ids_sha256": boundary.allowed_row_ids_sha256,
                  "feature_schema_sha256": digest(feature_schema),
                  "target_schema_sha256": digest(target_schema),
                  "canonicalization_version": CANONICALIZATION_VERSION,
                  "profiling_code_sha256": code_sha256,
                  "landmark_protocol_version": PROTOCOL_VERSION,
                  "split_seed": seed,
                  "fold_membership_sha256": digest([f.to_dict() for f in folds]),
                  "authority_manifest_sha256": boundary.authority_manifest_sha256,
                  "runtime_versions": {"python": platform.python_version(), "numpy": np.__version__,
                                       "pandas": pd.__version__, "scipy": scipy.__version__,
                                       "sklearn": sklearn.__version__}}
    core = {"schema_version": EVIDENCE_SCHEMA_VERSION, "provenance": provenance,
            "landmarks": features, "profile": profile,
            "fold_receipts": results,
            "cost": {"profile_wall_seconds": profile_seconds,
                     "shared_preprocessing_wall_seconds": preprocessing_seconds,
                     "landmark_fit_score_wall_seconds": landmark_fit_score_seconds,
                     "total_wall_seconds": elapsed, "cpu_seconds": cpu_seconds,
                     "peak_process_rss_bytes": peak_rss[0],
                     "completed_landmarker_cells": int((fold_frame.status == "COMPLETED").sum()),
                     "failed_landmarker_cells": int((fold_frame.status != "COMPLETED").sum()),
                     "cache_status": "FRESH_COMPUTE"}}
    core["evidence_generation_receipt_sha256"] = digest(core)
    core["deterministic_feature_sha256"] = digest({"provenance": provenance,
                                                    "landmarks": features, "profile": profile})
    return core
