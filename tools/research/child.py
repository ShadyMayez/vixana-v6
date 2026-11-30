"""Isolated research child: reads a label-free eval bundle, runs one system, writes its output.

Invoked only by ``tools.research.run_fold``, which applies CPU affinity, memory
rlimit, wall deadline and a private network namespace before exec.
"""

from __future__ import annotations

import json
import pickle
import resource
import sys
import traceback
from pathlib import Path


def main() -> int:
    system, bundle_path, out_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    import os
    # cpu_screen_v1 correction: the main process's pid, so a cgroup OOM victim is told apart from a lane worker
    out_path.with_name("child_pid.txt").write_text(str(os.getpid()))
    with bundle_path.open("rb") as fh:
        bundle = pickle.load(fh)  # written by the parent in this run directory
    if "eval_targets" in bundle:
        raise SystemExit("held-out targets must not enter the research child")
    from tools.research.systems import run_system

    try:
        out = run_system(system, bundle)
        out["child_status"] = "COMPLETED"
    except Exception as exc:
        out = {"child_status": "FAILED", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}
    out["child_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    out_path.write_text(json.dumps(out, default=str))
    return 0 if out["child_status"] == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
