"""Canonical, non-executing B0 comparator source and build candidates.

Published package digests identify upstream metadata, not downloaded bytes or
a resolved environment. No selected build, dependency closure, runtime
objective receipt, or science approval exists.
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

MANIFEST_SCHEMA = "vixana.stage3.b0-comparator-candidate-manifest/2"
CONFIG_SCHEMA = "vixana.stage3.b0-comparator-slot-config/2"
MANIFEST_SHA256 = "42f5cb7d180f1a9698427d369d9f88160cbdfc0595fa54361cf37f2baba74e23"
_TASK_METRICS = ((168757, "roc_auc"), (7593, "log_loss"),
                 (362423, "mean_absolute_error"))
_PROPOSALS = {
    "VIXANA_CORE": ("V6_MAINLINE_CORE_V1", ("numpy", "scikit-learn", "catboost"),
                    "CORE_SOURCE_MAE_SUPPORTED_B0_ADAPTER_UNVERIFIED"),
    "VIXANA_SEMANTIC": (None, (),
                        "SHADOW_ONLY_B0_ADAPTER_UNIMPLEMENTED"),
    "AUTOGLUON": ("1.6.3", ("autogluon.tabular",), "ADAPTER_MAPPING_VERIFIED"),
    "H2O_AUTOML": (H2O_API_CANDIDATE_VERSION, ("h2o", "Java runtime"),
                    "SORT_AND_STOP_CONFIGURATION_INTENT_ONLY"),
    "FLAML": ("2.7.0", ("flaml",), "ADAPTER_MAPPING_VERIFIED"),
    "GAMA": ("23.0.0.post1", ("gama",), "ADAPTER_MAPPING_VERIFIED"),
    "TUNED_RF": ("scikit-learn==1.8.0", ("scikit-learn",), "ADAPTER_MAPPING_VERIFIED"),
}

# Observed from public PyPI version JSON on 2026-10-24. These are metadata
# claims only; no distribution was downloaded, installed, or byte-verified.
_ARTIFACTS = {
    "numpy": ("2.3.5", "numpy-2.3.5-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
              "8cba086a43d54ca804ce711b2a940b16e452807acebe7852ff327f1ecd49b0d4", ">=3.11"),
    "scikit-learn": ("1.8.0", "scikit_learn-1.8.0-cp311-cp311-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
                     "ada8121bcb4dac28d930febc791a69f7cb1673c8495e5eee274190b73a4559c1", ">=3.11"),
    "catboost": ("1.2.10", "catboost-1.2.10-cp311-cp311-manylinux2014_x86_64.whl",
                 "5819a880af6b314f4980e6c26ad0f7552eafcf247d521bc884fe726347fdd87d", None),
    "autogluon.tabular": ("1.6.3", "autogluon_tabular-1.6.3-py3-none-any.whl",
                           "6511e7e3edf9a93bf7b214f2f6782c1e00f3755c2150f4863f031fd0b3f44895", "<3.14,>=3.10"),
    "flaml": ("2.7.0", "flaml-2.7.0-py3-none-any.whl",
              "993aacfc52632fbd32a9f91861ae8245fb920814a5ca3bec57e9b14a6ebe4afc", ">=3.10"),
    "gama": ("23.0.0.post1", "gama-23.0.0.post1-py3-none-any.whl",
             "5762808d13bf6c047982966b2453400394380bfa7ab94c7d58f41eb03ba03d8f", ">=3.9"),
    "h2o": ("3.46.0.12", "h2o-3.46.0.12.tar.gz",
            "64279024cadea9c19ed49580c7733aa21bb9aff302805a1ae2f6cdf2e3cea0d3", ">=3.7"),
}
_ARTIFACT_PACKAGES = {
    "VIXANA_CORE": ("numpy", "scikit-learn", "catboost"),
    "VIXANA_SEMANTIC": (),
    "AUTOGLUON": ("autogluon.tabular",),
    "H2O_AUTOML": ("h2o",),
    "FLAML": ("flaml",),
    "GAMA": ("gama",),
    "TUNED_RF": ("scikit-learn",),
}
_SOURCE_COMMIT = "88614807c1b4deda62b6d312170715924f0bbc6f"
_SOURCE_TREE = "d8579ee47f4c133c47c50833c674d1777adceabc"


def _published_artifact(name: str) -> dict[str, object]:
    version, filename, digest, requires_python = _ARTIFACTS[name]
    return {
        "package": name, "version": version, "filename": filename,
        "published_sha256": digest, "requires_python_metadata": requires_python,
        "metadata_url": f"https://pypi.org/pypi/{name}/{version}/json",
        "distribution_bytes_verified": False,
    }


def _candidate_configuration(comparator: str) -> dict[str, object]:
    common = {
        "framework_params": {"n_estimators": 2000} if comparator == "TUNED_RF" else {},
        "task_specific_h2o_override": comparator == "H2O_AUTOML",
        "per_fold_budget": None, "seed_derivation": None,
        "hardware_parity": None,
    }
    if comparator == "VIXANA_CORE":
        common.update({
            "classification_portfolio": list(("logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost")),
            "regression_portfolio": list(("ridge_regression", "hist_gradient_boosting", "extra_trees", "catboost")),
            "finalist_selection": "SINGLE_INNER_SEARCH_VALIDATION_METRIC_RANKING",
            "feature_generation": "INNER_FIT_TARGETS_CATBOOST_ANCHOR_SEARCH",
            "preprocessing": "RAW_DEFAULT_OPTIONAL_COMPLETE_OOF_SURVIVOR_SEARCH",
            "outer_evaluation": "LOCKED_OUTER_TRAIN_REFIT_THEN_OUTER_EVAL_SCORE",
            "parallelism": "GATE6_RESOURCE_EXECUTION_POLICY_UNSELECTED_FOR_B0",
        })
    elif comparator == "VIXANA_SEMANTIC":
        common.update({
            "implementation": "PROPOSAL_VALIDATOR_AND_SHADOW_EVALUATION_ONLY",
            "production_selection_integration": None,
            "historical_reference": "PHASE3C_R4_DIVERSITY_STATIC_V1_NOT_ACTIVE_COMPARATOR",
        })
    else:
        common["parallelism"] = (
            "AMLB_CONFIG_CORES_WITH_FRAMEWORK_DEFAULTS" if comparator == "AUTOGLUON"
            else "AMLB_CONFIG_CORES" if comparator != "H2O_AUTOML"
            else "AMLB_CONFIG_CORES_AS_H2O_NTHREADS")
        common["internal_selection"] = {
            "AUTOGLUON": "TABULAR_PREDICTOR_EVAL_METRIC_BEST_MODEL",
            "H2O_AUTOML": "LEADERBOARD_SORT_METRIC_WITH_TASK_STOPPING_OVERRIDE",
            "FLAML": "AUTOML_FIT_METRIC_SEARCH",
            "GAMA": "GAMA_SCORING_SEARCH",
            "TUNED_RF": "UP_TO_TEN_MAX_FEATURES_FIVE_FOLD_SCORER_TUNING",
        }[comparator]
    return common


def proposed_candidate_manifest() -> dict[str, object]:
    """Build the seven-review-candidate source snapshot without a run budget."""
    if set(_PROPOSALS) != set(ALLOWED_COMPARATORS):
        raise BenchmarkContractError("comparator candidate set differs from B0 matrix")
    entries = []
    for comparator in ALLOWED_COMPARATORS:
        version, dependencies, source_state = _PROPOSALS[comparator]
        related_paths = (
            ("backend/automl/v6/v6_mainline_selection.py",
             "backend/automl/v6/preprocessing_search.py") if comparator == "VIXANA_CORE"
            else ("backend/automl/v6/modeling_agent_boundary.py",
                  "backend/automl/v6/modeling_agent_shadow.py",
                  "scripts/modeling_dataset_phase3c_r4_portfolio.py")
            if comparator == "VIXANA_SEMANTIC" else ()
        )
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
            "related_source_sha256": {
                name: hashlib.sha256((Path(__file__).resolve().parents[2] / name).read_bytes()).hexdigest()
                for name in related_paths
            },
            "vixana_source_snapshot": (
                {"commit": _SOURCE_COMMIT, "tree": _SOURCE_TREE}
                if comparator in ("VIXANA_CORE", "VIXANA_SEMANTIC") else None
            ),
            "published_top_level_artifacts": [
                _published_artifact(name) for name in _ARTIFACT_PACKAGES[comparator]
            ],
            "candidate_runtime": {
                "python": "CPython 3.11", "os": "Linux", "architecture": "x86_64",
                "platform_compatibility_verified": False,
                "java_runtime_version": None,
            },
            "candidate_configuration": _candidate_configuration(comparator),
            "dependency_resolution_evidence": None,
            "dependency_lock_sha256": None,
            "candidate_build_status": "CANDIDATE_UNRESOLVED",
            "required_runtime_dependencies_unpinned": list(dependencies),
            "dependency_closure_verified": False,
            "source_verification_status": source_state,
            "runtime_verification_status": "NOT_VERIFIED",
            "task_objectives": tasks,
            "outstanding_blockers": [
                "FULL_TRANSITIVE_RESOLUTION_ARTIFACT_BYTES_AND_PLATFORM_PROOF",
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
        "candidate_build_status": entry["candidate_build_status"],
        "candidate_build_digest": canonical_digest({
            "runtime": entry["candidate_runtime"],
            "artifacts": entry["published_top_level_artifacts"],
            "configuration": entry["candidate_configuration"],
            "dependency_resolution_evidence": entry["dependency_resolution_evidence"],
            "dependency_lock_sha256": entry["dependency_lock_sha256"],
            "dependency_closure_verified": entry["dependency_closure_verified"],
            "exact_build_artifact": entry["exact_build_artifact"],
        }),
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
