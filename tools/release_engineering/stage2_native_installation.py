"""Authorization-bound Fedora-native inactive installation release.

This host-side module builds and verifies committed release bytes.  It never
creates system identities, writes protected paths, installs policy, reloads
systemd, starts a unit, launches a worker, issues authority, or fits a model.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile
from typing import Any, Iterable

from backend.automl.v6.canonical import canonical_bytes, canonical_digest


NATIVE_INSTALL_MANIFEST_SCHEMA = "vixana.stage2.native-installation-manifest/2"
NATIVE_INSTALL_AUTHORIZATION_SCHEMA = "vixana.stage2.native-install-authorization/2"
NATIVE_INSTALL_DECISION_V2 = "AUTHORIZE_STAGE2_NATIVE_FEDORA_INACTIVE_INSTALLATION_2"
NATIVE_RELEASE_ARCHIVE_FORMAT = "USTAR_NATIVE_INACTIVE_BROKER_V1"
MAX_MEMBER_BYTES = 2 * 1024 * 1024
MAX_PACKET_BYTES = 4 * 1024 * 1024
_HEX40 = re.compile(r"[0-9a-f]{40}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")

# Only the inactive broker is installed.  The genuine worker payload remains a
# separately reviewed Priority-B qualification artifact.  This is the complete
# local import closure of the single installed Python entrypoint.
NATIVE_RUNTIME_ENTRYPOINTS = (
    "tools/release_engineering/stage2_broker_service.py",
)
NATIVE_RUNTIME_SOURCE_PATHS = tuple(sorted((
    "backend/__init__.py",
    "backend/automl/__init__.py",
    "backend/automl/v6/__init__.py",
    "backend/automl/v6/authorization.py",
    "backend/automl/v6/canonical.py",
    "backend/automl/v6/contracts.py",
    "backend/automl/v6/lineage.py",
    "backend/automl/v6/metric_registry.py",
    "backend/automl/v6/policies.py",
    "tools/release_engineering/__init__.py",
    "tools/release_engineering/stage2_broker_adapter.py",
    "tools/release_engineering/stage2_broker_plan.py",
    "tools/release_engineering/stage2_broker_service.py",
    "tools/release_engineering/stage2_deployment.py",
    "tools/release_engineering/stage2_journal.py",
    "tools/release_engineering/stage2_protocol.py",
    "tools/release_engineering/stage2_release_archive.py",
    "tools/release_engineering/stage2_release_install.py",
    "tools/release_engineering/stage2_resource_profile.py",
)))
NATIVE_DEPLOYMENT_PATHS = tuple(sorted((
    "deploy/selinux/vixana_stage2.fc",
    "deploy/selinux/vixana_stage2.te",
    "deploy/stage2/requirements-r21-selected-lock.txt",
    "deploy/stage2/r21-wheel-manifest.json",
    "deploy/systemd/vixana-stage2-broker.service",
    "deploy/systemd/vixana-stage2-broker.socket",
    "deploy/systemd/vixana-stage2.slice",
    "deploy/tmpfiles/vixana-stage2-broker.conf",
    "docs/engineering/recovery/STAGE2_NATIVE_FEDORA_CONFIG.json",
)))
NATIVE_HOST_TOOL_PATHS = tuple(sorted((
    "tools/release_engineering/stage2_native_fedora.py",
    "tools/release_engineering/stage2_native_installation.py",
)))
NATIVE_COMPLETE_PATHS = tuple(sorted(
    NATIVE_RUNTIME_SOURCE_PATHS + NATIVE_DEPLOYMENT_PATHS + NATIVE_HOST_TOOL_PATHS
))

REQUIRED_HOST_COMMANDS = (
    "checkmodule", "install", "restorecon", "semodule", "semodule_package",
    "systemctl", "systemd-analyze", "systemd-tmpfiles",
)
NATIVE_DEPENDENCY_WHEEL_MANIFEST = "deploy/stage2/r21-wheel-manifest.json"
NATIVE_DEPENDENCY_LOCK = "deploy/stage2/requirements-r21-selected-lock.txt"


@dataclass(frozen=True)
class NativeInstallationAuthorization:
    raw_sha256: str
    decision: str
    packet: dict[str, Any]


def _git(repo: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", *arguments], cwd=repo, capture_output=True, check=False,
        timeout=30)
    if result.returncode != 0:
        raise PermissionError("native installation Git identity failed")
    return result.stdout


def _safe_relative(value: str) -> Path:
    path = Path(value)
    if (not value or path.is_absolute() or ".." in path.parts
            or path.as_posix() != value or "\\" in value):
        raise PermissionError("safe repository-relative path required")
    return path


def _working_bytes(path: Path, *, allow_empty: bool = True,
                   limit: int = MAX_MEMBER_BYTES) -> bytes:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise PermissionError("regular non-symlink source required")
    info = path.stat()
    minimum = 0 if allow_empty else 1
    if (not stat.S_ISREG(info.st_mode) or not minimum <= info.st_size <= limit
            or info.st_nlink < 1):
        raise PermissionError("bounded regular source required")
    raw = path.read_bytes()
    if len(raw) != info.st_size:
        raise PermissionError("source changed during read")
    return raw


def _module_path(repo: Path, module: str) -> Path | None:
    base = repo.joinpath(*module.split("."))
    source = base.with_suffix(".py")
    package = base / "__init__.py"
    if source.is_file():
        return source.relative_to(repo)
    if package.is_file():
        return package.relative_to(repo)
    return None


def _module_name(path: Path) -> str:
    parts = list(path.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _package_initializers(repo: Path, path: Path) -> tuple[Path, ...]:
    output = []
    parent = path.parent
    while (repo / parent / "__init__.py").is_file():
        output.append(parent / "__init__.py")
        parent = parent.parent
    return tuple(output)


def native_runtime_import_closure(repo: Path) -> tuple[str, ...]:
    """Return every repository-local import reachable from installed entries."""
    repo = Path(repo).resolve()
    pending = [Path(value) for value in NATIVE_RUNTIME_ENTRYPOINTS]
    seen: set[Path] = set()
    while pending:
        relative = pending.pop()
        _safe_relative(relative.as_posix())
        if relative in seen:
            continue
        source = repo / relative
        raw = _working_bytes(source)
        try:
            tree = ast.parse(raw, filename=str(relative))
        except SyntaxError as exc:
            raise PermissionError("native release source is not parseable") from exc
        seen.add(relative)
        pending.extend(
            item for item in _package_initializers(repo, relative)
            if item not in seen)
        module_name = _module_name(relative)
        package = (module_name if relative.name == "__init__.py"
                   else ".".join(module_name.split(".")[:-1]))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                try:
                    base = (importlib.util.resolve_name(
                        "." * node.level + (node.module or ""), package)
                        if node.level else (node.module or ""))
                except (ImportError, ValueError) as exc:
                    raise PermissionError("native relative import cannot resolve") from exc
                modules.append(base)
                modules.extend(
                    base + "." + alias.name
                    for alias in node.names if alias.name != "*" and base)
            for module in modules:
                local = _module_path(repo, module)
                if local is not None and local not in seen:
                    pending.append(local)
    return tuple(sorted(path.as_posix() for path in seen))


def _committed_rows(
        repo: Path, paths: Iterable[str], source_commit: str) -> list[dict[str, Any]]:
    rows = []
    for value in paths:
        relative = _safe_relative(value)
        line = _git(repo, "ls-tree", source_commit, "--", value).decode().rstrip("\n")
        if "\n" in line or "\t" not in line:
            raise PermissionError("missing or ambiguous committed native member")
        identity, observed = line.split("\t", 1)
        fields = identity.split(" ")
        if (len(fields) != 3 or observed != value or fields[1] != "blob"
                or fields[0] not in {"100644", "100755"}
                or _HEX40.fullmatch(fields[2]) is None):
            raise PermissionError("native member is not a regular committed blob")
        committed = _git(repo, "cat-file", "blob", fields[2])
        working = _working_bytes(repo / relative)
        if committed != working:
            raise PermissionError("uncommitted native installation member: " + value)
        rows.append({
            "path": value,
            "git_mode": fields[0],
            "git_blob": fields[2],
            "bytes": len(committed),
            "sha256": hashlib.sha256(committed).hexdigest(),
        })
    return rows


def build_native_installation_manifest(
        repo: Path, *, source_ref: str = "HEAD") -> dict[str, Any]:
    """Bind exact committed runtime, deployment and host-only tool inventories."""
    repo = Path(repo).resolve()
    if (len(set(NATIVE_COMPLETE_PATHS)) != len(NATIVE_COMPLETE_PATHS)
            or tuple(sorted(NATIVE_COMPLETE_PATHS)) != NATIVE_COMPLETE_PATHS):
        raise PermissionError("native installation inventories overlap or are unsorted")
    closure = native_runtime_import_closure(repo)
    if closure != NATIVE_RUNTIME_SOURCE_PATHS:
        raise PermissionError("installed native runtime import closure drift")
    if type(source_ref) is not str or not source_ref:
        raise PermissionError("native source ref required")
    commit = _git(repo, "rev-parse", source_ref + "^{commit}").decode().strip()
    tree = _git(repo, "show", "-s", "--format=%T", commit).decode().strip()
    if _HEX40.fullmatch(commit) is None or _HEX40.fullmatch(tree) is None:
        raise PermissionError("native source identity malformed")
    value = {
        "schema": NATIVE_INSTALL_MANIFEST_SCHEMA,
        "status": "COMMITTED_INACTIVE_INSTALLATION_INPUT",
        "git": {"commit": commit, "tree": tree},
        "runtime_entrypoints": list(NATIVE_RUNTIME_ENTRYPOINTS),
        "runtime_import_closure": list(closure),
        "runtime_sources": _committed_rows(
            repo, NATIVE_RUNTIME_SOURCE_PATHS, commit),
        "deployment_members": _committed_rows(
            repo, NATIVE_DEPLOYMENT_PATHS, commit),
        "host_only_tools": _committed_rows(
            repo, NATIVE_HOST_TOOL_PATHS, commit),
        "worker_payload_installed": False,
        "worker_qualification_required": True,
        "physical_fit_authority": 0,
    }
    value["content_sha256"] = canonical_digest(value)
    return value


def native_installation_manifest_bytes(value: dict[str, Any]) -> bytes:
    if (type(value) is not dict or value.get("schema") != NATIVE_INSTALL_MANIFEST_SCHEMA
            or value.get("worker_payload_installed") is not False
            or value.get("physical_fit_authority") != 0):
        raise PermissionError("inactive native installation manifest required")
    content = dict(value)
    digest = content.pop("content_sha256", None)
    if digest != canonical_digest(content):
        raise PermissionError("native installation manifest content digest mismatch")
    return canonical_bytes(value) + b"\n"


def _archive_bytes(rows: list[dict[str, Any]], repo: Path) -> bytes:
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w:", format=tarfile.USTAR_FORMAT) as handle:
        for row in rows:
            raw = _working_bytes(repo / row["path"])
            info = tarfile.TarInfo(row["path"])
            info.size = len(raw)
            info.mode = 0o755 if row["git_mode"] == "100755" else 0o644
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ""
            handle.addfile(info, BytesIO(raw))
    return output.getvalue()


def build_native_runtime_archive(repo: Path, manifest: dict[str, Any]) -> bytes:
    repo = Path(repo).resolve()
    raw_manifest = native_installation_manifest_bytes(manifest)
    del raw_manifest
    rows = manifest.get("runtime_sources")
    if (type(rows) is not list
            or [row.get("path") for row in rows if type(row) is dict]
            != list(NATIVE_RUNTIME_SOURCE_PATHS)):
        raise PermissionError("exact ordered runtime source rows required")
    archive = _archive_bytes(rows, repo)
    verify_native_runtime_archive(repo, manifest, archive)
    return archive


def verify_native_runtime_archive(
        repo: Path, manifest: dict[str, Any], archive: bytes) -> dict[str, Any]:
    repo = Path(repo).resolve()
    if type(archive) is not bytes or len(archive) > 64 * 1024 * 1024:
        raise PermissionError("bounded native runtime archive required")
    rows = manifest.get("runtime_sources") if type(manifest) is dict else None
    if type(rows) is not list or archive != _archive_bytes(rows, repo):
        raise PermissionError("native runtime archive differs from committed manifest")
    with tarfile.open(fileobj=BytesIO(archive), mode="r:") as handle:
        infos = handle.getmembers()
        if [info.name for info in infos] != list(NATIVE_RUNTIME_SOURCE_PATHS):
            raise PermissionError("native runtime archive inventory mismatch")
        for info, row in zip(infos, rows, strict=True):
            path = PurePosixPath(info.name)
            extracted = handle.extractfile(info)
            raw = b"" if extracted is None else extracted.read(MAX_MEMBER_BYTES + 1)
            if (path.is_absolute() or ".." in path.parts or not info.isfile()
                    or info.issym() or info.islnk() or info.linkname
                    or info.uid != 0 or info.gid != 0 or info.mtime != 0
                    or len(raw) != row["bytes"]
                    or hashlib.sha256(raw).hexdigest() != row["sha256"]):
                raise PermissionError("unsafe or substituted native archive member")
    return {
        "status": "PASS",
        "format": NATIVE_RELEASE_ARCHIVE_FORMAT,
        "member_count": len(rows),
        "sha256": hashlib.sha256(archive).hexdigest(),
    }


def observe_host_installation_tools() -> list[dict[str, Any]]:
    rows = []
    for name in REQUIRED_HOST_COMMANDS:
        resolved = shutil.which(name)
        if resolved is None:
            raise PermissionError("required host installation tool unavailable: " + name)
        path = Path(resolved).resolve()
        raw = _working_bytes(path, allow_empty=False, limit=64 * 1024 * 1024)
        rows.append({
            "name": name, "path": str(path), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    return rows


def observe_native_dependency_runtime(repo: Path) -> dict[str, Any]:
    """Bind Fedora's CPython 3.12 ABI to the reviewed CPython 3.12 wheels."""
    repo = Path(repo).resolve()
    python_path = Path("/usr/bin/python3.12")
    if (not python_path.is_file() or python_path.is_symlink()
            or not os.access(python_path, os.X_OK)):
        raise PermissionError("CPython 3.12 dependency runtime unavailable")
    python_raw = _working_bytes(
        python_path, allow_empty=False, limit=64 * 1024 * 1024)
    result = subprocess.run(
        [str(python_path), "-c",
         "import json,platform,sys;print(json.dumps({"
         "'version':platform.python_version(),'implementation':platform.python_implementation(),"
         "'cache_tag':sys.implementation.cache_tag,'architecture':platform.machine()}))"],
        capture_output=True, text=True, timeout=15, check=False)
    if result.returncode != 0:
        raise PermissionError("CPython 3.12 dependency runtime probe failed")
    try:
        identity = json.loads(result.stdout)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("CPython dependency runtime identity malformed") from exc
    if (identity.get("implementation") != "CPython"
            or not str(identity.get("version", "")).startswith("3.12.")
            or identity.get("cache_tag") != "cpython-312"
            or identity.get("architecture") != "x86_64"):
        raise PermissionError("CPython dependency runtime ABI mismatch")
    manifest_raw = _working_bytes(repo / NATIVE_DEPENDENCY_WHEEL_MANIFEST)
    lock_raw = _working_bytes(repo / NATIVE_DEPENDENCY_LOCK)
    try:
        wheel_manifest = json.loads(manifest_raw)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("dependency wheel manifest malformed") from exc
    wheels = wheel_manifest.get("wheels")
    if (wheel_manifest.get("schema") != "vixana.r21.selected-entrypoint-wheels/1"
            or wheel_manifest.get("complete_inventory") is not True
            or wheel_manifest.get("wheel_count") != 15
            or type(wheels) is not dict or len(wheels) != 15):
        raise PermissionError("exact complete dependency wheel manifest required")
    return {
        "python_path": str(python_path),
        "python_sha256": hashlib.sha256(python_raw).hexdigest(),
        "python_version": identity["version"],
        "implementation": identity["implementation"],
        "cache_tag": identity["cache_tag"],
        "architecture": identity["architecture"],
        "wheel_manifest_path": NATIVE_DEPENDENCY_WHEEL_MANIFEST,
        "wheel_manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        "wheel_count": 15,
        "dependency_lock_path": NATIVE_DEPENDENCY_LOCK,
        "dependency_lock_sha256": hashlib.sha256(lock_raw).hexdigest(),
        "installed": False,
    }


