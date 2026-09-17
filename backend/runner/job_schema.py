"""Strict schemas for the runner's finite set of executable jobs.

There is deliberately no command or shell field in any job variant.  A submitted
document selects one of the variants below; the runner owns the argv registry.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
import re
from typing import Any, Mapping, TypeAlias


class JobType(str, Enum):
    FOCUSED_TEST = "focused_test"
    FULL_GATE = "full_gate"
    BENCHMARK = "benchmark"


BENCHMARK_NAMES = frozenset({"v5_latency"})
_JOB_ID = re.compile(r"^[a-f0-9]{32}$")
_GIT_HEAD = re.compile(r"^[a-f0-9]{40}$")
_DIGEST = re.compile(r"^[a-f0-9]{64}$")
_COMMON_FIELDS = {
    "job_id",
    "type",
    "requested_head",
    "requested_dirty_digest",
    "timeout_seconds",
}
_TYPE_FIELDS = {
    JobType.FOCUSED_TEST: _COMMON_FIELDS | {"test_path"},
    JobType.FULL_GATE: _COMMON_FIELDS,
    JobType.BENCHMARK: _COMMON_FIELDS | {"name"},
}


class JobValidationError(ValueError):
    """A submitted job is malformed or requests a non-allowlisted operation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class _JobBase:
    job_id: str
    requested_head: str
    requested_dirty_digest: str
    timeout_seconds: int

    @property
    def type(self) -> JobType:
        raise NotImplementedError

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["type"] = self.type.value
        # The WIRE field stays `test_path`; `test_paths` is the in-memory shape. Emitting
        # the internal name would make a job document that this parser then rejects, and
        # the round trip is what the spool relies on.
        if "test_paths" in payload:
            paths = list(payload.pop("test_paths"))
            payload["test_path"] = paths[0] if len(paths) == 1 else paths
        return payload


@dataclass(frozen=True, slots=True)
class FocusedTestJob(_JobBase):
    """One or more test paths, run as a single job.

    A full gate is ~13.5 minutes over the whole suite. Gating after every change meant
    most of that time ran tests unrelated to what had changed. Accepting several paths
    lets one job cover the area a change actually touches, so the full gate is reserved
    for the point where it earns its cost -- before a push.
    """

    test_paths: tuple[str, ...]

    @property
    def test_path(self) -> str:
        """Back-compat for single-path callers, which is most of them."""
        if len(self.test_paths) != 1:
            raise JobValidationError(
                "ambiguous_test_path",
                f"job carries {len(self.test_paths)} paths; use test_paths",
            )
        return self.test_paths[0]

    @property
    def type(self) -> JobType:
        return JobType.FOCUSED_TEST


@dataclass(frozen=True, slots=True)
class FullGateJob(_JobBase):
    @property
    def type(self) -> JobType:
        return JobType.FULL_GATE


@dataclass(frozen=True, slots=True)
class BenchmarkJob(_JobBase):
    name: str

    @property
    def type(self) -> JobType:
        return JobType.BENCHMARK


Job: TypeAlias = FocusedTestJob | FullGateJob | BenchmarkJob


def _required_string(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise JobValidationError("invalid_field", f"{key} must be a non-empty string")
    return value


def _validate_common(payload: Mapping[str, Any]) -> dict[str, object]:
    job_id = _required_string(payload, "job_id")
    head = _required_string(payload, "requested_head")
    digest = _required_string(payload, "requested_dirty_digest")
    timeout = payload.get("timeout_seconds")
    if not _JOB_ID.fullmatch(job_id):
        raise JobValidationError("invalid_job_id", "job_id must be 32 lowercase hexadecimal characters")
    if not _GIT_HEAD.fullmatch(head):
        raise JobValidationError("invalid_head", "requested_head must be a full lowercase Git object id")
    if not _DIGEST.fullmatch(digest):
        raise JobValidationError("invalid_digest", "requested_dirty_digest must be a SHA-256 digest")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 604_800:
        raise JobValidationError("invalid_timeout", "timeout_seconds must be an integer from 1 to 604800")
    return {
        "job_id": job_id,
        "requested_head": head,
        "requested_dirty_digest": digest,
        "timeout_seconds": timeout,
    }


def _focused_path(value: str, repo_root: Path) -> str:
    candidate = Path(value)
    if candidate.is_absolute():
        raise JobValidationError("invalid_test_path", "focused test path must be relative")
    tests_root = (repo_root / "tests").resolve()
    resolved = (repo_root / candidate).resolve()
    try:
        relative = resolved.relative_to(tests_root)
    except ValueError as exc:
        raise JobValidationError("invalid_test_path", "focused test path must resolve under tests/") from exc
    if relative == Path("."):
        raise JobValidationError("invalid_test_path", "focused test path must identify a path below tests/")
    return (Path("tests") / relative).as_posix()


def _focused_paths(value: Any, repo_root: Path) -> tuple[str, ...]:
    """Accept one path or several. Every element gets the same containment check.

    Sorted and de-duplicated so two submissions naming the same set produce the same
    command, which is what keeps a focused run reproducible.
    """
    if isinstance(value, str):
        raw = [value]
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raise JobValidationError("invalid_test_path", "test_path must be a string or a list of strings")
    if not raw:
        raise JobValidationError("invalid_test_path", "test_path must name at least one path")
    resolved = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise JobValidationError("invalid_test_path", "each test path must be a non-empty string")
        resolved.append(_focused_path(item, repo_root))
    return tuple(sorted(set(resolved)))


def parse_job(payload: Mapping[str, Any], *, repo_root: str | Path) -> Job:
    """Parse an exact job variant, rejecting every caller-defined extra field."""

    if not isinstance(payload, Mapping):
        raise JobValidationError("invalid_document", "job document must be an object")
    raw_type = payload.get("type")
    try:
        job_type = JobType(raw_type)
    except (TypeError, ValueError) as exc:
        raise JobValidationError("unknown_job_type", f"job type is not allowlisted: {raw_type!r}") from exc
    extras = set(payload) - _TYPE_FIELDS[job_type]
    missing = _TYPE_FIELDS[job_type] - set(payload)
    if extras:
        raise JobValidationError("unknown_field", f"job contains unsupported fields: {sorted(extras)!r}")
    if missing:
        raise JobValidationError("missing_field", f"job is missing required fields: {sorted(missing)!r}")

    common = _validate_common(payload)
    if job_type is JobType.FOCUSED_TEST:
        return FocusedTestJob(  # type: ignore[arg-type]
            **common,
            test_paths=_focused_paths(payload.get("test_path"), Path(repo_root).resolve()),
        )
    if job_type is JobType.FULL_GATE:
        return FullGateJob(**common)  # type: ignore[arg-type]

    name = _required_string(payload, "name")
    if name not in BENCHMARK_NAMES:
        raise JobValidationError("unknown_benchmark", f"benchmark name is not allowlisted: {name!r}")
    return BenchmarkJob(**common, name=name)  # type: ignore[arg-type]
