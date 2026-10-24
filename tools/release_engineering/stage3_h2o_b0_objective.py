"""Inert H2O B0 framework-parameter override for AMLB v2.1.7.

The pinned AMLB adapter supplies ``sort_metric`` and forwards non-underscore
``framework_params`` into H2OAutoML. This contract supplies the missing
``stopping_metric``. It never imports or starts H2O.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Mapping

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

H2O_OBJECTIVE_SCHEMA = "vixana.stage3.b0-h2o-objective-override/1"
H2O_API_CANDIDATE_VERSION = "3.46.0.12"
H2O_API_DOCUMENTATION = "https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html"
_POLICY = {
    168757: ("roc_auc", "auc", "AUC", "AUC"),
    7593: ("log_loss", "logloss", "logloss", "logloss"),
    362423: ("mean_absolute_error", "mae", "mae", "MAE"),
}


def proposed_h2o_override(task_id: int, primary_metric: str) -> dict[str, object]:
    """Request both leaderboard sorting and early stopping for an exact B0 task."""
    if type(task_id) is not int or not isinstance(primary_metric, str):
        raise BenchmarkContractError("H2O B0 task or objective is unsupported")
    policy = _POLICY.get(task_id)
    if policy is None or primary_metric != policy[0]:
        raise BenchmarkContractError("H2O B0 task or objective is unsupported")
    _, amlb_metric, sort_metric, stopping_metric = policy
    return {
        "schema": H2O_OBJECTIVE_SCHEMA,
        "task_id": task_id,
        "primary_metric": primary_metric,
        "amlb_metric": amlb_metric,
        "sort_metric": sort_metric,
        "framework_params": {"stopping_metric": stopping_metric},
        "h2o_api_candidate_version": H2O_API_CANDIDATE_VERSION,
        "h2o_build_verified": False,
        "runtime_objective_verified": False,
        "internal_algorithm_parity_verified": False,
    }


@dataclass(frozen=True, init=False)
class H2OB0ObjectiveOverride:
    _canonical: bytes
    digest: str

    def __init__(self, payload: Mapping[str, object]):
        if not isinstance(payload, Mapping):
            raise BenchmarkContractError("H2O objective override must be a mapping")
        try:
            raw = canonical_bytes(payload)
            record = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise BenchmarkContractError("H2O objective override is not canonical") from exc
        if type(record) is not dict:
            raise BenchmarkContractError("H2O objective override must be an object")
        expected = proposed_h2o_override(record.get("task_id"), record.get("primary_metric"))
        if raw != canonical_bytes(expected):
            raise BenchmarkContractError("H2O objective override differs from B0 policy")
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def h2o_constructor_objectives(override: H2OB0ObjectiveOverride,
                               amlb_metric: str) -> dict[str, str]:
    """Mirror the pinned AMLB argument path for offline forwarding tests."""
    if not isinstance(override, H2OB0ObjectiveOverride):
        raise BenchmarkContractError("validated H2O override required")
    record = override.primitive()
    H2OB0ObjectiveOverride(record)
    if amlb_metric != record["amlb_metric"]:
        raise BenchmarkContractError("AMLB metric differs from H2O objective override")
    params = record["framework_params"]
    if set(params) != {"stopping_metric"}:
        raise BenchmarkContractError("unexpected H2O framework parameter")
    return {"sort_metric": record["sort_metric"], "stopping_metric": params["stopping_metric"]}