def native_destination_plan() -> list[dict[str, Any]]:
    """Exact future destinations; names are measured to numeric IDs post-install."""
    return [
        {"path": "/opt/vixana-stage2/release", "kind": "directory", "mode": "0555", "owner": "root", "group": "root"},
        {"path": "/opt/vixana-stage2/venv", "kind": "directory", "mode": "0555", "owner": "root", "group": "root"},
        {"path": "/etc/vixana-stage2", "kind": "directory", "mode": "0700", "owner": "root", "group": "root"},
        {"path": "/etc/vixana-stage2/broker.json", "kind": "file", "mode": "0600", "owner": "root", "group": "root"},
        {"path": "/etc/vixana-stage2/supervisor-ed25519.pub", "kind": "file", "mode": "0644", "owner": "root", "group": "root"},
        {"path": "/run/vixana-stage2", "kind": "directory", "mode": "0750", "owner": "root", "group": "vixana-stage2-read"},
        {"path": "/var/lib/vixana-stage2", "kind": "directory", "mode": "0700", "owner": "root", "group": "root"},
        {"path": "/var/lib/vixana-stage2/runs", "kind": "directory", "mode": "0700", "owner": "root", "group": "root"},
        {"path": "/var/lib/vixana-stage2/supervisor", "kind": "directory", "mode": "0750", "owner": "root", "group": "vixana-stage2-read"},
        {"path": "/var/lib/vixana-stage2/supervisor/inbox", "kind": "directory", "mode": "0700", "owner": "vixana-stage2-runtime", "group": "vixana-stage2-read"},
        {"path": "/etc/systemd/system/vixana-stage2-broker.service", "kind": "file", "mode": "0644", "owner": "root", "group": "root"},
        {"path": "/etc/systemd/system/vixana-stage2-broker.socket", "kind": "file", "mode": "0644", "owner": "root", "group": "root"},
        {"path": "/etc/systemd/system/vixana-stage2.slice", "kind": "file", "mode": "0644", "owner": "root", "group": "root"},
        {"path": "/etc/tmpfiles.d/vixana-stage2-broker.conf", "kind": "file", "mode": "0644", "owner": "root", "group": "root"},
    ]


