"""RESEARCH_ONLY vs_autogluon_v1 final evaluation: the frozen Vixana lines vs AutoGluon 1.6.3 on the 14 reserve
tasks (Amendment 6, folds 0-2, 300 s) and the 10 XL tasks (fold 0, 1,800 s), one cell at a time under the
Amendment 7 memory protocol. Spec: ``docs/research/xl_final_eval_spec.md``.

    python3 -m tools.research.final_eval options      # writes final_eval_options.json from the freeze files
    python3 -m tools.research.final_eval plan         # lists the cells in run order, runs nothing
    python3 -m tools.research.final_eval run          # serial cells, memory gate, validity, AutoGluon log check
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import time
from pathlib import Path

import numpy as np

from tools.research.datasets import REPO
from tools.research.sys_check import SWAP_OUT_MAX_PAGES, _clean_tmp, _meminfo, _release_parent_memory

LABEL = "vs_autogluon_v1_final"
DOCS = REPO / "docs" / "research"
OPTIONS = DOCS / "final_eval_options.json"
ORDER_SEED = 20261105
GATE_GIB = 9.0
MIN_DISK_GB, MIN_DISK_XL_START_GB = 15.0, 25.0  # Amendment 7 addendum (reviewer B4)
GPU_SYSTEMS = {"vixana_g1_2@final", "autogluon163gpu", "autogluon163gpu@raw", "vixana_stack_g2",
               "vixana_next_g",  # compressed cycle (added 2026-11-10, after the final evaluation)
               "vixana_g1_2@tb", "vixana_g1_2@tb_icl", "kumo_only", "kumo_only@full", "autogluon163gpu@cap12", "vixana_g1_2@tb_cap12",
               "vixana_agents_v5", "vixana_agents_v5@off"}  # v2_fair_v1 (2026-12-03)
V6_GPU = {"v6_0_gpu_on", "v6_0_gpu_off", "v6_0_gpu_prior"}  # V6.0 (vixana_core_v6_0_spec.md §6)


def _is_gpu(system: str) -> bool:
    """GPU cells: the named systems, plus every V6 G arm with any plan suffix ("v6_0_gpu_off@laneoff")."""
    return system in GPU_SYSTEMS or system.split("@")[0] in V6_GPU


SYSTEMS = ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163", "autogluon163@raw", "autogluon163gpu",
           "autogluon163gpu@raw"]
# Amendment 6: binding metric and resolved positive class of the 14 reserve tasks.
RESERVE = {45035: ("roc_auc", "1"), 45038: ("roc_auc", "1"), 45039: ("roc_auc", "1"), 44125: ("roc_auc", "h"),
           470: ("roc_auc", "away"), 23512: ("roc_auc", "0"), 24: ("roc_auc", "p"), 312: ("roc_auc", "1"),
           1046: ("roc_auc", "0"), 1479: ("roc_auc", "1"), 60: ("log_loss", None), 23380: ("log_loss", None),
           45043: ("mae", None), 44145: ("mae", None)}
# Amendment 7 item 15: an AutoGluon memory skip is machine-limited when the available memory AutoGluon logged at the
# skip is below the registered cap (GiB, as AutoGluon prints it); a GPU out-of-memory error only when the card was
# not free at cell start (item 16). Applies to passed and failed cells alike.
CAP_GIB = {"reserve": 6.0, "XL": 12.0}
AG_SKIP = re.compile(r"Estimated to require ([\d.]+) GB out of ([\d.]+) GB available memory")
GPU_OOM = ("CUDA out of memory", "OutOfMemoryError")
# Amendment 7 addendum: a failure caused by a full disk is machine-limited for any system.
DISK_ERROR = ("No space left", "ENOSPC", "Errno 28")


def write_options() -> None:
    """The six arms, each taken from its freeze file or registered key and checked against it (the first G smoke
    start lacked the nested core_g1 routes: never again by hand)."""
    reg = json.loads((DOCS / "vs_autogluon_options.json").read_text())
    g = json.loads((DOCS / "core_g1_final_freeze.json").read_text())["options"]
    c = json.loads((DOCS / "core_v5_7_1_final_freeze.json").read_text())["options"]
    assert g["core_g1"] == reg["vixana_g1_2"]["core_g1"] and c == reg["vixana_core_v5_7_1"]
    assert (g["nn_fix"], g["small_tabicl_rows"], g["lane_guard"]) == (False, 0, "rows")
    out = {"_design": "vs_autogluon_v1 final evaluation (Amendments 4, 6, 7). Written by final_eval.write_options "
                      "from core_g1_final_freeze.json, core_v5_7_1_final_freeze.json and vs_autogluon_options.json.",
           "framework_budget": reg["framework_budget"], "framework_budget_xl": reg["framework_budget_xl"],
           "vixana_g1_2@final": g, "vixana_core_v5_7_1": c,
           "autogluon163": reg["autogluon163"], "autogluon163@raw": {**reg["autogluon163"], "ag_raw_strings": True},
           "autogluon163gpu": reg["autogluon163gpu"],
           "autogluon163gpu@raw": {**reg["autogluon163gpu"], "ag_raw_strings": True}}
    OPTIONS.write_text(json.dumps(out, indent=1))
    print(f"wrote {OPTIONS}")


def tasks() -> list[dict]:
    """Reserve first (smallest first), then XL (smallest first)."""
    from tools.research import gpu_unseen, vs_ag
    gu = {t["did"]: t for t in json.loads((DOCS / "gpu_unseen_v1.json").read_text())["tasks"]}
    reserve = sorted((gu[d] for d in RESERVE), key=lambda t: t["n"])
    xl = sorted(vs_ag._rows("XL"), key=lambda t: t["n"])
    out = [{"part": "reserve", "did": t["did"], "name": t["name"], "n": t["n"], "spec": RESERVE[t["did"]],
            "folds": [0, 1, 2], "split": gpu_unseen.splits} for t in reserve]
    out += [{"part": "XL", "did": t["did"], "name": t["name"], "n": t["n"], "spec": None, "row": t,
             "folds": [0], "split": vs_ag.make_splits([t])} for t in xl]
    return out


def cells() -> list[tuple[dict, int, str]]:
    """Task by task, fold by fold, the six systems in a seeded permutation per task and fold."""
    rng = np.random.default_rng(ORDER_SEED)
    return [(t, f, s) for t in tasks() for f in t["folds"] for s in rng.permutation(SYSTEMS).tolist()]


def _memory_skip(cell: Path, cap_gib: float, gpu_at_start: dict | None = None) -> dict:
    """Item 15 (revised): every AutoGluon memory skip with the available memory it logged; limited if any is below the
    registered cap. A GPU out-of-memory error is limited only if the card was not free at cell start (< 95% of its
    memory free); otherwise it is AutoGluon's own behaviour on the registered 4 GB card."""
    log = cell / "autogluon_log.txt"
    text = log.read_text(errors="ignore") if log.exists() else ""
    skips = [{"required_gb": float(a), "available_gb": float(b)} for a, b in AG_SKIP.findall(text)]
    gpu_oom = any(k in text for k in GPU_OOM)
    g = gpu_at_start or {}
    card_busy = "free_mib" in g and g["free_mib"] < 0.95 * g["total_mib"]  # the gate never starts without a reading
    return {"skips": skips, "gpu_oom": gpu_oom, "gpu_card_busy_at_start": card_busy,
            "limited": (gpu_oom and card_busy) or any(x["available_gb"] < cap_gib for x in skips)}


