from __future__ import annotations

import atexit
import asyncio
import json
import logging
import os
import subprocess
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any
from datetime import datetime

import joblib
import matplotlib
import mlflow
import pandas as pd
import requests
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from sklearn.preprocessing import LabelEncoder

matplotlib.use("Agg")
import matplotlib.pyplot as plt

try:
    import torch
except Exception:  # pragma: no cover
    torch = None

from .agents import build_estimator, compute_primary_metric
from .agents.adversarial_self_chat_skill import AdversarialSelfChatSkill
from .agents.data_profiler import DataProfiler
from .agents.data_quality_guard import DataQualityGuard
from .agents.ensemble_builder import EnsembleBuilder
from .agents.feature_engineer import FeatureEngineer
from .agents.hpo_searcher import HPOSearcher
from .agents.hypothesis_orchestrator import (
    CLASSIFICATION_MODELS as HYPOTHESIS_CLASSIFICATION_MODELS,
    PREPROCESSING_STRATEGIES,
    REGRESSION_MODELS as HYPOTHESIS_REGRESSION_MODELS,
    HypothesisOrchestrator,
)
from .agents.knowledge_registry import KnowledgeRegistry
from .agents.leakage_guard import LeakageGuard
from .agents.model_availability_guard import ModelAvailabilityGuard
from .agents.memory_recorder import MemoryRecorder
from .agents.plateau_awareness import PlateauAwareness
from .agents.quality_evaluator import QualityEvaluator
from .agents.report_writer import ReportWriter
from .agents.search_engine import SearchEngine
from .agents.sherlock_agent import SherlockAgent
from .agents.skill_injector import SkillInjector
from .agents.feature_hypothesis_engine import FeatureHypothesisEngine
from .agents.physics_math_agent import PhysicsMathAgent
from .agents.timeseries_engine import TimeSeriesEngine
from .agents.target_guard import TargetGuard
from .agents.training_engine import TrainingEngine
from .evaluation.baseline_suite import BaselineSuite
from .evaluation.threshold_optimizer import ThresholdOptimizer
from .brain import BrainV2Controller, BrainV2ControllerServices, BranchExecutor, BranchPlanner, ComplexityBrain, DataRouter, EvidenceLedger, UniversalProfiler
from .brain.governance_mode import governance_mode_label, resolve_governance_mode
from .brain.governance_summary import build_governance_summary
from .governance.custody import CustodyBoundary
from .feature_engineering.encoding_experiments import EncodingStrategyTournament
from .feature_engineering.feature_ablation import FeatureAblation
from .hypotheses.hypothesis_schema import MLHypothesis
from .hypotheses.hypothesis_store import HypothesisStore
from .hermes_integration import HermesAgentSidecar, HermesClient, HermesSupervisorReviewer, load_hermes_config
from .knowledge_base.kb_runtime import KBRuntime
from .memory.clue_ledger import ClueLedger
from .orchestration.best_model_keeper import BestModelKeeper
from .orchestration.family_budget import FamilyBudgetPolicy
from .orchestration.run_state import LiveRunState, validate_run_stage
from .brain.v5.run_state import RunState, RunStateMachine, StateTransitionRecord
from .orchestration.vixana_supervisor import VixanaSupervisor
try:
    from .reports.clue_learning_report import ClueLearningReport
except Exception:
    class ClueLearningReport:  # type: ignore[no-redef]
        pass
from .agents.target_not_met_controller import TargetNotMetController
from .user_store import UserStore, UserStoreError
from .auth import install as auth_install, load as auth_settings
from .portable_export import export_native_formats, validate_export, write_predict_scripts
from .portable_notebook import finalize_portable_bundle
from .model_registry import ModelRegistry
from .studio_api import build_studio_router
from .notebooks import build_notebook_router
from .automations.router import build_automation_router
from .assistant.router import build_assistant_router
from .n8n.router import build_n8n_router
from .n8n.client import N8nClient
from .library.router import build_library_router
from .automations.service import enabled as automations_enabled
from .obsidian_memory import ObsidianMemory
from .runtime.architecture_mode import (
    UnsupportedArchitectureModeRefused,
    is_brain_v2_executor,
    is_hybrid_v3,
    is_legacy_linear,
    is_v4_pipeline,
    is_v5_pipeline,
    is_v6_pipeline,
    refuse_if_ungoverned,
    resolve_architecture_mode,
)
from .automl.v6.authorization import WorkloadKind
from .automl.v6.canonical import canonical_digest, to_primitive
from .automl.v6.gate5_types import (
    AdmissionCommitment,
    AdmissionDecisionCode,
    ArchitectureDispatchPlan,
    ArchitectureIntegrityError,
    ArchitectureStatusEnvelope,
    ExecutionLocation,
    ExecutionRouteIdentity,
    MigrationEventType,
    MigrationPolicy,
    MigrationReceipt,
    dispatch_plan_from_dict,
    execution_route_from_dict,
    migration_receipt_from_dict,
)
from .automl.v6.migration import (
    MigrationAdmissionAuthority,
    MigrationAdmissionRequest,
    input_contract_digest,
)
from .automl.v6.migration_ledger import MigrationEventLedger
from .automl.v6.gate5_inputs import (
    context_identities_digest,
    context_paths_digest,
    digest_path,
    digest_stream_preserving_position,
)
from .automl.v6.gate5_custody import (
    GATE5_CUSTODY_FILENAME,
    PersistedGate5Custody,
    load_gate5_custody,
    write_gate5_custody,
)
from .automl.v6.production_dispatch import (
    AdapterRegistration,
    ArchitectureAdapterRegistry,
    classify_production_completion_state,
    ProductionAdapterResult,
    ProductionArchitectureAdapter,
    ProductionDispatchAuthority,
    ProductionExecutionRequest,
    refusal_envelope,
)
from .runtime.hybrid_v3_pipeline import run_hybrid_v3_pipeline
from .session_containers import (
    SessionContainerError,
    SessionContainerManager,
    SessionProject,
    SessionRouteCustodyConflict,
    SessionRouteResolution,
    SessionRunHandoff,
)
from .llm import AgentModelRole, SharedOllamaClient, get_default_coder_model, get_default_reasoning_model

BASE_DIR = Path(__file__).resolve().parent
# Where experiments and the Studio's databases live. An installed app (the desktop app, the Docker server) sets
# VIXANA_HOME, and they go in <VIXANA_HOME>/studio: the program folder may be read-only (/usr/lib on a .deb or .rpm)
# and is replaced on every update, and the server's /data volume is the part that survives. A checkout keeps them
# next to the code, as research runs expect.
STUDIO_HOME = Path(os.environ["VIXANA_HOME"]) / "studio" if os.environ.get("VIXANA_HOME") else BASE_DIR
OUTPUTS_DIR = STUDIO_HOME / "outputs"
DATA_DIR = STUDIO_HOME / "data"
RUFLO_CONFIG_PATH = BASE_DIR / "ruflo" / "swarm_config.json"
DEFAULT_AGENT_BRAIN_MODEL = get_default_reasoning_model()
DEFAULT_CODER_BRAIN_MODEL = get_default_coder_model()
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)
mlflow.set_tracking_uri((STUDIO_HOME / "mlruns").resolve().as_uri() if os.environ.get("VIXANA_HOME") else "file:./mlruns")
logger = logging.getLogger(__name__)

GATE5_MIGRATION_LEDGER = MigrationEventLedger(OUTPUTS_DIR / "_migration")
GATE5_MIGRATION_AUTHORITY = MigrationAdmissionAuthority(
    policy=MigrationPolicy(),
    ledger=GATE5_MIGRATION_LEDGER,
)
GATE5_REQUEST_WORKLOAD = WorkloadKind.TRAINING_WORKER
GATE5_ADAPTER_REGISTRY: ArchitectureAdapterRegistry | None = None
GATE5_DISPATCH_AUTHORITY: ProductionDispatchAuthority | None = None


def _gate5_setup_checkpoint(stage: str) -> None:
    """Stable instrumentation seam for post-admission setup stages."""

    if not stage:
        raise ValueError("Gate 5 setup stage is required")


def _gate5_resume_checkpoint(stage: str) -> None:
    """Stable fault-injection seam for post-custody resume setup."""

    if not stage:
        raise ValueError("Gate 5 resume stage is required")

app = FastAPI(title="Vixana Backend")
auth_install(app)  # before CORS, so CORS stays the outer layer and 401s carry its headers
# Never "*": with sign-in off (a checkout's default) any web page the user opens could drive this API (start runs,
# run notebook code). Only the Studio's own dev and local origins by default; VIXANA_ALLOWED_ORIGINS adds others.
allowed_origins = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8765", "http://127.0.0.1:8765"]
allowed_origins_env = os.environ.get("VIXANA_ALLOWED_ORIGINS")
if allowed_origins_env:
    allowed_origins = [o.strip() for o in allowed_origins_env.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

RUNS: dict[str, dict[str, Any]] = {}
RUN_LIVE_STATES: dict[str, LiveRunState] = {}
RUN_STATE_MACHINES: dict[str, RunStateMachine] = {}
STOP_EVENTS: dict[str, threading.Event] = {}
MACHINE_TERMINAL_STAGE_TARGETS: dict[str, tuple[RunState, str]] = {
    "completed": (RunState.S_END_UNGOVERNED, "RUN_COMPLETED_UNGOVERNED"),
    "failed": (RunState.S_FAILED, "RUN_FAILED"),
    "blocked": (RunState.S_BLOCKED, "RUN_BLOCKED"),
    "cancelled": (RunState.S_CANCELLED, "RUN_CANCELLED"),
}
USER_STORE = UserStore()
MODEL_REGISTRY = ModelRegistry(DATA_DIR / "model_registry.db", OUTPUTS_DIR)
OBSIDIAN_MEMORY = ObsidianMemory()
SESSION_CONTAINERS = SessionContainerManager(root_dir=BASE_DIR.parent, db_path=DATA_DIR / "session_projects.db")
NODE_KEY_BY_AGENT = {
    "SherlockAgent": "sherlock",
    "SearchEngine": "search",
    "TimeSeriesEngine": "timeseries",
    "DataProfiler": "profile",
    "SkillInjector": "hypothesis",
    "MemoryRecorder": "hypothesis",
    "HypothesisOrchestrator": "hypothesis",
    "FeatureEngineer": "features",
    "PhysicsMathAgent": "features",
    "HPOSearcher": "hpo",
    "TrainingEngine": "train",
    "PlateauAwareness": "plateau",
    "ProposerAgent": "hypothesis",
    "SkepticAgent": "hypothesis",
    "EnsembleBuilder": "evaluate",
    "QualityEvaluator": "evaluate",
    "ReportWriter": "report",
    "Vixana": "report",
}


class SuspiciousTargetError(RuntimeError):
    pass


class AskPayload(BaseModel):
    question: str


class SignupPayload(BaseModel):
    email: str
    password: str
    display_name: str


class SigninPayload(BaseModel):
    email: str
    password: str


class ImprovePayload(BaseModel):
    note: str | None = None


class ExportToPathPayload(BaseModel):
    destination_dir: str


class RegistryStatusPayload(BaseModel):
    status: str
    notes: str | None = None


class PredictPayload(BaseModel):
    records: list[dict[str, Any]]


class ProjectPayload(BaseModel):
    project_id: str | None = None


def capture_package_versions() -> dict[str, str]:
    import importlib.metadata as metadata

    packages = {
        "pandas": "pandas",
        "numpy": "numpy",
        "scikit-learn": "scikit-learn",
        "joblib": "joblib",
        "xgboost": "xgboost",
        "lightgbm": "lightgbm",
        "catboost": "catboost",
    }
    versions: dict[str, str] = {}
    for label, distribution in packages.items():
        try:
            versions[label] = metadata.version(distribution)
        except metadata.PackageNotFoundError:
            continue
    return versions


def list_run_files(run_dir: Path) -> list[str]:
    files: list[str] = []
    for path in sorted(run_dir.rglob("*")):
        if path.is_file() and path.name != "vixana_results_bundle.zip":
            files.append(str(path.relative_to(run_dir)).replace("\\", "/"))
    return files


def session_containers_active() -> bool:
    return SESSION_CONTAINERS.should_orchestrate()


def session_container_meta(project_id: str | None = None, run_id: str | None = None) -> dict[str, Any]:
    project = None
    if project_id:
        project = SESSION_CONTAINERS.get_project(project_id)
    if project is None and run_id:
        project = SESSION_CONTAINERS.project_for_run(run_id)
    health = SESSION_CONTAINERS.health(project) if project is not None else {}
    return {
        "project_id": project.project_id if project else (project_id or ""),
        "session_container_enabled": SESSION_CONTAINERS.enabled,
        "session_container_name": project.container_name if project else "",
        "session_workspace_path": project.workspace_path if project else "",
        "session_memory_scope": "project" if project else ("project" if SESSION_CONTAINERS.enabled else "local"),
        "worker_health": health,
    }


def _worker_url(project_id: str, path: str) -> str:
    project = SESSION_CONTAINERS.ensure_running(project_id)
    return f"{project.base_url}{path}"


def _proxy_json_to_worker(method: str, project_id: str, path: str, **kwargs) -> dict[str, Any]:
    try:
        response = requests.request(method, _worker_url(project_id, path), timeout=kwargs.pop("timeout", 10), **kwargs)
    except SessionContainerError:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Project worker unavailable: {exc}") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code, detail=response.text)
    try:
        payload = response.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Project worker returned invalid JSON: {exc}") from exc
    if isinstance(payload, dict):
        payload.update(session_container_meta(project_id=project_id, run_id=payload.get("run_id")))
    return payload


def _record_route_custody_failure(
    *,
    run_id: str,
    reason_code: str,
    detail: str,
    custody: SessionRunHandoff | None = None,
    receipt: MigrationReceipt | None = None,
    plan: ArchitectureDispatchPlan | None = None,
    stale_project_id: str | None = None,
    recovered: bool = False,
    terminal: bool,
    failure_stage: str = "ROUTE_CUSTODY_VERIFICATION",
) -> None:
    state = RUNS.get(run_id)
    receipt_payload = state.get("migration_receipt", {}) if state else {}
    plan_payload = state.get("dispatch_plan", {}) if state else {}
    policy_identity = (
        custody.remote_migration_policy_identity
        if custody is not None
        else (
            receipt.migration_policy_identity
            if receipt is not None
            else receipt_payload.get("migration_policy_identity")
        )
    ) or GATE5_MIGRATION_AUTHORITY.policy.identity.value
    refs = tuple(
        value
        for value in (
            custody.handoff_id if custody else None,
            (
                custody.remote_admission_receipt_identity
                if custody
                else receipt.receipt_id if receipt is not None else receipt_payload.get("receipt_id")
            ),
            (
                custody.remote_dispatch_plan_identity
                if custody
                else plan.plan_id if plan is not None else plan_payload.get("plan_id")
            ),
        )
        if isinstance(value, str) and value
    )
    payload = {
        "reason_code": reason_code,
        "failure_stage": failure_stage,
        "detail": detail[:500],
        "stale_project_id": stale_project_id,
        "authoritative_project_id": custody.project_id if custody else None,
        "remote_run_id": custody.remote_run_id if custody else run_id,
        "remote_architecture": (
            custody.remote_architecture
            if custody
            else plan.architecture if plan is not None else None
        ),
        "recovered": recovered,
    }
    duplicate = any(
        event.run_id == run_id
        and event.event_type is MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE
        and event.payload.get("reason_code") == reason_code
        for event in GATE5_MIGRATION_AUTHORITY.ledger.events[-4:]
    )
    if not duplicate:
        GATE5_MIGRATION_AUTHORITY.ledger.append(
            MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
            request_id=(custody.orchestrator_request_id if custody else None),
            run_id=run_id,
            migration_policy_identity=str(policy_identity),
            evidence_refs=refs,
            payload=payload,
        )
    if terminal:
        has_failure = any(
            event.run_id == run_id
            and event.event_type is MigrationEventType.RUN_FAILED
            and event.payload.get("reason_code") == reason_code
            for event in GATE5_MIGRATION_AUTHORITY.ledger.events[-4:]
        )
        if not has_failure:
            GATE5_MIGRATION_AUTHORITY.ledger.append(
                MigrationEventType.RUN_FAILED,
                request_id=(custody.orchestrator_request_id if custody else None),
                run_id=run_id,
                migration_policy_identity=str(policy_identity),
                evidence_refs=refs,
                payload=payload,
            )
        if state is not None:
            state["status"] = "failed"
            state["stage"] = "failed"
            state["error"] = detail[:500]
            state["gate5_failure_stage"] = failure_stage


def _resolve_authoritative_container_route(
    run_id: str,
    *,
    failure_stage: str = "ROUTE_CUSTODY_VERIFICATION",
) -> SessionProject | None:
    try:
        resolution: SessionRouteResolution = SESSION_CONTAINERS.resolve_run_route(
            run_id
        )
    except SessionContainerError as exc:
        _record_route_custody_failure(
            run_id=run_id,
            reason_code=(
                exc.reason_code
                if isinstance(exc, SessionRouteCustodyConflict)
                else "ROUTE_CUSTODY_INVALID"
            ),
            detail=str(exc),
            terminal=True,
            failure_stage=failure_stage,
        )
        raise HTTPException(
            status_code=409,
            detail=f"session-container route custody failed closed: {exc}",
        ) from exc
    if resolution.stale_project_id is not None:
        _record_route_custody_failure(
            run_id=run_id,
            reason_code="STALE_ROUTE_MAPPING",
            detail="runtime route mapping differed from durable handoff custody",
            custody=resolution.custody,
            stale_project_id=resolution.stale_project_id,
            recovered=resolution.project is not None,
            terminal=resolution.project is None,
            failure_stage=failure_stage,
        )
    if resolution.failure_reason is not None:
        _record_route_custody_failure(
            run_id=run_id,
            reason_code=resolution.failure_reason,
            detail="authoritative session-container route could not be reconstructed",
            custody=resolution.custody,
            stale_project_id=resolution.stale_project_id,
            terminal=True,
            failure_stage=failure_stage,
        )
        raise HTTPException(
            status_code=409,
            detail=f"session-container route custody failed closed: {resolution.failure_reason}",
        )
    return resolution.project


def _project_id_for_run_or_404(run_id: str) -> str:
    project = _resolve_authoritative_container_route(run_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Run not found in session container registry")
    return project.project_id


def _committed_route_for_run(run_id: str) -> ExecutionRouteIdentity | None:
    """Return Gate 5 route custody without consulting current routing config."""

    state = RUNS.get(run_id)
    if state is not None and state.get("resolution_source") == "gate5_admission_receipt":
        custody_path = OUTPUTS_DIR / run_id / GATE5_CUSTODY_FILENAME
        if not custody_path.is_file():
            raise ArchitectureIntegrityError(
                "admitted run is missing committed execution-route custody"
            )
        custody = load_gate5_custody(
            OUTPUTS_DIR / run_id,
            run_id=run_id,
        )
        committed_plan = custody.dispatch_plan
        raw_route = state.get("execution_route")
        projected_route = (
            execution_route_from_dict(raw_route)
            if isinstance(raw_route, dict)
            else None
        )
        raw_plan = state.get("dispatch_plan")
        if isinstance(raw_plan, dict):
            projected_plan = dispatch_plan_from_dict(raw_plan)
            if projected_plan.digest != committed_plan.digest:
                raise ArchitectureIntegrityError(
                    "projected dispatch plan differs from committed route custody"
                )
        committed_route = committed_plan.execution_route
        if projected_route is not None and projected_route.digest != committed_route.digest:
            raise ArchitectureIntegrityError(
                "projected execution route differs from committed dispatch custody"
            )
        return committed_route
    custody_path = OUTPUTS_DIR / run_id / GATE5_CUSTODY_FILENAME
    if custody_path.is_file():
        return load_gate5_custody(OUTPUTS_DIR / run_id, run_id=run_id).dispatch_plan.execution_route
    return None


def _proxy_project_for_run(
    run_id: str,
    *,
    failure_stage: str = "ROUTE_CUSTODY_VERIFICATION",
) -> str | None:
    """Return an exact container owner, or None for a committed local run."""

    try:
        route = _committed_route_for_run(run_id)
    except (ArchitectureIntegrityError, ValueError, KeyError) as exc:
        _record_route_custody_failure(
            run_id=run_id,
            reason_code="LOCAL_ROUTE_CUSTODY_INVALID",
            detail=str(exc),
            terminal=True,
            failure_stage=failure_stage,
        )
        raise HTTPException(
            status_code=409,
            detail=f"run execution-route custody is invalid: {exc}",
        ) from exc
    if route is not None:
        if route.location is ExecutionLocation.LOCAL_BACKEND:
            return None
        if SESSION_CONTAINERS.role != "orchestrator":
            return None
        project = _resolve_authoritative_container_route(
            run_id, failure_stage=failure_stage
        )
        if project is None or project.project_id != route.owner_identity:
            _record_route_custody_failure(
                run_id=run_id,
                reason_code="COMMITTED_ROUTE_OWNER_MISMATCH",
                detail="committed session-container owner cannot be proven",
                terminal=True,
                failure_stage=failure_stage,
            )
            raise HTTPException(
                status_code=409,
                detail="committed session-container owner cannot be proven",
            )
        return route.owner_identity
    if SESSION_CONTAINERS.role == "orchestrator":
        committed_project = _resolve_authoritative_container_route(
            run_id, failure_stage=failure_stage
        )
        if committed_project is not None:
            return committed_project.project_id
    if session_containers_active():
        return _project_id_for_run_or_404(run_id)
    return None


def _model_payload(value: BaseModel | None) -> dict[str, Any]:
    if value is None:
        return {}
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return value.dict()


def _architecture_response_fields(state: dict[str, Any]) -> dict[str, Any]:
    artifacts = state.get("artifacts", {})
    executor_active = _brain_v2_executor_active(state)
    uses_legacy = _brain_v2_uses_legacy_pipeline(state)
    return {
        "architecture_mode": state.get("architecture_mode", "v4_pipeline"),
        "architecture_version": state.get("architecture_version", "v4_pipeline"),
        "architecture_contract": state.get("architecture_contract"),
        "migration_receipt": state.get("migration_receipt"),
        "dispatch_plan": state.get("dispatch_plan"),
        "execution_route": state.get("execution_route"),
        "v6": state.get("v6"),
        "hybrid_v3_active": state.get("hybrid_v3_active", state.get("architecture_mode", "v4_pipeline") == "hybrid_v3"),
        "hybrid_v3_primary_trainer": state.get("hybrid_v3_primary_trainer", "legacy_linear_v1"),
        "legacy_linear_active": state.get("legacy_linear_active", state.get("architecture_mode") == "legacy_linear"),
        "brain_v2_executor_active": executor_active,
        "brain_v2_uses_legacy_pipeline": uses_legacy,
        "v6_pipeline_active": state.get(
            "v6_pipeline_active",
            state.get("architecture_mode") == "v6_pipeline",
        ),
        "hybrid_v3_status_path": state.get("hybrid_v3_status_path", artifacts.get("hybrid_v3_run_summary_path", "")),
        "architecture_benchmark_path": state.get("architecture_benchmark_path", artifacts.get("architecture_benchmark_path", "")),
        "capability_pass_artifact": state.get("capability_pass_artifact", artifacts.get("hybrid_v3_capability_pass_report_path", "")),
        "memory_snapshot_artifact": state.get("memory_snapshot_artifact", artifacts.get("hybrid_v3_memory_snapshot_path", "")),
        "traffic_decisions_artifact": state.get("traffic_decisions_artifact", artifacts.get("hybrid_v3_traffic_decisions_path", "")),
        "stage3_gate_artifact": state.get("stage3_gate_artifact", artifacts.get("hybrid_v3_stage3_gate_report_path", "")),
        "loop_governor_artifact": state.get("loop_governor_artifact", artifacts.get("hybrid_v3_loop_governor_report_path", "")),
    }


def _brain_v2_executor_active(state: dict[str, Any]) -> bool:
    status = state.get("brain_v2_executor_status", {})
    status_active = bool(status.get("executor_active", False)) if isinstance(status, dict) else False
    return bool(
        status_active
        or state.get("brain_v2_mode") == "executor"
        or state.get("architecture_mode") == "brain_v2_executor"
        or (state.get("brain_v2_executor_active") is True)
    )


def _brain_v2_uses_legacy_pipeline(state: dict[str, Any]) -> bool:
    status = state.get("brain_v2_executor_status", {})
    if isinstance(status, dict) and "uses_legacy_pipeline" in status:
        return bool(status.get("uses_legacy_pipeline"))
    if _brain_v2_executor_active(state):
        return False
    if state.get("architecture_mode") == "legacy_linear":
        return True
    return bool(state.get("brain_v2_uses_legacy_pipeline", state.get("architecture_mode", "v4_pipeline") == "hybrid_v3"))


def load_swarm_config() -> dict[str, Any]:
    return json.loads(RUFLO_CONFIG_PATH.read_text(encoding="utf-8"))


def get_available_ollama_models() -> list[str]:
    try:
        response = requests.get("http://127.0.0.1:11434/api/tags", timeout=3)
        response.raise_for_status()
        payload = response.json()
        return [model.get("name", "") for model in payload.get("models", []) if model.get("name")]
    except Exception:
        return []


def resolve_ollama_model(config: dict[str, Any] | None = None) -> str:
    if os.getenv("VIXANA_ENABLE_OPENROUTER", "").strip().lower() not in {"0", "false", "no", "off"}:
        if os.getenv("VIXANA_OPENROUTER_API_KEY", "").strip() or os.getenv("VIXANA_OPENROUTER_API_KEYS", "").strip():
            return get_default_reasoning_model()

    config = config or load_swarm_config()
    routing = config.get("llm_routing", {})
    primary = os.getenv("VIXANA_AGENT_BRAIN_MODEL") or routing.get("primary", DEFAULT_AGENT_BRAIN_MODEL)
    high_reasoning = routing.get("high_reasoning", "phi4-mini")
    fallback = routing.get("fallback", DEFAULT_CODER_BRAIN_MODEL if "code" in str(primary).lower() else primary)

    available = get_available_ollama_models()
    zenmux_enabled = os.getenv("VIXANA_ENABLE_ZENMUX", "").strip().lower() not in {"0", "false", "no", "off"}
    zenmux_key = os.getenv("VIXANA_ZENMUX_API_KEY", "").strip()
    if str(primary).startswith("z-ai/") and zenmux_enabled and zenmux_key:
        return primary

    # Respect swarm_config priority: primary -> high_reasoning -> fallback
    for candidate in [primary, high_reasoning, fallback]:
        if candidate and candidate in available:
            return candidate

    return available[0] if available else primary


def init_run_state(run_id: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "stage": "queued",
        "current_family": "",
        "current_trial": 0,
        "current_trial_score": 0.0,
        "best_cv_score": 0.0,
        "family_trials_used": 0,
        "families_tried": [],
        "accuracy_so_far": 0.0,
        "elapsed_seconds": 0,
        "agent_messages": [],
        "best_model_name": None,
        "active_agent_count": 0,
        "artifacts": {},
        "metrics": {},
        "development_metrics": {},
        "holdout_metrics": {},
        "holdout_score": None,
        "holdout_metric_name": "",
        "markdown_path": "",
        "node_output": {key: [] for key in ["sherlock", "search", "timeseries", "profile", "hypothesis", "features", "hpo", "train", "plateau", "evaluate", "report"]},
        "error": None,
        "started_at": time.time(),
        "source_csv_path": "",
        "final_test_csv_path": "",
        "target_col": "",
        "goal_metric": 0.9,
        "max_minutes": 15,
        "parent_run_id": "",
        "improvement_depth": 0,
        "stop_requested": False,
        "confirmation_requested": False,
        "sherlock_deduction": None,
        "search_results": {},
        "search_query_plan": {},
        "search_recommendations": [],
        "plateau_events": [],
        "time_series_profile": None,
        "validation_strategy": "standard",
        "search_needed": False,
        "sherlock_summary": None,
        "lean_tabular_mode": False,
        "current_debate_phase": "",
        "current_debate_winner": "",
        "debate_trace": [],
        "debate_decisions": [],
        "brain_skill_stack": [
            "sherlock_holmes",
            "stuck_sign_escape",
            "vixana-clue-swarm-escalation",
            "custom_neural_architect",
        ],
        "active_swarm_stage": "normal",
        "active_agents": [],
        "current_clue": None,
        "clue_ledger": [],
        "clue_ledger_summary": {"count": 0, "current_clue": None, "preview": []},
        "clue_map": {},
        "stage_transition_history": [],
        "escalation_reason": None,
        "stage_budgets": {"stuck_sign": 1, "swarm": 1, "custom_model_lab": 1},
        "stage_exhausted_flags": {"stuck_sign": False, "swarm": False, "custom_model_lab": False},
        "continue_search": True,
        "target_score": 0.9,
        "best_score": 0.0,
        "primary_best_score": 0.0,
        "primary_metric_name": "",
        "primary_score_provenance": "",
        "best_selection_score": 0.0,
        "trusted_best_score": 0.0,
        "trusted_best_model": "",
        "raw_best_model": "",
        "raw_best_score": 0.0,
        "raw_score_provenance": "",
        "raw_best_model_name": "",
        "raw_best_experiment_id": "",
        "stop_reason": "",
        "run_budget_seconds": 300,
        "evaluated_finalists": 0,
        "finalist_training_budget": 0,
        "scientific_cycle_budget": 0,
        "scientific_cycles_completed": 0,
        "scientific_cycle_summaries": [],
        "current_scientific_cycle": 0,
        "user_benchmark": None,
        "profile": {},
        "knowledge_queries": [],
        "knowledge_used": [],
        "kb_next_experiments": [],
        "target_not_met_summary": None,
        "missing_capabilities": [],
        "force_neural_override": False,
        "validation_score_history": [],
        "obsidian_diagnostics": {},
        "hermes_diagnostics": {},
        "hermes_reviews": [],
        "brain_v2": {},
        "brain_v2_enabled": False,
        "brain_v2_mode": "disabled",
        "brain_v2_artifacts": {},
        "brain_v2_status": {},
        "brain_v2_executor_status": {},
        "architecture_mode": "v4_pipeline",
        "architecture_version": "v4_pipeline",
        "hybrid_v3_active": False,
        "hybrid_v3_primary_trainer": "legacy_linear_v1",
        "legacy_linear_active": False,
        "brain_v2_executor_active": False,
        "v4_pipeline_active": True,
        "v5_pipeline_active": False,
        "v6_pipeline_active": False,
        "brain_v2_uses_legacy_pipeline": False,
        "hybrid_v3_status_path": "",
        "architecture_benchmark_path": "",
        "capability_pass_artifact": "",
        "memory_snapshot_artifact": "",
        "traffic_decisions_artifact": "",
        "stage3_gate_artifact": "",
        "loop_governor_artifact": "",
        "hpo_status": {},
        "hpo_history": [],
        "hpo_active_trial": {},
        "hpo_best_cv_score": 0.0,
        "hpo_stop_reason": "",
        "trusted_validation_summary": {},
        "ceiling_confidence": "",
        "validation_backend": "",
        "validation_fold_scores": [],
        "validation_refit_per_fold": False,
        "validation_leakage_safe": False,
        "target_repair_bias_report": {},
        "duplicate_grouping_audit": {},
        "ceiling_assessment": {},
        "ceiling_assessment_path": "",
        "domain_branch_comparison_path": "",
        "protected_retry_status": {},
        "protected_retry_digest_path": "",
        "awareness_status": {},
        "big_awareness_board": {},
        "agent_proposals": [],
        "team_consensus": {},
        "stage3_action_plan": [],
        "coding_agent_status": {},
        "coding_agent_patch_report_path": "",
        "awareness_artifacts": {},
    }


def resolve_run_minutes(requested_minutes: int | float | None, scientific_config: dict[str, Any] | None = None) -> int:
    config = scientific_config or load_swarm_config().get("scientific_loop", {})
    default_run_minutes = max(1, int(config.get("default_run_minutes", 15)))
    min_run_minutes = max(1, int(config.get("min_run_minutes", default_run_minutes)))
    if requested_minutes is None:
        return max(default_run_minutes, min_run_minutes)
    return max(int(requested_minutes), min_run_minutes)


def ensure_run_runtime(run_id: str) -> tuple[LiveRunState, threading.Event]:
    live_state = RUN_LIVE_STATES.get(run_id)
    if live_state is None:
        live_state = LiveRunState(run_id=run_id)
        RUN_LIVE_STATES[run_id] = live_state
    stop_event = STOP_EVENTS.get(run_id)
    if stop_event is None:
        stop_event = threading.Event()
        STOP_EVENTS[run_id] = stop_event
    return live_state, stop_event


def _project_machine_transition(
    run_id: str,
    machine: RunStateMachine,
    _record: StateTransitionRecord | None = None,
) -> None:
    """Update mutable runtime views from the formal state machine only."""
    state = RUNS.get(run_id)
    if state is None:
        return
    live_state, _ = ensure_run_runtime(run_id)
    live_state.apply_transition(
        machine.state,
        confirmation_outcome=machine.confirmation_outcome,
    )
    state["stage"] = live_state.stage
    state["formal_state"] = machine.state.value
    state["confirmation_outcome"] = machine.confirmation_outcome
    state["pre_suspension_state"] = (
        machine.pre_suspension_state.value if machine.pre_suspension_state else None
    )
    state["state_transition_history"] = [record.to_dict() for record in machine.history]


def bind_run_state_machine(run_id: str, machine: RunStateMachine) -> RunStateMachine:
    """Make one formal machine authoritative for a production run."""
    RUN_STATE_MACHINES[run_id] = machine
    machine.add_transition_listener(
        lambda transitioned_machine, record: _project_machine_transition(
            run_id, transitioned_machine, record
        )
    )
    _project_machine_transition(run_id, machine)
    return machine


def ensure_run_state_machine(run_id: str) -> RunStateMachine:
    machine = RUN_STATE_MACHINES.get(run_id)
    if machine is None:
        machine = RunStateMachine(run_dir=str(OUTPUTS_DIR / run_id))
        bind_run_state_machine(run_id, machine)
    return machine


def transition_run_state(
    run_id: str,
    target: RunState,
    *,
    reason: str,
    reason_code: str | None = None,
) -> None:
    """The only production path for formal terminal and lifecycle transitions."""
    ensure_run_state_machine(run_id).transition(
        target,
        reason=reason,
        reason_code=reason_code,
    )


def sync_run_fields(run_id: str, **kwargs: Any) -> None:
    state = RUNS.get(run_id)
    if state is None:
        return
    if "stage" in kwargs:
        kwargs["stage"] = validate_run_stage(kwargs["stage"])
    live_state, _ = ensure_run_runtime(run_id)
    sync_keys = {
        "stage",
        "current_family",
        "current_trial",
        "current_trial_score",
        "best_cv_score",
        "family_trials_used",
        "best_score",
        "primary_best_score",
        "primary_metric_name",
        "primary_score_provenance",
        "best_family",
        "best_selection_score",
        "trusted_best_score",
        "trusted_best_model",
        "raw_best_score",
        "raw_score_provenance",
        "raw_best_model",
        "raw_best_experiment_id",
        "lean_tabular_mode",
        "current_debate_phase",
        "current_debate_winner",
        "evaluated_finalists",
        "total_finalists",
        "elapsed_seconds",
        "stop_reason",
        "active_agent_count",
        "hpo_status",
        "hpo_history",
        "hpo_active_trial",
        "hpo_best_cv_score",
        "hpo_stop_reason",
        "trusted_validation_summary",
        "ceiling_confidence",
        "validation_backend",
        "validation_fold_scores",
        "validation_refit_per_fold",
        "validation_leakage_safe",
        "target_repair_bias_report",
        "duplicate_grouping_audit",
        "ceiling_assessment",
        "ceiling_assessment_path",
        "domain_branch_comparison_path",
        "protected_retry_status",
        "protected_retry_digest_path",
        "awareness_status",
        "big_awareness_board",
        "agent_proposals",
        "team_consensus",
        "god_supervisor_decision",
        "stage3_action_plan",
        "coding_agent_status",
        "coding_agent_patch_report_path",
        "awareness_artifacts",
    }
    live_payload = {}
    for key, value in kwargs.items():
        state[key] = value
        if key == "scientific_cycle":
            state["current_scientific_cycle"] = value
            live_payload[key] = value
        elif key in sync_keys:
            live_payload[key] = value
        elif key == "families_tried":
            state["families_tried"] = list(value)
            live_payload[key] = list(value)
    if live_payload:
        projected_stage = live_payload.pop("stage", None)
        if projected_stage is not None:
            live_state._apply_validated_stage(projected_stage)
        if live_payload:
            live_state.update(**live_payload)


def resolve_authoritative_best_score(
    run_id: str,
    fallback_score: float = 0.0,
    family_snapshots: dict[str, dict[str, Any]] | None = None,
) -> float:
    state = RUNS.get(run_id, {})
    live_state, _ = ensure_run_runtime(run_id)
    candidates = [
        float(state.get("best_score", fallback_score) or fallback_score),
        float(state.get("accuracy_so_far", fallback_score) or fallback_score),
        float(getattr(live_state, "best_score", fallback_score) or fallback_score),
        float(fallback_score or 0.0),
    ]
    if family_snapshots:
        candidates.extend(float(item.get("best_score", 0.0) or 0.0) for item in family_snapshots.values())
    return max(candidates)


def promote_best_result(
    run_id: str,
    *,
    score: float,
    model_name: str,
    metric_name: str | None = None,
    raw_accuracy: float | None = None,
    evaluated_finalists: int | None = None,
) -> bool:
    state = RUNS.get(run_id)
    if state is None:
        return False
    candidate_score = float(score)
    live_state, _ = ensure_run_runtime(run_id)
    current_best = max(
        float(state.get("best_score", 0.0) or 0.0),
        float(state.get("accuracy_so_far", 0.0) or 0.0),
        float(getattr(live_state, "best_score", 0.0) or 0.0),
    )
    if candidate_score < current_best:
        if evaluated_finalists is not None:
            sync_run_fields(run_id, evaluated_finalists=evaluated_finalists)
        return False
    state["accuracy_so_far"] = candidate_score
    state["best_model_name"] = model_name
    resolved_metric = str(metric_name or state.get("primary_metric_name") or "accuracy")
    sync_payload: dict[str, Any] = {
        "best_score": candidate_score,
        "primary_best_score": candidate_score,
        "primary_metric_name": resolved_metric,
        "primary_score_provenance": "development_oof",
        "best_family": model_name,
        "trusted_best_score": candidate_score,
        "trusted_best_model": model_name,
    }
    if raw_accuracy is not None:
        raw_score = float(raw_accuracy)
        state["raw_best_model_name"] = model_name
        sync_payload.update({
            "raw_best_score": raw_score,
            "raw_best_model": model_name,
            "raw_score_provenance": "development_oof_selected_primary_winner",
        })
    if evaluated_finalists is not None:
        sync_payload["evaluated_finalists"] = evaluated_finalists
    sync_run_fields(run_id, **sync_payload)
    return True


def push_message(run_id: str, agent: str, message: str) -> None:
    state = RUNS[run_id]
    formatted = f"{agent}: {message}"
    if state["agent_messages"] and state["agent_messages"][-1] == formatted:
        return  # Deduplicate consecutive identical messages
    state["agent_messages"].append(formatted)
    elapsed = int(time.time() - state["started_at"])
    state["elapsed_seconds"] = elapsed
    live_state, _ = ensure_run_runtime(run_id)
    live_state.push_message(formatted)
    live_state.update(elapsed_seconds=elapsed)
    node_key = NODE_KEY_BY_AGENT.get(agent)
    if node_key:
        state["node_output"].setdefault(node_key, []).append(f"[{agent}] {message}")


def append_node_output(run_id: str, node_key: str, *lines: str) -> None:
    state = RUNS[run_id]
    bucket = state["node_output"].setdefault(node_key, [])
    for line in lines:
        bucket.append(line)


def apply_plateau_event_to_state(run_id: str, event: dict[str, Any]) -> None:
    """Make a plateau/stuck-sign event visible to the next swarm decision."""
    state = RUNS[run_id]
    for key in [
        "active_swarm_stage",
        "active_agents",
        "current_clue",
        "clue_map",
        "stage_transition_history",
        "stage_budgets",
        "stage_exhausted_flags",
        "continue_search",
        "escalation_reason",
    ]:
        if key in event:
            state[key] = event[key]
    if event.get("stage_transition") and event.get("stage_transition") != "stay":
        push_message(
            run_id,
            "Vixana",
            f"Swarm stage changed to {event.get('active_swarm_stage', 'unknown')}: {event.get('escalation_reason') or event.get('reason', '')}",
        )
    sync_run_fields(
        run_id,
        active_agent_count=len(state.get("active_agents", [])),
        stop_reason=state.get("stop_reason", ""),
    )


def plateau_event_hypotheses(event: dict[str, Any], task_type: str) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    fallback_model = "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor"
    for item in event.get("new_hypotheses", []) or []:
        preprocessing = item.get("preprocessing", [])
        if isinstance(preprocessing, str):
            preprocessing = [preprocessing]
        hypotheses.append(
            {
                "name": item.get("name", f"{event.get('selected_skill', 'plateau')}_hypothesis"),
                "preprocessor": preprocessing[0] if preprocessing else "auto_pipeline",
                "model": item.get("model", fallback_model),
                "hpo_space": item.get("hpo_space", {}),
                "confidence": 0.98 if "neural" in str(item.get("model", "")).lower() or "TabularNN" in str(item.get("model", "")) else 0.93,
                "reason": f"{event.get('selected_skill', 'Plateau escape')}: {item.get('reason', event.get('diagnosis', 'Fresh plateau escape hypothesis.'))}",
                "feature_engineering": item.get("feature_engineering", []),
            }
        )
    hypotheses.sort(
        key=lambda item: (
            "tabularnn" in item["model"].lower() or "mlp" in item["model"].lower() or "neural" in item["reason"].lower(),
            item["confidence"],
        ),
        reverse=True,
    )
    return hypotheses


def forced_neural_hypothesis(
    *,
    reason: str,
    task_type: str,
    best_score: float,
    target_score: float,
) -> dict[str, Any]:
    model_name = "VixanaTabularNNClassifier" if task_type == "classification" else "VixanaTabularNNRegressor"
    return {
        "name": "forced_stuck_sign_vixana_tabular_nn",
        "preprocessor": "distribution_normalized",
        "model": model_name,
        "hpo_space": {
            "hidden_layer_sizes": [(128, 64), (256, 128), (256, 128, 64), (512, 256, 128)],
            "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-2, "log": True},
            "dropout": {"type": "float", "low": 0.0, "high": 0.45},
            "weight_decay": {"type": "float", "low": 1e-6, "high": 1e-2, "log": True},
            "batch_size": [64, 128, 256],
            "max_epochs": [80, 120, 200],
        },
        "confidence": 0.995,
        "force_neural": True,
        "protected_candidate": True,
        "must_train": True,
        "source": "plateau_stuck_override",
        "reason": (
            f"Forced neural fallback after stuck sign. Best validation={best_score:.4f}, "
            f"target={target_score:.4f}. {reason}"
        ),
        "feature_engineering": ["reuse_best_engineered_features", "neural_quantile_scaled_probe"],
    }


def should_force_neural_override(
    *,
    best_score: float,
    target_score: float,
    evaluated_models: int,
    validation_score_history: list[dict[str, Any]],
    already_forced: bool = False,
) -> bool:
    if already_forced or best_score >= target_score or evaluated_models < 3:
        return False
    recent_scores = [float(item.get("score", 0.0) or 0.0) for item in validation_score_history[-3:]]
    recent_flat = len(recent_scores) >= 3 and max(recent_scores) - min(recent_scores) < 0.005
    distinct_families = {
        str(item.get("model", ""))
        for item in validation_score_history
        if item.get("model")
    }
    return recent_flat or len(distinct_families) >= 3


def set_stage(run_id: str, stage: str, active_agents: int = 1) -> None:
    stage = validate_run_stage(stage)
    state = RUNS[run_id]
    terminal_target = MACHINE_TERMINAL_STAGE_TARGETS.get(stage)
    if terminal_target is not None:
        target, reason_code = terminal_target
        transition_run_state(
            run_id,
            target,
            reason=f"Legacy caller reported {stage}",
            reason_code=reason_code,
        )
    if terminal_target is None:
        state["stage"] = stage
    state["active_agent_count"] = active_agents
    elapsed = int(time.time() - state["started_at"])
    state["elapsed_seconds"] = elapsed
    live_state, _ = ensure_run_runtime(run_id)
    if terminal_target is None:
        live_state._apply_validated_stage(stage)
    live_state.update(active_agent_count=active_agents, elapsed_seconds=elapsed)


def stop_requested(run_id: str) -> bool:
    _, stop_event = ensure_run_runtime(run_id)
    return bool(RUNS.get(run_id, {}).get("stop_requested", False)) or stop_event.is_set()


def resolve_goal_metric(goal_metric: float) -> float:
    return goal_metric / 100.0 if goal_metric > 1 else goal_metric


def choose_active_model() -> tuple[bool, str]:
    config = load_swarm_config()
    routing = config.get("llm_routing", {}) if isinstance(config, dict) else {}
    primary = routing.get("primary", "qwen3:4b-q4_K_M")
    high_reasoning = routing.get("high_reasoning", "phi4-mini")
    resolved_model = f"Swarm ({high_reasoning} + {primary})"
    gpu_available = bool(torch and torch.cuda.is_available())
    return gpu_available, resolved_model


def ruflo_available() -> bool:
    if shutil.which("ruflo") is not None:
        return True
    npx = shutil.which("npx")
    if npx is None:
        return False
    try:
        result = subprocess.run(
            [npx, "ruflo@latest", "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return result.returncode == 0
    except Exception:
        return False


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def resolve_brain_v2_mode() -> str:
    return "executor"


def normalize_user_task_type(task_type: str | None) -> str | None:
    normalized = (task_type or "").strip().lower().replace("-", "_")
    aliases = {
        "classification": "classification",
        "binary_classification": "classification",
        "multiclass_classification": "classification",
        "regression": "regression",
        "forecasting": "regression",
        "time_series": "regression",
        "timeseries": "regression",
        "time_aware_regression": "regression",
        "time_aware_classification": "classification",
    }
    return aliases.get(normalized)


def save_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")


def append_trace_event(run_id: str, run_dir: Path, event: str, **payload: Any) -> None:
    state = RUNS.get(run_id)
    trace_path = run_dir / "trace.jsonl"
    record = {
        "event": event,
        "run_id": run_id,
        "timestamp": datetime.utcnow().isoformat(),
        **payload,
    }
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    with trace_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=_json_default, sort_keys=True))
        handle.write("\n")
    if state is not None:
        state.setdefault("artifacts", {})["trace_path"] = str(trace_path)


def read_trace_events(run_dir: Path, limit: int = 50) -> list[dict[str, Any]]:
    trace_path = run_dir / "trace.jsonl"
    if not trace_path.exists():
        return []
    events: list[dict[str, Any]] = []
    try:
        for line in trace_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-limit:]:
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                events.append(payload)
    except Exception:
        return []
    return events


def run_brain_v2_dry_run(
    *,
    run_id: str,
    run_dir: Path,
    dataframe: pd.DataFrame,
    target_col: str,
    state: dict[str, Any],
    target_score: float,
    memory_matches: list[dict[str, Any]] | None = None,
    skills_matched: list[dict[str, Any]] | None = None,
    hermes_sidecar: HermesAgentSidecar | None = None,
    record_hermes_review_fn: Any | None = None,
) -> dict[str, Any]:
    ledger = EvidenceLedger(run_id, run_dir)
    state["brain_v2_enabled"] = True
    state["brain_v2_mode"] = "dry_run"
    profile = UniversalProfiler().profile(dataframe, target_col)
    profile_path = run_dir / "brain_v2_profile.json"
    branch_plan_path = run_dir / "brain_v2_branch_plan.json"
    status_path = run_dir / "brain_v2_status.json"
    trace_path = run_dir / "trace.jsonl"
    save_json(profile_path, profile)
    state.setdefault("artifacts", {})["brain_v2_profile_path"] = str(profile_path)
    ledger.record("profile_created", profile=profile)

    ranked_branches = DataRouter().rank(profile)
    ledger.record("branches_ranked", branches=ranked_branches)

    arc_decision = ComplexityBrain().select_arc(
        profile,
        current_best=resolve_authoritative_best_score(run_id),
        target_score=target_score,
        recent_scores=state.get("validation_score_history", []),
        families_tried=state.get("families_tried", []),
        risk_flags=profile.get("risk_flags", []),
        evaluated_finalists=int(state.get("evaluated_finalists", 0) or 0),
    )
    ledger.record("arc_selected", arc=arc_decision)

    plan = BranchPlanner().create_plan(
        ranked_branches,
        arc_decision,
        profile,
        memory_matches=memory_matches or [],
        skills_matched=skills_matched or [],
    )
    executor_preview = BranchExecutor().execute_plan(plan, {"profile": profile, "state": state})
    branch_plan = {
        "profile": profile,
        "ranked_branches": ranked_branches,
        "arc_decision": arc_decision,
        "branch_plan": plan,
        "executor_preview": executor_preview,
        "mode": "dry_run",
    }
    save_json(branch_plan_path, branch_plan)
    state["artifacts"]["brain_v2_branch_plan_path"] = str(branch_plan_path)
    state["brain_v2"] = branch_plan
    brain_v2_status = {
        "enabled": True,
        "mode": "dry_run",
        "affects_training": False,
        "executor_trains_models": False,
        "profile_written": profile_path.exists(),
        "plan_written": branch_plan_path.exists(),
        "old_pipeline_continues": True,
    }
    save_json(status_path, brain_v2_status)
    state["artifacts"]["brain_v2_status_path"] = str(status_path)
    state["brain_v2_artifacts"] = {
        "profile_path": str(profile_path),
        "branch_plan_path": str(branch_plan_path),
        "trace_path": str(trace_path),
    }
    state["brain_v2_status"] = brain_v2_status
    ledger.record("branch_plan_created", plan=plan, executor_preview=executor_preview)
    for step in plan.get("steps", []):
        ledger.record("branch_step_started", step=step, mode="dry_run")
        if step.get("action") == "add_physics_features":
            ledger.record("physics_features_added", dry_run=True, step_id=step.get("step_id"))
        if step.get("action") == "create_tfidf_or_embedding_features":
            ledger.record("text_features_added", dry_run=True, step_id=step.get("step_id"))
        if step.get("action") == "create_lag_rolling_calendar_features":
            ledger.record("timeseries_features_added", dry_run=True, step_id=step.get("step_id"))
        if step.get("force_neural"):
            ledger.record("forced_neural_created", dry_run=True, step=step)
        ledger.record("branch_step_finished", step=step, mode="dry_run", status="planned")
    if hermes_sidecar is not None and record_hermes_review_fn is not None:
        review = hermes_sidecar.client.review(
            "AdaptiveBranchingBrain",
            "Review Brain V2 profile, branch ranking, arc selection, and dry-run plan only.",
            {
                "profile": profile,
                "ranked_branches": ranked_branches,
                "arc_decision": arc_decision,
                "plan": plan,
            },
        )
        record_hermes_review_fn("hermes_reviewed", review)
        ledger.record("hermes_reviewed", available=bool(review.get("available")), agent_name=review.get("agent_name", "AdaptiveBranchingBrain"))
    return branch_plan


def run_brain_v2_executor(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    max_minutes: int,
    forced_hypotheses: list[dict[str, Any]] | None = None,
    final_test_path: Path | None = None,
    task_type_override: str | None = None,
) -> None:
    refuse_if_ungoverned("brain_v2_executor")
    brain_model = resolve_ollama_model(load_swarm_config())
    services = BrainV2ControllerServices(
        get_state=lambda active_run_id: RUNS[active_run_id],
        **{"set_stage": set_stage},
        push_message=push_message,
        sync_run_fields=sync_run_fields,
        append_trace_event=append_trace_event,
        promote_best_result=promote_best_result,
        output_dir=OUTPUTS_DIR,
        data_dir=DATA_DIR,
        skills_dir=BASE_DIR / "skills",
        save_json=save_json,
        create_results_bundle=create_results_bundle,
        write_run_markdown=write_run_markdown,
        register_run=MODEL_REGISTRY.register_run,
        obsidian_memory=OBSIDIAN_MEMORY,
    )
    BrainV2Controller(services).run(
        run_id,
        csv_path,
        target_col,
        goal_metric,
        max_minutes,
        final_test_path=final_test_path,
        forced_hypotheses=forced_hypotheses,
        task_type_override=task_type_override,
        brain_model=brain_model,
    )


def write_debate_artifacts(run_id: str, run_dir: Path) -> None:
    state = RUNS[run_id]
    trace_path = run_dir / "debate_trace.json"
    decisions_path = run_dir / "debate_decisions.json"
    save_json(trace_path, {"trace": state.get("debate_trace", [])})
    save_json(decisions_path, {"decisions": state.get("debate_decisions", [])})
    state["artifacts"]["debate_trace_path"] = str(trace_path)
    state["artifacts"]["debate_decisions_path"] = str(decisions_path)


def write_cycle_instrumentation(
    run_id: str,
    run_dir: Path,
    cycle_index: int,
    family_budget: FamilyBudgetPolicy,
    transition_reason: str = "",
) -> str:
    snapshots = family_budget.cycle_snapshots(cycle_index)
    global_best = resolve_authoritative_best_score(run_id, family_snapshots=snapshots)
    payload = {
        "cycle": cycle_index + 1,
        "families_tried": list(snapshots.keys()),
        "family_details": snapshots,
        "global_best": global_best,
        "transition_reason": transition_reason,
        "cycle_elapsed_s": round(sum(item.get("elapsed_seconds", 0.0) for item in snapshots.values()), 3),
    }
    path = run_dir / "cycle_instrumentation.json"
    save_json(path, payload)
    RUNS[run_id]["artifacts"]["cycle_instrumentation_path"] = str(path)
    return str(path)


def record_kb_state(
    run_id: str,
    run_dir: Path,
    moment: str,
    kb_payload: dict[str, Any],
    next_experiments: list[dict[str, Any]] | None = None,
) -> None:
    state = RUNS[run_id]
    entry = {
        "moment": moment,
        "retrieval": kb_payload.get("retrieval", {}),
        "synthesis": kb_payload.get("synthesis", {}),
    }
    if next_experiments is not None:
        entry["next_experiments"] = next_experiments
    state.setdefault("knowledge_queries", []).append(entry)
    matched_cards = [
        card.get("id")
        for card in kb_payload.get("retrieval", {}).get("matched_cards", [])
        if isinstance(card, dict) and card.get("id")
    ]
    state["knowledge_used"] = list(dict.fromkeys(state.get("knowledge_used", []) + matched_cards))
    missing_dependencies = kb_payload.get("retrieval", {}).get("missing_dependencies", [])
    if missing_dependencies:
        state["missing_capabilities"] = list(
            dict.fromkeys(state.get("missing_capabilities", []) + list(missing_dependencies))
        )
    if next_experiments:
        existing = {item.get("experiment_id", "") for item in state.get("kb_next_experiments", [])}
        merged = list(state.get("kb_next_experiments", []))
        for experiment in next_experiments:
            experiment_id = experiment.get("experiment_id", "")
            if experiment_id not in existing:
                merged.append(experiment)
                existing.add(experiment_id)
        state["kb_next_experiments"] = merged[:18]
    save_json(run_dir / "knowledge_queries.json", {"queries": state.get("knowledge_queries", [])})
    save_json(run_dir / "knowledge_used.json", {"knowledge_used": state.get("knowledge_used", [])})
    state["artifacts"]["knowledge_queries_path"] = str(run_dir / "knowledge_queries.json")
    state["artifacts"]["knowledge_used_path"] = str(run_dir / "knowledge_used.json")


def save_training_curve(run_dir: Path, history: list[dict[str, Any]]) -> str:
    curve_path = run_dir / "training_curve.png"
    xs = [entry["epoch"] for entry in history]
    ys = [entry["val_score"] for entry in history]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(xs, ys, color="#7c3aed", linewidth=2)
    ax.set_title("Validation Score by Epoch")
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Validation Score")
    fig.tight_layout()
    fig.savefig(curve_path)
    plt.close(fig)
    return str(curve_path)


def create_results_bundle(run_dir: Path) -> str:
    bundle_path = run_dir / "vixana_results_bundle.zip"
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(run_dir.rglob("*")):
            if path.name == bundle_path.name or path.is_dir():
                continue
            archive.write(path, arcname=str(path.relative_to(run_dir)))
    return str(bundle_path)


def export_model_bundle(
    run_dir: Path,
    model,
    target_col: str,
    profile: dict[str, Any],
    bundle: Any,
    best_model_name: str,
    best_score: float,
    validation_strategy: str,
    trust_status: dict[str, Any],
    metrics: dict[str, Any] | None = None,
    pipeline_config: dict[str, Any] | None = None,
) -> dict[str, str]:
    bundle_dir = run_dir / "model_bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    package_versions = capture_package_versions()

    categorical_columns = [
        column
        for column in bundle.prepared_columns
        if not str(profile.get("dtypes", {}).get(column, "")).startswith(("int", "float", "bool", "datetime"))
    ]
    artifact = {
        "target_col": target_col,
        "task_type": profile["task_type"],
        "raw_feature_columns": list(bundle.prepared_columns),
        "feature_columns": list(bundle.prepared_columns),
        "dropped_columns": list(bundle.dropped_columns),
        "categorical_columns": categorical_columns,
        "datetime_cols": profile.get("datetime_cols", []),
        "model_type": best_model_name,
        "target_classes": profile.get("target_classes", []),
        "package_versions": package_versions,
    }
    save_json(bundle_dir / "artifact.json", artifact)
    save_json(
        bundle_dir / "feature_schema.json",
        {
            "feature_columns": bundle.prepared_columns,
            "dropped_columns": bundle.dropped_columns,
            "categorical_columns": categorical_columns,
            "numeric_columns": [column for column in bundle.prepared_columns if column not in categorical_columns],
        },
    )
    save_json(
        bundle_dir / "preprocessing_config.json",
        {
            "datetime_cols": profile.get("datetime_cols", []),
            "drop_columns": bundle.dropped_columns,
            "prepared_columns": bundle.prepared_columns,
            "time_series_profile": profile.get("time_series_profile", {}),
        },
    )

    manifest = export_native_formats(
        bundle_dir,
        model,
        best_model_name,
        profile["task_type"],
        artifact,
    )
    write_predict_scripts(bundle_dir)

    model_path = bundle_dir / "pipeline.joblib"
    if not model_path.exists():
        model_path = bundle_dir / "model.joblib"
        joblib.dump(model, model_path)

    model_metadata = {
        "task_type": profile["task_type"],
        "target_col": target_col,
        "feature_columns": bundle.prepared_columns,
        "dropped_columns": bundle.dropped_columns,
        "categorical_columns": categorical_columns,
        "model_type": best_model_name,
        "target_classes": profile.get("target_classes", []),
        "package_versions": package_versions,
        "training_score": best_score,
        "validation_strategy": validation_strategy,
        "trust_status": trust_status,
        "primary_export_format": manifest.get("primary_format"),
        "primary_model_file": manifest.get("primary_model_file"),
        "export_formats": manifest.get("formats", []),
    }
    save_json(bundle_dir / "model_metadata.json", model_metadata)

    primary = manifest.get("primary_format", "unknown")
    primary_file = manifest.get("primary_model_file", "")
    format_help = {
        "catboost_cbm": ("`.cbm`", "CatBoost native — load with CatBoost only, no Vixana folder"),
        "xgboost_json": ("`.json`", "XGBoost native — load with XGBoost Booster"),
        "lightgbm_txt": ("`.txt`", "LightGBM native — load with LightGBM Booster"),
        "onnx": ("`.onnx`", "ONNX — run with ONNX Runtime (Python, C++, etc.)"),
        "sklearn_joblib": ("`.joblib`", "scikit-learn estimator — needs scikit-learn"),
        "sklearn_pipeline_joblib": ("`.joblib`", "Full sklearn pipeline fallback"),
    }
    ext, desc = format_help.get(primary, ("file", "exported model"))
    (bundle_dir / "README.md").write_text(
        f"""# Vixana portable model bundle

Trained: **{best_model_name}** · score **{best_score:.4f}** · task **{profile['task_type']}**

## Primary export (use this on another machine)

| Field | Value |
|-------|--------|
| Format | `{primary}` |
| File | `{primary_file}` |
| Extension | {ext} |
| Notes | {desc} |

Preprocessor (column encoding/imputation): `{manifest.get('preprocessor_file') or 'none'}` (`preprocessor.joblib`, scikit-learn)

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Option A — Jupyter (recommended): open inference.ipynb
# Option B — CLI:
python predict_standalone.py --input examples/new_data_template.csv --output predictions.csv
```

Read **HOW_TO_USE.md** for the folder map and data contract.  
Your CSV must include the **raw training feature columns** listed in `artifact.json` (before one-hot encoding).

## All formats in this folder

| ID | File | Runtime |
|----|------|---------|
"""
        + "\n".join(
            f"| `{item['id']}` | `{item['file']}` | {item['runtime']} |"
            for item in manifest.get("formats", [])
        )
        + """

## Format reference

| Extension | Typical use |
|-----------|-------------|
| `.cbm` | CatBoost native model |
| `.json` / `.ubj` | XGBoost native model |
| `.txt` | LightGBM native model |
| `.onnx` | Cross-platform (ONNX Runtime) |
| `.joblib` | Python + scikit-learn (pipeline or estimator) |
""",
        encoding="utf-8",
    )

    requirement_packages = [
        ("pandas", package_versions.get("pandas")),
        ("numpy", package_versions.get("numpy")),
        ("scikit-learn", package_versions.get("scikit-learn")),
        ("joblib", package_versions.get("joblib")),
    ]
    if primary.startswith("catboost"):
        requirement_packages.append(("catboost", package_versions.get("catboost")))
    if primary.startswith("xgboost"):
        requirement_packages.append(("xgboost", package_versions.get("xgboost")))
    if primary.startswith("lightgbm"):
        requirement_packages.append(("lightgbm", package_versions.get("lightgbm")))
    if primary == "onnx":
        requirement_packages.append(("onnxruntime", package_versions.get("onnxruntime")))
    requirement_lines = [f"{name}=={version}" if version else name for name, version in requirement_packages if name]
    (bundle_dir / "requirements.txt").write_text("\n".join(requirement_lines) + "\n", encoding="utf-8")

    (bundle_dir / "predict.py").write_text(
        '"""Thin wrapper — prefer predict_standalone.py."""\n'
        "from predict_standalone import main\n\nif __name__ == '__main__':\n    main()\n",
        encoding="utf-8",
    )
    (bundle_dir / "kaggle_test_cell.txt").write_text(
        "!pip -q install -r requirements.txt\n"
        "!python predict_standalone.py --input test.csv --output submission.csv\n",
        encoding="utf-8",
    )

    validation_error = validate_export(bundle_dir, manifest, artifact)
    result = {
        "portable_model_path": str(bundle_dir / (manifest.get("primary_model_file") or "pipeline.joblib")),
        "deployable_model_path": str(bundle_dir / "deployable.joblib"),
        "model_bundle_dir": str(bundle_dir),
        "export_manifest_path": str(bundle_dir / "export_manifest.json"),
        "predict_script_path": str(bundle_dir / "predict_standalone.py"),
        "model_metadata_path": str(bundle_dir / "model_metadata.json"),
        "primary_export_format": manifest.get("primary_format", ""),
        "portable_validation_error": validation_error,
    }
    if metrics is not None and pipeline_config is not None:
        notebook_paths = finalize_portable_bundle(
            run_dir,
            bundle_dir,
            manifest,
            artifact,
            metrics,
            pipeline_config,
            target_col,
        )
        result["inference_notebook_path"] = notebook_paths.get("inference_notebook_path", "")
        result["how_to_use_path"] = str(bundle_dir / "HOW_TO_USE.md")
    return result


def split_dataset(
    df: pd.DataFrame,
    target_col: str,
    profile: dict[str, Any],
    column_policy: dict[str, Any],
    time_series_profile: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    time_series_profile = time_series_profile or {}
    competition_mode = bool(profile.get("competition_mode")) or _is_competition_style_dataset(df, profile)
    if time_series_profile.get("is_time_series"):
        time_column = time_series_profile.get("time_column")
        if time_column and time_column in df.columns:
            ordered = df.sort_values(time_column).reset_index(drop=True)
            cutoff = max(1, int(len(ordered) * 0.8))
            train_df, val_df = CustodyBoundary.chronological_split(ordered, cutoff)
            return train_df, val_df, "chronological_split"

    group_columns = column_policy.get("group_columns", [])
    if column_policy.get("requires_group_validation") and group_columns:
        train_df, val_df = CustodyBoundary.group_shuffle_split(df, df[group_columns[0]].astype(str))
        return train_df, val_df, "group_shuffle_split"

    if profile["task_type"] == "classification":
        train_df, val_df = CustodyBoundary.train_test_split(df, test_size=0.2, random_state=42, stratify=df[target_col])
        if competition_mode:
            return train_df.copy(), val_df.copy(), "competition_stratified_holdout"
        return train_df.copy(), val_df.copy(), "stratified_holdout"

    train_df, val_df = CustodyBoundary.train_test_split(df, test_size=0.2, random_state=42)
    return train_df.copy(), val_df.copy(), "standard_holdout"


def _is_competition_style_dataset(df: pd.DataFrame, profile: dict[str, Any]) -> bool:
    if str(profile.get("task_type", "")).lower() != "classification":
        return False
    columns_lower = {str(col).lower() for col in df.columns}
    sports_markers = {"school", "position", "player_type", "position_type", "sprint_40yd", "vertical_jump", "broad_jump", "shuttle"}
    marker_count = len(columns_lower & sports_markers)
    return len(df) >= 1000 and marker_count >= 4


def save_reproducibility_artifacts(
    run_dir: Path,
    run_id: str,
    source_csv_path: Path,
    target_col: str,
    profile: dict[str, Any],
    pipeline_config: dict[str, Any],
    metrics: dict[str, Any],
    X_train: pd.DataFrame,
    X_val: pd.DataFrame,
    y_train: Any,
    y_val: Any,
    feature_names: list[str],
    validation_strategy: str,
    time_series_profile: dict[str, Any] | None = None,
) -> dict[str, str]:
    train_features_path = run_dir / "processed_train.csv"
    val_features_path = run_dir / "processed_val.csv"
    y_train_path = run_dir / "y_train.csv"
    y_val_path = run_dir / "y_val.csv"
    config_path = run_dir / "reproducibility_config.json"

    pd.DataFrame(X_train).to_csv(train_features_path, index=False)
    pd.DataFrame(X_val).to_csv(val_features_path, index=False)
    pd.Series(y_train, name=target_col).to_csv(y_train_path, index=False)
    pd.Series(y_val, name=target_col).to_csv(y_val_path, index=False)

    reproducibility_config = {
        "run_id": run_id,
        "run_dir": str(run_dir.resolve()),
        "source_csv_path": str(source_csv_path.resolve()),
        "target_col": target_col,
        "task_type": profile["task_type"],
        "validation_strategy": validation_strategy,
        "time_series_profile": time_series_profile or {},
        "preprocessor": pipeline_config.get("preprocessor", "auto_pipeline"),
        "model": pipeline_config.get("model", "unknown"),
        "best_params": pipeline_config.get("best_params", {}),
        "random_seed": 42,
        "saved_metrics": metrics,
        "feature_names": feature_names,
        "train_features_path": str(train_features_path.resolve()),
        "val_features_path": str(val_features_path.resolve()),
        "y_train_path": str(y_train_path.resolve()),
        "y_val_path": str(y_val_path.resolve()),
        "profile_path": str((run_dir / "profile.json").resolve()),
        "pipeline_config_path": str((run_dir / "pipeline_config.json").resolve()),
        "model_artifact_path": str((run_dir / "model.joblib").resolve()),
    }
    save_json(config_path, reproducibility_config)
    return {
        "train_features_path": str(train_features_path),
        "val_features_path": str(val_features_path),
        "y_train_path": str(y_train_path),
        "y_val_path": str(y_val_path),
        "reproducibility_config_path": str(config_path),
    }


def write_training_log(run_dir: Path, state: dict[str, Any]) -> str:
    training_log = run_dir / "training_output.log"
    lines: list[str] = []
    for node_key in ["sherlock", "search", "timeseries", "profile", "hypothesis", "features", "hpo", "train", "plateau", "evaluate", "report"]:
        lines.append(f"===== {node_key.upper()} =====")
        lines.extend(state.get("node_output", {}).get(node_key, []) or ["<no output>"])
        lines.append("")
    training_log.write_text("\n".join(lines), encoding="utf-8")
    return str(training_log)


def write_run_markdown(
    run_dir: Path,
    state: dict[str, Any],
    profile: dict[str, Any] | None = None,
    pipeline_config: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
) -> str:
    lines = [
        f"# Vixana Run Summary: {state['run_id']}",
        "",
        f"- Final stage: `{state.get('stage', 'unknown')}`",
        f"- Best model: `{state.get('best_model_name') or 'unavailable'}`",
        f"- Accuracy so far: `{state.get('accuracy_so_far', 0.0):.4f}`",
    ]
    if state.get("error"):
        lines.append(f"- Error: `{state['error']}`")
    lines.append("")

    if profile:
        lines.extend(
            [
                "## Sherlock Understanding",
                "",
                state.get("sherlock_summary") or "No Sherlock summary recorded.",
                "",
                "## Dataset Profile",
                "",
                f"- Task type: `{profile.get('task_type', 'unknown')}`",
                f"- Rows: `{profile.get('n_rows', 0)}`",
                f"- Columns: `{profile.get('n_cols', 0)}`",
                f"- Imbalance ratio: `{profile.get('imbalance_ratio', 1.0):.4f}`",
                "",
            ]
        )

    if state.get("time_series_profile"):
        lines.extend(["## Time-Series Reasoning", "", "```json", json.dumps(state["time_series_profile"], indent=2, default=_json_default), "```", ""])

    if pipeline_config:
        lines.extend(
            [
                "## Winning Pipeline",
                "",
                f"- Preprocessor: `{pipeline_config.get('preprocessor', 'unknown')}`",
                f"- Model: `{pipeline_config.get('model', 'unknown')}`",
                f"- Reason: {pipeline_config.get('reason', 'No reason recorded.')}",
                "",
                "### Best Parameters",
                "",
                "```json",
                json.dumps(pipeline_config.get("best_params", {}), indent=2, default=_json_default),
                "```",
                "",
            ]
        )

    if metrics:
        lines.extend(["## Metrics", "", "```json", json.dumps(metrics, indent=2, default=_json_default), "```", ""])

    outcome_path = state.get("artifacts", {}).get("run_outcome_status_path")
    if outcome_path and Path(outcome_path).exists():
        outcome = json.loads(Path(outcome_path).read_text(encoding="utf-8"))
        lines.extend(["## Final Status", "", "```json", json.dumps(outcome, indent=2, default=_json_default), "```", ""])

    trust_status_path = state.get("artifacts", {}).get("run_trust_status_path")
    if trust_status_path and Path(trust_status_path).exists():
        trust_status = json.loads(Path(trust_status_path).read_text(encoding="utf-8"))
        lines.extend(["## Run Trust Status", "", "```json", json.dumps(trust_status, indent=2, default=_json_default), "```", ""])

    if state.get("search_results"):
        lines.extend(["## Search Findings", "", "```json", json.dumps(state["search_results"], indent=2, default=_json_default), "```", ""])

    if state.get("plateau_events"):
        lines.extend(["## Plateau Escapes", "", "```json", json.dumps(state["plateau_events"], indent=2, default=_json_default), "```", ""])

    for label, key in [
        ("Model Availability", "model_availability_guard_path"),
        ("Baseline Suite", "baseline_suite_path"),
        ("Feature Hypotheses", "feature_hypotheses_path"),
        ("Feature Ablation", "feature_ablation_path"),
        ("Encoding Tournament", "encoding_experiment_results_path"),
        ("Threshold Optimization", "threshold_optimization_path"),
    ]:
        path = state.get("artifacts", {}).get(key)
        if path and Path(path).exists():
            lines.extend([f"## {label}", "", "```json", Path(path).read_text(encoding="utf-8"), "```", ""])

    if state.get("artifacts", {}).get("training_log_path"):
        lines.extend(["## Training Log Artifact", "", f"- `{state['artifacts']['training_log_path']}`", ""])

    failed_messages = [message for message in state.get("agent_messages", []) if "failed" in message.lower()]
    lines.extend(["## Failed Or Skipped Steps", ""])
    if failed_messages:
        lines.extend([f"- {message}" for message in failed_messages])
    else:
        lines.append("- No failed candidate steps were recorded.")
    lines.append("")

    lines.extend(["## Full Execution Trace", ""])
    for index, message in enumerate(state.get("agent_messages", []), start=1):
        lines.append(f"{index}. {message}")
    lines.append("")

    markdown_path = run_dir / "run_summary.md"
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return str(markdown_path)


def _model_registry(task_type: str) -> dict[str, Any]:
    return HYPOTHESIS_CLASSIFICATION_MODELS if task_type == "classification" else HYPOTHESIS_REGRESSION_MODELS


def _preprocessor_candidates(profile: dict[str, Any]) -> list[str]:
    candidates = ["auto_pipeline", "tree_shape_focus", "linear_signal_probe"]
    if profile.get("high_cardinality_cols"):
        candidates.extend(["categorical_signal_focus", "native_categorical_boosting"])
    if profile.get("has_outliers"):
        candidates.append("outlier_robust")
    if profile.get("datetime_cols"):
        candidates.append("time_aware_pipeline")
    if profile.get("n_cols", 0) > 50:
        candidates.extend(["dimension_control", "signal_selective"])
    unique: list[str] = []
    for item in candidates:
        if item == "auto_pipeline" or item in PREPROCESSING_STRATEGIES:
            if item not in unique:
                unique.append(item)
    return unique


def _expanded_hpo_space(model_name: str, base_params: dict[str, Any]) -> dict[str, Any]:
    space: dict[str, Any] = {}
    if "n_estimators" in base_params:
        current = int(base_params["n_estimators"])
        space["n_estimators"] = sorted({max(50, current // 2), current, current + 100, current + 200})
    if "learning_rate" in base_params:
        current = float(base_params["learning_rate"])
        space["learning_rate"] = sorted({max(0.005, current / 2), current, min(0.35, current * 1.5)})
    if "max_depth" in base_params and base_params["max_depth"] is not None:
        current = int(base_params["max_depth"])
        space["max_depth"] = sorted({max(2, current - 2), current, min(14, current + 2)})
    if not space:
        registry = _model_registry("classification" if "Regressor" not in model_name and model_name not in {"Ridge", "ElasticNet", "SVR", "GaussianProcessRegressor", "MLPRegressor", "BaggingRegressor"} else "regression")
        if model_name in registry:
            space = dict(registry[model_name].get("hpo_space", {}))
    return space


def diversify_hypotheses(hypotheses: list[dict[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    seen_models: set[str] = set()

    for candidate in hypotheses:
        key = (candidate["model"], candidate.get("preprocessor", "auto_pipeline"))
        if key in seen_pairs or candidate["model"] in seen_models:
            continue
        selected.append(candidate)
        seen_pairs.add(key)
        seen_models.add(candidate["model"])
        if len(selected) >= limit:
            return selected

    for candidate in hypotheses:
        key = (candidate["model"], candidate.get("preprocessor", "auto_pipeline"))
        if key in seen_pairs:
            continue
        selected.append(candidate)
        seen_pairs.add(key)
        if len(selected) >= limit:
            break
    return selected


def build_improvement_hypotheses(
    profile: dict[str, Any],
    prior_hypotheses: list[dict[str, Any]],
    pipeline_config: dict[str, Any],
    metrics: dict[str, Any],
) -> list[dict[str, Any]]:
    task_type = profile["task_type"]
    best_model = pipeline_config.get("model") or (prior_hypotheses[0]["model"] if prior_hypotheses else None)
    best_params = pipeline_config.get("best_params", {}) or {}
    prior_reason = pipeline_config.get("reason", "Previous best hypothesis.")
    preprocessors = _preprocessor_candidates(profile)

    if task_type == "classification":
        family_neighbors = [
            best_model,
            "LightGBM",
            "XGBoost",
            "CatBoost",
            "HistGradientBoosting",
            "ExtraTrees",
            "RandomForest",
            "GradientBoosting",
            "LogisticRegression",
            "SVC",
        ]
    else:
        family_neighbors = [
            best_model,
            "LightGBMRegressor",
            "XGBoostRegressor",
            "CatBoostRegressor",
            "HistGradientBoostingRegressor",
            "ExtraTreesRegressor",
            "RandomForestRegressor",
            "GradientBoostingRegressor",
            "ElasticNet",
            "SVR",
        ]

    metric_summary = ", ".join(f"{key}={value:.4f}" for key, value in metrics.items() if isinstance(value, (int, float)))
    candidates: list[dict[str, Any]] = []
    for index, model_name in enumerate([name for name in family_neighbors if name]):
        if model_name not in _model_registry(task_type):
            continue
        for preprocessor_name in preprocessors[: (3 if index == 0 else 2)]:
            confidence = max(0.7, 0.94 - (index * 0.03))
            candidates.append(
                {
                    "preprocessor": preprocessor_name,
                    "model": model_name,
                    "hpo_space": _expanded_hpo_space(model_name, best_params),
                    "confidence": round(confidence, 4),
                    "reason": f"Improvement pass from {best_model}. Prior metrics: {metric_summary}. {prior_reason}",
                }
            )

    candidates.extend(prior_hypotheses[:6])
    return diversify_hypotheses(candidates, limit=10)


def run_pipeline(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    max_minutes: int,
    forced_hypotheses: list[dict[str, Any]] | None = None,
    improvement_note: str = "",
    final_test_path: Path | None = None,
    task_type_override: str | None = None,
    architecture_mode: str | None = None,
    dispatch_plan: ArchitectureDispatchPlan | None = None,
    migration_receipt: MigrationReceipt | None = None,
    requested_max_minutes: int | None = None,
    context_input_paths: tuple[Path, ...] = (),
    governance_enabled: bool | None = None,
) -> None:
    if dispatch_plan is not None:
        if migration_receipt is None:
            raise RuntimeError("admitted dispatch plan is detached from its migration receipt")
        dispatcher = _get_gate5_dispatch_authority()
        result, status = dispatcher.execute(
            ProductionExecutionRequest(
                plan=dispatch_plan,
                receipt=migration_receipt,
                payload={
                    "run_id": run_id,
                    "csv_path": csv_path,
                    "target_col": target_col,
                    "goal_metric": goal_metric,
                    "requested_max_minutes": (
                        requested_max_minutes
                        if requested_max_minutes is not None
                        else max_minutes
                    ),
                    "max_minutes": max_minutes,
                    "forced_hypotheses": forced_hypotheses,
                    "improvement_note": improvement_note,
                    "final_test_path": final_test_path,
                    "task_type_override": task_type_override,
                    "context_input_paths": context_input_paths,
                    "resource_policy_identity": dispatch_plan.input_contract.resource_policy_identity,
                    "split_input_policy_identity": dispatch_plan.input_contract.split_input_policy_identity,
                    "governance_enabled": governance_enabled,
                },
            )
        )
        state = RUNS[run_id]
        state["architecture_contract"] = status.to_dict()
        state["architecture_mode"] = result.reported_architecture
        if result.reported_architecture == "v6_pipeline":
            state["v6"] = {
                "schema_version": "vixana.v6.status/1.0",
                "completion_state": result.completion_state,
                "agent_status": "DISABLED",
                "evaluation_scope": result.payload.get("evidence_scope", "SCRIPTED"),
                "scientific_evidence": result.scientific_evidence,
                "incumbent_ready": False,
                "resource_usage": {},
                "policy_identities": {},
                "result_identity": result.result_identity,
                "deployable": result.deployable,
            }
            _event_type, lifecycle = classify_production_completion_state(
                result.completion_state
            )
            state["stage"] = lifecycle
            state["status"] = lifecycle
        return

    config = load_swarm_config()
    resolution = resolve_architecture_mode(explicit_mode=architecture_mode, config=config)
    state = RUNS.get(run_id)
    if state is not None:
        state.update(resolution.to_dict())
        state["hybrid_v3_primary_trainer"] = "legacy_linear_v1"
        state["brain_v2_uses_legacy_pipeline"] = is_hybrid_v3(resolution)
    if is_legacy_linear(resolution):
        return run_legacy_linear_pipeline(
            run_id,
            csv_path,
            target_col,
            goal_metric,
            max_minutes,
            forced_hypotheses=forced_hypotheses,
            improvement_note=improvement_note,
            final_test_path=final_test_path,
            task_type_override=task_type_override,
        )
    if is_brain_v2_executor(resolution):
        return run_brain_v2_executor(
            run_id,
            csv_path,
            target_col,
            goal_metric,
            max_minutes,
            forced_hypotheses=forced_hypotheses,
            final_test_path=final_test_path,
            task_type_override=task_type_override,
        )
    if is_v5_pipeline(resolution):
        return _run_v5_pipeline(
            run_id,
            csv_path,
            target_col,
            goal_metric,
            task_type_override=task_type_override,
        )
    if is_v6_pipeline(resolution):
        raise UnsupportedArchitectureModeRefused(
            "v6_pipeline requires a committed Gate 5 dispatch plan"
        )
    if is_v4_pipeline(resolution):
        return _run_v4_pipeline(
            run_id,
            csv_path,
            target_col,
            goal_metric,
            task_type_override=task_type_override,
        )
    if is_hybrid_v3(resolution):
        refuse_if_ungoverned("hybrid_v3")
        return run_hybrid_v3_pipeline(
            run_id=run_id,
            csv_path=csv_path,
            target_col=target_col,
            goal_metric=goal_metric,
            max_minutes=max_minutes,
            output_dir=OUTPUTS_DIR,
            state=RUNS[run_id],
            legacy_runner=run_legacy_linear_pipeline,
            brain_v2_executor_runner=run_brain_v2_executor,
            forced_hypotheses=forced_hypotheses,
            improvement_note=improvement_note,
            final_test_path=final_test_path,
            task_type_override=task_type_override,
            config=config,
            mode_resolution=resolution,
            save_json_fn=save_json,
            append_trace_event_fn=append_trace_event,
        )
    raise UnsupportedArchitectureModeRefused(resolution.architecture_mode)


def save_run_logs_json(run_id: str) -> str:
    """Save all structured log messages and state to outputs/{run_id}/run_logs.json."""
    state = RUNS.get(run_id, {})
    run_dir = OUTPUTS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    logs_file = run_dir / "run_logs.json"

    started_at = state.get("started_at", time.time())
    elapsed = int(time.time() - started_at) if started_at else 0

    logs_payload = {
        "run_id": run_id,
        "status": state.get("status", "unknown"),
        "stage": state.get("stage", "unknown"),
        "best_score": state.get("best_score", 0.0),
        "best_model": state.get("best_model_name", state.get("best_model", "")),
        "started_at": started_at,
        "elapsed_seconds": elapsed,
        "agent_messages": state.get("agent_messages", []),
        "node_output": state.get("node_output", {}),
        "error": state.get("error"),
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    logs_file.write_text(json.dumps(logs_payload, indent=2, default=str), encoding="utf-8")
    return str(logs_file)


def _run_v5_pipeline(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    task_type_override: str | None = None,
) -> None:
    """Run the V5 persistent experiment-driven pipeline."""
    import logging
    from .brain.v5.confirmation_outcomes import ConfirmationFailedError
    from .brain.v5.v5_pipeline import V5Pipeline, VixanaPauseEscalationException

    state = RUNS[run_id]
    machine = bind_run_state_machine(
        run_id,
        RunStateMachine(run_dir=str(OUTPUTS_DIR / run_id)),
    )
    state["status"] = "running"
    state["architecture_mode"] = "v5_pipeline"
    state["architecture_version"] = "v5_pipeline"
    state["active_agent_count"] = 7
    sync_run_fields(
        run_id,
        active_agent_count=7,
        current_family="Sherlock",
    )

    class RunIDLogHandler(logging.Handler):
        def __init__(self, run_id: str):
            super().__init__()
            self.run_id = run_id

        def emit(self, record):
            try:
                msg = record.getMessage()
                agent_name = "System"
                if "sherlock" in record.name.lower():
                    agent_name = "SherlockLead"
                elif "stage1" in record.name.lower() or "stage_1" in record.name.lower():
                    agent_name = "Stage1DataCouncil"
                elif "stage2" in record.name.lower() or "stage_2" in record.name.lower():
                    agent_name = "Stage2ModelCouncil"
                elif "stage3" in record.name.lower() or "stage_3" in record.name.lower():
                    agent_name = "Stage3AdvancedLab"
                elif "supervisor" in record.name.lower():
                    agent_name = "GodSupervisor"
                elif "transforms" in record.name.lower():
                    agent_name = "DataTransformExecutor"

                # Real-time Stage Transition Sync
                if "MODEL COUNCIL" in msg:
                    sync_run_fields(self.run_id, **{"stage": "stage 2 model council"}, current_family="Model Council", active_agent_count=4)
                elif "ADVANCED LAB" in msg or "ESCALATING TO STAGE 3" in msg:
                    sync_run_fields(self.run_id, **{"stage": "stage 3 advanced lab"}, current_family="Advanced Lab", active_agent_count=2)
                elif "DATA COUNCIL" in msg:
                    sync_run_fields(self.run_id, **{"stage": "stage 1 data reasoning"}, current_family="Sherlock", active_agent_count=7)

                # Real-time Candidate Score Promotion
                if "val_score=" in msg:
                    import re
                    match = re.search(
                        r"([A-Za-z0-9_]+):\s*val_score=([-+0-9.eE]+)"
                        r"(?:\s+metric=([A-Za-z0-9_]+))?"
                        r"(?:\s+raw_accuracy=([-+0-9.eE]+))?",
                        msg,
                    )
                    if match:
                        model_name = match.group(1)
                        score = float(match.group(2))
                        metric_name = match.group(3)
                        raw_accuracy = float(match.group(4)) if match.group(4) is not None else None
                        promote_best_result(
                            self.run_id,
                            score=score,
                            model_name=model_name,
                            metric_name=metric_name,
                            raw_accuracy=raw_accuracy,
                        )

                if msg.startswith("[") and "]" in msg:
                    parts = msg.split("]", 1)
                    extracted_agent = parts[0][1:]
                    msg_body = parts[1].strip()
                    push_message(self.run_id, extracted_agent, msg_body)
                else:
                    push_message(self.run_id, agent_name, msg)
            except Exception:
                self.handleError(record)

    handler = RunIDLogHandler(run_id)
    handler.setLevel(logging.INFO)

    v5_loggers = [
        logging.getLogger("backend.brain.v5"),
        logging.getLogger("backend.hypothesis"),
    ]
    for l in v5_loggers:
        l.addHandler(handler)
        l.setLevel(logging.INFO)

    try:
        df_raw = pd.read_csv(csv_path)

        target_guard = TargetGuard()
        target_guard_result = target_guard.inspect(df_raw[target_col], target_col, len(df_raw))
        if target_guard_result["target_status"] == "suspicious" and target_guard_result["risk"] == "target_may_contain_row_indices_or_mixed_binary_and_index_values":
            df_raw, repaired, repair_msg = target_guard.auto_repair_target(df_raw, target_col)
            if repaired:
                push_message(run_id, "TargetGuard", f"Auto-repairing target: {repair_msg}")

        from .brain.v4.ollama_brain import OllamaBrain
        brain_client = OllamaBrain(
            ollama_url=f"http://127.0.0.1:11434/api/generate",
            model_name=resolve_ollama_model(),
        )

        def browser_research_callback(research_state: dict[str, Any]) -> None:
            state["cloud_research"] = dict(research_state)
            push_message(run_id, "WebResearchAgent", f"{research_state.get('status', 'queued')}: {research_state.get('decision', research_state.get('web_insights', 'research update'))}")

        v5_config = dict(load_swarm_config().get("scientific_loop", {}))
        v5_config["browser_research_callback"] = browser_research_callback
        pipeline = V5Pipeline(
            brain=brain_client,
            run_dir=str(OUTPUTS_DIR / run_id),
            target_metric=resolve_goal_metric(goal_metric),
            config=v5_config,
            run_state_machine=machine,
        )

        push_message(run_id, "V5Pipeline", "Starting Vixana V5 persistent loop pipeline...")
        result = pipeline.run(df_raw, target_col)

        confirmation_outcome = result.get("confirmation_outcome")
        if confirmation_outcome != "PASS":
            # A return is not proof of PASS.  Preserve the distinction between
            # no recorded outcome and a recorded non-PASS outcome in the run
            # record, while the formal machine selects the terminal projection.
            state["status"] = "failed"
            state["confirmation_outcome"] = confirmation_outcome
            state["confirmation_status"] = (
                "NOT_RECORDED" if confirmation_outcome is None else "RECORDED"
            )
            state["confirmation_reason_code"] = (
                "CONFIRMATION_OUTCOME_NOT_RECORDED"
                if confirmation_outcome is None
                else "CONFIRMATION_NOT_PASSED"
            )
            if not machine.is_terminal():
                transition_run_state(
                    run_id,
                    RunState.S_FAILED,
                    reason="V5 returned without a recorded confirmation PASS",
                    reason_code="RUN_FAILED",
                )
            _project_machine_transition(run_id, machine)
            sync_run_fields(run_id, active_agent_count=0)
            push_message(
                run_id,
                "V5Pipeline",
                "Pipeline did not complete: confirmation PASS was not recorded.",
            )
            return

        if getattr(pipeline, "feasibility_warning", False):
            state["feasibility_warning"] = True
            push_message(
                run_id,
                "V5Pipeline",
                "⚠️ Statistically unfeasible target warning: Baseline probe ceiling (mean+2std) is below target metric."
            )

        best_score = float(result.get("val_score", 0.0) or 0.0)
        best_model = str(result.get("model", "") or "")
        primary_metric_name = str(result.get("metric_name") or "accuracy")
        result_metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
        raw_accuracy_value = result_metrics.get("accuracy")
        raw_accuracy = (
            float(raw_accuracy_value)
            if isinstance(raw_accuracy_value, (int, float))
            else best_score if primary_metric_name == "accuracy" else 0.0
        )

        state["status"] = "completed"
        state["best_score"] = best_score
        state["primary_best_score"] = best_score
        state["primary_metric_name"] = primary_metric_name
        state["primary_score_provenance"] = "development_oof"
        state["accuracy_so_far"] = best_score
        state["best_model"] = best_model
        state["best_model_name"] = best_model
        state["trusted_best_score"] = best_score
        state["trusted_best_model"] = best_model
        state["raw_best_score"] = raw_accuracy
        state["raw_best_model"] = best_model
        state["raw_best_model_name"] = best_model
        state["raw_score_provenance"] = "development_oof_selected_primary_winner"
        state["metrics"] = dict(result_metrics)
        state["development_metrics"] = dict(result_metrics)
        state["holdout_metrics"] = dict(result.get("holdout_metrics") or {})
        state["holdout_score"] = result.get("holdout_score")
        state["holdout_metric_name"] = str(result.get("holdout_metric_name") or primary_metric_name)

        sync_run_fields(
            run_id,
            best_score=best_score,
            primary_best_score=best_score,
            primary_metric_name=primary_metric_name,
            primary_score_provenance="development_oof",
            best_family=best_model,
            trusted_best_score=best_score,
            trusted_best_model=best_model,
            raw_best_score=raw_accuracy,
            raw_best_model=best_model,
            raw_score_provenance="development_oof_selected_primary_winner",
            active_agent_count=0,
        )
        push_message(
            run_id,
            "V5Pipeline",
            f"Pipeline completed successfully. Best model: {best_model} "
            f"({primary_metric_name}={best_score:.4f}, accuracy={raw_accuracy:.4f})",
        )

    except VixanaPauseEscalationException as exc:
        state["status"] = "paused_for_review"
        state["active_agent_count"] = 0
        state["error"] = str(exc)
        transition_run_state(
            run_id,
            RunState.S_PAUSED_FOR_REVIEW,
            reason=f"V5 review pause: {exc}",
        )
        sync_run_fields(run_id, active_agent_count=0)
        push_message(run_id, "V5Pipeline", f"Pipeline paused: {exc}")
        logger.info("V5 Pipeline paused for review: %s", exc)

    except ConfirmationFailedError as exc:
        # The formal machine has already selected S_END from S_CONFIRMATION;
        # this typed value determines its operator-facing failed projection.
        state["status"] = "failed"
        state["active_agent_count"] = 0
        state["error"] = str(exc)
        state["confirmation_outcome"] = exc.outcome.value
        state["confirmation_status"] = "RECORDED"
        state["confirmation_reason_code"] = exc.reason_code
        _project_machine_transition(run_id, machine)
        sync_run_fields(run_id, active_agent_count=0)
        push_message(run_id, "V5Pipeline", f"Pipeline refused at confirmation: {exc}")
        logger.info("V5 Pipeline refused at confirmation: %s", exc)

    except Exception as exc:
        state["status"] = "failed"
        state["active_agent_count"] = 0
        state["error"] = str(exc)
        if not machine.is_terminal():
            transition_run_state(
                run_id,
                RunState.S_FAILED,
                reason=f"V5 execution error: {type(exc).__name__}",
                reason_code="RUN_FAILED",
            )
        sync_run_fields(run_id, active_agent_count=0)
        push_message(run_id, "V5Pipeline", f"Pipeline failed: {exc}")
        logger.exception("V5 Pipeline execution failed")

    finally:
        try:
            save_run_logs_json(run_id)
        except Exception as exc:
            logger.warning("Failed to save run_logs.json for %s: %s", run_id, exc)
        for l in v5_loggers:
            l.removeHandler(handler)


CORE_V5_7_MIN_SECONDS = 60


def _gate5_resource_policy_identity(scientific_config: dict[str, Any], compare_systems: list[str] | None = None) -> str:
    """Resource identity bound into admission. A Core V5.7.1 comparison binds its comparator list here, so the
    admitted plan fixes which systems run; without one the identity is unchanged from before."""
    if not compare_systems:
        return f"gate5.resource-policy/1.0:{canonical_digest(scientific_config)}"
    return "gate5.resource-policy/1.1:" + canonical_digest(
        {"scientific_loop": scientific_config, "core_v5_7_comparison": sorted(compare_systems)})


def _run_g_final_pipeline(*args: Any, **kwargs: Any) -> None:
    """Vixana G-final (GPU): the Core pipeline with the GPU engine."""
    _run_core_v5_7_pipeline(*args, engine="gpu", **kwargs)


def _run_core_v5_7_pipeline(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    task_type_override: str | None = None,
    requested_max_minutes: int | float | None = None,
    final_test_path: Path | None = None,
    engine: str = "cpu",
) -> None:
    """Run a Vixana engine with its frozen settings within the user's requested budget:
    ``cpu`` = Core V5.7.1 in this process, ``gpu`` = G-final in the GPU venv worker."""
    from .automl.vixana_core_v5_7 import (
        DEFAULT_SEED as DEFAULT_CORE_SEED,
        EXECUTION_CLASS as CORE_V5_7_EXECUTION_CLASS,
        _class_labels,
        compute_task_metrics,
        default_threads,
    )
    from .automl.vixana_core_v5_7_outputs import write_outputs
    from .automl.vixana_engines import get_engine

    vixana = get_engine(engine)
    tag = vixana.SYSTEM_NAME.removeprefix("Vixana ").replace(" ", "")

    state = RUNS[run_id]
    run_dir = OUTPUTS_DIR / run_id
    bind_run_state_machine(run_id, RunStateMachine(run_dir=str(run_dir)))
    state["status"] = "running"
    state["architecture_mode"] = vixana.architecture
    state["architecture_version"] = vixana.architecture
    state["engine"] = vixana.name
    state["execution_class"] = CORE_V5_7_EXECUTION_CLASS
    minutes = requested_max_minutes if requested_max_minutes is not None else state.get("requested_max_minutes")
    budget_seconds = max(CORE_V5_7_MIN_SECONDS, float(minutes or 5) * 60.0)
    state["core_v5_7_budget_seconds"] = budget_seconds
    set_stage(run_id, "profile", active_agents=1)
    push_message(run_id, tag, f"Starting {vixana.SYSTEM_NAME}, budget {budget_seconds:.0f} s.")
    try:
        df = pd.read_csv(csv_path)
        if target_col not in df.columns:
            raise ValueError(f"target column {target_col!r} is not in the dataset")
        set_stage(run_id, "search", active_agents=1)
        compare = list(state.get("compare_systems") or [])
        comparison = None
        if compare:
            from .automl.comparison.run import run_comparison

            plan = state.get("_dispatch_plan")
            expected = _gate5_resource_policy_identity(load_swarm_config().get("scientific_loop", {}), compare)
            if plan is None or plan.input_contract.resource_policy_identity != expected:
                raise RuntimeError("comparison systems differ from the admitted Gate 5 resource identity")
            push_message(run_id, tag, f"Comparison with {len(compare)} system(s); each gets {budget_seconds:.0f} s, one after another.")
            comparison = run_comparison(
                df=df, target_col=target_col, systems=compare, budget_seconds=budget_seconds,
                threads=default_threads(), seed=DEFAULT_CORE_SEED, run_dir=run_dir, task_hint=task_type_override,
                progress=lambda msg: push_message(run_id, tag, msg),
                on_update=lambda payload: state.__setitem__("comparison", payload),
                should_stop=lambda: ensure_run_state_machine(run_id).is_terminal(), engine=vixana.name)
            model = comparison.model
        else:
            model = vixana.fit(
                df, target_col, task_type_override, budget_seconds, threads=default_threads(),
                progress=lambda msg: push_message(run_id, tag, msg),
                should_stop=lambda: ensure_run_state_machine(run_id).is_terminal())
        if ensure_run_state_machine(run_id).is_terminal():
            # V5.7.1 cannot be interrupted inside a fit (G-final's worker is killed); a stop discards the result.
            sync_run_fields(run_id, active_agent_count=0)
            push_message(run_id, tag, "Run was stopped; the trained model was discarded.")
            return
        set_stage(run_id, "finalizing", active_agents=1)
        test_metrics = None
        if final_test_path is not None and Path(final_test_path).exists():
            test_df = pd.read_csv(final_test_path)
            if target_col in test_df.columns:
                test_df = test_df[test_df[target_col].notna()].reset_index(drop=True)
                X_test = test_df.drop(columns=[target_col])
                raw = (model.predict(X_test).reshape(-1, 1) if model.task_type == "REGRESSION"
                       else model.predict_proba(X_test))
                truth = (test_df[target_col].astype(float).to_numpy() if model.task_type == "REGRESSION"
                         else _class_labels(test_df[target_col]).to_numpy())
                test_metrics = compute_task_metrics(model.task_type, model.class_order, model.positive_class, truth, raw)
        set_stage(run_id, "report", active_agents=1)
        paths = write_outputs(run_dir, model, dataset_path=csv_path, target_col=target_col, run_id=run_id,
                              test_metrics=test_metrics,
                              test_path=Path(final_test_path) if test_metrics is not None else None,
                              comparison=comparison.to_dict() if comparison is not None else None)
        summary = model.summary()
        board = model.leaderboard()
        primary = model.metric_id
        score = model.oof_metrics.get(primary, summary["ensemble_selection_score"])
        best_model = "ensemble(" + ", ".join(
            f"{name} {w:.2f}" for name, w in sorted(summary["ensemble_weights"].items(), key=lambda kv: -kv[1])) + ")"
        registry_record = MODEL_REGISTRY.register_run(
            run_id=run_id,
            run_dir=run_dir,
            target_col=target_col,
            profile={"task_type": "regression" if model.task_type == "REGRESSION" else "classification",
                     "n_rows": int(len(df)), "n_cols": int(df.shape[1]), "target_col": target_col},
            pipeline_config={"model": vixana.SYSTEM_NAME, "score": score, "route": summary["route"],
                             "engine": vixana.name},
            metrics={**model.oof_metrics, **({f"test_{k}": v for k, v in test_metrics.items()} if test_metrics else {})},
            trust_status={"production_ready": True, "execution_class": CORE_V5_7_EXECUTION_CLASS},
            artifacts={"model_path": paths["deployable_path"], "model_bundle_dir": paths["model_bundle_dir"],
                       "validation_strategy": summary["selection_scheme"]},
            notes=CORE_V5_7_EXECUTION_CLASS,
        )
        state["artifacts"].update({k: v for k, v in paths.items()})
        state["artifacts"]["model_path"] = paths["deployable_path"]
        state["registry_model_id"] = registry_record["model_id"]
        state["core_v5_7"] = {**summary, "leaderboard": board, "test_metrics": test_metrics or {},
                              "registry_model_id": registry_record["model_id"],
                              "outputs": {k: Path(v).name if k != "model_bundle_dir" else "model_bundle" for k, v in paths.items()}}
        state["leaderboard"] = board
        state["metrics"] = dict(model.oof_metrics)
        state["development_metrics"] = dict(model.oof_metrics)
        state["holdout_metrics"] = dict(test_metrics or {})
        state["primary_metric_name"] = primary
        state["primary_score_provenance"] = "development_oof"
        state["best_score"] = score
        state["primary_best_score"] = score
        state["best_model"] = best_model
        state["best_model_name"] = best_model
        state["status"] = "completed"
        sync_run_fields(run_id, best_score=score, primary_best_score=score, primary_metric_name=primary,
                        best_family=best_model, active_agent_count=0)
        set_stage(run_id, "completed", active_agents=0)
        push_message(run_id, tag, f"Finished in {summary['fit_seconds']:.0f} s. {primary} (out-of-fold) = {score:.5g}. "
                                         f"Model, leaderboard and setup notebook saved to the run outputs.")
    except Exception as exc:
        if ensure_run_state_machine(run_id).state is RunState.S_CANCELLED:
            push_message(run_id, tag, "Run was stopped.")
            return
        state["status"] = "failed"
        state["error"] = str(exc)
        if not ensure_run_state_machine(run_id).is_terminal():
            transition_run_state(run_id, RunState.S_FAILED, reason=f"{vixana.SYSTEM_NAME} error: {type(exc).__name__}",
                                 reason_code="RUN_FAILED")
        sync_run_fields(run_id, active_agent_count=0)
        push_message(run_id, tag, f"Run failed: {exc}")
        logger.exception("%s run failed", vixana.SYSTEM_NAME)
    finally:
        try:
            save_run_logs_json(run_id)
        except Exception as exc:
            logger.warning("Failed to save run_logs.json for %s: %s", run_id, exc)


def _run_v4_pipeline(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    task_type_override: str | None = None,
) -> None:
    """Run the V4 experiment-driven pipeline."""
    refuse_if_ungoverned("v4_pipeline")
    from .brain.v4.v4_pipeline import V4Pipeline

    state = RUNS[run_id]
    bind_run_state_machine(
        run_id,
        RunStateMachine(run_dir=str(OUTPUTS_DIR / run_id)),
    )
    state["status"] = "running"
    state["architecture_mode"] = "v4_pipeline"
    state["architecture_version"] = "v4_pipeline"
    state["active_agent_count"] = 1
    sync_run_fields(
        run_id,
        active_agent_count=1,
        current_family="Sherlock",
    )

    try:
        pipeline = V4Pipeline(
            ollama_url=f"http://127.0.0.1:11434/api/generate",
            model_name=resolve_ollama_model(),
            output_dir=str(OUTPUTS_DIR),
        )

        def status_callback(
            event: str,
            current_round: int,
            best_score: float,
            best_model: str,
            messages: list[str],
            queue_info: dict[str, Any] | None = None,
            active_experiment: str | None = None,
            active_model: str | None = None,
            hpo_status: dict[str, Any] | None = None,
            hpo_history: list[dict[str, Any]] | None = None,
            hpo_active_trial: dict[str, Any] | None = None,
            best_selection_score: float | None = None,
            trusted_best_score: float | None = None,
            trusted_best_model: str | None = None,
            raw_best_score: float | None = None,
            raw_best_model: str | None = None,
            raw_best_model_name: str | None = None,
            raw_best_experiment_id: str | None = None,
            trusted_validation_summary: dict[str, Any] | None = None,
            ceiling_confidence: str | None = None,
            protected_retry_status: dict[str, Any] | None = None,
            protected_retry_digest_path: str | None = None,
            awareness_status: dict[str, Any] | None = None,
            big_awareness_board: dict[str, Any] | None = None,
            agent_proposals: list[dict[str, Any]] | None = None,
            team_consensus: dict[str, Any] | None = None,
            god_supervisor_decision: dict[str, Any] | None = None,
            stage3_action_plan: list[dict[str, Any]] | None = None,
            coding_agent_status: dict[str, Any] | None = None,
            coding_agent_patch_report_path: str | None = None,
        ) -> None:
            terminal_target = MACHINE_TERMINAL_STAGE_TARGETS.get(event)
            if terminal_target is None:
                stage = validate_run_stage(event)
                state["stage"] = stage
            else:
                target, _ = terminal_target
                if ensure_run_state_machine(run_id).state != target:
                    set_stage(run_id, event, active_agents=0)
                stage = state["stage"]
            state["accuracy_so_far"] = best_score
            state["best_score"] = best_score
            state["best_model_name"] = best_model
            state["trusted_best_score"] = float(trusted_best_score if trusted_best_score is not None else best_score)
            state["trusted_best_model"] = trusted_best_model if trusted_best_model is not None else best_model
            if best_selection_score is not None:
                state["best_selection_score"] = float(best_selection_score or 0.0)
            if raw_best_score is not None:
                state["raw_best_score"] = float(raw_best_score or 0.0)
            resolved_raw_model = raw_best_model_name or raw_best_model
            if resolved_raw_model is not None:
                state["raw_best_model"] = resolved_raw_model
                state["raw_best_model_name"] = resolved_raw_model
            if raw_best_experiment_id is not None:
                state["raw_best_experiment_id"] = raw_best_experiment_id
            if trusted_validation_summary is not None:
                state["trusted_validation_summary"] = dict(trusted_validation_summary)
                state["validation_backend"] = str(trusted_validation_summary.get("validation_backend", "") or "")
                state["validation_fold_scores"] = list(trusted_validation_summary.get("validation_fold_scores", []) or [])
                state["validation_refit_per_fold"] = bool(trusted_validation_summary.get("validation_refit_per_fold", False))
                state["validation_leakage_safe"] = bool(trusted_validation_summary.get("validation_leakage_safe", False))
            if ceiling_confidence is not None:
                state["ceiling_confidence"] = str(ceiling_confidence or "")
            if protected_retry_status is not None:
                state["protected_retry_status"] = dict(protected_retry_status)
            if protected_retry_digest_path is not None:
                state["protected_retry_digest_path"] = str(protected_retry_digest_path or "")
            if awareness_status is not None:
                state["awareness_status"] = dict(awareness_status)
            if big_awareness_board is not None:
                state["big_awareness_board"] = dict(big_awareness_board)
            if agent_proposals is not None:
                state["agent_proposals"] = list(agent_proposals)
            if team_consensus is not None:
                state["team_consensus"] = dict(team_consensus)
            if god_supervisor_decision is not None:
                state["god_supervisor_decision"] = dict(god_supervisor_decision)
            if stage3_action_plan is not None:
                state["stage3_action_plan"] = list(stage3_action_plan)
            if coding_agent_status is not None:
                state["coding_agent_status"] = dict(coding_agent_status)
            if coding_agent_patch_report_path is not None:
                state["coding_agent_patch_report_path"] = str(coding_agent_patch_report_path or "")
            state["agent_messages"] = list(messages)
            state["current_round"] = current_round
            if queue_info is not None:
                state["v4_queue"] = queue_info
            if active_experiment is not None:
                state["v4_active_experiment"] = active_experiment
            if active_model is not None:
                state["current_family"] = active_model
            if hpo_status is not None:
                state["hpo_status"] = hpo_status
                state["hpo_best_cv_score"] = float(hpo_status.get("best_cv_score", 0.0) or 0.0)
                state["hpo_stop_reason"] = str(hpo_status.get("stop_reason", "") or "")
            if hpo_history is not None:
                state["hpo_history"] = list(hpo_history)
            if hpo_active_trial is not None:
                state["hpo_active_trial"] = dict(hpo_active_trial)
            sync_run_fields(
                run_id,
                **({"stage": stage} if terminal_target is None else {}),
                current_family=state.get("current_family", ""),
                best_score=best_score,
                best_family=best_model or state.get("best_model_name") or "",
                best_selection_score=state.get("best_selection_score", 0.0),
                trusted_best_score=state.get("trusted_best_score", best_score),
                trusted_best_model=state.get("trusted_best_model", best_model or ""),
                raw_best_score=state.get("raw_best_score", 0.0),
                raw_best_model=state.get("raw_best_model_name", state.get("raw_best_model", "")),
                raw_best_experiment_id=state.get("raw_best_experiment_id", ""),
                active_agent_count=0 if event in {"completed", "failed", "blocked", "blocked_before_training"} else 1,
                hpo_status=state.get("hpo_status", {}),
                hpo_history=state.get("hpo_history", []),
                hpo_active_trial=state.get("hpo_active_trial", {}),
                hpo_best_cv_score=state.get("hpo_best_cv_score", 0.0),
                hpo_stop_reason=state.get("hpo_stop_reason", ""),
                trusted_validation_summary=state.get("trusted_validation_summary", {}),
                ceiling_confidence=state.get("ceiling_confidence", ""),
                protected_retry_status=state.get("protected_retry_status", {}),
                protected_retry_digest_path=state.get("protected_retry_digest_path", ""),
                validation_backend=state.get("validation_backend", ""),
                validation_fold_scores=state.get("validation_fold_scores", []),
                validation_refit_per_fold=state.get("validation_refit_per_fold", False),
                validation_leakage_safe=state.get("validation_leakage_safe", False),
                awareness_status=state.get("awareness_status", {}),
                big_awareness_board=state.get("big_awareness_board", {}),
                agent_proposals=state.get("agent_proposals", []),
                team_consensus=state.get("team_consensus", {}),
                god_supervisor_decision=state.get("god_supervisor_decision", {}),
                stage3_action_plan=state.get("stage3_action_plan", []),
                coding_agent_status=state.get("coding_agent_status", {}),
                coding_agent_patch_report_path=state.get("coding_agent_patch_report_path", ""),
            )

        result = pipeline.run(
            csv_path=str(csv_path),
            target_col=target_col,
            target_score=goal_metric,
            task_type=task_type_override,
            status_callback=status_callback,
        )

        final_best_score = float(result.get("best_score", 0.0) or 0.0)
        final_best_model = str(result.get("best_model", "") or "")
        final_raw_best_score = float(result.get("raw_best_score", final_best_score) or 0.0)
        final_raw_best_model = str(result.get("raw_best_model", final_best_model) or "")
        state["status"] = "completed"
        if ensure_run_state_machine(run_id).state != RunState.S_END_UNGOVERNED:
            transition_run_state(
                run_id,
                RunState.S_END_UNGOVERNED,
                reason="V4 pipeline completed without a confirmation event",
                reason_code="RUN_COMPLETED_UNGOVERNED",
            )
        state["best_score"] = final_best_score
        state["accuracy_so_far"] = final_best_score
        state["best_model"] = final_best_model
        state["best_model_name"] = final_best_model
        state["best_selection_score"] = float(result.get("best_selection_score", final_best_score) or 0.0)
        state["trusted_best_score"] = float(result.get("trusted_best_score", final_best_score) or 0.0)
        state["trusted_best_model"] = str(result.get("trusted_best_model", final_best_model) or "")
        state["raw_best_score"] = final_raw_best_score
        state["raw_best_model"] = final_raw_best_model
        state["raw_best_model_name"] = final_raw_best_model
        state["raw_best_experiment_id"] = str(result.get("raw_best_experiment_id", "") or "")
        state["v4_result"] = result
        state["hpo_status"] = result.get("hpo_status", state.get("hpo_status", {}))
        state["hpo_history"] = result.get("hpo_history", state.get("hpo_history", []))
        state["hpo_active_trial"] = result.get("hpo_active_trial", {})
        state["hpo_best_cv_score"] = result.get("hpo_best_cv_score", state.get("hpo_best_cv_score", 0.0))
        state["hpo_stop_reason"] = result.get("hpo_stop_reason", state.get("hpo_stop_reason", ""))
        state["trusted_validation_summary"] = result.get("trusted_validation_summary", state.get("trusted_validation_summary", {}))
        state["ceiling_confidence"] = result.get("ceiling_confidence", state.get("ceiling_confidence", ""))
        state["validation_backend"] = result.get("validation_backend", state.get("validation_backend", ""))
        state["validation_fold_scores"] = result.get("validation_fold_scores", state.get("validation_fold_scores", []))
        state["validation_refit_per_fold"] = result.get("validation_refit_per_fold", state.get("validation_refit_per_fold", False))
        state["validation_leakage_safe"] = result.get("validation_leakage_safe", state.get("validation_leakage_safe", False))
        state["target_repair_bias_report"] = result.get("target_repair_bias_report", state.get("target_repair_bias_report", {}))
        state["duplicate_grouping_audit"] = result.get("duplicate_grouping_audit", state.get("duplicate_grouping_audit", {}))
        state["ceiling_assessment"] = result.get("ceiling_assessment", state.get("ceiling_assessment", {}))
        state["ceiling_assessment_path"] = result.get("ceiling_assessment_path", state.get("ceiling_assessment_path", ""))
        state["domain_branch_comparison_path"] = result.get("domain_branch_comparison_path", state.get("domain_branch_comparison_path", ""))
        state["protected_retry_status"] = result.get("protected_retry_status", state.get("protected_retry_status", {}))
        state["protected_retry_digest_path"] = result.get("protected_retry_digest_path", state.get("protected_retry_digest_path", ""))
        state["awareness_status"] = result.get("awareness_status", state.get("awareness_status", {}))
        state["big_awareness_board"] = result.get("big_awareness_board", state.get("big_awareness_board", {}))
        state["agent_proposals"] = result.get("agent_proposals", state.get("agent_proposals", []))
        state["team_consensus"] = result.get("team_consensus", state.get("team_consensus", {}))
        state["god_supervisor_decision"] = result.get("god_supervisor_decision", state.get("god_supervisor_decision", {}))
        state["stage3_action_plan"] = result.get("stage3_action_plan", state.get("stage3_action_plan", []))
        state["coding_agent_status"] = result.get("coding_agent_status", state.get("coding_agent_status", {}))
        state["coding_agent_patch_report_path"] = result.get("coding_agent_patch_report_path", state.get("coding_agent_patch_report_path", ""))
        state["awareness_artifacts"] = result.get("awareness_artifacts", state.get("awareness_artifacts", {}))
        state["target_met"] = result.get("target_met", False)
        sync_run_fields(
            run_id,
            best_score=final_best_score,
            best_family=final_best_model,
            best_selection_score=state.get("best_selection_score", 0.0),
            trusted_best_score=state.get("trusted_best_score", final_best_score),
            trusted_best_model=state.get("trusted_best_model", final_best_model),
            raw_best_score=final_raw_best_score,
            raw_best_model=final_raw_best_model,
            raw_best_experiment_id=state.get("raw_best_experiment_id", ""),
            active_agent_count=0,
            stop_reason="target_met" if state["target_met"] else str(result.get("status", "completed")),
            trusted_validation_summary=state.get("trusted_validation_summary", {}),
            ceiling_confidence=state.get("ceiling_confidence", ""),
            validation_backend=state.get("validation_backend", ""),
            validation_fold_scores=state.get("validation_fold_scores", []),
            validation_refit_per_fold=state.get("validation_refit_per_fold", False),
            validation_leakage_safe=state.get("validation_leakage_safe", False),
            target_repair_bias_report=state.get("target_repair_bias_report", {}),
            duplicate_grouping_audit=state.get("duplicate_grouping_audit", {}),
            ceiling_assessment=state.get("ceiling_assessment", {}),
            ceiling_assessment_path=state.get("ceiling_assessment_path", ""),
            domain_branch_comparison_path=state.get("domain_branch_comparison_path", ""),
            protected_retry_status=state.get("protected_retry_status", {}),
            protected_retry_digest_path=state.get("protected_retry_digest_path", ""),
            awareness_status=state.get("awareness_status", {}),
            big_awareness_board=state.get("big_awareness_board", {}),
            agent_proposals=state.get("agent_proposals", []),
            team_consensus=state.get("team_consensus", {}),
            god_supervisor_decision=state.get("god_supervisor_decision", {}),
            stage3_action_plan=state.get("stage3_action_plan", []),
            coding_agent_status=state.get("coding_agent_status", {}),
            coding_agent_patch_report_path=state.get("coding_agent_patch_report_path", ""),
            awareness_artifacts=state.get("awareness_artifacts", {}),
        )

    except Exception as exc:
        logger.error("V4 pipeline failed for run %s: %s", run_id, exc, exc_info=True)
        state["status"] = "error"
        state["error"] = str(exc)
        transition_run_state(
            run_id,
            RunState.S_FAILED,
            reason=f"V4 execution error: {type(exc).__name__}",
            reason_code="RUN_FAILED",
        )
        sync_run_fields(run_id, active_agent_count=0, stop_reason="v4_pipeline_failed")


def run_legacy_linear_pipeline(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    max_minutes: int,
    forced_hypotheses: list[dict[str, Any]] | None = None,
    improvement_note: str = "",
    final_test_path: Path | None = None,
    task_type_override: str | None = None,
) -> None:
    refuse_if_ungoverned("legacy_linear")
    state = RUNS[run_id]
    live_state, stop_event = ensure_run_runtime(run_id)
    stop_event.clear()
    live_state._apply_validated_stage("queued"); live_state.update(scientific_cycle=0, current_family="", current_trial=0, family_trials_used=0, families_tried=[])
    state["source_csv_path"] = str(csv_path)
    state["final_test_csv_path"] = str(final_test_path) if final_test_path else state.get("final_test_csv_path", "")
    state["target_col"] = target_col
    state["goal_metric"] = goal_metric
    state["max_minutes"] = max_minutes
    state["task_type_override"] = task_type_override or ""
    run_dir = OUTPUTS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    config = load_swarm_config()
    brain_model = resolve_ollama_model(config)
    search_config = config.get("external_search", {})
    scientific_config = config.get("scientific_loop", {})
    knowledge_registry = KnowledgeRegistry(BASE_DIR)
    kb_runtime = KBRuntime(BASE_DIR / "knowledge_base")

    profiler = DataProfiler()
    skill_injector = SkillInjector(BASE_DIR / "skills")
    memory = MemoryRecorder(DATA_DIR / "memory.db")
    clue_ledger = ClueLedger(DATA_DIR / "memory.db")
    sherlock = SherlockAgent(knowledge_registry=knowledge_registry, model_name=brain_model)
    target_guard = TargetGuard()
    data_quality_guard = DataQualityGuard()
    leakage_guard = LeakageGuard()
    search_engine = SearchEngine(
        knowledge_registry=knowledge_registry,
        timeout=int(search_config.get("timeout_seconds", 12)),
        default_limit_per_source=int(search_config.get("default_limit_per_source", 4)),
        hard_case_limit_per_source=int(search_config.get("hard_case_limit_per_source", 6)),
        max_external_leads=int(search_config.get("max_external_leads", 8)),
    )
    timeseries_engine = TimeSeriesEngine(knowledge_registry=knowledge_registry)
    model_availability_guard = ModelAvailabilityGuard()
    orchestrator = HypothesisOrchestrator(model_name=brain_model)
    engineer = FeatureEngineer()
    hpo = HPOSearcher()
    trainer = TrainingEngine()
    plateau_awareness = PlateauAwareness(knowledge_registry=knowledge_registry)
    ensembler = EnsembleBuilder()
    evaluator = QualityEvaluator()
    reporter = ReportWriter(model_name=brain_model)
    feature_hypothesis_engine = FeatureHypothesisEngine()
    encoding_tournament = EncodingStrategyTournament()
    feature_ablation = FeatureAblation()
    baseline_suite = BaselineSuite()
    threshold_optimizer = ThresholdOptimizer()
    clue_reporter = ClueLearningReport()
    target_not_met_controller = TargetNotMetController(kb_runtime)
    debate_skill = AdversarialSelfChatSkill(model_name=brain_model)
    physics_math_agent = PhysicsMathAgent()
    best_keeper = BestModelKeeper()
    hermes_client = HermesClient(load_hermes_config())
    hermes_sidecar = HermesAgentSidecar(hermes_client)
    hermes_supervisor = HermesSupervisorReviewer(hermes_client)
    state["hermes_diagnostics"] = dict(hermes_client.last_diagnostics)
    state["hermes_reviews"] = []
    append_trace_event(run_id, run_dir, "hermes_available", **state["hermes_diagnostics"])

    def record_hermes_review(event_name: str, review: dict[str, Any]) -> dict[str, Any]:
        normalized = {
            "event": event_name,
            "available": bool(review.get("available", False)),
            "agent_name": str(review.get("agent_name", "")),
            "suggestions": list(review.get("suggestions", []) or []),
            "warnings": list(review.get("warnings", []) or []),
            "skill_ideas": list(review.get("skill_ideas", []) or []),
            "confidence": float(review.get("confidence", 0.0) or 0.0),
            "raw_response": str(review.get("raw_response", "")),
        }
        for key in ["review", "next_cycle_recommendations", "new_skill_suggestions", "risks", "should_force_nn", "should_try_physics", "should_start_new_cycle"]:
            if key in review:
                normalized[key] = review[key]
        state.setdefault("hermes_reviews", []).append(normalized)
        state["hermes_diagnostics"] = dict(hermes_client.last_diagnostics)
        reviews_path = run_dir / "hermes_reviews.json"
        save_json(reviews_path, {"reviews": state["hermes_reviews"], "diagnostics": state["hermes_diagnostics"]})
        state["artifacts"]["hermes_reviews_path"] = str(reviews_path)
        append_trace_event(
            run_id,
            run_dir,
            event_name,
            available=normalized["available"],
            agent_name=normalized["agent_name"],
            suggestion_count=len(normalized["suggestions"]),
            warning_count=len(normalized["warnings"]),
            skill_idea_count=len(normalized["skill_ideas"]),
            confidence=normalized["confidence"],
            diagnostics=state["hermes_diagnostics"],
        )
        for skill_idea in normalized["skill_ideas"]:
            append_trace_event(run_id, run_dir, "hermes_skill_suggestion", agent_name=normalized["agent_name"], skill_idea=skill_idea)
        return normalized

    def is_protected_neural_hypothesis(hypothesis: MLHypothesis | dict[str, Any]) -> bool:
        if isinstance(hypothesis, MLHypothesis):
            return bool(hypothesis.force_neural or hypothesis.protected_candidate or hypothesis.must_train)
        return bool(hypothesis.get("force_neural") or hypothesis.get("protected_candidate") or hypothesis.get("must_train"))

    def mark_forced_neural(candidate: dict[str, Any], source: str = "plateau_stuck_override") -> dict[str, Any]:
        return {
            **candidate,
            "force_neural": True,
            "protected_candidate": True,
            "must_train": True,
            "source": source,
        }

    def promote_candidate_to_keeper(
        *,
        model: Any,
        score: float,
        model_name: str,
        params: dict[str, Any],
        history: list[dict[str, Any]],
        hypothesis_record: MLHypothesis | dict[str, Any],
        actual_hpo_space: dict[str, Any],
        hypothesis_feature_names: list[str],
        evaluated_index: int | None = None,
        source: str = "validation",
    ) -> bool:
        nonlocal best_score, best_model, best_model_name, best_history, best_params, best_hypothesis, best_actual_hpo_space, feature_names, previous_best
        hypothesis_payload = hypothesis_record.to_runtime_candidate() if isinstance(hypothesis_record, MLHypothesis) else dict(hypothesis_record)
        accepted = best_keeper.promote(
            model_object=model,
            score=float(score),
            model_name=model_name,
            params=params,
            hypothesis_id=str(hypothesis_payload.get("hypothesis_id", "")),
            feature_names=hypothesis_feature_names,
            source=source,
        )
        if accepted:
            previous_best = best_score if best_score != float("-inf") else 0.0
            best_score = float(best_keeper.score)
            best_model = best_keeper.model_object
            best_model_name = best_keeper.model_name
            best_history = list(history)
            best_params = dict(best_keeper.params)
            best_hypothesis = hypothesis_payload
            best_actual_hpo_space = dict(actual_hpo_space)
            feature_names = list(best_keeper.feature_names)
            bundle.scaler = best_model.named_steps["preprocessor"] if hasattr(best_model, "named_steps") and "preprocessor" in best_model.named_steps else bundle.scaler
            bundle.feature_names = feature_names
            bundle.transformed_frame = None
            bundle.column_policy = profile
            bundle.prepared_columns = list(prepared_train_raw.columns)
            bundle.dropped_columns = list(profile.get("drop_columns", []))
            bundle.raw_state = raw_state
            promote_best_result(run_id, score=float(best_keeper.score), model_name=best_keeper.model_name, evaluated_finalists=evaluated_index)
            append_trace_event(
                run_id,
                run_dir,
                "candidate_promoted",
                model_name=model_name,
                score=float(score),
                hypothesis_id=hypothesis_payload.get("hypothesis_id", ""),
                source=source,
            )
        else:
            append_trace_event(
                run_id,
                run_dir,
                "candidate_rejected_lower_than_best",
                model_name=model_name,
                score=float(score),
                best_score=best_keeper.score_or_zero(),
                hypothesis_id=hypothesis_payload.get("hypothesis_id", ""),
                source=source,
            )
        return accepted

    def record_debate(checkpoint: str, context: dict[str, Any]) -> dict[str, Any]:
        decision = debate_skill.debate(checkpoint, context)
        state["current_debate_phase"] = checkpoint
        state["current_debate_winner"] = decision.get("winner", "")
        state.setdefault("debate_trace", []).append(
            {
                "checkpoint": checkpoint,
                "context": context,
                "winner": decision.get("winner", ""),
                "recommended_action": decision.get("recommended_action", ""),
            }
        )
        state.setdefault("debate_decisions", []).append(decision)
        sync_run_fields(
            run_id,
            current_debate_phase=checkpoint,
            current_debate_winner=decision.get("winner", ""),
            lean_tabular_mode=bool(state.get("lean_tabular_mode", False)),
        )
        push_message(
            run_id,
            "ProposerAgent",
            f"{checkpoint}: propose {decision.get('recommended_action', 'unknown')} from evidence {decision.get('evidence_used', [])[:3]}.",
        )
        push_message(
            run_id,
            "SkepticAgent",
            f"{checkpoint}: reject {decision.get('rejected_action', 'unknown')} because {decision.get('reason_for_rejection', 'insufficient evidence')}.",
        )
        write_debate_artifacts(run_id, run_dir)
        return decision

    raw_df = pd.read_csv(csv_path)
    target_threshold = resolve_goal_metric(goal_metric)
    state["target_score"] = float(target_threshold)
    quality_result = data_quality_guard.inspect_and_clean(raw_df, target_col)
    save_json(run_dir / "data_quality_guard.json", quality_result.to_dict())
    state["artifacts"]["data_quality_guard_path"] = str(run_dir / "data_quality_guard.json")
    if quality_result.dropped_row_indices:
        raw_df = quality_result.cleaned_df
        push_message(run_id, "SherlockAgent", quality_result.warnings[0])
        append_node_output(
            run_id,
            "sherlock",
            "quality_guard = drop_malformed_rows(df)",
            json.dumps(quality_result.to_dict(), default=str),
        )
    target_guard_result = target_guard.inspect(raw_df[target_col], target_col, len(raw_df))
    if task_type_override in {"classification", "regression"}:
        target_guard_result["inferred_task"] = task_type_override
        target_guard_result["user_task_type_override"] = task_type_override
        target_guard_result.setdefault("warnings", []).append(f"User selected task type override: {task_type_override}.")
        append_trace_event(run_id, run_dir, "task_type_override_applied", task_type=task_type_override, target_col=target_col)
    if target_guard_result["target_status"] == "suspicious" and target_guard_result["risk"] == "target_may_contain_row_indices_or_mixed_binary_and_index_values":
        raw_df, repaired, repair_msg = target_guard.auto_repair_target(raw_df, target_col)
        if repaired:
            push_message(run_id, "TargetGuard", f"Auto-repairing target: {repair_msg}")
            append_node_output(run_id, "sherlock", f"target_guard = auto_repair(df, '{target_col}')", f"Result: {repair_msg}")
            # Re-inspect after cleaning
            target_guard_result = target_guard.inspect(raw_df[target_col], target_col, len(raw_df))
            if task_type_override in {"classification", "regression"}:
                target_guard_result["inferred_task"] = task_type_override
                target_guard_result["user_task_type_override"] = task_type_override
            
    save_json(run_dir / "target_guard.json", target_guard_result)
    state["artifacts"]["target_guard_path"] = str(run_dir / "target_guard.json")
    if target_guard_result["target_status"] == "suspicious":
        run_trust_status = {
            "trusted": False,
            "production_ready": False,
            "blocking_issues": ["suspicious_target_distribution"],
            "warnings": target_guard_result.get("warnings", []),
            "required_user_action": "confirm_clean_target_column",
        }
        save_json(run_dir / "run_trust_status.json", run_trust_status)
        state["artifacts"]["run_trust_status_path"] = str(run_dir / "run_trust_status.json")
        set_stage(run_id, "blocked", active_agents=0)
        push_message(run_id, "Vixana", f"Target guard blocked training: {target_guard_result['risk']}.")
        raise SuspiciousTargetError(
            "Suspicious target distribution detected. Please confirm the correct target column or provide a cleaned target."
        )

    set_stage(run_id, "target_guard", active_agents=1)
    push_message(run_id, "TargetGuard", f"Target column '{target_col}' passed safety checks.")
    brain_v2_mode = resolve_brain_v2_mode()
    state["brain_v2_enabled"] = brain_v2_mode != "disabled"
    state["brain_v2_mode"] = brain_v2_mode
    if brain_v2_mode == "dry_run":
        set_stage(run_id, "brain_v2_planning", active_agents=1)
        push_message(run_id, "AdaptiveBranchingBrain", "Brain V2 dry-run planning is enabled. Existing training/export flow remains authoritative.")
        run_brain_v2_dry_run(
            run_id=run_id,
            run_dir=run_dir,
            dataframe=raw_df,
            target_col=target_col,
            state=state,
            target_score=target_threshold,
            memory_matches=[],
            skills_matched=[],
            hermes_sidecar=hermes_sidecar,
            record_hermes_review_fn=record_hermes_review,
        )
    set_stage(run_id, "sherlock")
    push_message(run_id, "SherlockAgent", "Observing raw dataset clues before preprocessing.")
    sherlock_clues = sherlock.observe(raw_df, target_col)
    append_node_output(
        run_id,
        "sherlock",
        "clues = SherlockAgent.observe(df, target_col)",
        f"task_type_guess = {sherlock_clues.get('task_type_guess')}",
        f"time_candidates = {sherlock_clues.get('datetime_cols', [])}",
        f"high_cardinality_cols = {sherlock_clues.get('high_cardinality_cols', [])}",
        f"text_like_cols = {sherlock_clues.get('text_like_cols', [])}",
        f"leakage_suspects = {sherlock_clues.get('leakage_suspects', [])}",
    )
    push_message(run_id, "SherlockAgent", "Reasoning over dataset clues and generating structured deductions.")
    sherlock_deduction = sherlock.reason(sherlock_clues)
    state["sherlock_deduction"] = sherlock_deduction
    state["sherlock_summary"] = sherlock_deduction.get("sherlock_summary")
    state["search_needed"] = bool(sherlock_deduction.get("search_needed"))
    state["time_series_profile"] = sherlock_deduction.get("time_series_profile")
    state["validation_strategy"] = sherlock_deduction.get("time_series_profile", {}).get("validation_required", "standard")
    state["lean_tabular_mode"] = debate_skill.should_enable({"task_type": sherlock_deduction.get("task_type", sherlock_clues.get("task_type_guess", ""))}, {**sherlock_deduction, **sherlock_clues})
    sync_run_fields(run_id, lean_tabular_mode=bool(state["lean_tabular_mode"]))
    push_message(run_id, "SherlockAgent", sherlock_deduction.get("sherlock_summary", "Sherlock deduction completed."))
    if state["lean_tabular_mode"]:
        push_message(run_id, "Vixana", "Lean tabular mode is active for this run. Vixana will prefer simpler evidence-backed branches.")
    if sherlock_deduction.get("time_series_profile", {}).get("is_time_series"):
        push_message(
            run_id,
            "SherlockAgent",
            "Time feature detected. Vixana should use time-series processing, leakage-safe validation, and temporal features for this run.",
        )
    append_node_output(
        run_id,
        "sherlock",
        "deduction = SherlockAgent.reason(clues)",
        json.dumps(sherlock_deduction, default=str),
    )
    save_json(run_dir / "sherlock_deduction.json", sherlock_deduction)
    state["artifacts"]["sherlock_deduction_path"] = str(run_dir / "sherlock_deduction.json")
    record_hermes_review("hermes_sherlock_review", hermes_sidecar.review_sherlock_output(sherlock_clues, sherlock_deduction))
    sherlock_kb = kb_runtime.query(
        {
            "task_type": sherlock_deduction.get("task_type", sherlock_clues.get("task_type_guess", "classification")),
            "metric": "accuracy" if sherlock_deduction.get("task_type", "").startswith("binary") or sherlock_deduction.get("task_type") == "classification" else "r2",
            "target_score": target_threshold,
            "best_score": state.get("best_score", 0.0),
            "score_gap": target_threshold - state.get("best_score", 0.0),
            "dataset_profile": sherlock_clues,
            "sherlock_deduction": sherlock_deduction,
            "plateau_events": [],
            "failed_models": [],
            "successful_clues": [],
            "current_errors": {},
            "available_libraries": kb_runtime.available_libraries(),
        },
        "after_sherlock",
    )
    record_kb_state(run_id, run_dir, "after_sherlock", sherlock_kb)
    if sherlock_kb["synthesis"].get("matched_card_ids"):
        push_message(
            run_id,
            "SherlockAgent",
            f"Knowledge base matched: {', '.join(sherlock_kb['synthesis']['matched_card_ids'][:4])}.",
        )

    if sherlock_deduction.get("search_needed") and not state["lean_tabular_mode"]:
        set_stage(run_id, "search")
        push_message(run_id, "SearchEngine", "Planning privacy-safe external search from Sherlock deductions.")
        search_query_plan, search_synthesis = search_engine.plan_and_search(sherlock_deduction, sherlock_clues)
        state["search_query_plan"] = search_query_plan
        state["search_results"] = search_synthesis
        state["search_recommendations"] = search_synthesis.get("best_external_leads", [])
        push_message(run_id, "SearchEngine", search_synthesis.get("summary", "Search completed."))
        push_message(
            run_id,
            "SearchEngine",
            f"External search budget: {search_query_plan.get('estimated_raw_result_budget', 0)} raw results across {search_query_plan.get('limit_per_source', 0)} results per source.",
        )
        append_node_output(
            run_id,
            "search",
            "query_plan = SearchEngine.plan(...)",
            json.dumps(search_query_plan, default=str),
            "synthesis = SearchEngine.synthesize(...)",
            json.dumps(search_synthesis, default=str),
        )
        save_json(run_dir / "search_query_plan.json", search_query_plan)
        save_json(run_dir / "search_recommendations.json", search_synthesis)
        state["artifacts"]["search_query_plan_path"] = str(run_dir / "search_query_plan.json")
        state["artifacts"]["search_recommendations_path"] = str(run_dir / "search_recommendations.json")
    else:
        search_query_plan = {}
        search_synthesis = {}
        if sherlock_deduction.get("search_needed") and state["lean_tabular_mode"]:
            push_message(run_id, "SearchEngine", "Lean tabular mode skipped external search because no text-heavy or time-series signal justified it.")

    if sherlock_deduction.get("time_series_profile", {}).get("is_time_series"):
        set_stage(run_id, "timeseries")
        push_message(run_id, "TimeSeriesEngine", "Temporal structure detected. Preparing leakage-safe time-aware plan.")
        df, temporal_reasoning = timeseries_engine.reason_and_prepare(raw_df, target_col, sherlock_deduction)
        state["time_series_profile"] = temporal_reasoning
        state["validation_strategy"] = temporal_reasoning.get("validation_strategy", "chronological_split")
        push_message(run_id, "TimeSeriesEngine", temporal_reasoning.get("summary", "Temporal plan ready."))
        append_node_output(
            run_id,
            "timeseries",
            "temporal_plan = TimeSeriesEngine.reason_and_prepare(df, target_col, sherlock_deduction)",
            json.dumps(temporal_reasoning, default=str),
        )
        save_json(run_dir / "time_series_profile.json", temporal_reasoning)
        state["artifacts"]["time_series_profile_path"] = str(run_dir / "time_series_profile.json")
    else:
        df = raw_df.copy()
        temporal_reasoning = {}

    set_stage(run_id, "profile")
    push_message(run_id, "DataProfiler", "Loading dataset and generating profile.")
    df, profile = profiler.profile(
        csv_path,
        target_col,
        sherlock_hints={
            **sherlock_deduction,
            "target_guard": target_guard_result,
            "column_policy": leakage_guard.inspect(df, target_col),
        },
        preloaded_df=df,
    )
    append_node_output(
        run_id,
        "profile",
        "import pandas as pd",
        f"df = pd.read_csv('{csv_path.name}')",
        f"target_col = '{target_col}'",
        f"task_type = '{profile['task_type']}'",
        f"shape = ({profile['n_rows']}, {profile['n_cols']})",
    )
    save_json(run_dir / "profile.json", profile)
    column_policy = leakage_guard.inspect(df, target_col)
    profile.update(column_policy)
    save_json(run_dir / "profile.json", profile)
    state["profile"] = profile
    state["lean_tabular_mode"] = debate_skill.should_enable(profile, {**sherlock_deduction, **sherlock_clues})
    sync_run_fields(run_id, lean_tabular_mode=bool(state["lean_tabular_mode"]))
    state["artifacts"]["column_policy_path"] = str(run_dir / "profile.json")

    set_stage(run_id, "physics_math")
    push_message(run_id, "PhysicsMathAgent", "Checking for physics/math structure before feature engineering.")
    physics_feature_df = df.drop(columns=[target_col], errors="ignore")
    physics_profile = {
        **profile,
        "n_cols": int(len(physics_feature_df.columns)),
        "n_features": int(len(physics_feature_df.columns)),
        "dtypes": {k: str(v) for k, v in physics_feature_df.dtypes.to_dict().items()},
        "missing_pct": (physics_feature_df.isnull().mean() * 100.0).round(4).to_dict(),
    }
    physics_result = physics_math_agent.run(physics_feature_df, physics_profile, sherlock_deduction)
    append_trace_event(
        run_id,
        run_dir,
        "physics_math_applied",
        applied=bool(physics_result.get("decision", {}).get("apply")),
        reason=physics_result.get("decision", {}).get("reason", ""),
    )
    physics_report = {
        "signature": physics_result.get("signature", {}),
        "decision": physics_result.get("decision", {}),
        "new_feature_names": physics_result.get("new_feature_names", []),
        "conservation_flags": physics_result.get("conservation_flags", {}),
        "log": physics_result.get("log", []),
    }
    save_json(run_dir / "physics_math_report.json", json.loads(json.dumps(physics_report, default=str)))
    state["artifacts"]["physics_math_report_path"] = str(run_dir / "physics_math_report.json")
    if physics_result.get("decision", {}).get("apply") and physics_result.get("new_feature_names"):
        append_trace_event(
            run_id,
            run_dir,
            "physics_math_features_added",
            feature_count=len(physics_result.get("new_feature_names", [])),
            feature_names=physics_result.get("new_feature_names", []),
        )
        enriched_features = physics_result["enriched_df"]
        df = pd.concat([enriched_features, df[target_col]], axis=1)
        profile = {
            **physics_result["updated_profile"],
            "n_cols": int(len(df.columns)),
            "n_features": max(int(len(df.columns)) - 1, 0),
            "dtypes": {k: str(v) for k, v in df.dtypes.to_dict().items()},
            "missing_pct": (df.isnull().mean() * 100.0).round(4).to_dict(),
            "target_col": target_col,
        }
        state["profile"] = profile
        save_json(run_dir / "profile.json", profile)
        push_message(
            run_id,
            "PhysicsMathAgent",
            f"Added {len(physics_result['new_feature_names'])} physics/math feature(s): {', '.join(physics_result['new_feature_names'][:6])}.",
        )
        append_node_output(
            run_id,
            "features",
            "physics_result = PhysicsMathAgent.run(feature_df, profile, sherlock_deduction)",
            json.dumps(physics_report, default=str),
        )
    else:
        push_message(
            run_id,
            "PhysicsMathAgent",
            physics_result.get("decision", {}).get("reason", "No physics/math feature pass applied."),
        )
        append_node_output(
            run_id,
            "features",
            "physics_result = PhysicsMathAgent.run(feature_df, profile, sherlock_deduction)",
            json.dumps(physics_report, default=str),
        )

    record_hermes_review(
        "hermes_physics_review",
        hermes_sidecar.review_physics_math_features(profile, physics_result.get("new_feature_names", [])),
    )

    feature_kb = kb_runtime.query(
        {
            "task_type": profile.get("task_type", "classification"),
            "metric": "accuracy" if profile.get("task_type") == "classification" else "r2",
            "target_score": target_threshold,
            "best_score": state.get("best_score", 0.0),
            "score_gap": target_threshold - state.get("best_score", 0.0),
            "dataset_profile": profile,
            "sherlock_deduction": sherlock_deduction,
            "plateau_events": state.get("plateau_events", []),
            "failed_models": [],
            "successful_clues": state.get("clue_ledger", []),
            "current_errors": {},
            "available_libraries": kb_runtime.available_libraries(),
        },
        "before_feature_engineering",
    )
    record_kb_state(run_id, run_dir, "before_feature_engineering", feature_kb)
    if profile.get("id_like_columns"):
        push_message(run_id, "FeatureEngineer", f"ID-like columns removed: {', '.join(profile['id_like_columns'])}.")
    if profile.get("high_cardinality_strategy"):
        push_message(run_id, "FeatureEngineer", "High-cardinality categorical strategy selected.")
    if profile.get("requires_group_validation") or state.get("time_series_profile", {}).get("is_time_series"):
        push_message(run_id, "Vixana", "Leakage-safe validation active.")
    if feature_kb["retrieval"].get("recommended_next_actions"):
        push_message(
            run_id,
            "FeatureEngineer",
            "Knowledge base suggested: " + ", ".join(feature_kb["retrieval"]["recommended_next_actions"][:3]) + ".",
        )
    record_debate(
        "post_profile",
        {
            "lean_tabular_mode": bool(state.get("lean_tabular_mode")),
            "search_needed": bool(state.get("search_needed")),
            "task_type": profile.get("task_type", "classification"),
            "target_gap": float(target_threshold - resolve_authoritative_best_score(run_id)),
        },
    )
    memory.record_sherlock_deduction(run_id, profile, sherlock_deduction)
    if search_query_plan or search_synthesis:
        memory.record_search_results(run_id, profile, search_query_plan, search_synthesis)
    for warning in profile.get("warnings", []):
        push_message(run_id, "DataProfiler", warning)

    set_stage(run_id, "skill_injection")
    push_message(run_id, "SkillInjector", "Evaluating built-in skills against the dataset profile.")
    matched_skills = skill_injector.match_skills(profile)
    append_trace_event(run_id, run_dir, "skill_loaded_count", skill_count=len(matched_skills))
    if state.get("lean_tabular_mode"):
        matched_skills = matched_skills[:2]
    base_skill_stack = ["sherlock_holmes", "adversarial_self_chat"]
    if not state.get("lean_tabular_mode"):
        base_skill_stack.extend(["stuck_sign_escape", "vixana-clue-swarm-escalation", "custom_neural_architect"])
    state["brain_skill_stack"] = list(dict.fromkeys([*base_skill_stack, *[skill.get("name", "") for skill in matched_skills if skill.get("name")]]))
    append_trace_event(
        run_id,
        run_dir,
        "skill_matched_count",
        matched_count=len(matched_skills),
        brain_skill_stack=state["brain_skill_stack"],
    )
    push_message(run_id, "SkillInjector", f"Matched {len(matched_skills)} skill(s).")
    append_node_output(
        run_id,
        "hypothesis",
        "skills = load_yaml_skills()",
        f"matched_skills = {[skill.get('name') for skill in matched_skills]}",
    )

    set_stage(run_id, "memory_recall")
    push_message(run_id, "MemoryRecorder", "Recalling similar historical runs from local memory.")
    similar_runs = memory.recall_similar(profile)
    append_trace_event(run_id, run_dir, "sqlite_memory_matches", match_count=len(similar_runs))
    push_message(run_id, "MemoryRecorder", f"Retrieved {len(similar_runs)} similar run(s).")
    append_node_output(run_id, "hypothesis", f"similar_runs = {len(similar_runs)}")
    obsidian_lessons = OBSIDIAN_MEMORY.recall(profile)
    state["obsidian_diagnostics"] = dict(OBSIDIAN_MEMORY.last_diagnostics)
    append_trace_event(run_id, run_dir, "obsidian_available", **state["obsidian_diagnostics"])
    append_trace_event(run_id, run_dir, "obsidian_matches", match_count=len(obsidian_lessons), matches=obsidian_lessons)
    state["obsidian_memory"] = obsidian_lessons
    sherlock_deduction["obsidian_memory"] = obsidian_lessons
    if obsidian_lessons:
        push_message(run_id, "MemoryRecorder", f"Loaded {len(obsidian_lessons)} Obsidian memory hint(s) for the swarm context.")
        append_node_output(run_id, "hypothesis", "obsidian_memory = local_markdown_recall()", json.dumps(obsidian_lessons, default=str))
    elif OBSIDIAN_MEMORY.available():
        push_message(run_id, "MemoryRecorder", "Obsidian memory vault is connected, but no Vixana-specific hints matched this run yet.")

    set_stage(run_id, "features")
    push_message(run_id, "FeatureEngineer", "Designing hypothesis-driven feature families and encoding strategies.")
    train_df, val_df, validation_strategy = split_dataset(
        df,
        target_col,
        profile,
        column_policy=profile,
        time_series_profile=state.get("time_series_profile") or {},
    )
    state["validation_strategy"] = validation_strategy
    baseline_report = baseline_suite.evaluate(
        train_df,
        val_df,
        target_col,
        profile,
        time_series_profile=state.get("time_series_profile") or {},
        user_benchmark=state.get("user_benchmark"),
    )
    save_json(run_dir / "baseline_suite.json", baseline_report)
    state["artifacts"]["baseline_suite_path"] = str(run_dir / "baseline_suite.json")
    majority_baseline = float(baseline_report.get("majority_class_baseline", 0.0) or 0.0)
    push_message(run_id, "FeatureEngineer", f"Baseline suite ready. Majority baseline is {majority_baseline:.4f}.")

    feature_hypotheses = feature_hypothesis_engine.generate(df, target_col, profile, sherlock_deduction=sherlock_deduction)
    if state.get("lean_tabular_mode"):
        feature_hypotheses = debate_skill.prioritize_feature_hypotheses(feature_hypotheses)
    save_json(run_dir / "feature_hypotheses.json", {"feature_hypotheses": feature_hypotheses})
    state["artifacts"]["feature_hypotheses_path"] = str(run_dir / "feature_hypotheses.json")
    append_node_output(run_id, "features", json.dumps(feature_hypotheses, default=str))

    encoding_report = encoding_tournament.run(
        train_df,
        val_df,
        target_col,
        profile,
        time_series_profile=state.get("time_series_profile") or {},
    )
    if state.get("lean_tabular_mode"):
        encoding_report.update(debate_skill.select_encoding_branches(encoding_report))
    strategy_map = encoding_report.get("best_strategy_map") or {}
    if strategy_map:
        profile.setdefault("high_cardinality_strategy", {}).update(strategy_map)
        push_message(run_id, "FeatureEngineer", f"Encoding tournament selected a mixed strategy map for high-cardinality categoricals: {strategy_map}.")
    elif encoding_report.get("best_strategy"):
        for column in profile.get("high_cardinality_cols", []):
            profile.setdefault("high_cardinality_strategy", {})[column] = encoding_report["best_strategy"]
        push_message(run_id, "FeatureEngineer", f"Encoding tournament selected {encoding_report['best_strategy']} for high-cardinality categoricals.")
        if encoding_report.get("fallback_strategy"):
            push_message(run_id, "FeatureEngineer", f"Lean fallback encoding kept: {encoding_report['fallback_strategy']}.")
    save_json(run_dir / "encoding_experiment_results.json", encoding_report)
    state["artifacts"]["encoding_experiment_results_path"] = str(run_dir / "encoding_experiment_results.json")
    append_node_output(run_id, "features", json.dumps(encoding_report, default=str))

    train_df, val_df, feature_ablation_results = feature_ablation.run(
        train_df,
        val_df,
        target_col,
        profile,
        feature_hypotheses,
        time_series_profile=state.get("time_series_profile") or {},
    )
    if state.get("lean_tabular_mode"):
        feature_selection = debate_skill.select_feature_results(feature_ablation_results)
        selected_names = set(feature_selection["selected_names"])
        if selected_names and len(selected_names) < sum(1 for item in feature_ablation_results if item.get("kept")):
            selected_hypotheses = [item for item in feature_hypotheses if item.get("name") in selected_names]
            train_df, val_df, feature_ablation_results = feature_ablation.run(
                train_df,
                val_df,
                target_col,
                profile,
                selected_hypotheses,
                time_series_profile=state.get("time_series_profile") or {},
            )
            feature_selection = debate_skill.select_feature_results(feature_ablation_results)
        state["feature_selection_summary"] = feature_selection
    save_json(run_dir / "feature_ablation.json", {"feature_families": feature_ablation_results})
    save_json(run_dir / "feature_family_results.json", {"feature_families": feature_ablation_results})
    state["artifacts"]["feature_ablation_path"] = str(run_dir / "feature_ablation.json")
    state["artifacts"]["feature_family_results_path"] = str(run_dir / "feature_family_results.json")
    for result in feature_ablation_results:
        push_message(
            run_id,
            "FeatureEngineer",
            f"Feature family {result['feature_family']} {'kept' if result['kept'] else 'discarded'} with score delta {result['score_delta']:.4f}.",
        )
    if state.get("lean_tabular_mode"):
        summary = state.get("feature_selection_summary", {})
        if summary.get("selected_names"):
            push_message(run_id, "FeatureEngineer", f"Lean tabular mode retained feature families: {', '.join(summary['selected_names'])}.")
        if summary.get("harmful_names"):
            push_message(run_id, "FeatureEngineer", f"Lean tabular mode excluded harmful feature families: {', '.join(summary['harmful_names'])}.")
    append_node_output(run_id, "features", json.dumps(feature_ablation_results, default=str))

    model_kb = kb_runtime.query(
        {
            "task_type": profile.get("task_type", "classification"),
            "metric": "accuracy" if profile.get("task_type") == "classification" else "r2",
            "target_score": target_threshold,
            "best_score": state.get("best_score", 0.0),
            "score_gap": target_threshold - state.get("best_score", 0.0),
            "dataset_profile": profile,
            "sherlock_deduction": sherlock_deduction,
            "plateau_events": state.get("plateau_events", []),
            "failed_models": [],
            "successful_clues": state.get("clue_ledger", []),
            "current_errors": {},
            "available_libraries": kb_runtime.available_libraries(),
        },
        "before_hpo",
    )
    kb_experiments = target_not_met_controller.generator.generate(
        dataset_profile=profile,
        sherlock_deduction=sherlock_deduction,
        target_not_met={"target_score": target_threshold, "primary_metric": "accuracy" if profile.get("task_type") == "classification" else "r2"},
        retrieved_cards=model_kb["retrieval"].get("matched_cards", []),
        clue_ledger=state.get("clue_ledger", []),
    )
    if state.get("lean_tabular_mode"):
        strongest_delta = 0.0
        if state.get("feature_selection_summary", {}).get("selected"):
            strongest_delta = max(float(item.get("score_delta", 0.0)) for item in state["feature_selection_summary"]["selected"])
        pre_supervisor_decision = record_debate(
            "pre_supervisor",
            {
                "strongest_feature_delta": strongest_delta,
                "best_encoding_strategy": encoding_report.get("best_strategy", ""),
                "target_gap": float(target_threshold - resolve_authoritative_best_score(run_id)),
                "lean_tabular_mode": True,
            },
        )
        if pre_supervisor_decision.get("recommended_action") == "keep_pipeline_simple":
            kb_experiments = debate_skill.filter_followup_experiments(kb_experiments)[:2]
        else:
            kb_experiments = debate_skill.filter_followup_experiments(kb_experiments)
    record_kb_state(run_id, run_dir, "before_hpo", model_kb, kb_experiments)

    raw_engineer = FeatureEngineer()
    prepared_train_raw, raw_state = raw_engineer.prepare_raw_frame(
        train_df.drop(columns=[target_col]),
        profile,
        time_series_profile=state.get("time_series_profile") or {},
        drop_columns=profile.get("drop_columns", []),
        fit=True,
    )
    prepared_val_raw, _ = raw_engineer.prepare_raw_frame(
        val_df.drop(columns=[target_col]),
        profile,
        time_series_profile=state.get("time_series_profile") or {},
        drop_columns=profile.get("drop_columns", []),
        fit=False,
        state=raw_state,
    )
    y_train = train_df[target_col].reset_index(drop=True)
    y_val = val_df[target_col].reset_index(drop=True)
    target_classes: list[str] = []
    if profile["task_type"] == "classification":
        label_encoder = LabelEncoder()
        y_train = pd.Series(label_encoder.fit_transform(y_train.astype(str)))
        y_val = pd.Series(label_encoder.transform(y_val.astype(str)))
        target_classes = [str(item) for item in label_encoder.classes_]
        profile["target_classes"] = target_classes
        save_json(run_dir / "profile.json", profile)

    feature_names: list[str] = []
    bundle = raw_engineer.bundle
    effective_run_minutes = resolve_run_minutes(max_minutes, scientific_config)
    if effective_run_minutes != int(max_minutes):
        push_message(
            run_id,
            "Vixana",
            f"Run budget raised from {int(max_minutes)} to {effective_run_minutes} minutes for the scientific loop floor.",
        )
    max_minutes = effective_run_minutes
    state["max_minutes"] = max_minutes
    timeout_seconds = max(int(scientific_config.get("min_run_seconds", 300)), max_minutes * 60)
    state["run_budget_seconds"] = int(timeout_seconds)
    max_finalists_to_train = max(2, int(scientific_config.get("max_finalists_to_train", 5)))
    state["finalist_training_budget"] = max_finalists_to_train
    max_learning_cycles = max(2, int(scientific_config.get("max_learning_cycles", scientific_config.get("max_supervisor_cycles", 2))))
    state["scientific_cycle_budget"] = max_learning_cycles
    default_finalists_per_cycle = max(1, (max_finalists_to_train + max_learning_cycles - 1) // max_learning_cycles)
    max_finalists_per_cycle = max(1, int(scientific_config.get("max_finalists_per_cycle", default_finalists_per_cycle)))
    state["finalist_per_cycle_budget"] = max_finalists_per_cycle
    run_deadline = state["started_at"] + timeout_seconds
    hypothesis_store = HypothesisStore(DATA_DIR / "memory.db")
    family_budget = FamilyBudgetPolicy()
    supervisor = VixanaSupervisor(
        orchestrator=orchestrator,
        model_availability_guard=model_availability_guard,
        store=hypothesis_store,
        max_cycles=1 if state.get("lean_tabular_mode") else max(2, int(scientific_config.get("max_supervisor_cycles", 2))),
        hypothesis_limit=8 if state.get("lean_tabular_mode") else max(8, int(scientific_config.get("hypothesis_limit", 16))),
    )

    def remaining_run_seconds() -> int:
        return max(0, int(run_deadline - time.time()))

    def budget_stop_requested() -> bool:
        return stop_requested(run_id) or remaining_run_seconds() <= 0

    def status_update(**kwargs: Any) -> None:
        sync_run_fields(run_id, **kwargs)

    def record_cycle_transition(reason: str, cycle_index: int) -> None:
        write_cycle_instrumentation(run_id, run_dir, cycle_index, family_budget, reason)
        push_message(run_id, "Vixana", f"Cycle transition signal: {reason}.")

    def should_start_new_cycle(active_cycle_index: int, current_best_score: float) -> bool:
        if current_best_score >= target_threshold:
            return False
        snapshots = family_budget.cycle_snapshots(active_cycle_index)
        current_best_score = resolve_authoritative_best_score(run_id, current_best_score, snapshots)
        if len(snapshots) < 3:
            top_family = state.get("current_family", "")
            top_snapshot = snapshots.get(top_family, {})
            if int(top_snapshot.get("stop_reason") == "plateau_stop") < 1:
                return False
        family_bests = [float(item.get("best_score", 0.0) or 0.0) for item in snapshots.values()]
        if len(family_bests) < 2:
            return False
        recent_bests = family_bests[-2:]
        if max(recent_bests) - min(recent_bests) >= 0.005:
            return False
        if current_best_score == float("-inf"):
            return False
        if max(family_bests) - float(current_best_score) > 0.005:
            return False
        if state.get("lean_tabular_mode"):
            positive_feature_count = len(state.get("feature_selection_summary", {}).get("selected_names", []))
            transition_decision = record_debate(
                "cycle_transition",
                {
                    "target_gap": float(target_threshold - current_best_score),
                    "recent_family_delta": max(recent_bests) - min(recent_bests),
                    "positive_feature_count": positive_feature_count,
                },
            )
            return transition_decision.get("recommended_action") in {"reseed_next_cycle", "simplify_and_retry"}
        return True

    def evaluate_hypothesis_candidate(hypothesis_record: MLHypothesis, phase: str) -> dict[str, Any]:
        model_name = hypothesis_record.pipeline_plan.model
        preprocessor_name = hypothesis_record.pipeline_plan.preprocessor
        runtime_candidate = hypothesis_record.to_runtime_candidate()
        current_cycle = cycle_index
        live_state.append_family(model_name)
        sync_run_fields(
            run_id,
            current_family=model_name,
            current_trial=0,
            family_trials_used=family_budget.snapshot(model_name).get("trials", 0),
            families_tried=live_state.to_dict()["families_tried"],
            scientific_cycle=current_cycle + 1,
        )
        temp_engineer = FeatureEngineer()
        preprocessor_pipeline = temp_engineer._get_preprocessing_pipeline(
            preprocessor_name,
            prepared_train_raw,
            y_train,
            profile,
            column_policy=profile,
        )

        def model_builder(params, _preprocessor=preprocessor_pipeline, _model_name=model_name):
            from sklearn.pipeline import Pipeline

            return Pipeline(
                [
                    ("preprocessor", _preprocessor),
                    ("model", build_estimator(_model_name, profile["task_type"], params)),
                ]
            )

        if phase == "fast":
            model = model_builder({})
            model.fit(prepared_train_raw, y_train)
            y_pred = model.predict(prepared_val_raw)
            y_proba = None
            if profile["task_type"] == "classification" and hasattr(model, "predict_proba"):
                y_proba = model.predict_proba(prepared_val_raw)[:, 1]
            score = compute_primary_metric(profile["task_type"], y_val, y_pred, y_proba)
            return {
                "score": float(score),
                "params": {},
                "status": "FAST_OK",
            }

        if state.get("lean_tabular_mode"):
            candidate_snapshot = family_budget.snapshot(model_name)
            candidate_evidence_score = float(
                hypothesis_record.scores.get("deep_score")
                or hypothesis_record.scores.get("fast_score")
                or candidate_snapshot.get("best_score", 0.0)
                or 0.0
            )
            best_cv_score = max(
                [float(item.get("best_score", 0.0) or 0.0) for item in family_budget.cycle_snapshots(current_cycle).values()] + [candidate_evidence_score]
            )
            family_decision = record_debate(
                "family_promotion",
                {
                    "candidate_model": model_name,
                    "candidate_cv_score": candidate_evidence_score,
                    "best_cv_score": best_cv_score,
                    "family_trials": int(candidate_snapshot.get("trials", 0) or 0),
                    "plateaued": candidate_snapshot.get("stop_reason") == "plateau_stop",
                    "target_gap": float(target_threshold - resolve_authoritative_best_score(run_id)),
                },
            )
            if not family_decision.get("safe_to_continue", True) or family_decision.get("recommended_action") == "skip_family":
                push_message(run_id, "HPOSearcher", f"Debate skipped {model_name} because the evidence did not justify more complexity.")
                raise RuntimeError(f"{model_name} skipped by adversarial self-chat")

        # Family stopping is evidence-based in record_trial: fixed accuracy-scale thresholds
        # and name-based priors are not general across studies, and are redundant here.

        if phase == "deep":
            deep_trials = max(8, int(scientific_config.get("deep_tournament_trials", 16)))
            timeout_cap = max(10, min(180, timeout_seconds, max(remaining_run_seconds(), 10)))
            params, cv_score, study = hpo.search(
                runtime_candidate,
                prepared_train_raw,
                y_train,
                profile["task_type"],
                n_trials=deep_trials,
                timeout_seconds=timeout_cap,
                stop_fn=budget_stop_requested,
                model_builder=model_builder,
                trial_callback=None,
            )
            warm_start = hpo.get_warm_start_params(model_name, runtime_candidate.get("hpo_space", {}))
            if warm_start:
                append_trace_event(run_id, run_dir, "warm_started_hypotheses", model_name=model_name, warm_start=warm_start, phase="deep")
            if cv_score == float("-inf"):
                raise RuntimeError(f"{model_name} produced no complete deep-ranking trials")
            materialized_trials = [getattr(trial, "user_attrs", {}).get("materialized_params", trial.params) for trial in study.trials]
            actual_hpo_space = {
                key: sorted({trial_params.get(key) for trial_params in materialized_trials if key in trial_params})
                for key in params.keys()
            }
            return {
                "score": float(cv_score),
                "params": params,
                "cv_score": float(cv_score),
                "status": "DEEP_HPO_RANKED",
                "actual_hpo_space": actual_hpo_space,
            }

        family_stats = family_budget.start_family(model_name, current_cycle)
        if family_stats.trials == 0:
            push_message(
                run_id,
                "HPOSearcher",
                f"Family start: {model_name} trial_budget={family_budget.base_trial_cap} time_budget={int(family_budget.base_seconds_cap)}s.",
            )
        if family_stats.stop_reason:
            raise RuntimeError(f"{model_name} already stopped for this cycle: {family_stats.stop_reason}")
        if family_stats.elapsed_seconds >= family_budget.base_seconds_cap:
            family_stats.stop_reason = "time_cap"
            push_message(run_id, "HPOSearcher", f"Skipping {model_name}; the family already exhausted its time budget in cycle {current_cycle + 1}.")
            raise RuntimeError(f"{model_name} exhausted its family time budget")
        if family_stats.trials >= family_budget._allowed_trials(family_stats):
            family_stats.stop_reason = "trial_cap"
            raise RuntimeError(f"{model_name} exhausted its family trial budget")

        timeout_cap = max(5, min(600, timeout_seconds, max(remaining_run_seconds(), 5)))
        timeout_cap = min(timeout_cap, max(5, int(family_budget.base_seconds_cap - family_stats.elapsed_seconds)))

        def trial_callback(study, trial, score, params):
            decision, stats = family_budget.record_trial(model_name, float(score), current_cycle)
            current_best_cv = max(float(state.get("best_cv_score", 0.0) or 0.0), float(score))
            sync_run_fields(
                run_id,
                current_family=model_name,
                current_trial=trial.number + 1,
                current_trial_score=float(score),
                best_cv_score=current_best_cv,
                family_trials_used=stats.trials,
                families_tried=live_state.to_dict()["families_tried"],
                scientific_cycle=current_cycle + 1,
            )
            if stats.trials == 1 or stats.trials % 5 == 0:
                push_message(
                    run_id,
                    "HPOSearcher",
                    f"Trial progress: family={model_name} trial={stats.trials} cv_score={float(score):.4f} cv_best={stats.best_score:.4f}.",
                )
            return decision

        params, cv_score, study = hpo.search(
            runtime_candidate,
            prepared_train_raw,
            y_train,
            profile["task_type"],
            n_trials=family_budget.base_trial_cap + family_budget.extension_trials,
            timeout_seconds=timeout_cap,
            stop_fn=budget_stop_requested,
            model_builder=model_builder,
            trial_callback=trial_callback,
        )
        warm_start = hpo.get_warm_start_params(model_name, runtime_candidate.get("hpo_space", {}))
        if warm_start:
            append_trace_event(run_id, run_dir, "warm_started_hypotheses", model_name=model_name, warm_start=warm_start, phase="final")
        if cv_score == float("-inf"):
            raise RuntimeError(f"{model_name} produced no complete final HPO trials")
        materialized_trials = [getattr(trial, "user_attrs", {}).get("materialized_params", trial.params) for trial in study.trials]
        actual_hpo_space = {
            key: sorted({trial_params.get(key) for trial_params in materialized_trials if key in trial_params})
            for key in params.keys()
        }
        family_snapshot = family_budget.snapshot(model_name)
        push_message(
            run_id,
            "HPOSearcher",
            f"Family end: {model_name} reason={family_snapshot.get('stop_reason') or 'completed'} trials={family_snapshot.get('trials', 0)} best={float(family_snapshot.get('best_score', 0.0)):.4f}.",
        )
        if runtime_candidate.get("hpo_space", {}).get("scale_pos_weight") == "auto":
            params["scale_pos_weight"] = max(1.0, profile["imbalance_ratio"])
        model, history, status = trainer.train(
            model_name,
            profile["task_type"],
            params,
            prepared_train_raw,
            prepared_val_raw,
            y_train,
            y_val,
            target_threshold,
            stop_fn=budget_stop_requested,
            model_builder=model_builder,
        )
        y_pred = model.predict(prepared_val_raw)
        y_proba = None
        if profile["task_type"] == "classification" and hasattr(model, "predict_proba"):
            y_proba = model.predict_proba(prepared_val_raw)[:, 1]
        score = compute_primary_metric(profile["task_type"], y_val, y_pred, y_proba)
        return {
            "score": float(score),
            "params": params,
            "cv_score": float(cv_score),
            "status": status,
            "history": history,
            "model": model,
            "feature_names": list(model.named_steps["preprocessor"].get_feature_names_out()),
            "actual_hpo_space": actual_hpo_space,
        }

    best_model = None
    best_model_name = ""
    best_score = float("-inf")
    best_history: list[dict[str, Any]] = []
    best_params: dict[str, Any] = {}
    best_hypothesis: dict[str, Any] | None = None
    best_actual_hpo_space: dict[str, Any] = {}
    model_candidates: list[dict[str, Any]] = []
    availability_report = {"available_models": [], "missing_models": [], "top_hypothesis_blocked": False}
    previous_best = 0.0
    evaluated_models = 0
    state["continue_search"] = True
    cycle_summaries: list[dict[str, Any]] = []
    cycle_forced_hypotheses = forced_hypotheses
    cycle_note = improvement_note
    cycle_index = 0
    last_supervisor_result: dict[str, Any] = {}
    hermes_nn_reserved_reviewed = False

    while cycle_index < max_learning_cycles and evaluated_models < max_finalists_to_train:
        sync_run_fields(run_id, scientific_cycle=cycle_index + 1, families_tried=live_state.to_dict()["families_tried"])
        if budget_stop_requested() and best_model is not None:
            sync_run_fields(run_id, stop_reason="user_stop_requested" if stop_requested(run_id) else "time_budget_exhausted")
            push_message(
                run_id,
                "Vixana",
                "Confirmation received. Finalizing the current best run artifacts."
                if stop_requested(run_id)
                else "Run budget reached. Finalizing the strongest trained finalist so far.",
            )
            append_node_output(run_id, "report", "confirm_requested = true", "action = finalize_current_best")
            break

        set_stage(run_id, "hypothesis_generation")
        state["active_swarm_stage"] = "supervisor"
        state["active_agents"] = [
            "SherlockAgent",
            "MLReflectionAgent",
            "MLRankingTournamentAgent",
            "MLProximityAgent",
            "MLEvolutionAgent",
            "MLMetaReviewAgent",
        ]
        push_message(
            run_id,
            "HypothesisOrchestrator",
            f"Supervisor scientific cycle {cycle_index + 1}/{max_learning_cycles} is generating, reflecting on, and ranking pipeline hypotheses.",
        )
        if cycle_forced_hypotheses:
            push_message(run_id, "HypothesisOrchestrator", "Improvement pass enabled from previous cycle learnings.")
            append_node_output(run_id, "hypothesis", f"improvement_note = {cycle_note or 'retry_for_higher_accuracy'}")

        supervisor_result = supervisor.run(
            run_id=run_id,
            run_dir=str(run_dir),
            profile=profile,
            sherlock_deduction=sherlock_deduction,
            matched_skills=matched_skills,
            similar_runs=similar_runs,
            search_synthesis=search_synthesis,
            plateau_events=state.get("plateau_events", []),
            time_series_profile=state.get("time_series_profile") or {},
            clue_ledger=state.get("clue_ledger", []),
            kb_experiments=state.get("kb_next_experiments", []) or kb_experiments,
            target_score=target_threshold,
            forced_hypotheses=cycle_forced_hypotheses,
            evaluate=evaluate_hypothesis_candidate,
            status_update=status_update,
            stop_requested=budget_stop_requested,
        )
        last_supervisor_result = supervisor_result
        hypotheses = [hypothesis.to_runtime_candidate() for hypothesis in supervisor_result["hypotheses"]]
        availability_report = supervisor_result["availability_report"]
        save_json(run_dir / "model_availability_guard.json", availability_report)
        state["artifacts"]["model_availability_guard_path"] = str(run_dir / "model_availability_guard.json")
        state["artifacts"].update(supervisor_result["artifacts"])
        save_json(run_dir / "hypotheses.json", {"hypotheses": hypotheses})
        record_hermes_review(
            "hermes_hypothesis_review",
            hermes_sidecar.review_hypotheses(profile, hypotheses[:12], similar_runs[:6]),
        )
        if availability_report["missing_models"]:
            push_message(
                run_id,
                "HypothesisOrchestrator",
                f"Unavailable ranked models detected: {', '.join(availability_report['missing_models'][:5])}. Search quality is degraded.",
            )
        if availability_report["top_hypothesis_blocked"]:
            push_message(run_id, "HypothesisOrchestrator", "Top-ranked hypothesis is unavailable at runtime, so the supervisor leaned on fallback-capable families.")
        append_node_output(
            run_id,
            "hypothesis",
            "supervisor = VixanaSupervisor(...)",
            f"scientific_cycle = {cycle_index + 1}",
            f"generated_hypotheses = {len(hypotheses)}",
            f"fast_leaderboard = {[item['hypothesis_id'] for item in supervisor_result['fast_rank'].get('leaderboard', [])[:5]]}",
            f"deep_leaderboard = {[item['hypothesis_id'] for item in supervisor_result['deep_rank'].get('leaderboard', [])[:5]]}",
            json.dumps(availability_report, default=str),
        )

        ranking_ids = [item["hypothesis_id"] for item in supervisor_result["deep_rank"].get("leaderboard", [])]
        hypotheses_by_id = {hypothesis.hypothesis_id: hypothesis for hypothesis in supervisor_result["hypotheses"]}
        ranked_finalists = [hypotheses_by_id[hypothesis_id] for hypothesis_id in ranking_ids if hypothesis_id in hypotheses_by_id]
        final_candidates = ranked_finalists or ([supervisor_result["winner"]] if supervisor_result.get("winner") is not None else [])
        remaining_finalist_slots = max_finalists_to_train - evaluated_models
        trainable_finalists = final_candidates[: min(remaining_finalist_slots, max_finalists_per_cycle)]
        protected_finalists = [hypothesis for hypothesis in supervisor_result["hypotheses"] if is_protected_neural_hypothesis(hypothesis)]
        reserved_forced_neural: MLHypothesis | None = None
        for protected in protected_finalists:
            if any(item.hypothesis_id == protected.hypothesis_id for item in trainable_finalists):
                reserved_forced_neural = protected
                break
            if remaining_finalist_slots <= 0:
                break
            if len(trainable_finalists) >= min(remaining_finalist_slots, max_finalists_per_cycle) and trainable_finalists:
                replace_at = next((idx for idx in range(len(trainable_finalists) - 1, -1, -1) if not is_protected_neural_hypothesis(trainable_finalists[idx])), len(trainable_finalists) - 1)
                trainable_finalists[replace_at] = protected
            else:
                trainable_finalists.append(protected)
            reserved_forced_neural = protected
            append_trace_event(
                run_id,
                run_dir,
                "forced_neural_reserved_slot",
                model_name=protected.pipeline_plan.model,
                reason=protected.claim,
                best_score=resolve_authoritative_best_score(run_id),
                target_score=target_threshold,
                trained=False,
            )
            if not hermes_nn_reserved_reviewed:
                record_hermes_review(
                    "hermes_nn_review",
                    hermes_sidecar.review_nn_plan(profile, resolve_authoritative_best_score(run_id), target_threshold),
                )
                hermes_nn_reserved_reviewed = True
            break
        sync_run_fields(run_id, total_finalists=len(trainable_finalists))
        cycle_best_before = best_score
        cycle_transition_reason = ""
        cycle_plateau_hypotheses: list[dict[str, Any]] = []

        if not trainable_finalists:
            sync_run_fields(run_id, stop_reason="no_trainable_finalists")
            break

        for hypothesis_record in trainable_finalists:
            if budget_stop_requested() and best_model is not None:
                sync_run_fields(run_id, stop_reason="user_stop_requested" if stop_requested(run_id) else "time_budget_exhausted")
                push_message(
                    run_id,
                    "Vixana",
                    "Confirmation received. Finalizing the current best run artifacts."
                    if stop_requested(run_id)
                    else "Run budget reached. Finalizing the strongest trained finalist so far.",
                )
                append_node_output(run_id, "report", "confirm_requested = true", "action = finalize_current_best")
                break
            model_name = hypothesis_record.pipeline_plan.model
            preprocessor_name = hypothesis_record.pipeline_plan.preprocessor
            if is_protected_neural_hypothesis(hypothesis_record):
                append_trace_event(
                    run_id,
                    run_dir,
                    "forced_neural_reserved_slot",
                    model_name=model_name,
                    reason=hypothesis_record.claim,
                    best_score=resolve_authoritative_best_score(run_id),
                    target_score=target_threshold,
                    trained=False,
                )
                if not hermes_nn_reserved_reviewed:
                    record_hermes_review(
                        "hermes_nn_review",
                        hermes_sidecar.review_nn_plan(profile, resolve_authoritative_best_score(run_id), target_threshold),
                    )
                    hermes_nn_reserved_reviewed = True
            try:
                set_stage(run_id, "hpo", active_agents=2)
                push_message(
                    run_id,
                    "HPOSearcher",
                    f"Full-budget optimization for cycle {cycle_index + 1} finalist {hypothesis_record.hypothesis_id} using {model_name} and {preprocessor_name}.",
                )
                with mlflow.start_run(run_name=f"vixana_{run_id}_{model_name}", nested=False):
                    final_result = evaluate_hypothesis_candidate(hypothesis_record, "final")
                model = final_result["model"]
                history = final_result["history"]
                score = float(final_result["score"])
                params = dict(final_result["params"])
                actual_hpo_space = dict(final_result["actual_hpo_space"])
                hypothesis_feature_names = list(final_result["feature_names"])
                status = str(final_result["status"])
                set_stage(run_id, "finalist_training", active_agents=2)
                push_message(run_id, "TrainingEngine", f"{model_name} finalist finished with score {score:.4f} and status {status}.")
                if is_protected_neural_hypothesis(hypothesis_record):
                    append_trace_event(
                        run_id,
                        run_dir,
                        "forced_neural_trained",
                        model_name=model_name,
                        score=score,
                        hypothesis_id=hypothesis_record.hypothesis_id,
                        trained=True,
                    )
                append_node_output(
                    run_id,
                    "hpo",
                    f"> scientific_cycle = {cycle_index + 1}",
                    f"> model_family = {model_name}",
                    f"> best_cv_score = {final_result.get('cv_score', 0.0):.4f}",
                    f"> best_params = {json.dumps(params, default=str)}",
                    f"> hypothesis_id = {hypothesis_record.hypothesis_id}",
                )
                append_node_output(
                    run_id,
                    "train",
                    f"$ final_train {model_name} --params '{json.dumps(params, default=str)}'",
                    *(f"epoch={int(item['epoch'])} val_score={item['val_score']:.4f}" for item in history[:12]),
                    f"scientific_cycle = {cycle_index + 1}",
                    f"final_status = {status}",
                    f"validation_score = {score:.4f}",
                )
            except Exception as candidate_exc:
                push_message(run_id, "TrainingEngine", f"Finalist {hypothesis_record.hypothesis_id} failed and will be skipped: {candidate_exc}")
                append_node_output(run_id, "train", f"! finalist {hypothesis_record.hypothesis_id} failed: {candidate_exc}")
                continue

            evaluated_models += 1
            state.setdefault("validation_score_history", []).append({"model": model_name, "score": score, "hypothesis_id": hypothesis_record.hypothesis_id})
            sync_run_fields(run_id, evaluated_finalists=evaluated_models)
            model_candidates.append(
                {
                    "model": model,
                    "score": score,
                    "model_name": model_name,
                    "history": history,
                    "params": params,
                    "hypothesis": hypothesis_record.to_runtime_candidate(),
                    "actual_hpo_space": actual_hpo_space,
                    "feature_names": hypothesis_feature_names,
                    "evaluated_index": evaluated_models,
                }
            )
            clue_event = clue_ledger.build_event(
                experiment_id=f"{run_id}_{evaluated_models}_{hypothesis_record.hypothesis_id}",
                **{"stage": "supervisor_finalist"},
                change_type="scientific_winner",
                change_name=hypothesis_record.hypothesis_id,
                change_description=hypothesis_record.claim,
                previous_score=previous_best,
                new_score=score,
                confidence=float(hypothesis_record.confidence),
                risk_flags=["below_target"] if score < target_threshold else [],
                why_it_may_have_worked=hypothesis_record.expected_signal or hypothesis_record.claim,
                next_deeper_questions=list(hypothesis_record.pipeline_plan.feature_engineering),
                follow_up_experiments=[],
            )
            clue_ledger.record(run_id, profile, clue_event)
            state["clue_ledger"].append(clue_event.to_dict())
            state["clue_ledger_summary"] = clue_ledger.summarize(state["clue_ledger"])
            state["current_clue"] = state["clue_ledger_summary"].get("current_clue")
            save_json(run_dir / "clue_ledger.json", {"events": state["clue_ledger"]})
            state["artifacts"]["clue_ledger_path"] = str(run_dir / "clue_ledger.json")

            if state.get("lean_tabular_mode"):
                plateau_decision = record_debate(
                    "plateau_escalation",
                    {
                        "target_gap": float(target_threshold - max(score, resolve_authoritative_best_score(run_id))),
                        "best_score": max(score, resolve_authoritative_best_score(run_id)),
                    },
                )
                plateau_event = None
                if plateau_decision.get("recommended_action") == "simplify_and_retry":
                    push_message(run_id, "Vixana", "Lean tabular mode kept plateau recovery simple and skipped heavy escalation.")
                authoritative_best_score = resolve_authoritative_best_score(run_id, score)
                if should_force_neural_override(
                    best_score=authoritative_best_score,
                    target_score=target_threshold,
                    evaluated_models=evaluated_models,
                    validation_score_history=state.get("validation_score_history", []),
                    already_forced=bool(state.get("force_neural_override")),
                ):
                    state["force_neural_override"] = True
                    neural_candidate = mark_forced_neural(
                        forced_neural_hypothesis(
                            reason="Lean mode detected a flat below-target validation plateau.",
                            task_type=profile["task_type"],
                            best_score=authoritative_best_score,
                            target_score=target_threshold,
                        )
                    )
                    cycle_plateau_hypotheses.insert(0, neural_candidate)
                    cycle_transition_reason = "lean_forced_neural_override"
                    append_trace_event(
                        run_id,
                        run_dir,
                        "forced_neural_created",
                        model_name=neural_candidate["model"],
                        best_score=authoritative_best_score,
                        target_score=target_threshold,
                        reason=neural_candidate["reason"],
                        source=neural_candidate["source"],
                    )
                    record_hermes_review(
                        "hermes_nn_review",
                        hermes_sidecar.review_nn_plan(profile, authoritative_best_score, target_threshold),
                    )
                    push_message(
                        run_id,
                        "CustomModelArchitectAgent",
                        f"Lean stuck override queued protected neural fallback: {neural_candidate['model']}.",
                    )
            else:
                plateau_event = plateau_awareness.record_attempt(
                    model_name,
                    preprocessor_name,
                    score,
                    state.get("validation_strategy", "standard"),
                    profile["task_type"],
                    sherlock_deduction=sherlock_deduction,
                    target_score=target_threshold,
                    baseline_score=majority_baseline,
                    state=state,
                    availability_report=availability_report,
                    clue_summary=state.get("clue_ledger_summary", {}),
                    user_benchmark=state.get("user_benchmark"),
                    current_best_hypothesis=hypothesis_record.to_runtime_candidate(),
                )
            if plateau_event is not None:
                state["plateau_events"].append(plateau_event)
                apply_plateau_event_to_state(run_id, plateau_event)
                record_hermes_review(
                    "hermes_plateau_review",
                    hermes_sidecar.review_plateau_event(state, plateau_event, state.get("validation_score_history", [])[-5:]),
                )
                cycle_plateau_hypotheses.extend(plateau_event_hypotheses(plateau_event, profile["task_type"]))
                if score < target_threshold:
                    neural_candidate = forced_neural_hypothesis(
                        reason=plateau_event.get("diagnosis", "Plateau event requested neural fallback."),
                        task_type=profile["task_type"],
                        best_score=max(score, resolve_authoritative_best_score(run_id)),
                        target_score=target_threshold,
                    )
                    neural_candidate = mark_forced_neural(neural_candidate)
                    if not any(item.get("model") == neural_candidate["model"] for item in cycle_plateau_hypotheses):
                        cycle_plateau_hypotheses.insert(0, neural_candidate)
                        append_trace_event(
                            run_id,
                            run_dir,
                            "forced_neural_created",
                            model_name=neural_candidate["model"],
                            best_score=max(score, resolve_authoritative_best_score(run_id)),
                            target_score=target_threshold,
                            reason=neural_candidate["reason"],
                            source=neural_candidate["source"],
                        )
                        record_hermes_review(
                            "hermes_nn_review",
                            hermes_sidecar.review_nn_plan(profile, max(score, resolve_authoritative_best_score(run_id)), target_threshold),
                        )
                        push_message(
                            run_id,
                            "CustomModelArchitectAgent",
                            f"Forced neural fallback queued: {neural_candidate['model']} because the stuck sign fired below target.",
                        )
                memory.record_plateau_event(run_id, profile, plateau_event)
                save_json(run_dir / "plateau_events.json", {"events": state["plateau_events"]})
                state["artifacts"]["plateau_events_path"] = str(run_dir / "plateau_events.json")
                if (
                    plateau_event.get("stage_transition") != "stay"
                    and best_score < target_threshold
                    and cycle_index + 1 < max_learning_cycles
                    and evaluated_models < max_finalists_to_train
                ):
                    cycle_transition_reason = plateau_event.get("stage_transition") or plateau_event.get("active_swarm_stage", "plateau_escape")

            promote_candidate_to_keeper(
                model=model,
                score=score,
                model_name=model_name,
                params=params,
                history=history,
                hypothesis_record=hypothesis_record,
                actual_hpo_space=actual_hpo_space,
                hypothesis_feature_names=hypothesis_feature_names,
                evaluated_index=evaluated_models,
                source="finalist_validation",
            )
            if best_score >= target_threshold:
                sync_run_fields(run_id, stop_reason="target_met")
                push_message(
                    run_id,
                    "Vixana",
                    f"Target reached at {best_score:.4f}. Vixana is stopping the finalist search and packaging the best run.",
                )
                break
            if cycle_transition_reason:
                record_cycle_transition(cycle_transition_reason, cycle_index)
                break
            if should_start_new_cycle(cycle_index, best_score):
                cycle_transition_reason = "plateau_across_families"
                record_cycle_transition(cycle_transition_reason, cycle_index)
                break
            if hypothesis_record != trainable_finalists[-1] and not budget_stop_requested():
                push_message(
                    run_id,
                    "Vixana",
                    f"Best finalist so far is {best_score:.4f}, still {target_threshold - best_score:.4f} below target. Continuing to the next ranked finalist.",
                )

        cycle_summary = {
            "cycle_index": cycle_index,
            "best_score_before_cycle": 0.0 if cycle_best_before == float("-inf") else float(cycle_best_before),
            "best_score_after_cycle": 0.0 if best_score == float("-inf") else float(best_score),
            "evaluated_finalists_total": evaluated_models,
            "leaderboard": supervisor_result["deep_rank"].get("leaderboard", [])[:5],
            "meta_feedback": supervisor_result.get("meta_feedback", {}),
            "availability_report": availability_report,
            "transition_reason": cycle_transition_reason,
            "family_budget": family_budget.cycle_snapshots(cycle_index),
        }
        cycle_summaries.append(cycle_summary)
        state["scientific_cycles_completed"] = cycle_index + 1
        state["scientific_cycle_summaries"] = cycle_summaries
        save_json(run_dir / "scientific_cycle_summaries.json", {"cycles": cycle_summaries})
        state["artifacts"]["scientific_cycle_summaries_path"] = str(run_dir / "scientific_cycle_summaries.json")
        write_cycle_instrumentation(run_id, run_dir, cycle_index, family_budget, cycle_transition_reason)

        if state.get("stop_reason") == "target_met":
            break
        if budget_stop_requested():
            if not state.get("stop_reason"):
                sync_run_fields(run_id, stop_reason="user_stop_requested" if stop_requested(run_id) else "time_budget_exhausted")
            break
        if evaluated_models >= max_finalists_to_train:
            break

        meta_feedback = supervisor_result.get("meta_feedback", {})
        continue_search = bool(meta_feedback.get("continue_search", False))
        if best_score < target_threshold and not budget_stop_requested():
            continue_search = True
        if not continue_search:
            break

        cycle_index += 1
        if cycle_index >= max_learning_cycles:
            break

        prior_hypotheses = [hypothesis.to_runtime_candidate() for hypothesis in supervisor_result["hypotheses"]]
        pipeline_seed = {
            "model": best_model_name or (supervisor_result["winner"].pipeline_plan.model if supervisor_result.get("winner") else ""),
            "best_params": best_params,
            "reason": meta_feedback.get("summary") or cycle_note or "Target not met yet; expanding the search.",
        }
        metric_seed = {
            "score": 0.0 if best_score == float("-inf") else float(best_score),
            "gap_to_target": max(0.0, target_threshold - (0.0 if best_score == float("-inf") else float(best_score))),
        }
        next_hypotheses = cycle_plateau_hypotheses + build_improvement_hypotheses(profile, prior_hypotheses, pipeline_seed, metric_seed)
        for pattern in meta_feedback.get("promising_patterns", [])[:4]:
            next_hypotheses.append(
                {
                    "model": pattern.get("model", pipeline_seed["model"]),
                    "preprocessor": pattern.get("preprocessor", "auto_pipeline"),
                    "hpo_space": _expanded_hpo_space(pattern.get("model", pipeline_seed["model"]), best_params),
                    "confidence": 0.91,
                    "reason": f"Meta-review carry-forward from cycle {cycle_index}: preserve promising pattern {pattern.get('hypothesis_id', 'unknown')}.",
                }
            )
        if state.get("lean_tabular_mode"):
            feature_selection = state.get("feature_selection_summary", {})
            harmful_names = set(feature_selection.get("harmful_names", []))
            next_hypotheses = [
                hypothesis
                for hypothesis in next_hypotheses
                if hypothesis.get("protected_candidate") or hypothesis.get("preprocessor", "") not in {"custom_neural_architect", "neural_embeddings"}
            ]
            if harmful_names:
                next_hypotheses = [
                    hypothesis
                    for hypothesis in next_hypotheses
                    if hypothesis.get("protected_candidate") or not any(name in str(hypothesis.get("reason", "")).lower() for name in harmful_names)
                ]
        forced_neural = [
            hypothesis
            for hypothesis in next_hypotheses
            if str(hypothesis.get("model", "")).startswith("VixanaTabularNN")
        ]
        diversified = diversify_hypotheses(next_hypotheses, limit=max(8, min(12, supervisor.hypothesis_limit)))
        if forced_neural and not any(str(item.get("model", "")).startswith("VixanaTabularNN") for item in diversified):
            diversified = forced_neural[:1] + diversified[:-1]
        if forced_neural and any(str(item.get("model", "")).startswith("VixanaTabularNN") for item in diversified):
            append_trace_event(
                run_id,
                run_dir,
                "forced_neural_survived_diversification",
                model_name=forced_neural[0].get("model", ""),
                candidate_count=len(diversified),
            )
        cycle_forced_hypotheses = diversified
        cycle_note = meta_feedback.get("summary") or "Target not met; retrying with evolved hypotheses."
        if cycle_transition_reason:
            cycle_note = f"{cycle_note} Transition reason: {cycle_transition_reason}."
        push_message(
            run_id,
            "MLMetaReviewAgent",
            f"Cycle {cycle_index} missed the target. Re-seeding {len(cycle_forced_hypotheses)} improvement hypotheses from mistakes and promising patterns.",
        )

    if model_candidates:
        rescored_candidates: list[dict[str, Any]] = []
        for candidate in model_candidates:
            model = candidate["model"]
            try:
                y_pred = model.predict(prepared_val_raw)
                y_proba = None
                if profile["task_type"] == "classification" and hasattr(model, "predict_proba"):
                    proba = model.predict_proba(prepared_val_raw)
                    if getattr(proba, "ndim", 1) == 2 and proba.shape[1] > 1:
                        y_proba = proba[:, 1]
                    else:
                        y_proba = proba
                validation_score = compute_primary_metric(profile["task_type"], y_val, y_pred, y_proba)
            except Exception as exc:
                candidate["rescore_error"] = str(exc)
                validation_score = float(candidate.get("score", 0.0) or 0.0)
            rescored_candidates.append({**candidate, "validation_score": float(validation_score)})
        rescored_candidates.sort(key=lambda item: float(item.get("validation_score", 0.0)), reverse=True)
        selected = rescored_candidates[0]
        ensemble_input = [
            (item["model"], float(item.get("validation_score", 0.0)), item["model_name"])
            for item in rescored_candidates[:3]
            if item.get("model") is not None
        ]
        if len(ensemble_input) >= 2:
            try:
                ensemble_model, ensemble_score = ensembler.build(
                    ensemble_input,
                    prepared_train_raw,
                    y_train,
                    prepared_val_raw,
                    y_val,
                    profile["task_type"],
                )
                if ensemble_model is not None and float(ensemble_score) > float(selected.get("validation_score", 0.0)):
                    selected = {
                        "model": ensemble_model,
                        "score": float(ensemble_score),
                        "model_name": "Ensemble",
                        "history": [],
                        "params": {},
                        "hypothesis": {"pipeline_plan": {"model": "Ensemble"}},
                        "actual_hpo_space": {},
                        "feature_names": feature_names,
                        "evaluated_index": evaluated_models,
                        "validation_score": float(ensemble_score),
                    }
                    push_message(
                        run_id,
                        "EnsembleBuilder",
                        f"Ensemble builder promoted a stronger validation model at {float(ensemble_score):.4f}.",
                    )
            except Exception as exc:
                push_message(run_id, "EnsembleBuilder", f"Ensemble search skipped: {exc}")
        if selected["model"] is not best_model or abs(float(selected["validation_score"]) - float(best_score)) > 1e-12:
            push_message(
                run_id,
                "Vixana",
                f"Best-keeper restored highest validation finalist: {selected['model_name']} score={float(selected['validation_score']):.4f}.",
            )
        promote_candidate_to_keeper(
            model=selected["model"],
            score=float(selected["validation_score"]),
            model_name=selected["model_name"],
            params=dict(selected.get("params", {})),
            history=list(selected.get("history", [])),
            hypothesis_record=dict(selected.get("hypothesis", {})),
            actual_hpo_space=dict(selected.get("actual_hpo_space", {})),
            hypothesis_feature_names=list(selected.get("feature_names", feature_names)),
            evaluated_index=int(selected.get("evaluated_index", evaluated_models) or evaluated_models),
            source="final_rescore",
        )

    if best_keeper.has_model:
        best_model = best_keeper.model_object
        best_score = float(best_keeper.score)
        best_model_name = best_keeper.model_name
        best_params = dict(best_keeper.params)
        feature_names = list(best_keeper.feature_names or feature_names)

    if best_model is None:
        if remaining_run_seconds() <= 0:
            raise RuntimeError("Run time budget was exhausted before Vixana produced a trainable finalist.")
        raise RuntimeError("All supervisor finalists failed before producing a trainable model.")

    if not state.get("stop_reason"):
        if stop_requested(run_id):
            sync_run_fields(run_id, stop_reason="user_stop_requested")
        elif remaining_run_seconds() <= 0:
            sync_run_fields(run_id, stop_reason="time_budget_exhausted")
        elif state["scientific_cycles_completed"] >= max_learning_cycles and best_score < target_threshold:
            sync_run_fields(run_id, stop_reason="scientific_cycle_budget_exhausted")
        elif evaluated_models >= max_finalists_to_train and best_score < target_threshold:
            sync_run_fields(run_id, stop_reason="finalist_budget_exhausted")
        elif last_supervisor_result and evaluated_models >= len(
            [
                item
                for item in last_supervisor_result.get("deep_rank", {}).get("leaderboard", [])
                if item.get("hypothesis_id")
            ]
        ) and best_score < target_threshold:
            sync_run_fields(run_id, stop_reason="ranked_finalists_exhausted")
        else:
            sync_run_fields(run_id, stop_reason="best_available_finalist_selected")
    state["continue_search"] = False

    push_message(run_id, "EnsembleBuilder", "Ensemble search skipped in this pass; returning the best fully trained finalist after the scientific learning loop.")
    append_node_output(run_id, "evaluate", "ensemble_selected = false", "skip_reason = bounded_scientific_learning_loop")
    promote_best_result(run_id, score=float(best_score), model_name=best_model_name, evaluated_finalists=evaluated_models)

    if stop_requested(run_id):
        set_stage(run_id, "finalizing")
        push_message(run_id, "Vixana", "Packaging the confirmed run outputs.")

    set_stage(run_id, "evaluate")
    push_message(run_id, "QualityEvaluator", "Computing validation metrics and explanation artifacts.")
    metrics, artifact_paths, shap_trust_check = evaluator.evaluate(best_model, best_model_name, prepared_val_raw, y_val, profile["task_type"], run_dir, column_policy=profile)
    append_node_output(run_id, "evaluate", f"metrics = {json.dumps(metrics, default=str)}")
    threshold_report = {}
    if profile["task_type"] == "classification" and hasattr(best_model, "predict_proba"):
        try:
            raw_scores = best_model.predict_proba(prepared_val_raw)[:, 1]
            threshold_report = threshold_optimizer.optimize(y_val, raw_scores, run_dir, objective="accuracy")
            if threshold_report.get("best_metrics", {}).get("accuracy", 0.0) > metrics.get("accuracy", 0.0):
                metrics.update(
                    {
                        **threshold_report["best_metrics"],
                        "best_threshold": threshold_report["best_threshold"],
                    }
                )
                push_message(run_id, "QualityEvaluator", f"Threshold tuning improved validation accuracy to {metrics['accuracy']:.4f} at threshold {metrics['best_threshold']:.2f}.")
            else:
                push_message(run_id, "QualityEvaluator", "Threshold tuning did not beat the default classification threshold.")
            artifact_paths["threshold_curve"] = threshold_report["curve_path"]
            state["artifacts"]["threshold_optimization_path"] = str(run_dir / "threshold_optimization.json")
        except Exception as exc:
            push_message(run_id, "QualityEvaluator", f"Threshold optimization skipped: {exc}")
    if not shap_trust_check.get("trusted", True):
        push_message(run_id, "QualityEvaluator", "SHAP warning: top feature may be leakage or feature dominance is suspicious.")
    training_curve_path = save_training_curve(run_dir, best_history)
    artifact_paths["training_curve"] = training_curve_path
    report_assets_dir = run_dir / "report_assets"
    report_assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(training_curve_path, report_assets_dir / Path(training_curve_path).name)
    save_json(
        run_dir / "report_manifest.json",
        {
            "assets": sorted(str(path.relative_to(run_dir)) for path in report_assets_dir.rglob("*") if path.is_file()),
            "artifacts": artifact_paths,
        },
    )
    state["metrics"] = metrics
    metrics["keeper_validation_score"] = float(best_keeper.score_or_zero())
    metrics["authoritative_selection_score"] = float(best_score)
    metrics["validation_strategy"] = validation_strategy
    best_keeper.metrics = dict(metrics)
    state["artifacts"].update(artifact_paths)
    save_json(run_dir / "validation_metrics.json", metrics)
    save_json(
        run_dir / "score_authority.json",
        {
            "authoritative_selection_score": float(best_score),
            "keeper_validation_score": float(best_keeper.score_or_zero()),
            "reported_metrics": metrics,
            "validation_strategy": validation_strategy,
            "best_model_name": best_model_name,
        },
    )
    state["artifacts"]["score_authority_path"] = str(run_dir / "score_authority.json")
    save_json(run_dir / "feature_names.json", {"feature_names": feature_names})
    state["artifacts"]["feature_names_path"] = str(run_dir / "feature_names.json")
    blocking_issues = []
    if target_guard_result["target_status"] == "suspicious":
        blocking_issues.append("suspicious_target_distribution")
    if profile.get("id_like_columns"):
        blocking_issues.append("id_like_columns_removed")
    if not shap_trust_check.get("trusted", True):
        blocking_issues.append("shap_id_dominance")
    if any(strategy != "one_hot" for strategy in profile.get("high_cardinality_strategy", {}).values()):
        blocking_issues.append("high_cardinality_safe_encoding_active")
    if not Path(artifact_paths.get("shap_summary", "")).exists():
        blocking_issues.append("report_missing_assets")
    run_trust_status = {
        "trusted": target_guard_result["target_status"] != "suspicious" and shap_trust_check.get("trusted", True),
        "production_ready": target_guard_result["target_status"] != "suspicious" and shap_trust_check.get("trusted", True) and best_score >= target_threshold,
        "blocking_issues": blocking_issues,
        "warnings": profile.get("warnings", []) + shap_trust_check.get("warnings", []),
        "required_user_action": "confirm_clean_target_column" if target_guard_result["target_status"] == "suspicious" else "",
        "model_availability": availability_report,
        "baseline_suite": baseline_report,
    }
    state["run_trust_status"] = run_trust_status
    save_json(run_dir / "run_trust_status.json", run_trust_status)
    state["artifacts"]["run_trust_status_path"] = str(run_dir / "run_trust_status.json")

    if best_score < target_threshold:
        authoritative_best_score = resolve_authoritative_best_score(run_id, best_score)
        final_target_not_met = target_not_met_controller.analyze(
            best_score=authoritative_best_score,
            target_score=target_threshold,
            metric="accuracy" if profile.get("task_type") == "classification" else "r2",
            dataset_profile=profile,
            sherlock_deduction=sherlock_deduction,
            plateau_events=state.get("plateau_events", []),
            failed_models=availability_report.get("missing_models", []),
            successful_clues=state.get("clue_ledger", []),
            current_errors={"best_model": best_model_name},
            user_benchmark=state.get("user_benchmark"),
            metric_mismatch=False,
        )
        if state.get("lean_tabular_mode") and final_target_not_met.get("next_experiments"):
            record_debate(
                "target_not_met_followup",
                {
                    "target_gap": float(target_threshold - best_score),
                    "experiment_count": len(final_target_not_met.get("next_experiments", [])),
                },
            )
            final_target_not_met["next_experiments"] = debate_skill.filter_followup_experiments(final_target_not_met["next_experiments"])
        state["target_not_met_summary"] = final_target_not_met
        save_json(run_dir / "target_not_met_controller.json", final_target_not_met)
        state["artifacts"]["target_not_met_controller_path"] = str(run_dir / "target_not_met_controller.json")
        state["knowledge_used"] = list(
            dict.fromkeys(state.get("knowledge_used", []) + final_target_not_met.get("kb_cards_used", []))
        )
        if final_target_not_met.get("missing_dependencies"):
            state["missing_capabilities"] = list(
                dict.fromkeys(state.get("missing_capabilities", []) + final_target_not_met["missing_dependencies"])
            )

    user_benchmark = state.get("user_benchmark")
    all_stage_exhausted = all(bool(value) for value in state.get("stage_exhausted_flags", {}).values()) if state.get("stage_exhausted_flags") else False
    final_status = "SUCCESS_TARGET_MET"
    if target_guard_result["target_status"] == "suspicious":
        final_status = "UNSAFE_MODEL_BLOCKED"
    elif best_score >= target_threshold:
        final_status = "SUCCESS_TARGET_MET"
    elif state.get("active_swarm_stage") == "custom_model_lab" and not all_stage_exhausted:
        final_status = "CUSTOM_MODEL_LAB_ACTIVE"
    elif state.get("active_swarm_stage") == "swarm" and not all_stage_exhausted:
        final_status = "SWARM_ESCALATION_ACTIVE"
    elif state.get("active_swarm_stage") == "stuck_sign" and not all_stage_exhausted:
        final_status = "STUCK_STAGE_2_ACTIVE"
    elif user_benchmark is not None and best_score >= float(user_benchmark):
        final_status = "PARTIAL_SUCCESS"
    elif user_benchmark is not None and best_score < float(user_benchmark):
        final_status = "UNDERPERFORMED_USER_BENCHMARK"
    elif not run_trust_status.get("production_ready", False):
        final_status = "EXPERIMENTAL_EXPORT_ONLY" if best_score < target_threshold and state.get("active_swarm_stage") == "custom_model_lab" else "TARGET_NOT_MET"

    if best_score < target_threshold:
        export_debate = record_debate(
            "export_trust",
            {
                "target_gap": float(target_threshold - best_score),
                "best_score": best_score,
            },
        )
        if export_debate.get("recommended_action") == "experimental_export_only":
            final_status = "EXPERIMENTAL_EXPORT_ONLY" if final_status == "TARGET_NOT_MET" else final_status
    save_json(
        run_dir / "run_outcome_status.json",
        {
            "final_status": final_status,
            "stop_reason": state.get("stop_reason", ""),
            "target_score": target_threshold,
            "best_score": best_score,
            "user_benchmark": user_benchmark,
            "majority_baseline": majority_baseline,
            "active_swarm_stage": state.get("active_swarm_stage"),
            "escalation_reason": state.get("escalation_reason"),
            "all_stage_exhausted": all_stage_exhausted,
            "evaluated_finalists": evaluated_models,
            "finalist_training_budget": max_finalists_to_train,
            "elapsed_seconds": int(time.time() - state["started_at"]),
            "run_budget_seconds": timeout_seconds,
        },
    )
    state["artifacts"]["run_outcome_status_path"] = str(run_dir / "run_outcome_status.json")
    export_kb = kb_runtime.query(
        {
            "task_type": profile.get("task_type", "classification"),
            "metric": "accuracy" if profile.get("task_type") == "classification" else "r2",
            "target_score": target_threshold,
            "best_score": best_score,
            "score_gap": target_threshold - best_score,
            "dataset_profile": profile,
            "sherlock_deduction": sherlock_deduction,
            "plateau_events": state.get("plateau_events", []),
            "failed_models": availability_report.get("missing_models", []),
            "successful_clues": state.get("clue_ledger", []),
            "current_errors": {"best_model": best_model_name},
            "available_libraries": kb_runtime.available_libraries(),
        },
        "before_export",
    )
    record_kb_state(run_id, run_dir, "before_export", export_kb)

    supervisor_hypotheses = [
        hypothesis.to_runtime_candidate()
        for hypothesis in (last_supervisor_result.get("hypotheses", []) if last_supervisor_result else [])
        if isinstance(hypothesis, MLHypothesis)
    ]
    finalist_results = [
        {
            "model_name": candidate.get("model_name", ""),
            "score": candidate.get("score", 0.0),
            "validation_score": candidate.get("validation_score", candidate.get("score", 0.0)),
            "hypothesis": candidate.get("hypothesis", {}),
            "evaluated_index": candidate.get("evaluated_index", 0),
        }
        for candidate in model_candidates
    ]
    record_hermes_review(
        "hermes_supervisor_review",
        hermes_supervisor.review_run(
            run_id=run_id,
            dataset_profile=profile,
            sherlock_output=sherlock_deduction,
            skills_matched=matched_skills,
            memory_recalled=similar_runs,
            hypotheses_generated=supervisor_hypotheses[:12],
            plateau_events=state.get("plateau_events", []),
            finalist_results=finalist_results,
            best_candidate={
                "model_name": best_keeper.model_name or best_model_name,
                "score": float(best_keeper.score) if best_keeper.has_model else float(best_score),
                "hypothesis_id": best_keeper.hypothesis_id,
                "source": best_keeper.source,
            },
            trace_events=read_trace_events(run_dir),
        ),
    )

    export_model = best_keeper.model_object if best_keeper.has_model else best_model
    export_model_name = best_keeper.model_name or best_model_name
    export_score = float(best_keeper.score) if best_keeper.has_model else float(best_score)
    model_path = run_dir / "model.joblib"
    joblib.dump(export_model, model_path)
    best_keeper.model_path = str(model_path)
    append_trace_event(
        run_id,
        run_dir,
        "final_export_from_keeper",
        model_name=export_model_name,
        score=export_score,
        model_path=str(model_path),
        keeper_has_model=best_keeper.has_model,
    )

    pipeline_config = {
        "preprocessor": best_hypothesis["preprocessor"] if best_hypothesis else "auto_pipeline",
        "model": export_model_name,
        "best_params": best_params,
        "score": export_score,
        "reason": best_hypothesis["reason"] if best_hypothesis else "No hypothesis metadata available.",
        "requested_hpo_space": best_hypothesis["hpo_space"] if best_hypothesis else {},
        "actual_hpo_space": best_actual_hpo_space,
    }
    for key, value in best_params.items():
        recorded_values = pipeline_config["actual_hpo_space"].get(key, [])
        if recorded_values and value not in recorded_values:
            raise RuntimeError(f"HPO metadata inconsistency detected for '{key}': {value} not in recorded search space.")
    save_json(run_dir / "pipeline_config.json", pipeline_config)
    reproducibility_paths = save_reproducibility_artifacts(
        run_dir=run_dir,
        run_id=run_id,
        source_csv_path=csv_path,
        target_col=target_col,
        profile=profile,
        pipeline_config=pipeline_config,
        metrics=metrics,
        X_train=prepared_train_raw,
        X_val=prepared_val_raw,
        y_train=y_train,
        y_val=y_val,
        feature_names=feature_names,
        validation_strategy=state.get("validation_strategy", "standard"),
        time_series_profile=state.get("time_series_profile") or {},
    )
    state["artifacts"].update(reproducibility_paths)

    portable_artifacts = export_model_bundle(
        run_dir,
        export_model,
        target_col,
        profile,
        bundle,
        export_model_name,
        export_score,
        state.get("validation_strategy", "standard"),
        run_trust_status,
        metrics=metrics,
        pipeline_config=pipeline_config,
    )
    if portable_artifacts.get("portable_validation_error"):
        push_message(
            run_id,
            "Vixana",
            "Portable bundle saved under model_bundle/. Validation warning: "
            f"{portable_artifacts['portable_validation_error']}",
        )
    else:
        fmt = portable_artifacts.get("primary_export_format", "native")
        push_message(
            run_id,
            "Vixana",
            f"Portable export ready: {fmt} in model_bundle/ (see HOW_TO_USE.md and inference.ipynb).",
        )

    clue_report = clue_reporter.build(
        run_dir,
        state.get("clue_ledger_summary", {}),
        state.get("clue_map", {}),
        state.get("stage_transition_history", []),
        state.get("active_agents", []),
        json.loads((run_dir / "run_outcome_status.json").read_text(encoding="utf-8")),
    )
    state["artifacts"]["clue_learning_report_path"] = clue_report["path"]

    set_stage(run_id, "report")
    push_message(run_id, "ReportWriter", "Generating notebook and HTML report.")
    notebook_path, html_path = reporter.write(
        run_dir,
        profile,
        pipeline_config,
        metrics,
        best_history,
        artifact_paths,
        feature_names,
        sherlock_summary=state.get("sherlock_summary") or "",
        search_recommendations=state.get("search_results") or {},
        plateau_escapes=state.get("plateau_events") or [],
        time_series_profile=state.get("time_series_profile") or {},
        trust_status=run_trust_status,
        feature_hypotheses=feature_hypotheses,
        feature_ablation=feature_ablation_results,
        encoding_report=encoding_report,
        model_availability=availability_report,
        baseline_report=baseline_report,
        outcome_status=json.loads((run_dir / "run_outcome_status.json").read_text(encoding="utf-8")),
        clue_report=clue_report["payload"],
        knowledge_used=state.get("knowledge_used", []),
        target_not_met_summary=state.get("target_not_met_summary") or {},
        kb_next_experiments=state.get("kb_next_experiments", []),
        missing_capabilities=state.get("missing_capabilities", []),
    )
    append_node_output(
        run_id,
        "report",
        f"report_html = {html_path}",
        f"notebook = {notebook_path}",
        f"reproducibility_config = {reproducibility_paths['reproducibility_config_path']}",
    )
    training_log_path = write_training_log(run_dir, state)
    state["artifacts"]["training_log_path"] = training_log_path
    markdown_path = write_run_markdown(run_dir, state, profile, pipeline_config, metrics)
    bundle_path = create_results_bundle(run_dir)

    memory.record_run(profile, pipeline_config, export_score, feature_names, run_id)
    push_message(run_id, "MemoryRecorder", "Stored run fingerprint and winning pipeline in local memory.")
    obsidian_memory_path = OBSIDIAN_MEMORY.append_run_lesson(
        run_id=run_id,
        profile={**profile, "target_col": target_col},
        pipeline_config=pipeline_config,
        metrics=metrics,
        outcome=json.loads((run_dir / "run_outcome_status.json").read_text(encoding="utf-8")),
        plateau_events=state.get("plateau_events", []),
    )
    if obsidian_memory_path:
        state["artifacts"]["obsidian_memory_path"] = obsidian_memory_path
        push_message(run_id, "MemoryRecorder", f"Stored compact run lesson in Obsidian memory: {obsidian_memory_path}.")

    final_artifacts = {
        "model_path": str(model_path),
        "report_html_path": html_path,
        "notebook_path": notebook_path,
        "markdown_path": markdown_path,
        "training_log_path": training_log_path,
        "bundle_path": bundle_path,
        "reproducibility_config_path": reproducibility_paths["reproducibility_config_path"],
        "validation_strategy": state.get("validation_strategy", "standard"),
        **portable_artifacts,
    }
    state["artifacts"].update(final_artifacts)
    registry_record = MODEL_REGISTRY.register_run(
        run_id=run_id,
        run_dir=run_dir,
        target_col=target_col,
        profile=profile,
        pipeline_config=pipeline_config,
        metrics=metrics,
        trust_status=run_trust_status,
        artifacts=dict(state["artifacts"]),
        notes=state.get("stop_reason", ""),
    )
    state["model_registry"] = registry_record
    state["artifacts"]["model_registry_id"] = registry_record["model_id"]
    state["artifacts"]["model_registry_db_path"] = str(MODEL_REGISTRY.db_path)
    save_json(run_dir / "model_registry_record.json", registry_record)
    state["artifacts"]["model_registry_record_path"] = str(run_dir / "model_registry_record.json")
    push_message(run_id, "Vixana", f"Model registered as {registry_record['model_id']} with status {registry_record['status']}.")

    locked_final_test_path = Path(state["final_test_csv_path"]) if state.get("final_test_csv_path") else None
    if locked_final_test_path and locked_final_test_path.exists():
        try:
            final_test_df = pd.read_csv(locked_final_test_path)
            final_test_report = MODEL_REGISTRY.evaluate_final_test(registry_record["model_id"], final_test_df, target_col)
            save_json(run_dir / "final_test_evaluation.json", final_test_report)
            state["artifacts"]["final_test_evaluation_path"] = str(run_dir / "final_test_evaluation.json")
            if final_test_report.get("metrics"):
                push_message(run_id, "QualityEvaluator", f"Locked final test evaluated: {json.dumps(final_test_report['metrics'], default=str)}")
            else:
                push_message(run_id, "QualityEvaluator", "Locked final test scored without metrics because it has no target column.")
        except Exception as exc:
            final_test_report = {"error": str(exc), "path": str(locked_final_test_path)}
            save_json(run_dir / "final_test_evaluation.json", final_test_report)
            state["artifacts"]["final_test_evaluation_path"] = str(run_dir / "final_test_evaluation.json")
            push_message(run_id, "QualityEvaluator", f"Locked final test evaluation skipped: {exc}")
    markdown_path = write_run_markdown(run_dir, state, profile, pipeline_config, metrics)
    bundle_path = create_results_bundle(run_dir)
    state["artifacts"]["markdown_path"] = markdown_path
    state["artifacts"]["bundle_path"] = bundle_path
    state["markdown_path"] = markdown_path
    set_stage(run_id, "completed", active_agents=0)
    promote_best_result(run_id, score=float(export_score), model_name=export_model_name, evaluated_finalists=evaluated_models)
    if stop_requested(run_id):
        push_message(run_id, "Vixana", "Run confirmed and finalized with the current best result.")
    elif final_status == "SUCCESS_TARGET_MET":
        push_message(run_id, "Vixana", "Run completed successfully and met the target.")
    elif state.get("stop_reason") == "time_budget_exhausted":
        push_message(run_id, "Vixana", "Run completed because the time budget was exhausted before the target was reached.")
    elif state.get("stop_reason") in {"finalist_budget_exhausted", "ranked_finalists_exhausted"}:
        push_message(run_id, "Vixana", "Run completed after exhausting the ranked finalist budget without reaching the target.")
    elif final_status == "UNDERPERFORMED_USER_BENCHMARK":
        push_message(run_id, "Vixana", "Run completed but underperformed the provided benchmark. Escalate feature engineering and dependency availability before trusting this result.")
    elif final_status in {"STUCK_STAGE_2_ACTIVE", "SWARM_ESCALATION_ACTIVE", "CUSTOM_MODEL_LAB_ACTIVE"}:
        push_message(run_id, "Vixana", "Run completed, target not met. Vixana is using the knowledge base and escalation stack to generate stronger experiments.")
    elif final_status == "TARGET_NOT_MET":
        push_message(run_id, "Vixana", "Target not met. Vixana used the knowledge base to diagnose the gap and generate stronger next experiments.")
    else:
        push_message(run_id, "Vixana", "Run completed, but the export is still experimental because the target was not met safely.")


class _MainPipelineAdapter:
    """Observational wrapper around an existing production pipeline function."""

    def __init__(
        self,
        architecture: str,
        runner: Any,
        *,
        adapter_identity: str,
        contract_version: str,
        forwarded_payload_keys: tuple[str, ...] = (),
    ) -> None:
        self.architecture = architecture
        self._runner = runner
        self.adapter_identity = adapter_identity
        self.contract_version = contract_version
        self._forwarded_payload_keys = forwarded_payload_keys

    def execute(self, request: ProductionExecutionRequest) -> ProductionAdapterResult:
        payload = request.payload
        plan = request.plan
        receipt = request.receipt
        state = RUNS[plan.run_id]
        state["architecture_contract"] = ArchitectureStatusEnvelope(
            requested=receipt.requested_architecture,
            admitted=receipt.admitted_architecture,
            executed=plan.architecture,
            reported=plan.architecture,
            admission_decision=receipt.decision,
            migration_policy_identity=receipt.migration_policy_identity,
            admission_receipt_identity=receipt.receipt_id,
            admission_receipt_digest=receipt.digest,
            dispatch_plan_identity=plan.plan_id,
            dispatch_plan_digest=plan.digest,
            adapter_identity=plan.adapter_identity,
            adapter_contract_version=plan.adapter_contract_version,
        ).to_dict()
        self._runner(
            plan.run_id,
            Path(payload["csv_path"]),
            str(payload["target_col"]),
            float(payload["goal_metric"]),
            task_type_override=payload.get("task_type_override"),
            **{key: payload.get(key) for key in self._forwarded_payload_keys},
        )
        completion = "COMPLETED" if state.get("stage") == "completed" else str(
            state.get("status") or state.get("stage") or "COMPLETED"
        ).upper()
        body = {
            "run_id": plan.run_id,
            "architecture": plan.architecture,
            "plan_digest": plan.digest,
            "receipt_digest": receipt.digest,
            "completion_state": completion,
        }
        return ProductionAdapterResult(
            run_id=plan.run_id,
            executed_architecture=plan.architecture,
            reported_architecture=plan.architecture,
            completion_state=completion,
            deployable=bool(state.get("artifacts", {}).get("model_path")),
            scientific_evidence=False,
            result_identity=f"legacy_result_{canonical_digest(body)[:24]}",
            payload=body,
        )


class _UnavailableV6ProductionAdapter:
    adapter_identity = "vixana.v6.production-adapter"
    contract_version = "1.0.0"

    def execute(self, request: ProductionExecutionRequest) -> ProductionAdapterResult:
        payload = dict(getattr(request, "payload", {}) or {})
        if not isinstance(payload, dict):
            raise RuntimeError(
                "V6 real fitting is unavailable without separately authorized capability"
            )

        is_synthetic = bool(payload.get("is_synthetic") or payload.get("synthetic"))
        if not is_synthetic:
            raise RuntimeError(
                "V6 real fitting is unavailable without separately authorized capability"
            )

        source_id = str(payload.get("source_id", ""))
        fixture_id = str(payload.get("fixture_id") or source_id)
        from .automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
        if not fixture_id or not GLOBAL_TRUSTED_FIXTURE_REGISTRY.is_registered(fixture_id):
            raise RuntimeError(
                f"Unauthorized production dispatch: fixture_id {fixture_id!r} is not registered in trusted fixture registry"
            )

        records = payload.get("dataset_records")
        row_ids = payload.get("row_ids")
        target_column = str(payload.get("target_column", "target"))
        if records is None or row_ids is None:
            raise RuntimeError(
                f"Unauthorized production dispatch: missing dataset_records or row_ids for fixture {fixture_id!r}"
            )
        if not GLOBAL_TRUSTED_FIXTURE_REGISTRY.verify_commitment(fixture_id, records, row_ids, target_column):
            raise RuntimeError(
                f"Unauthorized production dispatch: payload records do not match cryptographic commitment of {fixture_id!r}"
            )

        from .automl.v6.deterministic_coordinator import DeterministicAutoMLProductionAdapter
        adapter = DeterministicAutoMLProductionAdapter()
        return adapter.execute(request)


def _get_gate5_adapter_registry() -> ArchitectureAdapterRegistry:
    global GATE5_ADAPTER_REGISTRY
    if GATE5_ADAPTER_REGISTRY is None:
        registry = ArchitectureAdapterRegistry()
        registry.register(
            AdapterRegistration(
                architecture="v4_pipeline",
                adapter_identity="backend.main._run_v4_pipeline",
                contract_version="legacy-v4_pipeline/1.0",
                factory=lambda: _MainPipelineAdapter(
                    "v4_pipeline",
                    _run_v4_pipeline,
                    adapter_identity="backend.main._run_v4_pipeline",
                    contract_version="legacy-v4_pipeline/1.0",
                ),
                authorized_workloads=(WorkloadKind.TRAINING_WORKER,),
                runtime_capable=True,
                supported_task_types=(),
            )
        )
        registry.register(
            AdapterRegistration(
                architecture="v5_pipeline",
                adapter_identity="backend.main._run_v5_pipeline",
                contract_version="legacy-v5_pipeline/1.0",
                factory=lambda: _MainPipelineAdapter(
                    "v5_pipeline",
                    _run_v5_pipeline,
                    adapter_identity="backend.main._run_v5_pipeline",
                    contract_version="legacy-v5_pipeline/1.0",
                ),
                authorized_workloads=(WorkloadKind.TRAINING_WORKER,),
                runtime_capable=True,
                supported_task_types=(),
            )
        )
        registry.register(
            AdapterRegistration(
                architecture="core_v5_7",
                adapter_identity="backend.main._run_core_v5_7_pipeline",
                contract_version="core_v5_7/1.0",
                factory=lambda: _MainPipelineAdapter(
                    "core_v5_7",
                    _run_core_v5_7_pipeline,
                    adapter_identity="backend.main._run_core_v5_7_pipeline",
                    contract_version="core_v5_7/1.0",
                    forwarded_payload_keys=("requested_max_minutes", "final_test_path"),
                ),
                authorized_workloads=(WorkloadKind.TRAINING_WORKER,),
                runtime_capable=True,
                supported_task_types=("auto", "classification", "regression"),
            )
        )
        registry.register(
            AdapterRegistration(
                architecture="g_final",
                adapter_identity="backend.main._run_g_final_pipeline",
                contract_version="g_final/1.0",
                factory=lambda: _MainPipelineAdapter(
                    "g_final",
                    _run_g_final_pipeline,
                    adapter_identity="backend.main._run_g_final_pipeline",
                    contract_version="g_final/1.0",
                    forwarded_payload_keys=("requested_max_minutes", "final_test_path"),
                ),
                authorized_workloads=(WorkloadKind.TRAINING_WORKER,),
                runtime_capable=True,
                supported_task_types=("auto", "classification", "regression"),
            )
        )
        registry.register(
            AdapterRegistration(
                architecture="v6_pipeline",
                adapter_identity=_UnavailableV6ProductionAdapter.adapter_identity,
                contract_version=_UnavailableV6ProductionAdapter.contract_version,
                factory=_UnavailableV6ProductionAdapter,
                authorized_workloads=(),
                runtime_capable=False,
                supported_task_types=("auto", "classification", "regression"),
            )
        )
        GATE5_ADAPTER_REGISTRY = registry
    return GATE5_ADAPTER_REGISTRY


def _get_gate5_dispatch_authority() -> ProductionDispatchAuthority:
    if GATE5_DISPATCH_AUTHORITY is not None:
        return GATE5_DISPATCH_AUTHORITY
    return ProductionDispatchAuthority(
        _get_gate5_adapter_registry(),
        ledger=GATE5_MIGRATION_AUTHORITY.ledger,
    )


def _gate5_execution_route(
    *,
    architecture_mode: str | None,
    project_id: str | None,
    forwarded_location: str | None = None,
    forwarded_owner_identity: str | None = None,
) -> ExecutionRouteIdentity:
    """Resolve a request's execution owner before admission; never after it."""

    if forwarded_location is not None or forwarded_owner_identity is not None:
        if (
            SESSION_CONTAINERS.role != "worker"
            or forwarded_location != ExecutionLocation.SESSION_CONTAINER.value
            or not forwarded_owner_identity
            or forwarded_owner_identity != project_id
        ):
            raise ValueError("invalid session-container execution-route handoff")
        return ExecutionRouteIdentity(
            location=ExecutionLocation.SESSION_CONTAINER,
            owner_identity=forwarded_owner_identity,
        )
    normalized = str(architecture_mode or "").strip().lower().replace("-", "_")
    requested_v6 = normalized in {"v6", "v6_pipeline", "pipeline_v6"}
    default_v6 = not normalized and (
        GATE5_MIGRATION_AUTHORITY.policy.default_architecture == "v6_pipeline"
    )
    if session_containers_active() and not (requested_v6 or default_v6):
        # This route is evaluated only at the orchestrator. The worker receives
        # the exact project owner after stateful project setup and performs the
        # sole commitment for preserved V4/V5 behavior.
        return ExecutionRouteIdentity(
            location=ExecutionLocation.LOCAL_BACKEND,
            owner_identity="backend:pre-container-evaluation",
        )
    return ExecutionRouteIdentity(
        location=ExecutionLocation.LOCAL_BACKEND,
        owner_identity="backend:local",
    )


def _gate5_admission_request(
    *,
    architecture_mode: str | None,
    filename: str,
    target_col: str,
    task_type: str | None,
    goal_metric: float,
    max_minutes: int,
    execution_max_minutes: int,
    dataset_digest: str,
    final_test_digest: str | None,
    context_inputs_digest: str,
    forced_hypotheses: list[dict[str, Any]] | None,
    improvement_note: str,
    resource_policy_identity: str,
    governance_enabled: bool,
    execution_route: ExecutionRouteIdentity,
    requested_policy_digest: str | None,
) -> MigrationAdmissionRequest:
    return MigrationAdmissionRequest(
        request_id=f"request_{uuid.uuid4().hex[:16]}",
        architecture_mode=architecture_mode,
        target_column=target_col,
        task_type=task_type,
        filename=filename,
        goal_metric=goal_metric,
        max_minutes=max_minutes,
        dataset_digest=dataset_digest,
        execution_max_minutes=execution_max_minutes,
        final_test_digest=final_test_digest,
        context_inputs_digest=context_inputs_digest,
        forced_hypotheses_digest=canonical_digest(forced_hypotheses),
        improvement_note_digest=canonical_digest(improvement_note),
        resource_policy_identity=resource_policy_identity,
        split_input_policy_identity="gate5.split-input-policy/not-applicable",
        governance_enabled=governance_enabled,
        execution_route=execution_route,
        requested_policy_digest=requested_policy_digest,
        workload=GATE5_REQUEST_WORKLOAD,
    )


def _evaluate_gate5_admission(
    request: MigrationAdmissionRequest,
):
    capabilities = _get_gate5_adapter_registry().capabilities(
        policy=GATE5_MIGRATION_AUTHORITY.policy,
        workload=request.workload,
    )
    return GATE5_MIGRATION_AUTHORITY.evaluate(request, capabilities=capabilities)


def _commit_gate5_admission(
    request: MigrationAdmissionRequest,
) -> AdmissionCommitment:
    registry = _get_gate5_adapter_registry()
    return GATE5_MIGRATION_AUTHORITY.admit(
        request,
        capability_resolver=lambda policy: registry.capabilities(
            policy=policy,
            workload=request.workload,
        ),
    )


def _admitted_architecture_contract(
    commitment: AdmissionCommitment,
) -> ArchitectureStatusEnvelope:
    if not commitment.admitted or commitment.dispatch_plan is None:
        raise ValueError("refused request cannot acquire admitted architecture status")
    receipt = commitment.receipt
    plan = commitment.dispatch_plan
    return ArchitectureStatusEnvelope(
        requested=receipt.requested_architecture,
        admitted=receipt.admitted_architecture,
        executed=None,
        reported=None,
        admission_decision=receipt.decision,
        migration_policy_identity=receipt.migration_policy_identity,
        admission_receipt_identity=receipt.receipt_id,
        admission_receipt_digest=receipt.digest,
        dispatch_plan_identity=plan.plan_id,
        dispatch_plan_digest=plan.digest,
        adapter_identity=plan.adapter_identity,
        adapter_contract_version=plan.adapter_contract_version,
    )


def _record_gate5_integrity_failure(
    *,
    run_id: str,
    state: dict[str, Any],
    detail: str,
) -> None:
    receipt_payload = state.get("migration_receipt") or {}
    plan_payload = state.get("dispatch_plan") or {}
    policy_identity = str(
        receipt_payload.get("migration_policy_identity")
        or GATE5_MIGRATION_AUTHORITY.policy.identity.value
    )
    if not policy_identity.startswith("migration:"):
        policy_identity = GATE5_MIGRATION_AUTHORITY.policy.identity.value
    refs = tuple(
        value
        for value in (
            receipt_payload.get("receipt_id"),
            plan_payload.get("plan_id"),
        )
        if isinstance(value, str) and value
    )
    recent = tuple(
        event
        for event in GATE5_MIGRATION_AUTHORITY.ledger.events[-2:]
        if event.run_id == run_id
    )
    if not any(
        event.event_type is MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE
        for event in recent
    ):
        GATE5_MIGRATION_AUTHORITY.ledger.append(
            MigrationEventType.ARCHITECTURE_INTEGRITY_FAILURE,
            request_id=None,
            run_id=run_id,
            migration_policy_identity=policy_identity,
            evidence_refs=refs,
            payload={"reason_code": "RESTART_CUSTODY_INVALID", "detail": detail},
        )
    if not any(
        event.event_type is MigrationEventType.RUN_FAILED for event in recent
    ):
        GATE5_MIGRATION_AUTHORITY.ledger.append(
            MigrationEventType.RUN_FAILED,
            request_id=None,
            run_id=run_id,
            migration_policy_identity=policy_identity,
            evidence_refs=refs,
            payload={
                "reason_code": "RESTART_CUSTODY_INVALID",
                "failure_stage": "RESTART_CUSTODY_VERIFICATION",
                "error_type": "ArchitectureIntegrityError",
            },
        )
    state["status"] = "failed"
    state["stage"] = "failed"
    state["error"] = detail


def _record_gate5_admitted_failure(
    commitment: AdmissionCommitment,
    *,
    stage: str,
    exc: Exception,
) -> None:
    if commitment.receipt.run_id is None or commitment.dispatch_plan is None:
        raise ValueError("refused request cannot record an admitted-run failure")
    run_id = commitment.receipt.run_id
    GATE5_MIGRATION_AUTHORITY.ledger.append(
        MigrationEventType.RUN_FAILED,
        request_id=None,
        run_id=run_id,
        migration_policy_identity=commitment.receipt.migration_policy_identity,
        evidence_refs=(
            commitment.receipt.receipt_id,
            commitment.dispatch_plan.plan_id,
        ),
        payload={
            "reason_code": "POST_ADMISSION_SETUP_FAILED",
            "failure_stage": stage,
            "error_type": type(exc).__name__,
            "diagnostic": str(exc)[:500],
        },
    )
    state = RUNS.get(run_id)
    if state is not None:
        state["status"] = "failed"
        state["stage"] = "failed"
        state["error"] = str(exc)[:500]
        state["gate5_failure_stage"] = stage


def _record_gate5_runtime_failure(
    *,
    plan: ArchitectureDispatchPlan | None,
    receipt: MigrationReceipt | None,
    stage: str,
    exc: Exception,
) -> None:
    """Ensure an admitted asynchronous failure has one terminal ledger event."""

    if plan is None or receipt is None or receipt.run_id != plan.run_id:
        return
    events = GATE5_MIGRATION_AUTHORITY.ledger.events
    if events:
        latest = events[-1]
        if (
            latest.run_id == plan.run_id
            and latest.event_type is MigrationEventType.RUN_FAILED
        ):
            return
    GATE5_MIGRATION_AUTHORITY.ledger.append(
        MigrationEventType.RUN_FAILED,
        request_id=None,
        run_id=plan.run_id,
        migration_policy_identity=plan.migration_policy_identity,
        evidence_refs=(receipt.receipt_id, plan.plan_id),
        payload={
            "reason_code": "ASYNC_PRODUCTION_EXECUTION_FAILED",
            "failure_stage": stage,
            "error_type": type(exc).__name__,
            "diagnostic": str(exc)[:500],
        },
    )


def _record_gate5_lifecycle_failure(
    *,
    plan: ArchitectureDispatchPlan,
    receipt: MigrationReceipt,
    stage: str,
    reason_code: str,
    exc: Exception,
) -> None:
    """Record one contained failure for work performed after admission."""

    if receipt.run_id != plan.run_id:
        raise ArchitectureIntegrityError(
            "lifecycle failure evidence is detached from admission custody"
        )
    GATE5_MIGRATION_AUTHORITY.ledger.append(
        MigrationEventType.RUN_FAILED,
        request_id=None,
        run_id=plan.run_id,
        migration_policy_identity=plan.migration_policy_identity,
        evidence_refs=(receipt.receipt_id, plan.plan_id),
        payload={
            "reason_code": reason_code,
            "failure_stage": stage,
            "error_type": type(exc).__name__,
            "diagnostic": str(exc)[:500],
        },
    )
    state = RUNS.get(plan.run_id)
    if state is not None:
        state["status"] = "failed"
        state["stage"] = "failed"
        state["error"] = str(exc)[:500]
        state["gate5_failure_stage"] = stage


def _admitted_custody_from_state(
    state: dict[str, Any],
) -> tuple[ArchitectureDispatchPlan, MigrationReceipt] | None:
    if state.get("resolution_source") != "gate5_admission_receipt":
        return None
    raw_plan = state.get("dispatch_plan")
    raw_receipt = state.get("migration_receipt")
    if not isinstance(raw_plan, dict) or not isinstance(raw_receipt, dict):
        raise ArchitectureIntegrityError(
            "admitted run state lacks dispatch or receipt custody"
        )
    plan = dispatch_plan_from_dict(raw_plan)
    receipt = migration_receipt_from_dict(raw_receipt)
    if plan.admission_receipt_digest != receipt.digest:
        raise ArchitectureIntegrityError(
            "admitted run state contains detached dispatch custody"
        )
    return plan, receipt


def _verified_local_admitted_custody(
    run_id: str,
    state: dict[str, Any],
) -> tuple[ArchitectureDispatchPlan, MigrationReceipt] | None:
    """Prove local lifecycle custody against the immutable persisted record."""

    projected = _admitted_custody_from_state(state)
    if projected is None:
        return None
    projected_plan, projected_receipt = projected
    custody = load_gate5_custody(OUTPUTS_DIR / run_id, run_id=run_id)
    if (
        custody.dispatch_plan.digest != projected_plan.digest
        or custody.receipt.digest != projected_receipt.digest
    ):
        raise ArchitectureIntegrityError(
            "admitted run state differs from persisted lifecycle custody"
        )
    if custody.dispatch_plan.execution_route.location is not ExecutionLocation.LOCAL_BACKEND:
        raise ArchitectureIntegrityError(
            "local cancellation cannot consume non-local dispatch custody"
        )
    return custody.dispatch_plan, custody.receipt


def _trusted_local_custody_for_run(
    run_id: str,
) -> tuple[ArchitectureDispatchPlan, MigrationReceipt] | None:
    try:
        custody = load_gate5_custody(OUTPUTS_DIR / run_id, run_id=run_id)
    except Exception:
        return None
    return custody.dispatch_plan, custody.receipt


def _record_remote_lifecycle_failure(
    *,
    custody: SessionRunHandoff,
    stage: str,
    reason_code: str,
    exc: Exception,
) -> None:
    duplicate = any(
        event.run_id == custody.remote_run_id
        and event.event_type is MigrationEventType.RUN_FAILED
        and event.payload.get("reason_code") == reason_code
        for event in GATE5_MIGRATION_AUTHORITY.ledger.events[-4:]
    )
    if duplicate:
        return
    GATE5_MIGRATION_AUTHORITY.ledger.append(
        MigrationEventType.RUN_FAILED,
        request_id=custody.orchestrator_request_id,
        run_id=custody.remote_run_id,
        migration_policy_identity=str(custody.remote_migration_policy_identity),
        evidence_refs=tuple(
            value
            for value in (
                custody.handoff_id,
                custody.remote_admission_receipt_identity,
                custody.remote_dispatch_plan_identity,
            )
            if value is not None
        ),
        payload={
            "reason_code": reason_code,
            "failure_stage": stage,
            "error_type": type(exc).__name__,
            "diagnostic": str(exc)[:500],
            "route_owner_identity": custody.route_owner_identity,
            "remote_architecture": custody.remote_architecture,
        },
    )


def _validate_remote_container_admission(
    *,
    payload: dict[str, Any],
    project: SessionProject,
) -> tuple[str, MigrationReceipt, ArchitectureDispatchPlan]:
    """Validate exact remote admission custody before route registration."""

    run_id = payload.get("run_id")
    receipt_raw = payload.get("migration_receipt")
    plan_raw = payload.get("dispatch_plan")
    contract = payload.get("architecture_contract")
    if (
        not isinstance(run_id, str)
        or not run_id.startswith("run_")
        or not isinstance(receipt_raw, dict)
        or not isinstance(plan_raw, dict)
        or not isinstance(contract, dict)
    ):
        raise ArchitectureIntegrityError(
            "container worker response lacks exact admitted-run custody"
        )
    receipt = migration_receipt_from_dict(receipt_raw)
    plan = dispatch_plan_from_dict(plan_raw)
    route = plan.execution_route
    if (
        receipt.run_id != run_id
        or plan.run_id != run_id
        or plan.admission_receipt_digest != receipt.digest
        or plan.architecture != receipt.admitted_architecture
        or plan.adapter_identity != receipt.adapter_identity
        or plan.adapter_contract_version != receipt.adapter_contract_version
        or route.location is not ExecutionLocation.SESSION_CONTAINER
        or route.owner_identity != project.project_id
        or contract.get("admission_receipt_identity") != receipt.receipt_id
        or contract.get("admission_receipt_digest") != receipt.digest
        or contract.get("dispatch_plan_identity") != plan.plan_id
        or contract.get("dispatch_plan_digest") != plan.digest
        or payload.get("architecture_mode") != plan.architecture
    ):
        raise ArchitectureIntegrityError(
            "container worker response differs from committed remote custody"
        )
    return run_id, receipt, plan


def _record_route_registration_failure(
    *,
    handoff: SessionRunHandoff,
    receipt: MigrationReceipt,
    plan: ArchitectureDispatchPlan,
    exc: Exception,
    failure_stage: str,
    orphan_persisted: bool,
) -> None:
    refs = (handoff.handoff_id, receipt.receipt_id, plan.plan_id)
    payload = {
        "reason_code": "ROUTE_REGISTRATION_FAILED",
        "failure_stage": failure_stage,
        "error_type": type(exc).__name__,
        "diagnostic": str(exc)[:500],
        "handoff_id": handoff.handoff_id,
        "orchestrator_request_id": handoff.orchestrator_request_id,
        "container_identity": handoff.container_identity,
        "route_owner_identity": handoff.route_owner_identity,
        "remote_run_id": plan.run_id,
        "remote_admission_receipt_identity": receipt.receipt_id,
        "remote_admission_receipt_digest": receipt.digest,
        "remote_dispatch_plan_identity": plan.plan_id,
        "remote_dispatch_plan_digest": plan.digest,
        "handoff_status": "ROUTE_REGISTRATION_FAILED",
        "orphan_recovery_persisted": orphan_persisted,
    }
    GATE5_MIGRATION_AUTHORITY.ledger.append(
        MigrationEventType.ROUTE_REGISTRATION_FAILED,
        request_id=handoff.orchestrator_request_id,
        run_id=plan.run_id,
        migration_policy_identity=receipt.migration_policy_identity,
        evidence_refs=refs,
        payload=payload,
    )
    GATE5_MIGRATION_AUTHORITY.ledger.append(
        MigrationEventType.RUN_FAILED,
        request_id=handoff.orchestrator_request_id,
        run_id=plan.run_id,
        migration_policy_identity=receipt.migration_policy_identity,
        evidence_refs=refs,
        payload=payload,
    )


def _commit_remote_container_route(
    *,
    prepared_handoff: SessionRunHandoff,
    project: SessionProject,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Make a remote admission durably identifiable before registering it."""

    run_id, receipt, plan = _validate_remote_container_admission(
        payload=payload,
        project=project,
    )
    remote_handoff = None
    stage = "REMOTE_ADMISSION_HANDOFF_PERSISTENCE"
    try:
        remote_handoff = SESSION_CONTAINERS.record_remote_admission(
            prepared_handoff,
            run_id=run_id,
            admission_receipt_identity=receipt.receipt_id,
            admission_receipt_digest=receipt.digest,
            dispatch_plan_identity=plan.plan_id,
            dispatch_plan_digest=plan.digest,
            architecture=plan.architecture,
            migration_policy_identity=receipt.migration_policy_identity,
            admission_sequence=receipt.sequence,
            commitment_event_identity=receipt.commitment_event_id,
        )
        stage = "ORCHESTRATOR_ROUTE_REGISTRATION"
        SESSION_CONTAINERS.record_run(
            run_id,
            project.project_id,
            custody=remote_handoff,
        )
        stage = "ROUTE_HANDOFF_COMPLETION"
        SESSION_CONTAINERS.mark_handoff_committed(remote_handoff)
    except Exception as exc:
        orphan_persisted = False
        if remote_handoff is None:
            try:
                SESSION_CONTAINERS.record_orphaned_remote_admission(
                    prepared_handoff,
                    run_id=run_id,
                    admission_receipt_identity=receipt.receipt_id,
                    admission_receipt_digest=receipt.digest,
                    dispatch_plan_identity=plan.plan_id,
                    dispatch_plan_digest=plan.digest,
                    architecture=plan.architecture,
                    migration_policy_identity=receipt.migration_policy_identity,
                    admission_sequence=receipt.sequence,
                    commitment_event_identity=receipt.commitment_event_id,
                    failure_stage=stage,
                )
                orphan_persisted = True
            except Exception:
                pass
        if remote_handoff is not None:
            try:
                SESSION_CONTAINERS.mark_handoff_registration_failed(
                    remote_handoff, failure=exc
                )
            except Exception:
                # REMOTE_ADMITTED evidence was already durably committed and
                # remains sufficient for deterministic reconciliation.
                pass
        _record_route_registration_failure(
            handoff=remote_handoff or prepared_handoff,
            receipt=receipt,
            plan=plan,
            exc=exc,
            failure_stage=stage,
            orphan_persisted=orphan_persisted,
        )
        raise HTTPException(
            status_code=503,
            detail={
                "reason_code": "ROUTE_REGISTRATION_FAILED",
                "handoff_status": "ROUTE_REGISTRATION_FAILED",
                "handoff_id": (remote_handoff or prepared_handoff).handoff_id,
                "run_id": run_id,
                "project_id": project.project_id,
                "remote_admission_preserved": (
                    remote_handoff is not None or orphan_persisted
                ),
                "failure_stage": stage,
            },
        ) from exc
    return payload


def _custody_material_path(run_dir: Path, path: Path | None) -> str | None:
    if path is None:
        return None
    resolved = path.resolve()
    try:
        return resolved.relative_to(run_dir.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def _persist_gate5_run_custody(
    *,
    run_dir: Path,
    commitment: AdmissionCommitment,
    csv_path: Path,
    final_test_path: Path | None,
    context_paths: tuple[Path, ...],
    forced_hypotheses: list[dict[str, Any]] | None,
    improvement_note: str,
    governance_enabled: bool,
) -> PersistedGate5Custody:
    if commitment.dispatch_plan is None or commitment.receipt.run_id is None:
        raise ValueError("refused request cannot persist run custody")
    custody = PersistedGate5Custody(
        run_id=commitment.receipt.run_id,
        receipt=commitment.receipt,
        dispatch_plan=commitment.dispatch_plan,
        dataset_relative_path=str(_custody_material_path(run_dir, csv_path)),
        final_test_relative_path=_custody_material_path(run_dir, final_test_path),
        context_relative_paths=tuple(
            str(_custody_material_path(run_dir, path)) for path in context_paths
        ),
        forced_hypotheses=(
            None
            if forced_hypotheses is None
            else tuple(dict(item) for item in forced_hypotheses)
        ),
        improvement_note=improvement_note,
        governance_enabled=governance_enabled,
    )
    write_gate5_custody(run_dir, custody)
    return custody


def _restore_gate5_execution_request(
    *,
    run_id: str,
    state: dict[str, Any],
) -> ProductionExecutionRequest | None:
    run_dir = OUTPUTS_DIR / run_id
    custody_path = run_dir / GATE5_CUSTODY_FILENAME
    if state.get("resolution_source") != "gate5_admission_receipt":
        if not custody_path.is_file():
            return None
        state["resolution_source"] = "gate5_admission_receipt"
    custody = load_gate5_custody(run_dir, run_id=run_id)
    receipt = custody.receipt
    plan = custody.dispatch_plan
    receipt_raw = state.get("migration_receipt")
    if isinstance(receipt_raw, dict) and migration_receipt_from_dict(receipt_raw).digest != receipt.digest:
        raise ValueError("restored run receipt differs from persisted Gate 5 custody")
    plan_raw = state.get("dispatch_plan")
    if isinstance(plan_raw, dict) and dispatch_plan_from_dict(plan_raw).digest != plan.digest:
        raise ValueError("restored run dispatch plan differs from persisted Gate 5 custody")
    request = ProductionExecutionRequest(
        plan=plan,
        receipt=receipt,
        payload=custody.execution_payload(run_dir),
    )
    _get_gate5_dispatch_authority().verify(request)
    state["migration_receipt"] = to_primitive(receipt)
    state["dispatch_plan"] = to_primitive(plan)
    state["execution_route"] = to_primitive(plan.execution_route)
    state["source_csv_path"] = str(request.payload["csv_path"])
    state["target_col"] = plan.input_contract.target_column
    state["task_type_override"] = (
        "" if plan.input_contract.task_type == "auto" else plan.input_contract.task_type
    )
    state["goal_metric"] = plan.input_contract.goal_metric
    state["requested_max_minutes"] = plan.input_contract.requested_max_minutes
    state["max_minutes"] = plan.input_contract.execution_max_minutes
    state["gate5_forced_hypotheses"] = request.payload["forced_hypotheses"]
    state["gate5_improvement_note"] = custody.improvement_note
    state["final_test_csv_path"] = (
        "" if request.payload["final_test_path"] is None else str(request.payload["final_test_path"])
    )
    state["context_input_paths"] = [str(path) for path in request.payload["context_input_paths"]]
    state["gate5_resource_policy_identity"] = plan.input_contract.resource_policy_identity
    state["governance_mode"] = custody.governance_enabled
    state["_migration_receipt"] = receipt
    state["_dispatch_plan"] = plan
    return request


def _append_resumed_hypothesis(
    *,
    run_dir: Path,
    validated_plan: Any,
    paused_iteration: int,
) -> None:
    from .hypothesis.hypothesis import DataHypothesis
    from .hypothesis.hypothesis_ledger import HypothesisLedger

    ledger = HypothesisLedger(str(run_dir))
    latest = ledger.latest()
    plan_payload = validated_plan.model_dump()
    ledger.add(
        DataHypothesis(
            created_by=f"human_resume_iter{paused_iteration + 1}",
            target_for="stage1",
            iteration=paused_iteration + 1,
            data_instructions=plan_payload,
            model_instructions=plan_payload.get("model_instructions", {}),
            data_summary=latest.data_summary if latest else {},
            previous_attempts=ledger.all_failures(),
        )
    )


async def _resume_admitted_gate5_run(
    *,
    run_id: str,
    state: dict[str, Any],
    run_dir: Path,
    paused_file: Path,
    validated_plan: Any,
    paused_iteration: int,
    execution: ProductionExecutionRequest,
) -> dict[str, str]:
    """Contain every resume side effect after exact custody verification."""

    plan = execution.plan
    receipt = execution.receipt
    if plan.run_id != run_id or receipt.run_id != run_id:
        raise ArchitectureIntegrityError("resume execution custody has the wrong run")
    stage = "RESUME_HYPOTHESIS_UPDATE"
    scheduled_coroutine = None
    try:
        _gate5_resume_checkpoint(stage)
        _append_resumed_hypothesis(
            run_dir=run_dir,
            validated_plan=validated_plan,
            paused_iteration=paused_iteration,
        )

        stage = "RESUME_STATE_MUTATION"
        _gate5_resume_checkpoint(stage)
        state["status"] = "running"
        state["stage"] = "stage_1_data_reasoning"
        state["active_agent_count"] = 7
        sync_run_fields(
            run_id,
            **{"stage": "stage_1_data_reasoning"},
            active_agent_count=7,
        )
        push_message(
            run_id,
            "Vixana",
            f"Pipeline resumed successfully by user at iteration {paused_iteration + 1}.",
        )

        stage = "RESUME_PAUSED_MARKER_REMOVAL"
        _gate5_resume_checkpoint(stage)
        paused_file.unlink(missing_ok=True)

        stage = "RESUME_TASK_SCHEDULING"
        _gate5_resume_checkpoint(stage)
        payload = execution.payload
        scheduled_coroutine = pipeline_wrapper(
            run_id,
            Path(payload["csv_path"]),
            str(payload["target_col"]),
            float(payload["goal_metric"]),
            int(payload["max_minutes"]),
            forced_hypotheses=payload["forced_hypotheses"],
            improvement_note=str(payload["improvement_note"]),
            final_test_path=payload["final_test_path"],
            task_type_override=payload["task_type_override"],
            architecture_mode=plan.architecture,
            dispatch_plan=plan,
            migration_receipt=receipt,
            requested_max_minutes=int(payload["requested_max_minutes"]),
            context_input_paths=tuple(payload["context_input_paths"]),
            governance_enabled=bool(payload["governance_enabled"]),
        )
        asyncio.create_task(scheduled_coroutine)
        scheduled_coroutine = None
        return {"status": "resumed", "run_id": run_id}
    except Exception as exc:
        if scheduled_coroutine is not None:
            scheduled_coroutine.close()
        _record_gate5_lifecycle_failure(
            plan=plan,
            receipt=receipt,
            stage=stage,
            reason_code="RESUME_SETUP_FAILED",
            exc=exc,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "run_id": run_id,
                "reason_code": "RESUME_SETUP_FAILED",
                "failure_stage": stage,
            },
        ) from exc


def _refusal_http_status(code: AdmissionDecisionCode) -> int:
    if code is AdmissionDecisionCode.REFUSED_AUTHORIZATION:
        return 403
    if code is AdmissionDecisionCode.REFUSED_CAPABILITY_UNAVAILABLE:
        return 503
    if code in {
        AdmissionDecisionCode.REFUSED_DISABLED,
        AdmissionDecisionCode.REFUSED_NOT_OPTED_IN,
        AdmissionDecisionCode.REFUSED_POLICY_MISMATCH,
    }:
        return 409
    return 422


async def _setup_admitted_gate5_run(
    *,
    commitment: AdmissionCommitment,
    file: UploadFile,
    target_col: str,
    goal_metric: float,
    max_minutes: int,
    effective_run_minutes: int,
    task_type: str | None,
    project_id: str | None,
    governance_enabled: bool,
    final_test_file: UploadFile | None,
    metadata_file: UploadFile | None,
    notebook_file: UploadFile | None,
    supplementary_files: list[UploadFile] | None,
    resource_policy_identity: str,
    compare_systems: list[str] | None = None,
) -> dict[str, Any]:
    """Contain every side effect after an immutable Gate 5 admission."""

    assert commitment.receipt.run_id is not None
    assert commitment.dispatch_plan is not None
    run_id = commitment.receipt.run_id
    stage = "RUN_STATE_CREATION"
    scheduled_coroutine = None
    try:
        _gate5_setup_checkpoint(stage)
        RUNS[run_id] = init_run_state(run_id)
        stage = "RUNTIME_ALLOCATION"
        _gate5_setup_checkpoint(stage)
        ensure_run_runtime(run_id)
        stage = "DIRECTORY_SETUP"
        _gate5_setup_checkpoint(stage)
        run_dir = OUTPUTS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        stage = "UPLOAD_INPUT_PREPARATION"
        _gate5_setup_checkpoint(stage)
        csv_path = run_dir / (file.filename or "dataset.csv")
        with csv_path.open("wb") as handle:
            shutil.copyfileobj(file.file, handle)
        final_test_path = None
        if final_test_file is not None and final_test_file.filename:
            final_test_path = run_dir / f"locked_final_test_{final_test_file.filename}"
            with final_test_path.open("wb") as handle:
                shutil.copyfileobj(final_test_file.file, handle)

        all_supp_uploads: list[UploadFile] = []
        if supplementary_files:
            all_supp_uploads.extend(
                upload for upload in supplementary_files if upload and upload.filename
            )
        if metadata_file is not None and metadata_file.filename:
            all_supp_uploads.append(metadata_file)
        if notebook_file is not None and notebook_file.filename:
            all_supp_uploads.append(notebook_file)

        saved_supp_paths: list[Path] = []
        for upload in all_supp_uploads:
            path = run_dir / upload.filename
            with path.open("wb") as handle:
                shutil.copyfileobj(upload.file, handle)
            saved_supp_paths.append(path)

        stage = "CUSTODY_PERSISTENCE"
        _gate5_setup_checkpoint(stage)
        _persist_gate5_run_custody(
            run_dir=run_dir,
            commitment=commitment,
            csv_path=csv_path,
            final_test_path=final_test_path,
            context_paths=tuple(saved_supp_paths),
            forced_hypotheses=None,
            improvement_note="",
            governance_enabled=governance_enabled,
        )

        stage = "INPUT_PARSING"
        _gate5_setup_checkpoint(stage)
        try:
            import pandas as pd

            dataset_cols = pd.read_csv(csv_path, nrows=2).columns.tolist()
        except Exception:
            dataset_cols = [target_col]

        from backend.ingestion.metadata_notebook_parser import (
            audit_context_files_relevance,
            parse_metadata_doc,
            parse_notebook_static,
        )

        audit_res = audit_context_files_relevance(saved_supp_paths, dataset_cols)
        for audit_msg in audit_res.get("audit_messages", []):
            push_message(run_id, "ContextAuditor", audit_msg)

        related_paths = audit_res.get("related_files", [])
        metadata_text_parts: list[str] = []
        user_notebook_attempts: list[dict[str, Any]] = []
        user_notebook_summaries: list[str] = []
        for rel_path in related_paths:
            if rel_path.suffix.lower() == ".ipynb":
                nb_res = parse_notebook_static(rel_path)
                user_notebook_attempts.extend(nb_res.get("user_reported_attempts", []))
                if nb_res.get("extracted_text_summary"):
                    user_notebook_summaries.append(nb_res["extracted_text_summary"])
            else:
                text = parse_metadata_doc(rel_path)
                if text:
                    metadata_text_parts.append(text)

        stage = "RUN_METADATA_CREATION"
        _gate5_setup_checkpoint(stage)
        state = RUNS[run_id]
        state["source_csv_path"] = str(csv_path)
        state["final_test_csv_path"] = str(final_test_path) if final_test_path else ""
        state["user_metadata_text"] = "\n\n".join(metadata_text_parts)
        state["user_notebook_attempts"] = user_notebook_attempts
        state["user_notebook_summary"] = "\n\n".join(user_notebook_summaries)
        state["context_input_paths"] = [str(path) for path in saved_supp_paths]
        state["cloud_research"] = {
            "status": "skipped",
            "reason": "no_agent_research_request",
        }
        state["target_col"] = target_col
        state["goal_metric"] = goal_metric
        state["max_minutes"] = effective_run_minutes
        state["requested_max_minutes"] = max_minutes
        state["gate5_resource_policy_identity"] = resource_policy_identity
        state["compare_systems"] = list(compare_systems or [])
        state["gate5_forced_hypotheses"] = None
        state["gate5_improvement_note"] = ""
        task_type_override = normalize_user_task_type(task_type)
        state["task_type_override"] = task_type_override or ""
        admitted_mode = commitment.dispatch_plan.architecture
        state.update(
            {
                "architecture_mode": admitted_mode,
                "architecture_version": (
                    "v6.0.0" if admitted_mode == "v6_pipeline" else admitted_mode
                ),
                "hybrid_v3_active": False,
                "legacy_linear_active": False,
                "brain_v2_executor_active": False,
                "v4_pipeline_active": admitted_mode == "v4_pipeline",
                "v5_pipeline_active": admitted_mode == "v5_pipeline",
                "v6_pipeline_active": admitted_mode == "v6_pipeline",
                "core_v5_7_active": admitted_mode == "core_v5_7",
                "resolution_source": "gate5_admission_receipt",
                "execution_route": to_primitive(
                    commitment.dispatch_plan.execution_route
                ),
                "warnings": [],
            }
        )
        state["architecture_contract"] = _admitted_architecture_contract(
            commitment
        ).to_dict()
        state["migration_receipt"] = to_primitive(commitment.receipt)
        state["dispatch_plan"] = to_primitive(commitment.dispatch_plan)
        state["_migration_receipt"] = commitment.receipt
        state["_dispatch_plan"] = commitment.dispatch_plan
        if admitted_mode == "v6_pipeline":
            state["v6"] = {
                "schema_version": "vixana.v6.status/1.0",
                "completion_state": "INCOMPLETE_FINALIZATION",
                "agent_status": "DISABLED",
                "evaluation_scope": (
                    "SCRIPTED"
                    if GATE5_REQUEST_WORKLOAD is WorkloadKind.SCRIPTED_TEST
                    else "UNVERIFIED"
                ),
                "scientific_evidence": False,
                "incumbent_ready": False,
                "resource_usage": {},
                "policy_identities": {
                    "migration": commitment.receipt.migration_policy_identity,
                },
            }
        state["hybrid_v3_primary_trainer"] = "legacy_linear_v1"
        state["brain_v2_uses_legacy_pipeline"] = False
        state["project_id"] = project_id or ""
        state["governance_mode"] = governance_enabled
        state["governance_mode_label"] = governance_mode_label(governance_enabled)
        state.update(session_container_meta(project_id=project_id, run_id=run_id))

        stage = "BACKGROUND_TASK_SCHEDULING"
        _gate5_setup_checkpoint(stage)
        scheduled_coroutine = pipeline_wrapper(
            run_id,
            csv_path,
            target_col,
            goal_metric,
            effective_run_minutes,
            final_test_path=final_test_path,
            task_type_override=task_type_override,
            architecture_mode=admitted_mode,
            dispatch_plan=commitment.dispatch_plan,
            migration_receipt=commitment.receipt,
            requested_max_minutes=max_minutes,
            context_input_paths=tuple(saved_supp_paths),
            governance_enabled=governance_enabled,
        )
        asyncio.create_task(scheduled_coroutine)
        scheduled_coroutine = None
        return {
            "run_id": run_id,
            "project_id": project_id or "",
            "final_test_locked": final_test_path is not None,
            "task_type_override": task_type_override,
            "governance_mode": governance_enabled,
            "governance_mode_label": governance_mode_label(governance_enabled),
            "architecture_mode": admitted_mode,
            "architecture_version": state["architecture_version"],
            "architecture_contract": state["architecture_contract"],
            "migration_receipt": state["migration_receipt"],
            "dispatch_plan": state["dispatch_plan"],
            "v6": state.get("v6"),
            "hybrid_v3_active": False,
            **session_container_meta(project_id=project_id, run_id=run_id),
        }
    except Exception as exc:
        if scheduled_coroutine is not None:
            scheduled_coroutine.close()
        _record_gate5_admitted_failure(commitment, stage=stage, exc=exc)
        raise HTTPException(
            status_code=500,
            detail={
                "run_id": run_id,
                "failure_stage": stage,
                "reason_code": "POST_ADMISSION_SETUP_FAILED",
            },
        ) from exc


async def pipeline_wrapper(
    run_id: str,
    csv_path: Path,
    target_col: str,
    goal_metric: float,
    max_minutes: int,
    forced_hypotheses: list[dict[str, Any]] | None = None,
    improvement_note: str = "",
    final_test_path: Path | None = None,
    task_type_override: str | None = None,
    architecture_mode: str | None = None,
    dispatch_plan: ArchitectureDispatchPlan | None = None,
    migration_receipt: MigrationReceipt | None = None,
    requested_max_minutes: int | None = None,
    context_input_paths: tuple[Path, ...] = (),
    governance_enabled: bool | None = None,
) -> None:
    try:
        await asyncio.to_thread(
            run_pipeline,
            run_id,
            csv_path,
            target_col,
            goal_metric,
            max_minutes,
            forced_hypotheses,
            improvement_note,
            final_test_path,
            task_type_override,
            architecture_mode,
            dispatch_plan,
            migration_receipt,
            requested_max_minutes,
            context_input_paths,
            governance_enabled,
        )
    except SuspiciousTargetError as exc:
        _record_gate5_runtime_failure(
            plan=dispatch_plan,
            receipt=migration_receipt,
            stage="ASYNC_PIPELINE_EXECUTION",
            exc=exc,
        )
        RUNS[run_id]["active_agent_count"] = 0
        RUNS[run_id]["error"] = str(exc)
        transition_run_state(
            run_id,
            RunState.S_BLOCKED,
            reason=f"Suspicious target refused: {exc}",
            reason_code="RUN_BLOCKED",
        )
        sync_run_fields(run_id, active_agent_count=0)
        run_dir = OUTPUTS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = write_run_markdown(run_dir, RUNS[run_id])
        RUNS[run_id]["artifacts"]["markdown_path"] = markdown_path
        RUNS[run_id]["markdown_path"] = markdown_path
    except Exception as exc:
        _record_gate5_runtime_failure(
            plan=dispatch_plan,
            receipt=migration_receipt,
            stage="ASYNC_PIPELINE_EXECUTION",
            exc=exc,
        )
        RUNS[run_id]["active_agent_count"] = 0
        RUNS[run_id]["error"] = str(exc)
        transition_run_state(
            run_id,
            RunState.S_FAILED,
            reason=f"Pipeline execution error: {type(exc).__name__}",
            reason_code="RUN_FAILED",
        )
        sync_run_fields(run_id, active_agent_count=0)
        push_message(run_id, "Vixana", f"Pipeline failed: {exc}")
        run_dir = OUTPUTS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = write_run_markdown(run_dir, RUNS[run_id])
        RUNS[run_id]["artifacts"]["markdown_path"] = markdown_path
        RUNS[run_id]["markdown_path"] = markdown_path


@app.get("/architecture/capabilities")
async def get_architecture_capabilities():
    """Describe current routing capability; this endpoint never grants admission."""

    policy = GATE5_MIGRATION_AUTHORITY.policy
    capabilities = _get_gate5_adapter_registry().capabilities(
        policy=policy,
        workload=WorkloadKind.TRAINING_WORKER,
    )
    entries = [to_primitive(capabilities[name]) for name in sorted(capabilities)]
    selectable = [
        capability.architecture
        for capability in capabilities.values()
        if capability.selectable
    ]
    v6 = capabilities.get("v6_pipeline")
    return {
        "schema_version": "vixana.architecture-capabilities/1.0",
        "descriptive_only": True,
        "default_architecture": policy.default_architecture,
        "known_architectures": list(policy.known_architectures),
        "selectable_architectures": sorted(selectable),
        "rollout_state": policy.rollout_state.value,
        "migration_policy_identity": policy.identity.value,
        "migration_policy_version": policy.policy_version,
        "v6_real_execution_authorized": bool(v6 and v6.authorized),
        "v6_runtime_capable": bool(v6 and v6.runtime_capable),
        "supported_status_schema_versions": [
            "vixana.architecture-status/1.0",
            "vixana.v6.status/1.0",
        ],
        "architectures": entries,
    }


@app.post("/run")
async def start_run(
    file: UploadFile = File(...),
    target_col: str = Form(...),
    goal_metric: float = Form(...),
    max_minutes: int = Form(...),
    architecture_mode: str | None = Form(None),
    migration_policy_digest: str | None = Form(None),
    task_type: str | None = Form(None),
    project_id: str | None = Form(None),
    governance_mode: str | None = Form(None),
    governanceMode: str | None = Form(None),
    brain_v2_governance_mode: str | None = Form(None),
    enable_governance: str | None = Form(None),
    final_test_file: UploadFile | None = File(None),
    metadata_file: UploadFile | None = File(None),
    notebook_file: UploadFile | None = File(None),
    supplementary_files: list[UploadFile] = File(None),
    gate5_execution_location: str | None = Form(None),
    gate5_route_owner_identity: str | None = Form(None),
    compare_systems: str | None = Form(None),
):
    from .automl.comparison.run import normalize_systems

    scientific_config = load_swarm_config().get("scientific_loop", {})
    try:
        comparison = normalize_systems(compare_systems if isinstance(compare_systems, str) else None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    requested_mode = str(architecture_mode or "").strip().lower().replace("-", "_")
    if comparison and requested_mode not in {"core_v5_7", "v5_7", "vixana_core_v5_7", "g_final", "vixana_g_final"}:
        raise HTTPException(status_code=422, detail="comparisons run with architecture core_v5_7 or g_final only")
    if requested_mode in {"g_final", "vixana_g_final"}:
        from .automl.vixana_engines import gpu_available

        gpu_ok, gpu_reason = await asyncio.to_thread(gpu_available)
        if not gpu_ok:
            raise HTTPException(status_code=409, detail=f"Vixana G-final needs the GPU: {gpu_reason}")
    effective_run_minutes = resolve_run_minutes(max_minutes, scientific_config)
    governance_source = {
        "governance_mode": governance_mode,
        "governanceMode": governanceMode,
        "brain_v2_governance_mode": brain_v2_governance_mode,
        "enable_governance": enable_governance,
    }
    governance_enabled = resolve_governance_mode(governance_source, default=True)
    try:
        execution_route = _gate5_execution_route(
            architecture_mode=architecture_mode,
            project_id=project_id,
            forwarded_location=(
                gate5_execution_location
                if isinstance(gate5_execution_location, str)
                else None
            ),
            forwarded_owner_identity=(
                gate5_route_owner_identity
                if isinstance(gate5_route_owner_identity, str)
                else None
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    dataset_digest = digest_stream_preserving_position(file.file)
    final_test_digest = (
        digest_stream_preserving_position(final_test_file.file)
        if final_test_file is not None and final_test_file.filename
        else None
    )
    context_uploads = [
        upload
        for upload in [metadata_file, notebook_file, *(supplementary_files or [])]
        if upload is not None and upload.filename
    ]
    context_digest = context_identities_digest(
        (upload.filename or "unnamed", digest_stream_preserving_position(upload.file))
        for upload in context_uploads
    )
    resource_policy_identity = _gate5_resource_policy_identity(scientific_config, comparison)
    admission_request = _gate5_admission_request(
        architecture_mode=architecture_mode,
        filename=file.filename or "dataset.csv",
        target_col=target_col,
        task_type=task_type,
        goal_metric=goal_metric,
        max_minutes=max_minutes,
        execution_max_minutes=effective_run_minutes,
        dataset_digest=dataset_digest,
        final_test_digest=final_test_digest,
        context_inputs_digest=context_digest,
        forced_hypotheses=None,
        improvement_note="",
        resource_policy_identity=resource_policy_identity,
        governance_enabled=governance_enabled,
        execution_route=execution_route,
        requested_policy_digest=migration_policy_digest,
    )
    commitment: AdmissionCommitment | None = None
    pre_admission = _evaluate_gate5_admission(admission_request)
    if pre_admission.decision is not AdmissionDecisionCode.ADMITTED:
        commitment = _commit_gate5_admission(admission_request)
        if not commitment.admitted:
            return JSONResponse(
                status_code=_refusal_http_status(commitment.evaluation.decision),
                content=refusal_envelope(commitment),
            )
        assert commitment.dispatch_plan is not None
        resolved_architecture = commitment.dispatch_plan.architecture
    else:
        resolved_architecture = pre_admission.admitted_architecture
    if commitment is None:
        if session_containers_active() and resolved_architecture != "v6_pipeline":
            # V4/V5 retain their existing container boundary. The worker performs
            # the sole commitment; this outer evaluation is side-effect-free.
            pass
        else:
            commitment = _commit_gate5_admission(admission_request)
            if not commitment.admitted:
                return JSONResponse(
                    status_code=_refusal_http_status(commitment.evaluation.decision),
                    content=refusal_envelope(commitment),
                )
            assert commitment.dispatch_plan is not None
            resolved_architecture = commitment.dispatch_plan.architecture

    if (
        session_containers_active()
        and resolved_architecture != "v6_pipeline"
        and commitment is None
    ):
        try:
            project = SESSION_CONTAINERS.create_or_get_project(project_id)
            prepared_handoff = SESSION_CONTAINERS.prepare_run_handoff(
                orchestrator_request_id=admission_request.request_id,
                project=project,
            )
            file_bytes = await file.read()
            file_parts: list[tuple[str, tuple[str, bytes, str]]] = [
                ("file", (file.filename or "dataset.csv", file_bytes, file.content_type or "text/csv"))
            ]
            if final_test_file is not None and final_test_file.filename:
                file_parts.append(("final_test_file", (final_test_file.filename, await final_test_file.read(), final_test_file.content_type or "text/csv")))
            if metadata_file is not None and metadata_file.filename:
                file_parts.append(("metadata_file", (metadata_file.filename, await metadata_file.read(), metadata_file.content_type or "application/octet-stream")))
            if notebook_file is not None and notebook_file.filename:
                file_parts.append(("notebook_file", (notebook_file.filename, await notebook_file.read(), notebook_file.content_type or "application/json")))
            for supplementary_file in supplementary_files or []:
                if supplementary_file and supplementary_file.filename:
                    file_parts.append(("supplementary_files", (supplementary_file.filename, await supplementary_file.read(), supplementary_file.content_type or "application/octet-stream")))
            # Use the conventional mapping for unique multipart fields.  Fall
            # back to a list only when repeated supplementary fields must be
            # preserved; both shapes are accepted by requests and the worker.
            if len({name for name, _ in file_parts}) == len(file_parts):
                files = {name: value for name, value in file_parts}
            else:
                files = file_parts
            data = {
                "target_col": target_col,
                "goal_metric": str(goal_metric),
                "max_minutes": str(max_minutes),
                "task_type": task_type or "",
                "project_id": project.project_id,
                "governance_mode": "true" if governance_enabled else "false",
                "gate5_execution_location": ExecutionLocation.SESSION_CONTAINER.value,
                "gate5_route_owner_identity": project.project_id,
            }
            if architecture_mode is not None:
                data["architecture_mode"] = architecture_mode
            if comparison:
                data["compare_systems"] = ",".join(comparison)
            if migration_policy_digest is not None:
                data["migration_policy_digest"] = migration_policy_digest
            payload = _proxy_json_to_worker("POST", project.project_id, "/run", data=data, files=files, timeout=60)
            return _commit_remote_container_route(
                prepared_handoff=prepared_handoff,
                project=project,
                payload=payload,
            )
        except SessionContainerError as exc:
            if not SESSION_CONTAINERS.fallback_local:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

    if session_containers_active() and resolved_architecture == "v6_pipeline":
        # V6 owns its exact adapter boundary in this process. It never enters
        # the legacy container route and therefore cannot be admitted twice.
        pass
    elif commitment is None:
        commitment = _commit_gate5_admission(admission_request)
    assert commitment is not None
    if not commitment.admitted:
        return JSONResponse(status_code=_refusal_http_status(commitment.evaluation.decision), content=refusal_envelope(commitment))
    assert commitment.receipt.run_id is not None
    assert commitment.dispatch_plan is not None
    return await _setup_admitted_gate5_run(
        commitment=commitment,
        file=file,
        target_col=target_col,
        goal_metric=goal_metric,
        max_minutes=max_minutes,
        effective_run_minutes=effective_run_minutes,
        task_type=task_type,
        project_id=project_id,
        governance_enabled=governance_enabled,
        final_test_file=final_test_file,
        metadata_file=metadata_file,
        notebook_file=notebook_file,
        supplementary_files=supplementary_files,
        resource_policy_identity=resource_policy_identity,
        compare_systems=comparison,
    )


@app.post("/projects")
async def create_project(payload: ProjectPayload | None = None):
    if not SESSION_CONTAINERS.enabled:
        raise HTTPException(status_code=400, detail="Session containers are disabled. Set VIXANA_SESSION_CONTAINERS_ENABLED=true.")
    if SESSION_CONTAINERS.role != "orchestrator":
        raise HTTPException(status_code=400, detail="Project containers can only be managed by the orchestrator backend.")
    try:
        project = SESSION_CONTAINERS.create_or_get_project(payload.project_id if payload else None)
        return {**project.to_dict(), **session_container_meta(project_id=project.project_id)}
    except SessionContainerError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/projects")
async def list_projects():
    return {
        "session_container_enabled": SESSION_CONTAINERS.enabled,
        "backend_role": SESSION_CONTAINERS.role,
        "projects": SESSION_CONTAINERS.list_projects(),
    }


@app.get("/projects/{project_id}")
async def get_project(project_id: str):
    project = SESSION_CONTAINERS.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return {**project.to_dict(), **session_container_meta(project_id=project_id)}


@app.post("/projects/{project_id}/stop")
async def stop_project(project_id: str):
    try:
        return SESSION_CONTAINERS.stop_project(project_id)
    except SessionContainerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/projects/{project_id}")
async def delete_project(project_id: str, delete_workspace: bool = False):
    try:
        return SESSION_CONTAINERS.delete_project(project_id, delete_workspace=delete_workspace)
    except SessionContainerError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def _setup_admitted_gate5_improvement_run(
    *,
    parent_run_id: str,
    parent_state: dict[str, Any],
    commitment: AdmissionCommitment,
    source_csv_path: Path,
    target_col: str,
    goal_metric: float,
    child_run_minutes: int,
    forced_hypotheses: list[dict[str, Any]],
    improvement_note: str,
    final_test_path: Path | None,
    context_paths: tuple[Path, ...],
    resource_policy_identity: str,
    governance_enabled: bool,
) -> dict[str, str]:
    """Contain improvement-run setup after its fresh admission commitment."""

    assert commitment.receipt.run_id is not None
    assert commitment.dispatch_plan is not None
    child_run_id = commitment.receipt.run_id
    stage = "RUN_STATE_CREATION"
    scheduled_coroutine = None
    try:
        _gate5_setup_checkpoint(stage)
        RUNS[child_run_id] = init_run_state(child_run_id)
        stage = "RUNTIME_ALLOCATION"
        _gate5_setup_checkpoint(stage)
        ensure_run_runtime(child_run_id)
        stage = "DIRECTORY_SETUP"
        _gate5_setup_checkpoint(stage)
        child_run_dir = OUTPUTS_DIR / child_run_id
        child_run_dir.mkdir(parents=True, exist_ok=True)
        stage = "UPLOAD_INPUT_PREPARATION"
        _gate5_setup_checkpoint(stage)
        if not source_csv_path.is_file():
            raise FileNotFoundError("improvement source dataset is unavailable")
        if final_test_path is not None and not final_test_path.is_file():
            raise FileNotFoundError("improvement final-test dataset is unavailable")
        if any(not path.is_file() for path in context_paths):
            raise FileNotFoundError("improvement context input is unavailable")
        stage = "CUSTODY_PERSISTENCE"
        _gate5_setup_checkpoint(stage)
        _persist_gate5_run_custody(
            run_dir=child_run_dir,
            commitment=commitment,
            csv_path=source_csv_path,
            final_test_path=final_test_path,
            context_paths=context_paths,
            forced_hypotheses=forced_hypotheses,
            improvement_note=improvement_note,
            governance_enabled=governance_enabled,
        )
        stage = "RUN_METADATA_CREATION"
        _gate5_setup_checkpoint(stage)
        child_state = RUNS[child_run_id]
        child_state["parent_run_id"] = parent_run_id
        child_state["improvement_depth"] = int(
            parent_state.get("improvement_depth", 0)
        ) + 1
        child_state["source_csv_path"] = str(source_csv_path)
        child_state["target_col"] = target_col
        child_state["goal_metric"] = goal_metric
        child_state["max_minutes"] = child_run_minutes
        child_state["requested_max_minutes"] = child_run_minutes
        child_state["gate5_resource_policy_identity"] = resource_policy_identity
        child_state["gate5_forced_hypotheses"] = forced_hypotheses
        child_state["gate5_improvement_note"] = improvement_note
        child_state["task_type_override"] = parent_state.get(
            "task_type_override", ""
        )
        child_state["context_input_paths"] = [str(path) for path in context_paths]
        child_architecture = commitment.dispatch_plan.architecture
        child_state.update(
            {
                "architecture_mode": child_architecture,
                "architecture_version": (
                    "v6.0.0"
                    if child_architecture == "v6_pipeline"
                    else child_architecture
                ),
                "hybrid_v3_active": False,
                "legacy_linear_active": False,
                "brain_v2_executor_active": False,
                "v4_pipeline_active": child_architecture == "v4_pipeline",
                "v5_pipeline_active": child_architecture == "v5_pipeline",
                "v6_pipeline_active": child_architecture == "v6_pipeline",
                "resolution_source": "gate5_admission_receipt",
                "execution_route": to_primitive(
                    commitment.dispatch_plan.execution_route
                ),
                "warnings": [],
                "architecture_contract": _admitted_architecture_contract(
                    commitment
                ).to_dict(),
                "migration_receipt": to_primitive(commitment.receipt),
                "dispatch_plan": to_primitive(commitment.dispatch_plan),
                "_migration_receipt": commitment.receipt,
                "_dispatch_plan": commitment.dispatch_plan,
                "hybrid_v3_primary_trainer": "legacy_linear_v1",
                "brain_v2_uses_legacy_pipeline": False,
                "governance_mode": governance_enabled,
                "governance_mode_label": governance_mode_label(
                    governance_enabled
                ),
            }
        )
        push_message(
            child_run_id,
            "Vixana",
            f"Improvement run created from {parent_run_id}.",
        )

        stage = "BACKGROUND_TASK_SCHEDULING"
        _gate5_setup_checkpoint(stage)
        scheduled_coroutine = pipeline_wrapper(
            child_run_id,
            source_csv_path,
            target_col,
            goal_metric,
            child_run_minutes,
            forced_hypotheses=forced_hypotheses,
            improvement_note=improvement_note,
            final_test_path=final_test_path,
            task_type_override=parent_state.get("task_type_override") or None,
            architecture_mode=child_architecture,
            dispatch_plan=commitment.dispatch_plan,
            migration_receipt=commitment.receipt,
            requested_max_minutes=child_run_minutes,
            context_input_paths=context_paths,
            governance_enabled=governance_enabled,
        )
        asyncio.create_task(scheduled_coroutine)
        scheduled_coroutine = None
        return {"run_id": child_run_id, "parent_run_id": parent_run_id}
    except Exception as exc:
        if scheduled_coroutine is not None:
            scheduled_coroutine.close()
        _record_gate5_admitted_failure(commitment, stage=stage, exc=exc)
        raise HTTPException(
            status_code=500,
            detail={
                "run_id": child_run_id,
                "failure_stage": stage,
                "reason_code": "POST_ADMISSION_SETUP_FAILED",
            },
        ) from exc


@app.post("/improve/{run_id}")
async def improve_run(run_id: str, payload: ImprovePayload | None = None):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        project = SESSION_CONTAINERS.require_project(project_id)
        prepared_handoff = SESSION_CONTAINERS.prepare_run_handoff(
            orchestrator_request_id=f"request_improve_{uuid.uuid4().hex[:16]}",
            project=project,
        )
        proxied = _proxy_json_to_worker(
            "POST",
            project_id,
            f"/improve/{run_id}",
            json=_model_payload(payload),
            timeout=60,
        )
        return _commit_remote_container_route(
            prepared_handoff=prepared_handoff,
            project=project,
            payload=proxied,
        )

    state = RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run not found")
    source_csv_path = state.get("source_csv_path")
    target_col = state.get("target_col")
    if not source_csv_path or not target_col:
        raise HTTPException(status_code=400, detail="Run does not have reusable dataset metadata")

    previous_run_dir = OUTPUTS_DIR / run_id
    profile_path = previous_run_dir / "profile.json"
    hypotheses_path = previous_run_dir / "hypotheses.json"
    pipeline_path = previous_run_dir / "pipeline_config.json"
    metrics_path = previous_run_dir / "validation_metrics.json"
    if not profile_path.exists() or not hypotheses_path.exists() or not pipeline_path.exists():
        raise HTTPException(status_code=400, detail="Run does not have enough completed artifacts to improve")

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    prior_hypotheses = json.loads(hypotheses_path.read_text(encoding="utf-8")).get("hypotheses", [])
    pipeline_config = json.loads(pipeline_path.read_text(encoding="utf-8"))
    metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else {}

    improved_hypotheses = build_improvement_hypotheses(profile, prior_hypotheses, pipeline_config, metrics)
    scientific_config = load_swarm_config().get("scientific_loop", {})
    increment_minutes = max(1, int(scientific_config.get("improvement_run_increment_minutes", 5)))
    improvement_min_run_minutes = max(1, int(scientific_config.get("improvement_min_run_minutes", 15)))
    parent_minutes = resolve_run_minutes(state.get("max_minutes", 15), scientific_config)
    child_run_minutes = max(parent_minutes + increment_minutes, improvement_min_run_minutes)
    improvement_note = (payload.note if payload else "") or "User requested a higher-accuracy pass."
    child_context_paths = tuple(
        Path(path) for path in state.get("context_input_paths", [])
    )
    child_final_test_path = (
        Path(state["final_test_csv_path"])
        if state.get("final_test_csv_path")
        else None
    )
    child_resource_policy_identity = (
        f"gate5.resource-policy/1.0:{canonical_digest(scientific_config)}"
    )
    parent_route = _committed_route_for_run(run_id)
    child_route = parent_route or ExecutionRouteIdentity(
        location=ExecutionLocation.LOCAL_BACKEND,
        owner_identity="backend:local",
    )
    child_request = _gate5_admission_request(
        architecture_mode=state.get("architecture_mode"),
        filename=Path(source_csv_path).name,
        target_col=str(target_col),
        task_type=state.get("task_type_override") or None,
        goal_metric=float(state.get("goal_metric", 0.9)),
        max_minutes=child_run_minutes,
        execution_max_minutes=child_run_minutes,
        dataset_digest=digest_path(Path(source_csv_path)),
        final_test_digest=(
            digest_path(child_final_test_path) if child_final_test_path else None
        ),
        context_inputs_digest=context_paths_digest(child_context_paths),
        forced_hypotheses=improved_hypotheses,
        improvement_note=improvement_note,
        resource_policy_identity=child_resource_policy_identity,
        governance_enabled=resolve_governance_mode(state, default=True),
        execution_route=child_route,
        requested_policy_digest=None,
    )
    child_commitment = _commit_gate5_admission(child_request)
    if not child_commitment.admitted:
        return JSONResponse(
            status_code=_refusal_http_status(child_commitment.evaluation.decision),
            content=refusal_envelope(child_commitment),
        )
    child_governance_enabled = resolve_governance_mode(state, default=True)
    return await _setup_admitted_gate5_improvement_run(
        parent_run_id=run_id,
        parent_state=state,
        commitment=child_commitment,
        source_csv_path=Path(source_csv_path),
        target_col=str(target_col),
        goal_metric=float(state.get("goal_metric", 0.9)),
        child_run_minutes=child_run_minutes,
        forced_hypotheses=improved_hypotheses,
        improvement_note=improvement_note,
        final_test_path=child_final_test_path,
        context_paths=child_context_paths,
        resource_policy_identity=child_resource_policy_identity,
        governance_enabled=child_governance_enabled,
    )


@app.post("/resume/{run_id}")
async def resume_run(run_id: str, payload: dict = Body(...)):
    """Resume a paused pipeline run using a validated plan."""
    from fastapi import Body
    import json
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker(
            "POST",
            project_id,
            f"/resume/{run_id}",
            json=payload,
            timeout=60,
        )

    state = RUNS.get(run_id)
    if state is None:
        run_dir = OUTPUTS_DIR / run_id
        state_path = run_dir / "run_state.json"
        paused_file = run_dir / "paused_hypothesis.json"
        if state_path.exists() and paused_file.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                RUNS[run_id] = state
            except Exception:
                pass

    if state is None:
        raise HTTPException(status_code=404, detail="Run not found")
        
    # Check if currently paused_for_review
    if state.get("status") != "paused_for_review":
        raise HTTPException(status_code=400, detail=f"Run is not in paused state (current status: {state.get('status')})")

    # Check if the run exists in the SQLite database (has not been pruned)
    from backend.memory.memory_db import get_connection
    from backend.memory.memory_manager import VixanaMemoryManager
    mem_mgr = VixanaMemoryManager()
    conn = get_connection(mem_mgr.db_path)
    try:
        db_exists = conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if not db_exists:
            raise HTTPException(
                status_code=400,
                detail="Run cannot be resumed because it has been pruned from the database history."
            )
    finally:
        conn.close()

    # Read paused state file from disk
    run_dir = OUTPUTS_DIR / run_id
    paused_file = run_dir / "paused_hypothesis.json"
    if not paused_file.exists():
        raise HTTPException(status_code=400, detail="No paused_hypothesis.json file found for this run")

    # Load paused hypothesis file details
    try:
        paused_state = json.loads(paused_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read paused_hypothesis.json: {exc}")

    # Parse and validate instructions via PlanSchemaV2
    from .brain.v5.plan_schema import PlanSchemaV2
    try:
        plan_data = payload.get("data_instructions", payload)
        
        latest_hypo = paused_state.get("hypothesis") or {}
        data_summary = latest_hypo.get("data_summary") or {}
        n_samples = data_summary.get("n_rows") or state.get("rows") or 1000
        n_features = data_summary.get("n_cols") or state.get("cols") or 10
        
        # Call shared validation class method
        PlanSchemaV2.validate_plan_rules(plan_data, n_samples, n_features)
            
        # Check that we have a valid dictionary representing PlanSchemaV2 and apply defaults/clamping
        validated_plan = PlanSchemaV2(**plan_data)
        validated_plan = validated_plan.clamp_and_verify_relations()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Validation failed according to PlanSchemaV2: {exc}")

    paused_iteration = paused_state.get("iteration", 1)

    try:
        restored_execution = _restore_gate5_execution_request(
            run_id=run_id,
            state=state,
        )
    except Exception as exc:
        detail = f"admitted architecture custody could not be restored: {exc}"
        _record_gate5_integrity_failure(run_id=run_id, state=state, detail=detail)
        raise HTTPException(status_code=409, detail=detail) from exc

    if restored_execution is not None:
        return await _resume_admitted_gate5_run(
            run_id=run_id,
            state=state,
            run_dir=run_dir,
            paused_file=paused_file,
            validated_plan=validated_plan,
            paused_iteration=paused_iteration,
            execution=restored_execution,
        )

    # Historical runs without Gate 5 admission custody retain their legacy
    # resume path. They cannot be reinterpreted as admitted Gate 5 runs.
    _append_resumed_hypothesis(
        run_dir=run_dir,
        validated_plan=validated_plan,
        paused_iteration=paused_iteration,
    )

    # 2. Reset status/state to running
    state["status"] = "running"
    state["stage"] = "stage_1_data_reasoning"
    state["active_agent_count"] = 7
    sync_run_fields(run_id, **{"stage": "stage_1_data_reasoning"}, active_agent_count=7)

    # 3. Clean up the paused_hypothesis.json file since it is now resumed
    try:
        paused_file.unlink(missing_ok=True)
    except Exception:
        pass

    # 4. Trigger the background task pipeline wrapper
    source_csv_path = state.get("source_csv_path")
    target_col = state.get("target_col")
    goal_metric = float(state.get("goal_metric", 0.9))
    max_minutes = int(state.get("max_minutes", 15))
    final_test_path = Path(state["final_test_csv_path"]) if state.get("final_test_csv_path") else None
    task_type_override = state.get("task_type_override") or None
    architecture_mode = state.get("architecture_mode")
    dispatch_plan = state.get("_dispatch_plan")
    migration_receipt = state.get("_migration_receipt")
    if state.get("resolution_source") == "gate5_admission_receipt":
        raise HTTPException(
            status_code=409,
            detail="admitted architecture custody is unavailable; resume refused",
        )

    asyncio.create_task(
        pipeline_wrapper(
            run_id,
            Path(source_csv_path),
            target_col,
            goal_metric,
            max_minutes,
            forced_hypotheses=state.get("gate5_forced_hypotheses"),
            improvement_note=state.get("gate5_improvement_note", ""),
            final_test_path=final_test_path,
            task_type_override=task_type_override,
            architecture_mode=architecture_mode,
            dispatch_plan=dispatch_plan,
            migration_receipt=migration_receipt,
            requested_max_minutes=int(
                state.get("requested_max_minutes", max_minutes)
            ),
            context_input_paths=tuple(
                Path(path) for path in state.get("context_input_paths", [])
            ),
            governance_enabled=resolve_governance_mode(state, default=True),
        )
    )

    push_message(run_id, "Vixana", f"Pipeline resumed successfully by user at iteration {paused_iteration + 1}.")
    return {"status": "resumed", "run_id": run_id}



async def _request_stop(run_id: str):
    stage = "CANCELLATION_ROUTE_RESOLUTION"
    project_id: str | None = None
    state = RUNS.get(run_id)
    admitted_custody: tuple[ArchitectureDispatchPlan, MigrationReceipt] | None = None
    remote_custody: SessionRunHandoff | None = None
    try:
        project_id = _proxy_project_for_run(run_id, failure_stage=stage)
        if project_id is not None:
            stage = "CANCELLATION_REMOTE_CUSTODY_VERIFICATION"
            remote_custody = SESSION_CONTAINERS.authoritative_handoff_for_run(run_id)
            if (
                remote_custody is None
                or remote_custody.project_id != project_id
                or remote_custody.route_owner_identity != project_id
                or remote_custody.remote_run_id != run_id
            ):
                raise ArchitectureIntegrityError(
                    "remote cancellation target differs from durable route custody"
                )
            stage = "CANCELLATION_REMOTE_REQUEST"
            response = _proxy_json_to_worker(
                "POST",
                project_id,
                f"/run/{run_id}/stop",
                timeout=10,
            )
            if response.get("run_id") != run_id:
                stage = "CANCELLATION_TARGET_IDENTITY_VERIFICATION"
                raise ArchitectureIntegrityError(
                    "remote cancellation response identifies a different run"
                )
            return response

        state = RUNS.get(run_id)
        if state is None:
            if _trusted_local_custody_for_run(run_id) is not None:
                raise ArchitectureIntegrityError(
                    "admitted local run is missing lifecycle state"
                )
            raise HTTPException(status_code=404, detail="Run not found")
        stage = "CANCELLATION_CUSTODY_VERIFICATION"
        admitted_custody = _verified_local_admitted_custody(run_id, state)
        if state.get("stage") in {"completed", "failed"}:
            return {"run_id": run_id, "status": state["stage"]}
        stage = "CANCELLATION_LOCAL_MUTATION"
        state["stop_requested"] = True
        state["confirmation_requested"] = True
        state["stop_reason"] = "user_requested"
        _, stop_event = ensure_run_runtime(run_id)
        stop_event.set()
        sync_run_fields(
            run_id, **{"stage": "finalizing"}, stop_reason="user_requested"
        )
        push_message(
            run_id,
            "Vixana",
            "Confirmation received. Vixana will stop after the current candidate and finalize files.",
        )
        return {"run_id": run_id, "status": "finalizing"}
    except HTTPException as exc:
        if stage == "CANCELLATION_ROUTE_RESOLUTION":
            # Route authority already emitted typed custody evidence when the
            # request belongs to an admitted Gate 5 run.
            raise
        if project_id is not None:
            if remote_custody is not None:
                _record_remote_lifecycle_failure(
                    custody=remote_custody,
                    stage=stage,
                    reason_code="CANCELLATION_REMOTE_REQUEST_FAILED",
                    exc=exc,
                )
            else:
                _record_route_custody_failure(
                    run_id=run_id,
                    reason_code="CANCELLATION_REMOTE_CUSTODY_INVALID",
                    detail=str(exc),
                    terminal=True,
                    failure_stage=stage,
                )
            raise HTTPException(
                status_code=502,
                detail={
                    "run_id": run_id,
                    "reason_code": "CANCELLATION_REMOTE_REQUEST_FAILED",
                    "failure_stage": stage,
                },
            ) from exc
        raise
    except Exception as exc:
        integrity_failure = (
            isinstance(exc, ArchitectureIntegrityError)
            or "CUSTODY" in stage
            or "IDENTITY" in stage
            or (
                stage == "CANCELLATION_ROUTE_RESOLUTION"
                and isinstance(exc, (ValueError, KeyError))
            )
        )
        if project_id is not None:
            if remote_custody is None:
                try:
                    remote_custody = (
                        SESSION_CONTAINERS.authoritative_handoff_for_run(run_id)
                    )
                except Exception:
                    remote_custody = None
            if integrity_failure:
                _record_route_custody_failure(
                    run_id=run_id,
                    reason_code="CANCELLATION_CUSTODY_INVALID",
                    detail=str(exc),
                    custody=remote_custody,
                    terminal=True,
                    failure_stage=stage,
                )
            elif remote_custody is not None:
                _record_remote_lifecycle_failure(
                    custody=remote_custody,
                    stage=stage,
                    reason_code="CANCELLATION_REMOTE_REQUEST_FAILED",
                    exc=exc,
                )
            else:
                _record_route_custody_failure(
                    run_id=run_id,
                    reason_code="CANCELLATION_REMOTE_FAILURE_UNATTRIBUTABLE",
                    detail=str(exc),
                    terminal=True,
                    failure_stage=stage,
                )
            raise HTTPException(
                status_code=409 if integrity_failure else 502,
                detail={
                    "run_id": run_id,
                    "reason_code": (
                        "CANCELLATION_CUSTODY_INVALID"
                        if integrity_failure
                        else "CANCELLATION_REMOTE_REQUEST_FAILED"
                    ),
                    "failure_stage": stage,
                },
            ) from exc

        trusted_custody = admitted_custody or _trusted_local_custody_for_run(run_id)
        if integrity_failure and trusted_custody is not None:
            plan, receipt = trusted_custody
            _record_route_custody_failure(
                run_id=run_id,
                reason_code="CANCELLATION_CUSTODY_INVALID",
                detail=str(exc),
                receipt=receipt,
                plan=plan,
                terminal=True,
                failure_stage=stage,
            )
        elif integrity_failure and state is not None and state.get(
            "resolution_source"
        ) == "gate5_admission_receipt":
            _record_route_custody_failure(
                run_id=run_id,
                reason_code="CANCELLATION_CUSTODY_INVALID",
                detail=str(exc),
                terminal=True,
                failure_stage=stage,
            )
        elif trusted_custody is not None:
            plan, receipt = trusted_custody
            _record_gate5_lifecycle_failure(
                plan=plan,
                receipt=receipt,
                stage=stage,
                reason_code="CANCELLATION_REQUEST_FAILED",
                exc=exc,
            )
        else:
            raise
        raise HTTPException(
            status_code=409 if integrity_failure else 500,
            detail={
                "run_id": run_id,
                "reason_code": (
                    "CANCELLATION_CUSTODY_INVALID"
                    if integrity_failure
                    else "CANCELLATION_REQUEST_FAILED"
                ),
                "failure_stage": stage,
            },
        ) from exc


@app.post("/confirm/{run_id}")
async def confirm_run(run_id: str):
    return await _request_stop(run_id)


@app.post("/run/{run_id}/stop")
@app.post("/api/run/{run_id}/stop")
async def stop_run(run_id: str):
    return await _request_stop(run_id)


@app.post("/runs/stop-all")
@app.post("/api/runs/stop-all")
async def stop_all_runs():
    stopped = []
    failed = []
    for run_id, state in list(RUNS.items()):
        if state.get("stage") not in {"completed", "failed", "cancelled"}:
            admitted_custody = None
            try:
                admitted_custody = _admitted_custody_from_state(state)
                state["stop_requested"] = True
                state["stop_reason"] = "stop_all_requested"
                state["status"] = "cancelled"
                transition_run_state(
                    run_id,
                    RunState.S_CANCELLED,
                    reason="Stop all requested",
                    reason_code="RUN_CANCELLED",
                )
                _, stop_event = ensure_run_runtime(run_id)
                stop_event.set()
                sync_run_fields(run_id, stop_reason="stop_all_requested")
                push_message(
                    run_id,
                    "Vixana",
                    "User requested global cancellation of all active runs.",
                )
                stopped.append(run_id)
            except Exception as exc:
                if admitted_custody is not None:
                    plan, receipt = admitted_custody
                    _record_gate5_lifecycle_failure(
                        plan=plan,
                        receipt=receipt,
                        stage="GLOBAL_CANCELLATION_REQUEST",
                        reason_code="CANCELLATION_REQUEST_FAILED",
                        exc=exc,
                    )
                    failed.append(run_id)
                    continue
                if state.get("resolution_source") == "gate5_admission_receipt":
                    _record_gate5_integrity_failure(
                        run_id=run_id,
                        state=state,
                        detail=f"global cancellation custody invalid: {exc}",
                    )
                    failed.append(run_id)
                    continue
                raise
    response = {
        "status": "ok",
        "stopped_count": len(stopped),
        "stopped_run_ids": stopped,
    }
    if failed:
        response.update(
            {
                "status": "partial_failure",
                "failed_count": len(failed),
                "failed_run_ids": failed,
            }
        )
    return response


@app.get("/status/{run_id}/logs")
@app.get("/runs/{run_id}/logs")
async def get_run_logs(run_id: str):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker(
            "GET",
            project_id,
            f"/runs/{run_id}/logs",
            timeout=10,
        )
    if run_id in RUNS:
        save_run_logs_json(run_id)
    logs_file = OUTPUTS_DIR / run_id / "run_logs.json"
    if not logs_file.exists():
        raise HTTPException(status_code=404, detail=f"Log file for run {run_id} not found")
    return JSONResponse(content=json.loads(logs_file.read_text(encoding="utf-8")))


@app.get("/status/{run_id}")
async def get_status(run_id: str):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker("GET", project_id, f"/status/{run_id}", timeout=10)

    state = RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run not found")
    state["elapsed_seconds"] = int(time.time() - state["started_at"])
    live_state, _ = ensure_run_runtime(run_id)
    live_state.update(elapsed_seconds=state["elapsed_seconds"])
    live_payload = live_state.to_dict()
    best_score = resolve_authoritative_best_score(run_id)
    v4_result = state.get("v4_result", {}) if isinstance(state.get("v4_result", {}), dict) else {}
    raw_score_candidates = (
        state.get("raw_best_score"),
        v4_result.get("raw_best_score"),
        live_payload.get("raw_best_score"),
    )
    raw_score_value = next((value for value in raw_score_candidates if value is not None), None)
    # Legacy runs did not distinguish optimization metric from accuracy.  New
    # V5 runs always publish the metric identity, so never alias their primary
    # score to raw accuracy when accuracy is not available yet.
    if raw_score_value is None:
        raw_score_value = 0.0 if state.get("primary_metric_name") else best_score
    raw_best_score = float(raw_score_value or 0.0)
    raw_best_model = str(
        state.get("raw_best_model_name")
        or state.get("raw_best_model")
        or v4_result.get("raw_best_model")
        or live_payload.get("raw_best_model")
        or state.get("best_model_name")
        or ""
    )
    trusted_best_score = float(state.get("trusted_best_score") or state.get("best_score") or best_score or 0.0)
    trusted_best_model = str(state.get("trusted_best_model") or state.get("best_model_name") or "")
    governance_enabled = resolve_governance_mode(state, default=True)
    state["governance_mode"] = governance_enabled
    state["governance_mode_label"] = governance_mode_label(governance_enabled)
    terminal_stage = str(state.get("stage", "") or "")
    terminal_status = str(state.get("status", "") or "")
    if terminal_stage in {"completed", "failed", "blocked"} or terminal_status in {"completed", "error", "blocked"}:
        stage_value = "failed" if terminal_status == "error" and terminal_stage != "blocked" else terminal_stage or ("failed" if terminal_status == "error" else "completed")
    else:
        stage_value = live_payload.get("stage", state["stage"])

    active_agent_count = state["active_agent_count"] if stage_value in {"completed", "failed", "blocked"} else live_payload.get("active_agent_count", state["active_agent_count"])

    response = {
        "stage": stage_value,
        "accuracy_so_far": best_score,
        "elapsed_seconds": live_payload.get("elapsed_seconds", state["elapsed_seconds"]),
        "agent_messages": state["agent_messages"],
        "cloud_research": state.get("cloud_research", {}),
        "best_model_name": state["best_model_name"],
        "governance_mode": governance_enabled,
        "governance_mode_label": governance_mode_label(governance_enabled),
        **_architecture_response_fields(state),
        "active_agent_count": active_agent_count,
        "node_output": state.get("node_output", {}),
        "stop_requested": state.get("stop_requested", False),
        "confirmation_requested": state.get("confirmation_requested", False),
        "sherlock_summary": state.get("sherlock_summary"),
        "time_series_profile": state.get("time_series_profile"),
        "search_recommendations": state.get("search_recommendations", []),
        "plateau_escapes": state.get("plateau_events", []),
        "brain_skill_stack": state.get("brain_skill_stack", []),
        "active_swarm_stage": state.get("active_swarm_stage", "normal"),
        "active_agents": state.get("active_agents", []),
        "current_clue": state.get("current_clue"),
        "clue_ledger_preview": state.get("clue_ledger_summary", {}).get("preview", []),
        "escalation_reason": state.get("escalation_reason"),
        "target_score": state.get("target_score", 0.9),
        "best_score": best_score,
        "primary_best_score": float(state.get("primary_best_score") or best_score or 0.0),
        "primary_metric_name": state.get("primary_metric_name", ""),
        "primary_score_provenance": state.get("primary_score_provenance", ""),
        "best_selection_score": float(state.get("best_selection_score") or v4_result.get("best_selection_score") or 0.0),
        "trusted_best_score": trusted_best_score,
        "trusted_best_model": trusted_best_model,
        "trusted_best_model_name": trusted_best_model,
        "raw_best_score": raw_best_score,
        "raw_score_provenance": state.get("raw_score_provenance", ""),
        "development_metrics": state.get("development_metrics", state.get("metrics", {})),
        "holdout_metrics": state.get("holdout_metrics", {}),
        "holdout_score": state.get("holdout_score"),
        "holdout_metric_name": state.get("holdout_metric_name", ""),
        "raw_best_model": raw_best_model,
        "raw_best_model_name": raw_best_model,
        "raw_best_experiment_id": state.get("raw_best_experiment_id", v4_result.get("raw_best_experiment_id", "")),
        "target_gap": float(state.get("target_score", 0.9) - best_score),
        "raw_target_gap": float(state.get("target_score", 0.9) - raw_best_score),
        "continue_search": state.get("continue_search", False),
        "stop_reason": live_payload.get("stop_reason", state.get("stop_reason", "")),
        "run_budget_seconds": state.get("run_budget_seconds", 300),
        "evaluated_finalists": live_payload.get("evaluated_finalists", state.get("evaluated_finalists", 0)),
        "finalist_training_budget": state.get("finalist_training_budget", 0),
        "scientific_cycle": live_payload.get("scientific_cycle", state.get("current_scientific_cycle", 0)),
        "current_family": live_payload.get("current_family", state.get("current_family", "")),
        "current_trial": live_payload.get("current_trial", state.get("current_trial", 0)),
        "current_trial_score": live_payload.get("current_trial_score", state.get("current_trial_score", 0.0)),
        "best_cv_score": live_payload.get("best_cv_score", state.get("best_cv_score", 0.0)),
        "hpo_status": state.get("hpo_status", {}),
        "hpo_history": state.get("hpo_history", []),
        "hpo_active_trial": state.get("hpo_active_trial", {}),
        "hpo_best_cv_score": state.get("hpo_best_cv_score", 0.0),
        "hpo_stop_reason": state.get("hpo_stop_reason", ""),
        "trusted_validation_summary": state.get("trusted_validation_summary", {}),
        "ceiling_confidence": state.get("ceiling_confidence", ""),
        "validation_backend": state.get("validation_backend", ""),
        "validation_fold_scores": state.get("validation_fold_scores", []),
        "validation_refit_per_fold": state.get("validation_refit_per_fold", False),
        "validation_leakage_safe": state.get("validation_leakage_safe", False),
        "target_repair_bias_report": state.get("target_repair_bias_report", {}),
        "duplicate_grouping_audit": state.get("duplicate_grouping_audit", {}),
        "ceiling_assessment": state.get("ceiling_assessment", {}),
        "ceiling_assessment_path": state.get("ceiling_assessment_path", ""),
        "domain_branch_comparison_path": state.get("domain_branch_comparison_path", ""),
        "protected_retry_status": state.get("protected_retry_status", {}),
        "protected_retry_digest_path": state.get("protected_retry_digest_path", ""),
        "family_trials_used": live_payload.get("family_trials_used", state.get("family_trials_used", 0)),
        "families_tried": live_payload.get("families_tried", state.get("families_tried", [])),
        "lean_tabular_mode": live_payload.get("lean_tabular_mode", state.get("lean_tabular_mode", False)),
        "brain_v2_enabled": state.get("brain_v2_enabled", False),
        "brain_v2_mode": state.get("brain_v2_mode", "dry_run" if state.get("brain_v2_enabled", False) else "disabled"),
        "brain_v2_artifacts": state.get(
            "brain_v2_artifacts",
            {
                "profile_path": state["artifacts"].get("brain_v2_profile_path", ""),
                "branch_plan_path": state["artifacts"].get("brain_v2_branch_plan_path", ""),
                "trace_path": state["artifacts"].get("trace_path", ""),
            },
        ),
        "brain_v2_status": state.get("brain_v2_status", {}),
        "brain_v2_executor_status": state.get("brain_v2_executor_status", {}),
        "brain_v2_executor_profile": state.get("brain_v2_executor_profile", state.get("brain_v2_executor_status", {}).get("executor_profile", "safe")),
        "agent_brain_model": state.get("agent_brain_model", state.get("brain_v2_executor_status", {}).get("agent_brain_model", "")),
        "brain_model": state.get("brain_model", state.get("brain_v2_executor_status", {}).get("brain_model", "")),
        "brain_v2_executor_active": _brain_v2_executor_active(state),
        "brain_v2_uses_legacy_pipeline": _brain_v2_uses_legacy_pipeline(state),
        "brain_v2_trained_branch_count": state.get("brain_v2_executor_status", {}).get("trained_branch_count", 0),
        "brain_v2_stage": state.get("brain_v2_stage", state.get("brain_v2_executor_status", {}).get("brain_v2_stage", "")),
        "stage_1_pass_count": state.get("stage_1_pass_count", state.get("brain_v2_executor_status", {}).get("stage_1_pass_count", 0)),
        "stage_1_loop_count": state.get("stage_1_loop_count", state.get("brain_v2_executor_status", {}).get("stage_1_loop_count", 0)),
        "stage_1_preparation_status": state.get("stage_1_preparation_status", state.get("brain_v2_executor_status", {}).get("stage_1_preparation_status", "")),
        "stage_1_baseline_count": state.get("stage_1_baseline_count", state.get("brain_v2_executor_status", {}).get("stage_1_baseline_count", 0)),
        "stage_1_feature_family_count": state.get("stage_1_feature_family_count", state.get("brain_v2_executor_status", {}).get("stage_1_feature_family_count", 0)),
        "stage_1_feature_ablation_count": state.get("stage_1_feature_ablation_count", state.get("brain_v2_executor_status", {}).get("stage_1_feature_ablation_count", 0)),
        "stage_1_feature_engineering_status": state.get("stage_1_feature_engineering_status", state.get("brain_v2_executor_status", {}).get("stage_1_feature_engineering_status", "")),
        "stage_1_engineered_feature_count": state.get("stage_1_engineered_feature_count", state.get("brain_v2_executor_status", {}).get("stage_1_engineered_feature_count", 0)),
        "stage_1_selected_feature_families": state.get("stage_1_selected_feature_families", state.get("brain_v2_executor_status", {}).get("stage_1_selected_feature_families", [])),
        "stage_1_validation_strategy": state.get("stage_1_validation_strategy", state.get("brain_v2_executor_status", {}).get("stage_1_validation_strategy", "")),
        "stage_1_agent_model": state.get("stage_1_agent_model", state.get("brain_v2_executor_status", {}).get("stage_1_agent_model", "")),
        "stage_1_agent_model_active": state.get("stage_1_agent_model_active", state.get("brain_v2_executor_status", {}).get("stage_1_agent_model_active", False)),
        "stage_1_agent_reasoning_backend": state.get("stage_1_agent_reasoning_backend", state.get("brain_v2_executor_status", {}).get("stage_1_agent_reasoning_backend", "")),
        "stage_1_agent_model_used": state.get("stage_1_agent_model_used", state.get("brain_v2_executor_status", {}).get("stage_1_agent_model_used", "")),
        "stage_1_debug": state.get("stage_1_debug", state.get("brain_v2_executor_status", {}).get("stage_1_debug", False)),
        "stage_1_preparation_report_path": state["artifacts"].get("stage_1_preparation_report_path", state.get("brain_v2_executor_status", {}).get("stage_1_preparation_report_path", "")),
        "stage_1_feature_engineering_report_path": state["artifacts"].get("stage_1_feature_engineering_report_path", state.get("brain_v2_executor_status", {}).get("stage_1_feature_engineering_report_path", "")),
        "stage_1_engineered_train_features_path": state["artifacts"].get("stage_1_engineered_train_features_path", state.get("brain_v2_executor_status", {}).get("stage_1_engineered_train_features_path", "")),
        "stage_1_engineered_val_features_path": state["artifacts"].get("stage_1_engineered_val_features_path", state.get("brain_v2_executor_status", {}).get("stage_1_engineered_val_features_path", "")),
        "prepared_data_contract_path": state["artifacts"].get("prepared_data_contract_path", state.get("brain_v2_executor_status", {}).get("prepared_data_contract_path", "")),
        "stage_2_loop_count": state.get("stage_2_loop_count", state.get("brain_v2_executor_status", {}).get("stage_2_loop_count", 0)),
        "stage_3_triggered": state.get("stage_3_triggered", state.get("brain_v2_executor_status", {}).get("stage_3_triggered", False)),
        "stage_transition_reason": state.get("stage_transition_reason", state.get("brain_v2_executor_status", {}).get("stage_transition_reason", "")),
        "god_supervisor_decision": state.get("god_supervisor_decision", state.get("brain_v2_executor_status", {}).get("god_supervisor_decision", {})),
        "god_supervisor_decisions_path": state["artifacts"].get("god_supervisor_decisions_path", ""),
        "awareness_status": state.get("awareness_status", state.get("brain_v2_executor_status", {}).get("awareness_status", {})),
        "big_awareness_board": state.get("big_awareness_board", state.get("brain_v2_executor_status", {}).get("big_awareness_board", {})),
        "agent_proposals": state.get("agent_proposals", state.get("brain_v2_executor_status", {}).get("agent_proposals", [])),
        "team_consensus": state.get("team_consensus", state.get("brain_v2_executor_status", {}).get("team_consensus", {})),
        "stage3_action_plan": state.get("stage3_action_plan", state.get("brain_v2_executor_status", {}).get("stage3_action_plan", [])),
        "coding_agent_status": state.get("coding_agent_status", state.get("brain_v2_executor_status", {}).get("coding_agent_status", {})),
        "coding_agent_patch_report_path": state.get("coding_agent_patch_report_path", state["artifacts"].get("coding_agent_patch_report_path", "")),
        "awareness_artifacts": state.get("awareness_artifacts", state.get("brain_v2_executor_status", {}).get("awareness_artifacts", {})),
        "brain_v2_skipped_branches": state.get("brain_v2_executor_status", {}).get("skipped_branches", []),
        "brain_v2_disabled_branches": state.get("disabled_branches", state.get("brain_v2_executor_status", {}).get("disabled_branches", [])),
        "unsupported_modalities_detected": state.get("unsupported_modalities_detected", state.get("brain_v2_executor_status", {}).get("unsupported_modalities_detected", [])),
        "brain_v2_recovery_actions": state.get("brain_v2_executor_status", {}).get("recovery_actions", []),
        "brain_v2_recovery_report_path": state["artifacts"].get("brain_v2_recovery_report_path", ""),
        "brain_v2_model_comparison_path": state["artifacts"].get("brain_v2_model_comparison_path", ""),
        "brain_v2_tool_decisions_path": state["artifacts"].get("brain_v2_tool_decisions_path", ""),
        "executable_hypotheses_path": state["artifacts"].get("executable_hypotheses_path", ""),
        "executable_hypothesis_count": state.get("brain_v2_executor_status", {}).get("executable_hypothesis_count", 0),
        "executable_hypotheses_trained": state.get("brain_v2_executor_status", {}).get("executable_hypotheses_trained", 0),
        "executable_hypotheses_skipped": state.get("brain_v2_executor_status", {}).get("executable_hypotheses_skipped", 0),
        "kb_post_miss_guidance_path": state["artifacts"].get("kb_post_miss_guidance_path", ""),
        "kb_post_miss_usage_report_path": state["artifacts"].get("kb_post_miss_usage_report_path", ""),
        "search_executable_hypotheses_path": state["artifacts"].get("search_executable_hypotheses_path", ""),
        "search_retry_trained_count": state.get("brain_v2_executor_status", {}).get("search_retry_trained_count", 0),
        "ensemble_attempt_status": state.get("brain_v2_executor_status", {}).get("ensemble_attempt_status", {}),
        "optional_adapter_status": state.get("brain_v2_executor_status", {}).get("optional_adapter_status", {}),
        "tool_decisions_path": state["artifacts"].get("tool_decisions_path", ""),
        "tool_results_path": state["artifacts"].get("tool_results_path", ""),
        "hypothesis_board_path": state["artifacts"].get("hypothesis_board_path", ""),
        "candidate_queue_path": state["artifacts"].get("candidate_queue_path", ""),
        "stage_a_data_reasoning_path": state["artifacts"].get("stage_a_data_reasoning_path", ""),
        "stage_b_modeling_reasoning_path": state["artifacts"].get("stage_b_modeling_reasoning_path", ""),
        "stage_3_advanced_lab_path": state["artifacts"].get("stage_3_advanced_lab_path", ""),
        "stage_3_advanced_lab_plan_path": state["artifacts"].get("stage_3_advanced_lab_plan_path", ""),
        "stage_3_advanced_lab_result_path": state["artifacts"].get("stage_3_advanced_lab_result_path", ""),
        "stage_3_neural_portfolio_path": state["artifacts"].get("stage_3_neural_portfolio_path", ""),
        "stage_3_adapter_status_path": state["artifacts"].get("stage_3_adapter_status_path", ""),
        "stage_3_search_audit_path": state["artifacts"].get("stage_3_search_audit_path", ""),
        "stage_3_prompt_package_path": state["artifacts"].get("stage_3_prompt_package_path", ""),
        "stage_3_kb_guidance_path": state["artifacts"].get("stage_3_kb_guidance_path", ""),
        "stage_3_tool_decisions_path": state["artifacts"].get("stage_3_tool_decisions_path", ""),
        "stage_3_model_family_board_path": state["artifacts"].get("stage_3_model_family_board_path", ""),
        "stage_3_executable_hypotheses_path": state["artifacts"].get("stage_3_executable_hypotheses_path", ""),
        "stage_3_kb_usage": state.get("brain_v2_executor_status", {}).get("stage_3_kb_usage", {}),
        "stage_3_tool_result_count": state.get("brain_v2_executor_status", {}).get("stage_3_tool_result_count", 0),
        "stage_3_skill_count": state.get("brain_v2_executor_status", {}).get("stage_3_skill_count", 0),
        "brain_state_checkpoint_path": state["artifacts"].get("brain_state_checkpoint_path", ""),
        "langgraph_enabled": state.get("langgraph_enabled", state.get("brain_v2_executor_status", {}).get("langgraph_enabled", False)),
        "langgraph_available": state.get("langgraph_available", state.get("brain_v2_executor_status", {}).get("langgraph_available", False)),
        "langgraph_fallback_used": state.get("langgraph_fallback_used", state.get("brain_v2_executor_status", {}).get("langgraph_fallback_used", False)),
        "brain_runner": state.get("brain_runner", state.get("brain_v2_executor_status", {}).get("brain_runner", "deterministic")),
        "stage_a_status": state.get("stage_a_status", state.get("brain_v2_executor_status", {}).get("stage_a_status", "")),
        "stage_b_status": state.get("stage_b_status", state.get("brain_v2_executor_status", {}).get("stage_b_status", "")),
        "stage_1_data_reasoning_status": state.get("stage_1_data_reasoning_status", state.get("brain_v2_executor_status", {}).get("stage_1_data_reasoning_status", "")),
        "stage_2_modeling_status": state.get("stage_2_modeling_status", state.get("brain_v2_executor_status", {}).get("stage_2_modeling_status", "")),
        "stage_3_advanced_lab_status": state.get("stage_3_advanced_lab_status", state.get("brain_v2_executor_status", {}).get("stage_3_advanced_lab_status", "")),
        "stage_3_status": state.get("stage_3_status", state.get("brain_v2_executor_status", {}).get("stage_3_status", "")),
        "tool_count": state.get("tool_count", state.get("brain_v2_executor_status", {}).get("tool_count", 0)),
        "tool_result_count": state.get("tool_result_count", state.get("brain_v2_executor_status", {}).get("tool_result_count", 0)),
        "hypothesis_count": state.get("hypothesis_count", state.get("brain_v2_executor_status", {}).get("hypothesis_count", 0)),
        "candidate_queue_count": state.get("candidate_queue_count", state.get("brain_v2_executor_status", {}).get("candidate_queue_count", 0)),
        "candidate_queue_remaining_estimate": state.get("candidate_queue_remaining_estimate", state.get("brain_v2_executor_status", {}).get("candidate_queue_remaining_estimate", 0)),
        "stage_2_cycle_number": state.get("stage_2_cycle_number", state.get("brain_v2_executor_status", {}).get("stage_2_cycle_number", 0)),
        "stage_2_cycle_status": state.get("stage_2_cycle_status", state.get("brain_v2_executor_status", {}).get("stage_2_cycle_status", "")),
        "traffic_state": state.get("traffic_state", state.get("brain_v2_executor_status", {}).get("traffic_state", {})),
        "current_transition": state.get("current_transition", state.get("brain_v2_executor_status", {}).get("current_transition", "")),
        "last_transition_decision": state.get("last_transition_decision", state.get("brain_v2_executor_status", {}).get("last_transition_decision", {})),
        "transition_decision_count": state.get("transition_decision_count", state.get("brain_v2_executor_status", {}).get("transition_decision_count", 0)),
        "prepared_data_contract_status": state.get("prepared_data_contract_status", state.get("brain_v2_executor_status", {}).get("prepared_data_contract_status", {})),
        "prepared_data_contract_status_path": state["artifacts"].get("prepared_data_contract_validation_path", ""),
        "keeper_authority_status": state.get("keeper_authority_status", state.get("brain_v2_executor_status", {}).get("keeper_authority_status", "")),
        "traffic_state_path": state["artifacts"].get("traffic_state_path", ""),
        "transition_ledger_path": state["artifacts"].get("transition_ledger_path", ""),
        "transition_decisions_path": state["artifacts"].get("transition_decisions_path", ""),
        "stage_gate_report_path": state["artifacts"].get("stage_gate_report_path", ""),
        "runtime_discipline_report_path": state["artifacts"].get("runtime_discipline_report_path", ""),
        "stage_2_candidate_queue_report_path": state["artifacts"].get("stage_2_candidate_queue_report_path", ""),
        "candidate_signature_registry_path": state["artifacts"].get("candidate_signature_registry_path", ""),
        "traffic_evidence_path": state["artifacts"].get("traffic_evidence_path", ""),
        "traffic_evidence_summary_path": state["artifacts"].get("traffic_evidence_summary_path", ""),
        "flaml_stage2_report_path": state["artifacts"].get("flaml_stage2_report_path", ""),
        "stage_3_advanced_candidate_count": state.get("brain_v2_executor_status", {}).get("stage_3_advanced_candidate_count", 0),
        "stage_3_promoted_count": state.get("brain_v2_executor_status", {}).get("stage_3_promoted_count", 0),
        "stage_3_rejected_count": state.get("brain_v2_executor_status", {}).get("stage_3_rejected_count", 0),
        "stage_3_adapter_status": state.get("brain_v2_executor_status", {}).get("stage_3_adapter_status", {}),
        "skills_used": state.get("skills_used", state.get("brain_v2_executor_status", {}).get("skills_used", [])),
        "kb_cards_count": state.get("kb_cards_count", state.get("brain_v2_executor_status", {}).get("kb_cards_count", 0)),
        "export_from_keeper": state.get("export_from_keeper", state.get("brain_v2_executor_status", {}).get("export_from_keeper", False)),
        "skill_usage_report_path": state["artifacts"].get("skill_usage_report_path", ""),
        "kb_usage_report_path": state["artifacts"].get("kb_usage_report_path", ""),
        "target_repair_report_path": state["artifacts"].get("target_repair_report_path", ""),
        "brain_v2_exported_model_path": state.get("brain_v2_executor_status", {}).get("exported_model_path", state["artifacts"].get("model_path", "")),
        "brain_v2": state.get("brain_v2", {}),
        "current_debate_phase": live_payload.get("current_debate_phase", state.get("current_debate_phase", "")),
        "current_debate_winner": live_payload.get("current_debate_winner", state.get("current_debate_winner", "")),
        "knowledge_used": state.get("knowledge_used", []),
        "obsidian_diagnostics": state.get("obsidian_diagnostics", OBSIDIAN_MEMORY.last_diagnostics),
        "obsidian_available": state.get("obsidian_diagnostics", OBSIDIAN_MEMORY.last_diagnostics).get("obsidian_available", False),
        "obsidian_matches_count": state.get("obsidian_diagnostics", OBSIDIAN_MEMORY.last_diagnostics).get("obsidian_matches_count", 0),
        "hermes_diagnostics": state.get("hermes_diagnostics", {}),
        "hermes_available": state.get("hermes_diagnostics", {}).get("available", False),
        "hermes_review_count": len(state.get("hermes_reviews", [])),
        "target_not_met_summary": state.get("target_not_met_summary"),
        "kb_next_experiments": state.get("kb_next_experiments", []),
        "missing_capabilities": state.get("missing_capabilities", []),
        "run_outcome_status_path": state["artifacts"].get("run_outcome_status_path", ""),
        "v4_round": state.get("current_round", 0),
        "v4_queue": state.get("v4_queue"),
        "v4_active_experiment": state.get("v4_active_experiment"),
        "v4_result": state.get("v4_result"),
        **session_container_meta(project_id=state.get("project_id"), run_id=run_id),
        "error": state["error"],
    }
    response["governance_summary"] = build_governance_summary(
        source={
            **response,
            "context_loop_governance": state.get("context_loop_governance", {}),
            "artifacts": state.get("artifacts", {}),
        },
        artifact_dir=OUTPUTS_DIR / run_id,
    )
    paused_file = (OUTPUTS_DIR / run_id) / "paused_hypothesis.json"
    if paused_file.exists():
        try:
            response["paused_data"] = json.loads(paused_file.read_text(encoding="utf-8"))
        except Exception:
            response["paused_data"] = None
    return response


@app.get("/results/{run_id}")
async def get_results(run_id: str):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker("GET", project_id, f"/results/{run_id}", timeout=10)

    state = RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run not found")
    governance_enabled = resolve_governance_mode(state, default=True)
    state["governance_mode"] = governance_enabled
    state["governance_mode_label"] = governance_mode_label(governance_enabled)
    v4_result = state.get("v4_result", {}) if isinstance(state.get("v4_result", {}), dict) else {}
    raw_score_value = state.get("raw_best_score")
    if raw_score_value is None:
        raw_score_value = v4_result.get("raw_best_score")
    if raw_score_value is None:
        raw_score_value = 0.0 if state.get("primary_metric_name") else state.get("best_score", 0.0)
    raw_best_score = float(raw_score_value or 0.0)
    raw_best_model = str(state.get("raw_best_model_name") or state.get("raw_best_model") or v4_result.get("raw_best_model") or state.get("best_model_name") or "")
    response = {
        "metrics": state["metrics"],
        "governance_mode": governance_enabled,
        "governance_mode_label": governance_mode_label(governance_enabled),
        **_architecture_response_fields(state),
        "best_score": state.get("best_score", 0.0),
        "primary_best_score": state.get("primary_best_score", state.get("best_score", 0.0)),
        "primary_metric_name": state.get("primary_metric_name", ""),
        "primary_score_provenance": state.get("primary_score_provenance", ""),
        "best_selection_score": state.get("best_selection_score", v4_result.get("best_selection_score", 0.0)),
        "trusted_best_score": state.get("trusted_best_score", state.get("best_score", 0.0)),
        "trusted_best_model": state.get("trusted_best_model", state.get("best_model_name", "")),
        "trusted_best_model_name": state.get("trusted_best_model", state.get("best_model_name", "")),
        "raw_best_score": raw_best_score,
        "raw_score_provenance": state.get("raw_score_provenance", ""),
        "development_metrics": state.get("development_metrics", state.get("metrics", {})),
        "holdout_metrics": state.get("holdout_metrics", {}),
        "holdout_score": state.get("holdout_score"),
        "holdout_metric_name": state.get("holdout_metric_name", ""),
        "raw_best_model": raw_best_model,
        "raw_best_model_name": raw_best_model,
        "raw_best_experiment_id": state.get("raw_best_experiment_id", v4_result.get("raw_best_experiment_id", "")),
        "hpo_status": state.get("hpo_status", {}),
        "hpo_history": state.get("hpo_history", []),
        "hpo_active_trial": state.get("hpo_active_trial", {}),
        "hpo_best_cv_score": state.get("hpo_best_cv_score", 0.0),
        "hpo_stop_reason": state.get("hpo_stop_reason", ""),
        "trusted_validation_summary": state.get("trusted_validation_summary", {}),
        "ceiling_confidence": state.get("ceiling_confidence", ""),
        "validation_backend": state.get("validation_backend", ""),
        "validation_fold_scores": state.get("validation_fold_scores", []),
        "validation_refit_per_fold": state.get("validation_refit_per_fold", False),
        "validation_leakage_safe": state.get("validation_leakage_safe", False),
        "target_repair_bias_report": state.get("target_repair_bias_report", {}),
        "duplicate_grouping_audit": state.get("duplicate_grouping_audit", {}),
        "ceiling_assessment": state.get("ceiling_assessment", {}),
        "ceiling_assessment_path": state.get("ceiling_assessment_path", ""),
        "domain_branch_comparison_path": state.get("domain_branch_comparison_path", ""),
        "protected_retry_status": state.get("protected_retry_status", {}),
        "protected_retry_digest_path": state.get("protected_retry_digest_path", ""),
        "model_path": state["artifacts"].get("model_path", ""),
        "report_html_path": state["artifacts"].get("report_html_path", ""),
        "notebook_path": state["artifacts"].get("notebook_path", ""),
        "markdown_path": state["artifacts"].get("markdown_path", ""),
        "training_log_path": state["artifacts"].get("training_log_path", ""),
        "bundle_path": state["artifacts"].get("bundle_path", ""),
        "reproducibility_config_path": state["artifacts"].get("reproducibility_config_path", ""),
        "run_trust_status_path": state["artifacts"].get("run_trust_status_path", ""),
        "run_outcome_status_path": state["artifacts"].get("run_outcome_status_path", ""),
        "portable_model_path": state["artifacts"].get("portable_model_path", ""),
        "model_bundle_dir": state["artifacts"].get("model_bundle_dir", ""),
        "primary_export_format": state["artifacts"].get("primary_export_format", ""),
        "export_manifest_path": state["artifacts"].get("export_manifest_path", ""),
        "inference_notebook_path": state["artifacts"].get("inference_notebook_path", ""),
        "how_to_use_path": state["artifacts"].get("how_to_use_path", ""),
        "model_registry_id": state["artifacts"].get("model_registry_id", ""),
        "model_registry_record_path": state["artifacts"].get("model_registry_record_path", ""),
        "final_test_evaluation_path": state["artifacts"].get("final_test_evaluation_path", ""),
        "obsidian_memory_path": state["artifacts"].get("obsidian_memory_path", ""),
        "hermes_reviews_path": state["artifacts"].get("hermes_reviews_path", ""),
        "brain_v2_profile_path": state["artifacts"].get("brain_v2_profile_path", ""),
        "brain_v2_branch_plan_path": state["artifacts"].get("brain_v2_branch_plan_path", ""),
        "brain_v2_status_path": state["artifacts"].get("brain_v2_status_path", ""),
        "brain_v2_context_path": state["artifacts"].get("brain_v2_context_path", ""),
        "brain_v2_executor_result_path": state["artifacts"].get("brain_v2_executor_result_path", ""),
        "brain_v2_branch_results_path": state["artifacts"].get("brain_v2_branch_results_path", ""),
        "brain_v2_recovery_report_path": state["artifacts"].get("brain_v2_recovery_report_path", ""),
        "brain_v2_model_comparison_path": state["artifacts"].get("brain_v2_model_comparison_path", ""),
        "brain_v2_tool_decisions_path": state["artifacts"].get("brain_v2_tool_decisions_path", ""),
        "executable_hypotheses_path": state["artifacts"].get("executable_hypotheses_path", ""),
        "kb_post_miss_guidance_path": state["artifacts"].get("kb_post_miss_guidance_path", ""),
        "kb_post_miss_usage_report_path": state["artifacts"].get("kb_post_miss_usage_report_path", ""),
        "search_executable_hypotheses_path": state["artifacts"].get("search_executable_hypotheses_path", ""),
        "optional_adapter_status_path": state["artifacts"].get("optional_adapter_status_path", ""),
        "tool_decisions_path": state["artifacts"].get("tool_decisions_path", ""),
        "tool_results_path": state["artifacts"].get("tool_results_path", ""),
        "hypothesis_board_path": state["artifacts"].get("hypothesis_board_path", ""),
        "candidate_queue_path": state["artifacts"].get("candidate_queue_path", ""),
        "model_comparison_path": state["artifacts"].get("model_comparison_path", ""),
        "stage_a_data_reasoning_path": state["artifacts"].get("stage_a_data_reasoning_path", ""),
        "stage_b_modeling_reasoning_path": state["artifacts"].get("stage_b_modeling_reasoning_path", ""),
        "stage_3_advanced_lab_path": state["artifacts"].get("stage_3_advanced_lab_path", ""),
        "stage_3_advanced_lab_plan_path": state["artifacts"].get("stage_3_advanced_lab_plan_path", ""),
        "stage_3_advanced_lab_result_path": state["artifacts"].get("stage_3_advanced_lab_result_path", ""),
        "stage_3_neural_portfolio_path": state["artifacts"].get("stage_3_neural_portfolio_path", ""),
        "stage_3_adapter_status_path": state["artifacts"].get("stage_3_adapter_status_path", ""),
        "stage_3_search_audit_path": state["artifacts"].get("stage_3_search_audit_path", ""),
        "stage_3_prompt_package_path": state["artifacts"].get("stage_3_prompt_package_path", ""),
        "stage_3_kb_guidance_path": state["artifacts"].get("stage_3_kb_guidance_path", ""),
        "stage_3_tool_decisions_path": state["artifacts"].get("stage_3_tool_decisions_path", ""),
        "stage_3_model_family_board_path": state["artifacts"].get("stage_3_model_family_board_path", ""),
        "stage_3_executable_hypotheses_path": state["artifacts"].get("stage_3_executable_hypotheses_path", ""),
        "stage_3_kb_usage": state.get("brain_v2_executor_status", {}).get("stage_3_kb_usage", {}),
        "stage_3_tool_result_count": state.get("brain_v2_executor_status", {}).get("stage_3_tool_result_count", 0),
        "stage_3_skill_count": state.get("brain_v2_executor_status", {}).get("stage_3_skill_count", 0),
        "brain_state_checkpoint_path": state["artifacts"].get("brain_state_checkpoint_path", ""),
        "langgraph_enabled": state.get("langgraph_enabled", state.get("brain_v2_executor_status", {}).get("langgraph_enabled", False)),
        "langgraph_available": state.get("langgraph_available", state.get("brain_v2_executor_status", {}).get("langgraph_available", False)),
        "langgraph_fallback_used": state.get("langgraph_fallback_used", state.get("brain_v2_executor_status", {}).get("langgraph_fallback_used", False)),
        "brain_runner": state.get("brain_runner", state.get("brain_v2_executor_status", {}).get("brain_runner", "deterministic")),
        "stage_a_status": state.get("stage_a_status", state.get("brain_v2_executor_status", {}).get("stage_a_status", "")),
        "stage_b_status": state.get("stage_b_status", state.get("brain_v2_executor_status", {}).get("stage_b_status", "")),
        "stage_1_data_reasoning_status": state.get("stage_1_data_reasoning_status", state.get("brain_v2_executor_status", {}).get("stage_1_data_reasoning_status", "")),
        "stage_2_modeling_status": state.get("stage_2_modeling_status", state.get("brain_v2_executor_status", {}).get("stage_2_modeling_status", "")),
        "stage_3_advanced_lab_status": state.get("stage_3_advanced_lab_status", state.get("brain_v2_executor_status", {}).get("stage_3_advanced_lab_status", "")),
        "stage_3_status": state.get("stage_3_status", state.get("brain_v2_executor_status", {}).get("stage_3_status", "")),
        "tool_count": state.get("tool_count", state.get("brain_v2_executor_status", {}).get("tool_count", 0)),
        "tool_result_count": state.get("tool_result_count", state.get("brain_v2_executor_status", {}).get("tool_result_count", 0)),
        "hypothesis_count": state.get("hypothesis_count", state.get("brain_v2_executor_status", {}).get("hypothesis_count", 0)),
        "candidate_queue_count": state.get("candidate_queue_count", state.get("brain_v2_executor_status", {}).get("candidate_queue_count", 0)),
        "candidate_queue_remaining_estimate": state.get("candidate_queue_remaining_estimate", state.get("brain_v2_executor_status", {}).get("candidate_queue_remaining_estimate", 0)),
        "stage_2_cycle_number": state.get("stage_2_cycle_number", state.get("brain_v2_executor_status", {}).get("stage_2_cycle_number", 0)),
        "stage_2_cycle_status": state.get("stage_2_cycle_status", state.get("brain_v2_executor_status", {}).get("stage_2_cycle_status", "")),
        "traffic_state": state.get("traffic_state", state.get("brain_v2_executor_status", {}).get("traffic_state", {})),
        "current_transition": state.get("current_transition", state.get("brain_v2_executor_status", {}).get("current_transition", "")),
        "last_transition_decision": state.get("last_transition_decision", state.get("brain_v2_executor_status", {}).get("last_transition_decision", {})),
        "transition_decision_count": state.get("transition_decision_count", state.get("brain_v2_executor_status", {}).get("transition_decision_count", 0)),
        "prepared_data_contract_status": state.get("prepared_data_contract_status", state.get("brain_v2_executor_status", {}).get("prepared_data_contract_status", {})),
        "prepared_data_contract_status_path": state["artifacts"].get("prepared_data_contract_validation_path", ""),
        "keeper_authority_status": state.get("keeper_authority_status", state.get("brain_v2_executor_status", {}).get("keeper_authority_status", "")),
        "traffic_state_path": state["artifacts"].get("traffic_state_path", ""),
        "transition_ledger_path": state["artifacts"].get("transition_ledger_path", ""),
        "transition_decisions_path": state["artifacts"].get("transition_decisions_path", ""),
        "stage_gate_report_path": state["artifacts"].get("stage_gate_report_path", ""),
        "runtime_discipline_report_path": state["artifacts"].get("runtime_discipline_report_path", ""),
        "stage_2_candidate_queue_report_path": state["artifacts"].get("stage_2_candidate_queue_report_path", ""),
        "candidate_signature_registry_path": state["artifacts"].get("candidate_signature_registry_path", ""),
        "traffic_evidence_path": state["artifacts"].get("traffic_evidence_path", ""),
        "traffic_evidence_summary_path": state["artifacts"].get("traffic_evidence_summary_path", ""),
        "flaml_stage2_report_path": state["artifacts"].get("flaml_stage2_report_path", ""),
        "stage_3_advanced_candidate_count": state.get("brain_v2_executor_status", {}).get("stage_3_advanced_candidate_count", 0),
        "stage_3_promoted_count": state.get("brain_v2_executor_status", {}).get("stage_3_promoted_count", 0),
        "stage_3_rejected_count": state.get("brain_v2_executor_status", {}).get("stage_3_rejected_count", 0),
        "stage_3_adapter_status": state.get("brain_v2_executor_status", {}).get("stage_3_adapter_status", {}),
        "skills_used": state.get("skills_used", state.get("brain_v2_executor_status", {}).get("skills_used", [])),
        "kb_cards_count": state.get("kb_cards_count", state.get("brain_v2_executor_status", {}).get("kb_cards_count", 0)),
        "export_from_keeper": state.get("export_from_keeper", state.get("brain_v2_executor_status", {}).get("export_from_keeper", False)),
        "skill_usage_report_path": state["artifacts"].get("skill_usage_report_path", ""),
        "kb_usage_report_path": state["artifacts"].get("kb_usage_report_path", ""),
        "target_repair_report_path": state["artifacts"].get("target_repair_report_path", ""),
        "brain_v2_executor_status": state.get("brain_v2_executor_status", {}),
        "agent_brain_model": state.get("agent_brain_model", state.get("brain_v2_executor_status", {}).get("agent_brain_model", "")),
        "brain_model": state.get("brain_model", state.get("brain_v2_executor_status", {}).get("brain_model", "")),
        "brain_v2_recovery_actions": state.get("brain_v2_executor_status", {}).get("recovery_actions", []),
        "brain_v2_stage": state.get("brain_v2_stage", state.get("brain_v2_executor_status", {}).get("brain_v2_stage", "")),
        "stage_1_pass_count": state.get("stage_1_pass_count", state.get("brain_v2_executor_status", {}).get("stage_1_pass_count", 0)),
        "stage_1_loop_count": state.get("stage_1_loop_count", state.get("brain_v2_executor_status", {}).get("stage_1_loop_count", 0)),
        "stage_1_preparation_status": state.get("stage_1_preparation_status", state.get("brain_v2_executor_status", {}).get("stage_1_preparation_status", "")),
        "stage_1_baseline_count": state.get("stage_1_baseline_count", state.get("brain_v2_executor_status", {}).get("stage_1_baseline_count", 0)),
        "stage_1_feature_family_count": state.get("stage_1_feature_family_count", state.get("brain_v2_executor_status", {}).get("stage_1_feature_family_count", 0)),
        "stage_1_feature_ablation_count": state.get("stage_1_feature_ablation_count", state.get("brain_v2_executor_status", {}).get("stage_1_feature_ablation_count", 0)),
        "stage_1_feature_engineering_status": state.get("stage_1_feature_engineering_status", state.get("brain_v2_executor_status", {}).get("stage_1_feature_engineering_status", "")),
        "stage_1_engineered_feature_count": state.get("stage_1_engineered_feature_count", state.get("brain_v2_executor_status", {}).get("stage_1_engineered_feature_count", 0)),
        "stage_1_selected_feature_families": state.get("stage_1_selected_feature_families", state.get("brain_v2_executor_status", {}).get("stage_1_selected_feature_families", [])),
        "stage_1_validation_strategy": state.get("stage_1_validation_strategy", state.get("brain_v2_executor_status", {}).get("stage_1_validation_strategy", "")),
        "stage_1_agent_model": state.get("stage_1_agent_model", state.get("brain_v2_executor_status", {}).get("stage_1_agent_model", "")),
        "stage_1_agent_model_active": state.get("stage_1_agent_model_active", state.get("brain_v2_executor_status", {}).get("stage_1_agent_model_active", False)),
        "stage_1_agent_reasoning_backend": state.get("stage_1_agent_reasoning_backend", state.get("brain_v2_executor_status", {}).get("stage_1_agent_reasoning_backend", "")),
        "stage_1_agent_model_used": state.get("stage_1_agent_model_used", state.get("brain_v2_executor_status", {}).get("stage_1_agent_model_used", "")),
        "stage_1_debug": state.get("stage_1_debug", state.get("brain_v2_executor_status", {}).get("stage_1_debug", False)),
        "stage_1_preparation_report_path": state["artifacts"].get("stage_1_preparation_report_path", state.get("brain_v2_executor_status", {}).get("stage_1_preparation_report_path", "")),
        "stage_1_feature_engineering_report_path": state["artifacts"].get("stage_1_feature_engineering_report_path", state.get("brain_v2_executor_status", {}).get("stage_1_feature_engineering_report_path", "")),
        "stage_1_engineered_train_features_path": state["artifacts"].get("stage_1_engineered_train_features_path", state.get("brain_v2_executor_status", {}).get("stage_1_engineered_train_features_path", "")),
        "stage_1_engineered_val_features_path": state["artifacts"].get("stage_1_engineered_val_features_path", state.get("brain_v2_executor_status", {}).get("stage_1_engineered_val_features_path", "")),
        "prepared_data_contract_path": state["artifacts"].get("prepared_data_contract_path", state.get("brain_v2_executor_status", {}).get("prepared_data_contract_path", "")),
        "stage_2_loop_count": state.get("stage_2_loop_count", state.get("brain_v2_executor_status", {}).get("stage_2_loop_count", 0)),
        "stage_3_triggered": state.get("stage_3_triggered", state.get("brain_v2_executor_status", {}).get("stage_3_triggered", False)),
        "stage_transition_reason": state.get("stage_transition_reason", state.get("brain_v2_executor_status", {}).get("stage_transition_reason", "")),
        "god_supervisor_decision": state.get("god_supervisor_decision", state.get("brain_v2_executor_status", {}).get("god_supervisor_decision", {})),
        "god_supervisor_decisions_path": state["artifacts"].get("god_supervisor_decisions_path", ""),
        "awareness_status": state.get("awareness_status", state.get("brain_v2_executor_status", {}).get("awareness_status", {})),
        "big_awareness_board": state.get("big_awareness_board", state.get("brain_v2_executor_status", {}).get("big_awareness_board", {})),
        "agent_proposals": state.get("agent_proposals", state.get("brain_v2_executor_status", {}).get("agent_proposals", [])),
        "team_consensus": state.get("team_consensus", state.get("brain_v2_executor_status", {}).get("team_consensus", {})),
        "stage3_action_plan": state.get("stage3_action_plan", state.get("brain_v2_executor_status", {}).get("stage3_action_plan", [])),
        "coding_agent_status": state.get("coding_agent_status", state.get("brain_v2_executor_status", {}).get("coding_agent_status", {})),
        "coding_agent_patch_report_path": state.get("coding_agent_patch_report_path", state["artifacts"].get("coding_agent_patch_report_path", "")),
        "awareness_artifacts": state.get("awareness_artifacts", state.get("brain_v2_executor_status", {}).get("awareness_artifacts", {})),
        "executable_hypothesis_count": state.get("brain_v2_executor_status", {}).get("executable_hypothesis_count", 0),
        "executable_hypotheses_trained": state.get("brain_v2_executor_status", {}).get("executable_hypotheses_trained", 0),
        "executable_hypotheses_skipped": state.get("brain_v2_executor_status", {}).get("executable_hypotheses_skipped", 0),
        "search_retry_trained_count": state.get("brain_v2_executor_status", {}).get("search_retry_trained_count", 0),
        "ensemble_attempt_status": state.get("brain_v2_executor_status", {}).get("ensemble_attempt_status", {}),
        "optional_adapter_status": state.get("brain_v2_executor_status", {}).get("optional_adapter_status", {}),
        "brain_v2_disabled_branches": state.get("disabled_branches", state.get("brain_v2_executor_status", {}).get("disabled_branches", [])),
        "unsupported_modalities_detected": state.get("unsupported_modalities_detected", state.get("brain_v2_executor_status", {}).get("unsupported_modalities_detected", [])),
        "brain_v2_executor_active": _brain_v2_executor_active(state),
        "brain_v2_uses_legacy_pipeline": _brain_v2_uses_legacy_pipeline(state),
        "trace_path": state["artifacts"].get("trace_path", ""),
        "sherlock_summary": state.get("sherlock_summary"),
        "search_recommendations": state.get("search_recommendations", []),
        "plateau_escapes": state.get("plateau_events", []),
        "time_series_profile": state.get("time_series_profile"),
        "brain_skill_stack": state.get("brain_skill_stack", []),
        "active_swarm_stage": state.get("active_swarm_stage", "normal"),
        "current_clue": state.get("current_clue"),
        "agent_team": state.get("active_agents", []),
        "lean_tabular_mode": state.get("lean_tabular_mode", False),
        "current_debate_phase": state.get("current_debate_phase", ""),
        "current_debate_winner": state.get("current_debate_winner", ""),
        "stage_transition_history": state.get("stage_transition_history", []),
        "final_outcome_reason": state.get("escalation_reason"),
        "run_stop_reason": state.get("stop_reason", ""),
        "export_status": "production_ready" if state.get("run_trust_status", {}).get("production_ready") else "experimental",
        "search_query_plan_path": state["artifacts"].get("search_query_plan_path", ""),
        "search_recommendations_path": state["artifacts"].get("search_recommendations_path", ""),
        "sherlock_deduction_path": state["artifacts"].get("sherlock_deduction_path", ""),
        "time_series_profile_path": state["artifacts"].get("time_series_profile_path", ""),
        "plateau_events_path": state["artifacts"].get("plateau_events_path", ""),
        "model_availability_guard_path": state["artifacts"].get("model_availability_guard_path", ""),
        "baseline_suite_path": state["artifacts"].get("baseline_suite_path", ""),
        "feature_hypotheses_path": state["artifacts"].get("feature_hypotheses_path", ""),
        "feature_ablation_path": state["artifacts"].get("feature_ablation_path", ""),
        "feature_family_results_path": state["artifacts"].get("feature_family_results_path", ""),
        "encoding_experiment_results_path": state["artifacts"].get("encoding_experiment_results_path", ""),
        "threshold_optimization_path": state["artifacts"].get("threshold_optimization_path", ""),
        "clue_ledger_path": state["artifacts"].get("clue_ledger_path", ""),
        "clue_learning_report_path": state["artifacts"].get("clue_learning_report_path", ""),
        "knowledge_queries_path": state["artifacts"].get("knowledge_queries_path", ""),
        "knowledge_used_path": state["artifacts"].get("knowledge_used_path", ""),
        "debate_trace_path": state["artifacts"].get("debate_trace_path", ""),
        "debate_decisions_path": state["artifacts"].get("debate_decisions_path", ""),
        "target_not_met_controller_path": state["artifacts"].get("target_not_met_controller_path", ""),
        "knowledge_used": state.get("knowledge_used", []),
        "target_not_met_summary": state.get("target_not_met_summary"),
        "kb_next_experiments": state.get("kb_next_experiments", []),
        "missing_capabilities": state.get("missing_capabilities", []),
        **session_container_meta(project_id=state.get("project_id"), run_id=run_id),
    }
    response["governance_summary"] = build_governance_summary(
        source={
            **response,
            "context_loop_governance": state.get("context_loop_governance", {}),
            "artifacts": state.get("artifacts", {}),
        },
        artifact_dir=OUTPUTS_DIR / run_id,
    )
    return response


@app.get("/runs/{run_id}/files")
async def list_run_artifacts(run_id: str):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker("GET", project_id, f"/runs/{run_id}/files", timeout=10)

    run_dir = OUTPUTS_DIR / run_id
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    return {"files": [{"path": path} for path in list_run_files(run_dir)]}


# ---------------------------------------------------------------------------
# Feature Proposal Approval Endpoints
# ---------------------------------------------------------------------------

@app.get("/runs/{run_id}/feature_proposals")
async def list_feature_proposals(run_id: str):
    """Return all feature proposals for a run, including their status."""
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker("GET", project_id, f"/runs/{run_id}/feature_proposals", timeout=10)

    run_dir = OUTPUTS_DIR / run_id
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    proposals_path = run_dir / "feature_proposals.jsonl"
    proposals: list[dict] = []
    if proposals_path.exists():
        for line in proposals_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    proposals.append(json.loads(line))
                except Exception:
                    pass
    return {"run_id": run_id, "proposals": proposals}


@app.post("/runs/{run_id}/feature_proposals/{proposal_id}/approve")
async def approve_feature_proposal(run_id: str, proposal_id: str):
    """Approve a pending feature proposal and record it."""
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker(
            "POST", project_id,
            f"/runs/{run_id}/feature_proposals/{proposal_id}/approve",
            timeout=10,
        )

    run_dir = OUTPUTS_DIR / run_id
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")

    import time
    approval_record = {
        "proposal_id": proposal_id,
        "action": "approved",
        "timestamp": time.time(),
        "run_id": run_id,
    }
    approvals_path = run_dir / "feature_approvals.jsonl"
    with approvals_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(approval_record) + "\n")

    # Update status in proposals file
    _update_proposal_status(run_dir, proposal_id, "approved")

    return {"run_id": run_id, "proposal_id": proposal_id, "action": "approved"}


@app.post("/runs/{run_id}/feature_proposals/{proposal_id}/reject")
async def reject_feature_proposal(run_id: str, proposal_id: str):
    """Reject a pending feature proposal and record the fallback."""
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker(
            "POST", project_id,
            f"/runs/{run_id}/feature_proposals/{proposal_id}/reject",
            timeout=10,
        )

    run_dir = OUTPUTS_DIR / run_id
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")

    import time
    rejection_record = {
        "proposal_id": proposal_id,
        "action": "rejected",
        "fallback": "approved_local_schema",
        "timestamp": time.time(),
        "run_id": run_id,
    }
    approvals_path = run_dir / "feature_approvals.jsonl"
    with approvals_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rejection_record) + "\n")

    _update_proposal_status(run_dir, proposal_id, "rejected")

    return {"run_id": run_id, "proposal_id": proposal_id, "action": "rejected", "fallback": "approved_local_schema"}


def _update_proposal_status(run_dir: Path, proposal_id: str, new_status: str) -> None:
    """Update the status field of a specific proposal in feature_proposals.jsonl."""
    proposals_path = run_dir / "feature_proposals.jsonl"
    if not proposals_path.exists():
        return
    lines = proposals_path.read_text(encoding="utf-8").splitlines()
    updated: list[str] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            if rec.get("proposal_id") == proposal_id:
                rec["status"] = new_status
            updated.append(json.dumps(rec))
        except Exception:
            updated.append(line)
    proposals_path.write_text("\n".join(updated) + "\n", encoding="utf-8")




@app.post("/runs/{run_id}/export-to-path")
async def export_run_to_path(run_id: str, payload: ExportToPathPayload):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker("POST", project_id, f"/runs/{run_id}/export-to-path", json=_model_payload(payload), timeout=60)

    run_dir = OUTPUTS_DIR / run_id
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found")
    destination = Path(payload.destination_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / run_id
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(run_dir, target)
    return {"exported_to": str(target), "file_count": len(list_run_files(target))}


@app.get("/download/{run_id}/{filename:path}")
async def download_artifact(run_id: str, filename: str):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        try:
            response = requests.get(_worker_url(project_id, f"/download/{run_id}/{filename}"), timeout=30)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Project worker unavailable: {exc}") from exc
        if response.status_code >= 400:
            raise HTTPException(status_code=response.status_code, detail=response.text)
        headers = {}
        if response.headers.get("content-disposition"):
            headers["content-disposition"] = response.headers["content-disposition"]
        return Response(content=response.content, media_type=response.headers.get("content-type", "application/octet-stream"), headers=headers)

    run_dir = (OUTPUTS_DIR / run_id).resolve()
    file_path = (run_dir / filename).resolve()
    if run_dir not in file_path.parents and file_path != run_dir:
        raise HTTPException(status_code=400, detail="Invalid path")
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    # an attachment with the file's own name, so a browser saves it (and the desktop window gets a name to keep)
    return FileResponse(file_path, filename=file_path.name, content_disposition_type="attachment")


@app.get("/runs/leaderboard")
async def run_leaderboard(limit: int = 100):
    return {"leaderboard": MODEL_REGISTRY.leaderboard(limit=max(1, min(limit, 500)))}


@app.get("/registry/models")
async def list_registered_models(limit: int = 100, include_experimental: bool = True):
    return {
        "models": MODEL_REGISTRY.list_models(
            limit=max(1, min(limit, 500)),
            include_experimental=include_experimental,
        )
    }


@app.get("/registry/models/{model_id}")
async def get_registered_model(model_id: str):
    record = MODEL_REGISTRY.get_model(model_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    return record


@app.post("/registry/models/{model_id}/status")
async def update_registered_model_status(model_id: str, payload: RegistryStatusPayload):
    try:
        return MODEL_REGISTRY.update_status(model_id, payload.status, payload.notes or "")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Registered model not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/registry/models/{model_id}/approve")
async def approve_registered_model(model_id: str, payload: RegistryStatusPayload | None = None):
    notes = payload.notes if payload else "Approved for local deployment."
    try:
        return MODEL_REGISTRY.update_status(model_id, "approved", notes or "")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Registered model not found") from exc


@app.post("/registry/models/{model_id}/predict")
async def predict_registered_model(model_id: str, payload: PredictPayload):
    if not payload.records:
        raise HTTPException(status_code=400, detail="records must not be empty")
    try:
        result = await asyncio.to_thread(MODEL_REGISTRY.predict_frame, model_id, pd.DataFrame(payload.records))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Registered model not found") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Prediction failed: {exc}") from exc
    return {
        "model_id": model_id,
        "row_count": len(payload.records),
        "predictions": result.predictions,
        "probabilities": result.probabilities,
        "prediction_output_path": result.output_path,
        "drift_report": result.drift_report,
    }


@app.post("/registry/models/{model_id}/batch-predict")
async def batch_predict_registered_model(model_id: str, file: UploadFile = File(...)):
    try:
        df = pd.read_csv(file.file)
        result = await asyncio.to_thread(MODEL_REGISTRY.predict_frame, model_id, df)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Registered model not found") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Batch prediction failed: {exc}") from exc
    preview = pd.read_csv(result.output_path).head(20).to_dict(orient="records")
    return {
        "model_id": model_id,
        "row_count": len(df),
        "prediction_output_path": result.output_path,
        "preview": preview,
        "drift_report": result.drift_report,
    }


@app.get("/registry/models/{model_id}/prediction-logs")
async def registered_model_prediction_logs(model_id: str, limit: int = 50):
    if MODEL_REGISTRY.get_model(model_id) is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    return {"logs": MODEL_REGISTRY.prediction_logs(model_id, limit=max(1, min(limit, 500)))}


@app.get("/registry/models/{model_id}/health")
async def registered_model_health(model_id: str):
    record = MODEL_REGISTRY.get_model(model_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    logs = MODEL_REGISTRY.prediction_logs(model_id, limit=5)
    warnings = []
    for path_key in ("model_path", "bundle_dir"):
        if not Path(record.get(path_key, "")).exists():
            warnings.append(f"{path_key}_missing")
    latest_drift = logs[0]["drift"] if logs else {}
    if latest_drift.get("status") == "schema_warning":
        warnings.append("latest_schema_warning")
    return {
        "model_id": model_id,
        "status": record["status"],
        "production_ready": record.get("trust", {}).get("production_ready", False),
        "registered_metric": {
            "name": record["metric_name"],
            "value": record["metric_value"],
        },
        "prediction_log_count_preview": len(logs),
        "latest_drift": latest_drift,
        "warnings": warnings,
        "healthy": not warnings,
    }


STUDIO_ROUTER, STUDIO_JUPYTER = build_studio_router(
    runs=RUNS,
    outputs_dir=OUTPUTS_DIR,
    repo_root=BASE_DIR.parent,
    list_files=list_run_files,
    registry=MODEL_REGISTRY,
)
app.include_router(STUDIO_ROUTER)
atexit.register(STUDIO_JUPYTER.stop)  # the JupyterLab space never outlives the backend process
NOTEBOOK_ROUTER, NOTEBOOK_KERNELS = build_notebook_router(OUTPUTS_DIR)
app.include_router(NOTEBOOK_ROUTER, prefix="/studio")  # the Studio's own notebooks (no JupyterLab)
# Automations (desktop app only, VIXANA_AUTOMATIONS=1): workflows with trained-model steps; see backend/automations.
AUTOMATIONS_ROUTER, AUTOMATIONS = build_automation_router(STUDIO_HOME, OUTPUTS_DIR)
app.include_router(AUTOMATIONS_ROUTER)
# Real n8n (desktop app only): installed on demand, served at /n8n with Vixana's look; see backend/n8n.
N8N_ROUTER, N8N = build_n8n_router(
    STUDIO_HOME, BASE_DIR.parent,
    STUDIO_HOME.parent / "logs" if os.environ.get("VIXANA_HOME") else STUDIO_HOME / "logs")
app.include_router(N8N_ROUTER)
# The desktop app in the background: keep automations running when the window is closed; see backend/desktop.py.
from .desktop import build_router as _desktop_router  # noqa: E402

app.include_router(_desktop_router())
# The Data library (datasets and models, trained here or uploaded) and the calls Vixana's n8n nodes make.
LIBRARY_ROUTER, LIBRARY = build_library_router(
    STUDIO_HOME, OUTPUTS_DIR, node_auth=lambda: (N8N.node_token, N8N.user) if N8N.running() else None)
app.include_router(LIBRARY_ROUTER)
# One-click deploy to the user's server through Coolify; see backend/deploy.
from .deploy.router import build_deploy_router  # noqa: E402

DEPLOY_ROUTER, DEPLOY = build_deploy_router(
    Path(os.environ.get("VIXANA_HOME") or STUDIO_HOME), node_auth=lambda: (N8N.node_token, N8N.user) if N8N.running() else None)
app.include_router(DEPLOY_ROUTER)
N8N.library = LIBRARY  # n8n's assistant (bridge, tools) reads the user's models and datasets
# The assistant (desktop app only): AI agents working in notebooks and automations; see backend/assistant.
ASSISTANT_ROUTER, ASSISTANT_RUNS = build_assistant_router(STUDIO_HOME, OUTPUTS_DIR, NOTEBOOK_KERNELS, AUTOMATIONS,
                                                         n8n=N8nClient(N8N), library=LIBRARY, deploy=DEPLOY,
                                                         automl_runs=RUNS)
app.include_router(ASSISTANT_ROUTER)


# VS Code inside the desktop app (code-server on demand), plugged into Vixana; see backend/vscode.
from .vscode.router import build_vscode_router  # noqa: E402

VSCODE_ROUTER, VSCODE = build_vscode_router(Path(os.environ.get("VIXANA_HOME") or STUDIO_HOME), library=LIBRARY,
                                            n8n=N8N, client=N8nClient(N8N), deploy=DEPLOY)
app.include_router(VSCODE_ROUTER)

@app.on_event("startup")
async def _start_automations() -> None:
    from .automations.service import legacy_enabled

    if legacy_enabled():  # the old engine's scheduler; automations run on n8n now
        AUTOMATIONS.start()
    if automations_enabled() and os.environ.get("VIXANA_N8N_AUTOSTART", "1") != "0":
        # the desktop app: n8n is part of Vixana, set up (first start) and started in the background
        asyncio.get_running_loop().create_task(N8N.auto())


@app.on_event("shutdown")
async def _stop_notebook_kernels() -> None:
    AUTOMATIONS.stop()
    N8N.stop()
    VSCODE.stop()
    DEPLOY.dashboard.stop()
    await NOTEBOOK_KERNELS.shutdown_all()


@app.get("/health")
async def health():
    ollama_ok = False
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=3)
        ollama_ok = response.ok
    except Exception:
        ollama_ok = False
    gpu_available, active_model = choose_active_model()
    return {
        "ollama": ollama_ok,
        "ruflo": RUFLO_CONFIG_PATH.exists() and ruflo_available(),
        "gpu_available": gpu_available,
        "active_model": active_model,
        "backend_role": SESSION_CONTAINERS.role,
        "session_container_enabled": SESSION_CONTAINERS.enabled,
        "session_container_orchestrator": session_containers_active(),
        "docker_available": SESSION_CONTAINERS.docker_available() if SESSION_CONTAINERS.enabled else False,
        "session_memory_scope": "project" if SESSION_CONTAINERS.enabled else "local",
    }


_LAST_DIR_SCAN_TIME = 0.0
_CACHED_DIR_RUNS = []

@app.get("/startup-alerts")
async def get_startup_alerts():
    global _LAST_DIR_SCAN_TIME, _CACHED_DIR_RUNS
    active_runs = []
    paused_runs = []
    completed_runs = []
    failed_runs = []
    budget_exhaustions = []
    
    # 1. Look at in-memory RUNS
    for run_id, state in RUNS.items():
        status = state.get("status", "")
        stage = state.get("stage", "")
        elapsed = state.get("elapsed_seconds", 0)
        max_min = state.get("max_minutes", 15)
        is_exhausted = False
        if max_min and elapsed >= max_min * 60:
            is_exhausted = True
            
        run_info = {
            "run_id": run_id,
            "status": status,
            "stage": stage,
            "dataset": Path(state.get("source_csv_path", "")).name if state.get("source_csv_path") else "Unknown",
            "best_score": state.get("best_cv_score", 0.0),
            "elapsed_seconds": elapsed,
            "max_minutes": max_min,
            "is_budget_exhausted": is_exhausted,
        }
        
        if status == "paused_for_review" or stage == "paused_for_review":
            paused_runs.append(run_info)
        elif status == "running":
            active_runs.append(run_info)
        elif status == "completed":
            completed_runs.append(run_info)
        elif status == "failed" or status == "error":
            failed_runs.append(run_info)
            
        if is_exhausted:
            budget_exhaustions.append(run_info)

    # 2. Scan outputs directory for run outcomes (cached for 30 seconds to avoid disk overhead)
    now = time.time()
    if now - _LAST_DIR_SCAN_TIME > 30.0 or not _CACHED_DIR_RUNS:
        cached_runs = []
        if OUTPUTS_DIR.exists():
            for run_dir in OUTPUTS_DIR.iterdir():
                if not run_dir.is_dir() or run_dir.name in RUNS:
                    continue
                outcome_path = run_dir / "run_outcome_status.json"
                state_path = run_dir / "run_state.json"
                paused_file = run_dir / "paused_hypothesis.json"
                
                status = "unknown"
                stage = "unknown"
                best_score = 0.0
                elapsed = 0
                max_min = 15
                dataset_name = ""
                is_exhausted = False
                
                if outcome_path.exists():
                    try:
                        outcome = json.loads(outcome_path.read_text(encoding="utf-8"))
                        status = outcome.get("final_status", "completed")
                        stage = outcome.get("final_stage", "completed")
                        best_score = outcome.get("best_score", 0.0)
                        elapsed = outcome.get("elapsed_seconds", 0)
                        max_min = outcome.get("max_minutes", 15)
                        if "budget" in str(outcome.get("reason", "")).lower() or "timeout" in str(outcome.get("reason", "")).lower():
                            is_exhausted = True
                    except Exception:
                        pass
                elif state_path.exists():
                    try:
                        state_data = json.loads(state_path.read_text(encoding="utf-8"))
                        status = state_data.get("status", "unknown")
                        stage = state_data.get("stage", "unknown")
                        best_score = state_data.get("best_cv_score", 0.0)
                        elapsed = state_data.get("elapsed_seconds", 0)
                        max_min = state_data.get("max_minutes", 15)
                        dataset_name = Path(state_data.get("source_csv_path", "")).name if state_data.get("source_csv_path") else ""
                    except Exception:
                        pass
                        
                if paused_file.exists():
                    status = "paused_for_review"
                    stage = "paused_for_review"
                    
                if max_min and elapsed >= max_min * 60:
                    is_exhausted = True
                    
                if status == "unknown":
                    continue
                    
                cached_runs.append({
                    "run_id": run_dir.name,
                    "status": status,
                    "stage": stage,
                    "dataset": dataset_name or run_dir.name,
                    "best_score": best_score,
                    "elapsed_seconds": elapsed,
                    "max_minutes": max_min,
                    "is_budget_exhausted": is_exhausted,
                })
        _CACHED_DIR_RUNS = cached_runs
        _LAST_DIR_SCAN_TIME = now

    # Merge cached runs that are not in-memory RUNS
    for r in _CACHED_DIR_RUNS:
        if r["run_id"] in RUNS:
            continue
        status = r["status"]
        if status == "paused_for_review":
            paused_runs.append(r)
        elif status == "running":
            active_runs.append(r)
        elif status == "completed":
            completed_runs.append(r)
        elif status == "failed" or status == "error":
            failed_runs.append(r)
            
        if r["is_budget_exhausted"]:
            budget_exhaustions.append(r)

    # 3. Create alerts list
    alerts = []
    for r in failed_runs:
        alerts.append({
            "type": "error",
            "title": "Failed Run Detected",
            "message": f"Run {r['run_id']} for dataset {r['dataset']} failed at stage {r['stage']}.",
            "run_id": r["run_id"]
        })
    for r in budget_exhaustions:
        alerts.append({
            "type": "warning",
            "title": "Budget Exhausted",
            "message": f"Run {r['run_id']} exhausted its time budget of {r['max_minutes']} minutes.",
            "run_id": r["run_id"]
        })
    for r in paused_runs:
        alerts.append({
            "type": "info",
            "title": "Run Awaiting Review",
            "message": f"Run {r['run_id']} is paused for human-in-the-loop review.",
            "run_id": r["run_id"]
        })
        
    # 4. Query leading indicators from VixanaMemoryManager
    leading_indicators = {}
    try:
        from backend.memory.memory_manager import VixanaMemoryManager
        mem_mgr = VixanaMemoryManager()
        leading_indicators = mem_mgr.get_leading_indicators(window_size=20)
    except Exception as exc:
        logger.warning("Failed to retrieve leading indicators for startup alerts: %s", exc)

    return {
        "rolling_status": {
            "active": len(active_runs),
            "paused": len(paused_runs),
            "completed": len(completed_runs),
            "failed": len(failed_runs),
        },
        "leading_indicators": leading_indicators,
        "alerts": alerts
    }


@app.post("/auth/signup")
async def signup(payload: SignupPayload):
    if auth_settings().enforced:
        raise HTTPException(status_code=410, detail="Password sign-in is replaced by Google sign-in.")
    if USER_STORE is None or not USER_STORE.available():
        # Return a deterministic mock user when no persistent store is configured
        mock_id = "signup-mock-" + str(uuid.uuid4())
        return {
            "id": mock_id,
            "email": payload.email,
            "display_name": payload.display_name,
            "container_id": None,
            "container_status": "active",
            "workspace_dir": "",
            "created_at": datetime.utcnow().isoformat(),
        }
    try:
        user = USER_STORE.create_user(payload.email, payload.display_name, payload.password)
    except UserStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"User provisioning failed: {exc}") from exc
    return user



@app.post("/auth/signin")
async def signin(payload: SigninPayload):
    if auth_settings().enforced:
        raise HTTPException(status_code=410, detail="Password sign-in is replaced by Google sign-in.")
    if USER_STORE is None or not USER_STORE.available():
        # Mock successful login
        return {
            "id": "mock-user-id",
            "email": payload.email,
            "display_name": "Demo User",
            "container_id": None,
            "container_status": "active",
            "workspace_dir": "",
            "created_at": datetime.utcnow().isoformat(),
        }
    try:
        user = USER_STORE.authenticate_user(payload.email, payload.password)
    except UserStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"User lookup failed: {exc}") from exc
    return user


@app.post("/ask/{run_id}")
async def ask_run_question(run_id: str, payload: AskPayload):
    project_id = _proxy_project_for_run(run_id)
    if project_id is not None:
        return _proxy_json_to_worker(
            "POST",
            project_id,
            f"/ask/{run_id}",
            json=_model_payload(payload),
            timeout=60,
        )
    state = RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run not found")
    context = "\n".join(state["agent_messages"][-12:])
    prompt = f"Answer a user question about an AutoML run.\nContext:\n{context}\n\nQuestion: {payload.question}"
    try:
        response = SharedOllamaClient(ollama_url="http://localhost:11434/api/generate", timeout=60.0).generate_text(
            prompt=prompt,
            role=AgentModelRole.DEFAULT_REASONING,
            caller_name="ask_run_question",
            preferred_model=resolve_ollama_model(),
            temperature=0.2,
            max_tokens=160,
            request_timeout=60,
        )
        answer = response.text.strip()
    except Exception as exc:
        answer = f"Ollama unavailable: {exc}"
    return {"answer": answer}