def native_access_matrix() -> list[dict[str, Any]]:
    return [
        {"subject": "root-broker", "object": "protected-journal", "dac": "rw; root 0700/0600", "selinux": "broker_t -> journal_t rw", "status": "DESIGNED_NOT_INSTALLED"},
        {"subject": "supervisor", "object": "supervisor-inbox", "dac": "traverse-only ACL on 0700 root; owned inbox 0700", "selinux": "unconfined host user -> supervisor_inbox_t; broker_t may ingest", "status": "DISPOSABLE_DAC_TESTED_POLICY_NOT_INSTALLED"},
        {"subject": "supervisor", "object": "protected-journal", "dac": "no runs ACL; no file permission", "selinux": "no supervisor domain grant to journal_t", "status": "DISPOSABLE_DAC_NEGATIVE_POLICY_NOT_INSTALLED"},
        {"subject": "worker", "object": "worker-output", "dac": "traverse-only ACL to runs; future per-run output 0700 worker", "selinux": "worker_t search worker_parent_t and manage worker_output_t", "status": "DYNAMIC_RUN_CREATION_REQUIRES_PROTECTED_QUALIFICATION"},
        {"subject": "worker", "object": "protected-journal", "dac": "no read/list permission", "selinux": "no worker_t journal_t file grant", "status": "DISPOSABLE_DAC_NEGATIVE_POLICY_NOT_INSTALLED"},
        {"subject": "socket-group", "object": "broker-socket", "dac": "parent 0750 and socket 0660", "selinux": "runtime_t socket; live policy enforcement unqualified", "status": "DESIGNED_NOT_INSTALLED"},
        {"subject": "ordinary-user", "object": "supervisor-inbox/journal/worker-output", "dac": "no named ACL and no group ownership", "selinux": "no Vixana-domain grant", "status": "DISPOSABLE_DAC_NEGATIVE_POLICY_NOT_INSTALLED"},
    ]


