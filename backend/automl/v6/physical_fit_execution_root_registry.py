"""Exhaustive physical-fit execution-root registry and lifecycle controller.

Ensures every execution root (both repository-resident and external) capable of
hosting real physical fits is registered before execution begins, transitions
through monotonic verified lifecycle states, and cannot be deleted or mutated
before verified closure (via repository tree manifest sealing, detached external
snapshot, or strict zero-fit proof).
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from typing import Any, Callable, Iterator
import uuid

from .canonical import canonical_bytes, canonical_digest
from .external_execution_root_snapshot import (
    SNAPSHOT_SCHEMA_V1,
    capture_external_execution_root,
    verify_external_execution_root_snapshot,
)
from .final_scientific_specification import (
    REF,
    _digest,
    _equals,
    _exact_tree,
    _identity,
    _json_pairs,
    _ref,
    _reject_constant,
    read_scientific_reference,
)
from .sealed_artifact import (
    fsync_parent_directory,
    require_no_symlink_components,
    write_sealed_artifact,
)

REGISTRY_EVENT_SCHEMA_V1 = "vixana.v6.physical-fit-execution-root-registry-event/1.0"
REGISTRY_PROJECTION_SCHEMA_V1 = "vixana.v6.physical-fit-execution-root-registry/1.0"

REGISTRY_EVENT_SCHEMA_V2 = "vixana.v6.physical-fit-execution-root-registry-event/2.0"
REGISTRY_PROJECTION_SCHEMA_V2 = "vixana.v6.physical-fit-execution-root-registry-projection/2.0"

REPOSITORY_MANIFEST_SCHEMA_V1 = "vixana.v6.repository-execution-root-manifest/1.0"
ZERO_FIT_PROOF_SCHEMA = "vixana.v6.zero-fit-execution-root-proof/1.0"

# Defaults for backward compatibility
REGISTRY_EVENT_SCHEMA = REGISTRY_EVENT_SCHEMA_V1
REGISTRY_PROJECTION_SCHEMA = REGISTRY_PROJECTION_SCHEMA_V1

ROOT_CLASS_REPOSITORY = "REPOSITORY_QUALIFICATION_ROOT"
ROOT_CLASS_EXTERNAL = "EXTERNAL_QUALIFICATION_ROOT"
ROOT_CLASSES = (ROOT_CLASS_REPOSITORY, ROOT_CLASS_EXTERNAL)

ENV_EXECUTION_ROOT_REGISTRY = "VIXANA_EXECUTION_ROOT_REGISTRY"
_ACTIVE_REGISTRY_LEDGER: ContextVar[Path | None] = ContextVar("active_execution_root_registry_ledger", default=None)

LIFECYCLE_STATES = (
    "REGISTERED",
    "ACTIVE",
    "EXECUTION_FINISHED",
    "LIVE_VALIDATED",
    "REPOSITORY_TREE_SEALED",
    "SNAPSHOT_SEALED",
    "ZERO_FIT_VERIFIED",
    "DETACHED_VERIFIED",
    "CLOSED",
)

EVENT_KINDS = (
    "ROOT_REGISTERED",
    "ROOT_ACTIVE",
    "EXECUTION_FINISHED",
    "LIVE_VALIDATED",
    "REPOSITORY_TREE_SEALED",
    "SNAPSHOT_SEALED",
    "ZERO_FIT_VERIFIED",
    "DETACHED_VERIFIED",
    "ROOT_CLOSED",
    "REGISTRY_SEALED",
)

EVENT_SHAPE = {
    "schema_version": str,
    "sequence": int,
    "event_kind": str,
    "root_id": str,
    "original_absolute_root": str,
    "previous_event_digest": str,
    "payload": dict,
    "event_digest": str,
}

HISTORICAL_SEALED_STEPS = {
    "q1_r7", "q1_r8", "q1_r11", "q1_r12", "q1_r13",
    "pre1", "pre2", "pre3", "pre8", "pre9", "pre10", "pre11", "pre12", "pre13", "pre14", "pre15", "pre16",
}


def _approved_root_path(path: Path, root_class: str,
                        repo_root: Path | None = None,
                        step_id: str | None = None) -> Path:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(f"absolute qualification root required, got {path}")
    if repo_root is None:
        repo_root = Path(__file__).resolve().parents[3]
    repo_root = repo_root.resolve(strict=True)
    resolved_path = path.resolve(strict=False)

    if root_class == ROOT_CLASS_EXTERNAL:
        is_in_repo = False
        try:
            is_in_repo = (resolved_path == repo_root or resolved_path.is_relative_to(repo_root))
        except (ValueError, AttributeError):
            is_in_repo = False
        if is_in_repo:
            raise ValueError(f"external qualification root cannot be located inside repository: {path}")
        if len(path.parts) < 3 or path.parts[1] != "tmp" or not any(path.parts[2].startswith(p) for p in ("vixana-", "pytest-")):
            raise ValueError(f"source outside approved /tmp/vixana- or /tmp/pytest- prefix: {path}")
        require_no_symlink_components(path)
        return path
    elif root_class == ROOT_CLASS_REPOSITORY:
        is_in_repo = False
        try:
            is_in_repo = resolved_path.is_relative_to(repo_root)
        except (ValueError, AttributeError):
            is_in_repo = False
        if not is_in_repo:
            raise ValueError(f"repository qualification root must be inside repository: {path}")
        rel = resolved_path.relative_to(repo_root)
        if len(rel.parts) < 5:
            raise ValueError(f"repository root path too shallow, expected backend/outputs/successor_preparation/<step_id>/<subdir>: {rel}")
        if rel.parts[0:3] != ("backend", "outputs", "successor_preparation"):
            raise ValueError(f"repository root path outside backend/outputs/successor_preparation/: {rel}")
        root_step = rel.parts[3]
        if not root_step or not re.fullmatch(r"[0-9a-zA-Z_.-]+", root_step):
            raise ValueError(f"invalid step directory in repository root path: {root_step}")
        if root_step in HISTORICAL_SEALED_STEPS:
            raise ValueError(f"repository root cannot target historical sealed step: {root_step}")
        if step_id is not None and root_step != step_id:
            raise ValueError(f"repository root step {root_step} does not match declaration step {step_id}")
        for part in rel.parts:
            if part in {".git", "automl", "tests", "docs"}:
                raise ValueError(f"forbidden namespace component in repository root: {part}")
        require_no_symlink_components(path)
        return path
    else:
        raise ValueError(f"unknown root_class: {root_class}")


def _validate_root_id(root_id: str) -> str:
    _identity(root_id, "root ID")
    if not re.fullmatch(r"[0-9a-f]{8,64}", root_id):
        raise ValueError("root ID must be a safe hex string (8-64 chars)")
    return root_id


def _check_root_overlap(roots: dict[str, dict[str, Any]], new_rid: str, new_path: Path) -> None:
    new_resolved = Path(new_path).resolve(strict=False)
    if new_rid in roots:
        raise ValueError(f"duplicate root registration for root_id: {new_rid}")
    for existing_id, existing in roots.items():
        existing_resolved = Path(existing["original_absolute_root"]).resolve(strict=False)
        if new_resolved == existing_resolved:
            raise ValueError(f"root path {new_path} already registered under root_id {existing_id}")
        is_nested_in_existing = False
        try:
            is_nested_in_existing = new_resolved.is_relative_to(existing_resolved)
        except (ValueError, AttributeError):
            is_nested_in_existing = False
        if is_nested_in_existing:
            raise ValueError(
                f"OVERLAPPING_EXECUTION_ROOT: new root {new_rid} at {new_path} is nested inside "
                f"existing registered root {existing_id} at {existing_resolved}"
            )
        is_existing_nested = False
        try:
            is_existing_nested = existing_resolved.is_relative_to(new_resolved)
        except (ValueError, AttributeError):
            is_existing_nested = False
        if is_existing_nested:
            raise ValueError(
                f"OVERLAPPING_EXECUTION_ROOT: existing root {existing_id} at {existing_resolved} is nested inside "
                f"new registered root {new_rid} at {new_path}"
            )


def active_registry_ledger_path() -> Path | None:
    context_path = _ACTIVE_REGISTRY_LEDGER.get()
    if context_path is not None:
        return context_path
    env_path = os.environ.get(ENV_EXECUTION_ROOT_REGISTRY)
    if env_path:
        return Path(env_path).resolve(strict=False)
    return None


@contextmanager
def active_registry_context(ledger_path: Path) -> Iterator[Path]:
    resolved = Path(ledger_path).resolve(strict=False)
    token = _ACTIVE_REGISTRY_LEDGER.set(resolved)
    old_env = os.environ.get(ENV_EXECUTION_ROOT_REGISTRY)
    os.environ[ENV_EXECUTION_ROOT_REGISTRY] = str(resolved)
    try:
        yield resolved
    finally:
        _ACTIVE_REGISTRY_LEDGER.reset(token)
        if old_env is not None:
            os.environ[ENV_EXECUTION_ROOT_REGISTRY] = old_env
        else:
            os.environ.pop(ENV_EXECUTION_ROOT_REGISTRY, None)


def read_registry_events(ledger_path: Path) -> list[dict[str, Any]]:
    ledger = Path(ledger_path)
    if not ledger.exists():
        return []
    require_no_symlink_components(ledger)
    events: list[dict[str, Any]] = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        event = json.loads(line, object_pairs_hook=_json_pairs, parse_constant=_reject_constant)
        _exact_tree(event, EVENT_SHAPE, "registry ledger event")
        events.append(event)
    return events


def verify_ledger_events_integrity(events: list[dict[str, Any]]) -> None:
    prev_digest = ""
    sealed_seen = False
    for i, event in enumerate(events):
        if sealed_seen:
            raise ValueError(f"ledger events found after REGISTRY_SEALED at index {i}")
        if event["schema_version"] not in (REGISTRY_EVENT_SCHEMA_V1, REGISTRY_EVENT_SCHEMA_V2):
            raise ValueError(f"unknown registry event schema: {event['schema_version']}")
        if event["sequence"] != i:
            raise ValueError(f"ledger sequence gap/disorder: expected {i}, got {event['sequence']}")
        if event["event_kind"] not in EVENT_KINDS:
            raise ValueError(f"unknown registry event kind: {event['event_kind']}")
        if event["event_kind"] == "REGISTRY_SEALED":
            sealed_seen = True
        else:
            _validate_root_id(event["root_id"])
        if event["previous_event_digest"] != prev_digest:
            raise ValueError(f"ledger hash chain broken at event {i}")
        body = {k: v for k, v in event.items() if k != "event_digest"}
        digest = canonical_digest(body)
        if event["event_digest"] != digest:
            raise ValueError(f"ledger event digest mismatch at event {i}")
        prev_digest = digest


def append_registry_event(ledger_path: Path, event_kind: str, root_id: str,
                          original_absolute_root: str, payload: dict[str, Any],
                          *, schema_version: str | None = None) -> dict[str, Any]:
    ledger = Path(ledger_path)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    events = read_registry_events(ledger)
    verify_ledger_events_integrity(events)
    if any(e.get("event_kind") == "REGISTRY_SEALED" for e in events):
        raise PermissionError("REGISTRY_ALREADY_SEALED: no events permitted after global registry seal")
    seq = len(events)
    prev_digest = events[-1]["event_digest"] if events else ""
    if schema_version is None:
        if events:
            schema_version = events[-1]["schema_version"]
        elif event_kind in ("REGISTRY_SEALED", "REPOSITORY_TREE_SEALED") or (type(payload) is dict and payload.get("root_class") == ROOT_CLASS_REPOSITORY):
            schema_version = REGISTRY_EVENT_SCHEMA_V2
        else:
            schema_version = REGISTRY_EVENT_SCHEMA_V1
    event_stub = {
        "schema_version": schema_version,
        "sequence": seq,
        "event_kind": event_kind,
        "root_id": root_id,
        "original_absolute_root": original_absolute_root,
        "previous_event_digest": prev_digest,
        "payload": payload,
    }
    digest = canonical_digest(event_stub)
    full_event = {**event_stub, "event_digest": digest}
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(full_event, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    fsync_parent_directory(ledger.parent)
    return full_event


def project_registry_events(events: list[dict[str, Any]], *,
                           target_version: int | None = None) -> dict[str, Any]:
    verify_ledger_events_integrity(events)
    roots: dict[str, dict[str, Any]] = {}
    repo_root = Path(__file__).resolve().parents[3].resolve(strict=True)
    registry_sealed = False
    registry_seal_payload: dict[str, Any] = {}

    if target_version == 2:
        has_v2 = True
    elif target_version == 1:
        has_v2 = False
    else:
        has_v2 = any(
            e.get("schema_version") == REGISTRY_EVENT_SCHEMA_V2
            or e.get("event_kind") in ("REGISTRY_SEALED", "REPOSITORY_TREE_SEALED")
            or (type(e.get("payload")) is dict and e["payload"].get("root_class") == ROOT_CLASS_REPOSITORY)
            for e in events
        )

    for event in events:
        rid = event["root_id"]
        path = event["original_absolute_root"]
        kind = event["event_kind"]
        payload = event["payload"]

        if kind == "REGISTRY_SEALED":
            if registry_sealed:
                raise ValueError("duplicate REGISTRY_SEALED event")
            if not roots:
                raise ValueError("cannot seal registry with zero roots")
            for r_id, r_entry in roots.items():
                if r_entry["closure_state"] != "CLOSED":
                    raise ValueError(f"cannot seal registry with unclosed root {r_id}")
            registry_sealed = True
            registry_seal_payload = payload
            continue

        if kind == "ROOT_REGISTERED":
            _check_root_overlap(roots, rid, Path(path))
            root_class = payload.get("root_class")
            if not root_class:
                if payload.get("root_kind") in {ROOT_CLASS_REPOSITORY, "REPOSITORY", "IN_REPO"}:
                    root_class = ROOT_CLASS_REPOSITORY
                else:
                    root_class = ROOT_CLASS_EXTERNAL

            resolved_path = Path(path).resolve(strict=False)
            relative_root = ""
            if root_class == ROOT_CLASS_REPOSITORY and resolved_path.is_relative_to(repo_root):
                relative_root = resolved_path.relative_to(repo_root).as_posix()

            roots[rid] = {
                "root_id": rid,
                "root_class": root_class,
                "root_kind": payload.get("root_kind", root_class),
                "purpose": payload["purpose"],
                "step_id": payload["step_id"],
                "original_absolute_root": path,
                "relative_root": relative_root,
                "created_before_fit_execution": True,
                "fit_capable": True,
                "lifecycle_state": "REGISTERED",
                "registered_timestamp_utc": payload["timestamp_utc"],
                "closure_state": "OPEN",
                "closure_kind": None,
                "repository_manifest": {},
                "snapshot": {},
                "zero_fit_proof": {},
                "live_census": {},
                "detached_census": {},
                "admitted_fit_count": 0,
                "event_history": [kind],
            }
        else:
            if rid not in roots:
                raise ValueError(f"event {kind} for unregistered root_id: {rid}")
            entry = roots[rid]
            if entry["original_absolute_root"] != path:
                raise ValueError(f"root path mutated for root_id: {rid}")
            cur_state = entry["lifecycle_state"]

            if kind == "ROOT_ACTIVE":
                if cur_state != "REGISTERED":
                    raise ValueError(f"cannot activate root from state {cur_state}")
                entry["lifecycle_state"] = "ACTIVE"
            elif kind == "EXECUTION_FINISHED":
                if cur_state != "ACTIVE":
                    raise ValueError(f"cannot finish execution from state {cur_state}")
                entry["lifecycle_state"] = "EXECUTION_FINISHED"
            elif kind == "LIVE_VALIDATED":
                if cur_state != "EXECUTION_FINISHED":
                    raise ValueError(f"cannot live-validate root from state {cur_state}")
                entry["lifecycle_state"] = "LIVE_VALIDATED"
                entry["live_census"] = payload.get("live_census", {})
            elif kind == "REPOSITORY_TREE_SEALED":
                if cur_state != "LIVE_VALIDATED":
                    raise ValueError(f"cannot seal repository tree from state {cur_state}")
                if entry["root_class"] != ROOT_CLASS_REPOSITORY:
                    raise ValueError("cannot seal repository tree on external root")
                entry["lifecycle_state"] = "REPOSITORY_TREE_SEALED"
                entry["closure_kind"] = "REPOSITORY_TREE_SEALED"
                entry["repository_manifest"] = payload["manifest"]
            elif kind == "SNAPSHOT_SEALED":
                if cur_state != "LIVE_VALIDATED":
                    raise ValueError(f"cannot seal snapshot from state {cur_state}")
                if entry["root_class"] != ROOT_CLASS_EXTERNAL:
                    raise ValueError("cannot seal external snapshot on repository root")
                entry["lifecycle_state"] = "SNAPSHOT_SEALED"
                entry["closure_kind"] = "SNAPSHOT_BACKED"
                entry["snapshot"] = payload["snapshot"]
            elif kind == "ZERO_FIT_VERIFIED":
                if cur_state not in ("LIVE_VALIDATED", "EXECUTION_FINISHED"):
                    raise ValueError(f"cannot zero-fit verify from state {cur_state}")
                entry["lifecycle_state"] = "ZERO_FIT_VERIFIED"
                entry["closure_kind"] = "VERIFIED_ZERO_FIT"
                entry["zero_fit_proof"] = payload["zero_fit_proof"]
            elif kind == "DETACHED_VERIFIED":
                if cur_state != "SNAPSHOT_SEALED":
                    raise ValueError(f"cannot verify detachment from state {cur_state}")
                entry["lifecycle_state"] = "DETACHED_VERIFIED"
                entry["detached_census"] = payload.get("detached_census", {})
            elif kind == "ROOT_CLOSED":
                if entry["closure_kind"] == "REPOSITORY_TREE_SEALED":
                    if cur_state != "REPOSITORY_TREE_SEALED":
                        raise ValueError(f"repository root cannot close from state {cur_state}")
                elif entry["closure_kind"] == "SNAPSHOT_BACKED":
                    if cur_state != "DETACHED_VERIFIED":
                        raise ValueError(f"snapshot-backed root cannot close from state {cur_state}")
                elif entry["closure_kind"] == "VERIFIED_ZERO_FIT":
                    if cur_state != "ZERO_FIT_VERIFIED":
                        raise ValueError(f"zero-fit root cannot close from state {cur_state}")
                else:
                    raise ValueError("unknown closure kind before ROOT_CLOSED")
                entry["lifecycle_state"] = "CLOSED"
                entry["closure_state"] = "CLOSED"
            else:
                raise ValueError(f"unhandled event kind: {kind}")
            entry["event_history"].append(kind)

    registered_ids = sorted(roots.keys())
    closed_ids = sorted(rid for rid, r in roots.items() if r["closure_state"] == "CLOSED")
    repo_sealed_ids = sorted(rid for rid, r in roots.items() if r.get("closure_kind") == "REPOSITORY_TREE_SEALED")
    snapshot_ids = sorted(rid for rid, r in roots.items() if r.get("closure_kind") == "SNAPSHOT_BACKED")
    zero_fit_ids = sorted(rid for rid, r in roots.items() if r.get("closure_kind") == "VERIFIED_ZERO_FIT")

    if has_v2:
        all_closed = (len(registered_ids) == len(closed_ids) and len(registered_ids) > 0)
    else:
        all_closed = (len(registered_ids) == len(closed_ids))
    step_id = events[0]["payload"]["step_id"] if events else "UNKNOWN"

    if has_v2:
        projection = {
            "schema_version": REGISTRY_PROJECTION_SCHEMA_V2,
            "artifact_classification": "EXECUTION_ROOT_REGISTRY",
            "step_id": step_id,
            "total_events": len(events),
            "events_digest": canonical_digest(events),
            "registered_root_ids": registered_ids,
            "closed_root_ids": closed_ids,
            "repository_sealed_root_ids": repo_sealed_ids,
            "snapshot_backed_root_ids": snapshot_ids,
            "verified_zero_fit_root_ids": zero_fit_ids,
            "all_roots_closed": all_closed,
            "registry_sealed": registry_sealed,
            "registry_seal": registry_seal_payload,
            "roots": roots,
        }
    else:
        projection = {
            "schema_version": REGISTRY_PROJECTION_SCHEMA_V1,
            "artifact_classification": "EXECUTION_ROOT_REGISTRY",
            "step_id": step_id,
            "total_events": len(events),
            "events_digest": canonical_digest(events),
            "registered_root_ids": registered_ids,
            "closed_root_ids": closed_ids,
            "snapshot_backed_root_ids": snapshot_ids,
            "verified_zero_fit_root_ids": zero_fit_ids,
            "all_roots_closed": all_closed,
            "roots": roots,
        }
    return projection


def verify_execution_root_registry(projection: dict[str, Any], repo_root: Path) -> None:
    schema = projection.get("schema_version")
    if schema == REGISTRY_PROJECTION_SCHEMA_V2:
        _exact_tree(projection, {
            "schema_version": str, "artifact_classification": str, "step_id": str,
            "total_events": int, "events_digest": str,
            "registered_root_ids": list, "closed_root_ids": list,
            "repository_sealed_root_ids": list,
            "snapshot_backed_root_ids": list, "verified_zero_fit_root_ids": list,
            "all_roots_closed": bool, "registry_sealed": bool, "registry_seal": dict,
            "roots": dict,
        }, "execution-root registry projection V2")
        _equals(projection["artifact_classification"], "EXECUTION_ROOT_REGISTRY", "registry classification")
        reg_set = set(projection["registered_root_ids"])
        closed_set = set(projection["closed_root_ids"])
        repo_set = set(projection["repository_sealed_root_ids"])
        snap_set = set(projection["snapshot_backed_root_ids"])
        zero_set = set(projection["verified_zero_fit_root_ids"])

        if reg_set != closed_set:
            raise ValueError(f"unclosed roots remain in registry: {reg_set - closed_set}")
        if not (repo_set.isdisjoint(snap_set) and repo_set.isdisjoint(zero_set) and snap_set.isdisjoint(zero_set)):
            raise ValueError("overlapping closure sets in registry projection")
        if closed_set != (repo_set | snap_set | zero_set):
            raise ValueError("closed roots do not equal disjoint union of repository, snapshot, and zero-fit roots")
        if not projection["all_roots_closed"]:
            raise ValueError("registry all_roots_closed must be true for verified closure")
        if not projection["registry_sealed"]:
            raise ValueError("registry must be sealed with REGISTRY_SEALED event for verified closure")

        # Verify seal integrity
        seal = projection["registry_seal"]
        _equals(seal["root_count"], len(projection["registered_root_ids"]), "registry seal root count")
        _equals(seal["ordered_root_ids"], projection["registered_root_ids"], "registry seal ordered root ids")
        _equals(seal["root_set_digest"], canonical_digest(projection["registered_root_ids"]), "registry seal root set digest")

        for rid in projection["registered_root_ids"]:
            r = projection["roots"][rid]
            _equals(r["closure_state"], "CLOSED", f"root {rid} closure state")
            if r["closure_kind"] == "REPOSITORY_TREE_SEALED":
                _ref(r["repository_manifest"], REPOSITORY_MANIFEST_SCHEMA_V1, f"root {rid} manifest")
                verify_repository_execution_root_manifest(repo_root, r["repository_manifest"])
            elif r["closure_kind"] == "SNAPSHOT_BACKED":
                _ref(r["snapshot"], SNAPSHOT_SCHEMA_V1, f"root {rid} snapshot")
                verify_external_execution_root_snapshot(repo_root, r["snapshot"])
            elif r["closure_kind"] == "VERIFIED_ZERO_FIT":
                _ref(r["zero_fit_proof"], ZERO_FIT_PROOF_SCHEMA, f"root {rid} zero-fit proof")
                proof = read_scientific_reference(repo_root, r["zero_fit_proof"])
                if (proof["physical_started_count"] != 0 or proof["physical_finished_count"] != 0
                        or proof["gate6_attempt_receipts_count"] != 0 or proof["test_only_records_count"] != 0
                        or proof["model_artifacts_count"] != 0 or proof["prediction_artifacts_count"] != 0):
                    raise ValueError(f"zero-fit root {rid} proof contains real fits")
            else:
                raise ValueError(f"root {rid} has invalid closure kind: {r.get('closure_kind')}")
    elif schema == REGISTRY_PROJECTION_SCHEMA_V1:
        _exact_tree(projection, {
            "schema_version": str, "artifact_classification": str, "step_id": str,
            "total_events": int, "events_digest": str,
            "registered_root_ids": list, "closed_root_ids": list,
            "snapshot_backed_root_ids": list, "verified_zero_fit_root_ids": list,
            "all_roots_closed": bool, "roots": dict,
        }, "execution-root registry projection V1")
        _equals(projection["artifact_classification"], "EXECUTION_ROOT_REGISTRY", "registry classification")
        reg_set = set(projection["registered_root_ids"])
        closed_set = set(projection["closed_root_ids"])
        snap_set = set(projection["snapshot_backed_root_ids"])
        zero_set = set(projection["verified_zero_fit_root_ids"])

        if reg_set != closed_set:
            raise ValueError(f"unclosed roots remain in registry: {reg_set - closed_set}")
        if not snap_set.isdisjoint(zero_set):
            raise ValueError(f"overlapping snapshot and zero-fit sets: {snap_set & zero_set}")
        if closed_set != (snap_set | zero_set):
            raise ValueError("closed roots do not equal disjoint union of snapshot and zero-fit roots")
        if not projection["all_roots_closed"]:
            raise ValueError("registry all_roots_closed must be true for verified closure")

        for rid in projection["registered_root_ids"]:
            r = projection["roots"][rid]
            _equals(r["closure_state"], "CLOSED", f"root {rid} closure state")
            if r["closure_kind"] == "SNAPSHOT_BACKED":
                _ref(r["snapshot"], SNAPSHOT_SCHEMA_V1, f"root {rid} snapshot")
                verify_external_execution_root_snapshot(repo_root, r["snapshot"])
            elif r["closure_kind"] == "VERIFIED_ZERO_FIT":
                _ref(r["zero_fit_proof"], ZERO_FIT_PROOF_SCHEMA, f"root {rid} zero-fit proof")
                read_scientific_reference(repo_root, r["zero_fit_proof"])
            else:
                raise ValueError(f"root {rid} has invalid closure kind")
    else:
        raise ValueError(f"unknown registry projection schema: {schema}")


def register_execution_root(ledger_path: Path, root_path: Path, *,
                            root_class: str | None = None,
                            root_kind: str | None = None,
                            purpose: str, step_id: str,
                            root_id: str | None = None,
                            repo_root: Path | None = None,
                            schema_version: str | None = None) -> str:
    if root_class is None:
        if root_kind in {ROOT_CLASS_REPOSITORY, "REPOSITORY", "IN_REPO"}:
            root_class = ROOT_CLASS_REPOSITORY
        else:
            root_class = ROOT_CLASS_EXTERNAL
    if root_class not in ROOT_CLASSES:
        raise ValueError(f"invalid root_class: {root_class}, must be one of {ROOT_CLASSES}")
    path = _approved_root_path(Path(root_path).resolve(strict=False), root_class=root_class,
                              repo_root=repo_root, step_id=step_id)
    rid = root_id or hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:32]
    _validate_root_id(rid)
    events = read_registry_events(ledger_path)
    if events:
        proj = project_registry_events(events)
        if proj.get("registry_sealed"):
            raise PermissionError("REGISTRY_ALREADY_SEALED: cannot register new roots after global seal")
        _check_root_overlap(proj["roots"], rid, path)
    if schema_version is None:
        schema_version = REGISTRY_EVENT_SCHEMA_V1 if (step_id in ("pre16", "q1_r13", "pytest_session") and root_class == ROOT_CLASS_EXTERNAL) else REGISTRY_EVENT_SCHEMA_V2
    append_registry_event(ledger_path, "ROOT_REGISTERED", rid, str(path), {
        "root_class": root_class,
        "root_kind": root_kind or root_class,
        "purpose": purpose,
        "step_id": step_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }, schema_version=schema_version)
    return rid


def mark_root_active(ledger_path: Path, root_id: str) -> None:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    path = proj["roots"][root_id]["original_absolute_root"]
    append_registry_event(ledger_path, "ROOT_ACTIVE", root_id, path, {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })


def mark_root_execution_finished(ledger_path: Path, root_id: str) -> None:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    path = proj["roots"][root_id]["original_absolute_root"]
    append_registry_event(ledger_path, "EXECUTION_FINISHED", root_id, path, {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })


def mark_root_live_validated(ledger_path: Path, root_id: str, live_census: dict[str, Any]) -> None:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    path = proj["roots"][root_id]["original_absolute_root"]
    append_registry_event(ledger_path, "LIVE_VALIDATED", root_id, path, {
        "live_census": live_census,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })


def seal_repository_execution_root(repo_root: Path, ledger_path: Path, root_id: str,
                                   *, step_id: str,
                                   manifest_dir: Path | None = None) -> dict[str, str]:
    repo = Path(repo_root).resolve(strict=True)
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    root_entry = proj["roots"][root_id]
    if root_entry["lifecycle_state"] != "LIVE_VALIDATED":
        raise ValueError(f"cannot seal repository root from state {root_entry['lifecycle_state']}, expected LIVE_VALIDATED")
    if root_entry["root_class"] != ROOT_CLASS_REPOSITORY:
        raise ValueError(f"cannot seal non-repository root as repository tree: {root_entry['root_class']}")

    source_root = Path(root_entry["original_absolute_root"]).resolve(strict=False)
    if not source_root.is_dir():
        raise ValueError(f"source repository root is not a directory: {source_root}")

    files: list[dict[str, Any]] = []
    for p in sorted(source_root.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"symlinks forbidden in repository execution root: {p}")
        if p.is_file():
            rel_file = p.relative_to(source_root).as_posix()
            data = p.read_bytes()
            files.append({
                "path": rel_file,
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            })

    manifest_payload = {
        "schema_version": REPOSITORY_MANIFEST_SCHEMA_V1,
        "artifact_classification": "REPOSITORY_EXECUTION_ROOT_MANIFEST",
        "root_id": root_id,
        "step_id": step_id,
        "original_absolute_root": str(source_root),
        "relative_root": source_root.relative_to(repo).as_posix(),
        "file_count": len(files),
        "files": files,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }

    if manifest_dir is not None:
        target_dir = Path(manifest_dir).resolve(strict=False)
    else:
        target_dir = source_root.parent

    target_path = target_dir / f"repository_execution_root_manifest_{root_id}.json"
    digest, raw = write_sealed_artifact(target_path, manifest_payload)
    manifest_ref = {
        "schema_version": REPOSITORY_MANIFEST_SCHEMA_V1,
        "path": target_path.relative_to(repo).as_posix(),
        "canonical_digest": digest,
        "raw_sha256": raw,
    }

    append_registry_event(ledger_path, "REPOSITORY_TREE_SEALED", root_id, str(source_root), {
        "manifest": manifest_ref,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })

    append_registry_event(ledger_path, "ROOT_CLOSED", root_id, str(source_root), {
        "closure_kind": "REPOSITORY_TREE_SEALED",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })
    return manifest_ref


def verify_repository_execution_root_manifest(repo_root: Path, manifest_ref: dict[str, str]) -> dict[str, Any]:
    repo = Path(repo_root).resolve(strict=True)
    _ref(manifest_ref, REPOSITORY_MANIFEST_SCHEMA_V1, "repository execution root manifest")
    manifest = read_scientific_reference(repo, manifest_ref)
    _equals(manifest.get("schema_version"), REPOSITORY_MANIFEST_SCHEMA_V1, "manifest schema")
    _equals(manifest.get("artifact_classification"), "REPOSITORY_EXECUTION_ROOT_MANIFEST", "manifest classification")

    root_path = (repo / manifest["relative_root"]).resolve(strict=False)
    if not root_path.is_dir():
        raise ValueError(f"repository root does not exist on disk: {root_path}")

    manifest_files = {f["path"]: f for f in manifest["files"]}
    disk_files: dict[str, Path] = {}
    for p in root_path.rglob("*"):
        if p.is_symlink():
            raise ValueError(f"symlink discovered in repository root: {p}")
        if p.is_file():
            rel = p.relative_to(root_path).as_posix()
            disk_files[rel] = p

    if set(manifest_files) != set(disk_files):
        missing = set(manifest_files) - set(disk_files)
        extra = set(disk_files) - set(manifest_files)
        raise ValueError(f"repository root disk mismatch: missing={missing}, extra={extra}")

    for rel, spec in manifest_files.items():
        p = disk_files[rel]
        data = p.read_bytes()
        if len(data) != spec["size_bytes"]:
            raise ValueError(f"file size mismatch for {rel}: expected {spec['size_bytes']}, got {len(data)}")
        file_sha = hashlib.sha256(data).hexdigest()
        if file_sha != spec["sha256"]:
            raise ValueError(f"file sha256 mismatch for {rel}: expected {spec['sha256']}, got {file_sha}")

    return manifest


def capture_and_close_snapshot_root(repo_root: Path, ledger_path: Path, root_id: str,
                                    *, step_id: str) -> dict[str, Any]:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    root_entry = proj["roots"][root_id]
    source_root = Path(root_entry["original_absolute_root"])

    # 1. Capture snapshot
    snap_ref = capture_external_execution_root(
        repo_root, source_root,
        capture_mode="DEVELOPMENT_TEST_QUALIFICATION",
        step_id=step_id,
        snapshot_id=root_id,
    )
    append_registry_event(ledger_path, "SNAPSHOT_SEALED", root_id, str(source_root), {
        "snapshot": snap_ref,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })

    # 2. Detached verification
    verified = verify_external_execution_root_snapshot(repo_root, snap_ref)
    append_registry_event(ledger_path, "DETACHED_VERIFIED", root_id, str(source_root), {
        "detached_census": verified["live_census"],
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })

    # 3. Close root
    append_registry_event(ledger_path, "ROOT_CLOSED", root_id, str(source_root), {
        "closure_kind": "SNAPSHOT_BACKED",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })
    return snap_ref


def audit_and_close_zero_fit_root(repo_root: Path, ledger_path: Path, root_id: str,
                                  *, step_id: str, relative_out_dir: str) -> dict[str, Any]:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    root_entry = proj["roots"][root_id]
    source_root = Path(root_entry["original_absolute_root"])

    # Scan for fit artifacts
    started_files = list(source_root.rglob("*_fit_started.json"))
    finished_files = list(source_root.rglob("*_fit_finished.json"))
    gate6_proofs = list(source_root.rglob("gate6_fit_start_proofs/*.json"))
    models = list(source_root.rglob("*.joblib")) + list(source_root.rglob("*.pt"))
    predictions = list(source_root.rglob("prediction*.json"))

    if started_files or finished_files or gate6_proofs or models or predictions:
        raise ValueError(
            f"ZERO_FIT_VIOLATION: root {root_id} has fit artifacts: "
            f"started={len(started_files)}, finished={len(finished_files)}, "
            f"proofs={len(gate6_proofs)}, models={len(models)}, predictions={len(predictions)}"
        )

    # Construct zero-fit proof artifact
    proof_payload = {
        "schema_version": ZERO_FIT_PROOF_SCHEMA,
        "artifact_classification": "ZERO_REAL_FITS_PROOF",
        "root_id": root_id,
        "original_absolute_root": str(source_root),
        "step_id": step_id,
        "physical_started_count": 0,
        "physical_finished_count": 0,
        "gate6_attempt_receipts_count": 0,
        "test_only_records_count": 0,
        "model_artifacts_count": 0,
        "prediction_artifacts_count": 0,
        "unknown_candidate_artifacts_count": 0,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    proof_path = Path(repo_root) / relative_out_dir / f"zero_fit_proof_{root_id}.json"
    digest, raw = write_sealed_artifact(proof_path, proof_payload)
    proof_ref = {
        "schema_version": ZERO_FIT_PROOF_SCHEMA,
        "path": proof_path.relative_to(repo_root).as_posix(),
        "canonical_digest": digest,
        "raw_sha256": raw,
    }

    append_registry_event(ledger_path, "ZERO_FIT_VERIFIED", root_id, str(source_root), {
        "zero_fit_proof": proof_ref,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })

    append_registry_event(ledger_path, "ROOT_CLOSED", root_id, str(source_root), {
        "closure_kind": "VERIFIED_ZERO_FIT",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    })
    return proof_ref


def seal_execution_root_registry(ledger_path: Path, *, step_id: str) -> dict[str, Any]:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if proj.get("registry_sealed"):
        raise PermissionError("REGISTRY_ALREADY_SEALED: registry is already sealed")
    if not proj["registered_root_ids"]:
        raise ValueError("cannot seal registry with zero registered roots")
    for rid in proj["registered_root_ids"]:
        r = proj["roots"][rid]
        if r["closure_state"] != "CLOSED":
            raise PermissionError(
                f"CANNOT_SEAL_REGISTRY: root {rid} is in state {r['lifecycle_state']}, not CLOSED"
            )

    ordered_root_ids = sorted(proj["registered_root_ids"])
    root_count = len(ordered_root_ids)
    root_set_digest = canonical_digest(ordered_root_ids)
    pre_seal_projection_digest = canonical_digest(proj["roots"])

    append_registry_event(
        ledger_path,
        "REGISTRY_SEALED",
        "REGISTRY_GLOBAL_SEAL",
        "GLOBAL_REGISTRY",
        {
            "step_id": step_id,
            "root_count": root_count,
            "ordered_root_ids": ordered_root_ids,
            "root_set_digest": root_set_digest,
            "pre_seal_projection_digest": pre_seal_projection_digest,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        },
    )
    updated_events = read_registry_events(ledger_path)
    return project_registry_events(updated_events)


def safe_delete_registered_execution_root(ledger_path: Path, root_id: str,
                                          *, repo_root: Path) -> None:
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if root_id not in proj["roots"]:
        raise ValueError(f"unregistered root_id: {root_id}")
    root_entry = proj["roots"][root_id]
    if root_entry.get("root_class") == ROOT_CLASS_REPOSITORY:
        raise PermissionError(f"REPOSITORY_ROOT_DELETION_FORBIDDEN: repository root {root_id} must not be deleted")
    if root_entry["closure_state"] != "CLOSED":
        raise PermissionError(
            f"PREMATURE_DELETION_FORBIDDEN: root {root_id} is in state {root_entry['lifecycle_state']}, not CLOSED"
        )
    source = Path(root_entry["original_absolute_root"])
    if root_entry["closure_kind"] == "SNAPSHOT_BACKED":
        verify_external_execution_root_snapshot(repo_root, root_entry["snapshot"])
    elif root_entry["closure_kind"] == "VERIFIED_ZERO_FIT":
        read_scientific_reference(repo_root, root_entry["zero_fit_proof"])
    else:
        raise PermissionError(f"root {root_id} has invalid closure kind: {root_entry.get('closure_kind')}")

    if source.exists():
        shutil.rmtree(source)


def verify_execution_root_custody(work_dir: Path) -> dict[str, Any]:
    """Verify that a work directory is covered by EXACTLY ONE ACTIVE registered root."""
    resolved_work_dir = Path(work_dir).resolve(strict=False)
    ledger_path = active_registry_ledger_path()
    if ledger_path is None or not ledger_path.exists():
        raise PermissionError(
            f"UNREGISTERED_EXECUTION_ROOT: path {resolved_work_dir} has no active execution-root registry configured"
        )
    events = read_registry_events(ledger_path)
    proj = project_registry_events(events)
    if proj.get("registry_sealed"):
        raise PermissionError(
            f"REGISTRY_ALREADY_SEALED: cannot execute fit in {resolved_work_dir} after registry seal"
        )
    matching = []
    for rid, root_entry in proj["roots"].items():
        root_path = Path(root_entry["original_absolute_root"]).resolve(strict=False)
        try:
            if resolved_work_dir == root_path or resolved_work_dir.is_relative_to(root_path):
                matching.append((rid, root_entry))
        except ValueError:
            continue
    if len(matching) == 0:
        repo_root = Path(__file__).resolve().parents[3].resolve(strict=True)
        try:
            is_repo = resolved_work_dir.is_relative_to(repo_root)
        except ValueError:
            is_repo = False
        if is_repo:
            raise PermissionError(
                f"UNREGISTERED_REPOSITORY_EXECUTION_ROOT: path {resolved_work_dir} is not covered by any registered root"
            )
        else:
            raise PermissionError(
                f"UNREGISTERED_EXTERNAL_EXECUTION_ROOT: path {resolved_work_dir} is not covered by any registered root"
            )
    if len(matching) > 1:
        raise PermissionError(
            f"AMBIGUOUS_EXECUTION_ROOT: path {resolved_work_dir} matches multiple registered roots: {[m[0] for m in matching]}"
        )
    rid, root_entry = matching[0]
    if root_entry["lifecycle_state"] != "ACTIVE":
        raise PermissionError(
            f"INACTIVE_EXECUTION_ROOT: root {rid} is in state {root_entry['lifecycle_state']}, expected ACTIVE"
        )
    return {"root_id": rid, "root_entry": root_entry}


def verify_external_root_custody(work_dir: Path) -> dict[str, Any]:
    """Compatibility alias routing to verify_execution_root_custody."""
    return verify_execution_root_custody(work_dir)


@dataclass(frozen=True)
class RegisteredFitGateResult:
    gate_name: str
    root_id: str
    root_class: str
    root_path: str
    exit_code: int
    fit_count: int
    closure_kind: str
    closure_ref: dict[str, Any]
    stdout: str = ""
    stderr: str = ""
    exception: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_name": self.gate_name,
            "root_id": self.root_id,
            "root_class": self.root_class,
            "root_path": self.root_path,
            "exit_code": self.exit_code,
            "fit_count": self.fit_count,
            "closure_kind": self.closure_kind,
            "closure_ref": self.closure_ref,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "exception": self.exception,
        }


def run_registered_fit_gate(
    ledger_path: Path,
    gate_name: str,
    command_or_callable: list[str] | tuple[str, ...] | Callable[[], Any],
    *,
    root_class: str = ROOT_CLASS_EXTERNAL,
    step_id: str,
    repo_root: Path | None = None,
    purpose: str | None = None,
    root_id: str | None = None,
    root_path: Path | None = None,
    env_overrides: dict[str, str] | None = None,
    relative_out_dir: str | None = None,
    check: bool = False,
    timeout: float | None = None,
) -> RegisteredFitGateResult:
    """Execute a fit-producing command or callable under a registered, confined execution root.

    Automates the complete root lifecycle:
    1. Allocate root_id and directory under approved namespace.
    2. Register root in ledger and transition to ACTIVE.
    3. Confine subprocess/callable environment (TMPDIR, VIXANA_EXECUTION_ROOT_REGISTRY, VIXANA_GATE_WORK_DIR, --basetemp).
    4. Execute command or callable.
    5. In try/finally: transition to EXECUTION_FINISHED, audit physical fits.
       - If zero fits: audit and seal zero-fit proof, close root.
       - If physical fits: live validate, snapshot or seal repository tree manifest, close root.
       - If external: safe delete only after verified closure.
    6. Return immutable RegisteredFitGateResult.
    """
    ledger_path = Path(ledger_path).resolve(strict=False)
    if repo_root is None:
        repo = Path(__file__).resolve().parents[3].resolve(strict=True)
    else:
        repo = Path(repo_root).resolve(strict=True)

    if not gate_name or not re.fullmatch(r"[0-9a-zA-Z_.-]+", gate_name):
        raise ValueError(f"invalid gate_name: {gate_name}")
    if not step_id or not re.fullmatch(r"[0-9a-zA-Z_.-]+", step_id):
        raise ValueError(f"invalid step_id: {step_id}")

    if root_id is None:
        rid = hashlib.sha256(f"{gate_name}_{step_id}_{uuid.uuid4().hex}".encode("utf-8")).hexdigest()[:32]
    else:
        rid = _validate_root_id(root_id)

    if root_path is None:
        if root_class == ROOT_CLASS_EXTERNAL:
            rpath = Path(f"/tmp/vixana-gate-{gate_name}-{uuid.uuid4().hex[:12]}")
        elif root_class == ROOT_CLASS_REPOSITORY:
            rpath = repo / f"backend/outputs/successor_preparation/{step_id}/roots/{rid}"
        else:
            raise ValueError(f"invalid root_class: {root_class}")
    else:
        rpath = Path(root_path).resolve(strict=False)

    rpath.mkdir(parents=True, exist_ok=True)
    tmp_dir = rpath / "tmp"
    work_dir = rpath / "work"
    pytest_dir = tmp_dir / "pytest"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    pytest_dir.mkdir(parents=True, exist_ok=True)
    require_no_symlink_components(rpath)

    gate_purpose = purpose or f"FIT_GATE_{gate_name.upper()}"
    register_execution_root(
        ledger_path,
        rpath,
        root_class=root_class,
        purpose=gate_purpose,
        step_id=step_id,
        root_id=rid,
        repo_root=repo,
    )
    mark_root_active(ledger_path, rid)

    child_env = dict(os.environ)
    child_env[ENV_EXECUTION_ROOT_REGISTRY] = str(ledger_path)
    child_env["TMPDIR"] = str(tmp_dir)
    child_env["TMP"] = str(tmp_dir)
    child_env["TEMP"] = str(tmp_dir)
    child_env["VIXANA_GATE_WORK_DIR"] = str(work_dir)
    if env_overrides:
        child_env.update(env_overrides)

    cmd = None
    if isinstance(command_or_callable, (list, tuple)):
        cmd = list(command_or_callable)
        is_pytest = any("pytest" in str(arg) for arg in cmd)
        if is_pytest and not any(str(arg).startswith("--basetemp=") for arg in cmd):
            cmd.append(f"--basetemp={pytest_dir}")

    exit_code = 0
    stdout_text = ""
    stderr_text = ""
    exc_text: str | None = None

    try:
        if callable(command_or_callable):
            old_env = {
                k: os.environ.get(k)
                for k in (ENV_EXECUTION_ROOT_REGISTRY, "TMPDIR", "TMP", "TEMP", "VIXANA_GATE_WORK_DIR")
            }
            try:
                for k, v in child_env.items():
                    os.environ[k] = v
                with active_registry_context(ledger_path):
                    ret = command_or_callable()
                    if isinstance(ret, bool):
                        exit_code = 0 if ret else 1
                    elif isinstance(ret, int):
                        exit_code = ret
                    else:
                        exit_code = 0
            finally:
                for k, v in old_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
        else:
            proc = subprocess.run(
                cmd,
                env=child_env,
                cwd=str(repo),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            exit_code = proc.returncode
            stdout_text = proc.stdout
            stderr_text = proc.stderr
    except subprocess.TimeoutExpired as e:
        exit_code = 124
        stdout_text = e.stdout if isinstance(e.stdout, str) else (e.stdout.decode("utf-8", errors="replace") if e.stdout else "")
        stderr_text = e.stderr if isinstance(e.stderr, str) else (e.stderr.decode("utf-8", errors="replace") if e.stderr else "")
        exc_text = f"TimeoutExpired: command {cmd} timed out after {e.timeout} seconds"
    except BaseException as e:
        exit_code = 130 if isinstance(e, KeyboardInterrupt) else (1 if exit_code == 0 else exit_code)
        exc_text = f"{type(e).__name__}: {str(e)}"
    finally:
        events = read_registry_events(ledger_path)
        proj = project_registry_events(events)
        entry = proj["roots"].get(rid)
        if entry and entry["lifecycle_state"] == "ACTIVE":
            mark_root_execution_finished(ledger_path, rid)

        # Unlink ephemeral pytest runner and test fixture symlinks in pytest_dir
        if pytest_dir.exists():
            for p in list(pytest_dir.rglob("*")):
                if p.is_symlink():
                    try:
                        p.unlink()
                    except OSError:
                        pass

        from .final_runtime_qualification_v2 import build_physical_fit_census_v1
        started_files = list(rpath.rglob("*_fit_started.json"))
        finished_files = list(rpath.rglob("*_fit_finished.json"))
        gate6_proofs = list(rpath.rglob("gate6_fit_start_proofs/*.json"))
        models = list(rpath.rglob("*.joblib")) + list(rpath.rglob("*.pt"))
        predictions = list(rpath.rglob("prediction*.json"))
        has_fits = bool(started_files or finished_files or gate6_proofs or models or predictions)

        closure_kind = ""
        closure_ref: dict[str, Any] = {}
        fit_count = 0

        if not has_fits:
            out_dir = relative_out_dir or f"backend/outputs/successor_preparation/{step_id}/zero_fit_proofs"
            try:
                closure_ref = audit_and_close_zero_fit_root(
                    repo, ledger_path, rid,
                    step_id=step_id,
                    relative_out_dir=out_dir,
                )
                closure_kind = "VERIFIED_ZERO_FIT"
                fit_count = 0
                if root_class == ROOT_CLASS_EXTERNAL:
                    safe_delete_registered_execution_root(ledger_path, rid, repo_root=repo)
            except Exception as e_close:
                if not exc_text:
                    exc_text = f"ZeroFitClosureFailure: {type(e_close).__name__}: {e_close}"
                else:
                    exc_text += f"; ZeroFitClosureFailure: {type(e_close).__name__}: {e_close}"
        else:
            try:
                if root_class == ROOT_CLASS_EXTERNAL:
                    live_census = build_physical_fit_census_v1(rpath.parent, (rpath.name,))
                    fit_count = live_census["total_real_physical_fits"]
                    mark_root_live_validated(ledger_path, rid, live_census)
                    closure_ref = capture_and_close_snapshot_root(repo, ledger_path, rid, step_id=step_id)
                    closure_kind = "SNAPSHOT_BACKED"
                    safe_delete_registered_execution_root(ledger_path, rid, repo_root=repo)
                elif root_class == ROOT_CLASS_REPOSITORY:
                    rel_root = rpath.relative_to(repo).as_posix()
                    live_census = build_physical_fit_census_v1(repo, (rel_root,))
                    fit_count = live_census["total_real_physical_fits"]
                    mark_root_live_validated(ledger_path, rid, live_census)
                    closure_ref = seal_repository_execution_root(repo, ledger_path, rid, step_id=step_id)
                    closure_kind = "REPOSITORY_TREE_SEALED"
            except Exception as e_close:
                if not exc_text:
                    exc_text = f"ClosureFailure: {type(e_close).__name__}: {e_close}"
                else:
                    exc_text += f"; ClosureFailure: {type(e_close).__name__}: {e_close}"

    res = RegisteredFitGateResult(
        gate_name=gate_name,
        root_id=rid,
        root_class=root_class,
        root_path=str(rpath),
        exit_code=exit_code,
        fit_count=fit_count,
        closure_kind=closure_kind,
        closure_ref=closure_ref,
        stdout=stdout_text,
        stderr=stderr_text,
        exception=exc_text,
    )
    if check and exit_code != 0:
        err_msg = f"Gate '{gate_name}' failed with exit code {exit_code}"
        if exc_text:
            err_msg += f"\nException: {exc_text}"
        if stderr_text:
            err_msg += f"\nStderr:\n{stderr_text}"
        if stdout_text:
            err_msg += f"\nStdout:\n{stdout_text}"
        raise RuntimeError(err_msg)
    return res
