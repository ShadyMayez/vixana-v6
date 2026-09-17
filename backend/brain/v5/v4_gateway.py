"""V-4's small, deterministic governed-tool boundary.

This module deliberately does not turn the fifteen tools into another workflow
engine.  It owns the contracts, authority/custody checks and durable evidence;
the connected runner supplies the bounded development requests.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from contextlib import ContextDecorator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from backend.brain.v5.context_packet import AgentProfile, Observation


_REPO = Path(__file__).resolve().parents[3]
_ENVELOPE_PATH = _REPO / "docs/v4/v4_task_envelope.json"
_LOCK = threading.Lock()
_ACTIVE_LEASE: str | None = None
LEASE_LEDGER: list["LeaseEvent"] = []
GATEWAY_CALL_LOG: list["GatewayCall"] = []


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class ToolSpec:
    schema_version: str
    request_schema: dict[str, Any]
    response_schema: dict[str, Any]
    backing_capability: str
    authority: str
    role_allowlist: tuple[str, ...]
    side_effects: str
    timeout_seconds: int
    resource_accounting: str
    error_codes: tuple[str, ...]
    emits_observation: bool


@dataclass(frozen=True)
class ToolResult:
    tool: str
    payload: dict[str, Any]
    observation: Observation

    def __getattr__(self, name: str) -> Any:
        try:
            return self.payload[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)


@dataclass(frozen=True)
class ToolRefusal(ToolResult):
    error_code: str = "REFUSED"
    reason: str = ""


@dataclass(frozen=True)
class GatewayCall:
    tool: str
    role: str
    via_gateway: bool
    outcome: str
    invocation_receipt_id: str | None = None
    observation_id: str = ""


@dataclass(frozen=True)
class LeaseEvent:
    event: str
    lease_id: str
    kind: str
    timestamp: float
    owner: str
    cancellation: str = ""


class ResourceLeaseUnavailable(RuntimeError):
    """The single resident-model scheduling lease could not be acquired."""


class _ResourceLease(ContextDecorator):
    def __init__(self, kind: str, timeout_seconds: float) -> None:
        if kind not in {"llm_inference", "ml_gpu"}:
            raise ValueError("V-4 only leases llm_inference or ml_gpu")
        self.kind, self.timeout_seconds = kind, timeout_seconds
        self.lease_id = f"lease-{uuid.uuid4().hex}"
        self.acquired_event: LeaseEvent | None = None

    def __enter__(self) -> "_ResourceLease":
        global _ACTIVE_LEASE
        deadline = time.monotonic() + max(0.0, self.timeout_seconds)
        while not _LOCK.acquire(blocking=False):
            if time.monotonic() >= deadline:
                # Best-effort eviction is part of the fail-closed scheduling path.
                try:
                    from backend.brain.v4.ollama_brain import evict_ollama_model
                    evict_ollama_model("qwen3:4b-q4_K_M")
                finally:
                    LEASE_LEDGER.append(LeaseEvent("timed_out", self.lease_id, self.kind, time.time(), "v4", "contention"))
                raise ResourceLeaseUnavailable("resident model/GPU lease is busy")
            time.sleep(0.005)
        _ACTIVE_LEASE = self.lease_id
        self.acquired_event = LeaseEvent("acquired", self.lease_id, self.kind, time.time(), "v4")
        LEASE_LEDGER.append(self.acquired_event)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        global _ACTIVE_LEASE
        if self.acquired_event is not None:
            LEASE_LEDGER.append(LeaseEvent("released", self.lease_id, self.kind, time.time(), "v4", "cancelled" if exc else ""))
            _ACTIVE_LEASE = None
            _LOCK.release()
        return False


def resource_lease(kind: str, timeout_seconds: float) -> _ResourceLease:
    """Serialise local inference and ML GPU work; this is scheduling evidence only."""
    return _ResourceLease(kind, timeout_seconds)


_ALL_TOOLS = (
    "profile_dataset", "validate_task_and_metric", "detect_identity_group_time_risks", "propose_split",
    "validate_feature_candidate", "fit_transform_oof", "model_capability_query", "validate_experiment_plan",
    "run_oof_experiment", "score_oof", "residual_and_slice_report", "leakage_probe", "budget_query",
    "freeze_development_candidate", "build_development_bundle",
)
_ROLE_TOOLS = {
    "workflow_supervisor": ("budget_query", "build_development_bundle"),
    "data_split_risk": ("profile_dataset", "detect_identity_group_time_risks", "propose_split", "leakage_probe"),
    "framing": ("validate_task_and_metric", "model_capability_query"),
    "feature_scientist": ("validate_feature_candidate", "fit_transform_oof"),
    "model_experiment_strategist": ("validate_experiment_plan", "run_oof_experiment", "score_oof"),
    "independent_critic": ("residual_and_slice_report", "leakage_probe"),
}


def _profile(role: str, allowed: tuple[str, ...]) -> AgentProfile:
    return AgentProfile(
        agent_id=role, role_version="v4.0.0", purpose=f"bounded V-4 {role}",
        allowed_tools=list(allowed), forbidden_tools=[x for x in _ALL_TOOLS if x not in allowed],
        authority_scope=f"V-4 {role} may only use its declared tools", prompt_digest=_digest({"role": role, "v": 4}),
    )


ROLE_PROFILES = {role: _profile(role, tools) for role, tools in _ROLE_TOOLS.items()}


def _spec(name: str, allow: tuple[str, ...]) -> ToolSpec:
    return ToolSpec(
        schema_version="1.0.0", request_schema={"type": "object"}, response_schema={"type": "object"},
        backing_capability={
            "profile_dataset": "dataset_fingerprint.profile_dataset", "validate_task_and_metric": "stage2_hpo.MetricPolicy",
            "detect_identity_group_time_risks": "v4 deterministic risk scan", "propose_split": "split_policy.generate_three_way_split",
            "validate_feature_candidate": "context_packet.FeatureProposal", "fit_transform_oof": "data_transforms.fit/transform",
            "model_capability_query": "model_registry.ModelRegistryRecord", "validate_experiment_plan": "plan_schema.PlanSchemaV2",
            "run_oof_experiment": "stage2_model_council OOF path", "score_oof": "MetricPolicy scorer",
            "residual_and_slice_report": "error_analyzer.ErrorAnalyzer", "leakage_probe": "data_transforms.remove_leakage",
            "budget_query": "v4 budget ledger", "freeze_development_candidate": "v4 deterministic freeze",
            "build_development_bundle": "v4 DevelopmentBundle builder",
        }[name],
        authority="deterministic service validates and records evidence", role_allowlist=allow,
        side_effects="none" if name not in {"freeze_development_candidate", "build_development_bundle"} else "immutable evidence record",
        timeout_seconds=60, resource_accounting="committed V-4 budget", error_codes=("UNAUTHORISED_ROLE", "PROTECTED_PARTITION", "GENERATED_CODE_REFUSED"), emits_observation=True,
    )


TOOL_REGISTRY = {name: _spec(name, tuple(role for role, tools in _ROLE_TOOLS.items() if name in tools)) for name in _ALL_TOOLS}
TOOL_REGISTRY["freeze_development_candidate"] = _spec("freeze_development_candidate", ("deterministic_service",))
TOOL_REGISTRY["build_development_bundle"] = _spec("build_development_bundle", ("workflow_supervisor", "deterministic_service"))


def _envelope() -> dict[str, Any]:
    return _load_envelope()


class CustodyArtifactError(RuntimeError):
    """The externally committed membership artifact is missing or untrustworthy."""


@dataclass(frozen=True)
class SearchMembership:
    row_ids: tuple[str, ...]
    membership_digest: str
    content_digest: str
    exclusions: dict[str, Any]
    custody_receipt_filename: str


def _load_envelope(envelope_path: str | Path | None = None) -> dict[str, Any]:
    path = Path(envelope_path) if envelope_path is not None else _ENVELOPE_PATH
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CustodyArtifactError("task envelope cannot be loaded") from exc


def search_membership_digest(row_ids: list[str] | tuple[str, ...]) -> str:
    """Return the canonical identity commitment for an observed search read."""
    return hashlib.sha256(json.dumps(sorted(row_ids), sort_keys=True).encode()).hexdigest()


def load_search_membership(envelope: Mapping[str, Any]) -> SearchMembership:
    """Resolve and validate a versioned, custody-owned search membership artifact.

    The descriptor, rather than this module, supplies the artifact path.  The
    accepted artifact has no sealed identities or data content; all integrity
    checks happen before any search identity is returned.
    """
    try:
        descriptor = envelope["custody_artifact"]
        reference = descriptor["reference"]
        artifact_path = (Path(reference) if Path(reference).is_absolute() else _REPO / reference).resolve()
        if _REPO not in artifact_path.parents:
            raise CustodyArtifactError("custody artifact must resolve inside the repository")
        raw = artifact_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != descriptor["expected_sha256"]:
            raise CustodyArtifactError("custody artifact sha256 mismatch")
        artifact = json.loads(raw.decode("utf-8"))
    except (KeyError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CustodyArtifactError("custody artifact is unavailable or malformed") from exc
    if artifact.get("schema_version") != descriptor.get("schema_version"):
        raise CustodyArtifactError("custody artifact schema version mismatch")
    if artifact.get("artifact") != descriptor.get("artifact"):
        raise CustodyArtifactError("custody artifact type mismatch")
    if artifact.get("lineage") is not None:
        raise CustodyArtifactError("custody artifact must carry lineage only at its top level")
    lineage = descriptor.get("lineage")
    if not isinstance(lineage, dict) or any(artifact.get(key) != value for key, value in lineage.items()):
        raise CustodyArtifactError("custody artifact lineage mismatch")
    dataset = envelope.get("dataset", {})
    partition = envelope.get("custody_partitions", {}).get("search", {})
    if artifact.get("dataset_sha256") != dataset.get("artifact_sha256"):
        raise CustodyArtifactError("custody artifact dataset lineage does not match envelope")
    if not str(artifact.get("split_hash", "")).startswith(str(envelope.get("custody_partitions", {}).get("split_hash", ""))):
        raise CustodyArtifactError("custody artifact split lineage does not match envelope")
    search = artifact.get("search")
    sealed = artifact.get("sealed")
    if not isinstance(search, dict) or not isinstance(sealed, dict):
        raise CustodyArtifactError("custody artifact has no valid search/sealed sections")
    if set(search) != {"count", "content_digest", "membership_digest", "row_ids", "row_content_bindings"}:
        raise CustodyArtifactError("custody artifact search section exposes unsupported content")
    if set(sealed) != {"confirmation", "terminal"}:
        raise CustodyArtifactError("custody artifact sealed sections are malformed")
    for name in ("confirmation", "terminal"):
        expected = envelope["custody_partitions"][name]
        if not isinstance(sealed[name], dict) or set(sealed[name]) != {"count", "content_digest"}:
            raise CustodyArtifactError("sealed artifact section exposes protected content")
        if sealed[name]["count"] != expected["rows"] or not str(sealed[name]["content_digest"]).startswith(str(expected["content_digest"])):
            raise CustodyArtifactError("sealed artifact commitment mismatch")
    row_ids = search["row_ids"]
    if not isinstance(row_ids, list) or any(not isinstance(row_id, str) or not row_id for row_id in row_ids) or len(set(row_ids)) != len(row_ids):
        raise CustodyArtifactError("search membership identities are invalid")
    bindings = search["row_content_bindings"]
    if not isinstance(bindings, dict) or set(bindings) != set(row_ids) or any(
        not isinstance(value, str) or len(value) != 16 or any(char not in "0123456789abcdef" for char in value.lower())
        for value in bindings.values()
    ):
        raise CustodyArtifactError("search membership lacks valid content bindings")
    if len(row_ids) != search["count"] or len(row_ids) != partition.get("rows"):
        raise CustodyArtifactError("search membership count mismatch")
    computed_membership = search_membership_digest(row_ids)
    if computed_membership != search["membership_digest"] or computed_membership != descriptor.get("expected_membership_digest"):
        raise CustodyArtifactError("search membership digest mismatch")
    if not str(search["content_digest"]).startswith(str(partition.get("content_digest", ""))):
        raise CustodyArtifactError("search content commitment mismatch")
    exclusions = artifact.get("exclusions")
    if not isinstance(exclusions, dict):
        raise CustodyArtifactError("custody artifact has no exclusions attestation")
    excluded_count = exclusions.get("excluded_count")
    exclusion_rule = exclusions.get("rule")
    exclusion_digest = exclusions.get("excluded_digest")
    if not isinstance(excluded_count, int) or excluded_count < 0 or not isinstance(exclusion_rule, str) or not exclusion_rule:
        raise CustodyArtifactError("custody artifact exclusions are malformed")
    if exclusion_digest is not None and (not isinstance(exclusion_digest, str) or not exclusion_digest):
        raise CustodyArtifactError("custody artifact exclusion digest is malformed")
    return SearchMembership(
        tuple(row_ids), search["membership_digest"], search["content_digest"],
        {"excluded_count": excluded_count, "excluded_digest": exclusion_digest, "rule": exclusion_rule},
        Path(reference).name,
    )


def initial_state(envelope_path: str | Path | None = None) -> dict[str, Any]:
    """Fresh V-4 state from independently committed identities, never sealed content."""
    env = _load_envelope(envelope_path)
    custody = env["custody_partitions"]
    membership = load_search_membership(env)
    search_ids = list(membership.row_ids)
    return {
        "search_rows": [{"row_id": row_id} for row_id in search_ids], "search_row_ids": search_ids,
        "search_content_digest": membership.content_digest[:16], "search_membership_digest": membership.membership_digest,
        "exclusions": membership.exclusions, "custody_receipt_filename": membership.custody_receipt_filename,
        "split_hash": custody["split_hash"],
        "protected_partitions": {name: {"count": part["rows"], "content_digest": part["content_digest"], "sealed": True}
            for name, part in (("confirmation", custody["confirmation"]), ("terminal", custody["terminal"]))},
    }


def load_partition(name: str, *, envelope_path: str | Path | None = None) -> ToolRefusal | dict[str, Any]:
    if name in {"confirmation", "terminal"}:
        return _refusal("load_partition", "deterministic_service", "PROTECTED_PARTITION", "sealed partition content is unavailable", envelope_path=envelope_path)
    if name != "search":
        return _refusal("load_partition", "deterministic_service", "UNKNOWN_PARTITION", "unknown partition", envelope_path=envelope_path)
    return {"partition": "search", "rows": initial_state(envelope_path)["search_rows"]}


def _observation(tool: str, role: str, outcome: str, payload: dict[str, Any], *, envelope_path: str | Path | None = None) -> Observation:
    digest = _digest({"tool": tool, "role": role, "outcome": outcome, "payload": payload})
    envelope = _load_envelope(envelope_path)
    envelope_id = str(envelope["envelope_id"])
    return Observation(
        observation_id=f"obs-{uuid.uuid4().hex}", evidence_id=f"evidence-{digest}",
        task_id=str(envelope.get("task_id") or envelope_id), outcome=outcome,
        payload_summary=f"{tool}:{outcome}", privacy_scope="protected-denied" if outcome == "refused" else "local",
        study_digest=str(envelope.get("study_digest") or envelope_id),
    )


def _refusal(tool: str, role: str, code: str, reason: str, *, envelope_path: str | Path | None = None) -> ToolRefusal:
    obs = _observation(tool, role, "refused", {"code": code}, envelope_path=envelope_path)
    result = ToolRefusal(tool, {"error_code": code, "reason": reason}, obs, code, reason)
    GATEWAY_CALL_LOG.append(GatewayCall(tool, role, True, "refused", observation_id=obs.observation_id))
    return result


def call_tool(name: str, *, role: str, request: dict[str, Any], envelope_path: str | Path | None = None) -> ToolResult | ToolRefusal:
    """The only governed-tool invocation path, including typed policy refusals."""
    spec = TOOL_REGISTRY.get(name)
    if spec is None:
        return _refusal(name, role, "UNKNOWN_TOOL", "tool is not registered", envelope_path=envelope_path)
    if role not in spec.role_allowlist:
        return _refusal(name, role, "UNAUTHORISED_ROLE", "role is not authorised for this tool", envelope_path=envelope_path)
    if request.get("partition") in {"confirmation", "terminal"}:
        return _refusal(name, role, "PROTECTED_PARTITION", "sealed partition access is denied", envelope_path=envelope_path)
    if any(key in request for key in ("python_code", "generated_code", "code")):
        return _refusal(name, role, "GENERATED_CODE_REFUSED", "agent-authored code is not executable", envelope_path=envelope_path)
    env = _load_envelope(envelope_path)
    if name == "propose_split" and request.get("proposal"):
        return _refusal(name, role, "CUSTODY_COMMITTED", "the committed partition cannot be replaced", envelope_path=envelope_path)
    payload: dict[str, Any] = {"tool": name, "status": "ok"}
    if name == "propose_split": payload["split_hash"] = env["custody_partitions"]["split_hash"]
    if name == "validate_task_and_metric": payload.update({"task_type": env["task_type"], "primary_metric": env["primary_metric"]})
    if name == "budget_query": payload.update(env["resource_budget"])
    if name == "model_capability_query": payload["allowed_models"] = ["logistic_regression", "random_forest"]
    if name == "freeze_development_candidate": payload.update(freeze_development_candidate(request))
    obs = _observation(name, role, "succeeded", payload, envelope_path=envelope_path)
    GATEWAY_CALL_LOG.append(GatewayCall(name, role, True, "succeeded", request.get("invocation_receipt_id"), obs.observation_id))
    return ToolResult(name, payload, obs)


def freeze_development_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    return {"frozen_candidate_id": f"dev-{_digest(candidate)}", "status": "DEVELOPMENT_FROZEN", "evidence_scope": "DEVELOPMENT"}


def bundle_integrity_digest(bundle: dict[str, Any]) -> str:
    payload = {key: value for key, value in bundle.items() if key != "integrity_digest"}
    return _digest(payload)


def verify_development_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(bundle, dict):
        return {"valid": False, "reason": "BUNDLE_NOT_OBJECT"}
    expected = bundle.get("integrity_digest")
    if not expected:
        return {"valid": False, "reason": "MISSING_INTEGRITY_DIGEST"}
    return {"valid": expected == bundle_integrity_digest(bundle), "reason": "OK" if expected == bundle_integrity_digest(bundle) else "INTEGRITY_DIGEST_MISMATCH"}


def verify_search_attestation(observed_ids: list[str] | tuple[str, ...], artifact: Mapping[str, Any]) -> dict[str, Any]:
    """Fail closed unless the observed identities exactly equal custody search membership."""
    if not isinstance(observed_ids, (list, tuple)):
        return {"valid": False, "reason": "OBSERVED_IDENTITIES_NOT_SEQUENCE"}
    if not isinstance(artifact, Mapping) or not isinstance(artifact.get("search"), Mapping):
        return {"valid": False, "reason": "CUSTODY_ARTIFACT_MALFORMED"}
    expected_ids = artifact["search"].get("row_ids")
    expected_digest = artifact["search"].get("membership_digest")
    expected_count = artifact["search"].get("count")
    if (not isinstance(expected_ids, list) or not isinstance(expected_count, int) or
            not isinstance(expected_digest, str) or len(expected_ids) != expected_count or
            any(not isinstance(row_id, str) or not row_id for row_id in expected_ids) or
            len(set(expected_ids)) != len(expected_ids) or search_membership_digest(expected_ids) != expected_digest):
        return {"valid": False, "reason": "CUSTODY_SEARCH_MEMBERSHIP_MALFORMED"}
    if any(not isinstance(row_id, str) or not row_id for row_id in observed_ids):
        return {"valid": False, "reason": "OBSERVED_IDENTITIES_MALFORMED"}
    if len(set(observed_ids)) != len(observed_ids):
        return {"valid": False, "reason": "OBSERVED_IDENTITIES_DUPLICATED"}
    if len(observed_ids) != expected_count:
        return {"valid": False, "reason": "OBSERVED_IDENTITY_COUNT_MISMATCH"}
    observed_set, expected_set = set(observed_ids), set(expected_ids)
    if observed_set - expected_set:
        return {"valid": False, "reason": "OBSERVED_IDENTITIES_OUTSIDE_SEARCH_CUSTODY"}
    if expected_set - observed_set:
        return {"valid": False, "reason": "OBSERVED_IDENTITIES_OMITTED"}
    observed_digest = search_membership_digest(observed_ids)
    if observed_digest != expected_digest:
        return {"valid": False, "reason": "OBSERVED_MEMBERSHIP_DIGEST_MISMATCH"}
    return {"valid": True, "reason": "OK", "search_rows_seen": len(observed_ids), "membership_digest": observed_digest}


def reset_gateway_evidence() -> None:
    GATEWAY_CALL_LOG.clear()
    LEASE_LEDGER.clear()
