"""P9-d — the isolated-batch orchestrator, promoted from scratch (`/tmp`) into the repo.

Prior history (from `/tmp/p9_isolated_batch_orchestrator.py`, this session, 2026-09-01):
both prior whole-batch runs were kernel OOM-killed -- confirmed via `journalctl -k`, not
hypothesized: PID 778888 (anon-rss 11.78GB), PID 1842967 (anon-rss 10.73GB). This
orchestrator gives each dataset its own OS process so memory returns to the OS between
datasets, samples RSS to disk so a future death leaves a trace, and writes summary.json
after every dataset (not just at the end) so a mid-batch death loses at most the
in-flight dataset. That part already worked and is carried over unchanged.

New in this version (P9-d): the one-process-per-dataset isolation alone was not enough.
A third relaunch (`ce06fda`/`e05e109` criteria, this session) died twice more -- once to
`bank-marketing`'s standalone `Product space too large to allocate arrays!` (unrelated to
memory pressure, not fixed here -- see docs/aip/results/cohort_batch/bank-marketing.json),
and once to `phishing-websites` at 11.24GB anon-rss, kernel-OOM-killed while sharing a
cgroup scope with the parent desktop app (`journalctl -k`: the scope itself was marked
`Failed with result 'oom-kill'`, which is what actually killed the process, not raw memory
pressure). `setsid`+`nohup`+`disown` detaches from the shell session but not from that
cgroup scope. Each dataset's child now gets: (1) `RLIMIT_AS` inside its own interpreter,
so a blowup raises `MemoryError` and exits cleanly, well before the kernel OOM-killer
would ever engage; (2) its own `systemd-run --user --scope`, so if a breach ever bypasses
the rlimit, the resulting kill is confined to that scope, not cascaded to the orchestrator
or anything else sharing the parent scope.
"""
import json
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/srv/vixana")
from backend.accuracy.batch_containment import rlimit_as_preamble, systemd_scope_prefix
from backend.accuracy.p9_pipeline_benchmark_harness import COHORT_DATASET_SPECS
from backend.governance.operator_criterion import build_operator_criterion

OUTPUT_DIR = Path("/srv/vixana/docs/aip/results/cohort_batch")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_TRACE = Path("/tmp/p9_isolated_batch_memory_trace.csv")
SUMMARY_PATH = OUTPUT_DIR / "summary.json"
RSS_SAMPLE_INTERVAL_SECONDS = 30
CHILD_MEM_LIMIT_GB = 6.0

MULTICLASS = {"car", "cmc", "steel-plates-fault"}
BINARY_SPECS = tuple(s for s in COHORT_DATASET_SPECS if s.name not in MULTICLASS)

with open("/tmp/p9_derived_floors_v2.json") as f:
    FLOORS = json.load(f)

CHILD_SCRIPT = r"""
import sys, json
sys.path.insert(0, "/srv/vixana")
from backend.accuracy.p9_pipeline_benchmark_harness import DatasetSpec, run_measurement
from backend.governance.operator_criterion import build_operator_criterion

spec = DatasetSpec({name!r}, {openml_data_id!r}, {target_column!r}, {excluded_column!r}, {k!r}, {seed!r})
criterion = json.loads({criterion_json!r})
output = {output!r}
try:
    run_measurement(output=output, dataset_spec=spec, confirmation_criterion=criterion)
except Exception as exc:
    artifact = {{"study": "P9", "dataset": spec.name, "status": "ERROR",
                 "error": f"{{type(exc).__name__}}: {{exc}}"}}
    with open(output, "w") as f:
        json.dump(artifact, f, indent=2)
    raise
"""


def sample_rss_kb(pid: int) -> int | None:
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except FileNotFoundError:
        return None
    return None


def write_summary(outcomes: list[dict]) -> None:
    summary = {"study": "P9", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
               "datasets": outcomes, "note": "incremental -- written after every dataset, not only at batch end"}
    tmp = SUMMARY_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(summary, indent=2))
    tmp.replace(SUMMARY_PATH)


def launch_contained_child(child_code: str, dataset_name: str, cwd: str, mem_gb: float) -> subprocess.Popen:
    """Launch `child_code` under both containment layers: RLIMIT_AS inside the
    interpreter, and its own systemd-run --scope so a kill can't cascade."""
    contained_code = rlimit_as_preamble(mem_gb) + child_code
    unit_name = f"p9-{dataset_name}-{uuid.uuid4().hex[:8]}"
    prefix = systemd_scope_prefix(unit_name, mem_max_gb=mem_gb + 0.5)
    return subprocess.Popen(
        prefix + [sys.executable, "-c", contained_code],
        cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )


def run_one_dataset(spec, criterion: dict) -> dict:
    destination = OUTPUT_DIR / f"{spec.name}.json"
    child_code = CHILD_SCRIPT.format(
        name=spec.name, openml_data_id=spec.openml_data_id, target_column=spec.target_column,
        excluded_column=spec.excluded_column, k=spec.k, seed=spec.seed,
        criterion_json=json.dumps(criterion), output=str(destination),
    )
    proc = launch_contained_child(child_code, spec.name, cwd="/srv/vixana", mem_gb=CHILD_MEM_LIMIT_GB)
    print(f"[{datetime.now().isoformat()}] {spec.name}: launched pid={proc.pid}", flush=True)
    with open(MEMORY_TRACE, "a") as trace:
        last_rss = None
        while proc.poll() is None:
            rss = sample_rss_kb(proc.pid)
            if rss is not None:
                trace.write(f"{datetime.now(timezone.utc).isoformat()},{spec.name},{proc.pid},{rss}\n")
                trace.flush()
                last_rss = rss
            time.sleep(RSS_SAMPLE_INTERVAL_SECONDS)
    output_text = proc.stdout.read() if proc.stdout else ""
    returncode = proc.returncode
    print(f"[{datetime.now().isoformat()}] {spec.name}: exited code={returncode} last_rss_kb={last_rss}", flush=True)
    if returncode != 0 and not destination.exists():
        # Killed before it could write its own error artifact (e.g. OOM) -- record that
        # explicitly rather than leaving a silent gap.
        artifact = {
            "study": "P9", "dataset": spec.name, "status": "ERROR",
            "error": f"child process exited with code {returncode} and wrote no artifact "
                     f"(last sampled RSS {last_rss} kB) -- see {MEMORY_TRACE} for the trace up to death",
            "child_output_tail": output_text[-4000:],
        }
        destination.write_text(json.dumps(artifact, indent=2))
    try:
        artifact = json.loads(destination.read_text())
    except Exception:
        artifact = {"status": "ERROR", "error": "artifact unreadable after child exit"}
    paired = artifact.get("paired_comparison", {})
    return {
        "name": spec.name, "status": artifact.get("status", "ERROR"), "output": str(destination),
        "mean_agent_minus_baseline": paired.get("mean_agent_minus_baseline"), "floor": paired.get("floor"),
        "returncode": returncode, "last_rss_kb": last_rss,
    }


def main() -> None:
    outcomes: list[dict] = []
    for spec in BINARY_SPECS:
        floor = FLOORS[spec.name]
        criterion = build_operator_criterion(
            metric_id=floor["metric_id"], study_digest=f"p9c_{spec.name}",
            threshold_value=floor["threshold_value"], evidence_ids=tuple(floor["evidence_ids"]),
        )
        outcome = run_one_dataset(spec, criterion)
        outcomes.append(outcome)
        write_summary(outcomes)  # checkpoint after every dataset, not just at the end
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
