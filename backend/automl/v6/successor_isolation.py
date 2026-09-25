"""Restricted Linux search-process launcher for future successor execution.

The search workspace must contain only preselected inner-scope inputs. The
host custody dataset and outer split are absent from the mount namespace.
This is an OS-enforced filesystem boundary on Linux with bubblewrap; it does
not by itself prepare scoped Arrow or authorize scientific execution.
"""

from __future__ import annotations

import shutil
import sys
import json
import hashlib
import re
import tempfile
import os
import platform
import socket
import stat
import subprocess
from datetime import datetime, timezone
from dataclasses import asdict
from dataclasses import replace
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .canonical import canonical_digest
from .gate6_authority import get_current_linux_boot_id
from .materialization import DatasetExecutionMaterializationManifest
from .sealed_artifact import (
    publish_temp_file_exclusive,
    require_no_symlink_components,
    write_sealed_artifact,
)


ISOLATION_PRIMITIVE_SCHEMA = "vixana.v6.isolation-primitive/1.0"
ISOLATION_READINESS_SCHEMA = "vixana.v6.isolation-readiness-attestation/1.0"
SEARCH_ISOLATION_POLICY_SCHEMA = "vixana.v6.search-isolation-policy/1.0"
_REQUIRED_PROBE_CHECKS = frozenset({
    "NAMESPACE_CREATED", "READONLY_BIND", "INNER_VISIBLE", "OUTER_DENIED",
    "SCRATCH_WRITABLE", "HOST_PATH_DENIED", "NETWORK_ISOLATED",
    "ENVIRONMENT_SCRUBBED", "CHILD_EXITED_ZERO",
})
_ALLOWED_THREAD_ENV = frozenset({
    "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS",
})


@dataclass(frozen=True, slots=True)
class IsolationReadinessAttestation:
    primitive_identity: dict[str, object]
    host_identity: dict[str, object]
    policy_schema: str
    policy_source_sha256: str
    probe_source_sha256: str
    passed_checks: tuple[str, ...]
    qualified_at_utc: str
    schema_version: str = ISOLATION_READINESS_SCHEMA

    @property
    def digest(self) -> str:
        return canonical_digest(asdict(self))


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _host_identity() -> dict[str, object]:
    if platform.system() != "Linux":
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: Linux required")
    settings: dict[str, str | None] = {}
    for name, path in (
        ("unprivileged_userns_clone", "/proc/sys/kernel/unprivileged_userns_clone"),
        ("max_user_namespaces", "/proc/sys/user/max_user_namespaces"),
        ("max_mnt_namespaces", "/proc/sys/user/max_mnt_namespaces"),
    ):
        p = Path(path)
        settings[name] = p.read_text(encoding="ascii").strip() if p.is_file() else None
    return {
        "os": platform.system(), "kernel_release": platform.release(),
        "architecture": platform.machine(), "effective_uid": os.geteuid(),
        "effective_gid": os.getegid(), "boot_id": get_current_linux_boot_id(),
        "namespace_settings": settings,
    }


