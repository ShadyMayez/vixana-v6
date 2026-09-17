"""Persistent spool consumer for allowlisted test and benchmark jobs."""
from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import time
from typing import IO, Any, Mapping

from .job_schema import BenchmarkJob, FocusedTestJob, FullGateJob, Job, parse_job


DEFAULT_REPO_ROOT = Path("/srv/vixana")
DEFAULT_SOURCE_ROOT = Path("/opt/vixana-runner/source")
DEFAULT_SPOOL_ROOT = Path("/var/lib/vixana-runner")
DEFAULT_PYTHON = DEFAULT_REPO_ROOT / "backend/.venv312/bin/python"
TREE_DIGEST_ALGORITHM = "sha256-vixana-tree-v1"
VENV_FACADE = ".venv-runner312"
REJECTION_DIGEST_GUARD = "digest_guard_mismatch"
ARTIFACT_GROUP = "vixana-clients"
REJECTED_EXIT_CODE = 125
RUNNER_ERROR_EXIT_CODE = 70
# Reserved for a job quarantined before its test/benchmark process could run.  This
# is deliberately distinct from a normal pytest test-failure exit code (1).
QUARANTINED_BEFORE_EXECUTION_EXIT_CODE = 74
SCRATCH_COPY_EXCLUDES = (
    ".cache/",
    ".codex/",
    "backend/.venv312/",
    "vendor-reference/",
    "**/node_modules/",
    "**/__pycache__/",
)
SOURCE_DIGEST_EXCLUDES = (
    ".git/",
    *SCRATCH_COPY_EXCLUDES,
)
_FAILURE_ID = re.compile(r"^(?:FAILED|ERROR)\s+([^\s]+)", re.MULTILINE)
_SCRATCH_COPY_EXACT_DIRS = frozenset(
    {".cache", ".codex", "backend/.venv312", "vendor-reference"}
)
_SCRATCH_COPY_ANYWHERE_DIRS = frozenset({"node_modules", "__pycache__"})
_SOURCE_DIGEST_EXACT_DIRS = frozenset({".git", *_SCRATCH_COPY_EXACT_DIRS})
_SOURCE_DIGEST_ANYWHERE_DIRS = _SCRATCH_COPY_ANYWHERE_DIRS


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def inspect_worktree(repo_root: str | Path) -> tuple[str, str]:
    """Return the current full HEAD and SHA-256 of `git status --porcelain`."""

    root = Path(repo_root)
    head = subprocess.run(
        ["git", "-c", f"safe.directory={root}", "rev-parse", "HEAD"],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout.strip().decode("ascii")
    porcelain = subprocess.run(
        ["git", "-c", f"safe.directory={root}", "status", "--porcelain"],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout
    return head, hashlib.sha256(porcelain).hexdigest()


def _path_matches_exclusions(
    relative: Path,
    *,
    exact_directories: frozenset[str],
    anywhere_directories: frozenset[str],
) -> bool:
    return relative.as_posix() in exact_directories or any(
        part in anywhere_directories for part in relative.parts
    )


def _scratch_copy_path_is_excluded(relative: Path) -> bool:
    return _path_matches_exclusions(
        relative,
        exact_directories=_SCRATCH_COPY_EXACT_DIRS,
        anywhere_directories=_SCRATCH_COPY_ANYWHERE_DIRS,
    )


def _source_digest_path_is_excluded(relative: Path) -> bool:
    return _path_matches_exclusions(
        relative,
        exact_directories=_SOURCE_DIGEST_EXACT_DIRS,
        anywhere_directories=_SOURCE_DIGEST_ANYWHERE_DIRS,
    )


def _digest_field(digest: Any, value: bytes) -> None:
    digest.update(len(value).to_bytes(8, "big"))
    digest.update(value)


def digest_tree(root: str | Path, *, apply_source_digest_excludes: bool = False) -> str:
    """Digest path names, types, modes, symlink targets, and regular-file bytes."""

    tree_root = Path(root)
    digest = hashlib.sha256()
    for directory, dirnames, filenames in os.walk(tree_root, topdown=True, followlinks=False):
        directory_path = Path(directory)
        relative_directory = directory_path.relative_to(tree_root)
        retained_directories: list[str] = []
        for name in sorted(dirnames):
            path = directory_path / name
            relative = relative_directory / name
            if apply_source_digest_excludes and _source_digest_path_is_excluded(relative):
                continue
            metadata = path.lstat()
            kind = b"symlink" if path.is_symlink() else b"directory"
            _digest_field(digest, kind)
            _digest_field(digest, relative.as_posix().encode("utf-8"))
            _digest_field(digest, f"{metadata.st_mode & 0o7777:o}".encode("ascii"))
            if path.is_symlink():
                _digest_field(digest, os.readlink(path).encode("utf-8"))
            else:
                retained_directories.append(name)
        dirnames[:] = retained_directories

        for name in sorted(filenames):
            path = directory_path / name
            relative = relative_directory / name
            if apply_source_digest_excludes and _source_digest_path_is_excluded(relative):
                continue
            metadata = path.lstat()
            _digest_field(digest, relative.as_posix().encode("utf-8"))
            _digest_field(digest, f"{metadata.st_mode & 0o7777:o}".encode("ascii"))
            if path.is_symlink():
                _digest_field(digest, b"symlink")
                _digest_field(digest, os.readlink(path).encode("utf-8"))
            elif path.is_file():
                _digest_field(digest, b"file")
                _digest_field(digest, str(metadata.st_size).encode("ascii"))
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
            else:
                _digest_field(digest, b"special")
                _digest_field(digest, str(metadata.st_rdev).encode("ascii"))
    return digest.hexdigest()


def clear_directory_contents(directory: str | Path) -> None:
    """Remove a directory's children while preserving its mount-bound inode."""

    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    for child in root.iterdir():
        if child.is_symlink() or not child.is_dir():
            child.unlink()
        else:
            shutil.rmtree(child)


def _set_file_permissions(path: Path, *, mode: int, group: str | None = None) -> None:
    os.chmod(path, mode)
    if group is not None:
        shutil.chown(path, group=group)


def atomic_json(
    path: Path,
    payload: Mapping[str, Any],
    *,
    mode: int = 0o640,
    group: str | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        _set_file_permissions(temporary, mode=mode, group=group)
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def atomic_text(path: Path, content: str, *, mode: int = 0o640, group: str | None = None) -> None:
    """Atomically publish a fully flushed text file in ``path``'s directory."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        _set_file_permissions(temporary, mode=mode, group=group)
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _fsync_files(paths: tuple[Path, ...]) -> None:
    for path in paths:
        with path.open("rb") as handle:
            os.fsync(handle.fileno())


@dataclass(frozen=True, slots=True)
class ScratchCopy:
    path: Path
    bytes_copied: int
    duration_seconds: float


class RunnerLock(AbstractContextManager["RunnerLock"]):
    """Non-blocking advisory lock shared by all runner processes.

    The PID text is diagnostic only.  The kernel owns lock lifetime and releases
    ``flock`` when a killed worker's descriptor closes.  Acquiring the kernel lock
    therefore authoritatively reclaims a stale file, which is then overwritten.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._handle: IO[str] | None = None

    def acquire(self) -> bool:
        if self._handle is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+", encoding="utf-8")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            return False
        handle.seek(0)
        handle.truncate()
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        self._handle.close()
        self._handle = None

    def __enter__(self) -> "RunnerLock":
        if not self.acquire():
            raise RuntimeError("another runner holds the spool lock")
        return self

    def __exit__(self, *args: object) -> None:
        self.release()


class JobSpool:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.queue = self.root / "queue"
        self.runs = self.root / "runs"
        self.quarantine = self.root / "quarantine"
        self.env = self.root / "env"
        self.work = self.root / "work"

    def initialize(self) -> None:
        # quarantine is created by the WORKER, which owns the spool. A submitter runs as
        # a different user and only needs the queue; making its creation mandatory here
        # broke submission with EACCES the moment it was added.
        for directory in (self.queue, self.runs, self.env, self.work):
            directory.mkdir(parents=True, exist_ok=True)

    def submit(self, job: Job) -> Path:
        self.initialize()
        destination = self.queue / f"{job.job_id}.json"
        if destination.exists() or (self.runs / job.job_id).exists():
            raise FileExistsError(f"job already exists: {job.job_id}")
        # Submitters can have a 0077 umask.  The shared vixana-clients seam still
        # needs the runner to read the setgid-inherited queue file.
        atomic_json(destination, job.to_dict(), mode=0o660)
        return destination

    def next_job(self) -> Path | None:
        candidates = list(self.queue.glob("*.json"))
        if not candidates:
            return None
        return min(candidates, key=lambda path: (path.stat().st_mtime_ns, path.name))


class PersistentRunner:
    def __init__(
        self,
        *,
        repo_root: str | Path = DEFAULT_REPO_ROOT,
        spool_root: str | Path = DEFAULT_SPOOL_ROOT,
        python_executable: str | Path = DEFAULT_PYTHON,
        logical_execution_root: str | Path = DEFAULT_REPO_ROOT,
    ) -> None:
        self.repo_root = Path(repo_root).resolve()
        self.spool = JobSpool(spool_root)
        self.python = str(python_executable)
        self.logical_execution_root = Path(logical_execution_root).absolute()
        self.lock = RunnerLock(self.spool.root / "runner.lock")

    def _environment(self) -> dict[str, str]:
        env_root = self.spool.env.resolve()
        paths = {
            "PYTHONPYCACHEPREFIX": env_root / "pycache",
            "XDG_CACHE_HOME": env_root / "xdg-cache",
            "MPLCONFIGDIR": env_root / "mplconfig",
            "HOME": env_root / "home",
        }
        for path in paths.values():
            path.mkdir(parents=True, exist_ok=True)
        environment = os.environ.copy()
        environment.update({name: str(path) for name, path in paths.items()})
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONPATH"] = str(self.logical_execution_root)
        return environment

    def _install_venv_facade(self, destination: Path) -> None:
        source_venv = self.repo_root / "backend/.venv312"
        if not (source_venv / "pyvenv.cfg").is_file() or not (source_venv / "bin").is_dir():
            return

        source_site_packages = sorted((source_venv / "lib").glob("python*/site-packages"))
        if len(source_site_packages) != 1:
            raise RuntimeError(
                "runner venv must contain exactly one lib/python*/site-packages directory"
            )

        facade = destination / VENV_FACADE
        facade_bin = facade / "bin"
        facade_bin.mkdir(parents=True)
        shutil.copy2(source_venv / "pyvenv.cfg", facade / "pyvenv.cfg")
        for source_entry in sorted((source_venv / "bin").iterdir(), key=lambda path: path.name):
            if source_entry.is_dir() and not source_entry.is_symlink():
                continue
            facade_entry = facade_bin / source_entry.name
            if source_entry.is_symlink():
                link_target = os.readlink(source_entry)
                if os.path.isabs(link_target):
                    shutil.copy2(source_entry.resolve(strict=True), facade_entry)
                else:
                    os.symlink(link_target, facade_entry)
            else:
                shutil.copy2(source_entry, facade_entry)

        facade_site_packages = facade / source_site_packages[0].relative_to(source_venv)
        facade_site_packages.mkdir(parents=True)
        (facade_site_packages / "_runner_source_site_packages.pth").write_text(
            f"import site; site.addsitedir({str(source_site_packages[0])!r})\n",
            encoding="utf-8",
        )
        os.symlink("lib", facade / "lib64", target_is_directory=True)
        logical_venv = destination / "backend/.venv312"
        os.symlink(f"../{VENV_FACADE}", logical_venv, target_is_directory=True)

    def materialize_scratch(self, job_id: str) -> ScratchCopy:
        """Refresh the stable work slot from the guarded source tree."""

        self.spool.initialize()
        destination = self.spool.work

        def ignore(directory: str, names: list[str]) -> set[str]:
            relative_dir = Path(directory).resolve().relative_to(self.repo_root)
            ignored: set[str] = set()
            for name in names:
                relative = (relative_dir / name).as_posix()
                if _scratch_copy_path_is_excluded(Path(relative)):
                    ignored.add(name)
            return ignored

        started = time.perf_counter()
        clear_directory_contents(destination)
        try:
            shutil.copytree(
                self.repo_root,
                destination,
                symlinks=True,
                ignore=ignore,
                dirs_exist_ok=True,
            )
            self._install_venv_facade(destination)
        except BaseException:
            clear_directory_contents(destination)
            raise
        duration = time.perf_counter() - started
        bytes_copied = sum(
            path.stat().st_size
            for path in destination.rglob("*")
            if path.is_file() and not path.is_symlink()
        )
        return ScratchCopy(path=destination.resolve(), bytes_copied=bytes_copied, duration_seconds=duration)

    def _command(self, job: Job, run_dir: Path) -> list[str]:
        pytest_cache = self.spool.env.resolve() / "pytest"
        pytest_cache.mkdir(parents=True, exist_ok=True)
        pytest_options = ["-o", f"cache_dir={pytest_cache}"]
        if isinstance(job, FocusedTestJob):
            return [self.python, "-m", "pytest", *job.test_paths, *pytest_options]
        if isinstance(job, FullGateJob):
            return [self.python, "-m", "pytest", "tests", *pytest_options]
        if isinstance(job, BenchmarkJob) and job.name == "v5_latency":
            snippet = (
                "from tests.backend.benchmark_v5_latency import run_latency_benchmark; "
                "import sys; run_latency_benchmark(sys.argv[1])"
            )
            return [self.python, "-c", snippet, str(run_dir / "benchmark-output")]
        raise AssertionError("parsed job has no command registry entry")

    def _write_summary(self, run_dir: Path, summary: Mapping[str, Any]) -> None:
        atomic_json(run_dir / "summary.json", summary, group=ARTIFACT_GROUP)

    def _finalize(
        self,
        run_dir: Path,
        summary: dict[str, Any],
        exit_code: int,
    ) -> dict[str, Any]:
        """Publish a terminal summary and then its atomic commit marker last."""

        summary["exit_code"] = exit_code
        summary_path = run_dir / "summary.json"
        artifact_paths = (
            run_dir / "stdout.log",
            run_dir / "stderr.log",
            run_dir / "failure_ids.txt",
            summary_path,
        )
        self._write_summary(run_dir, summary)
        _fsync_files(artifact_paths)
        atomic_text(
            run_dir / "exit_code.txt",
            f"{exit_code}\n",
            group=ARTIFACT_GROUP,
        )
        return summary

    def process_job(self, queue_path: str | Path) -> dict[str, Any]:
        path = Path(queue_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        job = parse_job(payload, repo_root=self.repo_root)
        if path.stem != job.job_id:
            raise ValueError("queue filename does not match job_id")

        run_dir = self.spool.runs / job.job_id
        if run_dir.exists():
            # A previous attempt died after creating the directory. Re-using it would
            # let a partial run masquerade as a complete one, so refuse -- but the
            # refusal is now caught by run_forever and quarantined instead of looping.
            raise FileExistsError(
                f"run directory for job {job.job_id} already exists; a previous attempt "
                f"died before completing. The job is quarantined rather than retried, "
                f"because reusing the directory could pass a partial run off as a whole one."
            )
        run_dir.mkdir(mode=0o750, parents=True, exist_ok=False)
        os.chmod(run_dir, 0o750)
        stdout_path = run_dir / "stdout.log"
        stderr_path = run_dir / "stderr.log"
        failure_path = run_dir / "failure_ids.txt"
        stdout_path.touch(exist_ok=False)
        stderr_path.touch(exist_ok=False)
        failure_path.touch(exist_ok=False)
        for artifact in (stdout_path, stderr_path, failure_path):
            _set_file_permissions(artifact, mode=0o640, group=ARTIFACT_GROUP)

        command = self._command(job, run_dir)
        observed_head, observed_digest = inspect_worktree(self.repo_root)
        summary: dict[str, Any] = {
            "job_id": job.job_id,
            "type": job.type.value,
            "requested_head": job.requested_head,
            "requested_dirty_digest": job.requested_dirty_digest,
            "observed_head": observed_head,
            "observed_dirty_digest": observed_digest,
            "command": command,
            "pid": None,
            "started_at": None,
            "ended_at": None,
            "stdout": "stdout.log",
            "stderr": "stderr.log",
            "failure_ids": "failure_ids.txt",
            "logical_execution_root": str(self.logical_execution_root),
            "physical_snapshot_path": str(self.spool.work.resolve()),
            "snapshot_digest": None,
            "snapshot_digest_algorithm": TREE_DIGEST_ALGORITHM,
            "source_digest_before": None,
            "source_digest_after": None,
            "source_digest_algorithm": TREE_DIGEST_ALGORITHM,
            "source_digest_excludes": list(SOURCE_DIGEST_EXCLUDES),
            "scratch_path": str(self.spool.work.resolve()),
            "scratch_bytes_copied": None,
            "scratch_copy_duration_seconds": None,
            "scratch_copy_excludes": list(SCRATCH_COPY_EXCLUDES),
        }
        head_mismatch = observed_head != job.requested_head
        digest_mismatch = observed_digest != job.requested_dirty_digest
        if head_mismatch or digest_mismatch:
            summary.update(
                {
                    "status": "rejected",
                    "ended_at": utc_now(),
                    "rejection": {
                        "type": REJECTION_DIGEST_GUARD,
                        "head_mismatch": head_mismatch,
                        "dirty_digest_mismatch": digest_mismatch,
                    },
                }
            )
            self._finalize(run_dir, summary, REJECTED_EXIT_CODE)
            path.unlink()
            return summary

        source_digest_before = digest_tree(
            self.repo_root,
            apply_source_digest_excludes=True,
        )
        summary["source_digest_before"] = source_digest_before
        scratch = self.materialize_scratch(job.job_id)
        summary.update(
            {
                "scratch_path": str(scratch.path),
                "scratch_bytes_copied": scratch.bytes_copied,
                "scratch_copy_duration_seconds": scratch.duration_seconds,
            }
        )
        started_at = utc_now()
        summary.update({"status": "starting", "started_at": started_at})
        self._write_summary(run_dir, summary)
        path.unlink()
        spawn_error: OSError | None = None
        cleanup_error: OSError | None = None
        proof_error: OSError | None = None
        try:
            with stdout_path.open("ab", buffering=0) as stdout, stderr_path.open("ab", buffering=0) as stderr:
                try:
                    process = subprocess.Popen(
                        command,
                        cwd=self.logical_execution_root,
                        env=self._environment(),
                        stdin=subprocess.DEVNULL,
                        stdout=stdout,
                        stderr=stderr,
                        start_new_session=True,
                    )
                except OSError as exc:
                    spawn_error = exc
                else:
                    summary.update({"status": "running", "pid": process.pid})
                    self._write_summary(run_dir, summary)
                    timed_out = False
                    try:
                        exit_code = process.wait(timeout=job.timeout_seconds)
                    except subprocess.TimeoutExpired:
                        timed_out = True
                        os.killpg(process.pid, signal.SIGTERM)
                        try:
                            exit_code = process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(process.pid, signal.SIGKILL)
                            exit_code = process.wait()
        finally:
            try:
                summary["snapshot_digest"] = digest_tree(scratch.path)
                summary["source_digest_after"] = digest_tree(
                    self.repo_root,
                    apply_source_digest_excludes=True,
                )
            except OSError as exc:
                proof_error = exc
            try:
                clear_directory_contents(scratch.path)
            except OSError as exc:
                cleanup_error = exc

        if proof_error is not None:
            summary.update(
                {
                    "status": "runner_error",
                    "ended_at": utc_now(),
                    "error": {"type": "snapshot_proof_failed", "message": str(proof_error)},
                }
            )
            if spawn_error is None:
                summary["process_exit_code"] = exit_code
            return self._finalize(run_dir, summary, RUNNER_ERROR_EXIT_CODE)

        if cleanup_error is not None:
            summary.update(
                {
                    "status": "runner_error",
                    "ended_at": utc_now(),
                    "error": {"type": "scratch_cleanup_failed", "message": str(cleanup_error)},
                }
            )
            if spawn_error is None:
                summary["process_exit_code"] = exit_code
            return self._finalize(run_dir, summary, RUNNER_ERROR_EXIT_CODE)

        if summary["source_digest_after"] != source_digest_before:
            summary.update(
                {
                    "status": "runner_error",
                    "ended_at": utc_now(),
                    "error": {
                        "type": "source_changed_during_job",
                        "message": "the guarded source tree digest changed during execution",
                    },
                }
            )
            if spawn_error is None:
                summary["process_exit_code"] = exit_code
            return self._finalize(run_dir, summary, RUNNER_ERROR_EXIT_CODE)

        if spawn_error is not None:
            summary.update(
                {
                    "status": "runner_error",
                    "ended_at": utc_now(),
                    "error": {"type": "process_spawn_failed", "message": str(spawn_error)},
                }
            )
            return self._finalize(run_dir, summary, RUNNER_ERROR_EXIT_CODE)

        failures = []
        for log_path in (stdout_path, stderr_path):
            text = log_path.read_text(encoding="utf-8", errors="replace")
            failures.extend(_FAILURE_ID.findall(text))
        failure_path.write_text("".join(f"{item}\n" for item in dict.fromkeys(failures)), encoding="utf-8")
        summary.update(
            {
                "status": "timed_out" if timed_out else ("passed" if exit_code == 0 else "failed"),
                "ended_at": utc_now(),
            }
        )
        return self._finalize(run_dir, summary, exit_code)

    def run_once(self) -> bool:
        self.spool.initialize()
        with self.lock:
            next_job = self.spool.next_job()
            if next_job is None:
                return False
            self.process_job(next_job)
            return True

    def run_forever(self, *, poll_seconds: float = 2.0) -> None:
        """Process jobs forever. A single bad job must never take the worker down.

        Before this, any exception out of ``process_job`` killed the loop. systemd
        restarted the worker, the job was still queued, and the same exception fired
        again -- an unbounded crash loop that also blocked every later job. One
        unreadable git object produced 350 restarts and no diagnosis in the run
        directory, because the crash happened before any artifact was written.

        The job is quarantined rather than dropped: silently discarding it would turn a
        loud failure into a missing result, which is worse.
        """
        self.spool.initialize()
        with self.lock:
            while True:
                next_job = self.spool.next_job()
                if next_job is None:
                    time.sleep(poll_seconds)
                    continue
                try:
                    self.process_job(next_job)
                except Exception as exc:  # noqa: BLE001 - the loop must survive anything
                    self._quarantine_job(next_job, exc)

    def _quarantine_job(self, queue_path: Path, exc: BaseException) -> None:
        """Move a job that could not be processed out of the queue, with its reason.

        Quarantined, not deleted. A job that vanishes looks like a job that never ran.
        """
        import traceback

        queue_path = Path(queue_path)
        # This method must not raise. If quarantining itself throws, the loop dies and
        # the crash loop it exists to prevent returns.
        run_dir = self.spool.runs / queue_path.stem
        terminal_summary = {
            "job_id": queue_path.stem,
            "status": "runner_error",
            "exit_code": QUARANTINED_BEFORE_EXECUTION_EXIT_CODE,
            "ended_at": utc_now(),
            "error": {"type": type(exc).__name__, "message": str(exc)},
        }
        # Publish the terminal artifacts independently. A failure to write either
        # one must never make quarantine itself escape and kill the worker loop.
        try:
            self._write_summary(run_dir, terminal_summary)
        except Exception:  # noqa: BLE001 - quarantining must not raise
            pass
        try:
            atomic_text(
                run_dir / "exit_code.txt",
                f"{QUARANTINED_BEFORE_EXECUTION_EXIT_CODE}\n",
                group=ARTIFACT_GROUP,
            )
        except Exception:  # noqa: BLE001 - quarantining must not raise
            pass
        try:
            self.spool.quarantine.mkdir(mode=0o2770, parents=True, exist_ok=True)
        except Exception:  # noqa: BLE001 - see below
            queue_path.unlink(missing_ok=True)
            return
        target = self.spool.quarantine / queue_path.name
        reason = self.spool.quarantine / f"{queue_path.stem}.error.txt"
        # EVERY exception, not just OSError. _set_file_permissions calls shutil.chown,
        # which raises KeyError -- not OSError -- when the artifact group is absent from
        # /etc/group, as it would be inside a container. A KeyError escaping here defeats
        # the entire purpose of this method: the job stays queued and the worker
        # crash-loops, which is the failure this was written to end.
        try:
            reason.write_text(
                f"{type(exc).__name__}: {exc}\n\n"
                + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
                encoding="utf-8",
            )
            _set_file_permissions(reason, mode=0o640, group=ARTIFACT_GROUP)
        except Exception:  # noqa: BLE001
            pass
        try:
            queue_path.replace(target)
            try:
                _set_file_permissions(target, mode=0o640, group=ARTIFACT_GROUP)
            except Exception:  # noqa: BLE001 - the move already succeeded; perms are cosmetic
                pass
        except Exception:  # noqa: BLE001
            # If it cannot even be moved, unlink it -- leaving it queued would resume the
            # crash loop this method exists to end. This DOES lose the job document, which
            # is a real cost; the reason file above is written first precisely so the
            # failure survives even when the document does not.
            queue_path.unlink(missing_ok=True)
