"""Offline, loader-only B0 probe. Execute only in the restricted bubblewrap harness.

This runs the pinned OpenML parser and AMLB DataFrameSplitter. It does not fit,
score, dispatch a benchmark, or grant dataset admission. The NumPy import shim
and AMLB package-startup bypass are explicit in the observation.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import sys
import types


def _fail(message: str) -> None:
    raise ValueError(message)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ids_digest(indices) -> str:
    digest = hashlib.sha256(b"[")
    for pos, index in enumerate(sorted(int(value) for value in indices)):
        if pos:
            digest.update(b",")
        digest.update(json.dumps(str(index)).encode("ascii"))
    digest.update(b"]")
    return digest.hexdigest()


def _semantic_value(value, attribute, pd):
    if pd.isna(value):
        return ["missing"]
    if attribute["type"] == "nominal":
        return ["nominal", str(value)]
    return ["numeric", float(value).hex()]


def _semantic_row(values, attributes, pd) -> bytes:
    return json.dumps([_semantic_value(value, attribute, pd)
                       for value, attribute in zip(values, attributes, strict=True)],
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _source_rows(path: Path, width: int):
    started = False
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        for line in stream:
            stripped = line.strip()
            if not stripped or stripped.startswith("%"):
                continue
            if not started:
                if stripped.lower() == "@data":
                    started = True
                continue
            values = next(csv.reader([stripped], delimiter=",", quotechar="'",
                                     escapechar="\\", skipinitialspace=True, strict=True))
            if len(values) != width:
                _fail("source row width changed")
            yield [None if value == "?" else value for value in values]


def _install_import_compatibility(np):
    # OpenML 0.13.1 imports an unrelated sklearn extension which uses the
    # removed NumPy 1.x sctypes table. This reconstructs only that type table.
    np.sctypes = {
        "int": [np.int8, np.int16, np.int32, np.int64],
        "uint": [np.uint8, np.uint16, np.uint32, np.uint64],
        "float": [np.float16, np.float32, np.float64],
        "complex": [np.complex64, np.complex128],
        "others": [np.bool_, np.object_, np.str_, np.bytes_],
    }


def _load_amlb_module():
    # Import the actual pinned loader module while avoiding amlb/__init__.py,
    # which imports benchmark dispatch and unrelated framework modules.
    for name, path in (("amlb", "/work/amlb"),
                       ("amlb.datasets", "/work/amlb/datasets")):
        package = types.ModuleType(name)
        package.__path__ = [path]
        package.__package__ = name
        sys.modules[name] = package
    module = importlib.import_module("amlb.datasets.openml")
    from amlb import resources
    from amlb.utils import Namespace
    resources.from_configs(Namespace(input_dir="/work", output_dir="/work",
                                     user_dir="/work", root_dir="/work",
                                     openml=Namespace(infer_dtypes=False)))
    return module


def probe(task_id: int, manifest_path: Path, data_root: Path, work_root: Path) -> dict:
    import numpy as np
    _install_import_compatibility(np)
    import openml
    import pandas as pd
    import arff

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["digest"] != "58207315157aecd7a29bec4c41773180d39ec5a115cac6ab9188e437f11c0f75":
        _fail("unrecognized source-content manifest")
    pinned = next((entry for entry in manifest["tasks"] if entry["task_id"] == task_id), None)
    if pinned is None:
        _fail("unrecognized task")
    source = pinned["source"]
    correspondence = pinned["correspondence"]
    attributes = source["attributes"]
    raw_source = data_root / f"{task_id}-source.arff"
    raw_split = data_root / f"{task_id}-official-split.arff"
    if (_sha256(raw_source) != source["content_sha256"]
            or _sha256(raw_split) != correspondence["official_split_artifact_sha256"]):
        _fail("pinned input byte mismatch")
    metadata_path = data_root / f"{task_id}-dataset-metadata.json"
    task_meta_path = data_root / f"{task_id}-task-metadata.json"
    if (_sha256(metadata_path) != source["dataset_metadata_sha256"]
            or _sha256(task_meta_path) != source["task_metadata_sha256"]):
        _fail("pinned metadata byte mismatch")
    metadata = json.loads(metadata_path.read_text())["data_set_description"]
    task_meta = json.loads(task_meta_path.read_text())["task"]
    task_pin = source["task"]
    if (int(metadata["id"]) != task_pin["dataset_id"]
            or int(metadata["version"]) != task_pin["dataset_version"]
            or int(task_meta["task_id"]) != task_id
            or metadata["default_target_attribute"] != source["target"]):
        _fail("metadata task or dataset mismatch")

    cache = work_root / "cache" / str(task_id)
    cache.mkdir(parents=True, exist_ok=True)
    source_copy = cache / "source.arff"
    split_copy = cache / "split.arff"
    for path in (source_copy, split_copy, cache / "source.pkl.py3",
                 cache / "split.pkl.py3"):
        path.unlink(missing_ok=True)
    shutil.copyfile(raw_source, source_copy)
    shutil.copyfile(raw_split, split_copy)
    if (_sha256(source_copy) != source["content_sha256"]
            or _sha256(split_copy) != correspondence["official_split_artifact_sha256"]):
        _fail("isolated cache copy mismatch")
    source_copy.chmod(0o444)
    split_copy.chmod(0o444)

    dataset = openml.datasets.OpenMLDataset(
        name=metadata["name"], description=metadata.get("description"),
        data_format="arff", dataset_id=task_pin["dataset_id"],
        version=task_pin["dataset_version"],
        default_target_attribute=source["target"],
        row_id_attribute=metadata.get("row_id_attribute"),
        ignore_attribute=metadata.get("ignore_attribute"),
        md5_checksum=metadata["md5_checksum"], data_file=str(source_copy))
    X, y, categorical, names = dataset.get_data(
        target=source["target"], dataset_format="dataframe")
    target_index = source["target_index"]
    expected_names = [name for i, name in enumerate(source["column_ids"])
                      if i != target_index]
    if (len(X) != source["row_count"] or len(y) != source["row_count"]
            or list(X.columns) != expected_names or names != expected_names
            or y.name != source["target"] or list(X.index) != list(range(len(X)))
            or list(y.index) != list(range(len(y)))):
        _fail("OpenML row count, order, feature membership, or target separation mismatch")
    if categorical != [attribute["type"] == "nominal" for i, attribute in enumerate(attributes)
                       if i != target_index]:
        _fail("OpenML categorical indicator mismatch")

    row_fingerprints: list[bytes] = []
    row_digest = hashlib.sha256()
    missing_counts = [0] * len(attributes)
    observed_labels: set[str] = set()
    loaded_rows = zip(X.itertuples(index=False, name=None), y, strict=True)
    count = 0
    for source_values, (features, target) in zip(
            _source_rows(raw_source, len(attributes)), loaded_rows, strict=True):
        loaded_values = list(features)
        loaded_values.insert(target_index, target)
        source_semantics = _semantic_row(source_values, attributes, pd)
        loaded_semantics = _semantic_row(loaded_values, attributes, pd)
        if source_semantics != loaded_semantics:
            _fail(f"OpenML source-to-loader row mismatch at {count}")
        fingerprint = hashlib.sha256(loaded_semantics).digest()
        row_fingerprints.append(fingerprint)
        row_digest.update(fingerprint)
        for i, value in enumerate(loaded_values):
            if pd.isna(value):
                missing_counts[i] += 1
        if source["target_type"] == "nominal":
            observed_labels.add(str(target))
        count += 1
    if count != source["row_count"] or missing_counts != source["missing_counts"]:
        _fail("OpenML full population or missing-value mismatch")
    declared = source["target_declared_domain"]
    loaded_classes = list(y.cat.categories) if source["target_type"] == "nominal" else None
    if declared is not None and (loaded_classes != declared or observed_labels != set(declared)):
        _fail("OpenML class identity or order mismatch")
    openml_digest = row_digest.hexdigest()

    array_X, array_y, array_categorical, array_names = dataset.get_data(
        target=source["target"], dataset_format="array")
    if (array_X.shape != (count, len(expected_names)) or array_y.shape != (count,)
            or array_names != expected_names or array_categorical != categorical):
        _fail("OpenML array projection shape or schema mismatch")
    precision_changes = {}
    for column, name in enumerate(expected_names):
        attribute = next(item for item in attributes if item["name"] == name)
        observed = array_X[:, column]
        frame_column = X[name]
        if int(np.isnan(observed).sum()) != int(frame_column.isna().sum()):
            _fail("OpenML array feature missing-value mismatch")
        if attribute["type"] == "nominal":
            if not hasattr(frame_column, "cat"):
                _fail("OpenML nominal feature lacks reversible categorical representation")
            codes = frame_column.cat.codes.to_numpy()
            expected = codes.astype(np.float32)
            expected[codes == -1] = np.nan
            if not np.array_equal(observed, expected, equal_nan=True):
                _fail("OpenML array categorical encoding mismatch")
        else:
            frame_numeric = frame_column.to_numpy(dtype=np.float64)
            changed = int(np.count_nonzero(
                (observed.astype(np.float64) != frame_numeric)
                & ~np.isnan(frame_numeric)))
            if changed:
                precision_changes[name] = changed
    if declared is not None:
        codes = y.cat.codes.to_numpy().astype(np.float32)
        if not np.array_equal(array_y, codes):
            _fail("OpenML array target class encoding mismatch")
        array_target_mapping = {str(index): label for index, label in enumerate(declared)}
        array_target_precision_changes = 0
    else:
        array_target_mapping = None
        array_target_precision_changes = int(np.count_nonzero(
            array_y.astype(np.float64) != y.to_numpy(dtype=np.float64)))
        if int(np.isnan(array_y).sum()) != 0:
            _fail("OpenML array target missing-value mismatch")

    task_kwargs = dict(task_type_id=int(task_meta["task_type_id"]),
                       task_type=task_meta["task_type"],
                       data_set_id=task_pin["dataset_id"],
                       target_name=source["target"], task_id=task_id)
    if source["target_type"] == "nominal":
        task = openml.tasks.OpenMLClassificationTask(
            **task_kwargs, class_labels=declared)
    else:
        task = openml.tasks.OpenMLRegressionTask(**task_kwargs)
    task.split = openml.tasks.OpenMLSplit._from_arff_file(str(split_copy))
    if task.split.folds != 10 or task.split.repeats != 1:
        _fail("OpenML official split dimensions mismatch")
    amlb = _load_amlb_module()
    fold_results = []
    for pin in correspondence["fold_bindings"]:
        fold = pin["fold"]
        train, test = task.get_train_test_split_indices(fold=fold)
        if (len(train) != pin["train_count"] or len(test) != pin["test_count"]
                or _ids_digest(train) != pin["train_rows_digest"]
                or _ids_digest(test) != pin["test_rows_digest"]):
            _fail(f"OpenML official fold {fold} membership mismatch")
        if (len(np.unique(train)) != len(train) or len(np.unique(test)) != len(test)
                or np.intersect1d(train, test).size
                or not np.array_equal(np.sort(np.concatenate((train, test))),
                                       np.arange(count))):
            _fail(f"OpenML official fold {fold} coverage mismatch")
        wrapped = amlb.OpenmlDataset(task, dataset, fold=fold)
        splitter = amlb.DataFrameSplitter(wrapped)
        if (not np.array_equal(splitter.train_ind, train)
                or not np.array_equal(splitter.test_ind, test)):
            _fail(f"AMLB fold {fold} index interpretation mismatch")
        fold_results.append({"fold": fold, "train_count": len(train),
                             "test_count": len(test),
                             "train_rows_digest": _ids_digest(splitter.train_ind),
                             "test_rows_digest": _ids_digest(splitter.test_ind),
                             "dataset_to_fold_digest": pin["dataset_to_fold_digest"]})

    # Materialize one actual AMLB DataFrameSplitter fold, then check every row
    # against the full OpenML/source row fingerprints. Other folds use the same
    # splitter constructor and verified official indices without ten full copies.
    wrapped = amlb.OpenmlDataset(task, dataset, fold=0)
    train_frame, test_frame = amlb.DataFrameSplitter(wrapped).split()
    amlb_digest = hashlib.sha256()
    for frame, indices in ((train_frame, task.get_train_test_split_indices(0)[0]),
                           (test_frame, task.get_train_test_split_indices(0)[1])):
        if list(frame.columns) != source["column_ids"] or len(frame) != len(indices):
            _fail("AMLB full frame schema or split size mismatch")
        for row_id, (frame_index, values) in zip(
                indices, zip(frame.index, frame.itertuples(index=False, name=None), strict=True),
                strict=True):
            if int(frame_index) != int(row_id):
                _fail("AMLB materialized split reordered a row")
            fingerprint = hashlib.sha256(_semantic_row(values, attributes, pd)).digest()
            if fingerprint != row_fingerprints[int(row_id)]:
                _fail("AMLB materialized split changed row content")
            amlb_digest.update(fingerprint)

    return {
        "schema": "vixana.stage3.b0-loader-probe/1", "task_id": task_id,
        "dataset_id": dataset.dataset_id, "dataset_version": dataset.version,
        "target": source["target"], "source_sha256": source["content_sha256"],
        "official_split_sha256": correspondence["official_split_artifact_sha256"],
        "source_manifest_digest": manifest["digest"], "source_digest": pinned["source_digest"],
        "correspondence_digest": pinned["correspondence_digest"],
        "python_version": sys.version.split()[0], "openml_version": openml.__version__,
        "numpy_version": np.__version__, "pandas_version": pd.__version__,
        "arff_version": importlib.metadata.version("liac-arff"),
        "amlb_source_commit": "73823c55d8674761aab25520a75cbeea065ca124",
        "amlb_compat_patch_sha256": "6afc0acf0042c02cddb5740c9dbc09d130aa5db0514c7b4bb6b2ef8741eff9c9",
        "openml_import_compatibility": "numpy-sctypes-startup-table-only",
        "amlb_import_mode": "loader-module-without-benchmark-package-init",
        "amlb_config": {"openml.infer_dtypes": False},
        "row_count": count, "column_names": source["column_ids"],
        "feature_names": expected_names, "categorical_indicator": categorical,
        "target_declared_domain": declared, "loaded_target_categories": loaded_classes,
        "observed_target_labels": sorted(observed_labels),
        "missing_counts": missing_counts,
        "array_target_encoding": array_target_mapping,
        "array_feature_numeric_precision_changes": precision_changes,
        "array_target_numeric_precision_changes": array_target_precision_changes,
        "array_projection_status": "REVERSIBLE_CLASSES_FLOAT32_NUMERIC",
        "source_to_openml_semantic_rows_sha256": openml_digest,
        "amlb_fold_zero_semantic_rows_sha256": amlb_digest.hexdigest(),
        "folds": fold_results,
        "openml_loader_status": "OPENML_LOADER_OBSERVED",
        "amlb_loader_status": "AMLB_LOADER_OBSERVED",
        "correspondence_status": "LOADER_CORRESPONDENCE_VERIFIED",
        "formal_admission_status": "FORMAL_DATASET_ADMISSION_PENDING",
        "protected_execution_status": "PROTECTED_EXECUTION_NOT_AUTHORIZED",
        "physical_fit_authority": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-id", type=int, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    args = parser.parse_args()
    result = probe(args.task_id, args.manifest, args.data_root, args.work_root)
    output = args.work_root / f"{args.task_id}-loader-probe.json"
    output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"task_id": result["task_id"], "rows": result["row_count"],
                      "folds": len(result["folds"]),
                      "semantic_sha256": result["source_to_openml_semantic_rows_sha256"]}))