def isolation_primitive_identity(executable_path: Path | None = None) -> dict[str, object]:
    """Identify an exact regular executable and its host, not a PATH basename."""
    found = str(executable_path) if executable_path is not None else shutil.which("bwrap")
    if not found:
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: bubblewrap absent")
    path = Path(found).absolute()
    require_no_symlink_components(path)
    if not path.is_file():
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: executable missing")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not os.access(path, os.X_OK):
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: executable permission denied")
    try:
        version = subprocess.run(
            [str(path), "--version"], capture_output=True, text=True,
            timeout=5, check=False, env={"PATH": "/usr/bin:/bin", "LANG": "C"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: version command failed") from exc
    reported = version.stdout.strip()
    if version.returncode != 0 or not reported.startswith("bubblewrap ") or len(reported) > 160:
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: invalid bubblewrap version")
    return {
        "schema_version": ISOLATION_PRIMITIVE_SCHEMA,
        "primitive_type": "bubblewrap",
        "resolved_path": str(path.resolve(strict=True)),
        "raw_sha256": _file_sha256(path),
        "device": info.st_dev, "inode": info.st_ino,
        "mode": stat.S_IMODE(info.st_mode), "owner_uid": info.st_uid,
        "owner_gid": info.st_gid, "reported_version": reported,
        "host_identity": _host_identity(),
    }


def _require_primitive_unchanged(qualified: dict[str, object]) -> Path:
    if qualified.get("schema_version") != ISOLATION_PRIMITIVE_SCHEMA:
        raise ValueError("isolation primitive identity schema mismatch")
    path = Path(str(qualified["resolved_path"]))
    require_no_symlink_components(path)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("qualified isolation executable path changed")
    info = path.stat()
    if (_file_sha256(path) != qualified.get("raw_sha256")
            or info.st_dev != qualified.get("device")
            or info.st_ino != qualified.get("inode")
            or stat.S_IMODE(info.st_mode) != qualified.get("mode")
            or info.st_uid != qualified.get("owner_uid")
            or info.st_gid != qualified.get("owner_gid")):
        raise ValueError("qualified isolation executable identity changed")
    current = isolation_primitive_identity(path)
    if current != qualified:
        raise ValueError("qualified isolation executable or host identity changed")
    return path


def build_scoped_search_workspace(
    full_arrow: Path,
    full_split: Path,
    workspace: Path,
    *,
    full_manifest_path: Path | None = None,
) -> dict[str, object]:
    """Prepare an inner-only Arrow view in a separate preparation process.

    The caller must run this in a dedicated preparation subprocess, before
    launching treatment search. The search workspace contains no source ARFF,
    full Arrow, full split, or outer-row identity.
    """
    import pyarrow.feather as feather

    full_arrow = Path(full_arrow).absolute()
    full_split = Path(full_split).absolute()
    workspace = Path(workspace).absolute()
    for path in (full_arrow, full_split, workspace):
        require_no_symlink_components(path)
    if workspace.exists():
        raise FileExistsError(f"search workspace already exists: {workspace}")
    if not full_split.is_file() or full_split.stat().st_size > 128 * 1024 * 1024:
        raise ValueError("source split manifest missing or exceeds structured input limit")
    payload = json.loads(full_split.read_text(encoding="utf-8"))

    def ids(key: str) -> tuple[int, ...]:
        raw = payload[key]
        if not isinstance(raw, list) or not raw or any(
            not isinstance(item, str) or not item.isascii() or not item.isdigit()
            for item in raw
        ):
            raise ValueError(f"invalid split row IDs: {key}")
        values = tuple(int(item) for item in raw)
        if len(values) != len(set(values)):
            raise ValueError(f"duplicate split row IDs: {key}")
        return values

    fit = ids("inner_fit_row_ids")
    validation = ids("inner_search_validation_row_ids")
    outer_train = ids("outer_train_row_ids")
    outer_evaluation = ids("outer_evaluation_row_ids")
    inner = fit + validation
    if (len(inner) != len(set(inner)) or not set(inner).issubset(outer_train)
            or set(inner) & set(outer_evaluation)
            or set(outer_train) & set(outer_evaluation)):
        raise ValueError("inner/outer split membership integrity failure")
    full_manifest = None
    if full_manifest_path is not None:
        full_manifest_path = Path(full_manifest_path).absolute()
        require_no_symlink_components(full_manifest_path)
        full_manifest = DatasetExecutionMaterializationManifest.load(full_manifest_path)
        if Path(full_manifest.derived_artifact_path).resolve(strict=True) != full_arrow.resolve(strict=True):
            raise ValueError("full Arrow path differs from materialization manifest")
        digest = hashlib.sha256()
        with full_arrow.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != full_manifest.derived_artifact_digest:
            raise ValueError("full Arrow digest differs from materialization manifest")
    table = feather.read_table(full_arrow, memory_map=True)
    if max((*inner, *outer_evaluation)) >= table.num_rows:
        raise ValueError("split row ID exceeds Arrow row count")
    scoped = table.take(list(inner))
    workspace.mkdir(parents=True, exist_ok=False)
    require_no_symlink_components(workspace)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=workspace, prefix=".search.arrow.", delete=False) as handle:
            temporary = Path(handle.name)
        feather.write_feather(scoped, temporary, compression="uncompressed")
        arrow_sha256 = publish_temp_file_exclusive(temporary, workspace / "search.arrow")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    split_projection = {
        "schema_version": "vixana.v6.search-split-projection/1.0",
        "source_split_digest": canonical_digest(payload),
        "inner_fit_row_ids": [str(index) for index in range(len(fit))],
        "inner_search_validation_row_ids": [str(index) for index in range(len(fit), len(inner))],
    }
    write_sealed_artifact(workspace / "search_split.json", split_projection)
    result: dict[str, object] = {
        "scoped_arrow_sha256": arrow_sha256,
        "source_split_digest": split_projection["source_split_digest"],
        "inner_row_count": len(inner),
        "outer_rows_in_scoped_artifact": 0,
    }
    if full_manifest is not None:
        scoped_manifest = replace(
            full_manifest,
            derived_artifact_path="/work/search.arrow",
            derived_artifact_digest=arrow_sha256,
            row_count=len(inner),
        )
        scoped_manifest.write(workspace / "search_manifest.json")
        proof = {
            "schema_version": "vixana.v6.search-scope-proof/1.0",
            "source_split_digest": split_projection["source_split_digest"],
            "source_materialization_manifest_digest": full_manifest.digest(),
            "scoped_split_digest": canonical_digest(split_projection),
            "scoped_materialization_manifest_digest": scoped_manifest.digest(),
            "scoped_arrow_sha256": arrow_sha256,
            "task_manifest_digest": full_manifest.task_manifest_digest,
            "inner_row_count": len(inner),
            "outer_rows_in_scoped_artifact": 0,
        }
        write_sealed_artifact(workspace / "scope_proof.json", proof)
        result["scope_proof_digest"] = canonical_digest(proof)
        result["scoped_materialization_manifest_digest"] = scoped_manifest.digest()
        result["scoped_split_digest"] = canonical_digest(split_projection)
    return result


def _search_argv(
    workspace: Path,
    child_argv: Sequence[str],
    *,
    allowed_files: Sequence[str],
    bwrap_path: Path,
    mount_at_host_path: bool = False,
    thread_environment: Sequence[tuple[str, str]] = (),
) -> list[str]:
    """One argument policy for the probe and real SEARCH child."""
    root = Path(workspace).absolute()
    require_no_symlink_components(root)
    if not root.is_dir():
        raise ValueError("search workspace must exist")
    if not child_argv or not allowed_files:
        raise ValueError("search process and explicit allowed files required")
    if (len({name for name, _ in thread_environment}) != len(thread_environment)
            or any(name not in _ALLOWED_THREAD_ENV or not value.isascii()
                   or not value.isdigit() or not 1 <= int(value) <= 256
                   for name, value in thread_environment)):
        raise ValueError("unsafe search thread environment")
    expected = set(allowed_files)
    if len(expected) != len(allowed_files) or any(
        not name or name in {".", ".."} or "/" in name or "\\" in name
        for name in expected
    ):
        raise ValueError("unsafe search workspace allowlist")
    actual = {entry.name for entry in root.iterdir()}
    if actual != expected:
        raise ValueError("search workspace does not match explicit allowlist")
    for entry in root.iterdir():
        require_no_symlink_components(entry)
        if not entry.is_file():
            raise ValueError("search workspace may contain regular files only")
    source = Path(__file__).resolve().parent
    site_packages = next(
        (Path(p) for p in sys.path if p.endswith("site-packages")
         and str(Path.home() / ".local") in p and Path(p).is_dir()),
        None,
    )
    if site_packages is None:
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: user site-packages absent")
    # --unshare-all includes the network namespace. No host root, data cache,
    # source ARFF, outer split, or unrelated application outputs are mounted.
    host_alias: list[str] = []
    if mount_at_host_path:
        # The real coordinator verifies returned artifact paths in its host
        # workspace. Bind only that workspace at the same pathname as an alias;
        # every sibling path (including source and outer custody) stays absent.
        for parent in reversed(root.parents):
            if parent != Path("/") and str(parent) not in {"/home", str(Path.home())}:
                host_alias.extend(("--dir", str(parent)))
        host_alias.extend(("--bind", str(root), str(root)))
    return [
        str(bwrap_path), "--unshare-all", "--die-with-parent", "--clearenv", "--tmpfs", "/",
        "--ro-bind", "/usr", "/usr",
        "--ro-bind", "/bin", "/bin",
        "--ro-bind", "/lib", "/lib",
        "--ro-bind", "/lib64", "/lib64",
        "--dir", "/home", "--dir", str(Path.home()),
        "--ro-bind", str(site_packages), str(site_packages),
        "--dir", "/app", "--dir", "/app/backend", "--dir", "/app/backend/automl",
        "--ro-bind", str(source), "/app/backend/automl/v6",
        "--bind", str(root), "/work",
        *host_alias,
        "--proc", "/proc", "--dev", "/dev",
        "--setenv", "PATH", "/usr/bin:/bin",
        "--setenv", "PYTHONPATH", f"/app:{site_packages}",
        *(part for item in thread_environment for part in ("--setenv", *item)),
        "--chdir", "/work", "--",
        *map(str, child_argv),
    ]


def isolated_search_argv(
    workspace: Path,
    child_argv: Sequence[str],
    *,
    allowed_files: Sequence[str],
    mount_at_host_path: bool = False,
    readiness: IsolationReadinessAttestation | None = None,
    thread_environment: Sequence[tuple[str, str]] = (),
) -> list[str]:
    """Build the SEARCH command using a qualified path when supplied."""
    if readiness is None:
        found = shutil.which("bwrap")
        if not found:
            raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: bubblewrap absent")
        bwrap_path = Path(found).absolute()
    else:
        if readiness.policy_schema != SEARCH_ISOLATION_POLICY_SCHEMA:
            raise ValueError("search isolation policy identity mismatch")
        if readiness.policy_source_sha256 != _file_sha256(Path(__file__)):
            raise ValueError("search isolation policy source identity mismatch")
        bwrap_path = _require_primitive_unchanged(readiness.primitive_identity)
    return _search_argv(
        workspace, child_argv, allowed_files=allowed_files,
        bwrap_path=bwrap_path, mount_at_host_path=mount_at_host_path,
        thread_environment=thread_environment,
    )


def _run_isolation_probe(primitive: dict[str, object]) -> tuple[str, ...]:
    """Exercise the production argument policy with non-scientific files."""
    bwrap_path = _require_primitive_unchanged(primitive)
    probe_code = r'''
import json, os, socket, sys
from pathlib import Path
outer = Path(sys.argv[1])
port = int(sys.argv[2])
scratch = Path('/work/probe_scratch.txt')
scratch.write_text('scratch', encoding='utf-8')
source = Path('/app/backend/automl/v6/successor_isolation.py')
try:
    source.write_text('forbidden', encoding='utf-8')
    read_only = False
except OSError:
    read_only = source.is_file() and source.read_bytes().startswith(b'"""')
sock = socket.socket()
sock.settimeout(1)
try:
    network_denied = sock.connect_ex(('127.0.0.1', port)) != 0
finally:
    sock.close()
checks = {
    'NAMESPACE_CREATED': (os.readlink('/proc/self/ns/mnt') != sys.argv[3]
                          and os.readlink('/proc/self/ns/net') != sys.argv[4]),
    'READONLY_BIND': read_only and Path('/usr/bin/env').is_file(),
    'INNER_VISIBLE': Path('/work/inner.txt').read_text(encoding='utf-8') == 'inner',
    'OUTER_DENIED': not outer.exists(),
    'SCRATCH_WRITABLE': scratch.read_text(encoding='utf-8') == 'scratch',
    'HOST_PATH_DENIED': not Path('/etc/passwd').exists(),
    'NETWORK_ISOLATED': network_denied,
    'ENVIRONMENT_SCRUBBED': os.getenv('VIXANA_PROBE_HOST_SECRET') is None,
}
print(json.dumps(checks, sort_keys=True))
'''
    with tempfile.TemporaryDirectory(prefix="vixana_isolation_probe_") as raw_dir:
        root = Path(raw_dir)
        root.chmod(0o700)
        workspace = root / "search"
        workspace.mkdir(mode=0o700)
        (workspace / "inner.txt").write_text("inner", encoding="utf-8")
        outer = root / "outer_only.txt"
        outer.write_text("outer", encoding="utf-8")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            command = _search_argv(
                workspace,
                [sys.executable, "-c", probe_code, str(outer), str(port),
                 os.readlink("/proc/self/ns/mnt"), os.readlink("/proc/self/ns/net")],
                allowed_files=("inner.txt",), bwrap_path=bwrap_path,
                mount_at_host_path=True,
            )
            try:
                completed = subprocess.run(
                    command, capture_output=True, text=True, timeout=10,
                    check=False, env={"PATH": "/usr/bin:/bin", "LANG": "C",
                                      "VIXANA_PROBE_HOST_SECRET": "synthetic"},
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: probe launch or timeout") from exc
        if completed.returncode != 0:
            raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: probe child failed")
        try:
            checks = json.loads(completed.stdout)
        except (ValueError, TypeError) as exc:
            raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: probe result malformed") from exc
        if (not isinstance(checks, dict)
                or set(checks) != _REQUIRED_PROBE_CHECKS - {"CHILD_EXITED_ZERO"}
                or any(value is not True for value in checks.values())
                or (workspace / "probe_scratch.txt").read_text(encoding="utf-8") != "scratch"):
            raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: probe isolation assertion failed")
    return tuple(sorted(_REQUIRED_PROBE_CHECKS))


def qualify_isolation_readiness(path: Path) -> IsolationReadinessAttestation:
    """Seal operational host readiness before any scientific run exists."""
    primitive = isolation_primitive_identity()
    passed = _run_isolation_probe(primitive)
    source_digest = _file_sha256(Path(__file__))
    attestation = IsolationReadinessAttestation(
        primitive_identity=primitive,
        host_identity=_host_identity(),
        policy_schema=SEARCH_ISOLATION_POLICY_SCHEMA,
        policy_source_sha256=source_digest,
        probe_source_sha256=source_digest,
        passed_checks=passed,
        qualified_at_utc=datetime.now(timezone.utc).isoformat(),
    )
    write_sealed_artifact(path, asdict(attestation))
    return attestation


def verify_isolation_readiness(
    path: Path, expected_digest: str, *, repeat_probe: bool = False,
) -> IsolationReadinessAttestation:
    """Reject stale or tampered readiness; optionally reprove live capability."""
    receipt_path = Path(path).absolute()
    require_no_symlink_components(receipt_path)
    if not receipt_path.is_file() or receipt_path.stat().st_size > 1024 * 1024:
        raise ValueError("isolation readiness attestation missing or oversized")
    raw = json.loads(receipt_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != set(IsolationReadinessAttestation.__dataclass_fields__):
        raise ValueError("isolation readiness attestation schema mismatch")
    if canonical_digest(raw) != expected_digest:
        raise ValueError("isolation readiness attestation digest mismatch or tamper")
    attestation = IsolationReadinessAttestation(
        primitive_identity=raw["primitive_identity"],
        host_identity=raw["host_identity"],
        policy_schema=raw["policy_schema"],
        policy_source_sha256=raw["policy_source_sha256"],
        probe_source_sha256=raw["probe_source_sha256"],
        passed_checks=tuple(raw["passed_checks"]),
        qualified_at_utc=raw["qualified_at_utc"],
        schema_version=raw["schema_version"],
    )
    current_source = _file_sha256(Path(__file__))
    if (attestation.schema_version != ISOLATION_READINESS_SCHEMA
            or attestation.policy_schema != SEARCH_ISOLATION_POLICY_SCHEMA
            or attestation.policy_source_sha256 != current_source
            or attestation.probe_source_sha256 != current_source
            or set(attestation.passed_checks) != _REQUIRED_PROBE_CHECKS
            or attestation.host_identity != _host_identity()):
        raise ValueError("isolation readiness policy, source, or host identity changed")
    _require_primitive_unchanged(attestation.primitive_identity)
    if repeat_probe and set(_run_isolation_probe(attestation.primitive_identity)) != _REQUIRED_PROBE_CHECKS:
        raise RuntimeError("SEARCH_OS_ISOLATION_UNAVAILABLE: fresh probe failed")
    return attestation


@dataclass(frozen=True, slots=True)
class OuterEvaluationCapability:
    task_id: int
    frozen_treatment_digest: str
    authorization_digest: str
    execution_commitment_digest: str
    source_materialization_manifest_digest: str
    source_split_digest: str
    source_arrow_sha256: str
    scope: str = "OUTER_EVALUATION_SCOPE"
    schema_version: str = "vixana.v6.outer-evaluation-capability/1.0"

    @property
    def digest(self) -> str:
        from dataclasses import asdict
        return canonical_digest(asdict(self))


def seal_treatment_outcome(
    *, task_id: int, task_manifest_digest: str, search_scope_proof_digest: str,
    arm2_state: str, arm3_state: str, selected_program_digests: tuple[str | None, str | None],
    receipt_path: Path,
) -> str:
    """Seal the treatment choices before any outer capability can be issued."""
    from .tier_c_campaign import TreatmentState

    if (task_id <= 0 or not re.fullmatch(r"[0-9a-f]{64}", task_manifest_digest)
            or not re.fullmatch(r"[0-9a-f]{64}", search_scope_proof_digest)):
        raise ValueError("frozen treatment requires task and search-scope identity")
    allowed_states = {state.value for state in TreatmentState} - {TreatmentState.TREATMENT_ABORTED.value}
    if arm2_state not in allowed_states or arm3_state not in allowed_states:
        raise ValueError("both treatment states must be terminal before outer evaluation")
    if len(selected_program_digests) != 2 or any(
        digest is not None and (not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None)
        for digest in selected_program_digests
    ):
        raise ValueError("frozen treatment requires two bounded program identities")
    receipt = {
        "schema_version": "vixana.v6.treatment-outcome-freeze/1.0",
        "state": "TREATMENT_OUTCOME_FROZEN",
        "task_id": task_id,
        "task_manifest_digest": task_manifest_digest,
        "search_scope_proof_digest": search_scope_proof_digest,
        "arm2_state": arm2_state,
        "arm3_state": arm3_state,
        "selected_program_digests": list(selected_program_digests),
    }
    digest, _ = write_sealed_artifact(receipt_path, receipt)
    return digest


def seal_outer_evaluation_capability(
    *,
    freeze_receipt_path: Path,
    expected_freeze_digest: str,
    authority: Gate6ExecutionAuthority,
    outer_commitment: ExecutionCommitment,
    full_manifest_path: Path,
    full_split_path: Path,
    search_scope_proof_path: Path,
    capability_path: Path,
    trusted_root: Path,
) -> OuterEvaluationCapability:
    """Issue a distinct outer scope only after a sealed treatment freeze."""
    from .gate6_authority import Gate6ExecutionAuthority, WorkloadAuthorization
    from .gate6_types import ProtectedAccess

    if not isinstance(authority, Gate6ExecutionAuthority):
        raise TypeError("outer capability requires a durable execution authority")
    if (authority.get_commitment(outer_commitment.digest) != outer_commitment
            or outer_commitment.scripted
            or outer_commitment.protected_access is not ProtectedAccess.PROMOTION):
        raise ValueError("outer capability requires a registered promotion commitment")
    authorization = authority.get_authorization(outer_commitment.authorization_digest)
    if (not isinstance(authorization, WorkloadAuthorization)
            or authorization.protected_access is not ProtectedAccess.PROMOTION
            or not authorization.user_authorized
            or authorization.network_allowed):
        raise ValueError("outer capability requires accepted offline promotion authorization")
    root = Path(trusted_root).resolve(strict=True)
    paths = tuple(Path(path).absolute() for path in (
        freeze_receipt_path, full_manifest_path, full_split_path,
        search_scope_proof_path, capability_path,
    ))
    for path in paths:
        require_no_symlink_components(path)
        if ".." in path.parts or not path.is_relative_to(root):
            raise ValueError("outer capability path outside trusted root")
    if (paths[0].stat().st_size > 1024 * 1024
            or paths[2].stat().st_size > 128 * 1024 * 1024
            or paths[3].stat().st_size > 1024 * 1024):
        raise ValueError("outer capability input exceeds structured limit")
    freeze = json.loads(paths[0].read_text(encoding="utf-8"))
    if (not isinstance(freeze, dict)
            or freeze.get("state") != "TREATMENT_OUTCOME_FROZEN"
            or freeze.get("schema_version") != "vixana.v6.treatment-outcome-freeze/1.0"
            or canonical_digest(freeze) != expected_freeze_digest):
        raise ValueError("TREATMENT_OUTCOME_FROZEN receipt required")
    manifest = DatasetExecutionMaterializationManifest.load(paths[1])
    if manifest.task_manifest_digest != freeze.get("task_manifest_digest"):
        raise ValueError("frozen treatment task manifest mismatch")
    split_payload = json.loads(paths[2].read_text(encoding="utf-8"))
    if not isinstance(split_payload, dict) or not split_payload.get("outer_evaluation_row_ids"):
        raise ValueError("outer split membership unavailable")
    split_digest = canonical_digest(split_payload)
    scope_proof = json.loads(paths[3].read_text(encoding="utf-8"))
    if (not isinstance(scope_proof, dict)
            or scope_proof.get("schema_version") != "vixana.v6.search-scope-proof/1.0"
            or canonical_digest(scope_proof) != freeze.get("search_scope_proof_digest")
            or scope_proof.get("source_split_digest") != split_digest
            or scope_proof.get("source_materialization_manifest_digest") != manifest.digest()
            or scope_proof.get("task_manifest_digest") != manifest.task_manifest_digest
            or scope_proof.get("outer_rows_in_scoped_artifact") != 0):
        raise ValueError("frozen search scope does not bind outer custody inputs")
    if (not authorization.planned_fits
            or any(fit.task_manifest_digest != manifest.task_manifest_digest
                   or fit.split_manifest_digest != split_digest
                   for fit in authorization.planned_fits)):
        raise ValueError("promotion authorization differs from frozen task or outer split")
    arrow_path = Path(manifest.derived_artifact_path).absolute()
    require_no_symlink_components(arrow_path)
    if not arrow_path.is_relative_to(root) or not arrow_path.is_file():
        raise ValueError("outer Arrow artifact outside trusted root")
    digest = hashlib.sha256()
    with arrow_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != manifest.derived_artifact_digest:
        raise ValueError("outer Arrow artifact digest mismatch")
    capability = OuterEvaluationCapability(
        task_id=freeze["task_id"],
        frozen_treatment_digest=expected_freeze_digest,
        authorization_digest=authorization.digest,
        execution_commitment_digest=outer_commitment.digest,
        source_materialization_manifest_digest=manifest.digest(),
        source_split_digest=split_digest,
        source_arrow_sha256=manifest.derived_artifact_digest,
    )
    from dataclasses import asdict
    write_sealed_artifact(paths[4], asdict(capability))
    return capability
