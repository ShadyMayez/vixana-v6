"""No-fit B0 comparator objective references; never runtime or science approval.

The pinned AMLB v2.1.7 adapter mappings describe source-level argument flow.
They do not prove a framework build honored the objective. Missing comparator
builds/configurations and the proposed metric policy remain review blockers.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Mapping

from backend.automl.v6.canonical import CanonicalizationError, canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, DryRunComparisonSlot,
)
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft
from tools.release_engineering.stage3_benchmark_receipts import ValidatedBenchmarkResultReceipt

OBJECTIVE_SCHEMA = "vixana.stage3.b0-comparator-objective-binding/1"
PROPOSED = "PROPOSED_SCIENCE_REVIEW_PENDING"
MAPPING_ONLY = "ADAPTER_MAPPING_VERIFIED_RUNTIME_UNVERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"
UNSUPPORTED = "UNSUPPORTED_CURRENT_CORE_V1"
AMLB_TAG = "v2.1.7"
AMLB_REVISION = "73823c55d8674761aab25520a75cbeea065ca124"
AMLB_CONFIG_SHA256 = "7a7c6fe7ac4b5697f7919aaac830a5e4e1c65f98919f1690fd7c7e6815fb3d48"
AMLB_FRAMEWORK_DEFINITIONS_SHA256 = "aff52894154a0703564e25f2ba55d42227980cfb461aec9e867aae13e33b950c"
CANDIDATE_CONFIG_SHA256 = "283a0b516e5748815aa53e9e861ce801b6c6d95ca572e86629367e51d6f63b32"

_METRICS = {
    "roc_auc": ("MAXIMIZE", "auc", "CLASS_PROBABILITIES"),
    "log_loss": ("MINIMIZE", "logloss", "CLASS_PROBABILITIES"),
    "mean_absolute_error": ("MINIMIZE", "mae", "SCALAR"),
}
_AMLB_SOURCES = {
    "AUTOGLUON": ("frameworks/AutoGluon/exec.py", "13cde0745e88155f4b5e69d1e068a38e75d7119db20dac78970d0d1ca37e9a73"),
    "FLAML": ("frameworks/flaml/exec.py", "10dbe15e5b6f9d6fcda6135bbba0685e2f26691ea72314f632ec6c0086e7b786"),
    "GAMA": ("frameworks/GAMA/exec.py", "ec13d393d5bc17b4ebf13ac20f780b9de3dc4bcdaf1b38e813cb8f47a35e4074"),
    "H2O_AUTOML": ("frameworks/H2OAutoML/exec.py", "b2132dc1ae2e1fbe1cee381b6340a7b8cbd617a1d44b7ee2e1b71476134a1210"),
    "TUNED_RF": ("frameworks/TunedRandomForest/exec.py", "af90e23dc3a3b3c4241fb7ff97e41fd9c4560e88af6791c13673ceb03571b3d6"),
}
_RUNNER_MAP = {
    "AUTOGLUON": {"roc_auc": "roc_auc", "log_loss": "log_loss", "mean_absolute_error": "mean_absolute_error"},
    "FLAML": {"roc_auc": "roc_auc", "log_loss": "log_loss", "mean_absolute_error": "mae"},
    "GAMA": {"roc_auc": "roc_auc", "log_loss": "neg_log_loss", "mean_absolute_error": "neg_mean_absolute_error"},
    "H2O_AUTOML": {"roc_auc": "AUC", "log_loss": "logloss", "mean_absolute_error": "mae"},
    "TUNED_RF": {"roc_auc": "roc_auc", "log_loss": "neg_log_loss", "mean_absolute_error": "neg_mean_absolute_error"},
    "VIXANA_CORE": {"roc_auc": "roc_auc", "log_loss": "log_loss", "mean_absolute_error": "mae"},
    "VIXANA_SEMANTIC": {"roc_auc": None, "log_loss": None, "mean_absolute_error": None},
}
_CORE_SOURCE_SHA256 = "3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d"


def candidate_config_sha256() -> str:
    """Verify the byte-pinned, inert AMLB task definition before referencing it."""
    path = Path(__file__).resolve().parents[2] / "docs/benchmark/stage3_b0_amlb_candidate.yaml"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != CANDIDATE_CONFIG_SHA256:
        raise BenchmarkContractError("AMLB candidate configuration digest mismatch")
    return digest


def _source_reference(comparator: str) -> tuple[str | None, str | None]:
    if comparator in _AMLB_SOURCES:
        path, digest = _AMLB_SOURCES[comparator]
        return (f"https://raw.githubusercontent.com/openml/automlbenchmark/{AMLB_TAG}/{path}", digest)
    if comparator == "VIXANA_CORE":
        # This binding describes the frozen comparator candidate snapshot. The
        # current production Mainline is versioned separately by the B0 handoff
        # preflight; changing its source must not rewrite historical evidence.
        snapshot = (Path(__file__).resolve().parents[2]
                    / "docs/benchmark/stage3_b0_environments/core/manifest.json")
        try:
            historical = json.loads(snapshot.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BenchmarkContractError("frozen Core source snapshot is unavailable") from exc
        if historical.get("adapter_source_sha256") != _CORE_SOURCE_SHA256:
            raise BenchmarkContractError("frozen Core V1 source changed")
        return ("backend/automl/v6/v6_mainline.py", _CORE_SOURCE_SHA256)
    return (None, None)


def proposed_objective_payload(
    protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
) -> dict[str, object]:
    """Describe intended objective and bounded source evidence for one inert slot."""
    if not isinstance(protocol, BenchmarkProtocolDraft) or not isinstance(slot, DryRunComparisonSlot):
        raise BenchmarkContractError("protocol and B0 comparison slot required")
    p = protocol.primitive()
    if p["plan_digest"] != slot.plan_digest or p["budget"] != slot.budget.__dict__:
        raise BenchmarkContractError("objective slot is outside protocol plan")
    policy = next((item for item in p["metric_policy"]
                   if item["task_id"] == slot.task.task_id), None)
    if policy is None or policy["metric"] != slot.task.metric:
        raise BenchmarkContractError("objective metric policy mismatch")
    metric = slot.task.metric
    direction, amlb_metric, prediction_kind = _METRICS[metric]
    if policy["direction"] != direction:
        raise BenchmarkContractError("objective direction mismatch")
    observation = next((item for item in p["openml_observations"]
                        if item["task_id"] == slot.task.task_id), None)
    if observation is None:
        raise BenchmarkContractError("OpenML task observation missing")
    comparator = slot.comparator
    runner_metric = _RUNNER_MAP[comparator][metric]
    source_url, source_sha = _source_reference(comparator)
    external = comparator in _AMLB_SOURCES
    if comparator == "VIXANA_CORE" and metric == "mean_absolute_error":
        state, selection_use = NOT_VERIFIED, "MAINLINE_MAE_SOURCE_IMPLEMENTED_B0_ADAPTER_UNPINNED"
    elif comparator in ("VIXANA_CORE", "VIXANA_SEMANTIC"):
        state, selection_use = NOT_VERIFIED, "B0_ADAPTER_NOT_PINNED"
    elif comparator == "H2O_AUTOML":
        state, selection_use = NOT_VERIFIED, "SORT_AND_STOPPING_OVERRIDE_PROPOSED_RUNTIME_UNVERIFIED"
    else:
        state, selection_use = MAPPING_ONLY, "SEARCH_OR_SELECTION_ARGUMENT"
    if runner_metric is None:
        transform = None
        runner_direction = None
    elif runner_metric.startswith("neg_"):
        transform = "NEGATE_LOSS_FOR_MAXIMIZING_SCORER"
        runner_direction = "MAXIMIZE"
    elif comparator == "FLAML" and metric == "roc_auc":
        transform = "ONE_MINUS_AUC_INTERNAL"
        runner_direction = "MINIMIZE"
    else:
        transform = "FRAMEWORK_INTERNAL_OR_IDENTITY"
        runner_direction = direction
    return {
        "schema": OBJECTIVE_SCHEMA,
        "protocol_digest": protocol.digest,
        "plan_digest": slot.plan_digest, "slot_digest": slot.digest,
        "task": slot.task.primitive(), "comparator": comparator,
        "primary_metric": metric, "primary_direction": direction,
        "openml_evaluation_measure": observation["openml_evaluation_measure"],
        "requested_optimization_objective": metric,
        "amlb_task_metric": amlb_metric if external else None,
        "runner_metric_argument": runner_metric,
        "runner_metric_direction": runner_direction,
        "scoring_transform": transform,
        "prediction_requirement": prediction_kind,
        "selection_use": selection_use,
        "support_state": state,
        "adapter_source_url": source_url, "adapter_source_sha256": source_sha,
        "amlb_tag": AMLB_TAG if external else None,
        "amlb_revision": AMLB_REVISION if external else None,
        "amlb_config_sha256": AMLB_CONFIG_SHA256 if external else None,
        "amlb_framework_definitions_sha256": AMLB_FRAMEWORK_DEFINITIONS_SHA256 if external else None,
        "candidate_config_sha256": candidate_config_sha256() if external else None,
        "comparator_build_config_digest": None,
        "runtime_objective_verified": False,
        "independent_metric_recomputation": "NOT_PERFORMED",
        "governance_status": PROPOSED,
    }


@dataclass(frozen=True, init=False)
class BenchmarkObjectiveBinding:
    _canonical: bytes
    digest: str
    support_state: str

    def __init__(self, payload: Mapping[str, object], protocol: BenchmarkProtocolDraft,
                 slot: DryRunComparisonSlot):
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("objective binding must be a mapping")
        try:
            raw = canonical_bytes(payload)
            record = json.loads(raw)
        except (CanonicalizationError, TypeError, ValueError) as exc:
            raise BenchmarkContractError("objective binding is not canonical JSON") from exc
        expected = proposed_objective_payload(protocol, slot)
        if type(record) is not dict or canonical_bytes(record) != canonical_bytes(expected):
            raise BenchmarkContractError("objective binding differs from pinned proposed policy")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))
        object.__setattr__(self, "support_state", record["support_state"])

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def verify_objective_receipt_reference(
    binding: BenchmarkObjectiveBinding, protocol: BenchmarkProtocolDraft,
    slot: DryRunComparisonSlot, receipt_payload: Mapping[str, object],
) -> tuple[str, ValidatedBenchmarkResultReceipt]:
    """Check v1/v2 receipt identity without qualifying a scientific result."""
    if not isinstance(binding, BenchmarkObjectiveBinding):
        raise BenchmarkContractError("objective binding required")
    BenchmarkObjectiveBinding(binding.primitive(), protocol, slot)
    if binding.support_state != MAPPING_ONLY:
        raise BenchmarkContractError("unsupported or unverified optimization objective")
    receipt = ValidatedBenchmarkResultReceipt(receipt_payload, slot)
    if (receipt.primitive()["metric"] != binding.primitive()["primary_metric"]
            or receipt.primitive()["metric_direction"] != binding.primitive()["primary_direction"]):
        raise BenchmarkContractError("receipt objective metric mismatch")
    return "OBJECTIVE_REFERENCE_ONLY_SCIENCE_REVIEW_PENDING", receipt
