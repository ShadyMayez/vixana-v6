"""Authorization-bound recovery of the partial Stage 2 Fedora installation.

This module has two deliberately separate halves:

* pure packet/state validation, usable without privilege; and
* an executor which is unreachable without an externally supplied packet
  digest and exact owner decision, and which accepts only the reviewed policy
  replacement and relabel operations.

It never creates identities, reinstalls the runtime or dependencies, enables or
starts a unit, creates activation credentials, opens a protected journal, or
launches a Vixana process.
"""
from __future__ import annotations

import argparse
import bz2
from dataclasses import dataclass
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import tempfile
from typing import Any, Protocol

from backend.automl.v6.canonical import canonical_bytes
from tools.release_engineering.stage2_native_installation import (
    MAX_PACKET_BYTES,
    compile_native_selinux_package,
)


RECOVERY_PACKET_SCHEMA = "vixana.stage2.native-fedora-recovery-authorization/3"
RECOVERY_DECISION = "AUTHORIZE_STAGE2_NATIVE_FEDORA_RECOVERY_3"
RECOVERY_OBSERVATION_SCHEMA = "vixana.stage2.native-fedora-recovery-observation/3"
RECOVERY_RESULT_SCHEMA = "vixana.stage2.native-fedora-recovery-result/3"

V3_DECISION = "AUTHORIZE_STAGE2_NATIVE_FEDORA_INACTIVE_INSTALLATION_3"
V3_PACKET_SHA256 = "7c295c1007b66ec2137261c92f3130824398e90d494422e92956bdfcac804997"
V3_SOURCE_COMMIT = "fc77b3550ec82eff364edbbda074311ea5fd9a75"
V3_MANIFEST_SHA256 = "d34f7695292f8a204cbca678d1c1ecb4f970ba7ffc87ad3b901056dc8ab4a5f9"
V3_RUNTIME_ARCHIVE_SHA256 = "0e3afadb53502a25ee1bf0e98d376281427f094bd7144880e476b75916264d11"
V3_POLICY_PACKAGE_SHA256 = "4749c416865cf596b51ebdf2c3e5f6bf26c6929307a96e2fb9f8804851a2a012"
BLOCKED_EVIDENCE_ZIP_SHA256 = "278fa087d27d83d3f700c36066da92038f1a4e360dee791c002e92aac2dfa8bd"
PARTIAL_EVIDENCE_SHA256 = "deeafe9927148343ec0e39925c80cd93bf989504c18cf58269c6ad9dae89cbb6"
OLD_POLICY_TE_SHA256 = "8e6e9bfa4a019c29ebfcba329b9810901b0bf81f58ed46888c3d67be16afddca"
OLD_POLICY_FC_SHA256 = "6aaba9846dd830204a88da4fb2f231616a18eb20a5b4d2ff97abbf90503c4b65"
OLD_POLICY_CIL_SHA256 = "f4e4196bd1daff458a6a9d5c8136a64b57bd5b1b7f1d69702d746c745bb10d79"
OLD_TMPFILES_SHA256 = "b0d08f4d8fcbacaf7e8f443c4bfd9ac7658be2b131f5f90f2742223520c066a4"

_HEX40 = re.compile(r"[0-9a-f]{40}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_OBJECT_TYPES = (
    "vixana_stage2_release_t",
    "vixana_stage2_config_t",
    "vixana_stage2_journal_t",
    "vixana_stage2_runtime_t",
    "vixana_stage2_supervisor_inbox_t",
    "vixana_stage2_worker_parent_t",
    "vixana_stage2_worker_input_t",
    "vixana_stage2_worker_output_t",
)
_STANDARD_FILE_ATTRIBUTES = (
    "file_type", "non_auth_file_type", "non_security_file_type")
_POLICY_DESTINATIONS = {
    "te": "/opt/vixana-stage2/release/policy/vixana_stage2.te",
    "fc": "/opt/vixana-stage2/release/policy/vixana_stage2.fc",
    "pp": "/opt/vixana-stage2/release/policy/vixana_stage2.pp",
}
_TMPFILES_SOURCE = "deploy/tmpfiles/vixana-stage2-broker.conf"
_TMPFILES_DESTINATION = "/etc/tmpfiles.d/vixana-stage2-broker.conf"
_TMPFILES_REPAIR_PATHS = (
    "/var/lib/vixana-stage2",
    "/var/lib/vixana-stage2/runs",
)
_RELABEL_ROOTS = (
    "/opt/vixana-stage2",
    "/etc/vixana-stage2",
    "/run/vixana-stage2",
    "/var/lib/vixana-stage2",
    "/etc/systemd/system/vixana-stage2-broker.service",
    "/etc/systemd/system/vixana-stage2-broker.socket",
    "/etc/systemd/system/vixana-stage2.slice",
    "/etc/tmpfiles.d/vixana-stage2-broker.conf",
)
_FORBIDDEN_PATHS = (
    "/etc/vixana-stage2/supervisor-ed25519.pub",
    "/run/vixana-stage2/broker.sock",
    "/var/lib/vixana-stage2/runs/broker.jsonl",
    "/var/lib/vixana-stage2/runs/broker.commit.json",
)
_UNITS = (
    "vixana-stage2-broker.service",
    "vixana-stage2-broker.socket",
)
_VOLATILE_RUNTIME_ROOT = "/run/vixana-stage2"
_RECOVERY_SOURCE_PATHS = (
    "deploy/selinux/vixana_stage2.te",
    "deploy/selinux/vixana_stage2.fc",
    _TMPFILES_SOURCE,
    "tests/v6/test_stage2_native_fedora.py",
    "tests/v6/test_stage2_native_recovery.py",
    "tools/release_engineering/stage2_native_recovery.py",
    "tools/release_engineering/stage2_native_fedora.py",
    "docs/engineering/recovery/"
    "STAGE2_NATIVE_SELINUX_RECOVERY_AND_PRIORITY_A_HANDOFF.md",
)
_PERMITTED_OPERATIONS = (
    "replace priority-400 vixana_stage2 module with exact corrected PP",
    "replace only the installed TE and PP policy evidence with corrected bytes",
    "leave the byte-identical FC evidence in place",
    "restore default SELinux contexts only on existing members of the eight exact Vixana roots after corrected policy activation",
    "replace only the installed Vixana tmpfiles configuration with exact corrected bytes",
    "apply only the exact corrected Vixana tmpfiles configuration to recreate /run/vixana-stage2 and repair the two authorized traversal directories and ACL masks",
    "perform read-only identity, byte, metadata, ACL, dependency, label, AVC and unit verification",
)
_STILL_PROHIBITED = (
    "account or group creation, deletion or modification",
    "release-runtime, dependency, application configuration or unit reinstallation",
    "service or socket enablement or start",
    "supervisor public or private key creation or installation",
    "protected journal, anchor, socket, worker, coordinator, dataset, token or fit operation",
    "R31 repetition, VM operation or remote push",
)
_STOP_CONDITIONS = (
    "SELinux remains Enforcing",
    "any installed-byte, identity, dependency, or metadata/ACL drift other than the two exact reboot-repair paths",
    "/run/vixana-stage2 is neither absent nor exact root:vixana-stage2-read mode 0750",
    "any active or enabled Vixana unit or Vixana process",
    "any forbidden path present",
    "any substituted policy byte or unexpected active module semantics",
    "any tmpfiles byte other than the exact V3 or corrected contract, or corrected tmpfiles staged before corrected policy activation",
    "any new AVC denial during recovery",
)


