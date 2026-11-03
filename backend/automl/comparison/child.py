"""Child process for one comparator: reads a label-free bundle, runs the system, writes its output.

Run as ``<system venv python> -m backend.automl.comparison.child <system> <bundle.pkl> <out.json>`` by
``backend.automl.comparison.run``; it imports nothing from the backend beyond ``comparators``.
"""

from __future__ import annotations

import json
import pickle
import resource
import sys
import time
import traceback
from pathlib import Path


def main() -> int:
    system, bundle_path, out_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    with bundle_path.open("rb") as fh:
        bundle = pickle.load(fh)  # written by the parent in this job's folder
    if "eval_targets" in bundle:
        raise SystemExit("held-out targets must not enter the comparator child")
    from backend.automl.comparison.comparators import SYSTEMS

    start = time.perf_counter()
    try:
        out = SYSTEMS[system](bundle)
        out["child_status"] = "COMPLETED"
    except Exception as exc:
        out = {"child_status": "FAILED", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}
    out["wall_seconds"] = time.perf_counter() - start
    out["child_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    out_path.write_text(json.dumps(out, default=str))
    return 0 if out["child_status"] == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
