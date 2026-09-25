"""Immutable V6 run manifest construction and exclusive persistence."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .authorization import ExecutionAuthorization
from .canonical import canonical_digest, to_primitive
from .contracts import TaskSpec
from .policies import PolicySet
from .sealed_artifact import fsync_parent_directory, require_no_symlink_components


MANIFEST_SCHEMA_VERSION = "vixana.v6.run-manifest/1.0"
_POLICY_IDENTITY_RE = re.compile(
    r"^(?P<name>[a-z_]+):(?P<version>[0-9]+\.[0-9]+\.[0-9]+):(?P<digest>[a-f0-9]{64})$"
)


@dataclass(frozen=True, slots=True)
class RunManifest:
    run_id: str
    architecture_version: str
    task: TaskSpec
    policy_identities: tuple[tuple[str, str], ...]
    authorization_id: str
    authorization_digest: str
    code_identity: str
    scientific_evidence: bool = False
    schema_version: str = MANIFEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.run_id.strip() or not self.code_identity.strip():
            raise ValueError("run and code identities are required")
        if self.architecture_version != "v6.0.0":
            raise ValueError("Gate 1 supports architecture version v6.0.0")
        expected_names = {
            "split",
            "shortlist",
            "probability",
            "resource",
            "promotion",
            "provenance",
        }
        names = [name for name, _identity in self.policy_identities]
        if set(names) != expected_names or len(names) != len(expected_names):
            raise ValueError("manifest requires exactly the six V6 policy identities")
        for name, identity in self.policy_identities:
            match = _POLICY_IDENTITY_RE.fullmatch(identity)
            if match is None or match.group("name") != name:
                raise ValueError("manifest policy identity is malformed or mismatched")
        if self.scientific_evidence:
            raise ValueError("Gate 1 manifests cannot claim scientific evidence")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["manifest_digest"] = self.digest
        return payload


def build_run_manifest(
    *,
    run_id: str,
    task: TaskSpec,
    policies: PolicySet,
    authorization: ExecutionAuthorization,
    code_identity: str,
) -> RunManifest:
    return RunManifest(
        run_id=run_id,
        architecture_version="v6.0.0",
        task=task,
        policy_identities=policies.manifest_entries(),
        authorization_id=authorization.authorization_id,
        authorization_digest=authorization.digest,
        code_identity=code_identity,
    )


def write_json_exclusive(path: Path, payload: dict[str, Any]) -> None:
    """Create one JSON artifact without permitting overwrite or partial replace."""

    path = path.absolute()
    require_no_symlink_components(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    require_no_symlink_components(path)
    if path.exists():
        raise FileExistsError(f"immutable V6 artifact already exists: {path}")
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary, path)
        fsync_parent_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