@dataclass(frozen=True)
class RecoveryAuthority:
    raw_sha256: str
    decision: str
    packet: dict[str, Any]


class RecoveryBackend(Protocol):
    """Narrow mutation seam used by both the real and disposable backends."""

    def observe(self, authority: RecoveryAuthority) -> dict[str, Any]: ...

    def install_policy(self, package: Path) -> None: ...

    def active_policy_cil_sha256(self) -> str: ...

    def install_policy_source(self, source: Path, destination: str, mode: str) -> None: ...

    def restore_labels(self, paths: tuple[str, ...]) -> None: ...

    def install_tmpfiles_source(self, source: Path) -> None: ...

    def reconcile_tmpfiles(self) -> None: ...

    def new_avc_denials(self) -> list[str]: ...


def _bounded_regular_bytes(
        path: Path, limit: int = MAX_PACKET_BYTES, *,
        allow_empty: bool = False) -> bytes:
    path = Path(path)
    info = path.stat(follow_symlinks=False)
    minimum = 0 if allow_empty else 1
    if (path.is_symlink() or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or not minimum <= info.st_size <= limit):
        raise PermissionError("bounded regular single-link input required")
    raw = path.read_bytes()
    if len(raw) != info.st_size:
        raise PermissionError("input changed during read")
    return raw


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _observable_label_rows(
        rows: list[dict[str, Any]], runtime_directory_state: str
        ) -> tuple[dict[str, Any], ...]:
    """Exclude only the explicitly accepted absent volatile runtime root."""
    return tuple(
        row for row in rows
        if not (runtime_directory_state == "ABSENT"
                and row.get("path") == _VOLATILE_RUNTIME_ROOT))


def _git(repo: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments], cwd=repo, capture_output=True, text=True,
        timeout=30, check=False)
    if result.returncode != 0:
        raise PermissionError("recovery source Git identity failed")
    return result.stdout.strip()


def _committed_identity(repo: Path, relative: str, commit: str) -> dict[str, Any]:
    line = _git(repo, "ls-tree", commit, "--", relative)
    if "\t" not in line or "\n" in line:
        raise PermissionError("missing committed recovery source: " + relative)
    identity, observed = line.split("\t", 1)
    fields = identity.split()
    if (observed != relative or len(fields) != 3 or fields[1] != "blob"
            or _HEX40.fullmatch(fields[2]) is None):
        raise PermissionError("invalid committed recovery source: " + relative)
    committed = subprocess.run(
        ["git", "cat-file", "blob", fields[2]], cwd=repo,
        capture_output=True, timeout=30, check=False)
    if committed.returncode != 0 or committed.stdout != (repo / relative).read_bytes():
        raise PermissionError("dirty recovery source: " + relative)
    return {
        "path": relative,
        "git_mode": fields[0],
        "git_blob": fields[2],
        "bytes": len(committed.stdout),
        "sha256": _sha(committed.stdout),
    }


def policy_cil_bytes(repo: Path) -> bytes:
    """Compile the TE to canonical CIL without installing or linking it."""
    with tempfile.TemporaryDirectory(prefix="vixana-stage2-recovery-cil-") as value:
        target = Path(value) / "vixana_stage2.cil"
        result = subprocess.run(
            ["checkmodule", "-C", "-M", "-m", "-o", str(target),
             str(Path(repo) / "deploy/selinux/vixana_stage2.te")],
            capture_output=True, text=True, timeout=30, check=False)
        if result.returncode != 0:
            raise PermissionError("offline SELinux CIL compilation failed")
        return target.read_bytes()


def validate_corrected_policy_semantics(te_raw: bytes, cil_raw: bytes) -> dict[str, Any]:
    """Prove the narrow attribute correction and reject direct relabel grants."""
    try:
        te = te_raw.decode("ascii")
        cil = cil_raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise PermissionError("ASCII SELinux source and CIL required") from exc
    for name in _OBJECT_TYPES:
        expected = (
            f"typeattribute {name} file_type, non_auth_file_type, "
            "non_security_file_type;")
        if expected not in te:
            raise PermissionError("missing standard file classification: " + name)
    for attribute in _STANDARD_FILE_ATTRIBUTES:
        rows = [line for line in cil.splitlines()
                if line.startswith(f"(typeattributeset {attribute} (")]
        if (len(rows) != 1
                or any(name not in rows[0] for name in _OBJECT_TYPES)):
            raise PermissionError("compiled attribute membership mismatch: " + attribute)
    forbidden = (
        "allow unconfined_t", "allow setfiles_t", "permissive ",
        "audit2allow", "typeattribute vixana_stage2_broker_t domain",
        "typeattribute vixana_stage2_worker_t domain",
    )
    if any(value in te for value in forbidden):
        raise PermissionError("policy introduces forbidden authority")
    return {
        "object_types": list(_OBJECT_TYPES),
        "added_attributes": list(_STANDARD_FILE_ATTRIBUTES),
        "direct_relabel_allow_added": False,
        "process_domain_attribute_added": False,
        "te_sha256": _sha(te_raw),
        "cil_sha256": _sha(cil_raw),
    }


