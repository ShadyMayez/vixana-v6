"""A focused job may cover several paths, so the full gate is reserved for a push.

A full gate is ~13.5 minutes over the whole suite. Gating after every change spent most
of that time running tests unrelated to what had changed -- nine gates in one session,
two hours of wall clock. One job covering the area a change actually touches is the fix.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.runner.job_schema import FocusedTestJob, JobValidationError, parse_job

COMMON = {
    "job_id": "a1b2c3d4e5f60718293a4b5c6d7e8f90",
    "type": "focused_test",
    "timeout_seconds": 60,
    "requested_head": "0" * 40,
    "requested_dirty_digest": "0" * 64,
}


def _repo(tmp_path: Path) -> Path:
    for name in ("test_a.py", "test_b.py", "test_c.py"):
        (tmp_path / "tests" / "backend").mkdir(parents=True, exist_ok=True)
        (tmp_path / "tests" / "backend" / name).write_text("", encoding="utf-8")
    return tmp_path


def test_fm1_a_single_path_still_works_unchanged(tmp_path: Path) -> None:
    job = parse_job({**COMMON, "test_path": "tests/backend/test_a.py"}, repo_root=_repo(tmp_path))
    assert isinstance(job, FocusedTestJob)
    assert job.test_paths == ("tests/backend/test_a.py",)
    assert job.test_path == "tests/backend/test_a.py"


def test_fm2_several_paths_are_accepted(tmp_path: Path) -> None:
    job = parse_job(
        {**COMMON, "test_path": ["tests/backend/test_b.py", "tests/backend/test_a.py"]},
        repo_root=_repo(tmp_path),
    )
    assert job.test_paths == ("tests/backend/test_a.py", "tests/backend/test_b.py")


def test_fm3_paths_are_sorted_and_deduped_for_reproducibility(tmp_path: Path) -> None:
    """Two submissions naming the same set must produce the same command."""
    a = parse_job({**COMMON, "test_path": ["tests/backend/test_c.py", "tests/backend/test_a.py",
                                           "tests/backend/test_c.py"]}, repo_root=_repo(tmp_path))
    b = parse_job({**COMMON, "test_path": ["tests/backend/test_a.py",
                                           "tests/backend/test_c.py"]}, repo_root=_repo(tmp_path))
    assert a.test_paths == b.test_paths == ("tests/backend/test_a.py", "tests/backend/test_c.py")


def test_fm4_every_element_gets_the_containment_check(tmp_path: Path) -> None:
    """One good path must not smuggle a bad one past the boundary."""
    with pytest.raises(JobValidationError, match="under tests/"):
        parse_job({**COMMON, "test_path": ["tests/backend/test_a.py", "../outside.py"]},
                  repo_root=_repo(tmp_path))


def test_fm5_an_empty_list_is_refused(tmp_path: Path) -> None:
    with pytest.raises(JobValidationError, match="at least one path"):
        parse_job({**COMMON, "test_path": []}, repo_root=_repo(tmp_path))


def test_fm6_a_non_string_element_is_refused(tmp_path: Path) -> None:
    with pytest.raises(JobValidationError, match="non-empty string"):
        parse_job({**COMMON, "test_path": ["tests/backend/test_a.py", 7]}, repo_root=_repo(tmp_path))


def test_fm7_the_wire_field_round_trips(tmp_path: Path) -> None:
    """to_dict must emit `test_path`; emitting the internal name would make a document
    this same parser rejects, and the spool depends on that round trip."""
    job = parse_job({**COMMON, "test_path": ["tests/backend/test_a.py",
                                             "tests/backend/test_b.py"]}, repo_root=_repo(tmp_path))
    payload = job.to_dict()
    assert "test_paths" not in payload
    assert payload["test_path"] == ["tests/backend/test_a.py", "tests/backend/test_b.py"]
    assert parse_job(payload, repo_root=_repo(tmp_path)).test_paths == job.test_paths


def test_fm8_a_single_path_round_trips_as_a_bare_string(tmp_path: Path) -> None:
    job = parse_job({**COMMON, "test_path": "tests/backend/test_a.py"}, repo_root=_repo(tmp_path))
    assert job.to_dict()["test_path"] == "tests/backend/test_a.py"


def test_fm9_test_path_is_ambiguous_for_a_multi_path_job(tmp_path: Path) -> None:
    """Rather than silently returning the first of several."""
    job = parse_job({**COMMON, "test_path": ["tests/backend/test_a.py",
                                             "tests/backend/test_b.py"]}, repo_root=_repo(tmp_path))
    with pytest.raises(JobValidationError, match="use test_paths"):
        _ = job.test_path
