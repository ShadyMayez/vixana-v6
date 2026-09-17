"""A single bad job must never take the worker down.

One unreadable git object produced 350 systemd restarts: process_job raised before any
artifact was written, run_forever died, systemd restarted, the job was still queued, and
the same exception fired again. Every later job was blocked behind it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.runner import runner as R
from backend.runner.cli import main as runner_cli


def _spool(tmp_path: Path) -> R.JobSpool:
    spool = R.JobSpool(tmp_path)
    spool.initialize()
    return spool


def test_rq1_quarantine_is_created_lazily_by_the_worker_not_by_the_submitter(
    tmp_path: Path,
) -> None:
    """A submitter runs as a different user and cannot write to the spool root.

    Creating quarantine in initialize() broke submission with EACCES the moment it was
    added, so it is created on first use by the worker, which owns the spool.
    """
    spool = _spool(tmp_path)
    assert not spool.quarantine.exists()
    queued = spool.queue / "b1b2c3d4e5f60718293a4b5c6d7e8f90.json"
    queued.write_text("{}", encoding="utf-8")
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    worker._quarantine_job(queued, RuntimeError("x"))
    assert spool.quarantine.is_dir()


def test_rq2_a_failing_job_is_moved_out_of_the_queue_with_its_reason(tmp_path: Path) -> None:
    spool = _spool(tmp_path)
    queued = spool.queue / "deadbeef.json"
    queued.write_text(json.dumps({"job_id": "deadbeef"}), encoding="utf-8")

    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    worker._quarantine_job(queued, RuntimeError("git object unreadable"))

    assert not queued.exists(), "the job must leave the queue or the loop resumes"
    assert (spool.quarantine / "deadbeef.json").exists(), "quarantined, not deleted"
    reason = (spool.quarantine / "deadbeef.error.txt").read_text()
    assert "RuntimeError" in reason and "git object unreadable" in reason


def test_rq3_quarantine_records_a_traceback_not_just_a_message(tmp_path: Path) -> None:
    """The original crash left nothing in the run directory to diagnose from."""
    spool = _spool(tmp_path)
    queued = spool.queue / "abc123.json"
    queued.write_text("{}", encoding="utf-8")
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    try:
        raise ValueError("boom")
    except ValueError as exc:
        worker._quarantine_job(queued, exc)
    reason = (spool.quarantine / "abc123.error.txt").read_text()
    assert "Traceback" in reason


def test_rq4_an_existing_run_directory_is_refused_rather_than_reused(tmp_path: Path) -> None:
    """Reusing it could pass a partial run off as a complete one."""
    spool = _spool(tmp_path)
    (spool.runs / "a1b2c3d4e5f60718293a4b5c6d7e8f90").mkdir(parents=True)
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    worker.repo_root = tmp_path

    queued = spool.queue / "a1b2c3d4e5f60718293a4b5c6d7e8f90.json"
    queued.write_text(json.dumps({
        "job_id": "a1b2c3d4e5f60718293a4b5c6d7e8f90", "type": "focused_test", "test_path": "tests/backend/test_runner_jobs.py",
        "timeout_seconds": 5, "requested_head": "0" * 40, "requested_dirty_digest": "0" * 64,
    }), encoding="utf-8")
    with pytest.raises(FileExistsError, match="partial run off as a whole one"):
        worker.process_job(queued)


def test_rq5_a_job_that_cannot_be_moved_is_still_removed_from_the_queue(tmp_path: Path) -> None:
    """Leaving it queued would resume the crash loop this exists to end."""
    spool = _spool(tmp_path)
    queued = spool.queue / "stuck.json"
    queued.write_text("{}", encoding="utf-8")
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    # quarantine is created lazily, so make its path a FILE: mkdir will then fail.
    spool.quarantine.write_text("not a directory", encoding="utf-8")
    worker._quarantine_job(queued, RuntimeError("x"))
    assert not queued.exists()


def test_rq6_a_keyerror_from_chown_does_not_escape(tmp_path: Path, monkeypatch) -> None:
    """shutil.chown raises KeyError, NOT OSError, when the artifact group is absent.

    Catching only OSError let that escape to run_forever, leaving the job queued and the
    worker crash-looping -- the exact failure quarantine exists to end. A container
    without the vixana-clients group would have reproduced it.
    """
    spool = _spool(tmp_path)
    queued = spool.queue / "c1b2c3d4e5f60718293a4b5c6d7e8f90.json"
    queued.write_text("{}", encoding="utf-8")

    def exploding_chown(*args, **kwargs):
        raise KeyError("getgrnam(): name not found: 'vixana-clients'")

    monkeypatch.setattr(R.shutil, "chown", exploding_chown)
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    worker._quarantine_job(queued, RuntimeError("original failure"))

    assert not queued.exists(), "job must leave the queue or the worker crash-loops"
    assert (spool.quarantine / "c1b2c3d4e5f60718293a4b5c6d7e8f90.json").exists()


def test_rq7_the_reason_survives_even_when_the_move_fails(tmp_path: Path) -> None:
    """The reason file is written BEFORE the move, so a lost job document still leaves
    an explanation behind."""
    spool = _spool(tmp_path)
    queued = spool.queue / "d1b2c3d4e5f60718293a4b5c6d7e8f90.json"
    queued.write_text("{}", encoding="utf-8")
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    worker._quarantine_job(queued, RuntimeError("diagnostic detail"))
    reason = (spool.quarantine / "d1b2c3d4e5f60718293a4b5c6d7e8f90.error.txt").read_text()
    assert "diagnostic detail" in reason


def test_rq8_quarantine_publishes_terminal_artifacts_and_cli_status(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spool = _spool(tmp_path)
    job_id = "e1b2c3d4e5f60718293a4b5c6d7e8f90"
    queued = spool.queue / f"{job_id}.json"
    queued.write_text(json.dumps({"job_id": job_id}), encoding="utf-8")
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool
    monkeypatch.setattr(R.shutil, "chown", lambda *args, **kwargs: None)

    worker._quarantine_job(queued, RuntimeError("scratch materialization failed"))

    run_dir = spool.runs / job_id
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert (run_dir / "exit_code.txt").read_text(encoding="utf-8") == (
        f"{R.QUARANTINED_BEFORE_EXECUTION_EXIT_CODE}\n"
    )
    assert summary["status"] == "runner_error"
    assert summary["exit_code"] == R.QUARANTINED_BEFORE_EXECUTION_EXIT_CODE
    assert summary["error"] == {
        "type": "RuntimeError",
        "message": "scratch materialization failed",
    }
    assert (spool.quarantine / f"{job_id}.error.txt").is_file()

    assert runner_cli(["--spool-root", str(spool.root), "status", "--job-id", job_id]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["state"] == "RUNNER_ERROR"
    assert status["exit_code"] == R.QUARANTINED_BEFORE_EXECUTION_EXIT_CODE


def test_rq9_exit_marker_write_failure_does_not_escape_or_skip_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spool = _spool(tmp_path)
    job_id = "f1b2c3d4e5f60718293a4b5c6d7e8f90"
    queued = spool.queue / f"{job_id}.json"
    queued.write_text(json.dumps({"job_id": job_id}), encoding="utf-8")
    worker = R.PersistentRunner.__new__(R.PersistentRunner)
    worker.spool = spool

    def fail_exit_marker(path: Path, content: str, **kwargs: object) -> None:
        if path.name == "exit_code.txt":
            raise OSError("simulated exit marker write failure")
        raise AssertionError(f"unexpected atomic text write: {path}")

    monkeypatch.setattr(R, "atomic_text", fail_exit_marker)

    worker._quarantine_job(queued, RuntimeError("original failure"))

    assert not queued.exists()
    assert (spool.quarantine / f"{job_id}.json").is_file()
    assert (spool.quarantine / f"{job_id}.error.txt").is_file()
