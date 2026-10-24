"""Non-executing Core V1 B0 adapter boundary.

This module binds reviewed benchmark identities to the existing Core V1 entrypoint.
It neither constructs a worker pool nor calls ``run_pipeline``. Future execution
must separately validate real custody, protected authorization, resource policy,
and prediction/metric evidence; this source contract grants none of them.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Mapping

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, BenchmarkExecutionRefused, DryRunComparisonSlot,
)
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft
from tools.release_engineering.stage3_benchmark_objectives import BenchmarkObjectiveBinding
from tools.release_engineering.stage3_b0_comparator_configs import (
    BenchmarkComparatorConfiguration, proposed_candidate_manifest,
)
from tools.release_engineering.stage3_b0_dependency_evidence import (
    DependencyEnvironmentBinding, VerifiedDependencyEnvironment,
)
from tools.release_engineering.stage3_b0_core_scopes import VerifiedCoreScope
from tools.release_engineering.stage3_official_split_evidence import (
    OfficialOpenMLSplitEvidence, pinned_official_splits,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA_V2, SYNTHETIC, ValidatedBenchmarkResultReceipt,
)

SCHEMA = "vixana.stage3.b0-core-adapter-contract/1"
FUTURE_INPUT_SCHEMA = "vixana.stage3.b0-core-future-input-reference/1"
FUTURE_OUTPUT_SCHEMA = "vixana.stage3.b0-core-future-output-reference/1"
SYNTHETIC_TRACE_SCHEMA = "vixana.stage3.b0-core-synthetic-trace/1"
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_FAMILY_TO_CORE = {
    "binary_classification": ("BINARY", "roc_auc", "roc_auc", "FAVOR_HIGHER"),
    "multiclass_classification": ("MULTICLASS", "log_loss", "log_loss", "FAVOR_LOWER"),
    "regression": ("REGRESSION", "mean_absolute_error", "mae", "FAVOR_LOWER"),
}


def _digest_field(value: object, label: str) -> str:
    if type(value) is not str or _HEX64.fullmatch(value) is None:
        raise BenchmarkContractError(f"{label} requires a SHA-256 reference")
    return value


@dataclass(frozen=True, init=False)
class CoreB0AdapterContract:
    """Immutable, source-checked bridge for a single proposed B0 Core slot."""

    _canonical: bytes
    digest: str

    def __init__(self, protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
                 objective: BenchmarkObjectiveBinding,
                 configuration: BenchmarkComparatorConfiguration,
                 environment: VerifiedDependencyEnvironment,
                 environment_binding: DependencyEnvironmentBinding,
                 official_split: OfficialOpenMLSplitEvidence,
                 no_fit_scope: VerifiedCoreScope, execution_scope: VerifiedCoreScope,
                 *, fold: int):
        if not isinstance(protocol, BenchmarkProtocolDraft) or not isinstance(slot, DryRunComparisonSlot):
            raise BenchmarkContractError("B0 protocol and slot required")
        if slot.comparator != "VIXANA_CORE":
            raise BenchmarkContractError("Core adapter requires VIXANA_CORE slot")
        if type(fold) is not int or fold not in range(10):
            raise BenchmarkContractError("official B0 fold must be 0 through 9")
        if (not isinstance(objective, BenchmarkObjectiveBinding)
                or not isinstance(configuration, BenchmarkComparatorConfiguration)
                or not isinstance(environment, VerifiedDependencyEnvironment)
                or not isinstance(environment_binding, DependencyEnvironmentBinding)
                or not isinstance(official_split, OfficialOpenMLSplitEvidence)):
            raise BenchmarkContractError("validated Core source, environment and split references required")
        BenchmarkObjectiveBinding(objective.primitive(), protocol, slot)
        BenchmarkComparatorConfiguration(configuration.primitive(), objective, protocol, slot)
        expected_binding = DependencyEnvironmentBinding(
            environment, configuration, objective, protocol, slot)
        if environment_binding.digest != expected_binding.digest:
            raise BenchmarkContractError("Core dependency binding mismatch")
        if (not isinstance(no_fit_scope, VerifiedCoreScope)
                or no_fit_scope.scope != "core_no_fit"
                or not isinstance(execution_scope, VerifiedCoreScope)
                or execution_scope.scope != "core_execution"):
            raise BenchmarkContractError("Core source-import scopes mismatch")
        if official_split.digest != pinned_official_splits()[slot.task.task_id].digest:
            raise BenchmarkContractError("official split reference mismatch")
        split = official_split.primitive()
        if canonical_bytes(split["task"]) != canonical_bytes(slot.task.primitive()):
            raise BenchmarkContractError("official split task identity mismatch")
        membership = next((row for row in split["memberships"]
                           if row["repeat"] == 0 and row["fold"] == fold
                           and row["sample"] is None), None)
        if membership is None:
            raise BenchmarkContractError("official fold membership missing")
        task = slot.task
        core_type, b0_metric, core_metric, core_direction = _FAMILY_TO_CORE[task.family]
        objective_record = objective.primitive()
        if (task.metric != b0_metric
                or objective_record["primary_metric"] != b0_metric
                or objective_record["primary_direction"] != ("MAXIMIZE" if core_direction == "FAVOR_HIGHER" else "MINIMIZE")
                or objective_record["runner_metric_argument"] != core_metric
                or objective_record["runtime_objective_verified"] is not False):
            raise BenchmarkContractError("Core task/objective mapping mismatch")
        config = configuration.primitive()
        candidate = next(item for item in proposed_candidate_manifest()["comparators"]
                         if item["comparator"] == "VIXANA_CORE")
        if config["comparator_configuration_digest"] != canonical_digest(candidate):
            raise BenchmarkContractError("Core candidate configuration source mismatch")
        settings = candidate["candidate_configuration"]
        if settings["finalist_selection"] != "SINGLE_INNER_SEARCH_VALIDATION_METRIC_RANKING":
            raise BenchmarkContractError("Core finalist-selection policy mismatch")
        if settings["preprocessing"] != "RAW_DEFAULT_OPTIONAL_COMPLETE_OOF_SURVIVOR_SEARCH":
            raise BenchmarkContractError("Core preprocessing source policy mismatch")
        record = {
            "schema": SCHEMA, "comparator": "VIXANA_CORE", "task_id": task.task_id,
            "task_digest": canonical_digest(task.primitive()),
            "protocol_digest": protocol.digest, "slot_digest": slot.digest,
            "objective_digest": objective.digest, "configuration_digest": configuration.digest,
            "environment_digest": environment.digest,
            "environment_binding_digest": environment_binding.digest,
            "no_fit_scope_digest": no_fit_scope.digest,
            "execution_scope_digest": execution_scope.digest,
            "official_split_digest": official_split.digest,
            "official_split_artifact_sha256": split["artifact_sha256"],
            "repeat": 0, "fold": fold,
            "outer_train_count": membership["train_count"],
            "outer_train_rows_digest": membership["train_rows_digest"],
            "outer_evaluation_count": membership["test_count"],
            "outer_evaluation_rows_digest": membership["test_rows_digest"],
            "core_entrypoint": "backend.automl.v6.v6_mainline.V6MainlineOrchestrator.run_pipeline",
            "core_task_id": str(task.task_id), "core_target_column": task.target,
            "core_task_type": core_type, "core_metric_id": core_metric,
            "core_metric_direction": core_direction,
            "preprocessing_mode": "RAW_PROPOSED_SCIENCE_REVIEW_PENDING",
            "finalist_selection": "SINGLE_INNER_SEARCH_VALIDATION_METRIC_RANKING",
            "outer_evaluation_use": "LOCKED_REFIT_AND_HELD_OUT_SCORING_ONLY",
            "budget_status": "DRY_RUN_PROPOSAL_UNAUTHORIZED",
            "dataset_status": "UNADMITTED_CONTENT_CORRESPONDENCE_UNVERIFIED",
            "execution_status": "NO_FIT_NO_WORKER_NO_DATASET_ACCESS",
            "physical_fit_authority": 0,
        }
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)

    def build_core_task_spec(self, *, class_labels: tuple[str, ...]) -> TaskSpec:
        """Map admitted class metadata to the existing Core TaskSpec, without data or fits."""
        record = self.primitive()
        if type(class_labels) is not tuple or any(type(x) is not str for x in class_labels):
            raise BenchmarkContractError("Core class labels require an ordered string tuple")
        metric = MetricSpec(
            record["core_metric_id"], MetricDirection[record["core_metric_direction"]],
            f"B0_PROPOSED_{record['task_id']}", record["core_metric_id"],
        )
        try:
            return TaskSpec(record["core_task_id"], TaskType[record["core_task_type"]],
                            record["core_target_column"], metric, class_labels)
        except ValueError as exc:
            raise BenchmarkContractError("Core task specification metadata invalid") from exc

    def future_input_reference(self, payload: Mapping[str, object],
                               *, task_spec: TaskSpec) -> dict[str, object]:
        """Validate required future custody/authority references; never authorize them."""
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("future Core input reference must be a mapping")
        record = dict(payload)
        fields = {"schema", "adapter_digest", "task_spec_digest", "dataset_admission_digest",
                  "dataset_content_digest", "official_split_digest", "nested_split_digest",
                  "role_assignment_digest", "workload_authorization_digest",
                  "resource_policy_digest", "budget_approval_digest", "class_order_digest",
                  "outer_train_rows_digest", "outer_evaluation_rows_digest",
                  "preprocessing_mode", "execution_status"}
        if set(record) != fields or record.get("schema") != FUTURE_INPUT_SCHEMA:
            raise BenchmarkContractError("future Core input reference requires exact fields")
        current = self.primitive()
        if not isinstance(task_spec, TaskSpec) or task_spec != self.build_core_task_spec(
                class_labels=task_spec.class_labels):
            raise BenchmarkContractError("Core TaskSpec differs from B0 adapter policy")
        if (record["adapter_digest"] != self.digest
                or record["task_spec_digest"] != task_spec.digest
                or record["class_order_digest"] != canonical_digest(list(task_spec.class_labels))
                or record["official_split_digest"] != current["official_split_digest"]
                or record["outer_train_rows_digest"] != current["outer_train_rows_digest"]
                or record["outer_evaluation_rows_digest"] != current["outer_evaluation_rows_digest"]
                or record["preprocessing_mode"] != "RAW"
                or record["execution_status"] != "REFERENCE_ONLY_NOT_AUTHORIZED"):
            raise BenchmarkContractError("future Core input identity or mode mismatch")
        for name in fields - {"schema", "adapter_digest", "official_split_digest",
                              "preprocessing_mode", "execution_status"}:
            _digest_field(record[name], name)
        # These strings only describe the future boundary; they do not authenticate
        # an issuer, instantiate Core types, or satisfy physical-fit authority.
        return json.loads(canonical_bytes(record))

    def execute(self, *_args: object, **_kwargs: object) -> None:
        raise BenchmarkExecutionRefused("Core B0 adapter has no physical-fit authority")

    def future_output_reference(self, payload: Mapping[str, object], *,
                                input_reference: Mapping[str, object],
                                task_spec: TaskSpec) -> dict[str, object]:
        """Validate the later output *shape* without accepting a result claim."""
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("future Core output reference must be a mapping")
        record = dict(payload)
        fields = {"schema", "adapter_digest", "core_result_digest", "locked_refit_digest",
                  "prediction_bundle_digest", "independent_metric_digest",
                  "resource_accounting_digest", "workload_authorization_digest",
                  "outer_evaluation_rows_digest", "metric_id", "class_order_digest",
                  "evidence_status", "score"}
        if set(record) != fields or record.get("schema") != FUTURE_OUTPUT_SCHEMA:
            raise BenchmarkContractError("future Core output reference requires exact fields")
        current = self.primitive()
        verified_input = self.future_input_reference(input_reference, task_spec=task_spec)
        if (record["adapter_digest"] != self.digest
                or record["outer_evaluation_rows_digest"] != current["outer_evaluation_rows_digest"]
                or record["metric_id"] != current["core_metric_id"]
                or record["workload_authorization_digest"] != verified_input["workload_authorization_digest"]
                or record["class_order_digest"] != verified_input["class_order_digest"]
                or record["evidence_status"] != "REFERENCE_ONLY_NOT_VERIFIED"
                or record["score"] is not None):
            raise BenchmarkContractError("future Core output identity or status mismatch")
        for name in fields - {"schema", "adapter_digest", "outer_evaluation_rows_digest",
                              "metric_id", "evidence_status", "score"}:
            _digest_field(record[name], name)
        return json.loads(canonical_bytes(record))

    def synthetic_trace(self, slot: DryRunComparisonSlot, receipt_payload: Mapping[str, object],
                        *, synthetic_dataset_reference: str) -> dict[str, object]:
        """Join an inert Core receipt to this adapter; never claim predictions."""
        current = self.primitive()
        if slot.digest != current["slot_digest"] or slot.comparator != "VIXANA_CORE":
            raise BenchmarkContractError("synthetic receipt slot mismatch")
        receipt = ValidatedBenchmarkResultReceipt(receipt_payload, slot)
        record = receipt.primitive()
        if (record["schema"] != RECEIPT_SCHEMA_V2 or record["provenance"] != SYNTHETIC
                or record["outcome"] != "INCOMPLETE_EVIDENCE" or record["score"] is not None
                or record["development_evidence"]["split_manifest"] != current["official_split_digest"]
                or record["development_evidence"]["dataset_admission"] != synthetic_dataset_reference
                or any(record["evidence"][name] is not None for name in EVIDENCE_KEYS)):
            raise BenchmarkContractError("Core synthetic receipt cannot claim execution evidence")
        _digest_field(synthetic_dataset_reference, "synthetic dataset reference")
        return {
            "schema": SYNTHETIC_TRACE_SCHEMA,
            "adapter_digest": self.digest, "slot_digest": slot.digest,
            "receipt_digest": receipt.digest,
            "status": "SYNTHETIC_DEVELOPMENT_REFERENCE_ONLY",
            "physical_fit_authority": 0,
        }