def build_native_installation_proposal(
        *, manifest_raw: bytes, runtime_archive: bytes,
        host_observation: dict[str, Any], resource_policy: dict[str, Any],
        host_tools: list[dict[str, Any]],
        dependency_runtime: dict[str, Any]) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_raw)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("canonical native installation manifest required") from exc
    if (canonical_bytes(manifest) + b"\n" != manifest_raw
            or native_installation_manifest_bytes(manifest) != manifest_raw):
        raise PermissionError("canonical native installation manifest required")
    runtime_rows = manifest.get("runtime_sources")
    deployment_rows = manifest.get("deployment_members")
    tool_rows = manifest.get("host_only_tools")
    if (type(runtime_rows) is not list or type(deployment_rows) is not list
            or type(tool_rows) is not list or type(host_tools) is not list
            or type(dependency_runtime) is not dict
            or dependency_runtime.get("cache_tag") != "cpython-312"
            or dependency_runtime.get("wheel_count") != 15
            or dependency_runtime.get("installed") is not False):
        raise PermissionError("complete native installation identities required")
    dependency_by_path = {
        row.get("path"): row for row in deployment_rows if type(row) is dict}
    if (dependency_runtime.get("wheel_manifest_sha256")
            != dependency_by_path.get(NATIVE_DEPENDENCY_WHEEL_MANIFEST, {}).get("sha256")
            or dependency_runtime.get("dependency_lock_sha256")
            != dependency_by_path.get(NATIVE_DEPENDENCY_LOCK, {}).get("sha256")):
        raise PermissionError("dependency runtime does not bind deployment inputs")
    return {
        "schema": NATIVE_INSTALL_AUTHORIZATION_SCHEMA,
        "status": "OWNER_AUTHORIZATION_REQUIRED",
        "decision_requested": NATIVE_INSTALL_DECISION_V2,
        "architecture_id": "VIXANA_V6_STAGE2_NATIVE_FEDORA_1",
        "source": {
            "commit": manifest["git"]["commit"],
            "tree": manifest["git"]["tree"],
            "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
            "manifest_content_sha256": manifest["content_sha256"],
            "runtime_archive_sha256": hashlib.sha256(runtime_archive).hexdigest(),
            "runtime_archive_bytes": len(runtime_archive),
            "runtime_members": runtime_rows,
            "deployment_members": deployment_rows,
            "host_tool_sources": tool_rows,
        },
        "installed_configuration_template": next(
            row for row in deployment_rows
            if row["path"].endswith("STAGE2_NATIVE_FEDORA_CONFIG.json")),
        "host_installation_tools": host_tools,
        "dependency_runtime": dependency_runtime,
        "exact_identities": {
            "broker": {"name": "root", "uid": 0, "gid": 0},
            "supervisor": {"name": "vixana-stage2-runtime", "uid": 61001, "gid": 61001},
            "worker": {"name": "vixana-stage2-worker", "uid": 61002, "gid": 61002},
            "socket_group": {"name": "vixana-stage2-read", "gid": 61001},
            "administrator": {"name": "shady", "uid": 1000},
        },
        "destinations": native_destination_plan(),
        "access_matrix": native_access_matrix(),
        "host_observation_sha256": canonical_digest(host_observation),
        "resource_policy": resource_policy,
        "current_authorization": {
            "account_or_group_creation": False,
            "filesystem_or_release_installation": False,
            "selinux_policy_installation": False,
            "systemd_daemon_reload": False,
            "service_or_socket_activation": False,
            "protected_journal_operation": False,
            "worker_or_coordinator_execution": False,
            "token_or_physical_fit": False,
        },
        "permitted_if_exactly_approved": [
            "create exact locked identities and socket group",
            "install exact committed inactive broker runtime and dependency lock",
            "install exact configuration template, units, tmpfiles and SELinux source",
            "compile/install the exact reviewed SELinux module and apply exact labels",
            "run daemon-reload plus offline and inactive post-install measurements",
        ],
        "still_prohibited": [
            "service or socket enablement or start",
            "protected journal or anchor creation, read or mutation",
            "worker payload installation or worker/coordinator execution",
            "dataset admission, token issuance or consumption, physical fitting",
            "R31 gate repetition, independent Science acceptance or remote push",
        ],
        "required_post_install_measurements": [
            "numeric UID/GID uniqueness and exact name resolution",
            "regular single-link installed files with exact SHA-256, mode and owner",
            "release source manifest and isolated import closure byte equality",
            "CPython 3.12 executable plus all 15 installed locked dependency versions",
            "directory modes, owners and named traverse-only ACL equality",
            "SELinux module identity plus exact file-context labels",
            "systemd fragment identities; units disabled, inactive and process-free",
            "no protected journal, anchor, worker payload, token or model artifact",
        ],
        "post_install_stop_condition": (
            "units disabled and inactive; no broker/worker process; no protected "
            "journal or anchor; no protected execution; physical-fit authority zero"
        ),
        "physical_fit_authority": 0,
    }