def validate_tmpfiles_contract(raw: bytes) -> dict[str, Any]:
    """Validate the complete least-privilege, reboot-persistent contract."""
    try:
        lines = raw.decode("ascii").splitlines()
    except UnicodeDecodeError as exc:
        raise PermissionError("ASCII tmpfiles contract required") from exc
    expected = [
        "d /etc/vixana-stage2 0700 root root -",
        "d /run/vixana-stage2 0750 root vixana-stage2-read -",
        "d /var/lib/vixana-stage2 0710 root root -",
        "d /var/lib/vixana-stage2/runs 0710 root root -",
        "d /var/lib/vixana-stage2/supervisor 0750 root vixana-stage2-read -",
        "d /var/lib/vixana-stage2/supervisor/inbox 0700 vixana-stage2-runtime vixana-stage2-read -",
        "a+ /var/lib/vixana-stage2 - - - - u:61001:--x,u:61002:--x,g::---,m::--x",
        "a+ /var/lib/vixana-stage2/runs - - - - u:61002:--x,g::---,m::--x",
    ]
    if lines != expected or not raw.endswith(b"\n"):
        raise PermissionError("unexpected tmpfiles contract")
    return {
        "sha256": _sha(raw),
        "volatile_runtime_root": _VOLATILE_RUNTIME_ROOT,
        "repair_paths": list(_TMPFILES_REPAIR_PATHS),
        "directory_modes": {
            "/etc/vixana-stage2": "0700",
            "/run/vixana-stage2": "0750",
            "/var/lib/vixana-stage2": "0710",
            "/var/lib/vixana-stage2/runs": "0710",
            "/var/lib/vixana-stage2/supervisor": "0750",
            "/var/lib/vixana-stage2/supervisor/inbox": "0700",
        },
        "acl_masks": {
            "/var/lib/vixana-stage2": "--x",
            "/var/lib/vixana-stage2/runs": "--x",
        },
    }


def build_recovery_proposal(
        repo: Path, *, partial_evidence_raw: bytes,
        blocked_evidence_zip_raw: bytes) -> dict[str, Any]:
    """Build the inert recovery proposal from a clean committed source tree."""
    repo = Path(repo).resolve()
    if (_sha(partial_evidence_raw) != PARTIAL_EVIDENCE_SHA256
            or _sha(blocked_evidence_zip_raw) != BLOCKED_EVIDENCE_ZIP_SHA256):
        raise PermissionError("historical partial-install evidence mismatch")
    partial = json.loads(partial_evidence_raw)
    if (partial.get("status")
            != "BLOCKED_SELINUX_RELABEL_GATE__PARTIAL_INACTIVE_INSTALLATION"
            or partial.get("packet_sha256") != V3_PACKET_SHA256
            or partial.get("manifest_sha256") != V3_MANIFEST_SHA256
            or partial.get("source_commit") != V3_SOURCE_COMMIT
            or partial.get("physical_fit_authority") != 0):
        raise PermissionError("unexpected partial-install evidence")
    commit = _git(repo, "rev-parse", "HEAD^{commit}")
    tree = _git(repo, "show", "-s", "--format=%T", commit)
    if _HEX40.fullmatch(commit) is None or _HEX40.fullmatch(tree) is None:
        raise PermissionError("recovery Git identity malformed")
    sources = [
        _committed_identity(repo, path, commit)
        for path in _RECOVERY_SOURCE_PATHS]
    te_raw = (repo / "deploy/selinux/vixana_stage2.te").read_bytes()
    fc_raw = (repo / "deploy/selinux/vixana_stage2.fc").read_bytes()
    tmpfiles_raw = (repo / _TMPFILES_SOURCE).read_bytes()
    package = compile_native_selinux_package(repo)
    cil = policy_cil_bytes(repo)
    semantics = validate_corrected_policy_semantics(te_raw, cil)
    tmpfiles_semantics = validate_tmpfiles_contract(tmpfiles_raw)
    if _sha(fc_raw) != OLD_POLICY_FC_SHA256:
        raise PermissionError("file-context source changed outside the correction")
    return {
        "schema": RECOVERY_PACKET_SCHEMA,
        "status": "OWNER_AUTHORIZATION_REQUIRED",
        "decision_requested": RECOVERY_DECISION,
        "architecture_id": "VIXANA_V6_STAGE2_NATIVE_FEDORA_1",
        "corrected_source": {
            "commit": commit,
            "tree": tree,
            "members": sources,
        },
        "prior_v3_authority": {
            "decision": V3_DECISION,
            "packet_sha256": V3_PACKET_SHA256,
            "source_commit": V3_SOURCE_COMMIT,
            "manifest_sha256": V3_MANIFEST_SHA256,
            "runtime_archive_sha256": V3_RUNTIME_ARCHIVE_SHA256,
            "installed_policy_package_sha256": V3_POLICY_PACKAGE_SHA256,
        },
        "partial_installation_evidence": {
            "raw_sha256": PARTIAL_EVIDENCE_SHA256,
            "blocked_zip_sha256": BLOCKED_EVIDENCE_ZIP_SHA256,
            "status": partial["status"],
            "installed_file_count": len(partial["installed_files"]),
            "label_mismatch_count": len(partial["label_mismatches"]),
        },
        "corrected_policy": {
            "te_sha256": _sha(te_raw),
            "fc_sha256": _sha(fc_raw),
            "pp_sha256": _sha(package),
            "pp_bytes": len(package),
            "cil_sha256": _sha(cil),
            "old_te_sha256": OLD_POLICY_TE_SHA256,
            "old_fc_sha256": OLD_POLICY_FC_SHA256,
            "old_pp_sha256": V3_POLICY_PACKAGE_SHA256,
            "old_cil_sha256": OLD_POLICY_CIL_SHA256,
            "semantic_delta": semantics,
        },
        "tmpfiles_contract": {
            "source": _TMPFILES_SOURCE,
            "destination": _TMPFILES_DESTINATION,
            "old_sha256": OLD_TMPFILES_SHA256,
            "corrected_sha256": _sha(tmpfiles_raw),
            "semantic_contract": tmpfiles_semantics,
        },
        "permitted_operations": list(_PERMITTED_OPERATIONS),
        "policy_destinations": dict(_POLICY_DESTINATIONS),
        "relabel_roots": list(_RELABEL_ROOTS),
        "expected_object_types": list(_OBJECT_TYPES),
        "forbidden_paths": list(_FORBIDDEN_PATHS),
        "units": list(_UNITS),
        "still_prohibited": list(_STILL_PROHIBITED),
        "required_stop_conditions": list(_STOP_CONDITIONS),
        "post_recovery_status": (
            "INACTIVE_INSTALLATION_RECOVERED__PRIORITY_A_NOT_AUTHORIZED"),
        "current_authorization": {
            "privileged_recovery": False,
            "activation": False,
            "protected_operation": False,
            "worker_execution": False,
            "token_or_physical_fit": False,
        },
        "physical_fit_authority": 0,
    }


