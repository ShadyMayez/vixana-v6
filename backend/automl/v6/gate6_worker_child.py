"""Scripted subprocess used to verify the real Gate 6 IPC boundary.

The module deliberately has no learner imports and no fit capability.
"""

from __future__ import annotations

import hashlib
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path


def _peak_rss_bytes() -> int:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KiB; macOS reports bytes. Gate 6 currently targets Linux.
    return int(value * 1024)


def main() -> int:
    raw_stdin = sys.stdin.read()
    if not raw_stdin.strip():
        # Parent closed pipe or died before release; exit cleanly without scripted action
        return 1
    try:
        request = json.loads(raw_stdin)
    except Exception as exc:
        sys.stderr.write(f"Malformed worker request JSON: {exc}\n")
        return 2

    if not isinstance(request, dict):
        sys.stderr.write("Worker request must be a JSON object\n")
        return 2

    expected_nonce = os.environ.get("VIXANA_GATE6_LAUNCH_NONCE")
    request_nonce = request.get("launch_nonce")
    if expected_nonce is not None or request_nonce is not None:
        if request_nonce != expected_nonce:
            sys.stderr.write(
                f"Nonce mismatch: expected {expected_nonce}, got {request_nonce}\n"
            )
            return 3

    action = str(request["action"])
    work_dir_str = request.get("work_dir")
    artifact_path_str = request.get("artifact_path")
    work_dir = (
        Path(work_dir_str)
        if work_dir_str
        else (Path(artifact_path_str).parent if artifact_path_str else None)
    )
    cache_files = request.get("cache_files")
    if cache_files and isinstance(cache_files, list) and work_dir is not None:
        work_dir_resolved = work_dir.resolve()
        for item in cache_files:
            relpath = str(item.get("relpath", "cache.tmp"))
            target = work_dir / relpath
            symlink_target = item.get("symlink_target")
            if symlink_target is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() or os.path.islink(target):
                    target.unlink()
                target.symlink_to(Path(str(symlink_target)))
                continue

            try:
                resolved_target = target.resolve()
                if not resolved_target.is_relative_to(work_dir_resolved):
                    sys.stderr.write(f"Cache file escapes work dir: {relpath}")
                    return 2
            except Exception:
                sys.stderr.write(f"Cache file resolution failed: {relpath}")
                return 2

            target.parent.mkdir(parents=True, exist_ok=True)
            content = item.get("content")
            size = item.get("size")
            if content is not None:
                if isinstance(content, str):
                    payload_b = content.encode("utf-8")
                else:
                    payload_b = bytes(content)
            elif size is not None:
                payload_b = b"x" * int(size)
            else:
                payload_b = b"scripted-cache"
            target.write_bytes(payload_b)

    if action == "MALFORMED_IPC":
        sys.stdout.write("not-json")
        return 0
    if action == "SLEEP":
        time.sleep(float(request.get("sleep_seconds", 10.0)))
        return 0
    if action == "NO_FIT_MEMORY_PROBE":
        amount_mb = int(request.get("allocate_mb", 0))
        if not 0 < amount_mb <= 128:
            raise ValueError("no-fit memory probe must be 1 through 128 MiB")
        allocation = bytearray(amount_mb * 1024 * 1024)
        for index in range(0, len(allocation), 4096):
            allocation[index] = 1
        time.sleep(min(2.0, max(0.0, float(request.get("sleep_seconds", 0.2)))))
        action = "SUCCESS"
    if action == "NO_FIT_DESCENDANT_MEMORY_PROBE":
        amount_mb = int(request.get("allocate_mb", 0))
        if not 0 < amount_mb <= 128:
            raise ValueError("no-fit descendant probe must be 1 through 128 MiB")
        code = ("import sys,time; b=bytearray(int(sys.argv[1])*1024*1024); "
                "[b.__setitem__(i,1) for i in range(0,len(b),4096)]; time.sleep(1)")
        descendant = subprocess.Popen([sys.executable, "-c", code, str(amount_mb)])
        descendant.wait(timeout=2.0)
        action = "SUCCESS"
    if action == "NO_FIT_ORPHAN_PROBE":
        if work_dir is None:
            raise ValueError("orphan probe requires a work directory")
        descendant = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True,
        )
        (work_dir / "descendant_pid.txt").write_text(str(descendant.pid), encoding="ascii")
        action = "SUCCESS"
    if action == "FIT_FAILED":
        sys.stdout.write(
            json.dumps(
                {
                    "status": "FIT_FAILED",
                    "reason_code": "SCRIPTED_ESTIMATOR_FAILURE",
                    "fit_called": False,
                    "peak_rss_bytes": _peak_rss_bytes(),
                }
            )
        )
        return 0
    if action == "SUCCESS":
        artifact_path = Path(str(request["artifact_path"]))
        payload = str(request.get("artifact_payload", "scripted-artifact")).encode()
        if request.get("artifact_symlink_target"):
            artifact_path.parent.mkdir(parents=True, exist_ok=True)
            if artifact_path.exists() or os.path.islink(artifact_path):
                artifact_path.unlink()
            symlink_dest = Path(str(request["artifact_symlink_target"]))
            symlink_dest.parent.mkdir(parents=True, exist_ok=True)
            symlink_dest.write_bytes(payload)
            artifact_path.symlink_to(symlink_dest)
        else:
            artifact_path.parent.mkdir(parents=True, exist_ok=True)
            artifact_path.write_bytes(payload)
        resp: dict[str, object] = {
            "status": "COMPLETED",
            "reason_code": "SCRIPTED_SUCCESS",
            "fit_called": False,
            "artifact_digest": hashlib.sha256(payload).hexdigest(),
            "artifact_bytes": len(payload),
            "peak_rss_bytes": _peak_rss_bytes(),
        }
        if "reported_cache_bytes" in request:
            resp["cache_bytes"] = request["reported_cache_bytes"]
        if "reported_artifact_path" in request:
            resp["artifact_path"] = request["reported_artifact_path"]
        if "reported_digest" in request:
            resp["artifact_digest"] = str(request["reported_digest"])
        sys.stdout.write(json.dumps(resp))
        return 0
    if action == "SPAWN_DESCENDANT":
        child_code = (
            "import subprocess, sys, time; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; _b = bytearray(4*1024*1024); time.sleep(0.6)']); "
            "time.sleep(0.6); "
            "p.wait(timeout=5.0)"
        )
        proc = subprocess.Popen([sys.executable, "-c", child_code])
        try:
            time.sleep(float(request.get("sleep_seconds", 0.5)))
        finally:
            proc.wait(timeout=5.0)
        artifact_path = Path(str(request["artifact_path"]))
        payload = b"descendant-test-artifact"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_bytes(payload)
        sys.stdout.write(
            json.dumps(
                {
                    "status": "COMPLETED",
                    "reason_code": "SCRIPTED_SUCCESS",
                    "fit_called": False,
                    "artifact_digest": hashlib.sha256(payload).hexdigest(),
                    "artifact_bytes": len(payload),
                    "peak_rss_bytes": _peak_rss_bytes(),
                }
            )
        )
        return 0
    if action == "RELOAD_VERIFY":
        artifact_path = Path(str(request["artifact_path"]))
        payload = artifact_path.read_bytes()
        sys.stdout.write(
            json.dumps(
                {
                    "status": "RELOAD_VERIFIED",
                    "reason_code": "SCRIPTED_RELOAD_SUCCESS",
                    "fit_called": False,
                    "artifact_digest": hashlib.sha256(payload).hexdigest(),
                    "artifact_bytes": len(payload),
                    "peak_rss_bytes": _peak_rss_bytes(),
                }
            )
        )
        return 0
    raise ValueError(f"unknown scripted worker action: {action}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - exercised through parent IPC
        sys.stderr.write(f"{type(exc).__name__}: {exc}")
        raise SystemExit(2)
