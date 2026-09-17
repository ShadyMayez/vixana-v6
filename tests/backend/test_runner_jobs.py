from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import backend.runner.runner as runner_module
import backend.accuracy.phase0_run as phase0_run
from backend.awareness.awareness_sanitizer import sanitize_awareness_value
from backend.runner.cli import main as runner_cli
from backend.runner.job_schema import BenchmarkJob, FocusedTestJob, FullGateJob, JobValidationError, parse_job
from backend.runner.runner import (
    ARTIFACT_GROUP,
    JobSpool,
    PersistentRunner,
    REJECTED_EXIT_CODE,
    REJECTION_DIGEST_GUARD,
    QUARANTINED_BEFORE_EXECUTION_EXIT_CODE,
    RUNNER_ERROR_EXIT_CODE,
    RunnerLock,
    SCRATCH_COPY_EXCLUDES,
    SOURCE_DIGEST_EXCLUDES,
    TREE_DIGEST_ALGORITHM,
    VENV_FACADE,
    clear_directory_contents,
    digest_tree,
    inspect_worktree,
)


HEAD = "1" * 40
DIGEST = "2" * 64
JOB_ID = "3" * 32


@pytest.fixture(autouse=True)
def _emulate_artifact_group_in_user_namespace(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[Path, str]]:
    """Keep named-group coverage when the MCP user namespace cannot map host GID 961."""

    assignments: list[tuple[Path, str]] = []

    def chown(path: str | Path, user: str | int | None = None, group: str | int | None = None) -> None:
        assert user is None
        assert group == ARTIFACT_GROUP
        assignments.append((Path(path), str(group)))
        os.chown(path, -1, os.getgid())

    monkeypatch.setattr(runner_module.shutil, "chown", chown)
    return assignments


def _base(job_type: str, **extra: object) -> dict[str, object]:
    return {
        "job_id": JOB_ID,
        "type": job_type,
        "requested_head": HEAD,
        "requested_dirty_digest": DIGEST,
        "timeout_seconds": 60,
        **extra,
    }


def _initialize_repo(repo: Path) -> None:
    (repo / "tests").mkdir(parents=True)
    (repo / "tracked.txt").write_text("tracked\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid", "commit", "-qm", "initial"],
        cwd=repo,
        check=True,
    )


def _run_scratch_test(
    tmp_path: Path,
    test_source: str,
    *,
    timeout_seconds: int = 60,
) -> tuple[dict[str, object], Path, JobSpool]:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_scratch_job.py").write_text(test_source, encoding="utf-8")
    head, digest = inspect_worktree(repo)
    payload = {
        "job_id": JOB_ID,
        "type": "focused_test",
        "requested_head": head,
        "requested_dirty_digest": digest,
        "timeout_seconds": timeout_seconds,
        "test_path": "tests/test_scratch_job.py",
    }
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(parse_job(payload, repo_root=repo))
    summary = PersistentRunner(
        repo_root=repo,
        spool_root=spool.root,
        python_executable=sys.executable,
        logical_execution_root=spool.work,
    ).process_job(queue_path)
    return summary, repo, spool


def test_schema_has_three_strict_typed_job_variants(tmp_path: Path) -> None:
    (tmp_path / "tests/backend").mkdir(parents=True)
    focused = parse_job(_base("focused_test", test_path="tests/backend/test_one.py"), repo_root=tmp_path)
    full = parse_job(_base("full_gate"), repo_root=tmp_path)
    benchmark = parse_job(_base("benchmark", name="v5_latency"), repo_root=tmp_path)

    assert isinstance(focused, FocusedTestJob)
    assert focused.test_path == "tests/backend/test_one.py"
    assert isinstance(full, FullGateJob)
    assert isinstance(benchmark, BenchmarkJob)


