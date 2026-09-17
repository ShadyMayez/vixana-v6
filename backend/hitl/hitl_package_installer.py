"""Human-approved installs guarded by an exact, local vetted registry."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


REGISTRY_PATH = Path(__file__).with_name("vetted_package_registry.json")
# Compatibility export.  It is intentionally empty until an operator audits
# and adds full registry records.
PRE_VETTED_ALLOWLIST: set[str] = set()


def _registry() -> dict[str, dict[str, Any]]:
    if not REGISTRY_PATH.exists():
        return {}
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def propose_package_install(package_name: str, version: str | None = None, *, purpose: str = "") -> dict[str, Any]:
    """Create a visible proposal; unknown packages never include a command."""
    name = str(package_name).strip().lower()
    entry = _registry().get(name)
    base = {
        "package_name": name,
        "requested_version": str(version or ""),
        "purpose": purpose,
        "status": "pending_user_approval",
        "requires_hitl_approval": True,
    }
    required = {"version", "source", "license", "verification"}
    if not entry or (version and entry.get("version") != version) or not required.issubset(entry):
        return {
            **base,
            "registry_status": "unknown",
            "installable": False,
            "static_command": None,
            "reason": "Research-only proposal: no exact vetted registry entry exists.",
        }
    pinned = f"{name}=={entry['version']}"
    return {
        **base,
        "version": entry["version"], "source": entry["source"], "license": entry["license"],
        "verification": entry["verification"], "security_notes": entry.get("security_notes", ""),
        "registry_status": "vetted", "installable": True,
        "static_command": f"{sys.executable} -m pip install --require-hashes {pinned}",
        "reason": "Exact vetted registry entry found; explicit user approval is still required.",
    }


def execute_approved_package_install(package_name: str, human_approved: bool, version: str | None = None) -> dict[str, Any]:
    proposal = propose_package_install(package_name, version)
    if not human_approved:
        return {"package_name": proposal["package_name"], "installed": False, "reason": "User approval rejected."}
    if not proposal["installable"]:
        raise ValueError("No exact vetted registry entry permits this install.")
    # The registry's verification policy must supply a reviewed requirements
    # file or hashes before actual execution.  An empty initial registry makes
    # this path unavailable by design.
    verification = proposal.get("verification", {})
    requirements_file = verification.get("requirements_file") if isinstance(verification, dict) else None
    if not requirements_file:
        raise ValueError("Vetted entry has no reviewed hash requirements file.")
    cmd = [sys.executable, "-m", "pip", "install", "--require-hashes", "-r", str(requirements_file)]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return {"package_name": proposal["package_name"], "installed": True, "stdout": result.stdout[:1000], "reason": "Installed after explicit approval and hash verification."}