def recovery_proposal_bytes(value: dict[str, Any]) -> bytes:
    if (type(value) is not dict or value.get("schema") != RECOVERY_PACKET_SCHEMA
            or value.get("status") != "OWNER_AUTHORIZATION_REQUIRED"
            or value.get("decision_requested") != RECOVERY_DECISION
            or value.get("physical_fit_authority") != 0
            or any(value.get("current_authorization", {}).values())):
        raise PermissionError("inert recovery proposal required")
    return canonical_bytes(value) + b"\n"


def load_recovery_authority(
        *, packet_path: Path, trusted_raw_sha256: str,
        trusted_decision: str) -> RecoveryAuthority:
    if (_HEX64.fullmatch(trusted_raw_sha256 or "") is None
            or trusted_decision != RECOVERY_DECISION):
        raise PermissionError("exact external recovery trust root required")
    raw = _bounded_regular_bytes(packet_path)
    if _sha(raw) != trusted_raw_sha256:
        raise PermissionError("recovery packet trust-root mismatch")
    try:
        packet = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("recovery packet is not JSON") from exc
    if recovery_proposal_bytes(packet) != raw:
        raise PermissionError("canonical recovery packet required")
    expected_fields = {
        "schema", "status", "decision_requested", "architecture_id",
        "corrected_source", "prior_v3_authority",
        "partial_installation_evidence", "corrected_policy", "tmpfiles_contract",
        "permitted_operations", "policy_destinations", "relabel_roots",
        "expected_object_types", "forbidden_paths", "units",
        "still_prohibited", "required_stop_conditions",
        "post_recovery_status", "current_authorization",
        "physical_fit_authority",
    }
    policy = packet.get("corrected_policy", {})
    source = packet.get("corrected_source", {})
    source_rows = source.get("members") if type(source) is dict else None
    prior = packet.get("prior_v3_authority", {})
    partial = packet.get("partial_installation_evidence", {})
    semantic = policy.get("semantic_delta", {}) if type(policy) is dict else {}
    tmpfiles = packet.get("tmpfiles_contract", {})
    row_fields = {"path", "git_mode", "git_blob", "bytes", "sha256"}
    if (set(packet) != expected_fields
            or packet.get("decision_requested") != trusted_decision
            or type(source) is not dict
            or set(source) != {"commit", "tree", "members"}
            or _HEX40.fullmatch(source.get("commit", "")) is None
            or _HEX40.fullmatch(source.get("tree", "")) is None
            or type(source_rows) is not list
            or [row.get("path") for row in source_rows
                if type(row) is dict] != list(_RECOVERY_SOURCE_PATHS)
            or any(type(row) is not dict or set(row) != row_fields
                   or row.get("git_mode") not in {"100644", "100755"}
                   or _HEX40.fullmatch(row.get("git_blob", "")) is None
                   or type(row.get("bytes")) is not int or row["bytes"] <= 0
                   or _HEX64.fullmatch(row.get("sha256", "")) is None
                   for row in source_rows)
            or prior != {
                "decision": V3_DECISION,
                "packet_sha256": V3_PACKET_SHA256,
                "source_commit": V3_SOURCE_COMMIT,
                "manifest_sha256": V3_MANIFEST_SHA256,
                "runtime_archive_sha256": V3_RUNTIME_ARCHIVE_SHA256,
                "installed_policy_package_sha256": V3_POLICY_PACKAGE_SHA256,
            }
            or partial != {
                "raw_sha256": PARTIAL_EVIDENCE_SHA256,
                "blocked_zip_sha256": BLOCKED_EVIDENCE_ZIP_SHA256,
                "status": "BLOCKED_SELINUX_RELABEL_GATE__PARTIAL_INACTIVE_INSTALLATION",
                "installed_file_count": 31,
                "label_mismatch_count": 38,
            }
            or packet.get("policy_destinations") != _POLICY_DESTINATIONS
            or packet.get("relabel_roots") != list(_RELABEL_ROOTS)
            or packet.get("expected_object_types") != list(_OBJECT_TYPES)
            or packet.get("forbidden_paths") != list(_FORBIDDEN_PATHS)
            or packet.get("units") != list(_UNITS)
            or packet.get("permitted_operations") != list(_PERMITTED_OPERATIONS)
            or packet.get("still_prohibited") != list(_STILL_PROHIBITED)
            or packet.get("required_stop_conditions") != list(_STOP_CONDITIONS)
            or policy.get("old_pp_sha256") != V3_POLICY_PACKAGE_SHA256
            or policy.get("old_cil_sha256") != OLD_POLICY_CIL_SHA256
            or any(_HEX64.fullmatch(policy.get(name, "")) is None for name in (
                "te_sha256", "fc_sha256", "pp_sha256", "cil_sha256"))
            or policy.get("fc_sha256") != OLD_POLICY_FC_SHA256
            or type(policy.get("pp_bytes")) is not int
            or not 0 < policy["pp_bytes"] <= MAX_PACKET_BYTES
            or semantic != {
                "object_types": list(_OBJECT_TYPES),
                "added_attributes": list(_STANDARD_FILE_ATTRIBUTES),
                "direct_relabel_allow_added": False,
                "process_domain_attribute_added": False,
                "te_sha256": policy.get("te_sha256"),
                "cil_sha256": policy.get("cil_sha256"),
            }
            or type(tmpfiles) is not dict
            or tmpfiles.get("source") != _TMPFILES_SOURCE
            or tmpfiles.get("destination") != _TMPFILES_DESTINATION
            or tmpfiles.get("old_sha256") != OLD_TMPFILES_SHA256
            or _HEX64.fullmatch(tmpfiles.get("corrected_sha256", "")) is None
            or tmpfiles.get("semantic_contract") != validate_tmpfiles_contract(
                (Path(__file__).resolve().parents[2] / _TMPFILES_SOURCE).read_bytes())
            or tmpfiles.get("corrected_sha256")
            != tmpfiles.get("semantic_contract", {}).get("sha256")
            or packet.get("post_recovery_status")
            != "INACTIVE_INSTALLATION_RECOVERED__PRIORITY_A_NOT_AUTHORIZED"):
        raise PermissionError("recovery packet contract mismatch")
    return RecoveryAuthority(trusted_raw_sha256, trusted_decision, packet)


