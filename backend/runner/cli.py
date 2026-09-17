"""Command-line interface for submitting jobs and running the spool worker."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any, Mapping
import uuid

from .job_schema import parse_job
from .runner import DEFAULT_PYTHON, DEFAULT_REPO_ROOT, DEFAULT_SPOOL_ROOT, JobSpool, PersistentRunner, inspect_worktree


_JOB_ID = re.compile(r"^[a-f0-9]{32}$")
_RUNNING_SUMMARY_STATES = frozenset({"starting", "running"})
_TERMINAL_SUMMARY_STATES = frozenset({"passed", "failed", "timed_out", "rejected", "runner_error"})


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vixana-runner")
    parser.add_argument("--repo-root", type=Path, default=DEFAULT_REPO_ROOT)
    parser.add_argument("--spool-root", type=Path, default=DEFAULT_SPOOL_ROOT)
    subparsers = parser.add_subparsers(dest="action", required=True)

    submit = subparsers.add_parser("submit")
    variants = submit.add_subparsers(dest="type", required=True)
    focused = variants.add_parser("focused_test")
    focused.add_argument("--test-path", required=True, action="append",
                         help="repeatable; one job may cover several paths")
    full_gate = variants.add_parser("full_gate")
    benchmark = variants.add_parser("benchmark")
    benchmark.add_argument("--name", required=True)
    for variant in (focused, full_gate, benchmark):
        variant.add_argument("--timeout-seconds", type=int, required=True)

    worker = subparsers.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    worker.add_argument("--python", type=Path, default=DEFAULT_PYTHON)
    worker.add_argument("--poll-seconds", type=float, default=2.0)

    status = subparsers.add_parser("status")
    selector = status.add_mutually_exclusive_group(required=True)
    selector.add_argument("--job-id")
    selector.add_argument("--latest", action="store_true")
    selector.add_argument("--list", action="store_true")
    return parser


def _artifact_directories(spool_root: Path) -> list[Path]:
    runs = spool_root / "runs"
    if not runs.is_dir():
        return []
    return [path for path in runs.iterdir() if path.is_dir() and _JOB_ID.fullmatch(path.name)]


def _read_summary(run_dir: Path) -> dict[str, Any]:
    summary_path = run_dir / "summary.json"
    if not summary_path.is_file():
        return {}
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"artifact summary is not an object: {summary_path}")
    return dict(payload)


def _artifact_status(run_dir: Path) -> dict[str, Any]:
    summary = _read_summary(run_dir)
    exit_code_path = run_dir / "exit_code.txt"
    exit_code_exists = exit_code_path.is_file()
    exit_code: int | None = None
    if exit_code_exists:
        try:
            exit_code = int(exit_code_path.read_text(encoding="utf-8").strip())
        except ValueError:
            exit_code = None

    summary_state = summary.get("status")
    if not exit_code_exists:
        state = "RUNNING" if summary_state in _RUNNING_SUMMARY_STATES else "UNKNOWN"
    elif exit_code is not None and summary_state in _TERMINAL_SUMMARY_STATES:
        state = str(summary_state).upper()
    else:
        state = "UNKNOWN"

    return {
        "artifact_path": str(run_dir),
        "job_id": run_dir.name,
        "type": summary.get("type"),
        "state": state,
        "exit_code": exit_code,
        "exit_code_exists": exit_code_exists,
        "summary": summary,
    }


def _print_status(args: argparse.Namespace, spool_root: Path, parser: argparse.ArgumentParser) -> int:
    run_dirs = _artifact_directories(spool_root)
    if args.list:
        rows = [_artifact_status(path) for path in sorted(run_dirs, key=lambda path: path.name)]
        listing = [
            {
                "job_id": row["job_id"],
                "type": row["type"],
                "state": row["state"],
                "exit_code": row["exit_code"],
            }
            for row in rows
        ]
        print(json.dumps(listing, indent=2, sort_keys=True))
        return 0

    if args.latest:
        if not run_dirs:
            parser.error(f"no run artifacts found under {spool_root / 'runs'}")
        run_dir = max(run_dirs, key=lambda path: (path.stat().st_mtime_ns, path.name))
    else:
        if not isinstance(args.job_id, str) or not _JOB_ID.fullmatch(args.job_id):
            parser.error("--job-id must be 32 lowercase hexadecimal characters")
        run_dir = spool_root / "runs" / args.job_id
        if not run_dir.is_dir():
            parser.error(f"run artifact not found: {args.job_id}")

    print(json.dumps(_artifact_status(run_dir), indent=2, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve()
    spool_root = args.spool_root.resolve()
    if args.action == "status":
        return _print_status(args, spool_root, parser)
    if args.action == "worker":
        runner = PersistentRunner(repo_root=repo_root, spool_root=spool_root, python_executable=args.python)
        if args.once:
            runner.run_once()
        else:
            runner.run_forever(poll_seconds=args.poll_seconds)
        return 0

    head, digest = inspect_worktree(repo_root)
    payload: dict[str, object] = {
        "job_id": uuid.uuid4().hex,
        "type": args.type,
        "requested_head": head,
        "requested_dirty_digest": digest,
        "timeout_seconds": args.timeout_seconds,
    }
    if args.type == "focused_test":
        payload["test_path"] = list(args.test_path)
    elif args.type == "benchmark":
        payload["name"] = args.name
    job = parse_job(payload, repo_root=repo_root)
    queue_path = JobSpool(spool_root).submit(job)
    print(json.dumps({"job_id": job.job_id, "queue_path": str(queue_path)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
