"""Bounded, unprivileged cgroup v2 observations. No learner imports or fits."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_os_resources import CgroupV2Attempt
from backend.automl.v6.gate6_resources import (
    MemoryEnforcementMode, MemoryMeasurementScope, ResourceExecutionPolicy,
)


ROOT = Path(__file__).resolve().parents[2]
SOURCE_FILES = (
    "backend/automl/v6/gate6_os_resources.py",
    "backend/automl/v6/gate6_worker.py",
    "backend/automl/v6/gate6_worker_child.py",
    "backend/automl/v6/gate6_authority.py",
    "backend/automl/v6/v6_mainline.py",
)


def _policy(memory_mib: int) -> ResourceExecutionPolicy:
    return ResourceExecutionPolicy(
        cpu_threads=1, per_attempt_wall_seconds=3.0, batch_wall_seconds=20.0,
        cancellation_grace_seconds=1.0, memory_threshold_bytes=memory_mib * 1024**2,
        memory_mode=MemoryEnforcementMode.OS_ENFORCED,
        required_memory_scope=MemoryMeasurementScope.PROCESS_TREE,
        max_artifact_bytes=1024**2, max_cache_bytes=1024**2,
        finalization_reserve_seconds=2.0,
        thread_environment=(("OMP_NUM_THREADS", "1"),),
    )


def _parent() -> Path:
    row = next(line for line in Path("/proc/self/cgroup").read_text().splitlines()
               if line.startswith("0::"))
    return (Path("/sys/fs/cgroup") / row[3:].lstrip("/")).parent


def _run(parent: Path, code: str, *, memory_mib: int,
         timeout_seconds: float) -> dict[str, object]:
    boundary = CgroupV2Attempt(parent, _policy(memory_mib), protected=False)
    read_fd, write_fd = os.pipe()
    launcher = ("import os,sys; fd=int(sys.argv[1]); signal=os.read(fd,1); "
                "os.close(fd); sys.exit(125) if signal!=b'x' else None; "
                "os.execv(sys.argv[2],sys.argv[2:])")
    process = subprocess.Popen(
        [sys.executable, "-I", "-S", "-c", launcher, str(read_fd), sys.executable, "-c", code],
        pass_fds=(read_fd,), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, start_new_session=True,
    )
    os.close(read_fd)
    timed_out = False
    output = ""
    started = time.monotonic()
    try:
        boundary.attach_waiting_process(process.pid)
        os.write(write_fd, b"x")
        os.close(write_fd)
        write_fd = -1
        try:
            stdout, stderr = process.communicate(timeout=timeout_seconds)
            output = (stdout + stderr)[:300]
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate(timeout=2.0)
            output = (stdout + stderr)[:300]
        elapsed = time.monotonic() - started
        kernel = boundary.snapshot()
    finally:
        if write_fd >= 0:
            os.close(write_fd)
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate(timeout=2.0)
        closed = boundary.close()
    return {
        "exit_code": process.returncode, "timed_out": timed_out,
        "elapsed_seconds": round(elapsed, 3), "kernel": closed,
        "diagnostic_output": output,
    }


def qualify() -> dict[str, object]:
    parent = _parent()
    within = _run(parent,
                  "b=bytearray(8*1024**2); [b.__setitem__(i,1) for i in range(0,len(b),4096)]",
                  memory_mib=64, timeout_seconds=3.0)
    over = _run(parent,
                "b=bytearray(128*1024**2); [b.__setitem__(i,1) for i in range(0,len(b),4096)]",
                memory_mib=64, timeout_seconds=3.0)
    child_code = "b=bytearray(128*1024**2); [b.__setitem__(i,1) for i in range(0,len(b),4096)]"
    descendant = _run(parent,
                      "import subprocess,sys; p=subprocess.Popen([sys.executable,'-c',"
                      + repr(child_code) + "]); p.wait(timeout=2)",
                      memory_mib=64, timeout_seconds=3.0)
    timeout = _run(parent, "import time; time.sleep(5)",
                   memory_mib=64, timeout_seconds=0.5)
    busy = "import time\nt=time.monotonic()+0.8\nwhile time.monotonic()<t: pass"
    cpu = _run(parent,
               "import subprocess,sys; ps=[subprocess.Popen([sys.executable,'-c',"
               + repr(busy) + "]) for _ in range(4)]; [p.wait(timeout=3) for p in ps]",
               memory_mib=128, timeout_seconds=4.0)
    threads = _run(parent,
                   "import threading,time; ts=[threading.Thread(target=time.sleep,args=(0.3,)) "
                   "for _ in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]",
                   memory_mib=64, timeout_seconds=3.0)
    cases = {"within": within, "over": over, "descendant_over": descendant,
             "timeout": timeout, "cpu": cpu, "threads": threads}
    qualified = (
        within["exit_code"] == 0 and over["kernel"]["oom_kill_count"] > 0
        and descendant["kernel"]["oom_kill_count"] > 0
        and timeout["timed_out"] is True
        and cpu["kernel"]["cpu_nr_throttled"] > 0
        and cpu["kernel"]["pids_peak"] >= 5
        and threads["kernel"]["pids_peak"] >= 5
        and all(row["kernel"]["tree_empty_after_kill"] == 1 for row in cases.values())
    )
    record = {
        "schema": "vixana.stage3.b0-disposable-resource-qualification/1",
        "status": "DISPOSABLE_NO_FIT_PASS" if qualified else "DISPOSABLE_NO_FIT_FAILED",
        "physical_fit_authority": 0, "fit_called": False,
        "host_kernel": os.uname().release,
        "cgroup_parent": str(parent),
        "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                          for name in SOURCE_FILES},
        "cases": cases,
    }
    record["digest"] = canonical_digest(record)
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    record = qualify()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")
    print(record["status"], record["digest"])
    return 0 if record["status"] == "DISPOSABLE_NO_FIT_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
