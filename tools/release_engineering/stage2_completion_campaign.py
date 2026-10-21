"""Non-executing Stage 2 A–F completion and authorization contracts.

This host-side module prepares exact, independently scoped owner decisions.  It
cannot install files, create identities, load policy, activate services, access
datasets, launch protected processes, issue tokens, fit models, or issue the
independent Science decision.
"""
from __future__ import annotations

from dataclasses import dataclass
import grp
import hashlib
import importlib.metadata
import json
from pathlib import Path
import pwd
import re
import stat
import subprocess
import tempfile
from typing import Any, Iterable

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.recovery.controller_qualification import analyze
from .stage2_native_fedora import (
    NATIVE_DEPENDENCY_LOCK,
    NativeResourcePolicy,
    collect_native_host_observation,
    evaluate_native_resource_observation,
    native_owner_input_config,
    validate_selinux_policy_artifacts,
    verify_checked_in_native_artifacts,
)
from .stage2_native_installation import (
    NATIVE_INSTALL_AUTHORIZATION_SCHEMA,
    NATIVE_INSTALL_DECISION_V2,
    build_native_installation_manifest,
    build_native_runtime_archive,
    native_destination_plan,
    native_installation_manifest_bytes,
    observe_host_installation_tools,
    observe_native_dependency_runtime,
    verify_native_runtime_archive,
)
from .stage3_benchmark_readiness import proposed_b0_registry


COMPLETION_PACKET_SCHEMA = "vixana.stage2.native-a-to-f-authorization/1"
COMPLETION_STATUS_SCHEMA = "vixana.stage2.native-a-to-f-status/1"
MAX_PACKET_BYTES = 8 * 1024 * 1024
_HEX40 = re.compile(r"[0-9a-f]{40}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")

SECTION_ORDER = ("INSTALL", "A", "B", "C", "D", "E")
DECISIONS = {
    "INSTALL": NATIVE_INSTALL_DECISION_V2,
    "A": "AUTHORIZE_STAGE2_NATIVE_PRIORITY_A_BROKER_QUALIFICATION_1",
    "B": "AUTHORIZE_STAGE2_NATIVE_PRIORITY_B_WORKER_QUALIFICATION_1",
    "C": "AUTHORIZE_STAGE2_PRIORITY_C_OPENML_DATASET_ADMISSION_1",
    "D": "AUTHORIZE_STAGE2_NATIVE_PRIORITY_D_COORDINATOR_QUALIFICATION_1",
    "E": "AUTHORIZE_STAGE2_PRIORITY_E_B0_PHYSICAL_FIT_1",
}

SCOPE_SOURCE_PATHS = {
    "A": tuple(sorted((
        "tools/release_engineering/stage2_broker_adapter.py",
        "tools/release_engineering/stage2_broker_plan.py",
        "tools/release_engineering/stage2_broker_service.py",
        "tools/release_engineering/stage2_journal.py",
        "tools/release_engineering/stage2_protocol.py",
    ))),
    "B": tuple(sorted((
        "backend/automl/v6/cgroup_executor.py",
        "backend/automl/v6/stage2_execution_contract.py",
        "backend/automl/v6/stage2_native_supervisor.py",
        "backend/automl/v6/stage2_supervisor_gate.py",
        "backend/automl/v6/stage2_worker_child.py",
        "tools/release_engineering/stage2_collector_custody.py",
        "tools/release_engineering/stage2_resource_profile.py",
        "tools/release_engineering/stage2_terminal.py",
    ))),
    "C": tuple(sorted((
        "backend/automl/v6/stage2_governance/frozen.py",
        "backend/automl/v6/stage2_governance/lineage.py",
        "backend/automl/v6/stage2_governance/parser.py",
        "backend/automl/v6/stage2_governance/partition.py",
        "backend/automl/v6/stage2_governance/pipeline.py",
        "backend/automl/v6/stage2_governance/quarantine.py",
        "backend/automl/v6/stage2_governance/rights.py",
        "tools/release_engineering/stage2_evidence.py",
        "tools/release_engineering/stage3_benchmark_readiness.py",
    ))),
    "E": tuple(sorted((
        "backend/automl/v6/empirical_evidence.py",
        "backend/automl/v6/metric_contract.py",
        "backend/automl/v6/metric_registry.py",
        "backend/automl/v6/prediction_contracts.py",
        "tools/recovery/historical_replay.py",
    ))),
}