def _disk_error(cell: Path, rec: dict) -> bool:
    log = cell / "autogluon_log.txt"
    text = (log.read_text(errors="ignore") if log.exists() else "") + str(rec.get("stderr_tail", "")) + \
        str(rec.get("score_error", "")) + json.dumps(rec.get("system_output") or {}, default=str)[-4000:]
    return any(k in text for k in DISK_ERROR)


# vs_autogluon_v2 Amendment 3 item 2/3: machine-limited = cgroup oom_kill > 0 (every system) or, for the four added
# systems, an out-of-memory error in the system's own output; runner fault = a failure in our harness code
# (label mapping, dtype conversion) or a scoring error on predictions the system delivered. Everything else fails.
V2_ADDED = ("flaml280", "h2o", "lightautoml", "mljar")
V2_OOM_TEXT = ("MemoryError", "OutOfMemoryError", "java.lang.OutOfMemory", "Cannot allocate memory", "std::bad_alloc",
               "out of memory", "Out of memory")


def innermost_frame(tb: str) -> str | None:
    """File path of the last frame of a formatted Python traceback (None if there is none)."""
    files = re.findall(r'^\s*File "([^"]+)", line \d+', tb or "", flags=re.M)
    return files[-1] if files else None


def _classify_v2(spec: dict, rec: dict, cell: Path) -> dict:
    """Receipt-only classification (Amendment 4 addendum 1). Runner fault only when the innermost traceback frame is in
    tools/research/ and not in site-packages; any other failure, scoring errors on delivered predictions included, is a
    failure of that system. A missing kill record is unknown, never zero kills."""
    kill = rec.get("cgroup_kill_record")
    oom_kill = int((kill or {}).get("oom_kill", 0))
    out = rec.get("system_output") or {}
    text = str(out.get("error", "")) + str(out.get("traceback", "")) + str(rec.get("stderr_tail", ""))
    log_oom: list[str] = []
    if spec["system"].split("@")[0] in V2_ADDED:
        log_oom = [k for k in V2_OOM_TEXT if k in text]
        for f in ("h2o.log", "automl.log"):
            if (cell / f).exists():
                log_oom += [k for k in V2_OOM_TEXT if k in (cell / f).read_text(errors="ignore")]
    failed = rec["status"] != "PASS"
    frame = innermost_frame(str(out.get("traceback", "")))
    harness = bool(frame and "/tools/research/" in frame and "site-packages" not in frame)
    limited = failed and (oom_kill > 0 or bool(log_oom))
    return {"cgroup_kill_record": kill, "kill_record_missing": kill is None, "oom_kill": oom_kill,
            "log_oom": sorted(set(log_oom)), "machine_limited": limited,
            "h2o_heap_oom": limited and spec["system"].split("@")[0] == "h2o" and oom_kill == 0 and bool(log_oom),
            "memory_peak_bytes": (kill or {}).get("memory_peak_bytes"), "cap_mb": spec.get("memory_mb"),
            "runner_fault": failed and not limited and harness, "innermost_frame": frame}


def _rss_kb() -> int:
    return int(next(x for x in open("/proc/self/status") if x.startswith("VmRSS")).split()[1])


SPAWNER_MAX_KB = 300 * 1024  # item 17: the process that spawns a child holds < 300 MB


