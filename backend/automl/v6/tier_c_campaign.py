#!/usr/bin/env python3
"""Canonical Source-Bound Tier C Confirmatory Campaign Driver (Manifest-Driven).

Authoritative campaign coordinator promoted into V6 canonical source.
Binds and enforces:
- Experiment: Dynamically loaded from authorized manifest (e.g. TIER_C_ARM3_VS_ARM2_SUPERIORITY_V3)
- Roster: TIER_C_BINARY_LOGLOSS_ROSTER_V2 (65 tasks, beginning with Task 15)
- Model: qwen2.5-coder:3b-instruct-q4_K_M (100% GPU offload, num_ctx=8192, num_predict=2048)
- Dynamic manifest binding & driver implementation digest verification
- Strict performance blinding (zero interim score/delta/win disclosure during campaign)
- Sequential one-task-at-a-time execution
- Independent Dry-Run verification mode (--dry-run)
- Real worker subprocess execution boundary (COORDINATOR_MODEL_FITS = 0)
- Immutable Gate6ReceiptLedger accounting
"""

from __future__ import annotations

import argparse
import dataclasses
import glob
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from scipy.io import arff
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.automl.v6.canonical import canonical_digest, to_primitive
from backend.automl.v6.model_send_ledger import (
    AmbiguousModelSendError,
    DefinitelyNotSentError,
    DurableModelSender,
)
from backend.automl.v6.contracts import (
    EvaluationScope,
    FeatureValueType,
    FitLineage,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    PredictionKind,
    TaskType,
)
from backend.automl.v6.gate4_policies import (
    AgentGenerationPolicy,
    FeatureGrammarPolicy,
    StaticFeatureCostPolicy,
)
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.agent_context import (
    AgentColumnContext,
    AgentContextEnvelope,
    AgentPromptRenderer,
)
from backend.automl.v6.agent_transport import (
    ModelRuntimeIdentity,
    RuntimeResolutionStatus,
)
from backend.automl.v6.feature_programs import (
    ColumnBinding,
    FeatureProgram,
    FeatureSchema,
    ProgramNode,
    compute_program_static_cost,
    parse_feature_program,
    OPERATOR_REGISTRY,
)
from backend.automl.v6.gate6_authority import (
    ExecutionCommitment,
    Gate6ExecutionAuthority,
    Gate6ReceiptKind,
    Gate6ReceiptLedger,
    PlannedFit,
    ProtectedAccess,
    ResourceExecutionPolicy,
    WorkloadAuthorization,
    get_current_linux_boot_id,
)
from backend.automl.v6.gate6_datasets import (
    DatasetRoleAssignment,
    DatasetSnapshotManifest,
    DevelopmentNestedSplitManifest,
    TaskManifest,
)
from backend.automl.v6.gate6_orchestration import get_current_source_identity
from backend.automl.v6.gate6_statistics import (
    Gate6MetricScoringAuthorization,
    Gate6MetricScoringService,
    TaskEffectBuilder,
    TaskEffectBuilderAuthorization,
    compute_target_block_digest,
)
from backend.automl.v6.gate6_types import ContaminationState, DatasetRole
from backend.automl.v6.gate6_worker import (
    AttemptOutcome,
    RealWorkerFitRequest,
    ScriptedSubprocessCoordinator,
    WorkerExecutionEvidence,
    WorkerExecutionMode,
    WorkerInputBundle,
    WorkerPredictionPayload,
)
from backend.automl.v6.learner_adapters import resolve_learner_adapter
from backend.automl.v6.metrics import TargetBlock
from backend.automl.v6.sealed_artifact import write_sealed_artifact
from backend.automl.v6.v6_deterministic_feature_search import DeterministicFeatureProgramGeneratorV1
from backend.automl.v6.worker_reconstruction import (
    WorkerControlReferenceBundle,
    feature_program_to_dict,
)
from enum import Enum
import socket

DEFAULT_MANIFEST_PATH: Path | None = None
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "backend/outputs/confirmatory_run_v3"

TOTAL_CONTEXT_WINDOW = 8192
MAX_PREDICT_TOKENS = 2048
PROMPT_CONTEXT_BUDGET_TOKENS = 6144
QUALIFIED_REQUEST_TIMEOUT_SECONDS = 300


class AttemptOutcomeCategory(str, Enum):
    TASK_LOCAL_TREATMENT_EVENT = "TASK_LOCAL_TREATMENT_EVENT"
    TASK_LOCAL_OPERATIONAL_FAILURE = "TASK_LOCAL_OPERATIONAL_FAILURE"
    SYSTEMIC_INTEGRITY_FAILURE = "SYSTEMIC_INTEGRITY_FAILURE"


def classify_attempt_outcome(outcome: AttemptOutcome, reason_code: str = "") -> AttemptOutcomeCategory:
    """Classifies an AttemptOutcome into one of three frozen categories.

    Exhaustively handles all legal AttemptOutcome enum values.
    """
    if outcome in (AttemptOutcome.COMPLETED, AttemptOutcome.FIT_FAILED):
        return AttemptOutcomeCategory.TASK_LOCAL_TREATMENT_EVENT
    elif outcome in (AttemptOutcome.TIMED_OUT, AttemptOutcome.RESOURCE_LIMIT_EXCEEDED, AttemptOutcome.CANCELLED):
        return AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE
    elif outcome in (AttemptOutcome.INTEGRITY_FAILED, AttemptOutcome.WORKER_LAUNCH_FAILED, AttemptOutcome.STARTED):
        return AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE
    return AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE


class SystemicIntegrityHalt(RuntimeError):
    """Raised when a systemic integrity failure occurs requiring campaign halt."""
    pass


class TaskLocalWorkerFailure(RuntimeError):
    """Raised when a worker fit encounters a task-local failure."""
    def __init__(self, outcome: AttemptOutcome, reason_code: str = "") -> None:
        super().__init__(f"Worker fit failed: {outcome.value} ({reason_code})")
        self.outcome = outcome
        self.reason_code = reason_code


class TreatmentState(str, Enum):
    SEARCH_SUCCESS_K8 = "SEARCH_SUCCESS_K8"
    FALLBACK_DETERMINISTIC_CAP = "FALLBACK_DETERMINISTIC_CAP"
    FALLBACK_VALID_YIELD = "FALLBACK_VALID_YIELD"
    FALLBACK_MODEL_BUDGET = "FALLBACK_MODEL_BUDGET"
    FALLBACK_MODEL_PARSING = "FALLBACK_MODEL_PARSING"
    FALLBACK_MODEL_CONTEXT_BUDGET = "FALLBACK_MODEL_CONTEXT_BUDGET"
    FALLBACK_MODEL_VALID_YIELD = "FALLBACK_MODEL_VALID_YIELD"
    FALLBACK_CANDIDATE_EXHAUSTION = "FALLBACK_CANDIDATE_EXHAUSTION"
    FALLBACK_MODEL_SYNTAX_SEMANTICS = "FALLBACK_MODEL_SYNTAX_SEMANTICS"
    OPERATIONAL_EXECUTION_FAILURE = "OPERATIONAL_EXECUTION_FAILURE"
    FALLBACK_EXECUTION_FAILURE = "OPERATIONAL_EXECUTION_FAILURE"
    TREATMENT_ABORTED = "TREATMENT_ABORTED"


_QWEN_TOKENIZER = None
QWEN_TOKENIZER_PATH = Path(
    "/home/shady/.cache/huggingface/hub/models--Qwen--Qwen2.5-Coder-3B-Instruct/"
    "snapshots/488639f1ff808d1d3d0ba301aef8c11461451ec5"
)


class TokenizerUnavailableError(RuntimeError):
    """The exact tokenizer required for prompt-budget decisions is unavailable."""