def test_status_reports_unknown_when_exit_code_artifact_is_absent(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_dir = tmp_path / "spool/runs" / JOB_ID
    run_dir.mkdir(parents=True)
    summary = {"job_id": JOB_ID, "type": "focused_test", "status": "passed", "exit_code": 0}
    (run_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    result = runner_cli(
        ["--spool-root", str(tmp_path / "spool"), "status", "--job-id", JOB_ID]
    )

    payload = json.loads(capsys.readouterr().out)
    assert result == 0
    assert payload["summary"] == summary
    assert payload["exit_code_exists"] is False
    assert payload["exit_code"] is None
    assert payload["state"] == "UNKNOWN"


def test_digest_guard_records_typed_rejection_without_executing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests/test_sample.py").write_text("def test_sample(): pass\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid", "commit", "-qm", "initial"],
        cwd=repo,
        check=True,
    )
    requested_head, requested_digest = inspect_worktree(repo)
    payload = {
        "job_id": JOB_ID,
        "type": "focused_test",
        "requested_head": requested_head,
        "requested_dirty_digest": requested_digest,
        "timeout_seconds": 60,
        "test_path": "tests/test_sample.py",
    }
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(parse_job(payload, repo_root=repo))
    (repo / "changed.txt").write_text("different tree\n", encoding="utf-8")

    summary = PersistentRunner(repo_root=repo, spool_root=spool.root, python_executable="/does/not/exist").process_job(queue_path)

    assert summary["status"] == "rejected"
    assert summary["rejection"]["type"] == REJECTION_DIGEST_GUARD
    assert summary["rejection"]["dirty_digest_mismatch"] is True
    assert summary["exit_code"] == REJECTED_EXIT_CODE
    artifact = json.loads((spool.runs / JOB_ID / "summary.json").read_text(encoding="utf-8"))
    assert artifact == summary
    assert (spool.runs / JOB_ID / "exit_code.txt").read_text(encoding="utf-8") == f"{REJECTED_EXIT_CODE}\n"


def test_allowlist_rejects_commands_unknown_types_benchmarks_and_test_escapes(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    rejected = [
        _base("focused_test", test_path="tests/test_ok.py", command=["sh", "-c", "id"]),
        _base("shell", command="id"),
        _base("benchmark", name="caller_chosen"),
        _base("focused_test", test_path="../outside.py"),
    ]

    for payload in rejected:
        with pytest.raises(JobValidationError):
            parse_job(payload, repo_root=tmp_path)


def test_lockfile_allows_only_one_runner(tmp_path: Path) -> None:
    lock_path = tmp_path / "spool/runner.lock"
    first = RunnerLock(lock_path)
    second = RunnerLock(lock_path)

    assert first.acquire() is True
    assert second.acquire() is False
    first.release()
    assert second.acquire() is True
    second.release()


def test_lockfile_reclaims_stale_pid_after_owner_is_dead(tmp_path: Path) -> None:
    lock_path = tmp_path / "spool/runner.lock"
    lock_path.parent.mkdir(parents=True)
    lock_path.write_text("999999999\n", encoding="utf-8")
    lock = RunnerLock(lock_path)

    assert lock.acquire() is True
    assert lock_path.read_text(encoding="utf-8") == f"{os.getpid()}\n"
    lock.release()


def test_scratch_copy_is_created_with_untracked_files_and_declared_excludes(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "phase_1_untracked.py").write_text("PHASE = 1\n", encoding="utf-8")
    excluded = (
        repo / ".cache/state",
        repo / ".codex/tool-state",
        repo / "backend/.venv312/bin/python",
        repo / "vendor-reference/package/source.py",
        repo / "web/node_modules/package/index.js",
        repo / "backend/__pycache__/module.pyc",
    )
    for path in excluded:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("excluded\n", encoding="utf-8")
    runner = PersistentRunner(repo_root=repo, spool_root=tmp_path / "spool", python_executable=sys.executable)

    scratch = runner.materialize_scratch(JOB_ID)
    try:
        assert (scratch.path / "phase_1_untracked.py").read_text(encoding="utf-8") == "PHASE = 1\n"
        assert (scratch.path / ".git/HEAD").is_file()
        assert ".git/" not in SCRATCH_COPY_EXCLUDES
        assert not (scratch.path / ".cache").exists()
        assert not (scratch.path / ".codex").exists()
        assert not (scratch.path / "backend/.venv312").exists()
        assert not (scratch.path / "vendor-reference").exists()
        assert not (scratch.path / "web/node_modules").exists()
        assert not (scratch.path / "backend/__pycache__").exists()
        assert scratch.bytes_copied > 0
        assert scratch.duration_seconds >= 0
    finally:
        clear_directory_contents(scratch.path)


def test_snapshot_git_copy_supports_ancestry_without_mutating_source_history(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    runner = PersistentRunner(
        repo_root=repo,
        spool_root=tmp_path / "spool",
        python_executable=sys.executable,
    )

    scratch = runner.materialize_scratch(JOB_ID)
    try:
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", "HEAD", "HEAD"],
            cwd=scratch.path,
            check=True,
        )
        subprocess.run(
            ["git", "update-ref", "refs/tags/snapshot-only", "HEAD"],
            cwd=scratch.path,
            check=True,
        )

        assert subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", "refs/tags/snapshot-only"],
            cwd=scratch.path,
            check=False,
        ).returncode == 0
        assert subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", "refs/tags/snapshot-only"],
            cwd=repo,
            check=False,
        ).returncode == 1
    finally:
        clear_directory_contents(scratch.path)