def validate_recovery_inputs(
        authority: RecoveryAuthority, *, repo: Path, partial_evidence_raw: bytes,
        blocked_evidence_zip_raw: bytes, policy_package_raw: bytes) -> None:
    if type(authority) is not RecoveryAuthority:
        raise TypeError("external recovery authority required")
    packet = authority.packet
    source = packet["corrected_source"]
    if (_git(Path(repo), "rev-parse", "HEAD^{commit}") != source["commit"]
            or _git(Path(repo), "show", "-s", "--format=%T", source["commit"])
            != source["tree"]):
        raise PermissionError("recovery source identity mismatch")
    for row in source["members"]:
        if _committed_identity(Path(repo), row["path"], source["commit"]) != row:
            raise PermissionError("recovery source member mismatch")
    if (_sha(partial_evidence_raw) != PARTIAL_EVIDENCE_SHA256
            or _sha(blocked_evidence_zip_raw) != BLOCKED_EVIDENCE_ZIP_SHA256
            or _sha(policy_package_raw) != packet["corrected_policy"]["pp_sha256"]
            or len(policy_package_raw) != packet["corrected_policy"]["pp_bytes"]):
        raise PermissionError("recovery input identity mismatch")
    compiled = compile_native_selinux_package(Path(repo))
    if compiled != policy_package_raw:
        raise PermissionError("policy package is not reproducible from source")
    cil = policy_cil_bytes(Path(repo))
    if _sha(cil) != packet["corrected_policy"]["cil_sha256"]:
        raise PermissionError("policy CIL identity mismatch")
    validate_corrected_policy_semantics(
        (Path(repo) / "deploy/selinux/vixana_stage2.te").read_bytes(), cil)
    tmpfiles_raw = (Path(repo) / _TMPFILES_SOURCE).read_bytes()
    if _sha(tmpfiles_raw) != packet["tmpfiles_contract"]["corrected_sha256"]:
        raise PermissionError("tmpfiles source identity mismatch")
    validate_tmpfiles_contract(tmpfiles_raw)


def validate_recovery_observation(
        authority: RecoveryAuthority, observation: dict[str, Any], *,
        final: bool) -> str:
    """Validate an observation and return its resumable state."""
    if type(observation) is not dict or observation.get("schema") != RECOVERY_OBSERVATION_SCHEMA:
        raise PermissionError("complete recovery observation required")
    required = {
        "schema", "selinux_mode", "identities_exact", "immutable_bytes_exact",
        "metadata_exact", "acls_exact", "dependencies_exact", "release_inventory_exact",
        "forbidden_paths_absent", "units_inactive", "units_not_enabled",
        "vixana_processes_absent", "active_policy_cil_sha256", "policy_file_sha256",
        "runtime_directory_state", "label_mismatch_count", "unexpected_labels",
        "new_avc_denials", "tmpfiles_file_sha256", "tmpfiles_repair_paths",
        "protected_journal_accessed", "physical_fit_authority",
    }
    if set(observation) != required:
        raise PermissionError("recovery observation fields missing or unexpected")
    if (observation["selinux_mode"] != "Enforcing"
            or observation["physical_fit_authority"] != 0
            or observation["protected_journal_accessed"] is not False
            or observation["runtime_directory_state"] not in {"ABSENT", "EXACT"}
            or type(observation["tmpfiles_repair_paths"]) is not list
            or observation["tmpfiles_repair_paths"]
            != sorted(set(observation["tmpfiles_repair_paths"]))
            or any(path not in _TMPFILES_REPAIR_PATHS
                   for path in observation["tmpfiles_repair_paths"])
            or any(observation[name] is not True for name in (
                "identities_exact", "immutable_bytes_exact", "metadata_exact",
                "acls_exact", "dependencies_exact", "release_inventory_exact",
                "forbidden_paths_absent", "units_inactive", "units_not_enabled",
                "vixana_processes_absent"))
            or observation["unexpected_labels"]
            or observation["new_avc_denials"]):
        raise PermissionError("recovery safety precondition failed")
    policy = authority.packet["corrected_policy"]
    tmpfiles = authority.packet["tmpfiles_contract"]
    active = observation["active_policy_cil_sha256"]
    files = observation["policy_file_sha256"]
    allowed_te = {policy["old_te_sha256"], policy["te_sha256"]}
    allowed_pp = {policy["old_pp_sha256"], policy["pp_sha256"]}
    if (active not in {policy["old_cil_sha256"], policy["cil_sha256"]}
            or set(files) != {"te", "fc", "pp"}
            or files["te"] not in allowed_te
            or files["fc"] != policy["fc_sha256"]
            or files["pp"] not in allowed_pp
            or type(observation["label_mismatch_count"]) is not int
            or observation["label_mismatch_count"] < 0):
        raise PermissionError("unauthorized policy or label state")
    if observation["tmpfiles_file_sha256"] not in {
            tmpfiles["old_sha256"], tmpfiles["corrected_sha256"]}:
        raise PermissionError("unauthorized tmpfiles state")
    if (active == policy["old_cil_sha256"]
            and observation["tmpfiles_file_sha256"] == tmpfiles["corrected_sha256"]):
        raise PermissionError("corrected tmpfiles staged before policy replacement")
    if final:
        if (active != policy["cil_sha256"]
                or files != {"te": policy["te_sha256"], "fc": policy["fc_sha256"],
                             "pp": policy["pp_sha256"]}
                or observation["runtime_directory_state"] != "EXACT"
                or observation["tmpfiles_file_sha256"] != tmpfiles["corrected_sha256"]
                or observation["tmpfiles_repair_paths"]
                or observation["label_mismatch_count"] != 0):
            raise PermissionError("recovery postcondition incomplete")
        return "RECOVERED_INACTIVE"
    if (active == policy["cil_sha256"]
            and files["te"] == policy["te_sha256"]
            and files["pp"] == policy["pp_sha256"]
            and observation["runtime_directory_state"] == "EXACT"
            and observation["tmpfiles_file_sha256"] == tmpfiles["corrected_sha256"]
            and not observation["tmpfiles_repair_paths"]
            and observation["label_mismatch_count"] == 0):
        return "RECOVERED_INACTIVE"
    if active == policy["old_cil_sha256"]:
        if (files["te"] != policy["old_te_sha256"]
                or files["pp"] != policy["old_pp_sha256"]):
            raise PermissionError("corrected source staged before policy replacement")
        return "V3_PARTIAL_POLICY_OLD"
    if files["te"] == policy["old_te_sha256"] or files["pp"] == policy["old_pp_sha256"]:
        return "POLICY_REPLACED_SOURCE_PENDING"
    if observation["label_mismatch_count"]:
        return "POLICY_AND_SOURCE_REPLACED_LABELS_PENDING"
    if observation["tmpfiles_file_sha256"] == tmpfiles["old_sha256"]:
        return "LABELS_REPAIRED_TMPFILES_PENDING"
    return "TMPFILES_REPLACED_RECONCILIATION_PENDING"


