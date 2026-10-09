"""Strict validator and preflight checker for Science R5.1 Resource Sandbox Remediation 1.

STEP_ID: VIXANA_V6_CODEX_RESOURCE_SANDBOX_REMEDIATION1
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .contracts import SandboxPolicy


@dataclass(frozen=True)
class PreflightReport:
    bwrap_available: bool
    bwrap_path: str
    systemd_run_available: bool
    systemd_run_path: str
    systemctl_available: bool
    cgroup_v2_supported: bool
    user_scope_supported: bool
    python_venv_valid: bool
    overall_ready: bool
    reasons: List[str]


class SandboxValidator:
    """Validates host environment and policy configurations."""

    @staticmethod
    def validate_policy(policy: SandboxPolicy) -> None:
        """Enforces declarative policy invariants."""
        policy.validate()

    @staticmethod
    def check_preflight(policy: SandboxPolicy) -> PreflightReport:
        """Honest evaluation of host capabilities without claiming fake passes."""
        reasons: List[str] = []

        bwrap = shutil.which("bwrap")
        if not bwrap:
            reasons.append("bwrap binary not found in PATH")

        sys_run = shutil.which("systemd-run")
        if not sys_run:
            reasons.append("systemd-run binary not found in PATH")

        sysctl = shutil.which("systemctl")
        if not sysctl:
            reasons.append("systemctl binary not found in PATH")

        # Check Python venv interpreter
        py_valid = policy.python_bin.exists() and policy.python_bin.is_file()
        if not py_valid:
            reasons.append(f"Python interpreter not found at {policy.python_bin}")

        # Check cgroup v2 mount
        cgroup2_path = Path("/sys/fs/cgroup")
        cgroup_v2_ok = False
        if cgroup2_path.exists() and (cgroup2_path / "cgroup.controllers").exists():
            cgroup_v2_ok = True
        else:
            reasons.append("cgroup v2 controllers file not detected at /sys/fs/cgroup/cgroup.controllers")

        # Check user scope functionality with a tiny non-intrusive probe
        user_scope_ok = False
        if sys_run and cgroup_v2_ok:
            try:
                probe_proc = subprocess.run(
                    [
                        sys_run,
                        "--user",
                        "--scope",
                        "-p", "MemoryAccounting=yes",
                        "-p", "MemoryMax=1G",
                        "-p", "MemorySwapMax=0",
                        "/bin/true"
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5.0
                )
                if probe_proc.returncode == 0:
                    user_scope_ok = True
                else:
                    reasons.append(f"systemd-run --user --scope test returned {probe_proc.returncode}: {probe_proc.stderr}")
            except Exception as e:
                reasons.append(f"systemd-run user scope test failed with exception: {e}")

        overall_ready = (
            bool(bwrap)
            and bool(sys_run)
            and bool(sysctl)
            and cgroup_v2_ok
            and user_scope_ok
            and py_valid
        )

        return PreflightReport(
            bwrap_available=bool(bwrap),
            bwrap_path=bwrap or "",
            systemd_run_available=bool(sys_run),
            systemd_run_path=sys_run or "",
            systemctl_available=bool(sysctl),
            cgroup_v2_supported=cgroup_v2_ok,
            user_scope_supported=user_scope_ok,
            python_venv_valid=py_valid,
            overall_ready=overall_ready,
            reasons=reasons,
        )
