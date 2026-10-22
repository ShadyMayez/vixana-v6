"""Historical Stage 2 broker configuration planning only; no launcher or permit.

Only a separately deployed, root-owned service may interpret this schema.
Requesters cannot choose an executable, UID, path, unit, resource or command.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Mapping

from .stage2_resource_profile import (
    STAGE2_WORKER_MEMORY_BYTES, STAGE2_AGGREGATE_MEMORY_BYTES,
    STAGE2_FOLD_DEADLINE_SECONDS,
    STAGE2_TASKS_MAX, STAGE2_THREAD_LIMIT, STAGE2_CPU_QUOTA,
)


SCHEMA = "vixana.v6.stage2.root-broker/1"
WORKER_MODULE = "backend.automl.v6.stage2_worker_child"
PROTECTED_RELEASE_ROOT = Path("/opt/vixana-stage2/release")
PROTECTED_PYTHON = Path("/opt/vixana-stage2/venv/bin/python")
PROTECTED_RUN_PARENT = Path("/var/lib/vixana-stage2/runs")
PROTECTED_SUPERVISOR_INBOX = Path("/var/lib/vixana-stage2/supervisor/inbox")
PROTECTED_BROKER_JOURNAL = PROTECTED_RUN_PARENT / "broker.jsonl"
PROTECTED_GATE_PARENT = Path("/run/vixana-stage2/gates")
PROTECTED_LAUNCH_SCHEMA = "vixana.v6.stage2.protected-launch/1"
_HEX32 = re.compile(r"[0-9a-f]{32}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class FrozenBrokerPolicy:
    supervisor_uid: int
    supervisor_gid: int
    worker_uid: int
    worker_gid: int
    owner_uid: int
    supervisor_public_key_hex: str | None
    source_manifest_sha256: str
    dependency_lock_sha256: str
    deployed_python_sha256: str
    activation_digest: str
    fold_plan_digests: tuple[str, str, str]
    deployed_source_root: Path
    deployed_python: Path
    protected_run_parent: Path
    supervisor_inbox: Path
    broker_journal: Path
    enabled: bool = False
    authorization_mode: str = "ED25519_PINNED_PUBLIC_KEY"

    def validate(self) -> None:
        if (type(self.enabled) is not bool
                or any(type(uid) is not int or uid <= 0 for uid in
                       (self.supervisor_uid, self.supervisor_gid,
                        self.worker_uid, self.worker_gid, self.owner_uid))
                or len({self.supervisor_uid, self.worker_uid, self.owner_uid}) != 3):
            raise PermissionError("Broker identities must be distinct non-root UIDs")
        if type(self.fold_plan_digests) is not tuple or len(self.fold_plan_digests) != 3:
            raise PermissionError("Exactly three frozen fold plan identities required")
        if self.authorization_mode not in {
                "ED25519_PINNED_PUBLIC_KEY", "LOCAL_ROOT_POLICY_PEER"}:
            raise PermissionError("unknown broker authorization mode")
        if self.authorization_mode == "ED25519_PINNED_PUBLIC_KEY":
            if (type(self.supervisor_public_key_hex) is not str
                    or not _HEX64.fullmatch(self.supervisor_public_key_hex)):
                raise PermissionError("Ed25519 broker policy requires a 32-byte public key")
        elif self.supervisor_public_key_hex is not None:
            raise PermissionError("local broker policy must not carry a public key")
        for value in (self.source_manifest_sha256,
                      self.dependency_lock_sha256, self.deployed_python_sha256,
                      self.activation_digest,
                      *self.fold_plan_digests):
            if type(value) is not str or not _HEX64.fullmatch(value):
                raise PermissionError("Broker policy has an invalid frozen digest/key")
        for value in (self.deployed_source_root, self.deployed_python,
                      self.protected_run_parent, self.supervisor_inbox,
                      self.broker_journal):
            if not isinstance(value, Path) or not value.is_absolute() or ".." in value.parts:
                raise PermissionError("Broker policy requires absolute frozen paths")
        if self.broker_journal.parent != self.protected_run_parent:
            raise PermissionError("Broker journal must live under protected run parent")
        if self.supervisor_inbox.is_relative_to(self.protected_run_parent):
            raise PermissionError("Supervisor inbox must be separate from worker run parent")
        if (self.deployed_source_root != PROTECTED_RELEASE_ROOT
                or self.deployed_python != PROTECTED_PYTHON
                or self.protected_run_parent != PROTECTED_RUN_PARENT
                or self.supervisor_inbox != PROTECTED_SUPERVISOR_INBOX
                or self.broker_journal != PROTECTED_BROKER_JOURNAL):
            raise PermissionError("Broker paths differ from reviewed service release")


def fixed_unit_name(run_id: str, fold_idx: int) -> str:
    if type(run_id) is not str or not _HEX32.fullmatch(run_id) or type(fold_idx) is not int or fold_idx not in (0, 1, 2):
        raise PermissionError("Invalid fixed unit identity")
    return f"vixana-stage2-{run_id}-f{fold_idx}.service"


def fixed_gate_socket(run_id: str, fold_idx: int) -> Path:
    fixed_unit_name(run_id, fold_idx)
    return PROTECTED_GATE_PARENT / f"{run_id}-f{fold_idx}.sock"


def fixed_systemd_command(policy: FrozenBrokerPolicy, *, run_id: str,
                          fold_idx: int) -> tuple[str, ...]:
    """Construct every launch byte from reviewed policy and bounded IDs."""
    policy.validate()
    unit = fixed_unit_name(run_id, fold_idx)
    run_dir = policy.protected_run_parent / run_id
    request_path = run_dir / "input" / f"fold_{fold_idx}_request.json"
    response_path = run_dir / "worker-output" / f"fold_{fold_idx}_response.json"
    # Isolated Python omits cwd/PYTHONPATH. This bootstrap inserts only the
    # previously rehashed root-owned release before importing the fixed child.
    bootstrap = ("import sys; sys.path.insert(0, " + repr(str(policy.deployed_source_root))
                 + "); from backend.automl.v6.stage2_worker_child import main; "
                   "raise SystemExit(main())")
    return (
        "/usr/bin/systemd-run", "--system", f"--unit={unit}",
        "--no-block", "--property=Type=exec",
        "--property=Slice=vixana-stage2.slice",
        f"--property=User={policy.worker_uid}",
        f"--property=Group={policy.worker_gid}",
        f"--property=MemoryMax={STAGE2_WORKER_MEMORY_BYTES}",
        "--property=MemorySwapMax=0", f"--property=TasksMax={STAGE2_TASKS_MAX}",
        f"--property=CPUQuota={STAGE2_CPU_QUOTA}",
        f"--property=RuntimeMaxSec={int(STAGE2_FOLD_DEADLINE_SECONDS)}",
        "--property=KillMode=control-group",
        "--property=NoNewPrivileges=yes", "--property=ProtectHome=yes",
        "--property=ProtectSystem=strict", "--property=ProtectControlGroups=yes",
        "--property=SELinuxContext=system_u:system_r:vixana_stage2_worker_t:s0",
        "--property=PrivateTmp=yes",
        "--property=LimitCORE=0", "--property=UMask=0077",
        "--property=PrivateNetwork=yes",
        "--property=RestrictAddressFamilies=AF_UNIX",
        f"--property=WorkingDirectory={policy.deployed_source_root}",
        f"--property=ReadWritePaths={run_dir / 'worker-output'}",
        f"--setenv=OPENBLAS_NUM_THREADS={STAGE2_THREAD_LIMIT}",
        f"--setenv=OMP_NUM_THREADS={STAGE2_THREAD_LIMIT}",
        f"--setenv=MKL_NUM_THREADS={STAGE2_THREAD_LIMIT}",
        str(policy.deployed_python), "-I", "-B", "-c", bootstrap,
        "--request-path", str(request_path), "--response-path", str(response_path),
    )
