"""Build the blocked, metadata-only credit-g admission review packet.

This builder records source and rights evidence without acquiring the dataset
distribution.  It intentionally emits a ``NOT_ADMITTED`` contract snapshot;
the owner or a designated rights authority must resolve the OpenML/UCI terms
and record the admission decision before any content or labels are accessed.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_runtime_qualification import (
    build_credit_g_smoke_plan, verify_credit_g_smoke_plan,
)
from tools.release_engineering.stage3_b0_credit_g_admission_verify import (
    build_bounded_retrieval_plan,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    DATASET_SCHEMA, NOT_ADMITTED, DatasetAdmissionEvidence,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, proposed_b0_registry,
)
from tools.release_engineering.stage3_official_split_evidence import pinned_official_splits

ROOT = Path(__file__).resolve().parents[2]
OUTPUT_JSON = ROOT / "docs/benchmark/stage3_b0_credit_g_admission_review.json"
OUTPUT_MD = ROOT / "docs/benchmark/stage3_b0_credit_g_admission_packet.md"
SCHEMA = "vixana.stage3.b0-credit-g-admission-review/1"
RETRIEVAL_DATE = "2026-10-26"

# These hashes cover metadata/legal pages retrieved for this review. They do
# not cover the ARFF, Parquet, split rows, or any other dataset contents.
SOURCE_EVIDENCE = (
    {
        "id": "openml_dataset_31_metadata",
        "url": "https://www.openml.org/api/v1/json/data/31",
        "retrieved_on": RETRIEVAL_DATE,
        "sha256": "0a42592519aeb3f473eac041a5b65c9054d46cf94665c489386dbe3371348f6a",
        "scope": "metadata_only",
    },
    {
        "id": "openml_terms",
        "url": "https://www.openml.org/terms",
        "retrieved_on": RETRIEVAL_DATE,
        "sha256": "817a0c03f545f6cbbe5064ba506a848cefb5fc94cfd4f336d0b3162c94590b0b",
        "scope": "platform_terms_and_attribution_guidance",
    },
    {
        "id": "uci_statlog_german_credit_metadata",
        "url": "https://archive.ics.uci.edu/dataset/144/statlog%2Bgerman%2Bcredit%2Bdata",
        "retrieved_on": RETRIEVAL_DATE,
        "sha256": "0d5823cc10f16e2146b6f45b55148ea02176aa71be20e172964985602bed8011",
        "scope": "metadata_and_license_page_only",
    },
)


def _task():
    return next(task for task in proposed_b0_registry() if task.task_id == 168757)


def _not_admitted_contract(task, plan: dict[str, object]) -> DatasetAdmissionEvidence:
    payload = {
        "schema": DATASET_SCHEMA,
        "task": task.primitive(),
        "status": NOT_ADMITTED,
        "source_provenance": "OPENML_METADATA_ONLY",
        "source_provenance_ref": None,
        "content_sha256": None,
        "rights_license_ref": None,
        "admission_decision_ref": None,
        "admission_authority_ref": None,
        "schema_digest": None,
        "row_ids": [],
        "row_ids_digest": None,
        "column_ids": [],
    }
    evidence = DatasetAdmissionEvidence(payload, task)
    if evidence.status != NOT_ADMITTED or plan["task"]["task_id"] != task.task_id:
        raise BenchmarkContractError("credit-g admission contract is not bound to the selected task")
    return evidence


def build_credit_g_admission_review() -> dict[str, object]:
    plan = verify_credit_g_smoke_plan(build_credit_g_smoke_plan())
    verification_plan = build_bounded_retrieval_plan()
    task = _task()
    official = pinned_official_splits()[168757]
    dataset = _not_admitted_contract(task, plan)
    packet: dict[str, object] = {
        "schema": SCHEMA,
        "status": "FORMAL_ADMISSION_REVIEW_REQUIRED",
        "decision": None,
        "decision_authority": "OWNER_OR_DESIGNATED_RIGHTS_AUTHORITY_REQUIRED",
        "decision_date": None,
        "physical_fit_authority": 0,
        "scientific_execution": "NOT_PERFORMED",
        "dataset_identity": {
            "source": "OpenML",
            "dataset_id": 31,
            "dataset_name": "credit-g",
            "dataset_version": 1,
            "task_id": 168757,
            "target": "class",
            "source_class_order": ["good", "bad"],
            "source_metadata_claims": {"rows": 1000, "columns": 21, "format": "ARFF"},
        },
        "source_evidence": list(SOURCE_EVIDENCE),
        "rights_review": {
            "verified_facts": [
                "The UCI metadata page identifies Statlog (German Credit Data), credits Hans Hofmann, and gives DOI 10.24432/C5NC77.",
                "The UCI metadata page states that the dataset is licensed under Creative Commons Attribution 4.0 International and permits sharing/adaptation with appropriate credit.",
                "The OpenML dataset-31 metadata record identifies source UCI, reports licence Public, and links its citation and original-data URLs.",
                "OpenML terms describe CC-BY treatment for OpenML empirical data and metadata and say individual datasets may have their own citation requests.",
            ],
            "required_attribution": [
                "Hans Hofmann, Statlog (German Credit Data), UCI Machine Learning Repository, DOI 10.24432/C5NC77.",
                "OpenML dataset 31 and OpenML platform citation where the OpenML distribution or metadata is used.",
            ],
            "permitted_use_assessment": "UCI page supports sharing and adaptation under CC BY 4.0, subject to attribution; exact OpenML distribution rights still require an authority decision because its record says Public.",
            "redistribution_assessment": "Not approved by this packet. Resolve whether the exact OpenML distribution may be redistributed or only accessed for the bounded run.",
            "unresolved_questions": [
                "Does the owner accept the UCI CC BY 4.0 terms as the governing rights basis for the OpenML dataset-31 distribution?",
                "Is the proposed local snapshot and protected-worker use compatible with any upstream terms or citation requirements not represented in OpenML metadata?",
                "Who is the named admission authority, and what durable decision reference will be recorded?",
            ],
        },
        "experiment_binding": {
            "plan_digest": plan["digest"],
            "comparator": "VIXANA_CORE",
            "planned_fit_coordinates": 17,
            "repeat": 0,
            "fold": 0,
            "official_split_digest": official.digest,
            "official_split_id": "openml-task-168757-official-cv",
            "dataset_to_fold_digest": plan["official_fold"]["dataset_to_fold_digest"],
            "root_seed": plan["seed_policy"]["root_seed"],
            "derived_slot_seed": plan["seed_policy"]["derived_slot_seed"],
            "metric": "roc_auc",
            "direction": "MAXIMIZE",
            "positive_class": "bad",
            "evaluation_contract": "source order good,bad; positive probability column 1; outer truth held by independent custody",
        },
        "admission_contract": {
            "status": dataset.status,
            "digest": dataset.digest,
            "content_accessed": False,
            "content_sha256": None,
            "schema_digest": None,
            "row_ids_digest": None,
            "required_before_admission": [
                "verified content snapshot hash",
                "verified schema and row identity hash",
                "rights/license decision reference",
                "named admission authority reference",
            ],
        },
        "authorization_boundary": {
            "registered_resource_policy_digest": None,
            "gate6_authorization_digest": None,
            "protected_host_qualification": "PENDING",
            "fit_authority_granted": False,
        },
        "bounded_verification": {
            "status": verification_plan["status"],
            "plan_digest": verification_plan["digest"],
            "retrieval_authorization_required": verification_plan["retrieval_authorization_required"],
            "procedure_schema": verification_plan["schema"],
            "retrieval_command_template": verification_plan["procedure"]["retrieval_command_template"],
        },
        "evidence_classification": {
            "facts": "metadata and license page observations recorded above",
            "assumptions": "none used to grant admission",
            "unresolved": "rights interpretation, authority decision, content admission, resource registration, and protected execution",
        },
    }
    packet["digest"] = canonical_digest(packet)
    return packet


def render_markdown(packet: dict[str, object]) -> str:
    identity = packet["dataset_identity"]
    binding = packet["experiment_binding"]
    rights = packet["rights_review"]
    lines = [
        "# Credit-g formal admission review packet",
        "",
        f"**Status:** `{packet['status']}`",
        f"**Packet digest:** `{packet['digest']}`",
        "**Physical fit authority:** `0`",
        "",
        "This packet is metadata-only. It records a review-ready rights decision and a NOT_ADMITTED contract snapshot; it does not grant dataset access, protected execution, or a fit.",
        "",
        "## Dataset identity",
        "",
        f"OpenML dataset **{identity['dataset_id']}**, `{identity['dataset_name']}` version {identity['dataset_version']}; task **{identity['task_id']}**; target `{identity['target']}`; source order `good,bad`.",
        "",
        "## Rights findings",
        "",
    ]
    lines.extend(f"- {fact}" for fact in rights["verified_facts"])
    lines.extend(["", "Required attribution:", ""])
    lines.extend(f"- {item}" for item in rights["required_attribution"])
    lines.extend(["", f"Permitted-use assessment: {rights['permitted_use_assessment']}",
                   f"Redistribution assessment: {rights['redistribution_assessment']}", "",
                   "Unresolved decisions:", ""])
    lines.extend(f"- {item}" for item in rights["unresolved_questions"])
    lines.extend(["", "## Exact experiment binding", "",
                   f"Plan `{binding['plan_digest']}`; Core comparator; 17 planned coordinates; repeat {binding['repeat']}, fold {binding['fold']}; official split `{binding['official_split_digest']}`; root seed {binding['root_seed']}; derived slot seed {binding['derived_slot_seed']}; ROC-AUC maximize; positive class `bad`.",
                   "", "## Admission decision", "",
                   "The admission decision is intentionally absent. The owner or designated rights authority must resolve the OpenML `Public` label versus the UCI CC BY 4.0 record, name the authority, and record a durable decision reference. Until then the existing admission contract remains `NOT_ADMITTED`.",
                   "", "## Source evidence", ""])
    for source in packet["source_evidence"]:
        lines.append(f"- `{source['id']}`: {source['url']} (retrieved {source['retrieved_on']}; SHA-256 `{source['sha256']}`; {source['scope']})")
    verification = packet["bounded_verification"]
    lines.extend(["", "## Bounded admission verification", "",
                  f"Procedure `{verification['procedure_schema']}`; plan digest `{verification['plan_digest']}`; status `{verification['status']}`; explicit owner retrieval authorization is required.",
                  f"Command template (do not run before authorization): `{verification['retrieval_command_template']}`.",
                  "The procedure checks the exact OpenML dataset/task identity, pinned feature schema, positional row identity, and official fold correspondence. It emits hashes, counts, and statuses only and leaves the admission contract NOT_ADMITTED.",
                  "", "No ARFF, Parquet, split, row, or label content was acquired for this packet.", ""])
    return "\n".join(lines)


def write_packet() -> dict[str, object]:
    packet = build_credit_g_admission_review()
    OUTPUT_JSON.write_text(json.dumps(packet, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(packet), encoding="utf-8")
    return packet


if __name__ == "__main__":
    result = write_packet()
    print(json.dumps({"path": str(OUTPUT_JSON), "digest": result["digest"], "status": result["status"]}, sort_keys=True))
