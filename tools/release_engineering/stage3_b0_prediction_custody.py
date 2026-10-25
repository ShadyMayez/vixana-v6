"""No-fit B0 prediction custody and independent per-fold metric evidence.

Only synthetic dataset/split evidence is accepted. Digests establish identity
continuity, not authentic execution, leakage freedom, or scientific approval.
This module never imports a comparator, reads dataset rows, or starts a worker.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from typing import Mapping

from backend.automl.v6.canonical import CanonicalizationError, canonical_bytes, canonical_digest
from tools.release_engineering.stage3_b0_comparator_configs import BenchmarkComparatorConfiguration
from tools.release_engineering.stage3_b0_core_adapter import CoreB0AdapterContract
from tools.release_engineering.stage3_b0_dependency_evidence import ENVIRONMENT_DIGESTS
from tools.release_engineering.stage3_b0_runner_closure import RUNNER_DIGESTS
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    SYNTHETIC_DATASET, SYNTHETIC_SPLIT, DatasetAdmissionEvidence,
    EvaluationSplitEvidence, validate_bound_benchmark_receipt,
)
from tools.release_engineering.stage3_benchmark_objectives import BenchmarkObjectiveBinding
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError, DryRunComparisonSlot
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA_V2, SYNTHETIC, ValidatedBenchmarkResultReceipt,
)
from tools.release_engineering.stage3_official_split_evidence import pinned_official_splits

CONTEXT_SCHEMA = "vixana.stage3.b0-synthetic-custody-context/1"
PREDICTION_SCHEMA = "vixana.stage3.b0-prediction-evidence/1"
TRUTH_SCHEMA = "vixana.stage3.b0-held-out-truth-evidence/1"
METRIC_SCHEMA = "vixana.stage3.b0-independent-fold-metric/1"
COMPARISON_SCHEMA = "vixana.stage3.b0-reported-score-comparison/1"
TRACE_SCHEMA = "vixana.stage3.b0-synthetic-recomputation-receipt-trace/1"
PROVENANCE = "SYNTHETIC_DEVELOPMENT_ONLY"
ROLE = "OUTER_HELD_OUT_EVALUATION"
PROBABILITY_SUM_ABS_TOLERANCE = 1e-12
LOG_LOSS_ZERO_FLOOR = 1e-15
SCORE_ABS_TOLERANCE = 1e-12
SCORE_REL_TOLERANCE = 0.0
_DIRECTIONS = {"roc_auc": "MAXIMIZE", "log_loss": "MINIMIZE", "mean_absolute_error": "MINIMIZE"}


def _snapshot(value: Mapping[str, object], fields: set[str], label: str) -> tuple[bytes, dict]:
    if type(value) is not dict or set(value) != fields:
        raise BenchmarkContractError(f"{label} requires exact fields")
    def strict_json(item: object) -> bool:
        if item is None or type(item) in (str, bool, int):
            return True
        if type(item) is float:
            return math.isfinite(item)
        if type(item) is list:
            return all(strict_json(child) for child in item)
        if type(item) is dict:
            return all(type(key) is str and strict_json(child) for key, child in item.items())
        return False
    if not strict_json(value):
        raise BenchmarkContractError(f"{label} requires finite JSON values and exact container types")
    try:
        raw = canonical_bytes(value)
        record = json.loads(raw)
    except (CanonicalizationError, TypeError, ValueError, OverflowError) as exc:
        raise BenchmarkContractError(f"{label} is not finite canonical JSON") from exc
    if type(record) is not dict or set(record) != fields:
        raise BenchmarkContractError(f"{label} requires exact JSON fields")
    return raw, record


def _finite(value: object, label: str) -> float:
    if type(value) not in (int, float):
        raise BenchmarkContractError(f"{label} requires a finite number")
    try:
        result = float(value)
    except (OverflowError, ValueError) as exc:
        raise BenchmarkContractError(f"{label} requires a finite number") from exc
    if not math.isfinite(result):
        raise BenchmarkContractError(f"{label} requires a finite number")
    return result


def _exact(record: dict, expected: dict, label: str) -> None:
    for key, value in expected.items():
        if canonical_bytes(record.get(key)) != canonical_bytes(value):
            raise BenchmarkContractError(f"{label} {key} identity mismatch")


@dataclass(frozen=True, init=False)
class SyntheticCustodyContext:
    """Bind existing B0 contracts to one small synthetic outer fold."""

    _canonical: bytes
    digest: str

    def __init__(self, protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
                 objective: BenchmarkObjectiveBinding,
                 configuration: BenchmarkComparatorConfiguration,
                 dataset: DatasetAdmissionEvidence, split: EvaluationSplitEvidence,
                 *, fold_id: str, repeat: int, fold: int,
                 environment_digest: str, runner_digest: str,
                 core_adapter: CoreB0AdapterContract | None = None):
        if not all((isinstance(protocol, BenchmarkProtocolDraft),
                    isinstance(slot, DryRunComparisonSlot),
                    isinstance(objective, BenchmarkObjectiveBinding),
                    isinstance(configuration, BenchmarkComparatorConfiguration),
                    isinstance(dataset, DatasetAdmissionEvidence),
                    isinstance(split, EvaluationSplitEvidence))):
            raise BenchmarkContractError("validated B0 custody parents required")
        BenchmarkObjectiveBinding(objective.primitive(), protocol, slot)
        BenchmarkComparatorConfiguration(configuration.primitive(), objective, protocol, slot)
        if slot.comparator not in RUNNER_DIGESTS or slot.comparator not in ENVIRONMENT_DIGESTS:
            raise BenchmarkContractError("no closed B0 candidate environment for comparator")
        if environment_digest != ENVIRONMENT_DIGESTS[slot.comparator] or runner_digest != RUNNER_DIGESTS[slot.comparator]:
            raise BenchmarkContractError("comparator environment or runner identity mismatch")
        ds, sp = dataset.primitive(), split.primitive()
        if (dataset.status != SYNTHETIC_DATASET or split.status != SYNTHETIC_SPLIT
                or canonical_bytes(ds["task"]) != canonical_bytes(slot.task.primitive())
                or canonical_bytes(sp["task"]) != canonical_bytes(slot.task.primitive())
                or sp["dataset_digest"] != dataset.digest or sp["plan_digest"] != slot.plan_digest
                or sp["split_id"] != slot.task.split_id or sp["seed"] != slot.budget.seed):
            raise BenchmarkContractError("synthetic dataset or split parent mismatch")
        if (type(fold_id) is not str or not fold_id.startswith("synthetic-")
                or type(repeat) is not int or repeat != 0
                or type(fold) is not int or fold < 0 or fold >= len(sp["folds"])
                or sp["folds"][fold]["fold_id"] != fold_id):
            raise BenchmarkContractError("synthetic repeat or fold identity mismatch")
        selected = sp["folds"][fold]
        official = pinned_official_splits()[slot.task.task_id]
        adapter_digest = None
        if core_adapter is not None:
            if not isinstance(core_adapter, CoreB0AdapterContract) or slot.comparator != "VIXANA_CORE":
                raise BenchmarkContractError("Core adapter reference requires a Core slot")
            adapter = core_adapter.primitive()
            if (adapter["slot_digest"] != slot.digest
                    or adapter["configuration_digest"] != configuration.digest
                    or adapter["environment_digest"] != environment_digest
                    or adapter["official_split_digest"] != official.digest
                    or adapter["fold"] != fold or adapter["repeat"] != repeat
                    or adapter["core_metric_id"] != ("mae" if slot.task.metric == "mean_absolute_error" else slot.task.metric)):
                raise BenchmarkContractError("Core adapter reference identity mismatch")
            adapter_digest = core_adapter.digest
        direction = _DIRECTIONS[slot.task.metric]
        obj = objective.primitive()
        if obj["primary_metric"] != slot.task.metric or obj["primary_direction"] != direction:
            raise BenchmarkContractError("custody objective mismatch")
        record = {
            "schema": CONTEXT_SCHEMA, "task": slot.task.primitive(),
            "task_digest": canonical_digest(slot.task.primitive()),
            "plan_digest": slot.plan_digest, "protocol_digest": protocol.digest,
            "slot_digest": slot.digest, "comparator": slot.comparator,
            "objective_digest": objective.digest, "configuration_digest": configuration.digest,
            "environment_digest": environment_digest, "runner_digest": runner_digest,
            "core_adapter_digest": adapter_digest, "official_split_reference_digest": official.digest,
            "official_fold_correspondence": "NOT_ESTABLISHED_SYNTHETIC_FIXTURE",
            "dataset_digest": dataset.digest, "dataset_content_sha256": ds["content_sha256"],
            "dataset_status": SYNTHETIC_DATASET, "split_digest": split.digest,
            "split_status": SYNTHETIC_SPLIT, "repeat": repeat, "fold": fold,
            "fold_id": fold_id, "partition_role": ROLE,
            "training_rows_digest": canonical_digest(selected["train_rows"]),
            "inner_validation_rows_digest": canonical_digest(selected["validation_rows"]),
            "outer_evaluation_rows": selected["outer_evaluation_rows"],
            "outer_evaluation_rows_digest": canonical_digest(selected["outer_evaluation_rows"]),
            "metric": slot.task.metric, "direction": direction,
            "runner_metric_argument": obj["runner_metric_argument"],
            "provenance": PROVENANCE, "leakage_status": "RUNTIME_UNVERIFIED",
            "execution_status": "NO_FIT_NO_WORKER", "physical_fit_authority": 0,
        }
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())

    def primitive(self) -> dict:
        return json.loads(self._canonical)


def _artifact_fields(kind: str) -> set[str]:
    common = {"schema", "context_digest", "task_digest", "dataset_digest", "split_digest",
              "slot_digest", "configuration_digest", "environment_digest", "runner_digest",
              "metric", "direction", "repeat", "fold", "fold_id", "partition_role",
              "row_ids", "row_ids_digest", "rows", "artifact_digest", "class_order",
              "positive_class", "provenance", "verification_status", "physical_fit_authority"}
    return common | ({"prediction_kind"} if kind == "prediction" else {"truth_source"})


def _artifact_refs(context: SyntheticCustodyContext) -> dict:
    ctx = context.primitive()
    return {key: ctx[key] for key in ("task_digest", "dataset_digest", "split_digest", "slot_digest",
                                      "configuration_digest", "environment_digest", "runner_digest",
                                      "metric", "direction", "repeat", "fold", "fold_id", "partition_role")}


def _validate_rows(record: dict, context: SyntheticCustodyContext, label: str, value_field: str) -> None:
    expected_rows = context.primitive()["outer_evaluation_rows"]
    ids = record["row_ids"]
    if (type(ids) is not list or any(type(row_id) is not str or not row_id for row_id in ids)
            or ids != expected_rows or len(ids) != len(set(ids))):
        raise BenchmarkContractError(f"{label} row identities are missing, extra, duplicate, or out of order")
    if record["row_ids_digest"] != canonical_digest(ids):
        raise BenchmarkContractError(f"{label} row commitment mismatch")
    rows = record["rows"]
    if (type(rows) is not list or len(rows) != len(ids)
            or any(type(row) is not dict or set(row) != {"row_id", value_field}
                   or row["row_id"] != row_id for row, row_id in zip(rows, ids, strict=True))):
        raise BenchmarkContractError(f"{label} artifact rows misaligned")
    if record["artifact_digest"] != canonical_digest(rows):
        raise BenchmarkContractError(f"{label} artifact digest mismatch")


def _validate_class_identity(record: dict, metric: str) -> None:
    classes = record["class_order"]
    positive = record["positive_class"]
    if metric == "mean_absolute_error":
        if classes != [] or positive is not None:
            raise BenchmarkContractError("regression cannot declare class identity")
        return
    minimum = 2 if metric == "roc_auc" else 3
    if (type(classes) is not list or len(classes) < minimum
            or (metric == "roc_auc" and len(classes) != 2)
            or any(type(label) is not str or not label for label in classes)
            or len(classes) != len(set(classes))):
        raise BenchmarkContractError("classification requires a unique ordered label domain")
    if positive != (classes[1] if metric == "roc_auc" else None):
        raise BenchmarkContractError("positive class identity mismatch")


@dataclass(frozen=True, init=False)
class HeldOutTruthEvidence:
    _canonical: bytes
    digest: str

    def __init__(self, payload: Mapping[str, object], context: SyntheticCustodyContext):
        if not isinstance(context, SyntheticCustodyContext):
            raise BenchmarkContractError("validated custody context required")
        raw, record = _snapshot(payload, _artifact_fields("truth"), "held-out truth")
        _exact(record, {"schema": TRUTH_SCHEMA, "context_digest": context.digest,
                        **_artifact_refs(context), "provenance": PROVENANCE,
                        "partition_role": ROLE, "truth_source": "INDEPENDENT_SYNTHETIC_FIXTURE",
                        "verification_status": "STRUCTURAL_ONLY", "physical_fit_authority": 0}, "truth")
        _validate_rows(record, context, "truth", "value")
        metric = context.primitive()["metric"]
        _validate_class_identity(record, metric)
        classes = set(record["class_order"])
        for row in record["rows"]:
            value = row["value"]
            if metric == "mean_absolute_error":
                _finite(value, "truth")
            elif type(value) is not str or value not in classes:
                raise BenchmarkContractError("truth label outside declared class domain")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())

    def primitive(self) -> dict:
        return json.loads(self._canonical)


@dataclass(frozen=True, init=False)
class PredictionEvidence:
    _canonical: bytes
    digest: str

    def __init__(self, payload: Mapping[str, object], context: SyntheticCustodyContext):
        if not isinstance(context, SyntheticCustodyContext):
            raise BenchmarkContractError("validated custody context required")
        raw, record = _snapshot(payload, _artifact_fields("prediction"), "prediction")
        _exact(record, {"schema": PREDICTION_SCHEMA, "context_digest": context.digest,
                        **_artifact_refs(context), "provenance": PROVENANCE,
                        "partition_role": ROLE, "verification_status": "STRUCTURAL_ONLY",
                        "physical_fit_authority": 0}, "prediction")
        _validate_rows(record, context, "prediction", "values")
        metric = context.primitive()["metric"]
        _validate_class_identity(record, metric)
        kind = record["prediction_kind"]
        allowed = ("CLASS_PROBABILITIES", "BINARY_SCORE") if metric == "roc_auc" else (
            "CLASS_PROBABILITIES",) if metric == "log_loss" else ("SCALAR",)
        if kind not in allowed:
            raise BenchmarkContractError("prediction kind incompatible with B0 metric")
        width = 1 if kind in ("SCALAR", "BINARY_SCORE") else len(record["class_order"])
        for row in record["rows"]:
            values = row["values"]
            if type(values) is not list or len(values) != width:
                raise BenchmarkContractError("prediction shape or class column count mismatch")
            numbers = [_finite(value, "prediction") for value in values]
            if kind == "CLASS_PROBABILITIES":
                if any(value < 0 or value > 1 for value in numbers):
                    raise BenchmarkContractError("class probabilities outside [0,1]")
                if not math.isclose(math.fsum(numbers), 1.0, rel_tol=0.0,
                                    abs_tol=PROBABILITY_SUM_ABS_TOLERANCE):
                    raise BenchmarkContractError("class probabilities are not normalized")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())

    def primitive(self) -> dict:
        return json.loads(self._canonical)


def proposed_artifact_payload(context: SyntheticCustodyContext, *, rows: list[dict],
                              class_order: list[str], positive_class: str | None,
                              prediction_kind: str | None = None) -> dict:
    """Construct a synthetic artifact claim for validation, never execution evidence."""
    if not isinstance(context, SyntheticCustodyContext):
        raise BenchmarkContractError("validated custody context required")
    ctx = context.primitive()
    is_prediction = prediction_kind is not None
    return {"schema": PREDICTION_SCHEMA if is_prediction else TRUTH_SCHEMA,
            "context_digest": context.digest, **_artifact_refs(context),
            "row_ids": [row["row_id"] for row in rows],
            "row_ids_digest": canonical_digest([row["row_id"] for row in rows]),
            "rows": rows, "artifact_digest": canonical_digest(rows),
            "class_order": class_order, "positive_class": positive_class,
            "provenance": PROVENANCE, "verification_status": "STRUCTURAL_ONLY",
            "physical_fit_authority": 0,
            **({"prediction_kind": prediction_kind} if is_prediction else
               {"truth_source": "INDEPENDENT_SYNTHETIC_FIXTURE"})}


def _roc_auc(labels: list[str], scores: list[float], positive: str) -> float:
    n_pos = sum(label == positive for label in labels)
    n_neg = len(labels) - n_pos
    if not n_pos or not n_neg:
        raise BenchmarkContractError("ROC-AUC undefined for single-class held-out truth")
    ordered = sorted(zip(scores, labels, strict=True), key=lambda pair: pair[0])
    rank_sum = 0.0
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0
        rank_sum += average_rank * sum(label == positive for _, label in ordered[index:end])
        index = end
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def _recompute(prediction: PredictionEvidence, truth: HeldOutTruthEvidence, metric: str) -> float:
    p, t = prediction.primitive(), truth.primitive()
    if (p["context_digest"] != t["context_digest"] or p["row_ids"] != t["row_ids"]
            or p["class_order"] != t["class_order"] or p["positive_class"] != t["positive_class"]):
        raise BenchmarkContractError("prediction and independent truth custody mismatch")
    values = [row["values"] for row in p["rows"]]
    targets = [row["value"] for row in t["rows"]]
    try:
        if metric == "roc_auc":
            scores = [row[1] if p["prediction_kind"] == "CLASS_PROBABILITIES" else row[0]
                      for row in values]
            result = _roc_auc(targets, scores, p["positive_class"])
        elif metric == "log_loss":
            index = {label: pos for pos, label in enumerate(p["class_order"])}
            result = math.fsum(-math.log(max(row[index[target]], LOG_LOSS_ZERO_FLOOR))
                               for target, row in zip(targets, values, strict=True)) / len(targets)
        elif metric == "mean_absolute_error":
            result = math.fsum(abs(target - row[0])
                               for target, row in zip(targets, values, strict=True)) / len(targets)
        else:
            raise BenchmarkContractError("unsupported B0 metric")
    except BenchmarkContractError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise BenchmarkContractError("independent metric arithmetic failed") from exc
    return _finite(result, "independent metric")


@dataclass(frozen=True, init=False)
class IndependentMetricEvidence:
    _canonical: bytes
    digest: str
    score: float

    def __init__(self, context: SyntheticCustodyContext,
                 prediction: PredictionEvidence, truth: HeldOutTruthEvidence,
                 *, claimed_metric: str, claimed_direction: str):
        if not all((isinstance(context, SyntheticCustodyContext),
                    isinstance(prediction, PredictionEvidence),
                    isinstance(truth, HeldOutTruthEvidence))):
            raise BenchmarkContractError("validated prediction and truth custody required")
        ctx = context.primitive()
        if (claimed_metric != ctx["metric"] or claimed_direction != ctx["direction"]
                or prediction.primitive()["context_digest"] != context.digest
                or truth.primitive()["context_digest"] != context.digest):
            raise BenchmarkContractError("metric task, direction, or custody mismatch")
        score = _recompute(prediction, truth, claimed_metric)
        record = {"schema": METRIC_SCHEMA, "context_digest": context.digest,
                  "prediction_digest": prediction.digest, "truth_digest": truth.digest,
                  "task_digest": ctx["task_digest"], "slot_digest": ctx["slot_digest"],
                  "metric": claimed_metric, "direction": claimed_direction,
                  "score": score, "calculation_policy": "B0_PER_FOLD_PURE_V1",
                  "probability_sum_abs_tolerance": PROBABILITY_SUM_ABS_TOLERANCE,
                  "log_loss_zero_floor": LOG_LOSS_ZERO_FLOOR if claimed_metric == "log_loss" else None,
                  "provenance": PROVENANCE, "status": "SYNTHETIC_RECOMPUTED_RUNTIME_UNVERIFIED",
                  "physical_fit_authority": 0}
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())
        object.__setattr__(self, "score", score)

    def primitive(self) -> dict:
        return json.loads(self._canonical)


@dataclass(frozen=True, init=False)
class ReportedScoreComparison:
    _canonical: bytes
    digest: str
    status: str

    def __init__(self, context: SyntheticCustodyContext, metric: IndependentMetricEvidence,
                 *, reported_metric: str, reported_direction: str, reported_score: float | None,
                 representation: str, reported_outcome: str = "SUCCESS"):
        if not isinstance(context, SyntheticCustodyContext) or not isinstance(metric, IndependentMetricEvidence):
            raise BenchmarkContractError("validated independent metric required")
        ctx, independent = context.primitive(), metric.primitive()
        if (reported_metric != ctx["metric"] or reported_direction != ctx["direction"]
                or independent["context_digest"] != context.digest
                or independent["metric"] != reported_metric
                or reported_outcome != "SUCCESS"):
            raise BenchmarkContractError("reported metric, direction, outcome, or custody mismatch")
        if reported_score is None:
            if representation != "MISSING":
                raise BenchmarkContractError("missing reported score needs explicit representation")
            normalized = None
            status = "MISSING_REPORTED_SCORE"
            difference = None
        else:
            value = _finite(reported_score, "reported score")
            if representation == "AMLB_NEGATED_OPTIMIZATION":
                if ctx["metric"] == "roc_auc" or not str(ctx["runner_metric_argument"]).startswith("neg_") or value > 0:
                    raise BenchmarkContractError("invalid AMLB loss-sign interpretation")
                normalized = -value
            elif representation == "RAW_SCIENTIFIC":
                normalized = value
            else:
                raise BenchmarkContractError("unsupported reported score representation")
            if ((ctx["metric"] == "roc_auc" and not 0 <= normalized <= 1)
                    or (ctx["metric"] != "roc_auc" and normalized < 0)):
                raise BenchmarkContractError("reported score has invalid scientific sign or domain")
            difference = abs(normalized - independent["score"])
            status = ("MATCH_WITH_PROPOSED_NUMERIC_POLICY"
                      if math.isclose(normalized, independent["score"],
                                      rel_tol=SCORE_REL_TOLERANCE, abs_tol=SCORE_ABS_TOLERANCE)
                      else "DISAGREEMENT")
        record = {"schema": COMPARISON_SCHEMA, "context_digest": context.digest,
                  "metric_evidence_digest": metric.digest,
                  "prediction_digest": independent["prediction_digest"],
                  "truth_digest": independent["truth_digest"],
                  "metric": reported_metric, "direction": reported_direction,
                  "reported_outcome": reported_outcome,
                  "independent_score": independent["score"], "reported_score": reported_score,
                  "reported_representation": representation, "normalized_reported_score": normalized,
                  "absolute_difference": difference, "status": status,
                  "numeric_policy": {"absolute_tolerance": SCORE_ABS_TOLERANCE,
                                     "relative_tolerance": SCORE_REL_TOLERANCE,
                                     "approval": "PROPOSED_SCIENCE_REVIEW_PENDING"},
                  "provenance": PROVENANCE, "physical_fit_authority": 0}
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", hashlib.sha256(raw).hexdigest())
        object.__setattr__(self, "status", status)

    def primitive(self) -> dict:
        return json.loads(self._canonical)


def bind_synthetic_recomputation_receipt(
    context: SyntheticCustodyContext, prediction: PredictionEvidence,
    truth: HeldOutTruthEvidence, metric: IndependentMetricEvidence,
    comparison: ReportedScoreComparison, receipt_payload: Mapping[str, object],
    slot: DryRunComparisonSlot, dataset: DatasetAdmissionEvidence,
    split: EvaluationSplitEvidence,
) -> dict:
    """Link separate scored development evidence to an incomplete v2 receipt."""
    if not all((isinstance(context, SyntheticCustodyContext), isinstance(prediction, PredictionEvidence),
                isinstance(truth, HeldOutTruthEvidence), isinstance(metric, IndependentMetricEvidence),
                isinstance(comparison, ReportedScoreComparison))):
        raise BenchmarkContractError("validated synthetic recomputation chain required")
    ctx = context.primitive()
    if (not isinstance(slot, DryRunComparisonSlot) or not isinstance(dataset, DatasetAdmissionEvidence)
            or not isinstance(split, EvaluationSplitEvidence)
            or ctx["slot_digest"] != slot.digest or ctx["dataset_digest"] != dataset.digest
            or ctx["split_digest"] != split.digest or ctx["task_digest"] != canonical_digest(slot.task.primitive())
            or prediction.primitive()["context_digest"] != context.digest
            or truth.primitive()["context_digest"] != context.digest
            or metric.primitive()["prediction_digest"] != prediction.digest
            or metric.primitive()["truth_digest"] != truth.digest
            or comparison.primitive()["metric_evidence_digest"] != metric.digest):
        raise BenchmarkContractError("synthetic recomputation parent identity mismatch")
    receipt = validate_bound_benchmark_receipt(receipt_payload, slot, dataset, split)
    rec = receipt.primitive()
    if (rec["schema"] != RECEIPT_SCHEMA_V2 or rec["provenance"] != SYNTHETIC
            or rec["outcome"] != "INCOMPLETE_EVIDENCE" or rec["score"] is not None
            or any(rec["evidence"][key] is not None for key in EVIDENCE_KEYS)):
        raise BenchmarkContractError("synthetic receipt cannot claim verified execution or a score")
    return {"schema": TRACE_SCHEMA, "context_digest": context.digest,
            "prediction_digest": prediction.digest, "truth_digest": truth.digest,
            "metric_evidence_digest": metric.digest, "comparison_digest": comparison.digest,
            "receipt_digest": receipt.digest, "slot_digest": slot.digest,
            "status": "SYNTHETIC_SOURCE_TEST_ONLY_RUNTIME_UNVERIFIED",
            "physical_fit_authority": 0}
