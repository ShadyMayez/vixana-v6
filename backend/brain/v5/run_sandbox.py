"""
Vixana Run Sandbox & Capability Gateway (v5.0)
================================================
Provides isolated directory layout, zero-trust per-agent capability enforcement,
and auditable sandbox execution receipts.
"""
from __future__ import annotations
import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


@dataclass
class AgentCapabilityPolicy:
    agent_role: str
    allowed_read_paths: List[str] = field(default_factory=list)
    allowed_write_paths: List[str] = field(default_factory=list)
    network_access: bool = False
    holdout_access: bool = False
    max_runtime_seconds: float = 120.0
    allowed_capabilities: Set[str] = field(default_factory=set)


@dataclass
class SandboxReceipt:
    run_id: str
    agent_role: str
    policy_hash: str
    code_hash: str
    input_manifest_hash: str
    exit_status: str
    validation_status: str
    artifact_hashes: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "agent_role": self.agent_role,
            "policy_hash": self.policy_hash,
            "code_hash": self.code_hash,
            "input_manifest_hash": self.input_manifest_hash,
            "exit_status": self.exit_status,
            "validation_status": self.validation_status,
            "artifact_hashes": self.artifact_hashes,
        }


class CapabilityGateway:
    """
    Capability Gateway denying Direct OS/Network/Holdout access by default.
    Issues narrowly scoped permissions per agent role.
    """

    DEFAULT_POLICIES: Dict[str, AgentCapabilityPolicy] = {
        "WorkflowSupervisor": AgentCapabilityPolicy(
            agent_role="WorkflowSupervisor",
            allowed_read_paths=["logs/", "artifacts/", "work/"],
            allowed_capabilities={"read_manifest", "read_metrics", "read_receipts"},
        ),
        "Stage1FeatureAgent": AgentCapabilityPolicy(
            agent_role="Stage1FeatureAgent",
            allowed_read_paths=["input_dev/", "folds/"],
            allowed_write_paths=["artifacts/feature_proposals/"],
            allowed_capabilities={"read_dev_data", "read_fold_manifest", "propose_feature"},
        ),
        "Stage2ModelStrategist": AgentCapabilityPolicy(
            agent_role="Stage2ModelStrategist",
            allowed_read_paths=["input_dev/", "folds/"],
            allowed_write_paths=["artifacts/model_candidates/"],
            allowed_capabilities={"read_dev_data", "read_fold_manifest", "run_model_trial"},
        ),
        "Stage3BCodeLab": AgentCapabilityPolicy(
            agent_role="Stage3BCodeLab",
            allowed_read_paths=["input_dev/"],
            allowed_write_paths=["work/code_lab/"],
            network_access=False,
            holdout_access=False,
            allowed_capabilities={"read_dev_data", "propose_feature_code"},
        ),
        "BrowserResearchAgent": AgentCapabilityPolicy(
            agent_role="BrowserResearchAgent",
            allowed_read_paths=[],  # Schema facts only (0 raw rows)
            allowed_write_paths=["artifacts/research/"],
            network_access=True,
            holdout_access=False,
            allowed_capabilities={"request_research", "write_artifact"},
        ),
    }

    @classmethod
    def get_policy(cls, role: str) -> AgentCapabilityPolicy:
        return cls.DEFAULT_POLICIES.get(role, AgentCapabilityPolicy(agent_role=role))

    @classmethod
    def check_permission(cls, role: str, capability: str) -> bool:
        policy = cls.get_policy(role)
        if capability in ("access_holdout", "write_production_branch"):
            return False
        return capability in policy.allowed_capabilities


class RunSandbox:
    """
    Manages isolated directory layout for a pipeline run.
    Ensures holdout/ directory is strictly excluded from ordinary agents.
    """

    def __init__(self, base_dir: str | Path, run_id: str = "run_default") -> None:
        self.base_dir = Path(base_dir).resolve()
        self.run_id = run_id
        self.sandbox_dir = self.base_dir / "run_sandbox"

        self.input_dev = self.sandbox_dir / "input_dev"
        self.folds = self.sandbox_dir / "folds"
        self.work = self.sandbox_dir / "work"
        self.artifacts = self.sandbox_dir / "artifacts"
        self.logs = self.sandbox_dir / "logs"
        self.cache = self.sandbox_dir / "cache"

        # Note: holdout_dir is placed outside run_sandbox to prevent accidental agent globbing
        self.holdout_sealed = self.base_dir / "sealed_holdout_storage"

        self.setup_directories()

    def setup_directories(self) -> None:
        for d in [self.input_dev, self.folds, self.work, self.artifacts, self.logs, self.cache]:
            d.mkdir(parents=True, exist_ok=True)
        self.holdout_sealed.mkdir(parents=True, exist_ok=True)

    def generate_receipt(
        self,
        agent_role: str,
        code_str: str,
        input_manifest: Dict[str, Any],
        exit_status: str,
        validation_status: str,
        artifact_paths: Optional[List[Path]] = None,
    ) -> SandboxReceipt:
        policy = CapabilityGateway.get_policy(agent_role)
        policy_hash = hashlib.sha256(json.dumps(policy.allowed_read_paths + list(policy.allowed_capabilities)).encode()).hexdigest()[:12]
        code_hash = hashlib.sha256(code_str.encode()).hexdigest()[:12]
        manifest_hash = hashlib.sha256(json.dumps(input_manifest, sort_keys=True).encode()).hexdigest()[:12]

        art_hashes = {}
        if artifact_paths:
            for p in artifact_paths:
                if p.exists() and p.is_file():
                    art_hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()[:12]

        receipt = SandboxReceipt(
            run_id=self.run_id,
            agent_role=agent_role,
            policy_hash=policy_hash,
            code_hash=code_hash,
            input_manifest_hash=manifest_hash,
            exit_status=exit_status,
            validation_status=validation_status,
            artifact_hashes=art_hashes,
        )

        receipt_file = self.logs / f"receipt_{agent_role}_{code_hash}.json"
        receipt_file.write_text(json.dumps(receipt.to_dict(), indent=2))
        return receipt