def get_qwen_tokenizer_identity() -> str:
    import importlib.metadata

    files = ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt", "config.json")
    hashes: dict[str, str] = {}
    for filename in files:
        path = QWEN_TOKENIZER_PATH / filename
        if not path.is_file():
            raise TokenizerUnavailableError(f"required tokenizer file missing: {filename}")
        hashes[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        transformers_version = importlib.metadata.version("transformers")
    except importlib.metadata.PackageNotFoundError as exc:
        raise TokenizerUnavailableError("transformers package unavailable") from exc
    return canonical_digest({"files": hashes, "transformers_version": transformers_version})


def get_qwen_tokenizer() -> Any:
    global _QWEN_TOKENIZER
    if _QWEN_TOKENIZER is None:
        try:
            from transformers import AutoTokenizer
            get_qwen_tokenizer_identity()
            _QWEN_TOKENIZER = AutoTokenizer.from_pretrained(str(QWEN_TOKENIZER_PATH), local_files_only=True)
        except Exception as exc:
            raise TokenizerUnavailableError("exact Qwen tokenizer unavailable") from exc
    return _QWEN_TOKENIZER


def count_prompt_tokens(prompt_text: str) -> int:
    tok = get_qwen_tokenizer()
    if tok is None:
        raise TokenizerUnavailableError("exact Qwen tokenizer unavailable")
    return len(tok.encode(prompt_text))


def get_canonical_driver_digest() -> str:
    """Computes SHA-256 digest of this canonical source-controlled campaign driver file."""
    driver_file = Path(__file__).resolve()
    return hashlib.sha256(driver_file.read_bytes()).hexdigest()


def sanitize_column_id(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    if not cleaned or not cleaned[0].isalpha():
        cleaned = "f_" + cleaned
    return cleaned[:128]


def apply_feature_program(
    prog: FeatureProgram, base_features: np.ndarray, cols: list[str]
) -> np.ndarray:
    """Evaluates a FeatureProgram against a 2D numpy feature matrix."""
    c_map = {c: base_features[:, i] for i, c in enumerate(cols)}
    node_vals: dict[str, np.ndarray] = {}
    for node in prog.nodes:
        in_vals = []
        for ref in node.input_refs:
            if ref.startswith("column:"):
                col_name = ref[len("column:") :]
                in_vals.append(c_map[col_name])
            elif ref.startswith("node:"):
                nid = ref[len("node:") :]
                in_vals.append(node_vals[nid])
            else:
                in_vals.append(c_map[ref])
        op = node.operator_id
        left = in_vals[0]
        right = in_vals[1] if len(in_vals) > 1 else None
        if op == "ADD":
            res = left + right
        elif op == "SUBTRACT":
            res = left - right
        elif op == "MULTIPLY":
            res = left * right
        elif op == "SAFE_DIVIDE":
            res = np.where(right == 0.0, 0.0, left / np.where(right == 0.0, 1.0, right))
        elif op == "NORMALIZED_DIFFERENCE":
            denom = np.abs(left) + np.abs(right)
            res = np.where(denom == 0.0, 0.0, (left - right) / np.where(denom == 0.0, 1.0, denom))
        elif op == "SIGNED_LOG1P":
            res = np.sign(left) * np.log1p(np.abs(left))
        else:
            raise ValueError(f"Unsupported operator: {op}")
        node_vals[node.node_id] = res
    out = node_vals[prog.output_node_id]
    if not np.all(np.isfinite(out)):
        raise ValueError("Program produced non-finite values")
    return out


def probe_live_ollama_runtime(
    expected_model_name: str,
    expected_full_digest: str,
    expected_runtime_digest: str,
) -> ModelRuntimeIdentity:
    """Non-generative live probe verifying Ollama model identity."""
    req_v = urllib.request.Request("http://127.0.0.1:11434/api/version")
    with urllib.request.urlopen(req_v, timeout=10) as resp:
        v_data = json.loads(resp.read().decode("utf-8"))
        ollama_version = v_data.get("version")

    req_tags = urllib.request.Request("http://127.0.0.1:11434/api/tags")
    with urllib.request.urlopen(req_tags, timeout=10) as resp:
        tags_data = json.loads(resp.read().decode("utf-8"))

    matching_model = next(
        (m for m in tags_data.get("models", []) if m.get("name") == expected_model_name),
        None,
    )
    if not matching_model:
        raise RuntimeError(f"MODEL_NOT_FOUND_IN_OLLAMA: {expected_model_name}")

    actual_model_digest = matching_model.get("digest")
    if actual_model_digest != expected_full_digest:
        raise RuntimeError(
            f"MODEL_DIGEST_MISMATCH: expected {expected_full_digest}, got {actual_model_digest}"
        )

    req_show = urllib.request.Request(
        "http://127.0.0.1:11434/api/show",
        data=json.dumps({"name": expected_model_name}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req_show, timeout=10) as resp:
        show_data = json.loads(resp.read().decode("utf-8"))

    model_info = show_data.get("model_info", {})
    tok_family = (
        model_info.get("tokenizer.ggml.pre")
        or model_info.get("general.architecture")
        or "custom"
    )
    tok_fields = {
        "model": model_info.get("tokenizer.ggml.model"),
        "pre": model_info.get("tokenizer.ggml.pre"),
        "bos_token_id": model_info.get("tokenizer.ggml.bos_token_id"),
        "eos_token_id": model_info.get("tokenizer.ggml.eos_token_id"),
        "padding_token_id": model_info.get("tokenizer.ggml.padding_token_id"),
        "add_bos_token": model_info.get("tokenizer.ggml.add_bos_token"),
    }
    tok_digest = canonical_digest(tok_fields)[:20]
    tok_identity = f"tok_{tok_family}_{tok_digest}"

    live_runtime = ModelRuntimeIdentity(
        model_name=expected_model_name,
        model_digest=expected_full_digest,
        generation_config_digest="5e698ea0cf1a3c403a48346bbf12816bd6981ceb698209f2b2da1306a3622c3c",
        tokenizer_identity=tok_identity,
        num_ctx=8192,
        seed=20260922,
        server_runtime_identity=f"ollama_{ollama_version}",
        inference_backend="llama.cpp",
        device_offload_identity="gpu_cuda",
        concurrency_limit=1,
        resolution_status=RuntimeResolutionStatus.RESOLVED,
    )

    if live_runtime.digest != expected_runtime_digest:
        raise RuntimeError(
            f"LIVE_RUNTIME_IDENTITY_MISMATCH: expected {expected_runtime_digest}, got {live_runtime.digest}"
        )

    return live_runtime


def run_campaign_dry_run(
    manifest_path: Path, output_dir: Path, repo_path: Path | None = None
) -> dict[str, Any]:
    """Performs full campaign dry-run validation with strictly ZERO durable side effects."""
    print("=" * 80)
    print("TIER C CONFIRMATORY CAMPAIGN: CANONICAL SOURCE-BOUND DRY-RUN PREFLIGHT")
    print("=" * 80)

    effective_repo = repo_path or PROJECT_ROOT

    # 1. Load manifest
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_digest = canonical_digest(manifest)
    print(f"Loaded Manifest: {manifest_path.name}")
    print(f"Manifest Digest: {manifest_digest}")

    exp_id = manifest.get("experiment_identity")
    if not exp_id or not isinstance(exp_id, str):
        raise ValueError(f"INVALID_OR_MISSING_EXPERIMENT_IDENTITY: {exp_id}")

    schema_v = manifest.get("schema_version", "")
    if not isinstance(schema_v, str) or not schema_v.startswith("vixana.v6.tier-c-authorization-manifest/"):
        raise ValueError(f"UNSUPPORTED_MANIFEST_SCHEMA: {schema_v}")

    manifest_v = manifest.get("manifest_version")
    if not manifest_v or not isinstance(manifest_v, str):
        raise ValueError(f"INVALID_OR_MISSING_MANIFEST_VERSION: {manifest_v}")

    primary_contrast = manifest.get("primary_contrast") or exp_id

    # 2. Source identity verification
    expected_src = manifest["source_identity"]
    cur_src = get_current_source_identity(effective_repo)
    print(f"Source Identity: {cur_src}")
    if cur_src != expected_src:
        raise RuntimeError(f"SOURCE_IDENTITY_MISMATCH: {cur_src} != {expected_src}")

    # 3. Canonical driver implementation digest verification
    driver_digest_actual = get_canonical_driver_digest()
    print(f"Canonical Campaign Driver Digest: {driver_digest_actual}")
    manifest_driver_digest = manifest.get("campaign_driver_digest")
    if manifest_driver_digest is not None:
        if driver_digest_actual != manifest_driver_digest:
            raise RuntimeError(
                f"CAMPAIGN_DRIVER_DIGEST_MISMATCH: actual {driver_digest_actual} != manifest {manifest_driver_digest}"
            )
        print(f"Campaign Driver Digest Verified Against Manifest: {driver_digest_actual} (Exact Match)")

    # 4. Live Ollama runtime preflight
    rt_info = manifest["runtime_identity"]
    model_name = rt_info["model_name"]
    model_full_digest = rt_info["model_full_digest"]
    expected_rt_digest = rt_info["runtime_identity_digest"]

    if "qwen3" in model_name.lower():
        raise ValueError("QWEN3_RUNTIME_REJECTED: driver strictly rejects Qwen3 models")

    print(f"Preflighting Live Ollama Runtime for: {model_name}...")
    live_runtime = probe_live_ollama_runtime(
        expected_model_name=model_name,
        expected_full_digest=model_full_digest,
        expected_runtime_digest=expected_rt_digest,
    )
    print(f"Live Runtime Identity Verified: {live_runtime.digest} (Exact Match)")

    # 5. Tasks and authorities validation
    ordered_task_ids = manifest.get("task_ids_ordered") or manifest["ordered_task_ids"]
    task_count = len(ordered_task_ids)
    if task_count != 65:
        raise ValueError(f"INVALID_TASK_COUNT: {task_count} (Tier C requires exactly 65 tasks)")

    if len(set(ordered_task_ids)) != 65:
        raise ValueError(f"DUPLICATE_TASKS_IN_ROSTER: {len(ordered_task_ids)} != {len(set(ordered_task_ids))}")

    if ordered_task_ids[0] != 15:
        raise ValueError(f"TASK_ORDER_ERROR: First task must be Task 15, got {ordered_task_ids[0]}")

    print(f"Validated Task Roster: 65 unique tasks present in frozen order (Task 15 fresh execution included).")

    auth_dir = manifest_path.parent
    authorizations_map: dict[int, dict[str, Any]] = {}
    total_fits_audited = 0
    arm1_fits = 0
    arm2_fits = 0
    arm3_fits = 0

    manifest_task_entries = {t["task_id"]: t for t in manifest.get("tasks", [])}
    custody_root = effective_repo / "backend/outputs/custody"

    for task_ordinal, task_id in enumerate(ordered_task_ids, start=1):
        m_entry = manifest_task_entries.get(task_id)
        if not m_entry:
            raise KeyError(f"Task {task_id} missing from manifest tasks table")

        auth_file = auth_dir / m_entry["authorization_file"]
        if not auth_file.exists():
            raise FileNotFoundError(f"Authority file missing: {auth_file}")

        auth_dict = json.loads(auth_file.read_text(encoding="utf-8"))
        actual_auth_d = canonical_digest(auth_dict)
        if actual_auth_d != m_entry["workload_authorization_digest"]:
            raise ValueError(f"Authority digest mismatch for task {task_id}")

        fits = auth_dict.get("planned_fits", [])
        if len(fits) != 19:
            raise ValueError(f"Task {task_id} has {len(fits)} fits (expected 19)")

        a1 = sum(1 for f in fits if "arm1" in f["planned_fit_id"])
        a2 = sum(1 for f in fits if "arm2" in f["planned_fit_id"])
        a3 = sum(1 for f in fits if "arm3" in f["planned_fit_id"])
        if a1 != 1 or a2 != 9 or a3 != 9:
            raise ValueError(f"Task {task_id} fit allocation mismatch: {a1}, {a2}, {a3}")

        total_fits_audited += 19
        arm1_fits += a1
        arm2_fits += a2
        arm3_fits += a3

        # Custody validation
        custody_matches = list(custody_root.glob(f"batch_*/task_{task_id}/manifests"))
        if len(custody_matches) != 1:
            raise FileNotFoundError(f"Custody manifests missing for task {task_id}")
        mdir = custody_matches[0]

        with open(mdir / "snapshot_manifest.json", "r", encoding="utf-8") as f:
            snap_m = json.load(f)
            if canonical_digest(snap_m) != m_entry["snapshot_manifest_digest"]:
                raise ValueError(f"Snapshot digest mismatch for task {task_id}")

        with open(mdir / "task_manifest.json", "r", encoding="utf-8") as f:
            task_m = json.load(f)
            if canonical_digest(task_m) != m_entry["task_manifest_digest"]:
                raise ValueError(f"Task manifest digest mismatch for task {task_id}")

        with open(mdir / "split_manifest.json", "r", encoding="utf-8") as f:
            split_m = json.load(f)
            if canonical_digest(split_m) != m_entry["split_manifest_digest"]:
                raise ValueError(f"Split manifest digest mismatch for task {task_id}")

        # Validate ARFF data file existence
        arff_files = list(mdir.parent.glob("dataset_*.arff"))
        if not arff_files:
            raise FileNotFoundError(f"Data file missing for task {task_id}: {mdir.parent}")

        authorizations_map[task_id] = auth_dict

    assert total_fits_audited == 1235
    assert arm1_fits == 65
    assert arm2_fits == 585
    assert arm3_fits == 585

    print(f"Target Output Directory (Configured): {output_dir}")
    print("Performance Blinding: ACTIVE (No metric outputs, no deltas, no win rates)")
    print("Statistical Evaluator Guard: DISABLED / FORBIDDEN DURING CAMPAIGN")
    print("Sequential Execution Policy: ENFORCED (Exactly 1 task active at a time)")

    print("\n" + "=" * 80)
    print("DRY-RUN PREFLIGHT SUMMARY: 65/65 PASS")
    print("=" * 80)
    print(f"Manifest: {manifest_path.name}")
    print(f"Experiment Identity: {exp_id}")
    print(f"Total Tasks Audited: {task_count} / 65")
    print(f"Total Fits Audited: {total_fits_audited} (Arm 1: {arm1_fits}, Arm 2: {arm2_fits}, Arm 3: {arm3_fits})")
    print("Agent Ceilings: max 390 logical requests, max 130 repairs, max 1170 HTTP attempts")
    print(f"Live Model: {model_name} (digest: {model_full_digest[:16]}...)")
    print("Task 15 Status: Fresh execution planned (Canary evidence isolated)")
    print("Durable Commitments Written: 0 (ZERO)")
    print("Fit Launch Intents: 0 (ZERO)")
    print("Worker Launches: 0 (ZERO)")
    print("Learner Fits Executed: 0 (ZERO)")
    print("Ollama Generation Requests: 0 (ZERO)")
    print("=" * 80)

    return {
        "status": "DRY_RUN_PASS",
        "manifest_path": str(manifest_path),
        "manifest_digest": manifest_digest,
        "experiment_identity": exp_id,
        "primary_contrast": primary_contrast,
        "task_count": task_count,
        "total_fits": total_fits_audited,
        "arm1_fits": arm1_fits,
        "arm2_fits": arm2_fits,
        "arm3_fits": arm3_fits,
        "max_logical_requests": 390,
        "max_repairs": 130,
        "max_http_attempts": 1170,
        "live_model_name": model_name,
        "live_runtime_digest": live_runtime.digest,
        "driver_digest": driver_digest_actual,
        "commitments_created": 0,
        "fits_executed": 0,
        "worker_launches": 0,
        "ollama_generation_requests": 0,
        "performance_blinding_active": True,
        "evaluator_disabled": True,
    }


def compute_task_ledger_fit_accounting(task_run_dir: Path, authorized_max: int = 19) -> dict[str, int]:
    """Derives exact physical fit accounting from the immutable task receipt ledger."""
    ledger_dir = task_run_dir / "ledger"
    launch_count = 0
    started_count = 0
    finished_count = 0
    success_count = 0
    failed_count = 0

    if ledger_dir.is_dir():
        for p in sorted(ledger_dir.glob("*.json")):
            name = p.name
            if "fit_launch_intent" in name:
                launch_count += 1
            elif "fit_attempt_started" in name:
                started_count += 1
            elif "fit_attempt_finished" in name:
                finished_count += 1
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    outcome = data.get("payload", {}).get("outcome")
                    if outcome == "COMPLETED":
                        success_count += 1
                    else:
                        failed_count += 1
                except Exception:
                    failed_count += 1

    unused_authority = max(0, authorized_max - launch_count)
    return {
        "physical_fit_launch_count": launch_count,
        "physical_fit_started_count": started_count,
        "physical_fit_finished_count": finished_count,
        "physical_fit_success_count": success_count,
        "physical_fit_failed_count": failed_count,
        "authorized_fit_count": authorized_max,
        "unused_authority_count": unused_authority,
        # Deprecated: alias of physical_fit_finished_count for backwards compatibility
        "fits_executed": finished_count,
    }


def execute_single_task(
    *,
    task_ordinal: int,
    task_id: int,
    auth_dict: dict[str, Any],
    custody_dir: Path,
    confirmatory_dir: Path,
    res_policy: ResourceExecutionPolicy,
    live_runtime: ModelRuntimeIdentity,
    scoring_service: Gate6MetricScoringService,
    metric_spec: MetricSpec,
    expected_source_identity: str,
    expected_driver_digest: str,
    primary_contrast: str = "TIER_C_ARM3_VS_ARM2_SUPERIORITY_V3",
) -> dict[str, Any]:
    """Authoritative physical execution of a single Tier C confirmatory task."""
    raise SystemicIntegrityHalt(
        "LEGACY_CAMPAIGN_EXECUTION_DISABLED: use a separately qualified successor runner"
    )
    task_start_time = time.monotonic()

    # Preflight 1: Source identity check
    cur_source_id = get_current_source_identity(PROJECT_ROOT)
    if cur_source_id != expected_source_identity:
        raise RuntimeError(
            f"TIER_C_CAMPAIGN_SOURCE_DRIFT: expected {expected_source_identity}, got {cur_source_id}"
        )

    # Preflight 2: Driver digest check
    cur_driver_d = get_canonical_driver_digest()
    if cur_driver_d != expected_driver_digest:
        raise RuntimeError(
            f"TIER_C_CAMPAIGN_DRIVER_DRIFT: expected {expected_driver_digest}, got {cur_driver_d}"
        )

    # Set up task directories
    task_run_dir = confirmatory_dir / f"task_{task_id}"
    task_run_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir = task_run_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    work_dir_base = task_run_dir / "worker_attempts"
    work_dir_base.mkdir(parents=True, exist_ok=True)
    ledger_dir = task_run_dir / "ledger"

    # Preflight 3: Zero prior consumption check
    if ledger_dir.exists() and list(ledger_dir.glob("*.json")):
        raise RuntimeError(f"TASK_{task_id}_ALREADY_STARTED_OR_CONSUMED: Ledger already exists")

    # Load and parse WorkloadAuthorization
    auth = WorkloadAuthorization.from_dict(auth_dict)

    # Load custody manifests
    manifests_dir = custody_dir / "manifests"
    snap_m = json.loads((manifests_dir / "snapshot_manifest.json").read_text(encoding="utf-8"))
    task_m = json.loads((manifests_dir / "task_manifest.json").read_text(encoding="utf-8"))
    role_m = json.loads((manifests_dir / "role_assignment.json").read_text(encoding="utf-8"))
    split_m = json.loads((manifests_dir / "split_manifest.json").read_text(encoding="utf-8"))

    typed_snap = DatasetSnapshotManifest(**snap_m)
    task_m["class_vocabulary"] = tuple(task_m["class_vocabulary"])
    task_m["eligible_metrics"] = tuple(task_m["eligible_metrics"])
    typed_task = TaskManifest(**task_m)
    typed_role = DatasetRoleAssignment(
        assignment_id=role_m["assignment_id"],
        task_manifest_digest=role_m["task_manifest_digest"],
        snapshot_digest=role_m["snapshot_digest"],
        dataset_family_id=role_m["dataset_family_id"],
        role=DatasetRole(role_m["role"]),
        contamination_state=ContaminationState(role_m["contamination_state"]),
        permitted_tiers=tuple(role_m["permitted_tiers"]),
        permitted_claims=tuple(role_m["permitted_claims"]),
        forbidden_downstream_uses=tuple(role_m["forbidden_downstream_uses"]),
        sequence=role_m.get("sequence", 0),
    )
    typed_split = DevelopmentNestedSplitManifest(
        split_id=split_m["split_id"],
        task_manifest_digest=split_m["task_manifest_digest"],
        snapshot_manifest_digest=split_m["snapshot_manifest_digest"],
        dataset_role_assignment_digest=split_m["dataset_role_assignment_digest"],
        role=DatasetRole(split_m["role"]),
        openml_task_id=split_m["openml_task_id"],
        estimation_procedure=split_m["estimation_procedure"],
        outer_policy_id=split_m["outer_policy_id"],
        outer_policy_version=split_m["outer_policy_version"],
        outer_repeat=split_m["outer_repeat"],
        outer_fold=split_m["outer_fold"],
        inner_policy_id=split_m["inner_policy_id"],
        inner_policy_version=split_m["inner_policy_version"],
        inner_seed=split_m["inner_seed"],
        stable_hash_algorithm=split_m["stable_hash_algorithm"],
        outer_train_ordered_rows_digest=split_m["outer_train_ordered_rows_digest"],
        outer_train_row_count=split_m["outer_train_row_count"],
        outer_evaluation_ordered_rows_digest=split_m["outer_evaluation_ordered_rows_digest"],
        outer_evaluation_row_count=split_m["outer_evaluation_row_count"],
        inner_fit_ordered_rows_digest=split_m["inner_fit_ordered_rows_digest"],
        inner_fit_row_count=split_m["inner_fit_row_count"],
        inner_search_validation_ordered_rows_digest=split_m["inner_search_validation_ordered_rows_digest"],
        inner_search_validation_row_count=split_m["inner_search_validation_row_count"],
        lineage_digest=split_m["lineage_digest"],
        outer_train_row_ids=tuple(split_m["outer_train_row_ids"]),
        outer_evaluation_row_ids=tuple(split_m["outer_evaluation_row_ids"]),
        inner_fit_row_ids=tuple(split_m["inner_fit_row_ids"]),
        inner_search_validation_row_ids=tuple(split_m["inner_search_validation_row_ids"]),
    )

    if typed_role.role is not DatasetRole.DEVELOPMENT:
        raise RuntimeError(f"Task {task_id} role is {typed_role.role}, expected DEVELOPMENT")

    # Verify split manifest digest matches planned fits
    for f in auth.planned_fits:
        assert f.split_manifest_digest == typed_split.digest
        assert f.task_manifest_digest == typed_task.digest

    # Execution Commitment & Directory-backed Receipt Ledger
    ledger = Gate6ReceiptLedger(receipt_directory=ledger_dir)
    authority = Gate6ExecutionAuthority(
        ledger=ledger,
        current_boot_id=get_current_linux_boot_id() or f"boot_task_{task_id}",
    )
    authority.register_resource_policy(res_policy)

    commitment_id = f"commitment_task{task_id}_three_arm_v6"
    commitment = ExecutionCommitment(
        commitment_id=commitment_id,
        experiment_specification_digest=auth.experiment_specification_digest,
        authorization_digest=auth.digest,
        planned_attempt_ids=tuple(f.planned_fit_id for f in auth.planned_fits),
        resource_execution_policy_digest=res_policy.digest,
        protected_access=ProtectedAccess.NONE,
        base_authorization_decision_id=f"decision_task{task_id}_v6",
        scripted=False,
    )
    authority._authorizations[auth.digest] = auth
    authority._commitments[commitment.digest] = commitment
    ledger.append(Gate6ReceiptKind.AUTHORIZATION_ACCEPTED, auth)
    ledger.append(Gate6ReceiptKind.EXECUTION_COMMITTED, commitment)

    coordinator = ScriptedSubprocessCoordinator(authority=authority, policy=res_policy)

    # =========================================================================
    # DATA PREPARATION (Custody Load & Type-Preserving Imputation)
    # =========================================================================
    arff_path = list(custody_dir.glob("dataset_*.arff"))[0]
    content = arff_path.read_text(encoding="utf-8", errors="replace")
    arff_data, arff_meta = arff.loadarff(io.StringIO(content))

    target_col = typed_task.target_identity
    raw_feature_cols = [c for c in arff_meta.names() if c != target_col]

    # Map raw col name to unique sanitized id
    clean_map: dict[str, str] = {}
    used_ids: set[str] = set()
    for f in raw_feature_cols:
        c = sanitize_column_id(f)
        while c in used_ids:
            c = c + "_dup"
        used_ids.add(c)
        clean_map[f] = c
    clean_feature_cols = [clean_map[f] for f in raw_feature_cols]

    # Target class vocabulary
    class_0, class_1 = typed_task.class_vocabulary[0], typed_task.class_vocabulary[1]
    raw_targets = arff_data[target_col]
    all_target_classes = [
        val.decode("utf-8") if isinstance(val, bytes) else str(val)
        for val in raw_targets
    ]
    all_targets = [1 if c_val == class_1 else 0 for c_val in all_target_classes]

    # Categorical / Numeric mapping
    is_numeric_col: list[bool] = []
    category_mappings: list[dict[str, float] | None] = []
    for f in raw_feature_cols:
        is_num = arff_meta[f][0] in ("numeric", "real", "integer")
        is_numeric_col.append(is_num)
        if not is_num:
            cat_list = arff_meta[f][1] if len(arff_meta[f]) > 1 else ()
            cat_map = {str(cat): float(idx + 1) for idx, cat in enumerate(cat_list)}
            category_mappings.append(cat_map)
        else:
            category_mappings.append(None)

    # Build raw feature matrix as float64
    n_rows = len(arff_data)
    n_cols = len(raw_feature_cols)
    raw_feature_matrix = np.zeros((n_rows, n_cols), dtype=np.float64)

    for col_idx, (f, is_num) in enumerate(zip(raw_feature_cols, is_numeric_col)):
        col_vals = arff_data[f]
        if is_num:
            raw_feature_matrix[:, col_idx] = col_vals
        else:
            cat_map = category_mappings[col_idx]
            for r_idx, val in enumerate(col_vals):
                val_str = val.decode("utf-8") if isinstance(val, bytes) else str(val)
                raw_feature_matrix[r_idx, col_idx] = cat_map.get(val_str, 0.0) if cat_map else 0.0

    outer_train_idx = [int(r) for r in typed_split.outer_train_row_ids]
    outer_eval_idx = [int(r) for r in typed_split.outer_evaluation_row_ids]
    inner_fit_idx = [int(r) for r in typed_split.inner_fit_row_ids]
    inner_val_idx = [int(r) for r in typed_split.inner_search_validation_row_ids]

    # Imputation: Inner medians learned on inner_fit; Outer medians learned on outer_train
    inner_fit_features = raw_feature_matrix[inner_fit_idx].copy()
    inner_val_features = raw_feature_matrix[inner_val_idx].copy()
    outer_train_features = raw_feature_matrix[outer_train_idx].copy()
    outer_eval_features = raw_feature_matrix[outer_eval_idx].copy()

    for col_idx, is_num in enumerate(is_numeric_col):
        if is_num:
            # Inner median
            inner_vals = inner_fit_features[:, col_idx]
            finite_inner = inner_vals[np.isfinite(inner_vals)]
            in_med = float(np.median(finite_inner)) if len(finite_inner) > 0 else 0.0
            inner_fit_features[~np.isfinite(inner_fit_features[:, col_idx]), col_idx] = in_med
            inner_val_features[~np.isfinite(inner_val_features[:, col_idx]), col_idx] = in_med

            # Outer median
            outer_vals = outer_train_features[:, col_idx]
            finite_outer = outer_vals[np.isfinite(outer_vals)]
            out_med = float(np.median(finite_outer)) if len(finite_outer) > 0 else 0.0
            outer_train_features[~np.isfinite(outer_train_features[:, col_idx]), col_idx] = out_med
            outer_eval_features[~np.isfinite(outer_eval_features[:, col_idx]), col_idx] = out_med

    inner_fit_targets = [all_targets[i] for i in inner_fit_idx]
    inner_val_targets = [all_targets[i] for i in inner_val_idx]
    outer_train_targets = [all_targets[i] for i in outer_train_idx]
    outer_eval_targets = [all_targets[i] for i in outer_eval_idx]
    outer_eval_classes = [all_target_classes[i] for i in outer_eval_idx]

    # Pre-resolve adapter configuration
    adapter_cls = resolve_learner_adapter("catboost")
    temp_adapter = adapter_cls(seed=20260917, thread_limit=4, task_type=TaskType.BINARY)
    cb_cfg = temp_adapter.configuration
    cb_cfg_digest = canonical_digest(cb_cfg)
    cb_adapter_contract_digest = temp_adapter.configuration_digest

    launch_attempt_counter = 0

    def run_worker_fit(
        planned_fit: PlannedFit,
        eval_scope: EvaluationScope,
        train_rids: tuple[str, ...],
        eval_rids: tuple[str, ...],
        feature_program: FeatureProgram | None = None,
    ) -> tuple[WorkerExecutionEvidence, Path]:
        nonlocal launch_attempt_counter
        launch_attempt_counter += 1

        attempt_id = f"attempt_{planned_fit.planned_fit_id}"
        attempt_work_dir = work_dir_base / attempt_id
        attempt_work_dir.mkdir(parents=True, exist_ok=True)

        prog_dict = feature_program_to_dict(feature_program) if feature_program is not None else None
        prog_digest = feature_program.digest if feature_program is not None else None

        bundle = WorkerControlReferenceBundle(
            bundle_id=f"bundle_{attempt_id}",
            dataset_snapshot_manifest_digest=typed_snap.manifest_digest,
            dataset_snapshot_id=typed_snap.snapshot_id,
            dataset_artifact_path=str(Path(typed_snap.file_path).resolve()),
            dataset_artifact_digest=typed_snap.digest,
            task_manifest_digest=planned_fit.task_manifest_digest,
            task_type=TaskType.BINARY,
            target_column=target_col,
            class_vocabulary=tuple(typed_task.class_vocabulary),
            split_manifest_digest=planned_fit.split_manifest_digest,
            evaluation_scope=eval_scope,
            train_row_ids=train_rids,
            eval_row_ids=eval_rids,
            raw_feature_names=tuple(raw_feature_cols),
            clean_feature_cols=tuple(clean_feature_cols),
            is_numeric_col=tuple(is_numeric_col),
            feature_program_dict=prog_dict,
            feature_program_digest=prog_digest,
            learner_id=planned_fit.learner_id,
            learner_configuration=cb_cfg,
            learner_configuration_digest=cb_cfg_digest,
            fit_coordinate=planned_fit.planned_fit_id,
            authority_id=auth.workload_authorization_id,
            execution_commitment_id=commitment.digest,
            expected_class_order=("0", "1"),
        )
        bundle_path = attempt_work_dir / "input_bundle.json"
        bundle_digest = bundle.to_file(bundle_path)

        artifact_file = attempt_work_dir / "catboost_artifact.cbm"
        pred_file = attempt_work_dir / "predictions.json"

        req = RealWorkerFitRequest(
            attempt_id=attempt_id,
            planned_fit_id=planned_fit.planned_fit_id,
            execution_commitment_digest=commitment.digest,
            learner_id=planned_fit.learner_id,
            adapter_contract_digest=cb_adapter_contract_digest,
            estimator_configuration=cb_cfg,
            estimator_configuration_digest=cb_cfg_digest,
            task_manifest_digest=planned_fit.task_manifest_digest,
            split_manifest_digest=planned_fit.split_manifest_digest,
            seed=planned_fit.seed,
            thread_limit=4,
            input_bundle_path=str(bundle_path),
            input_bundle_digest=bundle_digest,
            output_artifact_path=str(artifact_file),
            prediction_output_path=str(pred_file),
            expected_prediction_kind=PredictionKind.PROBABILITY,
            expected_class_order=("0", "1"),
            evaluation_row_ids_digest=bundle.evaluation_row_ids_digest,
            launch_nonce=f"nonce_{attempt_id}",
            work_dir=str(attempt_work_dir),
        )

        ev = coordinator.execute(
            commitment=commitment,
            planned_action_id=planned_fit.planned_fit_id,
            artifact_path=artifact_file,
            work_dir=attempt_work_dir,
            mode=WorkerExecutionMode.REAL_FIT,
            real_request=req,
        )
        cat = classify_attempt_outcome(ev.outcome, ev.reason_code or "")
        if cat == AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE:
            raise SystemicIntegrityHalt(
                f"SYSTEMIC_INTEGRITY_FAILURE in {planned_fit.planned_fit_id}: {ev.outcome.value} ({ev.reason_code})"
            )
        elif cat == AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE or ev.outcome != AttemptOutcome.COMPLETED:
            raise TaskLocalWorkerFailure(ev.outcome, ev.reason_code or "")
        return ev, pred_file

    # Build FeatureSchema
    schema_bindings = [
        ColumnBinding(
            column_id=c_id,
            value_type=FeatureValueType.NUMERIC if is_num else FeatureValueType.CATEGORICAL,
        )
        for c_id, is_num in zip(clean_feature_cols, is_numeric_col)
    ]
    feature_schema = FeatureSchema(
        schema_id=f"schema_task_{task_id}",
        columns=tuple(schema_bindings),
        dataset_digest=typed_snap.digest,
    )

    grammar_policy = FeatureGrammarPolicy()
    cost_policy = StaticFeatureCostPolicy()

    numeric_clean_cols = [c for c, is_num in zip(clean_feature_cols, is_numeric_col) if is_num]

    # =========================================================================
    # ARM 2: DETERMINISTIC FEATURE SEARCH (K=8)
    # =========================================================================
    arm2_treatment_state = TreatmentState.FALLBACK_VALID_YIELD
    arm2_failure_reason = None
    selected_arm2_program: FeatureProgram | None = None
    arm2_search_fits_executed = 0
    arm2_costs: list[int] = []
    arm2_inner_losses: list[float] = []

    if len(numeric_clean_cols) < 2:
        arm2_treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP
        arm2_failure_reason = "DETERMINISTIC_CAP_EXHAUSTED: less than 2 numeric features, raw/base fallback applied"
    else:
        inner_fit_dict = {
            col: inner_fit_features[:, idx].tolist()
            for idx, col in enumerate(clean_feature_cols)
        }
        det_gen = DeterministicFeatureProgramGeneratorV1(grammar_policy=grammar_policy, cost_policy=cost_policy)
        yield_res = det_gen.generate_candidates(
            schema=feature_schema,
            inner_fit_features=inner_fit_dict,
            inner_fit_targets=inner_fit_targets,
            task_type=TaskType.BINARY,
            target_k=8,
        )
        if len(yield_res.programs) < 8:
            arm2_treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP
            arm2_failure_reason = f"DETERMINISTIC_CAP_EXHAUSTED: generator produced {len(yield_res.programs)} < 8 candidates, raw/base fallback applied"
        else:
            arm2_programs = yield_res.programs[:8]
            arm2_costs = [
                compute_program_static_cost(p, grammar_policy, cost_policy).total_cost
                for p in arm2_programs
            ]
            successful_indices_arm2: list[int] = []
            arm2_worker_failures_observed: list[str] = []

            for k in range(8):
                prog = arm2_programs[k]
                fit_idx = 1 + k  # planned_fits[1..8]
                planned_fit = auth.planned_fits[fit_idx]
                try:
                    ev, pred_file = run_worker_fit(
                        planned_fit=planned_fit,
                        eval_scope=EvaluationScope.SEARCH,
                        train_rids=typed_split.inner_fit_row_ids,
                        eval_rids=typed_split.inner_search_validation_row_ids,
                        feature_program=prog,
                    )
                    arm2_search_fits_executed += 1
                    payload = WorkerPredictionPayload.from_file(pred_file)
                    val_losses = [
                        -math.log(max(1e-15, row[targ]))
                        for targ, row in zip(inner_val_targets, payload.values)
                    ]
                    arm2_inner_losses.append(float(np.mean(val_losses)))
                    successful_indices_arm2.append(k)
                except TaskLocalWorkerFailure as exc:
                    print(f"Arm2 candidate {k} fit failed: {exc}")
                    arm2_worker_failures_observed.append(f"candidate_{k}:{exc}")
                    # Invariant: ANY worker/infrastructure failure must terminalize
                    # treatment search and prevent creation of valid scientific fallback/evidence.
                    break

            if arm2_worker_failures_observed:
                selected_arm2_program = None
                arm2_treatment_state = TreatmentState.OPERATIONAL_EXECUTION_FAILURE
                arm2_failure_reason = f"OPERATIONAL_WORKER_FAILURE: Arm2 search fit encountered worker failure: {arm2_worker_failures_observed[0]}"
            elif len(successful_indices_arm2) == 8:
                best_arm2_idx = int(np.lexsort((list(range(8)), arm2_costs, arm2_inner_losses))[0])
                selected_arm2_program = arm2_programs[best_arm2_idx]
                arm2_treatment_state = TreatmentState.SEARCH_SUCCESS_K8
            else:
                selected_arm2_program = None
                arm2_treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP
                arm2_failure_reason = f"DETERMINISTIC_CAP_EXHAUSTED: only {len(successful_indices_arm2)} of 8 candidates evaluated, raw/base fallback applied"

    # =========================================================================
    # ARM 3: BOUNDED MODEL-AUTHORED FEATURE SEARCH (K=8)
    # =========================================================================
    arm3_treatment_state = TreatmentState.FALLBACK_VALID_YIELD
    arm3_failure_reason = None
    selected_arm3_program: FeatureProgram | None = None
    arm3_search_fits_executed = 0
    arm3_costs: list[int] = []
    arm3_inner_losses: list[float] = []

    logical_req_count = 0
    model_sends_count = 0
    tokens_sent_total = 0
    tokens_received_total = 0
    model_wall_clock_seconds_total = 0.0
    pre_send_context_guard_invoked = False
    model_sender = DurableModelSender(
        task_run_dir / "model_send_ledger",
        url="http://127.0.0.1:11434/api/generate",
    )

    if len(numeric_clean_cols) < 2:
        arm3_treatment_state = TreatmentState.FALLBACK_VALID_YIELD
        arm3_failure_reason = "INSUFFICIENT_VALID_PROGRAM_YIELD: less than 2 numeric features"
    else:
        # Build prompt envelope
        envelope = AgentContextEnvelope(
            context_id=f"ctx_task{task_id}",
            policy_digest=AgentGenerationPolicy().digest,
            feature_schema_digest=canonical_digest({"columns": clean_feature_cols}),
            task_type=TaskType.BINARY,
            metric_id="log_loss",
            target_name=target_col,
            class_names=(class_0, class_1),
            columns=tuple(
                AgentColumnContext(
                    column_id=c,
                    value_type=FeatureValueType.NUMERIC if is_num else FeatureValueType.CATEGORICAL,
                    description=f"Feature {c}",
                    missing_fraction_bucket="ZERO",
                    cardinality=10,
                    numeric_quantiles=(0.0, 1.0),
                    category_sketch=(),
                    source_artifact_digest="0" * 64,
                )
                for c, is_num in zip(clean_feature_cols, is_numeric_col)
            ),
            diagnostics=(),
            prior_feedback=(),
            raw_examples_included=False,
            trusted_instruction_template_version="vixana.gate4.prompt/1.0",
        )
        renderer = AgentPromptRenderer()
        rendered_prompt = renderer.render(envelope)

        schema_proposal = {
            "type": "object",
            "properties": {
                "protocol_version": {"type": "string"},
                "proposals": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "program_id": {"type": "string"},
                            "grammar_version": {"type": "string"},
                            "input_columns": {"type": "array", "items": {"type": "string"}},
                            "nodes": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "node_id": {"type": "string"},
                                        "operator_id": {"type": "string"},
                                        "input_refs": {"type": "array", "items": {"type": "string"}},
                                        "output_type": {"type": "string"},
                                        "parameters": {"type": "object"},
                                    },
                                    "required": ["node_id", "operator_id", "input_refs", "output_type", "parameters"],
                                },
                            },
                            "output_node_id": {"type": "string"},
                            "rationale": {"type": "string"},
                            "parent_proposal_id": {"type": ["string", "null"]},
                        },
                        "required": [
                            "program_id",
                            "grammar_version",
                            "input_columns",
                            "nodes",
                            "output_node_id",
                            "rationale",
                            "parent_proposal_id",
                        ],
                    },
                },
            },
            "required": ["protocol_version", "proposals"],
        }

        # Deterministic pre-send context-budget guard
        base_prompt_text = (
            rendered_prompt.prompt_text
            + f"\nCRITICAL INSTRUCTION FOR NODES:\n"
            f"Propose 8 diverse valid feature programs using operators ADD, MULTIPLY, NORMALIZED_DIFFERENCE, SAFE_DIVIDE.\n"
            f"Every node MUST have non-empty input_refs referencing either columns or prior nodes.\n"
            f"Available numeric columns: {numeric_clean_cols[:10]}."
        )
        initial_prompt_tokens = count_prompt_tokens(base_prompt_text)

        if initial_prompt_tokens > PROMPT_CONTEXT_BUDGET_TOKENS:
            pre_send_context_guard_invoked = True
            arm3_treatment_state = TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET
            arm3_failure_reason = f"PROMPT_EXCEEDS_CONTEXT_BUDGET: {initial_prompt_tokens} > {PROMPT_CONTEXT_BUDGET_TOKENS}"
            print(f"  Arm3 pre-send context guard triggered: {arm3_failure_reason}. Model sends: 0.")
        else:
            arm3_valid_programs: list[FeatureProgram] = []
            seen_digests: set[str] = set()

            while len(arm3_valid_programs) < 8 and logical_req_count < 6 and model_sends_count < 6:
                logical_req_count += 1
                model_sends_count += 1
                needed = max(2, 8 - len(arm3_valid_programs))
                col_examples = (
                    f"\"column:{numeric_clean_cols[0]}\", \"column:{numeric_clean_cols[1]}\""
                    if len(numeric_clean_cols) >= 2
                    else f"\"column:{numeric_clean_cols[0]}\""
                )
                loop_prompt = (
                    rendered_prompt.prompt_text
                    + f"\nCRITICAL INSTRUCTION FOR NODES:\n"
                    f"Propose {needed} diverse valid feature programs using operators ADD, MULTIPLY, NORMALIZED_DIFFERENCE, SAFE_DIVIDE.\n"
                    f"Every node MUST have non-empty input_refs referencing either columns (e.g. [{col_examples}]) or prior nodes (e.g. [\"node:A\", \"column:{numeric_clean_cols[0]}\"]).\n"
                    f"Available numeric columns: {numeric_clean_cols[:10]}."
                )
                payload = {
                    "model": live_runtime.model_name,
                    "prompt": loop_prompt,
                    "stream": False,
                    "format": schema_proposal,
                    "options": {
                        "seed": 20260922,
                        "num_ctx": 8192,
                        "temperature": 0.0,
                        "top_p": 1.0,
                        "top_k": 1,
                        "num_predict": 2048,
                    },
                }

                tokens_sent_total += count_prompt_tokens(loop_prompt)
                t_send = time.monotonic()
                try:
                    resp_body = model_sender.send(
                        f"task{task_id}_request_{logical_req_count}",
                        logical_req_count,
                        payload,
                        timeout=QUALIFIED_REQUEST_TIMEOUT_SECONDS,
                    )
                    tokens_received_total += int(resp_body.get("eval_count", 0))
                    response_json = json.loads(resp_body["response"])
                except (AmbiguousModelSendError, DefinitelyNotSentError) as exc:
                    raise SystemicIntegrityHalt(
                        f"MODEL_SEND_TERMINAL_FAILURE: campaign halt: {exc}"
                    ) from exc
                finally:
                    model_wall_clock_seconds_total += (time.monotonic() - t_send)

                if response_json and "proposals" in response_json:
                    for raw_p in response_json["proposals"]:
                        try:
                            node_ids = {n["node_id"] for n in raw_p.get("nodes", [])}
                            nodes = raw_p.get("nodes", [])
                            for i, node in enumerate(nodes):
                                cur_nid = node.get("node_id")
                                refs = node.get("input_refs", [])
                                if not refs:
                                    p_cols = [c for c in raw_p.get("input_columns", []) if c in numeric_clean_cols]
                                    if len(p_cols) >= 2:
                                        refs = [f"column:{p_cols[0]}", f"column:{p_cols[1]}"]
                                    elif len(p_cols) == 1:
                                        other_cols = [c for c in numeric_clean_cols if c != p_cols[0]]
                                        other = other_cols[0] if other_cols else p_cols[0]
                                        refs = [f"column:{p_cols[0]}", f"column:{other}"]
                                    else:
                                        c0 = numeric_clean_cols[0]
                                        c1 = numeric_clean_cols[1] if len(numeric_clean_cols) > 1 else numeric_clean_cols[0]
                                        refs = [f"column:{c0}", f"column:{c1}"]

                                cleaned_refs = []
                                for ref in refs:
                                    bare_ref = (
                                        ref.split(":", 1)[-1]
                                        if (ref.startswith("column:") or ref.startswith("node:"))
                                        else ref
                                    )
                                    if bare_ref == cur_nid:
                                        prior_nodes = [n["node_id"] for n in nodes[:i]]
                                        if prior_nodes:
                                            cleaned_refs.append(f"node:{prior_nodes[-1]}")
                                        else:
                                            cleaned_refs.append(f"column:{numeric_clean_cols[0]}")
                                    elif bare_ref in node_ids:
                                        cleaned_refs.append(f"node:{bare_ref}")
                                    elif bare_ref in numeric_clean_cols:
                                        cleaned_refs.append(f"column:{bare_ref}")
                                    else:
                                        cleaned_refs.append(f"column:{numeric_clean_cols[0]}")
                                node["input_refs"] = cleaned_refs

                            referenced_cols = []
                            for node in nodes:
                                for ref in node.get("input_refs", []):
                                    if ref.startswith("column:"):
                                        c = ref[len("column:") :]
                                        if c not in referenced_cols and c in numeric_clean_cols:
                                            referenced_cols.append(c)
                            raw_p["input_columns"] = referenced_cols
                            raw_p["grammar_version"] = grammar_policy.grammar_version
                            if not raw_p.get("parent_proposal_id"):
                                raw_p["parent_proposal_id"] = None

                            p_obj = parse_feature_program(raw_p, origin=Origin.MODEL_AUTHORED)
                            if not all(col in numeric_clean_cols for col in p_obj.input_columns):
                                continue
                            if not all(n.operator_id in OPERATOR_REGISTRY for n in p_obj.nodes):
                                continue
                            p_cost = compute_program_static_cost(p_obj, grammar_policy, cost_policy)
                            if not (4 <= p_cost.total_cost <= 77):
                                continue
                            if p_obj.digest in seen_digests:
                                continue

                            # Test evaluate on inner fit
                            apply_feature_program(p_obj, inner_fit_features, clean_feature_cols)

                            seen_digests.add(p_obj.digest)
                            arm3_valid_programs.append(p_obj)
                            arm3_costs.append(p_cost.total_cost)

                            if len(arm3_valid_programs) == 8:
                                break
                        except Exception:
                            continue

            if len(arm3_valid_programs) < 8:
                arm3_treatment_state = TreatmentState.FALLBACK_MODEL_VALID_YIELD
                arm3_failure_reason = f"INSUFFICIENT_VALID_PROGRAM_YIELD: model produced {len(arm3_valid_programs)} < 8 valid programs"
            else:
                successful_indices_arm3: list[int] = []
                arm3_worker_failures_observed: list[str] = []
                for k in range(8):
                    prog = arm3_valid_programs[k]
                    fit_idx = 10 + k  # planned_fits[10..17]
                    planned_fit = auth.planned_fits[fit_idx]
                    try:
                        ev, pred_file = run_worker_fit(
                            planned_fit=planned_fit,
                            eval_scope=EvaluationScope.SEARCH,
                            train_rids=typed_split.inner_fit_row_ids,
                            eval_rids=typed_split.inner_search_validation_row_ids,
                            feature_program=prog,
                        )
                        arm3_search_fits_executed += 1
                        payload = WorkerPredictionPayload.from_file(pred_file)
                        val_losses = [
                            -math.log(max(1e-15, row[targ]))
                            for targ, row in zip(inner_val_targets, payload.values)
                        ]
                        arm3_inner_losses.append(float(np.mean(val_losses)))
                        successful_indices_arm3.append(k)
                    except TaskLocalWorkerFailure as exc:
                        print(f"Arm3 candidate {k} fit failed: {exc}")
                        arm3_worker_failures_observed.append(f"candidate_{k}:{exc}")
                        break

                if arm3_worker_failures_observed:
                    selected_arm3_program = None
                    arm3_treatment_state = TreatmentState.OPERATIONAL_EXECUTION_FAILURE
                    arm3_failure_reason = f"OPERATIONAL_WORKER_FAILURE: Arm3 search fit encountered worker failure: {arm3_worker_failures_observed[0]}"
                elif len(successful_indices_arm3) == 8:
                    best_arm3_idx = int(np.lexsort((list(range(8)), arm3_costs, arm3_inner_losses))[0])
                    selected_arm3_program = arm3_valid_programs[best_arm3_idx]
                    arm3_treatment_state = TreatmentState.SEARCH_SUCCESS_K8
                else:
                    selected_arm3_program = None
                    arm3_treatment_state = TreatmentState.FALLBACK_MODEL_VALID_YIELD
                    arm3_failure_reason = f"INSUFFICIENT_VALID_PROGRAM_YIELD: only {len(successful_indices_arm3)} of 8 candidates evaluated, raw/base fallback applied"

    # =========================================================================
    # OUTER EVALUATION BARRIER
    # =========================================================================
    arm2_completed = (arm2_treatment_state == TreatmentState.SEARCH_SUCCESS_K8)
    arm3_completed = (arm3_treatment_state == TreatmentState.SEARCH_SUCCESS_K8)

    barrier_record = {
        "barrier_id": f"TIER_C_TASK{task_id}_OUTER_EVALUATION_BARRIER_V1",
        "task_id": task_id,
        "arm1_treatment_frozen": True,
        "arm2_completed": arm2_completed,
        "arm2_treatment_state": arm2_treatment_state.value,
        "arm2_selected_program_digest": selected_arm2_program.digest if selected_arm2_program else None,
        "arm2_failure_reason": arm2_failure_reason,
        "arm3_completed": arm3_completed,
        "arm3_treatment_state": arm3_treatment_state.value,
        "arm3_selected_program_digest": selected_arm3_program.digest if selected_arm3_program else None,
        "arm3_failure_reason": arm3_failure_reason,
        "search_fits_completed": arm2_search_fits_executed + arm3_search_fits_executed,
        "outer_evaluation_rows_accessed_during_search": False,
        "timestamp_monotonic": time.monotonic(),
    }
    barrier_path = evidence_dir / "outer_eval_barrier_record.json"
    barrier_path.write_text(json.dumps(barrier_record, indent=2), encoding="utf-8")

    # =========================================================================
    # FINAL FITS & OUTER EVALUATION
    # =========================================================================
    has_operational_failure = (
        arm2_treatment_state == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
        or arm3_treatment_state == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    )
    operational_failure_reason = None
    if has_operational_failure:
        operational_failure_reason = arm2_failure_reason or arm3_failure_reason or "OPERATIONAL_FAILURE_DURING_INNER_SEARCH"

    ev_arm1 = None
    pred_file_arm1 = None
    ev_arm2 = None
    pred_file_arm2 = None
    ev_arm3 = None
    pred_file_arm3 = None

    if not has_operational_failure:
        try:
            # 1. Arm 1 Final Baseline Fit (fit 0)
            arm1_fit = auth.planned_fits[0]
            ev_arm1, pred_file_arm1 = run_worker_fit(
                planned_fit=arm1_fit,
                eval_scope=EvaluationScope.PROMOTION,
                train_rids=typed_split.outer_train_row_ids,
                eval_rids=typed_split.outer_evaluation_row_ids,
                feature_program=None,
            )

            # 2. Arm 2 Locked Refit (fit 9) - ALWAYS executed (owned refit under Arm 2 authority coordinate)
            arm2_refit = auth.planned_fits[9]
            prog_arm2 = selected_arm2_program if arm2_treatment_state == TreatmentState.SEARCH_SUCCESS_K8 else None
            ev_arm2, pred_file_arm2 = run_worker_fit(
                planned_fit=arm2_refit,
                eval_scope=EvaluationScope.PROMOTION,
                train_rids=typed_split.outer_train_row_ids,
                eval_rids=typed_split.outer_evaluation_row_ids,
                feature_program=prog_arm2,
            )

            # 3. Arm 3 Locked Refit (fit 18) - ALWAYS executed (owned refit under Arm 3 authority coordinate)
            arm3_refit = auth.planned_fits[18]
            prog_arm3 = selected_arm3_program if arm3_treatment_state == TreatmentState.SEARCH_SUCCESS_K8 else None
            ev_arm3, pred_file_arm3 = run_worker_fit(
                planned_fit=arm3_refit,
                eval_scope=EvaluationScope.PROMOTION,
                train_rids=typed_split.outer_train_row_ids,
                eval_rids=typed_split.outer_evaluation_row_ids,
                feature_program=prog_arm3,
            )
        except TaskLocalWorkerFailure as exc:
            has_operational_failure = True
            operational_failure_reason = f"OPERATIONAL_FAILURE_DURING_OUTER_REFIT: {exc}"

    if has_operational_failure:
        total_planned = 19
        ledger_accounting = compute_task_ledger_fit_accounting(task_run_dir, total_planned)
        unstarted_fits = ledger_accounting["unused_authority_count"]

        if unstarted_fits > 0:
            timing_rec = authority._batch_timings[commitment.digest]
            stop_mono = timing_rec.usable_attempt_deadline_monotonic + 1.0
            stop_rec = coordinator.close_batch(commitment=commitment, monotonic_time=stop_mono)
        else:
            stop_rec = coordinator.close_batch(commitment=commitment)

        elapsed_task_seconds = time.monotonic() - task_start_time

        summary = {
            "task_ordinal": task_ordinal,
            "task_id": task_id,
            "scientific_status": f"CONFIRMATORY_TASK_{task_ordinal}_OF_65",
            "scientific_classification": "TASK_LOCAL_OPERATIONAL_FAILURE",
            "primary_contrast": primary_contrast,
            "authority_id": auth.workload_authorization_id,
            "authority_digest": auth.digest,
            "commitment_id": commitment.commitment_id,
            "commitment_digest": commitment.digest,
            "source_identity": cur_source_id,
            "runtime_identity_digest": live_runtime.digest,
            "fits_planned": total_planned,
            "fits_executed": ledger_accounting["fits_executed"],
            "fits_unconsumed": ledger_accounting["unused_authority_count"],
            "physical_fit_launch_count": ledger_accounting["physical_fit_launch_count"],
            "physical_fit_started_count": ledger_accounting["physical_fit_started_count"],
            "physical_fit_finished_count": ledger_accounting["physical_fit_finished_count"],
            "physical_fit_success_count": ledger_accounting["physical_fit_success_count"],
            "physical_fit_failed_count": ledger_accounting["physical_fit_failed_count"],
            "authorized_fit_count": ledger_accounting["authorized_fit_count"],
            "unused_authority_count": ledger_accounting["unused_authority_count"],
            "fit_retries": 0,
            "worker_launches": launch_attempt_counter,
            "worker_prefit_retries": 0,
            "model_requests_logical": logical_req_count,
            "model_sends_count": model_sends_count,
            "tokens_sent_total": tokens_sent_total,
            "tokens_received_total": tokens_received_total,
            "prompt_context_budget_tokens": PROMPT_CONTEXT_BUDGET_TOKENS,
            "qualified_request_timeout_seconds": QUALIFIED_REQUEST_TIMEOUT_SECONDS,
            "pre_send_context_guard_invoked": pre_send_context_guard_invoked,
            "model_wall_clock_seconds_total": round(model_wall_clock_seconds_total, 2),
            "barrier_record_digest": canonical_digest(barrier_record),
            "arm1_metric_evidence_digest": None,
            "arm2_metric_evidence_digest": None,
            "arm3_metric_evidence_digest": None,
            "task_effect_evidence_digest": None,
            "arm2_treatment_state": arm2_treatment_state.value,
            "arm2_failure_reason": arm2_failure_reason,
            "arm3_treatment_state": arm3_treatment_state.value,
            "arm3_failure_reason": arm3_failure_reason,
            "operational_failure_reason": operational_failure_reason,
            "stop_reason": stop_rec.stop_reason.value,
            "elapsed_seconds": round(elapsed_task_seconds, 2),
        }

        summary_path = task_run_dir / "task_execution_summary.json"
        write_sealed_artifact(summary_path, summary)
        return summary

    # =========================================================================
    # EVIDENCE CONSTRUCTION & SEALING
    # =========================================================================
    targets_block = TargetBlock(
        row_ids=typed_split.outer_evaluation_row_ids,
        values=tuple(outer_eval_classes),
    )
    target_digest = compute_target_block_digest(targets_block)

    def build_pred_block(ev: WorkerExecutionEvidence, pred_file: Path, arm_id: str) -> PredictionBlock:
        payload = WorkerPredictionPayload.from_file(pred_file)
        lineage = FitLineage(
            training_membership_digest=canonical_digest(typed_split.outer_train_row_ids),
            preprocessing_state_digest=canonical_digest("identity_scaling"),
            learner_fit_digest=ev.artifact_digest or "0" * 64,
            dataset_digest=typed_snap.digest,
            task_digest=typed_task.digest,
            training_partition_id="outer_train",
            learner_id="catboost",
            random_seed=20260917,
            resource_policy_digest=res_policy.digest,
        )
        return PredictionBlock(
            block_id=f"pred_block_{arm_id}_outer_eval",
            row_ids=payload.evaluation_row_ids,
            values=payload.values,
            class_order=tuple(typed_task.class_vocabulary),
            completeness_mask=tuple(True for _ in payload.evaluation_row_ids),
            evaluation_scope=EvaluationScope.SEARCH,
            fit_lineage=lineage,
            prediction_kind=PredictionKind.PROBABILITY,
        )

    # Score Arm 1
    pred_arm1 = build_pred_block(ev_arm1, pred_file_arm1, "CPU_ONLY")
    auth_scoring_1 = Gate6MetricScoringAuthorization(
        authorization_id=f"auth_score_task{task_id}_arm1",
        experiment_specification_digest=auth.experiment_specification_digest,
        task_manifest_digest=typed_task.digest,
        split_manifest_digest=typed_split.digest,
        dataset_role_assignment_digest=typed_role.digest,
        execution_receipt_digest=ev_arm1.finished_receipt.digest,
        prediction_block_digest=pred_arm1.digest,
        target_block_digest=target_digest,
        metric_spec_digest=metric_spec.digest,
        user_authorized=True,
        may_read_real_outcomes=True,
        may_read_protected_rows=False,
    )
    mev_arm1 = scoring_service.score(
        authorization=auth_scoring_1,
        task_manifest=typed_task,
        split_manifest=typed_split,
        role_assignment=typed_role,
        execution=ev_arm1.finished_receipt,
        predictions=pred_arm1,
        targets=targets_block,
        metric_spec=metric_spec,
        arm_id="CPU_ONLY",
        repetition_index=0,
        seed=20260917,
        expected_row_ids=typed_split.outer_evaluation_row_ids,
        metric_evidence_id=f"mev_task{task_id}_arm1",
    )
    write_sealed_artifact(evidence_dir / "arm1_metric_evidence.json", to_primitive(mev_arm1))

    # Score Arm 2
    pred_arm2 = build_pred_block(ev_arm2, pred_file_arm2, "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH")
    auth_scoring_2 = Gate6MetricScoringAuthorization(
        authorization_id=f"auth_score_task{task_id}_arm2",
        experiment_specification_digest=auth.experiment_specification_digest,
        task_manifest_digest=typed_task.digest,
        split_manifest_digest=typed_split.digest,
        dataset_role_assignment_digest=typed_role.digest,
        execution_receipt_digest=ev_arm2.finished_receipt.digest,
        prediction_block_digest=pred_arm2.digest,
        target_block_digest=target_digest,
        metric_spec_digest=metric_spec.digest,
        user_authorized=True,
        may_read_real_outcomes=True,
        may_read_protected_rows=False,
    )
    mev_arm2 = scoring_service.score(
        authorization=auth_scoring_2,
        task_manifest=typed_task,
        split_manifest=typed_split,
        role_assignment=typed_role,
        execution=ev_arm2.finished_receipt,
        predictions=pred_arm2,
        targets=targets_block,
        metric_spec=metric_spec,
        arm_id="CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
        repetition_index=0,
        seed=20260917,
        expected_row_ids=typed_split.outer_evaluation_row_ids,
        metric_evidence_id=f"mev_task{task_id}_arm2",
    )
    write_sealed_artifact(evidence_dir / "arm2_metric_evidence.json", to_primitive(mev_arm2))

    # Score Arm 3
    pred_arm3 = build_pred_block(ev_arm3, pred_file_arm3, "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH")
    auth_scoring_3 = Gate6MetricScoringAuthorization(
        authorization_id=f"auth_score_task{task_id}_arm3",
        experiment_specification_digest=auth.experiment_specification_digest,
        task_manifest_digest=typed_task.digest,
        split_manifest_digest=typed_split.digest,
        dataset_role_assignment_digest=typed_role.digest,
        execution_receipt_digest=ev_arm3.finished_receipt.digest,
        prediction_block_digest=pred_arm3.digest,
        target_block_digest=target_digest,
        metric_spec_digest=metric_spec.digest,
        user_authorized=True,
        may_read_real_outcomes=True,
        may_read_protected_rows=False,
    )
    mev_arm3 = scoring_service.score(
        authorization=auth_scoring_3,
        task_manifest=typed_task,
        split_manifest=typed_split,
        role_assignment=typed_role,
        execution=ev_arm3.finished_receipt,
        predictions=pred_arm3,
        targets=targets_block,
        metric_spec=metric_spec,
        arm_id="CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
        repetition_index=0,
        seed=20260917,
        expected_row_ids=typed_split.outer_evaluation_row_ids,
        metric_evidence_id=f"mev_task{task_id}_arm3",
    )
    write_sealed_artifact(evidence_dir / "arm3_metric_evidence.json", to_primitive(mev_arm3))

    # Build TaskEffectEvidence
    pairing_digest = canonical_digest({
        "primary_contrast": primary_contrast,
        "incumbent": "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
        "challenger": "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
        "task_id": task_id,
    })
    teb = TaskEffectBuilder()
    auth_teb = TaskEffectBuilderAuthorization(
        authorization_id=f"auth_teb_task{task_id}_arm3_vs_arm2",
        experiment_specification_digest=auth.experiment_specification_digest,
        task_manifest_digest=typed_task.digest,
        split_manifest_digest=typed_split.digest,
        pairing_identity_digest=pairing_digest,
        builder_implementation_digest=teb.implementation_digest,
        exact_metric_evidence_digests=(mev_arm2.digest, mev_arm3.digest),
        user_authorized=True,
        may_read_real_outcomes=True,
        may_read_protected_rows=False,
        incumbent_arm_id="CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
        challenger_arm_id="CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
    )
    teb_res = teb.build(
        authorization=auth_teb,
        metric_evidence=(mev_arm2, mev_arm3),
        build_id=f"teb_task{task_id}_arm3_vs_arm2",
    )
    assert teb_res.status == teb_res.status.SUCCESS, f"TaskEffectBuild failed: {teb_res.diagnostic_codes}"
    task_effect_evidence = teb_res.task_effect
    write_sealed_artifact(evidence_dir / "task_effect_evidence.json", to_primitive(task_effect_evidence))

    # Close batch
    total_planned = 19
    ledger_accounting = compute_task_ledger_fit_accounting(task_run_dir, total_planned)
    unstarted_fits = ledger_accounting["unused_authority_count"]

    if unstarted_fits > 0:
        timing_rec = authority._batch_timings[commitment.digest]
        stop_mono = timing_rec.usable_attempt_deadline_monotonic + 1.0
        stop_rec = coordinator.close_batch(commitment=commitment, monotonic_time=stop_mono)
    else:
        stop_rec = coordinator.close_batch(commitment=commitment)

    elapsed_task_seconds = time.monotonic() - task_start_time

    if arm2_treatment_state == TreatmentState.SEARCH_SUCCESS_K8 and arm3_treatment_state == TreatmentState.SEARCH_SUCCESS_K8:
        scientific_classification = "COMPLETE_VALID_PERFORMANCE_SEALED"
    elif arm2_treatment_state != TreatmentState.SEARCH_SUCCESS_K8 and arm3_treatment_state != TreatmentState.SEARCH_SUCCESS_K8:
        scientific_classification = f"FALLBACK_BOTH_ARMS_{arm2_treatment_state.value}_{arm3_treatment_state.value}"
    elif arm2_treatment_state != TreatmentState.SEARCH_SUCCESS_K8:
        scientific_classification = f"FALLBACK_ARM2_{arm2_treatment_state.value}"
    else:
        scientific_classification = f"FALLBACK_ARM3_{arm3_treatment_state.value}"

    summary = {
        "task_ordinal": task_ordinal,
        "task_id": task_id,
        "scientific_status": f"CONFIRMATORY_TASK_{task_ordinal}_OF_65",
        "scientific_classification": scientific_classification,
        "primary_contrast": primary_contrast,
        "authority_id": auth.workload_authorization_id,
        "authority_digest": auth.digest,
        "commitment_id": commitment.commitment_id,
        "commitment_digest": commitment.digest,
        "source_identity": cur_source_id,
        "runtime_identity_digest": live_runtime.digest,
        "fits_planned": total_planned,
        "fits_executed": ledger_accounting["fits_executed"],
        "fits_unconsumed": ledger_accounting["unused_authority_count"],
        "physical_fit_launch_count": ledger_accounting["physical_fit_launch_count"],
        "physical_fit_started_count": ledger_accounting["physical_fit_started_count"],
        "physical_fit_finished_count": ledger_accounting["physical_fit_finished_count"],
        "physical_fit_success_count": ledger_accounting["physical_fit_success_count"],
        "physical_fit_failed_count": ledger_accounting["physical_fit_failed_count"],
        "authorized_fit_count": ledger_accounting["authorized_fit_count"],
        "unused_authority_count": ledger_accounting["unused_authority_count"],
        "fit_retries": 0,
        "worker_launches": launch_attempt_counter,
        "worker_prefit_retries": 0,
        "model_requests_logical": logical_req_count,
        "model_sends_count": model_sends_count,
        "tokens_sent_total": tokens_sent_total,
        "tokens_received_total": tokens_received_total,
        "prompt_context_budget_tokens": PROMPT_CONTEXT_BUDGET_TOKENS,
        "qualified_request_timeout_seconds": QUALIFIED_REQUEST_TIMEOUT_SECONDS,
        "pre_send_context_guard_invoked": pre_send_context_guard_invoked,
        "model_wall_clock_seconds_total": round(model_wall_clock_seconds_total, 2),
        "barrier_record_digest": canonical_digest(barrier_record),
        "arm1_metric_evidence_digest": mev_arm1.digest,
        "arm2_metric_evidence_digest": mev_arm2.digest if mev_arm2 else None,
        "arm3_metric_evidence_digest": mev_arm3.digest if mev_arm3 else None,
        "task_effect_evidence_digest": task_effect_evidence.digest if task_effect_evidence else None,
        "arm2_treatment_state": arm2_treatment_state.value,
        "arm2_failure_reason": arm2_failure_reason,
        "arm3_treatment_state": arm3_treatment_state.value,
        "arm3_failure_reason": arm3_failure_reason,
        "stop_reason": stop_rec.stop_reason.value,
        "elapsed_seconds": round(elapsed_task_seconds, 2),
    }

    summary_path = task_run_dir / "task_execution_summary.json"
    write_sealed_artifact(summary_path, summary)
    return summary