def _power_state(cpus: list[int]) -> dict:
    """Item 18: the machine's power state at cell start (tuned profile, platform profile, turbo, governor, energy
    preference, AC, and a frequency sample on the cell's CPUs)."""
    import subprocess

    def read(path: str) -> str:
        try:
            return Path(path).read_text().strip()
        except OSError:
            return ""
    try:
        tuned = subprocess.run(["tuned-adm", "active"], capture_output=True, text=True, timeout=30).stdout
        tuned = tuned.split(":", 1)[1].strip() if ":" in tuned else tuned.strip()
    except Exception:
        tuned = ""
    ac = [read(str(x / "online")) for x in Path("/sys/class/power_supply").glob("AC*")]
    return {"tuned": tuned, "platform_profile": read("/sys/firmware/acpi/platform_profile"),
            "no_turbo": read("/sys/devices/system/cpu/intel_pstate/no_turbo"),
            "governor": {c: read(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_governor") for c in cpus},
            "energy_preference": {c: read(f"/sys/devices/system/cpu/cpu{c}/cpufreq/energy_performance_preference") for c in cpus},
            "ac_online": ac[0] if ac else "", "mhz": {c: int(read(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq") or 0) // 1000 for c in cpus}}


def _power_ok(ps: dict) -> bool:
    return ps["tuned"] == "balanced" and ps["no_turbo"] == "0" and ps["ac_online"] == "1"


def _gpu_mem() -> dict:
    import subprocess
    try:
        used, free, total, reserved = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free,memory.total,memory.reserved", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=30).stdout.strip().split(",")
        # the driver keeps ~364 MiB reserved on the GTX 1650 (never "used" by a process), so "free" for items 16-17 is
        # total - used: the card counts as free when processes use < 5% of it
        return {"used_mib": int(used), "nvidia_free_mib": int(free), "total_mib": int(total),
                "reserved_mib": int(reserved), "free_mib": int(total) - int(used)}
    except Exception as exc:
        return {"error": str(exc)[:80]}


def prepare(spec: dict) -> dict:
    """Runs in a short-lived subprocess, one per cell (reviewer ruling: the long-lived loop never holds table data).
    Builds the child bundle exactly as ``dev_suite.run`` does, writes it as ``execute_isolated`` does (same pickle
    call), and returns the small facts the loop needs to score and write the receipt."""
    import pickle

    from tools.research import vs_ag
    from tools.research.dev_suite import DEV_SEED_RULE, folds, load_dev
    from tools.research.run_fold import COMPARATOR_NAMES, EXECUTION_CLASS, derive_slot_seed, sha256_file
    kind, did, f, system = spec["kind"], spec["did"], spec["fold"], spec["system"]
    if kind == "reserve":
        from tools.research.gpu_unseen import splits
        data = load_dev(did, RESERVE[did])
        tr, te = splits(data)[f]
    elif kind == "corpus":  # stacking cycle: corpus_v1 tables, dev_suite's seeded 3-fold split (corpus.FOLDS)
        from tools.research import corpus
        data = load_dev(did, tuple(spec["dspec"]))
        tr, te = folds(data, corpus.FOLDS)[f]
    elif kind == "v2":  # vs_autogluon_v2: the sealed set (draw + fill), seeded splits, positive class by the registered rule
        from tools.research import vs_ag_v2
        row = spec.get("row") or next(r for r in vs_ag_v2.v2_rows() if r["did"] == did)  # "row": design-table smoke
        data = load_dev(did, vs_ag.specs([row])[did])
        tr, te = vs_ag.make_splits([row])(data)[f]
    elif kind == "fd1":  # fresh_descriptive_v1: stored tables (fresh_descriptive.load), v2's seeded split rule and MINORITY rule
        from tools.research import fresh_descriptive as fd
        data = fd.load(did)
        tr, te = vs_ag.make_splits([fd.row(did)])(data)[f]
    elif kind in ("XL", "S"):
        row = next(r for r in vs_ag._rows(kind) if r["did"] == did)
        data = load_dev(did, vs_ag.specs([row])[did])
        tr, te = vs_ag.make_splits([row])(data)[f]
    else:  # gen_xl engineering smoke, as sys_check.run_xl
        from tools.research.sys_check import _drop_missing, _specs
        _, specs = _specs([f"gen:{did}"])
        data = load_dev(did, specs.get(did))
        tr, te = _drop_missing(folds(data)[:1], data)[f]
    options = json.loads(Path(spec.get("options_file") or OPTIONS).read_text())  # compressed cycle: own options file
    options = {**options, "framework_budget": spec["budget"]}
    run_dir = REPO / "artifacts" / "research_runs" / spec["label"] / f"dev_{did}" / f"fold{f}" / system
    run_dir.mkdir(parents=True, exist_ok=True)
    base = system.split("@")[0]
    seed = derive_slot_seed(DEV_SEED_RULE, did, COMPARATOR_NAMES.get(base, base.upper()), 0, f, 42)
    ids = [str(i) for i in range(len(data["targets"]))]
    bundle = {
        "execution_class": EXECUTION_CLASS, "openml_task_id": did, "task_type": data["task_type"],
        "target": data["target"], "metric_id": data["metric"], "class_order": data["class_order"],
        "positive_class": data["positive"], "seed": seed, "threads": 2,
        "dataset_sha256": data["sha256"], "train_row_ids": [ids[i] for i in tr],
        "eval_row_ids": [ids[i] for i in te],
        "train_features": {c: [v[i] for i in tr] for c, v in data["features"].items()},
        "train_targets": [data["targets"][i] for i in tr],
        "eval_features": {c: [v[i] for i in te] for c, v in data["features"].items()},
        "framework_budget_seconds": options.get("framework_budget"), "scratch_dir": str(run_dir),
        **options.get(system, {}), **spec.get("bundle_extra", {}),
    }
    if "eval_targets" in bundle:
        raise RuntimeError("held-out targets must not be written into a child bundle")
    bundle_path = run_dir / "input_bundle.pkl"
    with bundle_path.open("wb") as fh:
        pickle.dump(bundle, fh, protocol=pickle.HIGHEST_PROTOCOL)
    guard = None
    if base == "vixana_g1_2":  # reviewer ruling 2: the guard's evaluation, from the frozen function and constants
        from tools.research.systems import KUMO_BASE_S, KUMO_CELL_S, LANE_MARGIN, _lane_guard
        gpu = dict(bundle.get("core_g1", {}).get("gpu", {}))
        n, cols_in = len(bundle["train_targets"]), len(bundle["train_features"])
        rows, cols = min(int(0.8 * n), gpu.get("gpu_context_rows") or 8000), min(cols_in, gpu.get("gpu_max_features", 300))
        projected = KUMO_BASE_S + KUMO_CELL_S * rows * cols
        allowed = LANE_MARGIN * gpu.get("gpu_share", 0.6) * spec["budget"]
        _, tag = _lane_guard(bundle, gpu)
        guard = tag or f"guard: fits (projected {projected:.0f} s <= {allowed:.0f} s)"
    from tools.research.run_fold import environment
    return {"bundle_sha256": sha256_file(bundle_path), "eval_row_ids": bundle["eval_row_ids"],
            "environment": environment(),
            "truth": [data["targets"][i] for i in te], "metric": data["metric"], "class_order": data["class_order"],
            "positive": data["positive"], "seed": seed,
            "bundle_options": {**options.get(system, {}), **spec.get("bundle_extra", {})},
            "task": {"name": f"dev_{did}", "dataset_id": did, "dataset_name": data["name"],
                     "metric_id": data["metric"], "task_type": data["task_type"]}, "guard": guard}


def _scope_procs(scope: str) -> int:
    """Processes still in a cell's scope cgroup (0 when the scope is gone)."""
    import subprocess
    cg = subprocess.run(["systemctl", "--user", "show", "-p", "ControlGroup", "--value", f"{scope}.scope"],
                        capture_output=True, text=True).stdout.strip()
    procs = Path("/sys/fs/cgroup") / cg.lstrip("/") / "cgroup.procs" if cg else None
    try:
        return len(procs.read_text().split()) if procs else 0
    except OSError:
        return 0


def _execute_prepared(run_dir: Path, system: str, *, cpus: int, memory_mb: int, time_limit: int,
                      cpu_offset: int, spec_kill_record: bool = False, cpu_set: list[int] | None = None,
                      oom_policy: str | None = None, anon_sample: bool = False) -> dict:
    """``run_fold.execute_isolated`` from the point after the bundle is written (same command, scope, limits and
    evidence); the bundle was written by ``prepare``. Records the spawning process's RSS."""
    import os
    import resource
    import subprocess
    import sys

    from tools.research.run_fold import EXECUTION_CLASS, INTERPRETERS, NEEDS_LOOPBACK, NEEDS_OLLAMA, OLLAMA_NS
    base_system = system.split("@")[0]
    bundle_path = run_dir / "input_bundle.pkl"
    child_out = run_dir / "child_output.json"
    child_out.unlink(missing_ok=True)
    if cpu_set is None:  # cpu_screen_v1 lanes pass an explicit SMT pair, e.g. [1, 5]
        cpu_set = sorted(os.sched_getaffinity(0))[cpu_offset:cpu_offset + cpus]
    if len(cpu_set) != cpus:
        raise RuntimeError("requested CPU range is not available")
    env = {**os.environ, "OMP_NUM_THREADS": str(cpus), "OPENBLAS_NUM_THREADS": str(cpus), "MKL_NUM_THREADS": str(cpus),
           "PYTHONHASHSEED": "0", "PYTHONPATH": str(REPO), "VIXANA_EXECUTION_CLASS": EXECUTION_CLASS}
    cmd = [str(INTERPRETERS.get(base_system, sys.executable)), "-m", "tools.research.child", base_system,
           str(bundle_path), str(child_out)]
    if base_system in NEEDS_LOOPBACK:  # H2O's JVM needs the loopback interface (as run_fold.execute_isolated)
        cmd = ["unshare", "--net", "--map-root-user", "sh", "-c", 'ip link set lo up && exec "$@"', "sh", *cmd]
    elif base_system in NEEDS_OLLAMA:  # v5_agents_v1: loopback port 11434 forwarded to the host Ollama, nothing else
        cmd = [*OLLAMA_NS, *cmd]
    else:
        cmd = ["unshare", "--net", "--map-current-user", *cmd]  # no other system needs loopback
    # item 17 addendum: a named scope, stopped as a whole after the cell (pass, timeout or crash)
    scope = "vixana-cell-" + re.sub(r"[^A-Za-z0-9_-]", "_", f"{run_dir.parent.parent.name}-{run_dir.parent.name}-{system}") \
        + f"-{int(time.time())}"
    kill_file = run_dir / "cgroup_kill_record.txt"
    kill_file.unlink(missing_ok=True)
    policy = oom_policy or ("continue" if spec_kill_record else None)
    if spec_kill_record:  # vs_autogluon_v2 (reviewer note on XL): memory.events and memory.peak read from inside the
        # scope after the cell command ends, so a kill is established, not inferred. The shell is not the OOM victim.
        cmd = ["sh", "-c", 'cg=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup); "$@"; rc=$?; '
                           '{ echo "[events]"; cat "$cg/memory.events"; echo "[peak]"; cat "$cg/memory.peak"; } > "$KILL_FILE" 2>&1; '
                           'exit $rc', "sh", *cmd]
        env = {**env, "KILL_FILE": str(kill_file)}
    cmd = ["systemd-run", "--user", "--scope", "--quiet", f"--unit={scope}", "-p", f"MemoryMax={memory_mb}M",
           "-p", "MemorySwapMax=0", "-p", "TasksMax=1024", f"--setenv=KILL_FILE={kill_file}",
           # systemd's default OOMPolicy=stop stops the whole scope after a kill, taking the recording shell with it.
           # cpu_screen_v1 correction: the policy is now explicit per spec ("stop" | "continue"); v2 keeps "continue".
           *(["-p", f"OOMPolicy={policy}"] if policy else []), "--", *cmd]

    def limit() -> None:
        os.sched_setaffinity(0, cpu_set)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    spawner_rss_kb = _rss_kb()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.perf_counter()
    timed_out = False
    sampler = _AnonSampler(scope) if anon_sample else None  # V6 kind: anon memory of the scope, read from outside it
    try:
        proc = subprocess.run(cmd, cwd=REPO, env=env, preexec_fn=limit, capture_output=True, text=True,
                              timeout=time_limit)
        exit_code, stderr_tail = proc.returncode, proc.stderr[-4000:]
    except subprocess.TimeoutExpired as exc:
        timed_out, exit_code = True, None
        stderr_tail = (exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or ""))[-4000:]
    wall = time.perf_counter() - t0
    anon = sampler.stop(run_dir) if sampler else None
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    leftover_before = _scope_procs(scope)
    subprocess.run(["systemctl", "--user", "stop", f"{scope}.scope"], capture_output=True, timeout=120)
    leftover_after = _scope_procs(scope)
    bundle_path.unlink(missing_ok=True)
    output = json.loads(child_out.read_text()) if child_out.exists() else {"child_status": "NO_OUTPUT"}
    kill = _read_kill_record(kill_file) if spec_kill_record else None
    journal = _journal_kills(scope)
    pid_file = run_dir / "child_pid.txt"
    main_pid = int(pid_file.read_text()) if pid_file.exists() else None
    pid_file.unlink(missing_ok=True)
    for v in journal["victims"]:
        v["role"] = "unknown" if main_pid is None else ("main" if v["pid"] == main_pid else "worker")
    journal["main_pid"] = main_pid
    if journal["oom_kill"] and not (kill or {}).get("oom_kill"):
        # cpu_screen_v1 correction: under OOMPolicy=stop the in-scope recorder dies with the scope, so the kill is
        # established from the journal (systemd result + kernel victim lines) instead of read as "no kill"
        kill = {**(kill or {}), "oom_kill": journal["oom_kill"], "source": "journal"}
    return {
        "anon": anon, "kill_record": kill, "journal_kill": journal, "oom_policy": policy, "output": output, "stderr_tail": stderr_tail, "timed_out": timed_out, "spawner_rss_kb": spawner_rss_kb,
        "scope": {"unit": scope, "procs_before_stop": leftover_before, "procs_after_stop": leftover_after},
        "isolation": {"network_namespace": True, "uid": os.getuid(), "cpu_affinity": cpu_set,
                      "cgroup_memory_max_mb": memory_mb, "cgroup_swap_max": 0, "wall_deadline_seconds": time_limit},
        "resources": {"wall_seconds": wall, "child_user_cpu_seconds": after.ru_utime - before.ru_utime,
                      "child_sys_cpu_seconds": after.ru_stime - before.ru_stime,
                      "child_peak_rss_bytes": output.get("child_peak_rss_bytes"), "timed_out": timed_out,
                      "exit_code": exit_code},
    }


class _AnonSampler:
    """V6.0 (spec §3.3): the cost model's memory target is the cell scope's anonymous memory (cgroup ``memory.stat``
    ``anon``; page cache excluded). A thread in the spawner reads it every 0.2 s from outside the scope, so the cell
    pays nothing for it; the peak and a 1 s series are written next to the receipt."""

    PERIOD = 0.2

    def __init__(self, scope: str) -> None:
        import os
        import threading
        uid = os.getuid()
        self.path = Path(f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/{scope}.scope/memory.stat")
        self.peak, self.series, self.samples, self.t0 = 0, [], 0, time.perf_counter()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        last_series = -1.0
        while not self._stop.wait(self.PERIOD):
            try:
                text = self.path.read_text()
            except OSError:  # the scope is not there yet, or already gone
                continue
            for line in text.splitlines():
                if line.startswith("anon "):
                    v = int(line.split()[1])
                    self.peak, self.samples = max(self.peak, v), self.samples + 1
                    t = time.perf_counter() - self.t0
                    if t - last_series >= 1.0:
                        self.series.append([round(t, 1), v])
                        last_series = t
                    break

    def stop(self, run_dir: Path) -> dict:
        self._stop.set()
        self._thread.join(timeout=2.0)
        (run_dir / "anon_series.json").write_text(json.dumps(self.series))
        return {"anon_peak_bytes": self.peak, "samples": self.samples, "period_s": self.PERIOD}


def _journal_kills(scope: str) -> dict:
    """cgroup OOM kills of one cell scope from the journal: the systemd unit result and the kernel's victim lines (name,
    pid, anon-rss), so a killed lane worker ('python') is told apart from the main process ('python3.14')."""
    import subprocess
    unit = subprocess.run(["journalctl", "--user", "-u", f"{scope}.scope", "-o", "cat", "--no-pager"],
                          capture_output=True, text=True, timeout=60).stdout
    kern = subprocess.run(["journalctl", "-k", "--since", "-3h", "-o", "cat", "--no-pager", "--grep", scope],
                          capture_output=True, text=True, timeout=60).stdout
    pids = re.findall(r"task_memcg=\S*" + re.escape(scope) + r"\.scope,task=([^,]+),pid=(\d+)", kern)
    victims = []
    for name, pid in pids:
        k = subprocess.run(["journalctl", "-k", "--since", "-3h", "-o", "cat", "--no-pager", "--grep",
                            rf"Killed process {pid} "], capture_output=True, text=True, timeout=60).stdout
        m = re.search(r"anon-rss:(\d+)kB", k)
        victims.append({"task": name, "pid": int(pid), "anon_rss_kb": int(m.group(1)) if m else None})
    return {"oom_kill": max(len(victims), int("Failed with result 'oom-kill'" in unit)),
            "unit_result_oom_kill": "Failed with result 'oom-kill'" in unit, "victims": victims}


def _read_kill_record(path: Path) -> dict | None:
    """memory.events (oom, oom_kill, ...) and memory.peak as written by the in-scope wrapper; None if absent."""
    if not path.exists():
        return None
    out: dict = {}
    section = None
    for line in path.read_text().splitlines():
        if line.startswith("["):
            section = line.strip("[]")
        elif section == "events" and len(line.split()) == 2:
            k, v = line.split()
            out[k] = int(v) if v.isdigit() else v
        elif section == "peak" and line.strip().isdigit():
            out["memory_peak_bytes"] = int(line)
    return out or None


def _one_cell(spec: dict) -> dict:
    """prepare (subprocess) -> child (spawned by this loop with no table data) -> score -> receipt, as dev_suite.run."""
    import subprocess
    import sys

    from tools.research.run_fold import score_output
    run_dir = REPO / "artifacts" / "research_runs" / spec["label"] / f"dev_{spec['did']}" / f"fold{spec['fold']}" / spec["system"]
    prep = subprocess.run([sys.executable, "-m", "tools.research.final_eval", "prepare", json.dumps(spec)], cwd=REPO,
                          capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": str(REPO)})
    if prep.returncode:
        raise RuntimeError(f"prepare failed: {prep.stderr[-2000:]}")
    meta = json.loads(prep.stdout.strip().splitlines()[-1])
    start = _meminfo()
    ex = _execute_prepared(run_dir, spec["system"], cpus=2, memory_mb=spec["memory_mb"], time_limit=spec["time_limit"],
                           cpu_offset=0 if _is_gpu(spec["system"]) else 2,
                           spec_kill_record=spec["kind"] in ("v2", "fd1") or bool(spec.get("kill_record")),
                           cpu_set=spec.get("cpu_set"), oom_policy=spec.get("oom_policy"),
                           anon_sample=bool(spec.get("anon_sample")))
    end = _meminfo()
    scored, err = score_output(ex["output"], meta["eval_row_ids"], meta["truth"], meta["metric"], meta["class_order"],
                               meta["positive"], run_dir)
    receipt = {"schema": "vixana.research.dev-cell-receipt/1", "execution_class": "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED",
               "status": "PASS" if scored else ("TIMEOUT" if ex["timed_out"] else "FAILED"),
               "task": meta["task"], "official_fold": {"fold": spec["fold"]}, "system": spec["system"], "seed": meta["seed"],
               "bundle_options": meta["bundle_options"], "independent_score": scored, "score_error": err, "semantic": None,
               "resources": ex["resources"], "isolation": ex["isolation"], "system_output": ex["output"],
               "stderr_tail": ex["stderr_tail"][-1500:], "environment": meta["environment"],
               "bundle_sha256": meta["bundle_sha256"], "spawner_rss_kb": ex["spawner_rss_kb"], "lane_guard": meta["guard"],
               "scope": ex["scope"], "cgroup_kill_record": ex.get("kill_record"), "journal_kill": ex.get("journal_kill"),
               "oom_policy": ex.get("oom_policy"), "anon": ex.get("anon")}
    (run_dir / "receipt.json").write_text(json.dumps(receipt, indent=2, default=str))
    print(f"dev_{spec['did']} fold{spec['fold']} {spec['system']}: {receipt['status']} "
          f"{scored['value'] if scored else err} {ex['resources']['wall_seconds']:.1f}s", flush=True)
    return {"receipt": receipt, "start": start, "end": end, "run_dir": run_dir}


def run_cells(specs: list[dict], label: str) -> None:
    """Amendment 7 per cell: gates (memory 9 GiB, disk 15 GB; 25 GB before the first XL cell), validity, AutoGluon
    log classification (item 15), disk errors (item 10), one re-run, verdict record."""
    out_root = REPO / "artifacts" / "research_runs" / label
    env_root = out_root / "cell_env"
    env_root.mkdir(parents=True, exist_ok=True)
    gate = int(GATE_GIB * 1024 * 1024)
    for spec in specs:
        spec = {**spec, "label": label}
        record = env_root / f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if record.exists():
            continue
        if spec["kind"] == "XL" and not any(json.loads(r.read_text()).get("part") == "XL" for r in env_root.glob("*.json")):
            while shutil.disk_usage(REPO).free < MIN_DISK_XL_START_GB * 1e9:  # XL starts only with >= 25 GB free
                time.sleep(60)
        attempts = []
        for attempt in (1, 2):
            _release_parent_memory()
            waited, cleaned = 0, _clean_tmp()
            min_disk = spec.get("min_disk_gb", MIN_DISK_GB)  # 15 GB for counted cells; dev cells (smoke, identity) 4 GB
            gpu_wait = power_wait = 0
            if _rss_kb() > SPAWNER_MAX_KB:  # ruling 1: a hard check, never spawn from a heavy loop
                print(f"{time.strftime('%H:%M')} STOP: spawner {_rss_kb() // 1024} MB > 300 MB before {spec['did']} "
                      f"fold{spec['fold']} {spec['system']}", flush=True)
                raise SystemExit(3)
            cpus = [0, 1] if _is_gpu(spec["system"]) else [2, 3]
            while True:  # gates: memory, disk, a good GPU reading with the card free (items 16-17), power (item 18)
                gpu, power = _gpu_mem(), _power_state(cpus)
                gpu_ok = "free_mib" in gpu and gpu["free_mib"] >= 0.95 * gpu["total_mib"]
                if _meminfo()["mem_available_kb"] >= gate and shutil.disk_usage(REPO).free >= min_disk * 1e9 and gpu_ok \
                        and _power_ok(power):
                    break
                gpu_wait += 0 if gpu_ok else 30
                power_wait += 0 if _power_ok(power) else 30
                time.sleep(30)
                waited += 30
            if gpu_wait or power_wait:
                print(f"{time.strftime('%H:%M')} waited {gpu_wait} s for the GPU and {power_wait} s for the power state "
                      f"before {spec['did']} fold{spec['fold']} {spec['system']}", flush=True)
            got = _one_cell(spec)
            rec, start, end, cell = got["receipt"], got["start"], got["end"], got["run_dir"]
            sc = rec.get("scope") or {}
            while sc.get("procs_after_stop") and _scope_procs(sc["unit"]):  # survivors: wait, and log it
                print(f"{time.strftime('%H:%M')} scope {sc['unit']} still has processes after stop; waiting", flush=True)
                time.sleep(30)
            peak = int(rec["resources"].get("child_peak_rss_bytes") or 0)
            swapped = end.get("pswpout", 0) - start.get("pswpout", 0)
            power_end = _power_state(cpus)  # item 18: a power change during the cell invalidates it, like swap
            power_same = all(power_end[k] == power[k] for k in ("tuned", "no_turbo", "ac_online"))
            valid = swapped <= SWAP_OUT_MAX_PAGES and peak < start["mem_available_kb"] * 1024 and power_same
            ag_mem = _memory_skip(cell, spec["cap_gib"], gpu) if spec["system"].startswith("autogluon") else None
            mem_skip = bool(ag_mem and ag_mem["limited"])
            v2c = _classify_v2(spec, rec, cell) if spec["kind"] in ("v2", "fd1") else None
            mem_skip = mem_skip or bool(v2c and v2c["machine_limited"])
            disk = rec["status"] != "PASS" and _disk_error(cell, rec)
            attempts.append({"attempt": attempt, "waited_seconds": waited, "tmp_removed": cleaned, "start": start,
                             "end": end, "gpu_at_start": gpu, "gpu_wait_seconds": gpu_wait,
                             "power_at_start": power, "power_at_end": power_end, "power_unchanged": power_same,
                             "power_wait_seconds": power_wait,
                             "spawner_rss_kb": rec["spawner_rss_kb"], "scope": rec.get("scope"),
                             "pswpout_delta": swapped, "child_peak_rss_bytes": peak, "valid": valid,
                             "autogluon_memory_skip": mem_skip, "autogluon_memory": ag_mem, "disk_error": disk, "v2_class": v2c,
                             "status": rec["status"], "lane_guard": rec.get("lane_guard")})
            if valid and not mem_skip and not disk:
                break
            shutil.move(str(cell), str(out_root / f"invalid_dev_{spec['did']}_fold{spec['fold']}_{spec['system']}_attempt{attempt}"))
        last = attempts[-1]
        verdict = "valid" if last["valid"] and not last["autogluon_memory_skip"] and not last["disk_error"] \
            else "machine-memory-limited"
        if verdict == "valid" and (last.get("v2_class") or {}).get("runner_fault"):
            verdict = "runner-fault"  # excluded from the pair and reported, never counted as a win
        record.write_text(json.dumps({"part": spec["kind"], "did": spec["did"], "fold": spec["fold"],
                                      "system": spec["system"], "gate_gib": GATE_GIB, "verdict": verdict,
                                      "attempts": attempts}, indent=1))
        print(f"{time.strftime('%H:%M')} {spec['kind']} {spec['did']} fold{spec['fold']} {spec['system']}: "
              f"{last['status']} {verdict} (spawner {last['spawner_rss_kb'] // 1024} MB)", flush=True)


def final_specs() -> list[dict]:
    opts = json.loads(OPTIONS.read_text())
    return [{"kind": t["part"], "did": t["did"], "fold": f, "system": s,
             "budget": opts["framework_budget_xl"] if t["part"] == "XL" else opts["framework_budget"],
             "memory_mb": 12288 if t["part"] == "XL" else 6144, "time_limit": 3600 if t["part"] == "XL" else 1800,
             "cap_gib": CAP_GIB[t["part"]]} for t, f, s in cells()]


CALIBRATION = [{"kind": "S", "did": 40705, "fold": 0, "system": "autogluon163", "budget": 300, "memory_mb": 6144,
                "time_limit": 1800, "cap_gib": 6.0, "min_disk_gb": 4.0},
               {"kind": "S", "did": 47063, "fold": 0, "system": "vixana_core_v5_7_1", "budget": 300, "memory_mb": 6144,
                "time_limit": 1800, "cap_gib": 6.0, "min_disk_gb": 4.0}]
CALIBRATION_BOUNDS = {"NeuralNetTorch_BAG_L1": 46.0, "NeuralNetFastAI_BAG_L1": 13.0, "LightGBMLarge_BAG_L1": 24.0}


def _ag_fit_times(log: Path) -> dict[str, float]:
    times, model = {}, None
    for line in log.read_text(errors="ignore").splitlines():
        m = re.match(r"Fitting model: (\S+) \.\.\.", line)
        if m:
            model = m.group(1)
        m = re.search(r"([\d.]+)s\s+= Training\s+runtime", line)
        if m and model:
            times[model] = float(m.group(1))
            model = None
    return times


def calibration_report() -> bool:
    """Item 18 pass criteria (registered before the cells ran): AutoGluon 40705 reaches NeuralNetFastAI_r191_BAG_L1
    (>= 16 L1 models); NeuralNetTorch / NeuralNetFastAI / LightGBMLarge fit times each <= 1.25 x the L-era 46 / 13 / 24 s;
    V5.7.1 47063 wall <= 95 s. Upper bounds only; a failure stops everything (no loosening)."""
    root = REPO / "artifacts" / "research_runs"
    new = _ag_fit_times(root / "power_calibration/dev_40705/fold0/autogluon163/autogluon_log.txt")
    old = _ag_fit_times(root / "vs_autogluon_v1/dev_40705/fold0/autogluon163/autogluon_log.txt")
    l1 = [m for m in new if m.endswith("_L1")]
    ag = json.loads((root / "power_calibration/dev_40705/fold0/autogluon163/receipt.json").read_text())
    n_models = ((ag.get("system_output") or {}).get("config") or {}).get("n_models") or 0
    # the L-era run had 15 L1 models + WeightedEnsemble_L2 = n_models 16
    checks = {"reaches NeuralNetFastAI_r191_BAG_L1": "NeuralNetFastAI_r191_BAG_L1" in new,
              f"n_models {n_models} >= 16 (15 L1 + L2)": n_models >= 16}
    for m, ref in CALIBRATION_BOUNDS.items():
        checks[f"{m} {new.get(m)} s <= {1.25 * ref:.1f} s"] = m in new and new[m] <= 1.25 * ref
    rec = json.loads((root / "power_calibration/dev_47063/fold0/vixana_core_v5_7_1/receipt.json").read_text())
    wall = rec["resources"]["wall_seconds"]  # harness wall, as the L-era 75.8 s reference
    checks[f"V5.7.1 47063 wall {wall:.1f} s <= 95 s"] = wall <= 95.0
    table = {"checks": checks, "pass": all(checks.values()), "autogluon_fit_times_new": new,
             "autogluon_fit_times_L_era": old, "l1_models_new": len(l1),
             "l1_models_L_era": len([m for m in old if m.endswith("_L1")])}
    (root / "power_calibration" / "calibration.json").write_text(json.dumps(table, indent=1))
    for k, v in checks.items():
        print("PASS" if v else "FAIL", k)
    print("CALIBRATION", "PASS" if table["pass"] else "FAIL")
    return table["pass"]


SMOKE = [{"kind": "gen_xl", "did": d, "fold": 0, "system": "vixana_g1_2@final", "budget": 1800, "memory_mb": 12288,
          "time_limit": 3600, "cap_gib": 12.0, "min_disk_gb": 4.0} for d in (41708, 45081)]
IDENTITY = [{"kind": "S", "did": d, "fold": 0, "system": s, "budget": 300, "memory_mb": 6144, "time_limit": 1800,
             "cap_gib": 6.0, "min_disk_gb": 4.0} for d in (40705, 47063) for s in ("vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163")]


def bundle_proof() -> None:
    """Reviewer ruling 3: the bundle written by ``prepare`` is byte-identical to the one the old path
    (``dev_suite.run`` -> ``execute_isolated``) would write. The old path runs with execute_isolated stubbed to hash the
    pickle and stop, so no system runs; both paths use the same label, so scratch_dir matches."""
    import hashlib
    import pickle
    import subprocess
    import sys

    from tools.research import dev_suite, gpu_unseen, vs_ag
    label = "bundle_proof_final_eval"
    opts = json.loads(OPTIONS.read_text())
    cases = [({"kind": "reserve", "did": 470, "fold": 1, "system": "vixana_core_v5_7_1", "budget": 300},
              {470: RESERVE[470]}, lambda d: gpu_unseen.splits(d)[:2]),
             ({"kind": "XL", "did": 43429, "fold": 0, "system": "autogluon163gpu@raw", "budget": 1800},
              vs_ag.specs([r for r in vs_ag._rows("XL") if r["did"] == 43429]),
              vs_ag.make_splits([r for r in vs_ag._rows("XL") if r["did"] == 43429]))]
    for spec, specs, split in cases:
        old = {}

        def stub(bundle, system, run_dir, **kw):  # earlier folds get an empty FAILED receipt in the proof folder
            if run_dir.parent.name == f"fold{spec['fold']}":
                old["sha"] = hashlib.sha256(pickle.dumps(bundle, protocol=pickle.HIGHEST_PROTOCOL)).hexdigest()
                raise StopIteration
            return {"output": {}, "timed_out": False, "resources": {"wall_seconds": 0.0}, "isolation": {},
                    "stderr_tail": ""}
        saved = dev_suite.execute_isolated
        dev_suite.execute_isolated = stub
        try:
            dev_suite.run([spec["system"]], label, [spec["did"]], {**opts, "framework_budget": spec["budget"]},
                          2, 0, 6144, 1800, specs=specs, split_fn=lambda d: split(d)[:spec["fold"] + 1])
        except StopIteration:
            pass
        finally:
            dev_suite.execute_isolated = saved
        out = subprocess.run([sys.executable, "-m", "tools.research.final_eval", "prepare", json.dumps({**spec, "label": label})],
                             cwd=REPO, capture_output=True, text=True)
        new = json.loads(out.stdout.strip().splitlines()[-1])["bundle_sha256"]
        run_dir = REPO / "artifacts" / "research_runs" / label / f"dev_{spec['did']}" / f"fold{spec['fold']}" / spec["system"]
        (run_dir / "input_bundle.pkl").unlink(missing_ok=True)
        print(spec["kind"], spec["did"], "fold", spec["fold"], spec["system"], "old", old.get("sha"), "new", new,
              "IDENTICAL" if old.get("sha") == new else "DIFFERENT")


def identity_compare() -> None:
    root = REPO / "artifacts" / "research_runs"
    old_name = {"vixana_g1_2@final": "vixana_g1_1"}
    out = []
    for c in IDENTITY:
        n_p = root / "identity_check_since_L" / f"dev_{c['did']}/fold0/{c['system']}/receipt.json"
        o_p = root / "vs_autogluon_v1" / f"dev_{c['did']}/fold0/{old_name.get(c['system'], c['system'])}/receipt.json"
        if not n_p.exists():
            continue
        def info(p):
            d = json.loads(p.read_text())
            o = d.get("system_output") or {}
            return {"status": d["status"], "seed": d["seed"], "score": (d["independent_score"] or {}).get("value"),
                    "route": o.get("route"), "members": sorted((o.get("ensemble_weights") or {}).keys()),
                    "best_single": o.get("best_single"),
                    "ag": {k: (o.get("config") or {}).get(k) for k in ("best_model", "n_models")}}
        n, o = info(n_p), info(o_p)
        out.append({"did": c["did"], "system": c["system"], "stage_s": o_p.parent.name, "new": n, "old": o,
                    "same_seed": n["seed"] == o["seed"], "same_members": n["members"] == o["members"],
                    "score_diff": None if None in (n["score"], o["score"]) else n["score"] - o["score"]})
        print(c["did"], c["system"], "seed", out[-1]["same_seed"], "members", out[-1]["same_members"],
              "diff", out[-1]["score_diff"], "|", n["route"], "vs", o["route"], n["ag"], o["ag"])
    (root / "identity_check_since_L" / "comparison.json").write_text(json.dumps(out, indent=1, default=str))


PRIMARY = (("vixana_g1_2@final", "autogluon163@raw", "GPU: G-final vs AutoGluon best (raw strings)"),
           ("vixana_g1_2@final", "autogluon163gpu@raw", "GPU: G-final vs AutoGluon extreme (raw strings)"),
           ("vixana_core_v5_7_1", "autogluon163@raw", "CPU: V5.7.1 vs AutoGluon best (raw strings)"))
SECONDARY = tuple((a, b.removesuffix("@raw"), t.replace("raw strings", "categories")) for a, b, t in PRIMARY)


def _cell(root: Path, did: int, f: int, system: str) -> tuple[float | None, str] | None:
    """(score or None if the run failed, verdict); None if the cell has not finished."""
    rec = root / "cell_env" / f"dev_{did}_fold{f}__{system}.json"
    if not rec.exists():
        return None
    verdict = json.loads(rec.read_text())["verdict"]
    d = json.loads((root / f"dev_{did}" / f"fold{f}" / system / "receipt.json").read_text()) \
        if verdict == "valid" else {"status": "LIMITED"}
    return (d["independent_score"]["value"] if d["status"] == "PASS" else None), verdict


def pair(a: str, b: str, part: str | None, completed_only: bool = False) -> dict:
    """The registered per-pair rule (vs_ag.gate: per task the mean over folds; a failed run takes the other system's
    score worsened by 10%) with Amendment 7: a fold where either cell is machine-memory-limited is left out of the
    pair; a task with no fold left is counted as memory-limited for the pair. ``completed_only`` (Amendment 4,
    extreme): only folds where b completed."""
    from scipy.stats import wilcoxon
    root = REPO / "artifacts" / "research_runs" / LABEL
    rel, rows, fails, limited, unfinished = [], [], {a: 0, b: 0}, [], []
    for t in tasks():
        if part and t["part"] != part:
            continue
        metric = (t["spec"] or (t["row"]["metric"], None))[0]
        hi = metric == "roc_auc"
        xs, ys, lim, used = [], [], 0, []
        cells_ = [(_cell(root, t["did"], f, a), _cell(root, t["did"], f, b)) for f in t["folds"]]
        if any(ca is None or cb is None for ca, cb in cells_):
            unfinished.append(t["did"])
            continue
        for f, ((x, va), (y, vb)) in zip(t["folds"], cells_):
            if va != "valid" or vb != "valid":
                lim += 1
                continue
            if completed_only and y is None:
                continue
            if x is None and y is None:
                continue
            if x is None:
                fails[a] += 1
                x = y * (0.9 if hi else 1.1)
            if y is None:
                fails[b] += 1
                y = x * (0.9 if hi else 1.1)
            xs.append(x)
            ys.append(y)
            used.append(f)
        if lim:
            limited.append({"did": t["did"], "folds_limited": lim})
        if not xs:
            continue
        x, y = float(np.mean(xs)), float(np.mean(ys))
        d = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
        rel.append(d)
        rows.append({"part": t["part"], "did": t["did"], "name": t["name"], "metric": metric, a: x, b: y,
                     "vixana_better": d, "abs_diff": (x - y) if hi else (y - x), "folds_used": used,
                     "reference_below_0.02": metric == "log_loss" and y < 0.02})
    r_ = np.asarray(rel)
    won, lost = int((r_ > 1e-12).sum()), int((r_ < -1e-12).sum())
    nz = r_[np.abs(r_) > 1e-12]
    med = float(np.median(r_)) if len(r_) else float("nan")
    xl_ids = {t["did"] for t in tasks() if t["part"] == "XL"}
    xl_limited = sum(1 for x in limited if x["did"] in xl_ids)  # Amendment 7 item 6: > 2 of 10 -> not decidable
    return {"a": a, "b": b, "part": part or "pooled", "completed_only": completed_only, "tasks": len(r_), "won": won,
            "lost": lost, "tied": len(r_) - won - lost, "median": med, "mean": float(np.mean(r_)) if len(r_) else None,
            "wilcoxon_p": float(wilcoxon(nz).pvalue) if len(nz) > 1 else None, "wilcoxon_n": int(len(nz)),
            "failures": fails, "memory_limited": limited, "unfinished": unfinished,
            "rule": "PASS" if len(r_) and won > lost and med > 0 else "FAIL",
            "xl_not_decidable": xl_limited > 2, "rows": rows}


def analyze(write: bool = True) -> dict:
    """Amendments 4 + 7. Primary pairs against the raw-strings arms; secondary against the category arms; the
    per-pair rule on XL, on the reserve and pooled; extreme also on the tasks it completed (claim needs >= 8); the
    "beats" rule: every stage gate passed (S/M/L as registered by vs_ag.gate, XL here) and the overall Wilcoxon
    p < 0.05 over S/M/L/XL tasks."""
    from scipy.stats import wilcoxon
    from tools.research import vs_ag
    root = REPO / "artifacts" / "research_runs" / LABEL
    out = {"primary": [], "secondary": [], "extreme_completed": [], "beats": [], "memory_limited_cells": {},
           "special_features": []}
    for group, pairs_ in (("primary", PRIMARY), ("secondary", SECONDARY)):
        for a, b, title in pairs_:
            out[group].append({"pair": title, **{p: pair(a, b, None if p == "pooled" else p)
                                                 for p in ("XL", "reserve", "pooled")}})
    for a, b, title in (PRIMARY[1], SECONDARY[1]):
        r = pair(a, b, None, completed_only=True)
        out["extreme_completed"].append({"pair": title, "tasks": r["tasks"], "rule": r["rule"],
                                         "claim_allowed": r["tasks"] >= 8 and r["rule"] == "PASS", "result": r})
    earlier = {s: vs_ag.gate(s) for s in ("S", "M", "L")}
    for i, (a, b, title) in enumerate(PRIMARY):  # item 14: the reserve is a stage of the final evaluation
        xl, res = pair(a, b, "XL"), pair(a, b, "reserve")
        stage_rel = [row["vixana_better"] for s in earlier.values() for row in s["pairs"][i]["rows"]]
        allrel = np.asarray(stage_rel + [row["vixana_better"] for row in res["rows"] + xl["rows"]])
        nz = allrel[np.abs(allrel) > 1e-12]
        p = float(wilcoxon(nz).pvalue) if len(nz) > 1 else None
        gates = {s: earlier[s]["pairs"][i]["gate"] for s in earlier} | {"reserve": res["rule"], "XL": xl["rule"]}
        out["beats"].append({"pair": title, "stage_gates": gates, "overall_tasks": len(allrel), "overall_wilcoxon_p": p,
                             "overall_wilcoxon_n": int(len(nz)), "xl_not_decidable": xl["xl_not_decidable"],
                             "beats": all(g == "PASS" for g in gates.values()) and p is not None and p < 0.05
                             and not xl["xl_not_decidable"],
                             "note": "S/M/L against the category arms (the only arms there); reserve and XL against "
                                     "the raw-strings arms (Amendment 4)"})
    # item 18 addendum: pre-registered secondary analysis in one compute regime (reserve + XL only), next to the
    # headline and never replacing it; per-stage win/loss per regime
    for i, (a, b, title) in enumerate(PRIMARY):
        xl, res = pair(a, b, "XL"), pair(a, b, "reserve")
        rel = np.asarray([row["vixana_better"] for row in res["rows"] + xl["rows"]])
        nz = rel[np.abs(rel) > 1e-12]
        p2 = float(wilcoxon(nz).pvalue) if len(nz) > 1 else None
        both = res["rule"] == "PASS" and xl["rule"] == "PASS" and p2 is not None and p2 < 0.05
        head = out["beats"][i]["beats"]
        out.setdefault("one_regime", []).append({
            "pair": title, "reserve_rule": res["rule"], "xl_rule": xl["rule"], "wilcoxon_p": p2, "wilcoxon_n": int(len(nz)),
            "passes": both, "agrees_with_headline": both == head,
            "interpretation": ("both pass: the claim may say Vixana's advantage held in both compute regimes" if both and head
                               else "headline and one-regime result disagree: report both, no claim across regimes"
                               if both != head else "neither passes"),
            "per_stage": {**{s: {k: earlier[s]["pairs"][i][k] for k in ("won", "lost", "tied", "median")} | {"regime": "S/M/L"}
                             for s in earlier},
                          "reserve": {k: res[k] for k in ("won", "lost", "tied", "median")} | {"regime": "final"},
                          "XL": {k: xl[k] for k in ("won", "lost", "tied", "median")} | {"regime": "final"}}})
    mhz = {"start": [], "end": []}  # thermal report (not a gate): cell-CPU frequency samples at start and end
    for rec in sorted((root / "cell_env").glob("*.json")):
        a_ = json.loads(rec.read_text())["attempts"][-1]
        for k, key in (("start", "power_at_start"), ("end", "power_at_end")):
            mhz[k] += [v for v in ((a_.get(key) or {}).get("mhz") or {}).values() if v]
    out["mhz"] = {k: {"n": len(v), "p10": float(np.percentile(v, 10)), "median": float(np.median(v)),
                      "p90": float(np.percentile(v, 90))} if v else None for k, v in mhz.items()}
    for rec in sorted((root / "cell_env").glob("*.json")):
        d = json.loads(rec.read_text())
        if d["verdict"] != "valid":
            out["memory_limited_cells"].setdefault(d["system"], []).append(f"{d['part']} {d['did']} fold{d['fold']}")
    out["g_route_issues"] = []  # freeze check: no 'nn' / 'tabicl' tag in any G cell's route prefix g1_2(<tags>)
    for p in sorted(root.glob("dev_*/fold*/vixana_g1_2@final/receipt.json")):
        route = str((json.loads(p.read_text()).get("system_output") or {}).get("route", ""))
        tags = route.split(")")[0].removeprefix("g1_2(").split(",") if route.startswith("g1_2(") else ["<no g1_2 prefix>"]
        if any(x in ("nn", "tabicl") or x.startswith("<") for x in tags):
            out["g_route_issues"].append(f"{p.parent.parent.parent.name}/{p.parent.parent.name}: {route[:80]}")
    for t in tasks():
        for f in t["folds"]:
            for s in ("autogluon163@raw", "autogluon163", "autogluon163gpu@raw", "autogluon163gpu"):
                p = root / f"dev_{t['did']}" / f"fold{f}" / s / "receipt.json"
                if p.exists():
                    sf = (json.loads(p.read_text()).get("system_output") or {}).get("config", {}).get("special_features")
                    if sf:
                        out["special_features"].append({"did": t["did"], "fold": f, "system": s, "special": sf})
    if write:
        (DOCS / "vs_autogluon_v1_final_results.json").write_text(json.dumps(out, indent=1, default=str))
    return out


def main() -> int:
    import sys
    if sys.argv[1:2] == ["prepare"]:  # the per-cell data subprocess: one JSON line on stdout
        print(json.dumps(prepare(json.loads(sys.argv[2])), default=str))
        return 0
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("options", "plan", "run", "analyze", "smoke", "identity", "identity-compare", "bundle-proof", "calibrate"):
        sub.add_parser(c)
    a = ap.parse_args()
    if a.cmd == "analyze":
        for g in analyze()["beats"]:
            print(json.dumps(g, default=str))
    elif a.cmd == "options":
        write_options()
    elif a.cmd == "plan":
        cs = cells()
        for i, (t, f, s) in enumerate(cs):
            print(f"{i:3d} {t['part']:7s} {t['did']:6d} {t['name'][:28]:28s} n={t['n']:7d} fold{f} {s}")
        print(f"{len(cs)} cells")
    elif a.cmd == "run":
        run_cells(final_specs(), LABEL)
    elif a.cmd == "smoke":
        run_cells(SMOKE, "g_final_smoke_gen_xl_v2")
    elif a.cmd == "identity":
        run_cells(IDENTITY, "identity_check_since_L")
        identity_compare()
    elif a.cmd == "calibrate":
        run_cells(CALIBRATION, "power_calibration")
        calibration_report()
    elif a.cmd == "identity-compare":
        identity_compare()
    else:
        bundle_proof()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
