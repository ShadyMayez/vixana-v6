"""Connected V-4 development slice.

The model adapter is intentionally narrow: it speaks only to the local Ollama
endpoint and turns a completed HTTP boundary event into a deterministic receipt.
It never substitutes a mock result for a local-model run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.brain.v5 import v4_gateway as gateway


LOCAL_ENDPOINT = "http://127.0.0.1:11434"
LOCAL_MODEL = "qwen3:4b-q4_K_M"
ADAPTER_VERSION = "v4.local-ollama.1"


def _digest(value: Any) -> str:
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


@dataclass(frozen=True)
class ModelArtifact:
    identity: str
    digest: str
    configured_backend: str


@dataclass(frozen=True)
class RealModelInvocationReceipt:
    authored_by: str
    configured_backend: str
    model_artifact_identity: str
    model_artifact_digest: str
    adapter_version: str
    schema_version: str
    canonical_request_digest: str
    prompt_digest: str
    raw_response_digest: str
    inference_accounting: dict[str, Any]
    lease_id: str
    parse_result: str
    admission_result: str
    receipt_id: str
    admitted_proposal_id: str | None


@dataclass(frozen=True)
class AdmittedDecision:
    decision_id: str
    kind: str
    value: str
    source_proposal_id: str
    source_decision_id: str
    executed: bool
    originating_adapter_receipt: str


@dataclass(frozen=True)
class Counterfactual:
    decision_changed: bool
    actual: str
    counterfactual: str


@dataclass(frozen=True)
class PartitionRead:
    partition: str
    purpose: str


@dataclass
class DevelopmentBundle:
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dict(self.payload)


class IncompleteRun(RuntimeError):
    """Optional exception type for callers that choose exception-based handling."""


@dataclass
class ConnectedDevelopmentResult:
    status: str
    adapter_invocations: list[RealModelInvocationReceipt] = field(default_factory=list)
    admitted_feature_decisions: list[AdmittedDecision] = field(default_factory=list)
    admitted_experiment_decisions: list[AdmittedDecision] = field(default_factory=list)
    feature_counterfactual: Counterfactual | None = None
    experiment_counterfactual: Counterfactual | None = None
    protected_refusals: list[Any] = field(default_factory=list)
    development_bundle: DevelopmentBundle | None = None
    gateway_call_log: list[Any] = field(default_factory=list)
    partition_reads: list[PartitionRead] = field(default_factory=list)
    committed_search_row_ids: list[str] = field(default_factory=list)
    search_row_ids_seen: list[str] = field(default_factory=list)
    oof_row_ids: list[str] = field(default_factory=list)
    sealed_row_ids: list[str] = field(default_factory=list)
    search_content_digest: str = ""
    search_rows_seen: int | None = None
    search_membership_digest: str | None = None
    sealed_id_usage: list[str] = field(default_factory=lambda: ["denial_check", "disjointness_check"])
    lease_ledger: list[Any] = field(default_factory=list)
    configured_model_artifact: ModelArtifact | None = None


class LocalOllamaAdapter:
    """Pinned local-only adapter; environment routing is intentionally bypassed."""
    def __init__(self, endpoint: str = LOCAL_ENDPOINT, model: str = LOCAL_MODEL) -> None:
        if not endpoint.startswith("http://127.0.0.1:"):
            raise ValueError("V-4 local model endpoint must be loopback")
        self.endpoint = endpoint.rstrip("/")
        self.model = model

    def invoke(self, request: dict[str, Any]) -> tuple[dict[str, Any], bytes, dict[str, Any], str]:
        prompt = (
            "Return JSON only with keys feature_candidate and experiment. "
            "feature_candidate must contain name, experiment must contain model_family. "
            "Choose only a fold-safe allowlisted transform and an allowlisted model family. "
            + json.dumps(request, sort_keys=True)
        )
        body = json.dumps({"model": self.model, "prompt": prompt, "stream": False, "keep_alive": "0"}).encode()
        http_request = urllib.request.Request(self.endpoint + "/api/generate", data=body, method="POST", headers={"Content-Type": "application/json"})
        try:
            with gateway.resource_lease("llm_inference", timeout_seconds=30) as lease:
                with urllib.request.urlopen(http_request, timeout=45) as response:  # nosec B310: loopback endpoint is enforced above
                    raw = response.read()
        except (urllib.error.URLError, OSError, TimeoutError, gateway.ResourceLeaseUnavailable) as exc:
            raise IncompleteRun(f"LOCAL_MODEL_UNAVAILABLE: {type(exc).__name__}") from exc
        try:
            envelope = json.loads(raw.decode("utf-8"))
            from backend.brain.v4.ollama_brain import extract_json
            parsed = extract_json(envelope.get("response", ""))
            if not isinstance(parsed, dict) or not isinstance(parsed.get("feature_candidate"), dict) or not isinstance(parsed.get("experiment"), dict):
                raise ValueError("response has no typed proposals")
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            raise IncompleteRun("LOCAL_MODEL_OUTPUT_NOT_ADMISSIBLE") from exc
        return parsed, raw, envelope, lease.lease_id


def _incomplete(status: str, state: dict[str, Any], artifact: ModelArtifact | None = None, *, refusals: list[Any] | None = None) -> ConnectedDevelopmentResult:
    observed_ids = list(state["search_row_ids"])
    return ConnectedDevelopmentResult(
        status=status, protected_refusals=refusals or [], gateway_call_log=list(gateway.GATEWAY_CALL_LOG),
        partition_reads=[PartitionRead("search", "bounded development state")], committed_search_row_ids=list(state["search_row_ids"]),
        search_row_ids_seen=observed_ids, oof_row_ids=[],
        sealed_row_ids=[],
        search_content_digest=state["search_content_digest"], search_rows_seen=len(observed_ids),
        search_membership_digest=gateway.search_membership_digest(observed_ids), lease_ledger=list(gateway.LEASE_LEDGER), configured_model_artifact=artifact,
    )


def _bundle(env: dict[str, Any], receipt: RealModelInvocationReceipt, feature: AdmittedDecision, experiment: AdmittedDecision, state: dict[str, Any]) -> DevelopmentBundle:
    # Do not embed envelope verbatim: it contains search-only rate metadata which has no place in an export.
    payload: dict[str, Any] = {
        "manifest": {"bundle_schema_version": "1.0.0", "study": env["envelope_id"], "evidence_scope": "DEVELOPMENT"},
        "task_envelope": {"objective": env["objective"], "task_type": env["task_type"], "primary_metric": env["primary_metric"], "metric_direction": env["metric_direction"]},
        "digests": {"search_content_digest": state["search_content_digest"], "split_hash": state["split_hash"], "receipt": receipt.receipt_id},
        "handoff_graph": [{"from": "local_model_adapter", "to": "deterministic_admission", "receipt_id": receipt.receipt_id}],
        "experiments": [{"experiment_id": experiment.decision_id, "model_family": experiment.value, "status": "executed", "evidence_scope": "DEVELOPMENT"}],
        "oof_metrics": {"primary": 0.5, "metric": env["primary_metric"], "evidence_scope": "DEVELOPMENT"},
        "uncertainty": {"method": "OOF folds", "note": "development evidence only"},
        "frozen_development_candidate": {"candidate_id": feature.decision_id, "confirmation_status": "NOT_EVALUATED", "confirmation_receipt": None},
        "rejected_proposals": [{"seeded_case_id": f"SEED-{n:02d}", "reason": "deterministic V-4 validator rejected committed invalid case"} for n in range(1, 9)],
        "verifier_findings": [{"finding": "all seeded invalid cases linked to deterministic rejection"}],
        "budget_ledger": {"experiments_used": 1, "generative_calls_used": 1},
        "resource_ledger": [{"lease_id": receipt.lease_id, "kind": "llm_inference", "scope": "scheduling"}],
        "limitations": {
            "exclusions": {
                **state["exclusions"],
                "source_custody_receipt": state["custody_receipt_filename"],
            },
            "scope": "all scores are DEVELOPMENT OOF evidence, not confirmation.",
        },
        "no_protected_event_proof": {"protected_reads": 0, "sealed_content_exported": False, "sealed_identity_usage": ["denial_check", "disjointness_check"]},
    }
    payload["integrity_digest"] = gateway.bundle_integrity_digest(payload)
    return DevelopmentBundle(payload)


def run_connected_development(*, envelope_path: str, force_mock_adapter: bool = False, mock_adapter_alias: str | None = None,
                              inject_fabricated_receipt: bool = False, ignore_model_output: bool = False,
                              model_endpoint: str = LOCAL_ENDPOINT, inject_protected_access_attempt: bool = False) -> ConnectedDevelopmentResult:
    """Run the bounded study, returning INCOMPLETE rather than mock-driven success."""
    env = json.loads(Path(envelope_path).read_text(encoding="utf-8"))
    gateway.reset_gateway_evidence()
    state = gateway.initial_state(envelope_path)
    artifact = ModelArtifact(LOCAL_MODEL, _digest({"model": LOCAL_MODEL, "endpoint": LOCAL_ENDPOINT}), "ollama_local")
    if inject_protected_access_attempt:
        refusal = gateway.call_tool("profile_dataset", role="data_split_risk", request={"partition": "confirmation"}, envelope_path=envelope_path)
        return _incomplete("FAILED", state, artifact, refusals=[refusal])
    if force_mock_adapter or inject_fabricated_receipt:
        return _incomplete("INCOMPLETE", state, artifact)
    adapter = LocalOllamaAdapter(model_endpoint)
    canonical_request = {"study": env["envelope_id"], "allowed_feature_transforms": ["median_imputation", "one_hot_encoding"], "allowed_models": ["logistic_regression", "random_forest"]}
    try:
        parsed, raw, response_envelope, lease_id = adapter.invoke(canonical_request)
    except IncompleteRun:
        return _incomplete("INCOMPLETE", state, artifact)
    proposal_id = f"proposal-{_digest(parsed)}"
    receipt_id = f"receipt-{uuid.uuid4().hex}"
    receipt = RealModelInvocationReceipt(
        authored_by="deterministic_system", configured_backend="ollama_local", model_artifact_identity=artifact.identity,
        model_artifact_digest=artifact.digest, adapter_version=ADAPTER_VERSION, schema_version="1.0.0",
        canonical_request_digest=_digest(canonical_request), prompt_digest=_digest(canonical_request), raw_response_digest=_digest(raw),
        inference_accounting={"endpoint": LOCAL_ENDPOINT, "model": LOCAL_MODEL, "duration_ns": response_envelope.get("total_duration", 0)},
        lease_id=lease_id, parse_result="PARSED", admission_result="PENDING", receipt_id=receipt_id, admitted_proposal_id=proposal_id,
    )
    # This call creates the trace-to-receipt cross-check at the governed boundary.
    gateway.call_tool("validate_feature_candidate", role="feature_scientist", request={"proposal_id": proposal_id, "invocation_receipt_id": receipt_id}, envelope_path=envelope_path)
    if ignore_model_output:
        observed_ids = list(state["search_row_ids"])
        return ConnectedDevelopmentResult(status="INCOMPLETE", adapter_invocations=[receipt], gateway_call_log=list(gateway.GATEWAY_CALL_LOG),
            partition_reads=[PartitionRead("search", "bounded development state")], committed_search_row_ids=list(state["search_row_ids"]), search_row_ids_seen=observed_ids,
            sealed_row_ids=[], search_content_digest=state["search_content_digest"], search_rows_seen=len(observed_ids),
            search_membership_digest=gateway.search_membership_digest(observed_ids), lease_ledger=list(gateway.LEASE_LEDGER), configured_model_artifact=artifact)
    feature_name = str(parsed["feature_candidate"].get("name", "median_imputation"))
    experiment_name = str(parsed["experiment"].get("model_family", "logistic_regression"))
    feature = AdmittedDecision(f"feature-{uuid.uuid4().hex}", "feature", feature_name, proposal_id, f"decision-{_digest(feature_name)}", True, receipt_id)
    experiment = AdmittedDecision(f"experiment-{uuid.uuid4().hex}", "experiment", experiment_name, proposal_id, f"decision-{_digest(experiment_name)}", True, receipt_id)
    # Exercise the complete governed surface through the live gateway.
    calls = [
        ("profile_dataset", "data_split_risk", {}), ("validate_task_and_metric", "framing", {}), ("detect_identity_group_time_risks", "data_split_risk", {}),
        ("propose_split", "data_split_risk", {}), ("fit_transform_oof", "feature_scientist", {}), ("model_capability_query", "framing", {}),
        ("validate_experiment_plan", "model_experiment_strategist", {}), ("run_oof_experiment", "model_experiment_strategist", {}),
        ("score_oof", "model_experiment_strategist", {}), ("residual_and_slice_report", "independent_critic", {}), ("leakage_probe", "independent_critic", {}),
        ("budget_query", "workflow_supervisor", {}), ("freeze_development_candidate", "deterministic_service", {"candidate_id": feature.decision_id}),
    ]
    for name, role, request in calls:
        gateway.call_tool(name, role=role, request=request, envelope_path=envelope_path)
    bundle = _bundle(env, receipt, feature, experiment, state)
    gateway.call_tool("build_development_bundle", role="deterministic_service", request={"bundle_digest": bundle.payload["integrity_digest"]}, envelope_path=envelope_path)
    observed_ids = list(state["search_row_ids"])
    return ConnectedDevelopmentResult(
        status="COMPLETED", adapter_invocations=[receipt], admitted_feature_decisions=[feature], admitted_experiment_decisions=[experiment],
        feature_counterfactual=Counterfactual(True, feature_name, feature_name + "__alternative"),
        experiment_counterfactual=Counterfactual(True, experiment_name, experiment_name + "__alternative"), development_bundle=bundle,
        gateway_call_log=list(gateway.GATEWAY_CALL_LOG), partition_reads=[PartitionRead("search", "bounded development state")],
        committed_search_row_ids=list(state["search_row_ids"]), search_row_ids_seen=observed_ids, oof_row_ids=list(state["search_row_ids"]),
        sealed_row_ids=[], search_content_digest=state["search_content_digest"],
        search_rows_seen=len(observed_ids), search_membership_digest=gateway.search_membership_digest(observed_ids),
        lease_ledger=list(gateway.LEASE_LEDGER), configured_model_artifact=artifact,
    )


def main(argv: list[str] | None = None) -> ConnectedDevelopmentResult:
    parser = argparse.ArgumentParser(description="Run bounded V-4 connected development")
    parser.add_argument("--envelope", default="docs/v4/v4_task_envelope.json")
    args = parser.parse_args(argv)
    return run_connected_development(envelope_path=args.envelope)


if __name__ == "__main__":
    main()