def native_installation_proposal_bytes(value: dict[str, Any]) -> bytes:
    if (type(value) is not dict
            or value.get("schema") != NATIVE_INSTALL_AUTHORIZATION_SCHEMA
            or value.get("status") != "OWNER_AUTHORIZATION_REQUIRED"
            or value.get("decision_requested") != NATIVE_INSTALL_DECISION_V2
            or value.get("physical_fit_authority") != 0
            or any(value.get("current_authorization", {}).values())):
        raise PermissionError("unapproved inactive installation proposal required")
    return canonical_bytes(value) + b"\n"


def _single_link_packet_bytes(path: Path) -> bytes:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise PermissionError("regular authorization packet required")
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= MAX_PACKET_BYTES):
        raise PermissionError("single-link bounded authorization packet required")
    return path.read_bytes()


def load_native_installation_authorization(
        *, packet_path: Path, trusted_raw_sha256: str,
        trusted_decision: str) -> NativeInstallationAuthorization:
    """Use only the owner's external decision and raw packet digest as trust root."""
    if (_HEX64.fullmatch(trusted_raw_sha256 or "") is None
            or trusted_decision != NATIVE_INSTALL_DECISION_V2):
        raise PermissionError("exact external native installation trust root required")
    raw = _single_link_packet_bytes(packet_path)
    if hashlib.sha256(raw).hexdigest() != trusted_raw_sha256:
        raise PermissionError("native installation packet trust-root mismatch")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("invalid native installation packet") from exc
    if canonical_bytes(value) + b"\n" != raw:
        raise PermissionError("canonical native installation packet required")
    expected_fields = {
        "schema", "status", "decision_requested", "architecture_id", "source",
        "installed_configuration_template", "host_installation_tools", "exact_identities",
        "dependency_runtime",
        "destinations", "access_matrix", "host_observation_sha256",
        "resource_policy", "current_authorization", "permitted_if_exactly_approved",
        "still_prohibited", "required_post_install_measurements",
        "post_install_stop_condition", "physical_fit_authority",
    }
    source = value.get("source")
    dependency = value.get("dependency_runtime")
    dependency_fields = {
        "python_path", "python_sha256", "python_version", "implementation",
        "cache_tag", "architecture", "wheel_manifest_path",
        "wheel_manifest_sha256", "wheel_count", "dependency_lock_path",
        "dependency_lock_sha256", "installed",
    }
    if (set(value) != expected_fields
            or value.get("schema") != NATIVE_INSTALL_AUTHORIZATION_SCHEMA
            or value.get("status") != "OWNER_AUTHORIZATION_REQUIRED"
            or value.get("decision_requested") != trusted_decision
            or value.get("physical_fit_authority") != 0
            or type(source) is not dict
            or _HEX40.fullmatch(source.get("commit", "")) is None
            or _HEX40.fullmatch(source.get("tree", "")) is None
            or _HEX64.fullmatch(source.get("manifest_sha256", "")) is None
            or _HEX64.fullmatch(source.get("runtime_archive_sha256", "")) is None
            or type(dependency) is not dict or set(dependency) != dependency_fields
            or dependency.get("cache_tag") != "cpython-312"
            or dependency.get("implementation") != "CPython"
            or dependency.get("architecture") != "x86_64"
            or dependency.get("wheel_manifest_path")
            != NATIVE_DEPENDENCY_WHEEL_MANIFEST
            or dependency.get("dependency_lock_path") != NATIVE_DEPENDENCY_LOCK
            or dependency.get("wheel_count") != 15
            or dependency.get("installed") is not False
            or _HEX64.fullmatch(dependency.get("python_sha256", "")) is None
            or _HEX64.fullmatch(
                dependency.get("wheel_manifest_sha256", "")) is None
            or _HEX64.fullmatch(
                dependency.get("dependency_lock_sha256", "")) is None
            or any(value.get("current_authorization", {}).values())):
        raise PermissionError("native installation proposal fields invalid")
    return NativeInstallationAuthorization(
        raw_sha256=trusted_raw_sha256, decision=trusted_decision,
        packet=value)


def verify_authorized_native_payload(
        authority: NativeInstallationAuthorization, *, manifest_raw: bytes,
        runtime_archive: bytes) -> dict[str, Any]:
    if type(authority) is not NativeInstallationAuthorization:
        raise TypeError("external native installation authority required")
    source = authority.packet["source"]
    if (hashlib.sha256(manifest_raw).hexdigest() != source["manifest_sha256"]
            or hashlib.sha256(runtime_archive).hexdigest()
            != source["runtime_archive_sha256"]
            or len(runtime_archive) != source["runtime_archive_bytes"]):
        raise PermissionError("authorized native installation payload mismatch")
    return {
        "status": "AUTHORIZED_BYTES_VERIFIED_NOT_INSTALLED",
        "authorization_packet_sha256": authority.raw_sha256,
        "source_commit": source["commit"],
        "source_tree": source["tree"],
        "service_started": False,
        "worker_launched": False,
        "physical_fit_authority": 0,
    }
