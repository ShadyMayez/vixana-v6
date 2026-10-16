"""Bounded streaming verifier core for a fixed, synthetic-qualified evidence pilot.

No historical input is opened by this module's CLI. Empirical execution requires a
separately reviewed launcher and exact owner authorization.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
from pathlib import Path
import re
import stat
from typing import Any, BinaryIO, Callable

import rfc8785

DATASET_ID = "46979"
FAMILY = "jm1"
EXPERIMENTS = (
    "024b408732af0d5a391ef074b547a1867ff0ca45d23f7ee17a406111744eb6cd",
    "00997bcbbf0810494dbaa9f30436dec0e41a93dfe1a7cff28e993c91cc935a37",
)
EXAMPLES = (
    "ex_024b408732af0d5a391e",
    "ex_024b408732af0d5a391e_correction",
    "ex_00997bcbbf0810494dba",
)
OOF_REFERENCES = (
    "a0a400b3ff571e1a4ce43fea9b7f5889f9869d46129b60b45d133e44a7a536f7",
    "3f0830807637b401502d328103f2bfdfaa333a5b8d8e58d2d18cc7e73dcd48d7",
)
HISTORICAL_MODELING_SEARCH_SHA256 = "359289ae9a60e19d278a4f81bfb338d89ceb63b1898cc9f5d82d04018e28ee06"
MAX_DEPTH = 64
MAX_STRING_BYTES = 1_048_576
FORBIDDEN_KEYS = frozenset(("protected_outer_targets", "protected_targets", "protected_outcomes", "held_out_targets", "heldout_targets", "outer_test_targets", "outer_test_predictions"))


class EvidenceError(ValueError):
    """A scoped source or scientific check failed closed."""


class Budget:
    def __init__(self, maximum: int):
        if maximum <= 0:
            raise ValueError("Positive aggregate byte cap required")
        self.maximum = maximum
        self.used = 0

    def charge(self, count: int) -> None:
        if self.used + count > self.maximum:
            raise EvidenceError("AGGREGATE_PHYSICAL_BYTE_CAP")
        self.used += count


class Scanner:
    """JSON parser that materializes selected values, never skipped values.

    Physical bytes are charged when fetched, including read-ahead and skipped bytes.
    Structural keys are decoded to enforce duplicate-key rejection everywhere.
    """

    def __init__(self, stream: BinaryIO, *, file_cap: int, budget: Budget, chunk: int = 4096):
        self.stream = stream
        self.file_cap = file_cap
        self.budget = budget
        self.chunk = chunk
        self.buffer = b""
        self.position = 0
        self.physical_bytes = 0
        self.consumed_bytes = 0
        self.sha256 = hashlib.sha256()

    def _fill(self) -> None:
        if self.position < len(self.buffer):
            return
        remaining = min(self.file_cap - self.physical_bytes, self.budget.maximum - self.budget.used)
        if remaining <= 0:
            raise EvidenceError("PHYSICAL_BYTE_CAP")
        block = self.stream.read(min(self.chunk, remaining))
        self.budget.charge(len(block))
        self.physical_bytes += len(block)
        self.sha256.update(block)
        self.buffer, self.position = block, 0

    def peek(self) -> int | None:
        self._fill()
        return self.buffer[self.position] if self.position < len(self.buffer) else None

    def get(self) -> int:
        c = self.peek()
        if c is None:
            raise EvidenceError("TRUNCATED_JSON")
        self.position += 1
        self.consumed_bytes += 1
        return c

    def whitespace(self) -> None:
        while self.peek() in (9, 10, 13, 32):
            self.get()

    def expect(self, byte: int) -> None:
        self.whitespace()
        if self.get() != byte:
            raise EvidenceError("JSON_STRUCTURE")

    def string(self, *, decode: bool) -> str | None:
        self.whitespace()
        self.expect(34)
        raw = bytearray(b'"') if decode else None
        length = 0
        while True:
            c = self.get()
            length += 1
            if length > MAX_STRING_BYTES:
                raise EvidenceError("JSON_STRING_LIMIT")
            if raw is not None:
                raw.append(c)
            if c == 92:
                nxt = self.get()
                length += 1
                if nxt not in b'"\\/bfnrtu':
                    raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                if raw is not None:
                    raw.append(nxt)
                if nxt == 117:
                    for _ in range(4):
                        hexdigit = self.get()
                        length += 1
                        if hexdigit not in b"0123456789abcdefABCDEF":
                            raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                        if raw is not None:
                            raw.append(hexdigit)
            elif c == 34:
                break
            elif c < 32:
                raise EvidenceError("JSON_CONTROL_CHAR")
        if raw is None:
            return None
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise EvidenceError("JSON_STRING_INVALID") from exc
        return value

    def primitive(self, *, decode: bool) -> Any:
        self.whitespace()
        raw = bytearray()
        while self.peek() is not None and self.peek() not in (9, 10, 13, 32, 44, 93, 125):
            raw.append(self.get())
            if len(raw) > 128:
                raise EvidenceError("JSON_PRIMITIVE_LIMIT")
        if not raw:
            raise EvidenceError("JSON_PRIMITIVE_EMPTY")
        try:
            encoded = raw.decode("ascii")
            if not decode:
                if encoded not in ("true", "false", "null") and not re.fullmatch(
                    r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", encoded
                ):
                    raise EvidenceError("JSON_PRIMITIVE_INVALID")
                return None
            value = json.loads(encoded)
        except (UnicodeError, ValueError) as exc:
            raise EvidenceError("JSON_PRIMITIVE_INVALID") from exc
        return value

    def value(self, spec: Any = None, *, depth: int = 0) -> Any:
        if depth > MAX_DEPTH:
            raise EvidenceError("JSON_DEPTH_LIMIT")
        self.whitespace()
        c = self.peek()
        if c == 123:
            self.expect(123)
            found: dict[str, Any] = {}
            seen: set[str] = set()
            self.whitespace()
            if self.peek() == 125:
                self.get()
                return found if spec is not None else None
            while True:
                key = self.string(decode=True)
                if key in seen:
                    raise EvidenceError("DUPLICATE_JSON_KEY")
                if key in FORBIDDEN_KEYS:
                    raise EvidenceError("PROTECTED_OUTCOME_FIELD")
                seen.add(key)
                self.expect(58)
                child = True if spec is True else spec.get(key) if isinstance(spec, dict) else None
                value = self.value(child, depth=depth + 1)
                if child is not None:
                    found[key] = value
                self.whitespace()
                end = self.get()
                if end == 125:
                    return found if spec is not None else None
                if end != 44:
                    raise EvidenceError("JSON_OBJECT_SEPARATOR")
        if c == 91:
            self.expect(91)
            found: list[Any] = []
            self.whitespace()
            if self.peek() == 93:
                self.get()
                return found if spec is not None else None
            while True:
                child = True if spec is True else spec[0] if isinstance(spec, list) else None
                value = self.value(child, depth=depth + 1)
                if child is not None:
                    found.append(value)
                self.whitespace()
                end = self.get()
                if end == 93:
                    return found if spec is not None else None
                if end != 44:
                    raise EvidenceError("JSON_ARRAY_SEPARATOR")
        if c == 34:
            return self.string(decode=spec is not None)
        if c is None:
            raise EvidenceError("TRUNCATED_JSON")
        return self.primitive(decode=spec is not None)

    def finish(self) -> None:
        self.whitespace()
        if self.peek() is not None:
            raise EvidenceError("TRAILING_JSON_BYTES")


CANDIDATE_SPEC = {key: True for key in (
    "candidate_id", "candidate_digest", "learner_id", "task_type", "hyperparameters",
    "preprocessing_recipe_digest", "seed", "schema_version",
)}
FOLD_RESULT_SPEC = {key: True for key in (
    "fold_id", "fold_digest", "modeling_program_digest", "preprocessing_program_digest",
    "fitted_preprocessing_pipeline_digest", "fitted_model_digest", "learner_id",
    "prediction_row_ids", "prediction_kind", "predictions", "class_order", "task_type", "schema_version",
)}
OOF_SPEC = {key: True for key in (
    "candidate_digest", "evaluation_digest", "row_ids", "predictions", "true_targets",
    "task_type", "metric_name", "primary_metric_score", "class_order", "schema_version", "digest",
)}
FOLD_SPEC = {key: True for key in (
    "fold_idx", "fold_id", "fold_digest", "fold_train_row_ids", "fold_val_row_ids",
)}
ROOT_SPEC = {
    "schema_version": True, "dataset_id": True, "dataset_sha256": True,
    "acquisition_manifest_sha256": True, "evaluation_plan_sha256": True,
    "batch_receipt_sha256": True, "development_indices": True,
    "protected_outer_indices": True,
    "descriptor": {key: True for key in ("dataset_id", "dataset_sha256", "family", "split")},
    "provenance": {key: True for key in (
        "dataset_fingerprint", "outer_train_fingerprint", "inner_cv_manifest_digest",
    )},
    "inner_folds": [FOLD_SPEC],
    "preprocessing_survivors": [{"candidate_id": True, "program_digest": True}],
}


def _parse_object(scanner: Scanner, on_field: Callable[[str], Any]) -> None:
    scanner.expect(123)
    seen: set[str] = set()
    scanner.whitespace()
    if scanner.peek() == 125:
        scanner.get()
        return
    while True:
        key = scanner.string(decode=True)
        if key in seen:
            raise EvidenceError("DUPLICATE_JSON_KEY")
        if key in FORBIDDEN_KEYS:
            raise EvidenceError("PROTECTED_OUTCOME_FIELD")
        seen.add(key)
        scanner.expect(58)
        on_field(key)
        scanner.whitespace()
        end = scanner.get()
        if end == 125:
            return
        if end != 44:
            raise EvidenceError("JSON_OBJECT_SEPARATOR")


def _parse_array(scanner: Scanner, on_item: Callable[[int], None]) -> None:
    scanner.expect(91)
    scanner.whitespace()
    if scanner.peek() == 93:
        scanner.get()
        return
    index = 0
    while True:
        on_item(index)
        index += 1
        scanner.whitespace()
        end = scanner.get()
        if end == 93:
            return
        if end != 44:
            raise EvidenceError("JSON_ARRAY_SEPARATOR")


def scan_receipt(stream: BinaryIO, *, file_cap: int, budget: Budget) -> tuple[dict, dict]:
    scanner = Scanner(stream, file_cap=file_cap, budget=budget)
    root: dict[str, Any] = {}
    evaluations: dict[str, dict] = {}
    seen_evaluations: set[str] = set()

    def evaluation(_index: int) -> None:
        row: dict[str, Any] = {}

        def field(key: str) -> None:
            if key == "candidate":
                row[key] = scanner.value(CANDIDATE_SPEC)
            elif key in ("candidate_digest", "evaluation_digest", "status", "primary_oof_metric", "per_fold_metrics", "scientific_digest"):
                row[key] = scanner.value(True)
            elif key == "fold_results":
                row[key] = scanner.value([FOLD_RESULT_SPEC] if row.get("evaluation_digest") in EXPERIMENTS else None)
            elif key == "oof_artifact":
                row[key] = scanner.value(OOF_SPEC if row.get("evaluation_digest") in EXPERIMENTS else None)
            else:
                scanner.value()

        _parse_object(scanner, field)
        digest = row.get("evaluation_digest")
        if not isinstance(digest, str) or digest in seen_evaluations:
            raise EvidenceError("EXPERIMENT_IDENTITY_DUPLICATE_OR_MISSING")
        seen_evaluations.add(digest)
        if digest in EXPERIMENTS:
            evaluations[digest] = row

    def field(key: str) -> None:
        if key == "all_evaluations":
            _parse_array(scanner, evaluation)
        else:
            spec = ROOT_SPEC.get(key)
            value = scanner.value(spec)
            if spec is not None:
                root[key] = value

    _parse_object(scanner, field)
    scanner.finish()
    if set(evaluations) != set(EXPERIMENTS):
        raise EvidenceError("MISSING_FIXED_EXPERIMENT")
    return {"root": root, "evaluations": evaluations}, {
        "physical_bytes": scanner.physical_bytes,
        "sha256": scanner.sha256.hexdigest(),
        "decoded_experiment_ids": sorted(evaluations),
        "all_experiment_count": len(seen_evaluations),
    }


def scan_records(stream: BinaryIO, *, file_cap: int, budget: Budget, line_cap: int = 262_144) -> tuple[dict, dict]:
    rows: dict[str, dict] = {}
    count = 0
    total = 0
    digest = hashlib.sha256()
    allowed = {key: True for key in (
        "example_id", "example_type", "parent_example_id", "dataset_family", "split", "task_type",
        "target", "provenance", "target_selection", "active_survivor_ids", "correction",
    )}
    while True:
        remaining = min(line_cap + 1, file_cap - total, budget.maximum - budget.used)
        if remaining <= 0:
            raise EvidenceError("PHYSICAL_BYTE_CAP")
        line = stream.readline(remaining)
        if not line:
            break
        if len(line) > line_cap:
            raise EvidenceError("JSONL_LINE_LIMIT")
        if not line.endswith(b"\n"):
            raise EvidenceError("JSONL_LINE_OR_BYTE_CAP")
        total += len(line)
        budget.charge(len(line))
        digest.update(line)
        count += 1
        probe = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
        id_only = probe.value({"example_id": True})
        probe.finish()
        example_id = id_only.get("example_id")
        if example_id in EXAMPLES:
            if example_id in rows:
                raise EvidenceError("DUPLICATE_FIXED_EXAMPLE")
            selected = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
            rows[example_id] = selected.value(allowed)
            selected.finish()
    if set(rows) != set(EXAMPLES):
        raise EvidenceError("MISSING_FIXED_EXAMPLE")
    return rows, {"physical_bytes": total, "sha256": digest.hexdigest(), "record_lines_scanned": count,
                  "decoded_example_ids": sorted(rows)}


def nofollow_regular(path: Path) -> tuple[BinaryIO, tuple[int, int, int, int]]:
    """Open one explicitly named path, refusing symlinks and non-regular files."""
    import os
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
        raise EvidenceError("NONREGULAR_OR_SYMLINK")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    after = os.fstat(fd)
    identity = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    if identity != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
        os.close(fd)
        raise EvidenceError("FILE_IDENTITY_DRIFT")
    return os.fdopen(fd, "rb", buffering=4096), identity


def assert_stable(stream: BinaryIO, identity: tuple[int, int, int, int]) -> None:
    import os
    value = os.fstat(stream.fileno())
    if (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns) != identity:
        raise EvidenceError("FILE_IDENTITY_DRIFT")


def verify_frozen_sources(manifest: Path, snapshot: Path, required: tuple[str, ...]) -> dict[str, str]:
    stream, identity = nofollow_regular(manifest)
    with stream:
        document = json.load(stream)
        assert_stable(stream, identity)
    pins = document["sources"]
    checked = {}
    for name in required:
        if not name.startswith("backend/automl/v6/") or not name.endswith(".py") or ".." in Path(name).parts:
            raise EvidenceError("FROZEN_SOURCE_PATH")
        path = snapshot / name
        stream, identity = nofollow_regular(path)
        with stream:
            actual = hashlib.sha256(stream.read()).hexdigest()
            assert_stable(stream, identity)
        if actual != pins.get(name):
            raise EvidenceError("FROZEN_SOURCE_HASH")
        checked[name] = actual
    if checked.get("backend/automl/v6/modeling_search.py") != HISTORICAL_MODELING_SEARCH_SHA256:
        raise EvidenceError("WRONG_MODELING_SEARCH_VERSION")
    return checked


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(rfc8785.dumps(value)).hexdigest()


def auc(targets: list[Any], predictions: list[Any], classes: list[str]) -> float:
    if len(classes) != 2 or classes[0] == classes[1] or len(targets) != len(predictions):
        raise EvidenceError("AUC_SHAPE")
    pairs = []
    for y, p in zip(targets, predictions):
        if str(y) not in classes or not isinstance(p, list) or len(p) != 2:
            raise EvidenceError("AUC_SHAPE")
        if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in p):
            raise EvidenceError("AUC_SCORE")
        score = p[1]
        pairs.append((float(score), str(y) == str(classes[1])))
    pairs.sort(key=lambda p: p[0])
    positive = sum(flag for _, flag in pairs)
    negative = len(pairs) - positive
    if not positive or not negative:
        raise EvidenceError("AUC_CLASS_COVERAGE")
    rank_sum = 0.0
    i = 0
    while i < len(pairs):
        j = i + 1
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        average_rank = (i + 1 + j) / 2.0
        rank_sum += average_rank * sum(flag for _, flag in pairs[i:j])
        i = j
    return (rank_sum - positive * (positive + 1) / 2) / (positive * negative)


def verify_selected(receipt: dict, records: dict, *, expected_oof: tuple[str, str] = OOF_REFERENCES) -> dict:
    root = receipt["root"]
    if root.get("schema_version") != "vixana.5.10b.batch-aggregate/1" or root.get("dataset_id") != DATASET_ID:
        raise EvidenceError("RECEIPT_IDENTITY")
    descriptor = root.get("descriptor", {})
    if (descriptor.get("dataset_id"), descriptor.get("family"), descriptor.get("split")) != (DATASET_ID, FAMILY, "train"):
        raise EvidenceError("DESCRIPTOR_IDENTITY")
    if descriptor.get("dataset_sha256") != root.get("dataset_sha256"):
        raise EvidenceError("DATASET_HASH_CONFLICT")
    folds = root.get("inner_folds")
    if not isinstance(folds, list) or len(folds) != 3:
        raise EvidenceError("FOLD_COUNT")
    development = root.get("development_indices")
    protected = root.get("protected_outer_indices")
    if not isinstance(development, list) or not isinstance(protected, list):
        raise EvidenceError("PARTITION_MISSING")
    if (any(type(value) is not int or value < 0 for value in development + protected)
            or len(set(development)) != len(development) or len(set(protected)) != len(protected)
            or set(development) & set(protected)):
        raise EvidenceError("PARTITION_OVERLAP")
    row_ids = [f"r{i}" for i in development]
    allowed = set(row_ids)
    val_seen: set[str] = set()
    fold_by_id: dict[str, dict] = {}
    for fold in folds:
        train = fold.get("fold_train_row_ids")
        val = fold.get("fold_val_row_ids")
        if not isinstance(train, list) or not isinstance(val, list) or not val:
            raise EvidenceError("FOLD_MEMBERSHIP_MISSING")
        if (len(train) != len(set(train)) or set(train) != allowed - set(val)
                or set(train) & set(val) or not set(val) <= allowed):
            raise EvidenceError("FOLD_TRAIN_VALIDATION_OVERLAP")
        if val_seen & set(val) or len(val) != len(set(val)):
            raise EvidenceError("FOLD_DUPLICATE_VALIDATION")
        val_seen.update(val)
        fid = fold.get("fold_id")
        if not isinstance(fid, str) or fid in fold_by_id:
            raise EvidenceError("FOLD_IDENTITY")
        fold_by_id[fid] = fold
    if val_seen != allowed or len(fold_by_id) != 3:
        raise EvidenceError("FOLD_COVERAGE")
    survivors = root.get("preprocessing_survivors", [])
    survivor_by_digest = {item.get("program_digest"): item.get("candidate_id") for item in survivors}
    if len(survivor_by_digest) != len(survivors):
        raise EvidenceError("PREPROCESSING_DUPLICATE")
    status = {}
    for experiment_id, expected_digest in zip(EXPERIMENTS, expected_oof):
        evaluation = receipt["evaluations"][experiment_id]
        candidate = evaluation.get("candidate", {})
        if evaluation.get("status") != "COMPLETED" or candidate.get("candidate_digest") != evaluation.get("candidate_digest"):
            raise EvidenceError("CANDIDATE_STATUS_OR_IDENTITY")
        expected_candidate_digest = canonical_digest({
            "learner_id": candidate.get("learner_id"),
            "task_type": candidate.get("task_type"),
            "hyperparameters": candidate.get("hyperparameters"),
            "preprocessing_recipe_digest": candidate.get("preprocessing_recipe_digest"),
            "seed": candidate.get("seed"),
            "output_contract": "PROBABILITY",
            "schema_version": candidate.get("schema_version"),
        })
        if candidate["candidate_digest"] != expected_candidate_digest:
            raise EvidenceError("CANDIDATE_DIGEST_MISMATCH")
        recipe = candidate.get("preprocessing_recipe_digest")
        if recipe not in survivor_by_digest:
            raise EvidenceError("PREPROCESSING_IDENTITY")
        if candidate.get("task_type") != "BINARY":
            raise EvidenceError("TASK_TYPE")
        artifact = evaluation.get("oof_artifact")
        results = evaluation.get("fold_results")
        if not isinstance(artifact, dict) or not isinstance(results, list) or len(results) != 3:
            raise EvidenceError("OOF_EVIDENCE_MISSING")
        if artifact.get("candidate_digest") != evaluation.get("candidate_digest") or artifact.get("evaluation_digest") != experiment_id:
            raise EvidenceError("OOF_IDENTITY")
        if artifact.get("row_ids") != row_ids or artifact.get("task_type") != "BINARY" or artifact.get("metric_name") != "roc_auc":
            raise EvidenceError("OOF_ROW_OR_TASK_IDENTITY")
        target_map = dict(zip(artifact.get("row_ids", []), artifact.get("true_targets", [])))
        if len(target_map) != len(row_ids):
            raise EvidenceError("OOF_TARGET_COVERAGE")
        predictions = {}
        fold_scores = []
        seen_fold_ids = set()
        for result in results:
            fid = result.get("fold_id")
            fold = fold_by_id.get(fid)
            if fold is None or fid in seen_fold_ids or result.get("fold_digest") != fold.get("fold_digest"):
                raise EvidenceError("FOLD_RESULT_IDENTITY")
            seen_fold_ids.add(fid)
            if (result.get("preprocessing_program_digest") != recipe
                    or result.get("learner_id") != candidate.get("learner_id")
                    or result.get("prediction_kind") != "PROBABILITY"
                    or result.get("class_order") != artifact.get("class_order")
                    or result.get("task_type") != "BINARY"):
                raise EvidenceError("FOLD_MODEL_OR_RECIPE_IDENTITY")
            ids = result.get("prediction_row_ids")
            values = result.get("predictions")
            if ids != fold["fold_val_row_ids"] or not isinstance(values, list) or len(values) != len(ids):
                raise EvidenceError("FOLD_PREDICTION_COVERAGE")
            predictions.update(zip(ids, values))
            fold_scores.append(auc([target_map[rid] for rid in ids], values, artifact["class_order"]))
        if set(predictions) != allowed or [predictions[rid] for rid in row_ids] != artifact.get("predictions"):
            raise EvidenceError("OOF_PREDICTION_COVERAGE")
        score = auc(artifact["true_targets"], artifact["predictions"], artifact["class_order"])
        if not math.isclose(score, artifact.get("primary_metric_score", float("nan")), rel_tol=0, abs_tol=1e-12):
            raise EvidenceError("OOF_METRIC_MISMATCH")
        if not math.isclose(score, evaluation.get("primary_oof_metric", float("nan")), rel_tol=0, abs_tol=1e-12):
            raise EvidenceError("EVALUATION_METRIC_MISMATCH")
        if len(evaluation.get("per_fold_metrics", [])) != 3 or any(
            not math.isclose(a, b, rel_tol=0, abs_tol=1e-12)
            for a, b in zip(fold_scores, evaluation["per_fold_metrics"])
        ):
            raise EvidenceError("FOLD_METRIC_MISMATCH")
        digest_fields = {key: artifact[key] for key in OOF_SPEC if key != "digest"}
        computed = canonical_digest(digest_fields)
        if artifact.get("digest") != computed or computed != expected_digest:
            raise EvidenceError("OOF_DIGEST_MISMATCH")
        status[experiment_id] = {"receipt_internal_consistency": True, "oof_digest_match": True,
                                 "independent_execution_identity": False, "historical_selection_eligibility": False}

    for example_id in EXAMPLES:
        row = records[example_id]
        if row.get("dataset_family") != FAMILY or row.get("split") != "train" or row.get("task_type") != "BINARY":
            raise EvidenceError("EXAMPLE_DATASET_OR_SPLIT")
    for example_id, experiment_id, expected_digest in zip(
        (EXAMPLES[0], EXAMPLES[2]), EXPERIMENTS, expected_oof
    ):
        row = records[example_id]
        evaluation = receipt["evaluations"][experiment_id]
        candidate = evaluation["candidate"]
        provenance = row.get("provenance", {})
        if (provenance.get("source_run_id"), provenance.get("configuration_sha256"),
            provenance.get("complete_oof_digest")) != (
                experiment_id, evaluation["candidate_digest"], expected_digest
            ):
            raise EvidenceError("TYPE_A_PROVENANCE_MISMATCH")
        recipe_id = survivor_by_digest[candidate["preprocessing_recipe_digest"]]
        expected_target = {
            "proposal_id": "p_" + experiment_id[:16],
            "learner_id": candidate["learner_id"],
            "preprocessing_program_id": recipe_id,
            "hyperparameters": candidate["hyperparameters"],
            "deterministic_seed": candidate["seed"],
            "round_number": 1,
            "rationale": "Explore a registered configuration with the available development features and preprocessing recipe.",
        }
        try:
            actual_target = json.loads(row["target"])
        except (KeyError, TypeError, ValueError) as exc:
            raise EvidenceError("TYPE_A_TARGET_INVALID") from exc
        if actual_target != expected_target or row.get("example_type") != "TYPE_A_PROPOSAL":
            raise EvidenceError("TYPE_A_TARGET_MISMATCH")
    if records[EXAMPLES[1]].get("parent_example_id") != EXAMPLES[0]:
        raise EvidenceError("TYPE_B_PARENT_IDENTITY")
    if records[EXAMPLES[1]].get("provenance", {}).get("source_run_id") != EXPERIMENTS[0]:
        raise EvidenceError("TYPE_B_PARENT_EXPERIMENT")
    return {"RECEIPT_INTERNAL_CONSISTENCY": "PASS_SYNTHETIC",
            "INDEPENDENT_EXECUTION_IDENTITY": "UNVERIFIED",
            "FOLD_AND_OOF_EVIDENCE_AUTHENTICITY": "UNVERIFIED",
            "TYPE_A_TARGET_CONTENT_MATCH": "PASS_SYNTHETIC",
            "TYPE_A_HISTORICAL_SELECTION_ELIGIBILITY": "UNVERIFIED",
            "TYPE_B_VALIDATOR_SEMANTIC_REPLAY": "NOT_RUN_HISTORICALLY",
            "TYPE_B_HISTORICAL_PROVENANCE": "UNVERIFIED",
            "receipt_internal_consistency": True, "experiment_checks": status,
            "dataset_receipt_authenticated": False, "new_training_examples_admitted": 0}


def replay_type_b_synthetic(parent: dict, correction: dict, *, validator: Callable[[str, str, list[str]], dict],
                            correction_index: int | None = None) -> bool:
    """Dependency-injected semantic replay; no historical validator is invoked."""
    if (parent.get("example_type") != "TYPE_A_PROPOSAL" or correction.get("example_type") != "TYPE_B_CORRECTION"
            or correction.get("parent_example_id") != parent.get("example_id")):
        raise EvidenceError("TYPE_B_PARENT_IDENTITY")
    if correction_index is not None and (type(correction_index) is not int or correction_index < 0):
        raise EvidenceError("TYPE_B_CORRECTION_INDEX")
    detail = correction.get("correction")
    if not isinstance(detail, dict) or not isinstance(detail.get("invalid_response"), str):
        raise EvidenceError("TYPE_B_INPUT_MISSING")
    actual = validator(detail["invalid_response"], parent["task_type"], parent["active_survivor_ids"])
    if (not isinstance(actual, dict) or actual.get("accepted") is not False
            or not isinstance(actual.get("feedback"), dict)
            or actual.get("feedback") != detail.get("feedback")):
        raise EvidenceError("TYPE_B_FEEDBACK_MISMATCH")
    if actual["feedback"].get("hard_stop") is not False or actual["feedback"].get("rejection_code") != detail.get("expected_rejection_code"):
        raise EvidenceError("TYPE_B_REJECTION_CODE")
    try:
        old = json.loads(parent["target"])
        new = json.loads(correction["target"])
        if not isinstance(old, dict) or not isinstance(new, dict):
            raise ValueError("targets must be objects")
    except (KeyError, TypeError, ValueError) as exc:
        raise EvidenceError("TYPE_B_TARGET_INVALID") from exc
    expected = dict(old, round_number=2, parent_proposal_id=old["proposal_id"], proposal_id=old["proposal_id"] + "_repair")
    if new != expected:
        raise EvidenceError("TYPE_B_TARGET_MISMATCH")
    return True


def bounded_report(value: dict, *, max_bytes: int = 1_048_576) -> bytes:
    output = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if len(output) > max_bytes:
        raise EvidenceError("OUTPUT_BUDGET_EXHAUSTED")
    return output


def main() -> None:
    # Deliberately no empirical path arguments in this synthetic-only build.
    raise SystemExit("Synthetic-only library build: run the focused generated-fixture tests; empirical execution is not authorized")


if __name__ == "__main__":
    main()