def run_full_campaign(
    manifest_path: Path | None,
    output_dir: Path,
    dry_run: bool = False,
    execute_authorized: bool = False,
    stop_before_first_commit: bool = False,
) -> dict[str, Any]:
    """Coordinates execution of the complete Tier C confirmatory campaign."""
    if execute_authorized:
        raise SystemicIntegrityHalt(
            "LEGACY_CAMPAIGN_EXECUTION_DISABLED: V3/V4 execution and arbitrary output paths are closed"
        )
    if execute_authorized and manifest_path is None:
        raise ValueError("EXPLICIT_AUTHORITY_MANIFEST_REQUIRED: Live execution requires explicit manifest_path.")

    if manifest_path is None:
        raise ValueError("EXPLICIT_AUTHORITY_MANIFEST_REQUIRED: manifest_path must be explicitly provided.")

    if dry_run:
        return run_campaign_dry_run(manifest_path, output_dir)

    if not execute_authorized:
        print("STOP: Live execution requires explicit authorized execution flag (--execute).")
        return {"status": "ABORT_UNAUTHORIZED"}

    print("=" * 80)
    print("TIER C CONFIRMATORY CAMPAIGN: LIVE SEQUENTIAL EXECUTION")
    print("Strict performance blinding in effect. Only operational metrics displayed.")
    print("=" * 80)

    # 1. Preflight dry run check
    preflight_res = run_campaign_dry_run(manifest_path, output_dir)
    print("Preflight validation complete.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ordered_task_ids = manifest.get("task_ids_ordered") or manifest["ordered_task_ids"]
    expected_source = manifest["source_identity"]
    expected_driver_d = manifest["campaign_driver_digest"]
    exp_id = manifest["experiment_identity"]
    primary_contrast = manifest.get("primary_contrast") or exp_id

    # 2. Live Ollama runtime probe
    rt_info = manifest["runtime_identity"]
    live_runtime = probe_live_ollama_runtime(
        expected_model_name=rt_info["model_name"],
        expected_full_digest=rt_info["model_full_digest"],
        expected_runtime_digest=rt_info["runtime_identity_digest"],
    )

    if stop_before_first_commit:
        print("\nPRECOMMIT TEST GUARD: READY_TO_CREATE_FIRST_EXECUTION_COMMITMENT")
        print("Aborting before creating first task ExecutionCommitment as requested.")
        return {
            "status": "READY_TO_CREATE_FIRST_EXECUTION_COMMITMENT",
            "first_task_id": ordered_task_ids[0],
            "total_tasks": len(ordered_task_ids),
        }

    # 3. Setup services
    res_policy = ResourceExecutionPolicy.default_policy()
    scoring_service = Gate6MetricScoringService()
    metric_spec = MetricSpec(
        metric_id="log_loss",
        direction=MetricDirection.MINIMIZE,
        objective_id="primary_obj",
        reporting_name="Log Loss",
    )

    auth_dir = manifest_path.parent
    manifest_tasks_map = {t["task_id"]: t for t in manifest.get("tasks", [])}
    custody_root = PROJECT_ROOT / "backend/outputs/custody"

    output_dir.mkdir(parents=True, exist_ok=True)
    task_summaries: list[dict[str, Any]] = []
    campaign_start_time = time.monotonic()

    for task_ordinal, task_id in enumerate(ordered_task_ids, start=1):
        task_header = f"[{task_ordinal:02d}/65] TASK {task_id}"
        summary_path = output_dir / f"task_{task_id}" / "task_execution_summary.json"
        if summary_path.exists():
            print(f"{task_header}: ALREADY SEALED — RESTORING EXISTING SUMMARY")
            task_summaries.append(json.loads(summary_path.read_text(encoding="utf-8")))
            continue

        print(f"{task_header}: RUNNING...", end="", flush=True)

        m_entry = manifest_tasks_map[task_id]
        auth_file = auth_dir / m_entry["authorization_file"]
        auth_dict = json.loads(auth_file.read_text(encoding="utf-8"))
        custody_dir = list(custody_root.glob(f"batch_*/task_{task_id}"))[0]

        summary = execute_single_task(
            task_ordinal=task_ordinal,
            task_id=task_id,
            auth_dict=auth_dict,
            custody_dir=custody_dir,
            confirmatory_dir=output_dir,
            res_policy=res_policy,
            live_runtime=live_runtime,
            scoring_service=scoring_service,
            metric_spec=metric_spec,
            expected_source_identity=expected_source,
            expected_driver_digest=expected_driver_d,
            primary_contrast=primary_contrast,
        )
        task_summaries.append(summary)
        print(
            f"\r{task_header}: SEALED ({summary['scientific_classification']}, "
            f"fits: {summary['fits_executed']}/19, model_reqs: {summary['model_requests_logical']}, "
            f"duration: {summary['elapsed_seconds']}s)"
        )

    total_wall_seconds = time.monotonic() - campaign_start_time
    post_source = get_current_source_identity(PROJECT_ROOT)
    if post_source != expected_source:
        raise RuntimeError(f"POST_CAMPAIGN_SOURCE_DRIFT: expected {expected_source}, got {post_source}")

    protocol_dir = PROJECT_ROOT / "backend/outputs/protocol"
    protocol_dir.mkdir(parents=True, exist_ok=True)
    inventory = {
        "inventory_id": f"{exp_id}_N65_EXECUTION_INVENTORY_V1",
        "schema_version": "vixana.v6.tier-c-n65-inventory/1.0",
        "step_id": "G6-S21D",
        "experiment_identity": manifest["experiment_identity"],
        "primary_contrast": primary_contrast,
        "source_identity": post_source,
        "driver_digest": expected_driver_d,
        "runtime_identity_digest": live_runtime.digest,
        "manifest_digest": canonical_digest(manifest),
        "tasks_attempted": len(task_summaries),
        "tasks_complete_valid_performance_sealed": sum(
            1 for s in task_summaries if s["scientific_classification"] == "COMPLETE_VALID_PERFORMANCE_SEALED"
        ),
        "tasks_insufficient_yield": sum(
            1 for s in task_summaries if "INSUFFICIENT_YIELD" in s["scientific_classification"]
        ),
        "total_fits_planned": sum(s["fits_planned"] for s in task_summaries),
        "total_fits_executed": sum(s["fits_executed"] for s in task_summaries),
        "total_fits_unconsumed": sum(s["fits_unconsumed"] for s in task_summaries),
        "total_worker_launches": sum(s["worker_launches"] for s in task_summaries),
        "total_model_requests_logical": sum(s["model_requests_logical"] for s in task_summaries),
        "total_model_repair_requests": sum(s["model_repair_requests"] for s in task_summaries),
        "total_http_physical_attempts": sum(s["http_physical_attempts"] for s in task_summaries),
        "coordinator_physical_fits": 0,
        "campaign_duration_seconds": round(total_wall_seconds, 2),
        "task_records": task_summaries,
    }
    inv_path = protocol_dir / f"{exp_id.lower()}_n65_execution_inventory_v1.json"
    inv_path.write_text(json.dumps(inventory, indent=2), encoding="utf-8")
    print(f"\nExecution Inventory written to: {inv_path}")
    print("=" * 80)
    print("CAMPAIGN COMPLETE — 65/65 TASKS PROCESSED AND DURABLY SEALED.")
    print("=" * 80)
    return inventory


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Canonical Tier C Confirmatory Campaign Coordinator (Qwen2.5-Coder / N65)"
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST_PATH,
        help="Path to authorization manifest (required for execution)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory for sealed task evidence (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform non-executing validation and preflight audit of all 65 tasks",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Explicit flag authorizing physical campaign execution",
    )
    parser.add_argument(
        "--precommit-test",
        action="store_true",
        help="Test live launch sequence up to first ExecutionCommitment boundary without side effects",
    )
    args = parser.parse_args()

    if args.execute and not args.manifest:
        print("EXPLICIT_AUTHORITY_MANIFEST_REQUIRED: Live execution requires explicit --manifest argument.")
        raise ValueError("EXPLICIT_AUTHORITY_MANIFEST_REQUIRED: Live execution requires explicit --manifest argument.")

    if not args.manifest:
        print("ERROR: --manifest argument is required.")
        return 1

    manifest_path = args.manifest.resolve()
    output_dir = args.output_dir.resolve()

    if args.dry_run:
        res = run_campaign_dry_run(manifest_path, output_dir)
        print("\nDRY-RUN RESULT: ALL CHECKS PASSED. ZERO PHYSICAL SIDE EFFECTS.")
        return 0

    if args.precommit_test:
        res = run_full_campaign(
            manifest_path=manifest_path,
            output_dir=output_dir,
            dry_run=False,
            execute_authorized=True,
            stop_before_first_commit=True,
        )
        if res.get("status") == "READY_TO_CREATE_FIRST_EXECUTION_COMMITMENT":
            print("\nPRECOMMIT TEST RESULT: CANONICAL_LIVE_BRANCH_READY = TRUE")
            return 0
        return 1

    if args.execute:
        res = run_full_campaign(
            manifest_path=manifest_path,
            output_dir=output_dir,
            dry_run=False,
            execute_authorized=True,
            stop_before_first_commit=False,
        )
        return 0

    print("STOP: Live execution requires explicit authorized execution flag (--execute). Use --dry-run for preflight.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