def execute_authorized_recovery(
        authority: RecoveryAuthority, *, backend: RecoveryBackend,
        policy_package: Path, policy_te: Path, policy_fc: Path,
        tmpfiles_source: Path) -> dict[str, Any]:
    """Run the exact resumable transition after external owner authorization."""
    before = backend.observe(authority)
    state_before = validate_recovery_observation(authority, before, final=False)
    if state_before != "RECOVERED_INACTIVE":
        policy = authority.packet["corrected_policy"]
        tmpfiles = authority.packet["tmpfiles_contract"]
        if before["active_policy_cil_sha256"] == policy["old_cil_sha256"]:
            backend.install_policy(policy_package)
        if backend.active_policy_cil_sha256() != policy["cil_sha256"]:
            raise PermissionError("corrected policy did not become active")
        if before["policy_file_sha256"]["te"] == policy["old_te_sha256"]:
            backend.install_policy_source(
                policy_te, _POLICY_DESTINATIONS["te"], "0644")
        # FC is byte-identical across V3 and the correction.  It is verified,
        # never rewritten.
        if before["policy_file_sha256"]["pp"] == policy["old_pp_sha256"]:
            backend.install_policy_source(
                policy_package, _POLICY_DESTINATIONS["pp"], "0444")
        if before["label_mismatch_count"]:
            backend.restore_labels(_RELABEL_ROOTS)
        current = backend.observe(authority)
        validate_recovery_observation(authority, current, final=False)
        if current["label_mismatch_count"]:
            raise PermissionError("SELinux label correction incomplete")
        if current["tmpfiles_file_sha256"] == tmpfiles["old_sha256"]:
            backend.install_tmpfiles_source(tmpfiles_source)
        current = backend.observe(authority)
        validate_recovery_observation(authority, current, final=False)
        if (current["runtime_directory_state"] == "ABSENT"
                or current["tmpfiles_repair_paths"]):
            backend.reconcile_tmpfiles()
    denials = backend.new_avc_denials()
    if denials:
        raise PermissionError("new AVC denial observed during recovery")
    after = backend.observe(authority)
    state_after = validate_recovery_observation(authority, after, final=True)
    return {
        "schema": RECOVERY_RESULT_SCHEMA,
        "status": authority.packet["post_recovery_status"],
        "authorization_packet_sha256": authority.raw_sha256,
        "state_before": state_before,
        "state_after": state_after,
        "operations_skipped_as_already_complete": state_before == "RECOVERED_INACTIVE",
        "service_started": False,
        "socket_started": False,
        "protected_journal_accessed": False,
        "worker_launched": False,
        "physical_fit_authority": 0,
    }