def test_guarded_digest_ignores_codex_tool_mountpoint_creation_and_removal(
    tmp_path: Path,
) -> None:
    (tmp_path / "tracked.txt").write_text("guarded\n", encoding="utf-8")
    digest_without_codex = digest_tree(
        tmp_path,
        apply_source_digest_excludes=True,
    )

    codex_mountpoint = tmp_path / ".codex"
    codex_mountpoint.mkdir()
    os.chmod(codex_mountpoint, 0o2755)
    digest_with_codex = digest_tree(
        tmp_path,
        apply_source_digest_excludes=True,
    )

    codex_mountpoint.rmdir()
    digest_after_removal = digest_tree(
        tmp_path,
        apply_source_digest_excludes=True,
    )

    assert digest_without_codex == digest_with_codex == digest_after_removal


def test_job_uses_scratch_cwd_and_repo_writes_do_not_touch_source(tmp_path: Path) -> None:
    expected_cwd = (tmp_path / "spool/work").resolve()
    test_source = (
        "from pathlib import Path\n"
        "def test_repo_write():\n"
        f"    assert Path.cwd() == Path({str(expected_cwd)!r})\n"
        "    marker = Path('repo-write-marker.txt')\n"
        "    marker.write_text('scratch only', encoding='utf-8')\n"
        "    assert marker.read_text(encoding='utf-8') == 'scratch only'\n"
    )

    summary, repo, _ = _run_scratch_test(tmp_path, test_source)

    assert summary["status"] == "passed"
    assert summary["scratch_path"] == str(expected_cwd)
    assert summary["physical_snapshot_path"] == str(expected_cwd)
    assert summary["logical_execution_root"] == str(expected_cwd)
    assert summary["scratch_bytes_copied"] > 0
    assert summary["snapshot_digest"]
    assert summary["snapshot_digest_algorithm"] == TREE_DIGEST_ALGORITHM
    assert summary["source_digest_before"] == summary["source_digest_after"]
    assert summary["source_digest_algorithm"] == TREE_DIGEST_ALGORITHM
    assert not (repo / "repo-write-marker.txt").exists()