@dataclass(frozen=True)
class ScopedOwnerAuthorization:
    packet_sha256: str
    section_id: str
    decision: str
    source_commit: str
    section: dict[str, Any]


def _git(repo: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", *arguments], cwd=repo, capture_output=True, timeout=30,
        check=False)
    if result.returncode != 0:
        raise PermissionError("completion campaign Git identity failed")
    return result.stdout


def _source_rows(repo: Path, commit: str, paths: Iterable[str]) -> list[dict[str, Any]]:
    rows = []
    for value in paths:
        path = Path(value)
        if (path.is_absolute() or ".." in path.parts or path.as_posix() != value):
            raise PermissionError("safe source path required")
        line = _git(repo, "ls-tree", commit, "--", value).decode().rstrip("\n")
        if "\t" not in line or "\n" in line:
            raise PermissionError("missing or ambiguous campaign source")
        identity, observed = line.split("\t", 1)
        fields = identity.split(" ")
        if (len(fields) != 3 or observed != value or fields[1] != "blob"
                or fields[0] not in {"100644", "100755"}
                or _HEX40.fullmatch(fields[2]) is None):
            raise PermissionError("campaign source is not a committed regular blob")
        raw = _git(repo, "cat-file", "blob", fields[2])
        working = repo / path
        info = working.stat()
        if (working.is_symlink() or not stat.S_ISREG(info.st_mode)
                or working.read_bytes() != raw):
            raise PermissionError("uncommitted campaign source: " + value)
        rows.append({
            "path": value,
            "git_blob": fields[2],
            "git_mode": fields[0],
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    return rows


def _read_canonical_proposal(path: Path, expected_sha256: str) -> tuple[bytes, dict[str, Any]]:
    path = Path(path)
    info = path.stat()
    if (path.is_symlink() or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1 or not 0 < info.st_size <= MAX_PACKET_BYTES
            or _HEX64.fullmatch(expected_sha256 or "") is None):
        raise PermissionError("single-link bounded installation proposal required")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise PermissionError("installation proposal digest mismatch")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("installation proposal JSON invalid") from exc
    if (canonical_bytes(value) + b"\n" != raw
            or value.get("schema") != NATIVE_INSTALL_AUTHORIZATION_SCHEMA
            or value.get("status") != "OWNER_AUTHORIZATION_REQUIRED"
            or value.get("decision_requested") != NATIVE_INSTALL_DECISION_V2
            or value.get("physical_fit_authority") != 0
            or any(value.get("current_authorization", {}).values())):
        raise PermissionError("unapproved canonical installation proposal required")
    return raw, value


def _common_section(section_id: str, *, source: dict[str, Any], operations: list[str],
                    prerequisites: list[str], stop_conditions: list[str],
                    resource_budget: dict[str, Any]) -> dict[str, Any]:
    return {
        "section_id": section_id,
        "status": "OWNER_AUTHORIZATION_REQUIRED",
        "decision_requested": DECISIONS[section_id],
        "authorized": False,
        "source": source,
        "operations": operations,
        "prerequisites": prerequisites,
        "resource_budget": resource_budget,
        "stop_conditions": stop_conditions,
        "physical_fit_authority": 0,
    }


def build_completion_authorization_packet(
        repo: Path, *, installation_packet_path: Path,
        installation_packet_sha256: str) -> dict[str, Any]:
    """Build six independent proposals; this function grants no authority."""
    repo = Path(repo).resolve()
    commit = _git(repo, "rev-parse", "HEAD^{commit}").decode().strip()
    tree = _git(repo, "show", "-s", "--format=%T", commit).decode().strip()
    if _HEX40.fullmatch(commit) is None or _HEX40.fullmatch(tree) is None:
        raise PermissionError("campaign source identity malformed")
    installation_raw, installation = _read_canonical_proposal(
        installation_packet_path, installation_packet_sha256)
    coordinator = analyze(repo, commit)["coordinator_boundary"]
    if (coordinator["potential_eager_module_count"] != 32
            or not coordinator["static_only"]
            or not coordinator["reaches_modeling_search"]
            or not coordinator["reaches_modeling_executor"]):
        raise PermissionError("32-module coordinator boundary drift")
    coordinator_paths = []
    for module in coordinator["potential_eager_modules"]:
        base = repo.joinpath(*module.split("."))
        path = base / "__init__.py" if base.is_dir() else base.with_suffix(".py")
        coordinator_paths.append(path.relative_to(repo).as_posix())
    policy = NativeResourcePolicy().to_mapping()
    no_fit_budget = {
        "worker_memory_max_bytes": policy["worker_memory_max_bytes"],
        "aggregate_memory_max_bytes": policy["aggregate_memory_max_bytes"],
        "swap_max_bytes": policy["swap_max_bytes"],
        "cpu_quota": policy["cpu_quota"],
        "tasks_max": policy["tasks_max"],
        "protected_execution_limits_approved": False,
        "primitive_fits": 0,
    }
    tasks = [task.primitive() for task in proposed_b0_registry()]
    campaign_tool = _source_rows(
        repo, commit,
        ("tools/release_engineering/stage2_completion_campaign.py",))[0]
    common_source = {
        "commit": commit, "tree": tree, "campaign_tool": campaign_tool}
    sections = [
        _common_section("INSTALL", source={
            **common_source,
            "installation_packet_sha256": hashlib.sha256(installation_raw).hexdigest(),
            "installation_manifest_sha256": installation["source"]["manifest_sha256"],
            "runtime_archive_sha256": installation["source"]["runtime_archive_sha256"],
        }, operations=["exact packet-bound privileged inactive installation"],
        prerequisites=["external exact decision plus raw packet digest",
                       "collision-free identities and destinations",
                       "fresh host resource and tool measurements"],
        resource_budget={"protected_execution": False, "primitive_fits": 0},
        stop_conditions=["units disabled and inactive", "no broker or worker process",
                         "no protected journal or anchor"]),
        _common_section("A", source={**common_source,
            "members": _source_rows(repo, commit, SCOPE_SOURCE_PATHS["A"])},
        operations=["single bounded inert broker qualification",
                    "AF_UNIX peer and Ed25519 adversarial checks",
                    "durability, replay, restart and tamper checks"],
        prerequisites=["verified inactive installation", "separate exact A decision",
                       "fresh resource observation", "inert dispatch only"],
        resource_budget=dict(no_fit_budget),
        stop_conditions=["no worker launch", "no dataset access", "no fitting",
                         "retain complete success and failure receipts"]),
        _common_section("B", source={**common_source,
            "members": _source_rows(repo, commit, SCOPE_SOURCE_PATHS["B"])},
        operations=["single bounded inert worker/kernel/cgroup qualification",
                    "collector and terminal-evidence adversarial checks"],
        prerequisites=["accepted A qualification", "separate exact B decision",
                       "approved execution-time resource envelope"],
        resource_budget=dict(no_fit_budget),
        stop_conditions=["all descendants terminated", "cgroup cleanup verified",
                         "no dataset access or fitting"]),
        _common_section("C", source={**common_source,
            "members": _source_rows(repo, commit, SCOPE_SOURCE_PATHS["C"]),
            "prospective_tasks": tasks},
        operations=["acquire and admit only the three exact OpenML task identities",
                    "record rights, bytes, targets, official splits and row provenance"],
        prerequisites=["separate exact C decision", "source-specific rights review",
                       "protected partition and custody location approved"],
        resource_budget={"task_count": 3, "primitive_fits": 0,
                         "download_currently_authorized": False},
        stop_conditions=["no estimator execution", "no protected evaluation access",
                         "refuse any source/version/task mismatch"]),
        _common_section("D", source={**common_source,
            "coordinator_boundary": coordinator,
            "members": _source_rows(repo, commit, coordinator_paths)},
        operations=["single non-fitting 32-module coordinator qualification",
                    "authority, budget, refusal, receipt and recovery checks"],
        prerequisites=["accepted A and C", "separate exact D decision",
                       "no R31 gate repetition"],
        resource_budget=dict(no_fit_budget),
        stop_conditions=["no physical fit", "no protected holdout score",
                         "retain complete import and terminal receipts"]),
        _common_section("E", source={**common_source,
            "members": _source_rows(repo, commit, SCOPE_SOURCE_PATHS["E"]),
            "prospective_tasks": tasks,
            "metric_versions": ["metric/1.0", "metric/2.0"]},
        operations=["B0 authentic fold fits and OOF evidence only",
                    "independent score and numerical replay verification"],
        prerequisites=["accepted A through D", "separate exact E decision",
                       "admitted immutable dataset bytes and splits",
                       "authorized signing/token custody and legacy metric disposition"],
        resource_budget={**no_fit_budget, "primitive_fits_per_task_maximum": 24,
                         "task_count": 3, "campaign_primitive_fits_maximum": 72,
                         "primitive_fits": 0},
        stop_conditions=["maximum 24 primitive fits per task and 72 total",
                         "stop on identity, leakage, resource or receipt mismatch",
                         "no search-selected score used as independent holdout"]),
    ]
    packet = {
        "schema": COMPLETION_PACKET_SCHEMA,
        "status": "OWNER_AUTHORIZATION_REQUIRED",
        "source": common_source,
        "installation_proposal": {
            "schema": installation["schema"],
            "decision_requested": installation["decision_requested"],
            "raw_sha256": installation_packet_sha256,
            "authorized": False,
        },
        "sections": sections,
        "independent_science_exit": {
            "priority": "F",
            "status": "BLOCKED_PENDING_GENUINE_A_TO_E_RECEIPTS",
            "codex_may_accept": False,
            "required_decision": "INDEPENDENT_SCIENCE_ACCEPT_OR_REJECT_STAGE2_NATIVE_FEDORA",
        },
        "protected_operations_performed": False,
        "r29_source_modified": False,
        "r31_gates_repeated": False,
        "physical_fit_authority": 0,
    }
    verify_completion_authorization_packet(packet)
    return packet


def verify_completion_authorization_packet(value: dict[str, Any]) -> None:
    expected_fields = {
        "schema", "status", "source", "installation_proposal", "sections",
        "independent_science_exit", "protected_operations_performed",
        "r29_source_modified", "r31_gates_repeated", "physical_fit_authority",
    }
    if (type(value) is not dict or set(value) != expected_fields
            or value.get("schema") != COMPLETION_PACKET_SCHEMA
            or value.get("status") != "OWNER_AUTHORIZATION_REQUIRED"
            or value.get("physical_fit_authority") != 0
            or value.get("protected_operations_performed") is not False
            or value.get("r29_source_modified") is not False
            or value.get("r31_gates_repeated") is not False):
        raise PermissionError("non-authorizing Stage 2 completion packet required")
    source = value.get("source", {})
    sections = value.get("sections")
    campaign_tool = source.get("campaign_tool", {})
    if (set(source) != {"commit", "tree", "campaign_tool"}
            or _HEX40.fullmatch(source.get("commit", "")) is None
            or _HEX40.fullmatch(source.get("tree", "")) is None
            or campaign_tool.get("path")
            != "tools/release_engineering/stage2_completion_campaign.py"
            or _HEX40.fullmatch(campaign_tool.get("git_blob", "")) is None
            or _HEX64.fullmatch(campaign_tool.get("sha256", "")) is None
            or type(sections) is not list
            or [item.get("section_id") for item in sections
                if type(item) is dict] != list(SECTION_ORDER)):
        raise PermissionError("exact ordered Stage 2 authorization sections required")
    if len({item.get("decision_requested") for item in sections}) != len(SECTION_ORDER):
        raise PermissionError("independent section decisions required")
    installation = value.get("installation_proposal", {})
    if (set(installation) != {"schema", "decision_requested", "raw_sha256",
                             "authorized"}
            or installation.get("schema") != NATIVE_INSTALL_AUTHORIZATION_SCHEMA
            or installation.get("decision_requested") != NATIVE_INSTALL_DECISION_V2
            or _HEX64.fullmatch(installation.get("raw_sha256", "")) is None
            or installation.get("authorized") is not False):
        raise PermissionError("exact unapproved installation reference required")
    for item in sections:
        section_id = item["section_id"]
        if (set(item) != {"section_id", "status", "decision_requested",
                         "authorized", "source", "operations", "prerequisites",
                         "resource_budget", "stop_conditions",
                         "physical_fit_authority"}
                or item.get("decision_requested") != DECISIONS[section_id]
                or item.get("status") != "OWNER_AUTHORIZATION_REQUIRED"
                or item.get("authorized") is not False
                or item.get("physical_fit_authority") != 0
                or item.get("resource_budget", {}).get("primitive_fits") != 0
                or not item.get("prerequisites") or not item.get("stop_conditions")):
            raise PermissionError("unapproved exact section proposal required")
        section_source = item.get("source", {})
        if (section_source.get("commit") != source["commit"]
                or section_source.get("tree") != source["tree"]
                or section_source.get("campaign_tool") != campaign_tool):
            raise PermissionError("section source identity mismatch")
        for row in section_source.get("members", []):
            if (type(row) is not dict
                    or set(row) != {"path", "git_blob", "git_mode", "bytes", "sha256"}
                    or type(row["path"]) is not str or not row["path"]
                    or Path(row["path"]).is_absolute()
                    or ".." in Path(row["path"]).parts
                    or type(row["git_blob"]) is not str
                    or _HEX40.fullmatch(row["git_blob"]) is None
                    or row["git_mode"] not in {"100644", "100755"}
                    or type(row["bytes"]) is not int or row["bytes"] < 0
                    or type(row["sha256"]) is not str
                    or _HEX64.fullmatch(row["sha256"]) is None):
                raise PermissionError("malformed scoped source member")
    by_id = {item["section_id"]: item for item in sections}
    install_source = by_id["INSTALL"]["source"]
    if (install_source.get("installation_packet_sha256")
            != installation["raw_sha256"]
            or _HEX64.fullmatch(
                install_source.get("installation_manifest_sha256", "")) is None
            or _HEX64.fullmatch(
                install_source.get("runtime_archive_sha256", "")) is None):
        raise PermissionError("installation section reference mismatch")
    tasks = by_id["C"]["source"].get("prospective_tasks")
    if (type(tasks) is not list
            or [task.get("task_id") for task in tasks if type(task) is dict]
            != [168757, 7593, 362423]
            or any(task.get("admission_status") != "UNADMITTED"
                   or task.get("content_sha256") is not None for task in tasks)):
        raise PermissionError("exact unadmitted B0 task scope required")
    d_boundary = by_id["D"]["source"].get("coordinator_boundary", {})
    if (d_boundary.get("potential_eager_module_count") != 32
            or d_boundary.get("static_only") is not True):
        raise PermissionError("exact static coordinator boundary required")
    e_budget = by_id["E"]["resource_budget"]
    if (e_budget.get("primitive_fits_per_task_maximum") != 24
            or e_budget.get("campaign_primitive_fits_maximum") != 72
            or e_budget.get("protected_execution_limits_approved") is not False):
        raise PermissionError("unapproved exact E fit envelope required")
    science = value.get("independent_science_exit", {})
    if (set(science) != {"priority", "status", "codex_may_accept",
                        "required_decision"}
            or science.get("priority") != "F"
            or science.get("status") != "BLOCKED_PENDING_GENUINE_A_TO_E_RECEIPTS"
            or science.get("codex_may_accept") is not False):
        raise PermissionError("independent Science exit must remain blocked")


def completion_packet_bytes(value: dict[str, Any]) -> bytes:
    verify_completion_authorization_packet(value)
    return canonical_bytes(value) + b"\n"


def load_scoped_owner_authorization(
        *, packet_path: Path, trusted_packet_sha256: str,
        section_id: str, trusted_decision: str) -> ScopedOwnerAuthorization:
    if (section_id not in SECTION_ORDER or trusted_decision != DECISIONS[section_id]
            or _HEX64.fullmatch(trusted_packet_sha256 or "") is None):
        raise PermissionError("exact external scoped owner decision required")
    path = Path(packet_path)
    info = path.stat()
    if (path.is_symlink() or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1 or not 0 < info.st_size <= MAX_PACKET_BYTES):
        raise PermissionError("single-link bounded campaign packet required")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != trusted_packet_sha256:
        raise PermissionError("campaign packet external trust-root mismatch")
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("campaign packet JSON invalid") from exc
    if canonical_bytes(value) + b"\n" != raw:
        raise PermissionError("canonical campaign packet required")
    verify_completion_authorization_packet(value)
    section = next(item for item in value["sections"]
                   if item["section_id"] == section_id)
    return ScopedOwnerAuthorization(
        packet_sha256=trusted_packet_sha256,
        section_id=section_id,
        decision=trusted_decision,
        source_commit=value["source"]["commit"],
        section=section,
    )


def build_completion_status(packet: dict[str, Any]) -> dict[str, Any]:
    verify_completion_authorization_packet(packet)
    milestones = {
        "native_installation": "BLOCKED_OWNER_AUTHORIZATION",
        "A_broker": "PREPARED_NOT_AUTHORIZED",
        "B_worker": "PREPARED_NOT_AUTHORIZED",
        "C_dataset": "PREPARED_UNADMITTED_NOT_AUTHORIZED",
        "D_coordinator": "PREPARED_NOT_AUTHORIZED",
        "E_oof_replay": "PREPARED_ZERO_FIT_AUTHORITY",
        "F_science_exit": "BLOCKED_PENDING_GENUINE_A_TO_E_RECEIPTS",
    }
    value = {
        "schema": COMPLETION_STATUS_SCHEMA,
        "status": "SAFE_UNBLOCKED_WORK_COMPLETE__PROTECTED_MILESTONES_BLOCKED",
        "source": packet["source"],
        "authorization_packet_sha256": hashlib.sha256(
            completion_packet_bytes(packet)).hexdigest(),
        "milestones": milestones,
        "protected_operations": {
            "privileged_installation": False,
            "service_or_socket_activation": False,
            "protected_journal": False,
            "worker_or_coordinator": False,
            "dataset_acquisition": False,
            "token_action": False,
            "physical_fit": False,
            "independent_science_decision": False,
        },
        "physical_fit_authority": 0,
    }
    value["canonical_sha256"] = canonical_digest(value)
    return value


def collect_read_only_installation_preflight(
        repo: Path, *, installation_packet_path: Path,
        installation_packet_sha256: str,
        dependency_wheelhouse: Path | None = None) -> dict[str, Any]:
    """Inspect current host prerequisites without installing or authorizing."""
    repo = Path(repo).resolve()
    installation_raw, installation = _read_canonical_proposal(
        installation_packet_path, installation_packet_sha256)
    manifest = build_native_installation_manifest(repo)
    manifest_raw = native_installation_manifest_bytes(manifest)
    archive = build_native_runtime_archive(repo, manifest)
    archive_result = verify_native_runtime_archive(repo, manifest, archive)
    source = installation["source"]
    if (source["commit"] != manifest["git"]["commit"]
            or source["tree"] != manifest["git"]["tree"]
            or source["manifest_sha256"] != hashlib.sha256(manifest_raw).hexdigest()
            or source["runtime_archive_sha256"] != hashlib.sha256(archive).hexdigest()):
        raise PermissionError("installation proposal does not bind current exact release")

    config = native_owner_input_config()
    checked = verify_checked_in_native_artifacts(repo, config)
    selinux = validate_selinux_policy_artifacts(
        (repo / "deploy/selinux/vixana_stage2.te").read_bytes(),
        (repo / "deploy/selinux/vixana_stage2.fc").read_bytes())
    host = collect_native_host_observation()
    resource_input = {
        key: host[key] for key in (
            "mem_available_bytes", "swap_total_bytes", "root_available_bytes",
            "cpu_online", "cgroup_controllers")}
    resource = evaluate_native_resource_observation(
        NativeResourcePolicy(), resource_input)

    dependencies = []
    for line in (repo / NATIVE_DEPENDENCY_LOCK).read_text("utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        parts = value.split()
        requirement = parts[0]
        hashes = [part.removeprefix("--hash=sha256:") for part in parts[1:]
                  if part.startswith("--hash=sha256:")]
        if (requirement.count("==") != 1 or len(parts) != 1 + len(hashes)
                or not hashes or any(_HEX64.fullmatch(item) is None for item in hashes)):
            raise PermissionError("exact pinned dependency required")
        name, expected = requirement.split("==", 1)
        try:
            observed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            observed = None
        dependencies.append({
            "name": name, "expected_version": expected,
            "sha256": hashes,
            "observed_version": observed, "compatible": observed == expected,
        })

    identity_specs = (
        ("user", 61001, "vixana-stage2-runtime"),
        ("user", 61002, "vixana-stage2-worker"),
        ("group", 61001, "vixana-stage2-read"),
        ("group", 61002, "vixana-stage2-worker"),
    )
    identities = []
    for kind, numeric_id, expected_name in identity_specs:
        try:
            record = (pwd.getpwuid(numeric_id) if kind == "user"
                      else grp.getgrgid(numeric_id))
            observed_name = record.pw_name if kind == "user" else record.gr_name
        except KeyError:
            observed_name = None
        identities.append({
            "kind": kind, "numeric_id": numeric_id,
            "expected_name": expected_name, "observed_name": observed_name,
            "collision": observed_name not in (None, expected_name),
            "preexisting": observed_name is not None,
        })
    destinations = [{
        **item,
        "exists": Path(item["path"]).exists() or Path(item["path"]).is_symlink(),
    } for item in native_destination_plan()]
    collisions = [item for item in destinations if item["exists"]]
    identity_collisions = [item for item in identities if item["collision"]]
    dependencies_pass = bool(dependencies) and all(
        item["compatible"] for item in dependencies)
    dependency_environment = None
    if dependency_wheelhouse is not None:
        dependency_environment = verify_disposable_dependency_environment(
            repo, wheelhouse=dependency_wheelhouse)
        dependencies_pass = (
            dependency_environment["status"]
            == "PASS_DISPOSABLE_NON_PRIVILEGED_NOT_INSTALLED")
    return {
        "schema": "vixana.stage2.native-installation-read-only-preflight/1",
        "status": ("READY_EXCEPT_OWNER_AUTHORIZATION_AND_UNAPPROVED_RESOURCE_LIMITS"
                   if not collisions and not identity_collisions and dependencies_pass
                   and resource["status"]
                   == "MEASURED_PROPOSAL_GATES_PASS_OWNER_APPROVAL_REQUIRED"
                   else "PREFLIGHT_BLOCKED"),
        "source": manifest["git"],
        "installation_packet_sha256": hashlib.sha256(installation_raw).hexdigest(),
        "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        "runtime_archive": archive_result,
        "checked_in_deployment": checked,
        "selinux": selinux,
        "dependencies": dependencies,
        "disposable_dependency_environment": dependency_environment,
        "host_observation": host,
        "resource_evaluation": resource,
        "host_installation_tools": observe_host_installation_tools(),
        "identity_checks": identities,
        "destination_checks": destinations,
        "identity_collision_count": len(identity_collisions),
        "destination_collision_count": len(collisions),
        "architecture": {
            "decision": config.architecture_decision,
            "id": config.architecture_id,
            "target": "Fedora 44 native systemd/cgroup-v2/SELinux",
            "vm_isolation_guarantees_retained": False,
            "same_host_root_or_kernel_compromise_is_out_of_scope": True,
        },
        "owner_authorization_observed": False,
        "protected_execution_limits_approved": False,
        "privileged_operations_performed": False,
        "physical_fit_authority": 0,
    }


def verify_disposable_dependency_environment(
        repo: Path, *, wheelhouse: Path) -> dict[str, Any]:
    """Install the exact wheel set in a disposable non-privileged CPython 3.12 venv."""
    repo = Path(repo).resolve()
    wheelhouse = Path(wheelhouse).resolve()
    runtime = observe_native_dependency_runtime(repo)
    try:
        manifest = json.loads(
            (repo / runtime["wheel_manifest_path"]).read_bytes())
    except (ValueError, UnicodeError) as exc:
        raise PermissionError("dependency wheel manifest malformed") from exc
    expected = manifest["wheels"]
    observed_paths = sorted(wheelhouse.iterdir()) if wheelhouse.is_dir() else []
    if (len(observed_paths) != len(expected)
            or any(path.is_symlink() or not path.is_file() for path in observed_paths)
            or {path.name for path in observed_paths}
            != {row["filename"] for row in expected.values()}):
        raise PermissionError("exact complete dependency wheelhouse required")
    wheel_rows = []
    for name, row in sorted(expected.items()):
        path = wheelhouse / row["filename"]
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != row["sha256"] or len(raw) != row["size_bytes"]:
            raise PermissionError("dependency wheel identity mismatch: " + name)
        wheel_rows.append({
            "name": name, "version": row["version"], "filename": path.name,
            "bytes": len(raw), "sha256": digest,
        })
    with tempfile.TemporaryDirectory(prefix="vixana-stage2-deps-") as temporary:
        root = Path(temporary)
        created = subprocess.run(
            [runtime["python_path"], "-m", "venv", str(root / "venv")],
            capture_output=True, text=True, timeout=60, check=False)
        if created.returncode != 0:
            raise PermissionError("disposable CPython 3.12 venv creation failed")
        python = root / "venv/bin/python"
        installed = subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check",
             "--no-index", "--no-deps", "--require-hashes",
             "--find-links", str(wheelhouse), "-r",
             str(repo / NATIVE_DEPENDENCY_LOCK)],
            capture_output=True, text=True, timeout=180, check=False)
        if installed.returncode != 0:
            raise PermissionError("exact disposable dependency installation failed")
        checked = subprocess.run(
            [str(python), "-m", "pip", "check"], capture_output=True,
            text=True, timeout=30, check=False)
        if checked.returncode != 0:
            raise PermissionError("disposable dependency consistency check failed")
        probe_code = (
            "import importlib.metadata as m,json;"
            "mods=('cryptography','numpy','pandas','pyarrow','rfc8785','sklearn','scipy');"
            "[__import__(x) for x in mods];"
            "print(json.dumps({x:m.version(x) for x in "
            + repr(tuple(sorted(expected))) + "},sort_keys=True))")
        probed = subprocess.run(
            [str(python), "-I", "-B", "-c", probe_code], capture_output=True,
            text=True, timeout=60, check=False)
        if probed.returncode != 0:
            raise PermissionError("disposable dependency import probe failed")
        try:
            versions = json.loads(probed.stdout)
        except (ValueError, UnicodeError) as exc:
            raise PermissionError("dependency version probe malformed") from exc
        if versions != {name: row["version"] for name, row in sorted(expected.items())}:
            raise PermissionError("installed dependency versions differ from wheel manifest")
    return {
        "schema": "vixana.stage2.native-disposable-dependency-verification/1",
        "status": "PASS_DISPOSABLE_NON_PRIVILEGED_NOT_INSTALLED",
        "runtime": runtime,
        "wheelhouse_path": str(wheelhouse),
        "wheels": wheel_rows,
        "versions": versions,
        "network_used": False,
        "system_environment_modified": False,
        "temporary_environment_removed": True,
        "protected_execution": False,
        "physical_fit_authority": 0,
    }