def _run(arguments: list[str], *, timeout: int = 180) -> str:
    result = subprocess.run(
        arguments, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        raise PermissionError(
            "recovery command failed: " + arguments[0] + ": " + result.stderr.strip())
    return result.stdout


class FedoraRecoveryBackend:
    """Real backend; intended only for a separately authorized root execution."""

    def __init__(self, partial_evidence_raw: bytes):
        if os.geteuid() != 0:
            raise PermissionError("root execution required for recovery")
        if _sha(partial_evidence_raw) != PARTIAL_EVIDENCE_SHA256:
            raise PermissionError("partial-install baseline mismatch")
        self.baseline = json.loads(partial_evidence_raw)
        self._audit_start = (
            _run(["date", "+%m/%d/%Y"]).strip(),
            _run(["date", "+%H:%M:%S"]).strip(),
        )

    @staticmethod
    def _file_digest(path: str) -> str:
        # Committed Python package initializers may legitimately be empty.
        # Packet, policy, and evidence inputs retain the non-empty default.
        return _sha(_bounded_regular_bytes(
            Path(path), 64 * 1024 * 1024, allow_empty=True))

    @staticmethod
    def _active_cil() -> bytes:
        with tempfile.TemporaryDirectory(prefix="vixana-stage2-active-module-") as value:
            result = subprocess.run(
                ["semodule", "-X", "400", "-c", "-E", "vixana_stage2"],
                cwd=value, capture_output=True, text=True, timeout=60, check=False)
            if result.returncode != 0:
                raise PermissionError("cannot extract active Vixana module")
            stored = Path(value) / "vixana_stage2.cil"
            raw = stored.read_bytes()
            try:
                raw = bz2.decompress(raw)
            except OSError:
                pass
            return b"".join(
                line for line in raw.splitlines(keepends=True)
                if not line.startswith(b"(filecon "))

    def observe(self, authority: RecoveryAuthority) -> dict[str, Any]:
        policy = authority.packet["corrected_policy"]
        baseline_files = {row["path"]: row for row in self.baseline["installed_files"]}
        mutable = {*_POLICY_DESTINATIONS.values(), _TMPFILES_DESTINATION}
        immutable_exact = True
        metadata_exact = True
        tmpfiles_repair_paths: set[str] = set()
        runtime_directory_state = "ABSENT"
        expected_release_files = set()
        for path, row in baseline_files.items():
            target = Path(path)
            info = target.stat(follow_symlinks=False)
            if (target.is_symlink() or not stat.S_ISREG(info.st_mode)
                    or info.st_nlink != 1 or info.st_uid != row["uid"]
                    or info.st_gid != row["gid"]
                    or f"{stat.S_IMODE(info.st_mode):04o}" != row["mode"]):
                metadata_exact = False
            digest = self._file_digest(path)
            if path not in mutable and digest != row["sha256"]:
                immutable_exact = False
            if path.startswith("/opt/vixana-stage2/release/"):
                expected_release_files.add(path)
        for row in self.baseline["directories"]:
            target = Path(row["path"])
            if (row["path"] == _VOLATILE_RUNTIME_ROOT
                    and not target.exists() and not target.is_symlink()):
                continue
            info = target.stat(follow_symlinks=False)
            exact = (not target.is_symlink() and stat.S_ISDIR(info.st_mode)
                     and info.st_uid == row["uid"] and info.st_gid == row["gid"]
                     and f"{stat.S_IMODE(info.st_mode):04o}" == row["mode"])
            if not exact:
                repairable = (
                    row["path"] in _TMPFILES_REPAIR_PATHS
                    and not target.is_symlink() and stat.S_ISDIR(info.st_mode)
                    and info.st_uid == row["uid"] and info.st_gid == row["gid"]
                    and row["mode"] == "0710"
                    and stat.S_IMODE(info.st_mode) == 0o700)
                if repairable:
                    tmpfiles_repair_paths.add(row["path"])
                else:
                    metadata_exact = False
            if row["path"] == _VOLATILE_RUNTIME_ROOT and exact:
                runtime_directory_state = "EXACT"
        observed_release_files = {
            str(path) for path in Path("/opt/vixana-stage2/release").rglob("*")
            if path.is_file() and not path.is_symlink()}
        expected_release_dirs = {"/opt/vixana-stage2/release"}
        for value in expected_release_files:
            parent = Path(value).parent
            while str(parent).startswith("/opt/vixana-stage2/release"):
                expected_release_dirs.add(str(parent))
                parent = parent.parent
        observed_release_dirs = {
            str(path) for path in Path("/opt/vixana-stage2/release").rglob("*")
            if path.is_dir() and not path.is_symlink()}
        observed_release_dirs.add("/opt/vixana-stage2/release")
        release_inventory_exact = (
            observed_release_files == expected_release_files
            and observed_release_dirs == expected_release_dirs
            and not any(path.is_symlink()
                        for path in Path("/opt/vixana-stage2/release").rglob("*")))
        identities_exact = (
            pwd.getpwnam("vixana-stage2-runtime").pw_uid == 61001
            and pwd.getpwnam("vixana-stage2-worker").pw_uid == 61002
            and grp.getgrnam("vixana-stage2-read").gr_gid == 61001
            and grp.getgrnam("vixana-stage2-worker").gr_gid == 61002)
        expected_versions = self.baseline["dependency_versions"]
        names = tuple(sorted(expected_versions))
        probe = _run([
            "/opt/vixana-stage2/venv/bin/python", "-I", "-B", "-c",
            "import importlib.metadata as m,json;print(json.dumps({x:m.version(x) for x in "
            + repr(names) + "},sort_keys=True))"])
        dependencies_exact = json.loads(probe) == expected_versions
        dependencies_exact &= (
            _run(["/opt/vixana-stage2/venv/bin/python", "-m", "pip", "check"])
            .strip() == "No broken requirements found.")
        acl = _run(["getfacl", "-cpE", "/var/lib/vixana-stage2",
                    "/var/lib/vixana-stage2/runs",
                    "/var/lib/vixana-stage2/supervisor/inbox"])
        expected_acl = tuple(
            block.strip() for block in self.baseline["acl"].split("\n\n")
            if block.strip())
        observed_acl = tuple(
            block.strip() for block in acl.split("\n\n") if block.strip())
        acls_exact = len(expected_acl) == len(observed_acl) == 3
        for index, path in enumerate((*_TMPFILES_REPAIR_PATHS,
                                      "/var/lib/vixana-stage2/supervisor/inbox")):
            if not acls_exact:
                break
            if observed_acl[index] == expected_acl[index]:
                continue
            repairable_acl = (
                path in _TMPFILES_REPAIR_PATHS
                and observed_acl[index]
                == expected_acl[index].replace("mask::--x", "mask::---"))
            if repairable_acl:
                tmpfiles_repair_paths.add(path)
            else:
                acls_exact = False
        units_inactive = units_not_enabled = True
        for unit in _UNITS:
            values = dict(
                line.split("=", 1) for line in _run([
                    "systemctl", "show", unit, "-p", "ActiveState",
                    "-p", "SubState", "-p", "UnitFileState"]).splitlines()
                if "=" in line)
            units_inactive &= values.get("ActiveState") == "inactive"
            units_not_enabled &= values.get("UnitFileState") == "static"
        ps = _run(["ps", "-eo", "comm=,args="])
        process_absent = not any(
            "stage2_broker_service" in line or "vixana-stage2-worker" in line
            for line in ps.splitlines())
        mismatches = 0
        unexpected_labels = []
        for row in _observable_label_rows(
                self.baseline["label_mismatches"], runtime_directory_state):
            result = _run(["ls", "-Zd", row["path"]])
            actual = result.split()[0] if result.split() else ""
            actual_type = actual.split(":")[2] if actual.count(":") >= 2 else ""
            expected = row["expected_type"]
            old_type = row["actual"].split()[0].split(":")[2]
            if actual_type == old_type:
                mismatches += 1
            elif actual_type != expected:
                unexpected_labels.append({"path": row["path"], "type": actual_type})
        existing_roots = tuple(
            path for path in _RELABEL_ROOTS
            if Path(path).exists() and not Path(path).is_symlink())
        dry_run = _run(["restorecon", "-nRFv", *existing_roots], timeout=600)
        mismatches = max(mismatches, len([
            line for line in dry_run.splitlines() if line.strip()]))
        return {
            "schema": RECOVERY_OBSERVATION_SCHEMA,
            "selinux_mode": _run(["getenforce"]).strip(),
            "identities_exact": identities_exact,
            "immutable_bytes_exact": immutable_exact,
            "metadata_exact": metadata_exact,
            "acls_exact": acls_exact,
            "dependencies_exact": dependencies_exact,
            "release_inventory_exact": release_inventory_exact,
            "forbidden_paths_absent": all(
                not Path(path).exists() and not Path(path).is_symlink()
                for path in _FORBIDDEN_PATHS),
            "units_inactive": units_inactive,
            "units_not_enabled": units_not_enabled,
            "vixana_processes_absent": process_absent,
            "runtime_directory_state": runtime_directory_state,
            "tmpfiles_file_sha256": self._file_digest(_TMPFILES_DESTINATION),
            "tmpfiles_repair_paths": sorted(tmpfiles_repair_paths),
            "active_policy_cil_sha256": _sha(self._active_cil()),
            "policy_file_sha256": {
                name: self._file_digest(path)
                for name, path in _POLICY_DESTINATIONS.items()},
            "label_mismatch_count": mismatches,
            "unexpected_labels": unexpected_labels,
            "new_avc_denials": [],
            "protected_journal_accessed": False,
            "physical_fit_authority": 0,
        }

    def install_policy(self, package: Path) -> None:
        _run(["semodule", "-X", "400", "-i", str(package)])

    def active_policy_cil_sha256(self) -> str:
        return _sha(self._active_cil())

    def install_policy_source(self, source: Path, destination: str, mode: str) -> None:
        if self._file_digest(destination) == self._file_digest(str(source)):
            return
        _run(["install", "-o", "root", "-g", "root", "-m", mode,
              str(source), destination])

    def restore_labels(self, paths: tuple[str, ...]) -> None:
        existing = tuple(
            path for path in paths
            if Path(path).exists() and not Path(path).is_symlink())
        if existing:
            _run(["restorecon", "-RF", *existing], timeout=600)

    def install_tmpfiles_source(self, source: Path) -> None:
        self.install_policy_source(source, _TMPFILES_DESTINATION, "0644")

    def reconcile_tmpfiles(self) -> None:
        _run(["systemd-tmpfiles", "--create", _TMPFILES_DESTINATION])

    def new_avc_denials(self) -> list[str]:
        result = subprocess.run(
            ["ausearch", "-m", "AVC,USER_AVC", "-ts", *self._audit_start],
            capture_output=True, text=True, timeout=60, check=False)
        if result.returncode not in {0, 1}:
            raise PermissionError("cannot verify recovery AVC boundary")
        return [line for line in result.stdout.splitlines()
                if "vixana_stage2" in line or "vixana-stage2" in line]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="stage2-native-selinux-recovery")
    parser.add_argument("--packet", required=True, type=Path)
    parser.add_argument("--trusted-packet-sha256", required=True)
    parser.add_argument("--decision", required=True)
    parser.add_argument("--partial-evidence", required=True, type=Path)
    parser.add_argument("--blocked-evidence-zip", required=True, type=Path)
    parser.add_argument("--policy-package", required=True, type=Path)
    parser.add_argument("--repo", default=Path.cwd(), type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    try:
        authority = load_recovery_authority(
            packet_path=args.packet,
            trusted_raw_sha256=args.trusted_packet_sha256,
            trusted_decision=args.decision)
        partial = _bounded_regular_bytes(args.partial_evidence)
        blocked = _bounded_regular_bytes(args.blocked_evidence_zip, 64 * 1024 * 1024)
        package = _bounded_regular_bytes(args.policy_package)
        validate_recovery_inputs(
            authority, repo=args.repo, partial_evidence_raw=partial,
            blocked_evidence_zip_raw=blocked, policy_package_raw=package)
        if not args.execute:
            result = {
                "status": "AUTHORIZED_RECOVERY_INPUTS_VERIFIED__NO_MUTATION",
                "authorization_packet_sha256": authority.raw_sha256,
                "privileged_recovery_performed": False,
                "physical_fit_authority": 0,
            }
        else:
            te_raw = _bounded_regular_bytes(
                args.repo / "deploy/selinux/vixana_stage2.te")
            fc_raw = _bounded_regular_bytes(
                args.repo / "deploy/selinux/vixana_stage2.fc")
            tmpfiles_raw = _bounded_regular_bytes(args.repo / _TMPFILES_SOURCE)
            policy = authority.packet["corrected_policy"]
            if (_sha(te_raw) != policy["te_sha256"]
                    or _sha(fc_raw) != policy["fc_sha256"]
                    or _sha(tmpfiles_raw)
                    != authority.packet["tmpfiles_contract"]["corrected_sha256"]):
                raise PermissionError("recovery source changed after validation")
            backend = FedoraRecoveryBackend(partial)
            with tempfile.TemporaryDirectory(
                    prefix="vixana-stage2-authorized-recovery-") as value:
                snapshot = Path(value)
                pp_path = snapshot / "vixana_stage2.pp"
                te_path = snapshot / "vixana_stage2.te"
                fc_path = snapshot / "vixana_stage2.fc"
                tmpfiles_path = snapshot / "vixana-stage2-broker.conf"
                for path, raw in (
                        (pp_path, package), (te_path, te_raw), (fc_path, fc_raw),
                        (tmpfiles_path, tmpfiles_raw)):
                    path.write_bytes(raw)
                    path.chmod(0o600)
                result = execute_authorized_recovery(
                    authority, backend=backend, policy_package=pp_path,
                    policy_te=te_path, policy_fc=fc_path,
                    tmpfiles_source=tmpfiles_path)
    except (OSError, PermissionError, TypeError, ValueError, subprocess.SubprocessError):
        return 2
    print(canonical_bytes(result).decode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
