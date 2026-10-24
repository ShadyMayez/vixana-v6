"""Canonical, non-executing B0 comparator configuration candidates.

This records proposed source/configuration identities only. No selected build,
dependency closure, runtime objective receipt, or science approval exists.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Mapping

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    ALLOWED_COMPARATORS, BenchmarkContractError, DryRunComparisonSlot,
)
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft
from tools.release_engineering.stage3_benchmark_objectives import (
    AMLB_REVISION, AMLB_TAG, BenchmarkObjectiveBinding, _AMLB_SOURCES,
    _CORE_SOURCE_SHA256, _METRICS, _RUNNER_MAP,
    verify_objective_receipt_reference,
)
from tools.release_engineering.stage3_h2o_b0_objective import (
    H2O_API_CANDIDATE_VERSION, H2OB0ObjectiveOverride, proposed_h2o_override,
)

MANIFEST_SCHEMA = "vixana.stage3.b0-comparator-candidate-manifest/1"
CONFIG_SCHEMA = "vixana.stage3.b0-comparator-slot-config/1"
MANIFEST_SHA256 = "6ba35b1a8ce59732105aab5c2f0469d627fd249ace1d78ffc5b15973765b79d6"
_TASK_METRICS = ((168757, "roc_auc"), (7593, "log_loss"),
                 (362423, "mean_absolute_error"))
_PROPOSALS = {
    "VIXANA_CORE": ("V6_MAINLINE_CORE_V1", ("numpy", "scikit-learn", "catboost"),
                    "CORE_SOURCE_MAE_SUPPORTED_B0_ADAPTER_UNVERIFIED"),
    "VIXANA_SEMANTIC": ("PHASE3C_R4_DIVERSITY_STATIC_V1_PORTFOLIO_REFERENCE",
                        ("VIXANA_CORE", "MODELING_LLM_ADAPTER"), "NOT_VERIFIED"),
    "AUTOGLUON": ("UNSELECTED", ("autogluon.tabular",), "ADAPTER_MAPPING_VERIFIED"),
    "H2O_AUTOML": (H2O_API_CANDIDATE_VERSION, ("h2o", "Java runtime"),
                    "SORT_AND_STOP_CONFIGURATION_INTENT_ONLY"),
    "FLAML": ("UNSELECTED", ("flaml",), "ADAPTER_MAPPING_VERIFIED"),
    "GAMA": ("UNSELECTED", ("gama",), "ADAPTER_MAPPING_VERIFIED"),
    "TUNED_RF": ("UNSELECTED", ("scikit-learn",), "ADAPTER_MAPPING_VERIFIED"),
}


def proposed_candidate_manifest() -> dict[str, object]:
    """Build the seven-review-candidate source snapshot without a run budget."""
    if set(_PROPOSALS) != set(ALLOWED_COMPARATORS):
        raise BenchmarkContractError("comparator candidate set differs from B0 matrix")
    entries = []
    for comparator in ALLOWED_COMPARATORS:
        version, dependencies, source_state = _PROPOSALS[comparator]
        tasks = []
        for task_id, metric in _TASK_METRICS:
            direction, amlb_metric, prediction = _METRICS[metric]
            runner = _RUNNER_MAP[comparator][metric]
            if comparator == "H2O_AUTOML":
                override = proposed_h2o_override(task_id, metric)
                stopping = override["framework_params"]["stopping_metric"]
                override_digest = canonical_digest(override)
            else:
                stopping = None
                override_digest = None
            runner_direction = ("MAXIMIZE" if runner and runner.startswith("neg_")
                                else "MINIMIZE" if comparator == "FLAML" and metric == "roc_auc"
                                else direction if runner else None)
            tasks.append({
                "task_id": task_id, "primary_metric": metric, "direction": direction,
                "amlb_metric": amlb_metric if comparator not in ("VIXANA_CORE", "VIXANA_SEMANTIC") else None,
                "runner_objective": runner, "runner_direction": runner_direction,
                "stopping_objective": stopping,
                "prediction_requirement": prediction,
                "h2o_override_digest": override_digest,
            })
        entries.append({
            "comparator": comparator,
            "framework_version_proposed": version,
            "exact_build_artifact": None,
            "adapter_source_revision": AMLB_REVISION if comparator not in ("VIXANA_CORE", "VIXANA_SEMANTIC") else None,
            "adapter_source_path": (_AMLB_SOURCES[comparator][0] if comparator in _AMLB_SOURCES
                                    else "backend/automl/v6/v6_mainline.py" if comparator == "VIXANA_CORE"
                                    else None),
            "adapter_source_sha256": (_AMLB_SOURCES[comparator][1] if comparator in _AMLB_SOURCES
                                      else _CORE_SOURCE_SHA256 if comparator == "VIXANA_CORE"
                                      else None),
            "related_source_sha256": ({
                name: hashlib.sha256((Path(__file__).resolve().parents[2] / name).read_bytes()).hexdigest()
                for name in (
                    "backend/automl/v6/v6_mainline_selection.py",
                    "backend/automl/v6/preprocessing_search.py",
                )
            } if comparator == "VIXANA_CORE" else {}),
            "required_runtime_dependencies_unpinned": list(dependencies),
            "dependency_closure_verified": False,
            "source_verification_status": source_state,
            "runtime_verification_status": "NOT_VERIFIED",
            "task_objectives": tasks,
            "outstanding_blockers": [
                "SELECTED_BUILD_AND_DEPENDENCY_LOCK",
                "B0_ADAPTER_AND_OUTPUT_CUSTODY_VERIFICATION",
                "OBJECTIVE_SEARCH_STOPPING_AND_FINAL_SCORE_RUNTIME_VERIFICATION",
                "SCIENCE_AND_OWNER_APPROVAL",
            ],
        })
    return {
        "schema": MANIFEST_SCHEMA,
        "amlb_source_reference": {"tag": AMLB_TAG, "revision": AMLB_REVISION},
        "comparators": entries,
        "physical_fit_authority": 0,
        "protocol_status": "PROPOSED_SCIENCE_REVIEW_PENDING",
    }


def candidate_manifest_sha256() -> str:
    path = Path(__file__).resolve().parents[2] / "docs/benchmark/stage3_b0_comparator_candidates.json"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise BenchmarkContractError("comparator candidate manifest bytes changed")
    try:
        stored = json.loads(raw)
    except ValueError as exc:
        raise BenchmarkContractError("comparator candidate manifest is not JSON") from exc
    if canonical_bytes(stored) != canonical_bytes(proposed_candidate_manifest()):
        raise BenchmarkContractError("comparator candidate manifest differs from source policy")
    return MANIFEST_SHA256


def proposed_slot_configuration_payload(binding: BenchmarkObjectiveBinding,
                                        protocol: BenchmarkProtocolDraft,
                                        slot: DryRunComparisonSlot) -> dict[str, object]:
    """Bind one candidate configuration to the frozen task, protocol, and slot."""
    if not isinstance(binding, BenchmarkObjectiveBinding):
        raise BenchmarkContractError("objective binding required")
    BenchmarkObjectiveBinding(binding.primitive(), protocol, slot)
    candidate_manifest_sha256()
    objective = binding.primitive()
    entry = next(item for item in proposed_candidate_manifest()["comparators"]
                 if item["comparator"] == slot.comparator)
    task = next(item for item in entry["task_objectives"]
                if item["task_id"] == slot.task.task_id)
    if (task["primary_metric"] != objective["primary_metric"]
            or task["direction"] != objective["primary_direction"]
            or task["runner_objective"] != objective["runner_metric_argument"]
            or task["runner_direction"] != objective["runner_metric_direction"]
            or task["prediction_requirement"] != objective["prediction_requirement"]):
        raise BenchmarkContractError("candidate configuration objective differs from binding")
    if (entry["adapter_source_sha256"] != objective["adapter_source_sha256"]
            or entry["adapter_source_path"] is None and objective["adapter_source_url"] is not None):
        raise BenchmarkContractError("candidate adapter source differs from objective binding")
    if slot.comparator == "H2O_AUTOML":
        H2OB0ObjectiveOverride(proposed_h2o_override(slot.task.task_id, slot.task.metric))
    return {
        "schema": CONFIG_SCHEMA,
        "protocol_digest": protocol.digest,
        "plan_digest": slot.plan_digest,
        "slot_digest": slot.digest,
        "objective_binding_digest": binding.digest,
        "manifest_sha256": MANIFEST_SHA256,
        "comparator_configuration_digest": canonical_digest(entry),
        "task_configuration_digest": canonical_digest(task),
        "comparator": slot.comparator,
        "task_id": slot.task.task_id,
        "primary_metric": task["primary_metric"],
        "direction": task["direction"],
        "runner_objective": task["runner_objective"],
        "stopping_objective": task["stopping_objective"],
        "h2o_override_digest": task["h2o_override_digest"],
        "exact_build_artifact": None,
        "runtime_objective_verified": False,
        "governance_status": "PROPOSED_SCIENCE_REVIEW_PENDING",
    }


@dataclass(frozen=True, init=False)
class BenchmarkComparatorConfiguration:
    _canonical: bytes
    digest: str

    def __init__(self, payload: Mapping[str, object], binding: BenchmarkObjectiveBinding,
                 protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot):
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("comparator configuration must be a mapping")
        try:
            raw = canonical_bytes(payload)
            record = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise BenchmarkContractError("comparator configuration is not canonical") from exc
        if type(record) is not dict:
            raise BenchmarkContractError("comparator configuration must be an object")
        expected = proposed_slot_configuration_payload(binding, protocol, slot)
        if raw != canonical_bytes(expected):
            raise BenchmarkContractError("comparator configuration differs from pinned candidate")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def verify_configured_receipt_reference(configuration: BenchmarkComparatorConfiguration,
                                        binding: BenchmarkObjectiveBinding,
                                        protocol: BenchmarkProtocolDraft,
                                        slot: DryRunComparisonSlot,
                                        receipt_payload: Mapping[str, object]):
    """Allow only the existing reference-only receipt check after config validation."""
    if not isinstance(configuration, BenchmarkComparatorConfiguration):
        raise BenchmarkContractError("validated comparator configuration required")
    BenchmarkComparatorConfiguration(configuration.primitive(), binding, protocol, slot)
    return verify_objective_receipt_reference(binding, protocol, slot, receipt_payload)
