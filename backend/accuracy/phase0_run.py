"""Execute the bound Phase-0 harness as the deployed ``vixana-agent`` identity."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import sys
import tempfile
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT_ENV = "VIXANA_PROJECT_ROOT"
REQUIRED_USER = "vixana-agent"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.accuracy.phase0_harness import (  # noqa: E402
    HarnessBindingError,
    canonical_digest,
    require_current_receipt,
)
from backend.brain.v5 import v6_arms  # noqa: E402


class Phase0ExecutionRefused(RuntimeError):
    """The execution identity, root, environment, or custody state is unbound."""


class Phase0RootMismatch(Phase0ExecutionRefused):
    """The declared root does not match the runtime code and working directory."""


def _declared_project_root() -> Path:
    configured = os.environ.get(PROJECT_ROOT_ENV)
    if configured is None:
        return PROJECT_ROOT
    declared = Path(configured)
    if not declared.is_absolute():
        raise Phase0RootMismatch(
            f"root mismatch: declared project root must be absolute; got {configured!r}"
        )
    return declared.absolute()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_deployed_identity() -> dict[str, Any]:
    effective_uid = os.geteuid()
    try:
        effective_user = pwd.getpwuid(effective_uid).pw_name
    except KeyError as exc:
        raise Phase0ExecutionRefused(f"effective uid {effective_uid} has no system identity") from exc
    if effective_user != REQUIRED_USER:
        raise Phase0ExecutionRefused(
            f"effective user is {effective_user!r}; required {REQUIRED_USER!r}"
        )
    declared_root = _declared_project_root()
    runtime_root = PROJECT_ROOT.resolve()
    working_directory = Path.cwd().resolve()
    if runtime_root != declared_root or working_directory != declared_root:
        raise Phase0RootMismatch(
            f"root mismatch: declared={declared_root} runtime={runtime_root} "
            f"cwd={working_directory}"
        )
    executable = Path(sys.executable).absolute()
    environment_prefix = Path(sys.prefix).resolve()
    if (
        not executable.is_relative_to(declared_root)
        or not environment_prefix.is_relative_to(declared_root)
    ):
        raise Phase0ExecutionRefused(
            f"interpreter {executable} with prefix {environment_prefix} is outside "
            f"the declared project root {declared_root}"
        )
    return {
        "effective_uid": effective_uid,
        "effective_user": effective_user,
        "project_root": str(PROJECT_ROOT.resolve()),
        "working_directory": str(Path.cwd().resolve()),
        "python_executable": str(executable),
        "python_environment_prefix": str(environment_prefix),
    }


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    resolved_parent = path.parent.resolve()
    declared_root = _declared_project_root()
    if not resolved_parent.is_relative_to(declared_root):
        raise Phase0ExecutionRefused(
            f"run artifact must stay inside declared project root {declared_root}"
        )
    resolved_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=resolved_parent, delete=False) as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def execute(output_path: Path) -> dict[str, Any]:
    identity = _require_deployed_identity()
    receipt = require_current_receipt(
        PROJECT_ROOT / "docs/accuracy/phase0_harness_receipt.json",
        repo_root=PROJECT_ROOT,
        verify_installed_environment=True,
    )
    entitlement_path = PROJECT_ROOT / "docs/v6/v6_entitlement_ledger.json"
    entitlement_before = _sha256(entitlement_path)
    studies: dict[str, Any] = {}
    for study in v6_arms._STUDIES:
        result = v6_arms.run_development_arm(
            arm="A_deterministic",
            study=study,
            dry_run=False,
        )
        if result.protected_rows_received != 0:
            raise Phase0ExecutionRefused(f"{study} reported protected row delivery")
        if result.finalist.get("search_score") is None or not result.fit_evidence:
            raise Phase0ExecutionRefused(f"{study} did not execute fit/predict")
        bound_split = receipt["components"]["split_and_fold_identities"]["studies"][study]
        if result.identity_digest != bound_split["search_membership_digest"]:
            raise Phase0ExecutionRefused(f"{study} SEARCH identity digest is unbound")
        ledger = v6_arms.arm_ledger("A_deterministic", study)
        if ledger.get("executed_experiments", 0) < 1:
            raise Phase0ExecutionRefused(f"{study} executed no experiment")
        studies[study] = {
            "candidate_digest": result.candidate_digest,
            "fit_evidence_digest": canonical_digest(result.fit_evidence),
            "identity_digest": result.identity_digest,
            "protected_rows_received": 0,
            "executed_experiments": int(ledger["executed_experiments"]),
        }
    entitlement_after = _sha256(entitlement_path)
    if entitlement_before != entitlement_after:
        raise Phase0ExecutionRefused("V-6 entitlement ledger changed during SEARCH execution")

    artifact = {
        "schema_version": "vixana.phase0-vixana-agent-run.1",
        "status": "PASS",
        "identity": identity,
        "harness_receipt_digest": receipt["receipt_digest"],
        "manifest_digest": receipt["components"]["dataset_manifest"]["phase0_provenance_sha256"],
        "code_revision": receipt["components"]["code_revision"],
        "locked_environment": receipt["components"]["locked_environment"],
        "studies": studies,
        "protected_reads": 0,
        "entitlement_ledger_sha256": entitlement_after,
    }
    _atomic_write(output_path, artifact)
    return artifact


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )
    args = parser.parse_args(argv)
    try:
        output_path = args.output or (
            _declared_project_root() / "docs/accuracy/phase0_vixana_agent_run.json"
        )
        artifact = execute(output_path)
    except (HarnessBindingError, Phase0ExecutionRefused, OSError) as exc:
        print(f"PHASE0_REFUSED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "status": artifact["status"],
        "effective_uid": artifact["identity"]["effective_uid"],
        "project_root": artifact["identity"]["project_root"],
        "harness_receipt_digest": artifact["harness_receipt_digest"],
        "protected_reads": artifact["protected_reads"],
        "artifact": str(output_path),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