def test_stable_work_slot_inode_survives_refresh_and_cleanup(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    runner = PersistentRunner(repo_root=repo, spool_root=tmp_path / "spool", python_executable=sys.executable)

    first = runner.materialize_scratch(JOB_ID)
    inode = first.path.stat().st_ino
    (first.path / "job-write.txt").write_text("private", encoding="utf-8")
    second = runner.materialize_scratch("4" * 32)

    assert second.path == first.path
    assert second.path.stat().st_ino == inode
    assert not (second.path / "job-write.txt").exists()
    clear_directory_contents(second.path)
    assert second.path.stat().st_ino == inode


def test_snapshot_venv_symlink_keeps_python_prefix_inside_logical_tree(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "backend").mkdir(exist_ok=True)
    os.symlink(
        Path(sys.prefix),
        repo / "backend/.venv312",
        target_is_directory=True,
    )
    runner = PersistentRunner(repo_root=repo, spool_root=tmp_path / "spool", python_executable=sys.executable)

    scratch = runner.materialize_scratch(JOB_ID)
    logical_venv = scratch.path / "backend/.venv312"
    completed = subprocess.run(
        [
            str(logical_venv / "bin/python"),
            "-c",
            (
                "import pathlib,pytest,sys;"
                "print(pathlib.Path(sys.prefix).resolve());"
                "print(pytest.__version__)"
            ),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    assert logical_venv.is_symlink()
    assert os.readlink(logical_venv) == f"../{VENV_FACADE}"
    assert completed.stdout.splitlines()[0] == str((scratch.path / VENV_FACADE).resolve())
    assert completed.stdout.splitlines()[1] == pytest.__version__
    for directory, dirnames, filenames in os.walk(scratch.path / VENV_FACADE):
        for name in (*dirnames, *filenames):
            assert (Path(directory) / name).resolve().is_relative_to(scratch.path)
    clear_directory_contents(scratch.path)


def test_production_spawn_uses_canonical_root_and_pythonpath(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_sample.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    head, digest = inspect_worktree(repo)
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(parse_job({
        "job_id": JOB_ID,
        "type": "focused_test",
        "requested_head": head,
        "requested_dirty_digest": digest,
        "timeout_seconds": 60,
        "test_path": "tests/test_sample.py",
    }, repo_root=repo))
    captured: dict[str, object] = {}

    class FakeProcess:
        pid = 4242

        def wait(self, timeout: float | None = None) -> int:
            return 0

    def fake_popen(command: list[str], **kwargs: object) -> FakeProcess:
        captured.update({"command": command, **kwargs})
        return FakeProcess()

    monkeypatch.setattr(runner_module, "inspect_worktree", lambda root: (head, digest))
    monkeypatch.setattr(runner_module.subprocess, "Popen", fake_popen)
    summary = PersistentRunner(
        repo_root=repo,
        spool_root=spool.root,
        python_executable="/srv/vixana/backend/.venv312/bin/python",
    ).process_job(queue_path)

    assert summary["status"] == "passed"
    assert summary["logical_execution_root"] == "/srv/vixana"
    assert captured["cwd"] == Path("/srv/vixana")
    assert captured["env"]["PYTHONPATH"] == "/srv/vixana"
    assert captured["command"][0] == "/srv/vixana/backend/.venv312/bin/python"


def test_phase0_accepts_canonical_root_and_cwd_without_weakening_checks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(phase0_run.PROJECT_ROOT_ENV, raising=False)
    monkeypatch.setattr(phase0_run, "PROJECT_ROOT", Path("/srv/vixana"))
    monkeypatch.setattr(phase0_run.os, "geteuid", lambda: 961)
    monkeypatch.setattr(
        phase0_run.pwd,
        "getpwuid",
        lambda uid: SimpleNamespace(pw_name="vixana-agent"),
    )
    monkeypatch.setattr(phase0_run.os, "access", lambda *args, **kwargs: False)
    monkeypatch.setattr(phase0_run.sys, "executable", "/srv/vixana/backend/.venv312/bin/python")
    monkeypatch.setattr(phase0_run.sys, "prefix", "/srv/vixana/backend/.venv312")
    monkeypatch.chdir("/srv/vixana")

    identity = phase0_run._require_deployed_identity()

    assert identity["effective_user"] == "vixana-agent"
    assert identity["project_root"] == "/srv/vixana"
    assert identity["working_directory"] == "/srv/vixana"


def test_phase0_rejects_invalid_declared_root_with_typed_stable_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    invalid_declared_root = tmp_path / "deliberately-invalid-declared-root"
    monkeypatch.setenv(phase0_run.PROJECT_ROOT_ENV, str(invalid_declared_root))
    monkeypatch.setattr(phase0_run.os, "geteuid", lambda: 961)
    monkeypatch.setattr(
        phase0_run.pwd,
        "getpwuid",
        lambda uid: SimpleNamespace(pw_name="vixana-agent"),
    )

    with pytest.raises(phase0_run.Phase0RootMismatch) as refusal:
        phase0_run._require_deployed_identity()

    assert str(refusal.value).startswith(
        f"root mismatch: declared={invalid_declared_root} runtime="
    )


def test_path_sanitizer_keeps_private_path_redaction_exact() -> None:
    sanitized = sanitize_awareness_value({"path": "/home/shady/Vixana/test/train.csv"})

    assert sanitized["path"] in (
        "[REDACTED_PATH]/test/[REDACTED_DATASET]",
        "[REDACTED_PATH]/shady/Vixana/test/[REDACTED_DATASET]",
    )


def test_source_content_change_during_job_trips_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_sample.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    head, dirty_digest = inspect_worktree(repo)
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(parse_job({
        "job_id": JOB_ID,
        "type": "focused_test",
        "requested_head": head,
        "requested_dirty_digest": dirty_digest,
        "timeout_seconds": 60,
        "test_path": "tests/test_sample.py",
    }, repo_root=repo))

    class MutatingProcess:
        pid = 4343

        def wait(self, timeout: float | None = None) -> int:
            (repo / "source-mutation.txt").write_text("changed", encoding="utf-8")
            return 0

    monkeypatch.setattr(runner_module, "inspect_worktree", lambda root: (head, dirty_digest))
    monkeypatch.setattr(runner_module.subprocess, "Popen", lambda *args, **kwargs: MutatingProcess())
    summary = PersistentRunner(
        repo_root=repo,
        spool_root=spool.root,
        python_executable=sys.executable,
        logical_execution_root=spool.work,
    ).process_job(queue_path)

    assert summary["status"] == "runner_error"
    assert summary["error"]["type"] == "source_changed_during_job"
    assert summary["source_digest_before"] != summary["source_digest_after"]
    assert summary["exit_code"] == RUNNER_ERROR_EXIT_CODE


def test_git_bookkeeping_change_during_job_does_not_trip_source_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_sample.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    head, dirty_digest = inspect_worktree(repo)
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(parse_job({
        "job_id": JOB_ID,
        "type": "focused_test",
        "requested_head": head,
        "requested_dirty_digest": dirty_digest,
        "timeout_seconds": 60,
        "test_path": "tests/test_sample.py",
    }, repo_root=repo))
    full_tree_digest_before = digest_tree(repo)
    git_index = repo / ".git/index"
    git_index_before = git_index.read_bytes()
    # Preserve the real constructor because patching runner_module.subprocess also patches this module object.
    real_popen = subprocess.Popen

    class GitReadingProcess:
        pid = 4343

        def wait(self, timeout: float | None = None) -> int:
            tracked = repo / "tracked.txt"
            tracked_stat = tracked.stat()
            os.utime(
                tracked,
                ns=(tracked_stat.st_atime_ns, tracked_stat.st_mtime_ns + 2_000_000_000),
            )
            git_process = real_popen(
                ["git", "status", "--porcelain"],
                cwd=repo,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            _, git_stderr = git_process.communicate()
            assert git_process.returncode == 0, git_stderr.decode("utf-8", errors="replace")
            assert git_index.read_bytes() != git_index_before
            assert digest_tree(repo) != full_tree_digest_before
            return 0

    monkeypatch.setattr(runner_module, "inspect_worktree", lambda root: (head, dirty_digest))
    monkeypatch.setattr(runner_module.subprocess, "Popen", lambda *args, **kwargs: GitReadingProcess())
    summary = PersistentRunner(
        repo_root=repo,
        spool_root=spool.root,
        python_executable=sys.executable,
        logical_execution_root=spool.work,
    ).process_job(queue_path)

    assert ".git/" in SOURCE_DIGEST_EXCLUDES
    assert ".git/" not in SCRATCH_COPY_EXCLUDES
    assert summary["status"] == "passed"
    assert summary["source_digest_before"] == summary["source_digest_after"]
    assert summary["exit_code"] == 0


def test_af3r_8_disconnected_submitter_still_gets_terminal_exit_marker(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_detached.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    spool_root = tmp_path / "spool"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "backend.runner.cli",
            "--repo-root",
            str(repo),
            "--spool-root",
            str(spool_root),
            "submit",
            "focused_test",
            "--test-path",
            "tests/test_detached.py",
            "--timeout-seconds",
            "60",
        ],
        cwd="/srv/vixana",
        check=True,
        capture_output=True,
        text=True,
    )
    submission = json.loads(completed.stdout)
    job_id = submission["job_id"]
    queue_path = Path(submission["queue_path"])

    assert completed.returncode == 0
    summary = PersistentRunner(
        repo_root=repo,
        spool_root=spool_root,
        python_executable=sys.executable,
        logical_execution_root=spool_root / "work",
    ).process_job(queue_path)

    assert summary["status"] == "passed"
    assert (spool_root / "runs" / job_id / "exit_code.txt").read_text(encoding="utf-8") == "0\n"


def test_service_unit_encodes_approved_mount_and_network_namespace() -> None:
    project_root = Path(__file__).resolve().parents[2]
    unit = (project_root / "docs/runner/vixana-runner.service").read_text(encoding="utf-8")

    assert "WorkingDirectory=/opt/vixana-runner/source" in unit
    assert "BindReadOnlyPaths=/srv/vixana:/opt/vixana-runner/source" in unit
    assert "BindPaths=/var/lib/vixana-runner/work:/srv/vixana" in unit
    assert "ReadWritePaths=/var/lib/vixana-runner" in unit
    assert "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6" in unit
    assert "PrivateNetwork=yes" in unit
    assert "InaccessiblePaths=-/var/lib/vixana-custody -/run/vixana-custody" in unit
    assert "RuntimeDirectory=" not in unit
    assert "RuntimeDirectoryMode=" not in unit


def test_installer_creates_opt_alias_and_restarts_service() -> None:
    project_root = Path(__file__).resolve().parents[2]
    installer = (project_root / "docs/runner/install_vixana_runner.sh").read_text(encoding="utf-8")

    assert "SOURCE_MOUNT_TARGET=\"$SOURCE_MOUNT_ROOT/source\"" in installer
    assert 'install -d -o vixana-agent -g vixana-agent -m 0750 "$SOURCE_MOUNT_TARGET"' in installer
    assert "SPOOL_ROOT=/var/lib/vixana-runner" in installer
    assert 'install -d -o vixana-agent -g vixana-agent -m 0700 "$SPOOL_ROOT/work"' in installer
    assert installer.index("systemctl stop vixana-runner.service") < installer.index("rsync -a")
    assert "existing vixana-runner.service did not stop cleanly" in installer
    assert "systemctl restart vixana-runner.service" in installer
    assert "rm -" not in installer


def test_exit_code_commit_marker_is_absent_while_job_is_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_scratch_job.py").write_text(
        "def test_ok():\n    assert True\n",
        encoding="utf-8",
    )
    head, digest = inspect_worktree(repo)
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(
        parse_job(
            {
                "job_id": JOB_ID,
                "type": "focused_test",
                "requested_head": head,
                "requested_dirty_digest": digest,
                "timeout_seconds": 60,
                "test_path": "tests/test_scratch_job.py",
            },
            repo_root=repo,
        )
    )
    runner = PersistentRunner(
        repo_root=repo,
        spool_root=spool.root,
        python_executable=sys.executable,
    )
    process_waiting = threading.Event()
    release_process = threading.Event()
    worker_finished = threading.Event()
    outcome: dict[str, object] = {}

    class ControlledProcess:
        pid = 4242

        def wait(self, timeout: float | None = None) -> int:
            process_waiting.set()
            if not release_process.wait(timeout=30):
                raise AssertionError("controlled process was never released")
            return 0

    monkeypatch.setattr(runner_module, "inspect_worktree", lambda root: (head, digest))
    monkeypatch.setattr(
        runner_module.subprocess,
        "Popen",
        lambda *args, **kwargs: ControlledProcess(),
    )

    def run_job() -> None:
        try:
            outcome["summary"] = runner.process_job(queue_path)
        except BaseException as exc:
            outcome["error"] = exc
        finally:
            worker_finished.set()

    worker = threading.Thread(target=run_job)
    worker.start()
    try:
        assert process_waiting.wait(timeout=30), "runner never entered process wait"
        summary_path = spool.runs / JOB_ID / "summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        assert summary["status"] == "running"
        assert not (spool.runs / JOB_ID / "exit_code.txt").exists()
    finally:
        release_process.set()

    assert worker_finished.wait(timeout=30), "runner did not finish after controlled release"
    worker.join()
    assert not worker.is_alive()
    assert "error" not in outcome
    assert (spool.runs / JOB_ID / "exit_code.txt").read_text(encoding="utf-8") == "0\n"


def test_exit_code_commit_marker_is_present_and_correct_after_success(tmp_path: Path) -> None:
    summary, _, spool = _run_scratch_test(tmp_path, "def test_ok():\n    assert True\n")

    assert summary["status"] == "passed"
    assert (spool.runs / JOB_ID / "exit_code.txt").read_text(encoding="utf-8") == "0\n"


def test_exit_code_commit_marker_is_nonzero_after_failure(tmp_path: Path) -> None:
    summary, _, spool = _run_scratch_test(tmp_path, "def test_nope():\n    assert False\n")

    run_dir = spool.runs / JOB_ID
    marker_code = int((run_dir / "exit_code.txt").read_text(encoding="utf-8"))
    assert summary["status"] == "failed"
    assert marker_code == summary["exit_code"]
    assert marker_code == 1
    assert marker_code != QUARANTINED_BEFORE_EXECUTION_EXIT_CODE
    assert "tests/test_scratch_job.py::test_nope" in (run_dir / "failure_ids.txt").read_text(encoding="utf-8")


def test_exit_code_commit_marker_is_present_after_timeout(tmp_path: Path) -> None:
    summary, _, spool = _run_scratch_test(
        tmp_path,
        "import time\ndef test_slow():\n    time.sleep(30)\n",
        timeout_seconds=1,
    )

    marker_code = int((spool.runs / JOB_ID / "exit_code.txt").read_text(encoding="utf-8"))
    assert summary["status"] == "timed_out"
    assert marker_code == summary["exit_code"]
    assert marker_code != 0


def test_exit_code_commit_marker_is_present_after_runner_error(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _initialize_repo(repo)
    (repo / "tests/test_scratch_job.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    head, digest = inspect_worktree(repo)
    spool = JobSpool(tmp_path / "spool")
    queue_path = spool.submit(
        parse_job(
            {
                "job_id": JOB_ID,
                "type": "focused_test",
                "requested_head": head,
                "requested_dirty_digest": digest,
                "timeout_seconds": 60,
                "test_path": "tests/test_scratch_job.py",
            },
            repo_root=repo,
        )
    )

    summary = PersistentRunner(
        repo_root=repo,
        spool_root=spool.root,
        python_executable="/does/not/exist",
    ).process_job(queue_path)

    assert summary["status"] == "runner_error"
    assert summary["exit_code"] == RUNNER_ERROR_EXIT_CODE
    assert (spool.runs / JOB_ID / "exit_code.txt").read_text(encoding="utf-8") == f"{RUNNER_ERROR_EXIT_CODE}\n"


def test_exit_code_commit_marker_is_published_strictly_after_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    replacements: list[str] = []
    real_replace = os.replace

    def record_replace(source: str | Path, destination: str | Path) -> None:
        replacements.append(Path(destination).name)
        real_replace(source, destination)

    monkeypatch.setattr(os, "replace", record_replace)
    _run_scratch_test(tmp_path, "def test_ok():\n    assert True\n")

    assert replacements[-2:] == ["summary.json", "exit_code.txt"]


def test_artifact_files_are_group_readable_by_vixana_clients(
    tmp_path: Path,
    _emulate_artifact_group_in_user_namespace: list[tuple[Path, str]],
) -> None:
    _, _, spool = _run_scratch_test(tmp_path, "def test_ok():\n    assert True\n")
    assignments = _emulate_artifact_group_in_user_namespace

    for name in ("stdout.log", "stderr.log", "failure_ids.txt", "summary.json", "exit_code.txt"):
        metadata = (spool.runs / JOB_ID / name).stat()
        assert metadata.st_gid == os.getgid()
        assert any(
            (path.name == name or path.name.startswith(f".{name}."))
            and group == ARTIFACT_GROUP
            for path, group in assignments
        )
        assert stat.S_IMODE(metadata.st_mode) == 0o640


def test_scratch_is_removed_after_run_while_artifact_survives(tmp_path: Path) -> None:
    summary, _, spool = _run_scratch_test(tmp_path, "def test_ok():\n    assert True\n")
    scratch_path = Path(str(summary["scratch_path"]))
    run_dir = spool.runs / JOB_ID

    assert summary["status"] == "passed"
    assert scratch_path.is_dir()
    assert list(scratch_path.iterdir()) == []
    assert (run_dir / "summary.json").exists()
    assert (run_dir / "stdout.log").exists()
    assert (run_dir / "stderr.log").exists()
    assert (run_dir / "failure_ids.txt").exists()
    assert (run_dir / "exit_code.txt").exists()


def test_scratch_cleanup_failure_is_recorded_instead_of_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_scratch = (tmp_path / "spool/work").resolve()
    real_clear = runner_module.clear_directory_contents

    def fail_for_populated_scratch(path: str | Path) -> None:
        candidate = Path(path).resolve()
        if candidate == expected_scratch and (candidate / "tests").exists():
            raise OSError("simulated scratch cleanup failure")
        real_clear(path)

    monkeypatch.setattr(runner_module, "clear_directory_contents", fail_for_populated_scratch)
    summary, _, spool = _run_scratch_test(tmp_path, "def test_ok():\n    assert True\n")

    try:
        assert summary["status"] == "runner_error"
        assert summary["error"]["type"] == "scratch_cleanup_failed"
        assert summary["process_exit_code"] == 0
        assert summary["exit_code"] == RUNNER_ERROR_EXIT_CODE
        assert expected_scratch.exists()
        stored = json.loads((spool.runs / JOB_ID / "summary.json").read_text(encoding="utf-8"))
        assert stored == summary
        assert (spool.runs / JOB_ID / "exit_code.txt").read_text(encoding="utf-8") == f"{RUNNER_ERROR_EXIT_CODE}\n"
    finally:
        real_clear(expected_scratch)
