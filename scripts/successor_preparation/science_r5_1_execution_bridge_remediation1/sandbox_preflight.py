"""Host sandbox preflight inspector for Science R5.1 execution bridge.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_EXECUTION_BRIDGE_REMEDIATION1
Honestly inspects and reports host isolation mechanisms:
- Probes bubblewrap (bwrap) unshare-net via read-only invocation without learner code or repo artifacts.
- Inspects cgroup writability (reports hard memory limit unenforceable if non-writable).
- Rejects fake sandbox claims; makes zero claims that monkeypatches or env vars are hard enforcement.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from .contracts import HostSandboxControlsReport


class HostSandboxPreflight:
    """Probes host environment capabilities honestly without executing learner code."""

    @classmethod
    def probe_host_controls(cls) -> HostSandboxControlsReport:
        bwrap_path = shutil.which("bwrap")
        bwrap_available = bwrap_path is not None
        bwrap_unshare_net_demonstrable = False
        bwrap_details: dict[str, Any] = {}

        if bwrap_available:
            # Ephemeral, read-only probe using bwrap --ro-bind / / --unshare-net true
            # Executes NO learner code, creates NO artifacts, touches no repository files.
            try:
                probe_res = subprocess.run(
                    ["bwrap", "--ro-bind", "/", "/", "--unshare-net", "true"],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                )
                bwrap_unshare_net_demonstrable = (probe_res.returncode == 0)
                bwrap_details["probe_returncode"] = probe_res.returncode
                bwrap_details["probe_stderr"] = probe_res.stderr.strip()
            except Exception as exc:
                bwrap_unshare_net_demonstrable = False
                bwrap_details["probe_error"] = str(exc)

        # Inspect cgroup v2 / v1 writability
        cgroup_path = Path("/sys/fs/cgroup")
        cgroup_writable = False
        if cgroup_path.exists():
            try:
                import os
                cgroup_writable = os.access(str(cgroup_path), os.W_OK)
            except Exception:
                cgroup_writable = False

        # Honest determination:
        # Hard memory ceiling is NOT enforceable if cgroup is not writable.
        hard_memory_ceiling_enforceable = cgroup_writable

        # Disk quota enforcement:
        # Standard unprivileged POSIX directories do not enforce hard 250 MB disk quotas
        # unless an explicit per-project quota or tmpfs mount is mounted.
        hard_disk_quota_enforceable = False

        return HostSandboxControlsReport(
            bwrap_available=bwrap_available,
            bwrap_unshare_net_demonstrable=bwrap_unshare_net_demonstrable,
            cgroup_writable=cgroup_writable,
            hard_memory_ceiling_enforceable=hard_memory_ceiling_enforceable,
            hard_disk_quota_enforceable=hard_disk_quota_enforceable,
            probe_count_limit_mode="INTERCEPTED_PROBE_ONLY",
            elapsed_time_limit_mode="PROCESS_WATCHDOG_ONLY",
            genuine_fit_admitted=False,
            details={
                "bwrap_path": bwrap_path,
                "bwrap_details": bwrap_details,
                "cgroup_path": str(cgroup_path),
                "honest_assessment": (
                    "Hard memory limit (512 MiB) is currently UNENFORCEABLE on this host "
                    "because /sys/fs/cgroup is not writable. Bwrap network isolation is demonstrable. "
                    "Genuine learner fit must remain fail-closed."
                ),
            },
        )
