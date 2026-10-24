"""Read-only B0 protocol draft and provenance checks; never execution authority.

OpenML task/data metadata and the three authorized split ARFF files were verified
without retrieving dataset rows. Split membership is pinned; dataset-content
correspondence remains unverified. AMLB v2.1.7 is a documented reference, not an
approved runner/version choice. This module cannot independently admit data.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Mapping

from backend.automl.v6.canonical import CanonicalizationError, canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    ALLOWED_COMPARATORS, BenchmarkContractError, DryRunBenchmarkPlan,
    DryRunComparisonSlot, proposed_b0_registry,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    ADMISSION_CLAIM, NOT_ADMITTED, SPLIT_CLAIM, SYNTHETIC_DATASET,
    SYNTHETIC_SPLIT, DatasetAdmissionEvidence, EvaluationSplitEvidence,
    validate_bound_benchmark_receipt,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EXECUTION_CLAIM, SYNTHETIC, ValidatedBenchmarkResultReceipt,
)
from tools.release_engineering.stage3_official_split_evidence import (
    OfficialOpenMLSplitEvidence, pinned_official_splits,
)

PROTOCOL_SCHEMA = "vixana.stage3.b0-evaluation-protocol-draft/2"
BLOCKED = "PROTOCOL_BLOCKED_BY_EXACT_UNRESOLVED_DECISIONS"
READY_FOR_REVIEW = "PROTOCOL_READY_FOR_INDEPENDENT_REVIEW"
INDEPENDENTLY_VERIFIED_ADMISSION = "INDEPENDENTLY_VERIFIED_ADMISSION"  # unreachable here
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")

# Primary OpenML metadata endpoint responses, not dataset or split files.
# See docs/benchmark/stage3_b0_protocol_decisions.md for direct source URLs.
_OPENML_OBSERVATIONS = (
    (168757, 31, 1, "class", "Public", "Supervised Classification", True,
     "predictive_accuracy", "85d7f40ac2abb0693d6ce7e9c17f142e0f8cacc1a20a76694b3d3623b24b360e",
     "0a42592519aeb3f473eac041a5b65c9054d46cf94665c489386dbe3371348f6a"),
    (7593, 1596, 4, "class", "Public", "Supervised Classification", True,
     (), "70f36bdf86a13b97b7c488d654a3e09ec881e1c6751649e86b49cb15fc6a4775",
     "ad626c4d13a55b46cc8da522dc917a62542a30ed3572217e1e779c95219abd04"),
    (362423, 43939, 1, "median_house_value", "public", "Supervised Regression", None,
     "mean_absolute_error", "cdd1a20e903a367a351fb30ad604d050dfeab291c202b87e5f87b0857dc252f1",
     "052a47b7b2af4590868110ca747ceb7e2abed197dd43e65f433a659fbf56b373"),
)
_METRIC_DIRECTIONS = {
    "roc_auc": "MAXIMIZE", "log_loss": "MINIMIZE",
    "mean_absolute_error": "MINIMIZE",
}
_AMLB_DEFAULT_METRIC = {
    "binary_classification": "roc_auc",
    "multiclass_classification": "log_loss",
    "regression": "root_mean_squared_error",
}
_AMLB_CONFIG_SHA256 = "7a7c6fe7ac4b5697f7919aaac830a5e4e1c65f98919f1690fd7c7e6815fb3d48"
_AMLB_TAG_COMMIT = "73823c55d8674761aab25520a75cbeea065ca124"


def _sha(value: object) -> bool:
    return type(value) is str and _HEX64.fullmatch(value) is not None


def _strict_json(value: object) -> bool:
    if value is None or type(value) in (str, bool, int):
        return True
    if type(value) is list:
        return all(_strict_json(item) for item in value)
    if isinstance(value, Mapping):
        return all(type(key) is str and _strict_json(item)
                   for key, item in value.items())
    return False


def _observations() -> list[dict[str, object]]:
    result = []
    pins = pinned_official_splits()
    for (task_id, dataset_id, version, target, license_label, task_type, stratified,
         openml_metric, task_sha, dataset_sha) in _OPENML_OBSERVATIONS:
        pin = pins[task_id]
        split = pin.primitive()
        result.append({
            "task_id": task_id, "dataset_id": dataset_id,
            "dataset_version": version, "target": target,
            "task_type": task_type, "dataset_license_metadata": license_label,
            "procedure_id": 1,
            "procedure_type": "crossvalidation", "repeats": 1, "fold_count": 10,
            "stratified_sampling": stratified,
            "openml_evaluation_measure": (
                list(openml_metric) if type(openml_metric) is tuple else openml_metric
            ),
            "task_metadata_url": f"https://www.openml.org/api/v1/json/task/{task_id}",
            "task_metadata_sha256": task_sha,
            "dataset_metadata_url": f"https://www.openml.org/api/v1/json/data/{dataset_id}",
            "dataset_metadata_sha256": dataset_sha,
            "split_source_url": (
                f"https://openml.org{'/' if task_id == 362423 else ''}/api_splits/get/"
                f"{task_id}/Task_{task_id}_splits.arff"
            ),
            "official_fold_ids": [item["fold_id"] for item in split["memberships"]],
            "split_artifact_sha256": split["artifact_sha256"],
            "official_split_evidence_digest": pin.digest,
        })
    return result


def proposed_b0_protocol_payload(plan: DryRunBenchmarkPlan | None = None) -> dict[str, object]:
    """Build an explicitly blocked draft from exact B0 and metadata observations."""
    if plan is not None and not isinstance(plan, DryRunBenchmarkPlan):
        raise BenchmarkContractError("B0 dry-run plan required")
    tasks = proposed_b0_registry()
    return {
        "schema": PROTOCOL_SCHEMA,
        "tasks": [task.primitive() for task in tasks],
        "comparators": list(ALLOWED_COMPARATORS),
        "metric_policy": [{
            "task_id": task.task_id, "metric": task.metric,
            "direction": _METRIC_DIRECTIONS[task.metric],
            "amlb_default_metric": _AMLB_DEFAULT_METRIC[task.family],
        } for task in tasks],
        "openml_observations": _observations(),
        "amlb_reference": {
            "tag": "v2.1.7", "tag_commit": _AMLB_TAG_COMMIT,
            "config_url": "https://raw.githubusercontent.com/openml/automlbenchmark/v2.1.7/resources/config.yaml",
            "config_sha256": _AMLB_CONFIG_SHA256,
            "selection_status": "REFERENCE_ONLY_NOT_APPROVED",
        },
        "plan_digest": plan.digest if plan else None,
        "budget": dict(plan.budget.__dict__) if plan else None,
        "seed_policy_decision_ref": None,
        "budget_approval_ref": None,
        "metric_policy_decision_ref": None,
        "comparator_versions": {name: None for name in ALLOWED_COMPARATORS},
        "portfolio_config_digests": {name: None for name in ALLOWED_COMPARATORS},
        "failure_rule": "REPORT_EVERY_SLOT_WITH_EXPLICIT_FAILURE_NO_ZERO_SCORE",
        "statistical_comparison_rule_ref": None,
        "admission_authority_refs": {str(task.task_id): None for task in tasks},
        "leakage_rule": "PREPROCESSING_FIT_TRAIN_ONLY_SELECTION_EXCLUDES_OUTER_EVALUATION",
        "evidence_rule": "INDEPENDENT_DATASET_SPLIT_EXECUTION_PREDICTION_METRIC_RESOURCE_REVIEW_REQUIRED",
        "governance_decision_ref": None,
    }


@dataclass(frozen=True, init=False)
class BenchmarkProtocolDraft:
    _canonical: bytes
    digest: str
    unresolved_decisions: tuple[str, ...]
    readiness_status: str

    def __init__(self, payload: Mapping[str, object], plan: DryRunBenchmarkPlan | None = None):
        if not isinstance(payload, Mapping) or not _strict_json(payload):
            raise BenchmarkContractError("protocol draft requires exact JSON field types")
        try:
            raw = canonical_bytes(payload)
            record = json.loads(raw)
        except (CanonicalizationError, TypeError, ValueError) as exc:
            raise BenchmarkContractError("protocol draft is not canonical JSON") from exc
        expected = proposed_b0_protocol_payload(plan)
        if type(record) is not dict or set(record) != set(expected):
            raise BenchmarkContractError("protocol draft requires exact fields")
        # Exact task, comparator and observed-source identity. A new observation
        # requires a deliberate schema/source update rather than silent drift.
        for key in ("schema", "tasks", "comparators", "metric_policy",
                    "amlb_reference", "failure_rule",
                    "leakage_rule", "evidence_rule", "plan_digest", "budget"):
            if canonical_bytes(record[key]) != canonical_bytes(expected[key]):
                raise BenchmarkContractError(f"protocol {key} mismatch")
        observations = record["openml_observations"]
        if type(observations) is not list or len(observations) != len(expected["openml_observations"]):
            raise BenchmarkContractError("OpenML observation count mismatch")
        for item, observed in zip(observations, expected["openml_observations"]):
            if type(item) is not dict or set(item) != set(observed):
                raise BenchmarkContractError("OpenML observation fields mismatch")
            for key in set(observed):
                if item[key] != observed[key] or type(item[key]) is not type(observed[key]):
                    raise BenchmarkContractError(f"OpenML observation {key} mismatch")
        for key in ("comparator_versions", "portfolio_config_digests",
                    "admission_authority_refs"):
            if type(record[key]) is not dict or set(record[key]) != set(expected[key]):
                raise BenchmarkContractError(f"protocol {key} identities mismatch")
            if any(value is not None and (
                (type(value) is not str or not value.strip())
                if key == "comparator_versions" else not _sha(value)
            ) for value in record[key].values()):
                raise BenchmarkContractError(f"protocol {key} has invalid reference")
        for key in ("seed_policy_decision_ref", "budget_approval_ref",
                    "metric_policy_decision_ref", "statistical_comparison_rule_ref",
                    "governance_decision_ref"):
            if record[key] is not None and not _sha(record[key]):
                raise BenchmarkContractError(f"protocol {key} requires a digest")
        unresolved = []
        for key in ("seed_policy_decision_ref", "budget_approval_ref",
                    "metric_policy_decision_ref", "statistical_comparison_rule_ref",
                    "governance_decision_ref"):
            if record[key] is None:
                unresolved.append(key)
        if record["budget"] is None:
            unresolved.append("resource_budget")
        for name in ALLOWED_COMPARATORS:
            if record["comparator_versions"][name] is None:
                unresolved.append(f"comparator_version:{name}")
            if record["portfolio_config_digests"][name] is None:
                unresolved.append(f"portfolio_config:{name}")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))
        object.__setattr__(self, "unresolved_decisions", tuple(unresolved))
        object.__setattr__(self, "readiness_status", BLOCKED if unresolved else READY_FOR_REVIEW)

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def verify_dataset_custody_references(
    protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
    dataset: DatasetAdmissionEvidence,
) -> str:
    """Classify references only; physical content integrity remains unverified."""
    if not isinstance(protocol, BenchmarkProtocolDraft) or not isinstance(slot, DryRunComparisonSlot):
        raise BenchmarkContractError("protocol and slot required")
    if not isinstance(dataset, DatasetAdmissionEvidence):
        raise BenchmarkContractError("dataset evidence required")
    p = protocol.primitive()
    d = dataset.primitive()
    if (p["plan_digest"] != slot.plan_digest or p["budget"] != slot.budget.__dict__
            or d["task"] != slot.task.primitive()
            or dataset.digest != canonical_digest(d)):
        raise BenchmarkContractError("dataset, plan or budget identity mismatch")
    DatasetAdmissionEvidence(d, slot.task)
    observation = next(item for item in p["openml_observations"]
                       if item["task_id"] == slot.task.task_id)
    if (observation["dataset_id"] != slot.task.dataset_id
            or observation["dataset_version"] != slot.task.dataset_version
            or observation["target"] != slot.task.target):
        raise BenchmarkContractError("OpenML observation identity mismatch")
    if dataset.status == NOT_ADMITTED:
        return "PLANNED_METADATA"
    if dataset.status == SYNTHETIC_DATASET:
        return "SYNTHETIC_DEVELOPMENT"
    if dataset.status != ADMISSION_CLAIM:
        raise BenchmarkContractError("unknown admission classification")
    expected_authority = p["admission_authority_refs"][str(slot.task.task_id)]
    if expected_authority is not None and d["admission_authority_ref"] != expected_authority:
        raise BenchmarkContractError("admission authority reference mismatch")
    return "REAL_ADMISSION_CLAIM_UNVERIFIED"


def verify_official_split_reference(
    protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
    dataset: DatasetAdmissionEvidence, evidence: OfficialOpenMLSplitEvidence,
) -> str:
    """Bind the pinned artifact to a B0 slot while preserving unadmitted status."""
    if verify_dataset_custody_references(protocol, slot, dataset) != "PLANNED_METADATA":
        raise BenchmarkContractError("official split reference requires unadmitted dataset")
    if not isinstance(evidence, OfficialOpenMLSplitEvidence):
        raise BenchmarkContractError("official split evidence required")
    pinned = pinned_official_splits()[slot.task.task_id]
    record = evidence.primitive()
    observation = next(item for item in protocol.primitive()["openml_observations"]
                       if item["task_id"] == slot.task.task_id)
    if (canonical_bytes(record) != canonical_bytes(pinned.primitive())
            or evidence.digest != pinned.digest
            or record["task"] != slot.task.primitive()
            or record["artifact_sha256"] != observation["split_artifact_sha256"]
            or evidence.digest != observation["official_split_evidence_digest"]
            or [item["fold_id"] for item in record["memberships"]]
            != observation["official_fold_ids"]):
        raise BenchmarkContractError("official split evidence or task binding mismatch")
    return "OFFICIAL_SPLIT_STRUCTURALLY_VERIFIED_DATASET_UNADMITTED"


def _canonical_numeric_rows(rows: list[str]) -> str:
    if any(type(row) is not str or not row.isascii() or not row.isdecimal()
           or str(int(row)) != row
           for row in rows):
        raise BenchmarkContractError("official split requires numeric row IDs")
    return canonical_digest([str(row) for row in sorted((int(row) for row in rows))])


def verify_split_provenance(
    protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
    dataset: DatasetAdmissionEvidence, split: EvaluationSplitEvidence,
) -> str:
    """Recheck slot/parent links and refuse real split claims without source pins."""
    dataset_status = verify_dataset_custody_references(protocol, slot, dataset)
    if not isinstance(split, EvaluationSplitEvidence):
        raise BenchmarkContractError("split evidence required")
    s = split.primitive()
    if (split.digest != canonical_digest(s)
            or s["task"] != slot.task.primitive()
            or s["plan_digest"] != slot.plan_digest
            or s["dataset_digest"] != dataset.digest
            or s["seed"] != slot.budget.seed
            or s["split_id"] != slot.task.split_id):
        raise BenchmarkContractError("split provenance identity mismatch")
    if split.status == SYNTHETIC_SPLIT and dataset_status == "SYNTHETIC_DEVELOPMENT":
        EvaluationSplitEvidence(s, slot, dataset,
                                expected_fold_ids=tuple(fold["fold_id"] for fold in s["folds"]))
        return "SYNTHETIC_DEVELOPMENT"
    if split.status != SPLIT_CLAIM or dataset_status != "REAL_ADMISSION_CLAIM_UNVERIFIED":
        raise BenchmarkContractError("split and dataset provenance disagree")
    observation = next(item for item in protocol.primitive()["openml_observations"]
                       if item["task_id"] == slot.task.task_id)
    ids = observation["official_fold_ids"]
    source_digest = observation["split_artifact_sha256"]
    if ids is None or source_digest is None:
        raise BenchmarkContractError("official split artifact and fold identities unresolved")
    if ([fold["fold_id"] for fold in s["folds"]] != ids
            or s["strategy_reference"] != source_digest
            or s["strategy_version"] != str(observation["procedure_id"])):
        raise BenchmarkContractError("official split provenance mismatch")
    EvaluationSplitEvidence(s, slot, dataset, expected_fold_ids=tuple(ids))
    pin = pinned_official_splits()[slot.task.task_id].primitive()
    if (observation["official_split_evidence_digest"]
            != pinned_official_splits()[slot.task.task_id].digest
            or _canonical_numeric_rows(dataset.primitive()["row_ids"])
            != pin["row_ids_digest"]):
        raise BenchmarkContractError("official split population mismatch")
    for actual, official in zip(s["folds"], pin["memberships"]):
        outer_train = actual["train_rows"] + actual["validation_rows"]
        if (_canonical_numeric_rows(outer_train) != official["train_rows_digest"]
                or _canonical_numeric_rows(actual["outer_evaluation_rows"])
                != official["test_rows_digest"]):
            raise BenchmarkContractError("official split membership mismatch")
    return "REAL_SPLIT_CLAIM_UNVERIFIED"


def verify_benchmark_evidence_chain(
    protocol: BenchmarkProtocolDraft, slot: DryRunComparisonSlot,
    dataset: DatasetAdmissionEvidence, split: EvaluationSplitEvidence,
    receipt_payload: Mapping[str, object],
) -> tuple[str, ValidatedBenchmarkResultReceipt]:
    """No-fit end-to-end structural verification; never scientific acceptance."""
    split_status = verify_split_provenance(protocol, slot, dataset, split)
    receipt = validate_bound_benchmark_receipt(receipt_payload, slot, dataset, split)
    if split_status == "SYNTHETIC_DEVELOPMENT" and receipt.primitive()["provenance"] == SYNTHETIC:
        return "SYNTHETIC_DEVELOPMENT", receipt
    if split_status == "REAL_SPLIT_CLAIM_UNVERIFIED" and receipt.primitive()["provenance"] == EXECUTION_CLAIM:
        return "UNVERIFIED_EXECUTION_CLAIM", receipt
    raise BenchmarkContractError("receipt provenance disagrees with dataset and split")
