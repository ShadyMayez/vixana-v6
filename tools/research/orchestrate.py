"""RESEARCH_ONLY lane scheduler: keeps the four 2-CPU lanes busy with a queue of (benchmark, system, dataset) jobs.

    python3 -m tools.research.orchestrate QUEUE.json

Each lane (CPU offset 0, 2, 4, 6) first waits until no earlier lane script with the same ``--cpu-offset`` is
running, then takes jobs from the shared queue in order. A job is one benchmark CLI call for one system and one
dataset (its three splits); cells that already have a receipt are skipped by ``dev_suite.run``, so a restart only
re-runs missing cells. Every non-PASS receipt is appended to ``artifacts/research_logs/orch_failures.log``.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from tools.research.datasets import REPO

LOGS = REPO / "artifacts" / "research_logs"
RUNS = REPO / "artifacts" / "research_runs"
OFFSETS = (0, 2, 4, 6)


def _busy(offset: int) -> bool:
    ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout.splitlines()
    return any("tools.research." in a and f"--cpu-offset {offset} " in a + " " and "orchestrate" not in a for a in ps)


def _log(msg: str) -> None:
    with (LOGS / "orchestrate.log").open("a") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")


def _check(job: dict) -> None:
    for p in sorted((RUNS / job["run_dir"]).glob(f"dev_{job['did']}/fold*/{job['system']}/receipt.json")):
        r = json.loads(p.read_text())
        if r.get("status") != "PASS":
            with (LOGS / "orch_failures.log").open("a") as f:
                f.write(f"{datetime.now().isoformat(timespec='seconds')} {p.relative_to(RUNS)} {r.get('status')} "
                        f"{str(r.get('error') or r.get('system_output', {}).get('error', ''))[:300]}\n")


def main() -> int:
    jobs = json.loads(Path(sys.argv[1]).read_text())
    lock = threading.Lock()

    def lane(offset: int) -> None:
        while _busy(offset):
            time.sleep(30)
        _log(f"lane {offset} free")
        while True:
            with lock:
                if not jobs:
                    break
                job = jobs.pop(0)
            cmd = [sys.executable, "-m", job["module"], "run", *job["args"], "--systems", job["system"],
                   "--datasets", str(job["dataset"]), "--cpu-offset", str(offset)]
            _log(f"lane {offset} start {job['name']}")
            with (LOGS / f"orch_lane{offset}.log").open("a") as out:
                subprocess.run(cmd, cwd=REPO, stdout=out, stderr=subprocess.STDOUT)
            _check(job)
            _log(f"lane {offset} done {job['name']}")
        _log(f"lane {offset} idle")

    threads = [threading.Thread(target=lane, args=(o,)) for o in OFFSETS]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    _log("ALL JOBS DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
